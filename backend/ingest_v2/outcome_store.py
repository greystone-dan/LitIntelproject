"""Store how each decision ended (outcome reader 3.1.1) in ingest_v2, one row per decision, and undo a run.

Daniel, 2026-11-28: write the results to the new database section and leave the flags there. Every decision gets
an answer (granted, dismissed, granted_in_part); doubt is the true/false ``flagged`` column, with the reader's
reason code beside it. Nothing is held back.

Writes only to ingest_v2.outcome_runs and ingest_v2.case_outcomes (backend/ingest_v2/outcome_schema.sql). It never
writes to public.*; the script that calls it reads public.cases. Nothing in the site imports it.

Insert-only: ``write_run`` inserts the run row and every decision row inside the caller's ONE transaction, so a
run is stored whole or not at all, and no row is ever changed afterwards. If a decision's reading equals its row
in use (same text, same answer, flag, reason and reader version) nothing is written for it. The row in use is the
one from the latest run that holds the decision. ``undo_run`` (used only by the undo script) deletes one run's rows
and its run row; only the latest run can be undone.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import BigInteger, Boolean, Column, Integer, MetaData, Table, Text, bindparam, text
from sqlalchemy.engine import Connection

from backend.ingest_v2 import outcome as base_reader
from backend.ingest_v2 import outcome_ending as reader

SCHEMA = "ingest_v2"
TABLES = ("case_outcomes", "outcome_runs")
SCOPE = ("FC", "FCA", "SCC", "RPD", "RAD")
ANSWERS = ("granted", "dismissed", "granted_in_part")

_md = MetaData(schema=SCHEMA)
outcome_runs = Table(
    "outcome_runs",
    _md,
    Column("run_id", BigInteger, primary_key=True),
    Column("code_commit", Text),
    Column("reader_version", Text),
    Column("reader_sha256", Text),
    Column("base_sha256", Text),
    Column("selection", Text),
    Column("note", Text),
    Column("decisions_planned", Integer),
    Column("rows_written", Integer),
    Column("decisions_same", Integer),
    Column("results_sha256", Text),
)
case_outcomes = Table(
    "case_outcomes",
    _md,
    Column("outcome_id", BigInteger, primary_key=True),
    Column("case_id", BigInteger),
    Column("run_id", BigInteger),
    Column("court", Text),
    Column("citation", Text),
    Column("source_sha256", Text),
    Column("source_length", Integer),
    Column("reader_version", Text),
    Column("outcome", Text),
    Column("flagged", Boolean),
    Column("reason", Text),
)


def file_sha256(module) -> str:
    return hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()


def reader_sha256() -> str:
    """SHA-256 of outcome_ending.py as loaded, so a run records exactly which reader file it used."""
    return file_sha256(reader)


def base_sha256() -> str:
    return file_sha256(base_reader)


@dataclass
class OutcomeRow:
    case_id: int
    court: str
    row: dict  # the case_outcomes columns, without run_id

    @property
    def fingerprint(self) -> tuple:
        r = self.row
        return (r["source_sha256"], r["reader_version"], r["outcome"], r["flagged"], r["reason"])


def build_row(case_id: int, court: str, citation: str | None, full_text: str | None) -> OutcomeRow:
    """Read one decision exactly as the dry-run script does: reader.final_answer(text, court)."""
    court = (court or "").upper()
    if court not in SCOPE:
        raise ValueError(f"court {court!r} is outside FC, FCA, SCC, RPD and RAD")
    full_text = full_text or ""
    answer, flag, why = reader.final_answer(full_text, court)
    if answer not in ANSWERS or not isinstance(flag, bool) or not why:
        raise ValueError(f"decision {case_id}: the reader gave {answer!r}, {flag!r}, {why!r}")
    return OutcomeRow(
        int(case_id),
        court,
        {
            "case_id": int(case_id),
            "court": court,
            "citation": citation,
            "source_sha256": hashlib.sha256(full_text.encode("utf-8")).hexdigest(),
            "source_length": len(full_text),
            "reader_version": reader.OUTCOME_VERSION,
            "outcome": answer,
            "flagged": flag,
            "reason": why,
        },
    )


def results_sha256(rows: list[OutcomeRow]) -> str:
    """Fingerprint of a set of answers: one line 'id,court,answer,1|0,reason' per decision, in id order.

    The same value can be computed from the dry-run CSV report, so the answers written can be shown to be the
    answers that were reviewed.
    """
    lines = [
        f"{m.case_id},{m.court},{m.row['outcome']},{1 if m.row['flagged'] else 0},{m.row['reason']}"
        for m in sorted(rows, key=lambda m: m.case_id)
    ]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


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
    SELECT DISTINCT ON (o.case_id) o.case_id, o.source_sha256, o.reader_version, o.outcome, o.flagged, o.reason
      FROM {SCHEMA}.case_outcomes o
     WHERE o.case_id IN :ids
     ORDER BY o.case_id, o.run_id DESC
    """
).bindparams(bindparam("ids", expanding=True))


def current_fingerprints(conn: Connection, case_ids: list[int]) -> dict[int, tuple]:
    ids = [int(i) for i in case_ids]
    if not ids:
        return {}
    return {r[0]: (r[1], r[2], r[3], r[4], r[5]) for r in conn.execute(_CURRENT_SQL, {"ids": ids})}


def split_changed(batch: list[OutcomeRow], current: dict[int, tuple]) -> tuple[list[OutcomeRow], list[OutcomeRow]]:
    write = [m for m in batch if current.get(m.case_id) != m.fingerprint]
    same = [m for m in batch if current.get(m.case_id) == m.fingerprint]
    return write, same


def latest_run_id(conn: Connection) -> int | None:
    return conn.execute(text(f"SELECT max(run_id) FROM {SCHEMA}.outcome_runs")).scalar()


def run_row_count(conn: Connection, run_id: int) -> int:
    return int(
        conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.case_outcomes WHERE run_id = :r"), {"r": run_id}).scalar_one()
    )


def write_run(
    conn: Connection,
    rows: list[OutcomeRow],
    *,
    code_commit: str,
    selection: str,
    decisions_planned: int,
    decisions_same: int,
    seen_latest_run: int | None,
    note: str | None = None,
    batch_size: int = 1000,
) -> int:
    """Insert the run row and one row per decision. Call inside ONE transaction; any error must roll it all back.

    Insert only: no existing row is changed. ``seen_latest_run`` is the latest run id seen when the rows were
    compared; if another run has been stored since, it raises and nothing is written.
    """
    if not rows:
        raise ValueError("nothing to write")
    if len({m.case_id for m in rows}) != len(rows):
        raise ValueError("a decision is listed twice")
    if latest_run_id(conn) != seen_latest_run:
        raise RuntimeError("another outcome run was stored since the comparison: stopping, nothing written")
    run_id = int(
        conn.execute(
            outcome_runs.insert()
            .values(
                code_commit=code_commit,
                reader_version=reader.OUTCOME_VERSION,
                reader_sha256=reader_sha256(),
                base_sha256=base_sha256(),
                selection=selection,
                note=note,
                decisions_planned=decisions_planned,
                rows_written=len(rows),
                decisions_same=decisions_same,
                results_sha256=results_sha256(rows),
            )
            .returning(outcome_runs.c.run_id)
        ).scalar_one()
    )
    for i in range(0, len(rows), batch_size):
        conn.execute(case_outcomes.insert(), [{**m.row, "run_id": run_id} for m in rows[i : i + batch_size]])
    actual = run_row_count(conn, run_id)
    if actual != len(rows):
        raise RuntimeError(f"{actual} rows counted for run {run_id} but {len(rows)} were to be written: rolling back")
    return run_id


def undo_plan(conn: Connection, run_id: int) -> dict:
    """What undoing ``run_id`` would do, read only. Raises ValueError if it cannot be undone."""
    found = conn.execute(text(f"SELECT rows_written FROM {SCHEMA}.outcome_runs WHERE run_id = :r"), {"r": run_id}).scalar()
    if found is None:
        raise ValueError(f"outcome run {run_id} does not exist (or is already undone)")
    latest = latest_run_id(conn)
    if latest != run_id:
        raise ValueError(f"outcome run {run_id} is not the latest run ({latest}): undo that one first")
    return {"rows_written": int(found), "case_outcomes": run_row_count(conn, run_id)}


def undo_run(conn: Connection, run_id: int) -> dict:
    """Undo ``run_id`` inside the caller's transaction: delete its rows, then its run row. Nothing else."""
    plan = undo_plan(conn, run_id)
    deleted = conn.execute(text(f"DELETE FROM {SCHEMA}.case_outcomes WHERE run_id = :r"), {"r": run_id}).rowcount
    if deleted != plan["case_outcomes"]:
        raise RuntimeError(f"deleted {deleted} rows but the plan said {plan['case_outcomes']}: rolling back")
    gone = conn.execute(text(f"DELETE FROM {SCHEMA}.outcome_runs WHERE run_id = :r"), {"r": run_id}).rowcount
    if gone != 1:
        raise RuntimeError(f"{gone} run rows deleted, expected 1: rolling back")
    return plan
