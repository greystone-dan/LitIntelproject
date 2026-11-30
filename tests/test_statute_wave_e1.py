"""Statute wave E1: section numbers and Act names are read as printed. Every sentence is taken from a real decision
in the open development set (shortened); none comes from a sealed test block."""

from backend.ingest_v2.citations import read_citations
from backend.ingest_v2.law_extract import _clean_provision


def _read(text, year=2015):
    return read_citations(text, "FC", own_citation="2020 FC 1", decision_year=year)


def _laws(text, year=2015):
    return [r for r in _read(text, year).rows if r.kind == "statute"]


def test_space_before_bracket_keeps_the_whole_section_number():
    rows = _laws("[6] The Immigration and Refugee Protection Act, S.C. 2001, c. 27 (IRPA) is clear. Subsection 99 (3.1) makes it clear that the claimant has to give notice.\n")
    row = [r for r in rows if r.provision and r.provision.startswith("99")][0]
    assert row.provision == "99(3.1)" and row.text.endswith("(3.1)")


def test_longer_span_for_same_act_replaces_the_shorter_row():
    rows = _laws("[3] Paragraph 101(1)(c.1) of the IRPA and the principles of fundamental justice apply.\n[4] See the IRPA.\n")
    row = [r for r in rows if r.provision][0]
    assert row.provision == "101(1)(c.1)" and row.text.endswith("of the IRPA")


def test_bracketed_short_name_is_not_part_of_the_section():
    rows = _laws("[8] See the Public Service Employment Act, S.C. 2003, c.22 ss. 12, 13 (PSEA) by knowingly giving false information.\n")
    assert [r.provision for r in rows if r.provision] == ["12", "13"]
    assert all("psea" not in (r.provision or "").lower() for r in rows)
    assert all(not r.text.endswith("(PSEA)") for r in rows)
    rows = _laws("[5] As to the Crown Liability and Proceedings Act, RSC 1985, c C-50, section 3 (CLPA). A fault is needed.\n")
    assert [r.provision for r in rows if r.provision] == ["3"]


def test_real_paragraph_labels_are_kept():
    assert _clean_provision("19(1)(f)(iii)(b)") == "19(1)(f)(iii)(b)"
    assert _clean_provision("1(bbb)") == "1(bbb)"
    assert _clean_provision("13(psea)") == "13"
    assert _clean_provision("12.3(above)") == "12.3"


def test_range_is_one_row_with_both_ends():
    rows = _laws("[8] Using the informal procedure of subsections 18(1) to (28) of the Tax Court of Canada Act, R.S.C. 1985, c. T-2, the respondent appealed.\n")
    ranged = [r for r in rows if r.provision]
    assert len(ranged) == 1
    assert (ranged[0].provision, ranged[0].provision_to) == ("18(1)", "18(28)") and "range" in ranged[0].flags


def test_list_without_range_is_unchanged():
    rows = _laws("[8] Sections 96 and 97 of the Immigration and Refugee Protection Act, S.C. 2001, c. 27 apply.\n")
    assert [r.provision for r in rows if r.provision] == ["96", "97"]
    assert all(r.provision_to is None for r in rows)


def test_amendment_note_is_not_a_reference_and_is_listed_as_dropped():
    text = "[1] Criminal Code, R.S.C., 1985, c. C-46, ss. 344 [repl. 1995, c. 39, s. 149], 719(1) [en. 1995, c. 22, s. 6].\n"
    res = _read(text)
    provisions = [r.provision for r in res.rows if r.kind == "statute" and r.provision]
    assert "149" not in provisions and "6" not in provisions and "344" in provisions
    assert {w for _s, _e, w, why in res.not_laws if why == "amendment_note"} == {"s. 149", "s. 6"}


def test_end_of_r_s_year_and_chapter_number_are_not_sections():
    res = _read("[1] See the Indian Act, R.S. 1985, c. I-5 and the Sale of Goods Act, R.S.O. 1990, c. S.1, ss. 1(1) for the rule.\n")
    laws = [r for r in res.rows if r.kind == "statute"]
    assert not any(r.text.startswith(("S.", "S ")) for r in laws)
    assert {why for _s, _e, _w, why in res.not_laws} == {"series_or_revision_year", "chapter_number"}
    assert any(r.provision == "1(1)" for r in laws)


def test_constitution_act_keeps_its_year():
    rows = _laws("[9] The Constitution Act, 1867 gives the power. Rights under s. 35(1) of the Constitution Act (1982) are not in issue.\n")
    assert any(r.text.strip().endswith("Constitution Act, 1867") for r in rows)
    assert any(r.text.endswith("Constitution Act (1982)") for r in rows)


def test_civil_code_keeps_of_quebec():
    rows = _laws("[10] The action is barred by article 2925 of the Civil Code of Quebec (Code). For these reasons it fails.\n")
    assert any(r.text.endswith("Civil Code of Quebec") for r in rows)


def test_name_joined_across_a_cut_start():
    rows = _laws("[2] The reasons rely on the Access to Information Act, R.S.C. 1985, c. A-1 to refuse access.\n")
    assert any(r.text.startswith("Access to Information Act") for r in rows)


def test_french_title_is_kept_whole_and_not_given_a_guessed_act():
    rows = _laws("[46] Section 10 of the Canada Transportation Act, S.C. 1996, c. 10 (CTA) applies. The clause is set out in the schedule to the Newfoundland Act and in l'article 272 de la Loi sur les chemins de fer.\n")
    row = [r for r in rows if r.provision == "272"][0]
    assert row.text.endswith("Loi sur les chemins de fer") and row.instrument_key is None


def test_wave_does_not_change_plain_rows():
    rows = _laws("[1] Section 96 of the Immigration and Refugee Protection Act, S.C. 2001, c. 27 applies; see also ss. 2(b) and 15(1) of the Charter.\n")
    assert [r.provision for r in rows if r.provision] == ["96", "2(b)", "15(1)"]
