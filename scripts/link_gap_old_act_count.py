"""Count T1/T2 rows that could be the "old Act matched to its successor" kind of error (blind-read item 245: the Unemployment Insurance Act
read as the Employment Insurance Act). Offline, read-only; writes one report. Same inputs as scripts/link_gap_guards_report.py.

  python scripts/link_gap_old_act_count.py --run-dir D:/ilit_gap_2026-12-04 --decisions wide_cases.csv --out old_act_count.md

For each successor law below, among the port's T1/T2 rows (reviewer findings on) that pick it, counts the rows by how close the old Act's title is:
  (a) the decision text names the old Act anywhere; (b) within 3,000 characters before the row; (c) within 400 characters of the row
  (the window guard 8 looks at). Lists 20 random (b) rows per law for reading. This is a count of exposure (rows that COULD be this error),
  not of errors. It does not change any pick.
"""
from __future__ import annotations

import argparse
import collections
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from backend.ingest_v2 import link_gap_guards as G  # noqa: E402

# successor law -> regex for the repealed Act it replaced (titles as printed)
OLD = {
    "acts/E-5.6": r"Unemployment\s+Insurance\s+Act|Loi\s+sur\s+l['’]assurance[- ]ch[oô]mage",
    "acts/P-33.3": r"Public\s+Service\s+Staff\s+Relations\s+Act|Loi\s+sur\s+les\s+relations\s+de\s+travail\s+dans\s+la\s+fonction\s+publique\b(?!\s*,\s*L\.C\.\s*2003)",
    "acts/I-2.5": r"(?:former|old|previous)\s+Immigration\s+Act|Immigration\s+Act,?\s+R\.?S\.?C\.?,?\s+1985,?\s+c\.?\s+I-2\b",
    "acts/C-29": r"Canadian\s+Citizenship\s+Act,?\s+R\.?S\.?C\.?,?\s+19(?:52|70)",
}
REPEAL = re.compile(r"repealed|replaced|abrog|remplac", re.I)


def main():
    import link_gap_guards_report as R
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    texts, picks, after, why, mine, ref, rd = R.run(a.run_dir, a.decisions, True)
    cnt = collections.defaultdict(collections.Counter)
    rows = collections.defaultdict(list)
    cue_rows = []  # every row with a repealed/replaced cue or inside guard 8's window, listed in full
    for k, (tier, law, v) in mine.items():
        pat = OLD.get(law)
        if not pat:
            continue
        t = texts[k[0]]
        cnt[law]["rows"] += 1
        m = list(re.finditer(pat, t, re.I))
        if not m:
            continue
        cnt[law]["a_named_in_decision"] += 1
        near = [x for x in m if k[1] - 3000 <= x.start() < k[1]]
        if near:
            cnt[law]["b_within_3000_before"] += 1
            rows[law].append((k, tier, v[0][1], bool(REPEAL.search(t[max(0, near[-1].start() - 200):near[-1].end() + 200]))))
            in_win = any(k[1] - 400 <= x.start() < k[2] + 110 for x in m)
            if in_win:
                cnt[law]["c_within_guard8_window"] += 1
            if in_win or rows[law][-1][3]:
                cue_rows.append((law, k, tier, v[0][1], rows[law][-1][3], in_win))
            if rows[law][-1][3]:
                cnt[law]["b_with_repealed_or_replaced_cue"] += 1
    L = ["# Old Act matched to its successor: exposure count (T1/T2 rows, findings on)", "",
         f"Decisions with text: {len(texts)}; T1/T2 rows: {len(mine)}. Counts are rows that COULD be this error, not errors.", "",
         "| successor law | T1/T2 rows | old Act named in decision | within 3,000 chars before | of those with repealed/replaced cue | within guard 8's 400-char window |", "|---|---|---|---|---|---|"]
    for law in OLD:
        c = cnt[law]
        L.append(f"| {law} | {c['rows']} | {c['a_named_in_decision']} | {c['b_within_3000_before']} | {c['b_with_repealed_or_replaced_cue']} | {c['c_within_guard8_window']} |")
    random.seed(20261204)
    L += ["", "## 20 random rows per law from the 3,000-char group (seed 20261204)"]
    for law in OLD:
        rs = sorted(rows[law])
        for k, tier, rule, rep in random.sample(rs, min(20, len(rs))):
            t = texts[k[0]]
            L.append(f"- {law} {k} {tier} {rule} repealed-cue={rep}\n  ...{t[max(0, k[1]-200):k[1]]!r} [[{t[k[1]:k[2]]!r}]] {t[k[2]:k[2]+80]!r}")
    L += ["", "## ALL rows with a repealed/replaced cue or inside guard 8's window (every one, not a sample)"]
    for law, k, tier, rule, rep, win in sorted(cue_rows):
        t = texts[k[0]]
        L.append(f"- {law} {k} {tier} {rule} repealed-cue={rep} in-guard8-window={win}\n  ...{t[max(0, k[1]-600):k[1]]!r} [[{t[k[1]:k[2]]!r}]] {t[k[2]:k[2]+120]!r}")
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:12]))


if __name__ == "__main__":
    main()
