"""Citation resolver: pure functions on made-up decisions (no database)."""

from types import SimpleNamespace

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
