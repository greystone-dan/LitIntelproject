"""Visits from the owner's home network skip the site login (backend/home_access.py)."""

import importlib.util
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import home_access, member_login, usage_log
from backend.main import app
from backend.pin_login import hash_pin

HOME4 = "81.2.69.142"
HOME6_NET = "2a02:c7c:1234:5600::/64"
HOME6 = "2a02:c7c:1234:5600::42"
OTHER = "81.2.69.143"
SECRET = "s" * 40


def req(peer, header=None):
    headers = {} if header is None else {"cf-connecting-ip": header}
    return SimpleNamespace(client=SimpleNamespace(host=peer) if peer is not None else None, headers=headers, cookies={})


@pytest.fixture
def home_file(tmp_path, monkeypatch):
    path = tmp_path / "addresses.txt"
    path.write_text(f"# home\n{HOME4}\n{HOME6_NET}\n", encoding="utf-8")
    monkeypatch.setenv("ILIT_HOME_ACCESS_FILE", str(path))
    home_access.reset_cache()
    yield path
    home_access.reset_cache()


# ------------------------------------------------------------------------------------------------ who counts as home
def test_tunnel_visit_from_home_is_home(home_file):
    assert home_access.is_home(req("127.0.0.1", HOME4))
    assert home_access.is_home(req("::1", HOME6))
    assert home_access.is_home(req("127.0.0.1", f"::ffff:{HOME4}"))


def test_tunnel_visit_from_elsewhere_is_not(home_file):
    assert not home_access.is_home(req("127.0.0.1", OTHER))
    assert not home_access.is_home(req("127.0.0.1", "2a02:c7c:1234:5601::1"))


def test_spoofed_header_from_outside_is_ignored(home_file):
    # A connection that does not come from this machine cannot name the home address in the header.
    assert not home_access.is_home(req(OTHER, HOME4))
    assert not home_access.is_home(req("192.168.1.20", HOME4))
    assert not home_access.is_home(req("testclient", HOME4))


def test_uvicorn_rewritten_peer_must_match_cloudflare_header(home_file):
    # uvicorn may already have put the last X-Forwarded-For entry (Cloudflare's) in place of the tunnel's address.
    assert home_access.is_home(req(HOME4, HOME4))
    assert not home_access.is_home(req(HOME4, OTHER))
    assert not home_access.is_home(req(OTHER, OTHER))


@pytest.mark.parametrize("header", [None, "", "not-an-address", f"{HOME4}, {OTHER}", f"{OTHER}, {HOME4}", "127.0.0.1", "::1"])
def test_local_visit_without_a_clear_header_is_not_home(home_file, header):
    assert not home_access.is_home(req("127.0.0.1", header))


def test_no_peer_is_not_home(home_file):
    assert not home_access.is_home(req(None, HOME4))


def test_no_file_or_empty_file_means_nobody(tmp_path, monkeypatch):
    path = tmp_path / "missing.txt"
    monkeypatch.setenv("ILIT_HOME_ACCESS_FILE", str(path))
    home_access.reset_cache()
    assert home_access.networks() == ()
    assert not home_access.is_home(req("127.0.0.1", HOME4))
    path.write_text("# nothing here\n\n", encoding="utf-8")
    home_access.reset_cache()
    assert not home_access.is_home(req("127.0.0.1", HOME4))


@pytest.mark.parametrize(
    "line",
    ["10.0.0.5", "192.168.1.0/24", "127.0.0.1", "::1", "fe80::1", "0.0.0.0/0", "::/0", "81.2.0.0/16", "2a02::/32",
     "hello", "224.0.0.1", "81.2.69.142/33"],
)
def test_unsafe_or_wrong_lines_are_ignored(line):
    assert home_access.parse_line(line) is None


def test_good_lines_and_comments():
    nets, ignored = home_access.parse(f"{HOME4}  # Daniel\n\n# note\n{HOME6_NET}\n{HOME4}\nnope\n")
    assert [str(n) for n in nets] == [f"{HOME4}/32", HOME6_NET]
    assert ignored == 1


def test_file_change_is_picked_up_without_restart(home_file, monkeypatch):
    assert home_access.is_home(req("127.0.0.1", HOME4))
    home_file.write_text(f"{OTHER}\n", encoding="utf-8")
    monkeypatch.setattr(home_access, "RECHECK_SECONDS", 0)
    import os

    os.utime(home_file, ns=(1, 1))   # make sure the change is seen even on a coarse clock
    assert not home_access.is_home(req("127.0.0.1", HOME4))
    assert home_access.is_home(req("127.0.0.1", OTHER))


# ------------------------------------------------------------------------------------------------ the gate
@pytest.fixture
def site(home_file, monkeypatch):
    monkeypatch.setenv("ILIT_MEMBER_LOGIN", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", SECRET)
    monkeypatch.setenv("ILIT_MEMBER_PASSWORD_HASH", hash_pin("shared-password-for-tests", n=2**10))
    peer = {"host": "127.0.0.1"}
    monkeypatch.setattr(home_access, "_peer", lambda request: peer["host"])
    return TestClient(app, follow_redirects=False), peer


def test_home_visit_skips_the_sign_in(site):
    client, _ = site
    r = client.get("/data-explorer", headers={"accept": "text/html", "cf-connecting-ip": HOME4})
    assert r.status_code == 200
    assert client.get("/workbench/api/me", headers={"cf-connecting-ip": HOME6}).status_code == 200


def test_other_visits_still_see_the_sign_in(site):
    client, peer = site
    r = client.get("/data-explorer", headers={"accept": "text/html", "cf-connecting-ip": OTHER})
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert client.get("/data-explorer", headers={"accept": "text/html"}).status_code == 303   # local, no header
    peer["host"] = OTHER                                                                      # outside, spoofed header
    r = client.get("/data-explorer", headers={"accept": "text/html", "cf-connecting-ip": HOME4})
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_home_visit_gets_the_member_view_not_the_owner_view(site, monkeypatch):
    monkeypatch.setenv("ILIT_DEMO_VIEW", "1")
    client, _ = site
    r = client.get("/data-explorer", headers={"accept": "text/html", "cf-connecting-ip": HOME4})
    assert r.status_code == 200 and "window.ILIT_DEMO_VIEW=true" in r.text
    assert client.get("/docs", headers={"cf-connecting-ip": HOME4}).status_code == 404


def test_login_off_changes_nothing(home_file, monkeypatch):
    monkeypatch.delenv("ILIT_MEMBER_LOGIN", raising=False)
    monkeypatch.setattr(home_access, "_peer", lambda request: "127.0.0.1")
    assert member_login.visitor_label(req("127.0.0.1", HOME4)) is None
    assert TestClient(app).get("/data-explorer", headers={"cf-connecting-ip": OTHER}).status_code == 200


def test_home_visits_are_labelled_home(home_file, monkeypatch):
    monkeypatch.setenv("ILIT_MEMBER_LOGIN", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", SECRET)
    monkeypatch.delenv("ILIT_USAGE_LOG", raising=False)
    assert member_login.visitor_label(req("127.0.0.1", HOME4)) == "home"
    assert usage_log.who_for(req("127.0.0.1", HOME4)) == "home"
    assert usage_log.who_for(req("127.0.0.1", OTHER)) is None


def test_signed_in_member_at_home_keeps_their_name_and_their_answer(home_file, monkeypatch):
    monkeypatch.setenv("ILIT_MEMBER_LOGIN", "1")
    monkeypatch.setenv("ILIT_VIEW_SECRET", SECRET)
    cookie = member_login.make_cookie("Dana Lee", "m")
    said_no = req("127.0.0.1", HOME4)
    said_no.cookies = {member_login.COOKIE: cookie, usage_log.CONSENT_COOKIE: "0"}
    assert member_login.visitor_label(said_no) == "Dana Lee"
    assert usage_log.who_for(said_no) is None
    said_yes = req("127.0.0.1", HOME4)
    said_yes.cookies = {member_login.COOKIE: cookie, usage_log.CONSENT_COOKIE: "1"}
    assert usage_log.who_for(said_yes) == "Dana Lee"


# ------------------------------------------------------------------------------------------------ keeping it current
def fake_trace(v4=HOME4, v6=HOME6):
    def fetch(family, host):
        value = v4 if family == socket.AF_INET else v6
        if value is None:
            raise OSError("unreachable")
        return f"fl=1\nh={host}\nip={value}\nts=1\n"

    return fetch


def test_refresh_writes_marked_file_and_follows_a_change(tmp_path):
    path = tmp_path / "a" / "addresses.txt"
    assert home_access.refresh(path, fetch=fake_trace(), force=True) == "written"
    text = path.read_text(encoding="utf-8")
    assert text.startswith(home_access.AUTO_MARK)
    assert [str(n) for n in home_access.parse(text)[0]] == [f"{HOME4}/32", HOME6_NET]
    assert home_access.refresh(path, fetch=fake_trace()) == "unchanged"
    assert home_access.refresh(path, fetch=fake_trace(v4=OTHER)) == "written"
    assert f"{OTHER}/32" in path.read_text(encoding="utf-8") and f"{HOME4}/32" not in path.read_text(encoding="utf-8")


def test_refresh_keeps_a_family_it_cannot_reach_and_never_empties_the_file(tmp_path):
    path = tmp_path / "addresses.txt"
    home_access.refresh(path, fetch=fake_trace(), force=True)
    assert home_access.refresh(path, fetch=fake_trace(v6=None)) == "unchanged"
    assert HOME6_NET in path.read_text(encoding="utf-8")
    assert home_access.refresh(path, fetch=fake_trace(v4=None, v6=None)) == "unreachable"
    assert HOME4 in path.read_text(encoding="utf-8")


def test_refresh_never_touches_a_hand_written_or_missing_file(tmp_path):
    path = tmp_path / "addresses.txt"
    assert home_access.refresh(path, fetch=fake_trace()) == "manual" and not path.exists()
    path.write_text(f"{OTHER}\n", encoding="utf-8")
    assert home_access.refresh(path, fetch=fake_trace()) == "manual"
    assert path.read_text(encoding="utf-8") == f"{OTHER}\n"


def test_refresh_refuses_a_private_answer(tmp_path):
    path = tmp_path / "addresses.txt"
    assert home_access.refresh(path, fetch=fake_trace(v4="192.168.1.5", v6="fe80::1"), force=True) == "unreachable"
    assert not path.exists()


# ------------------------------------------------------------------------------------------------ the script
def load_script():
    spec = importlib.util.spec_from_file_location("set_home_address", Path(__file__).resolve().parent.parent / "scripts" / "set_home_address.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_script_writes_checks_and_turns_off_without_printing_the_address(tmp_path, capsys):
    script = load_script()
    path = tmp_path / "addresses.txt"
    assert script.main(["--file", str(path), "--check"], fetch=fake_trace()) == 1
    assert not path.exists()
    assert script.main(["--file", str(path)], fetch=fake_trace()) == 0
    assert script.main(["--file", str(path), "--check"], fetch=fake_trace()) == 0
    assert script.main(["--file", str(path), "--check"], fetch=fake_trace(v4=OTHER)) == 1
    assert script.main(["--file", str(path)], fetch=fake_trace(v4=None, v6=None)) == 2
    assert home_access.parse(path.read_text(encoding="utf-8"))[0]
    assert script.main(["--file", str(path), "--off"]) == 0 and not path.exists()
    out = capsys.readouterr().out
    for secret in (HOME4, OTHER, "2a02", "5600"):
        assert secret not in out


def test_address_file_is_git_ignored():
    ignore = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8")
    assert "data/home_access/" in ignore.splitlines()


def test_vpn_exit_address_is_never_taken(tmp_path):
    path = tmp_path / "addresses.txt"
    home_access.refresh(path, fetch=fake_trace(), force=True)

    def through_vpn(family, host):
        return f"ip={OTHER if family == socket.AF_INET else '2a02:c7c:9999:1::1'}\nwarp=on\ngateway=off\n"

    notes = []
    assert home_access.home_networks_now(through_vpn, notes) == {} and notes == ["vpn", "vpn"]
    assert home_access.refresh(path, fetch=through_vpn) == "unreachable"
    assert OTHER not in path.read_text(encoding="utf-8")
    gateway = lambda family, host: f"ip={OTHER}\nwarp=off\ngateway=on\n"
    assert home_access.home_networks_now(gateway) == {}


def test_fifth_automatic_change_in_a_day_pauses_until_run_by_hand(tmp_path, capsys):
    path = tmp_path / "addresses.txt"
    home_access.refresh(path, fetch=fake_trace(), force=True, now=1000)
    for i in range(4):
        assert home_access.refresh(path, fetch=fake_trace(v4=f"81.2.70.{i + 1}"), now=2000 + i) == "written"
    assert home_access.refresh(path, fetch=fake_trace(v4="81.2.70.99"), now=3000) == "paused"
    text = path.read_text(encoding="utf-8")
    assert text.startswith(home_access.PAUSED_MARK) and "81.2.70.4/32" in text and "81.2.70.99" not in text
    assert home_access.refresh(path, fetch=fake_trace(v4="81.2.70.99"), now=4000) == "manual"
    # A day later the old changes no longer count, but a paused file still waits for the script.
    assert home_access.refresh(path, fetch=fake_trace(v4="81.2.70.99"), now=200000) == "manual"
    script = load_script()
    assert script.main(["--file", str(path)], fetch=fake_trace(v4="81.2.70.99")) == 0
    assert "PAUSED" in capsys.readouterr().out
    text = path.read_text(encoding="utf-8")
    assert text.startswith(home_access.AUTO_MARK) and home_access.CHANGES_PREFIX not in text


def test_changes_older_than_a_day_do_not_count(tmp_path):
    path = tmp_path / "addresses.txt"
    home_access.refresh(path, fetch=fake_trace(), force=True)
    for i in range(4):
        assert home_access.refresh(path, fetch=fake_trace(v4=f"81.2.70.{i + 1}"), now=1000 + i) == "written"
    assert home_access.refresh(path, fetch=fake_trace(v4="81.2.70.50"), now=1000 + 86400 + 10) == "written"
    assert home_access.parse(path.read_text(encoding="utf-8"))[0][0] == home_access.parse_line("81.2.70.50")


def test_script_stops_on_vpn(tmp_path, capsys):
    script = load_script()
    path = tmp_path / "addresses.txt"
    assert script.main(["--file", str(path)], fetch=lambda f, h: f"ip={HOME4}\nwarp=on\n") == 2
    assert not path.exists()
    out = capsys.readouterr().out
    assert "VPN" in out and HOME4 not in out
