"""Write chunker v2 output into the ingest_v2 database section (plan: chunking-v2, steps 5 and 6).

DRY RUN BY DEFAULT: it reads the decisions (SELECT on public.cases), chunks and checks them, compares them with
what ingest_v2 already holds (if the section exists), and prints the rows it WOULD write per table and court.
Nothing is written. A dry run works with the read-only login.

--apply writes, insert-only, into ingest_v2 only (never public.*). It needs the section to exist
(backend/ingest_v2/schema.sql) and Daniel's typed yes to a post naming this command, the commit and the predicted
counts from the dry run. With --expect-versions N it stops before writing anything unless the count of new versions
equals N (the number in that post). After writing it counts the run's rows in the database and reports any
difference from the prediction. Undo: scripts/ingest_v2_undo_run.py --run-id R.

Usage:
    python scripts/ingest_v2_write.py --ids pilot_ids.csv --mode pilot --code-commit SHA [--apply --expect-versions N]
    python scripts/ingest_v2_write.py --all --mode full --code-commit SHA [--apply --expect-versions N]

The database login comes from --site-dir (the site's own settings, never printed), --database-url or DATABASE_URL. The job holds one connection, runs at low priority,
gives each statement a time limit and, with --health-url, pauses while the site answers slowly.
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

from sqlalchemy import bindparam, text  # noqa: E402

from backend.batch_safety import (  # noqa: E402
    HealthGate,
    lower_process_priority,
    make_limited_engine,
    throttle_sleep,
)
from backend.ingest_v2 import CHUNKER_VERSION  # noqa: E402
from backend.ingest_v2 import store  # noqa: E402

SELECT_BY_IDS = text(
    "SELECT id, court, citation, full_text FROM cases WHERE id IN :ids "
    "AND court IN :scope AND full_text IS NOT NULL AND full_text <> '' ORDER BY id"
).bindparams(
    bindparam("ids", expanding=True),
    bindparam("scope", value=list(store.SCOPE), expanding=True),
)
SELECT_ALL_IDS = text(
    "SELECT id FROM cases WHERE court IN :courts AND full_text IS NOT NULL AND full_text <> '' ORDER BY id"
).bindparams(bindparam("courts", expanding=True))


def read_ids(path: str) -> list[int]:
    """Ids from a CSV with an "id" column, or a file with one id per line."""
    with open(path, encoding="utf-8") as fh:
        first = fh.readline()
        fh.seek(0)
        if "id" in [c.strip().lower() for c in first.split(",")]:
            ids = [
                int(row["id"])
                for row in csv.DictReader(fh)
                if row.get("id", "").strip()
            ]
        else:
            ids = [int(line.strip()) for line in fh if line.strip()]
    if len(set(ids)) != len(ids):
        raise SystemExit(f"{path}: an id is listed twice")
    return ids


def file_sha256(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--ids", help="CSV with an id column, or one id per line")
    which.add_argument(
        "--all", action="store_true", help="every FC, FCA and SCC decision with text"
    )
    parser.add_argument(
        "--courts",
        default="FC,FCA,SCC",
        help="with --all: which courts (default FC, FCA and SCC)",
    )
    parser.add_argument("--mode", choices=["pilot", "full", "redo"], required=True)
    parser.add_argument(
        "--code-commit", required=True, help="the commit this code was unpacked from"
    )
    parser.add_argument("--note", default=None)
    parser.add_argument(
        "--apply", action="store_true", help="write (default: dry run, nothing written)"
    )
    parser.add_argument(
        "--expect-versions",
        type=int,
        default=None,
        help="with --apply: stop unless this many new versions",
    )
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument(
        "--max-duty",
        type=float,
        default=0.5,
        help="share of time the job may spend working (0-1)",
    )
    parser.add_argument(
        "--health-url",
        default=None,
        help="pause while this URL answers slowly (the site's /health)",
    )
    parser.add_argument("--database-url", default=None)
    parser.add_argument(
        "--site-dir",
        default=None,
        help="use the site's own database login, read from its settings in this folder (never printed)",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="write one CSV row per decision (status, written or same)",
    )
    args = parser.parse_args()

    courts = [c.strip().upper() for c in args.courts.split(",") if c.strip()]
    if not courts or any(c not in store.SCOPE for c in courts):
        raise SystemExit("--courts must be among FC, FCA, SCC, RPD and RAD")
    if args.apply and args.expect_versions is None:
        raise SystemExit(
            "--apply needs --expect-versions N (the count from the dry run in the approval post)"
        )
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))

    print("priority:", lower_process_priority())
    print(
        f"chunker {CHUNKER_VERSION}, code commit {args.code_commit}, mode {args.mode}, {'APPLY' if args.apply else 'dry run'}"
    )
    engine = make_limited_engine(
        url, statement_timeout_ms=300_000, application_name="ilit-ingest-v2-write"
    )
    gate = HealthGate(args.health_url)

    with engine.connect() as conn:
        if args.ids:
            ids = read_ids(args.ids)
            selection = f"ids file {Path(args.ids).name} sha256 {file_sha256(args.ids)} ({len(ids)} ids)"
        else:
            ids = [row[0] for row in conn.execute(SELECT_ALL_IDS, {"courts": courts})]
            selection = (
                f"all decisions with text in {','.join(courts)} ({len(ids)} ids)"
            )
        conn.rollback()
        has_schema = store.schema_exists(conn)
        conn.rollback()
        print("selection:", selection)
        if not has_schema:
            if args.apply:
                raise SystemExit(
                    "the ingest_v2 section does not exist: apply backend/ingest_v2/schema.sql first (needs Daniel's yes)"
                )
            print("ingest_v2 section not found: counting every decision as new")

        allowed = store.allowed_courts(conn) if has_schema else set(store.SCOPE)
        conn.rollback()
        # Pass 1 (always): chunk, check, compare. Nothing is written.
        started = time.time()
        predicted: collections.Counter = collections.Counter()
        status_by_court: dict[str, collections.Counter] = collections.defaultdict(
            collections.Counter
        )
        decisions_new = decisions_same = 0
        to_write_ids: list[int] = []
        courts_to_write: set[str] = set()
        report_rows: list[list] = []
        found = 0
        for i in range(0, len(ids), args.batch_size):
            chunk_ids = ids[i : i + args.batch_size]
            batch = [
                store.build_rows(r.id, r.court, r.citation, r.full_text)
                for r in conn.execute(SELECT_BY_IDS, {"ids": chunk_ids})
            ]
            current = store.current_fingerprints(conn, chunk_ids) if has_schema else {}
            conn.rollback()
            found += len(batch)
            write, same = store.split_changed(batch, current)
            for rows in write:
                predicted.update(rows.counts())
                to_write_ids.append(rows.case_id)
                courts_to_write.add(rows.court)
            write_set = {rows.case_id for rows in write}
            for rows in batch:
                status_by_court[rows.court][rows.status] += 1
                report_rows.append(
                    [
                        rows.case_id,
                        rows.citation,
                        rows.court,
                        rows.status,
                        "write" if rows.case_id in write_set else "same",
                        len(rows.paragraphs),
                        len(rows.headings),
                        json.dumps([f["code"] for f in rows.version["flags"]]),
                    ]
                )
            decisions_new += len(write)
            decisions_same += len(same)
        missing = len(ids) - found
        print(
            f"read and chunked {found} decisions in {time.time() - started:.1f}s"
            + (
                f"; {missing} ids not found or outside FC/FCA/SCC/RPD/RAD or without text"
                if missing
                else ""
            )
        )
        for court in sorted(status_by_court):
            print(
                f"  {court}: "
                + ", ".join(
                    f"{k} {v}" for k, v in sorted(status_by_court[court].items())
                )
            )
        print(
            f"new versions to write: {decisions_new}; same as current (nothing written): {decisions_same}"
        )
        print(
            "predicted rows:",
            json.dumps({k: predicted.get(k, 0) for k in store.ROW_TABLES}),
        )
        if args.report:
            with open(args.report, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(
                    [
                        "id",
                        "citation",
                        "court",
                        "status",
                        "action",
                        "paragraphs",
                        "headings",
                        "flags",
                    ]
                )
                w.writerows(report_rows)
            print("report:", args.report)
        # Batches commit one by one, so a court the live section refuses must stop the run before it starts.
        refused = sorted(courts_to_write - allowed) if has_schema else []
        if refused:
            print(
                f"STOP: ingest_v2 does not accept {', '.join(refused)} yet "
                "(scripts/ingest_v2_widen_courts.py, needs Daniel's yes). Nothing written."
            )
            return 2
        if not args.apply:
            print("dry run: nothing written (use --apply with --expect-versions N)")
            return 0
        if decisions_new != args.expect_versions:
            print(
                f"STOP: {decisions_new} new versions, expected {args.expect_versions}. Nothing written."
            )
            return 2
        if decisions_new == 0:
            print(
                "nothing to write: every decision is the same as its current version. No run created."
            )
            return 0

        # Pass 2: write, batch by batch, each batch its own transaction.
        with conn.begin():
            run_id = store.start_run(
                conn,
                mode=args.mode,
                code_commit=args.code_commit,
                selection=selection,
                decisions_planned=len(ids),
                note=args.note,
            )
        print(f"run {run_id} started")
        written: collections.Counter = collections.Counter()
        state = "failed"
        try:
            for i in range(0, len(to_write_ids), args.batch_size):
                if not gate.wait_until_healthy():
                    raise RuntimeError("the site stayed slow or down: stopping")
                t0 = time.time()
                chunk_ids = to_write_ids[i : i + args.batch_size]
                with conn.begin():
                    batch = [
                        store.build_rows(r.id, r.court, r.citation, r.full_text)
                        for r in conn.execute(SELECT_BY_IDS, {"ids": chunk_ids})
                    ]
                    current = store.current_fingerprints(conn, chunk_ids)
                    write, _ = store.split_changed(batch, current)
                    if len(write) != len(chunk_ids):
                        raise RuntimeError(
                            "decisions changed since the comparison pass: stopping"
                        )
                    written.update(store.write_batch(conn, run_id, write))
                done = min(i + args.batch_size, len(to_write_ids))
                print(f"  written {done}/{len(to_write_ids)}")
                time.sleep(throttle_sleep(time.time() - t0, 0.0, args.max_duty))
            state = "finished"
        finally:
            with conn.begin():
                store.finish_run(
                    conn,
                    run_id,
                    state=state,
                    decisions_written=written["case_versions"],
                    decisions_same=decisions_same,
                    rows_written=dict(written),
                )
            print(f"run {run_id} {state}")
        with conn.begin():
            actual = store.run_row_counts(conn, run_id)
        print("actual rows in the database:", json.dumps(actual))
        diffs = {
            k: (predicted.get(k, 0), actual.get(k, 0))
            for k in store.ROW_TABLES
            if predicted.get(k, 0) != actual.get(k, 0)
        }
        if actual["case_current"] != decisions_new:
            diffs["case_current"] = (decisions_new, actual["case_current"])
        if diffs:
            print(
                "DIFFERENCE between predicted and actual (predicted, actual):",
                json.dumps(diffs),
            )
            print(
                f"Stop and report. Undo: python scripts/ingest_v2_undo_run.py --run-id {run_id}"
            )
            return 3
        print("predicted and actual counts match")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
