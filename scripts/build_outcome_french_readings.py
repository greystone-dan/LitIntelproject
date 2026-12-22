"""Build backend/ingest_v2/outcome_rules/french_readings.jsonl.gz: what the official French versions say about each outcome.

The database holds the English text only (French for the few decisions published in French alone). The French version is a
second, independent statement of the result, so the outcome reader weighs it too. This script reads the French texts of the
public A2AJ case files (one folder per court, each with its train.parquet) and keeps only what the reader needs: no database,
no network. Run it again after a change to the French rules, or to add the French versions of newer decisions, and commit
the file.

    python scripts/build_outcome_french_readings.py --parquet-dir a2aj
"""

from __future__ import annotations

import argparse
import sys
from multiprocessing import Pool
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2.outcome_rules import read_french  # noqa: E402
from backend.ingest_v2.outcome_rules.french import FRENCH_FILE, pack, save  # noqa: E402

COURTS = ("FC", "FCA", "SCC")
COLUMNS = ["citation_en", "unofficial_text_en", "unofficial_text_fr"]


def french_texts(folder: Path, court: str) -> list[tuple[str, str, str]]:
    """(court, English citation, French text) of every decision published in both languages."""
    import pyarrow.parquet as parquet

    rows = parquet.read_table(folder / court / "train.parquet", columns=COLUMNS).to_pylist()
    both = {row["citation_en"]: row["unofficial_text_fr"] for row in rows if all(row[name] for name in COLUMNS)}
    return [(court, citation, both[citation]) for citation in sorted(both)]


def read(decision: tuple[str, str, str]) -> list | None:
    court, citation, text = decision
    return pack(court, citation, read_french(text, court))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--parquet-dir", type=Path, required=True, help="folder with FC, FCA and SCC, each holding train.parquet")
    parser.add_argument("--out", type=Path, default=FRENCH_FILE)
    parser.add_argument("--processes", type=int, default=4)
    args = parser.parse_args()
    lines = []
    with Pool(args.processes) as pool:
        for court in COURTS:
            found = [line for line in pool.imap(read, french_texts(args.parquet_dir, court), chunksize=50) if line[2]]
            print(f"{court}: {len(found):,} French versions read", flush=True)
            lines += found
    digest = save(lines, args.out)
    print(f"{args.out}: {len(lines):,} lines, {args.out.stat().st_size:,} bytes, sha256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
