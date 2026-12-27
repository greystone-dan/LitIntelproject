"""Build data/statute_index/law_agreed_links.json.gz: places the law reader leaves open where the reader before it chose the same law.

Offline and read only: no database, no network. Two files go in, both made from the same decision texts:

  --open  what the current reader left open, JSON lines: {"d": decision id, "s": start, "e": end, "a": address,
          "options": [[law id, chance], ...] with the best first, "after": next 30 characters}
  --old   the links of the reader before it (statute_loader.Plan rows with its carried picks, at a commit before pull request 920),
          JSON lines: {"d": decision id, "s": start, "e": end, "a": address, "law": law id, "rule": extract_rule}

A place is listed when an old link overlaps it, cites the same section number, and
- its law is the current reader's best guess, with a chance of at least BEST; or
- it was made by one of the old rules in CAREFUL and the current reader gives its law a chance of at least agreed.LIKELY, unless the best guess is
  a former law or one without a known title (then the old reader did not know the choice there was).
A place followed by a name ("s. 50(5) PIPA", "section 4 of the 1998 Amendments") is left out: the name says it is another law, one neither reader knew.
No words of a decision are written.

  python scripts/research/lawref_agreed.py --open open.jsonl.gz --old old_links.jsonl.gz
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.ingest_v2.lawref import agreed  # noqa: E402

BEST = 0.6
CAREFUL = {"context:1", "context:quote", "R2_no_rule", "R2_inside_quoted_text"}  # 48 places read by hand: these held up, "context:3" to "context:6" did not
_A_NAME = re.compile(r"\s+(?:of (?:the |an? )?|de la |du |des? )?(?:[A-Z]|\d{4}\b)")


def lines(path: str):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            yield json.loads(line)


def same_places(open_rows, old_links) -> dict[int, list[list]]:
    old = defaultdict(list)
    for r in old_links:
        old[r["d"]].append(r)
    out = defaultdict(set)
    for r in open_rows:
        if not r["options"] or not r["a"] or _A_NAME.match(r["after"]):
            continue
        base, chance, best = r["a"].split("(")[0], dict(map(tuple, r["options"])), r["options"][0][0]
        laws = set()
        for o in old.get(r["d"], ()):
            if o["s"] < r["e"] and o["e"] > r["s"] and (o["a"] or "").split("(")[0] == base:
                p = chance.get(o["law"], 0.0)
                if o["law"] == best and p >= BEST or o["rule"] in CAREFUL and p >= agreed.LIKELY and not best.startswith(("old/", "unknown/")):
                    laws.add(o["law"])
        if len(laws) == 1:
            out[r["d"]].add((r["s"], r["e"], r["a"], laws.pop()))
    return {d: [list(x) for x in sorted(xs)] for d, xs in sorted(out.items())}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--open", required=True)
    ap.add_argument("--old", required=True)
    ap.add_argument("--out", default=str(agreed.PATH))
    a = ap.parse_args()
    got = same_places(lines(a.open), lines(a.old))
    with open(a.out, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as fh:
        fh.write(json.dumps({"decisions": got}, separators=(",", ":")).encode())
    print(sum(len(v) for v in got.values()), "places in", len(got), "decisions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
