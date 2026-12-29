"""Formatted reader redesign (left panel, title card, click cards, in-text search)."""
from pathlib import Path

from backend.pages.data_explorer import data_explorer_page_html

PAGES = Path(__file__).resolve().parents[1] / "backend" / "pages"


def test_reader_v6_assets_are_injected_before_phone_layout():
    html = data_explorer_page_html()
    css = (PAGES / "reader_v6.css").read_text(encoding="utf-8")
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    assert css in html and js in html
    assert html.index(css) < html.index((PAGES / "mobile_layout.css").read_text(encoding="utf-8"))


def test_reader_v6_panel_has_three_tabs_and_search():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    assert "[['about','About'],['auth','Authorities'],['intel','Intelligence']]" in js
    assert "Search this decision" in js
    assert "Double-click" in js


def test_reader_v6_makes_no_model_calls_on_user_text():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    for forbidden in ("semantic", "/rag", "openai", "ollama", "embedding"):
        assert forbidden not in js.lower()


def test_reader_v6_css_is_desktop_scoped_and_hides_old_controls():
    css = (PAGES / "reader_v6.css").read_text(encoding="utf-8")
    assert "@media(min-width:761px)" in css
    assert '[data-reader-splitter="linked"]' in css
    assert ".reader-evidence-bar>.reader-evidence-toggle{display:none" in css


def test_reader_v6_layer_toggles_beat_the_reader_highlight_rules():
    css = (PAGES / "reader_v6.css").read_text(encoding="utf-8")
    # The base highlight rules are keyed on #decisionBody with !important, so the hide rules need the id too.
    for rule in ("#decisionBody.hide-cites .citation-link", "#decisionBody.hide-laws mark.chunk-statute", "#decisionBody.hide-tags mark.tag-highlight"):
        assert rule in css


def test_reader_v6_side_panel_changes():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    assert "['intel','Citation intelligence']" in js
    assert "Judges who cite it most" not in js and "judges?limit" not in js
    assert "Open full citation intelligence" in js and 'target="_blank"' in js
    # Outline is a button that expands the list and carries the Coming soon tape.
    assert "data-v6-outl-toggle" in js and "COMING SOON" in js
    # Each authority shows its actions up front, with previous and next arrows on Find.
    assert 'data-v6-dir="-1"' in js and 'data-v6-dir="1"' in js
    assert 'aria-label="Citation intelligence"' in js and "Open the full case in a new tab" in js
    # Full FC activity opens in a new window.
    assert "Full FC activity ↗" in js and 'target="_blank" rel="noopener">Full FC activity' in js


def test_reader_v6_citation_cards_have_an_i_button_and_statutes_say_coming_soon():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    assert 'data-v6-i="case"' in js and 'data-v6-i="stat"' in js and "v6-pinbtn" in js
    assert "function statuteHtml" in js and "Coming soon." in js
    assert "if(body.classList.contains('hide-'" in js  # a hidden layer does not open cards


def test_reader_v6_discussion_units_section_is_experimental_and_data_only():
    import json
    import re
    import shutil
    import subprocess

    import pytest

    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    css = (PAGES / "reader_v6.css").read_text(encoding="utf-8")
    assert "body:not(.reader-experimental) .v6-exp{display:none!important}" in css
    assert "data-v6-units-toggle" in js and "unitsSectionHtml(d)" in js
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    snippet = re.search(r"/\* unit-rows:start \*/(.*?)/\* unit-rows:end \*/", js, re.S).group(1)
    data = {
        "chunks": [{"text": "Header"}, {"text": "[1] Overview."}, {"text": "[2] The applicant argues."}, {"text": "[3] I find."}],
        "format_blocks": [{"type": "para", "num": 2, "start": 40}, {"type": "para", "num": 3, "start": 70}],
        "evidence_summary": {
            "role_note": "R", "party_note": "P",
            "units": [
                {"unit_index": 1, "start_paragraph": 2, "end_paragraph": 3, "role": "analysis",
                 "party_arguments": [{"paragraph_index": 2, "party": "applicant"}]},
                {"unit_index": 2, "start_paragraph": 0, "end_paragraph": 0},  # no printed number: still listed
            ],
        },
    }
    probe = snippet + "\nconsole.log(JSON.stringify([unitOutlineRows(JSON.parse(process.argv[1])), unitOutlineRows(null)]));"
    out = subprocess.run([node, "-e", probe, json.dumps(data)], capture_output=True, text=True, check=True).stdout
    with_units, empty = json.loads(out)
    assert with_units["rows"] == [{
        "index": 1, "first": 2, "last": 3, "start": 40, "role": "analysis", "roleName": "Analysis",
        "parties": [{"party": "applicant", "label": "Applicant", "nums": [2]}],
    }, {
        "index": 2, "first": None, "last": None, "start": None, "role": None, "roleName": "", "parties": [],
    }]
    assert with_units["roleNote"] == "R" and with_units["partyNote"] == "P"
    assert empty == {"rows": [], "roleNote": "", "partyNote": ""}


def test_reader_v6_units_use_the_servers_printed_numbers_when_present():
    import json
    import re
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    snippet = re.search(r"/\* unit-rows:start \*/(.*?)/\* unit-rows:end \*/", js, re.S).group(1)
    data = {
        "chunks": [{"text": "[1] One big chunk of many paragraphs."}],
        "format_blocks": [{"type": "para", "num": 88, "start": 500}],
        "evidence_summary": {"units": [{
            "unit_index": 3, "start_paragraph": 0, "end_paragraph": 0, "start_number": 88, "end_number": 95,
            "party_arguments": [{"paragraph_index": 0, "paragraph_number": 90, "party": "respondent"}],
        }]},
    }
    probe = snippet + "\nconsole.log(JSON.stringify(unitOutlineRows(JSON.parse(process.argv[1])).rows));"
    rows = json.loads(subprocess.run([node, "-e", probe, json.dumps(data)], capture_output=True, text=True, check=True).stdout)
    assert rows[0]["first"] == 88 and rows[0]["last"] == 95 and rows[0]["start"] == 500
    assert rows[0]["parties"] == [{"party": "respondent", "label": "Respondent", "nums": [90]}]
    # FC history only exists for IMM dockets, so FCA (A-...) cases get no FC activity link.
    assert js.count("/^IMM-[0-9]{1,6}-[0-9]{2,4}$/i.test(docket)") == 1


def test_reader_v6_theme_a_header_about_and_citation_card():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    css = (PAGES / "reader_v6.css").read_text(encoding="utf-8")
    # The header card keeps the ids the site tour points at, and Copy citation / Case source moved into About.
    assert 'id="v6SaveWb"' in js and "v6-facts-strip" in js and 'data-v6-go="judge"' in js
    assert "data-v6-copy>Copy citation" in js and "Case source ↗" in js
    # The outcome row no longer has a Go to Disposition button; the About tab has the new sections.
    assert "Go to ${" not in js and "Go to Disposition" not in js
    assert "Key facts" in js and "In the library" in js and "Decision maker" in js
    # Citation cards are as wide as the text and show six lines before scrolling.
    assert ".v6-card2{margin:2px 0 16px 0;max-width:none" in css
    # Six lines exactly: 16px type at 1.55 line height, box height 6 x 1.55em, no vertical padding on the scroll box.
    rule = css[css.rindex(".v6-card2 .v6-cscroll{"):]
    rule = rule[:rule.index("}")]
    assert "font-size:16px" in rule and "line-height:1.55" in rule and "max-height:calc(1.55em*6)" in rule
    assert "padding-top" not in rule and "padding-bottom" not in rule and "padding:" not in rule.replace("padding-right", "")


def test_reader_v6_citation_intelligence_shows_how_the_case_is_cited():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    css = (PAGES / "reader_v6.css").read_text(encoding="utf-8")
    # Which paragraphs citing decisions name, and where in those decisions the citations sit (stored data only).
    assert "/api/citation-intelligence/${caseId}/usage" in js and "data-v6-usage" in js
    assert "Which paragraphs are cited" in js and "Where in a decision it is cited" in js
    # A paragraph opens to its words, where judges cite it, and a jump to it (in this case) or a new tab (another case).
    assert 'data-v6-gopara="${p.number}"' in js and "&paragraph=${p.number}" in js and "jumpToReaderParagraph" in js
    assert "Used more now" in js and "Used less now" in js
    assert ".v6-pp>summary" in css and ".v6-sb{" in css


def test_reader_v6_citation_intelligence_shows_which_side_cites_the_case():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    css = (PAGES / "reader_v6.css").read_text(encoding="utf-8")
    assert "/api/cases-by-side/case/${caseId}" in js and 'data-v6-sides="${caseId}"' in js
    # Nothing is drawn when no judge says who cites it (or the file is missing).
    assert "if(!rows.length)return '';" in js and "Which side cites it, and for what" in js
    assert ".v6-side>summary" in css and ".v6-side-key" in css
