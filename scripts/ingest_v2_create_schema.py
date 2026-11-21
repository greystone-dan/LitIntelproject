"""Create the ingest_v2 database section from backend/ingest_v2/schema.sql (plan: chunking-v2, step 4).

DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), whether that login may create
a schema in this database, whether ingest_v2 already exists, and the SHA-256 of schema.sql.

--apply runs schema.sql in ONE transaction (all of it or nothing) and lists the tables created. It needs Daniel's
typed yes, and --expect-sha256 equal to the schema file hash named in that post. It creates new objects only and
touches no other schema. Undo (also needs his yes, while the section is empty or after undoing its runs):
    DROP SCHEMA ingest_v2 CASCADE;

Usage:
    python scripts/ingest_v2_create_schema.py --site-dir C:\\ilit\\app [--apply --expect-sha256 HASH]
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import text  # noqa: E402

from backend.batch_safety import make_limited_engine  # noqa: E402
from backend.ingest_v2 import store  # noqa: E402

SCHEMA_FILE = PROJECT_ROOT / "backend" / "ingest_v2" / "schema.sql"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--apply", action="store_true", help="create (default: dry run)"
    )
    parser.add_argument(
        "--expect-sha256",
        default=None,
        help="with --apply: schema.sql must have this hash",
    )
    parser.add_argument("--database-url", default=None)
    parser.add_argument(
        "--site-dir",
        default=None,
        help="use the site's own database login, read from its settings in this folder (never printed)",
    )
    args = parser.parse_args()
    sql = SCHEMA_FILE.read_text(encoding="utf-8")
    digest = hashlib.sha256(SCHEMA_FILE.read_bytes()).hexdigest()
    if args.apply and not args.expect_sha256:
        raise SystemExit(
            "--apply needs --expect-sha256 (the schema.sql hash in the approval post)"
        )
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    print("schema.sql sha256:", digest)
    engine = make_limited_engine(
        url, statement_timeout_ms=60_000, application_name="ilit-ingest-v2-schema"
    )
    with engine.connect() as conn:
        user, db, may_create = conn.execute(
            text(
                "SELECT current_user, current_database(), has_database_privilege(current_database(), 'CREATE')"
            )
        ).one()
        exists = store.schema_exists(conn)
        conn.rollback()
        print(
            f"connected as {user} to {db}; may create a schema: {may_create}; ingest_v2 exists: {exists}"
        )
        if not args.apply:
            print("dry run: nothing created (use --apply --expect-sha256 HASH)")
            return 0
        if args.expect_sha256.lower() != digest:
            print(
                "STOP: schema.sql hash differs from the approved one. Nothing created."
            )
            return 2
        if exists:
            print("STOP: ingest_v2 already exists. Nothing created.")
            return 2
        if not may_create:
            print(f"STOP: {user} may not create a schema here. Nothing created.")
            return 2
        with conn.begin():
            conn.exec_driver_sql(sql)
        tables = [
            row[0]
            for row in conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = 'ingest_v2' ORDER BY 1"
                )
            )
        ]
        conn.rollback()
        print(f"created ingest_v2 with {len(tables)} tables: {', '.join(tables)}")
        return 0 if len(tables) == 7 else 3


if __name__ == "__main__":
    raise SystemExit(main())
