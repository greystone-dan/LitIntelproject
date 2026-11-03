import time

import pytest
from fastapi.testclient import TestClient

from backend import site_view
from backend.judge_feature import hide_judge_profiles_in_page, judge_profiles_enabled
from backend.main import app
from backend.site_view import (
    CLAUDE_READ_ONLY_POSTS,
    VIEW_COOKIE,
    apply_demo_view_to_page,
    claude_may,
    is_demo_closed,
    make_view_cookie,
    read_view_cookie,
)

SECRET = "x" * 40

# Every route the demo view must close for a visitor with no cookie.
CLOSED_GET = [
    "/workbench", "/workbench/api/me", "/workbench/api/pins", "/docs", "/redoc", "/openapi.json",
    "/live-analysis", "/memo-citation-check", "/deidentify", "/research", "/citation-map", "/statutes",
    "/discussion-units-sandbox", "/citation-pass",
    "/api/fc-activity/timeline", "/api/fc-activity/breakdowns", "/api/fc-activity/flow", "/api/fc-activity/analytics",
    "/api/fc-activity/insights", "/api/fc-activity/judges", "/api/fc-activity/counsel", "/api/fc-activity/motions",
    "/api/fc-activity/dashboard", "/api/fc-activity/case?imm=IMM-1-20", "/api/fc-history", "/fc-history",
    "/api/judge-profiles", "/judges", "/saved-searches-ui", "/api/citation-intelligence/35874/judges",
]
CLOSED_POST = [
    "/live-analysis/analyze", "/live-analysis/reader", "/memo-citation-check", "/ingest", "/ingest/merge",
    "/citation-metrics/recompute", "/a2aj/citation-network/convert", "/workbench/api/signin", "/workbench/api/pins",
    "/saved-searches",
]


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", SECRET)
    monkeypatch.delenv("ILIT_JUDGE_PROFILES", raising=False)
    return TestClient(app, follow_redirects=False)


def test_default_is_unchanged_without_the_switch(monkeypatch):
    monkeypatch.delenv("ILIT_DEMO_VIEW", raising=False)
    client = TestClient(app, follow_redirects=False)
    assert client.get("/docs").status_code == 200
    assert client.get("/workbench/api/me").status_code != 404
    assert site_view.is_full_view()
    assert 'id="demoViewOff"' not in apply_demo_view_to_page("<html><head></head></html>")


@pytest.mark.parametrize("path", CLOSED_GET)
def test_every_closed_route_is_404_with_no_cookie(demo, path):
    assert demo.get(path).status_code == 404, path


@pytest.mark.parametrize("path", CLOSED_POST)
def test_closed_writes_are_404_with_no_cookie(demo, path):
    assert demo.post(path, json={}).status_code == 404, path


def test_demo_keeps_search_reader_and_health_open(demo):
    for path in ("/health", "/api/version", "/data-explorer", "/favicon.ico"):
        assert demo.get(path).status_code == 200, path
    assert not is_demo_closed("/api/citation-intelligence/35874/overview")
    assert not is_demo_closed("/analytics/search/cases")
    assert not is_demo_closed("/api/statute-library/acts")


def test_demo_page_hides_tabs_and_links(demo):
    html = demo.get("/data-explorer").text
    import re

    assert not re.search(r'<button[^>]*data-tab="(?:citation-intelligence|fc-history)"', html)
    assert 'id="demoViewOff"' in html and "ILIT_DEMO_VIEW" in html
    assert demo.get("/data-explorer").headers["vary"] == "Cookie"


def test_forged_and_expired_cookies_do_nothing(demo, monkeypatch):
    good = make_view_cookie("owner")
    assert read_view_cookie(good) == "owner"
    role, issued, sig = good.split(".")
    assert read_view_cookie(f"owner.{issued}.{'0' * 64}") is None
    assert read_view_cookie(f"claude.{issued}.{sig}") is None            # role swapped, signature no longer matches
    assert read_view_cookie("owner.1.2.3") is None and read_view_cookie("") is None and read_view_cookie(None) is None
    assert read_view_cookie(make_view_cookie("owner", now=int(time.time()) - 13 * 3600)) is None   # expired
    assert read_view_cookie(make_view_cookie("owner", now=int(time.time()) + 3600)) is None        # from the future
    monkeypatch.setenv("ILIT_VIEW_SECRET", "y" * 40)                                                # other key
    assert read_view_cookie(good) is None
    for bad in ("owner.1.0", "owner." + "9" * 30 + ".00"):
        demo.cookies.set(VIEW_COOKIE, bad)
        assert demo.get("/docs").status_code == 404
    demo.cookies.clear()


def test_missing_or_short_secret_fails_closed(monkeypatch):
    monkeypatch.setenv("ILIT_VIEW_SECRET", "short")
    with pytest.raises(ValueError):
        make_view_cookie("owner")
    monkeypatch.setenv("ILIT_VIEW_SECRET", SECRET)
    cookie = make_view_cookie("owner")
    monkeypatch.delenv("ILIT_VIEW_SECRET")
    assert read_view_cookie(cookie) is None


def test_owner_cookie_opens_full_view(demo):
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    assert demo.get("/docs").status_code == 200
    assert demo.get("/api/judge-profiles").status_code != 404
    assert demo.get("/workbench/api/me").status_code == 200
    resp = demo.get("/data-explorer")
    assert 'id="demoViewOff"' not in resp.text
    assert resp.headers["cache-control"] == "private, no-store" and resp.headers["vary"] == "Cookie"


def test_full_view_then_public_view_for_the_same_page(demo):
    page_full = None
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    page_full = demo.get("/data-explorer").text
    demo.cookies.clear()
    page_public = demo.get("/data-explorer").text
    import re

    tab = re.compile(r'<button[^>]*data-tab="judge-profile"')
    assert tab.search(page_full) and not tab.search(page_public)
    assert "judgeFeatureOff" in page_public and "judgeFeatureOff" not in page_full


def test_judge_flag_is_per_visitor_only_in_demo_mode(monkeypatch):
    monkeypatch.delenv("ILIT_JUDGE_PROFILES", raising=False)
    monkeypatch.delenv("ILIT_DEMO_VIEW", raising=False)
    assert judge_profiles_enabled() is False                      # today's behaviour
    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    assert judge_profiles_enabled() is False                      # demo view, no cookie
    token = site_view._role.set("owner")
    try:
        assert judge_profiles_enabled() is True
        assert judge_profiles_enabled(per_visitor=False) is False  # cached tour data never depends on a visitor
    finally:
        site_view._role.reset(token)


def test_claude_role_reads_and_runs_read_only_posts_only(demo):
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("claude"))
    assert demo.get("/docs").status_code == 200
    for path in ("/ingest", "/ingest/merge", "/citation-metrics/recompute", "/workbench/api/pins", "/workbench/api/signin",
                 "/saved-searches", "/a2aj/citation-network/convert", "/research"):
        assert demo.post(path, json={}).status_code == 403, path
    for method in ("put", "patch", "delete"):
        assert getattr(demo, method)("/workbench/api/pins/1").status_code == 403
    assert demo.post("/search", json={"query": "x"}).status_code != 403
    assert demo.get("/docs").headers["cache-control"] == "private, no-store"


def test_every_route_that_changes_something_is_refused_for_claude_unless_listed():
    changing = {
        (route.path, m)
        for route in app.routes
        for m in (getattr(route, "methods", None) or ())
        if m not in ("GET", "HEAD", "OPTIONS")
    }
    assert changing, "route list is empty"
    allowed = {path for path, method in changing if method == "POST" and claude_may(method, path)}
    assert allowed == CLAUDE_READ_ONLY_POSTS & {p for p, _ in changing}
    assert CLAUDE_READ_ONLY_POSTS <= {p for p, _ in changing}, "an allowlisted route no longer exists"
    for path, method in changing:
        if path not in CLAUDE_READ_ONLY_POSTS:
            assert not claude_may(method, path), (method, path)


def test_cached_tour_data_ignores_the_visitor(monkeypatch):
    from backend.site_tour import tour_steps

    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    monkeypatch.delenv("ILIT_JUDGE_PROFILES", raising=False)
    tour_steps.cache_clear()
    token = site_view._role.set("owner")
    try:
        ids = {s["id"] for s in tour_steps()["steps"]}
    finally:
        site_view._role.reset(token)
        tour_steps.cache_clear()
    assert "sh-judges" not in ids


def test_demo_page_hides_save_search_and_saved_searches(demo):
    html = demo.get("/data-explorer").text
    head = html.split('id="demoViewOff">')[1].split("</style>")[0]
    assert "#saveCurrentSearch" in head and 'a[href^="/saved-searches"]' in head


def test_vary_keeps_inner_values_and_adds_cookie():
    import asyncio

    seen = []

    async def send(message):
        seen.append(message)

    wrapped = site_view.SiteViewMiddleware._vary(send, private=False)
    asyncio.run(wrapped({"type": "http.response.start", "status": 200, "headers": [(b"vary", b"Accept-Encoding, Origin")]}))
    assert seen[0]["headers"] == [(b"vary", b"Accept-Encoding, Origin, Cookie")]
    seen.clear()
    asyncio.run(wrapped({"type": "http.response.start", "status": 200, "headers": [(b"Vary", b"cookie")]}))
    assert seen[0]["headers"] == [(b"vary", b"cookie")]
