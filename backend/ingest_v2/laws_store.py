"""Store the text of laws (laws.py output) in ingest_v2, one law at a time, and undo a run.

Daniel, 2026-12-01: store the text of the laws we can, in a shape like the cases: headings and provisions in order.
Current text only. Writes only to ingest_v2.law_runs, law_versions, law_parts, law_headings and law_provisions
(backend/ingest_v2/laws_schema.sql). It never writes to public.*. Nothing in the site imports it.

Insert-only. One run holds one law_versions row per law written. If a law's file hash and reader version equal those
of the row in use for it (the latest run that is not undone), nothing is written for it. Undo deletes the run's
law_versions rows (the other four tables follow by ON DELETE CASCADE) and marks the run undone; only the latest run
that is not undone can be undone.

Everything is built by pure functions first (``build_law_rows``), so the exact rows, and their counts, are known
before any connection is made: the dry run prints them and the write inserts exactly those.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass

from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    Table,
    Text,
    bindparam,
    func,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from backend.ingest_v2 import laws

SCHEMA = "ingest_v2"
TABLES = ("law_runs", "law_versions", "law_parts", "law_headings", "law_provisions")
CHUNK = 2000

_md = MetaData(schema=SCHEMA)
law_runs = Table(
    "law_runs",
    _md,
    Column("run_id", BigInteger, primary_key=True),
    Column("state", Text),
    Column("code_commit", Text),
    Column("reader_version", Text),
    Column("source_commit", Text),
    Column("selection", Text),
    Column("note", Text),
    Column("laws_planned", Integer),
    Column("laws_written", Integer),
    Column("rows_written", JSONB),
    Column("finished_at", DateTime(timezone=True)),
)
law_versions = Table(
    "law_versions",
    _md,
    Column("version_id", BigInteger, primary_key=True),
    Column("law_id", Text),
    Column("run_id", BigInteger),
    Column("instrument_key", Text),
    Column("kind", Text),
    Column("lang", Text),
    Column("title", Text),
    Column("short_title", Text),
    Column("number", Text),
    Column("current_to", Date),
    Column("pit_date", Date),
    Column("last_amended", Date),
    Column("source_sha256", Text),
    Column("flat_text", Text),
    Column("flat_sha256", Text),
    Column("reader_version", Text),
    Column("status", Text),
    Column("flags", JSONB),
    Column("counts", JSONB),
)
law_parts = Table(
    "law_parts",
    _md,
    Column("version_id", BigInteger, primary_key=True),
    Column("part_index", Integer, primary_key=True),
    Column("kind", Text),
    Column("title", Text),
    Column("start_offset", Integer),
    Column("end_offset", Integer),
)
law_headings = Table(
    "law_headings",
    _md,
    Column("version_id", BigInteger, primary_key=True),
    Column("heading_index", Integer, primary_key=True),
    Column("part_index", Integer),
    Column("parent_index", Integer),
    Column("level", Integer),
    Column("label", Text),
    Column("text", Text),
    Column("start_offset", Integer),
    Column("end_offset", Integer),
)
law_provisions = Table(
    "law_provisions",
    _md,
    Column("version_id", BigInteger, primary_key=True),
    Column("provision_index", Integer, primary_key=True),
    Column("part_index", Integer),
    Column("heading_index", Integer),
    Column("parent_index", Integer),
    Column("zone", Text),
    Column("level", Text),
    Column("label", Text),
    Column("address", Text),
    Column("marginal_note", Text),
    Column("text", Text),
    Column("text_sha256", Text),
    Column("in_force_from", Date),
    Column("status", Text),
    Column("defined_term", Text),
    Column("notes", JSONB),
    Column("start_offset", Integer),
    Column("end_offset", Integer),
)


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _date(value: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value[:10]) if value else None
    except ValueError:
        return None


@dataclass
class LawRows:
    """Everything one law will insert, ready to write. Counts are exact before any connection is made."""

    law_id: str
    version: dict
    parts: list[dict]
    headings: list[dict]
    provisions: list[dict]
    failed_checks: list[str]

    @property
    def fingerprint(self) -> tuple[str, str]:
        return (self.version["source_sha256"], self.version["reader_version"])

    def counts(self) -> dict[str, int]:
        return {
            "law_versions": 1,
            "law_parts": len(self.parts),
            "law_headings": len(self.headings),
            "law_provisions": len(self.provisions),
        }


# Checks that must pass for a law to be written at all; a difference from the offline index is only a flag.
BLOCKING_CHECKS = ("offsets_point_at_text", "addresses_unique", "body_text_matches_independent_read")


def build_law_rows(
    law: laws.LawResult,
    xml_bytes: bytes,
    *,
    instrument_key: str | None = None,
    index_sections: list[str] | None = None,
) -> LawRows:
    checks = laws.run_checks(xml_bytes, law, index_sections)
    failed = [c.name for c in checks if not c.ok and c.name in BLOCKING_CHECKS]
    index_diff = [c.name for c in checks if not c.ok and c.name not in BLOCKING_CHECKS]
    flags = list(law.flags) + index_diff
    version = {
        "law_id": law.law_id,
        "instrument_key": instrument_key,
        "kind": law.kind,
        "lang": law.lang,
        "title": law.title,
        "short_title": law.short_title,
        "number": law.number,
        "current_to": _date(law.current_date),
        "pit_date": _date(law.pit_date),
        "last_amended": _date(law.last_amended),
        "source_sha256": law.source_sha256,
        "flat_text": law.flat_text,
        "flat_sha256": law.flat_sha256,
        "reader_version": law.reader_version,
        "status": "flagged" if flags else "passed",
        "flags": flags,
        "counts": law.counts(),
    }
    parts = [
        {"part_index": p.part_index, "kind": p.kind, "title": p.title, "start_offset": p.start_offset, "end_offset": p.end_offset}
        for p in law.parts
    ]
    headings = [
        {
            "heading_index": h.heading_index,
            "part_index": h.part_index,
            "parent_index": h.parent_index,
            "level": h.level,
            "label": h.label,
            "text": h.text,
            "start_offset": h.start_offset,
            "end_offset": h.end_offset,
        }
        for h in law.headings
    ]
    provisions = [
        {
            "provision_index": p.provision_index,
            "part_index": p.part_index,
            "heading_index": p.heading_index,
            "parent_index": p.parent_index,
            "zone": p.zone,
            "level": p.level,
            "label": p.label,
            "address": p.address,
            "marginal_note": p.marginal_note,
            "text": p.text,
            "text_sha256": _sha(p.text),
            "in_force_from": _date(p.in_force_from),
            "status": p.status,
            "defined_term": p.defined_term,
            "notes": p.notes,
            "start_offset": p.start_offset,
            "end_offset": p.end_offset,
        }
        for p in law.provisions
    ]
    return LawRows(law.law_id, version, parts, headings, provisions, failed)


# ---------------------------------------------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------------------------------------------


def tables_exist(conn: Connection) -> list[str]:
    return [
        r[0]
        for r in conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = :s AND table_name IN :t ORDER BY 1"
            ).bindparams(bindparam("t", expanding=True)),
            {"s": SCHEMA, "t": list(TABLES)},
        )
    ]


_CURRENT_SQL = text(
    f"""
    SELECT DISTINCT ON (v.law_id) v.law_id, v.source_sha256, v.reader_version
      FROM {SCHEMA}.law_versions v JOIN {SCHEMA}.law_runs r ON r.run_id = v.run_id
     WHERE r.state <> 'undone' AND v.law_id IN :ids
     ORDER BY v.law_id, v.run_id DESC
    """
).bindparams(bindparam("ids", expanding=True))


def current_fingerprints(conn: Connection, law_ids: list[str]) -> dict[str, tuple[str, str]]:
    if not law_ids:
        return {}
    return {r[0]: (r[1], r[2]) for r in conn.execute(_CURRENT_SQL, {"ids": list(law_ids)})}


def split_changed(batch: list[LawRows], current: dict[str, tuple[str, str]]) -> tuple[list[LawRows], list[LawRows]]:
    write = [m for m in batch if current.get(m.law_id) != m.fingerprint]
    same = [m for m in batch if current.get(m.law_id) == m.fingerprint]
    return write, same


def start_run(conn: Connection, *, code_commit: str, source_commit: str, selection: str, laws_planned: int, note: str | None = None) -> int:
    return int(
        conn.execute(
            law_runs.insert()
            .values(
                code_commit=code_commit,
                reader_version=laws.READER_VERSION,
                source_commit=source_commit,
                selection=selection,
                note=note,
                laws_planned=laws_planned,
            )
            .returning(law_runs.c.run_id)
        ).scalar_one()
    )


def write_law(conn: Connection, run_id: int, rows: LawRows) -> dict[str, int]:
    """Insert one law: its version row, then its parts, headings and provisions. Insert only."""
    if rows.failed_checks:
        raise ValueError(f"{rows.law_id}: blocking checks failed: {rows.failed_checks}")
    version_id = int(conn.execute(law_versions.insert().values(**rows.version, run_id=run_id).returning(law_versions.c.version_id)).scalar_one())
    for table, items in ((law_parts, rows.parts), (law_headings, rows.headings), (law_provisions, rows.provisions)):
        for i in range(0, len(items), CHUNK):
            conn.execute(table.insert(), [{**r, "version_id": version_id} for r in items[i : i + CHUNK]])
    return rows.counts()


def finish_run(conn: Connection, run_id: int, *, state: str, laws_written: int, rows_written: dict) -> None:
    conn.execute(
        update(law_runs)
        .where(law_runs.c.run_id == run_id)
        .values(state=state, laws_written=laws_written, rows_written=rows_written, finished_at=func.now())
    )


def run_counts(conn: Connection, run_id: int) -> dict[str, int]:
    """Rows the run holds in each of the four data tables (read only)."""
    q = text(
        f"""
        SELECT (SELECT count(*) FROM {SCHEMA}.law_versions WHERE run_id = :r),
               (SELECT count(*) FROM {SCHEMA}.law_parts p JOIN {SCHEMA}.law_versions v USING (version_id) WHERE v.run_id = :r),
               (SELECT count(*) FROM {SCHEMA}.law_headings h JOIN {SCHEMA}.law_versions v USING (version_id) WHERE v.run_id = :r),
               (SELECT count(*) FROM {SCHEMA}.law_provisions x JOIN {SCHEMA}.law_versions v USING (version_id) WHERE v.run_id = :r)
        """
    )
    a, b, c, d = conn.execute(q, {"r": run_id}).one()
    return {"law_versions": int(a), "law_parts": int(b), "law_headings": int(c), "law_provisions": int(d)}


def undo_plan(conn: Connection, run_id: int) -> dict:
    """What undoing ``run_id`` would do, read only. Raises ValueError if it cannot be undone."""
    state = conn.execute(text(f"SELECT state FROM {SCHEMA}.law_runs WHERE run_id = :r"), {"r": run_id}).scalar()
    if state is None:
        raise ValueError(f"law run {run_id} does not exist")
    if state == "undone":
        raise ValueError(f"law run {run_id} is already undone")
    later = [
        r[0]
        for r in conn.execute(
            text(f"SELECT run_id FROM {SCHEMA}.law_runs WHERE run_id > :r AND state <> 'undone' ORDER BY 1"), {"r": run_id}
        )
    ]
    if later:
        raise ValueError(f"law run {run_id} has later runs {later}: undo those first")
    return {"state": state, **run_counts(conn, run_id)}


def undo_run(conn: Connection, run_id: int) -> dict:
    """Undo ``run_id`` inside the caller's transaction: delete its law_versions rows (the rest cascade), mark it undone."""
    plan = undo_plan(conn, run_id)
    deleted = conn.execute(text(f"DELETE FROM {SCHEMA}.law_versions WHERE run_id = :r"), {"r": run_id}).rowcount
    if deleted != plan["law_versions"]:
        raise RuntimeError(f"deleted {deleted} law rows but the plan said {plan['law_versions']}: rolling back")
    conn.execute(text(f"UPDATE {SCHEMA}.law_runs SET state = 'undone', finished_at = now() WHERE run_id = :r"), {"r": run_id})
    return plan
