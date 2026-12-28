"""Points of law: the words taken from a citing ruling, the file built from them, the search and the pages."""

from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import point_statements, points_of_law, points_routes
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


@pytest.mark.parametrize(
    "text",
    [
        "As Justice Annis of this Court put it, an officer must consider the evidence as a whole.",
        "An officer must consider the evidence as a whole, per Annis J.",
        "An officer must consider the evidence as a whole, as highlighted by Evans J.A., dissenting.",
        "An officer must consider the evidence as a whole, per Strayer D.J.",
        "According to the Chief Justice, an officer must consider the evidence as a whole.",
        "As Chief Justice Paul Crampton explained, an officer must consider the evidence as a whole.",
        "The test for adequate state protection was summarized by Justice Yves de Montigny.",
        "My colleagues, justices Simon Fothergill and Nicholas McHaffie, have found that an officer must consider the evidence.",
        "My colleague Luc Martineau emphasized the mandate of an officer who must consider the evidence.",
        "Comme le souligne le juge Gascon, la preuve est suffisante.",
        "Il est utile de rappeler les remarques de la juge l\u2019Heureux-Dub\u00e9.",
        "An applicant may qualify for protection under section 97 of the Act: see (Gleason)",
        "Ahmed and McHaffie, credibility determinations are part of the fact-finding process.",
    ],
)
def test_words_that_name_a_judge_are_never_shown_beside_who_won(text):
    assert point_statements.clarity(text) == 0
    assert not point_statements.reads_whole(text)


@pytest.mark.parametrize(
    "text",
    [
        # the Reviewer's rows 12, 40, 8, 10 of the build of December 28, 2026, and others of their kind
        "The Court in remarked that the Board need not look to general country condition evidence in every case.",
        "Garcia noted the dismissal of the charges and cited this Court\u2019s decision in for the principle that dismissal of charges is evidence.",
        "The question is whether \u201cthe Court\u2019s fact-finding function [has] been prejudiced\u201d by this failure.",
        "And all establish that basing a decision on irrelevant considerations is a reviewable error.",
        "The test is the one clearly set out in v. (Minister of Citizenship and Immigration)",
        "When it is not, the jurisdiction over the request for an extension of time falls to the application judge.",
    ],
)
def test_a_damaged_or_dangling_sentence_is_not_a_statement(text):
    assert point_statements.clarity(text) == 0


@pytest.mark.parametrize(
    "text",
    [
        "It is not the role of this Court to reweigh the evidence that was before the officer.",
        "South Korea is a functioning democracy and as such it is presumed to be capable of protecting its citizens.",
        "Some form of corroboration or independent proof will be required to offset a negative conclusion on credibility.",
        "Normally, applications cannot be made under paragraph 117(1)(h) when another sponsorship is possible.",
        "When it comes to admitting new evidence, there are explicit conditions in subsection 110(4) of the IRPA that must be met.",
        "The Department of Justice Canada must disclose the documents on which an officer relied.",
        "Member States must interpret the Convention in good faith and in light of its purpose.",
    ],
)
def test_law_that_only_looks_like_those_is_kept(text):
    assert point_statements.clarity(text) >= point_statements.CLEAR


def test_a_wording_that_names_the_person_before_the_court():
    title = "Musiker v. Canada (Minister of Citizenship and Immigration)"
    assert point_statements.names_in(title) == {"Musiker"}
    assert point_statements.names_in("Canada (Citizenship and Immigration) v. Kaur") == {"Kaur"}
    assert point_statements.names_in("Canadian Council for Refugees v. Canada (Citizenship and Immigration)") == set()
    assert point_statements.names_someone("Musiker accepts that there is no obligation to raise concerns.", {"Musiker"})
    assert point_statements.names_someone("James\u2019 failure to avail herself of state protection was inconsistent with her obligation.", set())  # the Reviewer's row 27
    assert point_statements.names_someone("The fact that authorities might suspect that A44 has information is not a nexus.", set())
    assert not point_statements.names_someone("An officer must consider the evidence as a whole.", {"Musiker"})
