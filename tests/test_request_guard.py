"""The outermost request checks (backend/request_guard.py) and the fixes that go with them."""

import time

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend import member_login, pin_login, site_view
from backend.request_guard import SIGNIN_MAX_BODY, RequestGuard, body_limit, host_ok, static_path_ok


def _guarded_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestGuard)

    @app.get("/where")
    def where(request: Request):
        return {"path": request.url.path}

    @app.post("/login")
    async def login(request: Request):
        return {"n": len(await request.body())}

    @app.post("/upload")
    async def upload(request: Request):
        return {"n": len(await request.body())}

    return app


@pytest.mark.parametrize("value", ["www.ilit.ca", "dev.ilit.ca", "localhost:8001", "127.0.0.1:8001", "[::1]:8001", "testserver", "www.ilit.ca."])
def test_plain_hosts_pass(value):
    assert host_ok(value)


@pytest.mark.parametrize("value", ["www.ilit.ca/login?x=", "www.ilit.ca/health#", "a b", "www.ilit.ca@evil", "x:y:z", "-bad.ca", "www.ilit.ca\\x"])
def test_malformed_hosts_refused(value):
    assert not host_ok(value)


def test_host_with_a_path_is_refused_before_any_route():
    client = TestClient(_guarded_app())
    assert client.get("/where").json() == {"path": "/where"}
    response = client.get("/where", headers={"host": "www.ilit.ca/login?x="})
    assert response.status_code == 400


def test_signin_body_cap_and_upload_cap():
    client = TestClient(_guarded_app())
    assert client.post("/login", content=b"x" * 100).json() == {"n": 100}
    assert client.post("/login", content=b"x" * (SIGNIN_MAX_BODY + 1)).status_code == 413
    assert client.post("/upload", content=b"x" * (SIGNIN_MAX_BODY + 1)).status_code == 200
    assert body_limit("/login/") == SIGNIN_MAX_BODY and body_limit("/upload") > SIGNIN_MAX_BODY


def test_body_without_length_is_counted_and_stopped():
    client = TestClient(_guarded_app())

    def chunks():
        for _ in range(8):
            yield b"x" * 4096

    response = client.post("/login", content=chunks())   # sent chunked: no Content-Length
    assert response.status_code == 413


def test_negative_or_garbled_length_refused():
    client = TestClient(_guarded_app())
    assert client.post("/upload", content=b"", headers={"content-length": "abc"}).status_code == 400


@pytest.mark.parametrize("path", ["/\\\\evil.example\\share", "/C:/Windows/win.ini", "/a\x00b", "//evil/share"])
def test_static_paths_that_reach_outside_are_refused(path):
    assert not static_path_ok(path)


def test_ordinary_static_paths_pass():
    assert static_path_ok("/ibm-plex-sans/IBMPlexSans-Regular.woff2")


def test_site_static_mount_refuses_backslash_path():
    from backend import main

    client = TestClient(main.app, raise_server_exceptions=False)
    assert client.get("/fonts/%5C%5Cevil.example%5Cshare%5Cx.woff2").status_code == 404
    assert client.get("/vendor/C%3A%5CWindows%5Cwin.ini").status_code == 404


def test_member_gate_reads_the_served_path_not_the_host(monkeypatch):
    monkeypatch.setenv("ILIT_MEMBER_LOGIN", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", "s" * 40)
    app = FastAPI()

    @app.middleware("http")
    async def gate(request, call_next):
        refusal = member_login.gate(request)
        return refusal if refusal is not None else await call_next(request)

    @app.get("/private")
    def private():
        return {"ok": True}

    client = TestClient(app)   # no RequestGuard here, to test the gate alone
    response = client.get("/private", headers={"host": "testserver/login?x=", "accept": "application/json"})
    assert response.status_code == 401


def test_research_demo_closes_live_analysis_and_fc_activity(monkeypatch):
    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    monkeypatch.setenv("ILIT_RESEARCH_DEMO", "1")
    for path in ("/live-analysis", "/live-analysis/reader", "/live-analysis/reader-text", "/live-analysis/private/assets/private.js",
                 "/api/fc-activity/dashboard", "/api/fc-activity/timeline"):
        assert site_view.is_demo_closed(path), path
    for path in ("/data-explorer", "/workbench", "/workbench/api/pins", "/analytics/search/cases", "/cases/1/reader-data"):
        assert not site_view.is_demo_closed(path), path
    monkeypatch.delenv("ILIT_RESEARCH_DEMO")
    assert not site_view.is_demo_closed("/live-analysis")   # the plain demo keeps its Live reader preview


def test_pin_brake_for_all_addresses_spares_home(monkeypatch):
    monkeypatch.setattr(pin_login, "_global_pin_fails", [time.time()] * pin_login.GLOBAL_PIN_LIMIT)
    monkeypatch.setattr(pin_login.home_access, "is_home", lambda request: False)
    assert pin_login._global_pin_blocked(object())
    monkeypatch.setattr(pin_login.home_access, "is_home", lambda request: True)
    assert not pin_login._global_pin_blocked(object())
    monkeypatch.setattr(pin_login, "_global_pin_fails", [time.time() - pin_login.GLOBAL_WINDOW - 1] * pin_login.GLOBAL_PIN_LIMIT)
    monkeypatch.setattr(pin_login.home_access, "is_home", lambda request: False)
    assert not pin_login._global_pin_blocked(object())   # old failures age out
