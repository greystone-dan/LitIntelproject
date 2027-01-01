"""The filters held in memory: the files, what each filter keeps, and that a count is what picking it shows."""

from datetime import date

import pytest

from backend import analytics_service, filter_index, v3_read
from backend.case_types.taxonomy import TYPES_BY_KEY
from backend.ingest_v2.tag_nesting import Nesting, homes
from scripts import build_filter_index as script

TYPE_ONE, TYPE_TWO = list(TYPES_BY_KEY)[:2]
CASES = [
    (11, "FC", date(2020, 5, 1), "Okoye v. Canada (Citizenship and Immigration)", "2020 FC 1", "Citizenship and Immigration"),
    (12, "FC", date(2021, 5, 1), "Pérez v. Canada (Public Safety)", "2021 FC 2", "Public Safety"),
    (13, "FCA", date(2015, 1, 9), "Canada (Citizenship and Immigration) v. Huruglica", "2016 FCA 93", "Citizenship and Immigration"),
    (14, "SCC", None, "Canada (Attorney General) v. Ward", "[1993] 2 SCR 689", "Attorney General"),
]
STORED = {"decisions": 4, "tags": 1, "laws": 1, "citations": 1, "details": 1, "outcomes": 1, "case_types": 3}
ROWS = {
    script.CASES_SQL: CASES,
    "SELECT w.case_id, w.result": [(11, "won"), (12, "lost"), (13, "lost"), (99, "won")],
    "SELECT o.case_id, (CASE": [(11, "dismissed"), (12, "allowed"), (13, "dismissed")],
    script.JUDGES_SQL: [(11, "Zinn J."), (12, "Go  J."), (13, "Stratas J.A."), (14, None)],
    script.TYPES_SQL: [(11, TYPE_ONE, TYPE_TWO), (12, TYPE_TWO, None)],
    script.CITES_SQL: [(11, 14), (12, 14), (12, 13), (13, 14), (11, 99), (99, 14), (98, 14)],  # 98 and 99 are tribunal decisions
    script.ACTS_SQL: [("acts/I-2.5", "canada.irpa", "Immigration and Refugee Protection Act", None)],
    script.LAWS_SQL: [(11, "acts/I-2.5", "96"), (12, "acts/I-2.5", "25(1)"), (13, "acts/I-2.5", ""), (12, "acts/unknown", "1")],
    script.TAGS_SQL: [],
    script.CITIZENS_SQL: [(11, "Nigeria"), (11, "Ghana"), (12, "Mexico City"), (13, "Atlantis")],
}


class Found(list):
    """The rows of one statement, read the ways the code reads them."""

    def mappings(self):
        return self

    def all(self):
        return self

    def one(self):
        return self[0]

    def scalar(self):
        return None


class DB:
    """Answers each statement of the build with its rows; the site's own statements get none."""

    def __init__(self, rows=ROWS, stored=STORED):
        self.rows, self.stored, self.asked = rows, dict(stored), []

    def execution_options(self, **_):
        return self

    def execute(self, statement, params=None):
        self.asked.append(str(statement))
        if str(statement).startswith(filter_index.STORED_SQL[:60]):
            return Found([self.stored])
        by_start = next((rows for start, rows in self.rows.items() if isinstance(start, str) and str(statement).startswith(start)), [])
        return Found(self.rows.get(statement, by_start))


def tag_of() -> dict[str, str]:
    """A tag for each topic: one that stands under it as its own."""
    nesting = Nesting.of_vocabulary()
    return {topic: tag for tag, topic in zip(nesting.number, nesting.topic_of)}


def read(hits, place):
    return script.read_hits(hits, place, Nesting.of_vocabulary().number)


def tags():
    """Three topics: decision 11 holds the first in two paragraphs and the second in one, 12 the second in a heading."""
    tag = tag_of()
    ifa, credibility = tag["issue.refugee_protection.internal_flight_alternative"], tag["issue.refugee_protection.credibility"]
    return [
        (11, ifa, 3, False, "reasons", 0), (11, ifa, 9, False, "reasons", 0), (11, credibility, 4, False, "reasons", 0),
        (12, credibility, None, True, "reasons", 0), (13, "no.such.tag", 1, False, "reasons", 0), (99, ifa, 1, True, "reasons", 0),
    ]  # fmt: skip


@pytest.fixture
def folder(tmp_path, monkeypatch):
    script.build(DB({**ROWS, script.TAGS_SQL: tags()}), tmp_path / "filters-20261222-000000", 0.0)
    monkeypatch.setenv("ILIT_SEARCH_INDEX_DIR", str(tmp_path))
    monkeypatch.setattr(filter_index, "_state", {"folder": None, "filters": None, "checked": 0.0, "fresh": False})
    return tmp_path


@pytest.fixture
def filters(folder):
    return filter_index.current(DB())


def listed(filters, **chosen):
    unset = {name: "" for name in ("government_outcome", "decision_outcome", "minister", "judge", "law", "country", "tags", "case_type")}
    picks = filter_index.picked(filters, [], **{**unset, "courts": [], "years": [], "cites_case_id": None, **chosen})
    return filters.case_id[filter_index.kept(filters, range(filters.size), picks)].tolist()


def test_each_filter_keeps_its_decisions(filters):
    assert listed(filters) == [11, 12, 13, 14]
    assert listed(filters, government_outcome="lost") == [12, 13]
    assert listed(filters, decision_outcome="allowed") == [12] and listed(filters, decision_outcome="granted") == []
    assert listed(filters, minister="citizenship") == [11, 13]
    assert listed(filters, judge="zinn") == [11] and listed(filters, judge="nobody") == []
    assert listed(filters, courts=["fca", "SCC"]) == [13, 14]
    assert listed(filters, years=[("2021", "2016")]) == [11, 12] and listed(filters, years=[("", "2020")]) == [11, 13]
    assert listed(filters, cites_case_id=14) == [11, 12, 13]
    assert listed(filters, case_type=TYPE_TWO) == [11, 12]


def test_a_cited_case_keeps_the_other_filters_and_leaves_the_tribunals_out(folder, monkeypatch):
    monkeypatch.setenv("ILIT_READ_V3", "1")
    db = DB()
    found = analytics_service.fetch_analytics_search_cases(db, cites_case_id=14, country="Mexico", include_citation_stats=False)
    assert found["facets"]["total"] == 1  # 12 alone is about Mexico and cites 14
    assert "2 tribunal decisions (RPD and RAD) also cite this case" in found["notice"]
    db = DB()
    found = analytics_service.fetch_analytics_search_cases(db, cites_case_id=14, court="FC", include_citation_stats=False)
    assert found["facets"]["total"] == 2 and not found["notice"]


def test_results_and_words_of_the_cover_page_are_not_offered_as_tags(filters):
    offered = {tag["key"] for tag, shown in zip(filters.names["tag"], filters._offered_tags) if shown}
    assert "internal_flight_alternative" in offered
    assert not {"certified_question", "videoconference", "toronto"} & offered
    assert not {"application_is_dismissed", "appeal_allowed", "stay_is_dismissed"} & offered  # a result under another name


def test_a_law_is_read_as_the_database_filter_reads_it(filters):
    assert listed(filters, law="IRPA") == [11, 12, 13]
    assert listed(filters, law="IRPA s. 25") == [12] and listed(filters, law="irpa s. 25(1)") == [12] and listed(filters, law="IRPA s. 2") == []
    assert listed(filters, law="Immigration and Refugee Protection Act s. 96") == [11]
    assert listed(filters, law="96") == [11]  # a bare section is one of IRPA


def test_a_tag_is_its_words_wherever_they_stand(filters):
    ifa, credibility = (homes()[Nesting.of_vocabulary().number[tags()[n][1]]].wording for n in (0, 2))
    assert listed(filters, tags=ifa) == [11] and listed(filters, tags=credibility) == [11, 12]
    assert listed(filters, tags="no such tag") == [] and listed(filters, tags=f"no such tag,{ifa}") == []


def test_several_tags_ask_for_all_of_them_or_for_any(filters):
    ifa, credibility = (homes()[Nesting.of_vocabulary().number[tags()[n][1]]].wording for n in (0, 2))
    assert listed(filters, tags=f"{credibility},{ifa}") == [11] and listed(filters, tags=f"{credibility}|{ifa}") == [11, 12]
    assert listed(filters, tags=f"{ifa}|no such tag", courts=["FC"]) == [11]
    assert filter_index.split_tags("a|b,a, ") == (["a", "b"], True) and filter_index.split_tags("a|") == (["a"], False)
    picks = filter_index.picked(filters, [], **{
        **{name: "" for name in ("government_outcome", "decision_outcome", "minister", "judge", "law", "country", "case_type")},
        "tags": f"{ifa}|no such tag", "courts": [], "years": [], "cites_case_id": None,
    })
    beside = filter_index.matching(filters, "tag", credibility, filter_index.kept(filters, range(filters.size), picks, "tag"))
    assert beside[0]["count"] == 2  # with "any", the number is of the decisions that have the tag


def test_a_link_saved_with_a_topic_still_finds_the_topic(filters):
    assert listed(filters, tags="issue.refugee_protection.internal_flight_alternative") == [11]
    assert listed(filters, tags="issue.refugee_protection.credibility") == [12]  # 11 mentions it in one paragraph only


def test_a_short_tag_includes_the_longer_ones_with_its_words_in_them():
    vocabulary = homes()
    tag_names, counts_for = script.tag_list(vocabulary)

    def counted(word: str) -> set[str]:
        return {str(tag_names[n]["name"]) for n in counts_for[next(i for i, home in enumerate(vocabulary) if home.wording == word)]}

    assert {"detention review", "detention"} <= counted("detention review") and "detention review" not in counted("detention")
    assert "bond" in counted("performance bond") and "bond" not in counted("bondsperson")  # whole words only
    assert "detention" in counted("review of detention") and "detention review" not in counted("review of detention")  # side by side, in order
    number = Nesting(vocabulary).number
    hits = read([(1, "term.detention_review", 4, False, "reasons", 0), (2, "term.detention", None, False, "back_matter", 0)], {1: 0, 2: 1})
    decision, tag = script.tags_of_decisions(hits, counts_for)
    found = {(int(at), str(tag_names[n]["name"])) for at, n in zip(decision, tag)}
    assert {(0, "detention"), (0, "detention review"), (1, "detention")} <= found and (1, "detention review") not in found
    assert len(found) == len(decision) and number["term.detention"] >= 0
    empty = script.tags_of_decisions(read([], {1: 0}), counts_for)
    assert not len(empty[0]) and not len(empty[1])


def test_identity_card_wordings_do_not_count_for_the_immigration_division_short_form():
    vocabulary = homes()
    tag_names, counts_for = script.tag_list(vocabulary)

    def counted(word: str) -> set[str]:
        return {str(tag_names[n]["name"]) for n in counts_for[next(i for i, home in enumerate(vocabulary) if home.wording == word)]}

    cards = [home.wording for home in vocabulary if home.topic.startswith("evidence.personal_documents.identity_cards") and "ID" in home.wording.split()]
    assert {"ID card", "photo ID", "national ID"} <= set(cards)
    assert all("ID" not in counted(word) and word in counted(word) for word in cards)
    assert "ID" in counted("ID") and "ID" in counted("ID hearing") and "ID" in counted("ID detention review")  # the Division's own wordings still count


def test_a_word_counts_for_its_topic_only_where_the_decision_bears_it_out():
    hits = [(case, tag, n, False, "reasons", 0) for case in (1, 2) for tag in ("term.credibility", "term.hyderabad", "term.pakistan") for n in range(2)]
    topics, owner, topic, *_ = script.topics_and_countries(read(hits, {1: 0, 2: 1}), [], {1: 0, 2: 1}, other_law=[2])
    found = {(int(at), str(topics[n]["name"])) for at, n in zip(owner, topic)}
    assert (0, "credibility") in {(at, name.lower()) for at, name in found} and (1, "credibility") not in {(at, name.lower()) for at, name in found}
    assert {"Pakistan"} <= {name for at, name in found if at == 0} and not {"India", "Hyderabad"} & {name for _, name in found}


def test_humanitarian_relief_needs_two_of_its_words_together():
    def found(*hits: tuple[str, int, bool]) -> set[str]:
        topics, _, topic, *_ = script.topics_and_countries(read([(1, "term." + word, n, headed, "reasons", 0) for word, n, headed in hits], {1: 0}), [], {1: 0})
        return {str(topics[n]["key"]).rsplit(".", 1)[-1] for n in topic}

    alone = [("hardship", 3, False), ("hardship", 9, False)]  # as in "no hardship in moving to another city"
    relief = "humanitarian_and_compassionate_relief"
    assert not found(*alone)
    assert relief in found(*alone, ("best_interests_of_the_child", 10, False))  # in the next paragraph
    assert relief in found(*alone, ("best_interests_of_the_child", 30, False))  # a second word of the same topic, wherever it is
    assert "hardship" not in found(*alone, ("best_interests_of_the_child", 30, False))  # nothing beside it
    assert relief in found(("hardship", 3, True))  # a heading is enough
    assert "credibility" in found(("credibility", 3, False), ("credibility", 9, False))  # the other subjects are as they were


def test_the_cover_and_the_closing_pages_say_nothing_about_a_topic():
    def found(*spots: tuple[int | None, str, int], word: str = "term.credibility") -> bool:
        hits = [(1, word, paragraph, False, part, start) for paragraph, part, start in spots]
        return len(script.topics_and_countries(read(hits, {1: 0}), [], {1: 0})[1]) > 0

    cover, closing = (None, "front_matter", 300), (None, "back_matter", 9_000)
    assert not found(cover, closing, (None, "appendix", 9_500), (None, "signature", 9_900))  # each counted like a heading before
    assert not found(cover, (None, "front_matter", 900)) and found(cover, (4, "reasons", 3_000))  # the cover counts as one paragraph
    assert found(cover, (None, "front_matter", 2_000))  # an overview or a headnote after it
    assert found((None, "order", 9_000))
    assert not found(cover, (4, "reasons", 3_000), word="term.toronto")  # where the court sat
    assert found(closing, word="term.self_represented")  # of the proceeding: nobody else says so


def test_the_country_is_the_first_one_someone_is_a_citizen_of(filters):
    assert listed(filters, country="nigeria") == [11] and listed(filters, country="Mexico") == [12]
    assert listed(filters, country="Ghana") == [] and listed(filters, country="Atlantis") == []


def test_the_country_named_most_unless_courts_name_it_for_its_law():
    tag = tag_of()
    hits = [(case, tag[key], n, False, "reasons", 0) for case, key in ((1, "place.west_africa.nigeria"), (2, "place.north_america.united_states")) for n in range(3)]
    *_, names, country = script.topics_and_countries(read([*hits, (3, tag["place.west_africa.nigeria"], 0, False, "reasons", 0)], {1: 0, 2: 1, 3: 2}), [], {1: 0, 2: 1, 3: 2})
    assert [names[n] if n >= 0 else "" for n in country] == ["Nigeria", "", ""]
    *_, names, country = script.topics_and_countries(read(hits, {1: 0, 2: 1}), [(2, "United States")], {1: 0, 2: 1})
    assert names[country[1]] == "United States"


def test_two_decisions_in_one_case_are_told_apart(filters):
    filters.names["title"][3] = "Canada (Citizenship and Immigration) v. Huruglica"
    filters.value["cites"][:] = [3, 2, 3, 2]
    rows = filter_index.offer(filters, "cites", filter_index.kept(filters, range(filters.size), {}))
    assert [row["label"] for row in rows] in (["Huruglica", "Huruglica ([1993] 2 SCR 689)"], ["Huruglica", "Huruglica (2016 FCA 93)"])


def test_a_count_is_what_picking_it_shows(filters):
    everything = range(filters.size)
    for chosen in ({}, {"government_outcome": "lost"}, {"courts": ["FC"]}, {"years": [("2016", "2021")]}):
        picks = filter_index.picked(filters, [], **{
            **{name: "" for name in ("government_outcome", "decision_outcome", "minister", "judge", "law", "country", "tags", "case_type")},
            "courts": [], "years": [], "cites_case_id": None, **chosen,
        })
        counts = filter_index.facets(filters, everything, picks, "", True)
        assert counts["total"] == len(listed(filters, **chosen))
        for group, pick in (
            ("court", lambda v: {"courts": [v]}), ("government_outcome", lambda v: {"government_outcome": v}), ("case_type", lambda v: {"case_type": v}),
            ("law", lambda v: {"law": v}), ("cites", lambda v: {"cites_case_id": int(v)}), ("country", lambda v: {"country": v}),
        ):
            for row in counts[group]:
                assert row["count"] == len(listed(filters, **{**chosen, **pick(row["value"])})), (chosen, group, row)
        for year, count in counts["years"]:
            assert count == len(listed(filters, **{**chosen, "years": [(str(year), str(year))]}))


def test_a_judges_decisions_are_not_summed_up(filters):
    counts = filter_index.facets(filters, range(filters.size), {}, "", False)
    assert "government_outcome" not in counts and not {"tag", "law", "cites", "country"} & set(counts)


def test_choices_by_typing(filters):
    everything = filter_index.kept(filters, range(filters.size), {})
    rows = filter_index.matching(filters, "cites", "ward", everything)
    assert rows == [{"value": "14", "label": "Ward", "detail": "[1993] 2 SCR 689", "count": 3}]
    assert [row["label"] for row in filter_index.matching(filters, "cites", "2016 fca", everything)] == ["Huruglica"]
    assert [row["label"] for row in filter_index.matching(filters, "law", "irpa 25", everything)] == ["IRPA s. 25"]
    assert filter_index.matching(filters, "tag", "internal flight alternative", everything)[0] == {"value": "internal_flight_alternative", "label": "Internal flight alternative", "detail": "", "count": 1}
    assert filter_index.matching(filters, "judge", "zinn", everything) == [{"value": "Zinn J.", "label": "Zinn J."}]
    assert filter_index.matching(filters, "country", "nig", everything)[0]["count"] == 1


def test_the_name_a_case_goes_by():
    names = {
        "Canada (Minister of Citizenship and Immigration) v. Vavilov": "Vavilov", "Okoye v. Canada (Citizenship and Immigration)": "Okoye",
        "Dunsmuir v. New Brunswick": "Dunsmuir", "Mahjoub (Re)": "Mahjoub", "R. v. Appulonappa": "Appulonappa", "BAKER v. CANADA": "Baker",
    }
    assert {title: filter_index.short_name(title) for title in names} == names


def test_the_files_answer_only_while_they_match_what_is_stored(folder, monkeypatch):
    assert filter_index.current(DB()) is not None
    moved_on = DB(stored={**STORED, "tags": 2})
    assert filter_index.current(moved_on) is not None  # looked at again after a while, not on every search
    filter_index._state["checked"] = 0.0
    assert filter_index.current(moved_on) is None
    filter_index._state["checked"] = 0.0
    assert filter_index.current(DB()) is not None
    monkeypatch.delenv("ILIT_SEARCH_INDEX_DIR")
    assert filter_index.current(DB()) is None


def test_an_unfinished_build_is_passed_over(folder):
    (folder / "filters-20261223-000000").mkdir()
    newer = folder / "filters-20261224-000000"
    newer.mkdir()
    (newer / "filters.json").write_text('{"filters_version": "0"}', encoding="utf-8")
    assert filter_index.current(DB()).size == 4


class Row(dict):
    def __missing__(self, _):
        return None


class SearchDB(DB):
    """The site's own search: the decisions it names, whatever the filters."""

    def execute(self, statement, params=None):
        found = super().execute(statement, params)
        return Found(Row(id=i) for i in params["page_ids"]) if "c.id IN" in str(statement) else found


@pytest.fixture
def site(folder, monkeypatch):
    monkeypatch.setattr(v3_read, "enabled", lambda: True)
    monkeypatch.setattr(analytics_service, "_REMEMBERED", {})
    monkeypatch.setattr(analytics_service, "_page_case_types", lambda *_: {})
    return SearchDB()


def test_the_search_filters_in_memory(site):
    found = analytics_service.fetch_analytics_search_cases(site, country="Nigeria", include_facets=False, include_citation_stats=False)
    assert [row["case_id"] for row in found["results"]] == [11] and found["facets"]["total"] == 1
    assert [row["case_id"] for row in analytics_service.fetch_analytics_search_cases(site, sort_by="oldest")["results"]] == [13, 11, 12, 14]
    assert [row["case_id"] for row in analytics_service.fetch_analytics_search_cases(site, sort_by="most_cited")["results"]][:2] == [14, 13]
    assert not any("OFFSET :offset" in sql for sql in site.asked)


def test_the_choices_of_one_filter(site):
    def choices(**chosen):
        return analytics_service.fetch_analytics_search_cases(site, choices_of="cites", choices_like="ward", **chosen)["choices"]

    assert choices()[0]["count"] == 3 and choices(court="FC")[0]["count"] == 2
    assert "count" not in choices(judge="Zinn")[0]


def test_other_courts_and_missing_files_use_the_database_filters(site, monkeypatch):
    analytics_service.fetch_analytics_search_cases(site, court="RPD")
    assert any("OFFSET :offset" in sql for sql in site.asked)
    monkeypatch.delenv("ILIT_SEARCH_INDEX_DIR")
    found = analytics_service.fetch_analytics_search_cases(site, country="Nigeria")
    assert "country filter is left out" in found["notice"]


# ---- a word that is not a tag, looked for in the decisions' text

TEXT = [
    (11, 1, 0, "The officer heard the polygraph evidence and cited Huruglica on the standard."),
    (11, 1, 1, "Nothing else is said here."),
    (12, 2, 0, "A polygraph test was ordered. The applicant was interviewed."),
    (12, 2, 1, "The panel cited Huruglica."),
    (13, 3, 0, "Huruglica decided the standard of review."),  # its name is also in its title
    (14, 4, 0, "The tribunal heard the witness."),
]


@pytest.fixture
def texts(folder, monkeypatch):
    """The search files that read the text, beside the filter files."""
    from backend import ranked_search
    from scripts.build_search_index import build

    cases = [(11, "FC", False), (12, "FC", False), (13, "FCA", False), (14, "SCC", False)]
    build(cases, sorted((*p, []) for p in TEXT), [], {}, lambda words: {w: w[:-1] if w.endswith("s") else w for w in words}, folder / "20261222-000000")
    monkeypatch.setattr(ranked_search, "_loaded", {})
    return folder


def test_the_decisions_holding_a_word_are_all_of_them_not_the_best(texts):
    from backend import ranked_search

    index = ranked_search.current()
    assert ranked_search.holding(index, "huruglica").tolist() == [11, 12, 13]  # the case named Huruglica is only one of them
    assert ranked_search.holding(index, "Polygraphs").tolist() == [11, 12]  # by stem, in any case
    assert ranked_search.holding(index, "polygraph evidence").tolist() == [11]  # several words stand together
    assert ranked_search.holding(index, "evidence polygraph").tolist() == []
    assert ranked_search.holding(index, "polygraph zebra").tolist() == ranked_search.holding(index, "zebra").tolist() == []
    assert ranked_search.holding(index, "").tolist() == []


def test_a_word_is_found_in_its_other_forms(texts):
    from backend import ranked_search

    index = ranked_search.current()
    assert ranked_search.holding(index, "witnesses").tolist() == ranked_search.holding(index, "witness").tolist() == [14]
    assert ranked_search.holding(index, "polygraph").tolist() == [11, 12]


def test_a_picked_word_narrows_the_other_picks(texts, filters):
    assert listed(filters, tags="text:huruglica") == [11, 12, 13]
    assert listed(filters, tags="text:polygraph", courts=["FC"], decision_outcome="dismissed") == [11]
    assert listed(filters, tags="text:polygraph,text:huruglica") == [11, 12]  # all of them
    assert listed(filters, tags="text:polygraph|text:witness") == [11, 12, 14]  # any of them
    assert listed(filters, tags="text:polygraph|") == [11, 12]
    assert filter_index.split_tags("text:polygraph,detention") == (["detention"], False)
    assert filter_index.split_tags("text:a|detention") == (["detention"], True)
    assert filter_index.split_words("text:detention order,credibility") == ["detention order"]


def test_a_word_can_be_picked_beside_a_tag(texts, folder):
    filters = filter_index.current(DB())
    name = homes()[Nesting.of_vocabulary().number[tags()[2][1]]].wording
    assert listed(filters, tags=name) == [11, 12]
    assert listed(filters, tags=f"{name},text:huruglica") == [11, 12]
    assert listed(filters, tags=f"{name},text:witness") == []
    assert listed(filters, tags=f"{name}|text:witness") == [11, 12, 14]


def test_a_typed_word_is_offered_as_a_text_search_with_its_count(texts, filters):
    kept = filter_index.kept(filters, range(filters.size), {})
    rows = filter_index.matching(filters, "tag", "polygraph", kept)
    assert rows[-1] == {"value": "text:polygraph", "label": "\u201cpolygraph\u201d in the text", "detail": "any word, not only tags", "count": 2}
    assert not [row for row in filter_index.matching(filters, "tag", "a", kept) if row["value"].startswith("text:")]
    assert filter_index.written_choice("a, |") == ""
    assert filter_index.written_choice("a,b|c") == "text:a b c"
    only_fc = filter_index.kept(filters, range(filters.size), {"court": filters.court == 0})
    assert filter_index.matching(filters, "tag", "huruglica", only_fc)[-1]["count"] == 2


def test_without_the_search_files_a_word_is_left_out_and_said_so(folder):
    filters = filter_index.current(DB())
    notices = []
    picks = filter_index.picked(filters, notices, **{**dict.fromkeys(("government_outcome", "decision_outcome", "minister", "judge", "law", "country", "case_type"), ""),
                                                      "courts": [], "years": [], "cites_case_id": None, "tags": "text:polygraph"})
    assert "tag" not in picks and "polygraph" in notices[0] and "not ready" in notices[0]
    kept = filter_index.kept(filters, range(filters.size), {})
    assert [row for row in filter_index.matching(filters, "tag", "polygraph", kept) if row["value"].startswith("text:")] == []


def test_the_search_filters_by_a_word_in_memory_and_in_the_database(site, texts):
    def ids(**chosen):
        return [row["case_id"] for row in analytics_service.fetch_analytics_search_cases(site, **chosen)["results"]]

    # the word is also in a case's name: the text is still read, so the decisions that only mention it are found too
    assert sorted(ids(tags="text:huruglica")) == [11, 12, 13]
    assert sorted(ids(tags="text:huruglica", court="FC")) == [11, 12]
    asked = len(site.asked)
    assert sorted(ids(tags="text:polygraph", court="RPD")) == []  # other courts: the database filters, given the same decisions
    assert any("text_word_0" in sql for sql in site.asked[asked:])
    choices = analytics_service.fetch_analytics_search_cases(site, choices_of="tag", choices_like="polygraph")["choices"]
    assert choices[-1]["value"] == "text:polygraph" and choices[-1]["count"] == 2
