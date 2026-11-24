from backend.ingest_v2.citations import read_citations

TEXT = (
    "REASONS\n\n"
    "[1] The test is in Canada (Minister of Citizenship and Immigration) v Vavilov, 2019 SCC 65 at para 85 [Vavilov].\n\n"
    "[2] See Vavilov at para 10 and Dunsmuir v New Brunswick, 2008 SCC 9 at para 47. Apotex said so.\n\n"
    "[3] Vavilov at para 99 applies. Smith, supra, is not a case of this kind. The 2012 FC 99 decision is real.\n"
)


def _rows(text=TEXT, own="2020 FC 1"):
    return read_citations(text, "FC", own_citation=own, decision_year=2020)


def test_paragraph_anchor_and_text_match():
    res = _rows()
    for r in res.rows:
        assert TEXT[r.start : r.end] == r.text
    full = [r for r in res.rows if "2019 SCC 65" in r.text][0]
    assert full.paragraph_number == 1 and full.status == "sure"


def test_short_form_after_definition_is_sure():
    res = _rows()
    short = [r for r in res.rows if r.kind == "case_short" and r.text.startswith("Vavilov at para 10")]
    assert short and short[0].status == "sure", [r.flags for r in short]


def test_bare_party_name_is_flagged_not_reference():
    res = _rows()
    bare = [r for r in res.rows if r.text == "Apotex"]
    assert all(r.status == "flagged" for r in bare)


def test_later_year_flagged():
    res = read_citations("[1] See Foo v Bar, 2025 FC 5 at para 3.\n", "FC", own_citation="2020 FC 1", decision_year=2020)
    assert any("cites_later_year" in r.flags for r in res.rows)


def test_uncovered_neutral_reported_as_gap_not_header():
    res = read_citations("Citation: 2020 FC 1\n\n[1] Hello.\n", "FC", own_citation="2020 FC 1", decision_year=2020)
    assert res.gaps == []


def test_statute_words_inside_case_name_flagged():
    t = "[1] In re Citizenship Act and in re Papadogiorgakis, [1978] 2 F.C. 208, applies.\n"
    res = read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020)
    st = [r for r in res.rows if r.kind == "statute"]
    assert all(r.status == "flagged" for r in st), [(r.text, r.flags) for r in st]


def test_dropped_words_in_name_flagged():
    from backend.ingest_v2.citations import _name_differs

    assert _name_differs("Merck & Co. v. Apotex Inc., 2003 FCA 488", "Co. v. Apotex Inc., 2003 FCA 488")
    assert not _name_differs("Re Lai, [1998] FCJ no 503", "Lai (Re), [1998] F.C.J. No. 503")


def test_joint_short_form_flagged():
    t = ("[1] See Argueles v Canada, 2001 FC 1, and Kalombo v Canada, 2002 FC 2.\n\n"
         "[2] Argueles and Kalombo, above, are clear.\n")
    res = read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020)
    joint = [r for r in res.rows if r.text.startswith("Argueles and")]
    assert all(r.status == "flagged" for r in joint)


def test_provision_left_out_is_flagged():
    t = "[1] ... sections 96 and 97, respectively, of the Immigration and Refugee Protection Act, S.C. 2001, c. 27.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert rows and all(r.status == "flagged" and "provision_not_read" in r.flags for r in rows)


def test_name_that_lost_its_start_is_flagged():
    t = "[1] Kingsford relies on Monster, Inc v Mattel, Inc, 2014 TMOB 197 [Monster] and 3M Company v Integrity Supply, 2015 TMOB 136.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind in ("case", "neutral")]
    bad = [r for r in rows if r.text.split()[0].strip(",.") in ("Inc", "Company")]
    assert bad and all(r.status == "flagged" for r in bad)


def test_junk_start_is_flagged():
    from backend.ingest_v2.citations import _starts_mid_name

    assert _starts_mid_name("(QL) and Sarker v. Canada (MCI), [2005] F.C.J. No. 435")
    assert _starts_mid_name("and the earlier decision in Foo v. Bar, 2001 FC 5")
    assert not _starts_mid_name("Sarker v. Canada (MCI), [2005] F.C.J. No. 435")


def test_list_of_provisions_gives_marked_sibling_rows():
    t = "[1] See the Access to Information Act, R.S.C., 1985, c. A-1, ss.13, 15.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert len(rows) >= 2 and all(r.group_size == len(rows) for r in rows) and "list_member" in rows[0].flags


def test_court_bracket_start_is_flagged():
    from backend.ingest_v2.citations import _starts_mid_name

    assert _starts_mid_name("(F.C.A.) and SmithKline Beecham Pharma Inc. v. Apotex Inc., [2001] 4 F.C. 518")
    assert _starts_mid_name("(Q.L.) (T.D.) and Louis v. Canada (M.C.I.), [1999] F.C.J. No. 1101")
    assert not _starts_mid_name("(2004), 42 Imm. L.R. (3d) 280, 2004 FC 770")


def test_provision_typo_and_trailing_letters_are_flagged():
    t = "[1] As required by s 81(1) the Parliament of Canada Act, the GIC acts.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert rows and all(r.status == "flagged" and "provision_not_read" in r.flags for r in rows if not r.provision)
    t2 = "[1] See the Federal Courts Act on the grounds in paragraph 18.1(4)(a), (b) or (e) of that Act.\n"
    rows2 = [r for r in read_citations(t2, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute" and r.provision]
    assert rows2 and all(r.status == "flagged" for r in rows2)


def _statutes(t):
    return [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]


def test_bare_provision_instrument_is_flagged():
    rows = _statutes("[1] Under the Federal Courts Act the Court may act. [2] Subsection 7 of this section gives the rule.\n")
    bare = [r for r in rows if "instrument_inferred" in r.flags]
    assert bare and all(r.status == "flagged" for r in bare)
    named = _statutes("[1] See section 18.1 of the Federal Courts Act.\n")
    assert named and all("instrument_inferred" not in r.flags for r in named)


def test_old_year_and_book_title_are_flagged():
    rows = _statutes("[1] Permits under section 4 of the Immigration Act, 1910, were issued.\n")
    assert rows and all(r.status == "flagged" and "instrument_old_year" in r.flags for r in rows)
    rows = _statutes("[1] See R.H. Barrigar, Canadian Patent Act Annotated, 2nd ed.\n")
    assert rows and all(r.status == "flagged" for r in rows)


def test_round5_faults_are_flagged():
    t = ("[1] See Colistro v BMO Bank of Montreal, 2008 FCA 154 at para 8; 6245820 Canada Inc. v Perrella, 2011 FC 728 at para 55.\n"
         "[2] RJR-MacDonald v. Canada (Attorney General), [1994] 1 S.C.R. 311, 111 D.L.R. (4th) 385. [3] The test is low: RJR-Macdonald, supra at page 337; later.\n")
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind in ("case", "case_short")]
    perrella = [r for r in rows if "Perrella" in r.text]
    assert perrella and all(r.status == "flagged" for r in perrella)
    colistro = [r for r in rows if "Colistro" in r.text]
    assert colistro and all(r.status == "flagged" or "6245820" not in r.text for r in colistro)
    supra = [r for r in rows if r.text.startswith("RJR-Macdonald")]
    assert not any(r.status == "sure" for r in supra if not r.pinpoint)


def test_defined_short_name_for_an_act_is_flagged():
    t = ("[1] Under the Immigration and Refugee Protection Act (SC 2001, c 27) [the Immigration Act], the claim fails.\n"
         "[2] Exclusion under section 98 of the Immigration Act applies.\n")
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute" and "Immigration Act" in r.text and "Protection" not in r.text]
    assert rows and all(r.status == "flagged" and "instrument_defined_term" in r.flags for r in rows)


def test_version_word_and_citation_conflict_are_flagged():
    t = ("[1] The Indian Act, SC 1951, c 29 [Pre-1985 Indian Act] applied. [2] Under the Pre-1985 Indian Act the status was lost.\n"
         "[3] The Patent Rules, SOR/96-423 apply, contrary to s 84 of the Patent Rules.\n")
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert rows and all(r.status == "flagged" for r in rows if "Indian" in r.text or "Patent Rules" in r.text)


def test_positive_checks_hold_unnamed_instrument_and_bad_names():
    from backend.ingest_v2.citations import _instrument_named, _name_passes

    assert _instrument_named("section 96 of the IRPA", "Immigration and Refugee Protection Act, S.C. 2001, c. 27 s. 96")
    assert _instrument_named("section 348 of the Criminal Code of Canada", "Criminal Code, R.S.C. 1985, c. C-46 s. 348")
    assert not _instrument_named("section 7 of this section", "Federal Courts Act, R.S.C. 1985, c. F-7 s. 7")
    assert _name_passes("Vavilov v. Canada, 2019 SCC 65", "")
    assert _name_passes("(1999), 166 F.T.R. 245", "")
    assert not _name_passes("and the Minister, 2019 SCC 65", "")


def test_name_preceded_by_capitalised_words_and_comma_is_held():
    t = "[1] The decision in Société Guy Laroche, Société Anonyme v Boutique L’Ensemblier Inc. (1993), 53 CPR(3d) 86 at pp 94-95 is apposite.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "case"]
    assert rows and all(r.status == "flagged" for r in rows)
    ok = "[1] However, Vavilov v. Canada, 2019 SCC 65 at para 10 applies.\n"
    rows = [r for r in read_citations(ok, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "case"]
    assert rows and "name_starts_mid_name" not in rows[0].flags


def test_version_after_decision_and_title_difference_are_held():
    old = "[1] Familiar as the provisions of the Bank Act respecting warehouse receipts may be, section 53 applies.\n"
    rows = [r for r in read_citations(old, "SCC", own_citation="(1893) 23 SCR 530", decision_year=1893).rows if r.kind == "statute"]
    assert rows and all(r.status == "flagged" for r in rows)
    t = "[1] Under the International Transfer of Offenders Act, SC 2004, c 21 the transfer is made.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert rows and all(r.status == "flagged" for r in rows)


def test_old_decision_number_cut_and_amending_act_are_held():
    t = "[1] Section 15 of the Criminal Code applies.\n"
    rows = [r for r in read_citations(t, "SCC", own_citation="[1980] 1 SCR 1", decision_year=1980).rows if r.kind == "statute"]
    assert rows and all(r.status == "flagged" for r in rows)
    t2 = "[1] See section 3501 of the Income Tax Regulations.\n"
    rows2 = [r for r in read_citations(t2, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert rows2 and not any(r.status == "sure" and "350" in r.text and "3501" not in r.text for r in rows2)
    t3 = "[1] As amended by S.C. 2001, c. 41, s. 48 of the Proceeds of Crime (Money Laundering) and Terrorist Financing Act.\n"
    rows3 = [r for r in read_citations(t3, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert rows3 and all(r.status == "flagged" for r in rows3)


def test_name_stored_from_after_and_ampersand_or_court_bracket_is_held():
    text = (
        "[1] The test is in Committee for Justice and Liberty v Canada (National Energy Board), [1978] 1 SCR 369 at para 40.\n\n"
        "[2] It was described in Buttes Gas & Oil Co. v. Hammer (No. 3), [1980] 3 All E.R. 475, at p. 483.\n\n"
        "[3] See Mitchell v. City of Toronto (1921), 64 D.L.R. 569 (Ont. C.A.) and Shtitz v. C.N.R., [1927] 1 D.L.R. 951 (Sask. C.A.).\n"
    )
    res = read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020)
    for r in res.rows:
        if r.kind in ("case", "neutral") and r.text.startswith(("Liberty v", "Oil Co.", "(Ont. C.A.)", "Shtitz")):
            assert r.status == "flagged" and "name_starts_mid_name" in r.flags, (r.text, r.flags)


def test_connector_cut_name_and_provincial_charter_are_held():
    t = "[1] As the Supreme Court of Canada in R v Mohan, [1994] 2 SCR 9 (page 20), held, expert evidence is limited.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind in ("case", "neutral")]
    assert rows and all(r.status == "flagged" for r in rows)
    q = "[1] Section 1 of the Charter guarantees inviolability. The Charter of human rights and freedoms applies. Section 4 of the Charter too.\n"
    rows = [r for r in read_citations(q, "SCC", own_citation="[1996] 3 SCR 211", decision_year=1996).rows if r.kind == "statute"]
    assert rows and all(r.status == "flagged" for r in rows)


def test_two_parenthesised_groups_before_a_name_are_held():
    t = "[1] See N.O. v. Canada, 2016 FCA 1 (QL/Lexis) (N.O.) and Abel c. Canada (Citoyenneté et Immigration), 2021 CAF 131 (Abel).\n"
    rows = [r for r in read_citations(t, "FCA", own_citation="2022 FCA 33", decision_year=2022).rows if "Abel c." in r.text]
    assert rows and all(r.status == "flagged" for r in rows)


def test_bracket_start_name_provincial_cite_act_and_regulations_and_page_pinpoint_are_held():
    t = (
        "[1] See Athabasca Environmental Assn. (Friends of) v. Alberta (Public Health Advisory and Appeal Board), (1993), 24 Admin. L.R. (2d) 156 (QL).\n\n"
        "[2] Under the Immigration and Refugee Protection Act and Regulations a referral is possible.\n\n"
        "[3] Under the Interpretation Act, R.S.O. 1980, c. 219, s. 10 the word is read broadly.\n\n"
        "[4] Sketchley v Canada (Attorney General), 2005 FCA 404 at 120-121 is cited.\n"
    )
    rows = read_citations(t, "SCC", own_citation="2002 SCC 71", decision_year=2002).rows
    for r in rows:
        if r.kind == "case" and r.text.startswith("(Friends of)"):
            assert r.status == "flagged" and "name_starts_mid_name" in r.flags
        if r.kind == "statute" and "and Regulations" in r.text:
            assert r.status == "flagged" and "two_instruments_in_span" in r.flags
        if r.kind == "statute" and "R.S.O." in r.text:
            assert r.status == "flagged" and "instrument_provincial_citation" in r.flags
        if r.kind == "case" and r.text.startswith("Sketchley"):
            assert r.status == "flagged" and "pinpoint_not_read" in r.flags


def test_enacting_section_in_the_acts_own_citation_is_not_taken_as_the_provision():
    t = "[13] Under sections 2 and 6 of the Canada Emergency Response Benefit Act, SC 2020, c 5, s 8 [CERB Act], to be eligible.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2022 FC 1", decision_year=2022).rows if r.kind == "statute" and "sections 2 and 6" in r.text]
    assert rows and all(r.status == "flagged" and "provision_not_read" in r.flags for r in rows)


def test_neighbouring_words_taken_into_a_name_are_held():
    t = (
        "[1] Pursuant to Sketchley v. Canada (Attorney General), 2005 FCA 404 at para. 37, the Commission acts.\n\n"
        "[2] The tests are in section 110(4) of IRPA and Canada (Citizenship and Immigration) v. Singh, 2016 FCA 96 [Singh].\n\n"
        "[3] Before Dunsmuir v. New Brunswick, 2008 SCC 9, [2008] 1 S.C.R. 190, the standard varied; (Dunsmuir at paragraph 47).\n"
    )
    res = read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020)
    for r in res.rows:
        if r.kind == "case" and r.text.startswith(("Pursuant", "(4) of IRPA", "Before")):
            assert r.status == "flagged" and "name_starts_mid_name" in r.flags, (r.text, r.flags)
        if r.kind == "case_short" and "Dunsmuir at" in r.text:
            assert r.status == "flagged" and "target_name_held" in r.flags, (r.text, r.flags)


def test_enacting_section_in_the_words_and_amending_act_title_are_held():
    t = (
        "[1] The Federal Public Sector Labour Relations Act, SC 2003, c 22, s 2 applies here.\n\n"
        "[2] These were made in An Act to amend the Citizenship Act and to make a consequential amendment.\n"
    )
    rows = [r for r in read_citations(t, "FC", own_citation="2021 FC 704", decision_year=2021).rows if r.kind == "statute"]
    assert rows and all(r.status == "flagged" for r in rows)


def test_a_section_list_with_an_ampersand_before_the_act_name_is_held():
    from backend.ingest_v2.citations import read_citations

    text = "[1] The Officer applied section 5.1(1)(b) & (c) of the Citizenship Act, and nothing else.\n"
    rows = [r for r in read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert rows and all("provision_not_read" in r.flags or r.provision for r in rows)


def test_a_citation_next_to_broken_characters_is_held():
    text = "REASONS\n\n[1] See Dunsmuir v New Brunswick, 2008 SCC 9 at para 47 and Qu�bec v Smith.\n"
    row = [r for r in read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020).rows if "2008 SCC 9" in r.text][0]
    assert "garbled_text_near" in row.flags and row.citation_status == "flagged"
    clean = text.replace("�", "e")
    row = [r for r in read_citations(clean, "FC", own_citation="2020 FC 1", decision_year=2020).rows if "2008 SCC 9" in r.text][0]
    assert "garbled_text_near" not in row.flags


def test_a_pinpoint_after_a_garbled_reporter_cite_is_held():
    text = "REASONS\n\n[1] See Air Atonabee Ltd v Canada (Minister of Transport), 27 CPR (3d) 180 453 at paras 43-45, 27 FTR 194, 2008 FC 2.\n"
    rows = read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020).rows
    cases = [r for r in rows if r.kind == "case" and "Atonabee" in r.text]
    assert all(r.citation_status == "flagged" for r in cases), [(r.text, r.flags) for r in cases]


def test_a_bare_rule_number_in_a_federal_court_decision_is_a_held_candidate():
    text = "[1] The applicant seeks a stay, pursuant to Rule 390, and costs under Rules 400 and 401(1).\n"
    rows = [r for r in read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert [r.normalized for r in rows] == ["Federal Courts Rules, SOR/98-106 s. 390", "Federal Courts Rules, SOR/98-106 s. 400", "Federal Courts Rules, SOR/98-106 s. 401(1)"]
    assert all(r.citation_status == "flagged" and "rule_instrument_guessed" in r.flags for r in rows)
    scc = [r for r in read_citations(text, "SCC", own_citation="2020 SCC 1", decision_year=2020).rows if r.kind == "statute"]
    assert not scc


def test_two_citations_side_by_side_are_both_read():
    text = "[31] See Hinzman v. Canada (Minister of Citizenship and Immigration), 2006 FC 420, at para. 199; 2007 FCA 171, at para. 38.\n[32] Next.\n"
    rows = read_citations(text, "FC", own_citation="2009 FC 1194", decision_year=2009).rows
    texts = [r.text for r in rows if r.kind in ("case", "neutral")]
    assert any("2006 FC 420" in t for t in texts) and any("2007 FCA 171" in t for t in texts), texts


def test_an_acronym_and_a_second_instrument_in_one_span_are_held():
    text = "[1] The provisions of the CCRA and the Criminal Code on the supervision of long-term offenders fall under federal jurisdiction.\n"
    rows = [r for r in read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert rows and all("two_instruments_in_span" in r.flags and r.citation_status == "flagged" for r in rows), [(r.text, r.flags) for r in rows]


def test_a_bare_rule_followed_by_another_courts_rules_is_marked():
    text = "[1] In accordance with Rule 5 of the Pension Appeals Board Rules of Procedure, the applicant provided grounds.\n"
    rows = [r for r in read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert rows and all(r.citation_status == "flagged" for r in rows)
    assert any("other_rules_named_near" in r.flags for r in rows if "Federal Courts" in r.normalized), [(r.normalized, r.flags) for r in rows]


def _statute_rows(text, court="FC"):
    return [r for r in read_citations(text, court, own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]


def test_a_section_named_before_the_act_but_not_stored_is_held():
    for text in (
        "[1] Under sections 78.1 and 78.2 of the current Patent Act the validity of these patents is judged.\n",
        "[2] Section B.02.016 of the Food and Drug Regulations, C.R.C., c. 870, also states the rule.\n",
        "[3] The Indian Act at paragraph 2(3)(b), provides: Unless the context otherwise requires.\n",
    ):
        rows = _statute_rows(text)
        assert rows, text
        for r in rows:
            if " s. " not in (r.normalized or ""):
                assert r.citation_status == "flagged" and "section_named_outside_span" in r.flags, (text, r.normalized, r.flags)


def test_an_amending_instrument_and_a_foreign_state_are_held():
    t1 = "[1] Published in the Canada Gazette (Rules Amending the Federal Courts Rules and the Federal Courts Citizenship, Immigration and Refugee Protection Rules).\n"
    assert all(r.citation_status == "flagged" for r in _statute_rows(t1)), [(r.normalized, r.flags) for r in _statute_rows(t1)]
    t2 = "[2] The laws of the Federation of Nigeria and Lagos, Chapter 42 of the Criminal Code, section 214, states the offence.\n"
    rows = _statute_rows(t2)
    assert rows and all("foreign_state_named_near" in r.flags and r.citation_status == "flagged" for r in rows), [(r.normalized, r.flags) for r in rows]


def test_a_patent_rule_is_not_taken_for_a_federal_courts_rule_sure():
    text = "[1] The Patent Rule 58(3) is very clear about the fee.\n"
    rows = _statute_rows(text)
    assert all(r.citation_status == "flagged" for r in rows)
    assert any("other_rules_named_near" in r.flags for r in rows if "Federal Courts" in (r.normalized or "")), [(r.normalized, r.flags) for r in rows]


def test_a_sentence_ending_in_s_before_an_act_does_not_hold_it():
    text = "[1] There are differences between the two rules. In the case of the Federal Courts Rules, a party may ask the Court for a hearing.\n"
    rows = [r for r in _statute_rows(text) if "Federal Courts Rules" in (r.normalized or "")]
    assert rows and not any("section_named_outside_span" in r.flags for r in rows), [(r.normalized, r.flags) for r in rows]


def test_a_short_form_whose_identifiers_come_from_two_full_citations_is_held():
    text = (
        "[1] See Bone v Sioux Valley Indian Band No 290 (1996), 107 FTR 133, [1996] 3 CNLR 54; Bertrand v Acho Dene Koe First Nation, 2021 FC 287 [Bertrand] at paras 37, 50.\n"
        "[2] The burden is on the applicant (see Bone at para 105).\n"
    )
    rows = read_citations(text, "FC", own_citation="2024 FC 1", decision_year=2024).rows
    short = [r for r in rows if r.kind == "case_short" and "Bone" in (r.text or "")]
    assert short and all(r.citation_status == "flagged" and r.link_id is None for r in short), [(r.normalized, r.flags, r.link_id) for r in short]


def test_a_bare_section_token_before_the_act_and_a_bracketed_cite_before_the_section_are_held():
    for text in (
        "[1] The Minister, pursuant to C.08.002.1(1) of the Food and Drug Regulations, C.R.C., c. 870, considered it necessary.\n",
        "[2] See paragraph 7(3.76) of the 1997 Criminal Code, RSC, 1985, c C-46 [Criminal Code].\n",
        "[3] The court acts quickly: Federal Courts Act, [R.S.C. 1985, c. F-7], subsection 18.1(2) and section 18.4.\n",
    ):
        rows = _statute_rows(text)
        assert rows, text
        assert any("section_named_outside_span" in r.flags and r.citation_status == "flagged" for r in rows), [(r.normalized, r.flags) for r in rows]


def test_a_paragraph_number_or_a_part_is_not_taken_for_a_section_of_the_act():
    text = "[19] See the Federal Courts Act, RSC 1985, c F-7.\n[20] Subsection 152(8) of the Income Tax Act provides a rule.\n"
    fca = [r for r in _statute_rows(text) if "Federal Courts Act" in (r.normalized or "")]
    assert fca and not any("section_named_outside_span" in r.flags for r in fca), [(r.normalized, r.flags) for r in fca]
    text2 = "[1] He had to meet the requirements under Part 11 of the Immigration and Refugee Protection Regulations, SOR/2002-227.\n"
    irpr = _statute_rows(text2)
    assert irpr and not any("section_named_outside_span" in r.flags for r in irpr), [(r.normalized, r.flags) for r in irpr]


def test_statute_rows_are_held_pending_checker():
    from backend.ingest_v2.citations import read_citations
    res = read_citations("[1] Section 25(1) of the Immigration and Refugee Protection Act, SC 2001, c 27 applies.\n", court="FC")
    st = [r for r in res.rows if r.kind == "statute"]
    assert st and all(r.status == "flagged" and "statute_held_pending_checker" in r.flags for r in st)


def test_rival_full_cite_blocks_short_form():
    from backend.ingest_v2.citations import read_citations
    text = ("[1] See Free World Trust v. Electro Sante Inc., 2000 SCC 66 at para 44. [2] Free World Trust and Whirlpool Corp. v. Camco Inc., 2000 SCC 67 [Whirlpool] applies. "
            "[3] The bargain is described in Free World Trust, para. 13.\n")
    res = read_citations(text, court="FC")
    short = [r for r in res.rows if r.kind == "case_short" and r.text.startswith("Free World Trust, para")]
    assert not short or all("short_form_rival_target" in r.flags and r.link_status == "none" for r in short)


def test_pinpoint_after_parallel_cite_is_held():
    from backend.ingest_v2.citations import read_citations
    text = "[1] See Canada (A.G). v. Carry, 2005 FCA 367, 344 N.R. 142 at para. 5 (Carry). It applies.\n"
    res = read_citations(text, court="FCA")
    rows = [r for r in res.rows if r.kind in ("case", "neutral") and "2005 FCA 367" in (r.normalized or "")]
    assert rows and all(r.status == "flagged" and "pinpoint_after_parallel_cite" in r.flags for r in rows if not r.pinpoint)


def test_short_name_that_describes_a_decision_is_held():
    from backend.ingest_v2.citations import _GENERIC_ALIAS_RE
    assert _GENERIC_ALIAS_RE.match("trial judgment") and _GENERIC_ALIAS_RE.match("the decision")
    assert not _GENERIC_ALIAS_RE.match("vavilov") and not _GENERIC_ALIAS_RE.match("trial judgment of smith")
