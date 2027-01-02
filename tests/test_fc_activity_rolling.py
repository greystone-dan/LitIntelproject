"""Tests for the rolling FC Activity task (scripts/fc_activity_rolling.py).

Offline: pure logic, the back-off ladder with a fake clock, and the Court fetch with a mock transport.
No database and no network.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time as dtime, timedelta, timezone

import httpx
import pytest

from scripts import fc_activity_rolling as roll

TODAY = date(2026, 11, 21)
NOW = datetime(2026, 11, 21, 4, 0, tzinfo=timezone.utc)


# --- tiers, order, retry -------------------------------------------------------------------


def test_tier_days_by_last_entry_age():
    assert roll.tier_days(TODAY - timedelta(days=5), TODAY, 0) == 7
    assert roll.tier_days(TODAY - timedelta(days=100), TODAY, 0) == 30
    assert roll.tier_days(TODAY - timedelta(days=300), TODAY, 0) == 90
    assert roll.tier_days(None, TODAY, 0) == 90
    # Older than a year: 90 days until re-pulled once, then once a year.
    assert roll.tier_days(TODAY - timedelta(days=800), TODAY, 0) == 90
    assert roll.tier_days(TODAY - timedelta(days=800), TODAY, 1) == 365


def test_last_pulled_uses_latest_of_check_and_scrape():
    old = datetime(2026, 9, 1, tzinfo=timezone.utc)
    new = datetime(2026, 11, 1, tzinfo=timezone.utc)
    assert roll.last_pulled_of({"last_check": None, "scraped_timestamp": old}) == old
    assert roll.last_pulled_of({"last_check": new, "scraped_timestamp": old}) == new
    assert roll.last_pulled_of({"last_check": None, "scraped_timestamp": None}) is None
    naive = datetime(2026, 9, 1)
    assert roll.last_pulled_of({"scraped_timestamp": naive}).tzinfo is not None


def test_is_due_respects_tier():
    busy = {"imm": "IMM-1-26", "last_dt": TODAY - timedelta(days=3), "n_checks": 0}
    assert not roll.is_due({**busy, "scraped_timestamp": NOW - timedelta(days=6)}, TODAY, NOW)
    assert roll.is_due({**busy, "scraped_timestamp": NOW - timedelta(days=8)}, TODAY, NOW)
    assert roll.is_due({**busy, "scraped_timestamp": None}, TODAY, NOW)


def test_due_queue_recent_years_first_then_oldest_pull():
    old_entry = TODAY - timedelta(days=200)
    stale = NOW - timedelta(days=400)
    rows = [
        {"imm": "IMM-5-22", "last_dt": old_entry, "scraped_timestamp": stale - timedelta(days=100)},
        {"imm": "IMM-9-26", "last_dt": old_entry, "scraped_timestamp": stale},
        {"imm": "IMM-3-25", "last_dt": old_entry, "scraped_timestamp": stale - timedelta(days=10)},
        {"imm": "IMM-4-23", "last_dt": old_entry, "scraped_timestamp": None},
        {"imm": "IMM-6-26", "last_dt": None, "scraped_timestamp": None},  # no entries stored: asked last, never pulled or not
        {"imm": "IMM-7-26", "last_dt": None, "scraped_timestamp": NOW - timedelta(days=1)},  # not due
        {"imm": "IMM-8-26", "last_dt": None, "scraped_timestamp": None, "n_errors": 3},  # erroring, left alone
    ]
    assert [r["imm"] for r in roll.due_queue(rows, TODAY, NOW)] == ["IMM-4-23", "IMM-3-25", "IMM-9-26", "IMM-5-22", "IMM-6-26"]


def test_select_retry_gaps_and_fourteen_day_limit():
    known = {1, 2, 3, 5, 6, 8, 10}
    first_miss = {
        4: NOW - timedelta(days=20),  # missing for too long: dropped
        7: NOW - timedelta(days=2),  # recent miss: retried
    }
    assert roll.select_retry(known, 10, first_miss, NOW, lookback=50) == [7, 9]
    assert roll.select_retry(set(range(1, 101)), 100, {}, NOW) == []


def test_parse_imm():
    assert roll.parse_imm("IMM-12-26") == (26, 12)
    assert roll.parse_imm(" imm-3-05 ") == (5, 3)
    assert roll.parse_imm("T-1-26") is None


# --- window --------------------------------------------------------------------------------


def test_window_crossing_midnight():
    start, end = dtime(23, 0), dtime(6, 0)
    at = lambda h, m=0: datetime(2026, 11, 21, h, m)  # noqa: E731
    assert roll.in_window(at(23, 30), start, end)
    assert roll.in_window(at(2), start, end)
    assert not roll.in_window(at(6), start, end)
    assert not roll.in_window(at(15), start, end)
    assert roll.in_window(at(14), dtime(9, 0), dtime(17, 0))


def test_window_deadline_is_next_close():
    assert roll.window_deadline(datetime(2026, 11, 21, 23, 15), dtime(6, 0)) == datetime(2026, 11, 22, 6, 0)
    assert roll.window_deadline(datetime(2026, 11, 22, 2, 0), dtime(6, 0)) == datetime(2026, 11, 22, 6, 0)


# --- back-off ------------------------------------------------------------------------------


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.slept: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.t += seconds


def test_backoff_ladder():
    clock = FakeClock()
    backoff = roll.Backoff(clock=clock.now, sleeper=clock.sleep)
    assert backoff.on_signal() == 300 and backoff.delay_ms == 4000
    assert backoff.on_signal() == 900 and backoff.delay_ms == 8000  # second within the hour
    assert backoff.on_signal() == 1800 and backoff.delay_ms == 30_000 and backoff.capped  # third in the night
    for _ in range(200):
        backoff.on_clean()
    assert backoff.delay_ms == 30_000  # stays slow for the rest of the night once capped
    assert clock.slept == [300, 900, 1800]


def test_backoff_second_signal_after_an_hour_is_a_first_level_pause_and_recovers():
    clock = FakeClock()
    backoff = roll.Backoff(clock=clock.now, sleeper=clock.sleep)
    backoff.on_signal()
    clock.t += 4000
    assert backoff.on_signal() == 300
    assert backoff.delay_ms == 8000
    for _ in range(50):
        backoff.on_clean()
    assert backoff.delay_ms == 6000
    for _ in range(500):
        backoff.on_clean()
    assert backoff.delay_ms == 2000  # never below the floor


def test_latency_watch_needs_five_slow_in_a_row():
    watch = roll.LatencyWatch()
    for _ in range(25):
        assert not watch.observe(0.3)
    assert not any(watch.observe(5.0) for _ in range(4))
    assert watch.observe(5.0)
    assert not watch.observe(0.3)


# --- Court fetch with a mock transport -----------------------------------------------------

RE_JSON = json.dumps({"Count": 1, "data": [{"DOC_DT": "2026-11-01", "RECORDED_ENTRY": "Application for leave filed", "RE_NO": "1",
                                             "DOCNO": "1", "STYLE_OF_CAUSE": "A v. Canada"}]})
META_JSON = json.dumps({"data": [{"STYLE_OF_CAUSE": "A v. Canada"}]})


def client_for(handler):
    client, probe = roll.build_client(transport=httpx.MockTransport(handler))
    return client, probe


def ok_handler(request: httpx.Request) -> httpx.Response:
    body = RE_JSON if "proceedingQueriesRE" in str(request.url) else META_JSON
    return httpx.Response(200, text=body)


@pytest.mark.parametrize(
    "handler, signal",
    [
        (ok_handler, None),
        (lambda r: httpx.Response(429), "throttle"),
        (lambda r: httpx.Response(503), "throttle"),
        (lambda r: httpx.Response(403), "refused"),
        (lambda r: httpx.Response(200, text="<html>Please verify you are human</html>"), "challenge"),
        (lambda r: httpx.Response(404), "error"),
    ],
)
def test_fetch_one_signals(handler, signal):
    client, probe = client_for(handler)
    with client:
        result, got, seconds = roll.fetch_one(client, probe, "IMM-1-26")
    assert got == signal
    assert seconds >= 0
    if signal is None:
        assert result["style_of_cause"] == "A v. Canada"
        assert len(result["entries_json"]) == 1


def test_fetch_one_timeout_is_a_throttle_signal():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    client, probe = client_for(handler)
    with client:
        _result, got, _ = roll.fetch_one(client, probe, "IMM-1-26")
    assert got == "throttle"


def test_fetch_one_makes_one_attempt_per_request():
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(429)

    client, probe = client_for(handler)
    with client:
        roll.fetch_one(client, probe, "IMM-1-26")
    assert len(calls) == 1  # the entries only: no hidden retry, and no second question after a refusal


def test_identified_user_agent(monkeypatch):
    monkeypatch.delenv("FC_ACTIVITY_USER_AGENT", raising=False)
    seen: list[str] = []

    def handler(request):
        seen.append(request.headers["user-agent"])
        return ok_handler(request)

    client, probe = client_for(handler)
    with client:
        roll.fetch_one(client, probe, "IMM-1-26")
    assert seen and all(ua.startswith("iLit-") for ua in seen)


# --- Night.fetch: back-off and stopping, without a database ---------------------------------


def make_night(handler, monkeypatch, tmp_path, **overrides):
    monkeypatch.setattr(roll.time, "sleep", lambda s: None)
    clock = FakeClock()
    args = roll.parse_args(["run", "--stop-file", str(tmp_path / "stop.txt"), "--jitter-ms", "0", *overrides.get("argv", [])])
    client, probe = client_for(handler)
    night = roll.Night(args, "test", tmp_path, deadline_epoch=roll.time.time() + 3600, client=client, probe=probe,
                       backoff=roll.Backoff(clock=clock.now, sleeper=clock.sleep), log=lambda m: None)
    return night, clock


def test_night_refusal_stops_at_once(monkeypatch, tmp_path):
    night, _ = make_night(lambda r: httpx.Response(403), monkeypatch, tmp_path)
    with pytest.raises(roll.StopNight, match="refused"):
        night.fetch("IMM-1-26")


def test_night_throttle_backs_off_then_succeeds(monkeypatch, tmp_path):
    answers = iter([429])

    def handler(request):
        code = next(answers, 200)
        return httpx.Response(code) if code != 200 else ok_handler(request)

    night, clock = make_night(handler, monkeypatch, tmp_path)
    result = night.fetch("IMM-1-26")
    assert result is not None and result["style_of_cause"] == "A v. Canada"
    assert night.stats["throttled"] == 1 and clock.slept == [300]
    assert night.backoff.delay_ms == 4000


def test_night_ten_failures_in_a_row_stop(monkeypatch, tmp_path):
    night, _ = make_night(lambda r: httpx.Response(404), monkeypatch, tmp_path)
    for _ in range(9):
        assert night.fetch("IMM-1-26") is None
    with pytest.raises(roll.StopNight, match="10 failures"):
        night.fetch("IMM-1-26")


def test_night_stop_file_and_deadline(monkeypatch, tmp_path):
    night, _ = make_night(ok_handler, monkeypatch, tmp_path)
    (tmp_path / "stop.txt").write_text("x")
    with pytest.raises(roll.StopNight, match="stop file"):
        night.fetch("IMM-1-26")
    (tmp_path / "stop.txt").unlink()
    night.deadline_epoch = 0
    with pytest.raises(roll.StopNight, match="time"):
        night.fetch("IMM-1-26")


# --- what the Court says about the file itself ---------------------------------------------

# The fields the registry really sends (checked on 2026-12-28), with made-up values. The two replies name things differently.
FULL_ROW = {
    "DOC_DT": "/Date(1770094800000)/", "RECORDED_ENTRY": "Notice of appearance", "RE_NO": "2", "DOCNO": "2", "STYLE_OF_CAUSE": "A v. Canada",
    "FILING_DATE": "/Date(1767589200000)/", "ENGLISH_NATURE_DESC": "Imm - Appl. for leave & jud. review - Refugee", "NATURE_CD": 42,
    "ENGLISH_OFFICE_NAME": "Toronto", "FRENCH_OFFICE_NAME": "Toronto", "ENGLISH_PROCEEDING_CLASS": "Non-Action", "FRENCH_PROCEEDING_CLASS": "Autre",
    "ENGLISH_TRACK_NAME": "Example track", "FRENCH_TRACK_NAME": "Voie exemple", "IS_CONFIDENTIAL": "N", "FOREMOST_NUMBER": " ",
    "CAN_PUBLISH_DOCUMENT": True, "IS_COPY": None,
}
LISTED = {
    "STYLE_OF_CAUSE": "A v. Canada", "FILE_DT": "/Date(1797742800000)/", "ENGLISH_CITY_NAME": "Montr\u00e9al", "FRENCH_CITY_NAME": "Montr\u00e9al", "OFF_CD": "MTL",
    "ENGLISH_PROCEEDING_CLASS": "Non-Action", "ENGLISH_PROCEEDING_TYPE": "Example type", "NATURE_CD": 42, "Party": [], "Ships": [],
}


def registry(urls, rows, listed):
    def handler(request):
        urls.append(str(request.url))
        return httpx.Response(200, text=json.dumps({"data": listed if "CourtNumberList" in str(request.url) else rows}))

    return handler


def test_one_request_is_enough_when_the_file_has_entries():
    from scripts.fetch_fc_procedural_history import court_columns

    urls: list[str] = []
    client, probe = client_for(registry(urls, [FULL_ROW, {**FULL_ROW, "RE_NO": "1"}], [LISTED]))
    with client:
        result, signal, _ = roll.fetch_one(client, probe, "IMM-9-26")
    assert signal is None and len(urls) == 1 and "proceedingQueriesRE" in urls[0]
    assert result["style_of_cause"] == "A v. Canada"
    assert result["court_file"] == {
        "filing_date": "2026-01-05", "nature": "Imm - Appl. for leave & jud. review - Refugee", "nature_code": 42, "confidential": "N",
        "case_class": "Non-Action", "case_class_fr": "Autre", "track": "Example track", "track_fr": "Voie exemple", "city": "Toronto", "city_fr": "Toronto",
    }
    assert court_columns(result) == {
        "city_filed": "Toronto", "nature": "Imm - Appl. for leave & jud. review - Refugee", "case_class": "Non-Action", "track": "Example track",
    }
    assert result["entries_json"][0]["can_publish_document"] is True
    assert "is_copy" not in result["entries_json"][0]  # nothing sent, nothing kept


@pytest.mark.parametrize("known", [True, False])
def test_second_request_only_for_a_file_without_entries(known):
    from scripts.daily_intake import is_missing_file

    urls: list[str] = []
    pauses: list[int] = []
    client, probe = client_for(registry(urls, [], [LISTED] if known else []))
    with client:
        result, signal, _ = roll.fetch_one(client, probe, "IMM-9-26", lambda: pauses.append(len(urls)))
    assert signal is None and len(urls) == 2
    assert pauses == [1]  # the gap is kept between the two requests
    assert is_missing_file(result) is (not known)
    if known:
        facts = result["court_file"]
        assert (facts["city"], facts["office_code"], facts["filing_date"], facts["case_class"]) == ("Montr\u00e9al", "MTL", "2026-12-20", "Non-Action")
    else:
        assert result["court_file"] == {}


def test_filing_date_is_never_the_latest_entry():
    from datetime import date as day

    from scripts.fetch_fc_procedural_history import filing_date_of

    entries = [{"date": "2025-06-01"}, {"date": "2024-03-02"}, {"date": ""}]
    assert filing_date_of({"entries_json": entries, "court_file": {"filing_date": "2024-03-01"}}) == day(2024, 3, 1)
    assert filing_date_of({"entries_json": entries}) == day(2024, 3, 2)
    assert filing_date_of({"entries_json": []}) is None


def test_numbers_file_ranges_and_mistakes(tmp_path):
    path = tmp_path / "list.txt"
    path.write_text("# never collected\nIMM-11001-22..IMM-11003-22\nimm-5-24  # one file\nIMM-11002-22\n", encoding="utf-8")
    assert roll.read_numbers_file(path) == ["IMM-11001-22", "IMM-11002-22", "IMM-11003-22", "IMM-5-24"]
    path.write_text("IMM-9-22..IMM-3-22\n", encoding="utf-8")
    with pytest.raises(ValueError):
        roll.read_numbers_file(path)


def test_a_list_keeps_its_first_start_time(tmp_path):
    first = roll.list_started_at(tmp_path, ["IMM-1-22"])
    assert roll.list_started_at(tmp_path, ["IMM-1-22"]) == first
    assert roll.list_started_at(tmp_path, ["IMM-2-22"]) >= first
    assert len(list(tmp_path.glob("list_*.json"))) == 2


# --- arguments and the table SQL -----------------------------------------------------------


def test_parse_args_defaults_and_guards():
    args = roll.parse_args(["run"])
    assert (args.cap, args.new_cap, args.max_minutes, args.delay_ms) == (1200, 150, 120.0, 2000)
    assert (args.window_start, args.window_end) == ("23:00", "06:00")
    for bad in (["run", "--delay-ms", "500"], ["run", "--cap", "6000"], ["run", "--cap", "0"], ["run", "--window-start", "late"]):
        with pytest.raises(SystemExit):
            roll.parse_args(bad)
    assert roll.parse_args(["run", "--cap", "5000", "--new-cap", "500", "--max-minutes", "420"]).cap == 5000


def test_checks_table_sql_is_new_objects_only():
    sql = roll.CHECKS_TABLE_SQL.upper()
    for word in ("ALTER", "DROP", "DELETE", "UPDATE", "TRUNCATE", "INSERT"):
        assert word not in sql
    assert sql.count("CREATE TABLE") == 1 and sql.count("CREATE INDEX") == 2
    assert len(roll.CHECKS_TABLE_SHA256) == 64


def test_facts_table_sql_is_new_objects_only():
    sql = roll.FACTS_TABLE_SQL.upper()
    for word in ("ALTER", "DROP", "DELETE", "UPDATE", "TRUNCATE", "INSERT"):
        assert word not in sql
    assert sql.count("CREATE TABLE") == 1 and sql.count("CREATE INDEX") == 2


def test_queue_sql_formats_both_ways():
    with_checks = roll.QUEUE_SQL.format(check_columns=roll.CHECK_COLUMNS)
    without = roll.QUEUE_SQL.format(check_columns=roll.NO_CHECK_COLUMNS)
    assert "fc_activity_checks" in with_checks and "fc_activity_checks" not in without
    assert "{2}" in with_checks and "{lifecycle_status,status}" in with_checks  # braces survive formatting
    for sql in (with_checks, without):
        assert "UPDATE" not in sql.upper() and "DELETE" not in sql.upper()


def test_backoff_honours_retry_after():
    clock = FakeClock()
    backoff = roll.Backoff(clock=clock.now, sleeper=clock.sleep)
    assert backoff.on_signal(at_least=1200) == 1200


def test_probe_reads_retry_after(monkeypatch, tmp_path):
    client, probe = client_for(lambda r: httpx.Response(429, headers={"Retry-After": "600"}))
    with client:
        _r, signal, _ = roll.fetch_one(client, probe, "IMM-1-26")
    assert signal == "throttle" and probe.retry_after == 600


def test_night_stops_on_a_throttle_after_the_third_back_off(monkeypatch, tmp_path):
    night, clock = make_night(lambda r: httpx.Response(429), monkeypatch, tmp_path)
    with pytest.raises(roll.StopNight, match="slowest rate"):
        for _ in range(5):
            night.fetch("IMM-1-26")
    assert clock.slept == [300, 900, 1800]  # three back-offs, then the fourth throttle ends the night
    assert night.backoff.capped


def test_night_waits_the_courts_retry_after(monkeypatch, tmp_path):
    answers = iter([429])

    def handler(request):
        code = next(answers, 200)
        return httpx.Response(429, headers={"Retry-After": "1200"}) if code == 429 else ok_handler(request)

    night, clock = make_night(handler, monkeypatch, tmp_path)
    assert night.fetch("IMM-1-26") is not None
    assert clock.slept == [1200]


def test_failures_are_recorded(monkeypatch, tmp_path):
    night, _ = make_night(lambda r: httpx.Response(404), monkeypatch, tmp_path)
    failed: list[str] = []
    night.on_failure = failed.append
    assert night.fetch("IMM-7-26") is None
    assert failed == ["IMM-7-26"]


def test_missing_counts_as_a_pull_so_it_is_not_repicked_every_night():
    # A refreshed file that comes back missing gets a 'missing' check; that check counts as its last pull.
    assert "'missing'" in roll.CHECK_COLUMNS.split("AS last_check")[0]
    row = {"imm": "IMM-3-26", "last_dt": TODAY - timedelta(days=40), "scraped_timestamp": NOW - timedelta(days=60),
           "last_check": NOW - timedelta(days=1), "n_checks": 0}
    assert roll.due_queue([row], TODAY, NOW) == []


def test_throttles_count_toward_ten_failures(monkeypatch, tmp_path):
    answers = iter([429] * 3 + [404] * 40)  # one request per attempt: 3 throttled attempts, then plain errors
    night, _ = make_night(lambda r: httpx.Response(next(answers)), monkeypatch, tmp_path)
    assert night.fetch("IMM-1-26") is None  # 3 throttled attempts = 3 toward the count
    assert night.consecutive_failures == 3
    with pytest.raises(roll.StopNight, match="10 failures"):
        for _ in range(7):
            night.fetch("IMM-1-26")


# --- step-up -------------------------------------------------------------------------------


def test_step_up_moves_only_after_a_clean_night():
    steps = [1500, 3000, 5000]
    assert roll.step_up_index(steps, None) == 0
    assert roll.step_up_index(steps, {"cap": 50}) == 0  # the trial left no step index: start at the first step
    clean = {"step_index": 0, "cap": 1500, "throttled": 0, "errors": 0, "stopped_by": "finished"}
    assert roll.step_up_index(steps, clean) == 1
    assert roll.step_up_index(steps, {**clean, "step_index": 2, "cap": 5000}) == 2  # stays at the top
    # A halved night (after throttling) that is clean does not count: the full step was never done cleanly.
    assert roll.step_up_index(steps, {**clean, "cap": 750}) == 0
    assert roll.step_up_index(steps, {k: v for k, v in clean.items() if k != "cap"}) == 0
    assert roll.step_up_index(steps, {**clean, "throttled": 1}) == 0
    assert roll.step_up_index(steps, {**clean, "errors": 2}) == 0
    assert roll.step_up_index(steps, {**clean, "stopped_by": "stop file"}) == 0
    assert roll.step_up_index(steps, {**clean, "stopped_by": "time or window limit", "step_index": 1, "cap": 3000}) == 2


def test_step_up_argument_guard():
    assert roll.parse_steps("1500, 3000,5000") == [1500, 3000, 5000]
    assert roll.parse_steps(None) == []
    for bad in (["run", "--step-up", "1500,6000"], ["run", "--step-up", "0"], ["run", "--step-up", "x"]):
        with pytest.raises(SystemExit):
            roll.parse_args(bad)


def test_a_new_year_is_walked_from_imm_1():
    # 01-02 night 3: "No IMM files stored for year 27; refusing to walk from IMM-1" -- 2027 filings were never picked up
    assert roll.walk_start(27, set(), 2027, last_year_has_files=True) == 0           # new year: from IMM-1-27
    assert roll.walk_start(27, {1, 2, 5}, 2027, last_year_has_files=True) == 5       # files stored: on from the highest
    assert roll.walk_start(26, {1, 9000}, 2027, last_year_has_files=True) == 9000    # last year in January, as before
    assert roll.walk_start(27, set(), 2027, last_year_has_files=False) is None       # nothing stored last year either: refuse
    assert roll.walk_start(26, set(), 2027, last_year_has_files=True) is None        # an empty past year is never walked from 1
    assert roll.walk_start(0, set(), 2100, last_year_has_files=True) == 0             # 2100: year 00 after 99
