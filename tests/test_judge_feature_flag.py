from fastapi.testclient import TestClient

from backend.judge_feature import hide_judge_profiles_in_page, is_hidden_judge_path, is_judge_grouping_request
from backend.main import app
from backend.site_tour import tour_steps

HIDDEN = [
    "/api/judge-profiles",
    "/api/judge-profiles/judge-zinn",
    "/api/judge-profiles/judge-zinn/issues",
    "/judges",
    "/judges/judge-zinn",
    "/judges/compare",
    "/api/fc-activity/judges",
    "/api/citation-intelligence/35874/judges",
]


def test_paths_match_only_judge_profile_routes():
    assert all(is_hidden_judge_path(p) for p in HIDDEN)
    assert not is_hidden_judge_path("/api/fc-activity/dashboard")
    assert not is_hidden_judge_path("/analytics/search/cases")


def test_routes_404_when_hidden_and_pass_through_when_on(monkeypatch):
    client = TestClient(app, follow_redirects=False)
    monkeypatch.delenv("ILIT_JUDGE_PROFILES", raising=False)
    for path in HIDDEN:
        assert client.get(path).status_code == 404, path
    monkeypatch.setenv("ILIT_JUDGE_PROFILES", "1")
    assert client.get("/judges").status_code == 307


def test_page_hides_tab_and_tour_steps(monkeypatch):
    page = '<html><head></head><body><button data-tab="judge-profile">Judge Profiles</button>intel:\'judge-profile\'</body></html>'
    monkeypatch.delenv("ILIT_JUDGE_PROFILES", raising=False)
    hidden = hide_judge_profiles_in_page(page)
    assert 'data-tab="judge-profile">Judge' not in hidden and "judgeFeatureOff" in hidden
    tour_steps.cache_clear()
    ids = {s["id"] for s in tour_steps()["steps"]}
    assert "sh-judges" not in ids and "sh-side-judge" not in ids
    monkeypatch.setenv("ILIT_JUDGE_PROFILES", "1")
    assert hide_judge_profiles_in_page(page) == page
    tour_steps.cache_clear()
    assert "sh-judges" in {s["id"] for s in tour_steps()["steps"]}
    tour_steps.cache_clear()


def test_recorded_tour_drops_judge_steps_and_renumbers(monkeypatch):
    import json
    from backend.judge_feature import filter_window_data
    from backend.tour_window import _ASSETS

    data = json.loads((_ASSETS / "tour_data.json").read_text(encoding="utf-8"))
    monkeypatch.delenv("ILIT_JUDGE_PROFILES", raising=False)
    out = filter_window_data(data)
    ids = [m["id"] for m in out["moments"]]
    assert not {"sh-side-judge", "sh-judges", "sh-judge-open", "sh-judge-charts"} & set(ids)
    assert [m["step"] for m in out["moments"]] == list(range(1, len(ids) + 1))
    assert "Judge Profiles" not in json.dumps(out["moments"][13]["text"])
    monkeypatch.setenv("ILIT_JUDGE_PROFILES", "1")
    assert filter_window_data(data) is data


def test_judge_grouping_request_is_recognised():
    assert is_judge_grouping_request("/analytics/explorer", "group_by=judge")
    assert is_judge_grouping_request("/analytics/explorer", "split_by=judge&limit=2")
    assert is_judge_grouping_request("/analytics/explorer", "group_by=court&split_by=judge")
    assert is_judge_grouping_request("/analytics/explorer/", "group_by=court&group_by=Judge")
    assert not is_judge_grouping_request("/analytics/explorer", "")                  # the route's default is court
    assert not is_judge_grouping_request("/analytics/explorer", "group_by=court")
    assert not is_judge_grouping_request("/analytics/explorer", "group_by=court&split_by=decision_year")
    assert not is_judge_grouping_request("/analytics/search/cases", "judge=Smith")


def test_statistics_route_no_longer_groups_by_judge_by_default():
    import inspect

    from backend.analytics_service import fetch_data_explorer_analytics
    from backend.routes import get_data_explorer

    for function in (get_data_explorer, fetch_data_explorer_analytics):
        assert inspect.signature(function).parameters["group_by"].default == "court"


def test_page_startup_and_tour_requests_are_not_refused_when_judges_are_hidden(monkeypatch):
    """The page's first request fills the field lists; a 404 there stops the search form, Home stats and filters from starting."""
    import re

    from backend.pages.data_explorer import data_explorer_page_html

    page = data_explorer_page_html()
    startup = re.findall(r"fetch\('(/analytics/explorer\?[^'`$]*)'\)", page)
    assert startup == ["/analytics/explorer?group_by=court&limit=1"]
    listed = [url for url in tour_steps()["cache"] if url.startswith("/analytics/explorer")]
    assert listed == startup                                                         # the tour warms the very same request
    monkeypatch.delenv("ILIT_JUDGE_PROFILES", raising=False)
    monkeypatch.delenv("ILIT_DEMO_VIEW", raising=False)
    seen = {}
    monkeypatch.setattr("backend.routes.fetch_data_explorer_analytics", lambda db, **kwargs: seen.update(kwargs) or {"fields": []})
    client = TestClient(app, follow_redirects=False)
    for url in startup:
        path, _, query = url.partition("?")
        assert not is_judge_grouping_request(path, query)
        assert client.get(url).status_code == 200, url
    assert seen["group_by"] == "court"
    assert client.get("/analytics/explorer").status_code == 200                      # bare call: court, not judge
    assert client.get("/analytics/explorer?group_by=judge").status_code == 404
    monkeypatch.setenv("ILIT_JUDGE_PROFILES", "1")
    assert client.get("/analytics/explorer?group_by=judge").status_code == 200
    assert seen["group_by"] == "judge"
