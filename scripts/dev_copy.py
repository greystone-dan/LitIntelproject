"""Set up the dev copy of the site beside the live one (backend/dev_copy.py). DRY RUN unless --apply is given.

    settings  write the dev folder's .env from the live one: same display settings and database, its own folders and
              secrets, no AI keys, no database password yet. Values are never printed.
    files     copy the newest search, filter and points files (and any --extra file) into the dev copy's own search
              folder, plus the data folders git does not hold. Nothing is added to the live folders.
    login     create the read-only database login ilit_dev and put it in the dev .env. --apply needs Daniel's typed
              yes; --undo drops the login again. The password is never printed.
    set       add the Cloudflare Access values or the experiment list to the dev .env (KEY=VALUE).

    python scripts/dev_copy.py settings --live-dir C:\\ilit\\app --dev-dir C:\\ilit\\dev --index-dir D:\\ilit_dev_index
    python scripts/dev_copy.py files --live-dir C:\\ilit\\app --dev-dir C:\\ilit\\dev --index-dir D:\\ilit_dev_index [--extra F]
    python scripts/dev_copy.py login --live-dir C:\\ilit\\app --dev-dir C:\\ilit\\dev [--apply | --undo [--apply]]
    python scripts/dev_copy.py set --dev-dir C:\\ilit\\dev ILIT_ACCESS_AUD=... [--apply]
"""

from __future__ import annotations

import argparse
import random
import re
import secrets
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.engine import make_url

from backend.ingest_v2 import store

ROLE = "ilit_dev"
SCHEMAS = ("public", "ingest_v2")
# Never carried from the live settings into the dev copy.
DROPPED = re.compile(
    r"^(OPENAI_|ANTHROPIC_|CANLII_API_KEY$|GITHUB_TOKEN$|DATABASE_URL$|POSTGRES_USER$|POSTGRES_PASSWORD$"
    r"|CASELIBRARY_ACCESS_PASSWORD$|ILIT_MEMBER_PASSWORD_HASH$|ILIT_HOME_ACCESS_|ILIT_CLAUDE_TEST_|ILIT_DEV_TOKEN_"
    r"|ILIT_ACCESS_|ILIT_OWNER_EMAILS$|ILIT_CLAUDE_TOKEN_IDS$)"
)
SETTABLE = ("ILIT_ACCESS_TEAM_DOMAIN", "ILIT_ACCESS_AUD", "ILIT_OWNER_EMAILS", "ILIT_CLAUDE_TOKEN_IDS", "ILIT_EXPERIMENTS")
GIT_IGNORED_DATA = ("data/position_learned", "data/roadmap_internal.json")


def _key(line: str) -> str | None:
    match = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
    return match.group(1) if match else None


def dev_env(live_lines: list[str], database_url: str, index_dir: str, dev_dir: str) -> tuple[list[str], list[str], list[str]]:
    """The dev .env lines, the names left out and the names set. ``live_lines`` later lines win, as dotenv reads them."""
    url = make_url(database_url)
    own = {
        "ILIT_DEV_COPY": "1",
        "ILIT_EXPERIMENTS": "all",
        "APP_PORT": "8002",
        "POSTGRES_HOST": url.host or "localhost",
        "POSTGRES_PORT": str(url.port or 5432),
        "POSTGRES_DB": url.database or "",
        "DB_POOL_SIZE": "3",
        "DB_MAX_OVERFLOW": "3",
        "ILIT_VIEW_SECRET": secrets.token_urlsafe(48),
        "ILIT_SEARCH_INDEX_DIR": str(index_dir),
        "ILIT_BUG_REPORT_DIR": str(Path(dev_dir) / "data" / "bug_reports"),
        "ILIT_USAGE_LOG": "0",
        "ILIT_MEMBER_LOGIN": "0",
    }
    kept, left_out = [], []
    for line in live_lines:
        name = _key(line)
        if name and DROPPED.match(name):
            left_out.append(name)
        elif not (name and name in own):
            kept.append(line)
    added = [f"{name}='{value}'" for name, value in own.items()]
    return kept + added, sorted(set(left_out)), sorted(own)


def set_values(env_file: Path, values: dict[str, str]) -> None:
    lines = [line for line in env_file.read_text(encoding="utf-8").splitlines() if _key(line) not in values]
    lines += [f"{name}='{value}'" for name, value in values.items()]
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def newest_files(index_dir: Path) -> list[Path]:
    """What the site would use from a search folder: the newest search build, filters build and points file."""
    found = []
    search = sorted((p.parent for p in index_dir.glob("*/meta.json")), reverse=True)
    filters = sorted((p.parent for p in index_dir.glob("filters-*/filters.json")), reverse=True)
    points = sorted(index_dir.glob("points-*.sqlite"), reverse=True)
    for group in (search, filters, points):
        if group:
            found.append(group[0])
    return found


def size_of(path: Path) -> tuple[int, int]:
    files = [p for p in path.rglob("*") if p.is_file()] if path.is_dir() else [path]
    return len(files), sum(p.stat().st_size for p in files)


def copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True)
    else:
        shutil.copy2(source, target)
    if size_of(source) != size_of(target):
        raise SystemExit(f"STOP: {target} differs from {source} after the copy")


def role_statements(database: str) -> list[str]:
    """Everything the login gets: read, nothing else. The password is set separately."""
    out = [
        f"CREATE ROLE {ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 8 PASSWORD :password",
        f"ALTER ROLE {ROLE} SET default_transaction_read_only = on",
        f"ALTER ROLE {ROLE} SET statement_timeout = '60s'",
        f'GRANT CONNECT ON DATABASE "{database}" TO {ROLE}',
    ]
    for schema in SCHEMAS:
        out += [
            f"GRANT USAGE ON SCHEMA {schema} TO {ROLE}",
            f"GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {ROLE}",
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} GRANT SELECT ON TABLES TO {ROLE}",
        ]
    return out


_TABLES = """SELECT n.nspname, c.relname, pg_total_relation_size(c.oid) FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r','p','v','m','f') AND n.nspname = ANY(:schemas) ORDER BY 1, 2"""
_WRITABLE = """SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r','p','v','m','f') AND n.nspname NOT IN ('pg_catalog','information_schema')
AND n.nspname NOT LIKE 'pg\\_%' AND has_schema_privilege(:role, n.oid, 'USAGE')
AND has_table_privilege(:role, c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE')"""


def _role_exists(connection) -> bool:
    return connection.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": ROLE}).scalar() is not None


def login(args) -> int:
    from sqlalchemy import create_engine

    url = store.site_database_url(args.live_dir)
    database = make_url(url).database
    env_file = Path(args.dev_dir) / ".env"
    engine = create_engine(url, hide_parameters=True)
    print(f"site login: {store.describe_url(url)}")
    if args.undo:
        with engine.begin() as c:
            exists = _role_exists(c)
            print(f"{ROLE} exists: {exists}\nwould run: DROP OWNED BY {ROLE}; DROP ROLE {ROLE}")
            if args.apply and exists:
                c.execute(text(f"DROP OWNED BY {ROLE}"))
                c.execute(text(f"DROP ROLE {ROLE}"))
                print("dropped")
        return 0
    with engine.begin() as c:
        exists = _role_exists(c)
        tables = c.execute(text(_TABLES), {"schemas": list(SCHEMAS)}).all()
    print(f"{ROLE} exists: {exists}")
    print(f"tables and views it will read: {len(tables)}")
    largest = sorted(tables, key=lambda row: row[2], reverse=True)[:20]
    print("20 largest: " + ", ".join(f"{s}.{n}" for s, n, _ in largest))
    print("20 random: " + ", ".join(f"{s}.{n}" for s, n, _ in random.sample(tables, min(20, len(tables)))))
    print("statements:\n  " + "\n  ".join(role_statements(database)).replace(":password", "'****'"))
    if not args.apply:
        print("DRY RUN: nothing changed")
        return 0
    if exists:
        raise SystemExit(f"STOP: {ROLE} already exists")
    if not env_file.is_file():
        raise SystemExit(f"STOP: {env_file} is missing; run the settings step first")
    if len(tables) != args.expect_tables:
        raise SystemExit(f"STOP: {len(tables)} tables, --expect-tables says {args.expect_tables}")
    password = secrets.token_urlsafe(32)
    with engine.begin() as c:
        from psycopg2.extensions import encrypt_password

        # Only the scrambled form is sent, so the password cannot appear in the database server's log.
        hashed = encrypt_password(password, ROLE, c.connection.driver_connection, "scram-sha-256")
        for statement in role_statements(database):
            c.exec_driver_sql(statement.replace(":password", f"'{hashed}'").replace("%", "%%"))
        writable = c.execute(text(_WRITABLE), {"role": ROLE}).scalar()
        if writable:
            raise SystemExit(f"STOP: {ROLE} could write {writable} tables (a grant to everyone exists); rolled back")
    set_values(env_file, {"POSTGRES_USER": ROLE, "POSTGRES_PASSWORD": password})
    with create_engine(make_url(url).set(username=ROLE, password=password), hide_parameters=True).connect() as c:
        readable = sum(
            c.execute(text("SELECT has_table_privilege(:t, 'SELECT')"), {"t": f'"{s}"."{n}"'}).scalar() for s, n, _ in tables
        )
        read_only = c.execute(text("SHOW default_transaction_read_only")).scalar()
    print(f"created. readable: {readable} of {len(tables)}; writable: 0; read only: {read_only}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("settings", "files", "login", "set"))
    parser.add_argument("values", nargs="*", help="set: KEY=VALUE")
    parser.add_argument("--live-dir")
    parser.add_argument("--dev-dir", required=True)
    parser.add_argument("--index-dir", help="the dev copy's own search folder")
    parser.add_argument("--extra", action="append", default=[], help="files: also put this file in the dev search folder")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--undo", action="store_true", help="login: drop the login")
    parser.add_argument("--expect-tables", type=int, help="login --apply: the table count from the dry run")
    args = parser.parse_args(argv)
    dev = Path(args.dev_dir)
    env_file = dev / ".env"

    if args.step == "set":
        values = dict(item.split("=", 1) for item in args.values)
        if not values or set(values) - set(SETTABLE):
            raise SystemExit(f"set takes only: {', '.join(SETTABLE)}")
        print(f"would set in {env_file}: {', '.join(values)}")
        if args.apply:
            set_values(env_file, values)
            print("set")
        return 0
    if not args.live_dir:
        raise SystemExit("--live-dir is required")
    live = Path(args.live_dir)
    if live.resolve() == dev.resolve():
        raise SystemExit("STOP: the dev folder is the live folder")
    if args.step == "login":
        return login(args)
    if not args.index_dir:
        raise SystemExit("--index-dir is required")
    index = Path(args.index_dir)
    live_env = dotenv_values(live / ".env")
    live_env.update(dotenv_values(live / "backend" / ".env"))
    live_index = live_env.get("ILIT_SEARCH_INDEX_DIR") or ""
    if live_index and Path(live_index).resolve() == index.resolve():
        raise SystemExit("STOP: the dev search folder is the live search folder")

    if args.step == "settings":
        lines = []
        for source in (live / ".env", live / "backend" / ".env"):
            if source.is_file():
                lines += source.read_text(encoding="utf-8-sig").splitlines()
        new, left_out, own = dev_env(lines, store.site_database_url(str(live)), str(index), str(dev))
        print(f"left out of the dev settings: {', '.join(left_out) or 'nothing'}\nset for the dev copy: {', '.join(own)}")
        if args.apply:
            if env_file.exists():
                raise SystemExit(f"STOP: {env_file} already exists")
            dev.mkdir(parents=True, exist_ok=True)
            env_file.write_text("\n".join(new) + "\n", encoding="utf-8")
            print(f"written: {env_file}")
        else:
            print("DRY RUN: nothing written")
        return 0

    if not live_index:
        raise SystemExit("STOP: the live settings name no search folder")
    plan = [(p, index / p.name) for p in newest_files(Path(live_index))]
    plan += [(Path(p), index / Path(p).name) for p in args.extra]
    plan += [(live / name, dev / name) for name in GIT_IGNORED_DATA if (live / name).exists()]
    total = 0
    for source, target in plan:
        count, size = size_of(source)
        total += size
        print(f"{source} -> {target}: {count} files, {size} bytes")
    drive = index
    while not drive.exists():
        drive = drive.parent
    print(f"total {total} bytes; free where it goes: {shutil.disk_usage(drive).free} bytes")
    if not args.apply:
        print("DRY RUN: nothing copied")
        return 0
    for source, target in plan:
        copy(source, target)
    print(f"copied {len(plan)} items; sizes match")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
