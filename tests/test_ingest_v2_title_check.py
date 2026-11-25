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
    regs = [r for r in rows if "IRPA Regulations" in r.text]
    assert regs and all(r.status == "flagged" for r in regs), [(r.text, r.flags) for r in rows]
    # 0.9: a phrase naming two Acts without a section is one row per Act (each with its own id), not one held row
    pair = [r for r in rows if r.text in ("Competition Act", "Trademarks Act")]
    assert len(pair) == 2 and all("split_from_two_instruments" in r.flags and r.law_id for r in pair), [(r.text, r.flags) for r in rows]
