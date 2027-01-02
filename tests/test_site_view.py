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
    "/memo-citation-check", "/deidentify", "/research", "/citation-map", "/statutes",
    "/discussion-units-sandbox", "/citation-pass", "/cases/23379/citation-pass", "/cases/23379/citation-pass/detail",
    "/api/fc-activity/judges", "/api/fc-activity/counsel", "/api/fc-activity/flow", "/api/fc-activity/case?imm=IMM-1-20", "/api/fc-history", "/fc-history",
    "/api/fc-activity/dashboard?judge=Smith", "/api/fc-activity/dashboard?counsel=Jones", "/api/fc-activity/motions?judge=x",
    "/api/judge-profiles", "/judges", "/saved-searches-ui", "/api/citation-intelligence/35874/judges",
    "/analytics/explorer?group_by=judge", "/analytics/explorer?split_by=judge&limit=2", "/analytics/explorer?group_by=court&split_by=judge",
    "/analytics/explorer/?group_by=court&group_by=judge",
    "/testing", "/prototype", "/prototype/cases", "/lab", "/tag-finder", "/search/tags/similar?case_id=1", "/quick-search", "/inventory", "/roadmap/internal.json",
    "/analytics/explorer", "/analytics/explorer?group_by=court&limit=50", "/analytics/explorer?group_by=court&split_by=government_outcome",
    "/analytics/explorer?group_by=court&limit=abc", "/analytics/explorer?group_by=court&limit=1&extra=1",
    "/analytics/explorer?group_by=court&limit=1&limit=50", "/analytics/explorer?group_by=court&limit=50&limit=1",
    "/analytics/explorer?group_by=court&group_by=court&limit=1", "/analytics/explorer?group_by=court&limit=01", "/analytics/explorer?group_by=court&limit=0",
    "/analytics/explorer?group_by=court",
]
CLOSED_POST = [
    "/live-analysis/analyze", "/live-analysis/resolve", "/live-analysis/issue-matches", "/memo-citation-check", "/ingest", "/ingest/merge",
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
    assert not is_demo_closed("/cases/23379")
    assert not is_demo_closed("/analytics/search/cases")
    assert not is_demo_closed("/api/statute-library/acts")


def test_demo_page_hides_tabs_and_links(demo):
    html = demo.get("/data-explorer").text
    import re

    assert not re.search(r'<button[^>]*data-tab="(?:citation-intelligence|fc-history)"', html)
    assert 'id="demoViewOff"' in html and "ILIT_DEMO_VIEW" in html
    assert demo.get("/data-explorer").headers["vary"] == "Cookie"


def test_reader_greys_the_full_citation_intelligence_button_in_the_demo(demo):
    # The reader's Intelligence side panel links to a page the demo closes: in the demo it is a grey label, not a link.
    html = demo.get("/data-explorer").text
    assert "span.v6-link.v6-link-off{" in html
    assert "window.ILIT_DEMO_VIEW?'<span class=\"v6-link v6-link-off\"" in html
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    assert "span.v6-link.v6-link-off{" not in demo.get("/data-explorer").text   # the signed-in view keeps the live link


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


# ---- DEV VIEW bar and sign-out ----
def _cookie_client(role):
    c = TestClient(app, follow_redirects=False)
    c.cookies.set(VIEW_COOKIE, make_view_cookie(role))
    return c


def test_bar_added_to_html_for_cookie_holder(demo):
    r = _cookie_client("owner").get("/data-explorer")
    assert r.status_code == 200 and 'id="devViewBar"' in r.text and "DEV VIEW" in r.text and "owner" in r.text
    assert 'href="/signin/logout"' in r.text and r.text.count('id="devViewBar"') == 1
    assert int(r.headers["content-length"]) == len(r.content)
    assert 'id="devLink"' not in r.text
    assert "claude" in _cookie_client("claude").get("/data-explorer").text.split('id="devViewBar"')[1][:400]


def test_no_bar_without_cookie_and_corner_link_instead(demo):
    r = TestClient(app).get("/data-explorer")
    assert 'id="devViewBar"' not in r.text and 'id="devLink"' in r.text


def test_no_bar_when_switch_off(monkeypatch):
    monkeypatch.delenv("ILIT_DEMO_VIEW", raising=False)
    monkeypatch.setenv("ILIT_VIEW_SECRET", SECRET)
    c = TestClient(app)
    c.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    assert 'id="devViewBar"' not in c.get("/data-explorer").text


def test_no_bar_on_json(demo):
    r = _cookie_client("owner").get("/api/version")
    assert "json" in r.headers["content-type"] and b"devViewBar" not in r.content


def test_no_bar_on_non_get(demo):
    r = _cookie_client("owner").post("/signin/token")
    assert b"devViewBar" not in r.content


def test_bar_skips_streaming_downloads_and_non_200():
    import asyncio

    from backend.site_view import SiteViewMiddleware

    async def run(start_headers, chunks, status=200):
        out = []

        async def send(m):
            out.append(m)

        wrapped = SiteViewMiddleware._bar(send, "owner")
        await wrapped({"type": "http.response.start", "status": status, "headers": start_headers})
        for i, ch in enumerate(chunks):
            await wrapped({"type": "http.response.body", "body": ch, "more_body": i < len(chunks) - 1})
        return b"".join(m.get("body", b"") for m in out if m["type"] == "http.response.body")

    html = [(b"content-type", b"text/html; charset=utf-8")]
    page = b"<html><body><p>x</p></body></html>"
    assert b"devViewBar" in asyncio.run(run(html, [page]))
    assert asyncio.run(run(html, [page[:15], page[15:]])).count(b"devViewBar") == 1                  # chunked
    assert asyncio.run(run(html, [b"<html><bo", b"dy>x</body>"])).count(b"devViewBar") == 1         # tag split
    assert b"devViewBar" not in asyncio.run(run(html + [(b"content-disposition", b"attachment")], [page]))  # download
    assert b"devViewBar" not in asyncio.run(run(html + [(b"content-encoding", b"gzip")], [page]))
    assert b"devViewBar" not in asyncio.run(run(html, [page], status=404))
    assert b"devViewBar" not in asyncio.run(run([(b"content-type", b"application/json")], [page]))


def test_sign_out_clears_cookie_and_goes_to_demo(demo):
    r = _cookie_client("owner").get("/signin/logout")
    assert r.status_code == 303 and r.headers["location"] == "/data-explorer"
    assert "no-store" in r.headers["cache-control"]
    set_cookie = r.headers["set-cookie"].lower()
    assert VIEW_COOKIE in set_cookie and ("max-age=0" in set_cookie or "1970" in set_cookie)


def test_sign_out_is_404_when_switch_off(monkeypatch):
    monkeypatch.delenv("ILIT_DEMO_VIEW", raising=False)
    assert TestClient(app, follow_redirects=False).get("/signin/logout").status_code == 404


def test_demo_page_has_no_experimental_intelligence_or_dev_controls(demo):
    import re

    html = demo.get("/data-explorer").text
    assert 'id="siteExperimentalToggle"' not in html and 'id="readerExperimentalToggle"' not in html
    assert not re.search(r'<button[^>]*data-group="(?:intel|dev)"', html)
    assert not re.search(r'<button[^>]*data-tab="(?:judge-profile|fc-analytics|soon-home|dev-[a-z-]+)"', html)
    assert not re.search(r'<a[^>]*class="primary-link"[^>]*href="/workbench"', html)
    assert "!window.ILIT_DEMO_VIEW&&localStorage.getItem('ilit.reader.experimental')" in html
    assert "setItem('ilit.reader.experimental','0')}catch(e)" not in html
    assert 'data-tab="search"' in html  # basic search and the filters stay


def test_owner_page_keeps_experimental_and_intelligence_controls(demo):
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    html = demo.get("/data-explorer").text
    assert 'id="siteExperimentalToggle"' in html
    assert 'data-group="intel"' in html and 'data-group="dev"' in html


def test_coming_soon_tab_has_three_subtabs_and_preview_badges(demo):
    import re

    html = demo.get("/data-explorer").text
    assert re.search(r'<button[^>]*data-group="csoon"[^>]*>Coming Soon</button>', html)
    for key in ("cs-roadmap", "cs-live", "cs-fc"):
        assert f'data-tab="{key}"' in html, key
    assert 'data-tab="cs-concepts"' not in html  # Future concepts stays on the signed-in side
    assert ">Where iLit is going</button>" in html and ">About this demo</button>" not in html
    assert html.count('class="pv-badge">PREVIEW<') == 2
    assert 'data-tab="roadmap-overview"' not in html  # Home is About only
    assert "Live Analysis (demo)" not in html
    assert "pitchSoon[k]=pitchSoon['cs-roadmap']" in html
    assert "<strong>PREVIEW.</strong> Demonstration only. Not to be used for work yet." in html  # one sentence, as on the Live reader
    page = demo.get("/live-analysis")
    assert page.status_code == 200 and page.headers["vary"] == "Cookie"
    live = page.text
    assert "Demonstration only. Not to be used for work yet." in live
    assert "not sent to any AI or third party" in live
    assert 'id="laPath"' in live and "Where your document goes" in live and "not sent to any AI model, and not passed on" in live
    bar = live[live.index('<header class="topbar">'): live.index("</header>")]
    assert "Statistics" not in bar and "Workbench" not in bar and ">Lab<" not in bar
    assert "Home" in bar and "Research" in bar and "Coming Soon" in bar
    assert 'id="siteExperimentalToggle"' not in live
    assert "#laPinAll" in live and 'id="devLink"' in live
    assert demo.get("/roadmap/future-concepts").status_code == 200


def test_fc_activity_opens_without_judge_or_counsel_data(demo):
    for path in ("timeline", "breakdowns", "analytics", "insights", "motions", "dashboard"):
        assert not is_demo_closed(f"/api/fc-activity/{path}"), path
    for path in ("judges", "counsel", "case", "flow"):  # flow scans every classified file (about 30 s); nothing on the site calls it
        assert is_demo_closed(f"/api/fc-activity/{path}"), path
    for path in ("dashboard", "timeline", "analytics", "insights"):
        for param in ("judge", "counsel"):
            assert demo.get(f"/api/fc-activity/{path}?{param}=x").status_code == 404, (path, param)
    assert site_view.fc_person_filter_refused("/api/fc-activity/dashboard", b"year_from=2015&judge=x")
    assert not site_view.fc_person_filter_refused("/api/fc-activity/dashboard", b"year_from=2015")
    html = demo.get("/data-explorer").text
    assert ".fcx-card:has(#fcxJudges)" in html


def test_owner_still_gets_judge_and_counsel_routes_and_the_old_home_tab(demo):
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    html = demo.get("/data-explorer").text
    assert 'data-tab="roadmap-overview"' in html and 'data-group="csoon"' not in html
    assert not site_view.is_demo_closed("/live-analysis")
    assert not site_view.fc_person_filter_refused("/api/fc-activity/dashboard", b"") 


def test_live_analysis_routes_that_read_only_are_open_and_writers_stay_closed(demo):
    assert not is_demo_closed("/live-analysis")
    for path in ("/live-analysis/reader", "/live-analysis/reader-text"):
        assert not is_demo_closed(path), path
    for path in ("/live-analysis/analyze", "/live-analysis/resolve", "/live-analysis/issue-matches"):
        assert is_demo_closed(path), path
        assert demo.post(path).status_code == 404, path


def test_owner_sees_the_normal_live_analysis_page(demo):
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    html = demo.get("/live-analysis").text
    assert "demoLiveBanner" not in html and "Intelligence / Statistics" in html


def _internal_anchor_paths(html):
    import re
    from urllib.parse import urlparse

    return {urlparse(m.replace("&amp;", "&")).path for m in re.findall(r'<a\b[^>]*?\shref=["\'](/[^"\']*)["\']', html)}


def test_demo_pages_grey_out_links_to_closed_pages(demo):
    for page in ("/data-explorer", "/live-analysis"):
        html = demo.get(page).text
        dead = [p for p in _internal_anchor_paths(html) if is_demo_closed(p)]
        assert not dead, (page, dead)
        assert "data-demo-greyed" in html
        assert "a[data-demo-greyed]" in html


def test_owner_pages_keep_their_links_live(demo):
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    html = demo.get("/data-explorer").text
    assert "data-demo-greyed" not in html
    assert any(is_demo_closed(p) for p in _internal_anchor_paths(html))


def test_roadmap_frames_grey_links_to_closed_pages_in_demo_only(demo):
    for path in ("/roadmap/coming-soon", "/roadmap/future-overview", "/roadmap/future-concepts", "/roadmap/concept-mockups"):
        html = demo.get(path).text
        dead = [p for p in _internal_anchor_paths(html) if is_demo_closed(p)]
        assert not dead, (path, dead)
        assert demo.get(path).headers["vary"] == "Cookie"
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    assert "data-demo-greyed" not in demo.get("/roadmap/coming-soon").text


def test_demos_move_from_roadmap_to_future_concepts(demo):
    roadmap = demo.get("/roadmap/coming-soon").text
    assert 'id="s6"' not in roadmap and "coming-soon-demo" not in roadmap
    assert 'id="demoPhases"' in roadmap and 'id="s5"' not in roadmap  # the demo gets the short page
    shell = demo.get("/roadmap/future-concepts")
    assert shell.status_code == 200
    html = shell.text
    for key in ("overview", "library", "tags", "coverage", "teams", "ai", "reader", "scc", "decision", "draft"):
        assert f"['{key}'," in html, key
    assert "<strong>CONCEPT.</strong>" in html and "not working features" in html
    for path in ("/roadmap/future-overview", "/roadmap/concept-mockups", "/roadmap/coming-soon-demo"):
        assert demo.get(path).status_code == 200, path
    mockups = demo.get("/roadmap/concept-mockups").text
    assert "invented cases and invented figures" in mockups and "fetch(" not in mockups
    explorer = demo.get("/data-explorer").text
    assert "pitchSoon['roadmap-demos']=pitchSoon['cs-roadmap']" in explorer


def test_owner_roadmap_page_keeps_its_demos_section(demo):
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    html = demo.get("/roadmap/coming-soon").text
    assert 'id="s6"' in html and "coming-soon-demo" in html
    assert 'id="demoPhases"' not in html  # the signed-in site keeps the full Roadmap, untouched


def test_demo_home_is_the_short_one_and_the_owner_keeps_the_full_home(demo):
    html = demo.get("/data-explorer").text
    assert 'id="homeButtons"' in html and 'id="homeSearchLib"' in html
    assert "Where AI is used at all" not in html and "AI notes (optional)" not in html and "decisions and counting" not in html
    assert "Private for now" not in html and 'id="homeConnects"' not in html
    assert "toFixed(2)" in html  # 1.53 million, not 1.5 million
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    full = demo.get("/data-explorer").text
    assert 'id="homeConnects"' in full and "decisions and counting" in full and 'id="homeSearchLib"' not in full


def test_demo_about_page_has_no_dates_and_no_ai_claims_beyond_none_used(demo):
    html = demo.get("/roadmap/coming-soon").text
    for needle in ("Proof of concept", "Research tool", "Government servers", "Drafting support", "None is approved", "No AI when you search"):
        assert needle in html, needle
    assert "2027" not in html and "Feb" not in html and "Dec" not in html


def test_server_path_diagram_is_not_added_to_the_in_browser_page(monkeypatch):
    monkeypatch.setattr(site_view, "is_full_view", lambda: False)
    server_page = '<header class="topbar">x</header><div class="la-privacy">n</div></head></body>'
    private_page = server_page.replace('<div class="la-privacy"', '<div class="la-privacy"><details id="laPathPrivate"></details>', 1)
    assert 'id="laPath"' in site_view.apply_demo_view_to_live_page(server_page)
    out = site_view.apply_demo_view_to_live_page(private_page)
    assert 'id="laPathPrivate"' in out and 'id="laPath"' not in out


def test_demo_live_reader_is_the_in_browser_page_when_switched_on(demo, monkeypatch):
    monkeypatch.setenv("ILIT_BROWSER_LIVE", "1")
    page = demo.get("/live-analysis")
    assert page.status_code == 200
    html = page.text
    assert "window.ilitPrivateRead" in html and 'id="laPathPrivate"' in html and 'id="laPath"' not in html
    assert "Demonstration only. Not to be used for work yet." in html
    banner = html[html.index('id="demoLiveBanner"'): html.index('id="laNotices"')]
    assert "Only the names of cited cases and statutes are sent to the site" in banner and "carried by Cloudflare" in banner
    assert "not sent to any AI or third party" not in banner and "Results are experimental and unchecked." in banner
    # no path that sends the document to the server
    for upload in ("'/live-analysis/reader'", "'/live-analysis/reader-text'", "/live-analysis/analyze", "/live-analysis/resolve", "/live-analysis/issue-matches"):
        assert upload not in html, upload
    assert demo.get("/live-analysis/private/assets/private.js").status_code == 200
    # one banner before the paste box: the privacy note and the path strip sit, in full, behind one closed link
    fold = html.index('id="laNotices"')
    assert html.index('id="demoLiveBanner"') < fold < html.index('class="la-privacy"') < html.index('id="laPathPrivate"')
    assert 'id="laNotices"' in html and '<details class="la-fold" id="laNotices" open' not in html
    assert "Prototype:" in html and "party names are sent" in html  # what is sent stays stated in full
    assert 'id="devLink"' in html and "data-demo-greyed" in html  # the Dev link and greyed dead links are on this page too
    owner = _cookie_client("owner")
    assert 'id="devViewBar"' in owner.get("/live-analysis/private").text  # a signed-in owner still sees the DEV bar on it
    assert demo.post("/live-analysis/analyze", files={"file": ("a.txt", b"x")}).status_code == 404
    assert demo.post("/live-analysis/reader-text", json={"text": "x"}).status_code == 404
    assert demo.post("/live-analysis/reader", files={"file": ("a.txt", b"x")}).status_code == 404


def test_demo_live_reader_stays_the_server_page_when_switched_off(demo, monkeypatch):
    monkeypatch.delenv("ILIT_BROWSER_LIVE", raising=False)
    html = demo.get("/live-analysis").text
    assert 'id="laPath"' in html and 'id="laPathPrivate"' not in html and "ilitPrivateRead" not in html
    assert demo.get("/live-analysis/private").status_code == 404
    assert not site_view.is_demo_closed("/live-analysis/reader-text")  # today's server reader stays open to the demo
    assert demo.post("/live-analysis/lookup", json={"cases": [], "statutes": []}).status_code == 404
    # a bare POST with no body is 404 as well, not a 422 that would show the route exists
    assert demo.post("/live-analysis/lookup").status_code == 404 and demo.post("/live-analysis/pinpoints").status_code == 404


def test_tour_warm_up_skips_the_server_reader_when_the_in_browser_reader_is_on(monkeypatch):
    from backend import site_tour

    def posts():
        site_tour.tour_steps.cache_clear()
        return [w.get("post") for w in site_tour.tour_steps().get("warm", []) if isinstance(w, dict) and w.get("post")]

    monkeypatch.delenv("ILIT_BROWSER_LIVE", raising=False)
    assert "/live-analysis/reader" in posts()  # today's warm-up is unchanged
    monkeypatch.setenv("ILIT_BROWSER_LIVE", "1")
    assert "/live-analysis/reader" not in posts()  # the demo closes that route for visitors, so do not ask for it
    site_tour.tour_steps.cache_clear()


def test_demo_keeps_the_explorer_startup_call_and_the_signed_in_view_keeps_all(demo, monkeypatch):
    from backend.site_view import explorer_statistics_refused

    assert not explorer_statistics_refused("/analytics/explorer", b"group_by=court&limit=1")
    assert explorer_statistics_refused("/analytics/explorer", b"")            # no limit: the route returns 50 rows
    assert explorer_statistics_refused("/analytics/explorer", b"group_by=court&limit=2")
    assert explorer_statistics_refused("/analytics/explorer", b"group_by=court&limit=1&limit=50")   # the route reads the last one
    assert explorer_statistics_refused("/analytics/explorer", b"group_by=court&group_by=court&limit=1")
    assert not explorer_statistics_refused("/analytics/search/cases", b"query=x")
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    assert demo.get("/lab").status_code != 404
    demo.cookies.clear()


@pytest.mark.parametrize("query", [
    "judge=Smith&decision_outcome=granted", "judge=Smith&government_outcome=lost", "query=x&judge=Smith&decision_outcome=dismissed&limit=1",
])
def test_search_refuses_judge_with_outcome_for_visitors(demo, query):
    assert demo.get(f"/analytics/search/cases?{query}").status_code == 404, query


@pytest.mark.parametrize("query", ["judge=Smith", "", "judge=Smith&court=FC", "court=FC&year=2020"])
def test_search_facets_refuse_judge_for_visitors(demo, query):
    refused = site_view.search_judge_slice_refused("/analytics/search/facets", query.encode())
    assert refused == ("judge" in query)
    if refused:
        assert demo.get(f"/analytics/search/facets?{query}").status_code == 404


def test_search_keeps_judge_box_and_outcome_filter_apart():
    refused = site_view.search_judge_slice_refused
    assert not refused("/analytics/search/cases", b"judge=Smith")
    assert not refused("/analytics/search/cases", b"decision_outcome=granted&court=FC")
    assert not refused("/analytics/search/cases", b"government_outcome=won")
    assert refused("/analytics/search/cases", b"judge=Smith&decision_outcome=granted")
    assert refused("/analytics/search/tags", b"judge=Smith&decision_outcome=granted")  # any path, not a list
    assert refused("/anything", b"%6Audge=Smith&government_outcome=won")  # encoded name is no bypass


@pytest.mark.parametrize(("query", "refused"), [
    ("query=judge%3ASmith+outcome%3Adismissed", True), ("q=JUDGE%3ASmith+AND+outcome%3Aallowed", True),
    ("query=outcome%3Adismissed&judge=Smith", True), ("query=judge%3ASmith&government_outcome=won", True),
    ("judge=Smith&tags=application_dismissed", True), ("judge=Smith&tags=credibility,appeal+is+allowed", True),
    ("judge=Smith&tags=proceeding.judicial_review.disposition_of_the_application.application_allowed", True),
    ("judge=Smith&tags=credibility%7Cappeal_is_allowed", True), ("judge=Smith&tags=stay_is_dismissed", True), ("judge=Smith&tags=stay_of_removal", False),
    ("query=judge%3ASmith&tags=Motion+dismissed", True), ("query=application+dismissed&judge=Smith", True),
    ("query=judge%3A%22Smith%22+%22application+is+dismissed%22", True),
    ("query=judge%3ASmith", False), ("query=judge%3ASmith+credibility", False), ("judge=Smith&tags=credibility", False),
    ("query=outcome%3Adismissed", False), ("query=the+judge+dismissed+it&tags=application_dismissed", False),
])
def test_a_judge_with_a_result_typed_or_picked_as_a_topic_is_refused(demo, query, refused):
    assert site_view.search_judge_slice_refused("/analytics/search/cases", query.encode()) is refused
    if refused:
        assert demo.get(f"/analytics/search/cases?{query}").status_code == 404


def test_owner_cookie_still_allowed_judge_outcome_and_citation_pass(demo, monkeypatch):
    demo.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    assert not demo.get("/cases/23379/citation-pass").status_code == 404
    assert not demo.get("/analytics/search/facets?judge=Smith").status_code == 404


@pytest.mark.parametrize("path", [
    "/search/export.docx", "/search/export.csv", "/api/citation-intelligence/35874/table", "/analytics/search/tags",
    "/analytics/search/citation-stats", "/analytics/search/cases",
])
@pytest.mark.parametrize("outcome", ["decision_outcome=granted", "government_outcome=won"])
def test_judge_with_outcome_is_404_on_every_search_path(demo, path, outcome):
    assert demo.get(f"{path}?judge=Smith&{outcome}").status_code == 404, path


# ---- Research demo (ILIT_RESEARCH_DEMO=1): the demo view cut down to Home and Research ----

@pytest.fixture
def research(demo, monkeypatch):
    monkeypatch.setenv("ILIT_RESEARCH_DEMO", "1")
    return demo


def test_research_demo_is_off_unless_switched_on(demo, monkeypatch):
    html = demo.get("/data-explorer").text
    assert 'id="researchDemo"' not in html
    assert 'data-group="csoon"' in html and "data-ilit-tour-start" in html and 'id="homeButtons"' in html
    monkeypatch.delenv("ILIT_DEMO_VIEW", raising=False)
    monkeypatch.setenv("ILIT_RESEARCH_DEMO", "1")
    assert site_view.research_demo_on() is False  # the switch only narrows the demo view; it never turns it on


def test_research_demo_page_has_only_home_and_research(research):
    html = research.get("/data-explorer").text
    assert 'id="researchDemo"' in html
    assert 'data-group="info"' in html and 'data-group="research"' in html
    for gone in ('data-group="csoon"', 'data-tab="cs-', "Coming Soon</button>", "PREVIEW", 'id="demoPhases"'):
        assert gone not in html, gone
    assert 'data-tab="search"' in html  # search and the reader stay


def test_research_demo_home_drops_what_points_at_hidden_pages(research):
    html = research.get("/data-explorer").text
    start, end = html.index('<section id="homeAboutPanel"'), html.index('<section id="aboutPanel"')
    home = html[start:end]
    assert "data-ilit-tour-start" not in home and "Take the tour" not in home
    assert 'id="homeButtons"' not in home and "See what is coming" not in home and "still being built" not in home
    assert "document you paste" not in home and "and the Court's record on every file." in home
    assert 'class="ha-btn" href="/data-explorer?tab=search' in home and "ha-alt" not in home.split("</style>")[1].split('id="homeAboutIntro"')[0]
    assert "no AI is used when you search" in home and "A research aid, not legal advice. Not official." in home


def test_research_demo_is_plain_css_and_hides_without_deleting(research):
    html = research.get("/data-explorer").text
    css = html[html.index('id="researchDemo"'):]
    css = css[: css.index("</style>")]
    for rule in ("page-header>:not(#researchViews)", ".v6-tape{display:none", 'a[data-demo-greyed]{display:none', '.v6-ibtn[data-v6-i="stat"]{display:none'):
        assert rule in css, rule
    assert "font-size:11px" not in css and "font-size:12px" not in css and "#8a8f8c" not in css  # no small or grey text added


def test_research_demo_leaves_the_signed_in_view_and_other_closed_routes_alone(research):
    for path in ("/deidentify", "/saved-searches-ui", "/citation-map", "/api/fc-activity/judges", "/lab"):
        assert research.get(path).status_code == 404, path
    assert research.post("/live-analysis/analyze").status_code == 404
    research.cookies.set(VIEW_COOKIE, make_view_cookie("owner"))
    full = research.get("/data-explorer").text
    assert 'id="researchDemo"' not in full and "data-ilit-tour-start" in full and 'id="homeConnects"' in full
    assert 'id="researchDemoWorkbench"' not in research.get("/workbench").text


def test_plain_demo_keeps_the_workbench_closed(demo):
    assert demo.get("/workbench").status_code == 404 and demo.get("/workbench/api/me").status_code == 404


def test_research_demo_opens_the_workbench_with_its_own_pages_only(research):
    assert research.get("/workbench/api/me").status_code == 200
    library = research.get("/workbench")
    assert library.status_code == 200
    assert "Why it is here" in library.text and "Analyst home" not in library.text  # visitors get the library page
    assert research.get("/workbench/library").status_code == 200
    page = research.get("/workbench/classic")  # the earlier page is kept, with the demo's hiding applied
    assert page.status_code == 200
    html = page.text
    assert 'id="researchDemoWorkbench"' in html
    assert "const VIEWS=['home'];" in html and "Intelligence / Statistics" not in html and "Immigration Litigation Intelligence Tool" in html
    assert '<h2>Case list</h2><span class="tape">' not in html  # no COMING SOON tape on the case list
    assert '<div class="card hidden"><header><div class="ttlrow"><h2>Deadlines</h2>' in html
    assert '<div class="card hidden"><header><div class="ttlrow"><h2>Shared Team Space</h2>' in html
    assert "the two document tools" not in html and "Anyone who enters the same name sees the same list." in html
    assert ".subtabs,#view-live,#view-deid" in html  # the Live analysis and De-identifier tabs are hidden, not removed
    assert 'id="view-live"' in html and 'id="view-deid"' in html


def test_research_demo_explorer_links_the_workbench_and_shows_save_to_workbench(research):
    html = research.get("/data-explorer").text
    assert '<a class="primary-link" href="/workbench">Workbench</a>' in html
    hide = html[html.index('id="demoViewOff"'):]
    hide = hide[: hide.index("</style>")]
    assert "#v6SaveWb" not in hide and 'a[href^="/workbench"]' not in hide
    assert '#saveCurrentSearch' in hide  # saved searches stay hidden
