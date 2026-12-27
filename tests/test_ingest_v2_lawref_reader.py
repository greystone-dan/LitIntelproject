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


def test_there_is_one_criminal_code():
    assert refs("Section 193 of the Criminal Code (Man.) was in question.", date="1990-05-05") == [("193", CC)]
    assert refs("It is an offence under s. 498 of the Cr. Code.", date="1990-05-05") == [("498", CC)]


def test_a_word_cut_by_a_soft_hyphen_is_read_whole_and_keeps_its_place():
    text = "It was an offence under sec\u00adtion 251 of the Crimi\u00adnal Code, and section 5 of the Trade\u00admarks Act."
    got = [(text[r.start:r.end], r.address, r.law) for r in reader.read(text, "SCC", "1990-05-05")]
    assert got == [("sec\u00adtion 251", "251", CC), ("section 5", "5", "acts/T-13")]


def test_the_constitution_acts():
    assert refs("Section 91 of the Constitutional Act, 1867 and section 35 of the Constitutional Act, 1982.") == [("91", "acts/CONST-1867"), ("35", CHARTER)]
    text = "The province may legislate on timber under the Constitution Act, 1982, and on management and sale of public lands (s. 92(5) of the Constitution)."
    assert refs(text)[-1] == ("92(5)", "acts/CONST-1867")
    text = "Schedule B to the Canada Act 1982 (U.K.), 1982, c. 11 [Constitution Act, 1982]. Rights are recognized by subsection 35(1) of the Constitution Act, 1982."
    assert refs(text)[-1] == ("35(1)", CHARTER)


def test_the_charter_of_the_french_language():
    assert sections("Her children qualify under s. 73(2) of the Charter of the French language.", court="SCC") == [("73(2)", "prov/QC/charter-french-language")]


def test_words_that_only_say_whose_law_it_is_are_not_a_law():
    assert refs("The Act was copied from an Ontario Act of the like import.", court="SCC", date="1918-04-15") == []
    assert refs("This Act shall be construed with the Special Act, and s. 6 of the Special Act prevails.", court="SCC", date="1990-04-15") == [("6", None)]
    assert refs("Section 23 of the Manitoba Act, 1870 protects both languages.") == [("23", "unknown/manitoba-act-1870")]
    text = "Section 23 of the Manitoba Act, 1870 is entrenched. Section 23 of the Manitoba Act binds the Legislature."
    assert refs(text)[-1] == ("23", "unknown/manitoba-act-1870")


def test_the_federal_act_is_never_the_provincial_one():
    text = "The Corporations Tax Act, 1972, S.O. 1972, c. 143 (the Act) applies. The wording of s. 45 of the provincial Act differs from s. 36(1) of the federal Act."
    got = dict(sections(text, court="SCC", date="1988-10-20"))
    assert got["45"].startswith("prov/ON/") and not (got["36(1)"] or "").startswith("prov/")


def test_the_hague_conventions_are_told_apart():
    name = "Hague Convention on Protection of Children and Co-operation in Respect of Intercountry Adoption"
    assert refs(f"The framework of the {name} was not followed.") == [(None, "int/hague-adoption")]
    assert refs("The international adoption did not respect Article 4 of the Hague Convention.") == [("4", "int/hague-adoption")]
    assert refs("The child was abducted. Article 3 of the Hague Convention applies.") == [("3", "int/hague-child-abduction")]


def test_a_policys_own_numbers_are_not_sections_of_an_act():
    assert refs("See Treasury Board of Canada, Policy on Access to Information, sections 3.1, 6.2.1 and 6.2.2.") == []


def test_a_numbered_regulation_without_its_title():
    text = "The Alberta Architects Act was amended. Section 39(3) of the Architects Act and Regulation 175/83, s. 11(1) impose a duty on the Board."
    assert refs(text, court="SCC", date="1989-10-12")[-2:] == [("39(3)", "prov/AB/A-44"), ("11(1)", "prov/AB/regulation-175-83")]


def test_an_amending_act_without_its_first_word():
    got = sections("Statutes Cited\nAct to Amend the Canada Shipping Act (Maritime Liability), S.C. 1998, c. 6, s. 2.", court="SCC")
    assert got[0][0] == "2" and "amend" in got[0][1]


def test_printers_notes_after_a_bracket():
    assert refs("[NOTE : not included here.] 2014, ch. 20, art. 101 2016, ch. 12, art. 70\nReporting accounts") == []


def test_a_title_that_starts_at_its_quote():
    text = 'The "Workmen\'s Compensation Act" applies. By section 9 of the "Workmen\'s Compensation Act" the right is lost.'
    assert refs(text, court="SCC", date="1930-10-12")[-1] == ("9", "unknown/workmen-s-compensation-act")


def test_a_title_joined_by_and():
    text = "He was charged under section 150(1) of the Lands and Forests Act."
    assert refs(text, court="SCC", date="1985-11-21") == [("150(1)", "unknown/lands-and-forests-act")]


def test_the_criminal_law_of_another_country():
    assert refs("He was convicted under Article 310 of the Criminal Law of the People's Republic of China.")[0][1].startswith("foreign/")


def test_a_section_since_repealed_still_belongs_to_the_law_the_decision_cites_it_with():
    text = "The Customs Act applies. The charge is laid under subsection 3 of section 193 of the Customs Act and section 193 of the Customs Act is strict. Section 193 is in these words. The Criminal Code is not in issue."
    assert sections(text, court="SCC", date="1938-06-23") == [("193(3)", "acts/C-52.6"), ("193", "acts/C-52.6"), ("193", "acts/C-52.6")]


def test_a_law_named_once_does_not_collect_loose_sections():
    text = "Counsel compared the Virginia Supreme Court Rules. Is Rule 75B justified by s. 1 of the Canadian Charter of Rights and Freedoms?"
    assert ("75B", None) in refs(text, court="SCC", date="1989-04-20")


def test_an_act_as_amended_by_another():
    text = 'The Canada Shipping Act, R.S.C. 1985, c. S-9, as amended by an Act to Amend the Canada Shipping Act (Maritime Liability), S.C. 1998, c. 6 (the "Act"). Section 577(1) of the Act applies.'
    assert sections(text)[-1] == ("577(1)", "acts/S-9")


def test_a_lettered_paragraph_of_a_treaty_article():
    assert sections("See subsection 577(1) of the Canada Shipping Act and paragraph 1(b) of Article 2 of the Hague-Visby Rules.")[-1] == ("2(1)(b)", "int/hague-visby")


def test_the_plan_is_the_canada_pension_plan():
    text = "He applied under the Canada Pension Plan. His disability was not severe within the meaning of section 42 of the Plan. The Plan pays benefits."
    assert sections(text) == [("42", "acts/C-8")]


def test_a_law_with_its_owner_before_it():
    assert sections("New facts under Rule 59.06(2)(a) of Ontario's Rules of Civil Procedure, RRO 1990, Reg 194, are rare.") == [("59.06(2)(a)", "prov/ON/RRO-1990-Reg-194")]


def test_whole_titles_not_their_last_words():
    want = {
        "It is a crime under section 58 of the Offences against the Person Act.": "offences-against-the-person-act",
        "See section 7 of The Payment of Wages Act.": "payment-of-wages-act",
        "See section 25 of The Provincial Lands Act.": "provincial-lands-act",
        "See section 13 of the Provincial Court Judges Act.": "provincial-court-judges-act",
        "Surety bond\u2014Lien\u2014Land Settlement Act, s. 9.": "land-settlement-act",
    }
    for text, law in want.items():
        assert [x[1].split("/")[1] for x in sections(text, court="SCC", date="1960-01-01")] == [law], text


def test_a_heading_in_capitals_is_not_a_title():
    assert refs("ARTICLE 803 OF THE CHARTER\nThe city may impose a special tax.", court="SCC", date="1975-12-17") in ([("803", None)], [])


def test_other_countries_and_later_constitution_acts():
    text = "Trade Marks Act, 1938 (U.K.) was compared. Opposition was based on section 22 of the Trade-marks Act."
    assert refs(text)[-1] == ("22", "acts/T-13")
    assert sections("Section 91 of the British North America Act, 1867 (U.K.) and section 1 of the British North America Act, 1930 (U.K.), c. 26.") == [("91", "acts/CONST-1867"), ("1", "unknown/british-north-america-act-1930")]


def test_a_reference_case_is_not_the_law_it_is_named_after():
    text = (
        "In Reference re Securities Act, 2011 SCC 66, the scheme failed. See Reference re: Patented Medicines (Notice of Compliance) Regulations, at para. 4, Re Residential Tenancies Act, 1979, supra, "
        "and Canada (Adjudicator appointed under the Canada Labour Code), [1989] 2 F.C. 289. Section 5 of the Interest Act applies."
    )
    assert refs(text) == [("5", "acts/I-15")]


def test_the_owner_of_a_law_is_not_part_of_its_title():
    assert refs("It was produced in answer to the Applicants' Access to Information Act request.") == [(None, "acts/A-1")]
    assert sections("Section 5 of Ontario's Limitations Act and art. 1457 of Quebec's Civil Code apply.") == [("5", "prov/ON/2002-24"), ("1457", "prov/QC/ccq")]


def test_a_protocol_of_the_parties_is_not_a_treaty():
    assert refs("Canada provided the draft Regulatory Phase Protocol to the NCC for comment. The Protocol on Email Communications with Clients applies.") == []
    assert refs("The Protocol against the Smuggling of Migrants by Land, Sea and Air applies.")[0][1].startswith("int/protocol-against-the-smuggling")


def test_a_regnal_year_with_an_arabic_number():
    text = "Constitution Act, 1982, s. 35. Act to establish Public Schools in every District, 47 Geo. 3, c. 6, ss. 2, 4. Marine Insurance Act, 19 Geo. 2, c. 37, s. 1. Copyright Act, 1911 (U.K.), 1 & 2 Geo. 5, c. 46, s. 18."
    got = sections(text, court="SCC", date="1987-06-25")
    assert got[0] == ("35", "acts/CONST-1982") and [a for a, _ in got[1:]] == ["2", "4", "1", "18"]
    assert not any(law.startswith(("acts/", "prov/")) for _, law in got[1:])


def test_nobody_calls_the_charter_the_act():
    assert ("26", "acts/CONST-1982") not in sections("The Charter was argued. Section 7 of the Charter is engaged. Section 26 of the Act allows the seizure.")


def test_a_division_of_a_french_act_is_not_a_section():
    assert sections("La Charte, article 7, s'applique. Il est en d\u00e9tention au titre de la section 9 de la partie 1 de la Loi.") == [("7", "acts/CONST-1982")]


def test_paragraphs_of_decisions_and_papers():
    text = "The Patent Act applies. See Free World Trust, 2000 SCC 66 at paras. 31(f), 68(4) and Smith, 2010 FC 119 at para 33(6), and the affidavit (Durant Affidavit, para. 5(k))."
    assert refs(text) == [(None, "acts/P-4")]
    assert sections("The IRPA at para 37(1)(b) says so. The test is set out at paragraph 37(1)(a).") == [("37(1)(b)", "acts/I-2.5"), ("37(1)(a)", "acts/I-2.5")]


def test_a_settlement_agreement_s_own_sections():
    text = "The Settlement Agreement is fair. " * 6 + "Changes need no approval (Sections 12.01-12.02)."
    assert not any(law for a, law in refs(text) if a)


def test_a_case_name_does_not_move_a_title_to_its_province():
    text = "As held in Reference re Young Offenders Act (P.E.I.), [1991] 1 S.C.R. 252, judges are independent. Section 3 of the Young Offenders Act applies."
    assert sections(text, court="SCC", date="1992-06-01") == [("3", "acts/Y-1")]


# ---- links that were right and got lost in reader 1.0.3 (the Reviewer's stop of 2026-12-27)
FCR, FCA_ACT, CONST67 = "regulations/SOR-98-106", "acts/F-7", "acts/CONST-1867"

KEPT = [
    ("The power is in section 91 of the B.N.A. Act, not in the lease.", [("91", CONST67)]),
    ("The power is in section 91 of the B. N. A. Act, not in the lease.", [("91", CONST67)]),
    ("Federal Courts Rules, SOR/98-106 [FCR]. The motion fails under section 151 of the FCR.", [("151", FCR)]),
    ("The Federal Courts Act applies. That falls within paragraph 18.1(4)(d) of the FCA.", [("18.1(4)(d)", FCA_ACT)]),
    ("Le refus est fond\u00e9 sur l'article 25 de la LAI.", [("25", "acts/A-1")]),
    ("The Canadian Charter of Rights and Freedoms was argued. He brought a section 7 Charter application.", [("7", CHARTER)]),
    ("The Hague-Visby Rules and section 43 of the Marine Liability Act apply.", [("43", "acts/M-0.7")]),
    ("The Criminal Code applies. That is an offence under section 145 of the Criminal code.", [("145", CC)]),
    ("Subsection 19(1) of the Financial Administration Act.Subsection 295(3) of the Income Tax Act differs.", [("19(1)", "acts/F-11"), ("295(3)", "acts/I-3.3")]),
    ("129 Similarly, s. 8 of the Canadian Charter of Rights and Freedoms protects privacy.", [("8", CHARTER)]),
]


@pytest.mark.parametrize("text,want", KEPT)
def test_a_right_link_is_not_lost(text, want):
    assert sections(text) == want


def test_an_article_of_a_treaty_and_a_section_of_the_act_are_two_references():
    text = f"The Immigration and Refugee Protection Act, SC 2001, c 27 (IRPA) governs. Section 97 of the IRPA is next. He is excluded under Article 1E of the Refugee Convention and section 98."
    assert sections(text) == [("97", IRPA), ("1E", "int/refugee-convention"), ("98", IRPA)]


def test_the_whole_act_and_its_regulations_are_both_named():
    got = refs("The scheme of the Income Tax Act and Regulations is clear. The Food and Drugs Act and Regulations say the same.")
    assert got == [(None, "acts/I-3.3"), (None, "regulations/C.R.C.,_c._945"), (None, "acts/F-27"), (None, "regulations/C.R.C.,_c._870")]


def test_a_part_of_a_law_is_a_reference_to_that_law():
    text = "The Canada Labour Code, RSC 1985, c L-2 (the Code) governs. Section 240 of the Code was used. The complaint falls under Part III of the Code."
    assert refs(text)[-1] == (None, "acts/L-2")


def test_two_short_names_joined_by_and_are_two_laws():
    got = refs("See section 11 of the IRPA and section 28 of the IRP Regulations. The officer applied the IRPA and IRP Regulations.")
    assert {law for _, law in got} == {IRPA, IRPR}


def test_the_chapter_that_made_the_change_is_not_the_law_of_the_next_section():
    text = f"The Immigration and Refugee Protection Act, SC 2001, c 27 governs. Section 96 of that Act and s. 97 of the Immigration and Refugee Protection Act apply. As stated in s. 25(1.3), added in 2010 (S.C. 2010, c. 8), s. 25(1) is not a refugee process."
    assert sections(text)[-1] == ("25(1)", IRPA)


def test_one_mention_of_the_former_rules_does_not_move_the_others():
    text = "Rule 317 of the Federal Court Rules applies. The words come from the former Federal Court Rules, C.R.C., c. 663."
    assert sections(text, date="2025-07-24") == [("317", FCR)]


def test_paragraphs_listed_with_bare_numbers_are_paragraphs_of_a_pleading():
    text = "The Customs Act, RSC 1985, c 1 (2nd Supp) governs. Section 110 of the Customs Act was used. I strike paragraphs 1(b), 1(c), 9, 10 and 17 of the claim filed here."
    assert sections(text) == [("110", "acts/C-52.6")]


def test_the_printer_s_note_with_a_schedule_is_not_a_reference():
    text = "Limitations Act, 2002, S.O. 2002, c. 24, Sched. B\nA proceeding shall not be commenced late. 2002, c. 24, Sched. B, s. 4.\nThe claim is late."
    assert sections(text) == []


MORE_KEPT = [
    ("The Access to Information Act (the Act) governs. It is exempt from disclosure under subsection 20(1) of the Act. Orders issue today.", [("20(1)", "acts/A-1")]),
    ("The Canada Elections Act (the Act) governs. The advice of September 7, 2008 contravened section 56.1 of the Act.", [("56.1", "acts/E-2.01")]),
    ("The Immigration and Refugee Protection Act governs. Section 108 of the Immigration and Refugee Protection Act applies. There are post-section 108 steps.", [("108", IRPA), ("108", IRPA)]),
    ("The Immigration and Refugee Protection Act governs. A person inadmissible under sections 34, 35 or 37 (Faster Removal of Foreign Criminals Act, S.C. 2013, c. 16) is barred.", [("34", IRPA), ("35", IRPA), ("37", IRPA)]),
    ("You will leave Canada as required by paragraph R216(1)(b) of the IRPR.", [("216(1)(b)", IRPR)]),
    ("The Canadian Bill of Rights was argued. The provisions of s. 2(b) of the Bill are read in that light.", [("2(b)", "acts/C-12.3")]),
]


@pytest.mark.parametrize("text,want", MORE_KEPT)
def test_a_right_link_is_not_dropped_as_a_paper_or_a_note(text, want):
    assert sections(text) == want


def test_a_title_with_a_footnote_number_and_a_title_without_its_year():
    assert refs("It meets the requirements of the Canadian Environmental Assessment Act1; the Migratory Birds Convention Act applies too.", date="2001-02-23") == [(None, "acts/C-15.2"), (None, "acts/M-7.01")]


def test_a_section_in_brackets_backs_the_one_law_named_before_it():
    text = "The Criminal Code applies to all of this. The Immigration and Refugee Protection Act binds Her Majesty (s. 2). Section 7 of the Criminal Code is not in play."
    r = reader.Reader(text, "FC", "2015-06-01")
    r.refs()
    (x,) = [x for x in r.groups if x.g.pins[0].address == "2"]
    two = [x for x in r.groups if x.g.pins[0].address == "7"][0]
    # two laws stand before the bracket, so it backs neither
    assert r._cited_for(x) is None and r._cited_for(two) is None
    alone = reader.Reader(text.partition("this. ")[2], "FC", "2015-06-01")
    alone.refs()
    assert alone._cited_for([x for x in alone.groups if x.g.pins[0].address == "2"][0]) == IRPA


OAS = "acts/O-9"
SHORT_NAMES = [
    ("The Canada Labour Code (the Labour Code) governs. He relies on section 240 of the Labour Code.", [("240", "acts/L-2")]),
    ("The Immigration and Refugee Protection Act, SC 2001, c 27 (the Act) and its regulations (the IRPR) govern. See section 216 of the IRPR.", [("216", IRPR)]),
    ("The Income Tax Act (the Act) governs. He wrote of rights under section 25 of the [IRPA], he said. See section 152 of the Act.", [("25", IRPA), ("152", "acts/I-3.3")]),
    ("They moved under rule 369 of the federal courts rules.", [("369", FCR)]),
    ("Section 41 of the Official Language Act applies.", [("41", "acts/O-3.01")]),
    ("The Criminal Code governs. At p. 340, s. 24(2) of the Criminal Code cannot help.", [("24(2)", CC)]),
    ("A complaint under section 41 of the Canadian Human Rights Act, RSQ 1985, c H-6 was open.", [("41", "acts/H-6")]),
    ("Old Age Security Act, RSC 1985, c O-9 (the Act). A person under section 40(1)(a) of the Act\u2014when resident\u2014may apply.", [("40(1)(a)", OAS)]),
]


@pytest.mark.parametrize("text,want", SHORT_NAMES)
def test_a_short_name_the_decision_declares_is_that_law(text, want):
    assert sections(text) == want


PAPERS = [
    "The Criminal Code governs. Section 7 of the Criminal Code was argued. The complaint is about clause 2(a) of the order made in May.",
    "The Trade-marks Act governs. Section 7 of the Trade-marks Act was argued. See paragraph 4(b) of the amended claim and paragraph 13(5)(a) of the Raza decision.",
    "The Corrections and Conditional Release Act governs. Section 24 of the Corrections and Conditional Release Act was argued. See paragraph 6(a) of the Information Circular.",
    "The Income Tax Act governs. Section 7 of the Income Tax Act was argued. See paragraphs 20(b) and (c) of the reply to the notice of appeal.",
    "The Council enacted the Blue River First Nation Constitution (the Constitution) in May. The Constitution Act, 1982 is not in issue. See subsection 49(1) of the Constitution.",
]


@pytest.mark.parametrize("text", PAPERS)
def test_a_clause_of_an_order_a_pleading_or_a_nation_s_own_constitution_is_not_law(text):
    assert len(sections(text)) == text.count("Section 7 of") + text.count("Section 24 of")


def test_a_notice_or_a_step_under_the_act_is_not_a_section_of_the_paper():
    text = "The Access to Information Act governs. Section 32 of the Access to Information Act was used. He had notice under subsection 29(1) of a decision to disclose."
    assert [a for a, _ in sections(text)] == ["32", "29(1)"]
