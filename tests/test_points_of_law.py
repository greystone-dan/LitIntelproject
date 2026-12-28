"""Points of law: the words taken from a citing ruling, the file built from them, the search and the pages."""

from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import points_of_law, points_routes
from backend.point_statements import CLEAR, clarity, of_review, said_of
from backend.points_of_law import NOT_REVIEW, REVIEW_BEFORE_VAVILOV, REVIEW_TODAY, Points, ordered
from scripts.build_points_of_law import Case, Citing, about_review, build


def said(body: str, *cites: str, of: int = 0) -> str | None:
    places = [(body.index(c), body.index(c) + len(c)) for c in cites]
    found = said_of(body, places, *places[of])
    return found.text if found else None


@pytest.mark.parametrize(
    "body, cites, text",
    [
        ("[12] Findings of misrepresentation must be made on clear evidence (Xu at para 16).", ["Xu at para 16"], "Findings of misrepresentation must be made on clear evidence."),
        ("[3] It is well established that an officer must consider all of the evidence: Cepeda at para 17. The Applicant disagrees.", ["Cepeda at para 17"], "An officer must consider all of the evidence."),
        ("In Cepeda at para 17, the Court held that an officer need not mention every document.", ["Cepeda at para 17"], "An officer need not mention every document."),
        ("The officer owes no duty to ask for more documents. See Baker v. Canada at para 62.", ["Baker v. Canada at para 62"], "The officer owes no duty to ask for more documents."),
        ("As the Court said in Kanthasamy at para 33:\nChildren will rarely be deserving of any hardship at all.", ["Kanthasamy at para 33"], "Children will rarely be deserving of any hardship at all."),
    ],
)
def test_the_judges_words_are_cut_and_never_reworded(body, cites, text):
    assert said(body, *cites) == text


def test_a_partys_argument_is_marked_and_facts_do_not_pass_for_law():
    body = "The Applicant submits that the officer must hold an interview in every case (Xu at para 16)."
    assert said_of(body, [(body.index("Xu"), body.index(")"))], body.index("Xu"), body.index(")")).party
    assert clarity("An officer must consider the best interests of a child who is directly affected.") == 1
    assert clarity("The Court will therefore grant little weight to the affidavits that must be considered.") < 0.5
    assert clarity("This must be done by the officer before a decision is made on the application.") < 0.5
    assert clarity("It is not open to an officer to ignore evidence that contradicts the finding.") == 1
    assert clarity("An officer must consider the evidence that is before the") == 0


@pytest.mark.parametrize(
    "statement",
    [
        "The applicant, citing, submits that the best interests of the child must be a primary consideration in all decisions.",
        "The Applicants invoke jurisprudence to the effect that testimony cannot be rejected for a lack of corroborative evidence.",
        "Les demandeurs soutiennent que les agents must consider the evidence that is before them.",
        "A number of subsequent cases have addressed this same problem that arises often, including.",
        "Recent jurisprudence, including, states that membership is a question that must be read broadly.",
        "A reviewing court should only intervene where the decision maker ignored key contradictory evidence; see the decision.",
        "What we do not know from [the Officer\u2019s] reasons is why [she] came to that conclusion.",
        "The Officer\u2019s analysis illustrates that they considered the strength of the evidence as to the conditions.",
        "Kaur submits that a high level of procedural fairness is owed to an applicant.",
        "The Brownes next argue the officer must not require an exceptional level of establishment.",
        "The applicant explains that a decision maker can only require corroborating evidence for an independent reason.",
        "The Applicant is inviting this Court to substitute its assessment of the evidence, which is not its proper role.",
        "Officers must consider internationally recognized responsibilities.",
    ],
)
def test_a_partys_voice_an_empty_citation_and_a_fragment_are_never_shown(statement):
    assert clarity(statement) < CLEAR


def test_the_burden_on_a_party_is_still_law():
    assert clarity("The applicant has the burden of establishing a link between the difficulties alleged and the application.") == 1


def test_the_standard_of_review_before_vavilov_is_kept_apart():
    old = "The standard of review of a credibility finding is patent unreasonableness."
    assert of_review(old) and about_review(old, date(2005, 1, 1)) == REVIEW_BEFORE_VAVILOV and about_review(old, date(2020, 1, 1)) == REVIEW_TODAY
    assert about_review("An officer must consider all of the evidence.", date(2005, 1, 1)) == NOT_REVIEW


MISREP = "A finding of misrepresentation must be made on clear and convincing evidence"
CHILD = "The best interests of a child must be well identified and examined with a great deal of attention"


@pytest.fixture
def points(tmp_path, monkeypatch):
    cases = {1: Case("Xu v. Canada", "2011 FC 784", "FC", date(2011, 6, 1)), 2: Case("Kanthasamy v. Canada", "2015 SCC 61", "SCC", date(2015, 12, 10)), 3: Case("Seraj v. Canada", "2016 FC 38", "FC", date(2016, 1, 1))}
    results, rulings = {}, []
    for n in range(40):
        cases[100 + n] = Case(f"Ruling {n} v. Canada <b>", f"2020 FC {n + 1}", "FC", date(2020, 1 + n % 12, 3))
        results[100 + n] = "won" if n % 2 else "lost"
        law, target, paragraph = (MISREP, 1, 16) if n < 12 else (CHILD, 2, 39) if n < 34 else (MISREP, 3, 1)
        if n < 12:
            results[100 + n] = "won"
        body = f"{law} (cited at para {paragraph})."
        at = (body.index("("), len(body) - 1)
        rulings.append(Citing(100 + n, 7, body, [at], [(*at, target, [paragraph])]))
    results.pop(139)
    texts = {(1, 16): f"[16] {MISREP}.", (2, 39): f"[39] {CHILD}.", (3, 1): f"[1] {MISREP}."}
    about = build(cases, rulings, lambda wanted: {k: texts[k] for k in wanted}, results, 40, tmp_path / "points-1.sqlite")
    assert about["points"] == 3 and about["groups"] == 2
    monkeypatch.setenv("ILIT_SEARCH_INDEX_DIR", str(tmp_path))
    points_of_law._loaded.clear()
    yield Points(tmp_path / "points-1.sqlite")
    points_of_law._loaded.clear()


def test_a_search_finds_the_point_once_with_its_counts(points):
    [found] = points.search("misrepresentation evidence")
    assert (found["case_id"], found["paragraph"], found["statement"]) == (1, 16, MISREP + ".")
    assert (found["rulings"], found["won"], found["lost"], found["also"]) == (12, 12, 0, 1) and found["leans"] == "won"
    assert [p["case_id"] for p in points.search("best interests of children")] == [2]
    assert points.search("parking") == [] and points.search("the of") == [] and points.search('"') == []
    both = points.search("must")
    assert [p["case_id"] for p in both] == [2, 1] and [p["case_id"] for p in ordered(both, "recent")] == [2, 1]
    assert [p["case_id"] for p in ordered(both, "government")] == [1] and ordered(both, "individual") == []  # an even split is no lean


def test_the_pages(points):
    app = FastAPI()
    app.include_router(points_routes.router)
    site = TestClient(app)
    front = site.get("/points-of-law").text
    assert MISREP in front and CHILD in front
    assert "No point of law matches" in site.get("/points-of-law", params={"q": "<script>parking"}).text
    page = site.get("/points-of-law/2/39").text
    assert "Government won: 11" in page and "Individual won: 11" in page and "All 11" in page and "/data-explorer?tab=search&amp;case_id=2&amp;paragraph=39" in page
    assert "v. Canada &lt;b&gt;" in page and "v. Canada <b>" not in page
    assert site.get("/points-of-law/2/39?side=won").text.count('<article class="row">') == 11
    assert "Other paragraphs cited for the same point" in site.get("/points-of-law/1/16").text
    assert site.get("/points-of-law/2/40").status_code == 404


def test_without_the_file_the_pages_do_not_exist(monkeypatch, tmp_path):
    monkeypatch.setenv("ILIT_SEARCH_INDEX_DIR", str(tmp_path))
    points_of_law._loaded.clear()
    app = FastAPI()
    app.include_router(points_routes.router)
    assert TestClient(app).get("/points-of-law").status_code == 404


def test_the_line_above_the_search_results_and_the_overturned_warning(points, monkeypatch):
    app = FastAPI()
    app.include_router(points_routes.router)
    site = TestClient(app)
    assert site.get("/api/points-of-law", params={"q": "misrepresentation evidence"}).json() == {"count": 1, "statement": MISREP + ".", "url": "/points-of-law?q=misrepresentation+evidence"}
    assert site.get("/api/points-of-law", params={"q": "parking"}).json() == {"count": 0}
    assert "Overturned on appeal" not in site.get("/points-of-law/1/16").text
    monkeypatch.setattr("backend.pages.points_of_law.note_for_cited", lambda citation: "Overturned on appeal: 2012 FCA 1" if citation == "2011 FC 784" else None)
    assert "Overturned on appeal: 2012 FCA 1" in site.get("/points-of-law/1/16").text
