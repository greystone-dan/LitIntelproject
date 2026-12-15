"""Reader side of the JRU library: Save with a reason, and notes on single paragraphs."""
from pathlib import Path

from backend.pages.data_explorer import data_explorer_page_html

PAGES = Path(__file__).resolve().parents[1] / "backend" / "pages"


def _read(name: str) -> str:
    return (PAGES / name).read_text(encoding="utf-8")


def test_reader_library_assets_are_in_the_case_reader_after_the_reader_redesign():
    html = data_explorer_page_html()
    css, js = _read("reader_library.css"), _read("reader_library.js")
    assert css in html and js in html
    assert html.index(js) > html.index(_read("reader_v6.js"))
    assert html.index(css) < html.index(_read("mobile_layout.css"))


def test_reader_library_does_nothing_until_the_library_is_open():
    js = _read("reader_library.js")
    # It asks the server first, and stops there when the library is closed.
    assert "/workbench/api/shared" in js and "if(!me||!me.open)return;" in js
    # The old Save to Workbench button is only taken over after that check.
    assert js.index("if(!me||!me.open)return;") < js.index("S.open=true")
    assert "if(!S.open)return;" in js


def test_reader_library_uses_the_shared_routes_and_shows_the_author():
    js = _read("reader_library.js")
    for route in ("/state?case_id=", "/items/${st.item_id}", "/items`", "/notes`", "/notes/${nid}", "/workbench/api/signin"):
        assert route in js
    assert "n.author" in js and "n.mine" in js
    assert "There is no password yet" in js


def test_reader_library_note_button_adds_no_text_to_the_decision():
    css, js = _read("reader_library.css"), _read("reader_library.js")
    # The label is drawn by CSS so the in-text search and copying never see the word Note.
    assert '.jru-nbtn::after{content:"Note"}' in css
    assert "btn.textContent" not in js and "btn.innerHTML" not in js


def test_reader_library_makes_no_model_calls():
    js = _read("reader_library.js")
    for forbidden in ("semantic", "/rag", "openai", "ollama", "embedding", "anthropic"):
        assert forbidden not in js.lower()


def test_reader_header_keeps_the_library_box_visible():
    # The reader hides every other child of the header; the box must be on the allowed list.
    assert ":not(#jruBox){display:none!important}" in _read("reader_v6.css")
