"""Statute wave R1 (resolve: names): the whole Justice Laws list, the decision's own short names, provincial and foreign
citations, repealed federal Acts. Sentences are taken from the 2026-11-30 audit and the E5 carry-over notes."""
from backend.ingest_v2.citations import read_citations
from backend.ingest_v2.law_resolve import act_words, learn_short_names


def _rows(text: str, year: int = 2010):
    res = read_citations(text, "FC", "en", own_citation=None, decision_year=year)
    return {r.text: r for r in res.rows if r.kind == "statute"}


def test_act_words():
    assert act_words("section 172 of the CTA") == "CTA"
    assert act_words("s. 30(3) of the Act") == "Act"
    assert act_words("Labour Code") == "Labour Code"  # "La" is not an article
    assert act_words("Legal Profession Act") == "Legal Profession Act"
    assert act_words("s. 11(b)") == ""


def test_defined_short_name_after_a_title():
    t = (
        "[1] This appeal is brought under the Canada Transportation Act, S.C. 1996, c. 10 [CTA]. "
        "[2] The Agency acted under section 172 of the CTA."
    )
    r = _rows(t)["section 172 of the CTA"]
    assert (r.result, r.result_rule, r.law_id) == ("defined", "R1_defined_short_name", "acts/C-10.4")


def test_the_access_act_and_the_act_defined():
    t = (
        "[1] The Access to Information Act, R.S.C. 1985, c. A-1 (the Access Act) applies. "
        "[2] Section 69(1) of the Access Act was cited."
    )
    assert _rows(t)["Section 69(1) of the Access Act"].law_id == "acts/A-1"
    t2 = "[1] The Citizenship Act, R.S.C. 1985, c. C-29 (the Act) applies, and IRPA is mentioned. [2] Subsection 5(1) of the Act."
    r = _rows(t2)["Subsection 5(1) of the Act"]
    assert (r.result, r.law_id) == ("defined", "acts/C-29")


def test_the_act_used_before_its_definition_is_not_resolved_by_it():
    t = "[1] Subsection 5(1) of the Act is in issue. [2] The Citizenship Act, R.S.C. 1985, c. C-29 (the Act) applies."
    assert _rows(t)["Subsection 5(1) of the Act"].result_rule != "R1_defined_short_name"


def test_a_short_name_defined_for_two_laws_is_not_used():
    t = (
        "[1] The Citizenship Act, R.S.C. 1985, c. C-29 (the Act) and later the Privacy Act, R.S.C. 1985, c. P-21 (the Act). "
        "[2] Section 8 of the Act."
    )
    assert "Act" not in learn_short_names(t)
    assert all(r.result_rule != "R1_defined_short_name" for r in _rows(t).values())


def test_a_bracket_far_from_any_title_is_not_a_short_name():
    t = "[1] The Canada Transportation Act, S.C. 1996, c. 10 applies to the review of the decision made by the Agency [Decision]."
    assert "Decision" not in learn_short_names(t)


def test_provincial_citation_is_not_federal():
    # audit: "Interpretation Act, R.S.Y. 1986, c. 93, s. 10" was read as the federal Interpretation Act
    rows = _rows("[1] Under the Interpretation Act, R.S.Y. 1986, c. 93, s. 10, the word applies.")
    name = [r for t, r in rows.items() if "Interpretation Act" in t][0]
    assert (name.result, name.law_id) == ("not_federal", None)
    assert (rows["s. 10"].result, rows["s. 10"].result_rule) == ("not_federal", "R1_section_after_title")


def test_province_in_a_title_not_in_the_list():
    r = _rows("[1] Section 7 of the Civil Code of Québec applies.")["Section 7 of the Civil Code of Québec"]
    assert r.result == "not_federal"


def test_repealed_federal_act_is_named_without_an_id():
    r = _rows("[1] Section 46.01 of the Immigration Act was relevant.", 2001)["Section 46.01 of the Immigration Act"]
    assert (r.result, r.law_id, r.law_note) == ("named", None, "federal_not_in_current_list")


def test_title_shared_by_two_laws_is_unresolved_with_both():
    r = _rows("[1] See section 12.1 of the Public Service Employment Act.")["section 12.1 of the Public Service Employment Act"]
    assert r.result == "unresolved" and set(r.law_candidates) == {"acts/P-33", "acts/P-33.01"}


def test_names_cut_before_of_are_repaired_not_dropped():
    # E5 carry-over: real laws wrongly dropped on TEST_9
    rows = _rows("[1] The Military Rules of Evidence, rule 5, apply. The Forest Practices Code of British Columbia Act, section 3.")
    assert rows["Military Rules of Evidence"].law_id == "regulations/C.R.C.,_c._1049"
    assert rows["rule 5"].law_id == "regulations/C.R.C.,_c._1049"
    assert rows["Forest Practices Code of British Columbia Act, section 3"].result == "not_federal"


def test_list_item_v_is_not_a_case_name():
    # E5 carry-over: "a judge who receives a salary under the Judges Act,\nv. a military judge" was dropped as a case name
    rows = _rows("[1] iv. a judge who receives a salary under the Judges Act,\nv. a military judge within the meaning of the Act.")
    assert any("Judges Act" in t for t in rows)


def test_title_ending_inside_a_longer_title_is_not_learned():
    # "Freedom of Information and Protection of Privacy Act (“FOIPP”)" is not the federal Privacy Act
    t = "[1] The delegate issued a notice under s. 56(3) of the Freedom of Information and Protection of Privacy Act (“FOIPP”)."
    sn = learn_short_names(t).get("FOIPP")
    assert sn is None or sn.law_id is None


def test_generic_short_name_needs_the_section_to_exist():
    t = "[1] This is an application under s 18.1 of the Federal Courts Act, RSC 1985, c F-7 [Act]. [2] Subsection 52(5) of the Act applies."
    rows = _rows(t)
    assert rows["s 18.1 of the Federal Courts Act"].law_id == "acts/F-7"
    assert all(r.result_rule != "R1_defined_short_name" for k, r in rows.items() if "52(5)" in k)


def test_misprinted_title_is_not_called_repealed():
    # "Immigration Refugee Protection Act, SC 2001, c 27 [IRPA]" (word "and" missing) is the current IRPA, not a repealed Act
    sn = learn_short_names("found her inadmissible under paragraph 34(1)(f) of the Immigration Refugee Protection Act, SC 2001, c 27 [IRPA] for")
    assert "IRPA" not in sn or sn["IRPA"].kind != "repealed"


def test_citation_number_settles_a_misprinted_title():
    sn = learn_short_names("under subsection 6(1) of the Patent Medicine (Notice of Compliance) Regulations, SOR/93-133 [the “Regulations”] in")
    assert sn["Regulations"].law_id == "regulations/SOR-93-133"


def test_citation_number_must_fit_the_title():
    # "Immigration Act, R.S.C. 1985, c. I-7": c. I-7 is the Indian Oil and Gas Act, so the number is a misprint
    rows = _rows("[1] He was reported under subparagraph 27(1)(d) of the now repealed Immigration Act, R.S.C. 1985, c. I-7, and an inquiry was held.", 2003)
    assert all(r.law_id != "acts/I-7" for r in rows.values())


def test_two_laws_one_title_settled_by_the_year_printed():
    rows = _rows("[1] See section 30 of the Public Service Employment Act, S.C. 2003, c. 22, ss. 12, 13 [PSEA].")
    assert any(r.law_id == "acts/P-33.01" for r in rows.values())


def test_province_in_a_case_name_is_not_a_provincial_law():
    t = "[1] The issue was whether Reference re ss. 193 and 195.1(1)(c) of the Criminal Code (Man.), [1990] 1 S.C.R. 1123 applied."
    assert all(r.result != "not_federal" for k, r in _rows(t).items() if "Criminal Code" in k)


def test_constitutional_statutes_with_a_province_name_are_not_provincial():
    # Reviewer, TEST_3: the Manitoba Act, 1870 (R.S.C. 1985, App. II, No. 8) was marked not_federal
    rows = _rows("[1] The land grant in s. 31 of the Manitoba Act, 1870 was not implemented. Section 32 of the Manitoba Act also applies.", 2013)
    assert all(r.result != "not_federal" for r in rows.values())
    assert (rows["Section 32 of the Manitoba Act"].result, rows["Section 32 of the Manitoba Act"].law_note) == ("named", "constitution_not_in_list")
