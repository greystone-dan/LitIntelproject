"""Dry run of the outcome reader (how the case ended) over FC, FCA, SCC, RPD and RAD decisions. READ ONLY.

It reads the decisions (SELECT on public.cases, nothing else), reads each with outcome reader 3.1.0
(backend/ingest_v2/outcome_ending.py over outcome.py) and prints what a later write WOULD store: per court the
count of granted, dismissed and granted in part, how many answers carry the doubt flag, and why; then the 20
largest decisions, 20 fixed random decisions, and the lowest and highest ids, each with its answer and flag.
This script cannot write: it has no apply option and holds no INSERT, UPDATE, DELETE or DDL statement. It works
with the read-only login. Writing the answers anywhere is a separate script and needs Daniel's typed yes.

Usage:
    python scripts/ingest_v2_outcome_dry_run.py --site-dir C:\\ilit\\app --code-commit SHA --dry-run-file out.txt --report rows.csv
    python scripts/ingest_v2_outcome_dry_run.py --cases-csv CASES.csv --code-commit SHA   (no database: columns id, court, citation, full_text)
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

from backend.ingest_v2 import outcome, outcome_ending

SCOPE = ("FC", "FCA", "SCC", "RPD", "RAD")
LINES: list[str] = []


def say(line: str = "") -> None:
    LINES.append(line)
    print(line)


def sha256_of(module) -> str:
    return hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()


def read_row(case_id, court, citation, text) -> dict:
    try:
        answer, flag, why = outcome_ending.final_answer(text or "", court, outcome)
    except Exception as exc:  # one bad decision must not stop the run; it is counted and shown
        answer, flag, why = "dismissed", True, "exception:" + type(exc).__name__
    return {"id": int(case_id), "court": court, "citation": citation or "", "chars": len(text or ""), "answer": answer, "flag": bool(flag), "why": why}


def from_database(args, courts):
    from sqlalchemy import bindparam, text

    from backend.batch_safety import HealthGate, lower_process_priority, make_limited_engine, throttle_sleep
    from backend.ingest_v2 import store

    select_ids = text(
        "SELECT id FROM cases WHERE court IN :courts AND full_text IS NOT NULL AND full_text <> '' ORDER BY id"
    ).bindparams(bindparam("courts", expanding=True))
    select_rows = text(
        "SELECT id, court, citation, full_text FROM cases WHERE id IN :ids AND full_text IS NOT NULL AND full_text <> '' ORDER BY id"
    ).bindparams(bindparam("ids", expanding=True))
    url = store.resolve_url(args.database_url, args.site_dir)
    say("database login: " + store.describe_url(url))
    say("priority: " + lower_process_priority())
    engine = make_limited_engine(url, statement_timeout_ms=300_000, application_name="ilit-ingest-v2-outcome-dry-run")
    gate = HealthGate(args.health_url)
    with engine.connect() as conn:
        ids = [row[0] for row in conn.execute(select_ids, {"courts": courts})]
        conn.rollback()
        say(f"selection: all decisions with text in {','.join(courts)} ({len(ids)} ids)")
        for i in range(0, len(ids), args.batch_size):
            if not gate.wait_until_healthy():
                raise SystemExit("STOPPED: the site did not answer quickly. Nothing was written (this script cannot write).")
            began = time.time()
            fetched = list(conn.execute(select_rows, {"ids": ids[i : i + args.batch_size]}))
            conn.rollback()
            for r in fetched:
                if r.court in courts:
                    yield read_row(r.id, r.court, r.citation, r.full_text)
            time.sleep(throttle_sleep(time.time() - began, 0.0, args.max_duty))


def from_csv(path, courts):
    csv.field_size_limit(10**9)
    say(f"selection: file {Path(path).name} sha256 {hashlib.sha256(Path(path).read_bytes()).hexdigest()}, courts {','.join(courts)}")
    with open(path, encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            court = (row.get("court") or "").upper()
            if court in courts:
                yield read_row(row["id"], court, row.get("citation"), row.get("full_text"))


def show(row: dict) -> str:
    mark = "FLAG" if row["flag"] else "    "
    return f"  {row['court']:<3} id {row['id']:<6} {row['citation'][:28]:<28} {row['chars']:>7} chars  {row['answer']:<15} {mark} {row['why']}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--courts", default=",".join(SCOPE))
    parser.add_argument("--code-commit", required=True, help="the commit this code was unpacked from")
    parser.add_argument("--cases-csv", default=None, help="read decisions from this CSV instead of the database")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--site-dir", default=None, help="use the site's own database login from its settings in this folder (never printed)")
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--max-duty", type=float, default=0.5, help="share of time the job may spend working (0-1)")
    parser.add_argument("--health-url", default=None, help="pause while this URL answers slowly (the site's /health)")
    parser.add_argument("--report", default=None, help="write one CSV row per decision")
    parser.add_argument("--dry-run-file", default=None, help="save everything printed to this file")
    args = parser.parse_args()
    courts = [c.strip().upper() for c in args.courts.split(",") if c.strip()]
    if not courts or any(c not in SCOPE for c in courts):
        raise SystemExit("--courts must be among FC, FCA, SCC, RPD and RAD")

    say(
        f"outcome reader {outcome_ending.OUTCOME_VERSION} (outcome_ending.py sha256 {sha256_of(outcome_ending)}) over "
        f"{outcome.OUTCOME_VERSION} (outcome.py sha256 {sha256_of(outcome)}), code commit {args.code_commit}, DRY RUN, read only"
    )
    started = time.time()
    rows = list(from_csv(args.cases_csv, courts) if args.cases_csv else from_database(args, courts))
    say(f"read {len(rows)} decisions in {round(time.time() - started, 1)} s")
    if len({r["id"] for r in rows}) != len(rows):
        raise SystemExit("an id was read twice: stopping")

    say("")
    say("WOULD STORE (one answer per decision; nothing is written by this script)")
    say(f"  {'court':<5} {'rows':>6} {'granted':>8} {'dismissed':>10} {'in part':>8} {'flagged':>8} {'flag %':>7}")
    for court in courts + ["ALL"]:
        part = [r for r in rows if court == "ALL" or r["court"] == court]
        if not part:
            continue
        n = collections.Counter(r["answer"] for r in part)
        flagged = sum(r["flag"] for r in part)
        say(f"  {court:<5} {len(part):>6} {n['granted']:>8} {n['dismissed']:>10} {n['granted_in_part']:>8} {flagged:>8} {100 * flagged / len(part):>6.1f}%")
    say("")
    say("WHY (reason code of each answer; flagged ones marked)")
    for court in courts:
        why = collections.Counter((r["why"], r["flag"]) for r in rows if r["court"] == court)
        for (code, flag), count in sorted(why.items(), key=lambda kv: -kv[1]):
            say(f"  {court:<3} {count:>6}  {'FLAG' if flag else '    '} {code}")
    say("")
    say("20 LARGEST (by characters)")
    for r in sorted(rows, key=lambda r: (-r["chars"], r["id"]))[:20]:
        say(show(r))
    say("")
    say("20 RANDOM (fixed: lowest md5 of 'outcome-dry-run' + id)")
    for r in sorted(rows, key=lambda r: hashlib.md5(f"outcome-dry-run{r['id']}".encode()).hexdigest())[:20]:
        say(show(r))
    say("")
    say("LOWEST AND HIGHEST id PER COURT")
    for court in courts:
        part = sorted((r for r in rows if r["court"] == court), key=lambda r: r["id"])
        if part:
            say(show(part[0]))
            say(show(part[-1]))
    say("")
    say(f"rows that a write would insert: {len(rows)} (one per decision). dry run: nothing written.")
    if args.report:
        with open(args.report, "w", newline="", encoding="utf-8") as out:
            writer = csv.writer(out)
            writer.writerow(["id", "court", "citation", "chars", "answer", "flag", "why"])
            for r in sorted(rows, key=lambda r: r["id"]):
                writer.writerow([r["id"], r["court"], r["citation"], r["chars"], r["answer"], r["flag"], r["why"]])
        say(f"report: {args.report} ({len(rows)} rows)")
    if args.dry_run_file:
        Path(args.dry_run_file).write_text("\n".join(LINES) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
