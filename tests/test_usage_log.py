import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.testclient import TestClient

from backend import bug_report, member_login, usage_log
from backend.main import app
from backend.pin_login import hash_pin

SECRET = "s" * 40
PASSWORD = "shared-password-for-tests"
FORM = {"content-type": "application/x-www-form-urlencoded"}


@pytest.fixture(autouse=True)
def usage_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("ILIT_USAGE_LOG_DIR", str(tmp_path / "usage"))
    monkeypatch.delenv("ILIT_USAGE_LOG", raising=False)
    monkeypatch.delenv("ILIT_USAGE_KEEP_DAYS", raising=False)
    monkeypatch.delenv("ILIT_USAGE_DAY_MAX_MB", raising=False)
    monkeypatch.setenv("ILIT_MEMBER_LOGIN", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", SECRET)
    monkeypatch.setenv("ILIT_MEMBER_PASSWORD_HASH", hash_pin(PASSWORD, n=2**10))
    usage_log._state.update(day="", bytes=0, pruned="", full_warned="")
    usage_log._state.pop("folder", None)
    usage_log._recent.clear()
    member_login._fails.clear()
    return tmp_path / "usage"


def lines(folder: Path) -> list[dict]:
    out = []
    for path in sorted(folder.glob("usage-*.jsonl")) if folder.is_dir() else []:
        out += [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    return out


def sign_in(client: TestClient, usage: str | None, name: str = "Dana Lee"):
    fields = {"username": name, "password": PASSWORD}
    if usage is not None:
        fields["usage"] = usage
    return client.post("/login", content=urlencode(fields), headers=FORM)


def member_client(usage: str | None = "1", name: str = "Dana Lee", application=None) -> TestClient:
    client = TestClient(application or app, follow_redirects=False)
    client.cookies.set(member_login.COOKIE, member_login.make_cookie(name, "m"))
    if usage is not None:
        client.cookies.set(usage_log.CONSENT_COOKIE, usage)
    return client


# ------------------------------------------------------------------------------------------------ the sign-in choice
def test_sign_in_page_asks_for_a_choice_and_says_what_is_kept():
    html = TestClient(app).get("/login").text
    assert 'name="usage" value="yes" required' in html and 'name="usage" value="no" required' in html
    box = html.split("Record of my use")[1].split("</fieldset>")[0]
    assert 'value="yes" required checked' in box and box.count("checked") == 1   # Yes is ticked by default (Daniel, 2027-01-01); No stays one click away
    assert "for one year" in html and "not sent to anyone" in html and "sign out and sign in again" in html


def test_yes_sets_the_cookie_and_writes_a_signin_line(usage_dir):
    client = TestClient(app, follow_redirects=False)
    response = sign_in(client, "yes")
    assert response.status_code == 303
    assert response.cookies[usage_log.CONSENT_COOKIE] == "1"
    assert "httponly" not in response.headers["set-cookie"].lower().split(usage_log.CONSENT_COOKIE)[1].split(",")[0]
    assert [(x["kind"], x["who"], x["consent"]) for x in lines(usage_dir)] == [("signin", "Dana Lee", True)]


@pytest.mark.parametrize("answer", ["no", None, "maybe"])
def test_no_or_no_answer_records_nothing(usage_dir, answer):
    client = TestClient(app, follow_redirects=False)
    response = sign_in(client, answer)
    assert response.status_code == 303                           # signing in still works
    assert response.cookies[usage_log.CONSENT_COOKIE] == "0"
    assert lines(usage_dir) == []


def test_sign_out_removes_the_choice():
    response = TestClient(app, follow_redirects=False).get("/logout")
    assert usage_log.CONSENT_COOKIE in response.headers["set-cookie"]


# ------------------------------------------------------------------------------------------------ requests
def test_a_consenting_member_is_recorded(usage_dir):
    client = member_client("1")
    response = client.get("/workbench/api/me")
    assert response.status_code == 200
    (event,) = lines(usage_dir)
    assert event["kind"] == "request" and event["who"] == "Dana Lee" and event["m"] == "GET"
    assert event["route"] == "/workbench/api/me" and event["status"] == 200 and event["rid"] == response.headers["x-request-id"]
    assert isinstance(event["ms"], int) and event["t"].endswith("+00:00") and "v" in event


@pytest.mark.parametrize("usage", ["0", None, "yes"])
def test_nothing_is_written_without_a_yes(usage_dir, usage):
    client = member_client(usage)
    assert client.get("/workbench/api/me").status_code == 200
    assert lines(usage_dir) == []


def test_a_yes_cookie_without_a_signed_name_records_nothing(usage_dir):
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(usage_log.CONSENT_COOKIE, "1")
    client.get("/workbench/api/me")
    client.cookies.set(member_login.COOKIE, "forged.m.1.sig")
    client.get("/workbench/api/me")
    assert lines(usage_dir) == []


def test_switched_off_writes_nothing(usage_dir, monkeypatch):
    monkeypatch.setenv("ILIT_USAGE_LOG", "0")
    member_client("1").get("/workbench/api/me")
    sign_in(TestClient(app, follow_redirects=False), "yes")
    assert lines(usage_dir) == []


def _search_app(fail=False):
    api = FastAPI()
    api.add_middleware(usage_log.UsageLogMiddleware)

    @api.post("/search")
    async def search(request: Request):
        body = await request.json()
        return [{"id": 1}, {"id": 2}, {"id": 3}][: 0 if body["query"] == "nothing" else 3]

    @api.post("/research")
    async def research(request: Request):
        await request.json()
        return {"cases": [{"id": 1}], "answer": "x"}

    @api.get("/cases/{case_id}")
    def case(case_id: int):
        if fail:
            raise RuntimeError("secret detail that must not be logged")
        return HTMLResponse("<html><head></head><body>x</body></html>")

    @api.get("/busy")
    def busy():
        return JSONResponse({"detail": "busy"}, status_code=503, headers={"Retry-After": "5"})

    @api.get("/login")
    def login():
        return {"a": 1}

    @api.get("/vendor/x.js")
    def vendor():
        return {"a": 1}

    @api.get("/unit-search")
    def unit(q: str):
        return {"results": [1, 2]}

    @api.post("/workbench/api/notes")
    async def notes(request: Request):
        return {"ok": True}

    return api


def test_search_words_filters_and_result_counts_are_kept(usage_dir):
    client = member_client("1", application=_search_app())
    client.post("/search", json={"query": "procedural fairness", "court": "FC", "search_mode": "hybrid", "api_key": "xyz", "ranking": {"a": 1}})
    client.post("/search", json={"query": "nothing"})
    client.post("/research", json={"query": "stay of removal"})
    found = lines(usage_dir)
    assert found[0]["body"] == {"query": "procedural fairness", "court": "FC", "search_mode": "hybrid"} and found[0]["n"] == 3
    assert found[1]["body"] == {"query": "nothing"} and found[1]["n"] == 0
    assert found[2]["body"] == {"query": "stay of removal"} and found[2]["n"] == 1


def test_other_posts_never_have_their_body_kept(usage_dir):
    member_client("1", application=_search_app()).post("/workbench/api/notes", json={"note": "private memo text"})
    (event,) = lines(usage_dir)
    assert "body" not in event and "private memo text" not in json.dumps(event)


def test_query_string_kept_but_secret_looking_keys_dropped(usage_dir):
    member_client("1", application=_search_app()).get("/unit-search?q=hello%20world&token=abc&court=FC")
    (event,) = lines(usage_dir)
    assert event["query"] == {"q": "hello world", "court": "FC"} and event["n"] == 2


def test_paths_pages_and_failures(usage_dir):
    ok = member_client("1", application=_search_app())
    ok.get("/cases/42")
    ok.get("/busy")
    ok.get("/login")
    ok.get("/vendor/x.js")
    failing = TestClient(_search_app(fail=True), raise_server_exceptions=False)
    failing.cookies.set(member_login.COOKIE, member_login.make_cookie("Dana Lee", "m"))
    failing.cookies.set(usage_log.CONSENT_COOKIE, "1")
    failing.get("/cases/7")
    case, busy, error = lines(usage_dir)
    assert case["path"] == "/cases/42" and case["route"] == "/cases/{case_id}" and case["page"] is True
    assert busy["status"] == 503 and busy["busy"] is True
    assert error["status"] == 500 and error["error"] == "RuntimeError" and "secret detail" not in json.dumps(error)


# ------------------------------------------------------------------------------------------------ browser events
def post_events(client, events, **kwargs):
    return client.post("/usage/event", content=json.dumps({"events": events}), headers={"content-type": "application/json"}, **kwargs)


def test_browser_events_are_cleaned_and_written(usage_dir):
    client = member_client("1")
    r = post_events(client, [
        {"type": "page", "path": "/cases/1", "ua": "Firefox", "vw": 1200, "load_ms": 840, "password": "nope", "evil": "x"},
        {"type": "click", "label": "Open " + "x" * 400, "tag": "button"},
        {"type": "error", "message": "boom", "line": 3},
        {"type": "unknown", "message": "dropped"},
        "not an object",
    ])
    assert r.status_code == 204
    page, click, error = lines(usage_dir)
    assert page["kind"] == "client" and page["who"] == "Dana Lee" and page["load_ms"] == 840 and "evil" not in page and "password" not in page
    assert len(click["label"]) <= 301 and error["message"] == "boom"


def test_browser_events_need_a_yes(usage_dir):
    assert post_events(member_client("0"), [{"type": "click"}]).status_code == 204
    assert post_events(member_client(None), [{"type": "click"}]).status_code == 204
    assert lines(usage_dir) == []


def test_browser_events_limits(usage_dir, monkeypatch):
    client = member_client("1")
    assert client.post("/usage/event", content="{nope", headers={"content-type": "application/json"}).status_code == 400
    assert client.post("/usage/event", content=json.dumps({"events": "x"}), headers={"content-type": "application/json"}).status_code == 400
    assert post_events(client, [{"type": "click", "label": "y" * 40000}]).status_code == 413
    many = [{"type": "click", "label": str(i)} for i in range(80)]
    post_events(client, many)
    assert len(lines(usage_dir)) == usage_log._MAX_EVENTS
    monkeypatch.setattr(usage_log, "_POSTS_PER_WINDOW", 1)
    usage_log._recent.clear()
    assert post_events(client, [{"type": "click"}]).status_code == 204
    assert post_events(client, [{"type": "click"}]).status_code == 429


# ------------------------------------------------------------------------------------------------ keeping and deleting
def test_files_older_than_a_year_are_deleted_and_newer_kept(usage_dir, monkeypatch):
    usage_dir.mkdir(parents=True)
    now = datetime.now(timezone.utc)
    old = usage_dir / f"usage-{(now - timedelta(days=400)).strftime('%Y-%m-%d')}.jsonl"
    recent = usage_dir / f"usage-{(now - timedelta(days=300)).strftime('%Y-%m-%d')}.jsonl"
    other = usage_dir / "notes.txt"
    for path in (old, recent, other):
        path.write_text("x\n")
    usage_log.write({"kind": "request", "who": "A"})
    assert not old.exists() and recent.exists() and other.exists()
    monkeypatch.setenv("ILIT_USAGE_KEEP_DAYS", "100")
    usage_log._state["pruned"] = ""
    usage_log.write({"kind": "request", "who": "A"})
    assert not recent.exists()


def test_a_day_file_stops_growing_at_its_limit(usage_dir, monkeypatch):
    monkeypatch.setattr(usage_log, "day_max_bytes", lambda: 400)
    for _ in range(20):
        usage_log.write({"kind": "request", "who": "A", "path": "/x" * 20})
    assert 0 < sum(p.stat().st_size for p in usage_dir.glob("usage-*.jsonl")) <= 400


def test_a_failing_folder_never_raises(monkeypatch, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("ILIT_USAGE_LOG_DIR", str(blocker / "inside"))
    usage_log.write({"kind": "request", "who": "A"})
    assert member_client("1").get("/workbench/api/me").status_code == 200


# ------------------------------------------------------------------------------------------------ the page script
def test_script_is_added_after_the_bug_script_hash_and_is_served():
    html = bug_report.inject_script("<head></head>")
    assert html.count("/usage.js?v=") == 1 and html.count("/feedback.js?v=") == 1
    assert bug_report.inject_script(html) == html
    r = member_client("1").get("/usage.js")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert r.content == (Path(usage_log.__file__).resolve().parent.parent / "site_assets" / "usage" / "usage.js").read_bytes()


# ------------------------------------------------------------------------------------------------ the reader
def reader():
    path = Path(__file__).resolve().parent.parent / "scripts" / "read_usage_log.py"
    spec = importlib.util.spec_from_file_location("read_usage_log", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["read_usage_log"] = module
    spec.loader.exec_module(module)
    return module


def test_reader_summary_searches_slow_and_errors(usage_dir, capsys):
    usage_log.write({"kind": "request", "who": "Dana Lee", "m": "POST", "route": "/search", "path": "/search", "status": 200, "ms": 120, "body": {"query": "stay"}, "n": 0})
    usage_log.write({"kind": "request", "who": "Dana Lee", "m": "GET", "route": "/cases/{case_id}", "path": "/cases/9", "status": 200, "ms": 4200, "page": True})
    usage_log.write({"kind": "request", "who": "Sam Cho", "m": "GET", "route": "/x", "path": "/x", "status": 503, "ms": 5, "busy": True})
    usage_log.write({"kind": "client", "who": "Sam Cho", "type": "error", "path": "/cases/9", "message": "boom"})
    module = reader()
    base = ["--dir", str(usage_dir)]
    assert module.main(base + ["--summary"]) == 0
    out = capsys.readouterr().out
    assert "Dana Lee" in out and "Sam Cho" in out and "4200 ms" in out
    assert module.main(base + ["--searches"]) == 0
    assert "ZERO RESULTS" in capsys.readouterr().out
    assert module.main(base + ["--slow", "3000"]) == 0
    out = capsys.readouterr().out
    assert "/cases/9" in out and "/search" not in out
    assert module.main(base + ["--errors"]) == 0
    out = capsys.readouterr().out
    assert "BUSY" in out and "boom" in out and "Dana" not in out
    assert module.main(base + ["--who", "dana", "--page", "/cases/"]) == 0
    assert "/cases/9" in capsys.readouterr().out
    assert module.main(["--dir", str(usage_dir / "missing")]) == 1
    assert module.main(base + ["--day", "bad"]) == 2
