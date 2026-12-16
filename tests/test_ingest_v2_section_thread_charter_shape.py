"""Case 75780 (a bare "ss 24(1) analysis" left unlinked though the decision tied s. 24 to the IRPA) and case 75775
(the enacting section of a 2020 statute split off the section row). Offline: the reader on short text, no database."""

from backend.ingest_v2.citations import read_citations


def _statute_rows(text, court="FC"):
    return [r for r in read_citations(text, court, "en", "2026 FC 1", 2026).rows if r.kind == "statute"]


IRPA = "Under s. 24 of the Immigration and Refugee Protection Act, SC 2001, c 27 [Act], an officer may issue a permit."


def test_charter_shaped_number_takes_the_decisions_own_tie_when_the_charter_is_never_named():
    text = f"[8] {IRPA}\n[13] This is what the Officer needed in their ss 24(1) analysis.\n[15] The weighing exercise required under ss 24(1) is missing.\n"
    rows = {r.start: r for r in _statute_rows(text)}
    analysis = next(r for r in rows.values() if "analysis" in text[r.end : r.end + 12])
    assert (analysis.result, analysis.law_id) == ("context", "acts/I-2.5")
    assert all(r.law_id == "acts/I-2.5" for r in rows.values() if r.provision.startswith("24"))


def test_charter_shaped_number_stays_unresolved_when_the_decision_names_the_charter():
    text = f"[8] {IRPA}\n[9] The Charter is not raised.\n[13] This is what the Officer needed in their ss 24(1) analysis.\n"
    row = next(r for r in _statute_rows(text) if "analysis" in text[r.end : r.end + 12])
    assert row.law_id != "acts/I-2.5"


def test_enacting_section_is_one_span_with_the_section_row_and_not_in_the_citation_text():
    text = "[47] Under section 6 of the Canada Recovery Benefits Act, SC 2020 c 12, s 2, the Applicant must provide information.\n"
    rows = _statute_rows(text)
    assert len(rows) == 1
    r = rows[0]
    assert r.text == "section 6 of the Canada Recovery Benefits Act, SC 2020 c 12, s 2"
    assert (r.law_id, r.provision) == ("acts/C-10.10", "6")
    assert "s. 2" not in r.normalized and r.normalized.endswith("s. 6")
