"""Build data/statute_index/law_priors.json.gz from counts of printed references (offline; counts only, no decision text).

Input: a pickle of Counter {(court group, label class, address, law id): decisions} collected by running the reader over decision texts and
keeping only the references that print their law ("s. 97 of the IRPA"). Test decisions are left out of the counts.

    python scripts/build_law_priors.py counts.pkl
"""

from __future__ import annotations

import collections
import gzip
import json
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    counts = pickle.load(open(sys.argv[1], "rb"))
    tables: dict = collections.defaultdict(lambda: collections.defaultdict(dict))
    for (group, cls, addr, law), n in counts.items():
        if addr:
            tables[group][f"{cls}:{addr}"][law] = n
    out = {}
    for g, t in tables.items():
        out[g] = {}
        for k, laws in t.items():
            tot = sum(laws.values())
            if tot < 2:
                continue
            out[g][k] = sorted(((law, n) for law, n in laws.items() if n >= max(2, tot / 200)), key=lambda x: (-x[1], x[0]))[:12]
            rest = tot - sum(n for _, n in out[g][k])
            if rest:
                out[g][k].append(["", rest])
    data = json.dumps({"tables": out}, sort_keys=True, separators=(",", ":")).encode()
    path = ROOT / "data" / "statute_index" / "law_priors.json.gz"
    with open(path, "wb") as fh, gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as gz:
        gz.write(data)
    print({g: len(t) for g, t in out.items()}, path.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
