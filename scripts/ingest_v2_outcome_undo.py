"""Undo one run of the ingest_v2 outcome writer: delete that run's rows in ingest_v2.case_outcomes and its row in
ingest_v2.outcome_runs.

DRY RUN BY DEFAULT, read only: prints how many rows the run holds. --apply deletes them in one transaction; it
needs Daniel's typed yes and --expect-rows N equal to the dry-run count. Only the latest run can be undone.
Nothing outside those two tables is touched.

Usage:
    python scripts/ingest_v2_outcome_undo.py --site-dir C:\\ilit\\app --run-id R [--apply --expect-rows N]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.batch_safety import make_limited_engine
from backend.ingest_v2 import outcome_store, store


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument("--apply", action="store_true", help="undo (default: dry run, nothing changed)")
    parser.add_argument("--expect-rows", type=int, default=None)
    parser.add_argument("--database-url", default=None)
    parser.add_argument(
        "--site-dir",
        default=None,
        help="use the site's own database login, read from its settings in this folder (never printed)",
    )
    args = parser.parse_args()
    if args.apply and args.expect_rows is None:
        raise SystemExit("--apply needs --expect-rows N (the count from the dry run)")
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-outcome-undo")
    with engine.connect() as conn:
        try:
            plan = outcome_store.undo_plan(conn, args.run_id)
        except ValueError as error:
            print(f"cannot undo: {error}")
            return 2
        conn.rollback()
        print(
            f"outcome run {args.run_id}: {plan['case_outcomes']} rows in ingest_v2.case_outcomes "
            f"(the run recorded {plan['rows_written']})"
        )
        if not args.apply:
            print("dry run: nothing changed (use --apply --expect-rows N)")
            return 0
        if plan["case_outcomes"] != args.expect_rows or plan["rows_written"] != args.expect_rows:
            print(f"STOP: {plan['case_outcomes']} rows, expected {args.expect_rows}. Nothing changed.")
            return 2
        with conn.begin():
            done = outcome_store.undo_run(conn, args.run_id)
        left = outcome_store.run_row_count(conn, args.run_id)
        conn.rollback()
        print(f"undone: {done['case_outcomes']} rows deleted and the run row removed; rows left for the run: {left}")
        return 0 if left == 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())
