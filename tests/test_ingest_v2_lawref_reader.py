"""The law reader (backend/ingest_v2/lawref) on short made-up sentences: which numbers are law references, and which law each one means."""

import pytest

from backend.ingest_v2.lawref import reader


def refs(text, court="FC", date="2015-06-01"):
    return [(r.address, r.law) for r in reader.read(text, court, date)]


def sections(text, **kw):
    return [x for x in refs(text, **kw) if x[0]]


IRPA, IRPR, CHARTER, CC = "acts/I-2.5", "regulations/SOR-2002-227", "acts/CONST-1982", "acts/C-46"

NAMED = [
    ("He applied under section 25 of the Immigration and Refugee Protection Act, SC 2001, c 27.", [("25", IRPA)]),
    ("sections 96 and 97 of the Immigration and Refugee Protection Act", [("96", IRPA), ("97", IRPA)]),
    ("les articles 96 à 98 de la Loi sur l'immigration et la protection des réfugiés", [("96", IRPA), ("98", IRPA)]),
    ("the Immigration and Refugee Protection Act, SC 2001, c 27 (the Act). The officer relied on s. 34(1)(f) of the Act.", [("34(1)(f)", IRPA)]),
    ("Income Tax Act, R.S.C., 1985, c. 1 (5th Supp.), ss. 152(4), 165.", [("152(4)", "acts/I-3.3"), ("165", "acts/I-3.3")]),
    ("Bankruptcy Act, R.S.C., 1985, c. B-3, ss. 67 , 68 .", [("67", "acts/B-3"), ("68", "acts/B-3")]),
    ("sections 496-7 of the Criminal Code", [("496", CC), ("497", CC)]),
    ("s. 7 of the Canadian Charter of Rights and Freedoms and s. 672.54 of the Criminal Code", [("7", CHARTER), ("672.54", CC)]),
    ("subsection (2) of section 18.1 of the Federal Courts Act", [("18.1(2)", "acts/F-7")]),
    ("Rule 81(1) of the Federal Courts Rules, SOR/98-106", [("81(1)", "regulations/SOR-98-106")]),
    ("Article 1F(b) of the Convention Relating to the Status of Refugees", [("1F(b)", "int/refugee-convention")]),
    ("sec. 12, ch. 89, Statutes of Canada, 1912, forbids it", [("12", "old/s-1912-c-89")]),
    ("s. 5 of the Assessment Act, R.S.O. 1990, c. A.31", [("5", "prov/ON/A-31")]),
    ("article 1457 of the Civil Code of Québec", [("1457", "prov/QC/ccq")]),
]


@pytest.mark.parametrize("text,want", NAMED)
def test_a_reference_that_names_its_law(text, want):
    assert sections(text) == want


NOT_LAW = [
    "See Smith v. Canada, 2010 FC 12 at paragraph 34.",
    "The affidavit, at paragraph 12, says otherwise.",
    "[1990] 2 S.C.R. 217, at p. 220",
    "clause 7 of the lease and section 4 of the collective agreement",
    "the body section 12 of the plug",
    "Wigmore on Evidence, vol. 3, § 826, at p. 351",
    "[Repealed, 2001, c. 10, s. 2]",
    "He lives at Section 99 Bank Street.",
    "Reference re Pan-Canadian Securities Matters, at para. 54",
    "amended by 56 V. c. 29 and by 5 & 6 Edw. VII",
]


@pytest.mark.parametrize("text", NOT_LAW)
def test_numbers_that_are_not_law_references(text):
    assert refs(text) == []


def test_the_act_inside_a_quoted_regulation_is_the_parent_act():
    text = (
        "Immigration and Refugee Protection Regulations, SOR/2002-227\n"
        "87.1 (1) For the purposes of subsection 12(2) of the Act, the Canadian experience class is prescribed.\n"
    )
    assert ("12(2)", IRPA) in refs(text)


def test_a_section_the_defined_act_does_not_have_goes_to_the_older_act_that_has_it():
    text = (
        "The claim was made under the Immigration and Refugee Protection Act, SC 2001, c 27 (the Act). Earlier cases applied subsection 69.1(11) of the "
        "Immigration Act, R.S.C. 1985, c. I-2.\nIn that case the judge wrote: the duty under paragraph 69.1(11)(b) of the Act is to give reasons.\n"
    )
    assert ("69.1(11)(b)", "old/immigration-act") in refs(text, date="2005-11-16")


def test_a_bare_section_follows_the_law_the_decision_is_about():
    text = (
        "The Applicant asked for relief under section 25 of the Immigration and Refugee Protection Act, SC 2001, c 27 (IRPA).\n"
        "[2] Section 25 lets the Minister grant an exemption on humanitarian and compassionate grounds.\n"
    )
    assert refs(text)[-1] == ("25", IRPA)


def test_an_unplaced_section_says_so():
    out = [r for r in reader.read("Section 14 requires a public consultation.", "FC", "2015-06-01") if r.address]
    assert len(out) == 1 and out[0].law is None and out[0].reason in ("no_law_named", "no_clear_law", "two_laws_fit")


def test_offsets_point_at_the_printed_words():
    text = "He relied on\u00a0section\u00a097 of the\nImmigration and Refugee Protection Act, not on “s. 96”."
    for r in reader.read(text, "FC", "2015-06-01"):
        assert r.address is None or r.address in text[r.start:r.end]


def test_a_page_mark_inside_a_title_does_not_break_it():
    assert ("91(27)", "acts/CONST-1867") in refs("under s. 91(27) of the British North\n[page 300]\nAmerica Act, 1867", court="SCC", date="1979-05-01")


@pytest.mark.parametrize(
    "text",
    [
        "Part 2 of the Greenhouse Gas Pollution Pricing Act",
        "Parts 1 and 2 of the Greenhouse Gas Pollution Pricing Act",
        "Division 4 of the Immigration and Refugee Protection Act",
        "Schedule 1 of the Bank Act",
        "Babcock at para. 22 of the reasons, under the Canada Evidence Act",
    ],
)
def test_a_part_or_a_schedule_is_not_a_section(text):
    assert sections(text) == []


def test_a_paragraph_of_a_decision_beside_a_section():
    assert sections("Babcock at para. 22, section 39 of the Canada Evidence Act applies") == [("39", "acts/C-5")]


def test_an_item_of_a_schedule_is_not_the_section_with_that_number():
    (r,) = [x for x in reader.read("added to paragraph 2(e) of Part I of Schedule VI to the Excise Tax Act", "FCA", "2020-02-07") if x.address]
    assert (r.law, r.reason) == ("acts/E-15", "only_in_schedule")


def test_a_common_provincial_title_goes_to_the_province_the_decision_is_about():
    assert refs("ON APPEAL FROM THE SUPREME COURT OF NOVA SCOTIA. By s. 44 of the Judicature Act", court="SCC", date="1897-05-01") == [("44", "prov/NS/240")]
    assert refs("By s. 44 of the Judicature Act", court="SCC", date="1897-05-01") == [("44", "unknown/judicature-act")]
    assert refs("section 36.2 of the Canadian Transportation Act", date="2020-05-01") == [("36.2", "acts/C-10.4")]


def test_the_charter_of_a_city_is_not_the_canadian_charter():
    text = "Paragraph 33 of art. 521 of the Charter of the City of Montreal applies. The provisions of the Charter are clear; art. 524 of the Charter as well."
    assert "acts/CONST-1982" not in [law for _, law in refs(text, court="SCC", date="1985-04-24")]


def test_the_instruments_that_amended_a_regulation_do_not_take_its_short_name():
    text = 'the Patented Medicines (Notice of Compliance) Regulations, SOR/93-133, as amended SOR/98-166; SOR/99-379 (the "PM(NOC) Regulations"). Section 4 of the PM(NOC) Regulations'
    assert refs(text, date="2004-03-25")[-1] == ("4", "regulations/SOR-93-133")


def test_a_misprinted_title_is_still_the_stored_act():
    assert refs("subsection 3(2) of the Canada Recovery Benefit Act", date="2022-08-31") == [("3(2)", "acts/C-10.10")]
    assert ("267", "acts/B-9.8594") in refs("s 267 of the Budget Implementation Act, 2021, no. 1, SC 2021 c 23", date="2022-06-29")


def test_a_short_title_alone_is_a_reference_to_the_law():
    assert refs("The authority must be rooted in the CSIS Act.", court="FCA", date="2026-05-29") == [(None, "acts/C-23")]


# ---- names that went to the wrong law (Reviewer, 2026-12-22, and a check of every name in the library against its law)

def titles(text, court="SCC", date="2005-03-17"):
    r = reader.Reader(text, court, date)
    return [(x.address, r.law(x.law).title if x.law else None) for x in r.refs()]


def test_a_quebec_regulation_number_is_not_a_rule():
    text = "Charter of Rights, s. 2(b). Regulation respecting dairy products substitutes, R.R.Q. 1981, c. P-30, r. 15, s. 40(1)(c)."
    assert titles(text)[-1] == ("40(1)(c)", "Regulation respecting dairy products substitutes")
    assert "15" not in [a for a, _ in titles(text)]


def test_two_acts_of_one_chapter_keep_their_own_titles():
    assert titles("Ontario Energy Board Act, 1998, S.O. 1998, c. 15, Sch. B, s. 25.") == [("25", "Ontario Energy Board Act, 1998")]
    assert titles("the Canada-Austria Income Tax Convention, 1980, S.C. 1980-81-82-83, c. 44", court="FCA") == [(None, "Canada-Austria Income Tax Convention")]
    # the same Act under another wording keeps its text
    assert refs("s. 10 of An Act to Implement the North American Free Trade Agreement, S.C. 1993, c. 44") == [("10", "acts/N-23.8")]
    assert ("42", "acts/C-16.8") in refs("section 42 of the Canadian Forces Members and Veterans Re-establishment and Compensation Act, S.C. 2005, c. 21")


def test_a_rule_does_not_belong_to_an_act_or_a_treaty():
    text = ("under Rule 26 (possible exclusion under Article 1E of the Refugee Convention) and Rule 27 (issues relating to the integrity of the refugee protection system) "
            "of the Refugee Protection Division Rules, SOR/2012-256")
    assert ("27", "regulations/SOR-2012-256") in refs(text, date="2019-01-16")
    assert ("27", "int/refugee-convention") not in refs(text, date="2019-01-16")


def test_the_charter_of_a_city_has_its_own_name():
    assert titles("prescribed under arts. 1090 and 1092 of the Charter of the city of Montreal, 1960, S.Q. 1959-60, c. 102.", date="2017-10-13")[0] == ("1090", "Charter of the city of Montreal")


def test_short_rule_names_depend_on_the_decision():
    assert refs("Rule 11 of the RPD Rules", date="2010-01-05") == [("11", "regulations/SOR-2002-228")]
    assert refs("Rule 11 of the RPD Rules", date="2022-01-05") == [("11", "regulations/SOR-2012-256")]
    assert refs("Rule 17 of the Immigration Rules", date="2015-01-26") == [("17", "regulations/SOR-93-22")]
    assert refs("She previously complied with Immigration Rules.", date="2023-03-20") == []


def test_a_case_reporter_is_not_a_rule():
    assert refs("the rule in Browne v Dunn ((1893), 6 R. 67 (HL)); 9 Can. S. C. R. 12", date="2015-05-05") == []


def test_every_run_gives_the_same_answer():
    """A line that two laws share must not depend on the order Python happens to keep a set in."""
    import subprocess
    import sys

    line = "the head of a government institution shall refuse to disclose any record requested under this Act that contains information obtained in confidence from"
    code = f"from backend.ingest_v2.lawref import reader; t = 'The Privacy Act and the Access to Information Act apply.\\n{line}\\n(a) section 8 applies.'; print([(r.address, r.law, r.score) for r in reader.read(t, 'FC', '2010-01-01')])"
    out = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, env={"PYTHONHASHSEED": s, "PATH": ""}).stdout for s in ("0", "3")}
    assert len(out) == 1


def test_a_former_regulation_cited_by_its_number_is_not_todays():
    text = "pursuant to former Rule 2006 of the Federal Court Rules, C.R.C., c. 663. The requirement of former Rule 331A did not apply."
    assert refs(text, date="2011-07-07") == [("2006", "old/federal-court-rules"), ("331A", "old/federal-court-rules")]


def test_other_countries_and_books():
    assert refs("section 5 of the Djibouti Citizenship Act") == [("5", "foreign/djibouti-citizenship-act")]
    assert refs("section 3 of the Indian Citizenship Act") == [("3", "foreign/indian-citizenship-act")]
    assert refs("section 88 of the Indian Act") == [("88", "acts/I-5")]
    assert refs("Tremeear's Annotated Criminal Code") == []


def test_a_marginal_note_is_not_a_rule():
    assert refs("National Defence Act\nRules\n36. The Committee may make rules.", date="2015-05-05")[1:] == []


def test_a_short_name_after_two_laws_goes_to_the_one_it_fits():
    text = "subsection 33(1) of Commissioner's Standing Orders (Grievances and Appeals), found in the Royal Canadian Mounted Police Regulations, 2014, SOR/2014-281 [CSO Appeals]. See section 25 of the CSO Appeals."
    assert refs(text, date="2021-08-25")[-1] == ("25", "regulations/SOR-2014-289")


def test_former_rule_does_not_take_the_other_rules_with_it():
    got = refs("Costs are assessed under the Federal Court Rules, 1998. Current Rule 340 is more restrictive than former Rule 1214.", date="2002-12-23")
    assert ("340", "regulations/SOR-98-106") in got and ("1214", "old/federal-court-rules") in got


def test_court_rules_written_small():
    assert refs("The motion was brought under rule 66 of the Exchequer Court rules, which allowed it.", date="1965-01-09")[0] == ("66", "old/exchequer-court-rules")
    assert refs("The motion was brought under rule 66 of the Federal Courts rules, which allowed it.", date="2010-01-09")[0] == ("66", "regulations/SOR-98-106")


def test_a_case_named_after_a_law_is_not_a_reference_to_it():
    assert refs('It avoids the "adjudication of policy matters": Re B.C. Motor Vehicle Act, [1985] 2 S.C.R. 486, at p. 503.') == []
    assert refs("See Reference re ss. 193 and 195.1(1)(c) of the Criminal Code (Man.), [1990] 1 S.C.R. 1123.") == []
    assert refs("See Reference re Firearms Act (Can.), 2000 SCC 31.") == []
    assert refs("This is about section 5 of the Firearms Act, 1995, c. 39.") != []
    assert refs("The Minister acted re section 91 of the Criminal Code.") == [("91", "acts/C-46")]


def test_a_first_nations_own_election_act_is_not_the_provinces():
    text = "The Pelican Lake First Nation is in Saskatchewan. The First Nation held a vote. The First Nation relied on section 12(2) of the Election Act. An Ontario lawyer acted."
    assert refs(text)[0] == ("12(2)", "unknown/first-nation-election-act")


def test_a_province_law_made_after_the_decision_keeps_only_its_title():
    text = "This British Columbia action was started late under section 3 of the Limitation Act of British Columbia."
    assert refs(text, date="1985-05-05")[0] == ("3", "prov/BC/limitation-act")
