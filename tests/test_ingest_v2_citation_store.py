"""Citation baseline tables and loader: the schema file is CREATE only; the plan is deterministic; the write and the undo work
(the last needs a throwaway Postgres in INGEST_V2_TEST_DATABASE_URL and skips with a visible reason without it)."""

import json
import os
import re
from pathlib import Path

import pytest

from backend.ingest_v2 import citation_store as cs

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "backend" / "ingest_v2" / "citation_schema.sql").read_text(encoding="utf-8")
SCHEMA_SQL = ROOT / "backend" / "ingest_v2" / "schema.sql"

TEXT = (
    "Smith v. Canada (Minister of Citizenship and Immigration)\nREASONS\n"
    "[1] The applicant relies on Canada (Minister of Citizenship and Immigration) v. Vavilov, 2019 SCC 65, [2019] 4 SCR 653 at para 85.\n"
    "[2] See also Dunsmuir v. New Brunswick, 2008 SCC 9 and section 96 of the Immigration and Refugee Protection Act.\n"
    "[3] Vavilov applies. The Court also cites Zhang v. Canada, 2015 FC 100.\n"
)


def statements() -> list[str]:
    code = "\n".join(line.split("--")[0] for line in SQL.splitlines())
    return [s.strip() for s in code.split(";") if s.strip()]


def test_schema_file_is_create_table_and_create_index_only():
    kinds: dict[str, int] = {}
    for s in statements():
        k = re.match(r"CREATE (?:UNIQUE )?(?:TABLE|INDEX)", s).group(0)  # anything else fails here
        kinds[k] = kinds.get(k, 0) + 1
        assert not re.search(r"\b(ALTER|DROP|INSERT|UPDATE|DELETE|TRUNCATE|GRANT|CREATE (OR REPLACE )?(VIEW|FUNCTION|TRIGGER|EXTENSION))\b", s, re.I)
    assert kinds == {"CREATE TABLE": 4, "CREATE UNIQUE INDEX": 2, "CREATE INDEX": 4}, kinds


def test_new_objects_are_in_ingest_v2_and_nothing_points_into_public():
    assert not re.search(r"\bpublic\.", re.sub(r"--.*", "", SQL))
    for t in cs.TABLES:
        assert f"CREATE TABLE ingest_v2.{t} " in SQL
    refs = re.findall(r"REFERENCES ([a-z0-9_.]+) ", SQL)
    assert sorted(set(refs)) == ["ingest_v2.case_versions", "ingest_v2.citation_runs", "ingest_v2.runs"]
    assert "CHECK (court IN ('FC', 'FCA', 'SCC'))" in SQL  # RPD and RAD stay out


def test_every_row_field_has_a_column():
    cols = set(re.findall(r"^\s{4}([a-z_0-9]+)\s", SQL.split("CREATE TABLE ingest_v2.case_citations")[1].split(");")[0], re.M))
    names = {"identifiers": "identifiers", "citation_text": "citation_text"}
    for f in cs.ROW_FIELDS:
        assert names.get(f, f) in cols, f


def test_decision_record_keeps_case_rows_counts_law_rows_and_is_deterministic():
    a = cs.read_decision(1, "FC", "2020 FC 1", "2020-01-01", "en", TEXT)
    b = cs.read_decision(1, "FC", "2020 FC 1", "2020-01-01", "en", TEXT)
    assert a == b and a["read_status"] == "read" and a["source_length"] == len(TEXT)
    assert a["rows"] and all(r["kind"] != "statute" for r in a["rows"])
    assert a["statute_family_left_out"] >= 1
    assert [r["row_seq"] for r in a["rows"]] == list(range(len(a["rows"])))
    assert any("2019 SCC 65" in " ".join(r["identifiers"]) or "2019 SCC 65" in r["citation_text"] for r in a["rows"])
    assert all(r["status"] in cs.STATUSES for r in a["rows"])
    for r in a["rows"]:
        assert set(cs.ROW_FIELDS) <= set(r)


def test_a_reader_failure_is_recorded_not_raised(monkeypatch):
    import backend.ingest_v2.citations as c

    def boom(*a, **k):
        raise RuntimeError("bad")

    monkeypatch.setattr(c, "read_citations", boom)
    rec = cs.read_decision(2, "FC", None, None, None, "x")
    assert rec["read_status"] == "failed" and "bad" in rec["error"] and rec["rows"] == []


def test_plan_file_is_byte_identical_each_time_and_fingerprint_matches(tmp_path):
    recs = [cs.read_decision(i, "FC", f"c{i}", "2020-01-01", "en", TEXT) for i in (3, 1, 2)]
    out = []
    for n in (1, 2):
        w = cs.PlanWriter(tmp_path / f"p{n}.jsonl.gz")
        for r in recs:
            w.add(r)
        out.append(w.close())
    assert out[0] == out[1] == cs.plan_fingerprint(tmp_path / "p1.jsonl.gz")
    assert cs.file_sha256(tmp_path / "p1.jsonl.gz") == cs.file_sha256(tmp_path / "p2.jsonl.gz")
    assert [r["case_id"] for r in cs.read_plan(tmp_path / "p1.jsonl.gz")] == [3, 1, 2]


def test_tally_counts_and_samples():
    t = cs.Tally()
    for i in range(1, 6):
        t.add(cs.read_decision(i, "FC" if i < 4 else "FCA", f"c{i}", "2020-01-01", "en", TEXT))
    c = t.counts()
    assert c["decisions"] == 5 and c["citations"] == sum(c["by_kind"].values()) == sum(c["by_status"].values())
    assert len(t.largest()) == 5 and t.first and t.last and t.min_row and t.max_row
    assert t.min_row["r"]["confidence"] <= t.max_row["r"]["confidence"]
    lines = cs.report_lines(t, "plan.jsonl.gz", "x", "y", "0.0", "z")
    assert any(l.startswith("PREDICTED citations to write") for l in lines)


def test_paragraph_of():
    spans = ([0, 10, 30], [(0, 9), (1, 25), (2, 40)])
    assert cs.paragraph_of(spans, 10, 20) == 1
    assert cs.paragraph_of(spans, 20, 27) is None  # crosses two paragraphs
    assert cs.paragraph_of(spans, 26, 28) is None  # between paragraphs
    assert cs.paragraph_of(None, 0, 1) is None


def test_tables_ready_names_what_is_missing():
    class C:
        def execute(self, *_a, **_k):
            return [("runs",), ("case_versions",)]

    assert "citation_runs" in cs.tables_ready(C()) and "runs" not in cs.tables_ready(C())


def _throwaway_url_or_skip(url):
    """These tests DROP SCHEMA ingest_v2 (and a stand-in public.cases): run only on a database whose name says it is a throwaway."""
    from sqlalchemy.engine import make_url

    name = (make_url(url).database or "").lower()
    if "caselibrary" in name or not ("test" in name or "throwaway" in name):
        pytest.skip(f"INGEST_V2_TEST_DATABASE_URL names database {name!r}: only a database whose name contains 'test' or 'throwaway' (never caselibrary) is used")
    return url


@pytest.fixture
def pg_conn():
    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    _throwaway_url_or_skip(url)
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


def test_write_counts_and_undo_end_to_end(pg_conn, tmp_path):
    from sqlalchemy import text

    from backend.ingest_v2 import store

    conn = pg_conn
    texts = {10: ("FC", TEXT), 11: ("FC", TEXT.replace("Zhang", "Wang")), 12: ("SCC", "no citations here at all\n[1] Nothing.\n")}
    run = store.start_run(conn, mode="pilot", code_commit="t", selection="t", decisions_planned=3)
    batch = [store.build_rows(i, c, f"c{i}", t) for i, (c, t) in texts.items()]
    store.write_batch(conn, run, batch)
    conn.commit()
    conn.exec_driver_sql(re.sub(r"--.*", "", SQL))
    conn.commit()
    assert cs.tables_ready(conn) == []

    recs = [cs.read_decision(i, c, f"c{i}", "2020-01-01", "en", t) for i, (c, t) in texts.items()]
    recs.append(cs.read_decision(99, "FC", "c99", None, None, TEXT))  # no stored version
    tally = cs.Tally()
    for r in recs:
        tally.add(r)
    res = cs.resolve(conn, recs)
    conn.rollback()
    assert res.no_version == [99] and not res.source_mismatch and res.written_decisions == 3
    assert res.written_rows == tally.rows - len(recs[3]["rows"]) and res.in_paragraph > 0

    with conn.begin():
        run_id = cs.insert_run_and_rows(conn, recs, res, tally, code_commit="t", source="s", scope="FC,FCA,SCC", note=None, reader_version="v",
                                        reader_sha="x", chunker_version="c", decisions_planned=4, citations_planned=tally.rows)["run_id"]
        got = cs.run_counts(conn, run_id)
    want = {"citation_decisions": 3, "case_citations": res.written_rows, "citation_gaps": res.written_gaps}
    assert got == want
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citations WHERE run_id = :r AND paragraph_index IS NULL"), {"r": run_id}).scalar_one() == res.outside
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.citation_decisions WHERE run_id = :r AND citations_found = 0"), {"r": run_id}).scalar_one() >= 1

    # a changed text is caught, not written
    changed = [dict(recs[0], source_sha256="0" * 64)]
    assert cs.resolve(conn, changed).source_mismatch == [10]
    conn.rollback()

    plan = cs.undo_plan(conn, run_id)
    conn.rollback()
    assert plan["stop"] is None and plan["rows"] == want
    with pytest.raises(SystemExit):
        with conn.begin():
            cs.undo_run(conn, run_id, {**want, "case_citations": want["case_citations"] + 1})
    with conn.begin():
        done = cs.undo_run(conn, run_id, want)
    assert done["deleted"] == want and not any(done["left"].values())
    assert cs.undo_plan(conn, run_id)["stop"] == "that run is already undone"
    conn.rollback()


def test_irb_table_set_is_separate_and_mixed_scope_refused():
    import re
    import pytest
    from backend.ingest_v2 import citation_store as cs
    irb_sql = (ROOT / "backend" / "ingest_v2" / "citation_schema_irb.sql").read_text(encoding="utf-8")
    try:
        cs.use_tables(["RPD", "RAD"])
        assert cs.TABLES == ("irb_citation_runs", "irb_citation_decisions", "irb_case_citations", "irb_citation_gaps")
        for t in cs.TABLES:
            assert f"CREATE TABLE ingest_v2.{t} " in irb_sql
        assert "CHECK (court IN ('RPD', 'RAD'))" in irb_sql
        assert not re.search(r"ingest_v2\.(citation_runs|citation_decisions|case_citations|citation_gaps)\b", irb_sql)
        code = "\n".join(l.split("--")[0] for l in irb_sql.splitlines())
        assert not re.search(r"\b(ALTER|DROP|INSERT|UPDATE|DELETE)\b", code)
        with pytest.raises(SystemExit):
            cs.use_tables(["FC", "RPD"])
    finally:
        cs.use_tables(["FC"])
    assert cs.TABLES == ("citation_runs", "citation_decisions", "case_citations", "citation_gaps")


def test_irb_write_goes_to_irb_tables_only_and_undo_is_separate(pg_conn):
    """RPD/RAD rows land in the irb_ tables; the baseline four stay as they were; undo by courts; a mixed run is refused."""
    from sqlalchemy import text

    from backend.ingest_v2 import store

    irb_sql = re.sub(r"--.*", "", (ROOT / "backend" / "ingest_v2" / "citation_schema_irb.sql").read_text(encoding="utf-8"))
    conn = pg_conn
    texts = {20: ("RPD", TEXT), 21: ("RAD", TEXT.replace("Zhang", "Wang")), 22: ("FC", TEXT)}
    run = store.start_run(conn, mode="pilot", code_commit="t", selection="t", decisions_planned=3)
    store.write_batch(conn, run, [store.build_rows(i, c, f"c{i}", t) for i, (c, t) in texts.items()])
    conn.commit()
    conn.exec_driver_sql(re.sub(r"--.*", "", SQL))
    conn.exec_driver_sql(irb_sql)
    conn.commit()

    def count(table):
        return conn.execute(text(f"SELECT count(*) FROM ingest_v2.{table}")).scalar_one()

    base = ("citation_runs", "citation_decisions", "case_citations", "citation_gaps")
    irb = tuple("irb_" + t for t in base)
    try:
        cs.use_tables(["RPD", "RAD"])
        assert cs.tables_ready(conn) == []
        recs = [cs.read_decision(i, c, f"c{i}", "2020-01-01", "en", t) for i, (c, t) in texts.items() if c in ("RPD", "RAD")]
        tally = cs.Tally()
        for r in recs:
            tally.add(r)
        res = cs.resolve(conn, recs)
        conn.rollback()
        with conn.begin():
            run_id = cs.insert_run_and_rows(conn, recs, res, tally, code_commit="t", source="s", scope="RPD,RAD", note=None, reader_version="v",
                                            reader_sha="x", chunker_version="c", decisions_planned=2, citations_planned=tally.rows)["run_id"]
        want = {"citation_decisions": 2, "case_citations": res.written_rows, "citation_gaps": res.written_gaps}
        assert cs.run_counts(conn, run_id) == want and res.written_rows > 0
        assert [count(t) for t in base] == [0, 0, 0, 0]
        assert count("irb_citation_runs") == 1 and count("irb_citation_decisions") == 2 and count("irb_case_citations") == res.written_rows
        assert cs.undo_plan(conn, run_id)["stop"] is None
        conn.rollback()
        with conn.begin():
            done = cs.undo_run(conn, run_id, want)
        assert done["deleted"] == want
        assert [count(t) for t in irb[1:]] == [0, 0, 0] and [count(t) for t in base] == [0, 0, 0, 0]
        with pytest.raises(SystemExit):
            cs.use_tables(["FC", "RPD"])
    finally:
        cs.use_tables(["FC"])
