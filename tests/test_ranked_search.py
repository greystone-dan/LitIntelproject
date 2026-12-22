"""The ranked case search: its index files, its order, and how the search box uses it."""

import pytest

from backend import analytics_service, ranked_search
from scripts.build_search_index import build
from test_paragraph_search import ProbedDB

CASES = [(1, "FC", False), (2, "FC", False), (3, "FCA", False), (4, "FC", True), (5, "SCC", False)]
FILL = "The parties filed written submissions and the matter was heard in Ottawa on the date set by the registry. "
PARAGRAPHS = [
    (1, 10, 0, FILL),
    (1, 10, 1, "The officer relied on extrinsic evidence that was never disclosed to the applicant."),
    (1, 10, 2, "Extrinsic evidence must be disclosed so that the applicant can respond."),
    (2, 20, 0, FILL + "The officer weighed the evidence."),
    (2, 20, 4, FILL + "Nothing here is extrinsic."),
    (3, 30, 0, FILL + "The officer's evidence was accepted."),
    (4, 40, 0, "The officer relied on extrinsic evidence that was never disclosed to the applicant."),
    (4, 40, 1, "Extrinsic evidence must be disclosed so that the applicant can respond."),
    (5, 50, 0, "La norme de contrôle est celle de la décision raisonnable."),
]


def stem(words):
    return {w: w[:-1] if w.endswith("s") else w for w in words}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    build(CASES, PARAGRAPHS, [(1, 3), (2, 3), (2, 99)], stem, tmp_path / "20261222-000000")
    monkeypatch.setenv("ILIT_SEARCH_INDEX_DIR", str(tmp_path))
    monkeypatch.setattr(ranked_search, "_loaded", {})
    return tmp_path


def ids(hits):
    return [hit["case_id"] for hit in hits]


def test_the_decision_whose_paragraphs_hold_the_words_together_comes_first(folder):
    hits = ranked_search.search("officer relied on extrinsic evidence", ["fc", "fca", "scc"])
    # 4 holds the same paragraphs as 1 but is stored as not about immigration
    assert ids(hits)[:2] == [1, 4] and set(ids(hits)) == {1, 2, 3, 4}
    assert hits[0]["best_paragraph"] == (10, 1) and hits[0]["paragraphs"] == 1
    assert ids(ranked_search.search("officer relied on extrinsic evidence", ["fc", "fca", "scc"], max_cases=1)) == [1]


def test_courts_accents_and_word_endings(folder):
    assert ids(ranked_search.search("officer evidence", ["fca"])) == [3]
    assert ids(ranked_search.search("normes de controle", ["fc", "scc"])) == [5]
    assert ranked_search.search("kafala", ["fc"]) == [] and ranked_search.search("the of", ["fc"]) == []


def test_without_a_finished_index_or_for_other_courts_the_older_search_is_used(folder, monkeypatch):
    assert ranked_search.search("officer evidence", ["fc", "rad"]) is None
    assert ranked_search.search("officer evidence", None) is None
    # a build that stopped half way has no meta.json, and an unreadable one is passed over
    (folder / "20261223-000000").mkdir()
    (folder / "20261224-000000").mkdir()
    (folder / "20261224-000000" / "meta.json").write_text('{"index_version": "0"}')
    monkeypatch.setattr(ranked_search, "_loaded", {})
    assert ranked_search.current().folder.name == "20261222-000000"
    monkeypatch.delenv("ILIT_SEARCH_INDEX_DIR")
    assert ranked_search.search("officer evidence", ["fc"]) is None


def test_the_files_are_read_at_the_start_and_a_ranking_is_shared(folder, monkeypatch):
    ranked_search.warm()
    assert ranked_search._loaded[str(folder)] is not None
    first = ranked_search.search("officer  evidence", ["fc", "fca"])
    monkeypatch.setattr(ranked_search, "rank", lambda *args: pytest.fail("the list, the counts and the next page share one ranking"))
    assert ranked_search.search("officer evidence", ["fca", "fc"]) is first
    monkeypatch.delenv("ILIT_SEARCH_INDEX_DIR")
    ranked_search.warm()


def test_the_excerpt_starts_near_the_typed_words():
    text = "Preliminary words about nothing. " * 20 + "The officer relied on extrinsic evidence here. " + "Closing words follow. " * 20
    cut = ranked_search.excerpt(text, "extrinsic evidence")
    assert "relied on extrinsic evidence here" in cut and len(cut) <= 320 and text[text.index(cut) - 1] == " "
    assert ranked_search.excerpt("Short [12]  text.", "anything") == "Short [12] text."
    assert ranked_search.excerpt("Les décisions raisonnables " * 30, "decision").startswith("Les décisions")


def hits_of(*case_ids):
    return [{"case_id": n, "score": 1.0, "paragraphs": 2, "best_paragraph": (n * 10, 0)} for n in case_ids]


@pytest.fixture
def ranked(monkeypatch):
    asked = []
    monkeypatch.setattr(ranked_search, "search", lambda query, courts, most: asked.append((query, courts, most)) or hits_of(7, 3))
    for older in ("search_paragraph_cases", "search_short_query"):
        monkeypatch.setattr(analytics_service, older, lambda *args: pytest.fail("the ranked search answers"))
    return asked


@pytest.mark.parametrize("query", ["officer ignored medical evidence", "duty of fairness"])
def test_the_search_box_uses_the_ranked_order(ranked, query):
    db = ProbedDB()
    result = analytics_service.fetch_analytics_search_cases(db, query=query)
    assert ranked == [(query, ["fc", "fca", "scc"], 300)] and result["matched_in"] == "text"
    assert db.params["para_ids"] == [7, 3] and "array_position(CAST(:para_ids" in db.page_sql.split("ORDER BY", 1)[1]
    # no case name holds the words, so the names are read once, not again for the count and the page
    assert "c.title ILIKE" in db.probe_sql and "c.title ILIKE" not in db.page_sql.split("ORDER BY", 1)[0]


def test_a_tagged_topic_keeps_every_tagged_decision_in_ranked_order(ranked):
    db = ProbedDB()
    db.tagged = True
    analytics_service.fetch_analytics_search_cases(db, query="procedural fairness")
    assert db.params["para_ids"] == [7, 3] and "topic" in db.page_sql.lower()
    assert db.page_sql.split("ORDER BY", 1)[1].lstrip().startswith("array_position(CAST(:para_ids")


def test_a_case_name_is_not_ranked_by_its_text(ranked):
    db = ProbedDB()
    db.named = True
    assert analytics_service.fetch_analytics_search_cases(db, query="Vavilov")["matched_in"] is None
    assert "para_ids" not in db.params and not ranked


def test_a_filter_ranks_more_decisions(ranked):
    analytics_service.fetch_analytics_search_cases(ProbedDB(), query="duty of fairness", year="2019")
    assert ranked[0][2] == ranked_search.MAX_FILTERED_CASES


def conditions(db):
    return db.page_sql.split("ORDER BY", 1)[0].split("WHERE", 1)[1]


@pytest.mark.parametrize(("named", "tagged"), [(True, True), (True, False), (False, True)])
def test_the_list_looks_only_for_what_the_check_found(ranked, named, tagged):
    db = ProbedDB()
    db.named, db.tagged = named, tagged
    analytics_service.fetch_analytics_search_cases(db, query="procedural fairness")
    # names in a list of their own, so that the name indexes serve them beside the tag lookup
    assert ("c.id IN (SELECT c.id FROM public.cases c WHERE" in conditions(db)) is (named and tagged)
    assert ("c.title ILIKE" in conditions(db)) is named and (":topic_tag_0" in conditions(db)) is tagged


def test_a_list_that_can_hold_other_courts_keeps_every_condition(ranked):
    db = ProbedDB()
    analytics_service.fetch_analytics_search_cases(db, query="procedural fairness", cites_case_id=5)
    assert "c.title ILIKE" in conditions(db) and ":topic_tag_0" in conditions(db)
