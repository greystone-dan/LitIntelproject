"""Undo one run of ingest_v2.statute_refs: delete that run's rows and mark the run undone.

DRY RUN BY DEFAULT (read only): shows the run, its row count by status, whether a newer run exists, and the foreign keys that
point at the two tables (only statute_refs -> statute_runs may). --apply (needs Daniel's own typed yes: it DELETES the run's
rows) needs --expect-rows N equal to the run's count, deletes in one transaction, checks nothing of the run is left,
and marks the run 'undone'. A run is never edited. Only the newest run that is not undone can be undone.

    python scripts/ingest_v2_statute_undo.py --site-dir C:\\ilit\\app --run-id R
    python scripts/ingest_v2_statute_undo.py --site-dir C:\\ilit\\app --run-id R --apply --expect-rows N
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.batch_safety import make_limited_engine
from backend.ingest_v2 import statute_loader as L, store


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", type=int, required=True)
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--site-dir", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--expect-rows", type=int, default=None)
    args = ap.parse_args()
    if args.apply and args.expect_rows is None:
        raise SystemExit("--apply needs --expect-rows N (the count the dry run showed)")
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-statute-undo")
    with engine.connect() as conn:
        plan = L.undo_plan(conn, args.run_id)
        conn.rollback()
        print(plan["text"])
        if plan["stop"]:
            print("STOP:", plan["stop"])
            return 2
        if not args.apply:
            print("dry run: nothing deleted")
            return 0
        if args.expect_rows != plan["rows"]:
            print(f"STOP: the run has {plan['rows']} rows, --expect-rows is {args.expect_rows}. Nothing deleted.")
            return 2
        with conn.begin():
            done = L.undo_run(conn, args.run_id, args.expect_rows)
        print(f"ACTUAL: deleted {done['deleted']} rows of run {args.run_id}; run marked undone; {done['left']} rows of the run left")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
