"""Write chunker v2 output into the ingest_v2 database section, and undo a run (plan: chunking-v2, section 2.6).

This is the only module in backend/ingest_v2 that touches the database, and it writes only to the ingest_v2
schema (backend/ingest_v2/schema.sql). It never writes to public.*; it reads public.cases only through the
scripts that call it. Nothing in the site imports it.

How a run works:
- Every decision is chunked and checked. If its source text and output are identical to its current version, it
  is counted as "same" and nothing is written for it.
- Otherwise one new version is written (case_versions, parts, headings, paragraphs) and the decision's
  case_current pointer moves to it, remembering the version before.
- Undo of a run moves those pointers back and deletes the run's versions (their rows go with them). Only the
  latest run that is not already undone can be undone, so pointers are never restored past a newer run.
"""

from __future__ import annotations

import collections
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Integer,
    MetaData,
    Table,
    Text,
    bindparam,
    func,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, insert as pg_insert
from sqlalchemy.engine import Connection

from backend.ingest_v2.checks import check_result
from backend.ingest_v2.chunker import CHUNKER_VERSION, ChunkResult, chunk_decision
from backend.ingest_v2.runlib import sha256_text

SCHEMA = "ingest_v2"
SCOPE = ("FC", "FCA", "SCC", "RPD", "RAD")
ROW_TABLES = ("case_versions", "parts", "headings", "paragraphs")

# Core tables only (no ORM models), so the site's metadata and Alembic never see them.
metadata = MetaData(schema=SCHEMA)
runs = Table(
    "runs",
    metadata,
    Column("run_id", BigInteger, primary_key=True),
    Column("state", Text),
    Column("mode", Text),
    Column("code_commit", Text),
    Column("chunker_version", Text),
    Column("selection", Text),
    Column("note", Text),
    Column("decisions_planned", Integer),
    Column("decisions_written", Integer),
    Column("decisions_same", Integer),
    Column("rows_written", JSONB),
    Column("finished_at", DateTime(timezone=True)),
)
case_versions = Table(
    "case_versions",
    metadata,
    Column("version_id", BigInteger, primary_key=True),
    Column("case_id", BigInteger),
    Column("run_id", BigInteger),
    Column("court", Text),
    Column("citation", Text),
    Column("source_sha256", Text),
    Column("source_length", Integer),
    Column("output_sha256", Text),
    Column("chunker_version", Text),
    Column("numbering", Text),
    Column("status", Text),
    Column("flags", JSONB),
    Column("missing_numbers", ARRAY(Integer)),
)
case_current = Table(
    "case_current",
    metadata,
    Column("case_id", BigInteger, primary_key=True),
    Column("version_id", BigInteger),
    Column("previous_version_id", BigInteger),
    Column("run_id", BigInteger),
    Column("updated_at", DateTime(timezone=True)),
)
parts = Table(
    "parts",
    metadata,
    Column("version_id", BigInteger),
    Column("part_index", Integer),
    Column("kind", Text),
    Column("opinion_number", Integer),
    Column("title", Text),
    Column("start_offset", Integer),
    Column("end_offset", Integer),
)
headings = Table(
    "headings",
    metadata,
    Column("version_id", BigInteger),
    Column("heading_index", Integer),
    Column("part_index", Integer),
    Column("parent_index", Integer),
    Column("level", Integer),
    Column("label", Text),
    Column("style", Text),
    Column("text", Text),
    Column("start_offset", Integer),
    Column("end_offset", Integer),
)
paragraphs = Table(
    "paragraphs",
    metadata,
    Column("version_id", BigInteger),
    Column("paragraph_index", Integer),
    Column("part_index", Integer),
    Column("heading_index", Integer),
    Column("number", Integer),
    Column("kind", Text),
    Column("start_offset", Integer),
    Column("end_offset", Integer),
    Column("text", Text),
    Column("text_sha256", Text),
)


sha256 = sha256_text  # kept under this name for the callers and tests that use it


def output_fingerprint(result: ChunkResult) -> str:
    """Fingerprint of everything that would be stored for a decision except the run it came from."""
    payload = {
        "numbering": result.numbering,
        "parts": [
            [p.index, p.kind, p.start, p.end, p.title, p.opinion_number]
            for p in result.parts
        ],
        "headings": [
            [
                h.index,
                h.part_index,
                h.start,
                h.end,
                h.label,
                h.style,
                h.level,
                h.parent_index,
            ]
            for h in result.headings
        ],
        "paragraphs": [
            [p.index, p.part_index, p.number, p.start, p.end, p.heading_index, p.kind]
            for p in result.paragraphs
        ],
    }
    return sha256(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))


@dataclass
class CaseRows:
    """One decision's rows, ready to insert (version_id is filled in when the version row is written)."""

    case_id: int
    court: str
    citation: str | None
    version: dict
    parts: list[dict] = field(default_factory=list)
    headings: list[dict] = field(default_factory=list)
    paragraphs: list[dict] = field(default_factory=list)

    @property
    def status(self) -> str:
        return self.version["status"]

    @property
    def source_sha256(self) -> str:
        return self.version["source_sha256"]

    @property
    def output_sha256(self) -> str:
        return self.version["output_sha256"]

    def counts(self) -> dict[str, int]:
        return {
            "case_versions": 1,
            "parts": len(self.parts),
            "headings": len(self.headings),
            "paragraphs": len(self.paragraphs),
        }


def build_rows(
    case_id: int, court: str, citation: str | None, full_text: str
) -> CaseRows:
    """Chunk and check one decision and lay out its rows. Pure: no database."""
    court = (court or "").upper()
    if court not in SCOPE:
        raise ValueError(f"court {court!r} is outside FC, FCA, SCC, RPD and RAD")
    result = chunk_decision(full_text, court)
    report = check_result(full_text, result)
    version = {
        "case_id": int(case_id),
        "court": court,
        "citation": citation,
        "source_sha256": sha256(full_text),
        "source_length": len(full_text),
        "output_sha256": output_fingerprint(result),
        "chunker_version": CHUNKER_VERSION,
        "numbering": result.numbering,
        "status": report["status"],
        "flags": report["flags"],
        "missing_numbers": list(result.missing_numbers),
    }
    rows = CaseRows(int(case_id), court, citation, version)
    rows.parts = [
        {
            "part_index": p.index,
            "kind": p.kind,
            "opinion_number": p.opinion_number,
            "title": p.title,
            "start_offset": p.start,
            "end_offset": p.end,
        }
        for p in result.parts
    ]
    rows.headings = [
        {
            "heading_index": h.index,
            "part_index": h.part_index,
            "parent_index": h.parent_index,
            "level": h.level,
            "label": h.label,
            "style": h.style,
            "text": h.text,
            "start_offset": h.start,
            "end_offset": h.end,
        }
        for h in result.headings
    ]
    for p in result.paragraphs:
        body = full_text[p.start : p.end]
        rows.paragraphs.append(
            {
                "paragraph_index": p.index,
                "part_index": p.part_index,
                "heading_index": p.heading_index,
                "number": p.number,
                "kind": p.kind,
                "start_offset": p.start,
                "end_offset": p.end,
                "text": body,
                "text_sha256": sha256(body),
            }
        )
    return rows


def schema_exists(conn: Connection) -> bool:
    return bool(
        conn.execute(
            text("SELECT 1 FROM information_schema.schemata WHERE schema_name = :s"),
            {"s": SCHEMA},
        ).scalar()
    )


COURT_CHECKS = text(
    "SELECT c.conname, pg_get_constraintdef(c.oid) FROM pg_constraint c "
    "JOIN pg_class t ON t.oid = c.conrelid JOIN pg_namespace n ON n.oid = t.relnamespace "
    "WHERE n.nspname = 'ingest_v2' AND t.relname = 'case_versions' AND c.contype = 'c' "
    "AND pg_get_constraintdef(c.oid) LIKE '%court%' ORDER BY 1"
)


def courts_in(definition: str) -> tuple[str, ...]:
    """The court codes named in a check definition, in order."""
    return tuple(re.findall(r"'([A-Z]+)'", definition))


def allowed_courts(conn: Connection) -> set[str]:
    """The courts the live ingest_v2.case_versions court check accepts (all of them must hold)."""
    sets = [set(courts_in(d)) for _, d in conn.execute(COURT_CHECKS)]
    return set.intersection(*sets) if sets else set(SCOPE)


def current_fingerprints(
    conn: Connection, case_ids: Iterable[int]
) -> dict[int, tuple[str, str]]:
    """(source_sha256, output_sha256) of each decision's current version, for the decisions that have one."""
    ids = [int(i) for i in case_ids]
    if not ids:
        return {}
    stmt = (
        select(
            case_current.c.case_id,
            case_versions.c.source_sha256,
            case_versions.c.output_sha256,
        )
        .join(case_versions, case_versions.c.version_id == case_current.c.version_id)
        .where(case_current.c.case_id.in_(bindparam("ids", expanding=True)))
    )
    return {row[0]: (row[1], row[2]) for row in conn.execute(stmt, {"ids": ids})}


def split_changed(
    batch: list[CaseRows], current: dict[int, tuple[str, str]]
) -> tuple[list[CaseRows], list[CaseRows]]:
    """(to write, same as current)."""
    write, same = [], []
    for rows in batch:
        if current.get(rows.case_id) == (rows.source_sha256, rows.output_sha256):
            same.append(rows)
        else:
            write.append(rows)
    return write, same


def start_run(
    conn: Connection,
    *,
    mode: str,
    code_commit: str,
    selection: str,
    decisions_planned: int,
    note: str | None = None,
) -> int:
    return int(
        conn.execute(
            runs.insert()
            .values(
                mode=mode,
                code_commit=code_commit,
                chunker_version=CHUNKER_VERSION,
                selection=selection,
                note=note,
                decisions_planned=decisions_planned,
            )
            .returning(runs.c.run_id)
        ).scalar_one()
    )


def write_batch(
    conn: Connection, run_id: int, batch: list[CaseRows]
) -> collections.Counter:
    """Insert new versions for ``batch`` and move their current pointers. Returns rows written per table."""
    written: collections.Counter = collections.Counter()
    if not batch:
        return written
    if len({rows.case_id for rows in batch}) != len(batch):
        raise RuntimeError("a decision appears twice in one batch")  # checked before anything is inserted
    returned = conn.execute(
        case_versions.insert().returning(
            case_versions.c.version_id,
            case_versions.c.case_id,
            sort_by_parameter_order=True,
        ),
        [{**rows.version, "run_id": run_id} for rows in batch],
    ).all()
    version_of = {case_id: version_id for version_id, case_id in returned}
    if len(version_of) != len(batch):
        raise RuntimeError("a decision appears twice in one batch")
    written["case_versions"] += len(returned)
    for table, key in (
        (parts, "parts"),
        (headings, "headings"),
        (paragraphs, "paragraphs"),
    ):
        payload = [
            {**row, "version_id": version_of[rows.case_id]}
            for rows in batch
            for row in getattr(rows, key)
        ]
        if payload:
            conn.execute(table.insert(), payload)
        written[key] += len(payload)
    upsert = pg_insert(case_current)
    conn.execute(
        upsert.on_conflict_do_update(
            index_elements=[case_current.c.case_id],
            set_={
                "previous_version_id": case_current.c.version_id,
                "version_id": upsert.excluded.version_id,
                "run_id": upsert.excluded.run_id,
                "updated_at": func.now(),
            },
        ),
        [
            {
                "case_id": case_id,
                "version_id": version_id,
                "run_id": run_id,
                "previous_version_id": None,
            }
            for case_id, version_id in version_of.items()
        ],
    )
    return written


def finish_run(
    conn: Connection,
    run_id: int,
    *,
    state: str,
    decisions_written: int,
    decisions_same: int,
    rows_written: dict[str, int],
) -> None:
    conn.execute(
        update(runs)
        .where(runs.c.run_id == run_id)
        .values(
            state=state,
            decisions_written=decisions_written,
            decisions_same=decisions_same,
            rows_written=dict(rows_written),
            finished_at=func.now(),
        )
    )


def run_row_counts(conn: Connection, run_id: int) -> dict[str, int]:
    """Rows a run holds in each table, counted in the database."""
    counts = {}
    for name in ROW_TABLES:
        if name == "case_versions":
            sql = f"SELECT count(*) FROM {SCHEMA}.case_versions WHERE run_id = :r"
        else:
            sql = (
                f"SELECT count(*) FROM {SCHEMA}.{name} t JOIN {SCHEMA}.case_versions v "
                "ON v.version_id = t.version_id WHERE v.run_id = :r"
            )
        counts[name] = int(conn.execute(text(sql), {"r": run_id}).scalar_one())
    counts["case_current"] = int(
        conn.execute(
            text(f"SELECT count(*) FROM {SCHEMA}.case_current WHERE run_id = :r"),
            {"r": run_id},
        ).scalar_one()
    )
    return counts


_LATER_RUNS_SQL = f"SELECT run_id FROM {SCHEMA}.runs WHERE run_id > :r AND state <> 'undone' ORDER BY run_id"
_RESTORE_SQL = f"""
    SELECT cc.case_id,
           (SELECT max(v.version_id) FROM {SCHEMA}.case_versions v JOIN {SCHEMA}.runs r ON r.run_id = v.run_id
             WHERE v.case_id = cc.case_id AND v.run_id <> :r AND r.state <> 'undone') AS restore_to
      FROM {SCHEMA}.case_current cc
     WHERE cc.run_id = :r
"""


def undo_plan(conn: Connection, run_id: int) -> dict:
    """What undoing ``run_id`` would do, read only. Raises if it cannot be undone."""
    state = conn.execute(
        text(f"SELECT state FROM {SCHEMA}.runs WHERE run_id = :r"), {"r": run_id}
    ).scalar()
    if state is None:
        raise ValueError(f"run {run_id} does not exist")
    if state == "undone":
        raise ValueError(f"run {run_id} is already undone")
    later = [row[0] for row in conn.execute(text(_LATER_RUNS_SQL), {"r": run_id})]
    if later:
        raise ValueError(f"run {run_id} has later runs {later}: undo those first")
    restore = conn.execute(text(_RESTORE_SQL), {"r": run_id}).all()
    plan = run_row_counts(conn, run_id)
    plan["pointers_moved_back"] = sum(1 for _, to in restore if to is not None)
    plan["pointers_removed"] = sum(1 for _, to in restore if to is None)
    plan["state"] = state
    return plan


def undo_run(conn: Connection, run_id: int) -> dict:
    """Undo ``run_id`` inside the caller's transaction. Returns the counts it acted on (equal to undo_plan)."""
    plan = undo_plan(conn, run_id)
    restore = conn.execute(text(_RESTORE_SQL), {"r": run_id}).all()
    moved = [(case_id, to) for case_id, to in restore if to is not None]
    removed = [case_id for case_id, to in restore if to is None]
    if moved:
        conn.execute(
            text(
                f"""
                UPDATE {SCHEMA}.case_current cc
                   SET version_id = v.version_id,
                       run_id = v.run_id,
                       previous_version_id = (
                           SELECT max(p.version_id) FROM {SCHEMA}.case_versions p
                             JOIN {SCHEMA}.runs r ON r.run_id = p.run_id
                            WHERE p.case_id = v.case_id AND p.version_id < v.version_id
                              AND p.run_id <> :r AND r.state <> 'undone'),
                       updated_at = now()
                  FROM {SCHEMA}.case_versions v
                 WHERE v.version_id = :to AND cc.case_id = :case_id
                """
            ),
            [{"case_id": case_id, "to": to, "r": run_id} for case_id, to in moved],
        )
    if removed:
        conn.execute(
            text(
                f"DELETE FROM {SCHEMA}.case_current WHERE case_id = :case_id AND run_id = :r"
            ),
            [{"case_id": case_id, "r": run_id} for case_id in removed],
        )
    deleted = conn.execute(
        text(f"DELETE FROM {SCHEMA}.case_versions WHERE run_id = :r"), {"r": run_id}
    ).rowcount
    if deleted != plan["case_versions"]:
        raise RuntimeError(
            f"deleted {deleted} versions but the plan said {plan['case_versions']}: rolling back"
        )
    conn.execute(
        text(
            f"UPDATE {SCHEMA}.runs SET state = 'undone', finished_at = now() WHERE run_id = :r"
        ),
        {"r": run_id},
    )
    return plan


_SITE_URL_CODE = (
    "from sqlalchemy.engine import make_url\n"
    "from backend.database import DATABASE_URL\n"
    "print(make_url(str(DATABASE_URL)).render_as_string(hide_password=False) "
    "if not hasattr(DATABASE_URL, 'render_as_string') else DATABASE_URL.render_as_string(hide_password=False))"
)


def site_database_url(site_dir: str) -> str:
    """The site's own database URL, read the way the site reads it (its settings file), without printing it.

    Runs a short Python process inside ``site_dir`` so the site's own backend/database.py builds the URL. The URL
    (which holds the password) is returned to the caller only; callers print describe_url() instead.
    """
    import subprocess
    import sys as _sys

    done = subprocess.run(
        [_sys.executable, "-c", _SITE_URL_CODE],
        cwd=site_dir,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if done.returncode != 0:
        raise RuntimeError(
            f"could not read the site's database settings in {site_dir} (exit {done.returncode})"
        )
    url = done.stdout.strip().splitlines()[-1] if done.stdout.strip() else ""
    if not url:
        raise RuntimeError(f"the site's database settings in {site_dir} gave no URL")
    return url


def describe_url(url: str) -> str:
    """user@host:port/database, never the password."""
    from sqlalchemy.engine import make_url

    parsed = make_url(url)
    return f"{parsed.username}@{parsed.host}:{parsed.port or 5432}/{parsed.database}"


def resolve_url(database_url: str | None, site_dir: str | None) -> str:
    """--database-url, else --site-dir (the site's own login), else DATABASE_URL."""
    import os

    if database_url:
        return database_url
    if site_dir:
        return site_database_url(site_dir)
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit(
            "no database URL: pass --site-dir, --database-url or set DATABASE_URL"
        )
    return url
