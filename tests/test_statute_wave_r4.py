"""Statute wave R4: a bare number inside quoted law text takes the law being quoted (context:quote)."""
from backend.ingest_v2.citations import read_citations


def _rows(text: str, year: int = 2016):
    res = read_citations(text, "FCA", "en", own_citation=None, decision_year=year)
    return {r.text: r for r in res.rows if r.kind == "statute"}


def _get(rows, start: str):
    return next(r for t, r in rows.items() if t.startswith(start))


def test_quote_takes_the_law_named_just_before_it():
    t = (
        "[12] The Minister acted under paragraph 172(3)(a.1) of the Income Tax Act. Section 7 of the Charter was raised. "
        "The provision reads as follows:\n172. (3) Where the Minister\n(a.1) confirms a proposal under subsection 168(1), or does not confirm it\n[13] Next."
    )
    r = _get(_rows(t), "subsection 168(1)")
    assert (r.result, r.result_rule, r.law_id) == ("context", "context:quote", "acts/I-3.3")


def test_quote_under_a_law_heading():
    t = (
        "[30] I would dismiss the appeal.\nAPPENDIX\nRELEVANT LEGISLATIVE PROVISIONS:\n- Patent Act\nMaintenance fees\n"
        "27.1 (1) An applicant shall pay fees.\n73. (1) An application shall be deemed abandoned unless section 27.1 is met.\n"
    )
    r = _get(_rows(t, 2011), "section 27.1")
    assert (r.result_rule, r.law_id) == ("context:quote", "acts/P-4")


def test_heading_with_no_checkable_law_stays_unresolved():
    t = (
        "[30] I would dismiss the appeal.\nAPPENDIX\n- Patent Act\n73. (1) An application is abandoned.\nPatent Rules\n"
        "98. (1) For an application deemed to be abandoned\n(a) under section 97, the applicant shall act.\n"
    )
    assert _get(_rows(t, 2011), "section 97").law_id is None


def test_quote_section_not_matching_the_reference_before_is_unresolved():
    t = (
        "[12] The Minister acted under section 5 of the Income Tax Act. The provision reads as follows:\n"
        "172. (3) Where the Minister\n(a.1) confirms a proposal under subsection 168(1), the person may appeal.\n[13] Next."
    )
    assert _get(_rows(t), "subsection 168(1)").law_id is None


def test_a_context_resolved_number_is_not_an_anchor():
    # dev 39835: "Subsection 64(a)" resolved by context before the quote is not proof of the quoted law
    t = (
        "[14] Section 131 of the Criminal Code was cited. Subsection 64(a) is one such provision. It provides:\n"
        "64. In any investigation\n(a) in any report made to Parliament under section 38 or 39, the Commissioner shall take every precaution.\n[15] Next."
    )
    assert _get(_rows(t, 2001), "section 38").law_id != "acts/C-46"


def test_of_the_act_after_the_number_beats_a_quoted_regulation():
    # R4 round 1, dev n=26: "section 19 or subsection 21(3) or 22(5) of the Act" quoted from the EI Regulations
    t = (
        "[30] I would dismiss the appeal.\nAPPENDIX\n- Employment Insurance Regulations\n"
        "40. (1) The rate\n(a) of benefits payable under section 19 or subsection 21(3) or 22(5) of the Act is set.\n"
    )
    assert _get(_rows(t, 2009), "section 19").law_id != "regulations/SOR-96-332"
