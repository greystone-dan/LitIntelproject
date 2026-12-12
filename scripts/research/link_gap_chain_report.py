"""FIXTURE-ONLY chain check of the link-gap port: workers A, B, C (ported) -> merge stage (ported) -> guards and tiers (ported),
compared at each step with the run's own output (M/merged.pkl, N/final.jsonl.gz). Offline; writes one report file.

  python scripts/link_gap_chain_report.py --run-dir fx --decisions fx/fixture_decisions.jsonl.gz --reader-rows fx/fixture_reader_rows.jsonl.gz \
      --planned-rows fx/fixture_planned_rows.jsonl.gz --out chain.md

--run-dir (the fixture bundle from the PC) holds A/, B/, C/, M/, N/ files and constitution_labels.json. All pickles are the run's own.
Not a full-data check: worker B's fit answers are replayed from the run's rows, the loose library habit for A's U2 is missing,
and first.pkl/twin.pkl for C are the run's. Nothing here may be used to store anything.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import pickle
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
from backend.ingest_v2 import statute_check as sc  # noqa: E402
from backend.ingest_v2.research import link_gap_guards as G, link_gap_merge as MG, link_gap_worker_a as WA, link_gap_worker_b as WB, link_gap_worker_c as WC  # noqa: E402
import link_gap_worker_a_report as RA  # noqa: E402


def ld(p):
    return pickle.load(open(p, "rb"))


def worker_a(rd, texts, court, reader, planned):
    F = ld(rd / "A/fits.pkl")
    opt = {n: (ld(rd / f"A/{n}.pkl") if (rd / f"A/{n}.pkl").exists() else None) for n in ("ptext", "lh", "b9")}
    if opt["b9"] is None and (rd / "constitution_labels.json").exists():
        opt["b9"] = {k: set(v["body"]) for k, v in json.load(open(rd / "constitution_labels.json")).items()}
    WA.set_tables(F["fit"], F["titles"], ptext=opt["ptext"], b9=opt["b9"], acr=ld(rd / "A/tables_dev.pkl")["acr"], lh=opt["lh"])
    rows = RA.load_rows(reader, planned, set(texts))
    D = {did: WA.build_decision(rows[did], texts[did], court[did], did) for did in rows}
    picks = WA.worker_a_picks(D)
    tight = {}
    for did, d in D.items():
        WA.prep(d)
        for r in d["rows"]:
            if WA.is_target(r):
                t = WA.tight_law(d, r)
                if t:
                    tight[(did, r["start"], r["end"], r.get("provision"))] = t
    return picks, tight


def worker_b(rd, decs, texts):
    bd = rd / "B"
    run_rows = ld(bd / "rules_b.pkl")
    table = {}
    for r in run_rows:
        if r.get("_law") and r.get("_fit"):
            table.setdefault((r["_law"], None if r.get("_provfix") else r.get("provision")), r["_fit"])
    miss = collections.Counter()

    def fit_fn(law, prov):
        v = table.get((law, prov))
        if v is None:
            miss["fit_not_in_run"] += 1
            return "absent"
        return v
    ix = sc.load_index()
    WB.set_tables({k: {"t": v.get("t"), "tf": v.get("tf")} for k, v in ix.laws.items()}, json.load(open(bd / "longtitles.json", encoding="utf-8")),
                  fit_fn, ld(bd / "lib.pkl"), json.load(open(bd / "key2id.json")), WB.not_federal_titles(run_rows))
    by = collections.defaultdict(list)
    for r in run_rows:
        if str(r["decision_id"]) in {str(d) for d in decs}:
            by[str(r["decision_id"])].append({k: v for k, v in r.items() if not k.startswith("_") or k == "_grp"})
    out = []
    for d, rs in by.items():
        out += WB.classify_decision(rs, texts[int(d)])
    stored = [r for r in ld(bd / "stored_rules.pkl") if str(r["decision_id"]) in {str(x) for x in decs}]
    return out + stored, miss["fit_not_in_run"]


def worker_c(rd, decs):
    cd = rd / "C"
    refs = ld(cd / "refs_fixture_subset.pkl")
    texts = ld(cd / "texts_fixture_subset.pkl")
    lawidx, titles = ld(cd / "lawidx.pkl"), ld(cd / "titles.pkl")
    WC.set_tables(lawidx, titles, ld(cd / "annual.pkl"), ld(cd / "annual2.pkl"))
    ctx = WC.make_ctx(refs, texts, lawidx, ld(cd / "defs.pkl"), ld(cd / "mentions.pkl"), titles, first=ld(cd / "first.pkl"), twin=ld(cd / "twin.pkl"))
    merged, _ = WC.run_all(ctx)
    keep = {r["rule"] for r in (json.loads(l) for l in gzip.open(cd / "links_C.jsonl.gz", "rt", encoding="utf-8"))}
    return WC.c_links_input(merged, refs, keep) if hasattr(WC, "c_links_input") else MG.c_links({k: v for k, v in merged.items() if k[0] in decs}, refs, keep)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--reader-rows", required=True)
    ap.add_argument("--planned-rows", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--a-from-run", action="store_true", help="use the run's own A/picks_all.jsonl.gz instead of the ported worker A (isolates B, C, merge, guards and tiers from A's missing loose library habit)")
    a = ap.parse_args()
    rd = Path(a.run_dir)
    texts, court = RA.load_decisions(a.decisions)
    decs = set(texts)
    P = MG.planned_cnd(r for r in RA._lines(a.planned_rows) if int(r["source_case_id"]) in decs)
    pa, tight = worker_a(rd, texts, court, a.reader_rows, a.planned_rows)
    if a.a_from_run:
        pa = [r for r in RA._lines(str(rd / "A/picks_all.jsonl.gz")) if r["decision_id"] in decs]
    pb, bmiss = worker_b(rd, decs, texts)
    pc = worker_c(rd, decs)
    picks, miss = MG.merge_picks(P, pa, pb, pc)
    M = ld(rd / "M/merged.pkl")
    ref_p = {k: v for k, v in M["picks"].items() if k[0] in decs}
    Tref = {k: v for k, v in ld(rd / "M/tight.pkl").items() if k[0] in decs}
    # merged picks
    same = sum(1 for k in picks if ref_p.get(k) == picks[k])
    only_m = [k for k in picks if k not in ref_p]
    only_r = [k for k in ref_p if k not in picks]
    diff = [k for k in picks if k in ref_p and ref_p[k] != picks[k]]
    # guards + tiers on the ported picks
    G.set_tables(ld(rd / "C/titles.pkl"), ld(rd / "A/acr.pkl"))
    after, why = G.run_guards(texts, picks, apply_findings=False)
    tiers = {k: G.tier_of(v, tight.get(k[:4])) for k, v in after.items()}
    mine = {k: (tiers[k], G.nid(v[0][2])) for k, v in after.items() if tiers[k] in ("T1", "T2")}
    ref = {}
    for line in gzip.open(rd / "N/final.jsonl.gz", "rt", encoding="utf-8"):
        r = json.loads(line)
        if r["decision_id"] in decs and r["tier"] in ("T1", "T2"):
            ref[(r["decision_id"], r["start"], r["end"], r["provision"], r["group_index"])] = (r["tier"], G.nid(r["law"]))
    tc, rc = collections.Counter(t for t, _ in mine.values()), collections.Counter(t for t, _ in ref.values())
    L = ["# Link-gap chain A+B+C -> merge -> guards -> tiers: FIXTURE ONLY" + (" (worker A picks taken from the run)" if a.a_from_run else " (worker A ported)"), "",
         f"Decisions {len(decs)}; planned could_not_determine rows {len(P)}. Faithful guards (findings 27-29 off) so the numbers compare with the run.", "",
         "## Step 1: ported worker picks -> merged picks vs the run's M/merged.pkl",
         f"- Picks from the port: A {len(pa)}, B rows with a law {sum(1 for r in pb if r.get('_law') and r.get('_rule'))}, C {len(pc)}; picks that matched no planned row: {miss}",
         f"- Merged rows: port {len(picks)}, run {len(ref_p)}; identical lists {same}; only in port {len(only_m)}; only in run {len(only_r)}; same row, different list {len(diff)}",
         f"- Tight thread: port {len(tight)}, run {len(Tref)}; identical {sum(1 for k in tight if Tref.get(k) == tight[k])}; only port {sum(1 for k in tight if k not in Tref)}; only run {sum(1 for k in Tref if k not in tight)}",
         f"- B fit answers asked that the run never made: {bmiss}", "",
         "## Step 2: guards and tiers on the ported merged picks vs the run's final.jsonl.gz",
         f"- Port T1 {tc['T1']}, T2 {tc['T2']}; run T1 {rc['T1']}, T2 {rc['T2']}",
         f"- Only in port {sum(1 for k in mine if k not in ref)}; only in run {sum(1 for k in ref if k not in mine)}; same row different law {sum(1 for k in mine if k in ref and mine[k][1] != ref[k][1])}; different tier {sum(1 for k in mine if k in ref and mine[k][0] != ref[k][0])}", ""]
    fam = collections.Counter()
    for k in only_r:
        for w, ru, law, fit in ref_p[k]:
            fam[ru.split("_")[0]] += 1
    L.append("## Merged rows only in the run, by rule family")
    L += [f"- {f}: {n}" for f, n in fam.most_common(15)]
    for k in only_r[:15]:
        L.append(f"  - {k} run {ref_p[k]}")
    for k in only_m[:10]:
        L.append(f"  - ONLY IN PORT {k} {picks[k]}")
    for k in diff[:10]:
        L.append(f"  - DIFF {k} run {ref_p[k]} / port {picks[k]}")
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:22]))


if __name__ == "__main__":
    main()
