"""Draw the fresh blind-read sample for the link-gap T1/T2 output (Reviewer's gate). Offline; writes files only.

  python scripts/link_gap_blind_sample.py --run-dir D:/ilit_gap_2026-12-04 --decisions wide_cases.csv --out-dir OUT \
      --exclude "D:/ilit_gap_2026-12-04/**/sample_*.csv" --exclude "D:/ilit_gap_2026-12-04/**/answers_*.csv" --exclude REVIEWER_T1_GRADES_blind.tsv ...

Rows come from the ported guards and tiers WITH the reviewer findings on (same call as scripts/link_gap_guards_report.py), restricted to
holdout decisions (decision_id % 10 in 6..9) that appear in no earlier sample (--exclude: any csv/tsv with a decision_id column; the
sheet answer keys have it too). Main draw: N rows of T1 and N rows of T2 (default 120 each), random with the recorded seed. Extra draw: M rows
(default 30) of each tier from the smallest rule families, not counted in the pass mark. Items are shuffled across both tiers.

Outputs in --out-dir:
  blind_questions.tsv   item, decision_id, start, end, reference_text, context   (no run answer, no tier, no rule)
  blind_key_SEALED.tsv  item, decision_id, start, end, provision, group_index, law, rules, tier, draw, topic_words   (post its sha256 first, open after grading)
  blind_manifest.md     seed, candidate counts, exclusions with their sha256, hashes of the two files
The sha256 values are printed at the end.
"""
from __future__ import annotations

import argparse
import collections
import csv
import glob
import hashlib
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from backend.ingest_v2.research import link_gap_guards as G  # noqa: E402


def is_holdout(did):
    return did % 10 in (6, 7, 8, 9)


def draw(mine, excluded, seed, n=120, small_n=30, small_families=6):
    """mine: {key: (tier, law, picks)}, key=(decision, start, end, provision, group_index). Returns (items, counts); items is a list of
    (key, tier, draw_name) in shuffled order. Pure function of its inputs and the seed."""
    rng = random.Random(seed)
    cand = {t: sorted(k for k, v in mine.items() if v[0] == t and is_holdout(k[0]) and k[0] not in excluded) for t in ("T1", "T2")}
    items, counts = [], {}
    for t in ("T1", "T2"):
        main = rng.sample(cand[t], min(n, len(cand[t])))
        taken = set(main)
        items += [(k, t, "main") for k in main]
        fam_rows = collections.defaultdict(list)
        for k in cand[t]:
            if k not in taken:
                fam_rows[G.fam(mine[k][2][0][1].split(":", 1)[-1])].append(k)
        small = sorted(fam_rows, key=lambda f: (len(fam_rows[f]), f))[:small_families]
        extra = []
        pools = {f: rng.sample(fam_rows[f], len(fam_rows[f])) for f in small}
        while len(extra) < small_n and any(pools.values()):
            for f in small:
                if pools[f] and len(extra) < small_n:
                    extra.append(pools[f].pop())
        items += [(k, t, "small_family") for k in extra]
        counts[t] = {"candidates": len(cand[t]), "main": len(main), "small_families": small, "small": len(extra)}
    rng.shuffle(items)
    return items, counts


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def excluded_decisions(patterns):
    ids, files, skipped = set(), [], []
    for pat in patterns:
        for f in sorted(glob.glob(pat, recursive=True)):
            delim = "\t" if f.endswith(".tsv") else ","
            with open(f, encoding="utf-8-sig", newline="") as fh:
                rd = csv.DictReader(fh, delimiter=delim)
                if not rd.fieldnames or "decision_id" not in rd.fieldnames:
                    skipped.append(f)
                    continue
                n = 0
                for r in rd:
                    try:
                        ids.add(int(r["decision_id"]))
                        n += 1
                    except ValueError:
                        pass
            files.append((f, n, sha(f)))
    return ids, files, skipped


def main():
    import link_gap_guards_report as R
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("--seed", type=int, default=20261204)
    ap.add_argument("--n", type=int, default=120)
    ap.add_argument("--small-n", type=int, default=30)
    a = ap.parse_args()
    texts, picks, after, why, mine, ref, rd = R.run(a.run_dir, a.decisions, True)
    excl, files, skipped = excluded_decisions(a.exclude)
    items, counts = draw(mine, excl, a.seed, a.n, a.small_n)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    q, k_ = out / "blind_questions.tsv", out / "blind_key_SEALED.tsv"
    with open(q, "w", encoding="utf-8-sig", newline="") as fq, open(k_, "w", encoding="utf-8-sig", newline="") as fk:
        wq, wk = csv.writer(fq, delimiter="\t"), csv.writer(fk, delimiter="\t")
        wq.writerow(["item", "decision_id", "start", "end", "reference_text", "context"])
        wk.writerow(["item", "decision_id", "start", "end", "provision", "group_index", "law", "rules", "tier", "draw", "topic_words"])
        for i, (k, tier, name) in enumerate(items, 1):
            t = texts[k[0]]
            wq.writerow([i, k[0], k[1], k[2], t[k[1]:k[2]], t[max(0, k[1] - 1500):k[1]] + "[[" + t[k[1]:k[2]] + "]]" + t[k[2]:k[2] + 300]])
            rules = [x[1] for x in mine[k][2]]
            wk.writerow([i, k[0], k[1], k[2], k[3], k[4], mine[k][1], ";".join(rules), tier, name, any("topic_words" in x for x in rules)])
    m = out / "blind_manifest.md"
    L = ["# Link-gap fresh blind read: manifest", "", f"Seed {a.seed}; main draw {a.n} per tier; small-family draw {a.small_n} per tier (not counted in the pass mark).",
         f"Rows scored (T1/T2, with findings): {len(mine)}; excluded decisions (in an earlier sample): {len(excl)}.", ""]
    for t, c in counts.items():
        L.append(f"- {t}: candidates {c['candidates']}, main {c['main']}, small-family rows {c['small']} from families {c['small_families']}")
    L += ["", "Exclusion files (path, decisions read, sha256):"] + [f"- {f} {n} {h}" for f, n, h in files]
    L += ["", "Files matched by --exclude that have NO decision_id column and so could not be read (their decisions are NOT excluded): " + (", ".join(skipped) if skipped else "none")]
    L += ["", f"blind_questions.tsv sha256 {sha(q)}", f"blind_key_SEALED.tsv sha256 {sha(k_)}"]
    m.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
