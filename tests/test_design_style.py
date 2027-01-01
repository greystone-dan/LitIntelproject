"""The visual style (docs/DESIGN.md): one stylesheet, last before the phone layout, 16px floor, one set of outcome words."""
import re
from pathlib import Path

from backend.pages.data_explorer import data_explorer_page_html
from backend.pages.ilit_style import inject_style, style_css

PAGES = Path(__file__).resolve().parents[1] / "backend" / "pages"
STYLED = [
    "reader_v6.css", "reader_v6.js", "search_v6.css", "search_v6.js", "reader_library.css", "reader_frame.css",
    "reader_positions.css", "explorer_snapshots.css", "explorer_snapshots.js", "home_about_demo.html", "home_about.html",
    "workbench.py", "workbench_library.py", "cited_case.py", "ilit_style.css",
]


def test_style_goes_in_after_the_page_styles_and_before_the_phone_layout():
    html = data_explorer_page_html()
    css = style_css()
    assert css in html
    assert html.index(css) > html.index((PAGES / "reader_v6.css").read_text(encoding="utf-8"))
    assert html.index(css) > html.index((PAGES / "search_v6.css").read_text(encoding="utf-8"))
    assert html.index(css) < html.index((PAGES / "mobile_layout.css").read_text(encoding="utf-8"))


def test_pages_built_from_strings_carry_the_style():
    from backend.pages.workbench import workbench_page_html
    from backend.pages.workbench_library import workbench_library_html

    assert 'id="ilitStyle"' in workbench_page_html()
    assert 'id="ilitStyle"' in workbench_library_html()
    assert 'id="ilitStyle"' in inject_style("<html><head></head><body></body></html>")


def test_no_font_size_under_16px_in_the_styled_files():
    bad = []
    for name in STYLED:
        text = (PAGES / name).read_text(encoding="utf-8")
        for match in re.finditer(r"font-size:\s*(\d+(?:\.\d+)?)px", text):
            if float(match.group(1)) < 16:
                bad.append((name, match.group(0)))
    assert not bad, bad[:10]


def test_old_cream_teal_and_rust_values_are_gone_from_the_styled_files():
    old = ("#f1efe8", "#fffef9", "#d8d5ca", "#202522", "#176c68", "#a4412b", "#69726d", "#6b6a60")
    bad = []
    for name in STYLED:
        text = (PAGES / name).read_text(encoding="utf-8").lower()
        bad += [(name, value) for value in old if value in text]
    assert not bad, bad[:10]


def test_outcome_words_are_one_set_and_the_colours_are_the_guide_pair():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    assert "Government lost" not in js and "Government lost" not in (PAGES / "explorer_snapshots.js").read_text(encoding="utf-8")
    assert "['government_win','#12805c','Government won']" in js
    assert "['government_loss','#8a2f0a','Individual won']" in js
    css = style_css()
    for home in ("home_about.html", "home_about_demo.html"):
        assert ".home-about .d-o{background:#12805c}" in (PAGES / home).read_text(encoding="utf-8")
    page = (PAGES / "data_explorer.py").read_text(encoding="utf-8")
    assert re.search(r"\.rc-tag\.win\{[^}]*#12805c", page) and re.search(r"\.rc-tag\.loss\{[^}]*#8a2f0a", page)
    assert "--ilit-gov:#12805c" in css and "--ilit-ind:#8a2f0a" in css


def test_intelligence_sections_fold_from_their_heading():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    assert "is-folded" in js and "aria-expanded" in js
    assert ".is-folded" in style_css()


def test_italic_newsreader_is_served_from_the_site():
    css = style_css()
    assert "font-style:italic" in css
    for name in re.findall(r"url\(/fonts/([0-9a-f]+\.woff2)\)", css):
        assert (PAGES.parents[1] / "site_assets" / "fonts" / name).exists(), name


def _rule(css: str, selector: str) -> str:
    """Every declaration block whose selector list holds this selector."""
    return " ".join(body for head, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if selector in [x.strip() for x in head.split(",")])


def test_side_panel_tags_use_the_same_green_as_the_marks_in_the_text():
    css = style_css()
    assert "var(--ilit-tag)" in _rule(css, "mark.tag-highlight") or "var(--ilit-tag)" in _rule(css, "#decisionBody mark.tag-highlight")
    assert re.search(r"\.v6-chip[^{}]*\{[^{}]*var\(--ilit-tag\)", css)


def test_decision_text_fills_its_pane_and_scales_with_it():
    css = style_css()
    assert "container-type:inline-size" in css
    assert re.search(r"font-size:clamp\(19px,[\d.]+cqi,24px\)", css) and "max-width:60em" in css


def test_case_family_sits_in_the_side_panel_one_row_per_case():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    about = js[js.index("function aboutHtml(d){"):js.index("const UNIT_ROLE_NAMES")]
    card = js[js.index("function renderCard(d){"):js.index("find in the text")]
    assert "familyHtml(d)" in about and "familyHtml(d)" not in card
    # the overturned warning stays above the text
    assert "appealHtml(d)" in card
    # the court's full name is added only when the citation does not already say which court it is
    assert "${named?'':`<span class=\"v6-family-court\">" in js


def test_switching_citations_off_clears_every_citation_mark():
    assert "#decisionBody.hide-cites mark[data-cite-id]" in style_css()


def test_a_single_tab_is_not_drawn_as_a_tab_row():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    assert "items.length<2?''" in js and "window.ILIT_JUDGES_OFF?[]" in js


def test_filter_chip_and_bug_tab():
    css = style_css()
    assert '#decisionBody [class^="fmt-"]' in css
    # the chosen filter chip keeps white words on dark
    assert ".v6-fchip.on b" in css
    # the bug button sits on the right edge, not over the text
    js = (Path(__file__).resolve().parents[1] / "site_assets" / "bug_report" / "feedback.js").read_text(encoding="utf-8")
    assert ".fab{position:fixed;right:0;top:45%" in js
