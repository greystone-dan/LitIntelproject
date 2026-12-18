"""Carry the stored link picks of statute runs 2 and 3 into a new statute run (pure, offline: no database, no network).

Why: statute run 2 linked 67,242 more references with the link-gap overlay (T1/T2 picks) and run 3 a further 52,033 with
the combined safe link picks (57,464 picks, made by the 12-04 link swarm outside this repo). Both were applied to rows of
one fixed export by their exact place in the decision text. A new run made from a fresh export (a newer reader, or
decisions never read before) would lose all of them, because nothing in the reader makes those picks. This module keeps
them: data/statute_index/statute_link_carry_v1.jsonl.gz holds every pick of both runs with the words it was made on
(scripts/ingest_v2_statute_carry_build.py builds it from run 3's own input files), and the statute plan applies each pick
to the row of the new export that stands at the same place.

Nothing new is guessed. A pick changes a row only where it changed the row in run 3: the row is could_not_determine, not
held out, its reason is no_law or law_id_missing, and the pick's law holds the label in the stored law text (the same
statute_rows.apply_link_gap check). A pick of the former Immigration Act makes the row source_not_available, as in run 3.
Picks are tried in run order (run 2's overlay, then run 3's picks), as the two runs did.

Matching a pick to a row of the new export, in this order:
  exact     same decision, start, end and label (and, for a run 2 pick, the same list position), as in runs 2 and 3
  moved     no exact row; exactly one row of the same decision with the same label overlaps the pick's span and has the
            same words (spaces ignored) or words that contain the pick's words or are contained in them
  ambiguous more than one such row: not used, counted and listed
  no_row    no such row: the new reader no longer reads a law reference there: not used, counted and listed
Feeding run 3's own export gives run 3's rows exactly (tests/test_ingest_v2_statute_carry.py checks this on a fixture;
the dry run on the whole export checks it against run 3's fingerprint).
"""

from __future__ import annotations

import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from backend.ingest_v2 import statute_rows

CARRY_VERSION = "1.0.0"
CARRY_PATH = Path(__file__).resolve().parents[2] / "data" / "statute_index" / "statute_link_carry_v1.jsonl.gz"
FORMER = "former/immigration_act"
STAGES = {1: "run2_overlay", 2: "run3_picks"}
_SPACE = re.compile(r"\s+")


def _words(s: str | None) -> str:
    return _SPACE.sub("", s or "").lower()


def record_from_overlay(line: dict, text: str) -> dict:
    """A run 2 overlay line (link_gap_overlay_picks_*.jsonl.gz) and the export row's words -> a carry record (stage 1)."""
    key, entry = statute_rows.overlay_entry(line)
    d, s, e, prov, gi = key
    return {"stage": 1, "decision_id": d, "start": s, "end": e, "provision": prov, "group_index": gi, "text": text,
            "law": entry["law"], "tier": entry["tier"], "rules": entry["rules"]}


def record_from_pick(p: dict) -> dict:
    """A run 3 pick (combined_final_picks_one_row_per_reference_*_v2.jsonl.gz) -> a carry record (stage 2)."""
    return {"stage": 2, "decision_id": int(p["decision_id"]), "start": int(p["start"]), "end": int(p["end"]),
            "provision": p.get("provision") or None, "group_index": None, "text": p.get("reference_text") or "",
            "law": p["law_id"], "tier": "R3", "rules": p["groups"].split("+")}


def read_carry(path: str | Path | None = None) -> list[dict]:
    target = Path(path) if path else CARRY_PATH
    with gzip.open(target, "rt", encoding="utf-8") as fh:
        out = [json.loads(line) for line in fh if line.strip()]
    seen = set()
    for c in out:
        if c.get("stage") not in STAGES:
            raise ValueError(f"carry record with stage {c.get('stage')!r}")
        k = (c["stage"], c["decision_id"], c["start"], c["end"], c["provision"], c["group_index"])
        if k in seen:
            raise ValueError(f"carry has the record {k} twice")
        seen.add(k)
    return out


def _exact_key(c: dict) -> tuple:
    # run 2's overlay key held the list position; run 3's picks did not (every row at that place and label took the pick)
    return (c["decision_id"], c["start"], c["end"], c["provision"] or None) + ((c["group_index"],) if c["stage"] == 1 else ())


def _row_keys(r: dict) -> tuple[tuple, tuple]:
    base = (int(r["decision_id"]), int(r["start"]), int(r["end"]), r.get("provision") or None)
    return base, base + (r.get("group_index"),)


def match(rows: list[dict], carry: list[dict]) -> tuple[dict[int, list[dict]], Counter, dict[str, list[dict]]]:
    """-> ({export row position: [carry records, in run order]}, how each record matched, a few examples per outcome)."""
    by_base: dict[tuple, list[int]] = defaultdict(list)
    by_full: dict[tuple, list[int]] = defaultdict(list)
    by_dec_prov: dict[tuple, list[int]] = defaultdict(list)
    for i, r in enumerate(rows):
        base, full = _row_keys(r)
        by_base[base].append(i)
        by_full[full].append(i)
        by_dec_prov[(base[0], base[3])].append(i)
    out: dict[int, list[dict]] = defaultdict(list)
    how: Counter = Counter()
    examples: dict[str, list[dict]] = defaultdict(list)
    for c in carry:
        k = _exact_key(c)
        hits = (by_full if c["stage"] == 1 else by_base).get(k, [])
        if hits:
            outcome = "exact"
        else:
            cw = _words(c["text"])
            cands = []
            for i in by_dec_prov.get((c["decision_id"], c["provision"] or None), []):
                r = rows[i]
                if int(r["start"]) < c["end"] and c["start"] < int(r["end"]):
                    rw = _words(r.get("text"))
                    if cw and rw and (rw == cw or cw in rw or rw in cw):
                        cands.append(i)
            if len(cands) == 1:
                hits, outcome = cands, "moved"
            else:
                outcome = "ambiguous" if cands else "no_row"
        how[(c["stage"], outcome)] += 1
        if len(examples[outcome]) < 30 and outcome != "exact":
            examples[outcome].append(c)
        for i in hits:
            out[i].append(c)
    for i in out:
        out[i].sort(key=lambda c: c["stage"])
    return out, how, examples


def apply(b: dict, r: dict, c: dict, store, named: dict, cache: dict) -> str:
    """Try one carry record on one built row (statute_rows.build_row output) of export row r. Same rules as runs 2 and 3."""
    if c["law"] == FORMER:
        if b["link_status"] != statute_rows.UNDETERMINED or b["held_out"] or b["reason_code"] not in statute_rows.OVERLAY_ELIGIBLE_REASONS:
            return "not_eligible"
        b.update(link_status=statute_rows.SOURCE_NA, link_level=None, reason_code="former_immigration_act", notice_key="former_immigration_act",
                 law_id=None, address=None, provision_index=None, link_rule="link_pick:former_imm_act",
                 link_flags=["link_pick", "pick_group:" + "+".join(c["rules"])])
        return "source_not_available"
    return statute_rows.apply_link_gap(b, r, {"tier": c["tier"], "law": c["law"], "rules": c["rules"]}, store, named, cache)
