"""Run the citation resolver over saved files only. Reads and writes local files only.


Use it to see what a resolver change would do before a plan step on the P5 (about 80 seconds for the whole library).

    python scripts/ingest_v2_citation_resolve_offline.py --library-csv LIBRARY.csv --plan-glob "PLAN.jsonl.gz.part*" --out resolved.json

--library-csv: the library decisions (the columns backend.ingest_v2.citation_resolve.build_library expects).
--plan-glob:   the extraction plan file(s) (jsonl.gz, one line per decision), whole or split into parts.
--out:         json list of [case_id, row_seq, part_seq, target_case_id, reason, competing, name_check, candidate_case_id, anchor_row_seq].
"""

from __future__ import annotations

import argparse
import csv
import glob
import gzip
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import backend.ingest_v2.citation_resolve as cr

ROW_KEYS = ("row_seq", "kind", "citation_text", "normalized", "identifiers", "case_name", "offset_start", "offset_end", "confidence")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--library-csv", required=True)
    ap.add_argument("--plan-glob", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with open(a.library_csv, newline="", encoding="utf-8") as f:
        lib = cr.build_library(list(csv.DictReader(f)))
    files = sorted(glob.glob(a.plan_glob))
    if not files:
        raise SystemExit(f"no files match {a.plan_glob}")
    raw = b"".join(Path(p).read_bytes() for p in files)
    res = []
    for line in gzip.open(io.BytesIO(raw), "rt", encoding="utf-8"):
        j = json.loads(line)
        rows = [{k: r[k] for k in ROW_KEYS} for r in j["rows"]]
        cid = j["case_id"]
        info = lib["info"].get(cid) or {}
        for p in cr.resolve_decision(rows, cid, lib, info.get("date"), info.get("title")):
            res.append([cid, p["row_seq"], p["part_seq"], p["target_case_id"], p["reason"], p["competing"], p["name_check"], p["candidate_case_id"], p["anchor_row_seq"]])
    Path(a.out).write_text(json.dumps(res), encoding="utf-8")
    print(f"resolver {cr.RESOLVER_VERSION}: {len(res)} parts -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
