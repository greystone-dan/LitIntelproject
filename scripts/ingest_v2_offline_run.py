"""Run chunker v2 over a CSV of decisions and report the checks. Reads files only: no database, no network.

Usage:
    python scripts/ingest_v2_offline_run.py CASES.csv --out report.csv [--json-dir DIR] [--court FC]

CASES.csv needs the columns id, court, citation, language, full_text (the audit export qa_cases.csv has them).
Writes one row per decision (status, counts, flags) and prints a summary per court. With --json-dir it also
writes each decision's parts, headings and paragraphs as JSON for reading.
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ingest_v2 import check_result, chunk_decision

SCOPE = {"FC", "FCA", "SCC", "RPD", "RAD"}  # chunking checks only; the writer keeps store.SCOPE


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("cases_csv")
    parser.add_argument("--out", required=True)
    parser.add_argument("--json-dir")
    parser.add_argument("--court", choices=sorted(SCOPE))
    parser.add_argument(
        "--citation", action="append", help="only these citations (repeatable)"
    )
    args = parser.parse_args()
    csv.field_size_limit(10**9)

    json_dir = Path(args.json_dir) if args.json_dir else None
    if json_dir:
        json_dir.mkdir(parents=True, exist_ok=True)
    per_court: dict[str, collections.Counter] = collections.defaultdict(
        collections.Counter
    )
    started = time.time()
    with (
        open(args.cases_csv, encoding="utf-8") as fh,
        open(args.out, "w", newline="", encoding="utf-8") as out,
    ):
        writer = csv.writer(out)
        writer.writerow(
            [
                "id",
                "citation",
                "court",
                "language",
                "status",
                "paragraphs",
                "numbered",
                "headings",
                "opinions",
                "parts",
                "flags",
            ]
        )
        for row in csv.DictReader(fh):
            court = (row.get("court") or "").upper()
            if court not in SCOPE or (args.court and court != args.court):
                continue
            if args.citation and row.get("citation") not in args.citation:
                continue
            text = row.get("full_text") or ""
            try:
                result = chunk_decision(text, court, row.get("language"))
                report = check_result(text, result)
            except (
                Exception
            ) as exc:  # report and carry on: one bad decision must not stop a run
                report = {
                    "status": "failed",
                    "flags": [{"code": "exception", "detail": repr(exc)}],
                    "paragraphs": 0,
                    "numbered": 0,
                    "headings": 0,
                    "opinions": 0,
                    "parts": [],
                }
                result = None
            counts = per_court[court]
            counts["decisions"] += 1
            counts[report["status"]] += 1
            for code in sorted({f["code"] for f in report["flags"]}):
                counts["flag:" + code] += 1
            writer.writerow(
                [
                    row.get("id"),
                    row.get("citation"),
                    court,
                    row.get("language"),
                    report["status"],
                    report["paragraphs"],
                    report["numbered"],
                    report["headings"],
                    report["opinions"],
                    "|".join(report["parts"]),
                    json.dumps(report["flags"], ensure_ascii=False),
                ]
            )
            if json_dir and result is not None:
                payload = {
                    "citation": row.get("citation"),
                    "check": report,
                    "parts": [
                        asdict(p) | {"text_start": text[p.start : p.start + 80]}
                        for p in result.parts
                    ],
                    "headings": [asdict(h) for h in result.headings],
                    "paragraphs": [
                        asdict(p) | {"text": text[p.start : p.end]}
                        for p in result.paragraphs
                    ],
                }
                name = (
                    (row.get("citation") or row.get("id") or "case")
                    .replace(" ", "_")
                    .replace("/", "_")
                )
                (json_dir / f"{name}.json").write_text(
                    json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
                )
    elapsed = time.time() - started
    for court in sorted(per_court):
        counts = per_court[court]
        n = counts["decisions"]
        print(
            f"{court}: {n} decisions, passed {counts['passed']}, flagged {counts['flagged']}, failed {counts['failed']}"
        )
        for key in sorted(k for k in counts if k.startswith("flag:")):
            print(f"    {key[5:]}: {counts[key]} ({100 * counts[key] / n:.1f}%)")
    print(f"time: {elapsed:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
