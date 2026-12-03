"""Source-gap state (offline): identified laws whose text iLit does not have are counted apart from linking failures."""

from backend.ingest_v2 import law_gap


def row(**kw):
    base = {"law_id": None, "instrument_key": None, "law_note": None, "result": "unresolved", "normalized": "", "text": "", "flags": []}
    base.update(kw)
    return base


def test_former_immigration_act_by_key_and_by_name(monkeypatch):
    g = law_gap.classify(row(instrument_key="canada.immigration_act", result="named", normalized="Immigration Act, R.S.C. 1985, c. I-2 s. 19(1)(a)"))
    assert g.group == law_gap.FORMER_ACT and g.certain and "repealed in 2002" in g.notice and "permissions issues" in g.notice
    monkeypatch.setattr(law_gap, "INCLUDE_INFERRED_OLD_ACT", True)
    g = law_gap.classify(row(law_note="federal_not_in_current_list", normalized="Immigration Act s. 3(2)", flags=["instrument_not_named"]))
    assert g.group == law_gap.FORMER_ACT and not g.certain


def test_inferred_old_act_rows_are_held_out_by_default_and_one_switch(monkeypatch):
    r = row(instrument_key="canada.immigration_act", flags=["instrument_not_named"])
    assert law_gap.INCLUDE_INFERRED_OLD_ACT is False
    assert law_gap.classify(r) is None  # held out: falls to "outside Justice", not "source not available"
    monkeypatch.setattr(law_gap, "INCLUDE_INFERRED_OLD_ACT", True)
    assert law_gap.classify(r) is not None
    # a row whose own words name the Act stays in either way
    monkeypatch.setattr(law_gap, "INCLUDE_INFERRED_OLD_ACT", False)
    assert law_gap.classify(row(instrument_key="canada.immigration_act", normalized="Immigration Act s. 3")).certain


def test_regulations_1978_quebec_provincial_and_securities():
    assert law_gap.classify(row(normalized="Immigration Regulations, 1978 s. 6")).group == law_gap.FORMER_REGS
    assert law_gap.classify(row(result="not_federal", normalized="C.C.Q. art. 1457")).group == law_gap.QUEBEC
    assert law_gap.classify(row(result="not_federal", normalized="Civil Code s. 5")).group == law_gap.QUEBEC
    assert law_gap.classify(row(result="not_federal", normalized="Ontario Human Rights Code s. 5")).group == law_gap.PROVINCIAL
    g = law_gap.classify(row(result="not_federal", normalized="Securities Act s. 138.8(1)"))
    assert g.group == law_gap.SECURITIES and "province is not identified" in g.notice


def test_not_in_the_state():
    assert law_gap.classify(row(law_id="acts/I-2.5", normalized="Immigration and Refugee Protection Act")) is None
    assert law_gap.classify(row(instrument_key="canada.charter", result="not_federal", normalized="Charter s. 7 Quebec")) is None
    assert law_gap.classify(row(result="not_federal", normalized="Labour Code s. 5")) is None  # bare title, province unknown: stays "no law"
    assert law_gap.classify(row(normalized="Securities Act s. 5")) is None  # not flagged as not federal


def test_refugee_convention_and_protocol_are_a_permission_gap():
    for key in ("international.refugee_convention", "international.refugee_protocol"):
        g = law_gap.classify(row(instrument_key=key, normalized="Refugee Convention art. 1F(b)"))
        assert g.group == law_gap.REFUGEE_TREATY and g.certain and "permissions issues" in g.notice
