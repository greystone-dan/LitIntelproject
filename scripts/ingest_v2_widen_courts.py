"""Let ingest_v2 hold RPD and RAD decisions: widen the court check on ingest_v2.case_versions (chunking-v2).

DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), the current court check on
ingest_v2.case_versions and the number of versions per court.

--apply replaces that check, in ONE transaction, with CHECK (court IN ('FC', 'FCA', 'SCC', 'RPD', 'RAD')). It is
DDL on ingest_v2 only (no other schema, no rows changed) and needs Daniel's typed yes. It stops unless the current
check is the original FC, FCA and SCC one.

--undo puts the original check back, also in one transaction and also with his typed yes. It stops while any RPD
or RAD version is stored (undo those runs first with scripts/ingest_v2_undo_run.py).

Usage:
    python scripts/ingest_v2_widen_courts.py --site-dir C:\\ilit\\app [--apply | --undo]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import text  # noqa: E402

from backend.batch_safety import make_limited_engine  # noqa: E402
from backend.ingest_v2 import store  # noqa: E402

NARROW = ("FC", "FCA", "SCC")
WIDE = ("FC", "FCA", "SCC", "RPD", "RAD")
CONSTRAINT = "case_versions_court_check"

CURRENT_CHECKS = text(
    "SELECT c.conname, pg_get_constraintdef(c.oid) FROM pg_constraint c "
    "JOIN pg_class t ON t.oid = c.conrelid JOIN pg_namespace n ON n.oid = t.relnamespace "
    "WHERE n.nspname = 'ingest_v2' AND t.relname = 'case_versions' AND c.contype = 'c' "
    "AND pg_get_constraintdef(c.oid) LIKE '%court%' ORDER BY 1"
)
PER_COURT = text(
    "SELECT court, count(*) FROM ingest_v2.case_versions GROUP BY court ORDER BY court"
)


def courts_in(definition: str) -> tuple[str, ...]:
    """The court codes named in a check definition, in order."""
    import re

    return tuple(re.findall(r"'([A-Z]+)'", definition))


def check_sql(courts: tuple[str, ...]) -> str:
    listed = ", ".join(f"'{c}'" for c in courts)
    return (
        f"ALTER TABLE ingest_v2.case_versions DROP CONSTRAINT {{name}}, "
        f"ADD CONSTRAINT {CONSTRAINT} CHECK (court IN ({listed}))"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    act = parser.add_mutually_exclusive_group()
    act.add_argument("--apply", action="store_true", help="widen (default: dry run)")
    act.add_argument("--undo", action="store_true", help="put the original check back")
    parser.add_argument("--database-url", default=None)
    parser.add_argument(
        "--site-dir",
        default=None,
        help="use the site's own database login, read from its settings in this folder (never printed)",
    )
    args = parser.parse_args()
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    engine = make_limited_engine(
        url, statement_timeout_ms=60_000, application_name="ilit-ingest-v2-courts"
    )
    with engine.connect() as conn:
        if not store.schema_exists(conn):
            print("STOP: ingest_v2 does not exist. Nothing changed.")
            return 2
        checks = list(conn.execute(CURRENT_CHECKS))
        per_court = {court: n for court, n in conn.execute(PER_COURT)}
        conn.rollback()
        for name, definition in checks:
            print(f"current check {name}: {definition}")
        print("versions per court:", per_court or "{}")
        if len(checks) != 1:
            print(
                f"STOP: expected one court check, found {len(checks)}. Nothing changed."
            )
            return 2
        name, definition = checks[0]
        current = courts_in(definition)
        if not (args.apply or args.undo):
            print(
                "dry run: nothing changed (--apply widens to FC, FCA, SCC, RPD, RAD; --undo puts FC, FCA, SCC back)"
            )
            return 0
        want_from, want_to = (NARROW, WIDE) if args.apply else (WIDE, NARROW)
        if set(current) != set(want_from):
            print(
                f"STOP: the current check names {current}, not {want_from}. Nothing changed."
            )
            return 2
        if args.undo and any(per_court.get(c, 0) for c in ("RPD", "RAD")):
            print(
                "STOP: RPD or RAD versions are stored; undo those runs first. Nothing changed."
            )
            return 2
        with conn.begin():
            conn.exec_driver_sql(check_sql(want_to).format(name=name))
        (new_definition,) = [d for _, d in conn.execute(CURRENT_CHECKS)]
        conn.rollback()
        print(f"now: {CONSTRAINT}: {new_definition}")
        return 0 if set(courts_in(new_definition)) == set(want_to) else 3


if __name__ == "__main__":
    raise SystemExit(main())
