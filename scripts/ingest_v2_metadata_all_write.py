"""Write every metadata field for FC, FCA, SCC, RPD and RAD decisions into ingest_v2.case_metadata_all.

DRY RUN BY DEFAULT: it reads the decisions (SELECT on public.cases), reads each with the metadata reader exactly
as the offline test script does, compares with the rows already in use (if the tables exist), and prints what it
WOULD insert: counts per court and per field (filled, held), the 20 largest rows, 20 fixed random rows, and the
lowest and highest rows. Nothing is written. A dry run works with the read-only login. --dry-run-file saves that
output; --report writes one CSV row per decision with every field.

--apply inserts, insert-only, into ingest_v2.case_metadata_all and metadata_all_runs only (never public.*, never
an existing row). It needs the two tables (scripts/ingest_v2_metadata_create_tables.py --all-fields) and Daniel's
typed yes to a post naming this command, the commit and the predicted count. With --expect-rows N it stops before
writing anything unless the count of rows to insert equals N. After writing it counts the run's rows and reports
any difference. Undo: scripts/ingest_v2_metadata_undo.py --all-fields --run-id R.

A field in doubt is left empty and named in held_fields (see backend/ingest_v2/metadata_all_store.py).

Usage:
    python scripts/ingest_v2_metadata_all_write.py --site-dir C:\\ilit\\app --code-commit SHA --dry-run-file out.txt
    python scripts/ingest_v2_metadata_all_write.py --site-dir C:\\ilit\\app --code-commit SHA --apply --expect-rows N
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import bindparam, text

from backend.batch_safety import (
    HealthGate,
    lower_process_priority,
    make_limited_engine,
    throttle_sleep,
)
from backend.ingest_v2 import CHUNKER_VERSION, store
from backend.ingest_v2 import metadata_all_store as mas
from backend.ingest_v2.metadata import METADATA_VERSION

SELECT_BY_IDS = text(
    "SELECT id, court, citation, date, docket_number, language, full_text FROM cases WHERE id IN :ids "
    "AND court IN :scope AND full_text IS NOT NULL AND full_text <> '' ORDER BY id"
).bindparams(bindparam("ids", expanding=True), bindparam("scope", value=list(mas.SCOPE), expanding=True))
SELECT_ALL_IDS = text(
    "SELECT id FROM cases WHERE court IN :courts AND full_text IS NOT NULL AND full_text <> '' ORDER BY id"
).bindparams(bindparam("courts", expanding=True))

# fields shown in the printed samples (every field is in the CSV report and the table)
SHOWN = ("docket", "decision_date", "author", "panel_judge", "panel_member", "party", "counsel", "solicitor", "outcome")

LINES: list[str] = []


def say(line: str = "") -> None:
    print(line)
    LINES.append(line)


def show(m: mas.MetadataRow) -> str:
    r = m.row
    bits = [f"{n} {mas.values(r, n)}" for n in SHOWN if r["fields"].get(n)]
    return f"id {r['case_id']} | {r['court']} | {r['citation']} | {r['status']} | " + " | ".join(bits) + f" | held {r['held_fields'] or '-'}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--courts", default=",".join(mas.SCOPE), help="which courts (default FC, FCA, SCC, RPD, RAD)")
    parser.add_argument("--ids", default=None, help="only these ids: a file with one id per line (default: every decision with text)")
    parser.add_argument("--code-commit", required=True, help="the commit this code was unpacked from")
    parser.add_argument("--note", default=None)
    parser.add_argument("--apply", action="store_true", help="write (default: dry run, nothing written)")
    parser.add_argument("--expect-rows", type=int, default=None, help="with --apply: stop unless this many rows to insert")
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--max-duty", type=float, default=0.5, help="share of time the job may spend working (0-1)")
    parser.add_argument("--health-url", default=None, help="pause while this URL answers slowly (the site's /health)")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--site-dir", default=None, help="use the site's own database login from its settings in this folder (never printed)")
    parser.add_argument("--report", default=None, help="write one CSV row per decision, every field")
    parser.add_argument("--dry-run-file", default=None, help="save everything printed to this file")
    parser.add_argument("--undo-file", default=None, help="with --apply: save the exact undo command to this file")
    args = parser.parse_args()

    courts = [c.strip().upper() for c in args.courts.split(",") if c.strip()]
    if not courts or any(c not in mas.SCOPE for c in courts):
        raise SystemExit("--courts must be among FC, FCA, SCC, RPD and RAD")
    if args.apply and args.expect_rows is None:
        raise SystemExit("--apply needs --expect-rows N (the count from the dry run in the approval post)")
    url = store.resolve_url(args.database_url, args.site_dir)
    say("database login: " + store.describe_url(url))
    say("priority: " + lower_process_priority())
    say(
        f"metadata reader {METADATA_VERSION} (metadata.py sha256 {mas.reader_sha256()}), chunker {CHUNKER_VERSION}, "
        f"code commit {args.code_commit}, {'APPLY' if args.apply else 'dry run'}, table ingest_v2.case_metadata_all"
    )
    engine = make_limited_engine(url, statement_timeout_ms=300_000, application_name="ilit-ingest-v2-metadata-all-write")
    gate = HealthGate(args.health_url)

    with engine.connect() as conn:
        if args.ids:
            ids = [int(x) for x in Path(args.ids).read_text(encoding="utf-8").split()]
            if len(set(ids)) != len(ids):
                raise SystemExit(f"{args.ids}: an id is listed twice")
            digest = hashlib.sha256(Path(args.ids).read_bytes()).hexdigest()
            selection = f"ids file {Path(args.ids).name} sha256 {digest} ({len(ids)} ids), courts {','.join(courts)}"
        else:
            ids = [row[0] for row in conn.execute(SELECT_ALL_IDS, {"courts": courts})]
            selection = f"all decisions with text in {','.join(courts)} ({len(ids)} ids)"
        conn.rollback()
        have_tables = store.schema_exists(conn) and len(mas.tables_exist(conn)) == len(mas.TABLES)
        conn.rollback()
        say("selection: " + selection)
        if not have_tables:
            if args.apply:
                raise SystemExit("the all-fields tables do not exist: create_tables --all-fields first (needs Daniel's yes)")
            say("all-fields tables not found: counting every decision as new")

        # Pass 1 (always): read, check, compare. Nothing is written.
        started = time.time()
        to_write: list[mas.MetadataRow] = []
        same = found = 0
        status_by_court: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        filled: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        held: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        report_rows: list[list] = []
        for i in range(0, len(ids), args.batch_size):
            chunk_ids = ids[i : i + args.batch_size]
            fetched = [r for r in conn.execute(SELECT_BY_IDS, {"ids": chunk_ids}) if r.court in courts]
            batch = [
                mas.build_row(r.id, r.court, r.citation, r.full_text, r.date.isoformat() if r.date else None, r.language)
                for r in fetched
            ]
            current = mas.current_fingerprints(conn, chunk_ids) if have_tables else {}
            conn.rollback()
            found += len(batch)
            write, unchanged = mas.split_changed(batch, current)
            to_write.extend(write)
            same += len(unchanged)
            write_set = {m.case_id for m in write}
            for r, m in zip(fetched, batch):
                row = m.row
                status_by_court[m.court][row["status"]] += 1
                filled[m.court].update(row["fields"].keys())
                held[m.court].update(row["held_fields"])
                report_rows.append(
                    [m.case_id, row["citation"], m.court, row["status"], "write" if m.case_id in write_set else "same"]
                    + [row["docket_number"] or "", row["decision_date"] or "", row["judge"] or "", "|".join(row["held_fields"])]
                    + ["|".join(mas.values(row, n)) for n in ("party", "counsel", "solicitor")]
                    + [r.docket_number or "", r.date or "", json.dumps(row["flags"], ensure_ascii=False), json.dumps(row["fields"], ensure_ascii=False)]
                )
        missing = len(ids) - found
        say(f"read {found} decisions in {time.time() - started:.1f}s" + (f"; {missing} ids not found, outside the courts asked for, or without text" if missing else ""))
        for court in sorted(status_by_court):
            n = sum(status_by_court[court].values())
            say(f"  {court} ({n}): " + ", ".join(f"{k} {v}" for k, v in sorted(status_by_court[court].items())))
            for name in sorted(set(filled[court]) | set(held[court])):
                say(f"      {name}: filled {filled[court][name]}, held {held[court][name]}")
        say(f"rows to insert: {len(to_write)}; same as the row in use (nothing written): {same}")
        say("rows to insert per court: " + json.dumps(dict(sorted(collections.Counter(m.court for m in to_write).items()))))

        def order(m: mas.MetadataRow) -> str:
            return hashlib.md5(f"{m.case_id}meta-all-write-sample".encode()).hexdigest()

        def size(m: mas.MetadataRow) -> int:
            return sum(len(v) for v in m.row["fields"].values())

        by_id = sorted(to_write, key=lambda m: m.case_id)
        samples = (
            ("20 largest (most values stored)", sorted(to_write, key=lambda m: (-size(m), m.case_id))[:20]),
            ("20 random (fixed order by md5 of the id)", sorted(to_write, key=order)[:20]),
            ("lowest and highest id", by_id[:1] + by_id[-1:]),
            ("fewest values stored", sorted(to_write, key=lambda m: (size(m), m.case_id))[:5]),
        )
        for title, rows in samples:
            say()
            say(title + ":")
            for m in rows:
                say("  " + show(m))
        say()

        if args.report:
            with open(args.report, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(
                    ["id", "citation", "court", "status", "action", "docket_number", "decision_date", "judge", "held_fields",
                     "parties", "counsel", "solicitors", "cases_docket_number", "cases_date", "flags", "fields_json"]
                )
                w.writerows(report_rows)
            say("report: " + args.report)

        def save() -> None:
            if args.dry_run_file:
                Path(args.dry_run_file).write_text("\n".join(LINES) + "\n", encoding="utf-8")

        if not args.apply:
            say("dry run: nothing written (use --apply with --expect-rows N)")
            save()
            return 0
        if len(to_write) != args.expect_rows:
            say(f"STOP: {len(to_write)} rows to insert, expected {args.expect_rows}. Nothing written.")
            save()
            return 2
        if not to_write:
            say("nothing to write: every decision is the same as its row in use. No run created.")
            save()
            return 0

        # Pass 2: insert, batch by batch, each batch its own transaction.
        with conn.begin():
            run_id = mas.start_run(conn, code_commit=args.code_commit, selection=selection, decisions_planned=len(ids), note=args.note)
        say(f"all-fields metadata run {run_id} started")
        if args.undo_file:
            Path(args.undo_file).write_text(
                f"Undo of ingest_v2 all-fields metadata run {run_id} (needs Daniel's typed yes):\n"
                f"  dry run:  python scripts/ingest_v2_metadata_undo.py --all-fields --site-dir <site folder> --run-id {run_id}\n"
                f"  undo:     python scripts/ingest_v2_metadata_undo.py --all-fields --site-dir <site folder> --run-id {run_id} --apply --expect-rows {len(to_write)}\n"
                "It deletes that run's rows in ingest_v2.case_metadata_all and nothing else.\n",
                encoding="utf-8",
            )
        written = 0
        state = "failed"
        try:
            for i in range(0, len(to_write), args.batch_size):
                if not gate.wait_until_healthy():
                    raise RuntimeError("the site stayed slow or down: stopping")
                t0 = time.time()
                batch = to_write[i : i + args.batch_size]
                with conn.begin():
                    current = mas.current_fingerprints(conn, [m.case_id for m in batch])
                    write, _ = mas.split_changed(batch, current)
                    if len(write) != len(batch):
                        raise RuntimeError("rows changed since the comparison pass: stopping")
                    written += mas.write_batch(conn, run_id, write)
                print(f"  written {written}/{len(to_write)}")
                time.sleep(throttle_sleep(time.time() - t0, 0.0, args.max_duty))
            state = "finished"
        finally:
            with conn.begin():
                mas.finish_run(conn, run_id, state=state, rows_written=written, decisions_same=same)
            say(f"all-fields metadata run {run_id} {state}")
        actual = mas.run_row_count(conn, run_id)
        conn.rollback()
        say(f"predicted rows {len(to_write)}, actual rows in the database {actual}")
        save()
        if actual != len(to_write):
            say("DIFFERENCE between predicted and actual: stop and report.")
            return 3
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
