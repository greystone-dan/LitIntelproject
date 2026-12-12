"""Tests for backend/ingest_v2/research/link_gap_worker_a.py (link-gap worker A, offline). Synthetic decisions only."""
import pytest

from backend.ingest_v2.research import link_gap_worker_a as W

TITLES = {"acts/C-29": ("Citizenship Act", "Loi sur la citoyenneté"), "acts/I-2.5": ("Immigration and Refugee Protection Act", None)}
FIT = {"acts/C-29": {"5", "5(1)", "5(1)(e)", "14"}, "acts/I-2.5": {"72", "72(1)", "96"}}


@pytest.fixture(autouse=True)
def tables():
    W.set_tables(FIT, TITLES, habit={})
    yield


def _row(text, needle, **kw):
    s = text.index(needle)
    r = {"start": s, "end": s + len(needle), "text": needle, "result": "unresolved", "rule": "R2_no_single_law", "law_id": None,
         "instrument_key": None, "normalized": None, "provision": None, "flags": [], "paragraph": 1, "group_index": None,
         "law_note": None}
    r.update(kw)
    return r


def _decide_all(text, rows):
    d = W.build_decision(rows, text, "FC", 1, reasons={(r["start"], r["end"], r.get("provision") or None): ("no_law" if r["result"] == "unresolved" else None) for r in rows})
    W.prep(d)
    out = []
    for i, r in enumerate(d["rows"]):
        if W.is_target(r):
            out.append((r["text"], W.decide(d, r, False, i)))
    return out


def test_short_form_defined_in_the_decision_names_the_law():
    text = "The Citizenship Act, R.S.C. 1985, c. C-29 (the CA) applies. The officer erred under section 5 of the CA here."
    named = _row(text, "Citizenship Act, R.S.C. 1985, c. C-29", result="named", law_id="acts/C-29", rule="R1_justice_title")
    bare = _row(text, "section 5 of the CA", provision="5")
    got = dict(_decide_all(text, [named, bare]))
    assert got["section 5 of the CA"][:2] == ("S1a_acronym_defined", "acts/C-29")


def test_unknown_acronym_is_never_inferred():
    text = "The Citizenship Act, R.S.C. 1985, c. C-29 (the CA) applies. The officer erred under section 5 of the XYZ here."
    named = _row(text, "Citizenship Act, R.S.C. 1985, c. C-29", result="named", law_id="acts/C-29", rule="R1_justice_title")
    bare = _row(text, "section 5 of the XYZ", provision="5")
    assert dict(_decide_all(text, [named, bare]))["section 5 of the XYZ"] is None


def test_of_that_act_takes_the_act_named_just_before():
    text = "Under the Citizenship Act, R.S.C. 1985, c. C-29, the court decides. See section 14 of that Act for the rule."
    named = _row(text, "Citizenship Act, R.S.C. 1985, c. C-29", result="named", law_id="acts/C-29", rule="R1_justice_title")
    bare = _row(text, "section 14 of that Act", provision="14")
    got = dict(_decide_all(text, [named, bare]))["section 14 of that Act"]
    assert got is not None and got[:2] == ("A1_of_that_Act_last_named", "acts/C-29")


def test_that_act_with_a_label_the_law_does_not_hold_is_not_linked():
    text = "Under the Citizenship Act, R.S.C. 1985, c. C-29, the court decides. See section 99 of that Act for the rule."
    named = _row(text, "Citizenship Act, R.S.C. 1985, c. C-29", result="named", law_id="acts/C-29", rule="R1_justice_title")
    bare = _row(text, "section 99 of that Act", provision="99")
    assert dict(_decide_all(text, [named, bare]))["section 99 of that Act"] is None


def test_fit_kind_and_generic_helpers():
    assert W.fit("acts/C-29", "5(1)") == "exact"
    assert W.fit("acts/C-29", "5(2)") == "absent" or W.fit("acts/C-29", "5(2)") == "parent"
    assert W.fit("acts/ZZ", "5") == "unstored"
    assert W.kind_of("acts/C-29") == "act" and W.kind_of("regulations/SOR-98-106") == "reg"
    assert W.generic({"text": "section 5", "a": " of the Act, he said"}) == "act"
    assert W.generic({"text": "section 5", "a": " of the Regulations"}) == "reg"
    assert W.generic({"text": "section 5", "a": " of the CA"}) is None


def test_defmap_fills_dpos_for_the_generic_rules():
    """decide() calls defmap(d) only for its side effect: it must set d['dpos'] (read right after). Do not 'clean up' that call."""
    from backend.ingest_v2.research import link_gap_worker_a as A

    d = {"E": [{"start": 0, "end": 10, "key": "acts/I-2.5"}], "defs": [(12, "the Act", " (the Act)")]}
    A.defmap(d)
    assert "dm" in d and "dpos" in d
    assert d["dpos"]["the Act"] == [(12, "acts/I-2.5")]
