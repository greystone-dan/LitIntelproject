import base64
import json
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response
from fastapi.testclient import TestClient

from backend import bug_report, member_login
from backend.main import app as site
from backend.pin_login import hash_pin

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
SECRET = "s" * 40
PASSWORD = "shared-password-for-tests"


def _data_url(raw=PNG, kind="png"):
    return f"data:image/{kind};base64," + base64.b64encode(raw).decode()


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("ILIT_BUG_REPORT_DIR", str(tmp_path / "reports"))
    monkeypatch.delenv("ILIT_BUG_REPORTS", raising=False)
    bug_report._recent.clear()
    bug_report._day.update(day="", n=0)
    yield


def _page_app():
    page = FastAPI()
    page.add_middleware(bug_report.BugButtonMiddleware)
    page.include_router(bug_report.router)

    @page.get("/page")
    def plain():
        return HTMLResponse("<!doctype html><html><head><title>t</title></head><body><h1>Hi</h1></body></html>")

    @page.get("/login")
    def login():
        return HTMLResponse("<html><head></head><body>sign in</body></html>")

    @page.get("/headless")
    def headless():
        return HTMLResponse("<p>fragment</p><body>x</body>")

    @page.get("/data.json")
    def data():
        return {"a": "</head>"}

    @page.get("/file")
    def download():
        return Response("<html><head></head></html>", media_type="text/html", headers={"Content-Disposition": "attachment"})

    return page


def test_button_script_is_added_to_html_pages_only():
    client = TestClient(_page_app())
    html = client.get("/page")
    assert html.text.count(bug_report.script_tag() + "</head>") == 1
    assert html.headers["content-length"] == str(len(html.content))
    assert "feedback.js" not in client.get("/login").text           # sign-in pages have no button
    assert "feedback.js" in client.get("/headless").text            # no head: goes before the body ends
    assert "feedback.js" not in client.get("/data.json").text
    assert "feedback.js" not in client.get("/file").text            # a download is left alone
    assert "feedback.js" not in client.get("/page", headers={"Sec-Fetch-Dest": "iframe"}).text


def test_switched_off_adds_nothing_and_closes_the_route(monkeypatch):
    monkeypatch.setenv("ILIT_BUG_REPORTS", "0")
    client = TestClient(_page_app())
    assert "feedback.js" not in client.get("/page").text
    assert client.get("/feedback.js").status_code == 404
    assert client.post("/feedback/report", json={"description": "x"}).status_code == 404


def test_the_script_address_carries_a_hash_that_changes_with_the_file(tmp_path, monkeypatch):
    fake = tmp_path / "feedback.js"
    fake.write_text("one", encoding="utf-8")
    monkeypatch.setattr(bug_report, "_SCRIPT", fake)
    monkeypatch.setitem(bug_report._version_cache, "stamp", None)
    first = bug_report.script_tag()
    assert first.startswith('<script src="/feedback.js?v=') and len(first.split("v=")[1].split('"')[0]) == 12
    assert bug_report.script_tag() == first
    fake.write_text("two!", encoding="utf-8")
    assert bug_report.script_tag() != first
    assert bug_report.inject_script("<head></head>").count("/feedback.js?v=") == 1
    assert bug_report.inject_script(bug_report.inject_script("<head></head>")).count("/feedback.js") == 1


def test_script_is_served_and_is_the_file_in_the_repo():
    client = TestClient(_page_app())
    r = client.get("/feedback.js?v=abc")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert r.content == (Path(bug_report.__file__).resolve().parent.parent / "site_assets" / "bug_report" / "feedback.js").read_bytes()


def test_the_whole_site_gets_the_button_and_the_screenshot_library_is_served():
    client = TestClient(site)
    r = client.get("/data-explorer", headers={"accept": "text/html"})
    assert r.status_code == 200 and 'src="/feedback.js?v=' in r.text
    lib = client.get("/vendor/html2canvas-1.4.1.min.js")
    assert lib.status_code == 200 and b"html2canvas" in lib.content[:200]


def test_a_report_is_saved_with_its_page_details_and_screenshot(tmp_path):
    client = TestClient(_page_app())
    payload = {
        "description": "  The tag list overlaps the text.  ",
        "contact": "dana@example.org",
        "screenshot": _data_url(),
        "context": {"url": "http://x/data-explorer?tab=search", "viewport": {"w": 1200, "h": 800}, "recent_errors": [{"message": "boom"}]},
    }
    r = client.post("/feedback/report", json=payload)
    assert r.status_code == 200 and r.json()["ok"] is True
    folder = tmp_path / "reports" / r.json()["id"]
    saved = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    assert saved["description"] == "The tag list overlaps the text."
    assert saved["contact"] == "dana@example.org"
    assert saved["screenshot_sent"] is True and saved["screenshot_file"] == "screenshot.png"
    assert saved["context"]["viewport"] == {"w": 1200, "h": 800}
    assert saved["signed_in_as"] is None and saved["id"] == r.json()["id"]
    assert saved["site_version"]
    assert (folder / "screenshot.png").read_bytes() == PNG
    assert not list(folder.glob("*.tmp"))


def test_a_report_without_text_or_with_bad_input_is_refused_and_nothing_is_saved(tmp_path):
    client = TestClient(_page_app())
    assert client.post("/feedback/report", json={"description": "   "}).status_code == 422
    assert client.post("/feedback/report", content=b"not json", headers={"content-type": "application/json"}).status_code == 400
    assert client.post("/feedback/report", json=["x"]).status_code == 400
    assert client.post("/feedback/report", content=b"{}", headers={"content-type": "text/plain"}).status_code == 415
    assert not (tmp_path / "reports").exists()


def test_a_screenshot_that_is_not_a_real_image_is_dropped_but_the_report_is_kept(tmp_path):
    client = TestClient(_page_app())
    for bad in (_data_url(b"<script>alert(1)</script>"), _data_url(PNG, "jpeg"), "data:text/html;base64,AAAA", "javascript:alert(1)", _data_url(PNG + b"0" * bug_report.MAX_SHOT)):
        r = client.post("/feedback/report", json={"description": "x", "screenshot": bad})
        assert r.status_code == 200
        saved = json.loads((tmp_path / "reports" / r.json()["id"] / "report.json").read_text(encoding="utf-8"))
        assert saved["screenshot_sent"] is False and saved["screenshot_rejected"] is True
        assert [p.name for p in (tmp_path / "reports" / r.json()["id"]).iterdir()] == ["report.json"]
        bug_report._recent.clear()


def test_long_text_and_deep_context_are_cut_down(tmp_path):
    client = TestClient(_page_app())
    deep = {"a": {"b": {"c": {"d": {"e": {"f": {"g": "too deep"}}}}}}}
    r = client.post("/feedback/report", json={"description": "y" * 9000, "contact": "c" * 500, "context": {"long": "z" * 9000, "deep": deep, "many": list(range(500))}})
    saved = json.loads((tmp_path / "reports" / r.json()["id"] / "report.json").read_text(encoding="utf-8"))
    assert len(saved["description"]) == bug_report.MAX_TEXT and len(saved["contact"]) == bug_report.MAX_CONTACT
    assert len(saved["context"]["long"]) == 2000 and len(saved["context"]["many"]) == 60
    assert saved["context"]["deep"]["a"]["b"]["c"]["d"]["e"] is None


def test_an_oversized_request_is_refused():
    client = TestClient(_page_app())
    r = client.post("/feedback/report", content=b'{"description":"' + b"a" * (bug_report.MAX_BODY + 10) + b'"}', headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_limits_default_to_100_an_hour_and_500_a_day_and_can_be_set(tmp_path, monkeypatch):
    for name in ("ILIT_BUG_PER_HOUR", "ILIT_BUG_PER_DAY", "ILIT_BUG_MAX_REPORTS"):
        monkeypatch.delenv(name, raising=False)
    assert (bug_report.per_visitor(), bug_report.per_day(), bug_report.max_reports()) == (100, 500, 20000)
    monkeypatch.setenv("ILIT_BUG_PER_HOUR", "not a number")
    assert bug_report.per_visitor() == 100
    monkeypatch.setenv("ILIT_BUG_PER_HOUR", "3")
    client = TestClient(_page_app())
    codes = [client.post("/feedback/report", json={"description": f"r{i}"}).status_code for i in range(5)]
    assert codes == [200] * 3 + [429] * 2
    assert len(list((tmp_path / "reports").iterdir())) == 3
    bug_report._recent.clear()
    bug_report._day["n"] = bug_report.per_day()
    assert client.post("/feedback/report", json={"description": "late"}).status_code == 429


def test_a_full_folder_stops_new_reports(tmp_path, monkeypatch):
    monkeypatch.setenv("ILIT_BUG_MAX_REPORTS", "2")
    client = TestClient(_page_app())
    assert [client.post("/feedback/report", json={"description": str(i)}).status_code for i in range(3)] == [200, 200, 507]


def test_a_saved_report_is_never_served_back(tmp_path):
    client = TestClient(_page_app())
    report_id = client.post("/feedback/report", json={"description": "x", "screenshot": _data_url()}).json()["id"]
    for path in (f"/feedback/{report_id}", f"/feedback/report/{report_id}", f"/data/bug_reports/{report_id}/report.json", "/feedback/report"):
        assert client.get(path).status_code in (404, 405)


def test_a_signed_in_name_is_saved_and_a_visitor_without_login_is_refused_when_login_is_on(monkeypatch, tmp_path):
    monkeypatch.setenv("ILIT_MEMBER_LOGIN", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", SECRET)
    monkeypatch.setenv("ILIT_MEMBER_PASSWORD_HASH", hash_pin(PASSWORD, n=2**10))
    client = TestClient(site, follow_redirects=False)
    assert client.post("/feedback/report", json={"description": "x"}).status_code == 401
    assert client.get("/feedback.js").status_code in (303, 401)
    login = client.post("/login", content=urlencode({"username": "Dana Lee", "password": PASSWORD}), headers={"content-type": "application/x-www-form-urlencoded"})
    client.cookies.set(member_login.COOKIE, login.cookies[member_login.COOKIE])
    r = client.post("/feedback/report", json={"description": "signed in"})
    assert r.status_code == 200
    saved = json.loads((tmp_path / "reports" / r.json()["id"] / "report.json").read_text(encoding="utf-8"))
    assert saved["signed_in_as"] == "Dana Lee"
    assert client.get("/data-explorer", headers={"accept": "text/html"}).text.count("/feedback.js") == 1
    assert "feedback.js" not in client.get("/login").text


def test_the_reader_script_lists_and_shows_reports(tmp_path, capsys):
    import importlib.util

    spec = importlib.util.spec_from_file_location("read_bug_reports", Path(bug_report.__file__).resolve().parent.parent / "scripts" / "read_bug_reports.py")
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    client = TestClient(_page_app())
    report_id = client.post("/feedback/report", json={"description": "Tag list overlaps", "screenshot": _data_url(), "context": {"path": "/data-explorer"}}).json()["id"]
    assert reader.main([]) == 0
    listing = capsys.readouterr().out
    assert report_id in listing and "Tag list overlaps" in listing and "/data-explorer" in listing
    assert reader.main(["--show", report_id]) == 0
    shown = capsys.readouterr().out
    assert '"description": "Tag list overlaps"' in shown and "screenshot.png" in shown
    assert reader.main(["--show", "../../etc/passwd"]) == 1
    assert reader.main(["--dir", str(tmp_path / "nope")]) == 1

