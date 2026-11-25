"""Write the metadata reader's first fields (docket, decision date, judge) into ingest_v2, and undo a run.

Writes only to ingest_v2.metadata_runs and ingest_v2.case_metadata (backend/ingest_v2/metadata_schema.sql). It
never writes to public.*; it reads public.cases only through the scripts that call it. Nothing in the site
imports it. The reader itself (metadata.py) is not changed by anything here.

What is stored, and what is left empty:
- FC and FCA: docket, decision date and judge (the author of the reasons). SCC: decision date only (the SCC
  author and panel are not offered yet, and the reader does not read an SCC docket as an essential field).
- A field that a check puts in doubt (metadata.doubtful_fields) is left empty and named in held_fields.
- Two different decision dates with no flag: the date is left empty and held (the writer's own safety rule).
- Counsel, parties and every other fact the reader finds are NOT stored. The full list of flags is.

How a run works: every decision is read exactly as the offline test script reads it (chunker parts, then
read_metadata, then check_metadata with the dataset's citation and date). If the reading is identical to the row
in use for that decision, nothing is written; otherwise one new row is inserted. The row in use is the one from
the latest run that is not undone. Undo deletes the run's rows; only the latest run not undone can be undone.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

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
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.engine import Connection

from backend.ingest_v2 import metadata as reader
from backend.ingest_v2.chunker import CHUNKER_VERSION, chunk_decision

SCHEMA = "ingest_v2"
TABLES = ("metadata_runs", "case_metadata")
FIELDS = ("docket", "decision_date", "judge")
# the reader's fact behind each stored field
FACT_OF = {"docket": "docket", "decision_date": "decision_date", "judge": "author"}
FIELDS_BY_COURT = {"FC": FIELDS, "FCA": FIELDS, "SCC": ("decision_date",)}
SCOPE = tuple(FIELDS_BY_COURT)
SEVERAL_DATES = "write:several-decision-dates"

_md = MetaData(schema=SCHEMA)
metadata_runs = Table(
    "metadata_runs",
    _md,
    Column("run_id", BigInteger, primary_key=True),
    Column("state", Text),
    Column("code_commit", Text),
    Column("reader_version", Text),
    Column("reader_sha256", Text),
    Column("chunker_version", Text),
    Column("selection", Text),
    Column("note", Text),
    Column("decisions_planned", Integer),
    Column("rows_written", Integer),
    Column("decisions_same", Integer),
    Column("finished_at", DateTime(timezone=True)),
)
case_metadata = Table(
    "case_metadata",
    _md,
    Column("metadata_id", BigInteger, primary_key=True),
    Column("case_id", BigInteger),
    Column("run_id", BigInteger),
    Column("court", Text),
    Column("citation", Text),
    Column("source_sha256", Text),
    Column("source_length", Integer),
    Column("output_sha256", Text),
    Column("reader_version", Text),
    Column("status", Text),
    Column("flags", JSONB),
    Column("held_fields", ARRAY(Text)),
    Column("docket_number", Text),
    Column("docket_numbers", ARRAY(Text)),
    Column("decision_date", Date),
    Column("judge", Text),
    Column("judges", ARRAY(Text)),
    Column("sources", JSONB),
)


def reader_sha256() -> str:
    """SHA-256 of metadata.py as loaded, so a run records exactly which reader file it used."""
    return hashlib.sha256(Path(reader.__file__).read_bytes()).hexdigest()


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _distinct(values: list[str]) -> list[str]:
    seen: list[str] = []
    for v in values:
        if v not in seen:
            seen.append(v)
    return seen


@dataclass
class MetadataRow:
    case_id: int
    court: str
    row: dict  # the case_metadata columns, without run_id

    @property
    def fingerprint(self) -> tuple[str, str]:
        return self.row["source_sha256"], self.row["output_sha256"]


def build_row(
    case_id: int, court: str, citation: str | None, full_text: str, dataset_date: str | None, language: str | None
) -> MetadataRow:
    """Read one decision the way the offline test script does and keep only the fields this table offers."""
    court = (court or "").upper()
    if court not in SCOPE:
        raise ValueError(f"court {court!r} is outside FC, FCA and SCC")
    row: dict = {
        "case_id": int(case_id),
        "court": court,
        "citation": citation,
        "source_sha256": _sha(full_text),
        "source_length": len(full_text),
        "reader_version": reader.METADATA_VERSION,
        "held_fields": [],
        "docket_number": None,
        "docket_numbers": [],
        "decision_date": None,
        "judge": None,
        "judges": [],
        "sources": {},
    }
    try:
        chunks = chunk_decision(full_text, court, language)
        parts = [(p.kind, p.start, p.end, p.title) for p in chunks.parts]
        result = reader.read_metadata(full_text, court, None, parts)
        status, flags = reader.check_metadata(full_text, result, citation=citation, dataset_date=dataset_date or None)
    except Exception as exc:  # noqa: BLE001 - one bad decision must not stop a run: it is stored as failed, all empty
        row.update(status="failed", flags=["exception:" + type(exc).__name__])
        row["output_sha256"] = _sha(json.dumps([row["reader_version"], "failed", row["flags"]]))
        return MetadataRow(int(case_id), court, row)

    flags = list(flags)
    doubtful = reader.doubtful_fields(flags)
    offered = FIELDS_BY_COURT[court]
    for name in offered:
        facts = result.all(FACT_OF[name])
        values = _distinct([f.value for f in facts])
        if not values:
            continue
        if FACT_OF[name] in doubtful:
            row["held_fields"].append(name)
            continue
        if name == "decision_date":
            if len(values) > 1:
                row["held_fields"].append(name)
                flags.append(SEVERAL_DATES)
                continue
            row["decision_date"] = dt.date.fromisoformat(values[0])
        elif name == "docket":
            row["docket_numbers"] = values
            row["docket_number"] = values[0]
        else:
            row["judges"] = values
            row["judge"] = values[0] if len(values) == 1 else None
        row["sources"][name] = [
            {"value": f.value, "start": f.start, "end": f.end, "rule": f.rule} for f in facts
        ]
    if SEVERAL_DATES in flags:
        status = "flagged"
    row.update(status=status, flags=flags)
    row["output_sha256"] = _sha(
        json.dumps(
            [
                row["reader_version"],
                status,
                flags,
                row["held_fields"],
                row["docket_numbers"],
                row["decision_date"].isoformat() if row["decision_date"] else None,
                row["judges"],
                row["sources"],
            ],
            sort_keys=True,
            ensure_ascii=False,
        )
    )
    return MetadataRow(int(case_id), court, row)


def tables_exist(conn: Connection) -> list[str]:
    """Which of the two metadata tables exist."""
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
    SELECT DISTINCT ON (m.case_id) m.case_id, m.source_sha256, m.output_sha256
      FROM {SCHEMA}.case_metadata m JOIN {SCHEMA}.metadata_runs r ON r.run_id = m.run_id
     WHERE r.state <> 'undone' AND m.case_id IN :ids
     ORDER BY m.case_id, m.run_id DESC
    """
).bindparams(bindparam("ids", expanding=True))


def current_fingerprints(conn: Connection, case_ids: list[int]) -> dict[int, tuple[str, str]]:
    """(source_sha256, output_sha256) of the row in use for each decision that has one."""
    ids = [int(i) for i in case_ids]
    if not ids:
        return {}
    return {r[0]: (r[1], r[2]) for r in conn.execute(_CURRENT_SQL, {"ids": ids})}


def split_changed(batch: list[MetadataRow], current: dict[int, tuple[str, str]]) -> tuple[list[MetadataRow], list[MetadataRow]]:
    """(to write, same as the row in use)."""
    write = [m for m in batch if current.get(m.case_id) != m.fingerprint]
    same = [m for m in batch if current.get(m.case_id) == m.fingerprint]
    return write, same


def start_run(conn: Connection, *, code_commit: str, selection: str, decisions_planned: int, note: str | None = None) -> int:
    return int(
        conn.execute(
            metadata_runs.insert()
            .values(
                code_commit=code_commit,
                reader_version=reader.METADATA_VERSION,
                reader_sha256=reader_sha256(),
                chunker_version=CHUNKER_VERSION,
                selection=selection,
                note=note,
                decisions_planned=decisions_planned,
            )
            .returning(metadata_runs.c.run_id)
        ).scalar_one()
    )


def write_batch(conn: Connection, run_id: int, batch: list[MetadataRow]) -> int:
    """Insert one row per decision in ``batch``. Insert only: no row that exists is changed."""
    if not batch:
        return 0
    conn.execute(case_metadata.insert(), [{**m.row, "run_id": run_id} for m in batch])
    return len(batch)


def finish_run(conn: Connection, run_id: int, *, state: str, rows_written: int, decisions_same: int) -> None:
    conn.execute(
        update(metadata_runs)
        .where(metadata_runs.c.run_id == run_id)
        .values(state=state, rows_written=rows_written, decisions_same=decisions_same, finished_at=func.now())
    )


def run_row_count(conn: Connection, run_id: int) -> int:
    return int(
        conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.case_metadata WHERE run_id = :r"), {"r": run_id}).scalar_one()
    )


def undo_plan(conn: Connection, run_id: int) -> dict:
    """What undoing ``run_id`` would do, read only. Raises ValueError if it cannot be undone."""
    state = conn.execute(text(f"SELECT state FROM {SCHEMA}.metadata_runs WHERE run_id = :r"), {"r": run_id}).scalar()
    if state is None:
        raise ValueError(f"metadata run {run_id} does not exist")
    if state == "undone":
        raise ValueError(f"metadata run {run_id} is already undone")
    later = [
        r[0]
        for r in conn.execute(
            text(f"SELECT run_id FROM {SCHEMA}.metadata_runs WHERE run_id > :r AND state <> 'undone' ORDER BY 1"),
            {"r": run_id},
        )
    ]
    if later:
        raise ValueError(f"metadata run {run_id} has later runs {later}: undo those first")
    return {"state": state, "case_metadata": run_row_count(conn, run_id)}


def undo_run(conn: Connection, run_id: int) -> dict:
    """Undo ``run_id`` inside the caller's transaction: delete its rows and mark it undone."""
    plan = undo_plan(conn, run_id)
    deleted = conn.execute(text(f"DELETE FROM {SCHEMA}.case_metadata WHERE run_id = :r"), {"r": run_id}).rowcount
    if deleted != plan["case_metadata"]:
        raise RuntimeError(f"deleted {deleted} rows but the plan said {plan['case_metadata']}: rolling back")
    conn.execute(
        text(f"UPDATE {SCHEMA}.metadata_runs SET state = 'undone', finished_at = now() WHERE run_id = :r"),
        {"r": run_id},
    )
    return plan
