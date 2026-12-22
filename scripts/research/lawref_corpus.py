"""Counts and weights for the law reader (backend/ingest_v2/lawref), learned from the library's own printed references. Offline, no database, no network.

    python scripts/research/lawref_corpus.py count   --cases cases.duckdb --leave-out test_ids.txt --out counts.pkl     # about 15 minutes on 4 cores
    python scripts/build_law_priors.py counts.pkl                                                                       # -> data/statute_index/law_priors.json.gz
    python scripts/research/lawref_corpus.py guess   --cases cases.duckdb --ids dev_ids.txt --out guess.pkl              # about 4 minutes for 2,500 decisions
    python scripts/research/lawref_corpus.py fit     --guess guess.pkl

cases.duckdb holds one table, cases(id, court, date, txt): the decision texts (they are never committed). count keeps, for every reference that
prints its law ("s. 97 of the IRPA"), which section number meant which law. guess hides the printed law and asks the reader to work it out from
the rest of the decision; the decision's own references are taken out of the counts first. fit learns the weights of reader.WEIGHTS from that
and prints how often the first choice is right on held-out decisions. Test decisions stay out of both (--leave-out).
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import pickle
import random
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.ingest_v2.lawref import names, priors, reader, shapes  # noqa: E402

CASES = ""


def _top(a: str) -> str:
    return a.split("(")[0]


def _rows(ids: list[int], sql: str = "") -> list[tuple]:
    import duckdb

    c = duckdb.connect(CASES, read_only=True)
    try:
        return [(i, co, str(d or "")[:10], t) for i, co, d, t in c.execute(f"select id, court, date, txt from cases where id in (select unnest(?)) {sql}", [ids]).fetchall()]
    finally:
        c.close()


def _keys(x, court: str) -> set[tuple]:
    g, k = priors.court_group(court), priors.label_class(x.g.label)
    return {(g, k, a, x.law) for p in x.g.pins for a in (p.address, _top(p.address))}


def _count(ids: list[int]) -> tuple[Counter, list]:
    cn, errors = Counter(), []
    sh = shapes.shapes()
    for i, court, date, text in _rows(ids):
        try:
            r = reader.Reader(text, court, date, prior=priors.Priors({}))
        except Exception as exc:  # noqa: BLE001 - counted and shown
            errors.append((i, repr(exc)))
            continue
        seen = set()
        for x in r.groups:
            if not x.law or not x.rule or x.law.startswith("unknown/"):
                continue
            if x.rule.endswith(":defined") and sh.has_law(x.law) and sh.depth(x.law, _top(x.g.pins[0].address)) == 0:
                continue  # "s. 69.1 of the Act" in a quoted older decision: this decision's Act has no such section
            seen |= _keys(x, court)
        cn.update(seen)
    return cn, errors


def count(args) -> int:
    import duckdb

    c = duckdb.connect(CASES, read_only=True)
    ids = [r[0] for r in c.sql("select id from cases order by id").fetchall()]
    c.close()
    out = {int(x) for f in args.leave_out or () for x in Path(f).read_text().split()}
    ids = [i for i in ids if i not in out]
    total, errors, t0 = Counter(), [], time.time()
    with mp.Pool(args.workers) as pool:
        for n, (cn, err) in enumerate(pool.imap_unordered(_count, [ids[k::400] for k in range(400)])):
            total.update(cn)
            errors += err
            if n % 40 == 0:
                print(n, "of 400", round(time.time() - t0), "s", len(total), flush=True)
    with open(args.out, "wb") as fh:
        pickle.dump(total, fh)
    print(f"{len(ids)} decisions, {len(total)} counts, {len(errors)} failed {errors[:3]}")
    return 1 if errors else 0


class LeaveOneOut(priors.Priors):
    """The library's counts without the decision being read."""

    def __init__(self, base: priors.Priors, own: set[tuple]):
        self.base, self.own = base, own

    def table(self, label: str, address: str, court: str) -> dict | None:
        t = self.base.table(label, address, court)
        if not t:
            return None
        g, k = priors.court_group(court), priors.label_class(label)
        t = {law: n - ((g, k, address, law) in self.own) for law, n in t.items()}
        return t if sum(t.values()) > 0 else None


def _guess(row: tuple) -> list[tuple]:
    import numpy as np

    i, court, date, text = row
    base = priors.priors()
    r = reader.Reader(text, court, date, prior=base)
    r.prior = LeaveOneOut(base, {k for x in r.groups if x.law and x.rule for k in _keys(x, court)})
    r.prepare()
    named = [x for x in r.groups if x.law and x.rule and x.name is not None and not x.g.weak and not x.law.startswith("unknown/") and x.name.how != "generic"]
    random.Random(i).shuffle(named)
    out = []
    for x in named[:25]:
        pool = r.pool(x)
        feats, true = [], None
        for law in pool:
            if r.law(law) is None:
                continue
            f = r.features(x, law, hide=True)
            if law == x.law:
                true = len(feats)
            feats.append([f.get(k, 0.0) for k in reader.Reader.FEATURES])
        out.append((i, court, np.array(feats, np.float32) if true is not None else None, true or 0))
    return out


def guess(args) -> int:
    ids = [int(x) for x in Path(args.ids).read_text().split()][: args.limit]
    rows = _rows(ids, "and length(txt) < 200000")
    with mp.Pool(args.workers) as pool:
        got = [s for r in pool.imap_unordered(_guess, rows, chunksize=4) for s in r]
    with open(args.out, "wb") as fh:
        pickle.dump(got, fh)
    print(f"{len(rows)} decisions, {len(got)} references with the law hidden; the right law was not among the candidates in {sum(s[2] is None for s in got)}")
    return 0


FIXED = {"unstored", "named_none", "prior_none", "old_after", "reg_yes", "reg_no", "implied_generic", "section_treaty", "block_words", "block_head", "block_other"}


def fit(args) -> int:
    import numpy as np

    names_ = reader.Reader.FEATURES
    with open(args.guess, "rb") as fh:
        S = [s for s in pickle.load(fh) if s[2] is not None]
    docs = sorted({s[0] for s in S})
    hold = set(docs[::4])
    train, test = [s for s in S if s[0] not in hold], [s for s in S if s[0] in hold]

    def pack(rows):
        n = [len(s[2]) for s in rows]
        off = np.cumsum([0] + n[:-1])
        return np.concatenate([s[2] for s in rows]), np.repeat(np.arange(len(rows)), n), off, off + np.array([s[3] for s in rows])

    def chances(w, X, idx, off):
        z = X @ w
        e = np.exp(z - np.maximum.reduceat(z, off)[idx])
        return e / np.add.reduceat(e, off)[idx]

    def show(w, rows, name):
        X, idx, off, y = pack(rows)
        p = chances(w, X, idx, off)
        top = np.maximum.reduceat(p, off)
        ok = p[y] >= top - 1e-9
        k = top >= np.array([reader.TAKE.get(s[1], 0.8) for s in rows])
        print(f"{name}: {len(rows)} references, first choice right {ok.mean():.1%}; {k.mean():.1%} sure enough to answer, {ok[k].mean():.1%} of them right")

    w0 = np.array([reader.WEIGHTS.get(k, 0.0) for k in names_])
    show(w0, test, "weights in use")
    for court in ("SCC", "FCA", "FC"):
        show(w0, [s for s in test if s[1] == court], "  " + court)
    fixed = np.array([k in FIXED for k in names_])
    X, idx, off, y = pack(train)
    w, m, v = w0.copy(), np.zeros_like(w0), np.zeros_like(w0)
    for t in range(1, 800):
        p = chances(w, X, idx, off)
        g = (X[y].sum(0) - (X * p[:, None]).sum(0)) / len(train) - 0.002 * (w - w0)
        g[fixed] = 0
        m, v = 0.9 * m + 0.1 * g, 0.999 * v + 0.001 * g * g
        w = w + 0.05 * (m / (1 - 0.9**t)) / (np.sqrt(v / (1 - 0.999**t)) + 1e-8)
    show(w, test, "refitted")
    print({k: round(float(a), 2) for k, a in zip(names_, w)})
    return 0


def main() -> int:
    global CASES
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    a = sub.add_parser("count")
    a.add_argument("--cases", required=True)
    a.add_argument("--leave-out", action="append", help="files of decision ids to leave out")
    a.add_argument("--out", required=True)
    b = sub.add_parser("guess")
    b.add_argument("--cases", required=True)
    b.add_argument("--ids", required=True)
    b.add_argument("--limit", type=int, default=2500)
    b.add_argument("--out", required=True)
    f = sub.add_parser("fit")
    f.add_argument("--guess", required=True)
    for s in (a, b):
        s.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    CASES = getattr(args, "cases", "")
    return {"count": count, "guess": guess, "fit": fit}[args.step](args)


if __name__ == "__main__":
    raise SystemExit(main())
