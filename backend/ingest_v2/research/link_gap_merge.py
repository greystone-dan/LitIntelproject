"""Merge stage of the link-gap run (port of M/merge.py): join the picks of workers A, B and C to the planned rows that are
could_not_determine, one list of (worker, rule, law, fit) per row. Offline; reads nothing, takes rows and returns picks.

Row key: (decision_id, start, end, provision, group_index). A's picks carry no group index, so they attach to every planned row
with the same (decision, start, end, provision); B and C attach by the exact key when they carry a group index.
"""
from __future__ import annotations

import collections


def _none(x):
    return None if x in (None, "None", "") else x


def _int(x):
    return None if x in (None, "None", "") else int(x)


def planned_cnd(planned_rows):
    """planned_refs rows (dicts) -> {key: {reason, text, xr, court}} for the could_not_determine ones."""
    P = {}
    for r in planned_rows:
        if r["link_status"] != "could_not_determine":
            continue
        k = (int(r["source_case_id"]), int(r["offset_start"]), int(r["offset_end"]), _none(r.get("pinpoint")), _int(r.get("group_index")))
        P[k] = {"reason": r["reason_code"], "text": r["reference_text"], "xr": r["extract_rule"], "court": r.get("_court")}
    return P


def c_links(assign, refs, keep):
    """Worker C's {(decision, row index): (rule, law)} -> link dicts as C/final.py wrote them, only the rule groups in keep
    (names like 'C:B1_only_fit_clean_deep_1law'; the group is the rule before '_was_')."""
    out = []
    for (d, i), (ru, law) in assign.items():
        g = "C:" + ru.split("_was_")[0]
        if g not in keep:
            continue
        r = refs[d][i]
        out.append({"decision_id": d, "start": r["start"], "end": r["end"], "group_index": r.get("group_index"),
                    "provision": r["provision"], "law_id": law, "rule": g})
    return out


def merge_picks(P, a_picks, b_rows, c_rows):
    """P from planned_cnd; a_picks: dicts with decision_id,start,end,provision,rule,law,fit; b_rows: rows with _law/_rule/_fit
    (rules_b and the stored-row repairs); c_rows: c_links output. Returns {key: sorted list of (worker, rule, law, fit)}."""
    byspan = collections.defaultdict(list)
    for k in P:
        byspan[k[:4]].append(k)
    picks = collections.defaultdict(list)
    miss = collections.Counter()

    def add(w, did, s, e, prov, gi, rule, law, fit, has_gi):
        prov = prov or None
        if has_gi:
            ks = [(did, s, e, prov, gi)] if (did, s, e, prov, gi) in P else []
        else:
            ks = byspan.get((did, s, e, prov), [])
        if not ks:
            miss[w] += 1
            return
        for k in ks:
            picks[k].append((w, rule, law, fit))

    for r in a_picks:
        add("A", r["decision_id"], r["start"], r["end"], r["provision"], None, "A:" + r["rule"], r["law"], r["fit"], False)
    for r in b_rows:
        if not r.get("_law") or not r.get("_rule"):
            continue
        add("B", int(r["decision_id"]), int(r["start"]), int(r["end"]), r.get("provision"), r.get("group_index"), "B:" + r["_rule"], r["_law"], r.get("_fit"), "group_index" in r)
    for r in c_rows:
        ru = r["rule"] if r["rule"].startswith("C:") else "C:" + r["rule"]
        add("C", r["decision_id"], r["start"], r["end"], r["provision"], r.get("group_index"), ru, r["law_id"], None, True)
    for k in picks:
        picks[k] = sorted(set(picks[k]))
    return dict(picks), dict(miss)
