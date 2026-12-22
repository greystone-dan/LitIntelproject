from backend.ingest_v2.citations import read_citations
from backend.ingest_v2.title_check import compare_name


def test_compare_name_match_shorter_cut_and_differs():
    assert compare_name("Canada (Citizenship and Immigration) v. Vavilov", "Canada (Minister of Citizenship and Immigration) v. Vavilov") == "match"
    assert compare_name("Flores v. Canada", "Zepeda Flores v. Canada", "as held in ") == "shorter"
    assert compare_name("Liberty v. National Energy Board", "Committee for Justice and Liberty et al. v. National Energy Board", "see Committee for Justice and ") == "cut"
    assert compare_name("Nixon v. Canada (National Revenue)", "Price v. Canada (National Revenue)", "see ") == "differs"


def test_instrument_words_naming_regulations_or_two_instruments_are_held():
    t = "[1] Under section 232 of the IRPA Regulations, a person may apply. The Competition Act and Trademarks Act apply.\n"
    rows = [r for r in read_citations(t, "FC", own_citation="2020 FC 1", decision_year=2020).rows if r.kind == "statute"]
    regs = [r for r in rows if "IRPA Regulations" in r.text]
    assert regs and all(r.status == "flagged" for r in regs), [(r.text, r.flags) for r in rows]
    # 0.9: a phrase naming two Acts without a section is one row per Act (each with its own id), not one held row
    pair = [r for r in rows if r.text in ("Competition Act", "Trademarks Act")]
    assert len(pair) == 2 and all("split_from_two_instruments" in r.flags and r.law_id for r in pair), [(r.text, r.flags) for r in rows]
