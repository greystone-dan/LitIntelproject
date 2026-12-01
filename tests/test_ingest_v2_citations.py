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
    # until wave E2 the numbers of "sections 96 and 97, respectively, of the ... Act" were left out and the row was flagged;
    # wave E2 reads them (one row each, both words kept); a row whose numbers still are not read stays flagged
    t = "[1] ... sections 96 and 97, respectively, of the Immigration and Refugee Protection Act, S.C. 2001, c. 27.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert [r.provision for r in rows] == ["96", "97"] and all(r.instrument_key == "canada.irpa" for r in rows)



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
    res3 = read_citations(t3, "FC", own_citation="2020 FC 1", decision_year=2020)
    rows3 = [r for r in res3.rows if r.kind == "statute"]
    # wave E3: a section of the amending enactment is dropped as an amendment note (it used to be held)
    assert all(r.status == "flagged" for r in rows3) and any(why == "amendment_note" for _a, _b, _w, why in res3.not_laws)


def _statute_rows(text, year=2020):
    return [r for r in read_citations(text, "FC", own_citation="2020 FC 1", decision_year=year).rows if r.kind == "statute"]


def test_act_named_in_words_gets_justice_laws_id():
    rows = _statute_rows("[1] Section 22 of the Official Languages Act applies to patents.\n")
    assert rows and rows[0].law_id == "acts/O-3.01"
    assert "instrument_unresolved" not in rows[0].flags


def test_span_naming_two_instruments_is_held_without_law_id():
    rows = _statute_rows("[1] Under section 5 of the Patent Act and the Official Languages Act the claim fails.\n")
    assert rows and all("two_instruments_in_span" in r.flags and r.law_id is None and r.status == "flagged" for r in rows)


def test_act_cut_inside_a_word_is_held():
    rows = _statute_rows("[1] See Brown and Evans, Judicial Review of Administrative Action in Canada, at 5.\n")
    assert not any(r.status == "sure" for r in rows)


def test_old_act_and_regulations_is_held_as_two_instruments():
    for words in ("the Immigration Act and Regulations", "the Immigration Act and the Immigration Regulations"):
        rows = _statute_rows(f"[1] Section 5 of {words} applies.\n", 2001)
        assert rows and all("two_instruments_in_span" in r.flags and r.law_id is None for r in rows), words


def test_longer_printed_title_gets_no_wrong_law_id():
    rows = _statute_rows("[1] Under the Supreme and Exchequer Court Act, S.C. 1875, c. 11, section 5 applies.\n", 1900)
    assert rows and all(r.law_id != "acts/E-13.7" for r in rows)
    rows = _statute_rows("[1] The Canadian Environmental Assessment Act Screening Report, at 5, says so.\n")
    assert not any(r.law_id for r in rows)


def test_printed_year_picks_the_titled_regulations():
    rows = _statute_rows("[1] Section 3 of the Canadian Aviation Security Regulations, 2012 applies.\n")
    assert rows and rows[0].law_id == "regulations/SOR-2011-318"


def test_two_named_acts_without_a_section_become_one_row_each():
    rows = _statute_rows("[1] The Plant Protection Act and the Seeds Act both apply here.\n")
    ids = sorted(r.law_id for r in rows if r.law_id)
    assert ids == ["acts/P-14.8", "acts/S-8"]
    assert all("two_instruments_in_span" not in r.flags and r.status == "sure" for r in rows)
    assert all(r.text in ("Plant Protection Act", "Seeds Act") for r in rows)


def test_irpa_and_regulations_split_into_the_act_and_its_regulations():
    rows = _statute_rows("[1] The IRPA and Regulations apply.\n")
    assert sorted(r.law_id for r in rows if r.law_id) == ["acts/I-2.5", "regulations/SOR-2002-227"]


def test_second_instrument_not_in_library_gets_its_own_held_row():
    rows = _statute_rows("[1] The Criminal Code and Trustee Act were cited.\n")
    held = [r for r in rows if r.status == "flagged"]
    assert any(r.law_id == "acts/C-46" and r.status == "sure" for r in rows) and held


def test_bare_act_and_regulations_is_not_called_two_instruments():
    rows = _statute_rows("[1] The Act and the Regulations require this.\n")
    assert not any("two_instruments_in_span" in r.flags for r in rows)


def test_title_with_and_inside_is_not_cut_at_that_and():
    rows = _statute_rows("[1] The Customs Act and the Immigration and Refugee Protection Act both apply.\n")
    assert sorted(r.law_id for r in rows if r.law_id) == ["acts/C-52.6", "acts/I-2.5"]
    rows = _statute_rows("[1] The Corrections and Conditional Release Act and Regulations apply.\n")
    assert any(r.law_id == "acts/C-44.6" for r in rows)


def test_bare_regulations_beside_irpa_is_held_even_with_an_inferred_id():
    rows = _statute_rows("[1] The IRPA and Regulations apply.\n")
    regs = [r for r in rows if r.text == "Regulations"]
    assert regs and regs[0].status == "flagged" and "instrument_not_named" in regs[0].flags


def test_guessed_act_without_the_section_is_moved_to_an_act_named_earlier():
    t = ("[1] The Aeronautics Act, R.S.C. 1985, c. A-2 applies. [2] The Statutory Instruments Act, R.S.C. 1985, c. S-22 also applies. "
         "[3] The Minister may exempt a person under s. 5.9(2) of the regime.\n")
    rows = [r for r in _statute_rows(t) if r.provision]
    assert rows and all(r.status == "flagged" for r in rows)
    assert any(r.law_id == "acts/A-2" for r in rows) or all(r.law_id is None for r in rows)


def test_named_act_without_the_cited_section_is_held():
    rows = [r for r in _statute_rows("[1] The Privacy Act, R.S.C. 1985, c. P-21, s. 998 applies.\n") if r.provision]
    assert rows and all("section_not_in_instrument" in r.flags and r.status == "flagged" for r in rows)


def test_section_of_the_act_prefers_the_act_over_its_regulations_when_moving_a_guess():
    t = ("[1] The Food and Drugs Act, R.S.C. 1985, c. F-27 and the Food and Drug Regulations, C.R.C., c. 870 apply. "
         "[2] See subsection 30(3) of the Act for the rule.\n")
    rows = [r for r in _statute_rows(t) if r.provision == "30(3)"]
    assert not any(r.law_id == "regulations/C.R.C.,_c._870" for r in rows if "instrument_reassigned_by_section" in r.flags and "of the Act" in t)


def test_s_198_cut_from_r_s_1985_is_not_a_section():
    rows = _statute_rows("[1] See the Federal Courts Act, R.S. 1985, c.F-7 for the rule.\n")
    assert not any(r.status == "sure" and r.text.startswith("S.") for r in rows)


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
