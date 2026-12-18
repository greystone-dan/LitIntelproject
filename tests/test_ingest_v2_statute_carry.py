"""Carried link picks of statute runs 2 and 3 (offline, small made-up rows) and the 1988 earlier-version rule.

The carry must give the rows runs 2 and 3 gave on the same export (same rules: only could_not_determine rows, the stored-text
check, run 2's picks before run 3's), find a row whose span moved a little in a newer export, and refuse to guess when two rows
fit or none does."""

import gzip
import json
import shutil
from pathlib import Path

import pytest

from backend.ingest_v2 import law_link, statute_carry as C, statute_loader as L, statute_rows as R

IRPA = Path(__file__).resolve().parents[1] / "data" / "reference_library" / "IRPA DATA" / "IRPA.xml"


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = tmp_path_factory.mktemp("xml")
    (root / "eng" / "acts").mkdir(parents=True)
    shutil.copy(IRPA, root / "eng" / "acts" / "I-2.5.xml")
    return law_link.LawStore(root)


def row(i, prov, **kw):
    base = dict(decision_id=1, court="FC", start=10 * i, end=10 * i + 5, text="s. %s" % prov, result="unresolved", rule="no_law",
                law_id=None, instrument_key=None, normalized=None, provision=prov, provision_to=None, status="unsure",
                flags=[], law_note=None, group_index=None, group_size=None)
    base.update(kw)
    return base


def run2(r, law="acts/I-2.5", tier="T1"):
    return C.record_from_overlay({"decision_id": r["decision_id"], "start": r["start"], "end": r["end"], "provision": r["provision"],
                                  "group_index": r["group_index"], "tier": tier, "law": law, "rules": ["B:y", "A:x"]}, r["text"])


def run3(r, law="acts/I-2.5", groups="charter_high+short_forms"):
    return C.record_from_pick({"decision_id": r["decision_id"], "start": r["start"], "end": r["end"], "provision": r["provision"],
                               "reference_text": r["text"], "law_id": law, "groups": groups})


def test_run2_pick_gives_the_same_row_as_the_run2_overlay(store):
    r = row(1, "34(1)(b.1)")
    p = {"decision_id": 1, "start": 10, "end": 15, "provision": "34(1)(b.1)", "group_index": None, "tier": "T1", "law": "acts/I-2.5", "rules": ["B:y", "A:x"]}
    by_overlay = L.Plan([r], store, known_path=None, overlay=dict([R.overlay_entry(p)]))
    by_carry = L.Plan([r], store, known_path=None, carry=[C.record_from_overlay(p, r["text"])])
    assert by_overlay.fingerprint == by_carry.fingerprint
    assert by_carry.built[0]["link_status"] == "linked" and by_carry.carry_how == {(1, "exact"): 1}


def test_run3_pick_links_with_run3_marks(store):
    r = row(1, "34(1)(b.1)")
    b = L.Plan([r], store, known_path=None, carry=[run3(r)]).built[0]
    assert (b["link_status"], b["law_id"], b["link_rule"]) == ("linked", "acts/I-2.5", "link_gap:R3")
    assert "gap_rule:charter_high" in b["link_flags"] and "gap_rule:short_forms" in b["link_flags"]


def test_run3_former_act_pick_makes_the_row_source_not_available(store):
    r = row(1, "19(1)(c)")
    b = L.Plan([r], store, known_path=None, carry=[run3(r, law=C.FORMER, groups="short_former_imm_act")]).built[0]
    assert (b["link_status"], b["reason_code"], b["link_rule"], b["link_flags"]) == (
        "source_not_available", "former_immigration_act", "link_pick:former_imm_act", ["link_pick", "pick_group:short_former_imm_act"])


def test_run2_before_run3_and_a_linked_row_is_left_alone(store):
    r = row(1, "34(1)(b.1)")
    plan = L.Plan([r], store, known_path=None, carry=[run3(r, law="acts/X-1"), run2(r)])  # given out of order on purpose
    assert plan.built[0]["link_rule"] == "link_gap:T1"
    assert plan.carry_result == {(1, "linked"): 1, (2, "not_eligible"): 1}


def test_reader_link_is_never_replaced_and_disagreement_is_counted(store):
    r = row(1, "34(1)(b.1)", result="named", rule="R1_justice_title", law_id="acts/I-2.5", text="s. 34(1)(b.1) of IRPA")
    plan = L.Plan([r], store, known_path=None, carry=[run3(r, law="acts/C-46")])
    assert plan.built[0]["law_id"] == "acts/I-2.5" and plan.carry_reader_linked == {(2, "other_law"): 1}
    assert len(plan.carry_other_law) == 1


def test_moved_span_is_found_when_the_words_agree(store):
    old = row(1, "34(1)(b.1)", start=100, end=113, text="s. 34(1)(b.1)")
    new = dict(old, start=97, end=113, text="ss. 34(1)(b.1)")
    plan = L.Plan([new], store, known_path=None, carry=[run3(old)])
    assert plan.carry_how == {(2, "moved"): 1} and plan.built[0]["link_status"] == "linked"


def test_two_fitting_rows_or_none_are_not_guessed(store):
    old = row(1, "34(1)(b.1)", start=100, end=113, text="s. 34(1)(b.1)")
    a = dict(old, start=99, end=113, text="s. 34(1)(b.1)")
    b = dict(old, start=101, end=114, text="s. 34(1)(b.1)")
    plan = L.Plan([a, b], store, known_path=None, carry=[run3(old)])
    assert plan.carry_how == {(2, "ambiguous"): 1} and all(x["link_status"] == "could_not_determine" for x in plan.built)
    other = dict(old, start=500, end=513)
    plan = L.Plan([other], store, known_path=None, carry=[run3(old)])
    assert plan.carry_how == {(2, "no_row"): 1}


def test_other_label_never_matches(store):
    old = row(1, "34(1)(b.1)", start=100, end=113)
    new = dict(old, provision="34(1)(c)", text="s. 34(1)(c)")
    assert L.Plan([new], store, known_path=None, carry=[run3(old)]).carry_how == {(2, "no_row"): 1}


def test_read_carry_refuses_a_repeated_record(tmp_path):
    rec = run3(row(1, "3"))
    f = tmp_path / "c.jsonl.gz"
    with gzip.open(f, "wt", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n" + json.dumps(rec) + "\n")
    with pytest.raises(ValueError):
        C.read_carry(f)


def test_carry_file_in_the_repo_holds_both_runs():
    recs = C.read_carry()
    stages = {s: sum(1 for c in recs if c["stage"] == s) for s in C.STAGES}
    assert stages == {1: 67242, 2: 57464}
    assert all(c["text"] for c in recs)


# ---- 1988 earlier-version rule ----

def named(prov, date, law="acts/I-2.5"):
    return row(1, prov, result="named", rule="R1_justice_title", law_id=law, text=f"s. {prov} of the Act", date=date)


def test_section_cited_before_the_1985_revision_is_an_earlier_version(store):
    b = L.Plan([named("34(1)(b.1)", "1975-06-01")], store, known_path=None).built[0]
    assert (b["link_status"], b["reason_code"], b["notice_key"], b["law_id"], b["address"]) == (
        "source_not_available", "earlier_version", "earlier_version", "acts/I-2.5", None)


def test_after_the_revision_or_without_a_date_the_row_links(store):
    for date in ("1988-12-12", "1999-01-01", None):
        assert L.Plan([named("34(1)(b.1)", date)], store, known_path=None).built[0]["link_status"] == "linked"


def test_whole_law_and_kept_laws_stay_linked_before_the_revision(store):
    b = L.Plan([named(None, "1960-01-01")], store, known_path=None).built[0]
    assert (b["link_status"], b["link_level"]) == ("linked", "law")
    assert not R.is_earlier_version({"date": "1960-01-01"}, "acts/CONST-1982")
    assert not R.is_earlier_version({"date": "1975-01-01"}, "acts/C-12.3")
    assert R.is_earlier_version({"date": "1975-01-01"}, "acts/C-46")


def test_a_bare_number_followed_by_the_quebec_charter_is_not_the_canadian_charter(store):
    r = row(1, "10", result="not_federal", rule="R2_words_after:province_in_title", instrument_key="canada.charter", text="s. 10")
    b = L.Plan([r], store, known_path=None).built[0]
    assert b["link_status"] != "linked" and b["law_id"] is None


def test_old_law_named_only_by_another_title_keeps_no_law(store):
    # case 58120 (1949): "The Unfair Competition Act" mapped by a shared word to a modern law; the decision never prints its title
    key = "canada.unfair"
    rows = [row(1, None, result="named", rule="legacy_fixed_list", instrument_key=key, flags=["instrument_title_differs"],
                text="The Unfair Competition Act", date="1949-02-01"),
            row(2, "34(1)(b.1)", result="context", rule="context:thread", law_id="acts/I-2.5", instrument_key=key, date="1949-02-01"),
            row(3, "34(1)(b.1)", result="context", rule="context:thread", law_id="acts/I-2.5", date="1949-02-01")]
    assert R.old_title_laws(rows) == {(1, "acts/I-2.5")}
    built = L.Plan(rows, store, known_path=None).built
    for b in built[1:]:
        assert (b["link_status"], b["reason_code"], b["law_id"]) == ("could_not_determine", R.EARLIER_LAW_OTHER_TITLE, None)
    # the same decision printing today's title once keeps the law; a decision after the revision is not touched
    same = rows + [row(4, None, result="named", rule="R1_justice_title", law_id="acts/I-2.5", date="1949-02-01")]
    assert R.old_title_laws(same) == set()
    later = [dict(r, date="1990-01-01") for r in rows]
    assert R.old_title_laws(later) == set()
    assert all(b["link_status"] == "linked" for b in L.Plan(later, store, known_path=None).built[1:])
