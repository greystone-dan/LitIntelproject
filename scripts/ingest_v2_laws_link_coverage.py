"""Offline coverage and quality run for law links over a statute-reference export (jsonl or jsonl.gz parts).

Reads the export (one JSON row per reference: decision_id, court, date, paragraph, start, end, text, result, law_id,
instrument_key, provision, provision_to, status, flags, ...), links every row to the stored Justice law text
(backend/ingest_v2/law_link.py) and writes counts and, when asked, a fixed-seed blind-read sample. Read only and offline:
no database, no network, no model. Output files only go to --out-prefix.

Coverage tiers (every row falls in exactly one):
  linked              law and provision found in the stored text (exact or parent)
  law_only            the law is named and stored but the row has no provision (a whole-Act reference)
  outside_justice     the row names a law that Justice's current list does not hold on purpose (Charter, Constitution Acts,
                      repealed federal Acts such as the Immigration Act, treaties, provincial law); nothing to link to
  source_not_available the law is identified for certain but iLit does not have its text (former Immigration Act and
                      Regulations 1978, Quebec codes, provincial laws, bare "Securities Act", and the Refugee
                      Convention/Protocol, which iLit may not use for permission reasons); counted apart, a source gap
                      and not a linking failure (backend/ingest_v2/law_gap.py)
  law_id_missing      the row names a law (instrument key set) that Justice holds and the library stores, but the extraction
                      gave no Justice id (an extraction gap, not a gap in the law text)
  no_law              the extraction found no law for the row
  not_linked          law and provision present but the provision is not in the stored text (cause counted)

    python scripts/ingest_v2_laws_link_coverage.py --rows 'EXPORT_part*.jsonl.gz' --xml-root FOLDER --out-prefix OUT/cov
        [--blind-sample 200 --seed 20261203]
"""

from __future__ import annotations

import argparse
import csv
import glob
import gzip
import json
import random
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2 import law_gap, law_link  # noqa: E402


# Laws that Justice's current list does not hold (the Charter and Constitution Acts are not in the Justice XML; the
# Immigration Act of 1976 is repealed). Anything else with an instrument key is a stored Act or regulation.
OUTSIDE_KEYS = {"canada.charter", "canada.immigration_act", "canada.constitution_act_1867", "canada.constitution_act_1982"}


def read_rows(pattern: str) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(glob.glob(pattern)):
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
    return rows


def pct(a: int, b: int) -> str:
    return f"{100.0 * a / b:.1f}%" if b else "n/a"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", required=True, help="glob of export parts")
    ap.add_argument("--xml-root", required=True)
    ap.add_argument("--out-prefix", required=True)
    ap.add_argument("--blind-sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--gap-sample", action="store_true", help="also write a fixed-seed blind-read sample of the source_not_available rows")
    ap.add_argument("--exclude-decisions", default="", help="file of decision ids (one per line) the blind sample must not use")
    args = ap.parse_args()

    rows = read_rows(args.rows)
    store = law_link.LawStore(args.xml_root)

    @lru_cache(maxsize=None)
    def _core(law_id, provision):
        return law_link.link_row(law_id, provision, store, None)

    def link(law_id, provision, words):
        """Cached by (law, provision); the cited-range cause is added from the words afterwards."""
        res = _core(law_id, provision)
        if res.status == "not_linked" and res.cause in ("section_gap", "beyond_last_section", "not_in_body_other_zone") and law_link.member_of_cited_range(provision, words):
            return law_link.LinkResult("not_linked", "range_member_not_stored", law_id, None, None, "member_of_cited_range_not_in_current_law")
        return res

    tiers: list[str] = []
    gaps: dict[int, law_gap.Gap] = {}
    results: list[law_link.LinkResult | None] = []
    ends: list[str] = []  # for ranges: did the range end link too
    for r in rows:
        law_id, prov = r.get("law_id"), r.get("provision")
        res = None
        if not law_id:
            key = r.get("instrument_key") or ""
            gap = law_gap.classify(r)
            if gap is not None:
                tier = "source_not_available"
                gaps[len(tiers)] = gap
            elif key in OUTSIDE_KEYS or key.startswith("international.") or r.get("law_note") in ("federal_not_in_current_list", "constitution_not_in_list", "not_federal") or r.get("result") == "not_federal":
                tier = "outside_justice"
            elif key:
                tier = "law_id_missing"
            else:
                tier = "no_law"
        elif not prov:
            res = link(law_id, None, None)
            tier = "law_only" if res.cause in ("no_provision",) else "not_linked"
        else:
            res = link(law_id, prov, r.get("text"))
            tier = "linked" if res.status in ("linked", "linked_parent") else "not_linked"
        end = ""
        if res is not None and r.get("provision_to") and res.status != "not_linked":
            e = link(law_id, r["provision_to"], r.get("text"))
            end = "end_linked" if e.status in ("linked", "linked_parent") else "end_not_linked:" + (e.cause or "")
        tiers.append(tier)
        results.append(res)
        ends.append(end)

    out = Path(args.out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    P = lines.append
    P(f"law link coverage run, link version {law_link.LAW_LINK_VERSION}, {len(rows)} rows from {len({r['decision_id'] for r in rows})} decisions, laws read {sum(1 for v in store._laws.values() if v is not None)}")
    order = ["linked", "law_only", "source_not_available", "outside_justice", "law_id_missing", "no_law", "not_linked"]
    P("\nCoverage of statute references by tier, per court (share of ALL rows):")
    for court in ["ALL", "FC", "FCA", "SCC"]:
        sub = [i for i, r in enumerate(rows) if court == "ALL" or r["court"] == court]
        c = Counter(tiers[i] for i in sub)
        P(f"  {court:4} {len(sub):7} rows: " + "; ".join(f"{t} {c[t]} ({pct(c[t], len(sub))})" for t in order))
    P("\nOf the rows that name a law AND a provision (what the link step works on):")
    for court in ["ALL", "FC", "FCA", "SCC"]:
        sub = [i for i, r in enumerate(rows) if (court == "ALL" or r["court"] == court) and rows[i].get("law_id") and rows[i].get("provision")]
        ok = sum(1 for i in sub if tiers[i] == "linked")
        P(f"  {court:4} {len(sub):7} rows, linked {ok} ({pct(ok, len(sub))})")
    P("\nNot-linked causes (law and provision present):")
    cc = Counter(results[i].cause for i in range(len(rows)) if tiers[i] == "not_linked" and rows[i].get("provision"))
    for k, n in cc.most_common():
        P(f"  {k:28} {n}")
    P("\nFlags on linked rows: " + ", ".join(f"{k} {v}" for k, v in Counter(f for i in range(len(rows)) if tiers[i] == "linked" for f in results[i].flags).most_common()))
    P("Range rows (provision_to present) whose first end linked: " + str(Counter(e for e in ends if e)))
    P("\nBy extraction result, rows with law and provision: result -> linked share")
    for res_name in sorted({r.get("result") for r in rows}):
        sub = [i for i, r in enumerate(rows) if r.get("result") == res_name and r.get("law_id") and r.get("provision")]
        if sub:
            ok = sum(1 for i in sub if tiers[i] == "linked")
            P(f"  {res_name:12} {len(sub):7} rows, linked {pct(ok, len(sub))}")
    P("\nBy extraction status, rows with law and provision:")
    for st in ("sure", "flagged"):
        sub = [i for i, r in enumerate(rows) if r.get("status") == st and r.get("law_id") and r.get("provision")]
        ok = sum(1 for i in sub if tiers[i] == "linked")
        P(f"  {st:8} {len(sub):7} rows, linked {pct(ok, len(sub))}")
    P("\nLaw known but no Justice id (extraction gap), by instrument key (top 12):")
    for k, n in Counter(rows[i].get("instrument_key") for i in range(len(rows)) if tiers[i] == "law_id_missing").most_common(12):
        P(f"  {k:36} {n}")
    P("\nSource not available (identified law, text not stored; a source gap, not a linking failure), by group:")
    for g in (law_gap.FORMER_ACT, law_gap.FORMER_REGS, law_gap.QUEBEC, law_gap.PROVINCIAL, law_gap.SECURITIES, law_gap.REFUGEE_TREATY):
        idx = [i for i, x in gaps.items() if x.group == g]
        P(f"  {g:34} {len(idx):7} rows ({pct(len(idx), len(rows))}); named {sum(1 for i in idx if gaps[i].certain)}, inferred from context {sum(1 for i in idx if not gaps[i].certain)}")
    P(f"  {'total':34} {len(gaps):7} rows ({pct(len(gaps), len(rows))}), counted apart from linked and from no_law")
    P("\nOutside the Justice list, by named law (top 12):")
    for k, n in Counter((rows[i].get("instrument_key") or rows[i].get("law_note") or "?") for i in range(len(rows)) if tiers[i] == "outside_justice").most_common(12):
        P(f"  {k:36} {n}")
    P("\nTop 20 laws by rows with a provision: rows, linked share")
    by = defaultdict(list)
    for i, r in enumerate(rows):
        if r.get("law_id") and r.get("provision"):
            by[r["law_id"]].append(i)
    for law_id, idx in sorted(by.items(), key=lambda t: -len(t[1]))[:20]:
        ok = sum(1 for i in idx if tiers[i] == "linked")
        P(f"  {law_id:30} {len(idx):7}  {pct(ok, len(idx))}")

    if args.blind_sample:
        excl = set(Path(args.exclude_decisions).read_text().split()) if args.exclude_decisions else set()
        rnd = random.Random(args.seed)
        cand = [i for i, r in enumerate(rows) if str(r["decision_id"]) not in excl and r.get("law_id") and r.get("provision")]
        pools = {}
        for court in ("FC", "FCA", "SCC"):
            c = [i for i in cand if rows[i]["court"] == court]
            pools[court] = {
                "linked": [i for i in c if tiers[i] == "linked" and results[i].status == "linked"],
                "linked_parent": [i for i in c if tiers[i] == "linked" and results[i].status == "linked_parent"],
                "not_linked": [i for i in c if tiers[i] == "not_linked"],
            }
        n = args.blind_sample
        share = {"FC": 0.4, "FCA": 0.3, "SCC": 0.3}
        pick: list[tuple[str, int]] = []
        for court, sh in share.items():
            m = round(n * sh)
            want = {"linked": round(m * 0.70), "linked_parent": round(m * 0.10)}
            want["not_linked"] = m - want["linked"] - want["linked_parent"]
            for k, items in pools[court].items():
                pick += [(k, i) for i in rnd.sample(items, min(want[k], len(items)))]
        rnd.shuffle(pick)
        with open(f"{out}_blind_questions.csv", "w", newline="", encoding="utf-8") as fq, open(f"{out}_blind_answers.csv", "w", newline="", encoding="utf-8") as fa:
            wq, wa = csv.writer(fq), csv.writer(fa)
            wq.writerow(["item", "court", "words_in_decision", "linked_law_id", "linked_law_title", "linked_provision", "linked_text_first_300", "link_status", "context_paragraph", "law_ok?", "provision_ok?", "note"])
            wa.writerow(["item", "decision_id", "paragraph", "start", "end", "extraction_result", "extraction_rule", "extraction_status", "provision", "provision_to", "link_status", "cause", "address", "flags"])
            for k, (kind, i) in enumerate(pick, 1):
                r, x = rows[i], results[i]
                law = store.get(r["law_id"])
                text = store.resolved_text(r["law_id"], x.address) if x.address else ""
                wq.writerow([k, r["court"], r["text"], r["law_id"], law.title if law else "", x.address or "", text[:300], x.status, "", "", "", ""])
                wa.writerow([k, r["decision_id"], r.get("paragraph"), r.get("start"), r.get("end"), r.get("result"), r.get("rule"), r.get("status"), r.get("provision"), r.get("provision_to"), x.status, x.cause or "", x.address or "", "|".join(x.flags)])
        P(f"\nBlind sample: {len(pick)} rows, seed {args.seed}; strata {Counter(k for k, _ in pick)}; courts {Counter(rows[i]['court'] for _, i in pick)}")

    if args.gap_sample:
        excl = set(Path(args.exclude_decisions).read_text().split()) if args.exclude_decisions else set()
        rnd = random.Random(args.seed)
        strata = [("former_act_inferred", law_gap.FORMER_ACT, False, 20), ("former_act_named", law_gap.FORMER_ACT, True, 10), ("regs_1978", law_gap.FORMER_REGS, None, 10),
                  ("quebec", law_gap.QUEBEC, None, 20), ("provincial", law_gap.PROVINCIAL, None, 20), ("securities", law_gap.SECURITIES, None, 20)]
        pick = []
        for name, group, certain, n in strata:
            pool = [i for i, x in gaps.items() if x.group == group and (certain is None or x.certain == certain) and str(rows[i]["decision_id"]) not in excl]
            pick += [(name, i) for i in rnd.sample(pool, min(n, len(pool)))]
        rnd.shuffle(pick)
        with open(f"{out}_gap_questions.csv", "w", newline="", encoding="utf-8") as fq, open(f"{out}_gap_answers.csv", "w", newline="", encoding="utf-8") as fa:
            wq, wa = csv.writer(fq), csv.writer(fa)
            wq.writerow(["item", "court", "words_in_decision", "shown_as_law", "notice_shown", "context_paragraph", "law_ok?", "note"])
            wa.writerow(["item", "decision_id", "paragraph", "start", "end", "stratum", "group", "named_in_row", "instrument_key", "law_note", "normalized"])
            for k, (name, i) in enumerate(pick, 1):
                r, g = rows[i], gaps[i]
                wq.writerow([k, r["court"], r["text"], g.group, g.notice, "", "", ""])
                wa.writerow([k, r["decision_id"], r.get("paragraph"), r.get("start"), r.get("end"), name, g.group, g.certain, r.get("instrument_key") or "", r.get("law_note") or "", r.get("normalized") or ""])
        P(f"\nGap sample: {len(pick)} rows, seed {args.seed}; strata {Counter(n for n, _ in pick)}")

    with open(f"{out}_rows.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["decision_id", "court", "paragraph", "start", "end", "tier", "link_status", "cause", "address", "flags", "range_end"])
        for r, t, x, e in zip(rows, tiers, results, ends):
            w.writerow([r["decision_id"], r["court"], r.get("paragraph"), r.get("start"), r.get("end"), t, x.status if x else "", x.cause if x and x.cause else "", x.address if x and x.address else "", "|".join(x.flags) if x else "", e])
    text = "\n".join(lines) + "\n"
    Path(f"{out}_summary.txt").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
