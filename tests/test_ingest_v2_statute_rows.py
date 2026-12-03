"""Statute-reference rows (offline): every export row becomes one row with a status and a reason; held-out flags."""

import shutil
from pathlib import Path

import pytest

from backend.ingest_v2 import law_gap, law_link, statute_rows

IRPA = Path(__file__).resolve().parents[1] / "data" / "reference_library" / "IRPA DATA" / "IRPA.xml"


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = tmp_path_factory.mktemp("xml")
    (root / "eng" / "acts").mkdir(parents=True)
    shutil.copy(IRPA, root / "eng" / "acts" / "I-2.5.xml")
    return law_link.LawStore(root)


def row(**kw):
    base = dict(decision_id=1, court="FC", start=10, end=30, text="s. 34(1)(b.1) of the Act", result="named", rule="R1_justice_title",
                law_id="acts/I-2.5", instrument_key=None, normalized=None, provision="34(1)(b.1)", provision_to=None, status="sure",
                flags=[], law_note=None, group_index=None, group_size=None)
    base.update(kw)
    return base


def build(store, r, named=None):
    return statute_rows.build_row(r, store, named or {})


def test_split_pinpoint():
    assert statute_rows.split_pinpoint("34(1)(b.1)") == ("34", "(1)", "(b.1)")
    assert statute_rows.split_pinpoint("34") == ("34", None, None)
    assert statute_rows.split_pinpoint("34(1)") == ("34", "(1)", None)
    assert statute_rows.split_pinpoint("2(1)\"Board\"") == ("2", None, None)
    assert statute_rows.split_pinpoint(None) == (None, None, None)


def test_linked_provision_row_carries_address_and_index(store):
    b = build(store, row())
    assert (b["link_status"], b["link_level"], b["law_id"], b["address"]) == ("linked", "provision", "acts/I-2.5", "34(1)(b.1)")
    assert b["provision_index"] is not None and not b["held_out"]
    assert (b["provision_section"], b["provision_subsection"], b["provision_paragraph"]) == ("34", "(1)", "(b.1)")
    assert b["pinpoint"] == "34(1)(b.1)" and b["reference_text"] == "s. 34(1)(b.1) of the Act"


def test_parent_level_and_whole_law_and_cause(store):
    assert build(store, row(provision="34(1)(z)"))["link_level"] == "parent"
    whole = build(store, row(provision=None))
    assert (whole["link_status"], whole["link_level"], whole["law_id"], whole["reason_code"]) == ("linked", "law", "acts/I-2.5", "whole_law_reference")
    gone = build(store, row(provision="99999"))
    assert (gone["link_status"], gone["link_level"], gone["reason_code"], gone["law_id"]) == ("could_not_determine", None, "beyond_last_section", "acts/I-2.5")
    assert build(store, row(law_id="acts/Z-999"))["reason_code"] == "law_not_stored"


def test_no_law_rows_are_still_written_with_a_reason(store):
    assert build(store, row(law_id=None))["reason_code"] == "no_law"
    assert build(store, row(law_id=None, instrument_key="canada.irpa"))["reason_code"] == "law_id_missing"
    outside = build(store, row(law_id=None, instrument_key="canada.charter", provision="not a number"))
    assert (outside["link_status"], outside["reason_code"]) == ("could_not_determine", "outside_justice")


def test_source_not_available_groups(store):
    r = row(law_id=None, instrument_key="international.refugee_convention", provision="1F")
    b = build(store, r)
    assert (b["link_status"], b["reason_code"], b["notice_key"]) == ("source_not_available", law_gap.REFUGEE_TREATY, law_gap.REFUGEE_TREATY)
    quebec = build(store, row(law_id=None, result="not_federal", normalized="Civil Code of Québec art. 1457", text="art. 1457 C.c.Q.", provision="1457"))
    assert quebec["reason_code"] == law_gap.QUEBEC and quebec["link_status"] == "source_not_available"


def test_inferred_old_act_is_written_but_held_out(store):
    r = row(law_id=None, result="named", law_note="federal_not_in_current_list", normalized="Immigration Act s. 19", flags=["instrument_inferred"], provision="19")
    assert law_gap.INCLUDE_INFERRED_OLD_ACT is False
    b = build(store, r)
    assert (b["link_status"], b["held_out"], b["hold_out_reason"], b["reason_code"]) == ("could_not_determine", True, "inferred_old_act", "outside_justice")
    assert law_gap.INCLUDE_INFERRED_OLD_ACT is False  # the check never leaves the switch on
    named = build(store, row(law_id=None, result="named", law_note="federal_not_in_current_list", normalized="Immigration Act s. 19", flags=[], provision="19"))
    assert (named["link_status"], named["held_out"]) == ("source_not_available", False)


def test_inferred_parent_only_and_glued_context_quote_are_held_out(store):
    inferred = build(store, row(rule="context:thread", provision="34(1)(z)"))
    assert (inferred["link_status"], inferred["link_level"], inferred["held_out"], inferred["hold_out_reason"]) == ("linked", "parent", True, "inferred_parent_only")
    glued = build(store, row(rule="context:quote", provision="74d)"))
    assert (glued["address"], glued["held_out"], glued["hold_out_reason"]) == ("74(d)", True, "letter_glued_context_quote")
    assert build(store, row(rule="R1_justice_title", provision="74d)"))["held_out"] is False  # named by the decision itself: kept
    assert build(store, row(rule="context:3", provision="74d)"))["hold_out_reason"] == "letter_glued_context_3"


def test_range_rows_flag_a_list(store):
    assert build(store, row(provision="34", provision_to="36"))["provision_is_range_or_list"] is True
    assert build(store, row())["provision_is_range_or_list"] is False


def test_duplicate_keys_counted(store):
    a = build(store, row())
    assert statute_rows.duplicate_keys([a, dict(a)]) == 1
    assert statute_rows.duplicate_keys([a, build(store, row(start=40, end=60))]) == 0


def test_columns_match_the_table_columns():
    schema = (Path(__file__).resolve().parents[1] / "backend" / "ingest_v2" / "statute_schema.sql").read_text(encoding="utf-8")
    table = schema.split("CREATE TABLE ingest_v2.statute_refs")[1].split("CREATE UNIQUE INDEX")[0]
    for c in statute_rows.COLUMNS:
        assert c in table, c
