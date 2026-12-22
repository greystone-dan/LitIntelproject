"""The ranked case search: its index files, its order, and how the search box uses it."""

import pytest

from backend import analytics_service, ranked_search
from scripts.build_search_index import build, citing_passages, paragraph_weight
from test_paragraph_search import ProbedDB

CASES = [(1, "FC", False), (2, "FC", False), (3, "FCA", False), (4, "FC", True), (5, "SCC", False), (6, "FCA", False)]
FILL = "The parties filed written submissions and the matter was heard in Ottawa on the date set by the registry. "
FAIR = "Fairness requires the disclosure of extrinsic evidence: Muliadi v. Canada (Minister of Employment), [1986] 2 FC 205. "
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
    # nothing here says "extrinsic", but two decisions cite it for that
    (6, 60, 0, "The report should have been shown to the person before the decision was made."),
    (1, 10, 5, FAIR),
    (2, 20, 6, FAIR + "The sun rose over Muliadi."),
]
CITED_AT = {(10, 5): [(FAIR.index("[1986]"), 6)], (20, 6): [(FAIR.index("[1986]"), 6), (FAIR.index("Muliadi"), 99)]}


def stem(words):
    return {w: w[:-1] if w.endswith("s") else w for w in words}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    build(CASES, sorted((*p, []) for p in PARAGRAPHS), [(1, 3), (2, 3), (2, 99), (1, 6), (2, 6)], CITED_AT, stem, tmp_path / "20261222-000000")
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


def test_a_decision_is_found_by_what_later_judges_cite_it_for(folder):
    hits = {hit["case_id"]: hit for hit in ranked_search.search("disclosure of extrinsic evidence", ["fc", "fca", "scc"])}
    assert 6 in hits and hits[6]["paragraphs"] == 0
    # the names in a citation, and a decision that is not in the library, bring nothing in
    assert 6 not in ids(ranked_search.search("Muliadi employment", ["fc", "fca", "scc"]))


def test_the_same_question_in_everyday_words(folder, monkeypatch):
    index = ranked_search.current()
    report, revealed = index.term("report"), index.term("shown")
    monkeypatch.setattr(index, "_plain", {report: {index.term("extrinsic"): 0.9, revealed: 0.8}})
    ideas, extra = ranked_search._ideas(index, ["report", "the"])
    assert ideas[0][0] == {report: 1.0, index.term("extrinsic"): 0.54, revealed: 0.48} and extra
    words = {line.split("\t")[0]: line for line in ranked_search._WORD_FILE.read_text(encoding="utf-8").splitlines()}
    assert "imprison" in words["jail"] and "solicitor" in words["lawyer"]


def test_a_search_in_everyday_words_is_also_run_in_the_judges_words(folder, monkeypatch):
    courts = ["fc", "fca", "scc"]
    before = {hit["case_id"]: hit for hit in ranked_search.search("person not shown the report", courts)}
    rows = folder / "everyday.tsv"
    rows.write_text("judges' words\teveryday\nextrinsic evidence disclosed\tfile was heard late | person not shown the report\n", encoding="utf-8")
    monkeypatch.setattr(ranked_search, "_EVERYDAY_FILE", rows)
    index = ranked_search.current()
    monkeypatch.setattr(index, "_everyday", None)
    hits = {hit["case_id"]: hit for hit in ranked_search.rank(index, "person not shown the report", courts)}
    assert before[1]["best_paragraph"] == (10, 5) and hits[1]["best_paragraph"] == (10, 1)
    assert 6 in hits and hits[1]["score"] > before[1]["score"]
    # words the judges use themselves, and a search that shares only a word or two with the wording, are left as they are
    monkeypatch.setattr(ranked_search, "_rank", lambda index, query, *_: asked.append(query) or [{"case_id": 1, "score": 1.0, "best_paragraph": None}])
    for query in ("extrinsic evidence disclosed", "report on submissions filed in Ottawa"):
        asked = []
        ranked_search.rank(index, query, courts)
        assert asked == [query]


def test_the_everyday_list_is_well_formed():
    rows = [line.split("\t") for line in ranked_search._EVERYDAY_FILE.read_text(encoding="utf-8").splitlines()]
    assert all(len(row) == 2 and all(wording.strip() for wording in row[1].split(" | ")) for row in rows)
    assert len({judges_words for judges_words, _ in rows}) == len(rows)


def test_the_issue_a_search_names(folder):
    issues = ranked_search.current().issues()
    issues_of = lambda query: dict(issues.named_in(ranked_search._ideas(ranked_search.current(), ranked_search.words_of(query))[0]))
    assert any("disclosure" in topic or "extrinsic" in topic for topic in issues_of("extrinsic evidence")) and issues_of("sun rose") == {}


def test_the_judges_own_reasons_come_before_an_argument():
    says = "The applicant submits that the officer erred in ignoring the evidence."
    finds = "I find that the officer erred in ignoring the evidence."
    assert paragraph_weight(says, ["Analysis"]) < 1 < paragraph_weight(finds, ["Analysis"])
    assert paragraph_weight(finds, ["Credibility", "The Applicant's submissions"]) < 1  # the nearest heading that says which part it is


def test_a_citing_sentence_is_kept_without_the_names():
    text = "The secret report was never shown to anyone. This breached the duty of fairness, as held in Muliadi v. Canada (Minister of Employment), [1986] 2 FC 205 at para 9. Next."
    ((said, cited),) = citing_passages(text, [(text.index("[1986]"), 6), (text.index("Muliadi"), 6)])
    assert cited == [6] and "duty of fairness" in said and "secret report was never shown" in said
    assert "Muliadi" not in said and "Employment" not in said and "1986" not in said and "Next" not in said


def test_files_of_the_first_version_still_answer(folder, monkeypatch):
    meta = folder / "20261222-000000" / "meta.json"
    meta.write_text(meta.read_text().replace('"index_version": "2"', '"index_version": "1"'))
    for file in [*meta.parent.glob("say_*.npy"), meta.parent / "para_weight.npy"]:
        file.unlink()
    monkeypatch.setattr(ranked_search, "_loaded", {})
    ranked_search.warm()
    assert set(ids(ranked_search.search("officer relied on extrinsic evidence", ["fc", "fca", "scc"]))) == {1, 2, 3, 4}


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
    numbered = "[31] The appeal turns on one point. " + "Nothing to see here. " * 12 + "The passport was used to reavail."
    assert ranked_search.excerpt(numbered, "reavail passport") == "[31] \u2026 The passport was used to reavail."
    assert analytics_service.clean_search_snippet(numbered).startswith("[31] The")
    assert ranked_search.excerpt("Short [12]  text.", "anything") == "Short [12] text."
    assert ranked_search.excerpt("Les décisions raisonnables " * 30, "decision").startswith("Les décisions")


def hits_of(*case_ids):
    return [{"case_id": n, "score": 1.0, "paragraphs": 2, "best_paragraph": (n * 10, 0)} for n in case_ids]


@pytest.fixture
def ranked(monkeypatch):
    asked = []
    monkeypatch.setattr(ranked_search, "search", lambda query, courts: asked.append((query, courts)) or hits_of(7, 3))
    for older in ("search_paragraph_cases", "search_short_query"):
        monkeypatch.setattr(analytics_service, older, lambda *args: pytest.fail("the ranked search answers"))
    return asked


@pytest.mark.parametrize("query", ["officer ignored medical evidence", "duty of fairness"])
def test_the_search_box_uses_the_ranked_order(ranked, query):
    db = ProbedDB()
    result = analytics_service.fetch_analytics_search_cases(db, query=query)
    assert ranked == [(query, ["fc", "fca", "scc"])] and result["matched_in"] == "text"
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


def test_a_filter_narrows_the_same_ranked_list(ranked):
    db = ProbedDB()
    analytics_service.fetch_analytics_search_cases(db, query="duty of fairness", year_from="2019", year_to="2015", court="FCA", include_facets=False)
    assert ranked == [("duty of fairness", ["fc", "fca", "scc"])]
    assert db.params["years_from"] == "2015-01-01" and db.params["years_to"] == "2020-01-01" and "'SCC'" in db.probe_sql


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


def test_law_applied_and_years(monkeypatch):
    monkeypatch.setenv("ILIT_READ_V3", "1")
    db = ProbedDB()
    result = analytics_service.fetch_analytics_search_cases(db, law="IRPA s. 25(1)", include_facets=False)
    assert "statute_refs" in conditions(db) and db.params["law_id"] == "acts/I-2.5" and result["notice"] is None
    assert db.params["law_section"] == "25(1)" and db.params["law_section_below"] == "25(1)(%"
    assert "immigration and refugee protection act" in db.params["law_names"]
    db = ProbedDB()
    assert "IRPA s. 34" in analytics_service.fetch_analytics_search_cases(db, law="s. 34", include_facets=False)["notice"]
    db = ProbedDB()
    analytics_service.fetch_analytics_search_cases(db, law="Charter", include_facets=False)
    assert db.params["law_id"] == "acts/CONST-1982" and ":law_section" not in conditions(db)
