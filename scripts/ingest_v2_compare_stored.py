"""Compare chunker v2 with the paragraph rows the site holds now. Reads files only: no database, no network.

Usage:
    python scripts/ingest_v2_compare_stored.py CASES.csv CHUNKS.csv --out compare.csv

CASES.csv needs id, court, citation, language, full_text. CHUNKS.csv is an export of case_chunks rows with
case_id, chunk_set, chunk_index, chunk_label, paragraph_start, text (only chunk_set = 'paragraph' is used).
For every paragraph number found by either side it records whether the two texts are the same, the new one is
shorter (usually a heading or signature moved out), longer (usually a paragraph the old rows lost), different, or
present on one side only. Writes one row per decision and prints a summary per court.
"""

from __future__ import annotations

import argparse
import collections
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ingest_v2 import chunk_decision

SCOPE = {"FC", "FCA", "SCC"}
KINDS = ("same", "new_shorter", "new_longer", "different", "only_old", "only_new")
_NOT_PARAGRAPH = {"heading", "intro", "tail", "document"}


def compare(old: dict[int, str], new: dict[int, str]) -> collections.Counter:
    counts: collections.Counter = collections.Counter()
    for number in set(old) | set(new):
        a, b = old.get(number), new.get(number)
        if a is None:
            counts["only_new"] += 1
        elif b is None:
            counts["only_old"] += 1
        elif a == b:
            counts["same"] += 1
        elif a.startswith(b):
            counts["new_shorter"] += 1
        elif b.startswith(a):
            counts["new_longer"] += 1
        else:
            counts["different"] += 1
    return counts


def stored_paragraphs(rows: list[dict]) -> dict[int, str]:
    out: dict[int, str] = {}
    for row in sorted(rows, key=lambda r: int(r["chunk_index"])):
        if (row.get("chunk_label") or "").lower() in _NOT_PARAGRAPH:
            continue
        try:
            number = int(row.get("paragraph_start") or 0)
        except ValueError:
            continue
        if number:
            out.setdefault(number, " ".join(row["text"].split()))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("cases_csv")
    parser.add_argument("chunks_csv")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    csv.field_size_limit(10**9)

    by_case: dict[str, list[dict]] = collections.defaultdict(list)
    with open(args.chunks_csv, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("chunk_set") == "paragraph":
                by_case[row["case_id"]].append(row)

    totals: dict[str, collections.Counter] = collections.defaultdict(
        collections.Counter
    )
    with (
        open(args.cases_csv, encoding="utf-8") as fh,
        open(args.out, "w", newline="", encoding="utf-8") as out,
    ):
        writer = csv.writer(out)
        writer.writerow(["id", "citation", "court", "language", *KINDS, "error"])
        for row in csv.DictReader(fh):
            court = (row.get("court") or "").upper()
            if court not in SCOPE:
                continue
            text = row.get("full_text") or ""
            error = ""
            counts: collections.Counter = collections.Counter()
            try:
                result = chunk_decision(text, court, row.get("language"))
                new: dict[int, str] = {}
                for para in result.paragraphs:
                    if para.number is not None:
                        new.setdefault(
                            para.number, " ".join(text[para.start : para.end].split())
                        )
                counts = compare(stored_paragraphs(by_case.get(row["id"], [])), new)
            except Exception as exc:  # report and carry on
                error = repr(exc)
            total = totals[court]
            total["decisions"] += 1
            total["errors"] += bool(error)
            total["all_same"] += bool(counts) and set(counts) == {"same"}
            for kind in KINDS:
                total[kind] += counts[kind]
            writer.writerow(
                [
                    row.get("id"),
                    row.get("citation"),
                    court,
                    row.get("language"),
                    *(counts[k] for k in KINDS),
                    error,
                ]
            )
    for court in sorted(totals):
        t = totals[court]
        paragraphs = sum(t[k] for k in KINDS) or 1
        print(
            f"{court}: {t['decisions']} decisions, every paragraph the same in {t['all_same']}, errors {t['errors']}"
        )
        for kind in KINDS:
            print(f"    {kind}: {t[kind]} ({100 * t[kind] / paragraphs:.1f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
