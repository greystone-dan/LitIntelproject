"""Create the two empty ingest_v2 metadata tables from backend/ingest_v2/metadata_schema.sql.

DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), whether the ingest_v2 section
exists, whether the two tables already exist, and the SHA-256 of metadata_schema.sql.

--apply runs metadata_schema.sql in ONE transaction (all of it or nothing) and lists the tables created. It needs
Daniel's typed yes, and --expect-sha256 equal to the file hash named in that post. It creates new, empty objects
only, in ingest_v2 only. Undo (also needs his yes, while the tables are empty or after undoing their runs):
    DROP TABLE ingest_v2.case_metadata; DROP TABLE ingest_v2.metadata_runs;

Usage:
    python scripts/ingest_v2_metadata_create_tables.py --site-dir C:\\ilit\\app [--apply --expect-sha256 HASH]
    python scripts/ingest_v2_metadata_create_tables.py --all-fields --site-dir C:\\ilit\\app [--apply --expect-sha256 HASH]
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import text

from backend.batch_safety import make_limited_engine
from backend.ingest_v2 import metadata_all_store, metadata_store, store

SCHEMA_FILE = PROJECT_ROOT / "backend" / "ingest_v2" / "metadata_schema.sql"
ALL_SCHEMA_FILE = PROJECT_ROOT / "backend" / "ingest_v2" / "metadata_all_schema.sql"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="create (default: dry run)")
    parser.add_argument(
        "--all-fields",
        action="store_true",
        help="create the all-fields tables (metadata_all_schema.sql: metadata_all_runs, case_metadata_all) instead",
    )
    parser.add_argument("--expect-sha256", default=None, help="with --apply: metadata_schema.sql must have this hash")
    parser.add_argument("--database-url", default=None)
    parser.add_argument(
        "--site-dir",
        default=None,
        help="use the site's own database login, read from its settings in this folder (never printed)",
    )
    args = parser.parse_args()
    schema_file = ALL_SCHEMA_FILE if args.all_fields else SCHEMA_FILE
    tables = metadata_all_store if args.all_fields else metadata_store
    sql = schema_file.read_text(encoding="utf-8")
    digest = hashlib.sha256(schema_file.read_bytes()).hexdigest()
    if args.apply and not args.expect_sha256:
        raise SystemExit("--apply needs --expect-sha256 (the schema file hash in the approval post)")
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    print(f"{schema_file.name} sha256:", digest)
    engine = make_limited_engine(url, statement_timeout_ms=60_000, application_name="ilit-ingest-v2-metadata-tables")
    with engine.connect() as conn:
        user, db, may_create = conn.execute(
            text(
                "SELECT current_user, current_database(), "
                "CASE WHEN EXISTS (SELECT 1 FROM information_schema.schemata WHERE schema_name = 'ingest_v2') "
                "THEN has_schema_privilege('ingest_v2', 'CREATE') ELSE false END"
            )
        ).one()
        section = store.schema_exists(conn)
        existing = tables.tables_exist(conn) if section else []
        conn.rollback()
        print(
            f"connected as {user} to {db}; ingest_v2 exists: {section}; may create tables in it: {may_create}; "
            f"metadata tables already there: {', '.join(existing) or 'none'}"
        )
        if not args.apply:
            print("dry run: nothing created (use --apply --expect-sha256 HASH)")
            return 0
        if args.expect_sha256.lower() != digest:
            print(f"STOP: {schema_file.name} hash differs from the approved one. Nothing created.")
            return 2
        if not section:
            print("STOP: the ingest_v2 section does not exist. Nothing created.")
            return 2
        if existing:
            print(f"STOP: {', '.join(existing)} already exist(s). Nothing created.")
            return 2
        if not may_create:
            print(f"STOP: {user} may not create tables in ingest_v2. Nothing created.")
            return 2
        with conn.begin():
            conn.exec_driver_sql(sql)
        created = tables.tables_exist(conn)
        rows = {
            t: conn.execute(text(f"SELECT count(*) FROM ingest_v2.{t}")).scalar_one() for t in created
        }
        conn.rollback()
        print(f"created {len(created)} tables: " + ", ".join(f"{t} ({n} rows)" for t, n in rows.items()))
        return 0 if len(created) == 2 and not any(rows.values()) else 3


if __name__ == "__main__":
    raise SystemExit(main())
