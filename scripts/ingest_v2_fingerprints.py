"""Fingerprint decisions offline, the way the ingest_v2 writer does. Reads files only: no database, no network.

Usage:
    python scripts/ingest_v2_fingerprints.py CASES.csv --ids IDS.csv --out fingerprints.csv [--code-dir DIR]

For each listed decision it writes the source_sha256 and output_sha256 that scripts/ingest_v2_write.py would
compare with the stored version, plus the row counts. Run it once with the code that wrote a run (--code-dir: an
unpacked copy of that commit) and once with the new code: the decisions whose output_sha256 differs are exactly
the ones the writer will write again (when the text itself has not changed). That gives the --expect-versions
number before the writer's own dry run, which must then print the same number.

CASES.csv needs the columns id, court, citation, full_text. IDS.csv has an "id" column or one id per line.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("cases_csv")
    parser.add_argument("--ids", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--code-dir",
        default=str(Path(__file__).resolve().parents[1]),
        help="folder holding the backend package to use (default: this copy)",
    )
    args = parser.parse_args()
    sys.path.insert(0, str(Path(args.code_dir).resolve()))
    from backend.ingest_v2 import CHUNKER_VERSION, store

    with open(args.ids, encoding="utf-8") as fh:
        lines = [ln.strip() for ln in fh if ln.strip()]
    if lines and lines[0].split(",")[0].strip().lower() == "id":
        lines = lines[1:]
    wanted = {int(ln.split(",")[0]) for ln in lines}

    csv.field_size_limit(10**9)
    found = 0
    with (
        open(args.cases_csv, encoding="utf-8") as fh,
        open(args.out, "w", newline="", encoding="utf-8") as out,
    ):
        writer = csv.writer(out)
        writer.writerow(
            [
                "id",
                "citation",
                "source_sha256",
                "output_sha256",
                "parts",
                "headings",
                "paragraphs",
            ]
        )
        for row in csv.DictReader(fh):
            case_id = int(row["id"])
            if case_id not in wanted:
                continue
            rows = store.build_rows(
                case_id, row["court"], row["citation"], row["full_text"]
            )
            counts = rows.counts()
            writer.writerow(
                [
                    case_id,
                    row["citation"],
                    rows.source_sha256,
                    rows.output_sha256,
                    counts["parts"],
                    counts["headings"],
                    counts["paragraphs"],
                ]
            )
            found += 1
    print(
        f"chunker {CHUNKER_VERSION} from {args.code_dir}: {found} of {len(wanted)} ids fingerprinted -> {args.out}"
    )
    return 0 if found == len(wanted) else 1


if __name__ == "__main__":
    raise SystemExit(main())
