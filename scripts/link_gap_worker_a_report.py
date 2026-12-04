"""Offline check of the ported link-gap worker A rules against the overnight run's own output.

  python scripts/link_gap_worker_a_report.py --run-dir D:/ilit_gap_2026-12-04 --decisions DECISIONS \
      --reader-rows ROWS_OR_GLOB --planned-rows PLANNED_OR_GLOB --out report.md

Inputs are files only; nothing is written except the report. --decisions: .jsonl.gz of {id, court, full_text} (the
fixture) or wide_cases.csv. --reader-rows / --planned-rows: .jsonl.gz files (a glob is allowed) in the shape of the
fixture's fixture_reader_rows / fixture_planned_rows (the reader export and planned_refs.jsonl.gz have the same
fields). --run-dir needs A/fits.pkl, A/tables_dev.pkl, A/picks_all.jsonl.gz; optional A/ptext.pkl (topic words),
A/lh.pkl (loose habit) and A/b9.pkl or constitution_labels.json (Charter and Constitution provision labels): without them the rules that need
them (CH1, CO1, TP1-3, G5, U2) cannot fire and are reported as missing, not as errors.
The pickles are the run's own files from Daniel's PC: never point this at pickles from anywhere else.
"""
from __future__ import annotations

import argparse
import collections
import csv
import glob
import gzip
import json
import pickle
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.ingest_v2 import link_gap_worker_a as W  # noqa: E402


def _int(x):
    return None if x in (None, "None", "") else int(x)


def _none(x):
    return None if x in (None, "None", "") else x


def _json(x):
    if isinstance(x, str):
        try:
            return json.loads(x)
        except ValueError:
            return []
    return x or []


def _lines(pattern):
    for f in sorted(glob.glob(pattern)):
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            for line in fh:
                yield json.loads(line)


def load_decisions(path):
    texts, court = {}, {}
    if str(path).endswith(".csv"):
        csv.field_size_limit(2**31 - 1)
        with open(path, encoding="utf-8", newline="") as fh:
            rd = csv.reader(fh)
            next(rd)
            for rec in rd:
                texts[int(rec[0])] = rec[5]
                court[int(rec[0])] = rec[1]
    else:
        for r in _lines(str(path)):
            texts[int(r["id"])] = r["full_text"]
            court[int(r["id"])] = r["court"]
    return texts, court


def load_rows(reader_glob, planned_glob, want):
    planned = {}
    for p in _lines(planned_glob):
        did = int(p["source_case_id"])
        if did in want:
            planned[(did, int(p["offset_start"]), int(p["offset_end"]), _none(p["pinpoint"]), _int(p["group_index"]))] = p
    rows = collections.defaultdict(list)
    for r in _lines(reader_glob):
        did = int(r["decision_id"])
        if did not in want:
            continue
        row = {"decision_id": did, "start": int(r["start"]), "end": int(r["end"]), "text": r["text"], "result": r["result"],
               "rule": r["rule"], "law_id": _none(r["law_id"]), "instrument_key": _none(r["instrument_key"]),
               "normalized": _none(r["normalized"]), "provision": _none(r["provision"]), "flags": _json(r["flags"]),
               "paragraph": _int(r["paragraph"]), "group_index": _int(r["group_index"]), "law_note": _none(r["law_note"]),
               "status": r["status"]}
        p = planned.get((did, row["start"], row["end"], row["provision"], row["group_index"]))
        row["reason"] = p["reason_code"] if p and p["link_status"] == "could_not_determine" and _none(p["reason_code"]) else None
        rows[did].append(row)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--reader-rows", required=True)
    ap.add_argument("--planned-rows", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--build-lh", action="store_true", help="build the loose library habit from the decisions given (DEV: decision id %% 10 < 6); the run built it from ALL dev decisions, so use this only with the full rows")
    a = ap.parse_args()
    rd = Path(a.run_dir)
    F = pickle.load(open(rd / "A/fits.pkl", "rb"))
    opt = {n: (pickle.load(open(rd / f"A/{n}.pkl", "rb")) if (rd / f"A/{n}.pkl").exists() else None) for n in ("ptext", "lh", "b9")}
    if opt["b9"] is None and (rd / "constitution_labels.json").exists():   # {law id: {"body": [labels], ...}}
        opt["b9"] = {k: set(v["body"]) for k, v in json.load(open(rd / "constitution_labels.json")).items()}
    acr = pickle.load(open(rd / "A/tables_dev.pkl", "rb"))["acr"]
    W.set_tables(F["fit"], F["titles"], ptext=opt["ptext"], b9=opt["b9"], acr=acr, lh=opt["lh"])
    texts, court = load_decisions(a.decisions)
    rows = load_rows(a.reader_rows, a.planned_rows, set(texts))
    D = {did: W.build_decision(rows[did], texts[did], court[did], did) for did in rows}
    if a.build_lh:
        dev = {did: d for did, d in D.items() if did % 10 < 6}
        for d in dev.values():
            W.prep(d)
        W.build_lh(dev)
        opt["lh"] = "built from the decisions given"
    picks = W.worker_a_picks(D)
    ref = [r for r in _lines(str(rd / "A/picks_all.jsonl.gz")) if r["decision_id"] in D]

    def key(p):
        return (p["decision_id"], p["start"], p["end"], p["provision"], p["rule"], p["law"])

    pa, pb = {key(p) for p in picks}, {key(p) for p in ref}
    fam = lambda k: k[4].split("_")[0]  # noqa: E731
    missing_tables = [n for n, v in opt.items() if v is None]
    out = ["# Link-gap worker A: port vs the run's picks_all.jsonl.gz\n",
           f"Decisions: {len(D)}. Port picks {len(pa)}, run picks on those decisions {len(pb)}, in both {len(pa & pb)}.",
           f"Only in port {len(pa - pb)}, only in run {len(pb - pa)}. Tables not supplied: {[n for n, v in opt.items() if v is None] or 'none'}.\n",
           "| rule family | port | run | only port | only run |", "|---|---|---|---|---|"]
    fams = sorted({fam(k) for k in pa | pb})
    for f in fams:
        out.append(f"| {f} | {sum(1 for k in pa if fam(k) == f)} | {sum(1 for k in pb if fam(k) == f)} | "
                   f"{sum(1 for k in pa - pb if fam(k) == f)} | {sum(1 for k in pb - pa if fam(k) == f)} |")
    for lab, ks in (("only in port", sorted(pa - pb)), ("only in run", sorted(pb - pa))):
        out.append(f"\n## First 20 rows {lab}")
        out += [f"- {k}" for k in ks[:20]]
    Path(a.out).write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
