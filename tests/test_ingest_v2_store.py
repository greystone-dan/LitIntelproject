"""Tests for the ingest_v2 writer (backend/ingest_v2/store.py) and its schema.

The row-building tests need no database. The round trip (schema, write, compare, re-do, undo) needs a THROWAWAY
Postgres database named in INGEST_V2_TEST_DATABASE_URL; it creates and drops the ingest_v2 schema
there, so never point it at a real database. Without that variable it skips with a visible reason.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from backend.ingest_v2 import store

FC_HEADER = (
    "Smith v. Canada (Citizenship and Immigration)\nDecision Content\nDate: 20220101\nDocket: IMM-1-21\n"
    "Citation: 2022 FC 1\nBETWEEN:\nJOHN SMITH\nApplicant\nand\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\n"
    "Respondent\nJUDGMENT AND REASONS\n"
)
FC_FOOTER = (
    "JUDGMENT in IMM-1-21\nTHIS COURT’S JUDGMENT is that the application is dismissed.\n“A. Judge”\nJudge\n"
    "FEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET:\nIMM-1-21\nCounsel Name\nFOR THE APPLICANT\n"
)

SCHEMA_SQL = (
    Path(__file__).resolve().parents[1] / "backend" / "ingest_v2" / "schema.sql"
)


def _decision(extra: str = "") -> str:
    return (
        FC_HEADER
        + "I. Overview\n"
        + "[1] The applicant seeks judicial review.\n"
        + "II. Analysis\n"
        + "[2] The decision was reasonable.\n"
        + "[3] The application is dismissed."
        + extra
        + "\n"
        + FC_FOOTER
    )


def test_build_rows_are_word_for_word_and_headings_are_separate():
    text = _decision()
    rows = store.build_rows(7, "fc", "2022 FC 1", text)
    assert rows.court == "FC" and rows.status == "passed"
    assert [p["number"] for p in rows.paragraphs] == [1, 2, 3]
    for p in rows.paragraphs:
        assert text[p["start_offset"] : p["end_offset"]] == p["text"]
        assert p["text"].startswith(f"[{p['number']}]")
        assert "Analysis" not in p["text"]
        assert p["text_sha256"] == store.sha256(p["text"])
    assert [h["text"] for h in rows.headings] == ["I. Overview", "II. Analysis"]
    for h in rows.headings:
        assert text[h["start_offset"] : h["end_offset"]] == h["text"]
    assert rows.paragraphs[1]["heading_index"] == 1
    assert rows.counts() == {
        "case_versions": 1,
        "parts": len(rows.parts),
        "headings": 2,
        "paragraphs": 3,
    }
    assert rows.version["source_sha256"] == store.sha256(text)


def test_out_of_scope_court_is_refused():
    with pytest.raises(ValueError):
        store.build_rows(1, "TCC", None, _decision())
    # RPD and RAD are in scope since 2026-11-21 (Daniel: add them to the chunking work).
    assert store.build_rows(1, "RAD", None, _decision()).version["court"] == "RAD"


def test_unchanged_decisions_are_not_written_again():
    a = store.build_rows(1, "FC", "a", _decision())
    b = store.build_rows(2, "FC", "b", _decision(" Costs to the respondent."))
    assert store.build_rows(1, "FC", "a", _decision()).output_sha256 == a.output_sha256
    current = {
        1: (a.source_sha256, a.output_sha256),
        2: (a.source_sha256, a.output_sha256),
    }
    write, same = store.split_changed([a, b], current)
    assert [r.case_id for r in write] == [2] and [r.case_id for r in same] == [1]
    write, same = store.split_changed([a, b], {})
    assert len(write) == 2 and not same


def test_schema_file_only_creates_objects_in_ingest_v2():
    sql = SCHEMA_SQL.read_text(encoding="utf-8")
    code = "\n".join(line.split("--", 1)[0] for line in sql.splitlines())
    body = [s.strip() for s in code.split(";") if s.strip()]
    for stmt in body:
        upper = stmt.upper()
        assert upper.startswith(
            ("CREATE SCHEMA INGEST_V2", "CREATE TABLE INGEST_V2.", "CREATE INDEX")
        ), stmt[:80]
        if upper.startswith("CREATE INDEX"):
            assert " ON INGEST_V2." in upper, stmt[:80]
        for word in (
            "DROP ",
            "ALTER ",
            "DELETE FROM",
            "UPDATE ",
            "INSERT ",
            "TRUNCATE ",
            "GRANT ",
            "PUBLIC.",
        ):
            assert word not in upper, (word, stmt[:80])


@pytest.fixture
def pg_conn():
    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip(
            "INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)"
        )
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.execute(text(SCHEMA_SQL.read_text(encoding="utf-8")))
        conn.commit()
        yield conn
        conn.rollback()
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.commit()
    engine.dispose()


def _write(conn, decisions, mode="pilot"):
    run_id = store.start_run(
        conn,
        mode=mode,
        code_commit="test",
        selection="test",
        decisions_planned=len(decisions),
    )
    batch = [store.build_rows(i, "FC", f"case {i}", t) for i, t in decisions]
    write, same = store.split_changed(
        batch, store.current_fingerprints(conn, [i for i, _ in decisions])
    )
    written = store.write_batch(conn, run_id, write)
    store.finish_run(
        conn,
        run_id,
        state="finished",
        decisions_written=len(write),
        decisions_same=len(same),
        rows_written=dict(written),
    )
    conn.commit()
    return run_id, written, len(same)


def test_round_trip_write_redo_and_undo(pg_conn):
    conn = pg_conn
    run1, written, same = _write(conn, [(1, _decision()), (2, _decision())])
    assert same == 0
    assert store.run_row_counts(conn, run1) == {**dict(written), "case_current": 2}
    assert written["paragraphs"] == 6 and written["headings"] == 4

    # Same text again: nothing written. One decision changed: one new version, its pointer moves.
    run2, written2, same2 = _write(
        conn, [(1, _decision()), (2, _decision(" Costs."))], mode="redo"
    )
    assert same2 == 1 and written2["case_versions"] == 1
    assert store.run_row_counts(conn, run2)["case_current"] == 1

    with pytest.raises(ValueError):
        store.undo_plan(conn, run1)  # run 2 is newer
    conn.rollback()
    plan = store.undo_plan(conn, run2)
    assert plan["pointers_moved_back"] == 1 and plan["pointers_removed"] == 0
    store.undo_run(conn, run2)
    conn.commit()
    assert all(v == 0 for v in store.run_row_counts(conn, run2).values())
    assert store.run_row_counts(conn, run1)["case_current"] == 2

    plan = store.undo_plan(conn, run1)
    assert plan["pointers_removed"] == 2 and plan["paragraphs"] == 6
    store.undo_run(conn, run1)
    conn.commit()
    assert all(v == 0 for v in store.run_row_counts(conn, run1).values())


def test_site_login_is_read_from_the_site_folder_and_never_described_with_its_password(
    tmp_path,
):
    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / "__init__.py").write_text("")
    (backend / "database.py").write_text(
        'DATABASE_URL = "postgresql://site_user:s3cret@localhost:5432/caselibrary"\n'
    )
    url = store.resolve_url(None, str(tmp_path))
    assert url.endswith("@localhost:5432/caselibrary") and "s3cret" in url
    assert store.describe_url(url) == "site_user@localhost:5432/caselibrary"
    assert (
        store.resolve_url("postgresql://a@b/c", str(tmp_path)) == "postgresql://a@b/c"
    )


def test_offline_fingerprints_match_the_writer(tmp_path):
    import csv
    import subprocess
    import sys

    cases = tmp_path / "cases.csv"
    with open(cases, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "court", "citation", "full_text"])
        w.writerow([1, "FC", "2022 FC 1", _decision()])
        w.writerow([2, "FC", "2022 FC 2", _decision(" Costs.")])
        w.writerow([3, "FC", "2022 FC 3", _decision()])
    ids = tmp_path / "ids.csv"
    ids.write_text("id\n1\n2\n")
    out = tmp_path / "fp.csv"
    script = (
        Path(__file__).resolve().parents[1] / "scripts" / "ingest_v2_fingerprints.py"
    )
    done = subprocess.run(
        [sys.executable, str(script), str(cases), "--ids", str(ids), "--out", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    assert [r["id"] for r in rows] == ["1", "2"]
    expect = store.build_rows(1, "FC", "2022 FC 1", _decision())
    assert rows[0]["output_sha256"] == expect.output_sha256
    assert rows[0]["source_sha256"] == expect.source_sha256
    assert rows[0]["paragraphs"] == "3"


def test_widen_courts_script_dry_run_apply_and_undo(pg_conn):
    # Recreate the section as it was first created (court check FC, FCA, SCC), then widen and undo it.
    import subprocess
    import sys

    from sqlalchemy import text

    conn = pg_conn
    narrow = SCHEMA_SQL.read_text(encoding="utf-8").replace(
        "CHECK (court IN ('FC', 'FCA', 'SCC', 'RPD', 'RAD'))",
        "CHECK (court IN ('FC', 'FCA', 'SCC'))",
    )
    assert narrow != SCHEMA_SQL.read_text(encoding="utf-8")
    conn.execute(text("DROP SCHEMA ingest_v2 CASCADE"))
    conn.execute(text(narrow))
    conn.commit()
    script = (
        Path(__file__).resolve().parents[1] / "scripts" / "ingest_v2_widen_courts.py"
    )
    url = os.environ["INGEST_V2_TEST_DATABASE_URL"]

    def run(*extra):
        out = subprocess.run(
            [sys.executable, str(script), "--database-url", url, *extra],
            capture_output=True,
            text=True,
            check=False,
        )
        return out.returncode, out.stdout

    code, out = run()
    assert code == 0 and "dry run: nothing changed" in out

    # While the check is narrow, the writer's guard refuses RPD and RAD before any run is created.
    assert sorted(set(["FC", "RPD", "RAD"]) - store.allowed_courts(conn)) == [
        "RAD",
        "RPD",
    ]
    conn.rollback()

    code, out = run("--apply")
    assert code == 0 and "'RPD'" in out.splitlines()[-1]
    code, out = run("--apply")
    assert code == 2 and "STOP" in out  # already widened
    assert store.allowed_courts(conn) >= {"RPD", "RAD"}
    conn.rollback()
    code, out = run("--undo")
    assert code == 0 and "'RPD'" not in out.splitlines()[-1]
