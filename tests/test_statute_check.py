"""Tests for the offline statute checker (backend/ingest_v2/statute_check.py). No database, no network."""

import gzip
import json

import pytest

from backend.ingest_v2 import statute_check as sc

PINNED_COMMIT = "855cdfc65207a6906c414e09a77d7f93267c5356"


def _law(title, sections, year="2000", kind="act"):
    return {"t": title, "k": kind, "y": year, "s": sections}


@pytest.fixture()
def tiny():
    laws = {
        "acts/I-2.5": _law("Immigration and Refugee Protection Act", {"34": ["(1)", "(2)"], "96": [], "97": []}, "2018"),
        "regulations/SOR-2002-227": _law("Immigration and Refugee Protection Regulations", {"10": [], "176": []}, "2020", "reg"),
        "acts/I-5": _law("Indian Act", {"28": ["(1)", "(2)"], "37": []}, "2019"),
        "acts/C-46": _law("Criminal Code", {"679": ["(1)", "(3)"], "686": []}, "2023"),
        "regulations/SOR-2019-251": _law("Patent Rules", {"84": []}, "2019", "reg"),
    }
    numbers = {"I-2.5": "acts/I-2.5", "SOR/2002-227": "regulations/SOR-2002-227", "I-5": "acts/I-5", "SOR/2019-251": "regulations/SOR-2019-251"}
    return sc.StatuteIndex({"laws": laws, "numbers": numbers, "meta": {}})


def test_named_act_and_section_present_is_checkable_ok(tiny):
    r = sc.check_provision("Immigration and Refugee Protection Act", "s. 34(1)", decision_year=2022, index=tiny)
    assert r.status == "checkable_ok" and r.instrument_file == "acts/I-2.5" and r.section_in_current_text is True


def test_acronym_resolves(tiny):
    assert sc.check_provision("IRPA", "96", decision_year=2022, index=tiny).instrument_file == "acts/I-2.5"


def test_missing_section_is_flagged_not_ok(tiny):
    r = sc.check_provision("Indian Act", "s. 999", decision_year=2022, index=tiny)
    assert r.status == "flagged" and "section_not_in_current_text" in r.flags


def test_missing_subsection_is_flagged(tiny):
    r = sc.check_provision("Indian Act", "28(7)", decision_year=2022, index=tiny)
    assert r.section_in_current_text is False


def test_old_decision_is_flagged_never_ok(tiny):
    r = sc.check_provision("Criminal Code", "679(3)", decision_year=1948, index=tiny)
    assert r.status == "flagged" and "pre_1985_decision" in r.flags


def test_current_text_newer_than_decision_is_flagged(tiny):
    r = sc.check_provision("Indian Act", "37", decision_year=2010, index=tiny)
    assert r.status == "flagged" and "current_text_newer_than_decision" in r.flags


def test_repealed_act_is_flagged_not_resolved(tiny):
    r = sc.check_provision("Immigration Act", "82.1(10)", decision_year=2001, index=tiny)
    assert r.status == "flagged" and r.instrument_file is None and "old_name_repealed_act" in r.flags


def test_charter_checked_against_fixed_section_range(tiny):
    ok = sc.check_provision("Canadian Charter of Rights and Freedoms", "7", decision_year=2021, index=tiny)
    assert ok.status == "checkable_ok" and ok.instrument_file == "fixed:canadian_charter_of_rights_and_freedoms"
    bad = sc.check_provision("Canadian Charter of Rights and Freedoms, Part I of the Constitution Act, 1982", "s. 90", index=tiny)
    assert bad.status == "flagged" and "section_not_in_fixed_list" in bad.flags and "old_name_repealed_act" not in bad.flags
    r52 = sc.check_provision("Canadian Charter of Rights and Freedoms", "s. 52", index=tiny)
    assert r52.status == "flagged" and r52.candidates == ["Constitution Act, 1982 s. 52"]
    c = sc.check_provision("Constitution Act, 1867", "s. 91(3)", index=tiny)
    assert c.status == "checkable_ok"
    assert sc.check_provision("Constitution Act, 1867", "s. 200", index=tiny).status == "flagged"


def test_unknown_or_provincial_act_is_unresolved(tiny):
    r = sc.check_provision("Police Act", "74(1)", decision_year=1990, index=tiny)
    assert r.status == "unresolved" and r.instrument_file is None and "not_in_federal_list" in r.flags


def test_amending_act_title_is_flagged(tiny):
    r = sc.check_provision("Act to amend the Indian Act", "1", decision_year=1920, index=tiny)
    assert "title_of_amending_act" in r.flags and r.status != "checkable_ok"


def test_sor_number_wins_and_four_digit_year_is_read(tiny):
    r = sc.check_provision("Patent Rules, SOR/2019-251", "84", decision_year=2022, index=tiny)
    assert r.instrument_file == "regulations/SOR-2019-251"
    assert sc.check_provision("Rules, SOR/1996-423", "84", index=tiny).status == "flagged"


def test_bare_provision_carries_forward_only_as_flagged_candidate(tiny):
    r = sc.check_provision("", "28(2)", context="the permit was issued under the Indian Act", decision_year=2022, index=tiny)
    assert r.status == "flagged" and r.instrument_file == "acts/I-5" and "carried_forward_candidate" in r.flags


def test_bare_provision_with_two_candidate_acts_is_ambiguous(tiny):
    tiny.laws["acts/I-5"]["s"]["37"] = []
    tiny.laws["acts/C-46"]["s"]["37"] = []
    r = sc.check_provision("", "37", context="under the Indian Act and the Criminal Code", index=tiny)
    assert r.status == "ambiguous" and sorted(r.candidates) == ["acts/C-46", "acts/I-5"]


def test_bare_provision_naming_nothing_is_unresolved(tiny):
    assert sc.check_provision("", "37", context="no act named", index=tiny).status == "unresolved"


@pytest.mark.parametrize(
    "before, word, num, after, expected",
    [
        ("Perez v Canada, 2009 FC 1029 at ", "paragraph", "24", "", True),
        ("see the reasons in ", "paragraph", "11", " above", True),
        ("Solorio v. United States (1987), 483 U.S. ", "S.", "435", "", True),
        ("the Minister relied on ", "paragraph", "35", "(1)(a) of IRPA", False),
    ],
)
def test_decision_pinpoint_rule(before, word, num, after, expected):
    assert sc.looks_like_decision_pinpoint(before, word, num, after) is expected


def test_pinned_index_is_the_expected_laws_version():
    ix = sc.load_index()
    assert ix.meta["commit"] == PINNED_COMMIT
    irpa = ix.laws["acts/I-2.5"]
    assert irpa["t"] == "Immigration and Refugee Protection Act" and "34" in irpa["s"] and "(1)" in irpa["s"]["34"]
    assert sc.check_provision("IRPA", "s. 34(1)", decision_year=2023, index=ix).section_in_current_text is True
    assert sc.check_provision("Immigration and Refugee Protection Act", "s. 34(99)", index=ix).section_in_current_text is False


def test_index_file_matches_meta_hash():
    import hashlib

    meta = json.loads(sc.INDEX_PATH.with_name("doj_laws_index.meta.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(sc.INDEX_PATH.read_bytes()).hexdigest() == meta["sha256"]
    with gzip.open(sc.INDEX_PATH, "rt", encoding="utf-8") as fh:
        assert json.load(fh)["meta"]["commit"] == meta["commit"]


def test_act_name_followed_by_regulations_is_not_the_act(tiny):
    for text in ("IRPA Regulations", "the IRPA Regulations", "IRPA Rules"):
        r = sc.check_provision(text, "s. 3", index=tiny)
        assert r.status == "flagged" and "regulations_or_rules_named_not_the_act" in r.flags and r.instrument_file is None


def test_span_naming_two_instruments_is_flagged(tiny):
    r = sc.check_provision("IRPA and the Immigration and Refugee Protection Regulations", "", index=tiny)
    assert r.status == "flagged" and "two_instruments_in_span" in r.flags and r.status != "checkable_ok"
    one = sc.check_provision("Canadian Charter of Rights and Freedoms, Part I of the Constitution Act, 1982", "s. 7", index=tiny)
    assert one.status == "checkable_ok"


def test_section_beside_the_words_but_not_stored_holds_the_row(tiny):
    r = sc.check_provision("Criminal Code", "", context="as set out in section 7 of the Criminal Code and", index=tiny)
    assert r.status == "flagged" or "section_named_nearby_not_stored" in r.flags
    r2 = sc.check_provision("section 7 of the Criminal Code", "s. 7", context="as set out in section 7 of the Criminal Code and", index=tiny)
    assert "section_named_nearby_not_stored" not in r2.flags


def test_same_title_old_and_new_act_resolved_only_by_date():
    ix = sc.StatuteIndex({
        "laws": {
            "acts/P-33": {"t": "Public Service Employment Act", "k": "act", "y": "1985", "s": {"21": []}, "d": {}},
            "acts/P-33.01": {"t": "Public Service Employment Act", "k": "act", "y": "2003", "s": {"21": []}, "d": {}, "a": "2003-11-07", "n": "2005-12-31"},
        },
        "numbers": {}, "meta": {},
    })
    early = sc.check_provision("Public Service Employment Act", "s. 21", decision_date="2004-05-19", index=ix)
    assert early.status == "flagged" and "same_title_older_act_or_unknown_date" in early.flags
    undated = sc.check_provision("Public Service Employment Act", "s. 21", index=ix)
    assert undated.status == "flagged"
    late = sc.check_provision("Public Service Employment Act", "s. 21", decision_date="2010-01-01", index=ix)
    assert late.status == "checkable_ok" and late.instrument_file == "acts/P-33.01"


def test_act_not_in_force_on_decision_date_is_a_hard_flag():
    ix = sc.StatuteIndex({
        "laws": {"acts/X-1": {"t": "Example Act", "k": "act", "y": "2003", "s": {"3": []}, "d": {"3": "2010-01-01"}, "a": "2003-11-07", "n": "2005-12-31"}},
        "numbers": {}, "meta": {},
    })
    before = sc.check_provision("Example Act", "s. 3", decision_date="2004-01-01", index=ix)
    assert before.status == "flagged" and "act_not_in_force_at_decision" in before.flags
    later = sc.check_provision("Example Act", "s. 3", decision_date="2008-01-01", index=ix)
    assert later.status == "checkable_ok" and "section_reworded_since" in later.flags


def test_abbreviation_and_full_name_of_one_act_are_not_two_instruments():
    r = sc.check_provision("the Immigration and Refugee Protection Act (IRPA)", "s. 3")
    assert "two_instruments_in_span" not in r.flags


def test_section_not_yet_enacted_on_decision_date_is_a_hard_flag():
    ix = sc.StatuteIndex({
        "laws": {"acts/X-1": {"t": "Example Act", "k": "act", "y": "2003", "s": {"3": []}, "d": {}, "h": {"3": [2008, 2015]}}},
        "numbers": {}, "meta": {},
    })
    early = sc.check_provision("Example Act", "s. 3", decision_date="2005-01-01", index=ix)
    assert early.status == "flagged" and "section_enacted_after_decision" in early.flags
    mid = sc.check_provision("Example Act", "s. 3", decision_date="2010-01-01", index=ix)
    assert mid.status == "checkable_ok" and "section_reworded_since" in mid.flags
    late = sc.check_provision("Example Act", "s. 3", decision_date="2020-01-01", index=ix)
    assert late.status == "checkable_ok" and not late.flags


def test_french_title_resolves_to_the_same_act():
    r = sc.check_provision("la Loi sur l’immigration et la protection des réfugiés", "s. 72", decision_date="2010-01-01")
    assert r.instrument_title == "Immigration and Refugee Protection Act" and r.status == "checkable_ok"
    early = sc.check_provision("Immigration and Refugee Protection Act", "s. 72", decision_date="2000-06-01")
    assert early.status == "flagged"


def test_second_instrument_named_but_not_recognised_holds(tiny):
    for text in ("IRPA and Regulations", "Immigration Act and the Immigration Regulations"):
        r = sc.check_provision(text, "", index=tiny)
        assert r.status == "flagged" and ("second_instrument_named_not_stored" in r.flags or "two_instruments_in_span" in r.flags or "regulations_or_rules_named_not_the_act" in r.flags), text
    one = sc.check_provision("Criminal Code", "s. 7", index=tiny)
    assert "second_instrument_named_not_stored" not in one.flags
