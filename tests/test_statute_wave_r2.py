"""Statute wave R2 (resolve): "the Act" and bare numbers by a short ladder (context:act, context:1 to 4), no guess; and the
R1 carry-over (a short name defined after "Part III of the Canada Labour Code")."""
from backend.ingest_v2.citations import read_citations
from backend.ingest_v2.law_resolve import act_words, learn_short_names, words_after


def _rows(text: str, year: int = 2010):
    res = read_citations(text, "FC", "en", own_citation=None, decision_year=year)
    return {r.text: r for r in res.rows if r.kind == "statute"}


def _get(rows, start: str):
    return next(r for t, r in rows.items() if t.startswith(start))


def test_short_name_after_part_of_a_code():
    # Reviewer, R1 TEST_4: "the Code" after "Part III of the Canada Labour Code" got no id and a false repealed note
    t = (
        "[1] This is a complaint under Part III of the Canada Labour Code, R.S.C. 1985, c. L-2 (the Code).\n"
        "[2] Under section 242(2) of the Code, the adjudicator may act."
    )
    assert learn_short_names(t)["Code"].law_id == "acts/L-2"
    r = _get(_rows(t), "section 242(2)")
    assert (r.law_id, r.law_note) == ("acts/L-2", None)
    assert act_words("Part III of the Canada Labour Code") == "Canada Labour Code"


def test_words_printed_after_a_bare_number():
    assert words_after(" of the Code, the adjudicator", 0) == "Code"
    assert words_after(" of the Income Tax Act applies", 0) == "Income Tax Act"
    assert words_after(" applies here", 0) == ""


def test_letters_of_a_provision_are_not_act_words():
    assert act_words("s. 3(1) (b) of the CBCA") == "CBCA"
    assert act_words("s. 3(1) (b)") == ""
    assert act_words("ss. 38(2) , 43 , 45 , 46 and 65") == ""


def test_the_act_with_one_substantive_law_before_it():
    t = "[1] Section 96 of IRPA and section 7 of the Charter apply.\n[2] Under s. 5 of the Act, the Minister acts."
    r = _rows(t)["s. 5 of the Act"]
    assert (r.result, r.result_rule, r.law_id) == ("context", "context:act", "acts/I-2.5")


def test_the_act_with_two_laws_before_it_is_unresolved():
    t = "[1] Section 96 of IRPA and section 3 of the Citizenship Act apply.\n[2] Under s. 5 of the Act, the Minister acts."
    r = _rows(t)["s. 5 of the Act"]
    assert (r.result, r.law_id) == ("unresolved", None)


def test_the_act_is_not_irpa_just_because_irpa_appears_later():
    # the old "IRPA anywhere" rule
    t = "[1] Under s. 5 of the Act, the Minister acts.\n[2] Section 96 of IRPA applies."
    assert _rows(t)["s. 5 of the Act"].law_id is None


def test_rule_1_same_sentence():
    t = "[1] This application is brought under the Immigration and Refugee Protection Act, SC 2001, c 27, and section 25 is in issue."
    r = _get(_rows(t), "section 25")
    assert (r.result_rule, r.law_id) == ("context:1", "acts/I-2.5")


def test_rule_1_sentence_naming_two_laws_is_unresolved():
    t = "[1] Section 96 of IRPA and section 3 of the Citizenship Act were argued, and section 25 too."
    assert _get(_rows(t), "section 25").result == "unresolved"


def test_rule_2_quoted_provision():
    t = "[1] Subsection 227(4) of the Income Tax Act reads:\n227(4) Every person who deducts an amount under section 153 is deemed to hold it.\n[2] Next."
    r = _get(_rows(t), "section 153")
    assert (r.result_rule, r.law_id) == ("context:2", "acts/I-3.3")


def test_rule_3_previous_reference_in_the_paragraph():
    t = "[1] The Federal Courts Act, s. 18.1 applies. Section 18 also matters to the case."
    r = _rows(t)["Section 18"]
    assert (r.result_rule, r.law_id) == ("context:3", "acts/F-7")


def test_rule_3_stops_at_another_law_word():
    t = "[1] The Federal Courts Act, s. 18.1 applies. Section 7 matters under the Charter."
    assert _get(_rows(t), "Section 7").result == "unresolved"


def test_rule_4_one_substantive_law_in_the_decision():
    t = "[1] Section 96 of IRPA applies.\n[2] The officer considered the evidence.\n[3] Section 97 was also argued."
    r = _get(_rows(t), "Section 97")
    assert (r.result_rule, r.law_id) == ("context:4", "acts/I-2.5")


def test_rule_4_not_used_when_a_procedural_law_has_the_section():
    # "section 7" with IRPA and the Charter both named could be either
    t = "[1] Section 96 of IRPA applies. Section 1 of the Charter was raised.\n[2] The officer considered it.\n[3] Section 7 was argued."
    assert _get(_rows(t), "Section 7").result == "unresolved"


def test_a_rule_label_never_goes_to_an_act():
    t = "[1] Section 96 of IRPA applies.\n[2] The officer considered it.\n[3] Rule 81 was argued."
    rows = _rows(t)
    assert all(r.law_id != "acts/I-2.5" for k, r in rows.items() if k.startswith("Rule 81"))


def test_no_law_named_is_unresolved_not_guessed():
    r = _get(_rows("[1] The officer applied section 25 to the facts."), "section 25")
    assert (r.result, r.law_id) == ("unresolved", None)


def test_rule_5_the_only_earlier_law_with_the_section():
    # Daniel: guess from the laws named earlier in the decision, not IRPA by default
    t = "[1] Section 96 of IRPA and section 5 of the Citizenship Act were argued.\n[2] The officer considered it.\n[3] Section 117 was argued."
    r = _get(_rows(t), "Section 117")
    assert r.result_rule == "context:5" and r.law_id == "acts/I-2.5"


def test_the_act_takes_the_only_earlier_act_with_the_section():
    t = "[1] Section 96 of IRPA and section 5 of the Citizenship Act were argued.\n[2] Under s. 117 of the Act, the Minister acts."
    r = _rows(t)["s. 117 of the Act"]
    assert (r.result_rule, r.law_id) == ("context:act_fit", "acts/I-2.5")


def test_of_the_rules_is_a_law_not_a_label():
    # Reviewer, R2 TEST_10: "paragraph 215(1) of the Rules" lost its definition
    assert act_words("paragraph 215(1) of the Rules") == "Rules"
    assert act_words("Rules 54 and 343") == ""


def test_the_rules_after_a_provincial_rules_name_is_not_given_it():
    t = "[1] Rule 20.01 of the Ontario Rules of Civil Procedure was discussed.\n[2] Summary judgment under rule 215 of the Rules is sought."
    r = _get(_rows(t), "rule 215")
    assert r.result == "unresolved"


def test_a_book_section_is_not_a_statute():
    t = "[1] Section 96 of IRPA applies.\n[2] See Holmested and Watson, Ontario Civil Procedure, vol. 3 Supp., at 21 [s. 17] et seq."
    rows = _rows(t)
    assert all(r.law_id is None for k, r in rows.items() if k.startswith("s. 17"))


def test_irpa_is_not_given_when_the_regulations_have_the_section():
    t = "[1] Section 96 of IRPA applies; the Regulations set the points.\n[2] The officer awarded points.\n[3] Subsection 78(4) gives points for education."
    r = _get(_rows(t), "Subsection 78(4)")
    assert r.law_id != "acts/I-2.5"


def test_pre_1985_act_is_not_the_current_one():
    # Reviewer, R2 TEST_10: "Pre-1985 Indian Act" provisions resolved to the current Indian Act
    t = "[1] Under paragraph 12(1)(b) of the Pre-1985 Indian Act, R.S.C. 1970, c. I-6 (the Act), she lost status.\n[2] Section 11 of the Act applied."
    rows = _rows(t)
    assert all(r.law_id != "acts/I-5" for r in rows.values())


# Final round: the four causes from the Reviewer's TEST_11 read
def test_section_inside_a_quote_of_another_law_is_not_the_paragraph_law():
    t = (
        "[1] The Trade-marks Act, R.S.C. 1985, c. T-13 applies. Rule 5 of the Federal Courts Rules was cited.\n"
        "[2] The registration is governed by the following text:\n"
        "19 Subject to sections 21, 32 and 67, the registration of a trade-mark gives the owner the exclusive right.\n"
        "19 Sous réserve des articles 21, 32 et 67, l’enregistrement.\n[3] Next."
    )
    rows = _rows(t)
    assert all(r.law_id != "regulations/SOR-98-106" for k, r in rows.items() if "21, 32" in k)


def test_a_law_named_later_in_the_sentence_does_not_win():
    t = "[1] Section 96 of IRPA applies.\n[2] The word may is used in section 46 and, under section 11 of the Interpretation Act, is permissive."
    assert _get(_rows(t), "section 46").law_id is None


def test_things_that_are_not_sections():
    t = "[1] Section 96 of IRPA applies. [Repealed, SOR/2004-167, s. 56]\n[2] The Toxicology Re-evaluation Section 2 reviewed it. See section 9.5 of the manual."
    rows = _rows(t)
    for start in ("s. 56", "Section 2", "section 9.5"):
        assert _get(rows, start).law_id is None


def test_previously_rule_419_is_not_todays_rules():
    t = "[1] Rule 5 of the Federal Courts Rules was cited. The motion was under what was Rule 419(1)(a), and previously Rule 332(1)."
    rows = _rows(t)
    assert _get(rows, "Rule 419").law_id is None and _get(rows, "Rule 332").law_id is None


def test_a_law_made_after_the_decision_is_not_given():
    t = "[1] Rule 5 of the Federal Courts Rules is cited.\n[2] The judge applied Rule 419."
    r = _get(_rows(t, 1995), "Rule 419")
    assert r.law_id is None
