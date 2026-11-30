"""Statute wave E2: a row for every law reference, none for things that are not laws. Every sentence is taken from a
real decision in the open development set (shortened); none comes from a sealed test block."""

from backend.ingest_v2.citations import read_citations


def _read(text, year=2015):
    return read_citations(text, "FC", own_citation="2020 FC 1", decision_year=year)


def _laws(text, year=2015):
    return [r for r in _read(text, year).rows if r.kind == "statute"]


def _drops(text, year=2015):
    return {why: words for _s, _e, words, why in _read(text, year).not_laws}


def test_short_name_the_decision_defines_gets_a_row_with_its_words():
    text = "[2] The Canada Transportation Act, S.C. 1996, c. 10 (the CTA) applies.\n[3] Section 172 of the CTA gives the Agency power to inquire.\n"
    rows = [r for r in _laws(text) if r.provision == "172"]
    assert len(rows) == 1 and rows[0].text == "Section 172 of the CTA" and rows[0].rule == "E2_named_acronym"


def test_an_unknown_short_name_is_not_taken_without_a_definition():
    rows = [r for r in _laws("[1] See paragraph 15 of the RAD Decision. The Refugee Appeal Division (RAD) held otherwise.\n") if r.provision]
    assert all("RAD" not in r.text for r in rows)  # (RAD) follows a tribunal, not a law
    rows = [r for r in _laws("[1] The Canada Pension Plan, RSC 1985, c C-8 (CPP) says so. Pursuant to subsection 42(2) of the CPP, a person is disabled.\n") if r.provision]
    assert [r.text for r in rows] == ["subsection 42(2) of the CPP"]


def test_title_not_on_the_fixed_list_gets_a_row():
    rows = [r for r in _laws("[5] Paragraph 4(3)(c) of the Patent Rules and rule 403 of the Federal Court Rules, 1998 apply.\n") if r.provision]
    texts = {r.text for r in rows}
    assert "Paragraph 4(3)(c) of the Patent Rules" in texts and "rule 403 of the Federal Court Rules, 1998" in texts


def test_the_act_gets_a_row_with_the_act_words_even_when_no_law_is_known():
    rows = [r for r in _laws("[7] Section 132 of the Act directs the Board.\n") if r.provision]
    assert [r.text for r in rows] == ["Section 132 of the Act"] and rows[0].law_id is None


def test_bare_section_mentions_each_get_a_row_with_no_act_words():
    rows = [r for r in _laws("[9] A breach of s. 8 rights follows. Under s. 24(2) the evidence is excluded; see also subsection 84(2).\n") if r.provision]
    assert [(r.text, r.provision, r.rule) for r in rows] == [("s. 8", "8", "E2_bare"), ("s. 24(2)", "24(2)", "E2_bare"), ("subsection 84(2)", "84(2)", "E2_bare")]


def test_pointers_into_a_decision_are_not_law_rows():
    text = "[11] The Court said so (R. v. Grant, 2009 SCC 32, at para. 76). At paragraph 36 of her reasons the judge wrote more; see paras. 41-48 and paragraphs 39 to 86 of the memorandum.\n"
    assert not [r for r in _laws(text) if r.provision]


def test_sections_of_a_document_are_listed_as_not_laws():
    text = "[12] Section 8.1 of this agreement and article 11 of the Agreement and paragraph 3(b) of the Order were not followed.\n"
    assert not [r for r in _laws(text) if r.provision]
    assert set(_drops(text)) == {"section_of_a_document"}


def test_a_us_reports_page_a_possessive_and_a_year_are_not_sections():
    text = "[13] See Miranda v. Arizona, 384 U.S. 436 (1966). Mr. Smith's 3 children were there and Ms. Lee's 1998 testimony helped.\n"
    assert not [r for r in _laws(text) if r.provision]


def test_four_digit_civil_code_article_and_a_list_with_a_short_name():
    rows = [r for r in _laws("[14] Under article 2925 of the Civil Code of Québec, CQLR c CCQ-1991, the period is three years. See arts. 1607 and 1611 C.C.Q.\n") if r.provision]
    got = {(r.provision, r.text) for r in rows}
    assert ("2925", "article 2925 of the Civil Code of Québec") in got
    assert ("1607", "arts. 1607 and 1611 C.C.Q.") in got and ("1611", "arts. 1607 and 1611 C.C.Q.") in got


def test_orders_are_not_laws():
    text = "[15] The Compliance Order and the First Designation Order were issued.\n"
    assert not [r for r in _laws(text)]
    assert {"order_or_policy_not_a_law"} == set(_drops(text))


def test_case_names_that_contain_an_act_are_listed_not_kept():
    text = "[17] In Reference re Firearms Act, [2000] 1 S.C.R. 783 the Court held that.\n"
    assert not [r for r in _laws(text)]
    assert "case_name_contains_an_act" in _drops(text)


def test_regulation_number_in_a_citation_is_not_a_rule():
    text = "[18] See the Rules of Court, CQLR, c. P-38.0001, r. 1; and the Ontario Rules of Civil Procedure, R.R.O. 1990, Reg. 194, r. 60.11.\n"
    rows = [r for r in _laws(text) if r.provision]
    assert [r.provision for r in rows] == ["60.11"]
    assert "regulation_number_in_citation" in _drops(text)


def test_french_title_is_kept_whole_and_stops_before_the_next_provision():
    text = "[19] Sous réserve du paragraphe 140.3(2) de la Loi sur la défense nationale et du paragraphe 15(2) de la Loi sur les crimes, le juge peut décider.\n"
    rows = [r for r in _laws(text, 2015) if r.provision]
    assert any(r.text.endswith("de la Loi sur la défense nationale") for r in rows)
    assert any(r.provision == "15(2)" for r in rows)


def test_an_existing_row_is_not_replaced_or_doubled():
    rows = [r for r in _laws("[21] Subsection 74(1) of the Immigration and Refugee Protection Act applies.\n") if r.provision]
    assert len(rows) == 1 and rows[0].rule != "E2_bare" and not rows[0].rule.startswith("E2_named")
