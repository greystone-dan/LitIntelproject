"""Guards the full ("dev") site while the demo view is built: nothing the site had at main aa3a82d
(tag dev-baseline-2026-11-04) may disappear. The fixtures in tests/fixtures/baseline/ change only with
Daniel's own words (a deletion); a PR must not regenerate them to make this test pass.
Routes and tabs only: a page whose content is quietly rewritten is not caught here, so keep "gate, do not delete"
and walk the owner view at each demo deploy."""
import json
import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.site_view import VIEW_COOKIE, is_demo_closed, make_view_cookie

FIX = Path(__file__).parent / "fixtures" / "baseline"
ROUTES = json.loads((FIX / "routes.json").read_text())["routes"]
TABS = json.loads((FIX / "tabs.json").read_text())["tabs"]


def _registered():
    return {f"{m} {r.path}" for r in app.routes if hasattr(r, "methods") and r.methods for m in r.methods}


def test_every_baseline_route_is_still_registered():
    missing = sorted(set(ROUTES) - _registered())
    assert not missing, f"routes removed from the full site: {missing}"


def test_owner_view_keeps_every_baseline_tab(monkeypatch):
    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", "x" * 40)
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    html = client.get("/data-explorer").text
    shown = set(re.findall(r'<button[^>]*data-tab="([^"]+)"', html))
    assert not (set(TABS) - shown), f"tabs missing in the owner view: {sorted(set(TABS) - shown)}"


CLOSED = sorted(p.split(" ", 1)[1] for p in ROUTES if p.startswith("GET ") and "{" not in p and is_demo_closed(p.split(" ", 1)[1]))


@pytest.mark.parametrize("path", CLOSED)
def test_closed_routes_are_404_without_cookie_and_not_404_with_it(monkeypatch, path):
    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", "x" * 40)
    client = TestClient(app, follow_redirects=False, raise_server_exceptions=False)
    assert client.get(path).status_code == 404, path
    client.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    assert client.get(path).status_code != 404, path
