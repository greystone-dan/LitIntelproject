"""Store the outcome readings of FC, FCA and SCC decisions (reader 4, backend/ingest_v2/outcome_rules) and undo a run.

Writes only to ingest_v2.outcome_reading_runs and ingest_v2.outcome_readings (outcome_reading_schema.sql). Insert-only:
``write_run`` inserts the run row and every decision row inside the caller's ONE transaction, so a run is stored whole or
not at all, and no row is changed afterwards. A decision whose reading equals its row in use gets no new row. ``undo_run``
deletes the rows of the latest run and its run row, nothing else.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import BigInteger, Boolean, Column, Integer, MetaData, Table, Text, bindparam, text
from sqlalchemy.engine import Connection

from backend.ingest_v2 import outcome_rules
from backend.ingest_v2.outcome_rules.french import FRENCH_FILE
from backend.ingest_v2.outcome_rules.hand_read import HAND_READ_FILE
from backend.ingest_v2.runlib import sha256_text

SCHEMA = "ingest_v2"
TABLES = ("outcome_reading_runs", "outcome_readings")
SCOPE = ("FC", "FCA", "SCC")
READ_COLUMNS = ("kind", "result", "flagged", "reason", "quote", "quote_language", "quote_start", "quote_end")
FINGERPRINT = ("source_sha256", "reader_version", "french_used", *READ_COLUMNS)

_md = MetaData(schema=SCHEMA)
runs = Table(
    "outcome_reading_runs",
    _md,
    Column("run_id", BigInteger, primary_key=True),
    Column("code_commit", Text),
    Column("reader_version", Text),
    Column("reader_sha256", Text),
    Column("french_sha256", Text),
    Column("selection", Text),
    Column("note", Text),
    Column("decisions_planned", Integer),
    Column("rows_written", Integer),
    Column("decisions_same", Integer),
    Column("results_sha256", Text),
)
readings = Table(
    "outcome_readings",
    _md,
    Column("reading_id", BigInteger, primary_key=True),
    Column("case_id", BigInteger),
    Column("run_id", BigInteger),
    Column("court", Text),
    Column("citation", Text),
    Column("source_sha256", Text),
    Column("source_length", Integer),
    Column("reader_version", Text),
    Column("french_used", Boolean),
    Column("kind", Text),
    Column("result", Text),
    Column("flagged", Boolean),
    Column("reason", Text),
    Column("quote", Text),
    Column("quote_language", Text),
    Column("quote_start", Integer),
    Column("quote_end", Integer),
)


def reader_sha256() -> str:
    """SHA-256 over the name and content of every file of the reader, whatever the line endings of the checkout."""
    digest = hashlib.sha256()
    for path in [*sorted(Path(outcome_rules.__file__).parent.glob("*.py")), HAND_READ_FILE]:
        digest.update(path.name.encode() + b"\n" + path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def french_sha256() -> str:
    return hashlib.sha256(FRENCH_FILE.read_bytes()).hexdigest()


@dataclass
class ReadingRow:
    case_id: int
    court: str
    row: dict  # the outcome_readings columns, without run_id

    @property
    def fingerprint(self) -> tuple:
        return tuple(self.row[name] for name in FINGERPRINT)


def build_row(case_id: int, court: str, citation: str | None, full_text: str | None, french=None) -> ReadingRow:
    """Read one decision. ``french`` is what its French version says (outcome_rules.french.load), if there is one."""
    court = (court or "").upper()
    if court not in SCOPE:
        raise ValueError(f"court {court!r} is outside FC, FCA and SCC")
    full_text = full_text or ""
    found = outcome_rules.read_outcome(full_text, court, french, citation)
    row = {
        "case_id": int(case_id),
        "court": court,
        "citation": citation,
        "source_sha256": sha256_text(full_text),
        "source_length": len(full_text),
        "reader_version": outcome_rules.READER_VERSION,
        "french_used": french is not None,
        "kind": found.kind,
        "result": found.result,
        "flagged": found.flagged,
        "reason": found.why,
        "quote": found.quote,
        "quote_language": found.quote_language,
        "quote_start": found.quote_start,
        "quote_end": found.quote_end,
    }
    return ReadingRow(int(case_id), court, row)


def result_line(row: ReadingRow) -> str:
    r = row.row
    return f"{row.case_id},{row.court},{r['kind']},{r['result'] or '-'},{int(r['flagged'])},{r['reason']}"


def results_sha256(rows: list[ReadingRow]) -> str:
    """Fingerprint of a set of readings, to show that the rows written are the rows that were reviewed."""
    return sha256_text("\n".join(result_line(row) for row in sorted(rows, key=lambda row: row.case_id)))


# ---- database


def tables_exist(conn: Connection) -> list[str]:
    found = conn.execute(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema = :s AND table_name IN :t ORDER BY 1").bindparams(
            bindparam("t", expanding=True)
        ),
        {"s": SCHEMA, "t": list(TABLES)},
    )
    return [row[0] for row in found]


_CURRENT_SQL = text(
    f"SELECT DISTINCT ON (case_id) case_id, {', '.join(FINGERPRINT)} FROM {SCHEMA}.outcome_readings "
    "WHERE case_id IN :ids ORDER BY case_id, run_id DESC"
).bindparams(bindparam("ids", expanding=True))


def current_fingerprints(conn: Connection, case_ids: list[int]) -> dict[int, tuple]:
    ids = [int(i) for i in case_ids]
    return {row[0]: tuple(row[1:]) for row in conn.execute(_CURRENT_SQL, {"ids": ids})} if ids else {}


def split_changed(batch: list[ReadingRow], current: dict[int, tuple]) -> tuple[list[ReadingRow], list[ReadingRow]]:
    """The rows to write, and those equal to the row in use."""
    write = [row for row in batch if current.get(row.case_id) != row.fingerprint]
    same = [row for row in batch if current.get(row.case_id) == row.fingerprint]
    return write, same


def latest_run_id(conn: Connection) -> int | None:
    return conn.execute(text(f"SELECT max(run_id) FROM {SCHEMA}.outcome_reading_runs")).scalar()


def run_row_count(conn: Connection, run_id: int) -> int:
    counted = conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.outcome_readings WHERE run_id = :r"), {"r": run_id})
    return int(counted.scalar_one())


def write_run(
    conn: Connection,
    rows: list[ReadingRow],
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

    ``seen_latest_run`` is the latest run id seen when the rows were compared; if another run has been stored since, it
    raises and nothing is written.
    """
    if not rows:
        raise ValueError("nothing to write")
    if len({row.case_id for row in rows}) != len(rows):
        raise ValueError("a decision is listed twice")
    if latest_run_id(conn) != seen_latest_run:
        raise RuntimeError("another outcome run was stored since the comparison: stopping, nothing written")
    run = runs.insert().values(
        code_commit=code_commit,
        reader_version=outcome_rules.READER_VERSION,
        reader_sha256=reader_sha256(),
        french_sha256=french_sha256(),
        selection=selection,
        note=note,
        decisions_planned=decisions_planned,
        rows_written=len(rows),
        decisions_same=decisions_same,
        results_sha256=results_sha256(rows),
    )
    run_id = int(conn.execute(run.returning(runs.c.run_id)).scalar_one())
    for i in range(0, len(rows), batch_size):
        conn.execute(readings.insert(), [{**row.row, "run_id": run_id} for row in rows[i : i + batch_size]])
    actual = run_row_count(conn, run_id)
    if actual != len(rows):
        raise RuntimeError(f"{actual} rows counted for run {run_id} but {len(rows)} were to be written: rolling back")
    return run_id


def undo_plan(conn: Connection, run_id: int) -> dict:
    """What undoing ``run_id`` would do, read only. Raises ValueError if it cannot be undone."""
    found = conn.execute(text(f"SELECT rows_written FROM {SCHEMA}.outcome_reading_runs WHERE run_id = :r"), {"r": run_id}).scalar()
    if found is None:
        raise ValueError(f"outcome reading run {run_id} does not exist (or is already undone)")
    latest = latest_run_id(conn)
    if latest != run_id:
        raise ValueError(f"outcome reading run {run_id} is not the latest run ({latest}): undo that one first")
    return {"rows_written": int(found), "outcome_readings": run_row_count(conn, run_id)}


def undo_run(conn: Connection, run_id: int) -> dict:
    """Undo ``run_id`` inside the caller's transaction: delete its rows, then its run row. Nothing else."""
    plan = undo_plan(conn, run_id)
    deleted = conn.execute(text(f"DELETE FROM {SCHEMA}.outcome_readings WHERE run_id = :r"), {"r": run_id}).rowcount
    if deleted != plan["outcome_readings"]:
        raise RuntimeError(f"deleted {deleted} rows but the plan said {plan['outcome_readings']}: rolling back")
    gone = conn.execute(text(f"DELETE FROM {SCHEMA}.outcome_reading_runs WHERE run_id = :r"), {"r": run_id}).rowcount
    if gone != 1:
        raise RuntimeError(f"{gone} run rows deleted, expected 1: rolling back")
    return plan
