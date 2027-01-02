"""v3_read.live: the link and pin run lists cut to the runs that can still hold a current row give the same answers."""
from __future__ import annotations

import pytest

from backend import v3_read


class _Fail:
    def begin_nested(self):
        raise RuntimeError("no database")


def test_live_leaves_a_query_without_run_lists_alone_and_falls_back_to_the_full_lists():
    assert v3_read.live(_Fail(), "SELECT 1") == "SELECT 1"
    sql = f"SELECT 1 WHERE x = {v3_read.RES_IDS} AND y = {v3_read.PIN_IDS}"
    assert v3_read.live(_Fail(), sql) == sql  # cannot work them out: the full lists are still right


def test_the_pin_lookups_use_the_one_pin_list_live_cuts():
    import inspect

    from backend import citation_usage

    assert v3_read.PIN_IDS in citation_usage._ROWS and v3_read.RES_IDS in citation_usage._ROWS
    assert "generate_series(1, (SELECT max(pin_run_id)" not in inspect.getsource(v3_read).replace(v3_read.PIN_IDS, "")


def test_live_runs_on_a_throwaway_database_give_the_same_rows(tmp_path, monkeypatch):
    import os

    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    from sqlalchemy.engine import make_url

    name = (make_url(url).database or "").lower()
    if "caselibrary" in name or not ("test" in name or "throwaway" in name):
        pytest.skip(f"database {name!r} is not a throwaway")
    import importlib.util
    import re
    from pathlib import Path

    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from backend import citation_usage
    from backend.ingest_v2 import citation_pinpoint_store as ps, citation_resolve_store as rs, citation_store as cs, store

    root = Path(__file__).resolve().parents[1] / "backend" / "ingest_v2"
    scripts = Path(__file__).resolve().parents[1] / "scripts"

    def load(file):
        spec = importlib.util.spec_from_file_location(file[:-3], scripts / file)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    resolve_script, pin_script = load("ingest_v2_citation_resolve.py"), load("ingest_v2_citation_pinpoints.py")
    texts = {
        1: ("SCC", "Vavilov\nREASONS\n[1] First.\n[2] Second.\n[3] Third.\n"),
        2: ("SCC", "Dunsmuir\nREASONS\n[1] First.\n[2] Second.\n"),
        10: ("FC", "Smith v. Canada\nREASONS\n[1] Relies on Canada (Minister of Citizenship and Immigration) v. Vavilov, 2019 SCC 65, [2019] 4 SCR 653 at para 3.\n"
                   "[2] See also Dunsmuir v. New Brunswick, 2008 SCC 9 at para 2 and at paras 1-2.\n"),
        11: ("FC", "Jones v. Canada\nREASONS\n[1] Dunsmuir v. New Brunswick, 2008 SCC 9 at para 1 applies.\n"),
    }
    engine = create_engine(url)

    def run_script(mod, *argv) -> int:
        monkeypatch.setattr("sys.argv", ["x", "--database-url", url, *argv])
        return mod.main()

    def chain(ids: list[int], step: int) -> tuple[int, int]:
        """One citation run over ids, its resolve run and its pin run; returns (resolve run, pin run)."""
        with engine.connect() as conn:
            recs = [cs.read_decision(i, texts[i][0], f"c{i}", "2020-01-01", "en", texts[i][1]) for i in ids]
            tally = cs.Tally()
            for r in recs:
                tally.add(r)
            res = cs.resolve(conn, recs)
            conn.rollback()
            with conn.begin():
                crun = cs.insert_run_and_rows(conn, recs, res, tally, code_commit="t", source="s", scope="FC,FCA,SCC", note=None, reader_version="v",
                                              reader_sha="x", chunker_version="c", decisions_planned=len(ids), citations_planned=tally.rows)["run_id"]
        plan = tmp_path / f"rplan{step}.jsonl.gz"
        assert run_script(resolve_script, "--step", "plan", "--citation-run", str(crun), "--plan-out", str(plan)) == 0
        t = rs.Tally()
        for r in rs.read_plan(plan):
            t.add(r)
        assert run_script(resolve_script, "--step", "apply", "--citation-run", str(crun), "--code-commit", "t", "--plan-file", str(plan),
                          "--expect-plan-sha256", rs.file_sha256(plan), "--expect-fingerprint", rs.plan_fingerprint(plan), "--expect-parts", str(t.parts),
                          "--expect-resolved", str(t.resolved), "--undo-file", str(tmp_path / f"ru{step}.txt")) == 0
        with engine.connect() as conn:
            rrun = conn.execute(text("SELECT max(resolve_run_id) FROM ingest_v2.citation_resolve_runs")).scalar_one()
        cites, targets, pplan = tmp_path / f"c{step}.gz", tmp_path / f"t{step}.gz", tmp_path / f"p{step}.gz"
        assert run_script(pin_script, "--step", "export", "--resolve-run", str(rrun), "--cites-out", str(cites), "--targets-out", str(targets)) == 0
        assert run_script(pin_script, "--step", "plan", "--cites-file", str(cites), "--targets-file", str(targets), "--plan-out", str(pplan),
                          "--dry-run-file", str(tmp_path / f"d{step}.txt")) == 0
        n = len(list(cs.read_plan(pplan)))
        assert run_script(pin_script, "--step", "apply", "--resolve-run", str(rrun), "--code-commit", "t", "--plan-file", str(pplan),
                          "--expect-plan-sha256", ps.file_sha256(pplan), "--expect-fingerprint", ps.plan_fingerprint(pplan),
                          "--undo-file", str(tmp_path / f"pu{step}.txt"), "--expect-rows", str(n)) == 0
        with engine.connect() as conn:
            return int(rrun), int(conn.execute(text("SELECT max(pin_run_id) FROM ingest_v2.case_citation_pinpoints")).scalar_one())

    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS public.cases"))
        conn.execute(text((root / "schema.sql").read_text(encoding="utf-8")))
        conn.execute(text("CREATE TABLE public.cases (id bigint PRIMARY KEY, court text, citation text, secondary_citation text, title text, date date, docket_number text, full_text text)"))
        for i, cit, title in [(1, "2019 SCC 65", "Canada (Minister of Citizenship and Immigration) v. Vavilov"), (2, "2008 SCC 9", "Dunsmuir v. New Brunswick"),
                              (10, "2020 FC 10", "Smith v. Canada"), (11, "2020 FC 11", "Jones v. Canada")]:
            conn.execute(text("INSERT INTO public.cases VALUES (:i, :c, :cit, NULL, :t, '2020-01-01', NULL, :ft)"),
                         {"i": i, "c": texts[i][0], "cit": cit, "t": title, "ft": texts[i][1]})
        conn.commit()
        run = store.start_run(conn, mode="pilot", code_commit="t", selection="t", decisions_planned=len(texts))
        store.write_batch(conn, run, [store.build_rows(i, c, f"c{i}", t) for i, (c, t) in texts.items()])
        conn.commit()
        conn.exec_driver_sql(re.sub(r"--.*", "", (root / "citation_schema.sql").read_text(encoding="utf-8")))
        conn.exec_driver_sql(re.sub(r"--.*", "", (root / "citation_resolve_schema.sql").read_text(encoding="utf-8")))
        conn.exec_driver_sql(re.sub(r"--.*", "", (root / "citation_pinpoint_schema.sql").read_text(encoding="utf-8")))
        conn.commit()

    def answers(db: Session, cut: bool) -> list:
        def q(sql: str, **p):
            return sorted(repr(tuple(r)) for r in db.execute(text(v3_read.live(db, sql) if cut else sql), {"c": 2, **p}).all())

        incoming = ("SELECT cc.cite_id, r.source_case_id FROM ingest_v2.case_citation_resolutions r JOIN ingest_v2.case_citations cc ON cc.cite_id = r.cite_id "
                    f"{v3_read.res_current('r')} WHERE r.target_case_id = :c AND r.resolution = 'resolved' AND r.resolve_run_id = {v3_read.RES_IDS}")
        return [q(citation_usage._ROWS), q(incoming)]

    monkeypatch.setattr(v3_read, "_LIVE", {"key": None, "at": 0.0, "res": None, "pin": None})
    first = chain([1, 2, 10, 11], 1)       # a whole-library run
    second = chain([1, 2, 10, 11], 2)      # read again: the first run is no one's current run any more
    third = chain([10], 3)                  # one decision read again: the second run is still current for the others
    with Session(engine) as db:
        assert v3_read.live_runs(db) == ([second[0], third[0]], [second[1], third[1]])
        full, cut = answers(db, False), answers(db, True)
        assert full == cut and full[0] and full[1]                       # same rows, and there are rows
        assert str(first[0]) not in v3_read.live(db, f"x = {v3_read.RES_IDS}").replace(f"{second[0]},", "")
        rows = db.execute(text(v3_read.live(db, citation_usage._ROWS)), {"c": 2}).mappings().all()
        assert {r["source_case_id"] for r in rows} == {10, 11} and any(r["found"] for r in rows)   # Smith from run 3, Jones from run 2, pins found
        before = v3_read._LIVE["key"]
    fourth = chain([11], 4)                 # a new run is seen at once, not after the hour (the second stays current for 1 and 2)
    with Session(engine) as db:
        assert v3_read.live_runs(db) == ([second[0], third[0], fourth[0]], [second[1], third[1], fourth[1]]) and v3_read._LIVE["key"] != before
        assert answers(db, False) == answers(db, True)
    fifth = chain([1, 2, 10, 11], 5)      # a new whole-library run: only its own link and pin runs are read
    with Session(engine) as db:
        assert v3_read.live_runs(db) == ([fifth[0]], [fifth[1]])
        assert answers(db, False) == answers(db, True)


def test_the_mentions_of_a_decision_are_read_once_for_the_panel(monkeypatch):
    import threading

    from backend import citation_intel_v3 as ci

    reads = []

    def read(db, case_id):
        reads.append(case_id)
        return [{"source_case_id": 9, "case_id": case_id}]

    monkeypatch.setattr(ci, "_read_mentions", read)
    monkeypatch.setattr(ci, "_KEPT", ci.OrderedDict())
    key = {"runs": (14, 2, 14, 7, 12)}
    monkeypatch.setattr(v3_read, "runs_key", lambda db: key["runs"])
    threads = [threading.Thread(target=ci._mentions, args=(None, 1)) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert reads == [1]                                   # five requests at once, one read
    ci._mentions(None, 2)
    assert reads == [1, 2]
    key["runs"] = (15, 3, 15, 8, 13)                      # a new run: read again at once
    ci._mentions(None, 1)
    assert reads == [1, 2, 1]
    monkeypatch.setattr(ci, "MENTIONS_SECONDS", 0)       # half an hour gone: read again
    ci._mentions(None, 1)
    assert reads == [1, 2, 1, 1]
    monkeypatch.setattr(v3_read, "runs_key", lambda db: None)   # key unreadable: nothing kept
    ci._mentions(None, 3), ci._mentions(None, 3)
    assert reads[-2:] == [3, 3]
    monkeypatch.setattr(ci, "MENTIONS_SECONDS", 1800)
    monkeypatch.setattr(ci, "MENTIONS_KEPT", 2)
    monkeypatch.setattr(v3_read, "runs_key", lambda db: key["runs"])
    for c in (4, 5, 6):
        ci._mentions(None, c)
    assert len(ci._KEPT) == 2
