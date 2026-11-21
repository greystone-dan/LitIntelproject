"""Run the metadata reader v2 over a CSV of decisions and report what it read. Reads files only: no database,
no network, no model calls.

Usage:
    python scripts/ingest_v2_metadata_offline.py CASES.csv --out report.csv [--facts facts.csv] [--court FC]

CASES.csv needs the columns id, court, citation, full_text; the column date (the dataset's decision date) is
used for a check when present. FC, FCA, SCC, RPD and RAD rows are read. Writes one row per decision (status, flags
and the main facts) and prints, per court, how many decisions have each fact and each flag. With --facts it
also writes every fact as its own row with the words it was read from.
"""

from __future__ import annotations

import argparse
import collections
import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ingest_v2 import chunk_decision
from backend.ingest_v2.metadata import (
    COURTS,
    METADATA_VERSION,
    TRIBUNALS,
    check_metadata,
    read_metadata,
)

MAIN = (
    "neutral_citation",
    "docket",
    "decision_date",
    "hearing_date",
    "author",
    "panel_judge",
    "document_kind",
    "government_side",
    "certified_question",
    "panel_member",
    "proceeding_type",
    "claimant_country",
    "outcome",
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("cases_csv")
    parser.add_argument("--out", required=True)
    parser.add_argument("--facts")
    parser.add_argument("--court", choices=sorted(COURTS | TRIBUNALS))
    args = parser.parse_args()
    csv.field_size_limit(10**9)

    have: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    flags: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    totals: collections.Counter = collections.Counter()
    started = time.time()
    facts_fh = open(args.facts, "w", newline="", encoding="utf-8") if args.facts else None
    facts_writer = csv.writer(facts_fh) if facts_fh else None
    if facts_writer:
        facts_writer.writerow(
            ["id", "citation", "court", "fact", "seq", "value", "rule", "start", "end", "source_words", "attrs"]
        )
    with (
        open(args.cases_csv, encoding="utf-8-sig") as fh,
        open(args.out, "w", newline="", encoding="utf-8") as out,
    ):
        writer = csv.writer(out)
        writer.writerow(["id", "citation", "court", "status", "flags", "facts", *MAIN])
        for row in csv.DictReader(fh):
            court = (row.get("court") or "").upper()
            if court not in COURTS | TRIBUNALS or (args.court and court != args.court):
                continue
            text = row.get("full_text") or ""
            totals[court] += 1
            try:
                parts = None
                if court in COURTS:
                    chunks = chunk_decision(text, court, row.get("language"))
                    parts = [(p.kind, p.start, p.end, p.title) for p in chunks.parts]
                result = read_metadata(text, court, None, parts)
                status, found = check_metadata(
                    text, result, citation=row.get("citation"), dataset_date=row.get("date") or None
                )
            except Exception as exc:  # report and carry on: one bad decision must not stop a run
                flags[court]["exception"] += 1
                writer.writerow([row.get("id"), row.get("citation"), court, "failed", repr(exc), 0])
                continue
            for name in {f.name for f in result.facts}:
                have[court][name] += 1
            for flag in found:
                flags[court][flag] += 1
            totals[court + ":" + status] += 1
            writer.writerow(
                [row.get("id"), row.get("citation"), court, status, "|".join(found), len(result.facts)]
                + ["|".join(result.values(name)) for name in MAIN]
            )
            if facts_writer:
                for f in result.facts:
                    words = text[f.start : f.end] if f.start is not None else ""
                    facts_writer.writerow(
                        [row.get("id"), row.get("citation"), court, f.name, f.seq, f.value, f.rule, f.start, f.end]
                        + [words[:300], "; ".join(f"{k}={v}" for k, v in sorted(f.attrs.items()))]
                    )
    if facts_fh:
        facts_fh.close()
    print(f"metadata reader {METADATA_VERSION}, {round(time.time() - started, 1)} s")
    for court in sorted(c for c in totals if ":" not in c):
        n = totals[court]
        print(f"{court}: {n} decisions, passed {totals[court + ':passed']}, flagged {totals[court + ':flagged']}")
        for name, count in sorted(have[court].items()):
            print(f"    has {name}: {count}")
        for name, count in sorted(flags[court].items()):
            print(f"    flag {name}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
