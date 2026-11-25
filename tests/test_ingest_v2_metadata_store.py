"""Tests for the ingest_v2 metadata writer (backend/ingest_v2/metadata_store.py) and its two tables.

The row-building tests need no database. The round trip (tables, write, same again, changed, undo) needs a
THROWAWAY Postgres database named in INGEST_V2_TEST_DATABASE_URL; it creates and drops the ingest_v2 schema there,
so never point it at a real database. Without that variable it skips with a visible reason.
"""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import pytest

from backend.ingest_v2 import metadata as reader
from backend.ingest_v2 import metadata_store as ms

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = ROOT / "backend" / "ingest_v2" / "schema.sql"
METADATA_SQL = ROOT / "backend" / "ingest_v2" / "metadata_schema.sql"

DECISION = (
    "Smith v. Canada (Citizenship and Immigration)\nDecision Content\nDate: 20220105\nDocket: IMM-1-21\n"
    "Citation: 2022 FC 1\nOttawa, Ontario, January 5, 2022\nPRESENT: The Honourable Madam Justice Example\n"
    "BETWEEN:\nJOHN SMITH\nApplicant\nand\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\nRespondent\n"
    "JUDGMENT AND REASONS\n[1] The applicant seeks judicial review.\n[2] The decision was reasonable.\n"
    "[3] The application is dismissed.\nJUDGMENT in IMM-1-21\nTHIS COURT’S JUDGMENT is that the application is "
    "dismissed.\n“Jane Example”\nJudge\nFEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET:\nIMM-1-21\n"
    "STYLE OF CAUSE:\nJOHN SMITH v THE MINISTER OF CITIZENSHIP AND IMMIGRATION\n"
)


def _row(text: str = DECISION, court: str = "FC", date: str | None = "2022-01-05") -> dict:
    return ms.build_row(1, court, "2022 FC 1", text, date, "en").row


def test_the_three_fields_are_stored_as_the_reader_read_them():
    row = _row()
    assert row["docket_numbers"] == ["IMM-1-21"] and row["docket_number"] == "IMM-1-21"
    assert row["decision_date"] == dt.date(2022, 1, 5)
    assert row["reader_version"] == reader.METADATA_VERSION
    for name in ("docket", "decision_date"):
        assert name not in row["held_fields"]
        for source in row["sources"][name]:
            assert source["value"] and source["rule"]
    # nothing but the offered fields is carried: no party or counsel column, value or source
    assert set(row["sources"]) <= set(ms.FIELDS)
    assert not any("counsel" in key or "part" in key for key in row)


def test_a_field_in_doubt_is_left_empty_and_named(monkeypatch):
    real = reader.check_metadata

    def doubting(text, result, **kwargs):
        status, flags = real(text, result, **kwargs)
        return "flagged", [*flags, "docket:test-doubt", "counsel:test-doubt"]

    monkeypatch.setattr(reader, "check_metadata", doubting)
    row = _row()
    assert row["status"] == "flagged"
    assert row["held_fields"] == ["docket"]
    assert row["docket_number"] is None and row["docket_numbers"] == [] and "docket" not in row["sources"]
    assert row["decision_date"] == dt.date(2022, 1, 5)  # a counsel flag holds nothing stored here
    assert "counsel:test-doubt" in row["flags"]


def test_two_different_dates_without_a_flag_are_held(monkeypatch):
    real = reader.read_metadata

    def two_dates(text, court, zones=None, parts=None):
        result = real(text, court, zones, parts)
        result.facts.append(reader.Fact("decision_date", "2022-01-06", None, None, "test"))
        return result

    monkeypatch.setattr(reader, "read_metadata", two_dates)
    monkeypatch.setattr(reader, "check_metadata", lambda text, result, **kwargs: ("passed", []))
    row = _row()
    assert row["decision_date"] is None and "decision_date" in row["held_fields"]
    assert row["status"] == "flagged" and ms.SEVERAL_DATES in row["flags"]


def test_scc_stores_the_date_only_and_other_courts_are_refused(monkeypatch):
    def facts(text, court, zones=None, parts=None):
        return reader.MetadataResult(
            reader.METADATA_VERSION,
            court,
            [
                reader.Fact("docket", "12345", None, None, "test"),
                reader.Fact("decision_date", "1999-03-04", None, None, "test"),
                reader.Fact("author", "Example", None, None, "test"),
            ],
        )

    monkeypatch.setattr(reader, "read_metadata", facts)
    monkeypatch.setattr(reader, "check_metadata", lambda text, result, **kwargs: ("passed", []))
    row = _row(court="SCC")
    assert row["decision_date"] == dt.date(1999, 3, 4)
    assert row["docket_numbers"] == [] and row["judges"] == [] and row["judge"] is None and row["held_fields"] == []
    fc = _row(court="FC")
    assert fc["docket_number"] == "12345" and fc["judge"] == "Example"
    for court in ("RPD", "RAD", "ONCA"):
        with pytest.raises(ValueError):
            ms.build_row(1, court, None, DECISION, None, "en")


def test_a_reader_error_is_stored_as_failed_and_empty(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("no")

    monkeypatch.setattr(reader, "read_metadata", boom)
    row = _row()
    assert row["status"] == "failed" and row["flags"] == ["exception:RuntimeError"]
    assert row["docket_number"] is None and row["decision_date"] is None and row["judge"] is None


def test_same_reading_is_not_written_again():
    a = ms.build_row(1, "FC", "2022 FC 1", DECISION, "2022-01-05", "en")
    b = ms.build_row(2, "FC", "2022 FC 2", DECISION + "\n", "2022-01-05", "en")
    write, same = ms.split_changed([a, b], {1: a.fingerprint, 2: a.fingerprint})
    assert [m.case_id for m in same] == [1] and [m.case_id for m in write] == [2]


def test_metadata_schema_file_only_creates_two_tables_in_ingest_v2():
    sql = METADATA_SQL.read_text(encoding="utf-8")
    code = "\n".join(line.split("--", 1)[0] for line in sql.splitlines())
    body = [s.strip() for s in code.split(";") if s.strip()]
    created = [s.split("(")[0].split()[-1] for s in body if s.upper().startswith("CREATE TABLE")]
    assert created == ["ingest_v2.metadata_runs", "ingest_v2.case_metadata"]
    for stmt in body:
        upper = stmt.upper()
        assert upper.startswith(("CREATE TABLE INGEST_V2.", "CREATE INDEX")), stmt[:80]
        if upper.startswith("CREATE INDEX"):
            assert " ON INGEST_V2.CASE_METADATA " in upper, stmt[:80]
        for word in ("DROP ", "ALTER ", "DELETE ", "UPDATE ", "INSERT ", "TRUNCATE ", "GRANT ", "PUBLIC.", "CREATE SCHEMA"):
            assert word not in upper, (word, stmt[:80])
    # the only foreign key is from case_metadata to metadata_runs
    assert code.upper().count("REFERENCES") == 1 and "REFERENCES ingest_v2.metadata_runs" in code
    # counsel and parties are not columns
    assert "counsel" not in code.lower() and "party" not in code.lower() and "parties" not in code.lower()


@pytest.fixture
def pg_conn():
    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.exec_driver_sql(SCHEMA_SQL.read_text(encoding="utf-8"))
        conn.exec_driver_sql(METADATA_SQL.read_text(encoding="utf-8"))
        conn.commit()
        yield conn
        conn.rollback()
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.commit()
    engine.dispose()


def _write(conn, decisions):
    run_id = ms.start_run(conn, code_commit="test", selection="test", decisions_planned=len(decisions))
    batch = [ms.build_row(i, "FC", f"case {i}", t, "2022-01-05", "en") for i, t in decisions]
    write, same = ms.split_changed(batch, ms.current_fingerprints(conn, [i for i, _ in decisions]))
    written = ms.write_batch(conn, run_id, write)
    ms.finish_run(conn, run_id, state="finished", rows_written=written, decisions_same=len(same))
    conn.commit()
    return run_id, written, len(same)


def test_round_trip_write_same_changed_and_undo(pg_conn):
    from sqlalchemy import text

    conn = pg_conn
    assert ms.tables_exist(conn) == ["case_metadata", "metadata_runs"]
    chunk_rows_before = conn.execute(text("SELECT count(*) FROM ingest_v2.case_versions")).scalar_one()
    run1, written, same = _write(conn, [(1, DECISION), (2, DECISION)])
    assert (written, same) == (2, 0) and ms.run_row_count(conn, run1) == 2
    stored = conn.execute(
        text("SELECT docket_number, decision_date, reader_version FROM ingest_v2.case_metadata WHERE case_id = 1")
    ).one()
    assert stored == ("IMM-1-21", dt.date(2022, 1, 5), reader.METADATA_VERSION)
    assert conn.execute(text("SELECT reader_sha256 FROM ingest_v2.metadata_runs")).scalar_one() == ms.reader_sha256()

    # Same text again: nothing written. One decision changed: one new row, the old row stays as it was.
    run2, written2, same2 = _write(conn, [(1, DECISION), (2, DECISION.replace("IMM-1-21", "IMM-2-21"))])
    assert (written2, same2) == (1, 1)
    assert ms.run_row_count(conn, run1) == 2
    assert ms.current_fingerprints(conn, [2])[2][0] != ms.current_fingerprints(conn, [1])[1][0]

    with pytest.raises(ValueError):
        ms.undo_plan(conn, run1)  # run 2 is newer
    conn.rollback()
    assert ms.undo_run(conn, run2)["case_metadata"] == 1
    conn.commit()
    assert ms.run_row_count(conn, run2) == 0 and ms.run_row_count(conn, run1) == 2
    # after the undo the row in use for decision 2 is the first run's again
    again = ms.build_row(2, "FC", "case 2", DECISION, "2022-01-05", "en")
    assert ms.current_fingerprints(conn, [2])[2] == again.fingerprint
    with pytest.raises(ValueError):
        ms.undo_plan(conn, run2)  # already undone
    conn.rollback()
    assert ms.undo_run(conn, run1)["case_metadata"] == 2
    conn.commit()
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_metadata")).scalar_one() == 0
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_versions")).scalar_one() == chunk_rows_before
