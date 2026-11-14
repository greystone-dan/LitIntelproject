"""Fonts and the icon script are served by the site itself: no page asks another service for them."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
PAGES = ROOT / "backend" / "pages"


def test_no_page_loads_fonts_or_scripts_from_another_origin():
    bad = []
    for path in PAGES.iterdir():
        if path.suffix in {".py", ".html", ".js"}:
            text = path.read_text(encoding="utf-8")
            if re.search(r"fonts\.(googleapis|gstatic)\.com|unpkg\.com|cdn\.jsdelivr|cdnjs\.cloudflare", text):
                bad.append(path.name)
    assert bad == []


def test_every_font_file_in_the_stylesheets_exists():
    sheets = sorted((ROOT / "site_assets" / "fonts").glob("fonts-*.css"))
    assert sheets
    for sheet in sheets:
        css = sheet.read_text(encoding="utf-8")
        files = re.findall(r"url\(/fonts/([^)]+)\)", css)
        assert files, sheet.name
        for name in files:
            assert (ROOT / "site_assets" / "fonts" / name).stat().st_size > 1000, name
        assert "http" not in css


def test_every_page_stylesheet_link_points_at_a_real_file():
    for path in PAGES.iterdir():
        if path.suffix in {".py", ".html"}:
            for name in re.findall(r'href="/fonts/([^"]+)"', path.read_text(encoding="utf-8")):
                assert (ROOT / "site_assets" / "fonts" / name).exists(), (path.name, name)


def test_site_serves_fonts_and_icon_script():
    from backend.main import app

    client = TestClient(app)
    sheet = next(iter(sorted((ROOT / "site_assets" / "fonts").glob("fonts-*.css")))).name
    css = client.get(f"/fonts/{sheet}")
    assert css.status_code == 200 and "@font-face" in css.text
    first = re.search(r"url\(/fonts/([^)]+)\)", css.text).group(1)
    font = client.get(f"/fonts/{first}")
    assert font.status_code == 200 and font.content[:4] == b"wOF2"
    assert client.get("/vendor/lucide-0.468.0.min.js").status_code == 200
