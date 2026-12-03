"""Statute reference tables (offline): the schema file creates two new empty tables and nothing else."""

import re
from pathlib import Path

from backend.ingest_v2 import statute_store

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "backend" / "ingest_v2" / "statute_schema.sql").read_text(encoding="utf-8")


def statements() -> list[str]:
    code = "\n".join(line.split("--")[0] for line in SQL.splitlines())  # no string in the file holds "--"
    return [s.strip() for s in code.split(";") if s.strip()]


def test_schema_file_is_create_table_and_create_index_only():
    kinds = Counter_kinds()
    assert kinds == {"CREATE TABLE": 2, "CREATE UNIQUE INDEX": 1, "CREATE INDEX": 4}, kinds
    for s in statements():
        assert not re.search(r"\b(ALTER|DROP|INSERT|UPDATE|DELETE|TRUNCATE|GRANT|CREATE (OR REPLACE )?(VIEW|FUNCTION|TRIGGER|EXTENSION))\b", s, re.I)


def Counter_kinds() -> dict[str, int]:
    out: dict[str, int] = {}
    for s in statements():
        k = re.match(r"CREATE (?:UNIQUE )?(?:TABLE|INDEX)", s).group(0)  # anything else fails here
        out[k] = out.get(k, 0) + 1
    return out


def test_new_objects_are_in_ingest_v2_and_nothing_points_into_public():
    assert not re.search(r"\bpublic\.", re.sub(r"--.*", "", SQL))
    for s in statements():
        assert re.search(r"ingest_v2\.(statute_runs|statute_refs)", s.split("(")[0] + " " + s), s[:60]
    assert set(statute_store.TABLES) == {"statute_runs", "statute_refs"}
    for t in statute_store.TABLES:
        assert f"CREATE TABLE ingest_v2.{t} " in SQL


def test_statuses_in_the_schema_match_the_code_and_every_unlinked_row_stays_writable():
    for status in statute_store.LINK_STATUSES:
        assert f"'{status}'" in SQL
    for level in statute_store.LINK_LEVELS:
        assert f"'{level}'" in SQL
    assert "link_status IN ('linked', 'source_not_available', 'could_not_determine')" in SQL
    # a row that is not linked needs no law and no address; a linked one needs both a law and a level
    assert "CHECK (link_status <> 'linked' OR (law_id IS NOT NULL AND link_level IS NOT NULL))" in SQL


def test_foreign_keys_only_point_at_ingest_v2_tables():
    refs = re.findall(r"REFERENCES ([a-z0-9_.]+) ", SQL)
    assert refs and all(r.startswith("ingest_v2.") for r in refs), refs
    assert sorted(set(refs)) == ["ingest_v2.case_versions", "ingest_v2.law_versions", "ingest_v2.runs", "ingest_v2.statute_runs"]


def test_no_overwrite_design_one_run_id_on_every_row_and_a_unique_reference_per_run():
    assert "run_id            bigint NOT NULL REFERENCES ingest_v2.statute_runs" in SQL
    assert re.search(r"CREATE UNIQUE INDEX statute_refs_ref_uniq ON ingest_v2\.statute_refs \(run_id, source_case_id, offset_start, offset_end", SQL)


def throwaway_database_ok(url: str) -> bool:
    """The throwaway tests drop the ingest_v2 schema, so only a database with 'test' in its name may be used."""
    from sqlalchemy.engine import make_url

    name = make_url(url).database or ""
    return "test" in name.lower()


def test_throwaway_guard_refuses_a_database_without_test_in_its_name():
    assert throwaway_database_ok("postgresql://u:p@localhost:5432/ilit_test")
    assert throwaway_database_ok("postgresql://u:p@localhost/TEST_ilit")
    assert not throwaway_database_ok("postgresql://u:p@localhost:5432/caselibrary")
    assert not throwaway_database_ok("postgresql://u:p@localhost:5432/")


def _throwaway_url():
    import os

    import pytest

    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    if not throwaway_database_ok(url):
        pytest.fail("INGEST_V2_TEST_DATABASE_URL must name a database with 'test' in its name: this test drops the ingest_v2 schema")
    return url


def test_create_script_apply_path_on_a_throwaway_database():
    import subprocess
    import sys

    from sqlalchemy import create_engine, text

    url = _throwaway_url()
    d = ROOT / "backend" / "ingest_v2"
    digest = __import__("hashlib").sha256((d / "statute_schema.sql").read_bytes()).hexdigest()
    engine = create_engine(url)
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        for f in ("schema.sql", "laws_schema.sql"):
            conn.exec_driver_sql((d / f).read_text(encoding="utf-8"))
        conn.commit()
    try:
        cmd = [sys.executable, str(ROOT / "scripts" / "ingest_v2_statute_create_tables.py"), "--database-url", url]
        dry = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        assert dry.returncode == 0, dry.stdout + dry.stderr
        applied = subprocess.run(cmd + ["--apply", "--expect-sha256", digest], cwd=ROOT, capture_output=True, text=True)
        assert applied.returncode == 0, applied.stdout + applied.stderr
        assert "created 2 tables" in applied.stdout
        again = subprocess.run(cmd + ["--apply", "--expect-sha256", digest], cwd=ROOT, capture_output=True, text=True)
        assert again.returncode == 2 and "already exist" in again.stdout
    finally:
        with engine.connect() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
            conn.commit()
        engine.dispose()


def test_tables_work_on_a_throwaway_database_and_keep_every_unlinked_row():
    import os

    import pytest
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import IntegrityError

    url = _throwaway_url()
    d = ROOT / "backend" / "ingest_v2"
    engine = create_engine(url)
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        for f in ("schema.sql", "laws_schema.sql", "statute_schema.sql"):
            conn.exec_driver_sql((d / f).read_text(encoding="utf-8"))
        conn.commit()
        try:
            conn.exec_driver_sql("INSERT INTO ingest_v2.runs (mode, code_commit, chunker_version, selection, decisions_planned) VALUES ('pilot','x','1','s',1)")
            conn.exec_driver_sql(
                "INSERT INTO ingest_v2.case_versions (case_id, run_id, court, source_sha256, source_length, output_sha256, chunker_version, numbering, status) "
                "VALUES (1, 1, 'FC', 'a', 10, 'b', '1', 'none', 'passed')"
            )
            conn.exec_driver_sql(
                "INSERT INTO ingest_v2.statute_runs (code_commit, extractor_version, link_version, source, scope, refs_planned) VALUES ('x','1','0.3.1','f','FC',3)"
            )
            ins = (
                "INSERT INTO ingest_v2.statute_refs (run_id, source_case_id, case_version_id, offset_start, offset_end, reference_text, link_status{extra}) "
                "VALUES (1, 1, 1, {a}, {b}, 's. 5', '{status}'{vals})"
            )
            # a reference that could not be linked is written, with its reason
            conn.exec_driver_sql(ins.format(extra=", reason_code", a=0, b=5, status="could_not_determine", vals=", 'no_law'"))
            conn.exec_driver_sql(ins.format(extra=", held_out, hold_out_reason", a=6, b=9, status="source_not_available", vals=", true, 'inferred_old_act'"))
            conn.commit()
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.statute_refs")).scalar_one() == 2
            for sql in (
                ins.format(extra="", a=10, b=12, status="linked", vals=""),  # linked with no law
                ins.format(extra="", a=0, b=5, status="could_not_determine", vals=""),  # the same reference twice in one run
                ins.format(extra=", held_out", a=20, b=25, status="could_not_determine", vals=", true"),  # held out with no reason
                ins.format(extra="", a=1, b=1, status="not_a_status", vals=""),
            ):
                with pytest.raises(IntegrityError):
                    conn.exec_driver_sql(sql)
                conn.rollback()
        finally:
            conn.rollback()
            conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
            conn.commit()
    engine.dispose()
