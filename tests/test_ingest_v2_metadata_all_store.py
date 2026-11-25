"""Tests for the all-fields metadata writer (backend/ingest_v2/metadata_all_store.py) and its two tables.

Row-building tests need no database. The round trip needs a THROWAWAY Postgres database named in
INGEST_V2_TEST_DATABASE_URL (it creates and drops the ingest_v2 schema there); without it, it skips visibly.
"""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import pytest

from backend.ingest_v2 import metadata as reader
from backend.ingest_v2 import metadata_all_store as mas

def _sibling(name: str):
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DECISION = _sibling("test_ingest_v2_metadata_store").DECISION

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = ROOT / "backend" / "ingest_v2" / "schema.sql"
ALL_SQL = ROOT / "backend" / "ingest_v2" / "metadata_all_schema.sql"


def _row(text: str = DECISION, court: str = "FC", date: str | None = "2022-01-05") -> dict:
    return mas.build_row(1, court, "2022 FC 1", text, date, "en").row


def test_every_field_is_kept_with_its_source_words():
    row = _row()
    assert row["status"] == "passed" and row["held_fields"] == []
    assert row["docket_number"] == "IMM-1-21" and row["decision_date"] == dt.date(2022, 1, 5)
    assert row["judge"] == "Jane Example"
    parties = row["fields"]["party"]
    assert [p["value"] for p in parties] == ["JOHN SMITH", "THE MINISTER OF CITIZENSHIP AND IMMIGRATION"]
    assert [p["attrs"]["role"] for p in parties] == ["applicant", "respondent"]
    for items in row["fields"].values():
        for item in items:
            assert item["rule"]
            if item["start"] is not None:
                assert DECISION[item["start"] : item["end"]].strip()


def test_a_doubted_field_and_its_repeats_are_left_out_and_named(monkeypatch):
    real = reader.check_metadata

    def doubting(text, result, **kwargs):
        status, flags = real(text, result, **kwargs)
        return "flagged", [*flags, "docket:test-doubt", "party:test-doubt"]

    monkeypatch.setattr(reader, "check_metadata", doubting)
    row = _row()
    assert row["status"] == "flagged"
    assert row["held_fields"] == ["docket", "party"]
    assert row["docket_number"] is None
    for name in ("docket", "back_docket", "party", "style_of_cause"):
        assert name not in row["fields"], name
    assert row["decision_date"] == dt.date(2022, 1, 5) and "author" in row["fields"]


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
    assert "decision_date" not in row["fields"] and "date_line" not in row["fields"]
    assert row["status"] == "flagged" and mas.SEVERAL_DATES in row["flags"]


def test_tribunals_are_accepted_and_other_courts_refused():
    for court in ("RPD", "RAD"):
        assert mas.build_row(1, court, None, "x", None, "en").row["court"] == court
    with pytest.raises(ValueError):
        mas.build_row(1, "ONCA", None, DECISION, None, "en")


def test_a_reader_error_is_stored_as_failed_and_empty(monkeypatch):
    monkeypatch.setattr(reader, "read_metadata", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no")))
    row = _row()
    assert row["status"] == "failed" and row["flags"] == ["exception:RuntimeError"] and row["fields"] == {}


def test_same_reading_is_not_written_again():
    a = mas.build_row(1, "FC", "2022 FC 1", DECISION, "2022-01-05", "en")
    b = mas.build_row(2, "FC", "2022 FC 2", DECISION + "\n", "2022-01-05", "en")
    write, same = mas.split_changed([a, b], {1: a.fingerprint, 2: a.fingerprint})
    assert [m.case_id for m in same] == [1] and [m.case_id for m in write] == [2]


def test_all_fields_schema_file_only_creates_two_new_tables_in_ingest_v2():
    sql = ALL_SQL.read_text(encoding="utf-8")
    code = "\n".join(line.split("--", 1)[0] for line in sql.splitlines())
    body = [s.strip() for s in code.split(";") if s.strip()]
    created = [s.split("(")[0].split()[-1] for s in body if s.upper().startswith("CREATE TABLE")]
    assert created == ["ingest_v2.metadata_all_runs", "ingest_v2.case_metadata_all"]
    for stmt in body:
        upper = stmt.upper()
        assert upper.startswith(("CREATE TABLE INGEST_V2.", "CREATE INDEX")), stmt[:80]
        if upper.startswith("CREATE INDEX"):
            assert " ON INGEST_V2.CASE_METADATA_ALL " in upper, stmt[:80]
        for word in ("DROP ", "ALTER ", "DELETE ", "UPDATE ", "INSERT ", "TRUNCATE ", "GRANT ", "PUBLIC.", "CREATE SCHEMA"):
            assert word not in upper, (word, stmt[:80])
    assert code.upper().count("REFERENCES") == 1 and "REFERENCES ingest_v2.metadata_all_runs" in code
    # the 11-25 tables are not touched
    assert "ingest_v2.metadata_runs " not in code and "ingest_v2.case_metadata " not in code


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
        conn.exec_driver_sql(ALL_SQL.read_text(encoding="utf-8"))
        conn.commit()
        yield conn
        conn.rollback()
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.commit()
    engine.dispose()


def _write(conn, decisions):
    run_id = mas.start_run(conn, code_commit="test", selection="test", decisions_planned=len(decisions))
    batch = [mas.build_row(i, "FC", f"case {i}", t, "2022-01-05", "en") for i, t in decisions]
    write, same = mas.split_changed(batch, mas.current_fingerprints(conn, [i for i, _ in decisions]))
    written = mas.write_batch(conn, run_id, write)
    mas.finish_run(conn, run_id, state="finished", rows_written=written, decisions_same=len(same))
    conn.commit()
    return run_id, written, len(same)


def test_round_trip_write_same_changed_and_undo(pg_conn):
    from sqlalchemy import text

    conn = pg_conn
    assert mas.tables_exist(conn) == ["case_metadata_all", "metadata_all_runs"]
    run1, written, same = _write(conn, [(1, DECISION), (2, DECISION)])
    assert (written, same) == (2, 0) and mas.run_row_count(conn, run1) == 2
    stored = conn.execute(
        text("SELECT docket_number, fields->'party'->0->>'value' FROM ingest_v2.case_metadata_all WHERE case_id = 1")
    ).one()
    assert stored == ("IMM-1-21", "JOHN SMITH")
    run2, written2, same2 = _write(conn, [(1, DECISION), (2, DECISION.replace("IMM-1-21", "IMM-2-21"))])
    assert (written2, same2) == (1, 1)
    with pytest.raises(ValueError):
        mas.undo_plan(conn, run1)
    conn.rollback()
    assert mas.undo_run(conn, run2)["case_metadata_all"] == 1
    assert mas.undo_run(conn, run1)["case_metadata_all"] == 2
    conn.commit()
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_metadata_all")).scalar_one() == 0


def test_a_field_not_cleared_for_writing_is_held_for_that_court_only():
    fc = mas.build_row(1, "FC", "2022 FC 1", DECISION, "2022-01-05", "en", (("FC", "party"),)).row
    assert "party" not in fc["fields"] and "party" in fc["held_fields"]
    assert "write:not-cleared:party" in fc["flags"]
    fca = mas.build_row(1, "FCA", "2022 FCA 1", DECISION, "2022-01-05", "en", (("FC", "party"),)).row
    assert "party" not in fca["held_fields"]
    assert mas.WITHHELD_DEFAULT == (("FC", "solicitor"),)


def test_write_script_compares_with_run_one_and_parses_withhold():
    import importlib.util

    spec = importlib.util.spec_from_file_location("w", ROOT / "scripts" / "ingest_v2_metadata_all_write.py")
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
    assert w.parse_withhold("FC:solicitor, fca:counsel") == (("FC", "solicitor"), ("FCA", "counsel"))
    assert w.parse_withhold("") == ()
    with pytest.raises(SystemExit):
        w.parse_withhold("ONCA:judge")
    assert w.compare_kind("IMM-1-21", "IMM-1-21", False) == "same"
    assert w.compare_kind(dt.date(2022, 1, 5), "2022-01-05", False) == "same"
    assert w.compare_kind(None, "X", False) == "newly filled"
    assert w.compare_kind("X", None, True) == "now held"
    assert w.compare_kind("X", None, False) == "now empty"
    assert w.compare_kind("X", "Y", False) == "different value"
