"""Sealed blind sample for the whole-decision guess, round 2: reads the variant picks written by
ingest_v2_laws_guess_offline.py and draws N rows of one variant by a fixed seed (40/30/30 FC/FCA/SCC). Offline, read only.

    python scripts/ingest_v2_laws_guess_sample.py --picks OUT/guess_variant_picks.jsonl.gz --xml-root FOLDER --out-prefix OUT/g2 \\
        --variant V_cited --n 80 --exclude-decisions FILE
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

from backend.ingest_v2 import law_link  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--picks", required=True)
    ap.add_argument("--xml-root", required=True)
    ap.add_argument("--out-prefix", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--n", type=int, default=80)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--exclude-decisions", default="")
    ap.add_argument("--rows", default="", help="export parts glob, to list the laws each decision names")
    args = ap.parse_args()
    excl = set(Path(args.exclude_decisions).read_text().split()) if args.exclude_decisions else set()
    picks = []
    with gzip.open(args.picks, "rt", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if d["variant"] == args.variant and str(d["row"]["decision_id"]) not in excl:
                picks.append(d)
    named = defaultdict(set)
    if args.rows:
        from scripts.ingest_v2_laws_link_coverage import read_rows
        want = {d["row"]["decision_id"] for d in picks}
        for r in read_rows(args.rows):
            if r["decision_id"] in want and r.get("result") in ("named", "defined") and r.get("law_id"):
                named[r["decision_id"]].add(r["law_id"])
    store = law_link.LawStore(args.xml_root)
    rnd = random.Random(args.seed)
    pick = []
    for court, sh in (("FC", 0.4), ("FCA", 0.3), ("SCC", 0.3)):
        pool = [d for d in picks if d["row"]["court"] == court]
        pick += rnd.sample(pool, min(round(args.n * sh), len(pool)))
    rnd.shuffle(pick)
    out = Path(args.out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(f"{out}_blind_questions.csv", "w", newline="", encoding="utf-8") as fq, open(f"{out}_blind_answers.csv", "w", newline="", encoding="utf-8") as fa:
        wq, wa = csv.writer(fq), csv.writer(fa)
        wq.writerow(["item", "court", "words_in_decision", "laws_named_in_decision", "guessed_law_id", "guessed_law_title", "guessed_provision", "guessed_text_first_300", "context_paragraph", "law_ok?", "provision_ok?", "note"])
        wa.writerow(["item", "decision_id", "paragraph", "start", "end", "extraction_rule", "provision", "variant", "address"])
        for k, d in enumerate(pick, 1):
            r, law_id = d["row"], d["law_id"]
            res = law_link.link_row(law_id, r["provision"], store, None)
            law = store.get(law_id)
            titles = "; ".join(f"{n} {store.get(n).title if store.get(n) else ''}" for n in sorted(named.get(r["decision_id"], ())))
            text = store.resolved_text(law_id, res.address) if res.address else ""
            wq.writerow([k, r["court"], r["text"], titles, law_id, law.title if law else "", res.address or "", text[:300], "", "", "", ""])
            wa.writerow([k, r["decision_id"], r.get("paragraph"), r.get("start"), r.get("end"), r.get("rule"), r["provision"], d["variant"], res.address or ""])
    print(f"{len(pick)} rows of {len(picks)} {args.variant}; courts {Counter(d['row']['court'] for d in pick)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
