import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import member_login
from backend.main import app
from backend.pin_login import hash_pin
from backend.site_view import VIEW_COOKIE, make_view_cookie

SECRET = "s" * 40
PASSWORD = "shared-password-for-tests"
TEST_PASSWORD = "claude-test-password-xyz"
FORM = {"content-type": "application/x-www-form-urlencoded"}


@pytest.fixture(autouse=True)
def reset():
    member_login._fails.clear()
    yield


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ILIT_MEMBER_LOGIN", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", SECRET)
    monkeypatch.setenv("ILIT_MEMBER_PASSWORD_HASH", hash_pin(PASSWORD, n=2**10))
    monkeypatch.setenv("ILIT_CLAUDE_TEST_HASH", hash_pin(TEST_PASSWORD, n=2**10))
    monkeypatch.setenv("ILIT_CLAUDE_TEST_EXPIRES", "2999-01-01")
    return TestClient(app, follow_redirects=False)


def login(c, name, password, **headers):
    from urllib.parse import urlencode

    return c.post("/login", content=urlencode({"username": name, "password": password}), headers={**FORM, **headers})


def signed_in(c, name="Dana Lee", password=PASSWORD):
    r = login(c, name, password)
    assert r.status_code == 303
    c.cookies.set(member_login.COOKIE, r.cookies[member_login.COOKIE])
    return r


def test_off_changes_nothing(monkeypatch):
    monkeypatch.delenv("ILIT_MEMBER_LOGIN", raising=False)
    c = TestClient(app, follow_redirects=False)
    assert c.get("/login").status_code == 404
    assert c.get("/api/version").status_code == 200
    assert c.get("/workbench/api/me").json()["signed_in"] is False
    assert member_login.member_name(type("R", (), {"cookies": {}})()) is None


def test_visitor_is_sent_to_login_or_refused(client):
    r = client.get("/data-explorer", headers={"accept": "text/html"})
    assert r.status_code == 303 and r.headers["location"] == "/login"
    r = client.get("/workbench/api/cases")
    assert r.status_code == 401 and r.json() == {"detail": "Sign in required."}
    assert client.get("/api/anything", headers={"accept": "text/html"}).status_code == 401
    assert client.post("/search", json={}).status_code == 401
    assert client.get("/docs").status_code in (303, 401, 404)


@pytest.mark.parametrize("path", ["/health", "/health/live", "/health/ready", "/api/version", "/login", "/robots.txt"])
def test_open_paths_stay_open(client, path):
    assert client.get(path, headers={"accept": "text/html"}).status_code not in (303, 401)


def test_login_page_is_plain_and_not_cached(client):
    r = client.get("/login")
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    assert 'name="username"' in r.text and 'name="password"' in r.text


def test_right_password_signs_in_with_the_typed_name(client):
    r = login(client, "  Dana   Lee ", PASSWORD)
    assert r.status_code == 303 and r.headers["location"] == "/data-explorer"
    cookie = r.cookies[member_login.COOKIE]
    assert member_login.read_cookie(cookie) == "Dana Lee" and PASSWORD not in cookie
    set_cookie = r.headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "secure" in set_cookie and "samesite=lax" in set_cookie
    client.cookies.set(member_login.COOKIE, cookie)
    assert client.get("/data-explorer", headers={"accept": "text/html"}).status_code == 200


def test_wrong_password_one_message_no_cookie_and_name_never_matters(client):
    a = login(client, "Dana Lee", "nope")
    b = login(client, "x", "nope")
    c2 = login(client, "Dana Lee", "")
    for r in (a, b, c2):
        assert r.status_code == 200 and member_login.FAIL_TEXT in r.text and member_login.COOKIE not in r.cookies
    assert a.text.count(member_login.FAIL_TEXT) == b.text.count(member_login.FAIL_TEXT) == 1


def test_right_password_bad_name_is_not_a_wrong_try(client):
    for bad in ("", "a", "!!", "<script>", "x" * 61):
        r = login(client, bad, PASSWORD)
        assert r.status_code == 200 and member_login.NAME_TEXT in r.text and member_login.COOKIE not in r.cookies
    assert member_login._fails == {}


def test_name_is_escaped_in_the_page(client):
    r = login(client, '"><b>', "wrong")
    assert "<b>" not in r.text


def test_missing_settings_fail_closed(client, monkeypatch):
    monkeypatch.delenv("ILIT_MEMBER_PASSWORD_HASH")
    monkeypatch.delenv("ILIT_CLAUDE_TEST_HASH")
    assert member_login.COOKIE not in login(client, "Dana Lee", PASSWORD).cookies
    monkeypatch.setenv("ILIT_MEMBER_PASSWORD_HASH", hash_pin(PASSWORD, n=2**10))
    monkeypatch.setenv("ILIT_VIEW_SECRET", "short")
    assert member_login.COOKIE not in login(client, "Dana Lee", PASSWORD).cookies


def test_brake_after_ten_wrong_checked_before_hash(client, monkeypatch):
    for _ in range(10):
        login(client, "Dana Lee", "bad")
    called = []
    monkeypatch.setattr(member_login.pin_login, "check_pin", lambda *a: called.append(1) or True)
    r = login(client, "Dana Lee", PASSWORD)
    assert member_login.FAIL_TEXT in r.text and member_login.COOKIE not in r.cookies and not called


def test_other_address_not_locked_out(client, monkeypatch):
    monkeypatch.setattr(member_login.pin_login, "client_key", lambda request: request.headers.get("x-test-addr", "a"))
    for _ in range(10):
        login(client, "Dana Lee", "bad", **{"x-test-addr": "a"})
    assert member_login.COOKIE not in login(client, "Dana Lee", PASSWORD, **{"x-test-addr": "a"}).cookies
    assert member_login.COOKIE in login(client, "Dana Lee", PASSWORD, **{"x-test-addr": "b"}).cookies


def test_test_password_signs_in_as_claude_test_and_ignores_name(client):
    r = login(client, "Dana Lee", TEST_PASSWORD)
    assert r.status_code == 303 and member_login.read_cookie(r.cookies[member_login.COOKIE]) == "Claude test"


@pytest.mark.parametrize("expires", ["2000-01-01", "", "soon"])
def test_test_password_expired_or_switched_off(client, monkeypatch, expires):
    monkeypatch.setenv("ILIT_CLAUDE_TEST_EXPIRES", expires)
    assert member_login.COOKIE not in login(client, "x y", TEST_PASSWORD).cookies


def test_test_password_removed(client, monkeypatch):
    monkeypatch.delenv("ILIT_CLAUDE_TEST_HASH")
    assert member_login.COOKIE not in login(client, "x y", TEST_PASSWORD).cookies


def test_members_cannot_take_the_test_name(client):
    r = login(client, "claude test", PASSWORD)
    assert member_login.NAME_TEXT in r.text and member_login.COOKIE not in r.cookies


def test_cookie_forged_expired_or_tampered_refused(client):
    good = member_login.make_cookie("Dana Lee", "m")
    assert member_login.read_cookie(good) == "Dana Lee"
    b64, kind, issued, sig = good.split(".")
    assert member_login.read_cookie(f"{b64}.t.{issued}.{sig}") is None          # kind changed
    other = member_login.make_cookie("Someone Else", "m").split(".")[0]
    assert member_login.read_cookie(f"{other}.m.{issued}.{sig}") is None        # name changed
    assert member_login.read_cookie(member_login.make_cookie("Dana Lee", "m", now=1)) is None   # expired
    assert member_login.read_cookie("garbage") is None and member_login.read_cookie(None) is None
    client.cookies.set(member_login.COOKIE, f"{other}.m.{issued}.{sig}")
    assert client.get("/workbench/api/cases").status_code == 401


def test_view_cookie_from_pin_signin_also_passes(client, monkeypatch):
    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    client.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    assert client.get("/data-explorer", headers={"accept": "text/html"}).status_code == 200


def test_workbench_uses_the_signed_in_name_and_ignores_typed_names(client):
    signed_in(client, "Dana Lee")
    me = client.get("/workbench/api/me").json()
    assert me["signed_in"] and me["owner"] == "demo-dana-lee" and me["display"] == "Dana Lee"
    again = client.post("/workbench/api/signin", json={"name": "Someone Else"}).json()
    assert again["owner"] == "demo-dana-lee" and again["display"] == "Dana Lee"
    client.cookies.set("ilit_wb_user", "demo-someone-else")                      # an old or forged workbench cookie
    assert client.get("/workbench/api/me").json()["owner"] == "demo-dana-lee"


def test_test_session_has_its_own_workbench_space(client):
    signed_in(client, "whatever", TEST_PASSWORD)
    assert client.get("/workbench/api/me").json()["owner"] == "demo-claude-test"


def test_signout_clears_and_points_to_logout(client):
    signed_in(client)
    assert client.post("/workbench/api/signout").json()["redirect"] == "/logout"
    r = client.get("/logout")
    assert r.status_code == 303 and r.headers["location"] == "/login" and "ilit_member" in r.headers["set-cookie"]


def test_workbench_unchanged_when_login_off(monkeypatch):
    monkeypatch.delenv("ILIT_MEMBER_LOGIN", raising=False)
    c = TestClient(app)
    assert c.post("/workbench/api/signin", json={"name": "Dana Lee"}).json()["owner"] == "demo-dana-lee"
    assert c.post("/workbench/api/signout").json()["redirect"] is None


# ---- the settings script ----

def _script():
    path = Path(__file__).resolve().parent.parent / "scripts" / "set_member_login.py"
    spec = importlib.util.spec_from_file_location("set_member_login", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_script_writes_hash_only_and_keeps_other_lines(tmp_path, monkeypatch, capsys):
    mod = _script()
    env = tmp_path / ".env"
    env.write_bytes(b"A=1\r\nILIT_MEMBER_PASSWORD_HASH=old\r\n# note\r\nB=2\r\n")
    answers = iter(["a-long-shared-password", "a-long-shared-password"])
    monkeypatch.setattr(mod.getpass, "getpass", lambda *_: next(answers))
    assert mod.main(["member", "--env", str(env)]) == 0
    text = env.read_bytes().decode()
    assert "a-long-shared-password" not in text and "a-long-shared-password" not in capsys.readouterr().out
    assert text.startswith("A=1\r\nILIT_MEMBER_PASSWORD_HASH=scrypt$") and text.endswith("# note\r\nB=2\r\n")
    assert (tmp_path / ".env.bak").read_bytes().startswith(b"A=1")


def test_script_member_refuses_short_or_mismatched(monkeypatch, tmp_path):
    mod = _script()
    monkeypatch.setattr(mod.getpass, "getpass", lambda *_: "short")
    assert mod.main(["member", "--env", str(tmp_path / ".env")]) == 1
    answers = iter(["a-long-shared-password", "different-long-password"])
    monkeypatch.setattr(mod.getpass, "getpass", lambda *_: next(answers))
    assert mod.main(["member", "--env", str(tmp_path / ".env")]) == 1
    assert not (tmp_path / ".env").exists()


def test_script_test_password_file_and_switch_off(tmp_path, capsys):
    mod = _script()
    env, out = tmp_path / ".env", tmp_path / "t.txt"
    assert mod.main(["test", "--env", str(env), "--out", str(out), "--days", "7"]) == 0
    password = out.read_text().strip()
    text, shown = env.read_text(), capsys.readouterr().out
    assert password not in text and password not in shown
    assert "ILIT_CLAUDE_TEST_HASH=scrypt$" in text and "ILIT_CLAUDE_TEST_EXPIRES=" in text
    from backend.pin_login import check_pin

    assert check_pin(password, text.split("ILIT_CLAUDE_TEST_HASH=")[1].splitlines()[0])
    assert mod.main(["test-off", "--env", str(env)]) == 0
    assert "ILIT_CLAUDE_TEST" not in env.read_text()


def test_script_test_password_file_must_be_outside_repo(tmp_path):
    mod = _script()
    inside = Path(mod.REPO) / "docs" / "should_not_exist.txt"
    assert mod.main(["test", "--out", str(inside)]) == 1 and not inside.exists()


def test_sign_in_waits_for_a_free_hash_slot_and_a_flood_is_still_refused(monkeypatch):
    import threading
    import time

    assert member_login._HASHING.acquire(blocking=False) and member_login._HASHING.acquire(blocking=False)
    out: list = []
    waiter = threading.Thread(target=lambda: out.append(member_login._check("a-password")))
    try:
        waiter.start()
        time.sleep(0.3)
        assert not out                                     # waiting, not turned away
        member_login._HASHING.release()                    # a slot frees up: the waiting sign-in runs
        waiter.join(10)
        assert out == [(False, None)]
        member_login._HASHING.acquire(blocking=False)
        held = [member_login._WAITING.acquire(blocking=False) for _ in range(6)]   # every waiting place taken
        assert all(held)
        start = time.monotonic()
        assert member_login._check("a-password") == (True, None)   # refused at once, not after the wait
        assert time.monotonic() - start < 1.0
        for _ in held:
            member_login._WAITING.release()
    finally:
        for _ in range(2):
            try:
                member_login._HASHING.release()
            except ValueError:
                pass
