"""Build backend/ingest_v2/citation_forms_v2.csv: the parallel-citation list the resolver uses (0.12.0). Offline, no database.

A row that prints a library decision's own citation AND another number for it ("Baker v. Canada, [1999] 2 SCR 817, 1999 CanLII 699")
teaches that the second number means that decision. Rows that print only the second number can then be linked.

Input: the extraction plan files (jsonl.gz, one decision per line, as written by ingest_v2_citation_baseline.py) and the library list
(csv: id, court, citation, secondary_citation, title, date, docket_number).

    python scripts/research/build_citation_forms_v2.py --library fresh_library.csv --out backend/ingest_v2/citation_forms_v2.csv PLAN.jsonl.gz.part1 [...]

A row teaches only when all hold: it is a full citation; its own key links to one library decision and the printed name fits that
decision's title; every own key in the row points to the same decision; it has no history words (aff'd, leave refused, rev'g ...).
A number is kept when every row that teaches it names the same decision. Kept shapes (a number that restarts every year without
the year printed, "2 FC 451", is never kept):
  2004 FCJ 188, 1999 CANLII 699     one number per decision
  245 FTR 52, 9 CPR4TH 129          a reporter whose volumes never restart
  2004 2 FCR 459                    any reporter with its year
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.ingest_v2 import citation_resolve as cr  # noqa: E402
from backend.ingest_v2.citation_link_rules import FORM_ID  # noqa: E402

HISTORY = re.compile(
    r"aff['’]?[dg]\b|affirm|leave|rev['’]?[dg]\b|revers|appeal|sub\s+nom|rehearing|reconsider|var(?:ied|ying|['’]g)|\bconf\b|\binf\b|citing|quoting|cited\s+in", re.I)


def read_plan(paths: list[str]):
    raw = b"".join(Path(p).read_bytes() for p in paths)
    for line in gzip.open(io.BytesIO(raw), "rt", encoding="utf-8"):
        yield json.loads(line)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--library", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("plan", nargs="+")
    args = ap.parse_args()
    with open(args.library, newline="", encoding="utf-8-sig") as fh:
        lib = cr.build_library(csv.DictReader(fh))
    by_key, info = lib["index"].by_key, lib["info"]
    seen: dict[str, dict[int, set[int]]] = defaultdict(lambda: defaultdict(set))
    for rec in read_plan(args.plan):
        for r in rec["rows"]:
            if r["kind"] != "case" or not r.get("case_name") or HISTORY.search(r["citation_text"] or ""):
                continue
            ids = cr._ids(r)
            own = cr._own_keys(ids)
            targets = {by_key.get(k) for k in own}
            if len(targets) != 1 or None in targets:
                continue
            target = targets.pop()
            if cr.compare_name(r["case_name"], info[target]["title"] or "") not in ("match", "shorter"):
                continue
            for i in ids:
                if i not in own and i not in by_key and FORM_ID.match(i):
                    seen[i][target].add(rec["case_id"])
    kept = sorted((i, next(iter(t)), len(next(iter(t.values())))) for i, t in seen.items() if len(t) == 1)
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["id", "target", "decisions"])
        w.writerows(kept)
    print(f"{len(kept)} numbers kept ({sum(1 for k in kept if k[2] >= 2)} seen in two or more decisions); {len(seen) - len(kept)} dropped for naming two decisions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
