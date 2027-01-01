"""The case reader (backend/ingest_v2/case_reader): which words are citations to a case, which case they mean, and the link or the reason."""

import pytest

from backend.ingest_v2.case_reader import read_cases
from backend.ingest_v2.case_reader.numbers import find_numbers
from backend.ingest_v2.case_reader.links import Library
from backend.ingest_v2.case_reader.resolve import from_case_reader, resolve_rows
from backend.ingest_v2.case_reader.rows import refs_from_rows, to_rows

LIBRARY = [
    dict(id=1, court="SCC", citation="2008 SCC 9", secondary_citation="[2008] 1 SCR 190", title="Dunsmuir v. New Brunswick", date="2008-03-07"),
    dict(id=2, court="SCC", citation="[1999] 2 SCR 817", secondary_citation=None, title="Baker v. Canada (Minister of Citizenship and Immigration)", date="1999-07-09"),
    dict(id=3, court="SCC", citation="2023 SCC 21", secondary_citation=None, title="Mason v. Canada (Citizenship and Immigration)", date="2023-09-27"),
    dict(id=4, court="FC", citation="2019 FC 1251", secondary_citation=None, title="Mason v. Canada (Citizenship and Immigration)", date="2019-10-04"),
    dict(id=5, court="FC", citation="2010 FC 55", secondary_citation=None, title="Singh v. Canada (Citizenship and Immigration)", date="2010-01-20"),
    dict(id=6, court="FC", citation="2011 FC 77", secondary_citation=None, title="Singh v. Canada (Citizenship and Immigration)", date="2011-01-20"),
    dict(id=7, court="SCC", citation="2019 SCC 65", secondary_citation=None, title="Canada (Minister of Citizenship and Immigration) v. Vavilov", date="2019-12-19"),
    dict(id=8, court="FC", citation="2026 FC 9", secondary_citation=None, title="Lopez v. Canada", date="2026-01-20"),
    dict(id=99, court="FC", citation="2024 FC 1", secondary_citation=None, title="Doe v. Canada (Citizenship and Immigration)", date="2024-01-02"),
]


@pytest.fixture
def lib():
    return Library(LIBRARY, para_max={3: 130, 4: 71, 5: 40, 6: 40})


def rows_of(text, court="FC", own="2024 FC 1", title="Doe v. Canada (Citizenship and Immigration)"):
    return to_rows(text, read_cases(text, court, title, own))


def stored(rows):
    return [dict(row_seq=n, kind=r.kind, citation_text=r.citation_text, normalized=r.normalized_citation, identifiers=list(r.identifiers), case_name=r.case_name,
                 pinpoint=r.pinpoint, group_index=r.group_index, flags=list(r.extra_flags)) for n, r in enumerate(rows)]


def linked(text, lib, date="2024-01-02", **kw):
    rows = stored(rows_of(text, **kw))
    parts = resolve_rows(rows, 99, lib, date)
    return [(r["citation_text"], p["target_case_id"] or p["reason"]) for r, p in zip(rows, parts, strict=True)]


# ---- what is read ---------------------------------------------------------------------------------------------------------


def test_every_mention_goes_to_its_case():
    rows = rows_of("[1] The test is in Dunsmuir v. New Brunswick, 2008 SCC 9, [2008] 1 S.C.R. 190 [Dunsmuir] at para. 47.\n\n"
                   "[2] As Dunsmuir explains at paragraph 50, deference applies. See also Dunsmuir, above, at paras 51-53.\n")
    assert [r.kind for r in rows] == ["case", "case_short", "case_short"]
    assert {r.group_index for r in rows} == {0} and rows[0].group_size == 3
    assert all("2008 SCC 9" in r.identifiers and "2008 1 SCR 190" in r.identifiers for r in rows)
    assert all(r.case_name == "Dunsmuir v. New Brunswick" for r in rows)


@pytest.mark.parametrize("words", [
    "The applicant relies on the Immigration and Refugee Protection Act, SC 2001, c 27, s 25(1).",
    "The hearing was held on May 3, 2019 and the officer gave 3 reasons.",
    "See Exhibit A, p 12, and the Affidavit of John Smith, at para 4.",
    "Doe arrived in Canada in 2018. Doe says that the officer erred.",
    "SOR/2002-227, s 159.3, and the Refugee Convention, Can TS 1969 No 6.",
])
def test_words_that_are_not_cases_give_no_row(words):
    assert rows_of(f"[1] {words}\n") == []


@pytest.mark.parametrize(("words", "name"), [
    ("See Committee for Justice and Liberty v. Canada (National Energy Board), [1978] 1 S.C.R. 369.", "Committee for Justice and Liberty v. Canada (National Energy Board)"),
    ("As Justice Near held in Garcia v. Canada, 2010 FC 9, the test is low.", "Garcia v. Canada"),
    ("See Canadian Council for Refugees and Another v. Canada, 2008 FCA 229.", "Canadian Council for Refugees and Another v. Canada"),
    ("See Buttes Gas & Oil Co. v. Hammer (No. 3), [1980] 3 All E.R. 475.", "Buttes Gas & Oil Co. v. Hammer (No. 3)"),
    ("Voir Renvoi relatif à la sécession du Québec, [1998] 2 R.C.S. 217.", "Renvoi relatif à la sécession du Québec"),
])
def test_names_are_read_whole(words, name):
    assert [r.case_name for r in rows_of(f"[1] {words}\n")] == [name]


def test_two_cases_with_one_short_name_say_so():
    rows = rows_of("[1] See Mason v. Canada (Citizenship and Immigration), 2019 FC 1251 and Mason v. Canada (Citizenship and Immigration), 2023 SCC 21.\n\n"
                   "[2] In Mason, at para. 12, the Court agreed.\n")
    last = rows[-1]
    assert last.group_index is None and {"fits_case:0", "fits_case:1"} <= set(last.extra_flags)


def test_what_the_linker_needs_survives_storage():
    text = "[1] See Smith v. Lee, 2005 FCA 11, aff'g 2004 FC 9, and Dunsmuir v. New Brunswick, 2008 SCC 9.\n\n[2] Dunsmuir is binding.\n"
    result = read_cases(text, "FC", "Doe v. Canada", "2024 FC 1")
    refs, case_of, _ = refs_from_rows(stored(to_rows(text, result)))
    assert len(refs) == len(result.authorities) == 3
    for a, ref in zip(result.authorities, refs, strict=True):
        assert (a.name, a.style, list(a.keys), a.years, a.courts, a.history_of) == (ref.name, ref.style, ref.keys, ref.years, ref.courts, ref.history_of)
    assert list(case_of.values()) == [0, 1, 2, 2]


# ---- the link, or the reason ----------------------------------------------------------------------------------------------


def test_short_names_follow_the_full_citation(lib):
    got = linked("[1] See Baker v. Canada (Minister of Citizenship and Immigration), [1999] 2 S.C.R. 817 [Baker].\n\n[2] Baker, at para. 20, governs.\n", lib)
    assert [t for _, t in got] == [2, 2]


@pytest.mark.parametrize(("words", "reason"), [
    ("Rahman v. Canada, 1998 CanLII 1234 (F.C.T.D.)", "gap_pre2001_fc_fca"),
    ("R. v. Jones, 2010 ONCA 5", "gap_other_court"),
    ("X (Re), 2015 CanLII 1234 (CA IRB)", "gap_irb_tribunal"),
    ("Donoghue v. Stevenson, [1932] A.C. 562 (H.L.)", "gap_other_country"),
    ("Khan v. Canada, 2012 FC 4321", "gap_in_scope_not_held"),
    ("2026 FC 9", "later_than_this_decision"),
    ("Baker v. Canada (Minister of Citizenship and Immigration), 2008 SCC 9", "name_and_number_disagree"),
])
def test_a_case_that_is_not_linked_says_why(words, reason, lib):
    assert linked(f"[1] See {words}.\n", lib) == [(words, reason)]


def test_a_short_name_that_fits_two_cases_is_linked_only_when_the_paragraph_decides(lib):
    base = "[1] See Singh v. Canada (Citizenship and Immigration), 2010 FC 55 and Singh v. Canada (Citizenship and Immigration), 2011 FC 77.\n\n"
    assert linked(base + "[2] In Singh, at para. 12, the Court agreed.\n", lib)[-1][1] == "fits_several_cases"
    lib.para_max[5] = 10
    assert linked(base + "[2] In Singh, at para. 12, the Court agreed.\n", lib)[-1][1] == 6


def test_vavilov_alone_is_the_supreme_court_decision(lib):
    assert linked("[1] The standard is reasonableness: Vavilov at para 85.\n", lib) == [("Vavilov at para 85", 7)]


def test_a_link_never_goes_to_the_decision_itself(lib):
    assert all(t != 99 for _, t in linked("[1] See Doe v. Canada (Citizenship and Immigration), 2024 FC 1 and Dunsmuir v. New Brunswick, 2008 SCC 9.\n", lib))


def test_parts_fit_the_stored_table(lib):
    rows = stored(rows_of("[1] See Dunsmuir v. New Brunswick, 2008 SCC 9 [Dunsmuir] and R. v. Jones, 2010 ONCA 5.\n\n[2] Dunsmuir applies.\n"))
    assert from_case_reader(rows) and not from_case_reader([{**r, "flags": []} for r in rows])
    parts = resolve_rows(rows, 99, lib, "2024-01-02")
    for p in parts:
        assert (p["target_case_id"] is None) == (p["rung"] is None) == (p["reason"] is not None)
        assert p["rung"] in (None, "neutral", "reporter", "short_anchor", "name_group", "name_year", "docket")
    assert parts[-1]["rung"] == "short_anchor" and parts[-1]["anchor_row_seq"] == 0


# ---- rules added after reading whole decisions (2026-12-22) ---------------------------------------------------------------


def cases_of(text, **kw):
    return [a.name for a in read_cases(text, kw.get("court", "FC"), kw.get("title", "Doe v. Canada (Citizenship and Immigration)"), kw.get("own", "2024 FC 1")).authorities]


def test_initials_in_front_of_a_name_are_its_short_name():
    rows = rows_of("[1] See ITO -- International Terminal Operators Ltd. v. Miida Electronics Inc., [1986] 1 S.C.R. 752, at p. 777.\n\n[2] In ITO, McIntyre J. confirmed this.\n")
    assert [r.citation_text for r in rows][1:] == ["ITO"] and {r.group_index for r in rows} == {0}


def test_two_cases_with_the_same_initials_are_not_told_apart_by_the_dash():
    text = ("[1] RJR-MacDonald Inc. v. Canada (Attorney General), [1995] 3 S.C.R. 199, is the leading case. The three steps are in RJR -- MacDonald Inc. v. Canada "
            "(Attorney General), [1994] 1 S.C.R. 311.\n\n[2] As RJR, supra, holds, the harm matters.\n")
    short = [r for r in rows_of(text) if r.kind == "case_short"]
    assert short and all(r.group_index is None for r in short)


def test_a_second_name_in_brackets_is_the_same_case():
    text = "[1] The court agreed, 2007 NSCA 19, 251 N.S.R. (2d) 236 (sub nom. R. v. James), 216 C.C.C. (3d) 490, and so do I.\n"
    r = read_cases(text, "SCC", "R. v. Smith", "2009 SCC 5")
    assert len(r.authorities) == 1 and {"2007 NSCA 19", "216 CCC3D 490"} <= set(r.authorities[0].keys)
    text = "[1] Canada (Attorney General) v Canadian Human Rights Commission (sub nom Caring Society of Canada v Canada (Attorney General)), 2013 FCA 75.\n"
    assert cases_of(text) == ["Canada (Attorney General) v Canadian Human Rights Commission"]


@pytest.mark.parametrize("words, name", [
    ("in Hilov. Canada (Minister of Employment and Immigration) (1991), 130 N.R. 236 (F.C.A.)", "Hilo v. Canada (Minister of Employment and Immigration)"),
    ("in Toth v.Canada (M.C.I.) (1988), 86 N.R. 302 (F.C.A.)", "Toth v. Canada (M.C.I.)"),
    ("in R. v. R. (D.) (1999), 138 C.C.C. (3d) 405 (Nfld. C.A.)", "R. v. R. (D.)"),
    ("namely Her Majesty the Queen v. Robert Plasse, A-693-99", "Her Majesty the Queen v. Robert Plasse"),
])
def test_names_with_a_lost_space_or_initials(words, name):
    assert cases_of(f"[1] The rule is stated {words}, and it applies.\n") == [name]


def test_a_footnote_belongs_to_the_name_it_stands_on():
    body = ("The question has been considered before and the answer has always been the same, as the following cases show. " * 3
            + "See Lawson v. Interior Tree Committee5; Potato Marketing Board v. Willis Inc.6; Lymburn v. Mayland7. The appeal fails.\n")
    notes = "5 [1931] S.C.R. 357.\n6 [1952] 2 S.C.R. 392.\n7 [1932] A.C. 318.\n"
    r = read_cases(body + notes, "SCC", "Gregory v. Quebec", "[1961] SCR 584")
    assert {a.name: a.keys[0] for a in r.authorities} == {
        "Lawson v. Interior Tree Committee": "1931 SCR 357", "Potato Marketing Board v. Willis Inc.": "1952 2 SCR 392", "Lymburn v. Mayland": "1932 AC 318"}


def test_a_number_repeated_without_its_year_is_the_same_case():
    r = read_cases("[1] Taylor v. Caldwell, [1863] 3 B. & S. 826, applies. The leading case is Taylor v. Caldwell, 3 B. & S. 826.\n", "SCC", "Mills v. Ranch", "[1924] SCR 671")
    assert len(r.authorities) == 1


def test_a_list_of_court_files_is_not_a_case():
    assert rows_of("[1] The motions in Court File Nos. A-310-20, A-134-21, A-163-21, A-164-21 and A-175-21 are dismissed.\n") == []


def test_a_company_in_the_story_is_not_its_case():
    text = ("[1] The test is in Apotex Inc. v. Canada (Attorney General), 2010 FC 1310.\n\n[2] The notice was sent by Apotex to the Minister.\n\n"
            "[3] The claim of Apotex is weak.\n")
    assert [r.kind for r in rows_of(text, title="Merck v. Pharmascience", own="2024 FC 1")] == ["case"]


def test_one_name_with_two_numbers_goes_to_the_decision_each_mention_prints():
    lib = Library(LIBRARY + [dict(id=9, court="FC", citation="2012 FC 88", secondary_citation=None, title="Singh v. Canada (Citizenship and Immigration)", date="2012-01-20")])
    got = linked("[1] See Singh v. Canada (Citizenship and Immigration), 2010 FC 55.\n\n[2] See also Singh v. Canada (Citizenship and Immigration), 2011 FC 77.\n", lib)
    assert [g[1] for g in got] == [5, 6]


def test_an_article_about_a_case_is_not_a_second_case():
    rows = rows_of("[1] See Canada (House of Commons) v. Vaid, 2005 SCC 30, [2005] 1 S.C.R. 667.\n\n"
                   "[2] The rule is old (S. Chaplin, “House of Commons v. Vaid: Parliamentary Privilege and the Constitution” (2009), 2 J.P.P.L. 153, at p. 154).\n\n"
                   "[3] It was restated in “Unissued Cheques and the Payee — Vaid v. CIBC” (1997), 28 Can. Bus. L.J. 177.\n\n[4] In Vaid, at para. 29, the rule is clear.\n")
    assert len({r.group_index for r in rows}) == 1 and rows[-1].citation_text == "Vaid, at para. 29"


def test_a_name_in_front_of_the_judgment_below_does_not_rename_it():
    rows = rows_of("[1] The test is in R. v. Henry, 2005 SCC 76.\n\n[2] The Court of Appeal, 2011 ONCA 143, set aside the verdict.\n\n"
                   "[3] It did so on the basis of the decision in Henry (2011 ONCA 143, 276 O.A.C. 106).\n\n[4] In Henry, at para. 25, the witness had testified before.\n")
    assert [r.case_name for r in rows if r.group_index == rows[-1].group_index][0] == "R. v. Henry"


def test_a_surname_nobody_here_has_is_the_case_and_a_company_is_not():
    story = "".join(f"\n\n[{n}] Nothing obliges the court to follow Dunn. The declaration of force by Apotex was late." for n in range(3, 14))
    rows = rows_of("[1] R. v. Dunn (1999), 28 C.R. (5th) 295 is relied on.\n\n[2] So is Apotex Inc. v. Canada (Health), 2010 FC 55." + story)
    said = [r.citation_text for r in rows]
    assert said.count("Dunn") == 11 and "Apotex" not in said


def test_the_court_the_sentence_names_settles_a_shared_name(lib):
    got = linked("[1] See Mason v. Canada (Citizenship and Immigration), 2019 FC 1251, and Mason v. Canada (Citizenship and Immigration), 2023 SCC 21.\n\n"
                 "[2] As the Supreme Court of Canada held in Mason, reasons matter.\n\n[3] In Mason, this Court found otherwise.\n\n[4] The parties cite Mason.\n", lib)
    assert got[-3:] == [("Mason", 3), ("Mason", 4), ("Mason", "fits_several_cases")]


@pytest.mark.parametrize("text, short", [
    ("[1] See R. v. Van, 2009 SCC 22.\n\n[2] The error was harmless (Van, at para. 35).\n", "Van, at para. 35"),
    ("[1] See Palomo v Canada (Citizenship and Immigration), 2011 FC 1163 (Harrington) [Palomo].\n\n[2] Regarding Palomo, the applicant is wrong.\n", "Palomo"),
    ("[1] See Canadian Copyright Licensing Agency (Access Copyright) v. Alberta, 2015 FCA 268.\n\n[2] In Access Copyright, supra, at para. 25, the motion failed.\n", "Access Copyright, supra, at para. 25"),
])
def test_short_names_that_were_missed(text, short):
    rows = rows_of(text)
    assert [r.citation_text for r in rows][1:] == [short] and {r.group_index for r in rows} == {0}


def test_a_court_file_links_only_to_the_decision_of_the_printed_date():
    lib = Library([*LIBRARY, dict(id=50, court="FCA", citation="2008 FCA 196", secondary_citation=None, title="Jenner v. Canada", date="2008-05-28", docket_number="A-601-06")])
    story = "[1] " + "The parties agree on the facts. " * 60 + "\n\n"
    other = linked(story + "[2] In an order made on March 31, 2007, in Jenner v. Canada, docket A-601-06, the Court refused costs.\n", lib)
    same = linked(story + "[2] See Jenner v. Canada, May 28, 2008, docket A-601-06.\n", lib)
    assert other[0][1] == "court_file_not_held" and same[0][1] == 50


def test_a_date_in_may_is_not_the_may_case():
    text = "[1] See May v. Ferndale Institution, 2005 SCC 82.\n\n[2] May, at para. 40, explains the test.\n\n[3] On May 14, 2013, he applied. In May 2014 he was refused.\n"
    assert [r.citation_text for r in rows_of(text)][1:] == ["May, at para. 40"]


def test_a_body_with_a_defined_name_is_not_a_case():
    text = "[1] The decision is Bell Canada v. Rogers, 2019 CITT 12 [Tribunal].\n\n[2] The Tribunal finds that Rogers engaged in it. If the Tribunal is right, the appeal fails.\n"
    assert [r.kind for r in rows_of(text)] == ["case"]


def test_one_province_is_not_another(lib):
    rows = rows_of("[1] See Manitoba v. Canadian Copyright Licensing Agency (Access Copyright), 2013 FCA 91.\n\n"
                   "[2] See Alberta (Education) v. Canadian Copyright Licensing Agency (Access Copyright), 2012 SCC 37.\n\n[3] So says Alberta v. Access Copyright at para. 27.\n")
    assert [r.group_index for r in rows] == [0, 1, 1]


def test_a_trial_report_and_the_appeal_are_two_cases():
    rows = rows_of("[1] In Morin v. Canada (Attorney General) (2007), 332 F.T.R. 136, the Federal Court found so.\n\n[2] In Morin v. Canada (Attorney General), 2008 FCA 269, the appeal was dismissed.\n")
    assert [r.group_index for r in rows] == [0, 1]


def test_short_names_that_say_the_court():
    rows = rows_of("[1] In Apotex Inc. v. Merck & Co. Inc. (2009), 76 C.P.R. (4th) 1 [Merck F.C.A.], the claim failed; see Apotex Inc. v. Merck & Co. Inc., 2008 FC 1185 (Merck F.C.).\n\n"
                   "[2] The scope was settled in Merck F.C.A. at paras. 45 to 61, confirming Merck F.C. at para. 97.\n")
    assert [(r.citation_text[:12], r.group_index) for r in rows][2:] == [("Merck F.C.A.", 0), ("Merck F.C. a", 1)]


@pytest.mark.parametrize("verb, group", [("aff'd", 0), ("rev'd", 1)])
def test_a_short_name_after_the_appeal_means_the_first_judgment(verb, group):
    rows = rows_of(f"[1] See Love v. Canada (Privacy Commissioner), 2014 FC 643, {verb} 2015 FCA 198, at para. 8 [Love].\n\n[2] In Love, at para. 82, Justice Russell held so.\n")
    assert [r.group_index for r in rows] == [0, 1, group]


@pytest.mark.parametrize("text, short, group", [
    ("[1] See Dr. Q v. College of Physicians and Surgeons, 2003 SCC 19; A.U.P.E. v. Board of Governors of Olds College, [1982] 1 S.C.R. 923.\n\n[2] Defer to them: see Olds College, supra, at pp. 926-27.\n",
     "Olds College, supra, at pp. 926-27", 1),
    ("[1] See Canada (Public Safety) v. Weldemariam, 2024 FCA 69 [Weldemariam].\n\n[2] It applies under the IRPA. Weldemariam suggests that it does.\n", "Weldemariam", 0),
    ("[1] In Suresh v. Canada, 2002 SCC 1, terrorism is defined.\n\n[2] Use the definition set out in the decision in Suresh (Fuentes v. Canada, 2003 FCT 379).\n", "Suresh", 0),
])
def test_more_short_names(text, short, group):
    assert (short, group) in [(r.citation_text, r.group_index) for r in rows_of(text)]


def test_a_wrong_stored_date_does_not_make_a_case_later():
    lib = Library([dict(id=1, court="FC", citation="2008 FC 184", secondary_citation=None, title="Ab Hassle v. Apotex Inc.", date="2007-02-13", docket_number="T-1-07"),
                   dict(id=2, court="FCA", citation="2007 FCA 327", secondary_citation=None, title="Roe v. Doe", date="2007-10-16", docket_number="A-1-07")])
    rows = rows_of("[1] The Court of Appeal so held in a judgment released October 16, 2007 (2007 FCA 327).\n")
    parts = resolve_rows([dict(row_seq=i, **vars(r)) for i, r in enumerate(rows)], 1, lib, "2007-02-13")
    assert [p["target_case_id"] for p in parts] == [2]


def groups(text):
    return [(r.citation_text, r.group_index) for r in rows_of(text)]


@pytest.mark.parametrize("text", [
    "[1] See Dunsmuir v. New Brunswick, 2008 SCC 9 at para 47, [2009] 1 SCR 339.\n\n[2] See Canada (Citizenship and Immigration) v. Khosa, 2009 SCC 12, [2009] 1 SCR 339 at para 59.\n",
    "[1] See Hunt v. Carey Canada Inc., [1990] 2 S.C.R. 959, 74 D.L.R. (4th) 321.\n\n[2] See Operation Dismantle Inc. v. The Queen, [1985] 1 S.C.R. 441, 74 D.L.R. (4th) 321.\n",
    "[1] See M.C.I. v. Thanabalasingham, 2004 FCA 4.\n\n[2] See M.C.I. v. Thanabalasingham, [2003] F.C.J. No. 1548.\n",
    "[1] See Pfizer Canada Inc. v. Canada (Minister of Health), 2008 FC 500.\n\n[2] See Pfizer Canada Inc. v. Canada (Minister of Health), [2007] 2 F.C.R. 137.\n",
])
def test_a_misprinted_or_impossible_number_does_not_join_two_cases(text):
    assert [r.group_index for r in rows_of(text)] == [0, 1]


def test_a_name_starts_after_the_short_name_before_it():
    rows = rows_of("[1] They rely on Canada (Attorney General) v. Brault, [1987] 2 S.C.R. 489 (\"Brault\").\n\n[2] They argue that Brault and Doré v. Canada, [1987] 2 S.C.R. 503 (\"Doré\") apply.\n\n[3] The decisions in Brault and Doré are overtaken.\n")
    assert [(r.group_index, r.case_name) for r in rows] == [(0, "Canada (Attorney General) v. Brault"), (0, "Canada (Attorney General) v. Brault"), (1, "Doré v. Canada"), (0, "Canada (Attorney General) v. Brault"), (1, "Doré v. Canada")]
    rows = rows_of("[1] See Canada (Citizenship and Immigration) v Vavilov, 2019 SCC 65, reasons by Chief Justice Wagner [Vavilov], and Canada Post Corp v Canadian Union of Postal Workers, 2019 SCC 67.\n")
    assert "Canada Post Corp v Canadian Union of Postal Workers" in [r.case_name for r in rows]


def test_a_level_of_court_after_a_short_name():
    text = "[1] See Seck v Canada (Attorney General), 2011 FC 1355 [Seck]; Seck v Canada (Attorney General), 2012 FCA 314 at paras 21-22 [Seck, FCA].\n\n[2] In Seck FCA, above, at para 48, the Court of Appeal held so. In Seck, the judge did not.\n"
    assert [r.group_index for r in rows_of(text)] == [0, 1, 1, 0]


def test_a_test_named_after_two_cases():
    text = "[1] See Dagenais v. Canadian Broadcasting Corp., [1994] 3 S.C.R. 835, and R. v. Mentuck, 2001 SCC 76 (\"Dagenais/Mentuck test\").\n\n[2] The Dagenais/Mentuck test did not apply.\n"
    assert [g for _, g in groups(text)] == [0, 1, 0, 1]


def test_two_names_in_a_row_without_numbers():
    text = "[1] It was followed in Kamloops (City of) v. Nielsen and B.D.C. Ltd. v. Hofstrand Farms Ltd. in that order.\n"
    assert [r.case_name for r in rows_of(text)] == ["Kamloops (City of) v. Nielsen", "B.D.C. Ltd. v. Hofstrand Farms Ltd."]


@pytest.mark.parametrize("cite, later_words, short", [
    ("R. v. Power, [1994] 1 S.C.R. 601", "As L'Heureux-Dubé J. explained in Power, at p. 616: the prosecutor decides.", "Power, at p. 616"),
    ("R. v. City of Sault Ste. Marie, [1978] 2 S.C.R. 1299", "The burden was on the defendant: Sault Ste Marie, at pp. 1325-1326.", "Sault Ste Marie, at pp. 1325-1326"),
    ("Chelsea (Municipality) v. Canada (Attorney General), 2024 FCA 89", "The charter applies (citing Chelsea (Municipality), at para 44).", "Chelsea (Municipality), at para 44"),
    ("Baier v Alberta, 2007 SCC 31 [Baier]", "The Court in Baier said that this would not follow.", "Baier"),
    ("Wells v. Newfoundland, [1999] 3 S.C.R. 199", "These effects do not end the agreement. Wells also undermines the proposition.", "Wells"),
    ("Hassan v Canada (Solicitor General), 2004 FC 564", "As for Hassan, unlike the present case, it dealt with a risk.", "Hassan"),
    ("Fontaine v. Canada (Attorney General), 2017 FC 431", "It was rejected because of the Federal Court's Fontaine decision.", "Fontaine"),
    ("Canadian Council of Churches v. Canada, [1992] 1 S.C.R. 236 [Canadian Council of Churches]", "Though Canadian Council of Churches was a Charter case, it applies.", "Canadian Council of Churches"),
])
def test_short_names_inside_a_sentence(cite, later_words, short):
    assert short in [r.citation_text for r in rows_of(f"[1] See {cite}.\n\n[2] {later_words}\n")]


@pytest.mark.parametrize("words", ["Mr. Power left the plant. Power was cut at noon.", "The City of Sault Ste. Marie is in Ontario.", "Alberta says that Baier J. sat."])
def test_people_and_places_are_not_the_case(words):
    rows = rows_of("[1] See R. v. Power, [1994] 1 S.C.R. 601; R. v. City of Sault Ste. Marie, [1978] 2 S.C.R. 1299; Baier v Alberta, 2007 SCC 31.\n\n[2] " + words + "\n")
    assert len(rows) == 3


MORE = [
    dict(id=11, court="FC", citation="2006 FC 1245", secondary_citation=None, title="Olah v. Canada (Attorney General)", date="2006-10-18"),
    dict(id=12, court="FCA", citation="2004 FCA 172", secondary_citation=None, title="Canada v. Tremblay", date="2004-04-28"),
    dict(id=13, court="SCC", citation="[1998] 1 SCR 27", secondary_citation=None, title="Rizzo & Rizzo Shoes Ltd. (Re)", date="1998-01-22"),
    dict(id=14, court="SCC", citation="2024 SCC 21", secondary_citation=None, title="Canadian Broadcasting Corp. v. Named Person", date="2024-06-07"),
    dict(id=15, court="FC", citation="2009 FC 709", secondary_citation=None, title="Chowdhury v. Canada (Citizenship and Immigration)", date="2009-07-09"),
    dict(id=16, court="FC", citation="2008 FC 408", secondary_citation=None, title="Singh v. Canada (Citizenship and Immigration)", date="2008-04-01"),
]


@pytest.mark.parametrize("cite, target", [
    ("Olah v. Canada (Attorney General) (2006), 301 F.T.R. 274", 11),
    ("Canada v. Tremblay, [2004] 4 F.C.R. 165 (C.A.)", 12),
    ("Rizzo & Rizzo Shoes Ltd. (Re), [1988] 1 S.C.R. 27", 13),
    ("Société Radio-Canada c Personne désignée, 2024 CSC 21", 14),
    ("Choudry v. Canada (Minister of Citizenship and Immigration), 2009 FC 709", 15),
    ("Navidi v Canada (Citizenship and Immigration), 2008 FC 408", "name_and_number_disagree"),
    ("Olah v. Canada (Attorney General) (2003), 230 F.T.R. 274", "gap_in_scope_not_held"),
])
def test_name_year_and_court_find_the_decision(cite, target):
    assert linked(f"[1] See {cite}.\n", Library(MORE), date="2025-01-02")[0][1] == target


@pytest.mark.parametrize("text", [
    "[1] See Merck & Co. v. Apotex Inc. (2003), 315 N.R. 175.\n\n[2] See Apotex Inc. v. Merck & Co., 2003 FCA 438.\n",                       # 315 N.R. 175 is 2003 FCA 488
    "[1] See Tourki v. Canada (2006), 285 F.T.R. 291.\n\n[2] See Tourki v. Canada, 2007 FC 746.\n",
    "[1] See Gilead Sciences Inc. v. Canada (Health) (2012), 435 N.R. 188.\n\n[2] See Gilead Sciences Inc. v. Canada (Health) (2013), 445 F.T.R. 1.\n",
    "[1] See Huerta v. Canada (Citizenship and Immigration), 2008 FC 721; Chagoya v. Canada (Citizenship and Immigration), 2008 FC 721.\n",
])
def test_two_decisions_of_the_same_name_stay_two(text):
    assert [r.group_index for r in rows_of(text)] == [0, 1]


@pytest.mark.parametrize("text, name", [
    ("[1] See Singh v. Canada (Citizenship and Immigration), 2009 FC 620 at para. 8. However, Singh and da Silva v. Canada (Citizenship and Immigration), 2007 FC 1138 differ.\n", "da Silva v. Canada (Citizenship and Immigration)"),
    ("[1] In O'Malley (at p. 555) and Central Okanagan School District No. 23 v. Renaud, [1992] 2 S.C.R. 970, the duty was set out.\n", "Central Okanagan School District No. 23 v. Renaud"),
    ("[1] See Singh and Kaur v. Canada (Citizenship and Immigration), 2009 FC 620.\n", "Singh and Kaur v. Canada (Citizenship and Immigration)"),
])
def test_a_short_name_before_and_is_another_case(text, name):
    assert name in [r.case_name for r in rows_of(text)]


STEPS = [
    dict(id=21, court="FC", citation="2003 FC 1023", secondary_citation=None, title="Xie v. Canada (Minister of Citizenship and Immigration)", date="2003-09-04"),
    dict(id=22, court="FCA", citation="2004 FCA 250", secondary_citation=None, title="Xie v. Canada (Minister of Citizenship and Immigration)", date="2004-06-30"),
    dict(id=23, court="FC", citation="2020 FC 763", secondary_citation=None, title="Hare v. Canada (Citizenship and Immigration)", date="2020-07-10"),
    dict(id=24, court="FC", citation="2020 FC 73", secondary_citation=None, title="Hardy v. Canada (Attorney General)", date="2020-01-16"),
    dict(id=25, court="SCC", citation="[1951] SCR 138", secondary_citation=None, title="Lethbridge Collieries Ltd. v. The King", date="1950-12-01"),
]


@pytest.mark.parametrize("cite, target", [
    ("Xie v. Canada (Minister of Citizenship and Immigration), [2004] 2 F.C.R. 372, aff'd 2004 FCA 250", 21),
    ("Xie v. Canada (Minister of Citizenship and Immigration), [2004] 2 F.C.R. 372", "gap_in_scope_not_held"),
    ("Hare v. Canada (Citizenship and Immigration), 2020 FC 73", 23),
])
def test_the_right_step_and_the_right_name(cite, target):
    assert linked(f"[1] See {cite}.\n", Library(STEPS), date="2025-01-02")[0][1] == target


THIRD = [
    dict(id=31, court="FC", citation="2005 FC 1332", secondary_citation=None, title="Abbott Laboratories v. Canada (Health)", date="2005-09-29"),
    dict(id=32, court="FCA", citation="2006 FCA 187", secondary_citation=None, title="Abbott Laboratories v. Canada (Health)", date="2006-05-18"),
    dict(id=33, court="FC", citation="2002 FCT 512", secondary_citation=None, title="Harb v. Canada (Minister of Citizenship and Immigration)", date="2002-05-06"),
    dict(id=34, court="FC", citation="2012 FC 767", secondary_citation=None, title="Allergan Inc. v. Canada (Health)", date="2012-06-18"),
]


@pytest.mark.parametrize("cite, targets", [
    ("Abbott Laboratories v. Canada (Minister of Health) (2006), 350 N.R. 242; Abbott Laboratories v. Canada (Minister of Health) (2005), 45 C.P.R. (4th) 81 (F.C.)", [32, 31]),
    ("Harb v. Canada (Minister of Citizenship and Immigration) (2003), 238 F.T.R. 194", ["gap_in_scope_not_held"]),
    ("Allergan Inc. v. Canada (Minister of Health) (2012), 999 N.R. 269", ["gap_in_scope_not_held"]),
])
def test_the_year_in_round_brackets_is_the_year_of_the_decision(cite, targets):
    assert [x[1] for x in linked(f"[1] See {cite}.\n", Library(THIRD, forms={"45 CPR4TH 81": (31, 2), "350 NR 242": (32, 4)}), date="2025-01-02")] == targets


def test_a_short_name_that_says_the_court_goes_to_that_judgment():
    rows = rows_of("[1] See Weatherford Canada Ltd v Corlac Inc, 2011 FCA 228 at para 42, rev'g on other grounds 2010 FC 602 [Weatherford FCA]. See Weatherford FCA, above at para 52.\n")
    assert [r.group_index for r in rows] == [0, 1, 0]


def test_a_name_for_three_cases_is_not_the_name_of_one():
    rows = rows_of("[1] See R. v. Miller, [1985] 2 S.C.R. 613, and Morin v. National Special Handling Unit Review Committee, [1985] 2 S.C.R. 662 (collectively, the \"Miller trilogy\"). The Miller trilogy settled this.\n")
    assert [r.group_index for r in rows] == [0, 1, 0, 0]


def test_two_names_before_one_mark():
    text = "[1] This was said in Vaillancourt v. The Queen, supra, and Re Gerson, Re Nightingale[2]. More was said in Boggs v. The Queen[1].\n" + "Words of the judgment. " * 20 + "\n\n[1] [1981] 1 S.C.R. 49.\n[2] [1946] S.C.R. 538.\n"
    first = [r for r in rows_of(text, court="SCC") if "Vaillancourt" in (r.case_name or "")]
    assert all("538" not in (r.citation_text or "") for r in first)


@pytest.mark.parametrize("words", [
    "Relying on Tapambwa, the officer refused.", "On the basis of Tapambwa, the officer refused.", "The precedent in Tapambwa (Oakes at para 12) governs.",
    "In Tapambwa, Nadon JA held that the test is strict.", "We follow Tapambwa FCA at para 85.",
])
def test_words_that_lean_on_a_case(words):
    text = f"[1] See Tapambwa v. Canada (Citizenship and Immigration), 2019 FCA 34, and R. v. Oakes, [1986] 1 S.C.R. 103.\n\n[2] {words}\n"
    assert len([r for r in rows_of(text) if r.group_index == 0]) == 2


def test_a_name_ends_before_the_next_case():
    rows = rows_of("[1] See Hunter v. Southam Inc., [1984] 2 S.C.R. 145; R. v. Duarte, [1990] 1 S.C.R. 30.\n\n[2] It emerges from an examination of Hunter v. Southam and Duarte as a matter of course.\n")
    assert [r.group_index for r in rows] == [0, 1, 0, 1]


PINNED = """[1] See R. v. Al Klippert Ltd., [1998] 1 S.C.R. 737; R. v. Vu, 2013 SCC 60; Construction Montcalm Inc. v. Min. Wage Com., [1979] 1 S.C.R. 754; Reference re Broome v. Prince Edward Island, 2010 SCC 11;
Canada (Information Commissioner) v. Canada (Prime Minister), 2019 FCA 95; Johns-Manville Canada Inc. v. The Queen, [1985] 2 S.C.R. 46; Big M Drug Mart Ltd. v. R., [1985] 1 S.C.R. 295; Del Ridge Homes Inc. v. Ledgemark Homes Inc., 2022 FC 566.

[2] %s
"""


@pytest.mark.parametrize("words, case", [
    ("The factors are not absolute (Klippert, at para. 13).", 0), ("See Vu, at paras. 40\u201141 and 47.", 1), ("In the words of Beetz J. in Montcalm, supra, at p. 768.", 2), ("See also Broome, at para. 20.", 3),
    ("The burden is on the institution (Prime Minister at para 37).", 4), ("In Johns\u2011Manville Estey J. said this.", 5), ("In Big M Drug Mart Ltd., Dickson J. summarized it.", 6), ("See Del Ridges Homes, at paras 37 and 38.", 7),
])
def test_a_part_of_the_name_with_a_paragraph_is_the_case(words, case):
    assert case in [r.group_index for r in rows_of(PINNED % words) if r.offset_start > PINNED.index("[2]")]


@pytest.mark.parametrize("words", ["Le contrôle est rigoureux (Vavilov, au para 13).", "The Applicants rely upon Vavilov at paragraphs 21-25 for this."])
def test_a_known_case_never_cited_in_full(words, lib):
    assert len(rows_of(f"[1] {words}\n")) == 1


@pytest.mark.parametrize("text, groups", [
    ("[1] See Halford v Seed Hawk Inc, 2004 FC 88, rev'd in part on other grounds, 2006 FCA 275 [Halford]. See Halford at para 95.\n", [0, 1, 0]),
    ("[1] See Pfizer Canada Inc. v. Canada (Minister of Health), 2007 FC 187; Pfizer Canada Inc. v. Canada (Minister of Health) (2007), 59 C.P.R. (4th) 166.\n", [0, 1]),
    ("[1] See Astrazeneca AB v. Apotex Inc. [2004] F.C.J. No. 54.\n\n[2] See Astrazeneca AB v. Apotex Inc., 2004 FC 761.\n", [0, 1]),
    ("[1] See Bacardi & Co. v. Havana Club Holding S.A., 2004 FCA 220; Bacardi & Co. v. Havana Club Holding S.A., 2003 FC 938.\n\n[2] See Bacardi & Co. v. Havana Club Holding S.A., (T.D.), above, at paragraph 19.\n", [0, 1, 1]),
    ("[1] See R. v. McClure, 2001 SCC 14; Smith v. Jones, [1999] 1 S.C.R. 455.\n\n[2] It is not an exception (see generally McClure and Smith v. Jones).\n", [0, 1, 0, 1]),
])
def test_which_judgment_a_name_means(text, groups):
    assert [r.group_index for r in rows_of(text)] == groups


def test_a_common_name_one_digit_away_is_no_misprint():
    many = [dict(id=100 + i, court="FC", citation=f"2025 FC {480 + i}", secondary_citation=None, title="Singh v. Canada (Citizenship and Immigration)", date="2025-03-10") for i in range(9)]
    assert linked("[1] See Singh v Canada (Citizenship and Immigration), 2025 FC 437 at para 11.\n", Library(many), date="2025-09-02")[0][1] == "gap_in_scope_not_held"


def test_two_decisions_printed_with_one_number_stay_two():
    text = "[1] See Huerta v. Canada (Citizenship and Immigration), 2008 FC 721; Chagoya v. Canada (Citizenship and Immigration), 2008 FC 721, [2008] A.C.F. no 908 (QL).\n"
    assert [r.group_index for r in rows_of(text)] == [0, 1]


@pytest.mark.parametrize("words", [
    "The application of Miller is not in doubt.", "In my view Miller stands for that proposition.", "The Board erred by not following what was missing in Miller (Miller, above at para 22).", "Referencing Miller, the respondent submits this.",
])
def test_a_surname_that_is_an_ordinary_word_too(words):
    text = f"[1] See Miller v. Canada (Attorney General), 2002 FCA 370. In Miller, the Court said that a miller must keep records.\n\n[2] {words}\n"
    assert any(r.offset_start > text.index("[2]") for r in rows_of(text))


@pytest.mark.parametrize("cite, target", [
    ("Larocque, 2006 FC 694", 42), ("Meredith v. Canada (Attorney General), 2015 SCC 1", 44),
])
def test_the_very_name_one_key_away(cite, target):
    rows = [
        dict(id=41, court="FC", citation="2006 FC 694", secondary_citation=None, title="Staykova v. Canada (Citizenship and Immigration)", date="2006-06-05"),
        dict(id=42, court="FC", citation="2005 FC 694", secondary_citation=None, title="Larocque v. Canada (Fisheries and Oceans)", date="2005-05-13"),
        dict(id=43, court="SCC", citation="2015 SCC 1", secondary_citation=None, title="Mounted Police Association of Ontario v. Canada (Attorney General)", date="2015-01-16", parties=["meredith", "mounted"]),
        dict(id=44, court="SCC", citation="2015 SCC 2", secondary_citation=None, title="Meredith v. Canada (Attorney General)", date="2015-01-16"),
    ]
    assert linked(f"[1] See {cite}.\n", Library(rows), date="2025-01-02")[0][1] == target


def test_a_remark_in_brackets_does_not_join_two_names():
    rows = rows_of("[1] See Canada Trustco Mortgage Co. v. Canada, 2005 SCC 54.\n\n[2] See Canada Trustco (cited by the judge, as noted above) and Rizzo & Rizzo Shoes Ltd. (Re), [1998] 1 S.C.R. 27.\n")
    assert [r.case_name for r in rows][-1] == "Rizzo & Rizzo Shoes Ltd. (Re)"


@pytest.mark.parametrize("words", ["Coram: Wagner, Miller and Rowe JJ. heard it.", "The officials accepted Miller's disclosure.", "The charge against Miller was laid."])
def test_a_surname_that_is_a_person(words):
    text = f"[1] See Miller v. Canada (Attorney General), 2002 FCA 370. A miller must keep records.\n\n[2] {words}\n"
    assert not any(r.offset_start > text.index("[2]") for r in rows_of(text))


@pytest.mark.parametrize("cite, target", [
    ("Boulis v. Minister of Manpower and Immigration, [1974] S.C.R. 874", 62),      # one digit off [1974] S.C.R. 875, not a page inside Brooks
    ("Minister of Manpower and Immigration v. Brooks, [1974] S.C.R. 860", 61),
])
def test_a_page_inside_a_decision_or_a_slip(cite, target):
    rows = [dict(id=61, court="SCC", citation="[1974] SCR 850", secondary_citation=None, title="Minister of Manpower and Immigration v. Brooks", date="1973-02-28"),
            dict(id=62, court="SCC", citation="[1974] SCR 875", secondary_citation=None, title="Boulis v. Minister of Manpower and Immigration", date="1972-03-30")]
    assert linked(f"[1] See {cite}.\n", Library(rows), date="2005-01-02")[0][1] == target


@pytest.mark.parametrize("alias, target", [("Galindo Camayo", "2022 FCA 50"), ("Camayo", "2020 FC 213")])
def test_the_short_name_after_an_appeal(alias, target):
    text = f"[1] See Camayo v Canada (Citizenship and Immigration), 2020 FC 213 at para 17, aff'd 2022 FCA 50 [{alias}] at paras 39-43.\n\n[2] The test is set out in {alias} at para 84.\n"
    r = read_cases(text, "FC", "Najeeb v. Canada (Citizenship and Immigration)", "2024 FC 461")
    last = [m for m in r.mentions if m.start > text.index("[2]")]
    assert [target in " ".join(n.text for n in r.authorities[m.authority].numbers) for m in last] == [True]


def test_a_union_branch_keeps_its_name():
    text = "[1] See Alberta Union of Provincial Employees, Branch 63 v. Board of Governors of Olds College, [1982] 1 S.C.R. 923, at p. 935.\n\n[2] Labour arbitrators: see Olds College, supra, at pp. 926-27.\n"
    r = read_cases(text, "SCC", "Voice Construction Ltd. v. Construction & General Workers' Union, Local 92", "2004 SCC 23")
    assert [m.authority for m in r.mentions] == [0, 0] and r.authorities[0].name.startswith("Alberta Union")


def test_a_tie_between_two_rare_words_is_not_left_to_chance():
    rows = [dict(id=71, court="FC", citation="2004 FC 209", secondary_citation=None, title="Quigley v. Harbourfront Corp.", date="2004-02-10"),
            dict(id=72, court="FC", citation="2004 FC 210", secondary_citation=None, title="Exerleisure v. Canada (Attorney General)", date="2004-02-11"),
            dict(id=73, court="FC", citation="2004 FC 211", secondary_citation=None, title="Outletmark v. Canada (Attorney General)", date="2004-02-11")]
    assert Library(rows).same_name("Quigley Exerleisure Outletmark v. Harbourfront Corp.", {2004}, {"FC"}) == [71]


def test_a_report_that_lost_its_volume_is_not_a_decision_number():
    keys = [k for n in find_numbers("[2012] FCR 473 ") for k in n.keys]
    assert keys == ["2012 FCR 473"]


def test_a_judge_beside_a_number_the_library_holds():
    rows = [dict(id=81, court="FC", citation="2009 FC 982", secondary_citation=None, title="Brokenhead First Nations v. Canada", date="2009-09-30"),
            dict(id=82, court="FC", citation="2009 FC 682", secondary_citation=None, title="Campbell v. Canada (Citizenship and Immigration)", date="2009-07-02")]
    assert 82 not in [x[1] for x in linked("[1] The Judgment of Justice Campbell, 2009 FC 982, determined costs.\n", Library(rows), date="2013-01-30")]


def test_the_judgment_appealed_from_on_the_last_page():
    text = "[1] See Smith v. Canada, 2004 FC 9.\n\nFEDERAL COURT OF APPEAL\nNAMES OF COUNSEL AND SOLICITORS OF RECORD\nDOCKET: A-131-08 (APPEAL FROM A JUDGMENT OF JUSTICE O’KEEFE OF THE FEDERAL COURT (2008 FC 203) DATED FEBRUARY 18, 2008)\n"
    r = read_cases(text, "FCA", "Spike Marks Inc. v. Canada (Attorney General)", "2008 FCA 406")
    assert "2008 FC 203" in [k for m in r.mentions for k in m.keys]


def test_a_short_name_before_a_bracket_and_a_named_trial_decision():
    text = ("[1] Canada (Minister of Citizenship and Immigration) v Vavilov, 2019 SCC 65 [Vavilov] applies. Corlac Inc v Weatherford Canada Inc, 2010 FC 602, varied 2011 FCA 228 at paras 123-124 [Corlac].\n\n"
            "[2] The standard is the same even after Vavilov (Ntamag v Canada (Citizenship and Immigration), 2020 FC 40 at para 7).\n\n[3] Justice Phelan in the Federal Court decision of Corlac at para 337, held so.\n")
    r = read_cases(text, "FC", "Ponican v. Canada (Citizenship and Immigration)", "2020 FC 999")
    named = {m.name: " ".join(r.authorities[m.authority].keys) for m in r.mentions if m.start > text.index("[2]") and m.authority is not None}
    assert "2019 SCC 65" in named["Vavilov"] and "2010 FC 602" in named["Corlac"]


# ---- 2027-01-01 (Daniel: "only when safe"): a bare pinpoint later in the sentence that opens "In <name>,"
_FULL = "Canada (Minister of Citizenship and Immigration) v. Vavilov, 2019 SCC 65, [2019] 4 S.C.R. 653 [Vavilov]. "


def _pins(body: str) -> list[list[str]]:
    text = "[1] The Court considered " + _FULL + body
    return [m.pins for m in read_cases(text, court="FC").mentions if text[m.start : m.end].startswith("Vavilov") and m.start > 120]


def test_a_bare_pinpoint_in_the_same_sentence_goes_to_the_case_that_opens_it():
    assert _pins("[2] In Vavilov, the Supreme Court was clear that scrutiny applies (at para 67). The end.") == [["at para 67"]]


@pytest.mark.parametrize(
    "body",
    [
        "[2] In Vavilov, the Court revised the framework. The Court set a presumption (paras. 10 and 17).",  # next sentence
        "[2] In Vavilov, the Court of Appeal said the test was unclear (para. 9).",  # a lower court in between
        "[2] In Vavilov, the Court said that “much is left unclear” (para. 9).",  # words quoted from elsewhere
        "[2] In Vavilov, the Court relied on Dunsmuir v. New Brunswick, 2008 SCC 9 (para. 47).",  # another case in between
        "[2] The court said that Vavilov leaves things unclear (para. 9).",  # the sentence does not open with the name
        "[2] In Vavilov, the Court said the tribunal must justify its reading (para. 9).",  # lower case: a tribunal
        "[2] In Vavilov, the Court held that the board erred (para. 9).",  # lower case: a board
        "[2] In Vavilov, the Court noted what the minister argued (para. 9).",
        "[2] In Vavilov, the Court looked at how the decision-maker read the Act (para. 9).",
        "[2] In Vavilov, the Court agreed with the member of the commission (para. 9).",
    ],
)
def test_a_bare_pinpoint_is_left_alone_when_it_might_belong_elsewhere(body):
    assert _pins(body) == [[]] or _pins(body) == []
