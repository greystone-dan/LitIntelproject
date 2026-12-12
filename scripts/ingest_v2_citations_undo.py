"""Undo one run of ingest_v2 case citations: delete that run's rows and mark the run undone.

DRY RUN BY DEFAULT (read only): shows the run, its row counts per table, whether a newer run exists, and the foreign keys that
point at the citation tables (only the three row tables -> citation_runs may). --apply (needs Daniel's own typed yes: it DELETES
the run's rows) needs --expect-decisions, --expect-citations and --expect-gaps equal to the dry run's counts, deletes in one
transaction, checks nothing of the run is left, and marks the run 'undone'. A run is never edited. Only the newest run that is
not undone can be undone.

    python scripts/ingest_v2_citations_undo.py --site-dir C:\\ilit\\app --run-id R
    python scripts/ingest_v2_citations_undo.py --site-dir C:\\ilit\\app --run-id R --apply --expect-decisions D --expect-citations N --expect-gaps G
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.batch_safety import make_limited_engine
from backend.ingest_v2 import citation_store as cs, store


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", type=int, required=True)
    ap.add_argument("--courts", default="FC,FCA,SCC", help="FC,FCA,SCC (baseline tables) or RPD,RAD (irb_ tables)")
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--site-dir", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--expect-decisions", type=int, default=None)
    ap.add_argument("--expect-citations", type=int, default=None)
    ap.add_argument("--expect-gaps", type=int, default=None)
    args = ap.parse_args()
    cs.use_tables([c.strip().upper() for c in args.courts.split(",") if c.strip()])
    expect = {"citation_decisions": args.expect_decisions, "case_citations": args.expect_citations, "citation_gaps": args.expect_gaps}
    if args.apply and any(v is None for v in expect.values()):
        raise SystemExit("--apply needs --expect-decisions, --expect-citations and --expect-gaps (the counts the dry run showed)")
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-citations-undo")
    with engine.connect() as conn:
        plan = cs.undo_plan(conn, args.run_id)
        conn.rollback()
        print(plan["text"])
        if plan["stop"]:
            print("STOP:", plan["stop"])
            return 2
        if not args.apply:
            print("dry run: nothing deleted")
            return 0
        if expect != plan["rows"]:
            print(f"STOP: the run holds {plan['rows']}, the --expect values are {expect}. Nothing deleted.")
            return 2
        with conn.begin():
            done = cs.undo_run(conn, args.run_id, expect)
        print(f"ACTUAL: deleted {done['deleted']} from run {args.run_id}; run marked undone; left {done['left']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
