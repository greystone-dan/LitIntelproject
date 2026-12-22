"""Paragraph pinpoints: the parser on made-up pinpoint words, the plan file, the schema file, and a throwaway-Postgres round trip."""

import pytest

from backend.ingest_v2 import citation_pinpoint_store as ps, citation_pinpoints as cp

T = {"numbering": "bare", "by_number": {n: [n - 1] for n in range(1, 61)}}


def test_no_pinpoint_words_gives_no_row():
    assert cp.build(None, T) is None and cp.build("  ", T) is None


def test_single_range_and_list_all_exist():
    r = cp.build("at para. 14", T)
    assert (r["paragraphs"], r["found"], r["indexes"], r["status"]) == ([14], [14], [13], "ok")
    r = cp.build("at paras. 34-37", T)
    assert r["paragraphs"] == [34, 35, 36, 37] and r["status"] == "ok" and r["label"] == "paras 34-37"
    r = cp.build("at paras. 4, 9 and 12", T)
    assert r["paragraphs"] == [4, 9, 12] and r["status"] == "ok"


def test_numbers_that_do_not_exist_are_named_not_linked():
    r = cp.build("at paras. 58-62", T)
    assert (r["found"], r["missing"], r["status"]) == ([58, 59, 60], [61, 62], "partly_missing")
    r = cp.build("at para. 659", T)
    assert (r["found"], r["missing"], r["status"], r["indexes"]) == ([], [659], "none_exist", [])


def test_trailing_year_is_not_a_paragraph():
    for words in ("at para. 46, 2002", "at paras. 37, [2007]"):
        r = cp.build(words, T)
        assert r["year_dropped"] and r["status"] == "ok" and 2002 not in r["paragraphs"] and 2007 not in r["paragraphs"]
    assert cp.build("at para. 46", T)["year_dropped"] is False


def test_missing_space_after_joining_word_is_read():
    assert cp.build("at paras. 75 and76", T)["paragraphs"] == [75, 76]
    assert cp.build("at paras. 30 to32", T)["paragraphs"] == [30, 31, 32]


def test_page_pinpoints_are_kept_not_linked():
    r = cp.build("at p. 899", T)
    assert (r["paragraphs"], r["pages"], r["status"]) == ([], [899], "page_only")
    r = cp.build("at para. 5 and at p. 12", T)
    assert r["paragraphs"] == [5] and r["pages"] == [12] and r["status"] == "ok"


def test_open_ended_checks_only_the_first_number():
    r = cp.build("at para. 59 ff", {"numbering": "bare", "by_number": {59: [58]}})
    assert r["open_ended"] and r["status"] == "ok"


def test_ambiguous_numbers_are_flagged_when_opinions_restart_numbering():
    r = cp.build("at para. 3", {"numbering": "bare", "by_number": {3: [2, 40]}})
    assert (r["status"], r["ambiguous"], r["indexes"]) == ("ok_ambiguous", [3], [2, 40])


def test_target_without_numbers_or_without_stored_paragraphs_is_not_checked():
    assert cp.build("at para. 3", {"numbering": "none", "by_number": {}})["status"] == "target_unnumbered"
    assert cp.build("at para. 3", None)["status"] == "target_not_stored"
    assert cp.build("at para. 3", T, merged_row=True)["status"] == "merged_row"


def test_long_real_range_is_kept_whole_and_only_a_huge_sweep_is_capped():
    big = {"numbering": "bare", "by_number": {n: [n - 1] for n in range(1, 400)}}
    r = cp.build("at paras. 33-64, 69-72", big)
    assert r["paragraphs"] == list(range(33, 65)) + list(range(69, 73)) and not r["capped"] and r["status"] == "ok"
    r = cp.build("at paras. 10-390", big)
    assert r["capped"] and len(r["paragraphs"]) == cp.MAX_NUMBERS


def test_statuses_match_the_schema_file():
    from pathlib import Path

    sql = (Path(__file__).resolve().parents[1] / "backend" / "ingest_v2" / "citation_pinpoint_schema.sql").read_text(encoding="utf-8")
    for status in cp.STATUSES:
        assert f"'{status}'" in sql
    body = sql.split("CREATE TABLE", 1)[1]
    for forbidden in ("ALTER TABLE", "DROP ", "DELETE", "UPDATE ", "INSERT "):
        assert forbidden not in body


def test_plan_from_export_files(tmp_path):
    cites, targets = tmp_path / "c.jsonl.gz", tmp_path / "t.jsonl.gz"
    ps.write_jsonl_gz(cites, [
        {"resolution_id": 1, "cite_id": 11, "source_case_id": 100, "target_case_id": 7, "merged_row": False, "pinpoint": "at paras. 2-3"},
        {"resolution_id": 2, "cite_id": 12, "source_case_id": 100, "target_case_id": 8, "merged_row": False, "pinpoint": "at para. 2"},
        {"resolution_id": 3, "cite_id": 13, "source_case_id": 101, "target_case_id": 7, "merged_row": False, "pinpoint": "at p. 40"},
    ])
    ps.write_jsonl_gz(targets, [
        {"case_id": 7, "version_id": 70, "numbering": "bracket", "pairs": [[1, 0], [2, 1], [3, 2]]},
        {"case_id": 8, "version_id": None, "numbering": None, "pairs": []},
    ])
    recs = list(ps.plan_records(cites, ps.load_targets(targets)))
    assert [r["status"] for r in recs] == ["ok", "target_not_stored", "page_only"]
    assert recs[0]["indexes"] == [1, 2] and recs[0]["target_version_id"] == 70
    t = ps.Tally()
    for r in recs:
        t.add(r)
    assert t.counts()["rows"] == 3 and t.counts()["by_status"]["ok"] == 1


# ---- throwaway Postgres ---------------------------------------------------------------------------------------------

def test_create_export_plan_apply_refusals_and_undo_on_a_throwaway_database(tmp_path, monkeypatch):
    import os

    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    from sqlalchemy.engine import make_url

    name = (make_url(url).database or "").lower()
    if "caselibrary" in name or not ("test" in name or "throwaway" in name):
        pytest.skip(f"database {name!r} is not a throwaway")
    import hashlib
    import importlib.util
    import re
    from pathlib import Path

    from sqlalchemy import create_engine, text

    from backend.ingest_v2 import citation_resolve_store as rs, citation_store as cs, store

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
                   "[2] See also Dunsmuir v. New Brunswick, 2008 SCC 9 at para 99 and at paras 1-2. Vavilov, supra at p. 12.\n"),
    }
    engine = create_engine(url)
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS public.cases"))
        conn.execute(text((root / "schema.sql").read_text(encoding="utf-8")))
        conn.execute(text("CREATE TABLE public.cases (id bigint PRIMARY KEY, court text, citation text, secondary_citation text, title text, date date, docket_number text, full_text text)"))
        for i, c, cit, title, d in [(1, "SCC", "2019 SCC 65", "Canada (Minister of Citizenship and Immigration) v. Vavilov", "2019-12-19"),
                                    (2, "SCC", "2008 SCC 9", "Dunsmuir v. New Brunswick", "2008-03-07"), (10, "FC", "2020 FC 10", "Smith v. Canada", "2020-01-01")]:
            conn.execute(text("INSERT INTO public.cases VALUES (:i, :c, :cit, NULL, :t, :d, NULL, :ft)"), {"i": i, "c": c, "cit": cit, "t": title, "d": d, "ft": texts[i][1]})
        conn.commit()
        run = store.start_run(conn, mode="pilot", code_commit="t", selection="t", decisions_planned=3)
        store.write_batch(conn, run, [store.build_rows(i, c, f"c{i}", t) for i, (c, t) in texts.items()])
        conn.commit()
        conn.exec_driver_sql(re.sub(r"--.*", "", (root / "citation_schema.sql").read_text(encoding="utf-8")))
        conn.commit()
        recs = [cs.read_decision(i, c, f"c{i}", "2020-01-01", "en", t) for i, (c, t) in texts.items()]
        tally = cs.Tally()
        for r in recs:
            tally.add(r)
        res = cs.resolve(conn, recs)
        conn.rollback()
        with conn.begin():
            crun = cs.insert_run_and_rows(conn, recs, res, tally, code_commit="t", source="s", scope="FC,FCA,SCC", note=None, reader_version="v",
                                          reader_sha="x", chunker_version="c", decisions_planned=3, citations_planned=tally.rows)["run_id"]
        conn.exec_driver_sql(re.sub(r"--.*", "", (root / "citation_resolve_schema.sql").read_text(encoding="utf-8")))
        conn.commit()

    def run_script(mod, *argv) -> int:
        monkeypatch.setattr("sys.argv", ["x", "--database-url", url, *argv])
        return mod.main()

    assert run_script(resolve_script, "--step", "plan", "--citation-run", str(crun), "--plan-out", str(tmp_path / "rplan.jsonl.gz")) == 0
    plan = list(rs.read_plan(tmp_path / "rplan.jsonl.gz"))
    t = rs.Tally()
    for r in plan:
        t.add(r)
    p_sha, p_fp = rs.file_sha256(tmp_path / "rplan.jsonl.gz"), rs.plan_fingerprint(tmp_path / "rplan.jsonl.gz")
    assert run_script(resolve_script, "--step", "apply", "--citation-run", str(crun), "--code-commit", "t", "--plan-file", str(tmp_path / "rplan.jsonl.gz"),
                      "--expect-plan-sha256", p_sha, "--expect-fingerprint", p_fp, "--expect-parts", str(t.parts), "--expect-resolved", str(t.resolved),
                      "--undo-file", str(tmp_path / "ru.txt")) == 0
    with engine.connect() as conn:
        rrun = conn.execute(text("SELECT max(resolve_run_id) FROM ingest_v2.citation_resolve_runs")).scalar_one()

    # export (read only)
    cites, targets = tmp_path / "cites.jsonl.gz", tmp_path / "targets.jsonl.gz"
    assert run_script(pin_script, "--step", "export", "--resolve-run", str(rrun), "--cites-out", str(cites), "--targets-out", str(targets)) == 0
    exported = list(cs.read_plan(cites))
    assert exported and all(e["pinpoint"] for e in exported)
    tg = {r["case_id"]: r for r in cs.read_plan(targets)}
    assert tg[1]["numbering"] == "bracket" and [3, 2] in tg[1]["pairs"]

    # sample (read only): citing text and the cited paragraphs' stored text for chosen resolution ids
    ids = tmp_path / "ids.txt"
    ids.write_text("\n".join(str(e["resolution_id"]) for e in exported))
    sample = tmp_path / "sample.jsonl.gz"
    assert run_script(pin_script, "--step", "sample", "--resolve-run", str(rrun), "--ids-file", str(ids), "--sample-out", str(sample)) == 0
    got = list(cs.read_plan(sample))
    assert len(got) == len(exported) and any("Third." in p["text"] for g in got for p in g["cited_paragraphs"]) and all(g["context"] for g in got)

    # create: dry run changes nothing, wrong hash refused, right hash creates one empty table, second create refused
    sql_sha = hashlib.sha256((root / "citation_pinpoint_schema.sql").read_bytes()).hexdigest()
    assert run_script(pin_script, "--step", "create") == 0
    with engine.connect() as conn:
        assert not ps.table_exists(conn)
    assert run_script(pin_script, "--step", "create", "--apply", "--expect-sha256", "0" * 64) == 2
    assert run_script(pin_script, "--step", "create", "--apply", "--expect-sha256", sql_sha) == 0
    assert run_script(pin_script, "--step", "create", "--apply", "--expect-sha256", sql_sha) == 2

    # plan (offline), then apply with wrong approvals refused, the right one written, a second apply of the same plan goes to a new run
    pplan = tmp_path / "pplan.jsonl.gz"
    assert run_script(pin_script, "--step", "plan", "--cites-file", str(cites), "--targets-file", str(targets), "--plan-out", str(pplan), "--dry-run-file", str(tmp_path / "d.txt")) == 0
    records = list(cs.read_plan(pplan))
    statuses = {r["raw"]: r["status"] for r in records}
    assert statuses.get("at para 3") == "ok"
    assert statuses.get("at para 99 and at paras 1-2") == "partly_missing"   # paragraph 99 does not exist, 1 and 2 do
    sha, fp = ps.file_sha256(pplan), ps.plan_fingerprint(pplan)
    common = ["--step", "apply", "--resolve-run", str(rrun), "--code-commit", "t", "--plan-file", str(pplan), "--expect-plan-sha256", sha,
              "--expect-fingerprint", fp, "--undo-file", str(tmp_path / "undo.txt")]
    assert run_script(pin_script, *common, "--expect-rows", str(len(records) + 1)) == 2
    bad = list(common)
    bad[bad.index(sha)] = "0" * 64
    assert run_script(pin_script, *bad, "--expect-rows", str(len(records))) == 2
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citation_pinpoints")).scalar_one() == 0
    assert run_script(pin_script, *common, "--expect-rows", str(len(records))) == 0
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citation_pinpoints WHERE pin_run_id = 1")).scalar_one() == len(records)
        assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citation_resolutions")).scalar_one() == t.parts   # resolutions untouched
        row = conn.execute(text("SELECT indexes, found, status FROM ingest_v2.case_citation_pinpoints WHERE raw = 'at para 3'")).one()
        assert row.status == "ok" and row.found == [3] and row.indexes == [2]
    # a pin run that is not run 1 does not collide, and undo removes only the chosen run
    assert run_script(pin_script, *common, "--expect-rows", str(len(records))) == 0
    assert run_script(pin_script, "--step", "undo", "--pin-run", "2") == 0
    assert run_script(pin_script, "--step", "undo", "--pin-run", "2", "--apply", "--expect-rows", str(len(records) + 1)) == 2
    assert run_script(pin_script, "--step", "undo", "--pin-run", "2", "--apply", "--expect-rows", str(len(records))) == 0
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citation_pinpoints")).scalar_one() == len(records)
        assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citation_resolutions")).scalar_one() == t.parts
