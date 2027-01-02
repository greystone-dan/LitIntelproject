#!/usr/bin/env python3
"""Rolling FC Activity task: find new IMM files and re-pull open files that have not been pulled for a while.

Design: /mnt/project-files/fc-activity-rolling/PROPOSAL_ROLLING_FC_ACTIVITY_2026-11-21.md (Daniel, 2026-11-21).
No AI or model calls. One request per file to the Court's public registry, and a second one only when a file
has no docket entries. One request at a time.

One night does, in order:
  A. New IMM numbers: for the current year (and last year in January) ask for the numbers just after the highest
     stored one until --miss-streak in a row do not exist. It also re-asks gaps within 50 numbers below the highest
     and numbers that were missing in the last 14 days (the registry can show a later number before an earlier one).
     A new year with no file stored yet starts at IMM-1, when last year has files stored (walk_start).
  B. Rolling refresh: files the rule classifier does not call closed, oldest last-pulled first, only when due:
        last entry within 30 days -> every 7 days; within 6 months -> every 30; older or none -> every 90;
        older than a year and already re-pulled once with nothing new -> every 365.
     Filing years of the last four calendar years come first, then older "active" files, then files stored without
     a single entry (nearly all are numbers the registry has no file for).
  C. Only with --numbers-file: a one-time list of IMM numbers (a range never collected, or files stored without their
     city and nature). It runs after A and before B, up to --list-cap a night, and skips numbers already pulled since
     the list was first used, so the same command can run every night until the list is done.
"Closed" is OUR classifier's guess (fc_activity_classifications), not a Court status.

Writes are insert-only: new fc_activity_cases / fc_activity_documents rows, and one fc_activity_checks row per pull
(that table records "last pulled"; nothing existing is updated or deleted). Where fc_activity_file_facts exists, what
the Court says about the file itself (filing date, city, nature, class, track) is added there whenever it is new or changed. Every row added is in a per-night ledger
file so the night can be undone. Re-running is safe.

Politeness and safety: at least 2 s between requests plus jitter; lowest process priority; runs only inside the night
window (default 23:00 to 06:00 Eastern; the window end is a hard stop) and under --max-minutes. Back-off when the
Court slows or throttles: HTTP 429/5xx, a timeout, or replies much slower than normal -> pause 5 min and double the gap
between files (2 s up to 30 s); a second signal within the hour -> pause 15 min; a third in one night -> pause 30 min and
stay at the slowest rate. A Retry-After from the Court is always honoured as the minimum pause. Any throttle after
that third back-off ends the night. Each throttled attempt counts toward "10 failures in a row". Daniel chose back-off over stop-at-once on 2026-11-21. HTTP 403 or a login/challenge page stops the night at once and is never worked around.
Also stops after 10 failures in a row, 10 missing files in a row among files that had entries, or when a stop file appears.

Subcommands:
  plan          read only, no Court contact: what is due, by tier and year group, and where the new-number walk starts
  create-table  create fc_activity_checks, or with --table facts fc_activity_file_facts (dry run by default;
                --apply --expect-sha256 needs Daniel's typed yes)
  run           the night run (--dry-run fetches and parses --limit files but writes nothing; it DOES contact the Court)
  undo          list (default) or remove (--yes) the rows one night added, from its ledger
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import statistics
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import httpx  # noqa: E402
from sqlalchemy import text  # noqa: E402

IMM_RE = re.compile(r"^IMM-(\d+)-(\d{2})$")
ADVISORY_LOCK_KEYS = (74_100_263, 74_100_262)  # this task, and the older backlog runner (never both at once)
DEFAULT_RUN_DIR = PROJECT_ROOT / "data" / "fc_activity_rolling"
RUN_SOURCE_TYPE = "fc_activity_rolling"
SECONDS_PER_FILE = 3.0  # measured with two requests a file (trial of 2026-11-21, 1,190 an hour); one request is a little faster
MIN_DELAY_MS = 2000

CHECKS_TABLE_SQL = """\
CREATE TABLE IF NOT EXISTS fc_activity_checks (
    id BIGSERIAL PRIMARY KEY,
    imm_number VARCHAR(40) NOT NULL,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    outcome VARCHAR(20) NOT NULL,
    entries_seen INTEGER,
    new_entries INTEGER,
    run_id VARCHAR(40)
);
CREATE INDEX IF NOT EXISTS ix_fc_activity_checks_imm ON fc_activity_checks (imm_number, checked_at DESC);
CREATE INDEX IF NOT EXISTS ix_fc_activity_checks_run ON fc_activity_checks (run_id);
"""
CHECKS_TABLE_SHA256 = hashlib.sha256(CHECKS_TABLE_SQL.encode("utf-8")).hexdigest()

# What the Court says about the file itself, one row each time it is new or changed. Kept apart from
# fc_activity_cases so that filling a gap there never means changing a stored row.
FACTS_TABLE_SQL = """\
CREATE TABLE IF NOT EXISTS fc_activity_file_facts (
    id BIGSERIAL PRIMARY KEY,
    imm_number VARCHAR(40) NOT NULL,
    seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    filing_date DATE,
    city VARCHAR(255),
    nature TEXT,
    case_class VARCHAR(120),
    track VARCHAR(120),
    facts JSONB NOT NULL,
    run_id VARCHAR(40)
);
CREATE INDEX IF NOT EXISTS ix_fc_activity_file_facts_imm ON fc_activity_file_facts (imm_number, id DESC);
CREATE INDEX IF NOT EXISTS ix_fc_activity_file_facts_run ON fc_activity_file_facts (run_id);
"""
FACTS_TABLE_SHA256 = hashlib.sha256(FACTS_TABLE_SQL.encode("utf-8")).hexdigest()
TABLES = {
    "checks": ("fc_activity_checks", CHECKS_TABLE_SQL, CHECKS_TABLE_SHA256),
    "facts": ("fc_activity_file_facts", FACTS_TABLE_SQL, FACTS_TABLE_SHA256),
}

# Not-closed files with what the queue needs; the last-entry date is looked up per file through the case_id index.
QUEUE_SQL = """
WITH nc AS (
    SELECT c.id, upper(COALESCE(NULLIF(c.citation, ''), c.raw_payload->>'imm_number')) AS imm,
           c.year, c.scraped_timestamp
    FROM fc_activity_cases c
    LEFT JOIN fc_activity_classifications k ON k.source_case_id = c.id
    WHERE coalesce(k.classification_json::jsonb #>> '{{lifecycle_status,status}}', '') <> 'closed'
)
SELECT nc.imm, nc.id, nc.year, nc.scraped_timestamp,
       (SELECT max(d.doc_dt) FROM fc_activity_documents d WHERE d.case_id = nc.id) AS last_dt,
       {check_columns}
FROM nc
WHERE nc.imm ~ '^IMM-[0-9]+-[0-9]{{2}}$'
"""
CHECK_COLUMNS = """\
       (SELECT max(ch.checked_at) FROM fc_activity_checks ch
          WHERE ch.imm_number = nc.imm AND ch.outcome IN ('new', 'ok', 'unchanged', 'missing')) AS last_check,
       (SELECT count(*) FROM fc_activity_checks ch
          WHERE ch.imm_number = nc.imm AND ch.outcome IN ('new', 'ok', 'unchanged')) AS n_checks,
       (SELECT count(*) FROM fc_activity_checks ch
          WHERE ch.imm_number = nc.imm AND ch.outcome = 'error' AND ch.checked_at > now() - interval '7 days') AS n_errors"""
NO_CHECK_COLUMNS = "       NULL::timestamptz AS last_check, 0 AS n_checks, 0 AS n_errors"


# ---------------------------------------------------------------------------
# Pure logic: tiers, order, window
# ---------------------------------------------------------------------------


def parse_imm(imm: str | None) -> tuple[int, int] | None:
    """('IMM-12-26') -> (26, 12) as (two-digit year, number)."""
    match = IMM_RE.match((imm or "").strip().upper())
    return (int(match.group(2)), int(match.group(1))) if match else None


def tier_days(last_entry: date | None, today: date, n_checks: int) -> int:
    """Smallest number of days between pulls for a not-closed file."""
    if last_entry is None:
        return 90
    age = (today - last_entry).days
    if age <= 30:
        return 7
    if age <= 182:
        return 30
    if age <= 365:
        return 90
    return 365 if n_checks >= 1 else 90  # old and already re-pulled once with nothing new: once a year


def last_pulled_of(row: dict[str, Any]) -> datetime | None:
    """Last pull = latest recorded check, else the stored scrape time (the data's own last fetch)."""
    candidates = [value for value in (row.get("last_check"), row.get("scraped_timestamp")) if value is not None]
    if not candidates:
        return None
    normalised = [v if v.tzinfo else v.replace(tzinfo=timezone.utc) for v in candidates]
    return max(normalised)


def is_due(row: dict[str, Any], today: date, now: datetime) -> bool:
    last = last_pulled_of(row)
    if last is None:
        return True
    return (now - last) >= timedelta(days=tier_days(row.get("last_dt"), today, int(row.get("n_checks") or 0)))


def priority_key(row: dict[str, Any], today: date) -> tuple[int, float, str]:
    """Recent filing years first, files without a single entry last; within each, oldest last-pulled first."""
    parsed = parse_imm(row.get("imm"))
    year = (2000 + parsed[0]) if parsed and parsed[0] <= 50 else (1900 + parsed[0]) if parsed else 0
    group = 2 if row.get("last_dt") is None else 0 if year >= today.year - 3 else 1
    last = last_pulled_of(row)
    return (group, last.timestamp() if last else 0.0, str(row.get("imm")))


def due_queue(rows: list[dict[str, Any]], today: date, now: datetime) -> list[dict[str, Any]]:
    """Due files in run order. Files with 3 or more errors this week are left alone until the errors age out."""
    due = [r for r in rows if is_due(r, today, now) and int(r.get("n_errors") or 0) < 3]
    due.sort(key=lambda r: priority_key(r, today))
    return due


def select_retry(known: set[int], highest: int, first_miss: dict[int, datetime], now: datetime, lookback: int = 50) -> list[int]:
    """Numbers to re-ask: gaps just below the highest stored number and numbers that were missing, for 14 days after the first miss."""
    candidates = {n for n in range(max(1, highest - lookback), highest) if n not in known}
    candidates |= {n for n in first_miss if n < highest and n not in known}
    keep = [n for n in candidates if n not in first_miss or (now - first_miss[n]) <= timedelta(days=14)]
    return sorted(keep)


def walk_start(yy: int, known: set[int], this_year: int, last_year_has_files: bool) -> int | None:
    """The stored number to walk on from (0 = start at IMM-1), or None to skip the year.

    A year with files stored walks on from its highest one. A year with none is walked from IMM-1 only when it is the
    current year and last year has files stored: a new year (IMM-1-27 on 1 January 2027). Otherwise an empty year more
    likely means the wrong database or an emptied table, and walking from IMM-1 would ask the Court for every number."""
    if known:
        return max(known)
    if yy == this_year % 100 and last_year_has_files:
        return 0
    return None


def parse_steps(value: str | None) -> list[int]:
    """'1500,3000,5000' -> [1500, 3000, 5000]."""
    if not value:
        return []
    steps = [int(part) for part in value.split(",") if part.strip()]
    if not steps or any(step < 1 or step > 5000 for step in steps):
        raise ValueError("--step-up values must be between 1 and 5000")
    return steps


def step_up_index(steps: list[int], state: dict[str, Any] | None) -> int:
    """Which step tonight uses: move up one only after a clean night at the full step size
    (no throttle, no error, finished or time limit; a halved night keeps the same step)."""
    if not steps or not state or "step_index" not in state:
        return 0
    index = min(int(state.get("step_index", 0)), len(steps) - 1)
    clean = (
        int(state.get("cap", -1)) == steps[index]
        and int(state.get("throttled", 0)) == 0
        and int(state.get("errors", 0)) == 0
        and str(state.get("stopped_by", "")) in ("finished", "time or window limit")
    )
    return min(index + 1, len(steps) - 1) if clean else index


def local_now() -> datetime:
    """Current time in Eastern; falls back to this computer's clock when the time-zone database is missing."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("America/Toronto"))
    except Exception:  # noqa: BLE001 - e.g. Windows without tzdata: the P5's own clock is set to Eastern
        return datetime.now().astimezone()


def parse_hhmm(value: str) -> dtime:
    hour, minute = value.split(":")
    return dtime(int(hour), int(minute))


def in_window(now_local: datetime, start: dtime, end: dtime) -> bool:
    current = now_local.timetz().replace(tzinfo=None)
    if start <= end:
        return start <= current < end
    return current >= start or current < end  # crosses midnight, e.g. 23:00 to 06:00


def window_deadline(now_local: datetime, end: dtime) -> datetime:
    """The next time the window closes (the hard stop)."""
    candidate = now_local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if candidate <= now_local:
        candidate += timedelta(days=1)
    return candidate


# ---------------------------------------------------------------------------
# Back-off
# ---------------------------------------------------------------------------


@dataclass
class Backoff:
    """Slows down, then stops growing, when the Court throttles. Time and sleeping are injectable for tests."""

    floor_ms: int = MIN_DELAY_MS
    ceiling_ms: int = 30_000
    delay_ms: int = MIN_DELAY_MS
    clean_streak: int = 0
    capped: bool = False
    events: list[float] = field(default_factory=list)
    clock: Callable[[], float] = time.monotonic
    sleeper: Callable[[float], None] = time.sleep

    def on_signal(self, at_least: float = 0.0) -> float:
        """A slow signal arrived. Pause (never shorter than the Court's Retry-After), slow down. Returns the pause in seconds."""
        now = self.clock()
        recent = [t for t in self.events if now - t <= 3600]
        self.events.append(now)
        if len(self.events) >= 3:
            pause = 1800.0
            self.delay_ms = self.ceiling_ms
            self.capped = True
        elif recent:
            pause = 900.0
            self.delay_ms = min(self.ceiling_ms, self.delay_ms * 2)
        else:
            pause = 300.0
            self.delay_ms = min(self.ceiling_ms, self.delay_ms * 2)
        pause = max(pause, float(at_least or 0.0))
        self.clean_streak = 0
        self.sleeper(pause)
        return pause

    def on_clean(self) -> None:
        """After 50 clean files the gap steps back down by a quarter, never below the floor (and not once capped for the night)."""
        self.clean_streak += 1
        if self.clean_streak >= 50 and not self.capped and self.delay_ms > self.floor_ms:
            self.delay_ms = max(self.floor_ms, int(self.delay_ms * 0.75))
            self.clean_streak = 0


class LatencyWatch:
    """True after 5 replies in a row slower than 3 times the median of the last 50 (needs 20 samples first)."""

    def __init__(self) -> None:
        self.samples: deque[float] = deque(maxlen=50)
        self.slow_in_a_row = 0

    def observe(self, seconds: float) -> bool:
        slow = len(self.samples) >= 20 and seconds > 3 * statistics.median(self.samples)
        if slow:
            self.slow_in_a_row += 1  # slow replies are not added to the baseline
        else:
            self.slow_in_a_row = 0
            self.samples.append(seconds)
        if self.slow_in_a_row >= 5:
            self.slow_in_a_row = 0
            return True
        return False


# ---------------------------------------------------------------------------
# Talking to the Court
# ---------------------------------------------------------------------------


class Probe:
    """Collects the HTTP status codes, timing and challenge pages seen while one file is fetched."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.statuses: list[int] = []
        self.retry_after = 0.0
        self.seconds = 0.0
        self.challenge = False
        self._started = 0.0

    def on_request(self, request: httpx.Request) -> None:
        self._started = time.monotonic()

    def on_response(self, response: httpx.Response) -> None:
        response.read()
        self.statuses.append(response.status_code)
        self.seconds += time.monotonic() - self._started
        header = response.headers.get("retry-after")
        if header and response.status_code in (429, 503):
            try:
                self.retry_after = max(self.retry_after, min(float(header), 7200.0))
            except ValueError:  # an HTTP date: treat as a long wait
                self.retry_after = max(self.retry_after, 1800.0)
        if response.status_code == 200 and "proceedingQueries" in str(response.url):
            if response.text.lstrip()[:1] == "<":  # the registry answers JSON; HTML here is a challenge or login page
                self.challenge = True


def build_client(transport: httpx.BaseTransport | None = None) -> tuple[httpx.Client, Probe]:
    from scripts.daily_intake import build_fc_client

    client = build_fc_client()
    if transport is not None:
        headers = client.headers
        client.close()
        client = httpx.Client(headers=headers, follow_redirects=True, transport=transport)
    probe = Probe()
    client.event_hooks["request"].append(probe.on_request)
    client.event_hooks["response"].append(probe.on_response)
    return client, probe


def fetch_one(client: httpx.Client, probe: Probe, imm: str, between_requests: Callable[[], None] | None = None) -> tuple[dict[str, Any], str | None, float]:
    """One file, one attempt per request. Returns (result, signal, seconds per request); signal is
    None | 'error' | 'throttle' | 'refused' | 'challenge'."""
    from scripts.fetch_fc_procedural_history import process_imm

    probe.reset()
    try:
        result = process_imm(client, imm, retries=1, between_requests=between_requests)
    except Exception as exc:  # noqa: BLE001 - never let one file end the night
        result = {"imm_number": imm, "error": str(exc)}
    statuses = probe.statuses
    seconds = probe.seconds / max(len(statuses), 1)
    if probe.challenge:
        return result, "challenge", seconds
    if 403 in statuses:
        return result, "refused", seconds
    if any(s == 429 or s >= 500 for s in statuses):
        return result, "throttle", seconds
    if result.get("error"):
        # No reply at all (timeout, connection reset) counts as slow; another 4xx is a plain per-file error.
        return result, ("throttle" if not statuses else "error"), seconds
    return result, None, seconds


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------


def checks_table_exists(db) -> bool:
    return bool(db.execute(text("SELECT to_regclass('public.fc_activity_checks') IS NOT NULL")).scalar())


def facts_table_exists(db) -> bool:
    return bool(db.execute(text("SELECT to_regclass('public.fc_activity_file_facts') IS NOT NULL")).scalar())


def record_file_facts(db, imm: str, result: dict[str, Any], run_id: str) -> bool:
    """Add the Court's facts about a file when they are new or differ from the last ones kept. True when a row was added."""
    from scripts.fetch_fc_procedural_history import _json_safe, _parse_date, court_columns

    facts = _json_safe({**(result.get("court_file") or {}), "style_of_cause": result.get("style_of_cause")})
    if not result.get("court_file"):
        return False
    latest = db.execute(
        text("SELECT facts FROM fc_activity_file_facts WHERE imm_number = :i ORDER BY id DESC LIMIT 1"), {"i": imm}
    ).scalar()
    if isinstance(latest, str):
        latest = json.loads(latest)
    if latest == facts:
        return False
    columns = court_columns(result)
    db.execute(
        text(
            "INSERT INTO fc_activity_file_facts (imm_number, filing_date, city, nature, case_class, track, facts, run_id) "
            "VALUES (:i, :d, :city, :nature, :class, :track, CAST(:f AS JSONB), :r)"
        ),
        {"i": imm, "d": _parse_date(str(facts.get("filing_date") or "")), "city": columns["city_filed"], "nature": columns["nature"],
         "class": columns["case_class"], "track": columns["track"], "f": json.dumps(facts, ensure_ascii=False), "r": run_id},
    )
    db.commit()
    return True


def read_numbers_file(path: str | Path) -> list[str]:
    """IMM numbers from a text file, one per line, in the order given; 'IMM-11001-22..IMM-13600-22' is a range."""
    numbers: list[str] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        value = line.split("#", 1)[0].strip().upper()
        if not value:
            continue
        first, _, last = value.partition("..")
        start, end = parse_imm(first), parse_imm(last or first)
        if start is None or end is None or start[0] != end[0] or end[1] < start[1]:
            raise ValueError(f"not an IMM number or range: {line.strip()}")
        numbers.extend(f"IMM-{number}-{start[0]:02d}" for number in range(start[1], end[1] + 1))
    return list(dict.fromkeys(numbers))


def pulled_since(db, since: datetime) -> set[str]:
    """Numbers with a successful pull (or a confirmed 'no such file') since a moment."""
    rows = db.execute(
        text("SELECT DISTINCT imm_number FROM fc_activity_checks WHERE checked_at >= :s AND outcome IN ('new', 'ok', 'unchanged', 'missing')"),
        {"s": since},
    )
    return {imm for (imm,) in rows}


def list_started_at(run_dir: Path, numbers: list[str]) -> datetime:
    """When this exact list was first used (remembered in the run folder), so each number is pulled once."""
    path = run_dir / f"list_{hashlib.sha256(chr(10).join(numbers).encode('utf-8')).hexdigest()[:12]}.json"
    if path.exists():
        return datetime.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["started_at"])
    started = datetime.now(timezone.utc)
    path.write_text(json.dumps({"started_at": started.isoformat(), "numbers": len(numbers)}), encoding="utf-8")
    return started


def load_rows(db, with_checks: bool) -> list[dict[str, Any]]:
    sql = QUEUE_SQL.format(check_columns=CHECK_COLUMNS if with_checks else NO_CHECK_COLUMNS)
    db.execute(text("SET LOCAL statement_timeout = '900s'"))
    names = ("imm", "case_id", "year", "scraped_timestamp", "last_dt", "last_check", "n_checks", "n_errors")
    return [dict(zip(names, row)) for row in db.execute(text(sql))]


def known_numbers(db, suffix: int) -> set[int]:
    """Sequence numbers already stored for a two-digit year suffix."""
    pattern = rf"^IMM-[0-9]+-{suffix:02d}$"
    full_year = 2000 + suffix if suffix <= 50 else 1900 + suffix
    found: set[int] = set()
    for query in (
        "SELECT split_part(citation, '-', 2)::int FROM fc_activity_cases WHERE year IN (:y, :y1) AND citation ~ :p",
        "SELECT split_part(raw_payload->>'imm_number', '-', 2)::int FROM fc_activity_cases "
        "WHERE year IN (:y, :y1) AND raw_payload->>'imm_number' ~ :p",
        "SELECT split_part(imm_number, '-', 2)::int FROM fc_procedural_history "
        "WHERE imm_number ~ :p AND coalesce(style_of_cause, '') <> ''",
    ):
        found.update(int(v) for (v,) in db.execute(text(query), {"p": pattern, "y": full_year, "y1": full_year + 1}) if v)
    return found


def first_misses(db, suffix: int) -> dict[int, datetime]:
    rows = db.execute(
        text(
            "SELECT split_part(imm_number, '-', 2)::int, min(checked_at) FROM fc_activity_checks "
            "WHERE outcome = 'missing' AND imm_number ~ :p GROUP BY 1"
        ),
        {"p": rf"^IMM-[0-9]+-{suffix:02d}$"},
    )
    return {int(n): ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc) for n, ts in rows}


def record_check(db, imm: str, outcome: str, seen: int | None, new: int | None, run_id: str) -> None:
    db.execute(
        text(
            "INSERT INTO fc_activity_checks (imm_number, outcome, entries_seen, new_entries, run_id) "
            "VALUES (:i, :o, :s, :n, :r)"
        ),
        {"i": imm, "o": outcome, "s": seen, "n": new, "r": run_id},
    )
    db.commit()


ROLLING_SOURCE_TYPE = "fc_registry_rolling"


def find_case_id(db, imm: str, case_id: int | None = None) -> int | None:
    """The existing fc_activity file for this number, however it was first loaded (citation, raw_payload or key)."""
    from scripts.fetch_fc_procedural_history import _activity_hash, _activity_year

    if case_id is not None:
        return case_id
    found = db.execute(text("SELECT id FROM fc_activity_cases WHERE citation = :i ORDER BY id LIMIT 1"), {"i": imm}).scalar()
    if found is None:
        year = _activity_year(imm)
        found = db.execute(
            text(
                "SELECT id FROM fc_activity_cases WHERE year IN (:y, :y1) AND upper(raw_payload->>'imm_number') = :i "
                "ORDER BY id LIMIT 1"
            ),
            {"i": imm, "y": year, "y1": (year or 0) + 1},
        ).scalar()
    if found is None:
        keys = [_activity_hash(prefix, imm) for prefix in ("fc-procedural-endpoint", "fc-daily-intake", "fc-overnight-backlog", "fc-rolling")]
        found = db.execute(text("SELECT id FROM fc_activity_cases WHERE source_key = ANY(:k) ORDER BY id LIMIT 1"), {"k": keys}).scalar()
    return found


def store_insert_only(db, imm: str, result: dict[str, Any], label: str, case_id: int | None = None) -> tuple[int, bool, list[int]]:
    """Add a new file, or only the docket entries an existing file lacks. Existing rows are never changed.
    Returns (case_id, created, new_document_ids)."""
    from backend.database import FCActivityCase, FCActivityDocument
    from scripts.fetch_fc_procedural_history import (
        _activity_hash,
        _activity_year,
        _json_safe,
        _parse_date,
        court_columns,
        filing_date_of,
    )

    existing = find_case_id(db, imm, case_id)
    created = False
    if existing is None:
        case = FCActivityCase(
            source_key=_activity_hash("fc-rolling", imm),
            citation=imm,
            year=_activity_year(imm),
            case_name=result.get("style_of_cause"),
            date_filed=filing_date_of(result),
            **court_columns(result),
            source_type=ROLLING_SOURCE_TYPE,
            source_name=label,
            source_id=imm,
            scraped_timestamp=result.get("fetched_at"),
            raw_payload=_json_safe({**result, "imm_number": imm}),
        )
        db.add(case)
        db.flush()
        existing, created = case.id, True

    new_ids: list[int] = []
    seen: set[tuple[str, str]] = set()
    for entry in result.get("entries_json") or []:
        entry_text = str(entry.get("entry") or "").strip()
        entry_date = entry.get("date") or None
        re_no = str(entry.get("re_no") or "").strip() or None
        docno = str(entry.get("docno") or "").strip() or None
        if not entry_text and not entry_date:
            continue
        entry_hash = _activity_hash(imm, re_no, docno, entry_date, entry_text)
        if re_no is not None and docno is not None:
            if (re_no, docno) in seen:
                continue
            seen.add((re_no, docno))
            if db.query(FCActivityDocument.id).filter(
                FCActivityDocument.case_id == existing, FCActivityDocument.re_no == re_no, FCActivityDocument.docno == docno
            ).first():
                continue
        if db.query(FCActivityDocument.id).filter(
            FCActivityDocument.case_id == existing, FCActivityDocument.entry_hash == entry_hash
        ).first():
            continue
        document = FCActivityDocument(
            case_id=existing, re_no=re_no, docno=docno,
            doc_dt=_parse_date(str(entry_date)) if entry_date else None,
            recorded_entry=entry_text or None, entry_hash=entry_hash,
            raw_document={"imm_number": imm, **entry},
        )
        db.add(document)
        db.flush()
        new_ids.append(document.id)
    db.commit()
    return existing, created, new_ids


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------


def cmd_plan(args: argparse.Namespace) -> int:
    from backend.database import SessionLocal

    now = datetime.now(timezone.utc)
    today = local_now().date()
    with SessionLocal() as db:
        with_checks = checks_table_exists(db)
        rows = load_rows(db, with_checks)
        years = [today.year % 100] + ([(today.year - 1) % 100] if today.month == 1 else [])
        highest = {yy: max(known_numbers(db, yy), default=0) for yy in years}
        db.rollback()
    due = due_queue(rows, today, now)
    print(f"Not-closed files: {len(rows):,}. Due now: {len(due):,}. checks table present: {with_checks}")
    tiers: dict[str, int] = {}
    groups = {0: 0, 1: 0, 2: 0}
    for row in due:
        tiers[str(tier_days(row.get("last_dt"), today, int(row.get("n_checks") or 0)))] = (
            tiers.get(str(tier_days(row.get("last_dt"), today, int(row.get("n_checks") or 0))), 0) + 1
        )
        groups[priority_key(row, today)[0]] += 1
    print("Due by tier (days between pulls):", dict(sorted(tiers.items(), key=lambda kv: int(kv[0]))))
    print(f"Due, filed in the last four calendar years: {groups[0]:,}; older: {groups[1]:,}; without a single entry (asked last): {groups[2]:,}")
    print(f"Estimate at ~{SECONDS_PER_FILE:.0f} s a file: {len(due) * SECONDS_PER_FILE / 3600:.1f} hours for everything due now.")
    for yy, number in highest.items():
        print(f"New-number walk for year {yy:02d} starts after IMM-{number}-{yy:02d}")
    if args.export:
        Path(args.export).write_text("".join(f"{r['imm']}\n" for r in due), encoding="utf-8")
        print(f"Wrote the due list ({len(due):,} IMM numbers, in run order) to {args.export}")
    return 0


# ---------------------------------------------------------------------------
# create-table
# ---------------------------------------------------------------------------


def cmd_create_table(args: argparse.Namespace) -> int:
    from backend.database import SessionLocal

    name, sql, sha256 = TABLES[args.table]
    print(f"SQL SHA-256: {sha256}")
    with SessionLocal() as db:
        exists = checks_table_exists(db) if args.table == "checks" else facts_table_exists(db)
        db.rollback()
        print(f"{name} exists: {exists}")
        if not args.apply:
            print("Dry run: nothing created. Needs Daniel's typed yes, then --apply --expect-sha256 HASH.")
            return 0
        if (args.expect_sha256 or "").lower() != sha256:
            print("STOP: the SQL hash differs from the approved one. Nothing created.")
            return 2
        if exists:
            print("STOP: the table already exists. Nothing created.")
            return 2
        db.connection().exec_driver_sql(sql)
        db.commit()
        print(f"Created {name} (empty). Undo: DROP TABLE {name} (needs Daniel's yes).")
    return 0


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------


class StopNight(Exception):
    """Ends the night cleanly with a stated reason."""


@dataclass
class Night:
    args: argparse.Namespace
    run_id: str
    run_dir: Path
    deadline_epoch: float
    client: httpx.Client
    probe: Probe
    backoff: Backoff
    latency: LatencyWatch = field(default_factory=LatencyWatch)
    log: Callable[[str], None] = print
    stats: dict[str, int] = field(
        default_factory=lambda: {"pulled": 0, "new_files": 0, "new_entries": 0, "missing": 0, "errors": 0, "throttled": 0, "file_facts": 0}
    )
    consecutive_failures: int = 0
    on_failure: Callable[[str], None] | None = None
    consecutive_empty_refresh: int = 0
    fetched_any: bool = False
    health_gate: Any = None

    def check_stop(self) -> None:
        if self.args.stop_file and Path(self.args.stop_file).exists():
            raise StopNight("stop file")
        if time.time() >= self.deadline_epoch:
            raise StopNight("time or window limit")
        if self.health_gate is not None and not self.health_gate.wait_until_healthy():
            raise StopNight("the site itself stayed slow or down")

    def pause(self) -> None:
        if self.fetched_any:
            time.sleep((self.backoff.delay_ms + random.randint(0, self.args.jitter_ms)) / 1000)
        self.fetched_any = True

    def fetch(self, imm: str) -> dict[str, Any] | None:
        """Fetch one number politely. None means it could not be fetched this time (counted, logged)."""
        for attempt in range(3):
            self.check_stop()
            self.pause()
            result, signal, seconds = fetch_one(self.client, self.probe, imm, self.pause)
            if signal in ("refused", "challenge"):
                raise StopNight(f"the Court site refused us ({signal}); stopped, not retried")
            if signal == "throttle":
                self.stats["throttled"] += 1
                self.consecutive_failures += 1  # a throttle counts toward "10 failures in a row"
                if self.consecutive_failures >= 10:
                    raise StopNight("10 failures in a row")
                if self.backoff.capped:
                    raise StopNight("the Court throttled again after the third back-off (already at the slowest rate); stopped for the night")
                pause = self.backoff.on_signal(self.probe.retry_after)
                self.log(f"[back-off] {imm}: throttle signal (HTTP {self.probe.statuses or 'no reply'}); paused {pause:.0f}s, gap now {self.backoff.delay_ms} ms")
                continue
            if signal == "error":
                self.stats["errors"] += 1
                self.consecutive_failures += 1
                self.log(f"[error] {imm}: {result.get('error')}")
                self._failed(imm)
                if self.consecutive_failures >= 10:
                    raise StopNight("10 failures in a row")
                return None
            self.consecutive_failures = 0
            self.backoff.on_clean()
            if self.latency.observe(seconds):
                self.stats["throttled"] += 1
                pause = self.backoff.on_signal()
                self.log(f"[back-off] replies much slower than normal; paused {pause:.0f}s, gap now {self.backoff.delay_ms} ms")
            return result
        self.stats["errors"] += 1  # three throttled attempts on one file: give up on it for tonight
        self._failed(imm)
        return None

    def _failed(self, imm: str) -> None:
        """Record an 'error' check, so a file that keeps failing is left alone after 3 errors in a week."""
        if self.on_failure is not None:
            self.on_failure(imm)


def cmd_run(args: argparse.Namespace) -> int:
    from backend.batch_safety import lower_process_priority
    from backend.database import SessionLocal, engine
    from scripts.daily_intake import is_missing_file

    start, end = parse_hhmm(args.window_start), parse_hhmm(args.window_end)
    now_local = local_now()
    if not args.ignore_window and not in_window(now_local, start, end):
        print(f"Outside the night window {args.window_start} to {args.window_end} (it is {now_local:%H:%M}); nothing done. Use --ignore-window only for a person-supervised trial.")
        return 0
    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    stop_file = Path(args.stop_file) if args.stop_file else run_dir / "stop.txt"
    args.stop_file = str(stop_file)
    if stop_file.exists() and not args.dry_run:
        print(f"Stop file exists ({stop_file}); delete it to run. Nothing done.")
        return 1

    numbers = read_numbers_file(args.numbers_file) if args.numbers_file else []
    run_id = f"roll-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    label = f"FC Activity rolling {datetime.now(timezone.utc):%Y-%m-%d}"
    started = time.time()
    deadline = started + args.max_minutes * 60
    if not args.ignore_window:
        deadline = min(deadline, started + (window_deadline(now_local, end) - now_local).total_seconds())
    log_handle = (run_dir / "run.log").open("a", encoding="utf-8", buffering=1) if not args.dry_run else None

    def log(message: str) -> None:
        line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}Z {message}"
        print(line, flush=True)
        if log_handle:
            log_handle.write(line + "\n")

    log(f"{'DRY RUN (contacts the Court, writes nothing): ' if args.dry_run else ''}{run_id}; priority: {lower_process_priority()}")

    # Last night's throttling halves tonight's cap.
    state_path = run_dir / "state.json"
    cap, new_cap = args.cap, args.new_cap
    state: dict[str, Any] | None = None
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            state = None
    steps = parse_steps(args.step_up)
    step_index = step_up_index(steps, state)
    if steps:
        cap = steps[step_index]
        log(f"Step-up {steps}: tonight is step {step_index + 1} of {len(steps)}, cap {cap:,} refreshes.")
    if state:
        try:
            if int(state.get("throttled", 0)) >= 2:
                cap, new_cap = max(1, min(cap, int(state.get("cap", cap)) // 2)), max(1, min(new_cap, int(state.get("new_cap", new_cap)) // 2))
                log(f"Last night was throttled {state['throttled']} times: cap halved to {cap} refreshes and {new_cap} new files.")
        except (ValueError, OSError):
            pass
    if args.dry_run:
        cap, new_cap = min(cap, args.limit or 20), min(new_cap, args.limit or 20)

    lock_connection = engine.connect()
    try:
        for key in ADVISORY_LOCK_KEYS:
            if not lock_connection.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": key}).scalar():
                log("Another FC Activity run holds the lock; exiting.")
                return 1
        with SessionLocal() as db:
            have_table = checks_table_exists(db)
            have_facts = facts_table_exists(db)
            db.rollback()
        if not have_table and not args.dry_run:
            log("fc_activity_checks does not exist yet; create it first (create-table). Nothing done.")
            return 1

        client, probe = build_client()
        gate = None
        if args.site_health_url:
            from backend.batch_safety import HealthGate

            gate = HealthGate(url=args.site_health_url, log=log)
        night = Night(args, run_id, run_dir, deadline, client, probe, Backoff(delay_ms=args.delay_ms, floor_ms=args.delay_ms), log=log, health_gate=gate)
        if not args.dry_run:
            def record_failure(imm: str) -> None:
                with SessionLocal() as db:
                    record_check(db, imm, "error", None, None, run_id)

            night.on_failure = record_failure
        ledger = None if args.dry_run else (run_dir / f"ledger_{run_id}.jsonl").open("a", encoding="utf-8", buffering=1)
        stopped_by = "finished"
        run_row_id = None
        if not args.dry_run:
            run_row_id = _start_run_row(run_id, cap, new_cap)

        def handle(imm: str, kind: str, result: dict[str, Any], case_id: int | None = None) -> bool:
            """Store one fetched file (additive). True when the file exists at the registry."""
            entries = result.get("entries_json") or []
            if is_missing_file(result):
                night.stats["missing"] += 1
                if not args.dry_run:
                    with SessionLocal() as db:
                        record_check(db, imm, "missing", 0, 0, run_id)
                return False
            night.stats["pulled"] += 1
            if args.dry_run:
                log(f"[dry] {imm}: {len(entries)} entries, status={result.get('case_status')}, would write")
                return True
            with SessionLocal() as db:
                stored_id, created, new_ids = store_insert_only(db, imm, result, label, case_id)
                outcome = "new" if created else ("ok" if new_ids else "unchanged")
                facts_added = have_facts and record_file_facts(db, imm, result, run_id)
                record_check(db, imm, outcome, len(entries), len(new_ids), run_id)
            night.stats["file_facts"] += int(facts_added)
            if created or new_ids:
                assert ledger is not None
                ledger.write(json.dumps({"imm": imm, "case_id": stored_id, "case_created": created, "doc_ids": new_ids}) + "\n")
            night.stats["new_files"] += int(created)
            night.stats["new_entries"] += len(new_ids)
            log(f"[{kind}] {imm}: {'new file, ' if created else ''}{len(new_ids)} new entries ({len(entries)} on file)")
            return True

        try:
            if not args.skip_new:
                this_year = local_now().year
                years = [this_year % 100] + ([(this_year - 1) % 100] if local_now().month == 1 else [])
                found_new = 0
                for yy in years:
                    with SessionLocal() as db:
                        known = known_numbers(db, yy)
                        misses_before = first_misses(db, yy) if have_table else {}
                        last_year_has_files = bool(known) or bool(known_numbers(db, (yy - 1) % 100))
                        db.rollback()
                    start = walk_start(yy, known, this_year, last_year_has_files)
                    if start is None:
                        log(f"No IMM files stored for year {yy:02d} or the year before; refusing to walk from IMM-1.")
                        continue
                    if start == 0:
                        log(f"New year {yy:02d}: no IMM files stored yet; walking from IMM-1-{yy:02d}.")
                    highest = start
                    for number in select_retry(known, highest, misses_before, datetime.now(timezone.utc)):
                        result = night.fetch(f"IMM-{number}-{yy:02d}")
                        if result is not None and handle(f"IMM-{number}-{yy:02d}", "gap", result):
                            found_new += 1
                    misses, number = 0, highest
                    while misses < args.miss_streak and found_new < new_cap:
                        number += 1
                        imm = f"IMM-{number}-{yy:02d}"
                        result = night.fetch(imm)
                        if result is None or not handle(imm, "new", result):
                            misses += 1
                            continue
                        misses, found_new = 0, found_new + 1
                    log(f"New numbers, year {yy:02d}: walked from IMM-{highest + 1}-{yy:02d}; {found_new} found so far")

            if numbers:
                with SessionLocal() as db:
                    done = pulled_since(db, list_started_at(run_dir, numbers)) if have_table and not args.dry_run else set()
                    db.rollback()
                waiting = [imm for imm in numbers if imm not in done]
                list_cap = min(args.list_cap, args.limit or 20) if args.dry_run else args.list_cap
                log(f"Number list: {len(numbers):,} numbers, {len(waiting):,} still to pull; tonight's cap {list_cap:,}.")
                for imm in waiting[:list_cap]:
                    result = night.fetch(imm)
                    if result is not None:
                        handle(imm, "list", result)

            if not args.skip_refresh:
                now = datetime.now(timezone.utc)
                today = local_now().date()
                with SessionLocal() as db:
                    rows = load_rows(db, have_table)
                    db.rollback()
                queue = due_queue(rows, today, now)
                log(f"Refresh queue: {len(queue):,} files due; tonight's cap {cap:,}.")
                for row in queue[:cap]:
                    imm = row["imm"]
                    result = night.fetch(imm)
                    if result is None:
                        continue
                    had_entries = row.get("last_dt") is not None
                    if not handle(imm, "refresh", result, row.get("case_id")) and had_entries:
                        night.consecutive_empty_refresh += 1
                        if night.consecutive_empty_refresh >= 10:
                            raise StopNight("10 files in a row that had entries now come back empty (the registry may be returning nothing)")
                    else:
                        night.consecutive_empty_refresh = 0
        except StopNight as stop:
            stopped_by = str(stop)
            log(f"STOPPED: {stopped_by}")
        finally:
            elapsed = max(time.time() - started, 0.001)
            summary = {**night.stats, "stopped_by": stopped_by, "minutes": round(elapsed / 60, 1), "delay_ms_at_end": night.backoff.delay_ms,
                       "files_per_hour": round(night.stats["pulled"] / elapsed * 3600), "cap": cap, "new_cap": new_cap}
            log(f"Night summary: {summary}")
            if ledger:
                ledger.close()
            if not args.dry_run:
                state_path.write_text(json.dumps({"run_id": run_id, "cap": cap, "new_cap": new_cap, "throttled": night.stats["throttled"],
                                                  "errors": night.stats["errors"], "stopped_by": stopped_by,
                                                  "step_index": step_index}, indent=2), encoding="utf-8")
                _finish_run_row(run_row_id, stopped_by, summary)
            client.close()
            if log_handle:
                log_handle.close()
        return 2 if stopped_by.startswith(("the Court site refused", "10 ")) else 0
    finally:
        for key in ADVISORY_LOCK_KEYS:
            try:
                lock_connection.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
            except Exception:  # noqa: BLE001
                pass
        lock_connection.close()


def _start_run_row(run_id: str, cap: int, new_cap: int) -> int | None:
    from backend.database import IngestionRun, SessionLocal

    with SessionLocal() as db:
        row = IngestionRun(source_type=RUN_SOURCE_TYPE, source_name=run_id, run_type="rolling", status="started",
                           metadata_json={"cap": cap, "new_cap": new_cap})
        db.add(row)
        db.commit()
        return row.id


def _finish_run_row(row_id: int | None, stopped_by: str, summary: dict[str, Any]) -> None:
    from backend.database import IngestionRun, SessionLocal

    if row_id is None:
        return
    with SessionLocal() as db:
        row = db.get(IngestionRun, row_id)
        if row is None:
            return
        row.status = "completed" if not stopped_by.startswith(("the Court site refused", "10 ")) else "failed"
        row.finished_at = datetime.now(timezone.utc)
        row.records_seen = summary["pulled"] + summary["missing"]
        row.records_ingested = summary["new_files"]
        row.records_updated = 0
        row.records_failed = summary["errors"]
        row.metadata_json = summary
        db.commit()


# ---------------------------------------------------------------------------
# undo
# ---------------------------------------------------------------------------


def cmd_undo(args: argparse.Namespace) -> int:
    from backend.database import SessionLocal

    ledger = Path(args.run_dir) / f"ledger_{args.run_id}.jsonl"
    if not ledger.exists():
        print(f"No ledger {ledger}; nothing to undo.")
        return 0
    entries = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
    doc_ids = [d for e in entries for d in e["doc_ids"]]
    case_ids = [e["case_id"] for e in entries if e["case_created"]]
    with SessionLocal() as db:
        checks = db.execute(text("SELECT count(*) FROM fc_activity_checks WHERE run_id = :r"), {"r": args.run_id}).scalar()
        facts = db.execute(text("SELECT count(*) FROM fc_activity_file_facts WHERE run_id = :r"), {"r": args.run_id}).scalar() if facts_table_exists(db) else 0
        docs_now = db.execute(text("SELECT count(*) FROM fc_activity_documents WHERE id = ANY(:i)"), {"i": doc_ids}).scalar() if doc_ids else 0
        db.rollback()
        print(f"Ledger {args.run_id}: {len(case_ids):,} files created, {len(doc_ids):,} entries added ({docs_now:,} still present), {checks:,} check rows, {facts:,} file-fact rows.")
        if not args.yes:
            print("Dry run. Re-run with --yes (needs Daniel's typed OK) to delete exactly these rows.")
            return 0
        if doc_ids:
            db.execute(text("DELETE FROM fc_activity_documents WHERE id = ANY(:i)"), {"i": doc_ids})
        if case_ids:
            db.execute(text("DELETE FROM fc_activity_cases WHERE id = ANY(:i) AND source_type = :t"), {"i": case_ids, "t": ROLLING_SOURCE_TYPE})
        db.execute(text("DELETE FROM fc_activity_checks WHERE run_id = :r"), {"r": args.run_id})
        if facts:
            db.execute(text("DELETE FROM fc_activity_file_facts WHERE run_id = :r"), {"r": args.run_id})
        db.commit()
    ledger.rename(ledger.with_suffix(".undone.jsonl"))
    print("Removed.")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="read-only: what is due and where the new-number walk starts")
    plan.add_argument("--export")
    plan.set_defaults(func=cmd_plan)
    create = sub.add_parser("create-table", help="create one of the task's own tables (dry run unless --apply)")
    create.add_argument("--table", choices=sorted(TABLES), default="checks")
    create.add_argument("--apply", action="store_true")
    create.add_argument("--expect-sha256")
    create.set_defaults(func=cmd_create_table)
    run = sub.add_parser("run", help="the night run")
    run.add_argument("--dry-run", action="store_true", help="fetch and parse --limit files (default 20), write nothing; DOES contact the Court")
    run.add_argument("--limit", type=int)
    run.add_argument("--cap", type=int, default=1200, help="refresh files per night (steady 1200; catch-up 1500, 3000, 5000)")
    run.add_argument("--new-cap", type=int, default=150, help="new IMM files per night (catch-up 500)")
    run.add_argument("--numbers-file", help="one-time list of IMM numbers or ranges (IMM-11001-22..IMM-13600-22), one per line")
    run.add_argument("--list-cap", type=int, default=3000, help="numbers from --numbers-file per night")
    run.add_argument("--max-minutes", type=float, default=120.0, help="hard stop (steady 120; catch-up up to 420)")
    run.add_argument("--step-up", help="e.g. 1500,3000,5000: refresh cap per night, moving up one step only after a clean night (overrides --cap)")
    run.add_argument("--miss-streak", type=int, default=10)
    run.add_argument("--delay-ms", type=int, default=MIN_DELAY_MS, help="gap between files (minimum 2000)")
    run.add_argument("--jitter-ms", type=int, default=500)
    run.add_argument("--window-start", default="23:00")
    run.add_argument("--window-end", default="06:00")
    run.add_argument("--ignore-window", action="store_true", help="only for a person-supervised trial")
    run.add_argument("--skip-new", action="store_true")
    run.add_argument("--skip-refresh", action="store_true")
    run.add_argument("--site-health-url", help="optional: wait while the site itself is slow or down")
    run.add_argument("--run-dir", default=str(DEFAULT_RUN_DIR))
    run.add_argument("--stop-file")
    run.set_defaults(func=cmd_run)
    undo = sub.add_parser("undo", help="remove the rows one night added (dry run unless --yes)")
    undo.add_argument("run_id")
    undo.add_argument("--run-dir", default=str(DEFAULT_RUN_DIR))
    undo.add_argument("--yes", action="store_true")
    undo.set_defaults(func=cmd_undo)
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        if args.delay_ms < MIN_DELAY_MS:
            parser.error(f"--delay-ms must be at least {MIN_DELAY_MS}")
        if args.cap < 1 or args.new_cap < 1 or args.max_minutes <= 0 or args.miss_streak < 1:
            parser.error("caps, minutes and miss streak must be positive")
        if args.list_cap < 1 or args.list_cap > 5000:
            parser.error("--list-cap must be between 1 and 5000")
        if args.cap > 5000:
            parser.error("--cap above 5000 is not approved")
        try:
            parse_steps(args.step_up)
        except ValueError as exc:
            parser.error(str(exc))
        for value in (args.window_start, args.window_end):
            try:
                parse_hhmm(value)
            except ValueError:
                parser.error("window times look like 23:00")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
