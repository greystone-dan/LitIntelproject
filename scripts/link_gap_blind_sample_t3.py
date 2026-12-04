"""Draw the fresh blind-read sample for the link-gap T3 group ("one method, weaker"). Offline; writes files only.

  python scripts/link_gap_blind_sample_t3.py --run-dir D:/ilit_gap_2026-12-04 --decisions wide_cases.csv --out-dir OUT \
      --exclude "D:/ilit_gap_2026-12-04/**/sample_*.csv" --exclude "D:/ilit_gap_2026-12-04/**/answers_*.csv" \
      --exclude <T1/T2 fresh blind_questions.tsv> --exclude <T1/T2 blind_key_SEALED.tsv (opened)> --exclude "LAW_SHEET_*_ANSWERS_KEY.csv" \
      --exclude <N/sample_T3.csv> --exclude <N/answers_T3.csv> --exclude "JUDGE1/**/sample_*.csv" --exclude "JUDGE2/**/sample_*.csv" ...
  (the Reviewer's grade files have no decision_id column: list the files they came from instead)

Same rules as scripts/link_gap_blind_sample.py (Reviewer's conditions): rows come from the ported guards and tiers WITH the
reviewer findings on; holdout decisions only (decision_id % 10 in 6..9); decisions in any earlier sample are excluded; one draw
with the recorded seed; the key is sealed (post its sha256 before the questions go out); the Reviewer grades from the questions
file alone. Differences: tier T3 only, and the draw is stratified by rule family (STRATA below, fixed in advance) so that each
stratum is read on its own as well as the whole group. The row that decides the stratum is the first pick's rule.

Outputs in --out-dir: blind_questions.tsv, blind_key_SEALED.tsv (adds a stratum column), blind_manifest.md (seed, counts, hashes,
the pass rule). Nothing is written to the database.
"""
from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import link_gap_blind_sample as B  # noqa: E402

# Fixed before any T3 row is drawn. (name, rule-prefix tests, rows drawn). Order matters: first match wins; "other_*" catch the rest by worker letter.
STRATA = [
    ("C_B2t_named_twice", ("C:B2t",), 90),         # biggest T3 family, and the weakest on earlier reads (9 of 40 wrong)
    ("A_B3_onlyfit_thread", ("A:B3_onlyfit",), 60),
    ("B_title_constitution", ("B:B1", "B:B5"), 50),
    ("C_other", ("C:",), 60),
    ("A_other", ("A:",), 60),
    ("B_other", ("B:",), 40),
]
PASS_MAX_WRONG = 5      # of 360 (1.4%): 95% upper bound on the true wrong rate about 2.9%
STRATUM_STOP_AT = 3     # a stratum with this many wrong is dropped from any later store; the rest then needs a new fresh draw


def stratum_of(rule):
    for name, prefixes, _ in STRATA:
        if rule.startswith(prefixes):
            return name
    return STRATA[-1][0]


def draw(mine, excluded, seed, alloc=None):
    """mine: {key: (tier, law, picks)}; key=(decision, start, end, provision, group_index). Returns (items, counts); items is a
    shuffled list of (key, stratum). Pure function of its inputs and the seed."""
    rng = random.Random(seed)
    alloc = alloc or {n: c for n, _, c in STRATA}
    pool = {n: [] for n in alloc}
    for k in sorted(k for k, v in mine.items() if v[0] == "T3" and B.is_holdout(k[0]) and k[0] not in excluded):
        pool[stratum_of(mine[k][2][0][1])].append(k)
    items, counts = [], {}
    for n in alloc:
        pick = rng.sample(pool[n], min(alloc[n], len(pool[n])))
        items += [(k, n) for k in pick]
        counts[n] = {"candidates": len(pool[n]), "drawn": len(pick)}
    rng.shuffle(items)
    return items, counts


def main():
    import link_gap_guards_report as R
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("--seed", type=int, default=20261205)
    a = ap.parse_args()
    texts, picks, after, why, mine, ref, rd = R.run(a.run_dir, a.decisions, True, keep=("T3",))
    excl, files, skipped = B.excluded_decisions(a.exclude)
    items, counts = draw(mine, excl, a.seed)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    q, k_ = out / "blind_questions.tsv", out / "blind_key_SEALED.tsv"
    with open(q, "w", encoding="utf-8-sig", newline="") as fq, open(k_, "w", encoding="utf-8-sig", newline="") as fk:
        wq, wk = csv.writer(fq, delimiter="\t"), csv.writer(fk, delimiter="\t")
        wq.writerow(["item", "decision_id", "start", "end", "reference_text", "context"])
        wk.writerow(["item", "decision_id", "start", "end", "provision", "group_index", "law", "rules", "tier", "stratum"])
        for i, (k, st) in enumerate(items, 1):
            t = texts[k[0]]
            wq.writerow([i, k[0], k[1], k[2], t[k[1]:k[2]], t[max(0, k[1] - 1500):k[1]] + "[[" + t[k[1]:k[2]] + "]]" + t[k[2]:k[2] + 300]])
            wk.writerow([i, k[0], k[1], k[2], k[3], k[4], mine[k][1], ";".join(x[1] for x in mine[k][2]), "T3", st])
    L = ["# Link-gap T3 fresh blind read: manifest", "",
         f"Seed {a.seed}; {len(items)} rows, stratified. Rows scored (T3, with findings): {len(mine)}; excluded decisions (earlier samples): {len(excl)}.", ""]
    L += [f"- {n}: candidates {c['candidates']}, drawn {c['drawn']}" for n, c in counts.items()]
    L += ["", f"Pass rule (fixed before the draw): at most {PASS_MAX_WRONG} wrong in total (wrong law or wrong provision; a row the grader cannot decide counts as wrong "
          f"in the worst case). A stratum with {STRATUM_STOP_AT} or more wrong is dropped from any later store; storing the rest needs a new fresh draw.",
          "", "Report after grading must also give: the weighted wrong rate (each stratum's wrong rate times its candidate count) with its interval, because the strata are "
          "drawn at different rates; and the sentence that a passing stratum alone does not certify storage.",
          "", "Exclusion files (path, decisions read, sha256):"] + [f"- {f} {n} {h}" for f, n, h in files]
    L += ["", "Files matched by --exclude with NO decision_id column (their decisions are NOT excluded): " + (", ".join(skipped) if skipped else "none"),
          "", f"blind_questions.tsv sha256 {B.sha(q)}", f"blind_key_SEALED.tsv sha256 {B.sha(k_)}"]
    (out / "blind_manifest.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
