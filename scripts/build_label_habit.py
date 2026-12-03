"""Build the library-habit table for law links (offline, read only: no database, no network, no model).

Reads a statute-reference export (jsonl.gz parts) and writes data/statute_index/label_habit.json.gz: for each exact
section label (per court, rule labels apart), the one law that label goes to in at least 97% of at least 20 decisions
that name the law in their own words. Used by backend/ingest_v2/law_thread.py (habit_law).

    python scripts/build_label_habit.py --rows 'statute_refs_ce60a6df_part*.jsonl.gz' --export-name statute_refs_ce60a6df
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2 import law_thread  # noqa: E402


def read_rows(pattern: str):
    for path in sorted(glob.glob(pattern)):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                yield json.loads(line)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", required=True)
    ap.add_argument("--export-name", required=True)
    ap.add_argument("--out", default=str(law_thread.HABIT_PATH))
    args = ap.parse_args()
    labels = law_thread.build_habit(read_rows(args.rows))
    meta = {"export": args.export_name, "min_decisions": law_thread.HABIT_MIN_DECISIONS, "min_share": law_thread.HABIT_MIN_SHARE, "labels": len(labels)}
    with gzip.GzipFile(args.out, "wb", mtime=0) as raw:
        raw.write(json.dumps({"meta": meta, "labels": dict(sorted(labels.items()))}, ensure_ascii=False).encode("utf-8"))
    print(json.dumps(meta))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
