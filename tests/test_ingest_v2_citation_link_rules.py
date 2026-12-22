"""Resolver 0.12.0 evidence rules: made-up decisions, one test per rule and per guard (no database)."""

from types import SimpleNamespace

import pytest

from backend.ingest_v2 import citation_link_rules as rules, citation_resolve as cr, citation_resolve_store as rs

MCI = "Canada (Minister of Citizenship and Immigration)"


def lib_row(i, court, citation, title, date, second=None):
    return dict(id=i, court=court, citation=citation, secondary_citation=second, title=title, date=date)


LIB = cr.build_library([
    lib_row(1, "SCC", "[1999] 2 SCR 817", f"Baker v. {MCI}", "1999-07-09"),
    lib_row(2, "SCC", "[1994] 3 SCR 835", "Dagenais v. Canadian Broadcasting Corp.", "1994-12-08"),
    lib_row(3, "SCC", "[1991] 3 SCR 835", "Rutherglen v. Kowalchuk", "1991-11-01"),
    lib_row(4, "FC", "2016 FC 1222", "Gagnonette v. Bell Canada", "2016-11-01"),
    lib_row(5, "FC", "2016 FC 122", "Oduya v. Canada", "2016-02-01"),
    lib_row(6, "FCA", "2005 FCA 404", "Canada (Attorney General) v. Sketchley", "2005-12-09"),
    lib_row(7, "FC", "2004 FC 1151", "Sketchley v. Canada (Attorney General)", "2004-08-01"),
    lib_row(8, "FC", "2008 FC 480", f"Yanovitch v. {MCI}", "2008-04-01"),
    lib_row(9, "FC", "2008 FC 900", f"Yanovitch v. {MCI}", "2008-09-01"),
    lib_row(10, "FC", "2010 FC 55", f"Philipos v. {MCI}", "2010-02-01"),
    lib_row(11, "FC", "2004 FC 188", f"Harbinson v. {MCI}", "2004-02-01"),
    lib_row(12, "FCA", "2010 FCA 61", "Canada (Border Services Agency) v. C.B. Powell Limited", "2010-02-23"),
    lib_row(13, "FC", "2012 FC 300", "Renovatek Inc. v. Smithson", "2012-03-01"),
    lib_row(14, "FC", "2012 FC 77", "Carrillovic v. Canada", "2012-01-20"),
], {i: 60 for i in range(1, 15)})


def row(seq, kind, text, ids="", norm=None, name=None, before="", after=""):
    context = f"{before}{text}{after}"
    return dict(row_seq=seq, kind=kind, citation_text=text, normalized=norm or text, identifiers=[i for i in ids.split("|") if i], case_name=name,
                offset_start=seq * 1000, offset_end=seq * 1000 + len(text), context=context, context_pos=len(before))


def run(*rows, forms=None, date="2020-01-01", title="Someone v. Canada", source=100, lib=LIB):
    lib = dict(lib, forms=forms or {})
    return {p["row_seq"]: p for p in cr.resolve_decision(list(rows), source, lib, date, title)}


def linked(part):
    return part["target_case_id"], part["name_check"]


# ------------------------------------------------------------------------------------------------ numbers
def test_a_volume_number_without_its_year_no_longer_pulls_in_another_years_decision():
    out = run(row(0, "case", "Dagenais v. CBC, [1994] 3 S.C.R. 835", "1994 3 SCR 835|3 SCR 835", name="Dagenais v. CBC"))
    assert out[0]["target_case_id"] == 2          # "3 SCR 835" alone is also the page of [1991] 3 SCR 835
    assert rules.without_shared_volume_keys(["3 SCR 835"]) == ["3 SCR 835"]      # nothing better printed: kept as it was


def test_a_quicklaw_number_is_a_second_number_not_another_courts_citation():
    out = run(row(0, "case", f"Harbinson v. {MCI}, [2004] F.C.J. No. 188", "2004 FCJ 188", name=f"Harbinson v. {MCI}"))
    assert (out[0]["target_case_id"], out[0]["rung"]) == (11, "name_year")
    assert cr._other_court("2004 ONCA 188") and not cr._other_court("2004 FCJ 188") and not cr._other_court("1999 CANLII 679")


def test_a_learned_number_links_when_the_name_fits_in_either_order_and_not_otherwise():
    forms = {"2006 3 FCR 392": (6, 40)}
    fits = run(row(0, "case", "Sketchley v. Canada (A.G.), [2006] 3 F.C.R. 392", "2006 3 FCR 392|3 FCR 392", name="Sketchley v. Canada (A.G.)"), forms=forms)
    assert linked(fits[0]) == (6, "parallel_form") and fits[0]["rung"] == "reporter"
    other = run(row(0, "case", "Totally Different v. Name, [2006] 3 F.C.R. 392", "2006 3 FCR 392", name="Totally Different v. Name"), forms=forms)
    assert other[0]["target_case_id"] is None
    court = run(row(0, "case", "Sketchley v. Canada (A.G.), [2006] 3 F.C.R. 392 (T.D.)", "2006 3 FCR 392", name="Sketchley v. Canada (A.G.)"), forms=forms)
    assert court[0]["target_case_id"] is None     # the row says Trial Division, the decision is the appeal


def test_a_learned_number_on_a_row_without_a_name_needs_two_citing_decisions():
    seen_once, seen_twice = ({"2004 FCJ 900": (6, n)} for n in (1, 2))
    r = row(0, "neutral", "[2004] F.C.J. No. 900", "2004 FCJ 900")
    assert run(r, forms=seen_once)[0]["target_case_id"] is None
    assert run(r, forms=seen_twice)[0]["target_case_id"] == 6


def test_two_numbers_that_name_two_decisions_are_settled_by_the_printed_name():
    out = run(row(0, "case", f"Baker v. {MCI}, [1999] 2 S.C.R. 817, 2016 FC 122", "1999 2 SCR 817|2016 FC 122", name=f"Baker v. {MCI}"))
    assert linked(out[0]) == (1, "keys_by_name")
    neither = run(row(0, "case", "Nobody v. Noone, [1999] 2 S.C.R. 817, 2016 FC 122", "1999 2 SCR 817|2016 FC 122", name="Nobody v. Noone"))
    assert neither[0]["target_case_id"] is None and neither[0]["reason"] == "conflicting_keys"


def test_a_supreme_court_report_with_a_wrong_year_is_found_by_volume_page_and_name():
    out = run(row(0, "case", f"Baker v. {MCI}, [1992] 2 S.C.R. 817", "1992 2 SCR 817|2 SCR 817", name=f"Baker v. {MCI}"))
    assert linked(out[0]) == (1, "scr_year_slip")
    out = run(row(0, "case", "Other v. Person, [1992] 2 S.C.R. 817", "1992 2 SCR 817|2 SCR 817", name="Other v. Person"))
    assert out[0]["target_case_id"] is None


@pytest.mark.parametrize("name,printed,expected", [
    ("Gagnonette v. Bell Canada", "2016 FC 122", 4),       # a digit dropped, and the printed number is another case
    ("Gagnonette v. Bell Canada", "2016 FC 1232", 4),      # one digit changed
    ("Gagnonette v. Bell Canada", "2015 FC 1222", 4),      # the year one digit off
    ("Gagnonette v. Bell Canada", "2016 FC 1999", None),   # not one slip away
    ("Gagnonette v. Bell Canada", "2016 FCA 1222", None),  # another court
    ("Oduya v. Canada", "2016 FC 122", 5),                 # right as printed: untouched
])
def test_one_wrong_digit_is_put_right_only_by_an_uncommon_name_that_fits_one_decision(name, printed, expected):
    out = run(row(0, "case", f"{name}, {printed}", printed, name=name))
    assert out[0]["target_case_id"] == expected
    assert (out[0]["name_check"] == "number_slip") is (expected == 4)


def test_one_wrong_digit_stays_unlinked_for_a_common_name():
    assert rules.number_slip("Gagnonette v. Bell Canada", "2016 FC 122", dict(LIB, word_freq={"gagnonette": 500, "bell": 500}), 19, cr._name_fits_number) is None


def test_a_report_printed_with_dots_is_the_decisions_own_citation():
    title = {"citation": "[1994] 3 SCR 835", "secondary_citation": "1994 CanLII 39 (SCC)"}
    assert cr._prints_own_key({"citation_text": "Dagenais v. CBC, [1994] 3 S.C.R. 835 at 840"}, title)
    assert not cr._prints_own_key({"citation_text": "Dagenais v. CBC, [1994] 3 S.C.R. 8351"}, title)
    assert not cr._prints_own_key({"citation_text": "Dagenais v. CBC"}, title)
    out = run(row(0, "case", "Dagenais v. CBC, [1994] 3 S.C.R. 835", "1994 3 SCR 835", name="Dagenais v. CBC"))
    assert linked(out[0]) == (2, "differs_released")       # the first party fits, "CBC" is not spelled as in the title


# ------------------------------------------------------------------------------------------------ name and year
def test_name_and_year_alone_is_refused_when_two_decisions_of_that_name_and_year_exist():
    out = run(row(0, "case", f"Yanovitch v. {MCI}, [2008] F.C.J. No. 77", "2008 FCJ 77", name=f"Yanovitch v. {MCI}"))
    assert out[0]["target_case_id"] is None
    out = run(row(0, "case", f"Philipos v. {MCI}, [2010] F.C.J. No. 77", "2010 FCJ 77", name=f"Philipos v. {MCI}"))
    assert out[0]["target_case_id"] == 10


def test_name_and_year_alone_is_refused_when_the_row_prints_another_court_or_another_neutral_citation():
    assert not rules.name_year_is_safe(row(0, "case", "Philipos, [2010] F.C.J. No. 77 (F.C.A.)", name="Philipos"), 10, ["2010 FCJ 77"], LIB["name_years"], LIB["info"])
    assert not rules.name_year_is_safe(row(0, "case", "Philipos, 2010 FC 999", name="Philipos"), 10, ["2010 FC 999"], LIB["name_years"], LIB["info"])


# ------------------------------------------------------------------------------------------------ declared short names
YAN = f"Yanovitch v. {MCI}, 2008 FC 480 [Yanovitch]"
YAN2 = f"Yanovitch v. {MCI}, 2008 FC 900"


def yan_rows(short, second=YAN2, **words):
    return (row(0, "case", YAN, "2008 FC 480", name=f"Yanovitch v. {MCI}"), row(1, "case", second, "2008 FC 900", name=f"Yanovitch v. {MCI}"),
            row(2, "case_short", short, "2008 FC 900", norm=YAN2, **words))


def test_a_short_name_the_decision_defines_goes_to_the_citation_it_was_defined_on():
    out = run(*yan_rows("Yanovitch at para 12"))
    assert linked(out[2]) == (8, "declared_alias") and out[2]["anchor_row_seq"] == 0


def test_a_short_name_defined_on_two_decisions_settles_nothing():
    out = run(*yan_rows("Yanovitch at para 12", second=YAN2 + " [Yanovitch]"))
    assert out[2]["name_check"] != "declared_alias"


@pytest.mark.parametrize("short,before,after", [
    ("Yanovitch at para 412", "", ""),                 # the decision has 60 paragraphs
    ("Yanovitch FCA at para 12", "", ""),              # another court is printed on it
    ("Yanovitch", "They told ", " to leave."),         # a bare word used as a person
    ("Yanovitch", "The firm Dale ", " appeared."),     # part of a longer name
])
def test_a_declared_short_name_is_left_alone_when_the_text_says_otherwise(short, before, after):
    assert run(*yan_rows(short, before=before, after=after))[2]["name_check"] != "declared_alias"


@pytest.mark.parametrize("before,after", [("As held in ", ", the test is strict."), ("The court was discussing ", " at length."), ("", " held that notice is due.")])
def test_a_bare_declared_short_name_links_when_the_words_around_it_use_it_as_a_case(before, after):
    assert linked(run(*yan_rows("Yanovitch", before=before, after=after))[2]) == (8, "declared_alias")


def test_brackets_that_are_not_short_names_and_impossible_pages():
    assert rules.declared_aliases("Yan v. Canada, 2008 FC 1 (F.C.) (CanLII) [Yan]") == ["yan"]
    assert rules.declared_aliases("Canada (Attorney General) v. X [Early], 2008 FC 1") == []
    assert rules.page_is_impossible("Gould, supra at 1140", ["1984 1 SCR 571"]) and not rules.page_is_impossible("Gould, supra at 580", ["1984 1 SCR 571"])
    assert not rules.page_is_impossible("Gould at para 9", ["1984 1 SCR 571"])


# ------------------------------------------------------------------------------------------------ short forms
def test_a_decisions_own_party_name_is_not_a_citation_unless_it_is_used_as_one():
    full = row(0, "case", "Renovatek Inc. v. Smithson, 2012 FC 300", "2012 FC 300", name="Renovatek Inc. v. Smithson")

    def short(text, **words):
        return run(full, row(1, "case_short", text, "2012 FC 300", norm=full["normalized"], **words), title="Renovatek Inc. v. Canada")[1]
    party = short("Renovatek", before="The officer asked ", after=" for its records.")
    assert party["target_case_id"] is None and party["reason"] == "party_word" and party["candidate_case_id"] == 13
    assert short("Renovatek, supra")["target_case_id"] == 13
    assert short("Renovatek", before="As the Court said in ", after=", notice is due.")["target_case_id"] == 13
    assert short("Renovatek", before="See the ", after=" decision.")["target_case_id"] == 13


@pytest.mark.parametrize("text", ["paragraph 33 of Philipos", "paras 12 and 14 of Philipos", "Philipos, cited above", "Philipos at paragraph 15"])
def test_a_pinpoint_printed_before_the_name_is_read_as_a_pinpoint(text):
    full = row(0, "case", f"Philipos v. {MCI}, 2010 FC 55", "2010 FC 55", name=f"Philipos v. {MCI}")
    assert run(full, row(1, "case_short", text, "2010 FC 55", norm=full["normalized"]))[1]["target_case_id"] == 10


def test_initials_and_one_letter_slips_in_a_short_form():
    assert cr._spelled_alike("CB Powell", "Canada (Border Services Agency) v. C.B. Powell Limited", slips=False)
    assert cr._spelled_alike("Carillovic", "Carrillovic v. Canada", slips=True) and not cr._spelled_alike("Carillovic", "Carrillovic v. Canada", slips=False)
    assert not cr._spelled_alike("Yang", "Wang v. Canada", slips=True) and not cr._spelled_alike("Doe2004", "Doe2005 v. Canada", slips=True)


# ------------------------------------------------------------------------------------------------ rows stored without a name, and the dry-run listing
def test_the_name_is_read_from_the_stored_citation_when_the_row_has_none():
    assert rules.name_in_normalized("Lim v. Canada (M.C.I.), 2002 FCT 966") == "Lim v. Canada (M.C.I.)"
    assert rules.name_in_normalized("2002 FCT 966") is None and rules.name_in_normalized(None) is None
    out = run(row(0, "case", "Justice Roy in Gagnonette v. Bell Canada, 2016 FC 122", "2016 FC 122", norm="Gagnonette v. Bell Canada, 2016 FC 122"))
    assert linked(out[0]) == (4, "number_slip")


def test_the_dry_run_keeps_every_link_a_new_rule_made_for_reading():
    db = [SimpleNamespace(cite_id=10 + r["row_seq"], confidence=1.0, flags=[], **r) for r in yan_rows("Yanovitch at para 12", before="It relied on ", after=".")]
    lib = cr.build_library(list(LIB["info"].values()) + [lib_row(100, "FC", "2020 FC 1", "Someone v. Canada", "2020-01-01")])
    record = rs.plan_one(100, db, dict(lib, forms={}))
    assert [p["sentence"] for p in record["parts"] if p["name_check"] == "declared_alias"] == ["It relied on Yanovitch at para 12."]
    tally = rs.Tally()
    tally.add(record)
    assert tally.evidence_counts["declared_alias"] == 1
