"""Undo one ingest_v2 run (plan: chunking-v2, section 2.6). Touches the ingest_v2 section only.

DRY RUN BY DEFAULT: prints what the undo would do (rows per table, pointers moved back, pointers removed), read only.
--apply needs --expect-versions N equal to the dry run's case_versions count, then in ONE transaction moves each
decision's current pointer back to its previous version (or removes it if the run wrote its first version),
deletes the run's versions with their parts, headings and paragraphs, and marks the run "undone" (the run row is
kept as the record). Only the latest run that is not already undone can be undone. An undo is a deletion: it needs
Daniel's typed yes to a post with the dry-run output.

Usage:
    python scripts/ingest_v2_undo_run.py --run-id R [--apply --expect-versions N]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.batch_safety import make_limited_engine  # noqa: E402
from backend.ingest_v2 import store  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument(
        "--apply", action="store_true", help="undo (default: dry run, nothing changed)"
    )
    parser.add_argument("--expect-versions", type=int, default=None)
    parser.add_argument("--database-url", default=None)
    parser.add_argument(
        "--site-dir",
        default=None,
        help="use the site's own database login, read from its settings in this folder (never printed)",
    )
    args = parser.parse_args()
    if args.apply and args.expect_versions is None:
        raise SystemExit(
            "--apply needs --expect-versions N (case_versions from the dry run)"
        )
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    engine = make_limited_engine(
        url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-undo"
    )
    with engine.connect() as conn:
        try:
            plan = store.undo_plan(conn, args.run_id)
        except ValueError as error:
            print(f"cannot undo: {error}")
            return 2
        conn.rollback()
        print("undo plan:", json.dumps(plan))
        if not args.apply:
            print("dry run: nothing changed (use --apply --expect-versions N)")
            return 0
        if plan["case_versions"] != args.expect_versions:
            print(
                f"STOP: the run has {plan['case_versions']} versions, expected {args.expect_versions}. Nothing changed."
            )
            return 2
        with conn.begin():
            done = store.undo_run(conn, args.run_id)
        with conn.begin():
            left = store.run_row_counts(conn, args.run_id)
        print("undone:", json.dumps(done))
        print("rows left for the run (all should be 0):", json.dumps(left))
        return 0 if not any(left.values()) else 3


if __name__ == "__main__":
    raise SystemExit(main())
