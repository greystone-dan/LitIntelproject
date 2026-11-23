from backend.ingest_v2.citations import read_citations
from backend.ingest_v2.title_check import check_row, citation_keys, compare_name

TITLES = {
    "[1978] 1 SCR 369": ["Committee for Justice and Liberty et al. v. National Energy Board"],
    "2019 FC 1": ["Zepeda Flores v. Canada (Citizenship and Immigration)"],
    "2016 FC 906": ["Price v. Canada (National Revenue)"],
    "2019 SCC 65": ["Canada (Minister of Citizenship and Immigration) v. Vavilov"],
}


def test_citation_keys_cover_neutral_french_and_report_forms():
    assert citation_keys("2019 CSC 65 au para 17") == ["2019 SCC 65"]
    assert citation_keys("2003 FCT 429, at para. 20") == ["2003 FC 429"]
    assert citation_keys("[1978] 1 S.C.R. 369 at 394") == ["[1978] 1 SCR 369"]


def test_compare_name_match_shorter_cut_and_differs():
    assert compare_name("Canada (Citizenship and Immigration) v. Vavilov", "Canada (Minister of Citizenship and Immigration) v. Vavilov") == "match"
    assert compare_name("Flores v. Canada", "Zepeda Flores v. Canada", "as held in ") == "shorter"
    assert compare_name("Liberty v. National Energy Board", "Committee for Justice and Liberty et al. v. National Energy Board", "see Committee for Justice and ") == "cut"
    assert compare_name("Nixon v. Canada (National Revenue)", "Price v. Canada (National Revenue)", "see ") == "differs"


def test_reader_holds_a_name_that_disagrees_with_the_library_title_and_never_uses_it_to_upgrade():
    text = (
        "[1] The test was set out in Committee for Justice and Liberty v Canada (National Energy Board), [1978] 1 SCR 369 at para 40.\n\n"
        "[2] See also Canada (Minister of Citizenship and Immigration) v Vavilov, 2019 SCC 65 at para 85.\n"
    )
    res = read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020, titles=TITLES)
    by = {r.identifiers[0] if r.identifiers else r.text: r for r in res.rows if r.kind == "case"}
    assert any("name_differs_from_library_title" in r.flags and r.status == "flagged" for r in res.rows if "Liberty" in r.text)
    assert any(r.status == "sure" and "Vavilov" in r.text for r in res.rows)
    # without a lookup the rows are read by the other rules only
    res0 = read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020)
    assert not any("name_differs_from_library_title" in r.flags for r in res0.rows)


def test_instrument_words_naming_regulations_or_two_instruments_are_held():
    t = "[1] Under section 232 of the IRPA Regulations, a person may apply. The Competition Act and Trademarks Act apply.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    assert rows and all(r.status == "flagged" for r in rows), [(r.text, r.flags) for r in rows]


LINKS = {"[1978] 1 SCR 369": ["11"], "2019 SCC 65": ["22"], "2019 FC 1": ["33", "34"]}


def _rows(text, **kw):
    return read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020, titles=TITLES, links=LINKS, **kw).rows


def test_link_is_set_only_when_the_written_name_agrees_with_the_library_title():
    ok = _rows("[1] See Canada (Minister of Citizenship and Immigration) v Vavilov, 2019 SCC 65 at para 85.\n")
    r = next(x for x in ok if x.kind == "case")
    assert (r.link_id, r.link_status) == ("22", "linked")
    assert r.name_as_written and "name_as_written" in r.flags
    bad = _rows("[1] See Nixon v Canada (National Revenue), 2019 SCC 65 at para 85.\n")
    r = next(x for x in bad if x.kind == "case")
    assert (r.link_id, r.link_status, r.citation_status) == ("22", "held", "flagged")


def test_no_link_when_the_key_matches_two_decisions_or_the_library_has_no_title():
    r = next(x for x in _rows("[1] See Zepeda Flores v Canada, 2019 FC 1 at para 3.\n") if x.kind == "case")
    assert r.link_status == "none" and r.link_id is None
    r = next(x for x in _rows("[1] See Smith v Jones, 2015 FC 999 at para 3.\n") if x.kind == "case")
    assert r.link_status == "none"


def test_name_only_flags_do_not_change_citation_status_but_old_status_is_unchanged():
    text = "[1] Pursuant to Sketchley v Canada (Attorney General), 2005 FCA 404 at para 12.\n"
    r = next(x for x in _rows(text) if x.kind == "case")
    assert r.status == "flagged" and r.citation_status == "sure"


def test_short_form_of_a_held_full_row_is_held_and_not_a_sure_citation():
    text = (
        "[1] See Nixon v Canada (National Revenue), 2019 SCC 65 at para 85.\n\n"
        "[2] In Nixon at para 90, the Court said more.\n"
    )
    rows = _rows(text)
    full = next(x for x in rows if x.kind == "case")
    assert full.link_status == "held" and full.citation_status == "flagged"
    for x in rows:
        if x.kind == "case_short" and x.link_status != "none":
            assert x.link_status == "held" and x.citation_status == "flagged"


def test_link_needs_a_distinctive_word_in_common_with_the_library_title():
    titles = dict(TITLES, **{"2005 FC 1475": ["Djosta v. Canada (Citizenship and Immigration)"]})
    links = dict(LINKS, **{"2005 FC 1475": ["30913"]})
    text = "[1] See E.L.D. v. Canada (Minister of Citizenship and Immigration), 2005 FC 1475 at para 50.\n"
    r = next(x for x in read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020, titles=titles, links=links).rows if x.kind == "case")
    assert (r.link_id, r.link_status) == (None, "none")
    text2 = "[1] See Djosta v. Canada (Citizenship and Immigration), 2005 FC 1475 at para 50.\n"
    r2 = next(x for x in read_citations(text2, "FC", own_citation="2020 FC 1", decision_year=2020, titles=titles, links=links).rows if x.kind == "case")
    assert (r2.link_id, r2.link_status) == ("30913", "linked")


def test_a_bare_citation_has_no_name_as_written_and_no_link():
    text = "[1] See 2019 SCC 65 at para 85.\n"
    for x in _rows(text):
        if x.kind in ("case", "neutral"):
            assert x.name_as_written is None and "name_as_written" not in x.flags and x.link_status == "none"


def test_spelling_slips_link_only_when_no_neighbouring_number_would_pass():
    from backend.ingest_v2.title_check import near_name, neighbour_would_pass

    assert near_name("Adbelrazik v. Canada", "Abdelrazik v. Canada")
    assert near_name("Consentino v. Canada (Attorney General)", "Cosentino v. Canada (Attorney General)")
    assert not near_name("Zang v. Canada", "Hassan v. Canada")
    assert not near_name("Nixon v. Canada (National Revenue)", "Price v. Canada (National Revenue)")
    titles = {"2019 FC 100": ["Abdelrazik v. Canada"], "2019 FC 101": ["Abdelrazik v. Canada"]}
    assert neighbour_would_pass("Adbelrazik v. Canada", "2019 FC 100", titles)
    assert not neighbour_would_pass("Adbelrazik v. Canada", "2019 FC 100", {"2019 FC 100": ["Abdelrazik v. Canada"], "2019 FC 101": ["Smith v. Canada"]})
    text = "[1] See Adbelrazik v Canada, 2019 FC 100 at para 5.\n"
    links = {"2019 FC 100": ["7"]}
    row = [r for r in read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020, titles={"2019 FC 100": ["Abdelrazik v. Canada"]}, links=links).rows if r.kind == "case"][0]
    assert row.link_status == "linked" and row.link_id == "7" and "name_near_title" in row.flags and row.citation_status == "sure"
    t2 = {"2019 FC 100": ["Abdelrazik v. Canada"], "2019 FC 101": ["Abdelrazik v. Canada"]}
    row = [r for r in read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020, titles=t2, links={"2019 FC 100": ["7"], "2019 FC 101": ["8"]}).rows if r.kind == "case"][0]
    assert row.link_status == "held" and row.citation_status == "flagged"


def test_a_parallel_citation_that_names_another_decision_gives_no_link():
    text = "[1] See Smith v Canada, 2019 FC 100, [1978] 1 SCR 369 at para 5.\n"
    titles = {"2019 FC 100": ["Smith v. Canada"], "[1978] 1 SCR 369": ["Smith v. Canada"]}
    links = {"2019 FC 100": ["7"], "[1978] 1 SCR 369": ["9"]}
    row = [r for r in read_citations(text, "FC", own_citation="2020 FC 1", decision_year=2020, titles=titles, links=links).rows if r.kind == "case"][0]
    assert row.link_status == "none" and "citation_keys_disagree" in row.flags and row.citation_status == "flagged"


def test_short_words_must_match_exactly_and_crown_side_words_do_not_excuse_a_slip():
    from backend.ingest_v2.title_check import near_name

    for a, b in (("Li v. Canada", "Lu v. Canada"), ("Wang v. Canada", "Yang v. Canada"), ("Kaur v. Canada", "Kaul v. Canada"), ("Singh v. Canada", "Sing v. Canada")):
        assert not near_name(a, b), (a, b)
    assert not near_name("Ruman v. Canada", "Smith v. Canada (Minister of Human Resources Development)")
    assert near_name("Adbelrazik v. Canada", "Abdelrazik v. Canada")
