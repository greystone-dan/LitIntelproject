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
    assert "['government_win','#8a2f0a','Government won']" in js
    assert "['government_loss','#12805c','Individual won']" in js
    css = style_css()
    assert "--ilit-ind:#12805c" in css and "--ilit-gov:#8a2f0a" in css


def test_intelligence_sections_fold_from_their_heading():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    assert "is-folded" in js and "aria-expanded" in js
    assert ".is-folded" in style_css()


def test_italic_newsreader_is_served_from_the_site():
    css = style_css()
    assert "font-style:italic" in css
    for name in re.findall(r"url\(/fonts/([0-9a-f]+\.woff2)\)", css):
        assert (PAGES.parents[1] / "site_assets" / "fonts" / name).exists(), name


def test_second_pass_header_fonts_and_bug_tab():
    css = style_css()
    # the case family is a flat table, not a grey box; the facts line is plain text
    assert ".v6-family{" in css and "border-top:1px solid var(--ilit-line)" in css
    assert ".v6-facts-strip .v6-court,.v6-court{background:none!important" in css
    # every kind of decision line is set in the serif, none falls back to the browser's default font
    assert '#decisionBody [class^="fmt-"]' in css and ".fmt-footnote{font-size:17px" in css
    # the chosen filter chip keeps white words on dark
    assert ".v6-fchip.on b" in css
    # the bug button sits on the right edge, not over the text
    js = (Path(__file__).resolve().parents[1] / "site_assets" / "bug_report" / "feedback.js").read_text(encoding="utf-8")
    assert ".fab{position:fixed;right:0;top:45%" in js
