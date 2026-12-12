"""Tests for backend/ingest_v2/research/link_gap_worker_c.py (link-gap worker C, offline). Small synthetic tables only."""
import pytest

from backend.ingest_v2.research import link_gap_worker_c as W

LAWIDX = {
    "acts/H-6": {"title": "Canadian Human Rights Act", "short": None, "kind": "act", "number": "H-6", "labels": ["13", "14", "15"], "repealed": [], "stub": False, "nsec": 3},
    "acts/I-2.5": {"title": "Immigration and Refugee Protection Act", "short": None, "kind": "act", "number": "I-2.5", "labels": ["2", "72", "96"], "repealed": [], "stub": False, "nsec": 3},
    "acts/P-4": {"title": "Patent Act", "short": None, "kind": "act", "number": "P-4", "labels": ["27", "27(1)"], "repealed": [], "stub": False, "nsec": 2},
    "acts/L-2": {"title": "Canada Labour Code", "short": None, "kind": "act", "number": "L-2", "labels": ["1", "2"], "repealed": [], "stub": False, "nsec": 2},
}
TITLES = {"canadian human rights act": "acts/H-6", "immigration and refugee protection act": "acts/I-2.5",
          "patent act": "acts/P-4", "canada labour code": "acts/L-2"}


@pytest.fixture(autouse=True)
def tables():
    W.set_tables(LAWIDX, TITLES, {("2001", "27"): "acts/I-2.5"}, ({}, set()))
    yield
    W.set_tables({}, {})


def test_name_part_and_tail_name():
    assert W.name_part("s. 5 of the Act") == "act"
    assert W.name_part("section 5 of the Immigration and Refugee Protection Act, S.C. 2001, c. 27") == "immigration and refugee protection act"
    assert W.name_part("section 5") is None
    assert W.tail_name("section 5 of the CHRA, which", 9) == "chra"


def test_find_defs_reads_the_definition_after_a_title():
    s = "to the Immigration and Refugee Protection Act, S.C. 2001, c. 27, section 2 (the \"Act\" or \"IRPA\"). The"
    assert [(t, k) for _, t, k in W.find_defs(s, TITLES)] == [("act", "acts/I-2.5"), ("irpa", "acts/I-2.5")]
    s2 = "contravened s.13 of the Canadian Human Rights Act, RSC, 1985, c H-6 (hereafter \"the CHRA\" or \"the Act\" by posting"
    assert {k for _, _, k in W.find_defs(s2, TITLES)} == {"acts/H-6"}


def test_cite_key_names_the_law_or_marks_an_older_revision():
    assert W.cite_key("R.S.C. 1985, c. P-4") == ("acts/P-4", None)
    assert W.cite_key("R.S.C. 1970, c. P-4") == (W.UNKNOWN, None)       # an older revision never links
    assert W.cite_key("S.C. 2001, c. 27") == ("acts/I-2.5", ("2001", "27"))
    assert W.cite_key("a plain sentence") == (None, None)


def test_fit_exact_parent_absent_nolaw():
    F = W.Fit(LAWIDX)
    assert F.fit("acts/P-4", "27") == "exact"
    assert F.fit("acts/P-4", "27(1)(a)") == "parent"
    assert F.fit("acts/P-4", "9999") == "absent"
    assert F.fit("acts/ZZZ", "1") == "nolaw"


def test_short_form_defined_in_the_decision_gives_d1():
    text = "The Canadian Human Rights Act, R.S.C. 1985, c. H-6 (the CHRA) applies. He relied on section 14 of the CHRA here."
    rows = [{"decision_id": 1, "date": "2015-01-01", "start": text.index("Canadian"), "end": text.index("Canadian") + 41, "text": "Canadian Human Rights Act, R.S.C. 1985, c. H-6",
             "result": "named", "rule": "R1_justice_title", "law_id": "acts/H-6", "instrument_key": None, "normalized": None, "provision": None, "flags": [], "group_index": None},
            {"decision_id": 1, "date": "2015-01-01", "start": text.index("section 14"), "end": text.index("section 14") + len("section 14 of the CHRA"), "text": "section 14 of the CHRA",
             "result": "unresolved", "rule": "R2_no_single_law", "law_id": None, "instrument_key": None, "normalized": None, "provision": "14", "flags": [], "group_index": None}]
    defs = {1: W.find_defs(text, TITLES)}
    mentions = {1: []}
    ctx = W.make_ctx({1: rows}, {1: ("FC", "2015 FC 1", "2015-01-01", "en", text)}, LAWIDX, defs, mentions, TITLES)
    assign = W.run_short_forms(ctx)
    assert assign[(1, 1)] == ("D1_defined", "acts/H-6")


def test_merge_order_short_forms_win_over_bare_numbers():
    ctx = W.make_ctx({}, {}, LAWIDX, {}, {}, TITLES)
    merged, parts = W.run_all(ctx)
    assert merged == {} and set(parts) == {"assign", "assign2b", "assign3", "assign4", "assign5"}
    assert W._rn("B1_only_fit_near2_clean_deep_1law") == "B1_only_fit_clean_deep_1law"
    assert W._rn("B1_only_fit_near2_unk_top_nlaws") == "B2t_named_twice_just_before_top_several_stored_laws"
