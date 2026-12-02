"""Statute wave R3 (resolve more): laws named earlier in the decision (Daniel's steer), the Charter's shape, Quebec code
abbreviations and "Cr. C.", and a quote lead-in that only counts inside its own paragraph."""
from backend.ingest_v2.citations import read_citations


def _rows(text: str, year: int = 2010):
    res = read_citations(text, "FC", "en", own_citation=None, decision_year=year)
    return {r.text: r for r in res.rows if r.kind == "statute"}


def _get(rows, start: str):
    return next(r for t, r in rows.items() if t.startswith(start))


def test_charter_shape_goes_to_the_charter_when_it_is_named():
    t = "[1] Section 96 of IRPA applies. Section 1 of the Charter was raised.\n[2] The officer considered it.\n[3] The applicant's s. 7 rights were not breached."
    r = _get(_rows(t), "s. 7")
    assert (r.result, r.result_rule) == ("context", "context:charter")  # the Charter has no Justice Laws id


def test_charter_shape_without_the_charter_named_is_not_guessed():
    t = "[1] The officer considered it.\n[2] The applicant's s. 7 rights were not breached."
    assert _get(_rows(t), "s. 7").law_id is None


def test_section_7_not_engaged_is_the_charter():
    # TEST_12 miss: Bedford "section 7 was not engaged" was given the Criminal Code
    t = "[1] Section 1 of the Charter was raised. Section 213 of the Criminal Code was argued, and section 7 was not engaged."
    r = _get(_rows(t), "section 7")
    assert r.result_rule == "context:charter"


def test_what_is_now_is_an_earlier_version():
    # TEST_12 miss: "what is now s. 70(1)(b) of the Act" was given IRPA
    t = "[1] Section 96 of IRPA applies.\n[2] The appeal was under what is now s. 70(1)(b) of the Act."
    assert _get(_rows(t), "s. 70(1)(b)").law_id is None


def test_quebec_code_abbreviation_is_provincial():
    t = "[1] Under article 1457 C.C.Q., the employer is liable."
    rows = _rows(t)
    r = next(r for k, r in rows.items() if "1457" in k)
    assert (r.result, r.law_id) == ("not_federal", None)


def test_cr_c_is_the_criminal_code():
    t = "[1] He was released under s. 525(1)(b) Cr. C. in that year."
    r = next(r for k, r in _rows(t).items() if "525" in k)
    assert r.law_id == "acts/C-46"


def test_rule_6_law_named_in_the_paragraph_before():
    # IRPA and the Citizenship Act both have a section 5; only the Citizenship Act is named in the last three paragraphs
    t = "[1] Section 96 of IRPA applies.\n[2] x.\n[3] y.\n[4] z.\n[5] Section 3 of the Citizenship Act was argued.\n[6] Section 5 was also argued."
    r = _get(_rows(t), "Section 5")
    assert (r.result_rule, r.law_id) == ("context:6", "acts/C-29")


def test_rule_6_two_fitting_laws_nearby_is_unresolved():
    t = "[1] Section 96 of IRPA and section 3 of the Citizenship Act apply.\n[2] Section 5 was also argued."
    assert _get(_rows(t), "Section 5").law_id is None


def test_regulation_at_issue_is_not_a_section_of_a_named_law():
    t = "[1] Section 1 of the Charter was raised.\n[2] Under s. 22 of the regulation at issue, the fee applies."
    assert _get(_rows(t), "s. 22").law_id is None


def test_colon_in_an_earlier_paragraph_does_not_make_a_quote():
    # SCC text without [n] numbers: a colon two paragraphs up is not this row's lead-in
    t = (
        "The Income Tax Act provides as follows:\n227(4) Every person is deemed to hold it.\n\n"
        "Section 96 of IRPA applies here.\n\nThe officer then applied section 97 to the facts."
    )
    r = _get(_rows(t), "section 97")
    assert (r.result_rule, r.law_id) == ("context:6", "acts/I-2.5")


def test_rule_6_never_gives_the_charter_by_a_nearby_mention():
    # TEST_13 n=30: a grievance "section 29" (National Defence Act) after a Charter mention
    t = "[1] Section 7 of the Charter was raised.\n[2] He filed a grievance under section 29 before the Chief of the Defence Staff."
    assert _get(_rows(t), "section 29").law_id is None


def test_rule_6_no_regulation_when_a_named_act_has_the_section():
    # TEST_13 n=59: IRPR named in a pinpoint near a PRRA "section 97" harm (IRPA s. 97)
    t = (
        "[1] Section 96 of IRPA and section 3 of the Citizenship Act were argued.\n[2] x.\n[3] y.\n"
        "[4] The officer applied subsection 230(1) of the Immigration and Refugee Protection Regulations.\n"
        "[5] The PRRA found no section 97 risk."
    )
    r = _get(_rows(t), "section 97")
    assert r.law_id != "regulations/SOR-2002-227"
