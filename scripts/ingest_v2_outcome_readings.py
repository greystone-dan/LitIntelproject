"""Read and store how every FC, FCA and SCC decision ended (ingest_v2.outcome_readings), with outcome reader 4.

Three commands, each a DRY RUN unless --apply is given. --apply needs Daniel's typed yes in the PC thread.

  create-tables  creates the two empty tables of backend/ingest_v2/outcome_reading_schema.sql, in one transaction.
                 --apply needs --expect-sha256, the hash of that file as named in the approval post.
  store          reads every decision (SELECT on public.cases), compares it with the row in use, and prints what it would
                 insert: counts per court and kind, how many are flagged for a person to check, the fingerprint of all
                 the readings, the 20 largest, 20 fixed random decisions and the lowest and highest ids.
                 --apply inserts them in ONE transaction, only if the count and the fingerprint equal --expect-rows and
                 --expect-results-sha256, then counts the rows again. No existing row is changed.
                 --compare FILE says how many readings equal an earlier report (matched by court and citation).
  undo           counts the rows of the latest run. --apply --expect-rows N deletes that run's rows and its run row.

    python scripts/ingest_v2_outcome_readings.py create-tables --site-dir C:\\ilit\\app
    python scripts/ingest_v2_outcome_readings.py store --site-dir C:\\ilit\\app --code-commit SHA --output out.txt --report rows.csv
    python scripts/ingest_v2_outcome_readings.py undo --site-dir C:\\ilit\\app --run-id R
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import bindparam, text  # noqa: E402
from sqlalchemy.engine import Connection  # noqa: E402

from backend.batch_safety import HealthGate, lower_process_priority, make_limited_engine, throttle_sleep  # noqa: E402
from backend.ingest_v2 import outcome_reading_store as ors  # noqa: E402
from backend.ingest_v2 import store  # noqa: E402
from backend.ingest_v2.outcome_rules import READER_VERSION  # noqa: E402
from backend.ingest_v2.outcome_rules.french import load as load_french  # noqa: E402

SCHEMA_FILE = PROJECT_ROOT / "backend" / "ingest_v2" / "outcome_reading_schema.sql"
REPORT_COLUMNS = ("id", "court", "citation", "chars", "kind", "result", "flagged", "reason", "quote", "action")
COMPARED = ("kind", "result", "flagged")

SELECT_IDS = text(
    "SELECT id FROM cases WHERE court IN :courts AND full_text IS NOT NULL AND full_text <> '' ORDER BY id"
).bindparams(bindparam("courts", expanding=True))
SELECT_CASES = text("SELECT id, court, citation, full_text FROM cases WHERE id IN :ids ORDER BY id").bindparams(
    bindparam("ids", expanding=True)
)


class Printer:
    """Prints, and keeps what was printed for --output."""

    def __init__(self, path: Path | None):
        self.path, self.lines = path, []

    def __call__(self, line: str = "") -> None:
        print(line, flush=True)
        self.lines.append(line)
        if self.path:
            self.path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def connect(args: argparse.Namespace, say: Printer, timeout_ms: int) -> Connection:
    url = store.resolve_url(args.database_url, args.site_dir)
    say("database login: " + store.describe_url(url))
    return make_limited_engine(url, statement_timeout_ms=timeout_ms, application_name="ilit-ingest-v2-outcome-readings").connect()


# ---- create-tables


def create_tables(args: argparse.Namespace, say: Printer) -> int:
    digest = hashlib.sha256(SCHEMA_FILE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    say(f"{SCHEMA_FILE.name} sha256: {digest}")
    with connect(args, say, 60_000) as conn:
        section = store.schema_exists(conn)
        existing = ors.tables_exist(conn) if section else []
        may_create = section and conn.execute(text("SELECT has_schema_privilege('ingest_v2', 'CREATE')")).scalar_one()
        conn.rollback()
        say(f"ingest_v2 exists: {section}; may create tables in it: {may_create}; already there: {', '.join(existing) or 'none'}")
        if not args.apply:
            say("dry run: nothing created (use --apply --expect-sha256 HASH)")
            return 0
        if (args.expect_sha256 or "").lower() != digest:
            say("STOP: the file is not the approved one (--expect-sha256). Nothing created.")
            return 2
        if existing or not may_create:
            say("STOP: the tables are already there, or this login may not create them. Nothing created.")
            return 2
        with conn.begin():
            conn.exec_driver_sql(SCHEMA_FILE.read_text(encoding="utf-8"))
        created = ors.tables_exist(conn)
        say(f"created {len(created)} empty tables: {', '.join(created)}")
        return 0 if len(created) == len(ors.TABLES) else 3


# ---- store


def _read(decision: tuple) -> ors.ReadingRow:
    return ors.build_row(*decision)


def read_all(conn: Connection, ids: list[int], have_tables: bool, args: argparse.Namespace, say: Printer) -> tuple[list, list] | None:
    """Every decision read, and those that differ from the row in use. None if the site stopped answering quickly."""
    gate, french = HealthGate(args.health_url), load_french()
    everything: list[ors.ReadingRow] = []
    to_write: list[ors.ReadingRow] = []
    with Pool(args.processes, initializer=lower_process_priority) as pool:
        for i in range(0, len(ids), args.batch_size):
            if not gate.wait_until_healthy():
                return None
            began, chunk = time.time(), ids[i : i + args.batch_size]
            cases = conn.execute(SELECT_CASES, {"ids": chunk}).all()
            current = ors.current_fingerprints(conn, chunk) if have_tables else {}
            conn.rollback()
            decisions = [(c.id, c.court, c.citation, c.full_text, french.get((c.court, c.citation))) for c in cases]
            batch = pool.map(_read, decisions, chunksize=20)
            everything += batch
            to_write += ors.split_changed(batch, current)[0]
            if (i // args.batch_size) % 20 == 0:
                say(f"  {len(everything):,} of {len(ids):,} read")
            time.sleep(throttle_sleep(time.time() - began, 0.0, args.max_duty))
    return everything, to_write


def summary(rows: list[ors.ReadingRow], say: Printer) -> None:
    for court in ors.SCOPE:
        of_court = [row.row for row in rows if row.court == court]
        if not of_court:
            continue
        flagged = sum(r["flagged"] for r in of_court)
        say(f"  {court}: {len(of_court):,} decisions, {flagged:,} flagged to check ({100 * flagged / len(of_court):.1f}%)")
        say(f"    {'kind':<11}{'granted':>9}{'dismissed':>11}{'in part':>9}{'no result':>11}{'flagged':>9}")
        for kind in sorted({r["kind"] for r in of_court}, key=lambda kind: -sum(r["kind"] == kind for r in of_court)):
            of_kind = [r for r in of_court if r["kind"] == kind]
            count = Counter(r["result"] for r in of_kind)
            say(
                f"    {kind:<11}{count['granted']:>9,}{count['dismissed']:>11,}{count['granted_in_part']:>9,}"
                f"{count[None]:>11,}{sum(r['flagged'] for r in of_kind):>9,}"
            )


def show(row: ors.ReadingRow) -> str:
    r = row.row
    said = " ".join((r["quote"] or "").split())
    return (
        f"  {r['court']:<3} id {r['case_id']:<6} {(r['citation'] or '')[:22]:<22} {r['source_length']:>7} chars  {r['kind']} "
        f"{r['result'] or 'no result'}{' FLAGGED' if r['flagged'] else ''} ({r['reason']}) {said[:160]}"
    )


def samples(rows: list[ors.ReadingRow], say: Printer) -> None:
    by_id = sorted(rows, key=lambda row: row.case_id)
    fixed_random = sorted(rows, key=lambda row: hashlib.md5(f"outcome-readings{row.case_id}".encode()).hexdigest())
    for title, chosen in (
        ("20 LARGEST", sorted(rows, key=lambda row: (-row.row["source_length"], row.case_id))[:20]),
        ("20 RANDOM (fixed order)", fixed_random[:20]),
        ("LOWEST AND HIGHEST ID", [by_id[0], by_id[-1]]),
    ):
        say("\n" + title)
        for row in chosen:
            say(show(row))


def write_report(path: Path, everything: list[ors.ReadingRow], written: set[int]) -> None:
    with path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(REPORT_COLUMNS)
        for row in sorted(everything, key=lambda row: row.case_id):
            r = row.row
            action = "write" if row.case_id in written else "same"
            values = (r["citation"], r["source_length"], r["kind"], r["result"], r["flagged"], r["reason"], r["quote"], action)
            writer.writerow((row.case_id, row.court, *("" if value is None else value for value in values)))


def compare(path: Path, rows: list[ors.ReadingRow], say: Printer) -> None:
    """How many readings are the ones of an earlier report, matched by court and citation."""
    with path.open(newline="", encoding="utf-8") as lines:
        earlier = {(r["court"], r["citation"]): tuple(r[name] for name in COMPARED) for r in csv.DictReader(lines)}
    here = {(row.court, row.row["citation"]): tuple(str(row.row[name] or "") if name != "flagged" else str(row.row[name]) for name in COMPARED) for row in rows}
    both = [key for key in here if key in earlier]
    different = [key for key in both if here[key] != earlier[key]]
    say(f"compared with {path.name}: {len(both):,} decisions in both, {len(both) - len(different):,} the same, {len(different):,} different")
    for key in sorted(different)[:40]:
        say(f"  {key[1]}: {' '.join(earlier[key])} there, {' '.join(here[key])} here")


def undo_note(run_id: int, rows: int) -> str:
    command = f"python scripts/ingest_v2_outcome_readings.py undo --site-dir <site folder> --run-id {run_id}"
    return (
        f"Undo of ingest_v2 outcome reading run {run_id} (needs Daniel's typed yes):\n"
        f"  dry run:  {command}\n"
        f"  undo:     {command} --apply --expect-rows {rows}\n"
        "It removes that run's rows in ingest_v2.outcome_readings and its row in ingest_v2.outcome_reading_runs, nothing else.\n"
    )


def store_readings(args: argparse.Namespace, say: Printer) -> int:
    if args.apply and (args.expect_rows is None or not args.expect_results_sha256):
        raise SystemExit("--apply needs --expect-rows and --expect-results-sha256, both from the approved dry run")
    courts = [court.strip().upper() for court in args.courts.split(",")]
    if any(court not in ors.SCOPE for court in courts):
        raise SystemExit("--courts must be among FC, FCA and SCC")
    say("priority: " + lower_process_priority())
    say(f"outcome reader {READER_VERSION}, code sha256 {ors.reader_sha256()}, French file sha256 {ors.french_sha256()}")
    say(f"code commit {args.code_commit}, {'APPLY' if args.apply else 'dry run'}, table ingest_v2.outcome_readings")
    with connect(args, say, 300_000) as conn:
        ids = [row[0] for row in conn.execute(SELECT_IDS, {"courts": courts})]
        have_tables = store.schema_exists(conn) and len(ors.tables_exist(conn)) == len(ors.TABLES)
        seen_latest = ors.latest_run_id(conn) if have_tables else None
        conn.rollback()
        selection = f"all decisions with text in {','.join(courts)} ({len(ids)} ids)"
        say(f"selection: {selection}; tables there: {have_tables}")
        if args.apply and not have_tables:
            raise SystemExit("the tables do not exist: run create-tables first")
        started = time.time()
        read = read_all(conn, ids, have_tables, args, say)
        if read is None:
            say("STOPPED: the site did not answer quickly. Nothing written.")
            return 2
        everything, to_write = read
        digest = ors.results_sha256(to_write) if to_write else "-"
        say(f"read {len(everything):,} decisions in {time.time() - started:.0f} s\n\nALL DECISIONS READ")
        summary(everything, say)
        say(f"\nrows to insert: {len(to_write)}; same as the row in use: {len(everything) - len(to_write)}")
        say(f"results sha256 of the rows to insert: {digest}")
        if to_write:
            samples(to_write, say)
        if args.report:
            write_report(args.report, everything, {row.case_id for row in to_write})
        if args.compare:
            compare(args.compare, everything, say)
        if not args.apply:
            say("\ndry run: nothing written")
            return 0
        if len(to_write) != args.expect_rows or digest != args.expect_results_sha256.lower():
            say("\nSTOP: the rows are not the ones that were approved. Nothing written.")
            return 2
        with conn.begin():
            run_id = ors.write_run(
                conn,
                to_write,
                code_commit=args.code_commit,
                selection=selection,
                decisions_planned=len(ids),
                decisions_same=len(everything) - len(to_write),
                seen_latest_run=seen_latest,
                note=args.note,
            )
        actual = ors.run_row_count(conn, run_id)
        say(f"\noutcome reading run {run_id} stored: predicted {len(to_write)} rows, actual {actual}")
        if args.undo_file:
            args.undo_file.write_text(undo_note(run_id, len(to_write)), encoding="utf-8")
        return 0 if actual == len(to_write) else 3


# ---- undo


def undo(args: argparse.Namespace, say: Printer) -> int:
    with connect(args, say, 600_000) as conn:
        try:
            plan = ors.undo_plan(conn, args.run_id)
        except ValueError as error:
            say(f"cannot undo: {error}")
            return 2
        conn.rollback()
        say(f"run {args.run_id}: {plan['outcome_readings']} rows in ingest_v2.outcome_readings ({plan['rows_written']} recorded)")
        if not args.apply:
            say("dry run: nothing changed (use --apply --expect-rows N)")
            return 0
        if {plan["outcome_readings"], plan["rows_written"]} != {args.expect_rows}:
            say(f"STOP: expected {args.expect_rows} rows. Nothing changed.")
            return 2
        with conn.begin():
            ors.undo_run(conn, args.run_id)
        left = ors.run_row_count(conn, args.run_id)
        say(f"undone: {plan['outcome_readings']} rows deleted and the run row removed; rows left: {left}")
        return 0 if left == 0 else 3


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    tables = commands.add_parser("create-tables")
    tables.add_argument("--expect-sha256")
    reading = commands.add_parser("store")
    reading.add_argument("--courts", default=",".join(ors.SCOPE))
    reading.add_argument("--code-commit", required=True, help="the commit this code was taken from")
    reading.add_argument("--note")
    reading.add_argument("--expect-rows", type=int)
    reading.add_argument("--expect-results-sha256")
    reading.add_argument("--processes", type=int, default=4)
    reading.add_argument("--batch-size", type=int, default=400)
    reading.add_argument("--max-duty", type=float, default=0.8, help="share of the time spent working (0 to 1)")
    reading.add_argument("--health-url", help="pause while this address answers slowly (the site's /health)")
    reading.add_argument("--report", type=Path, help="write one CSV row per decision")
    reading.add_argument("--compare", type=Path, help="an earlier report to compare with")
    reading.add_argument("--undo-file", type=Path, help="with --apply: save the undo commands here")
    undoing = commands.add_parser("undo")
    undoing.add_argument("--run-id", type=int, required=True)
    undoing.add_argument("--expect-rows", type=int)
    for command in (tables, reading, undoing):
        command.add_argument("--apply", action="store_true", help="write (default: dry run)")
        command.add_argument("--database-url")
        command.add_argument("--site-dir", help="use the site's own database login from its settings here (never printed)")
        command.add_argument("--output", type=Path, help="also save everything printed to this file")
    args = parser.parse_args()
    say = Printer(args.output)
    return {"create-tables": create_tables, "store": store_readings, "undo": undo}[args.command](args, say)


if __name__ == "__main__":
    raise SystemExit(main())
