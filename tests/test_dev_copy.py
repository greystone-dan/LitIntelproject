import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import dev_copy
from backend.site_view import make_view_cookie
from scripts import dev_copy as setup


def _app():
    app = FastAPI()
    app.add_middleware(dev_copy.DevCopyGate)
    app.get("/page")(lambda: {"ok": True})
    app.get("/signin")(lambda: {"sign": "in"})
    return app


def _client(host="203.0.113.5", base="https://dev.ilit.ca"):
    app = _app()

    async def from_host(scope, receive, send):   # this starlette's TestClient cannot set the peer address
        await app(dict(scope, client=(host, 50000)), receive, send)

    return TestClient(from_host, base_url=base)


@pytest.fixture
def dev(monkeypatch):
    monkeypatch.setenv("ILIT_DEV_COPY", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", "s" * 40)
    monkeypatch.delenv("ILIT_EXPERIMENTS", raising=False)


def test_live_site_is_untouched_and_has_no_experiments(monkeypatch):
    monkeypatch.delenv("ILIT_DEV_COPY", raising=False)
    monkeypatch.setenv("ILIT_EXPERIMENTS", "all")
    assert _client().get("/page").status_code == 200
    assert not dev_copy.experiment_on("anything")


def test_dev_copy_lets_in_only_this_computer_or_a_signed_in_browser(dev):
    assert _client("127.0.0.1", "http://127.0.0.1:8002").get("/page").status_code == 200
    assert _client().get("/page").status_code == 404
    # Through the tunnel the peer is loopback too; the headers and host name give it away.
    assert _client("127.0.0.1").get("/page").status_code == 404
    local = _client("127.0.0.1", "http://127.0.0.1:8002")
    for header in ("cf-connecting-ip", "cf-ray", "x-forwarded-for"):
        assert local.get("/page", headers={header: "198.51.100.7"}).status_code == 404
    root = _client().get("/", follow_redirects=False)
    assert root.status_code == 303 and root.headers["location"] == "/signin"
    assert _client().get("/signin").status_code == 200
    forged = _client()
    forged.cookies.set("ilit_view", "owner.1.bad")
    assert forged.get("/page").status_code == 404


def test_signing_in_keeps_the_browser_let_in_after_signing_out(dev):
    client = _client()
    client.cookies.set("ilit_view", make_view_cookie("owner"))
    assert client.get("/page").status_code == 200
    assert client.cookies.get(dev_copy.PASS_COOKIE)
    client.cookies.delete("ilit_view")
    assert client.get("/page").status_code == 200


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
    assert not any(line.startswith("CASELIBRARY_AUDIT_LOG") for line in lines)
    lines, _, _ = setup.dev_env(["CASELIBRARY_AUDIT_LOG=D:/live/audit.log"], "postgresql://u@h/lib", "D:/dev", "C:/dev")
    assert not any("D:/live" in line for line in lines) and any(line.startswith("CASELIBRARY_AUDIT_LOG=") for line in lines)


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
