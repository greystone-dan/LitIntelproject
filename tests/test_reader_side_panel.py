"""Reader side panel (Overview, Authorities, Cited by) and the folded court record."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGES = Path(__file__).resolve().parents[1] / "backend" / "pages"
JS = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
CSS = (PAGES / "reader_v6.css").read_text(encoding="utf-8")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _function(name: str) -> str:
    start = JS.index(f" function {name}(")
    following = re.compile(r"\n (?:function |const |let |/\*|\(function)").search(JS, start + 1)
    return JS[start : following.start()]


def _line(prefix: str) -> str:
    start = JS.index(prefix)
    return JS[start : JS.index("\n", start)]


def _run(tmp_path, script: str):
    path = tmp_path / "panel.js"
    path.write_text(script, encoding="utf-8")
    return json.loads(subprocess.run(["node", str(path)], capture_output=True, text=True, check=True).stdout)


FAKE_KIDS = """
const kid=(cls,para)=>({cls,dataset:para==null?{}:{para:String(para)},matches:sel=>sel.split(',').includes('.'+cls)});
const end=list=>recordEnd(list.map(x=>Array.isArray(x)?kid(...x):kid(x)));
"""


@needs_node
def test_the_fold_stops_at_paragraph_one_and_keeps_the_heading_above_it(tmp_path):
    out = _run(tmp_path, _line(" const FRONT=") + "\n" + _function("recordEnd") + FAKE_KIDS + """
console.log(JSON.stringify([
 end(['fmt-courtline','fmt-caption','fmt-text','fmt-quote','fmt-heading',['fmt-para',1],['fmt-para',2]]),
 end(['fmt-caption','fmt-heading','fmt-heading',['fmt-para',1]]),
 end([['fmt-para',1],'fmt-heading',['fmt-para',2]]),
]));""")
    assert out == [4, 1, 0]


@needs_node
def test_a_decision_that_does_not_start_at_paragraph_one_never_folds_its_text(tmp_path):
    out = _run(tmp_path, _line(" const FRONT=") + "\n" + _function("recordEnd") + FAKE_KIDS + """
console.log(JSON.stringify([
 end(['fmt-courtline','fmt-caption','fmt-text','fmt-text',['fmt-para',5]]),
 end(['fmt-caption','fmt-role','fmt-text','fmt-text']),
 end(['fmt-text','fmt-caption',['fmt-para',2]]),
 end(['fmt-caption','fmt-role']),
]));""")
    # Only the caption lines at the very top fold; the first line of ordinary text stops the fold, and an all-caption page folds nothing.
    assert out == [2, 2, 0, 0]


@needs_node
def test_the_decision_itself_is_not_listed_as_one_of_its_authorities(tmp_path):
    out = _run(tmp_path, "const sideAuthorityGroups=x=>x;\n" + _line(" const caseGroups=").strip() + """
console.log(JSON.stringify(caseGroups({item:{id:7},citations:[{caseId:'7',label:'Kaur'},{caseId:9,label:'Vavilov'},{caseId:null,label:'Rowntree'}]}).map(g=>g.label)));""")
    assert out == ["Vavilov", "Rowntree"]


@needs_node
def test_year_bars_have_no_gaps_and_nothing_before_the_decision(tmp_path):
    out = _run(tmp_path, "const N=v=>String(v);\n" + _function("yearBars") + """
const years=(rows,from)=>[...yearBars(rows,'n',from,'decisions').matchAll(/title="(\\d{4}): (\\d+)/g)].map(m=>[+m[1],+m[2]]);
console.log(JSON.stringify([years([{year:2011,n:1},{year:2020,n:4},{year:2023,n:2}],2019),years([{year:2015,n:3}],1990),yearBars([{year:2011,n:1}],'n',2019,'decisions')]));""")
    assert out[0] == [[2019, 0], [2020, 4], [2021, 0], [2022, 0], [2023, 2]]
    assert out[1] == [[2015, 3]]
    assert out[2] == ""


@needs_node
def test_outline_titles_lose_their_numbering_but_not_their_words(tmp_path):
    titles = ["I. Background", "A. The Standard of Review", "3. Analysis", "(a) First issue", "A Reasonable Decision", "Issues", "IV. A. Costs"]
    out = _run(tmp_path, _line(" const outlineTitle=").strip() + f"\nconsole.log(JSON.stringify({json.dumps(titles)}.map(outlineTitle)));")
    assert out[:6] == ["Background", "The Standard of Review", "Analysis", "First issue", "A Reasonable Decision", "Issues"]


def test_only_citations_are_highlighted_until_a_reader_chooses_more():
    assert "let on={cites:true,laws:false,tags:false}" in JS
    # What a reader asked for from the panel shows even while its highlight is switched off.
    for rule in (".citation-link:not(.v6-found)", "mark.chunk-statute:not(.v6-found)", "mark.tag-highlight:not(.v6-found)"):
        assert rule in CSS
    assert "classList.add('v6-found')" in JS


def test_panel_text_is_never_smaller_than_14px():
    sizes = [float(size) for size in re.findall(r"font(?:-size)?:[^;}]*?(\d+(?:\.\d+)?)px", CSS)]
    assert sizes and min(sizes) >= 14
