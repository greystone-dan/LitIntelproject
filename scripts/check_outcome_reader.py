"""Check the outcome reader against the decisions a person or a careful read has graded (tests/fixtures/graded_outcomes.csv).

Offline: the texts come from the public A2AJ case files, one folder per court with its train.parquet; no database, no
network, no model. Run it after any change to backend/ingest_v2/outcome_rules, before the outcomes are read again. A wrong
answer that the reader is certain of is a failure; one that it flags is only listed.

About 170 of the 1,724 grades were corrected on 2026-12-22, after the decision was read again beside the reader's answer. So
this shows whether a change makes the reader worse; it is not an independent measure of how often it is right.

    python scripts/check_outcome_reader.py --parquet-dir a2aj
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2.outcome_rules import read_french, read_outcome  # noqa: E402

GRADED = PROJECT_ROOT / "tests" / "fixtures" / "graded_outcomes.csv"


def texts(folder: Path, court: str, citations: list[str]) -> dict[str, tuple[str, str | None]]:
    import pyarrow.parquet as parquet

    columns = ["citation_en", "unofficial_text_en", "unofficial_text_fr"]
    table = parquet.read_table(folder / court / "train.parquet", columns=columns, filters=[("citation_en", "in", citations)])
    return {row["citation_en"]: (row["unofficial_text_en"], row["unofficial_text_fr"]) for row in table.to_pylist()}


def check(case: tuple[str, str, str, str, str | None]) -> tuple[str, str, str, str, str | None]:
    """(court, how it went, citation, graded result, the reader's words)"""
    court, citation, graded, text, french = case
    found = read_outcome(text, court, read_french(french, court) if french else None, citation)
    ruled = found.result if found.kind != "step" else None  # a step along the way decides nothing
    right = (ruled or "none") == graded
    how = ("right" if right else "WRONG") if not found.flagged else ("flagged, right" if right else "flagged, wrong")
    return court, how, citation, graded, f"{found.kind} {found.result or 'none'} ({found.why}): {found.quote or ''}"[:300]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--parquet-dir", type=Path, required=True)
    parser.add_argument("--processes", type=int, default=4)
    args = parser.parse_args()
    with GRADED.open(encoding="utf-8", newline="") as lines:
        graded = list(csv.DictReader(lines))
    cases = []
    for court in ("FC", "FCA", "SCC"):
        rows = [row for row in graded if row["court"] == court]
        found = texts(args.parquet_dir, court, [row["citation"] for row in rows])
        cases += [(court, row["citation"], row["result"], *found[row["citation"]]) for row in rows if found.get(row["citation"], ("",))[0]]
    with Pool(args.processes) as pool:
        checked = pool.map(check, cases, chunksize=20)
    print(f"{len(checked):,} of {len(graded):,} graded decisions read")
    for (court, how), count in sorted(Counter(row[:2] for row in checked).items()):
        print(f"  {court:<4} {how:<15} {count:,}")
    for court, how, citation, result, answer in checked:
        if how in ("WRONG", "flagged, wrong"):
            print(f"{how}: {citation}, graded {result}, read {answer}")
    return 1 if any(row[1] == "WRONG" for row in checked) else 0


if __name__ == "__main__":
    raise SystemExit(main())
