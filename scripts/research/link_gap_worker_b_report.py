"""Compare the worker B port with the run's own output (rules_b.pkl) on the fixture decisions. Offline.

  python scripts/link_gap_worker_b_report.py --b-dir fx/B --decisions fx/fixture_decisions.jsonl.gz --out report.md

Inputs come only from the run on the PC (rules_b.pkl, lib.pkl, key2id.json, longtitles.json). The pickles are loaded because the run produced them;
never point this at other pickles. The fit of a label in the stored law needs the Justice XML, which is not in the fixture: the run's own
answers are replayed from its rows (law, provision -> fit); a fit asked for that the run never made is counted as "fit_not_in_run".
"""
import argparse, collections, gzip, json, pickle, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.ingest_v2 import statute_check as sc
from backend.ingest_v2.research import link_gap_worker_b as B

FIELDS = ("_rule", "_law", "_fit", "_reclass", "_why")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--b-dir", required=True)
    ap.add_argument("--decisions", required=True, help="jsonl.gz with id, full_text")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    bd = Path(a.b_dir)
    run_rows = pickle.load(open(bd / "rules_b.pkl", "rb"))
    lib = pickle.load(open(bd / "lib.pkl", "rb"))
    key2 = json.load(open(bd / "key2id.json"))
    longt = json.load(open(bd / "longtitles.json", encoding="utf-8"))
    texts = {}
    for line in gzip.open(a.decisions, "rt", encoding="utf-8"):
        d = json.loads(line)
        texts[str(d["id"])] = d["full_text"]
    # the run's fit answers
    table = {}
    for r in run_rows:
        if r.get("_law") and r.get("_fit"):
            table.setdefault((r["_law"], None if r.get("_provfix") else r.get("provision")), r["_fit"])
    miss = collections.Counter()

    def fit_fn(law_id, provision):
        v = table.get((law_id, provision))
        if v is None:
            miss["fit_not_in_run"] += 1
            return "absent"
        return v
    ix = sc.load_index()
    B.set_tables({k: {"t": v.get("t"), "tf": v.get("tf")} for k, v in ix.laws.items()}, longt, fit_fn, lib, key2, B.not_federal_titles(run_rows))
    by = collections.defaultdict(list)
    for r in run_rows:
        if str(r["decision_id"]) in texts:
            by[str(r["decision_id"])].append(r)
    diffs = []
    fam = collections.Counter()
    n = 0
    for d, rs in by.items():
        mine = [{k: v for k, v in r.items() if not k.startswith("_") or k == "_grp"} for r in rs]
        out = B.classify_decision(mine, texts[d])
        want = {(r["start"], r["end"], r.get("provision"), r["text"]): r for r in rs}
        for r in out:
            n += 1
            w = want[(r["start"], r["end"], r.get("provision"), r["text"])]
            got = tuple(r.get(f) for f in FIELDS)
            exp = tuple(w.get(f) for f in FIELDS)
            fam[(w.get("_rule") or "-", got == exp)] += 1
            if got != exp:
                diffs.append((d, r["start"], exp, got))
    L = [f"# Worker B port vs run, fixture ({len(by)} decisions, {n} rows)", "",
         f"Rows identical in _rule/_law/_fit/_reclass/_why: {n - len(diffs)}; different: {len(diffs)}; fits asked that the run never made: {miss['fit_not_in_run']}", "",
         "| run rule | same | different |", "|---|---|---|"]
    for rule in sorted({k[0] for k in fam}):
        L.append(f"| {rule} | {fam[(rule, True)]} | {fam[(rule, False)]} |")
    L += ["", "## Differences (first 40)", ""]
    for d, s, exp, got in diffs[:40]:
        L.append(f"- decision {d} at {s}: run {exp} / port {got}")
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:12]))


if __name__ == "__main__":
    main()
