"""The outcome readings job on a throwaway Postgres: tables, dry run, write, a second run that changes nothing, undo.
Set INGEST_V2_TEST_DATABASE_URL to run it; without it the tests are skipped."""

import csv
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "backend" / "ingest_v2"
SCRIPT = ROOT / "scripts" / "ingest_v2_outcome_readings.py"
DISMISSED = (
    "Date: 20240105\nDocket: IMM-11-23\nJUDGMENT AND REASONS\n[1] The applicant seeks judicial review of a decision of an officer.\n"
    + "".join(f"[{n}] The officer looked at the evidence and wrote about it at length.\n" for n in range(2, 14))
    + "JUDGMENT\nTHIS COURT’S JUDGMENT is that the application for judicial review is dismissed.\n“Mary Jones”\nJudge\n"
)
GRANTED = DISMISSED.replace("dismissed", "allowed")


def test_the_schema_only_adds_new_tables():
    code = re.sub(r"--[^\n]*", "", (SQL / "outcome_reading_schema.sql").read_text(encoding="utf-8"))
    statements = [" ".join(s.split()) for s in code.split(";") if s.strip()]
    assert [s.split("(")[0].split()[-1] for s in statements if s.startswith("CREATE TABLE")] == ["ingest_v2.outcome_reading_runs", "ingest_v2.outcome_readings"]
    assert all(s.startswith(("CREATE TABLE ingest_v2.", "CREATE INDEX")) for s in statements)
    assert not re.search(r"(?i)\b(?:drop|alter|delete|update|insert|truncate|grant)\b|\bpublic\.", code)


def run(url, *args):
    return subprocess.run([sys.executable, str(SCRIPT), *args, "--database-url", url], capture_output=True, text=True, cwd=ROOT, timeout=300)


@pytest.fixture
def database():
    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    with engine.connect() as conn:
        if conn.execute(text("SELECT to_regclass('public.cases')")).scalar() is not None:
            pytest.skip("this database already has a cases table: not a throwaway database")
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.exec_driver_sql((SQL / "schema.sql").read_text(encoding="utf-8"))
        conn.execute(text("CREATE TABLE cases (id bigint PRIMARY KEY, court text, citation text, full_text text)"))
        conn.execute(
            text("INSERT INTO cases VALUES (1,'FC','9022 FC 1',:d), (2,'FC','9022 FC 2',:g), (3,'FCA','9022 FCA 3',:d), (4,'RAD','x',:d), (5,'FC','empty','')"),
            {"d": DISMISSED, "g": GRANTED},
        )
        conn.commit()
    yield url, engine
    with engine.connect() as conn:
        conn.execute(text("DROP TABLE IF EXISTS cases"))
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.commit()
    engine.dispose()


def test_tables_dry_run_write_rerun_and_undo(database, tmp_path):
    from sqlalchemy import text

    url, engine = database

    def ask(sql):
        with engine.connect() as conn:
            return conn.execute(text(sql)).all()

    digest = hashlib.sha256((SQL / "outcome_reading_schema.sql").read_bytes()).hexdigest()
    assert "nothing created" in run(url, "create-tables").stdout
    assert run(url, "create-tables", "--apply", "--expect-sha256", "0" * 64).returncode == 2
    made = run(url, "create-tables", "--apply", "--expect-sha256", digest)
    assert made.returncode == 0 and "created 2 empty tables" in made.stdout, made.stdout + made.stderr

    store = ("store", "--code-commit", "test", "--max-duty", "0.99", "--processes", "2")
    report = tmp_path / "report.csv"
    dry = run(url, *store, "--report", str(report))
    assert dry.returncode == 0 and ask("SELECT count(*) FROM ingest_v2.outcome_readings") == [(0,)], dry.stdout + dry.stderr
    with report.open(encoding="utf-8-sig", newline="") as lines:
        assert [(r["citation"], r["kind"], r["result"]) for r in csv.DictReader(lines)] == [
            ("9022 FC 1", "case", "dismissed"), ("9022 FC 2", "case", "granted"), ("9022 FCA 3", "case", "dismissed"),
        ]
    fingerprint = re.search(r"\b(\w{64})\b(?!.*\b\w{64}\b)", dry.stdout, re.S).group(1)

    for wrong in (("--expect-rows", "4", "--expect-results-sha256", fingerprint), ("--expect-rows", "3", "--expect-results-sha256", "0" * 64), ("--expect-rows", "3")):
        assert run(url, *store, "--apply", *wrong).returncode != 0, wrong
    assert ask("SELECT count(*) FROM ingest_v2.outcome_reading_runs") == [(0,)]

    undo_file = tmp_path / "undo.txt"
    done = run(url, *store, "--apply", "--expect-rows", "3", "--expect-results-sha256", fingerprint, "--undo-file", str(undo_file), "--compare", str(report))
    assert done.returncode == 0 and "undo" in undo_file.read_text(encoding="utf-8"), done.stdout + done.stderr
    assert ask("SELECT case_id, court, kind, result FROM ingest_v2.outcome_readings ORDER BY 1") == [
        (1, "FC", "case", "dismissed"), (2, "FC", "case", "granted"), (3, "FCA", "case", "dismissed"),
    ]
    assert ask("SELECT results_sha256, rows_written FROM ingest_v2.outcome_reading_runs") == [(fingerprint, 3)]

    again = run(url, *store)
    assert again.returncode == 0 and re.search(r"\b0\b", again.stdout), again.stdout + again.stderr

    assert run(url, "undo", "--run-id", "1", "--apply", "--expect-rows", "2").returncode == 2
    assert ask("SELECT count(*) FROM ingest_v2.outcome_readings") == [(3,)]
    undone = run(url, "undo", "--run-id", "1", "--apply", "--expect-rows", "3")
    assert undone.returncode == 0 and ask("SELECT count(*) FROM ingest_v2.outcome_readings") == [(0,)], undone.stdout + undone.stderr
    assert ask("SELECT count(*) FROM cases") == [(5,)]
