"""Undo one run of the ingest_v2 law-text writer: delete that run's law_versions rows (parts, headings and provisions
follow by cascade) and mark the run undone.

DRY RUN BY DEFAULT, read only: prints how many rows the run holds in each table. --apply deletes them in one
transaction; it needs Daniel's typed yes and --expect-laws N, --expect-provisions N equal to the dry-run counts. Only
the latest run that is not undone can be undone. Nothing outside the five law tables is touched.

Usage:
    python scripts/ingest_v2_laws_undo.py --site-dir C:\\ilit\\app --run-id R [--apply --expect-laws N --expect-provisions N]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.batch_safety import make_limited_engine
from backend.ingest_v2 import laws_store, store


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument("--apply", action="store_true", help="undo (default: dry run, nothing changed)")
    parser.add_argument("--expect-laws", type=int, default=None)
    parser.add_argument("--expect-provisions", type=int, default=None)
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--site-dir", default=None, help="use the site's own database login, read from its settings in this folder (never printed)")
    args = parser.parse_args()
    if args.apply and (args.expect_laws is None or args.expect_provisions is None):
        raise SystemExit("--apply needs --expect-laws N and --expect-provisions N (the counts from the dry run)")
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-laws-undo")
    with engine.connect() as conn:
        try:
            plan = laws_store.undo_plan(conn, args.run_id)
        except ValueError as error:
            print(f"cannot undo: {error}")
            return 2
        conn.rollback()
        print(f"law run {args.run_id} ({plan['state']}): " + ", ".join(f"{k} {v}" for k, v in plan.items() if k != "state"))
        if not args.apply:
            print("dry run: nothing changed (use --apply --expect-laws N --expect-provisions N)")
            return 0
        if plan["law_versions"] != args.expect_laws or plan["law_provisions"] != args.expect_provisions:
            print(f"STOP: run holds {plan['law_versions']} laws and {plan['law_provisions']} provisions, expected {args.expect_laws} and {args.expect_provisions}. Nothing changed.")
            return 2
        with conn.begin():
            laws_store.undo_run(conn, args.run_id)
        left = laws_store.run_counts(conn, args.run_id)
        conn.rollback()
        print("undone; rows left for the run: " + ", ".join(f"{k} {v}" for k, v in left.items()))
        return 0 if not any(left.values()) else 3


if __name__ == "__main__":
    raise SystemExit(main())
