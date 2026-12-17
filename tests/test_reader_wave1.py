"""Reader page fixes from the 12-17 round 2 review (wave 1): chips, statute counts, line breaks, labels, brackets."""

import ast
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path("backend/pages/data_explorer.py").read_text(encoding="utf-8")
READER_JS = Path("backend/pages/reader_v6.js").read_text(encoding="utf-8")


def _page_script() -> str:
	for node in ast.walk(ast.parse(SOURCE)):
		if isinstance(node, ast.Constant) and isinstance(node.value, str) and "function highlightedDecision(" in node.value:
			return node.value
	raise AssertionError("page script not found")


def test_render_panel_redraws_the_chips_so_a_panel_click_cannot_change_the_numbers():
	start = READER_JS.index("function renderPanel(){")
	end = READER_JS.index("renderReaderSidebar=", start)
	assert "syncChips();" in READER_JS[start:end]


def test_statute_rows_already_in_the_reader_data_are_not_added_a_second_time():
	assert "row.provenance!=='statute_references'&&!['statute','instrument'].includes(row.citation_kind)" in SOURCE


def test_gap_labels_replace_not_matched_for_rows_the_store_calls_not_held():
	assert "gap_pre2001_fc_fca:'Not in the library" in READER_JS
	assert "gapLabel(g))" in READER_JS


def test_closing_judgment_line_keeps_the_case_of_the_decision():
	assert ".fmt-h1.fmt-keepcase{text-transform:none" in SOURCE
	assert "fmt-keepcase" in SOURCE


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_highlighted_decision_line_breaks_brackets_and_bare_place_names(tmp_path):
	page = _page_script()
	start = page.index("function highlightedDecision(")
	end = page.index("\nfunction ", start + 10)
	script = (
		"const document={querySelector:()=>null};const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;');\n"
		+ page[start:end]
		+ """
const NL=String.fromCharCode(10);
const out=[];
const t1='Subsections 75 and section 78,'+NL+'(i) of the Regulations';
out.push(highlightedDecision(t1,[{id:1,citation_kind:'statute',offset_start:t1.indexOf('section 78'),offset_end:t1.indexOf('(i)')+3,citation_text:'x'}]));
const t2='see Dunsmuir, above) and England in 1900.';
out.push(highlightedDecision(t2,[{id:2,citation_kind:'case',offset_start:4,offset_end:t2.indexOf(')')+1,citation_text:'x'},{id:3,citation_kind:'case',offset_start:t2.indexOf('England'),offset_end:t2.indexOf('England')+7,resolution_status:'other_reporter',citation_text:'England'}]));
const t3='(Vavilov at para 23) ';
out.push(highlightedDecision(t3,[{id:4,citation_kind:'case',offset_start:0,offset_end:t3.length,citation_text:'x'}]));
const t4='Foo v. Bar'+NL+'Baz Ltd.';
out.push(highlightedDecision(t4,[{id:5,citation_kind:'case',offset_start:0,offset_end:t4.length,citation_text:'x'}]));
console.log(JSON.stringify(out));
"""
	)
	path = tmp_path / "check.js"
	path.write_text(script, encoding="utf-8")
	import json

	result = subprocess.run(["node", str(path)], capture_output=True, text=True, check=True)
	t1, t2, t3, t4 = json.loads(result.stdout)
	assert ">section 78,</mark>" in t1  # the mark stays on the law, not on the next list label "(i)"
	assert ">Dunsmuir, above</mark>)" in t2  # a stray closing bracket is left outside the mark
	assert "England in 1900" in t2 and "England</mark>" not in t2  # a bare place name is not drawn as a citation
	assert ">Vavilov at para 23</mark>" in t3  # wrapping brackets and the trailing space are left outside
	assert ">Foo v. Bar\nBaz Ltd.</mark>" in t4  # a case citation that continues on the next line is unchanged
