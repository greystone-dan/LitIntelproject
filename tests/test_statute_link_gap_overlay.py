"""Link-gap overlay of the statute-run plan (offline, small made-up rows): picks link only could_not_determine rows,
with the same stored-text check; a pick whose law lacks the label changes nothing; everything else is unchanged."""

import gzip
import json
import shutil
from pathlib import Path

import pytest

from backend.ingest_v2 import law_link, statute_loader as L, statute_rows as R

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


def pick(r, tier="T1", law="acts/I-2.5", rules=("A:x",)):
    return {"decision_id": r["decision_id"], "start": r["start"], "end": r["end"], "provision": r["provision"], "group_index": r["group_index"],
            "tier": tier, "law": law, "rules": list(rules)}


def overlay(*picks):
    return dict(R.overlay_entry(p) for p in picks)


def test_pick_links_a_could_not_determine_row_and_marks_it(store):
    r = row(1, "34(1)(b.1)")
    plan = L.Plan([r], store, known_path=None, overlay=overlay(pick(r)))
    b = plan.built[0]
    assert (b["link_status"], b["link_level"], b["law_id"], b["address"], b["reason_code"]) == ("linked", "provision", "acts/I-2.5", "34(1)(b.1)", None)
    assert b["link_rule"] == "link_gap:T1" and "link_gap_T1" in b["link_flags"] and "gap_rule:A:x" in b["link_flags"]
    assert plan.overlay_result == {"linked": 1} and all(ok for _, ok, _ in plan.checks())


def test_without_overlay_rows_are_unchanged(store):
    r = row(1, "34(1)(b.1)")
    a = L.Plan([r], store, known_path=None)
    b = L.Plan([r], store, known_path=None, overlay=overlay(pick(r)))
    assert a.built[0]["link_status"] == "could_not_determine" and a.fingerprint != b.fingerprint


def test_pick_whose_law_lacks_the_label_changes_nothing(store):
    r = row(1, "99999")
    plan = L.Plan([r], store, known_path=None, overlay=overlay(pick(r)))
    assert plan.built[0]["link_status"] == "could_not_determine" and plan.built[0]["link_rule"] is None
    assert list(plan.overlay_result) == ["not_linked:beyond_last_section"]


def test_parent_only_pick_is_held_out_not_hidden(store):
    r = row(1, "34(1)(z)")
    plan = L.Plan([r], store, known_path=None, overlay=overlay(pick(r, "T2")))
    b = plan.built[0]
    assert (b["link_status"], b["link_level"], b["held_out"], b["hold_out_reason"]) == ("linked", "parent", True, "link_gap_parent_only")
    assert plan.held["link_gap_parent_only"] == 1


def test_whole_law_pick(store):
    r = row(1, None)
    b = L.Plan([r], store, known_path=None, overlay=overlay(pick(r))).built[0]
    assert (b["link_status"], b["link_level"], b["reason_code"]) == ("linked", "law", "whole_law_reference")


def test_unmatched_pick_and_ineligible_row_fail_the_checks(store):
    r = row(1, "34(1)(b.1)")
    ghost = pick(row(7, "3"))
    plan = L.Plan([r], store, known_path=None, overlay=overlay(pick(r), ghost))
    assert plan.overlay_unmatched and not all(ok for _, ok, _ in plan.checks())
    done = row(2, "34(1)(b.1)", result="named", rule="R1_justice_title", law_id="acts/I-2.5")
    plan2 = L.Plan([done], store, known_path=None, overlay=overlay(pick(done)))
    assert plan2.overlay_result == {"not_eligible": 1} and not all(ok for _, ok, _ in plan2.checks())


def test_group_index_keys_separate_rows(store):
    a, b = row(1, "34(1)(b.1)", group_index=0, group_size=2), row(1, "34(1)(b.1)", group_index=1, group_size=2)
    plan = L.Plan([a, b], store, known_path=None, overlay=overlay(pick(a)))
    assert plan.total == 1 or [x["link_status"] for x in plan.built].count("linked") == 1


def test_read_overlay_rejects_other_tiers_and_duplicates(tmp_path):
    r = row(1, "34(1)(b.1)")
    p = tmp_path / "o.jsonl.gz"
    with gzip.open(p, "wt") as f:
        f.write(json.dumps(pick(r)) + "\n")
    assert len(L.read_overlay(str(p))) == 1
    with gzip.open(p, "wt") as f:
        f.write(json.dumps(pick(r, "T3")) + "\n")
    with pytest.raises(ValueError):
        L.read_overlay(str(p))
    with gzip.open(p, "wt") as f:
        f.write(json.dumps(pick(r)) + "\n" + json.dumps(pick(r)) + "\n")
    with pytest.raises(ValueError):
        L.read_overlay(str(p))


def test_charter_pick_is_mapped_like_other_charter_rows(store):
    r = row(1, "2(b)")
    plan = L.Plan([r], store, known_path=None, overlay=overlay(pick(r, law="canada.charter")))
    # mapped to the Constitution Act 1982 (not stored in this test store), so the loss is visible with its cause, not silent
    assert list(plan.overlay_result) == ["not_linked:law_not_stored"]
    assert list(plan.overlay_lost) == [("not_linked:law_not_stored", "canada.charter")]
    r2 = row(2, "99")  # not a Charter section 1-34
    p2 = L.Plan([r2], store, known_path=None, overlay=overlay(pick(r2, law="canada.charter")))
    assert list(p2.overlay_result) == ["not_linked:law_not_mappable"]


def test_only_rows_with_no_law_are_eligible(store):
    outside = row(1, "34(1)(b.1)", instrument_key="canada.charter", provision="not a number")
    missing = row(2, "34(1)(b.1)", instrument_key="canada.irpa")
    plan = L.Plan([outside, missing], store, known_path=None, overlay=overlay(pick(outside), pick(missing)))
    assert plan.overlay_result["skipped_reason:outside_justice"] == 1 and plan.overlay_result["linked"] == 1
    assert plan.built[0]["link_status"] == "could_not_determine" and plan.built[0]["reason_code"] == "outside_justice"


def test_report_shows_before_after_and_changed_rows(store):
    rs = [row(i, "34(1)(b.1)") for i in range(1, 4)]
    plan = L.Plan(rs, store, known_path=None, overlay=overlay(*[pick(r) for r in rs]))
    txt = "\n".join(L.report_lines(plan, [], {"FC": 3}))
    assert "could_not_determine 3 -> 0" in txt and "linked 0 -> 3" in txt and "changed random" in txt and "changed min" in txt
    assert len(plan.changed) == 3
