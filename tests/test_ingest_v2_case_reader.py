"""The case reader (backend/ingest_v2/case_reader): which words are citations to a case, which case they mean, and the link or the reason."""

import pytest

from backend.ingest_v2.case_reader import read_cases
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
