"""Reader outline: the decision's own printed headings, guessed sections only when it prints fewer than three."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

READER_JS = Path("backend/pages/reader_v6.js").read_text(encoding="utf-8")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _run(tmp_path, body: str):
	def grab(name: str) -> str:
		i = READER_JS.index(f" function {name}(")
		return READER_JS[i : READER_JS.index("\n", i)]

	script = "\n".join(grab(n) for n in ("printedOutline", "withParaEnds", "outlineRows", "headings", "outlineCount")) + "\n" + body
	path = tmp_path / "outline.js"
	path.write_text(script, encoding="utf-8")
	return json.loads(subprocess.run(["node", str(path)], capture_output=True, text=True, check=True).stdout)


BODY = """
const text='I. Background\\n[1] Facts.\\nII. Analysis\\n[2] Law.\\nA. Standard\\n[3] More.\\n';
const at=s=>text.indexOf(s);
const blocks=[
 {type:'heading',start:at('I. Background'),end:at('I. Background')+13,level:1},
 {type:'para',start:at('[1]'),end:at('[1]')+10,num:1},
 {type:'heading',start:at('II. Analysis'),end:at('II. Analysis')+12,level:1},
 {type:'para',start:at('[2]'),end:at('[2]')+8,num:2},
 {type:'heading',start:at('A. Standard'),end:at('A. Standard')+11,level:2},
 {type:'para',start:at('[3]'),end:at('[3]')+9,num:3},
];
const guessed=[{title:'Background',role:'facts',start:0,para:1,level:1},{title:'Credibility',role:'analysis',start:at('[3]'),para:3,level:2}];
const mk=(b,st)=>({item:{full_text:text},readerData:{format_blocks:b,structure_outline:st}});
"""


@needs_node
def test_outline_lists_the_printed_headings_and_drops_the_guessed_sections(tmp_path):
	out = _run(tmp_path, BODY + "const rows=outlineRows(mk(blocks,guessed));console.log(JSON.stringify({t:rows.map(r=>r.title),c:outlineCount(rows),p:rows.map(r=>r.para)}));")
	assert out["t"] == ["I. Background", "II. Analysis", "A. Standard"]
	assert out["p"] == [1, 2, 3]
	assert out["c"] == "3 printed headings"


@needs_node
def test_outline_keeps_the_guessed_sections_when_fewer_than_three_headings_are_printed(tmp_path):
	out = _run(tmp_path, BODY + "const rows=outlineRows(mk(blocks.slice(0,4),guessed));console.log(JSON.stringify(rows.map(r=>r.title)));")
	assert "Background" in out and "Credibility" in out


def test_printed_outline_rows_do_not_say_inferred():
	# rows of the guessed outline carry printed:false and show "inferred"; printed rows set printed:true
	assert "keep.map(h=>({...h,printed:true}))" in READER_JS


@needs_node
def test_a_split_decision_gets_a_divider_before_the_first_heading_of_each_opinion(tmp_path):
	def grab(name: str) -> str:
		i = READER_JS.index(f" function {name}(")
		return READER_JS[i : READER_JS.index("\n", i)]

	script = "const E=v=>String(v);\n" + grab("outlineDivider") + """
const rows=[{title:'Background',para:1},{title:'Analysis',para:20},{title:'The following are the reasons delivered by',para:69},{title:'I',para:139},{title:'II',para:143}];
const d={readerData:{opinion_parts:[{kind:'majority',label:'Reasons for Judgment',start:1,end:68},{kind:'concurring',label:'Reasons Concurring in the Result',start:69,end:138},{kind:'dissenting',label:'Dissenting Reasons',start:139,end:161}]}};
console.log(JSON.stringify(rows.map((r,i)=>outlineDivider(rows,i,d))));
console.log(JSON.stringify(outlineDivider(rows,0,{readerData:{}})));
"""
	path = tmp_path / "div.js"
	path.write_text(script, encoding="utf-8")
	lines = subprocess.run(["node", str(path)], capture_output=True, text=True, check=True).stdout.splitlines()
	out = json.loads(lines[0])
	assert "Reasons for Judgment" in out[0] and "paras. 1–68" in out[0]
	assert out[1] == ""  # inside the majority part, no second divider
	assert "Reasons Concurring in the Result" in out[2]
	assert "Dissenting Reasons" in out[3] and "paras. 139–161" in out[3]
	assert out[4] == ""
	assert json.loads(lines[1]) == ""  # a single opinion has no dividers


def test_outline_rows_are_preceded_by_their_opinion_divider():
	assert "outlineDivider(outl,i,d)" in READER_JS
