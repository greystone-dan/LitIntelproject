"""Known-answer and unit tests for backend/ingest_v2/research/link_gap_guards.py (link-gap T1/T2 port, offline)."""
import pytest

from backend.ingest_v2.research import link_gap_guards as G

TITLES = {
    "crown liability and proceedings act": "acts/C-50",
    "immigration and refugee protection act": "acts/I-2.5",
    "employment insurance act": "acts/E-5.6",
    "citizenship act": "acts/C-29",
}
ACR = {"IRPA": "acts/I-2.5"}


@pytest.fixture(autouse=True)
def tables():
    G.set_tables(TITLES, ACR)
    yield
    G.use_year_fixes(True)


def _span(text, needle):
    s = text.index(needle)
    return s, s + len(needle)


def _picks(text, needle, prov, law, rule="A:TP1_thread+topic_words", gi=None, worker="A"):
    s, e = _span(text, needle)
    return {(1, s, e, prov, gi): [(worker, rule, law, "exact")]}


def test_decision_6868_charter_list_does_not_get_crown_liability_act():
    # decision 6868 (FC): 'section 7, 8, 9, 10 and 12 Charter rights' was given the Crown Liability and Proceedings Act
    text = "The applicant says his section 7, 8, 9, 10 and 12 Charter rights were breached by the officer."
    picks = _picks(text, "section 7, 8, 9, 10 and 12", "10", "acts/C-50", gi=3)
    run = G.run_guards({1: text}, picks, apply_findings=False)[0]
    assert run, "the run's own guards let this pick through (that is the reviewer's finding)"
    kept, why = G.run_guards({1: text}, picks, apply_findings=True)
    assert not kept
    assert list(why.values())[0][0] == [28]


def test_charter_pick_on_charter_list_is_kept():
    text = "The applicant says his section 7, 8, 9, 10 and 12 Charter rights were breached by the officer."
    picks = _picks(text, "section 7, 8, 9, 10 and 12", "7", "canada.charter", rule="A:CH1_x", gi=0)
    kept, _ = G.run_guards({1: text}, picks)
    assert kept


def test_other_instrument_words_stop_every_rule_not_only_thread_rules():
    text = "He relied on section 3 of the Citizenship Regulations in his reasons for the delay."
    for rule in ("A:TP1_thread+topic_words", "A:TP2_onlyfit+topic_words", "A:TP3_severalfit+topic_words",
                 "A:B2_thread+contextthread"):
        picks = _picks(text, "section 3", "3", "acts/C-29", rule=rule)
        kept, _ = G.run_guards({1: text}, picks, apply_findings=True)
        assert not kept, rule


def test_own_short_form_is_not_called_another_instrument():
    text = "Under section 7 of the CRB Act (the CRB Act), the officer must decide."
    G.set_tables({**TITLES, "crb act": "acts/C-10.10"}, ACR)
    picks = _picks(text, "section 7", "7", "acts/C-10.10", rule="A:S1a_acronym_defined")
    kept, _ = G.run_guards({1: text}, picks, apply_findings=True)
    assert kept


def test_list_members_given_different_laws_keep_only_the_majority():
    text = "All amounts payable under section 38, 39, 43, 45, 46 or 46.1 are debts due to Her Majesty."
    s, e = _span(text, "section 38, 39, 43, 45, 46 or 46.1")
    picks = {
        (1, s, e, "39", 1): [("A", "A:TP3_severalfit+topic_words", "acts/C-29", "exact")],
        (1, s, e, "45", 3): [("A", "A:TP1_thread+topic_words", "acts/E-5.6", "exact")],
        (1, s, e, "46", 4): [("A", "A:B2_thread+contextthread", "acts/E-5.6", "exact")],
    }
    kept, why = G.run_guards({1: text}, picks)
    assert {k[3] for k in kept} == {"45", "46"}
    assert why[(1, s, e, "39", 1)][0] == [29]


def test_list_with_no_majority_is_dropped_whole():
    text = "Under sections 5 and 6 of the statute the matter is decided."
    s, e = _span(text, "sections 5 and 6")
    picks = {
        (1, s, e, "5", 0): [("A", "A:TP1_thread+topic_words", "acts/C-29", "exact")],
        (1, s, e, "6", 1): [("A", "A:TP1_thread+topic_words", "acts/E-5.6", "exact")],
    }
    kept, _ = G.run_guards({1: text}, picks)
    assert not kept


def test_citizenship_act_cited_by_its_session_years_is_not_an_older_version():
    # 'S.C. 1974-75-76, c. 108' is the current Citizenship Act; the run read 1974 as older than 1976
    text = "The Citizenship Act, S.C. 1974-75-76, c. 108, provides at s. 5(1)(e) of the Act that the applicant must know Canada."
    picks = _picks(text, "s. 5(1)(e)", "5(1)(e)", "acts/C-29", rule="A:B2_thread+contextthread")
    run, _ = G.run_guards({1: text}, picks, apply_findings=False)
    fixed, _ = G.run_guards({1: text}, picks, apply_findings=True)
    assert not run and fixed


def test_year_fix_table_shape_not_a_check_against_the_law_xml():
    # Shape only: the fixes lower the run's year and name Acts in the run's list. The years themselves are unchecked.
    assert G.YEAR_FIXES == {"acts/C-29": 1974, "acts/P-21": 1980, "acts/A-1": 1980, "acts/C-8": 1964,
                            "acts/U-1": 1970, "acts/P-35": 1966, "acts/C-50": 1952}
    assert set(G.YEAR_FIXES) <= set(G.YEAR_RUN)
    assert all(G.YEAR_FIXES[k] < G.YEAR_RUN[k] for k in G.YEAR_FIXES)
    G.use_year_fixes(False)
    assert G.enact("acts/C-29") == 1976
    G.use_year_fixes(True)
    assert G.enact("acts/C-29") == 1974


def test_tiers():
    tl = None
    assert G.tier_of([("A", "A:G1_x", "acts/I-2.5", "exact"), ("C", "C:D1_defined", "acts/I-2.5", None)], tl) == "T1"
    assert G.tier_of([("A", "A:TP1_thread+topic_words", "acts/I-2.5", "exact")], tl) == "T2"
    assert G.tier_of([("A", "A:TP1_thread+topic_words", "acts/I-2.5", "exact")], "acts/I-2.5") == "T1"
    assert G.tier_of([("A", "A:H1_x", "acts/I-2.5", "exact")], tl) == "T3"
    assert G.tier_of([("C", "C:B2t_x", "acts/I-2.5", None)], "acts/I-2.5") == "T3"
    assert G.tier_of([("A", "A:G1_x", "acts/I-2.5", "exact"), ("C", "C:D1_defined", "acts/C-29", None)], tl) == "conflict"
    assert G.same("canada.charter", "acts/CONST-1982") and not G.same("acts/C-50", "canada.charter")


def test_year_sweep_counts_picks_that_depend_on_a_year():
    # 'Citizenship Act, S.C. 1974-75-76' next to a pick of the Citizenship Act: removed with the run's year 1976,
    # kept with the fixed year 1974 and with no year.
    text = "The Citizenship Act, S.C. 1974-75-76, c. 108, provides at s. 5(1)(e) of the Act that the applicant must know Canada."
    picks = _picks(text, "s. 5(1)(e)", "5(1)(e)", "acts/C-29", rule="A:B2_thread+contextthread")
    G.use_year_fixes(True)
    out = G.year_sweep({1: text}, picks)
    o = out["acts/C-29"]
    assert (o["picks"], o["removed_run"], o["removed_fixed"], o["removed_noyear"]) == (1, 1, 0, 0)
    assert o["changed_run_vs_fixed"] == 1 and o["changed_run_vs_noyear"] == 1
    assert G.YEAR["acts/C-29"] == 1974   # module state restored (fixes on after run_guards/use_year_fixes)


def test_year_sweep_try_years_adds_a_setting_per_year():
    from backend.ingest_v2.research import link_gap_guards as G
    before = dict(G.YEAR)
    out = G.year_sweep({}, {}, {"acts/E-15": [1915, 1953]})
    assert out == {}
    assert G.YEAR == before  # table restored
