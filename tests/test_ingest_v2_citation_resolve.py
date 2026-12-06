"""Citation resolver: pure functions on made-up decisions (no database)."""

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
    assert out[0, 0]["reason"] == "other_court_neutral"
    assert out[1, 0]["reason"] == "other_reporter"
    assert out[2, 0]["reason"] == "not_in_library"
    assert out[3, 0]["reason"] == "pre2001_not_held"
    assert out[4, 0]["reason"] == "self_reference"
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
    assert out[0, 0]["target_case_id"] is None and out[0, 0]["reason"] == "other_court_neutral"


def test_fix3_name_must_fit_the_title():
    good = one([row(0, "case", "Boutique Jacob Inc. v. Pantainer Limited, 2006 FC 217", "2006 FC 217", name="Boutique Jacob Inc. v. Pantainer Limited")])
    assert good[0, 0]["target_case_id"] == 3 and good[0, 0]["name_check"] == "match"
    bad = one([row(0, "case", "Totally Different v. Name, 2006 FC 217", "2006 FC 217", name="Totally Different v. Name")])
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
    db = [SimpleNamespace(cite_id=500 + i, row_seq=i, kind=k, citation_text=t, normalized=t, identifiers=ids, case_name=None, offset_start=10 * i, offset_end=10 * i + 5, confidence=0.9)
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
        conn.execute(text("CREATE TABLE public.cases (id bigint PRIMARY KEY, court text, citation text, secondary_citation text, title text, date date, docket_number text)"))
        for i, c, cit, title, d in [(1, "SCC", "2019 SCC 65", "Canada (Minister of Citizenship and Immigration) v. Vavilov", "2019-12-19"),
                                    (2, "SCC", "2008 SCC 9", "Dunsmuir v. New Brunswick", "2008-03-07"), (3, "FC", "2015 FC 100", "Zhang v. Canada", "2015-02-01"),
                                    (10, "FC", "2020 FC 10", "Smith v. Canada", "2020-01-01"), (11, "FC", "2020 FC 11", "Wang v. Canada", "2020-01-02")]:
            conn.execute(text("INSERT INTO public.cases VALUES (:i, :c, :cit, NULL, :t, :d, NULL)"), {"i": i, "c": c, "cit": cit, "t": title, "d": d})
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
        assert t.by_rung.get("neutral", 0) >= 3 and t.by_reason.get("other_court_neutral") == 1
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


def test_key_exact_fit_relaxation():
    from backend.ingest_v2.citation_resolve import _key_exact_fit

    assert _key_exact_fit("Housen v. Nikolaison", "Housen v. Nikolaisen")
    assert _key_exact_fit("Ontario Human Rights Commission v. Simpsons-Sears Ltd.", "Ont. Human Rights Comm. v. Simpsons-Sears")
    assert _key_exact_fit("Vancouver (Ville) c. Ward", "Vancouver (City) v. Ward")
    assert _key_exact_fit("Elsley v. J.G. Collins Insurance Agencies Ltd.", "Elsley v. J.G. Collins Ins. Agencies")
    # a key that belongs to another case stays held
    assert not _key_exact_fit("Yadav v. Canada (Minister of Citizenship and Immigration)", "Friends of the Canadian Wheat Board v. Canada")
    assert not _key_exact_fit("AstraZeneca AB v. Apotex Inc.", "Kaur v. Canada (Citizenship and Immigration)")
    assert not _key_exact_fit("Tsilhqot'in Nation v. British Columbia", "Taillon v. Donaldson")


def test_short_form_name_prefixes_and_aliases():
    from backend.ingest_v2.citation_resolve import _short_check, _short_name

    for text, want in [("paragraph 57 in Dunsmuir", "Dunsmuir"), ("paragraphs 53 and 54 of Dunsmuir", "Dunsmuir"),
                       ("Tourki, cited above, at paragraph 1", "Tourki"), ("(Imperial Oil, paragraph 30)", "Imperial Oil"),
                       ("(Williams, pp. 891 et seq.)", "Williams")]:
        assert _short_name({"citation_text": text}) == want
    t = {"title": "Ont. Human Rights Comm. v. Simpsons-Sears", "court": "SCC"}
    assert _short_check({"citation_text": "Simpson-Sears"}, t) == "match"
    sanofi = {"title": "Sanofi-Aventis v. Apotex Inc.", "court": "FC"}
    assert _short_check({"citation_text": "Plavix"}, sanofi) == "differs"
    from backend.ingest_v2.title_check import _tokens
    assert _short_check({"citation_text": "Plavix"}, sanofi, [_tokens("Plavix")]) == "match"


def test_fallback_by_name_court_year_and_short_form_rules():
    from backend.ingest_v2.citation_resolve import _fallback_target, _first_party, build_library

    lib = build_library([
        {"id": "1", "court": "FC", "citation": "2009 FC 101", "secondary_citation": "", "title": "Smith v. Canada (Citizenship and Immigration)", "date": "2009-02-02", "docket_number": "IMM-1-09"},
        {"id": "2", "court": "FCA", "citation": "2010 FCA 5", "secondary_citation": "", "title": "Khan v. Jones Corp.", "date": "2010-01-05", "docket_number": "A-1-10"},
    ])
    row = {"citation_text": "Smith v. Canada (Minister of Citizenship and Immigration), 2009 CanLII 12345 (FC)", "normalized": "", "identifiers": [], "case_name": None}
    assert _fallback_target(row, lib, 2018) == (1, "canlii")
    fcj = {"citation_text": "Khan v. Jones Corp., [2010] F.C.J. No. 12", "normalized": "", "identifiers": [], "case_name": None}
    assert _fallback_target(fcj, lib, 2018) == (2, "fcj")
    other = {"citation_text": "Smith v. Canada, 2009 CanLII 12345 (ON CA)", "normalized": "", "identifiers": [], "case_name": None}
    assert _fallback_target(other, lib, 2018) == (None, None)
    assert _first_party("Canada (Minister of National Revenue) v. Amex Bank of Canada") == frozenset()
    assert "joly" in _first_party("Joly v. Gadwa")
