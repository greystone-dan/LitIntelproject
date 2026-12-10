"""Keyword tag tables and loader: the schema file is CREATE only; the plan is deterministic; the write and the undo work
(the last needs a throwaway Postgres in INGEST_V2_TEST_DATABASE_URL and skips with a visible reason without it)."""

import os
import re
from pathlib import Path

import pytest

from backend.ingest_v2 import tag_store as ts

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "backend" / "ingest_v2" / "tag_schema.sql").read_text(encoding="utf-8")
SCHEMA_SQL = ROOT / "backend" / "ingest_v2" / "schema.sql"

TEXT = (
    "Smith v. Canada (Minister of Citizenship and Immigration)\nREASONS\n"
    "[1] The Refugee Protection Division found the claimant, a Tamil from Sri Lanka, had an internal flight alternative in Colombo.\n"
    "[2] The applicant says the RPD ignored the well-founded fear of persecution and the state protection evidence.\n"
    "[3] The application for judicial review is dismissed.\n"
)


def statements() -> list[str]:
    code = "\n".join(line.split("--")[0] for line in SQL.splitlines())
    return [s.strip() for s in code.split(";") if s.strip()]


def test_schema_file_is_create_table_and_create_index_only():
    kinds: dict[str, int] = {}
    for s in statements():
        k = re.match(r"CREATE (?:UNIQUE )?(?:TABLE|INDEX)", s).group(0)
        kinds[k] = kinds.get(k, 0) + 1
        assert not re.search(r"\b(ALTER|DROP|INSERT|UPDATE|DELETE|TRUNCATE|GRANT|CREATE (OR REPLACE )?(VIEW|FUNCTION|TRIGGER|EXTENSION))\b", s, re.I)
    assert kinds == {"CREATE TABLE": 5, "CREATE UNIQUE INDEX": 1, "CREATE INDEX": 2}, kinds


def test_new_objects_are_in_ingest_v2_and_nothing_points_into_public():
    assert not re.search(r"\bpublic\.", re.sub(r"--.*", "", SQL))
    for t in ts.TABLES:
        assert f"CREATE TABLE ingest_v2.{t} " in SQL
    refs = set(re.findall(r"REFERENCES ([a-z0-9_.]+) ", SQL))
    assert refs == {"ingest_v2.case_versions", "ingest_v2.tag_runs", "ingest_v2.runs", "ingest_v2.tag_topics", "ingest_v2.tag_spellings"}


def test_every_hit_field_has_a_column():
    cols = set(re.findall(r"^\s{4}([a-z_0-9]+)\s", SQL.split("CREATE TABLE ingest_v2.tag_hits")[1].split(");")[0], re.M))
    for f in ts.HIT_FIELDS:
        assert f in cols, f


def test_decision_record_is_deterministic_and_offsets_point_at_the_words():
    a = ts.read_decision(1, "FC", "2020 FC 1", "en", TEXT)
    b = ts.read_decision(1, "FC", "2020 FC 1", "en", TEXT)
    assert a == b and a["read_status"] == "read" and a["source_length"] == len(TEXT)
    assert a["hits"]
    for h in a["hits"]:
        d = ts.hit_dict(h)
        assert TEXT[d["offset_start"]:d["offset_end"]] == d["surface"]
    assert [ts.hit_dict(h)["hit_seq"] for h in a["hits"]] == list(range(len(a["hits"])))


def test_a_tagger_failure_is_recorded_not_raised(monkeypatch):
    import backend.ingest_v2.tags as tags

    def boom(*_a, **_k):
        raise ValueError("bad text")

    monkeypatch.setattr(tags, "tag_decision", boom)
    rec = ts.read_decision(2, "FC", None, None, TEXT)
    assert rec["read_status"] == "failed" and "bad text" in rec["error"] and rec["hits"] == []


def test_plan_file_is_byte_identical_each_time_and_fingerprint_matches(tmp_path):
    from backend.ingest_v2.tag_vocab import build

    vrec = ts.vocab_record(build())
    shas = []
    for name in ("a.jsonl.gz", "b.jsonl.gz"):
        w = ts.PlanWriter(tmp_path / name)
        w.add(vrec)
        w.add(ts.read_decision(1, "FC", "c", "en", TEXT))
        fp = w.close()
        assert ts.plan_fingerprint(tmp_path / name) == fp
        shas.append(ts.file_sha256(tmp_path / name))
    assert shas[0] == shas[1]
    assert ts.plan_vocab(tmp_path / "a.jsonl.gz")["vocab_sha256"] == vrec["vocab_sha256"]
    assert [r["case_id"] for r in ts.plan_records(tmp_path / "a.jsonl.gz")] == [1]


def test_tally_counts_and_samples():
    from backend.ingest_v2.tag_vocab import build

    vrec = ts.vocab_record(build())
    t = ts.Tally(vrec, sample=3)
    recs = [ts.read_decision(i, "FC", f"c{i}", "en", TEXT) for i in (1, 2)]
    for r in recs:
        t.add(r)
    c = t.counts()
    assert c["decisions"] == 2 and c["hits"] == 2 * len(recs[0]["hits"])
    assert len(t.random_rows()) == 3 and t.largest()[0][0] == len(recs[0]["hits"])
    assert any("PREDICTED hits" in line for line in ts.report_lines(t, "p.jsonl.gz", "x", "y", "v"))


def _throwaway_url_or_skip(url):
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
    from backend.ingest_v2.tag_vocab import build

    conn = pg_conn
    texts = {10: ("FC", TEXT), 11: ("FC", TEXT.replace("Colombo", "Jaffna")), 12: ("SCC", "nothing to see\n[1] Nothing.\n")}
    run = store.start_run(conn, mode="pilot", code_commit="t", selection="t", decisions_planned=3)
    store.write_batch(conn, run, [store.build_rows(i, c, f"c{i}", t) for i, (c, t) in texts.items()])
    conn.commit()
    conn.exec_driver_sql(re.sub(r"--.*", "", SQL))
    conn.commit()
    assert ts.tables_ready(conn) == []

    vrec = ts.vocab_record(build())
    plan = tmp_path / "plan.jsonl.gz"
    w = ts.PlanWriter(plan)
    w.add(vrec)
    tally = ts.Tally(vrec)
    for i, (c, t) in list(texts.items()) + [(99, ("FC", TEXT))]:   # 99 has no stored version
        rec = ts.read_decision(i, c, f"c{i}", "en", t)
        w.add(rec)
        tally.add(rec)
    w.close()
    res = ts.resolve(conn, ts.plan_records(plan))
    conn.rollback()
    assert res.no_version == [99] and not res.source_mismatch and res.written_decisions == 3
    assert res.written_hits == tally.hits - res.no_version_hits and res.in_paragraph > 0

    with conn.begin():
        made = ts.insert_run_and_rows(conn, vrec, ts.plan_records(plan), res, tally, code_commit="t", source="s", scope="FC,FCA,SCC",
                                      note=None, tagger_version="v", tagger_sha="x", chunker_version="c")
        got = ts.run_counts(conn, made["run_id"])
    assert got == made["predicted"] and got["tag_hits"] == res.written_hits and got["tag_topics"] == len(vrec["topics"])
    run_id = made["run_id"]
    assert conn.execute(text("SELECT count(*) FROM ingest_v2.tag_hits WHERE run_id = :r AND paragraph_index IS NULL"), {"r": run_id}).scalar_one() == res.outside
    joined = conn.execute(text("SELECT count(*) FROM ingest_v2.tag_hits h JOIN ingest_v2.tag_spellings s USING (run_id, spelling_id) "
                               "WHERE h.run_id = :r AND s.topic_key = h.topic_key"), {"r": run_id}).scalar_one()
    assert joined == res.written_hits

    plan_u = ts.undo_plan(conn, run_id)
    conn.rollback()
    assert plan_u["stop"] is None and plan_u["rows"] == got
    with pytest.raises(SystemExit):
        with conn.begin():
            ts.undo_run(conn, run_id, {**got, "tag_hits": got["tag_hits"] + 1})
    with conn.begin():
        done = ts.undo_run(conn, run_id, got)
    assert done["deleted"] == got and not any(done["left"].values())
    assert ts.undo_plan(conn, run_id)["stop"] == "that run is already undone"
    conn.rollback()
