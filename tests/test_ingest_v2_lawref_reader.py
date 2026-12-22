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
