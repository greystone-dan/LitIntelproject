"""Store how each decision ended (outcome reader 3.1.1) for FC, FCA, SCC, RPD and RAD in ingest_v2.case_outcomes.

DRY RUN BY DEFAULT: it reads the decisions (SELECT on public.cases), reads each with the outcome reader exactly as
scripts/ingest_v2_outcome_dry_run.py does, compares with the rows already in use (if the tables exist), and prints
what it WOULD insert: per court the count of granted, dismissed and granted in part and how many carry the doubt
flag; the fingerprint of all the answers; the 20 largest decisions, 20 fixed random decisions, and the lowest and
highest ids. Nothing is written. A dry run works with the read-only login.

--apply inserts, insert-only, into ingest_v2.case_outcomes and ingest_v2.outcome_runs only (never public.*, never
an existing row; this script holds no statement that changes or removes a row). It needs the two tables
(scripts/ingest_v2_outcome_create_tables.py) and Daniel's typed yes to a post naming this command, the commit and
the predicted count. --expect-rows N (required) stops it before writing unless the count of rows to insert equals
N; --expect-results-sha256 H stops it unless the answers have that fingerprint. The whole run is ONE transaction:
the run row and every decision row are stored together or not at all, and the rows are counted before it is
kept. Every decision is stored with its answer; a doubtful answer is stored with flagged = true.
Undo: scripts/ingest_v2_outcome_undo.py --run-id R (saved to --undo-file).

--results-csv FILE only prints the fingerprint of a dry-run CSV report (columns id, court, answer, flag, why): no
database is opened.

Usage:
    python scripts/ingest_v2_outcome_write.py --database-url URL --code-commit SHA --dry-run-file out.txt
    python scripts/ingest_v2_outcome_write.py --site-dir C:\\ilit\\app --code-commit SHA --apply --expect-rows N --expect-results-sha256 H --undo-file undo.txt
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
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
from backend.ingest_v2 import outcome_store as ost
from backend.ingest_v2 import store
from backend.ingest_v2.outcome_ending import OUTCOME_VERSION

SELECT_ALL_IDS = text(
    "SELECT id FROM cases WHERE court IN :courts AND full_text IS NOT NULL AND full_text <> '' ORDER BY id"
).bindparams(bindparam("courts", expanding=True))
SELECT_BY_IDS = text(
    "SELECT id, court, citation, full_text FROM cases WHERE id IN :ids AND full_text IS NOT NULL AND full_text <> '' ORDER BY id"
).bindparams(bindparam("ids", expanding=True))

LINES: list[str] = []


def say(line: str = "") -> None:
    print(line)
    LINES.append(line)


def csv_results_sha256(path: str) -> tuple[int, str]:
    """Rows and fingerprint of a dry-run CSV report, computed the same way as outcome_store.results_sha256."""
    csv.field_size_limit(10**9)
    with open(path, newline="", encoding="utf-8") as fh:
        rows = [(int(r["id"]), r["court"], r["answer"], 1 if r["flag"] == "True" else 0, r["why"]) for r in csv.DictReader(fh)]
    lines = [",".join(str(x) for x in row) for row in sorted(rows)]
    return len(rows), hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def show(m: ost.OutcomeRow) -> str:
    r = m.row
    mark = "FLAG" if r["flagged"] else "    "
    return f"  {r['court']:<3} id {r['case_id']:<6} {(r['citation'] or '')[:28]:<28} {r['source_length']:>7} chars  {r['outcome']:<15} {mark} {r['reason']}"


def summary(rows: list[ost.OutcomeRow]) -> None:
    say("  court   rows  granted  dismissed  in part  flagged  flag %")
    by_court = collections.defaultdict(list)
    for m in rows:
        by_court[m.court].append(m.row)
    for court, part in [(c, by_court[c]) for c in ost.SCOPE if by_court[c]] + [("ALL", [m.row for m in rows])]:
        n = len(part)
        count = collections.Counter(r["outcome"] for r in part)
        flagged = sum(r["flagged"] for r in part)
        say(
            f"  {court:<4} {n:>6}  {count['granted']:>7}  {count['dismissed']:>9}  {count['granted_in_part']:>7}  "
            f"{flagged:>7}  {100 * flagged / n if n else 0:>5.1f}%"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--courts", default=",".join(ost.SCOPE), help="which courts (default FC, FCA, SCC, RPD, RAD)")
    parser.add_argument("--code-commit", default=None, help="the commit this code was unpacked from")
    parser.add_argument("--note", default=None)
    parser.add_argument("--apply", action="store_true", help="write (default: dry run, nothing written)")
    parser.add_argument("--expect-rows", type=int, default=None, help="with --apply: stop unless this many rows to insert")
    parser.add_argument("--expect-results-sha256", default=None, help="stop unless the answers to insert have this fingerprint")
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--max-duty", type=float, default=0.5, help="share of time the reading may spend working (0-1)")
    parser.add_argument("--health-url", default=None, help="pause while this URL answers slowly (the site's /health)")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--site-dir", default=None, help="use the site's own database login from its settings in this folder (never printed)")
    parser.add_argument("--report", default=None, help="write one CSV row per decision")
    parser.add_argument("--dry-run-file", default=None, help="save everything printed to this file")
    parser.add_argument("--undo-file", default=None, help="with --apply: save the exact undo command to this file")
    parser.add_argument("--results-csv", default=None, help="only print the fingerprint of this dry-run CSV report")
    args = parser.parse_args()

    if args.results_csv:
        n, digest = csv_results_sha256(args.results_csv)
        print(f"{Path(args.results_csv).name}: {n} rows, results sha256 {digest}")
        return 0
    if not args.code_commit:
        raise SystemExit("--code-commit is required")
    courts = [c.strip().upper() for c in args.courts.split(",") if c.strip()]
    if not courts or any(c not in ost.SCOPE for c in courts):
        raise SystemExit("--courts must be among FC, FCA, SCC, RPD and RAD")
    if args.apply and args.expect_rows is None:
        raise SystemExit("--apply needs --expect-rows N (the count from the dry run in the approval post)")
    if not 0 < args.max_duty < 1:
        raise SystemExit("--max-duty must be between 0 and 1")
    url = store.resolve_url(args.database_url, args.site_dir)
    say("database login: " + store.describe_url(url))
    say("priority: " + lower_process_priority())
    say(
        f"outcome reader {OUTCOME_VERSION} (outcome_ending.py sha256 {ost.reader_sha256()}) over outcome.py sha256 "
        f"{ost.base_sha256()}, code commit {args.code_commit}, {'APPLY' if args.apply else 'dry run'}, table ingest_v2.case_outcomes"
    )
    engine = make_limited_engine(url, statement_timeout_ms=300_000, application_name="ilit-ingest-v2-outcome-write")
    gate = HealthGate(args.health_url)

    def save() -> None:
        if args.dry_run_file:
            Path(args.dry_run_file).write_text("\n".join(LINES) + "\n", encoding="utf-8")

    with engine.connect() as conn:
        ids = [row[0] for row in conn.execute(SELECT_ALL_IDS, {"courts": courts})]
        selection = f"all decisions with text in {','.join(courts)} ({len(ids)} ids)"
        have_tables = store.schema_exists(conn) and len(ost.tables_exist(conn)) == len(ost.TABLES)
        seen_latest = ost.latest_run_id(conn) if have_tables else None
        conn.rollback()
        say("selection: " + selection)
        if not have_tables:
            if args.apply:
                raise SystemExit("the outcome tables do not exist: ingest_v2_outcome_create_tables.py first (needs Daniel's yes)")
            say("outcome tables not found: counting every decision as new")

        # Pass 1 (always): read every decision and compare with the row in use. Nothing is written.
        started = time.time()
        to_write: list[ost.OutcomeRow] = []
        everything: list[ost.OutcomeRow] = []
        same = 0
        for i in range(0, len(ids), args.batch_size):
            if not gate.wait_until_healthy():
                say("STOPPED: the site did not answer quickly. Nothing written.")
                save()
                return 2
            began = time.time()
            chunk_ids = ids[i : i + args.batch_size]
            fetched = [r for r in conn.execute(SELECT_BY_IDS, {"ids": chunk_ids}) if r.court in courts]
            current = ost.current_fingerprints(conn, chunk_ids) if have_tables else {}
            conn.rollback()
            batch = [ost.build_row(r.id, r.court, r.citation, r.full_text) for r in fetched]
            write, unchanged = ost.split_changed(batch, current)
            everything.extend(batch)
            to_write.extend(write)
            same += len(unchanged)
            time.sleep(throttle_sleep(time.time() - began, 0.0, args.max_duty))
        missing = len(ids) - len(everything)
        say(f"read {len(everything)} decisions in {time.time() - started:.1f} s" + (f"; {missing} ids no longer found with text" if missing else ""))
        if len({m.case_id for m in everything}) != len(everything):
            raise SystemExit("an id was read twice: stop")
        say()
        say("ALL DECISIONS READ (one answer per decision)")
        summary(everything)
        say()
        say(f"rows to insert: {len(to_write)}; same as the row in use (nothing written): {same}")
        digest = ost.results_sha256(to_write) if to_write else "-"
        say(f"results sha256 of the rows to insert: {digest}")
        if to_write:
            say("ROWS TO INSERT")
            summary(to_write)
            by_id = sorted(to_write, key=lambda m: m.case_id)
            samples = (
                ("20 LARGEST (by characters)", sorted(to_write, key=lambda m: (-m.row["source_length"], m.case_id))[:20]),
                ("20 RANDOM (fixed order by md5 of the id)", sorted(to_write, key=lambda m: hashlib.md5(f"outcome-dry-run{m.case_id}".encode()).hexdigest())[:20]),
                ("LOWEST AND HIGHEST ID", by_id[:1] + by_id[-1:]),
            )
            for title, rows in samples:
                say()
                say(title)
                for m in rows:
                    say(show(m))
        say()
        if args.report:
            with open(args.report, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["id", "court", "citation", "chars", "answer", "flag", "why", "action"])
                write_set = {m.case_id for m in to_write}
                for m in sorted(everything, key=lambda m: m.case_id):
                    r = m.row
                    w.writerow([m.case_id, m.court, r["citation"] or "", r["source_length"], r["outcome"], r["flagged"], r["reason"], "write" if m.case_id in write_set else "same"])
            say("report: " + args.report)

        if args.expect_results_sha256 and args.expect_results_sha256.lower() != digest:
            say("STOP: the answers differ from the expected fingerprint. Nothing written.")
            save()
            return 2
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
        if not gate.wait_until_healthy():
            say("STOPPED: the site did not answer quickly. Nothing written.")
            save()
            return 2

        # Pass 2: ONE transaction. The run row and every decision row are stored together or not at all.
        with conn.begin():
            run_id = ost.write_run(
                conn, to_write, code_commit=args.code_commit, selection=selection, decisions_planned=len(ids),
                decisions_same=same, seen_latest_run=seen_latest, note=args.note,
            )
        actual = ost.run_row_count(conn, run_id)
        conn.rollback()
        say(f"outcome run {run_id} stored")
        say(f"predicted rows {len(to_write)}, actual rows in the database {actual}")
        if args.undo_file:
            Path(args.undo_file).write_text(
                f"Undo of ingest_v2 outcome run {run_id} (needs Daniel's typed yes):\n"
                f"  dry run:  python scripts/ingest_v2_outcome_undo.py --site-dir <site folder> --run-id {run_id}\n"
                f"  undo:     python scripts/ingest_v2_outcome_undo.py --site-dir <site folder> --run-id {run_id} --apply --expect-rows {len(to_write)}\n"
                "It removes that run's rows in ingest_v2.case_outcomes and its row in ingest_v2.outcome_runs, nothing else.\n",
                encoding="utf-8",
            )
            say("undo command saved: " + args.undo_file)
        save()
        if actual != len(to_write):
            say("DIFFERENCE between predicted and actual: stop and report.")
            return 3
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
