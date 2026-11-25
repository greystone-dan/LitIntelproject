"""Write EVERY field the metadata reader reads into ingest_v2, one row per decision, and undo a run.

Daniel, 2026-11-25: extract all fields accurately and store them (parties, counsel and solicitors included), for
FC, FCA, SCC, RPD and RAD. This module stores them; ``metadata_store.py`` (the 11-25 first table: docket, date,
judge, FC only written) is left as it is.

Writes only to ingest_v2.metadata_all_runs and ingest_v2.case_metadata_all (backend/ingest_v2/metadata_all_schema.sql).
It never writes to public.*; the scripts that call it read public.cases. Nothing in the site imports it.

One row per decision per run:
- a few plain columns that mirror public.cases (docket_number, decision_date, judge) for easy use;
- ``fields``: every field the reader read, as {field name: [{value, seq, start, end, rule, attrs}]}. ``start`` and
  ``end`` are the offsets of the words in full_text the value was read from; ``attrs`` holds side, role, type and
  similar details (for counsel: the side they acted for; for a party: its role);
- ``held_fields``: fields the checks put in doubt. A doubted field is stored EMPTY (left out of ``fields``) and
  named here, together with its supporting facts (for example a doubted docket also drops back_docket), so a
  doubted value never shows up anywhere in the row. Empty therefore means "not read or not sure".
- ``flags``: every flag the checks raised.

How a run works: every decision is read exactly as the offline test script reads it (chunker parts, then
read_metadata, then check_metadata). If the reading equals the row in use for that decision, nothing is written;
otherwise one new row is inserted. The row in use is the one from the latest run that is not undone. Undo deletes
the run's rows; only the latest run not undone can be undone.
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
TABLES = ("case_metadata_all", "metadata_all_runs")
SCOPE = ("FC", "FCA", "SCC", "RPD", "RAD")
SEVERAL_DATES = "write:several-decision-dates"
# Fields not cleared for writing, by court: held (stored empty, named in held_fields) whatever the reader says.
# FC solicitors: the Reviewer's blind read (25 Nov 2026) found one wrong with no flag; not re-checked since the fix.
WITHHELD_DEFAULT = (("FC", "solicitor"),)
WITHHELD_FLAG = "write:not-cleared:{field}"

# Facts that only support a main field (the same value read in a second place). When the main field is in doubt
# they are held with it, so the doubted value is not visible under another name.
SUPPORTING = {
    "docket": ("back_docket", "header_file_number"),
    "decision_date": ("header_date", "back_dated", "date_line", "scc_line_date", "scc_date_line", "judgment_delivered_date", "days_hearing_to_decision"),
    "author": ("header_judge", "back_judge", "signature"),
    "hearing_date": ("back_hearing_date", "days_hearing_to_decision"),
    "hearing_place": ("back_place_of_hearing",),
    "party": ("style_of_cause", "party_name"),
}

_md = MetaData(schema=SCHEMA)
metadata_all_runs = Table(
    "metadata_all_runs",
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
case_metadata_all = Table(
    "case_metadata_all",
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
    Column("decision_date", Date),
    Column("judge", Text),
    Column("fields", JSONB),
)


def reader_sha256() -> str:
    """SHA-256 of metadata.py as loaded, so a run records exactly which reader file it used."""
    return hashlib.sha256(Path(reader.__file__).read_bytes()).hexdigest()


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass
class MetadataRow:
    case_id: int
    court: str
    row: dict  # the case_metadata_all columns, without run_id

    @property
    def fingerprint(self) -> tuple[str, str]:
        return self.row["source_sha256"], self.row["output_sha256"]


def held_names(doubtful: set[str]) -> set[str]:
    """Every fact name to leave out when these fields are in doubt (the field and its supporting facts)."""
    out = set(doubtful)
    for name in doubtful:
        out.update(SUPPORTING.get(name, ()))
    return out


def _output_sha(row: dict) -> str:
    return _sha(
        json.dumps(
            [
                row["reader_version"],
                row["status"],
                row["flags"],
                row["held_fields"],
                row["docket_number"],
                row["decision_date"].isoformat() if row["decision_date"] else None,
                row["judge"],
                row["fields"],
            ],
            sort_keys=True,
            ensure_ascii=False,
        )
    )


def build_row(
    case_id: int, court: str, citation: str | None, full_text: str, dataset_date: str | None, language: str | None,
    withheld: tuple[tuple[str, str], ...] = (),
) -> MetadataRow:
    """Read one decision the way the offline test script does and keep every field that is not in doubt."""
    court = (court or "").upper()
    if court not in SCOPE:
        raise ValueError(f"court {court!r} is outside FC, FCA, SCC, RPD and RAD")
    full_text = full_text or ""
    row: dict = {
        "case_id": int(case_id),
        "court": court,
        "citation": citation,
        "source_sha256": _sha(full_text),
        "source_length": len(full_text),
        "reader_version": reader.METADATA_VERSION,
        "held_fields": [],
        "docket_number": None,
        "decision_date": None,
        "judge": None,
        "fields": {},
    }
    try:
        chunks = chunk_decision(full_text, court, language)
        parts = [(p.kind, p.start, p.end, p.title) for p in chunks.parts]
        result = reader.read_metadata(full_text, court, None, parts)
        status, flags = reader.check_metadata(full_text, result, citation=citation, dataset_date=dataset_date or None)
    except Exception as exc:  # noqa: BLE001 - one bad decision must not stop a run: stored as failed, all empty
        row.update(status="failed", flags=["exception:" + type(exc).__name__])
        row["output_sha256"] = _output_sha(row)
        return MetadataRow(int(case_id), court, row)

    flags = list(flags)
    doubtful = set(reader.doubtful_fields(flags))
    dates = sorted({f.value for f in result.all("decision_date")})
    if len(dates) > 1 and "decision_date" not in doubtful:
        doubtful.add("decision_date")
        flags.append(SEVERAL_DATES)
        status = "flagged"
    present = {f.name for f in result.facts}
    for w_court, w_field in withheld:
        if w_court == court and w_field in present:
            doubtful.add(w_field)
            flags.append(WITHHELD_FLAG.format(field=w_field))
    row["held_fields"] = sorted(n for n in doubtful if n in present)
    skip = held_names(doubtful)
    fields: dict[str, list[dict]] = {}
    for f in result.facts:
        if f.name in skip:
            continue
        fields.setdefault(f.name, []).append(
            {"value": f.value, "seq": f.seq, "start": f.start, "end": f.end, "rule": f.rule, "attrs": dict(f.attrs)}
        )
    row["fields"] = fields
    dockets = [x["value"] for x in fields.get("docket", [])]
    if dockets:
        row["docket_number"] = dockets[0]
    if "decision_date" in fields:
        row["decision_date"] = dt.date.fromisoformat(fields["decision_date"][0]["value"])
    authors = list(dict.fromkeys(x["value"] for x in fields.get("author", [])))
    if len(authors) == 1:
        row["judge"] = authors[0]
    row.update(status=status, flags=flags)
    row["output_sha256"] = _output_sha(row)
    return MetadataRow(int(case_id), court, row)


def values(row: dict, name: str) -> list[str]:
    return [x["value"] for x in row["fields"].get(name, [])]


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
    SELECT DISTINCT ON (m.case_id) m.case_id, m.source_sha256, m.output_sha256
      FROM {SCHEMA}.case_metadata_all m JOIN {SCHEMA}.metadata_all_runs r ON r.run_id = m.run_id
     WHERE r.state <> 'undone' AND m.case_id IN :ids
     ORDER BY m.case_id, m.run_id DESC
    """
).bindparams(bindparam("ids", expanding=True))


def current_fingerprints(conn: Connection, case_ids: list[int]) -> dict[int, tuple[str, str]]:
    ids = [int(i) for i in case_ids]
    if not ids:
        return {}
    return {r[0]: (r[1], r[2]) for r in conn.execute(_CURRENT_SQL, {"ids": ids})}


def split_changed(batch: list[MetadataRow], current: dict[int, tuple[str, str]]) -> tuple[list[MetadataRow], list[MetadataRow]]:
    write = [m for m in batch if current.get(m.case_id) != m.fingerprint]
    same = [m for m in batch if current.get(m.case_id) == m.fingerprint]
    return write, same


def start_run(conn: Connection, *, code_commit: str, selection: str, decisions_planned: int, note: str | None = None) -> int:
    return int(
        conn.execute(
            metadata_all_runs.insert()
            .values(
                code_commit=code_commit,
                reader_version=reader.METADATA_VERSION,
                reader_sha256=reader_sha256(),
                chunker_version=CHUNKER_VERSION,
                selection=selection,
                note=note,
                decisions_planned=decisions_planned,
            )
            .returning(metadata_all_runs.c.run_id)
        ).scalar_one()
    )


def write_batch(conn: Connection, run_id: int, batch: list[MetadataRow]) -> int:
    """Insert one row per decision in ``batch``. Insert only: no row that exists is changed."""
    if not batch:
        return 0
    conn.execute(case_metadata_all.insert(), [{**m.row, "run_id": run_id} for m in batch])
    return len(batch)


def finish_run(conn: Connection, run_id: int, *, state: str, rows_written: int, decisions_same: int) -> None:
    conn.execute(
        update(metadata_all_runs)
        .where(metadata_all_runs.c.run_id == run_id)
        .values(state=state, rows_written=rows_written, decisions_same=decisions_same, finished_at=func.now())
    )


def run_row_count(conn: Connection, run_id: int) -> int:
    return int(
        conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.case_metadata_all WHERE run_id = :r"), {"r": run_id}).scalar_one()
    )


def undo_plan(conn: Connection, run_id: int) -> dict:
    """What undoing ``run_id`` would do, read only. Raises ValueError if it cannot be undone."""
    state = conn.execute(text(f"SELECT state FROM {SCHEMA}.metadata_all_runs WHERE run_id = :r"), {"r": run_id}).scalar()
    if state is None:
        raise ValueError(f"all-fields metadata run {run_id} does not exist")
    if state == "undone":
        raise ValueError(f"all-fields metadata run {run_id} is already undone")
    later = [
        r[0]
        for r in conn.execute(
            text(f"SELECT run_id FROM {SCHEMA}.metadata_all_runs WHERE run_id > :r AND state <> 'undone' ORDER BY 1"),
            {"r": run_id},
        )
    ]
    if later:
        raise ValueError(f"all-fields metadata run {run_id} has later runs {later}: undo those first")
    return {"state": state, "case_metadata_all": run_row_count(conn, run_id)}


def undo_run(conn: Connection, run_id: int) -> dict:
    """Undo ``run_id`` inside the caller's transaction: delete its rows and mark it undone."""
    plan = undo_plan(conn, run_id)
    deleted = conn.execute(text(f"DELETE FROM {SCHEMA}.case_metadata_all WHERE run_id = :r"), {"r": run_id}).rowcount
    if deleted != plan["case_metadata_all"]:
        raise RuntimeError(f"deleted {deleted} rows but the plan said {plan['case_metadata_all']}: rolling back")
    conn.execute(
        text(f"UPDATE {SCHEMA}.metadata_all_runs SET state = 'undone', finished_at = now() WHERE run_id = :r"),
        {"r": run_id},
    )
    return plan
