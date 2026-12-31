import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import dev_copy
from scripts import dev_copy as setup


def _app():
    app = FastAPI()
    app.add_middleware(dev_copy.DevCopyGate)
    app.get("/page")(lambda: {"ok": True})
    return app


def _client(host="203.0.113.5", base="https://dev.ilit.ca"):
    app = _app()

    async def from_host(scope, receive, send):   # this starlette's TestClient cannot set the peer address
        await app(dict(scope, client=(host, 50000)), receive, send)

    return TestClient(from_host, base_url=base)


@pytest.fixture
def dev(monkeypatch):
    monkeypatch.setenv("ILIT_DEV_COPY", "1")
    monkeypatch.setenv("ILIT_OWNER_EMAILS", "owner@example.com")
    for name in ("ILIT_ACCESS_TEAM_DOMAIN", "ILIT_ACCESS_AUD", "ILIT_EXPERIMENTS"):
        monkeypatch.delenv(name, raising=False)


def test_live_site_is_untouched_and_has_no_experiments(monkeypatch):
    monkeypatch.delenv("ILIT_DEV_COPY", raising=False)
    monkeypatch.setenv("ILIT_EXPERIMENTS", "all")
    assert _client().get("/page").status_code == 200
    assert not dev_copy.experiment_on("anything")


def test_dev_copy_lets_in_only_this_computer_without_access(dev):
    assert _client("127.0.0.1", "http://127.0.0.1:8002").get("/page").status_code == 200
    assert _client().get("/page").status_code == 404
    # Through the tunnel the peer is loopback too; the headers and host name give it away.
    assert _client("127.0.0.1").get("/page").status_code == 404
    local = _client("127.0.0.1", "http://127.0.0.1:8002")
    for header in ("cf-connecting-ip", "cf-ray", "x-forwarded-for"):
        assert local.get("/page", headers={header: "198.51.100.7"}).status_code == 404
    assert _client().get("/page", headers={"cf-access-jwt-assertion": "made-up"}).status_code == 404


def test_dev_copy_lets_in_the_owner_only_with_a_checked_token(dev, monkeypatch):
    claims = {"good": {"email": "Owner@example.com"}, "other": {"email": "someone@example.com"}}
    monkeypatch.setattr(dev_copy, "verified_claims", claims.get)
    for token, status in (("good", 200), ("other", 404), ("forged", 404)):
        assert _client().get("/page", headers={"cf-access-jwt-assertion": token}).status_code == status


def test_experiments_are_switched_on_by_name(dev, monkeypatch):
    monkeypatch.setenv("ILIT_EXPERIMENTS", "new_ui, other")
    assert dev_copy.experiment_on("new_ui") and not dev_copy.experiment_on("third")
    monkeypatch.setenv("ILIT_EXPERIMENTS", "all")
    assert dev_copy.experiment_on("third")


def test_dev_settings_drop_keys_and_point_at_their_own_folders():
    live = ["OPENAI_API_KEY=x", "POSTGRES_USER=site", "POSTGRES_PASSWORD=secret", "DATABASE_URL=postgresql://a",
            "ILIT_DEMO_VIEW=1", "ILIT_MEMBER_LOGIN=1", "ILIT_VIEW_SECRET=live", "ILIT_SEARCH_INDEX_DIR=D:/live"]
    lines, left_out, _ = setup.dev_env(live, "postgresql://site:secret@localhost:5432/lib", "D:/dev", "C:/dev")
    text = "\n".join(lines)
    assert "ILIT_DEMO_VIEW=1" in lines
    assert "secret" not in text and "OPENAI" not in text and "D:/live" not in text and "=live" not in text
    assert "ILIT_DEV_COPY='1'" in lines and "ILIT_MEMBER_LOGIN='0'" in lines and "POSTGRES_DB='lib'" in lines
    assert "OPENAI_API_KEY" in left_out


def test_read_only_login_gets_no_write_grant():
    statements = setup.role_statements("lib")
    grants = [s for s in statements if "GRANT" in s]
    assert grants and all(" SELECT ON " in s or " USAGE ON " in s or " CONNECT ON " in s for s in grants)
    assert any("default_transaction_read_only = on" in s for s in statements)


def test_copies_only_what_the_site_would_use(tmp_path):
    for name in ("2026-01-01/meta.json", "2026-02-01/meta.json", "filters-2026-01/filters.json",
                 "points-1.sqlite", "points-2.sqlite", "sides-1.sqlite"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x")
    assert [p.name for p in setup.newest_files(tmp_path)] == ["2026-02-01", "filters-2026-01", "points-2.sqlite"]
