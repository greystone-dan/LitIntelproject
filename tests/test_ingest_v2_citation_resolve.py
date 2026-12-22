"""Citation resolver: pure functions on made-up decisions (no database)."""

import re
from types import SimpleNamespace

import pytest

from backend.ingest_v2 import citation_resolve as cr, citation_resolve_store as rs

LIB = cr.build_library([
    dict(id=1, court="SCC", citation="2019 SCC 65", secondary_citation="[2019] 4 SCR 653", title="Canada (Minister of Citizenship and Immigration) v. Vavilov", date="2019-12-19"),
    dict(id=2, court="SCC", citation="2009 SCC 32", secondary_citation="[2009] 2 SCR 353", title="R. v. Grant", date="2009-07-17"),
    dict(id=3, court="FC", citation="2006 FC 217", secondary_citation=None, title="Boutique Jacob Inc. v. Pantainer Limited", date="2006-03-01"),
    dict(id=4, court="FCA", citation="2006 FCA 144", secondary_citation=None, title="Moresby Explorers Ltd. v. Canada (Attorney General)", date="2006-06-01"),
    dict(id=5, court="FC", citation="2001 FCT 780", secondary_citation=None, title="Moresby Explorers Ltd. v. Canada (Attorney General)", date="2001-09-01"),
    dict(id=6, court="SCC", citation="1984 CanLII 33 (SCC)", secondary_citation="[1984] 2 SCR 145", title="Hunter v. Southam Inc.", date="1984-09-17"),
    dict(id=7, court="FC", citation="2010 FC 9", secondary_citation=None, title="Same Name v. Canada", date="2010-02-01"),
    dict(id=8, court="FC", citation="2011 FC 9", secondary_citation=None, title="Same Name v. Canada", date="2011-02-01"),
    dict(id=10, court="FC", citation="2030 FC 1", secondary_citation=None, title="Future v. Canada", date="2030-01-01"),
    dict(id=11, court="SCC", citation="1990 CanLII 1 (SCC)", secondary_citation="[1990] 3 SCR 979", title="R. v. Scott", date="1990-12-13"),
    dict(id=9, court="RPD", citation="TA9-00001", secondary_citation=None, title="Out of scope"),
])


def row(seq, kind, text, ids="", norm=None, name=None):
    return dict(row_seq=seq, kind=kind, citation_text=text, normalized=norm or text, identifiers=[i for i in ids.split("|") if i], case_name=name)


def one(rows, source=100, date=None):
    return {(p["row_seq"], p["part_seq"]): p for p in cr.resolve_decision(rows, source, LIB, date)}


def test_neutral_and_reporter_and_fct_alias():
    out = one([
        row(0, "case", "Vavilov, 2019 SCC 65", "2019 SCC 65", name="Canada v. Vavilov"),
        row(1, "case", "Hunter v. Southam Inc., [1984] 2 S.C.R. 145", "1984 2 SCR 145|2 SCR 145", name="Hunter v. Southam Inc."),
        row(2, "case", "Moresby Explorers Ltd. v. Canada, 2001 FCT 780", "2001 FCT 780|2001 FC 780", name="Moresby Explorers Ltd. v. Canada"),
    ])
    assert (out[0, 0]["target_case_id"], out[0, 0]["rung"]) == (1, "neutral")
    assert (out[1, 0]["target_case_id"], out[1, 0]["rung"]) == (6, "reporter")
    assert out[2, 0]["target_case_id"] == 5


def test_reasons_are_stated_apart():
    out = one([
        row(0, "case", "X v. Y, 2015 ONCA 538", "2015 ONCA 538|111 OR3D 481"),
        row(1, "case", "A v. B, (1999) 3 C.P.R. (4th) 1", "1999 3 CPR4TH 1|3 CPR4TH 1"),
        row(2, "case", "C v. D, 2018 FCA 999", "2018 FCA 999"),
        row(3, "case", "E v. F, 1990 FCA 5", "1990 FCA 5"),
        row(4, "case", "Vavilov, 2019 SCC 65", "2019 SCC 65"),
        row(5, "case_name", "Smith v. Canada", "", name="Smith v. Canada"),
    ], source=1)
    # 0.8.0: a full citation with a parsed key outside the library carries a coverage-gap label instead
    assert out[0, 0]["reason"] == "gap_other_court"
    assert out[1, 0]["reason"] == "gap_other_court"
    assert out[2, 0]["reason"] == "gap_in_scope_not_held"
    assert out[3, 0]["reason"] == "gap_pre2001_fc_fca"
    assert out[4, 0]["reason"] == "not_a_citation"
    assert out[5, 0]["reason"] == "no_key_name_only"


def test_fix1_cited_decision_dated_after_the_citing_one_is_refused():
    out = one([row(0, "case", "Future v. Canada", "2030 FC 1", name="Future v. Canada")], date="2020-01-01")
    assert out[0, 0]["target_case_id"] is None and out[0, 0]["reason"] == "target_dated_after_citing" and out[0, 0]["candidate_case_id"] == 10
    ok = one([row(0, "case", "Future v. Canada", "2030 FC 1", name="Future v. Canada")], date="2031-01-01")
    assert ok[0, 0]["target_case_id"] == 10
    printed = one([row(0, "case", "Future v. Canada, 2030 FC 1", "2030 FC 1", name="Future v. Canada")], date="2020-01-01")
    assert printed[0, 0]["target_case_id"] == 10   # the row prints the target's own citation: the library date is the doubtful part


def test_fix1_name_match_is_refused_when_another_courts_neutral_cite_is_printed():
    out = one([row(0, "case", "R. v. Scott, 2015 ONCA 7", "2015 ONCA 7", name="R. v. Scott")])
    assert out[0, 0]["target_case_id"] is None and out[0, 0]["reason"] == "gap_other_court"


def test_fix3_name_must_fit_the_title():
    good = one([row(0, "case", "Boutique Jacob Inc. v. Pantainer Limited, 2006 FC 217", "2006 FC 217", name="Boutique Jacob Inc. v. Pantainer Limited")])
    assert good[0, 0]["target_case_id"] == 3 and good[0, 0]["name_check"] == "match"
    bad = one([row(0, "case", "Totally Different v. Name", "2006 FC 217", name="Totally Different v. Name")])   # key alone, no printed cite
    assert bad[0, 0]["target_case_id"] is None and bad[0, 0]["reason"] == "name_differs_from_title" and bad[0, 0]["candidate_case_id"] == 3


def test_fix3_short_form_takes_its_anchor_and_a_spliced_anchor_is_refused():
    out = one([
        row(0, "case", "Boutique Jacob Inc. v. Pantainer Limited, 2006 FC 217", "2006 FC 217", name="Boutique Jacob Inc. v. Pantainer Limited"),
        row(1, "case_short", "Boutique Jacob, supra", "2006 FC 217", norm="Boutique Jacob Inc. v. Pantainer Limited, 2006 FC 217"),
        row(2, "case_short", "Hunter", "2009 SCC 32", norm="Hunter v. Southam Inc., 2009 SCC 32"),   # name spliced onto another case's cite
        row(3, "case_short", "(see Grant, at para. 22)", "2009 SCC 32"),
        row(4, "case_short", "Queen, above", "2009 SCC 32"),
    ])
    assert (out[1, 0]["target_case_id"], out[1, 0]["rung"]) == (3, "neutral")
    assert out[2, 0]["reason"] == "name_differs_from_title" and out[2, 0]["candidate_case_id"] == 2 and out[2, 0]["target_case_id"] is None
    assert out[3, 0]["target_case_id"] == 2
    assert out[4, 0]["reason"] == "short_form_generic_name"


def test_fix3_court_label_and_acronym_in_short_forms():
    out = one([row(0, "case_short", "Moresby FCA", "2006 FCA 144"), row(1, "case_short", "Moresby FC", "2006 FCA 144")])
    assert out[0, 0]["target_case_id"] == 4
    assert out[1, 0]["target_case_id"] is None   # label says FC, anchor is FCA


def test_fix5_short_form_fitting_two_different_full_citations_is_not_linked():
    out = one([
        row(0, "case", "Moresby Explorers Ltd. v. Canada, 2006 FCA 144", "2006 FCA 144", name="Moresby Explorers Ltd. v. Canada"),
        row(1, "case", "Moresby Explorers Ltd. v. Canada, 2001 FCT 780", "2001 FCT 780", name="Moresby Explorers Ltd. v. Canada"),
        row(2, "case_short", "Moresby", "2001 FCT 780", norm="Moresby Explorers Ltd. v. Canada, 2001 FCT 780"),
    ])
    assert out[2, 0]["target_case_id"] is None and out[2, 0]["reason"] == "short_form_competing_names"
    assert out[2, 0]["candidate_case_id"] == 5 and out[2, 0]["competing"] == 1
    alone = one([
        row(0, "case", "Moresby Explorers Ltd. v. Canada, 2001 FCT 780", "2001 FCT 780", name="Moresby Explorers Ltd. v. Canada"),
        row(1, "case_short", "Moresby", "2001 FCT 780", norm="Moresby Explorers Ltd. v. Canada, 2001 FCT 780"),
    ])
    assert alone[1, 0]["target_case_id"] == 5   # one case of that name: still linked


def test_fix4_bare_name_joins_the_one_full_citation_with_those_words():
    out = one([
        row(0, "case", "R. v. Grant, 2009 SCC 32", "2009 SCC 32", name="R. v. Grant"),
        row(1, "case_short", "Grant, supra"),
        row(2, "case_name", "Grant v. Nobody"),
        row(3, "case_name", "Unrelated v. Person"),
    ])
    assert (out[1, 0]["target_case_id"], out[1, 0]["rung"]) == (2, "name_group")
    assert out[1, 0]["anchor_row_seq"] == 0
    assert out[3, 0]["reason"] == "no_key_name_only"


def test_fix4_name_fitting_two_different_citations_is_not_linked():
    out = one([
        row(0, "case", "Same Name v. Canada, 2010 FC 9", "2010 FC 9", name="Same Name v. Canada"),
        row(1, "case", "Same Name v. Canada, 2011 FC 9", "2011 FC 9", name="Same Name v. Canada"),
        row(2, "case_name", "Same Name v. Canada"),
    ])
    assert out[2, 0]["reason"] == "short_form_ambiguous"


def test_short_form_whose_anchor_is_outside_the_three_courts_keeps_that_reason():
    out = one([row(0, "case", "R. v. Grant, 2009 SCC 32", "2009 SCC 32", name="R. v. Grant"), row(1, "case_short", "Grant", "2015 ONCA 538")])
    assert out[1, 0]["reason"] == "other_court_neutral"


def test_out_of_scope_courts_are_never_targets():
    assert 9 not in LIB["info"]


def test_every_row_gets_a_part_and_outcomes_are_consistent():
    rows = [row(i, "case", f"A v. B, 20{10 + i} FC {i}", f"20{10 + i} FC {i}") for i in range(5)] + [row(5, "neutral", "[1999] 2 F.C. 138", "1999 2 FC 138")]
    parts = cr.resolve_decision(rows, 1, LIB)
    assert {p["row_seq"] for p in parts} == set(range(6))
    for p in parts:
        assert (p["target_case_id"] is not None) == (p["rung"] is not None) == (p["reason"] is None)
        assert p["reason"] is None or p["reason"] in cr.REASONS


def test_plan_one_maps_rows_to_cite_ids_and_leaves_other_kinds_alone():
    db = [SimpleNamespace(cite_id=500 + i, row_seq=i, kind=k, citation_text=t, normalized=t, identifiers=ids, case_name=None, offset_start=10 * i, offset_end=10 * i + 5, confidence=0.9, flags=[])
          for i, (k, t, ids) in enumerate([("case", "Vavilov, 2019 SCC 65", ["2019 SCC 65"]), ("other", "something", []), ("case_short", "Vavilov at para 5", ["2019 SCC 65"])])]
    rec = rs.plan_one(100, db, LIB)
    assert rec["rows_not_resolved_kind"] == 1
    assert [(p["cite_id"], p["target_case_id"]) for p in rec["parts"]] == [(500, 1), (502, 1)]
    t = rs.Tally()
    t.add(rec)
    assert t.counts()["resolved"] == 2


def test_schema_file_matches_the_store():
    from pathlib import Path
    sql = (Path(__file__).resolve().parents[1] / "backend/ingest_v2/citation_resolve_schema.sql").read_text(encoding="utf-8")
    for table in rs.TABLES:
        assert f"CREATE TABLE ingest_v2.{table}" in sql
    for col in ("candidate_case_id", "anchor_cite_id", "merged_row", "competing", "matched_key", "name_check", "rung", "reason"):
        assert col in sql
    for forbidden in ("ALTER TABLE", "DROP ", "DELETE", "UPDATE ", "INSERT "):
        assert forbidden not in sql.split("CREATE TABLE", 1)[1]


def _throwaway_url_or_skip(url):
    """These tests DROP SCHEMA ingest_v2 (and a stand-in public.cases): run only on a database whose name says it is a throwaway."""
    from sqlalchemy.engine import make_url

    name = (make_url(url).database or "").lower()
    if "caselibrary" in name or not ("test" in name or "throwaway" in name):
        pytest.skip(f"INGEST_V2_TEST_DATABASE_URL names database {name!r}: only a database whose name contains 'test' or 'throwaway' (never caselibrary) is used")
    return url


# ---- throwaway Postgres: create, plan, apply, second apply refused, wrong-count undo refused, clean undo ----------------

def _load_script():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "ingest_v2_citation_resolve.py"
    spec = importlib.util.spec_from_file_location("ingest_v2_citation_resolve_script", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_create_plan_apply_refusals_and_undo_on_a_throwaway_database(tmp_path, monkeypatch):
    import os

    import pytest

    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    _throwaway_url_or_skip(url)
    import hashlib
    import re
    from pathlib import Path

    from sqlalchemy import create_engine, text

    from backend.ingest_v2 import citation_store as cs, store

    root = Path(__file__).resolve().parents[1] / "backend" / "ingest_v2"
    texts = {
        10: ("FC", "Smith v. Canada\nREASONS\n[1] Relies on Canada (Minister of Citizenship and Immigration) v. Vavilov, 2019 SCC 65, [2019] 4 SCR 653 at para 85.\n"
                   "[2] See also Dunsmuir v. New Brunswick, 2008 SCC 9 and Vavilov applies. Also Zhang v. Canada, 2015 FC 100.\n"),
        11: ("FC", "Wang v. Canada\nREASONS\n[1] See Dunsmuir v. New Brunswick, 2008 SCC 9 and Nobody v. Else, 2015 ONCA 538.\n"),
    }
    engine = create_engine(url)
    script = _load_script()
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS public.cases"))
        conn.execute(text((root / "schema.sql").read_text(encoding="utf-8")))
        conn.execute(text("CREATE TABLE public.cases (id bigint PRIMARY KEY, court text, citation text, secondary_citation text, title text, date date, docket_number text, full_text text)"))
        for i, c, cit, title, d in [(1, "SCC", "2019 SCC 65", "Canada (Minister of Citizenship and Immigration) v. Vavilov", "2019-12-19"),
                                    (2, "SCC", "2008 SCC 9", "Dunsmuir v. New Brunswick", "2008-03-07"), (3, "FC", "2015 FC 100", "Zhang v. Canada", "2015-02-01"),
                                    (10, "FC", "2020 FC 10", "Smith v. Canada", "2020-01-01"), (11, "FC", "2020 FC 11", "Wang v. Canada", "2020-01-02")]:
            conn.execute(text("INSERT INTO public.cases VALUES (:i, :c, :cit, NULL, :t, :d, NULL, :ft)"),
                         {"i": i, "c": c, "cit": cit, "t": title, "d": d, "ft": texts.get(i, (c, title))[1]})
        conn.commit()
        run = store.start_run(conn, mode="pilot", code_commit="t", selection="t", decisions_planned=2)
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
                                          reader_sha="x", chunker_version="c", decisions_planned=2, citations_planned=tally.rows)["run_id"]
        stored = cs.run_counts(conn, crun)["case_citations"]

    def main(*argv) -> int:
        monkeypatch.setattr("sys.argv", ["x", "--database-url", url, *argv])
        return script.main()

    try:
        # create: dry run changes nothing, a wrong hash is refused, the right one creates two empty tables
        schema_sha = hashlib.sha256((root / "citation_resolve_schema.sql").read_bytes()).hexdigest()
        assert main("--step", "create") == 0
        with engine.connect() as conn:
            from backend.ingest_v2 import citation_resolve_store as rs
            assert rs.tables_exist(conn) == []
        assert main("--step", "create", "--apply", "--expect-sha256", "0" * 64) == 2
        assert main("--step", "create", "--apply", "--expect-sha256", schema_sha) == 0
        assert main("--step", "create", "--apply", "--expect-sha256", schema_sha) == 2   # already there
        # plan
        plan = tmp_path / "plan.jsonl.gz"
        assert main("--step", "plan", "--citation-run", str(crun), "--plan-out", str(plan), "--dry-run-file", str(tmp_path / "out.txt")) == 0
        records = list(rs.read_plan(plan))
        t = rs.Tally()
        for r in records:
            t.add(r)
        assert t.parts + t.skipped_kinds == stored, (t.parts, t.skipped_kinds, stored)
        assert t.by_rung.get("neutral", 0) >= 3 and t.by_reason.get("gap_other_court") == 1
        sha, fp = rs.file_sha256(plan), rs.plan_fingerprint(plan)
        common = ["--step", "apply", "--citation-run", str(crun), "--code-commit", "t", "--plan-file", str(plan), "--expect-plan-sha256", sha,
                  "--expect-fingerprint", fp, "--expect-resolved", str(t.resolved), "--undo-file", str(tmp_path / "undo.txt")]
        # apply with a wrong predicted count or a wrong hash is refused and writes nothing
        assert main(*common, "--expect-parts", str(t.parts + 1)) == 2
        bad_hash = list(common)
        bad_hash[bad_hash.index(sha)] = "0" * 64
        assert main(*bad_hash, "--expect-parts", str(t.parts)) == 2
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citation_resolutions")).scalar_one() == 0
        # the real apply, then the same plan again is refused
        assert main(*common, "--expect-parts", str(t.parts)) == 0
        assert main(*common, "--expect-parts", str(t.parts)) == 2
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citation_resolutions")).scalar_one() == t.parts
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citation_resolutions WHERE resolution='resolved'")).scalar_one() == t.resolved
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citations")).scalar_one() == stored   # extraction untouched
            run_id = conn.execute(text("SELECT resolve_run_id FROM ingest_v2.citation_resolve_runs WHERE state = 'finished'")).scalar_one()
        # undo: dry run deletes nothing, a wrong count is refused, the right count removes exactly the run's rows
        assert main("--step", "undo", "--resolve-run", str(run_id)) == 0
        assert main("--step", "undo", "--resolve-run", str(run_id), "--apply", "--expect-rows", str(t.parts + 1)) == 2
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citation_resolutions")).scalar_one() == t.parts
        assert main("--step", "undo", "--resolve-run", str(run_id), "--apply", "--expect-rows", str(t.parts)) == 0
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citation_resolutions")).scalar_one() == 0
            assert conn.execute(text("SELECT state FROM ingest_v2.citation_resolve_runs WHERE resolve_run_id = :r"), {"r": run_id}).scalar_one() == "undone"
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.case_citations")).scalar_one() == stored
        assert main("--step", "undo", "--resolve-run", str(run_id), "--apply", "--expect-rows", "0") == 2   # already undone
    finally:
        with engine.connect() as conn:
            conn.rollback()
            conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
            conn.execute(text("DROP TABLE IF EXISTS public.cases"))
            conn.commit()
        engine.dispose()


def test_v040_self_reference_is_reported_as_not_a_citation():
    out = one([row(0, "case", "R. v. Grant, 2009 SCC 32", "2009 SCC 32", name="R. v. Grant")], source=2)
    assert out[0, 0]["target_case_id"] is None and out[0, 0]["reason"] == "not_a_citation"


def test_v040_row_restating_the_decisions_own_title_is_not_a_citation():
    parts = cr.resolve_decision([row(0, "case_name", "Hunter v. Southam Inc.", name="Hunter v. Southam Inc.")], 6, LIB, None, "Hunter v. Southam Inc.")
    assert parts[0]["reason"] == "not_a_citation" and parts[0]["target_case_id"] is None
    other = cr.resolve_decision([row(0, "case_name", "Hunter v. Southam Inc.", name="Hunter v. Southam Inc.")], 100, LIB, None, "Another v. Case")
    assert other[0]["reason"] == "no_key_name_only"
    short = cr.resolve_decision([row(0, "case_short", "Hunter, supra")], 6, LIB, None, "Hunter v. Southam Inc.")
    assert short[0]["reason"] == "short_form_no_anchor"   # short forms are never relabelled by the title rule


def test_v050_full_citation_with_the_same_lead_party_is_released_when_the_name_differs():
    out = one([row(0, "case", "Boutique Jacob Inc. v. Other Respondent Ltd., 2006 FC 217", "2006 FC 217", name="Boutique Jacob Inc. v. Other Respondent Ltd.")])
    assert out[0, 0]["target_case_id"] == 3 and out[0, 0]["name_check"] == "differs_released"


def test_v050_different_lead_party_or_no_printed_key_stays_held():
    other = one([row(0, "case", "Totally Different v. Name, 2006 FC 217", "2006 FC 217", name="Totally Different v. Name")])
    assert other[0, 0]["target_case_id"] is None and other[0, 0]["reason"] == "name_differs_from_title"
    nokey = one([row(0, "case", "Boutique Jacob Inc. v. Other Respondent Ltd.", "2006 FC 217", name="Boutique Jacob Inc. v. Other Respondent Ltd.")])
    assert nokey[0, 0]["target_case_id"] is None and nokey[0, 0]["reason"] == "name_differs_from_title"


def test_v060_one_letter_slip_and_swapped_parties_release_when_the_key_is_printed():
    slip = one([row(0, "case", "Boutiqe Jacob Inc. v. Other Ltd., 2006 FC 217", "2006 FC 217", name="Boutiqe Jacob Inc. v. Other Ltd.")])
    assert slip[0, 0]["target_case_id"] == 3 and slip[0, 0]["name_check"] == "differs_released"
    swapped = one([row(0, "case", "Pantainer Limited v. Boutique Jacob Inc., 2006 FC 217", "2006 FC 217", name="Pantainer Limited v. Boutique Jacob Inc.")])
    assert swapped[0, 0]["target_case_id"] == 3
    assert cr._lead_slip("Zhan v. Canada", "Zhang v. Canada") is False   # four-letter words are too short for the slip rule
    assert cr._lead_slip("Castañeda v. Canada", "Castrañeda v. Canada")


def test_v060_parallel_list_links_a_reporter_number_only_row_when_the_name_fits():
    lib = dict(LIB, forms={"2006 1 FCR 100": 3})
    ok = {(p["row_seq"], p["part_seq"]): p for p in cr.resolve_decision(
        [row(0, "case", "Boutiqe Jacob Inc. v. Pantainer Limited, [2006] 1 FCR 100", "2006 1 FCR 100|1 FCR 100", name="Boutiqe Jacob Inc. v. Pantainer Limited")], 100, lib)}
    assert ok[0, 0]["target_case_id"] == 3 and ok[0, 0]["name_check"] == "parallel_form" and ok[0, 0]["rung"] == "reporter"
    wrong_name = {(p["row_seq"], p["part_seq"]): p for p in cr.resolve_decision(
        [row(0, "case", "Totally Different v. Name, [2006] 1 FCR 100", "2006 1 FCR 100", name="Totally Different v. Name")], 100, lib)}
    assert wrong_name[0, 0]["target_case_id"] is None
    own = {(p["row_seq"], p["part_seq"]): p for p in cr.resolve_decision(
        [row(0, "case", "Boutiqe Jacob Inc. v. Pantainer Limited, [2006] 1 FCR 100", "2006 1 FCR 100", name="Boutiqe Jacob Inc. v. Pantainer Limited")], 3, lib)}
    assert own[0, 0]["target_case_id"] is None   # never a link to the decision being read


def test_v060_forms_file_loads():
    forms = cr.load_forms()
    assert len(forms) > 15000 and forms["2004 2 FCR 459"][0] == forms["2003 FCJ 1925"][0]      # both are Merck v. Apotex, 2003 FCA 488
    assert not [k for k in forms if re.fullmatch(r"\d+ (?:FC|FCR|SCR|WWR|AC|DLR|CNLR) \d+", k)]     # a yearly volume without its year


def _lib_with_second_hunter():
    return cr.build_library(list(LIB["info"].values()) + [dict(id=20, court="FC", citation="2015 FC 77", secondary_citation=None, title="Hunter Brothers Ltd. v. Other Corp.", date="2015-01-01")])


def _by_seq(parts):
    return {(p["row_seq"], p["part_seq"]): p for p in parts}


def test_v070_short_form_keeps_its_link_when_its_candidate_is_the_first_and_only_earlier_fit():
    lib = _lib_with_second_hunter()
    rows = [
        row(0, "case", "Hunter v. Southam Inc., [1984] 2 SCR 145", "1984 2 SCR 145", name="Hunter v. Southam Inc."),
        row(1, "case_short", "Hunter, supra, at para 5", "1984 2 SCR 145", norm="Hunter v. Southam Inc., [1984] 2 SCR 145"),
        row(2, "case", "Hunter Brothers Ltd. v. Other Corp., 2015 FC 77", "2015 FC 77", name="Hunter Brothers Ltd. v. Other Corp."),
    ]
    out = _by_seq(cr.resolve_decision(rows, 100, lib))
    assert out[1, 0]["target_case_id"] == 6 and out[1, 0]["competing"] == 1


def test_v070_rule_does_not_apply_without_a_marker_when_another_fit_comes_first_or_the_title_has_a_twin():
    lib = _lib_with_second_hunter()
    nomark = _by_seq(cr.resolve_decision([
        row(0, "case", "Hunter v. Southam Inc., [1984] 2 SCR 145", "1984 2 SCR 145", name="Hunter v. Southam Inc."),
        row(1, "case_short", "Hunter", "1984 2 SCR 145", norm="Hunter v. Southam Inc., [1984] 2 SCR 145"),
        row(2, "case", "Hunter Brothers Ltd. v. Other Corp., 2015 FC 77", "2015 FC 77", name="Hunter Brothers Ltd. v. Other Corp."),
    ], 100, lib))
    assert nomark[1, 0]["target_case_id"] is None and nomark[1, 0]["reason"] == "short_form_competing_names"
    both_before = _by_seq(cr.resolve_decision([
        row(0, "case", "Hunter v. Southam Inc., [1984] 2 SCR 145", "1984 2 SCR 145", name="Hunter v. Southam Inc."),
        row(1, "case", "Hunter Brothers Ltd. v. Other Corp., 2015 FC 77", "2015 FC 77", name="Hunter Brothers Ltd. v. Other Corp."),
        row(2, "case_short", "Hunter, supra, at para 5", "1984 2 SCR 145", norm="Hunter v. Southam Inc., [1984] 2 SCR 145"),
    ], 100, lib))
    assert both_before[2, 0]["target_case_id"] is None
    twin = _by_seq(cr.resolve_decision([
        row(0, "case", "Moresby Explorers Ltd. v. Canada, 2006 FCA 144", "2006 FCA 144", name="Moresby Explorers Ltd. v. Canada"),
        row(1, "case_short", "Moresby, supra, at para 5", "2001 FCT 780", norm="Moresby Explorers Ltd. v. Canada, 2001 FCT 780"),
        row(2, "case", "Moresby Explorers Ltd. v. Canada, 2001 FCT 780", "2001 FCT 780", name="Moresby Explorers Ltd. v. Canada"),
    ], 100, lib))
    assert twin[1, 0]["target_case_id"] is None


def test_v071_released_full_cite_counts_under_its_old_identity_for_a_short_form_without_a_marker():
    def rows(short):
        return [
            row(0, "case", "Boutique Jacob Inc. v. Pantainer Limited, 2006 FC 217", "2006 FC 217", name="Boutique Jacob Inc. v. Pantainer Limited"),
            row(1, "case", "Boutique Jacob Inc. v. Other Respondent Ltd., 2006 FC 217", "2006 FC 217", name="Boutique Jacob Inc. v. Other Respondent Ltd."),
            row(2, "case_short", short, "2006 FC 217", norm="Boutique Jacob Inc. v. Pantainer Limited, 2006 FC 217"),
        ]
    out = _by_seq(cr.resolve_decision(rows("Boutique"), 100, LIB))
    assert out[1, 0]["name_check"] == "differs_released" and out[1, 0]["target_case_id"] == 3
    assert out[2, 0]["target_case_id"] is None and out[2, 0]["reason"] == "short_form_competing_names"
    marked = _by_seq(cr.resolve_decision(rows("Boutique, supra, at para 5"), 100, LIB))
    assert marked[2, 0]["target_case_id"] == 3


def test_v080_gap_labels_only_for_full_citations_with_a_parsed_key_and_never_for_a_possible_miss():
    g = cr.gap_label
    assert g("other_court_neutral", "case", "Smith v. Jones, 2015 ONCA 538", ["2015 ONCA 538"]) == "gap_other_court"
    assert g("other_court_neutral", "case", "X (CA IRB), 2015 ONCA 538", ["2015 ONCA 538"]) == "gap_irb_tribunal"
    assert g("other_reporter", "case", "Re X, [1993] F.C.J. No. 5 (F.C.A.)", ["1993 FCJ 5"]) == "gap_pre2001_fc_fca"
    assert g("other_reporter", "case", "Re X, [2005] F.C.J. No. 5", ["2005 FCJ 5"]) is None      # post-2000 federal number: the library may hold it
    assert g("other_reporter", "case_short", "Smith, supra", ["2015 ONCA 538"]) is None            # a short form is not verified real
    assert g("other_reporter", "case", "Smith", []) is None
    assert g("no_key_name_only", "case", "Smith v. Jones, 2015 ONCA 538", ["2015 ONCA 538"]) is None


def test_v090_own_title_header_caption_and_party_word_have_their_own_reasons():
    title = "Gao v. Canada (Minister of Citizenship and Immigration)"
    own = cr.resolve_decision([row(0, "case_name", "Gao v. Canada", name="Gao v. Canada")], 100, LIB, None, title)
    assert own[0]["reason"] == "own_title"
    swapped = cr.resolve_decision([row(0, "case_name", "Canada v. Gao", name="Canada v. Gao")], 100, LIB, None, title)
    assert swapped[0]["reason"] == "no_key_name_only"           # a reversed name may be another case
    lib = dict(LIB, info={**LIB["info"], 100: dict(id=100, court="FC", title="X v. Y")})
    cap = row(0, "case_name", "Smith v. Jones", name="Smith v. Jones")
    cap["flags"] = ["outside_paragraphs"]
    cap["offset_start"] = 5
    later = row(1, "case", "Other v. Case, 2015 FC 77", "2015 FC 77", name="Other v. Case")
    later["offset_start"] = 500
    assert cr.resolve_decision([cap, later], 100, lib, None, "X v. Y")[0]["reason"] == "header_caption"
    cap2 = dict(cap, offset_start=900)                               # after the first numbered paragraph: footnote zone, not a caption
    assert cr.resolve_decision([cap2, later], 100, lib, None, "X v. Y")[0]["reason"] == "no_key_name_only"
    lib2 = dict(LIB, info={**LIB["info"], 100: dict(id=100, court="SCC", title="X v. Y")})
    assert cr.resolve_decision([cap, later], 100, lib2, None, "X v. Y")[0]["reason"] == "no_key_name_only"   # SCC headnote lists are real
    digits = row(1, "case_short", "Gao 2004", name=None)
    assert cr.resolve_decision([digits], 100, LIB, None, title)[0]["reason"] not in ("own_title", "party_word", "header_caption")


def test_v090_party_word_only_when_no_candidate_and_competing_names_branch_is_unchanged():
    party = cr.resolve_decision([row(0, "case_short", "Gao")], 100, LIB, None, "Gao v. Canada (Minister)")
    assert party[0]["reason"] == "party_word"
    marked = cr.resolve_decision([row(0, "case_short", "Gao, supra, at para 5")], 100, LIB, None, "Gao v. Canada (Minister)")
    assert marked[0]["reason"] != "party_word"
    rows = [
        row(0, "case", "Hunter v. Southam Inc., [1984] 2 SCR 145", "1984 2 SCR 145", name="Hunter v. Southam Inc."),
        row(1, "case", "Hunter Brothers Ltd. v. Other Corp., 2015 FC 77", "2015 FC 77", name="Hunter Brothers Ltd. v. Other Corp."),
        row(2, "case_short", "Hunter", "1984 2 SCR 145", norm="Hunter v. Southam Inc., [1984] 2 SCR 145"),
    ]
    out = _by_seq(cr.resolve_decision(rows, 100, _lib_with_second_hunter(), None, "Hunter v. Another"))
    assert out[2, 0]["reason"] == "short_form_competing_names"     # a competing-names row is never relabelled as a party word


def _vavilov_lib():
    return cr.build_library(list(LIB["info"].values()) + [
        dict(id=21, court="FCA", citation="2017 FCA 132", secondary_citation=None, title="Vavilov v. Canada (Minister of Citizenship and Immigration)", date="2017-06-01")])


def _vavilov_rows(short_text, context=None, pos=None, full_cites=True):
    rows = []
    if full_cites:
        rows += [row(0, "case", "Vavilov v. Canada, 2017 FCA 132", "2017 FCA 132", name="Vavilov v. Canada"),
                 row(1, "case", "Canada v. Vavilov, 2019 SCC 65", "2019 SCC 65", name="Canada v. Vavilov")]
    short = row(len(rows), "case_short", short_text, "2017 FCA 132" if full_cites else "", norm="Vavilov v. Canada, 2017 FCA 132" if full_cites else short_text)
    short["context"], short["context_pos"] = context, pos
    return rows + [short]


def _run_vavilov(rows, title=None, source=100, lib=None, date="2021-03-01"):
    return {(p["row_seq"], p["part_seq"]): p for p in cr.resolve_decision(rows, source, lib or _vavilov_lib(), date, title)}


def test_0_10_vavilov_short_form_goes_to_the_scc_decision():
    out = _run_vavilov(_vavilov_rows("Vavilov"))
    assert out[2, 0]["target_case_id"] == 1 and out[2, 0]["rung"] == "short_anchor" and out[2, 0]["name_check"] == "vavilov_scc"
    assert out[2, 0]["was_reason"] == "short_form_competing_names"
    # with no full citation at all in the decision it still means the SCC decision
    out = _run_vavilov(_vavilov_rows("Vavilov, at para 10", full_cites=False))
    assert out[0, 0]["target_case_id"] == 1 and out[0, 0]["was_reason"] == "short_form_no_anchor"


def test_0_10_vavilov_rule_leaves_other_stages_party_words_and_other_names_alone():
    assert _run_vavilov(_vavilov_rows("Vavilov FCA"))[2, 0]["target_case_id"] != 1
    sentence = _run_vavilov(_vavilov_rows("Vavilov", "The Federal Court of Appeal in Vavilov held otherwise. Next.", 27))
    assert sentence[2, 0]["reason"] == "short_form_competing_names"
    assert _run_vavilov(_vavilov_rows("Vavilov"), title="Vavilov v. Canada (Citizenship and Immigration)")[2, 0]["target_case_id"] != 1
    assert _run_vavilov(_vavilov_rows("Vavilov"), source=1)[2, 0]["target_case_id"] != 1
    assert _run_vavilov(_vavilov_rows("Moresby"))[2, 0]["name_check"] != "vavilov_scc"
    other = _run_vavilov(_vavilov_rows("Vavilov", "Before it. In Vavilov the Court set the standard. The Federal Court was not involved.", 16))
    assert other[2, 0]["target_case_id"] == 1


def test_0_10_vavilov_rule_needs_a_citing_decision_dated_after_the_scc_decision():
    older = _run_vavilov(_vavilov_rows("Vavilov"), date="2018-05-01")
    assert older[2, 0]["target_case_id"] != 1 and older[2, 0]["vavilov_date_refused"] is True
    assert _run_vavilov(_vavilov_rows("Vavilov"), date=None)[2, 0]["target_case_id"] != 1
    assert _run_vavilov(_vavilov_rows("Vavilov"), date="2019-12-19")[2, 0]["target_case_id"] == 1
    rec_tally = rs.Tally()
    rec_tally.add({"case_id": 100, "rows_not_resolved_kind": 0, "parts": [
        dict(cite_id=1, part_seq=0, target_case_id=None, rung=None, reason="short_form_competing_names", matched_key=None, name_check=None,
             candidate_case_id=21, anchor_cite_id=None, merged_row=False, competing=1, kind="case_short", vavilov_date_refused=True)]})
    assert rec_tally.vavilov_date_refused == 1


def test_0_10_plan_record_keeps_the_sentence_and_the_tally_counts_vavilov_links():
    lib = cr.build_library(list(_vavilov_lib()["info"].values()) + [dict(id=100, court="FC", citation="2022 FC 1", secondary_citation=None, title="Someone v. Canada", date="2022-01-01")])
    db_rows = []
    for i, r in enumerate(_vavilov_rows("Vavilov", "Before. In Vavilov the Court spoke. After.", 11)):
        db_rows.append(SimpleNamespace(cite_id=10 + i, row_seq=r["row_seq"], kind=r["kind"], citation_text=r["citation_text"], normalized=r["normalized"],
                                       identifiers=r["identifiers"], case_name=r["case_name"], offset_start=i * 100, offset_end=i * 100 + 5,
                                       confidence=1.0, flags=[], context=r.get("context"), context_pos=r.get("context_pos")))
    rec = rs.plan_one(100, db_rows, lib)
    flipped = [p for p in rec["parts"] if p["name_check"] == "vavilov_scc"]
    assert len(flipped) == 1 and "In Vavilov the Court spoke." in flipped[0]["sentence"] and flipped[0]["was_reason"] == "short_form_competing_names"
    tally = rs.Tally()
    tally.add(rec)
    assert tally.vavilov_counts() == {1: 1} and len(tally.vavilov_links()) == 1 and tally.flip_no_window == 0


# 0.11.0 chain rules: one case at different court levels, released by paragraph numbers that exist in only one decision
def _mason_lib(para_max=True):
    return cr.build_library(list(LIB["info"].values()) + [
        dict(id=30, court="FC", citation="2019 FC 1251", secondary_citation=None, title="Mason v. Canada (Citizenship and Immigration)", date="2019-10-02"),
        dict(id=31, court="SCC", citation="2023 SCC 21", secondary_citation=None, title="Mason v. Canada (Citizenship and Immigration)", date="2023-09-27"),
        dict(id=32, court="FCA", citation="2021 FCA 156", secondary_citation=None, title="Mason v. Canada (Citizenship and Immigration)", date="2021-06-01"),
    ], {30: 71, 31: 189, 32: 80} if para_max else None)


def _mason_rows(shorts):
    rows = [row(0, "case", "Mason v. Canada (Citizenship and Immigration), 2019 FC 1251", "2019 FC 1251", name="Mason v. Canada (Citizenship and Immigration)"),
            row(1, "case", "Mason v. Canada (Citizenship and Immigration), 2023 SCC 21", "2023 SCC 21", name="Mason v. Canada (Citizenship and Immigration)")]
    for i, text in enumerate(shorts):
        r = row(2 + i, "case_short", text, "2019 FC 1251", norm="Mason v. Canada (Citizenship and Immigration), 2019 FC 1251")
        r["offset_start"] = 1000 + 100 * i
        rows.append(r)
    return rows


def _run_mason(shorts, lib=None, date="2024-04-12", title="Weldemariam v. Canada"):
    return {p["row_seq"]: p for p in cr.resolve_decision(_mason_rows(shorts), 100, lib or _mason_lib(), date, title)}


def test_0_11_chain_pin_links_the_one_decision_that_has_the_paragraph():
    out = _run_mason(["Mason, above at para. 117"])
    assert out[2]["target_case_id"] == 31 and out[2]["name_check"] == "chain_pin" and out[2]["rung"] == "short_anchor"
    assert out[2]["was_reason"] == "short_form_competing_names"
    both = _run_mason(["Mason, above at para. 60"])                   # the paragraph exists in both decisions: nothing is proved
    assert both[2]["reason"] == "short_form_competing_names" and both[2]["target_case_id"] is None
    rows = _mason_rows(["Mason at para. 100"])
    rows.insert(2, row(9, "case", "Mason v. Canada (Citizenship and Immigration), 2021 FCA 156", "2021 FCA 156", name="Mason v. Canada (Citizenship and Immigration)"))
    for off, r in enumerate(rows):
        r["offset_start"] = 10 + off if r["kind"] != "case_short" else 1000
    lib3 = cr.build_library(list(_mason_lib()["info"].values()), {30: 71, 31: 189, 32: 150})
    three = {p["row_seq"]: p for p in cr.resolve_decision(rows, 100, lib3, "2024-04-12", "Weldemariam v. Canada")}
    assert three[2]["reason"] == "short_form_competing_names"         # three levels cited and paragraph 100 exists in two of them


def test_0_11_chain_rules_stay_off_without_paragraph_counts_stage_words_dates_and_other_titles():
    assert _run_mason(["Mason, above at para. 117"], lib=_mason_lib(para_max=False))[2]["reason"] == "short_form_competing_names"
    staged = _mason_rows(["Mason, above at para. 117"])
    staged[2]["context"], staged[2]["context_pos"] = "The Federal Court in Mason, above at para. 117 held otherwise.", 21
    out = {p["row_seq"]: p for p in cr.resolve_decision(staged, 100, _mason_lib(), "2024-04-12", "Weldemariam v. Canada")}
    assert out[2]["reason"] == "short_form_competing_names"             # the sentence names the court itself
    assert _run_mason(["Mason, above at para. 117"], date="2022-01-01")[2]["reason"] == "short_form_competing_names"   # older than the SCC decision
    assert _run_mason(["Mason, above at para. 117"], date=None)[2]["reason"] == "short_form_competing_names"
    other = cr.build_library(list(_mason_lib()["info"].values()) + [dict(id=33, court="FC", citation="2018 FC 5", secondary_citation=None, title="Mason v. Someone Else", date="2018-01-01")],
                             {30: 71, 31: 189, 33: 20})
    assert other["para_max"][31] == 189 and _run_mason(["Mason, above at para. 117"], lib=other)[2]["name_check"] == "chain_pin"   # a different title is not a competitor


def test_0_11_chain_follow_needs_three_unanimous_proofs_then_releases_the_unpinned_short_forms():
    shorts = ["Mason, above at para. 117", "Mason, above at para. 110", "Mason at para. 121", "Mason", "Mason, above at para. 60"]
    out = _run_mason(shorts)
    assert [out[i]["target_case_id"] for i in (2, 3, 4)] == [31, 31, 31] and out[2]["name_check"] == "chain_pin"
    assert out[5]["target_case_id"] == 31 and out[5]["name_check"] == "chain_follow"          # no paragraph: follows the three proofs
    assert out[6]["target_case_id"] == 31 and out[6]["name_check"] == "chain_follow"          # para 60 exists in both: follows too
    few = _run_mason(shorts[:1] + shorts[3:])
    assert few[2]["name_check"] == "chain_pin" and few[3]["reason"] == "short_form_competing_names"   # one proof is not enough


def test_0_11_chain_follow_stops_when_the_proofs_disagree():
    rows = _mason_rows(["Mason at para. 117", "Mason at para. 110", "Mason at para. 121", "Mason"])
    lib = cr.build_library(list(_mason_lib()["info"].values()), {30: 71, 31: 60, 32: 80})     # 117 fits only if the FC had it: now none fits
    out = {p["row_seq"]: p for p in cr.resolve_decision(rows, 100, lib, "2024-04-12", "Weldemariam v. Canada")}
    assert all(out[i]["reason"] == "short_form_competing_names" for i in (2, 3, 4, 5))


def test_0_11_1_dotted_court_forms_name_the_stage():
    for form in ("(C.A.)", "(F.C.A.)", "(F.C.)", "(T.D.)", "Trial Division"):
        staged = _mason_rows(["Mason, above at para. 117"])
        staged[2]["context"], staged[2]["context_pos"] = f"As the Mason {form} explained, above at para. 117.", 25
        out = {p["row_seq"]: p for p in cr.resolve_decision(staged, 100, _mason_lib(), "2024-04-12", "Weldemariam v. Canada")}
        assert out[2]["reason"] == "short_form_competing_names", form
    plain = _mason_rows(["Mason, above at para. 117"])
    plain[2]["context"], plain[2]["context_pos"] = "As the Supreme Court said in Mason, above at para. 117.", 31
    assert {p["row_seq"]: p for p in cr.resolve_decision(plain, 100, _mason_lib(), "2024-04-12", "Weldemariam v. Canada")}[2]["name_check"] == "chain_pin"


def test_0_11_1_follow_is_off_when_any_short_form_of_the_pair_names_a_stage():
    rows = _mason_rows(["Mason at para. 117", "Mason at para. 110", "Mason at para. 121", "Mason", "Mason (C.A.)"])
    rows[6]["context"], rows[6]["context_pos"] = "In Mason (C.A.) the Court of Appeal said so.", 3
    out = {p["row_seq"]: p for p in cr.resolve_decision(rows, 100, _mason_lib(), "2024-04-12", "Weldemariam v. Canada")}
    assert [out[i]["name_check"] for i in (2, 3, 4)] == ["chain_pin"] * 3          # each pinned row still proves itself
    assert out[5]["reason"] == "short_form_competing_names"                         # the bare one does not follow
    assert out[6]["reason"] == "short_form_competing_names"                         # the staged one stays held
    clean = rows[:6]
    out = {p["row_seq"]: p for p in cr.resolve_decision(clean, 100, _mason_lib(), "2024-04-12", "Weldemariam v. Canada")}
    assert out[5]["name_check"] == "chain_follow"


def test_0_11_2_follow_taint_needs_a_stage_attached_to_the_short_form_and_ignores_other_cases_neutral_cites():
    base = ["Mason at para. 117", "Mason at para. 110", "Mason at para. 121", "Mason"]
    far = _mason_rows(base)
    far[5]["context"], far[5]["context_pos"] = "Neither the ID nor the Federal Court had the benefit of the Supreme Court's recent decision in Mason", 98
    out = {p["row_seq"]: p for p in cr.resolve_decision(far, 100, _mason_lib(), "2024-04-12", "Weldemariam v. Canada")}
    assert out[5]["reason"] == "short_form_competing_names"                         # its own sentence names the Federal Court: left held
    far2 = _mason_rows(base + ["Mason"])
    far2[5]["context"], far2[5]["context_pos"] = "Neither the ID nor the Federal Court had the benefit of the Supreme Court's recent decision in Mason", 98
    out = {p["row_seq"]: p for p in cr.resolve_decision(far2, 100, _mason_lib(), "2024-04-12", "Weldemariam v. Canada")}
    assert out[6]["name_check"] == "chain_follow"                                   # but that far-away court word does not switch follow off for the others
    other = _mason_rows(base)
    other[5]["context"], other[5]["context_pos"] = "As in Galindo Camayo, 2022 FCA 50 at para 40, and in Mason", 55
    out = {p["row_seq"]: p for p in cr.resolve_decision(other, 100, _mason_lib(), "2024-04-12", "Weldemariam v. Canada")}
    assert out[5]["name_check"] == "chain_follow"                                   # another case's neutral citation is not this case's stage
