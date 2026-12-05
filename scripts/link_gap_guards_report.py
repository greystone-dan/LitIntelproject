"""Offline dry run of the link-gap guards and tiers (T1/T2) over the overnight run's picks. Only reads local files
and writes one report file.

  python scripts/link_gap_guards_report.py --run-dir D:/ilit_gap_2026-12-04 --decisions fixture_decisions.jsonl.gz \
      --out link_gap_dry_run.md [--grades-dir DIR] [--no-findings]

--decisions: a .jsonl.gz of {id, full_text} (the fixture) or the wide_cases.csv export (id, court, citation, date,
language, full_text). --run-dir holds M/merged.pkl, M/tight.pkl, C/titles.pkl, A/acr.pkl, N/final.jsonl.gz (and
N/answers_T1.csv, N/answers_T2.csv for the Reviewer grades). The pickles come from the run: load only that run's files.
Only decisions that have text are scored; rows are compared by (decision, start, end, provision, group_index).
"""
from __future__ import annotations

import argparse
import collections
import csv
import gzip
import json
import pickle
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.ingest_v2 import link_gap_guards as G  # noqa: E402


def load_texts(path):
    texts = {}
    if str(path).endswith(".csv"):
        csv.field_size_limit(2**31 - 1)
        with open(path, encoding="utf-8", newline="") as fh:
            rd = csv.reader(fh)
            next(rd)
            for rec in rd:
                texts[int(rec[0])] = rec[5]
    else:
        for line in gzip.open(path, "rt", encoding="utf-8"):
            r = json.loads(line)
            texts[int(r["id"])] = r["full_text"]
    return texts


def key_of(r):
    return (r["decision_id"], r["start"], r["end"], r["provision"], r["group_index"])


def run(run_dir, decisions, findings, grades_dir=None, keep=("T1", "T2")):
    rd = Path(run_dir)
    G.set_tables(pickle.load(open(rd / "C/titles.pkl", "rb")), pickle.load(open(rd / "A/acr.pkl", "rb")))
    texts = load_texts(decisions)
    merged = pickle.load(open(rd / "M/merged.pkl", "rb"))
    tight = pickle.load(open(rd / "M/tight.pkl", "rb"))
    picks = {k: v for k, v in merged["picks"].items() if k[0] in texts}
    after, why = G.run_guards(texts, picks, apply_findings=findings)
    tiers = {k: G.tier_of(v, tight.get(k[:4])) for k, v in after.items()}
    mine = {k: (tiers[k], G.nid(v[0][2]), v) for k, v in after.items() if tiers[k] in keep}
    ref = {}
    for line in gzip.open(rd / "N/final.jsonl.gz", "rt", encoding="utf-8"):
        r = json.loads(line)
        if r["decision_id"] in texts and r["tier"] in ("T1", "T2"):
            ref[key_of(r)] = (r["tier"], G.nid(r["law"]), r["rules"])
    return texts, picks, after, why, mine, ref, rd


def report(texts, picks, after, why, mine, ref, rd, findings, grades_dir):
    o = []
    p = o.append
    p(f"# Link-gap guards and tiers: dry run ({'with' if findings else 'WITHOUT'} the reviewer findings)\n")
    p(f"Decisions with text: {len(texts)}. Candidate rows from the workers on them: {len(picks)}. Offline; nothing stored.\n")
    p("## Counts (checked by this run)")
    tc = collections.Counter(t for t, _, _ in mine.values())
    rc = collections.Counter(t for t, _, _ in ref.values())
    p(f"- Port T1 {tc['T1']}, T2 {tc['T2']}.  The run's final.jsonl.gz on the same decisions: T1 {rc['T1']}, T2 {rc['T2']}.")
    only_p = sorted(k for k in mine if k not in ref)
    only_f = sorted(k for k in ref if k not in mine)
    dl = [k for k in mine if k in ref and mine[k][1] != ref[k][1]]
    dt = [k for k in mine if k in ref and mine[k][0] != ref[k][0]]
    p(f"- Difference from the run: only in port {len(only_p)}, only in final {len(only_f)}, same row different law {len(dl)}, "
      f"same row different tier {len(dt)}.\n")
    removed = collections.Counter()
    for k in only_f:
        w = why.get(k)
        for x in ref[k][2]:
            removed[(G.fam(x), tuple(w[0]) if w else ("none",))] += 1
    p("## Rows the run output that the port does not, by rule family and guard")
    for (f, g), n in sorted(removed.items()):
        p(f"- {f}  guard {','.join(map(str, g))}: {n}")
    for k in only_f[:20]:
        p(f"  - {k} run: {ref[k][1]} {ref[k][2]} | guards {why.get(k, ([],))[0]}")
    for k in only_p[:20]:
        p(f"  - ONLY IN PORT {k} {mine[k][0]} {mine[k][1]}")
    p("\n## Rows per rule family (port)")
    fc = collections.Counter(G.fam(x[1]) for t, _, v in mine.values() for x in v[:1])
    for f, n in fc.most_common():
        p(f"- {f}: {n}")
    p("\n## 20 largest laws (port)")
    lc = collections.Counter(l for _, l, _ in mine.values())
    for l, n in lc.most_common(20):
        p(f"- {l}: {n}")
    p("\n## 20 random rows (seed 20261204)")
    random.seed(20261204)
    ks = sorted(mine)
    for k in random.sample(ks, min(20, len(ks))):
        t = texts[k[0]]
        p(f"- {k} {mine[k][0]} {mine[k][1]} rules {[x[1] for x in mine[k][2]]}\n  ...{t[max(0, k[1]-150):k[1]]!r} [[{t[k[1]:k[2]]!r}]] {t[k[2]:k[2]+60]!r}")
    p("\n## Min and max rows")
    for lab, fn in (("shortest reference text", lambda k: k[2] - k[1]), ("longest reference text", lambda k: -(k[2] - k[1])),
                    ("lowest decision id", lambda k: k[0]), ("highest decision id", lambda k: -k[0])):
        k = min(ks, key=fn)
        t = texts[k[0]]
        p(f"- {lab}: {k} {mine[k][0]} {mine[k][1]} [[{t[k[1]:k[2]]!r}]]")
    if grades_dir:
        p("\n## Reviewer-graded rows (known answers)")
        import csv as _csv

        for tn in ("T1", "T2"):
            ans = list(_csv.DictReader(open(rd / f"N/answers_{tn}.csv", encoding="utf-8-sig")))
            rv = {r["item"]: r["my_law"] for r in _csv.DictReader(open(Path(grades_dir) / f"REVIEWER_{tn}_GRADES_blind.tsv"), delimiter="\t")}
            out = collections.Counter()
            for a in ans:
                gi = a["group_index"]
                k = (int(a["decision_id"]), int(a["start"]), int(a["end"]), a["provision"] or None, int(gi) if gi not in ("", "None") else None)
                if k[0] not in texts:
                    out["decision not in fixture"] += 1
                    continue
                r = rv[a["item"]]
                agrees = G.same(a["law"], r.rstrip("?")) or r.endswith("?")
                out[("run law agrees with Reviewer" if agrees else "run law WRONG per Reviewer", "port outputs" if k in mine else "port drops")] += 1
            p(f"- {tn}: {dict(out)}")
    return "\n".join(o) + "\n"


def year_sweep_report(texts, picks, try_years=None):
    sw = G.year_sweep(texts, picks, try_years)
    lines = ["\n## Rows that depend on each hand-listed enactment year (guard 8 cues; picks of that law only)",
             "Columns: picks of the law; removed by any guard with the run's year; with the fixed year; with no year;",
             "picks whose kept/removed result differs between run year and fixed year; between run year and no year.\n",
             "| law | run year | fixed year | picks | removed run | removed fixed | removed no-year | changed run vs fixed | changed run vs no-year |",
             "|---|---|---|---|---|---|---|---|---|"]
    for law in sorted(G.YEAR_RUN):
        o = sw.get(law)
        if not o:
            lines.append(f"| {law} | {G.YEAR_RUN[law]} | {G.YEAR_FIXES.get(law, '-')} | 0 | | | | | |")
            continue
        lines.append(f"| {law} | {G.YEAR_RUN[law]} | {G.YEAR_FIXES.get(law, '-')} | {o['picks']} | {o['removed_run']} | "
                     f"{o['removed_fixed'] if o['removed_fixed'] is not None else '-'} | {o['removed_noyear']} | "
                     f"{o['changed_run_vs_fixed'] if o['changed_run_vs_fixed'] is not None else '-'} | {o['changed_run_vs_noyear']} |")
    for law in sorted(try_years or {}):
        for y, t in sorted(((sw.get(law) or {}).get("try") or {}).items()):
            lines.append(f"\nTried year for {law}: {y}: picks of the law removed {t['removed']}; picks whose result differs from the run year {G.YEAR_RUN[law]}: {t['changed_run_vs_try']}.")
    lines.append("\nExamples (up to 5 per law where the setting changes the result):")
    for law in sorted(sw):
        for k, rule, res in sw[law]["examples"]:
            lines.append(f"- {law} {k} {rule} {res}")
    return "\n".join(lines) + "\n"


def overlay_records(mine):
    """mine: key -> (tier, law, picks) as run() gives it -> the overlay lines the statute-run writer reads (T1 and T2 only)."""
    out = []
    for k in sorted(mine, key=lambda k: (k[0], k[1], k[2], str(k[3]), -1 if k[4] is None else k[4])):
        tier, law, v = mine[k]
        out.append({"decision_id": k[0], "start": k[1], "end": k[2], "provision": k[3], "group_index": k[4], "tier": tier, "law": law,
                    "rules": sorted({x[1] for x in v}), "workers": sorted({x[0] for x in v})})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--grades-dir")
    ap.add_argument("--overlay-out", help="also write the T1/T2 picks as jsonl.gz for scripts/ingest_v2_statute_write.py --overlay")
    ap.add_argument("--no-findings", action="store_true")
    ap.add_argument("--year-sweep", action="store_true", help="append, per hand-listed law, how many picks depend on its year")
    ap.add_argument("--year-try", action="append", default=[], metavar="LAW=Y1,Y2", help="with --year-sweep: also count the picks that change if LAW's year were Y (e.g. acts/E-15=1915,1953)")
    a = ap.parse_args()
    try_years = {x.split("=")[0]: [int(y) for y in x.split("=")[1].split(",")] for x in a.year_try}
    f = not a.no_findings
    texts, picks, after, why, mine, ref, rd = run(a.run_dir, a.decisions, f, a.grades_dir)
    text = report(texts, picks, after, why, mine, ref, rd, f, a.grades_dir)
    if a.year_sweep:
        text += year_sweep_report(texts, picks, try_years)
    Path(a.out).write_text(text, encoding="utf-8")
    print("wrote", a.out)
    if a.overlay_out:
        recs = overlay_records(mine)
        with gzip.open(a.overlay_out, "wt", encoding="utf-8") as fh:
            for r in recs:
                fh.write(json.dumps(r, sort_keys=True) + "\n")
        print("wrote", a.overlay_out, len(recs), "picks")


if __name__ == "__main__":
    main()
