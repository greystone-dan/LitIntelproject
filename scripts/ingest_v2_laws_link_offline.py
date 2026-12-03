"""Offline quality run for law links: read statute rows, link each to the stored law text, count what links and why not.

Read only and offline: it reads a rows file (a .json or .json.gz list of rows with court, year, law_id, provision,
text, before, after), the Justice XML at the pinned commit (--xml-root, folder with eng/acts and eng/regulations), and
writes only the files named by --out-prefix. No database, no network, no model.

    python scripts/ingest_v2_laws_link_offline.py --rows ROWS.json.gz --xml-root FOLDER --out-prefix OUT/link_run
    # blind-read package: N rows picked by a fixed seed from the rows whose result is shown, never looked at before
    python scripts/ingest_v2_laws_link_offline.py --rows ROWS.json.gz --xml-root FOLDER --out-prefix OUT/link_run \\
        --blind-sample 160 --seed 20261202 --sample-sets DEV_open
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2 import constitution, law_link  # noqa: E402


def load_rows(path: str) -> list[dict]:
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def pct(a: int, b: int) -> str:
    return f"{100.0 * a / b:.1f}%" if b else "n/a"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", required=True)
    ap.add_argument("--xml-root", required=True)
    ap.add_argument("--out-prefix", required=True)
    ap.add_argument("--blind-sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--sample-sets", default="", help="comma list of row 'set' values the blind sample may use (default: all)")
    ap.add_argument("--exclude-ids", default="", help="file with row ids (one per line) the blind sample must not use")
    args = ap.parse_args()

    rows = load_rows(args.rows)
    store = law_link.LawStore(args.xml_root)
    # laws each decision names itself (rows whose law was not inferred), for the parent-twin check on inferred rows;
    # rows without a decision_id get no such check
    named: dict = defaultdict(set)
    for r in rows:
        if r.get("decision_id") is None or (r.get("result_rule") or r.get("rule")) in law_link.INFERRED_RULES or r.get("result") == "unresolved":
            continue
        law = r.get("law_id") or constitution.law_for_key(r.get("instrument_key"), r.get("provision"), r.get("text"))
        if law:
            named[r["decision_id"]].add(law)
    results = []
    for r in rows:
        res = law_link.link_row(
            r.get("law_id"), r.get("provision"), store, r.get("text"), r.get("result_rule") or r.get("rule"), named.get(r.get("decision_id"))
        )
        results.append((r, res))

    out = Path(args.out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(f"{out}_rows.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "court", "year", "set", "law_id", "provision", "status", "cause", "address", "flags", "row_status"])
        for r, res in results:
            w.writerow([r.get("id"), r.get("court"), r.get("year"), r.get("set"), r.get("law_id") or "", r.get("provision") or "",
                        res.status, res.cause or "", res.address or "", "|".join(res.flags), r.get("status") or ""])

    lines: list[str] = []
    P = lines.append
    P(f"law link offline run, link version {law_link.LAW_LINK_VERSION}, rows file {Path(args.rows).name}")
    P(f"rows {len(results)}; laws read {sum(1 for v in store._laws.values() if v is not None)}")
    inferred = [(r, x) for r, x in results if (r.get("result_rule") or r.get("rule")) in law_link.INFERRED_RULES]
    P(f"rows whose law was inferred (context:thread, context:habit; 0 means the rows file carries no rule and nothing can be dropped): {len(inferred)}; "
      f"dropped for an absent label: {sum(1 for _, x in inferred if x.cause == 'inferred_law_dropped' and 'inferred_parent_twin' not in x.flags)}; "
      f"dropped because another named law holds the full label: {sum(1 for _, x in inferred if 'inferred_parent_twin' in x.flags)}; "
      f"held out as parent only: {sum(1 for _, x in inferred if 'inferred_parent_only' in x.flags)}")
    both = [(r, x) for r, x in results if x.cause not in ("no_law",) and r.get("provision")]
    P("\nAll rows by outcome:")
    c = Counter((x.status, x.cause) for _, x in results)
    for (s, why), n in c.most_common():
        P(f"  {s:14} {why or '':24} {n:6}  {pct(n, len(results))}")
    named = [(r, x) for r, x in results if r.get("law_id") and r.get("provision")]
    P(f"\nRows with a law and a provision: {len(named)}")
    cc = Counter(x.status if x.status == 'linked' else (x.status + ':' + (x.cause or '')) for _, x in named)
    for k, n in cc.most_common():
        P(f"  {k:36} {n:6}  {pct(n, len(named))}")
    P(f"  flags: target_repealed {sum(1 for _, x in named if 'target_repealed' in x.flags)}, parent_fallback {sum(1 for _, x in named if 'parent_fallback' in x.flags)}")
    P("\nBy court (rows with a law and a provision):")
    for court in sorted({r.get("court") for r, _ in named}):
        sub = [(r, x) for r, x in named if r.get("court") == court]
        ok = sum(1 for _, x in sub if x.status in ("linked", "linked_parent"))
        P(f"  {court}: {len(sub)} rows, linked {ok} ({pct(ok, len(sub))})")
    P("\nBy row status from the extraction (sure rows should link almost always):")
    for st in sorted({r.get("status") for r, _ in named if r.get("status")}):
        sub = [(r, x) for r, x in named if r.get("status") == st]
        ok = sum(1 for _, x in sub if x.status in ("linked", "linked_parent"))
        P(f"  {st}: {len(sub)} rows, linked {ok} ({pct(ok, len(sub))})")
    P("\nBy law (top 25 by rows): rows, linked share, most common cause when not linked")
    by_law = defaultdict(list)
    for r, x in named:
        by_law[r["law_id"]].append(x)
    for law_id, xs in sorted(by_law.items(), key=lambda t: -len(t[1]))[:25]:
        ok = sum(1 for x in xs if x.status in ("linked", "linked_parent"))
        bad = Counter(x.cause for x in xs if x.status == "not_linked").most_common(1)
        P(f"  {law_id:28} {len(xs):5} rows  linked {pct(ok, len(xs)):>6}  {bad[0][0] + ' ' + str(bad[0][1]) if bad else ''}")
    P("\nNot linked, by law (top 15 laws by failures):")
    fails = Counter()
    for r, x in named:
        if x.status == "not_linked":
            fails[r["law_id"]] += 1
    for law_id, n in fails.most_common(15):
        causes = Counter(x.cause for x in by_law[law_id] if x.status == "not_linked")
        P(f"  {law_id:28} {n:5}  {dict(causes)}")
    P("\n20 random not-linked examples (seed %d), only from rows outside the blind-sample sets:" % args.seed)
    sealed = set(filter(None, args.sample_sets.split(",")))
    nl = [(r, x) for r, x in named if x.status == "not_linked" and r.get("set") not in sealed]  # never show rows the blind sample may use
    for r, x in random.Random(args.seed).sample(nl, min(20, len(nl))):
        P(f"  {x.cause:24} {r['law_id']} | {r['provision']} | {(r.get('text') or '')[:70]!r}")

    if args.blind_sample:
        allowed = set(filter(None, args.sample_sets.split(",")))
        excl = set(Path(args.exclude_ids).read_text().split()) if args.exclude_ids else set()
        pool = [(r, x) for r, x in named if (not allowed or r.get("set") in allowed) and str(r.get("id")) not in excl]
        rnd = random.Random(args.seed)
        strata = {
            "linked": [t for t in pool if t[1].status == "linked"],
            "linked_parent": [t for t in pool if t[1].status == "linked_parent"],
            "not_linked": [t for t in pool if t[1].status == "not_linked"],
        }
        n = args.blind_sample
        want = {"linked": round(n * 0.55), "linked_parent": round(n * 0.10)}
        want["not_linked"] = n - want["linked"] - want["linked_parent"]
        pick = []
        for k, items in strata.items():
            pick += [(k, r, x) for r, x in rnd.sample(items, min(want[k], len(items)))]
        rnd.shuffle(pick)
        P(f"\nBlind sample: {len(pick)} rows from {sorted(allowed) or 'all sets'}; strata {{{', '.join(f'{k}: {sum(1 for p in pick if p[0] == k)}' for k in strata)}}}")
        with open(f"{out}_blind_questions.csv", "w", newline="", encoding="utf-8") as fq, open(f"{out}_blind_answers.csv", "w", newline="", encoding="utf-8") as fa:
            wq, wa = csv.writer(fq), csv.writer(fa)
            wq.writerow(["item", "court", "year", "words_in_decision", "context_before", "context_after", "linked_law_id", "linked_law_title", "linked_provision", "linked_text_first_300", "link_status", "law_ok?", "provision_ok?", "note"])
            wa.writerow(["item", "decision_id", "row_start", "row_status_in_extraction", "link_status", "cause", "address", "flags"])
            for i, (k, r, x) in enumerate(pick, 1):
                law = store.get(r["law_id"])
                text = store.resolved_text(r["law_id"], x.address) if x.address else ""
                wq.writerow([i, r.get("court"), r.get("year"), r.get("text"), (r.get("before") or "")[-220:], (r.get("after") or "")[:220],
                             r["law_id"], law.title if law else "", x.address or "", text[:300], x.status, "", "", ""])
                wa.writerow([i, r.get("id"), r.get("start"), r.get("status"), x.status, x.cause or "", x.address or "", "|".join(x.flags)])

    text = "\n".join(lines) + "\n"
    Path(f"{out}_summary.txt").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
