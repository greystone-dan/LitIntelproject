"""Tests for the outcome writer (backend/ingest_v2/outcome_store.py), its two tables and its three scripts.

Row-building tests need no database. The round trips need a THROWAWAY Postgres database named in
INGEST_V2_TEST_DATABASE_URL (they create and drop the ingest_v2 schema there); without it, they skip visibly.
"""

from __future__ import annotations

import csv
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from backend.ingest_v2 import outcome_ending as reader
from backend.ingest_v2 import outcome_store as ost

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = ROOT / "backend" / "ingest_v2" / "schema.sql"
OUTCOME_SQL = ROOT / "backend" / "ingest_v2" / "outcome_schema.sql"
WRITE = ROOT / "scripts" / "ingest_v2_outcome_write.py"
UNDO = ROOT / "scripts" / "ingest_v2_outcome_undo.py"
CREATE = ROOT / "scripts" / "ingest_v2_outcome_create_tables.py"

PAD = "The applicant seeks judicial review of a decision of an officer. " * 40
SIGN = '\n"John Smith"\nJudge\n'
DISMISSED = PAD + "\nJUDGMENT\nTHIS COURT'S JUDGMENT is that:\n1. The application for judicial review is dismissed.\n2. No question is certified." + SIGN
GRANTED = PAD + ("\nJUDGMENT\nTHIS COURT'S JUDGMENT is that:\n1. The application for judicial review is allowed and the matter "
                 "is remitted to a different officer for redetermination.\n2. No question is certified." + SIGN)
COSTS = PAD + ('\nASSESSMENT OF COSTS - REASONS\nThe bill of costs is assessed and allowed in the amount of $2,000.\n'
               'CERTIFICATE OF ASSESSMENT\n"A"\nAssessment Officer\n')


def test_row_holds_the_answer_the_flag_and_the_reason():
    row = ost.build_row(7, "fc", "2022 FC 7", DISMISSED).row
    assert (row["outcome"], row["flagged"], row["reason"]) == ("dismissed", False, "agree-sure")
    assert row["court"] == "FC" and row["source_length"] == len(DISMISSED) and row["reader_version"] == reader.OUTCOME_VERSION
    assert (row["outcome"], row["flagged"], row["reason"]) == reader.final_answer(DISMISSED, "FC")


def test_a_doubtful_answer_is_still_stored_with_its_flag():
    row = ost.build_row(8, "FC", None, COSTS).row
    assert row["outcome"] in ost.ANSWERS and row["flagged"] is True and row["reason"] == "costs-assessment"
    empty = ost.build_row(9, "RAD", None, None).row
    assert empty["outcome"] in ost.ANSWERS and isinstance(empty["flagged"], bool)


def test_other_courts_are_refused():
    with pytest.raises(ValueError):
        ost.build_row(1, "ONCA", None, DISMISSED)


def test_same_reading_is_not_written_again():
    a = ost.build_row(1, "FC", "x", DISMISSED)
    write, same = ost.split_changed([a], {1: a.fingerprint})
    assert (write, same) == ([], [a])
    write, same = ost.split_changed([ost.build_row(1, "FC", "x", GRANTED)], {1: a.fingerprint})
    assert len(write) == 1 and same == []


def test_results_fingerprint_matches_the_dry_run_csv(tmp_path):
    rows = [ost.build_row(2, "FC", "b", GRANTED), ost.build_row(1, "FC", "a", DISMISSED), ost.build_row(3, "FC", "c", COSTS)]
    report = tmp_path / "rows.csv"
    with report.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "court", "citation", "chars", "answer", "flag", "why"])
        for m in rows:
            w.writerow([m.case_id, m.court, "", 1, m.row["outcome"], m.row["flagged"], m.row["reason"]])
    done = subprocess.run([sys.executable, str(WRITE), "--results-csv", str(report)], capture_output=True, text=True, cwd=ROOT)
    assert done.returncode == 0, done.stderr
    assert f"3 rows, results sha256 {ost.results_sha256(rows)}" in done.stdout


def _code(path: Path) -> str:
    """The script without its opening description."""
    return path.read_text(encoding="utf-8").split('"""', 2)[2]


def test_write_script_and_store_writer_only_insert():
    code = _code(WRITE).upper()
    for word in ("UPDATE", "DELETE", "ON CONFLICT", "TRUNCATE", "DROP ", "ALTER ", "CREATE TABLE", "UNDO_RUN", ".COMMIT("):
        assert word not in code, word
    store_code = _code(ROOT / "backend" / "ingest_v2" / "outcome_store.py")
    assert "PUBLIC." not in store_code.upper() and "ON CONFLICT" not in store_code.upper()
    assert "import update" not in store_code and ", update" not in store_code and ".update(" not in store_code
    before_undo, undo = store_code.split("def undo_plan(")
    for word in ("UPDATE ", "DELETE ", "TRUNCATE", "DROP ", "ALTER "):
        assert word not in before_undo, word
    # the undo deletes from the two outcome tables only
    assert re.findall(r"(DELETE FROM \S+|UPDATE \S+)", undo) == ["DELETE FROM {SCHEMA}.case_outcomes", "DELETE FROM {SCHEMA}.outcome_runs"]


def test_outcome_schema_file_only_creates_two_new_tables_in_ingest_v2():
    sql = OUTCOME_SQL.read_text(encoding="utf-8")
    code = "\n".join(line.split("--", 1)[0] for line in sql.splitlines())
    body = [s.strip() for s in code.split(";") if s.strip()]
    created = [s.split("(")[0].split()[-1] for s in body if s.upper().startswith("CREATE TABLE")]
    assert created == ["ingest_v2.outcome_runs", "ingest_v2.case_outcomes"]
    for stmt in body:
        upper = stmt.upper()
        assert upper.startswith(("CREATE TABLE INGEST_V2.", "CREATE INDEX")), stmt[:80]
        if upper.startswith("CREATE INDEX"):
            assert " ON INGEST_V2.CASE_OUTCOMES " in upper, stmt[:80]
        for word in ("DROP ", "ALTER ", "DELETE ", "UPDATE ", "INSERT ", "TRUNCATE ", "GRANT ", "PUBLIC.", "CREATE SCHEMA"):
            assert word not in upper, (word, stmt[:80])
    assert code.upper().count("REFERENCES") == 1 and "REFERENCES ingest_v2.outcome_runs" in code


@pytest.fixture
def pg_url():
    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    return url


@pytest.fixture
def pg_conn(pg_url):
    from sqlalchemy import create_engine, text

    engine = create_engine(pg_url)
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.exec_driver_sql(SCHEMA_SQL.read_text(encoding="utf-8"))
        conn.exec_driver_sql(OUTCOME_SQL.read_text(encoding="utf-8"))
        conn.commit()
        yield conn
        conn.rollback()
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.commit()
    engine.dispose()


def _write(conn, decisions):
    batch = [ost.build_row(i, "FC", f"case {i}", t) for i, t in decisions]
    write, same = ost.split_changed(batch, ost.current_fingerprints(conn, [i for i, _ in decisions]))
    run_id = ost.write_run(
        conn, write, code_commit="test", selection="test", decisions_planned=len(batch), decisions_same=len(same),
        seen_latest_run=ost.latest_run_id(conn),
    )
    conn.commit()
    return run_id, len(write), len(same)


def test_round_trip_write_same_changed_and_undo(pg_conn):
    from sqlalchemy import text

    conn = pg_conn
    assert ost.tables_exist(conn) == ["case_outcomes", "outcome_runs"]
    run1, written, same = _write(conn, [(1, DISMISSED), (2, GRANTED), (3, COSTS)])
    assert (written, same) == (3, 0) and ost.run_row_count(conn, run1) == 3
    stored = conn.execute(text("SELECT case_id, outcome, flagged, reason FROM ingest_v2.case_outcomes ORDER BY case_id")).all()
    assert stored[0] == (1, "dismissed", False, "agree-sure") and stored[1][:3] == (2, "granted", False)
    assert stored[2][2] is True and stored[2][3] == "costs-assessment"
    recorded = conn.execute(text("SELECT rows_written, decisions_same, results_sha256 FROM ingest_v2.outcome_runs")).one()
    assert recorded[:2] == (3, 0) and len(recorded[2]) == 64

    # same again: one changed decision only; the first run's rows are untouched
    before = conn.execute(text("SELECT outcome_id, outcome, created_at FROM ingest_v2.case_outcomes WHERE run_id = :r ORDER BY 1"), {"r": run1}).all()
    run2, written, same = _write(conn, [(1, GRANTED), (2, GRANTED), (3, COSTS)])
    assert (written, same) == (1, 2)
    assert conn.execute(text("SELECT outcome_id, outcome, created_at FROM ingest_v2.case_outcomes WHERE run_id = :r ORDER BY 1"), {"r": run1}).all() == before
    assert ost.current_fingerprints(conn, [1])[1][2] == "granted"

    # a stale comparison writes nothing
    with pytest.raises(RuntimeError):
        ost.write_run(conn, [ost.build_row(9, "FC", None, GRANTED)], code_commit="t", selection="t", decisions_planned=1, decisions_same=0, seen_latest_run=run1)
    conn.rollback()
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_outcomes")).scalar_one() == 4

    # only the latest run can be undone; undo removes that run and nothing else
    with pytest.raises(ValueError):
        ost.undo_plan(conn, run1)
    assert ost.undo_run(conn, run2)["case_outcomes"] == 1
    conn.commit()
    assert ost.current_fingerprints(conn, [1])[1][2] == "dismissed"
    assert ost.undo_run(conn, run1)["case_outcomes"] == 3
    conn.commit()
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_outcomes")).scalar_one() == 0
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.outcome_runs")).scalar_one() == 0


def test_a_failed_run_leaves_nothing_behind(pg_conn):
    from sqlalchemy import text

    conn = pg_conn
    rows = [ost.build_row(1, "FC", None, DISMISSED), ost.build_row(2, "FC", None, GRANTED)]
    rows[1].row["outcome"] = "not an answer"  # refused by the table's own check
    with pytest.raises(Exception):
        with conn.begin_nested():
            ost.write_run(conn, rows, code_commit="t", selection="t", decisions_planned=2, decisions_same=0, seen_latest_run=None)
    conn.rollback()
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_outcomes")).scalar_one() == 0
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.outcome_runs")).scalar_one() == 0


def _run(script: Path, url: str, *args: str):
    return subprocess.run([sys.executable, str(script), "--database-url", url, *args], capture_output=True, text=True, cwd=ROOT, timeout=300)


def test_scripts_end_to_end_on_a_throwaway_database(pg_url, tmp_path):
    """create tables -> dry run -> apply -> second apply writes nothing -> undo, with a small stand-in cases table."""
    from sqlalchemy import create_engine, text

    engine = create_engine(pg_url)
    with engine.connect() as conn:
        if conn.execute(text("SELECT to_regclass('public.cases')")).scalar() is not None:
            pytest.skip("this database already has a cases table: not a throwaway database")
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.exec_driver_sql(SCHEMA_SQL.read_text(encoding="utf-8"))
        conn.execute(text("CREATE TABLE cases (id bigint PRIMARY KEY, court text, citation text, full_text text)"))
        conn.execute(
            text("INSERT INTO cases VALUES (1,'FC','2022 FC 1',:d), (2,'FC','2022 FC 2',:g), (3,'FCA','2022 FCA 3',:c), (4,'ONCA','x',:d), (5,'FC','empty','')"),
            {"d": DISMISSED, "g": GRANTED, "c": COSTS},
        )
        conn.commit()
    try:
        import hashlib

        digest = hashlib.sha256(OUTCOME_SQL.read_bytes()).hexdigest()
        assert "nothing created" in _run(CREATE, pg_url).stdout
        assert _run(CREATE, pg_url, "--apply", "--expect-sha256", "0" * 64).returncode == 2
        made = _run(CREATE, pg_url, "--apply", "--expect-sha256", digest)
        assert made.returncode == 0 and "created 2 tables" in made.stdout, made.stdout + made.stderr

        dry = _run(WRITE, pg_url, "--code-commit", "test", "--max-duty", "0.99")
        assert dry.returncode == 0 and "rows to insert: 3;" in dry.stdout and "nothing written" in dry.stdout, dry.stdout + dry.stderr
        fingerprint = re.search(r"results sha256 of the rows to insert: (\w{64})", dry.stdout).group(1)
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_outcomes")).scalar_one() == 0

        wrong = _run(WRITE, pg_url, "--code-commit", "test", "--max-duty", "0.99", "--apply", "--expect-rows", "4")
        assert wrong.returncode == 2 and "Nothing written" in wrong.stdout
        wrong = _run(WRITE, pg_url, "--code-commit", "test", "--max-duty", "0.99", "--apply", "--expect-rows", "3", "--expect-results-sha256", "0" * 64)
        assert wrong.returncode == 2 and "Nothing written" in wrong.stdout
        undo_file = tmp_path / "undo.txt"
        done = _run(WRITE, pg_url, "--code-commit", "test", "--max-duty", "0.99", "--apply", "--expect-rows", "3",
                    "--expect-results-sha256", fingerprint, "--undo-file", str(undo_file))
        assert done.returncode == 0 and "predicted rows 3, actual rows in the database 3" in done.stdout, done.stdout + done.stderr
        assert "--run-id 1 --apply --expect-rows 3" in undo_file.read_text(encoding="utf-8")
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT case_id, court, outcome, flagged FROM ingest_v2.case_outcomes ORDER BY 1")).all()
            assert rows[:2] == [(1, "FC", "dismissed", False), (2, "FC", "granted", False)] and rows[2][:2] == (3, "FCA") and rows[2][3] is True
            assert conn.execute(text("SELECT results_sha256 FROM ingest_v2.outcome_runs")).scalar_one() == fingerprint

        again = _run(WRITE, pg_url, "--code-commit", "test", "--max-duty", "0.99", "--apply", "--expect-rows", "0")
        assert again.returncode == 0 and "No run created" in again.stdout, again.stdout + again.stderr

        assert "3 rows" in _run(UNDO, pg_url, "--run-id", "1").stdout
        assert _run(UNDO, pg_url, "--run-id", "1", "--apply", "--expect-rows", "2").returncode == 2
        undone = _run(UNDO, pg_url, "--run-id", "1", "--apply", "--expect-rows", "3")
        assert undone.returncode == 0 and "rows left for the run: 0" in undone.stdout, undone.stdout + undone.stderr
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_outcomes")).scalar_one() == 0
            assert conn.execute(text("SELECT count(*) FROM cases")).scalar_one() == 5
    finally:
        with engine.connect() as conn:
            conn.execute(text("DROP TABLE IF EXISTS cases"))
            conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
            conn.commit()
        engine.dispose()
