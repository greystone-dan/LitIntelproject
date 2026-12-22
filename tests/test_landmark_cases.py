"""Pages for often-cited cases the library does not hold: the list, matching a search, the page and who may open it."""

import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import cited_case_routes, landmark_cases, site_view
from backend.database import get_db
from backend.pages.cited_case import canlii_url, cited_case_html

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_landmark_cases  # noqa: E402

CEPEDA = "cepeda-gutierrez-1998"


@pytest.fixture(autouse=True)
def _no_stored_answers():
    for cache in (landmark_cases._mentions_cache, landmark_cases._citing_cache):
        cache.clear()
    yield
    for cache in (landmark_cases._mentions_cache, landmark_cases._citing_cache):
        cache.clear()


def _citing(case_id, year=2020, court="FC", result="won", mentions=1):
    return {
        "case_id": case_id, "title": f"Party {case_id} v. Canada", "citation": f"{year} FC {case_id}", "court": court, "date": dt.date(year, 1, 1), "year": year,
        "result": result, "mentions": mentions, "version_id": case_id, "paragraph_index": 4, "citation_text": "Cepeda-Gutierrez at para 17",
    }


class _Paragraphs:
    """Answers the one query the page makes itself: the text of the paragraphs shown."""

    def execute(self, _sql, params):
        rows = [
            {"version_id": v, "paragraph_index": i, "number": 12, "text": "[12] The officer <b>ignored</b> it: Cepeda-Gutierrez at para 17. That is so."}
            for v, i in zip(params["versions"], params["indexes"], strict=True)
        ]
        return type("Result", (), {"mappings": lambda self: rows})()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ILIT_READ_V3", "1")
    rows = [_citing(1, 2021), _citing(2, 2020, result="lost", mentions=5), _citing(3, 2019, court="FCA", result=None)] + [_citing(n, 2015) for n in range(10, 40)]
    monkeypatch.setattr(landmark_cases, "_citing", lambda db, slug: rows if slug == CEPEDA else [])
    monkeypatch.setattr(landmark_cases, "citing_counts", lambda db: {c["slug"]: 33 if c["slug"] == CEPEDA else 0 if c["slug"] == "aguebor-1993" else 7 for c in landmark_cases.cases()})
    app = FastAPI()
    app.include_router(cited_case_routes.router)
    app.dependency_overrides[get_db] = lambda: _Paragraphs()
    return TestClient(app)


def test_the_list_names_each_case_once_and_no_printed_form_twice():
    cases = landmark_cases.cases()
    keys = [key for case in cases for key in case["keys"]]
    assert len(cases) > 300 and len({c["slug"] for c in cases}) == len(cases) and len(set(keys)) == len(keys)
    assert all(re.fullmatch(r"[a-z0-9-]+", c["slug"]) and c["name"] and c["citations"] and c["keys"] and c["court"] in ("FC", "FCA", None) for c in cases)
    # "1 FC 53" or "1998 FC 53" has lost its volume or year and could be several cases
    assert not [key for key in keys if re.match(r"^(?:\d{1,3}|19\d\d) (?:FC|CF|FCR|RCF) \d+$", key)]


def test_a_citation_names_its_case_from_the_stored_identifiers():
    assert landmark_cases.named_by(["1998 FCJ 1425"])["slug"] == CEPEDA
    assert landmark_cases.named_by(["157 FTR 35", "1998 CANLII 8667"])["slug"] == CEPEDA
    assert landmark_cases.named_by(["2019 SCC 65"]) is None and landmark_cases.named_by(None) is None
    assert landmark_cases.named_by(["1998 CANLII 8667", "160 NR 315"]) is None  # two different cases: no guess


@pytest.mark.parametrize("query", ["cepeda", "Cepeda-Gutierrez", "cepeda gutierrez v canada", "1998 CanLII 8667", "[1998] F.C.J. No. 1425", "157 F.T.R. 35", "Cepeda-Gutierrez v. Canada, [1998] F.C.J. No. 1425 (T.D.)"])
def test_a_search_finds_the_case_by_name_or_citation(client, query):
    assert [c["slug"] for c in client.get("/api/landmark-cases", params={"q": query}).json()["results"]] == [CEPEDA]


@pytest.mark.parametrize("query", ["", "v", "canada", "minister v canada", "procedural fairness", "Vavilov", "gutierrez officer ignored evidence", "157"])
def test_other_searches_get_no_line(client, query):
    assert client.get("/api/landmark-cases", params={"q": query}).json() == {"results": []}


def test_the_page_shows_the_paragraph_with_the_citation_marked_and_escapes_it(client):
    html = client.get(f"/cited-case/{CEPEDA}").text
    assert "Cited by 33 decisions" in html and "does not hold the text of this decision" in html
    assert "<b>Paragraph 12</b> The officer &lt;b&gt;ignored&lt;/b&gt; it: <mark>Cepeda-Gutierrez at para 17</mark>. That is so." in html
    assert 'href="/data-explorer?tab=search&amp;case_id=1&amp;paragraph=12"' in html
    assert "https://www.canlii.org/en/ca/fct/doc/1998/1998canlii8667/1998canlii8667.html" in html
    assert "Page 1 of 2" in html and html.count('<article class="row">') == 20


def test_filters_sorting_and_pages(client):
    def shown(**params):
        return re.findall(r"case_id=(\d+)", client.get(f"/cited-case/{CEPEDA}", params=params).text)

    assert shown(court="FCA") == ["3"] and shown(result="lost") == ["2"] and shown(result="unknown") == ["3"] and shown(year=2021) == ["1"]
    assert shown(sort="mentions")[0] == "2" and shown(sort="oldest")[-1] != "1" and len(shown(page=2)) == 13
    assert len(shown(page=99)) == 13  # past the end: the last page
    assert shown(court="<script>", result="x", sort="y") == shown()  # an unknown choice is ignored
    assert "No decision matches" in client.get(f"/cited-case/{CEPEDA}", params={"court": "SCC"}).text
    assert "year=2021" in client.get(f"/cited-case/{CEPEDA}", params={"court": "FC"}).text


def test_a_name_with_markup_is_escaped():
    case = {"slug": "x", "name": "A <i>v.</i> B", "short": "A", "year": None, "court": None, "citations": ['1 "FTR" 2'], "cited_by": 0, "url": "/cited-case/x"}
    data = {"case": case, "mentions": 0, "results": {"won": 0}, "years": [], "courts": [], "total": 0, "page": 1, "pages": 1, "rows": []}
    html = cited_case_html({**data, "filters": {"court": "", "result": "", "year": None, "sort": "newest"}})
    assert "<i>v.</i>" not in html and "A &lt;i&gt;v.&lt;/i&gt; B" in html and canlii_url(case) is None


def test_the_list_page_and_unknown_cases(client):
    html = client.get("/cited-case").text
    assert f"/cited-case/{CEPEDA}" in html and "aguebor-1993" not in html  # a case nobody cites any more is left out
    assert client.get("/cited-case/not-a-case").status_code == 404


def test_without_v3_data_there_are_no_pages(client, monkeypatch):
    monkeypatch.setenv("ILIT_READ_V3", "0")
    assert {client.get(path).status_code for path in ("/cited-case", f"/cited-case/{CEPEDA}", "/api/landmark-cases?q=cepeda")} == {404}


def test_visitors_may_open_the_pages(monkeypatch):
    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    monkeypatch.setenv("ILIT_RESEARCH_DEMO", "1")
    assert not any(site_view.is_demo_closed(path) for path in ("/cited-case", f"/cited-case/{CEPEDA}", "/api/landmark-cases"))


def test_a_long_paragraph_is_cut_around_the_citation():
    before, cited, after = landmark_cases._around("[7] " + "early words " * 200 + "see Cepeda at 17 " + "later words " * 200, "Cepeda  at 17")
    assert cited == "Cepeda at 17" and before.startswith("… ") and before.endswith("see ") and after.endswith(" …")
    assert len(before) + len(cited) + len(after) <= landmark_cases._LONGEST_TEXT + 10
    text, cited, _ = landmark_cases._around("word " * 400, "not in it")
    assert cited == "" and text.endswith(" …") and len(text) <= landmark_cases._LONGEST_TEXT + 2


def test_an_empty_answer_is_asked_again():
    cache, answers = landmark_cases._Cache(), iter([{}, {"a": 1}, {"b": 2}])
    assert [cache.get("x", lambda: next(answers)) for _ in range(3)] == [{}, {"a": 1}, {"a": 1}]


def test_the_builder_groups_the_printings_of_one_case_and_leaves_linked_cases_out():
    def row(case_id, identifiers, name, target=None, reason="gap_pre2001_fc_fca"):
        return json.dumps({"case_id": case_id, "kind": "case", "identifiers": identifiers, "case_name": name, "citation_text": f"{name} (F.C.A.)", "target": target, "reason": None if target else reason})

    lines = [row(n, ["1993 FCJ 732", "160 NR 315"], "Aguebor v. Canada") for n in range(4)]
    lines += [row(10 + n, ["160 NR 315"], "Aguebor v. Canada (MEI)") for n in range(3)] + [row(20 + n, ["1993 ACF 732"], "Aguebor c. Canada") for n in range(2)]
    lines += [row(30 + n, ["2008 SCC 9"], "Dunsmuir v. New Brunswick", target=5) for n in range(9)]
    lines += [row(40 + n, ["1999 ONCA 12"], "R. v. Smith", reason="gap_other_court") for n in range(9)]
    (case,) = build_landmark_cases.build(lines, 5)
    assert (case["short"], case["year"], case["court"], case["citing_when_built"]) == ("Aguebor", 1993, "FCA", 9)
    assert case["keys"] == ["160 NR 315", "1993 ACF 732", "1993 FCJ 732"] and case["slug"] == "aguebor-1993"


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@needs_node
def test_the_reader_names_such_a_case_even_when_only_its_report_is_printed(tmp_path):
    from test_reader_wave2_page import _run

    out = _run(
        tmp_path,
        """
const row=o=>({citation_kind:'neutral',resolution_status:'gap_pre2001_fc_fca',target_case_id:null,citation_text:'',normalized_citation:'',...o});
const mark={landmark_slug:'cepeda-gutierrez-1998',landmark_title:'Cepeda-Gutierrez v. Canada'};
const groups=sideAuthorityGroups([
 row({id:1,citation_text:'1998 CanLII 8667 (CF), [1998] ACF no 1425 (QL) aux para 16–17',...mark}),
 row({id:2,citation_kind:'case_short',citation_text:'Cepeda-Gutierrez',pinpoint:'para 17',...mark}),
 row({id:3,citation_kind:'neutral',resolution_status:'other_reporter',citation_text:'(1989), 99 NR 168 (CAF)'}),
]);
console.log(JSON.stringify(groups.map(g=>[g.label,g.landmark,g.caseId,g.rows.length])));
""",
    )
    assert out == [["Cepeda-Gutierrez v. Canada", "cepeda-gutierrez-1998", None, 2]]


@needs_node
def test_paragraph_numbers_are_sorted_and_statute_words_end_at_a_word(tmp_path):
    js = (ROOT / "backend" / "pages" / "reader_v6.js").read_text(encoding="utf-8")
    pins = js[js.index("const pins=g=>") : js.index("\n", js.index("const pins=g=>"))]
    parts = js[js.index("const lawParts=g=>") : js.index("/* \"para. 15")]
    path = tmp_path / "words.js"
    path.write_text(
        pins + "\n" + parts + """
const p=(...x)=>pins({paras:new Set(x)}),s=t=>lawParts({title:'',sections:[{rows:[{citation_text:t}]}]});
console.log(JSON.stringify([p('paras 10, 25, 99','paras 127–128','para 15, 103 and 127'),p('para 9'),p('para 12-14'),p('p. 210','para 3'),p('paras 7, 6, 5, 4, 3, 2, 1'),p(),
 s("Règlement sur l'immigration et la protection des réfugiés"),s('Convention Refugees Abroad Class'),s('x'.repeat(50))]));""",
        encoding="utf-8",
    )
    out = json.loads(subprocess.run(["node", str(path)], capture_output=True, text=True, check=True).stdout)
    assert out[:6] == ["paras 10, 15, 25, 99, 103, 127 and 1 more", "para 9", "paras 12-14", "p. 210, para 3", "paras 1, 2, 3, 4, 5, 6 and 1 more", ""]
    assert out[6:] == ["Règlement sur l'immigration et la …", "Convention Refugees Abroad Class", "x" * 50]
