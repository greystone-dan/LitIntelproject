import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from backend import dev_login
from backend.main import app
from backend.site_view import VIEW_COOKIE

DOMAIN = "ilit-team.cloudflareaccess.com"
AUD = "a" * 64
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KID = "kid-1"


def token(claims=None, key=KEY, kid=KID, alg="RS256", **override):
    now = int(time.time())
    body = {"iss": f"https://{DOMAIN}", "aud": [AUD], "iat": now, "exp": now + 600, "email": "daniel@example.com"}
    body.update(claims or {})
    body.update(override)
    return jwt.encode({k: v for k, v in body.items() if v is not None}, key, algorithm=alg, headers={"kid": kid})


def service_token(client_id="claude-client-id.access", **override):
    return token({"email": None, "common_name": client_id}, **override)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", "s" * 40)
    monkeypatch.setenv("ILIT_ACCESS_TEAM_DOMAIN", DOMAIN)
    monkeypatch.setenv("ILIT_ACCESS_AUD", AUD)
    monkeypatch.setenv("ILIT_OWNER_EMAILS", "Daniel@Example.com, other@example.com")
    monkeypatch.setenv("ILIT_CLAUDE_TOKEN_IDS", "claude-client-id.access")
    monkeypatch.delenv("ILIT_JUDGE_PROFILES", raising=False)
    monkeypatch.setattr(dev_login, "_fetch_keys", lambda domain: {KID: KEY.public_key()})
    dev_login._keys_cache.clear()
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


def login(client, tok):
    return client.get("/dev", headers={"cf-access-jwt-assertion": tok} if tok is not None else {})


def test_owner_token_issues_owner_cookie_and_opens_full_view(client):
    response = login(client, token())
    assert response.status_code == 303 and response.headers["location"] == "/data-explorer"
    cookie = response.headers["set-cookie"].lower()
    assert VIEW_COOKIE in cookie and "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    assert response.headers["cache-control"] == "private, no-store"
    assert client.get("/docs").status_code == 200           # the cookie opened the full view
    assert client.get("/api/judge-profiles").status_code != 404


def test_service_token_issues_read_only_claude_cookie(client):
    assert login(client, service_token()).status_code == 303
    assert client.get("/docs").status_code == 200
    assert client.post("/ingest", json={}).status_code == 403
    assert client.post("/workbench/api/pins", json={}).status_code == 403
    assert client.post("/search", json={"query": "x"}).status_code != 403


def _hs256():
    return jwt.encode({"aud": [AUD], "iss": f"https://{DOMAIN}", "exp": int(time.time()) + 600, "email": "daniel@example.com"}, "k" * 40, algorithm="HS256", headers={"kid": KID})


# Named builders, not token strings: pytest-xdist needs every worker to collect the same test ids.
BAD_TOKENS = {
    "no_header": lambda: None,
    "empty": lambda: "",
    "garbage": lambda: "not.a.token",
    "other_application": lambda: token(aud=["b" * 64]),
    "wrong_issuer": lambda: token(iss="https://evil.cloudflareaccess.com"),
    "expired": lambda: token(exp=int(time.time()) - 10, iat=int(time.time()) - 700),
    "other_signing_key": lambda: token(key=OTHER_KEY),
    "unknown_kid": lambda: token(kid="unknown-kid"),
    "email_not_listed": lambda: token(email="stranger@example.com"),
    "service_client_not_listed": lambda: service_token(client_id="someone-elses-client.access"),
    "no_identity": lambda: token({"email": None, "common_name": None}),
    "hs256": _hs256,
}


@pytest.mark.parametrize("name", sorted(BAD_TOKENS))
def test_every_bad_token_is_404_and_sets_no_cookie(client, name):
    response = login(client, BAD_TOKENS[name]())
    assert response.status_code == 404
    assert VIEW_COOKIE not in response.headers.get("set-cookie", "")
    assert client.get("/docs").status_code == 404


def test_unsigned_token_is_refused(client):
    now = int(time.time())
    unsigned = jwt.encode({"aud": [AUD], "iss": f"https://{DOMAIN}", "iat": now, "exp": now + 600, "email": "daniel@example.com"}, None, algorithm="none", headers={"kid": KID})
    assert login(client, unsigned).status_code == 404


def test_missing_settings_fail_closed(client, monkeypatch):
    tok = token()
    for name in ("ILIT_ACCESS_AUD", "ILIT_ACCESS_TEAM_DOMAIN", "ILIT_VIEW_SECRET", "ILIT_OWNER_EMAILS"):
        monkeypatch.delenv(name)
        assert login(client, tok).status_code == 404, name
        monkeypatch.setenv(name, {"ILIT_ACCESS_AUD": AUD, "ILIT_ACCESS_TEAM_DOMAIN": DOMAIN, "ILIT_VIEW_SECRET": "s" * 40, "ILIT_OWNER_EMAILS": "daniel@example.com"}[name])
    assert login(client, tok).status_code == 303


def test_dev_is_404_when_demo_view_is_off(client, monkeypatch):
    monkeypatch.delenv("ILIT_DEMO_VIEW")
    assert login(client, token()).status_code == 404


def test_header_alone_on_another_path_unlocks_nothing(client):
    for path in ("/docs", "/workbench/api/me", "/data-explorer", "/health"):
        client.get(path, headers={"cf-access-jwt-assertion": token()})
    assert VIEW_COOKIE not in client.cookies
    assert client.get("/docs").status_code == 404


def test_logout_clears_cookie(client):
    login(client, token())
    assert client.get("/docs").status_code == 200
    assert client.get("/dev/logout").status_code == 303
    assert client.get("/docs").status_code == 404


def test_key_fetch_failure_is_not_signed_in(client, monkeypatch):
    def boom(domain):
        raise RuntimeError("network down")

    monkeypatch.setattr(dev_login, "_fetch_keys", boom)
    assert login(client, token()).status_code == 404


def test_unknown_kid_refetches_at_most_once_a_minute(client, monkeypatch):
    calls = []

    def counting(domain):
        hit = dev_login._keys_cache.get(domain)
        if hit and hit[0] > time.time():          # the real function answers from its cache like this
            return hit[2]
        calls.append(domain)
        dev_login._keys_cache[domain] = (time.time() + 3600, time.time(), {KID: KEY.public_key()})
        return {KID: KEY.public_key()}

    monkeypatch.setattr(dev_login, "_fetch_keys", counting)
    dev_login._keys_cache.clear()
    for _ in range(5):
        assert login(client, token(kid="unknown-kid")).status_code == 404
    assert len(calls) == 1                       # one fetch; unknown ids within a minute do not refetch
    dev_login._keys_cache[DOMAIN] = (time.time() + 3600, time.time() - 61, {KID: KEY.public_key()})
    assert login(client, token(kid="unknown-kid")).status_code == 404
    assert len(calls) == 2                       # a minute later one refetch is allowed


def test_real_fetch_parses_a_published_jwk_set(monkeypatch):
    import json

    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
    jwk.update({"kid": KID, "use": "sig", "alg": "RS256"})

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"keys": [jwk, {"kty": "EC", "kid": "ignored"}], "public_cert": {}}

    import httpx

    seen = []
    monkeypatch.setattr(httpx, "get", lambda url, timeout: seen.append(url) or Reply())
    dev_login._keys_cache.clear()
    keys = dev_login._fetch_keys(DOMAIN)
    assert list(keys) == [KID] and seen == [f"https://{DOMAIN}/cdn-cgi/access/certs"]
    assert dev_login._fetch_keys(DOMAIN) is keys and len(seen) == 1       # second call comes from the cache
    claims = jwt.decode(token(), key=keys[KID], algorithms=["RS256"], audience=AUD, issuer=f"https://{DOMAIN}")
    assert claims["email"] == "daniel@example.com"
