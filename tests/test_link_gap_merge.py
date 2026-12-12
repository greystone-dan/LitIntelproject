"""Merge stage port: joins A, B and C picks to the planned could_not_determine rows."""
from backend.ingest_v2.research import link_gap_merge as MG

PLANNED = [
    {"source_case_id": "1", "offset_start": "10", "offset_end": "20", "pinpoint": "5", "group_index": "None", "link_status": "could_not_determine", "reason_code": "no_law", "reference_text": "s. 5", "extract_rule": "r"},
    {"source_case_id": "1", "offset_start": "10", "offset_end": "20", "pinpoint": "5", "group_index": "1", "link_status": "could_not_determine", "reason_code": "no_law", "reference_text": "s. 5", "extract_rule": "r"},
    {"source_case_id": "1", "offset_start": "30", "offset_end": "40", "pinpoint": "7", "group_index": "None", "link_status": "linked", "reason_code": "None", "reference_text": "s. 7", "extract_rule": "r"},
]


def test_planned_keeps_only_could_not_determine():
    P = MG.planned_cnd(PLANNED)
    assert set(P) == {(1, 10, 20, "5", None), (1, 10, 20, "5", 1)}


def test_a_attaches_to_every_group_row_b_and_c_by_exact_key_and_dedupes():
    P = MG.planned_cnd(PLANNED)
    a = [{"decision_id": 1, "start": 10, "end": 20, "provision": "5", "rule": "G1", "law": "acts/X-1", "fit": "exact"}]
    b = [{"decision_id": "1", "start": "10", "end": "20", "provision": "5", "group_index": 1, "_rule": "B1_title", "_law": "acts/X-1", "_fit": "exact"},
         {"decision_id": "1", "start": "30", "end": "40", "provision": "7", "group_index": None, "_rule": "B1_title", "_law": "acts/Y-1", "_fit": "exact"},
         {"decision_id": "1", "start": "10", "end": "20", "provision": "5", "group_index": 1, "_rule": None, "_law": None}]
    c = [{"decision_id": 1, "start": 10, "end": 20, "provision": "5", "group_index": 1, "law_id": "acts/X-1", "rule": "C:D1_defined"},
         {"decision_id": 1, "start": 10, "end": 20, "provision": "5", "group_index": 1, "law_id": "acts/X-1", "rule": "C:D1_defined"}]
    picks, miss = MG.merge_picks(P, a, b, c)
    assert [x[0] for x in picks[(1, 10, 20, "5", None)]] == ["A"]
    assert [x[0] for x in picks[(1, 10, 20, "5", 1)]] == ["A", "B", "C"]
    assert miss == {"B": 1}  # the row at 30 is linked, not could_not_determine


def test_c_links_keeps_only_listed_groups_and_cuts_was_suffix():
    refs = {1: [{"start": 10, "end": 20, "provision": "5", "group_index": None}]}
    out = MG.c_links({(1, 0): ("B1_only_fit_clean_deep_1law_was_x", "acts/X-1")}, refs, {"C:B1_only_fit_clean_deep_1law"})
    assert out == [{"decision_id": 1, "start": 10, "end": 20, "group_index": None, "provision": "5", "law_id": "acts/X-1", "rule": "C:B1_only_fit_clean_deep_1law"}]
    assert MG.c_links({(1, 0): ("Z", "acts/X-1")}, refs, {"C:B1"}) == []
