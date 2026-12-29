"""Cases by side: the file is built with its counts, the search finds an issue or a case, and the pages show each side's sentences."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import cases_by_side, side_routes
from backend.cases_by_side import Sides, slug_of
from scripts.build_cases_by_side import build

HEAD = {
    "areas": [
        {"name": "Humanitarian relief", "issues": [{"name": "Best interests of the child", "points": ["Alert and sensitive", "Never argued"]}, {"name": "Too rare", "points": []}]},
        {"name": "How courts review decisions", "issues": [{"name": "Reasonableness or correctness", "points": ["What makes a decision unreasonable"]}]},
    ],
    "cited": [
        {"id": 7, "name": "Baker", "title": "Baker v. Canada (Minister of Citizenship and Immigration)", "citation": "1999 SCC 699", "day": "1999-07-09"},
        {"id": 8, "name": "Légault <b>", "title": "Légault v. Canada <b>", "citation": "2002 FCA 125", "day": "2002-03-28"},
        {"id": 9, "name": "Vavilov", "title": "Canada v. Vavilov", "citation": "2019 SCC 65", "day": "2019-12-19"},
    ],
    "made": "2026-12-29", "newest": "2026-10-02", "decisions_read": 100,
}


def use(issue, point, side, cited, decision, before, release=None, **more):
    return {
        "issue": issue, "point": point, "side": side, "note": "", "cited": cited, "decision": decision, "release": release or decision, "title": f"Decision {decision} v Canada", "citation": f"2020 FC {decision}",
        "paragraph": 12, "day": "2020-05-01", "before": before, "cite": "the case cited", "after": ".", "label": "", "cited_paragraphs": [75], "fit": 1.0, **more,
    }


ENTRIES = [
    use([0, 0], 0, "I", 7, 101, "The applicant argues the officer was not alert and sensitive to the child, citing "),
    use([0, 0], 0, "I", 7, 102, "The applicants rely on the duty to be alive to the interests of the child in ", fit=2.0),
    use([0, 0], 0, "I", 7, 103, "The same words in a second decision released the same day, citing ", release=102),
    use([0, 0], None, "G", 8, 104, "The Minister submits that the child does not decide the case, citing ", note="judge"),
    use([0, 0], 1, "G", 8, 105, "The respondent answers that hardship to a child is usual, citing "),
    use([0, 1], None, "I", 7, 106, "The applicant argues something rare, citing "),
    use([1, 0], 0, "I", 9, 107, "The applicant argues the decision lacks <i>justification</i>, citing "),
    use([1, 0], 0, "G", 9, 108, "The respondent says the reasons are justified, citing "),
    use([1, 0], 0, "G", 8, 109, "The respondent says the court must defer, citing "),
    use([1, 0], 0, "J", 9, 110, "A decision must be justified, transparent and intelligible: ", decisions=40),
]


@pytest.fixture()
def sides(tmp_path, monkeypatch):
    build(HEAD, ENTRIES, tmp_path / "sides-1.sqlite")
    monkeypatch.setenv("ILIT_SEARCH_INDEX_DIR", str(tmp_path))
    cases_by_side._loaded.clear()
    yield Sides(tmp_path / "sides-1.sqlite")
    cases_by_side._loaded.clear()


@pytest.fixture()
def site(sides):
    app = FastAPI()
    app.include_router(side_routes.router)
    return TestClient(app)


def test_the_file_counts_decisions_released_together_once_and_leaves_rare_issues_out(sides):
    assert (sides.about["uses"], sides.about["issues"], sides.about["points"], sides.about["judges"]) == (8, 2, 2, 1)
    child = sides.by_slug["best-interests-of-the-child"]
    assert (child["individual"], child["government"]) == (2, 2)
    data = sides.issue("best-interests-of-the-child")
    assert [p["name"] for p in data["points"]] == ["Alert and sensitive", ""]  # the point argued once stands with the other cases
    [baker] = data["points"][0]["I"]["often"]
    assert baker["decisions"] == 2 and baker["paragraphs"] == [75] and baker["sentences"][0]["decision"] == 102
    assert data["points"][0]["G"]["often"] == data["points"][0]["G"]["once"] == []
    [legault] = data["points"][1]["G"]["often"]
    assert legault["decisions"] == 2 and legault["judge_says_no"] == 1


def test_the_judges_own_citations_stand_apart(sides):
    [point] = sides.issue("reasonableness-or-correctness")["points"]
    assert point["J"][0]["decisions"] == 40 and point["I"]["decisions"] == 1 and point["G"]["decisions"] == 2
    assert [c["individual"] + c["government"] for c in sides.cases("vavilov")] == [2]


def test_the_search_finds_an_issue_by_its_name_or_its_sentences_and_a_case_by_its_name(sides):
    assert [i["name"] for i in sides.search("interests of the child")][0] == "Best interests of the child"
    assert [i["name"] for i in sides.search("justification")] == ["Reasonableness or correctness"]
    assert sides.search("parking") == sides.search("the of") == sides.search('"') == []
    assert [c["id"] for c in sides.cases("legault")] == [c["id"] for c in sides.cases("2002 fca 125")] == [8]
    assert sides.cases("aker") == [] and sides.cases("ba") == []
    assert sides.answer("Baker")["case"]["id"] == 7 and sides.answer("child")["issue"]["name"] == "Best interests of the child"
    assert sides.answer("justification") is None  # one sentence is too few to name an issue


def test_the_pages(site, monkeypatch):
    front = site.get("/cases-by-side").text
    assert "Best interests of the child" in front and "8 citations from 8 of the 100 decisions" in front and "Too rare" not in front and "released together count once" in front
    assert " AI " not in front  # Daniel, 2026-12-29: the page does not mention it
    assert "No issue or case matches" in site.get("/cases-by-side", params={"q": "<script>parking"}).text
    assert "<script>" not in site.get("/cases-by-side", params={"q": "<script>child"}).text
    page = site.get("/cases-by-side/issue/reasonableness-or-correctness").text
    assert "&lt;i&gt;justification" in page and "<i>justification" not in page and "/data-explorer?tab=search&amp;case_id=107&amp;paragraph=12" in page
    assert "Cases judges cite for this in their own words: Vavilov" in page and "Older than Vavilov" in page and "Cited once (2)" in page
    assert "No plain statement found" in site.get("/cases-by-side/issue/best-interests-of-the-child").text
    case = site.get("/cases-by-side/case/8").text
    assert "How each side uses Légault &lt;b&gt;" in case and "No plain statement found" in case and "The judge said it does not fit in 1 of them." in case
    assert "Overturned" not in case
    monkeypatch.setattr("backend.pages.cases_by_side.note_for_cited", lambda citation: "Overturned on appeal: 2003 FCA 1" if citation == "2002 FCA 125" else None)
    assert site.get("/cases-by-side/case/8").text.count("Overturned on appeal: 2003 FCA 1") == 1
    assert site.get("/cases-by-side/issue/too-rare").status_code == site.get("/cases-by-side/case/12345").status_code == 404


def test_the_line_above_the_search_results_and_the_panel_in_the_reader(site):
    assert site.get("/api/cases-by-side", params={"q": "Baker"}).json() == {"kind": "case", "name": "Baker", "url": "/cases-by-side/case/7"}
    assert site.get("/api/cases-by-side", params={"q": "child"}).json()["url"] == "/cases-by-side/issue/best-interests-of-the-child"
    assert site.get("/api/cases-by-side", params={"q": "parking"}).json() == {"url": ""}
    panel = site.get("/api/cases-by-side/case/7").json()
    assert panel["url"] == "/cases-by-side/case/7" and panel["issues"][0]["individual"] == 2 and panel["issues"][0]["paragraphs"] == [{"number": 75, "decisions": 2}]
    assert site.get("/api/cases-by-side/case/12345").json() == {"issues": [], "more": 0, "url": ""}


def test_without_the_file_the_pages_do_not_exist(monkeypatch, tmp_path):
    monkeypatch.setenv("ILIT_SEARCH_INDEX_DIR", str(tmp_path))
    cases_by_side._loaded.clear()
    app = FastAPI()
    app.include_router(side_routes.router)
    site = TestClient(app)
    assert site.get("/cases-by-side").status_code == 404
    assert site.get("/api/cases-by-side", params={"q": "child"}).json() == {"url": ""}
    assert site.get("/api/cases-by-side/case/7").json()["issues"] == []


def test_a_name_becomes_an_address():
    assert slug_of("Did the person go back to their country's protection?") == "did-the-person-go-back-to-their-countrys-protection"


def test_a_name_shared_by_many_cases_offers_none_of_them(sides, monkeypatch):
    singh = {"id": 1, "name": "Singh", "title": "Singh v. Canada", "citation": "2016 FCA 96", "individual": 30, "government": 3}
    monkeypatch.setattr(sides, "cases", lambda query: [singh, singh | {"id": 2, "individual": 12}])
    assert sides.answer("Singh") is None
    monkeypatch.setattr(sides, "cases", lambda query: [singh, singh | {"id": 2, "individual": 1}])
    assert sides.answer("Singh")["case"]["id"] == 1


def test_the_search_page_asks_for_the_line():
    js = (Path(cases_by_side.__file__).parent / "pages" / "search_v6.js").read_text(encoding="utf-8")
    assert "/api/cases-by-side?q=" in js and " showSides();\n" in js
