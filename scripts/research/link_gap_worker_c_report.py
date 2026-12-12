"""Offline check of the ported link-gap worker C rules against the overnight run's own assign*.pkl files.

  python scripts/link_gap_worker_c_report.py --run-dir D:/ilit_gap_2026-12-04/C --out report.md \
      [--refs refs.pkl] [--texts texts.pkl]

--run-dir holds lawidx.pkl, titles.pkl, defs.pkl, mentions.pkl, annual.pkl, annual2.pkl and the run's assign.pkl,
assign2b.pkl, assign3.pkl, assign4.pkl, assign5.pkl; refs and texts default to refs.pkl / texts.pkl there (the fixture
names refs_fixture_subset.pkl / texts_fixture_subset.pkl can be given). Optional first.pkl and twin.pkl in --run-dir
(pickled dicts: FIRST = first year each law is named in the whole library, TWIN = Act -> its Regulations) give the
full-library values when refs is only a part of the library; without them both are computed from the refs given.
Only reads local files and writes one report file. The pickles are the run's own: never point this at anything else.
"""
from __future__ import annotations

import argparse
import collections
import pickle
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.ingest_v2.research import link_gap_worker_c as W  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--refs")
    ap.add_argument("--texts")
    a = ap.parse_args()
    rd = Path(a.run_dir)

    def ld(path):
        return pickle.load(open(path, "rb"))

    refs = ld(a.refs or rd / "refs.pkl")
    texts = ld(a.texts or rd / "texts.pkl")
    lawidx, titles = ld(rd / "lawidx.pkl"), ld(rd / "titles.pkl")
    W.set_tables(lawidx, titles, ld(rd / "annual.pkl"), ld(rd / "annual2.pkl"))
    first = ld(rd / "first.pkl") if (rd / "first.pkl").exists() else None
    twin = ld(rd / "twin.pkl") if (rd / "twin.pkl").exists() else None
    ctx = W.make_ctx(refs, texts, lawidx, ld(rd / "defs.pkl"), ld(rd / "mentions.pkl"), titles, first=first, twin=twin)
    merged, parts = W.run_all(ctx)
    ids = set(refs)
    out = ["# Link-gap worker C: port vs the run's assign*.pkl\n",
           f"Decisions: {len(ids)}. FIRST/TWIN: {'from first.pkl/twin.pkl' if first is not None and twin is not None else 'computed from the refs given'}.\n",
           "| script | port | run | identical | only port | only run | same row, other rule/law |", "|---|---|---|---|---|---|---|"]
    notes = []
    for name, got in parts.items():
        ref = {k: v for k, v in ld(rd / f"{name}.pkl").items() if k[0] in ids}
        mine = {k: v for k, v in got.items() if k[0] in ids}
        same = sum(1 for k in mine if ref.get(k) == mine[k])
        op = [k for k in mine if k not in ref]
        orun = [k for k in ref if k not in mine]
        diff = [k for k in mine if k in ref and ref[k] != mine[k]]
        out.append(f"| {name} | {len(mine)} | {len(ref)} | {same} | {len(op)} | {len(orun)} | {len(diff)} |")
        c1 = collections.Counter(mine[k][0].split("_")[0] for k in op)
        c2 = collections.Counter(ref[k][0].split("_")[0] for k in orun)
        if c1 or c2 or diff:
            notes.append(f"- {name}: only in port by rule {dict(c1)}; only in run by rule {dict(c2)}; first differing rows "
                         f"{[(k, ref[k], mine[k]) for k in diff[:3]]}")
    out.append("\n" + "\n".join(notes))
    Path(a.out).write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
