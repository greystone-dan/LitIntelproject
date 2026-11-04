import hashlib
import logging
import time

import pytest
from fastapi.testclient import TestClient

from backend import pin_login
from backend.main import app
from backend.pin_login import check_pin, hash_pin
from backend.site_view import VIEW_COOKIE, read_view_cookie

SECRET = "s" * 40
PIN = "4821"
TOKEN = "t" * 48


@pytest.fixture(autouse=True)
def reset():
    pin_login._fails["pin"].clear()
    pin_login._fails["token"].clear()
    yield


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", SECRET)
    monkeypatch.setenv("ILIT_DEV_PIN_HASH", hash_pin(PIN, n=2**10))
    monkeypatch.setenv("ILIT_DEV_TOKEN_SHA256", hashlib.sha256(TOKEN.encode()).hexdigest())
    monkeypatch.setenv("ILIT_DEV_TOKEN_EXPIRES", "2999-01-01")
    return TestClient(app, follow_redirects=False)


def post_pin(c, pin, **headers):
    return c.post("/signin", content=f"pin={pin}", headers={"content-type": "application/x-www-form-urlencoded", **headers})


def test_hash_roundtrip_and_format():
    h = hash_pin("1234", n=2**10)
    assert h.startswith("scrypt$1024$8$1$") and "1234" not in h
    assert check_pin("1234", h) and not check_pin("1235", h)
    assert not check_pin("1234", "garbage")


def test_off_without_switch(monkeypatch):
    monkeypatch.delenv("ILIT_DEMO_VIEW", raising=False)
    c = TestClient(app, follow_redirects=False)
    assert c.get("/signin").status_code == 404
    assert post_pin(c, PIN).status_code == 404
    assert c.post("/signin/token", headers={"x-ilit-dev-token": TOKEN}).status_code == 404


def test_form_is_public_and_not_cached(client):
    r = client.get("/signin")
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"] and 'name="pin"' in r.text


def test_right_pin_gives_owner_cookie(client):
    r = post_pin(client, PIN)
    assert r.status_code == 303 and r.headers["location"] == "/data-explorer"
    assert read_view_cookie(r.cookies.get(VIEW_COOKIE)) == "owner"
    assert "no-store" in r.headers["cache-control"]


def test_wrong_pin_same_plain_message_and_no_cookie(client):
    r = post_pin(client, "0000")
    assert r.status_code == 200 and "Could not sign in." in r.text and VIEW_COOKIE not in r.cookies
    assert "PIN" not in r.text.replace("<label for=\"pin\">PIN</label>", "")


def test_missing_hash_setting_fails_like_a_wrong_pin(client, monkeypatch):
    monkeypatch.delenv("ILIT_DEV_PIN_HASH")
    r = post_pin(client, PIN)
    assert r.status_code == 200 and "Could not sign in." in r.text and VIEW_COOKIE not in r.cookies


def test_missing_view_secret_fails_closed(client, monkeypatch):
    monkeypatch.setenv("ILIT_VIEW_SECRET", "short")
    assert post_pin(client, PIN).status_code == 404


def test_brake_after_ten_wrong_and_limit_checked_before_hash(client, monkeypatch):
    for _ in range(10):
        post_pin(client, "0000")
    called = []
    monkeypatch.setattr(pin_login, "check_pin", lambda *a: called.append(1) or True)
    r = post_pin(client, PIN)                       # right PIN, but this address is braked
    assert "Could not sign in." in r.text and VIEW_COOKIE not in r.cookies and not called


def _req(peer, **headers):
    class R:
        client = type("C", (), {"host": peer})()
    R.headers = headers
    return R()


def test_no_global_lock_other_address_still_works(client, monkeypatch):
    monkeypatch.setattr(pin_login, "client_key", lambda request: request.headers.get("x-test-addr", "a"))
    for _ in range(10):
        post_pin(client, "0000", **{"x-test-addr": "a"})
    assert VIEW_COOKIE not in post_pin(client, PIN, **{"x-test-addr": "a"}).cookies          # braked
    r = post_pin(client, PIN, **{"x-test-addr": "b"})                                         # a stranger's failures do not lock others
    assert read_view_cookie(r.cookies.get(VIEW_COOKIE)) == "owner"


def test_cf_connecting_ip_believed_only_from_loopback_peer():
    assert pin_login.client_key(_req("127.0.0.1", **{"cf-connecting-ip": "203.0.113.9"})) == "203.0.113.9"
    assert pin_login.client_key(_req("::1", **{"cf-connecting-ip": "203.0.113.9"})) == "203.0.113.9"
    assert pin_login.client_key(_req("198.51.100.7", **{"cf-connecting-ip": "203.0.113.9"})) == "198.51.100.7"   # forged
    assert pin_login.client_key(_req("127.0.0.1", **{"cf-connecting-ip": "junk"})) == "unknown"


def test_ipv6_counts_by_slash_64():
    one = _req("127.0.0.1", **{"cf-connecting-ip": "2001:db8:1:2:aaaa:bbbb:cccc:dddd"})
    two = _req("127.0.0.1", **{"cf-connecting-ip": "2001:db8:1:2:1111:2222:3333:4444"})
    assert pin_login.client_key(one) == pin_login.client_key(two)


def test_token_signs_in_claude_read_only_and_has_own_counters(client):
    r = client.post("/signin/token", headers={"x-ilit-dev-token": TOKEN})
    assert r.status_code == 200 and read_view_cookie(r.cookies.get(VIEW_COOKIE)) == "claude"
    for _ in range(10):
        post_pin(client, "0000")
    assert client.post("/signin/token", headers={"x-ilit-dev-token": TOKEN}).status_code == 200


@pytest.mark.parametrize("token,expires", [("wrong", "2999-01-01"), ("", "2999-01-01"), (TOKEN, "2000-01-01"), (TOKEN, ""), (TOKEN, "soon")])
def test_bad_or_expired_token_refused(client, monkeypatch, token, expires):
    monkeypatch.setenv("ILIT_DEV_TOKEN_EXPIRES", expires)
    r = client.post("/signin/token", headers={"x-ilit-dev-token": token})
    assert r.status_code == 401 and VIEW_COOKIE not in r.cookies


def test_token_brake(client):
    for _ in range(10):
        client.post("/signin/token", headers={"x-ilit-dev-token": "bad"})
    assert client.post("/signin/token", headers={"x-ilit-dev-token": TOKEN}).status_code == 401


def test_logs_hold_no_pin_token_or_cookie(client, caplog):
    caplog.set_level(logging.DEBUG)
    post_pin(client, "9876", cookie="ilit_view=secretcookie")
    client.post("/signin/token", headers={"x-ilit-dev-token": "leakme-token"})
    log = caplog.text
    assert "9876" not in log and "leakme-token" not in log and "secretcookie" not in log and "wrong pin" in log


def test_corner_link_only_for_visitors_not_signed_in(client):
    assert 'id="devLink"' in client.get("/data-explorer").text
    client.cookies.set(VIEW_COOKIE, post_pin(client, PIN).cookies.get(VIEW_COOKIE))
    assert 'id="devLink"' not in client.get("/data-explorer").text


def test_corner_link_absent_when_switch_off(monkeypatch):
    monkeypatch.delenv("ILIT_DEMO_VIEW", raising=False)
    assert 'id="devLink"' not in TestClient(app).get("/data-explorer").text


def test_busy_cap_gives_plain_message_and_is_not_a_wrong_pin(client):
    assert pin_login._HASHING.acquire(blocking=False) and pin_login._HASHING.acquire(blocking=False)
    try:
        r = post_pin(client, PIN)                    # right PIN, but two hashes are already running
        assert "Could not sign in." in r.text and VIEW_COOKIE not in r.cookies
        assert not pin_login._fails["pin"]           # not counted: nobody is locked out by a flood
    finally:
        pin_login._HASHING.release()
        pin_login._HASHING.release()
    assert read_view_cookie(post_pin(client, PIN).cookies.get(VIEW_COOKIE)) == "owner"


def test_flood_of_bad_pins_from_many_addresses_leaves_health_answering(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setattr(pin_login, "client_key", lambda request: request.headers.get("x-test-addr", "a"))
    monkeypatch.setenv("ILIT_DEV_PIN_HASH", hash_pin(PIN))            # real cost (n=2^15)

    def bad(i):
        return post_pin(TestClient(app, follow_redirects=False), "0000", **{"x-test-addr": f"a{i}"}).status_code

    with ThreadPoolExecutor(20) as pool:
        futures = [pool.submit(bad, i) for i in range(50)]
        health = TestClient(app).get("/health")
        assert health.status_code == 200
        assert all(f.result() == 200 for f in futures)


def test_fail_table_does_not_grow_for_old_addresses(client):
    post_pin(client, "0000")
    pin_login._fails["pin"]["testclient"] = [time.time() - 10_000]
    pin_login._blocked("pin", "testclient", 10)
    assert "testclient" not in pin_login._fails["pin"]


def test_ipv4_mapped_ipv6_is_the_ipv4_address():
    assert pin_login.client_key(_req("127.0.0.1", **{"cf-connecting-ip": "::ffff:203.0.113.9"})) == "203.0.113.9"
