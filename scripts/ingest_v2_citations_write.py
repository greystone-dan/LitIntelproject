"""Store the pipeline v3 citation reader's output for FC, FCA and SCC in ingest_v2 (baseline run), insert-only.

Two steps. The reader runs once, in step 1.

STEP 1, PLAN (default; reads only, writes no database row): reads every FC, FCA and SCC decision with text from public.cases
(SELECT only; the read-only login is enough), runs backend/ingest_v2/citations.py on it exactly as
scripts/ingest_v2_citations_offline.py does, and writes one line per decision to --plan-out (jsonl.gz). It prints the
PREDICTED counts, the plan file's SHA-256 and fingerprint, the 20 largest decisions, 20 random rows, the first and last row
and the lowest and highest confidence rows (--dry-run-file saves that output). With a login that can see ingest_v2 (the
site's own) it also checks each decision against its stored version and paragraphs, and says how many rows would be written.
--cases-csv FILE (id, court, citation, date, language, full_text) reads a CSV instead of the database, for tests.

STEP 2, --apply (needs the site login, the four tables from ingest_v2_citations_create_tables.py and Daniel's typed yes to a
post naming this command, the commit and the predicted numbers): reads --plan-file back, stops unless its SHA-256 and
fingerprint equal the approved ones and the recounted numbers equal --expect-*, stops on any decision whose stored version was
made from different text, then inserts the run and all rows in ONE transaction, counts what it wrote and rolls everything back
on any difference from the prediction. The script holds no UPDATE and no DELETE. Rows of decisions with no ingest_v2 version
cannot be written yet; they are counted (--expect-no-version N, default 0).
Undo: scripts/ingest_v2_citations_undo.py --run-id R --apply --expect-citations N ... (its own typed yes).

    python scripts/ingest_v2_citations_write.py --site-dir C:\\ilit\\app --code-commit SHA --workers 6 --plan-out PLAN.jsonl.gz --dry-run-file out.txt
    python scripts/ingest_v2_citations_write.py --site-dir C:\\ilit\\app --code-commit SHA --apply --plan-file PLAN.jsonl.gz --expect-plan-sha256 H1 \\
        --expect-fingerprint H2 --expect-decisions D --expect-citations N --expect-gaps G --undo-file undo.txt
"""

from __future__ import annotations

import argparse
import csv
import multiprocessing
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import bindparam, text

from backend.batch_safety import lower_process_priority, make_limited_engine
from backend.ingest_v2 import citation_store as cs, store
from backend.ingest_v2.chunker import CHUNKER_VERSION
from backend.ingest_v2.runlib import module_file_sha256

BATCH = 25  # decisions per work item
SELECT_ALL_IDS = text("SELECT id FROM cases WHERE court IN :courts AND full_text IS NOT NULL AND full_text <> '' ORDER BY id").bindparams(
    bindparam("courts", expanding=True))
SELECT_BY_IDS = text("SELECT id, court, citation, date, language, full_text FROM cases WHERE id IN :ids AND court IN :courts ORDER BY id").bindparams(
    bindparam("ids", expanding=True), bindparam("courts", expanding=True))

LINES: list[str] = []


def say(line: str = "") -> None:
    print(line)
    LINES.append(line)


def _init_worker() -> None:
    lower_process_priority()


def items_from_csv(path: str, courts: tuple[str, ...]):
    csv.field_size_limit(10**9)
    batch = []
    with open(path, encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            court = (row.get("court") or "").upper()
            if court not in courts or not (row.get("full_text") or "").strip():
                continue
            batch.append((int(row["id"]), court, row.get("citation"), row.get("date") or None, row.get("language") or None, row["full_text"]))
            if len(batch) >= BATCH:
                yield batch
                batch = []
    if batch:
        yield batch


def items_from_db(conn, ids: list[int], courts: tuple[str, ...]):
    for i in range(0, len(ids), BATCH):
        rows = conn.execute(SELECT_BY_IDS, {"ids": ids[i:i + BATCH], "courts": list(courts)}).fetchall()
        conn.rollback()
        yield [(r.id, r.court, r.citation, r.date.isoformat() if r.date else None, r.language, r.full_text) for r in rows]


def parse_counts(args) -> dict:
    return {k: v for k, v in (("decisions", args.expect_decisions), ("citations", args.expect_citations), ("gaps", args.expect_gaps)) if v is not None}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--courts", default=",".join(cs.BASE_SCOPE), help="FC,FCA,SCC (the baseline tables) or RPD,RAD (the irb_ tables); never mixed")
    ap.add_argument("--code-commit", required=True)
    ap.add_argument("--note", default=None)
    ap.add_argument("--workers", type=int, default=1, help="reader processes for step 1 (the reader is slow: about 0.3 s per FC decision, 1.4 s per long SCC one)")
    ap.add_argument("--plan-out", default=None, help="step 1: where to write the plan file (jsonl.gz)")
    ap.add_argument("--cases-csv", default=None, help="step 1 from a CSV instead of the database (tests)")
    ap.add_argument("--ids", default=None, help="step 1: only these ids (a file with one id per line)")
    ap.add_argument("--dry-run-file", default=None)
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--site-dir", default=None, help="use the site's own database login, read from its settings in this folder (never printed)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--plan-file", default=None, help="--apply: the plan file the approval post names")
    ap.add_argument("--expect-plan-sha256", default=None)
    ap.add_argument("--expect-fingerprint", default=None)
    ap.add_argument("--expect-decisions", type=int, default=None)
    ap.add_argument("--expect-citations", type=int, default=None)
    ap.add_argument("--expect-gaps", type=int, default=None)
    ap.add_argument("--expect-no-version", type=int, default=0)
    ap.add_argument("--undo-file", default=None)
    args = ap.parse_args()
    courts = tuple(c.strip().upper() for c in args.courts.split(",") if c.strip())
    if not courts or not set(courts) <= set(cs.SCOPE):
        raise SystemExit("scope is FC, FCA, SCC, RPD and RAD only")
    cs.use_tables(courts)
    if args.apply:
        need = (args.plan_file, args.expect_plan_sha256, args.expect_fingerprint, args.expect_decisions, args.expect_citations, args.expect_gaps, args.undo_file)
        if any(v is None for v in need):
            raise SystemExit("--apply needs --plan-file, --expect-plan-sha256, --expect-fingerprint, --expect-decisions, --expect-citations, --expect-gaps and --undo-file")
        if not (args.database_url or args.site_dir):
            raise SystemExit("--apply needs a database login (--database-url or --site-dir)")
    elif not args.plan_out:
        raise SystemExit("step 1 needs --plan-out")
    from backend.ingest_v2 import citations as reader

    reader_sha = module_file_sha256(reader)
    say(f"citation reader {reader.CITATIONS_VERSION} (citations.py sha256 {reader_sha}), chunker {CHUNKER_VERSION}, code commit {args.code_commit}, "
        f"{'APPLY' if args.apply else 'plan / dry run'}, courts {','.join(courts)}")
    say("priority: " + lower_process_priority())
    engine = None
    if args.database_url or args.site_dir:
        url = store.resolve_url(args.database_url, args.site_dir)
        say("database login: " + store.describe_url(url))
        engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-citations-write")

    # ---- step 1: read and plan ----
    if not args.apply:
        t0 = time.time()
        writer = cs.PlanWriter(args.plan_out)
        tally = cs.Tally()
        selection = ""
        conn = engine.connect() if (engine is not None and not args.cases_csv) else None
        try:
            if args.cases_csv:
                batches = items_from_csv(args.cases_csv, courts)
                selection = f"CSV {Path(args.cases_csv).name}"
            else:
                if conn is None:
                    raise SystemExit("step 1 needs a database login or --cases-csv")
                if args.ids:
                    ids = sorted({int(x) for x in Path(args.ids).read_text(encoding="utf-8").split()})
                    selection = f"ids file {Path(args.ids).name} ({len(ids)} ids)"
                else:
                    ids = [r[0] for r in conn.execute(SELECT_ALL_IDS, {"courts": list(courts)})]
                    conn.rollback()
                    selection = f"all decisions with text in {','.join(courts)} ({len(ids)} ids)"
                batches = items_from_db(conn, ids, courts)
            say("selection: " + selection)
            done = 0
            if args.workers > 1:
                with multiprocessing.Pool(args.workers, initializer=_init_worker) as pool:
                    for recs in pool.imap(cs.read_batch, batches):
                        for rec in recs:
                            writer.add(rec); tally.add(rec)
                        done += len(recs)
                        if done % 1000 < BATCH:
                            print(f"  read {done} decisions, {time.time() - t0:.0f}s", flush=True)
            else:
                for b in batches:
                    for rec in cs.read_batch(b):
                        writer.add(rec); tally.add(rec)
                    done += len(b)
                    if done % 1000 < BATCH:
                        print(f"  read {done} decisions, {time.time() - t0:.0f}s", flush=True)
        finally:
            fingerprint = writer.close()
            if conn is not None:
                conn.close()
        say(f"read {tally.decisions} decisions in {time.time() - t0:.0f}s")
        plan_sha = cs.file_sha256(args.plan_out)
        for line in cs.report_lines(tally, args.plan_out, plan_sha, fingerprint, reader.CITATIONS_VERSION, reader_sha):
            say(line)
        problems = []
        if engine is not None and not args.cases_csv:
            with engine.connect() as conn:
                missing = cs.tables_ready(conn)
                conn.rollback()
                if missing:
                    say(f"database check against ingest_v2: skipped, this login lacks or cannot see {', '.join(missing)} (needs the site login and the new tables)")
                else:
                    res = cs.resolve(conn, list(cs.read_plan(args.plan_out)))
                    conn.rollback()
                    for line in res.lines:
                        say(line)
                    problems += cs.resolve_problems(res)
                    if len(res.no_version) != args.expect_no_version:
                        problems.append(f"{len(res.no_version)} decisions have no current version (expected {args.expect_no_version})")
        say("\nPROBLEMS: " + ("; ".join(problems) if problems else "none"))
        say("dry run: nothing written to the database")
        if args.dry_run_file:
            Path(args.dry_run_file).write_text("\n".join(LINES) + "\n", encoding="utf-8")
        return 1 if problems else 0

    # ---- step 2: apply ----
    plan_sha = cs.file_sha256(args.plan_file)
    fingerprint = cs.plan_fingerprint(args.plan_file)
    if plan_sha != args.expect_plan_sha256.lower() or fingerprint != args.expect_fingerprint.lower():
        say(f"STOP: plan file sha256 {plan_sha} / fingerprint {fingerprint} differ from the approved ones. Nothing written.")
        return 2
    records = list(cs.read_plan(args.plan_file))
    tally = cs.Tally()
    for rec in records:
        tally.add(rec)
    c = tally.counts()
    want = {"decisions": args.expect_decisions, "citations": args.expect_citations, "gaps": args.expect_gaps}
    if {k: c[k] for k in want} != want:
        say(f"STOP: the plan holds {({k: c[k] for k in want})}, the approval says {want}. Nothing written.")
        return 2
    if c["failed_decisions"] or set(c["by_court"]) - set(courts):
        say(f"STOP: {c['failed_decisions']} failed decisions or courts outside {courts} in the plan. Nothing written.")
        return 2
    with engine.connect() as conn:
        missing = cs.tables_ready(conn)
        conn.rollback()
        if missing:
            say(f"STOP: ingest_v2 lacks {', '.join(missing)}. Nothing written.")
            return 2
        res = cs.resolve(conn, records)
        conn.rollback()
        for line in res.lines:
            say(line)
        problems = cs.resolve_problems(res)
        if len(res.no_version) != args.expect_no_version:
            problems.append(f"{len(res.no_version)} decisions have no current version (expected {args.expect_no_version})")
        if problems:
            say("STOP: " + "; ".join(problems) + ". Nothing written.")
            return 2
        dup = conn.execute(text(f"SELECT count(*) FROM ingest_v2.{cs.N.runs} WHERE state <> 'undone' AND source LIKE :s"), {"s": f"%{plan_sha}%"}).scalar_one()
        conn.rollback()
        if dup:
            say("STOP: a run from this exact plan file already exists and is not undone. Nothing written.")
            return 2
        predicted = {"citation_decisions": res.written_decisions, "case_citations": res.written_rows, "citation_gaps": res.written_gaps}
        source = f"{Path(args.plan_file).name} sha256 {plan_sha} fingerprint {fingerprint}"
        scope = f"{','.join(courts)} (every decision with text at the plan's read time)"
        say(f"PREDICTED to write: {predicted}; by kind {dict(sorted(res.kinds.items()))}; by status {dict(sorted(res.statuses.items()))}")
        with conn.begin():
            made = cs.insert_run_and_rows(
                conn, records, res, tally, code_commit=args.code_commit, source=source, scope=scope, note=args.note,
                reader_version=reader.CITATIONS_VERSION, reader_sha=reader_sha, chunker_version=CHUNKER_VERSION,
                decisions_planned=c["decisions"], citations_planned=c["citations"])
            run_id = made["run_id"]
            actual = cs.run_counts(conn, run_id)
            kinds, stat = cs.run_status_kind_counts(conn, run_id)
            if actual != predicted:
                raise SystemExit(f"STOP: counted {actual} after writing, predicted {predicted}. Rolled back, nothing kept.")
            if kinds != dict(sorted(res.kinds.items())) or stat != dict(sorted(res.statuses.items())):
                raise SystemExit(f"STOP: by kind {kinds} / by status {stat} after writing differ from the prediction {dict(res.kinds)} / {dict(res.statuses)}. Rolled back, nothing kept.")
        say(f"ACTUAL run {run_id}: {actual}; by kind {kinds}; by status {stat}; actual = predicted. Not written (no decision version yet): {len(res.no_version)} decisions")
    Path(args.undo_file).write_text(
        f"run_id {run_id}\nrows {actual}\nundo (dry run first): python scripts/ingest_v2_citations_undo.py --site-dir C:\\ilit\\app --run-id {run_id}\n"
        f"undo apply (needs Daniel's typed yes): python scripts/ingest_v2_citations_undo.py --site-dir C:\\ilit\\app --run-id {run_id} --apply "
        f"--expect-decisions {actual['citation_decisions']} --expect-citations {actual['case_citations']} --expect-gaps {actual['citation_gaps']}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
