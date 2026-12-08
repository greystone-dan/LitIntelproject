"""Paragraph pinpoints for the resolved citations in ingest_v2 (new table beside case_citation_resolutions), insert-only.

Steps (--step):

  export  read only (SELECT), site login: writes the resolved citations that carry pinpoint words (--cites-out) and the numbered
          paragraphs of the cited decisions (--targets-out), jsonl.gz. Needs Daniel's typed yes for the site login.
  sample  read only, site login: for the resolution ids in --ids-file (one per line) writes the citing text and the cited paragraphs'
          stored text (--sample-out) for the blind accuracy read.
  plan    OFFLINE, no database: reads the two export files, builds every pinpoint record, writes the plan file (--plan-out) and prints
          PREDICTED counts, 20 random rows, min/max, SHA-256 and fingerprint (--dry-run-file saves it).
  create  DRY RUN by default; --apply --expect-sha256 HASH creates the one new empty table (backend/ingest_v2/citation_pinpoint_schema.sql). Needs a typed yes (DDL).
  apply   needs the table, the plan and its hashes, the predicted counts and a typed yes naming them: inserts one pin run in ONE transaction,
          counts, rolls back on any difference from the prediction. No UPDATE, no DELETE.
  undo    DRY RUN by default; --apply --expect-rows N deletes that pin run's own rows (its own typed yes).

    python scripts/ingest_v2_citation_pinpoints.py --step export --site-dir C:\\ilit\\app --resolve-run 3 --cites-out cites.jsonl.gz --targets-out targets.jsonl.gz
    python scripts/ingest_v2_citation_pinpoints.py --step plan --cites-file cites.jsonl.gz --targets-file targets.jsonl.gz --plan-out plan.jsonl.gz --dry-run-file dry.txt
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

from backend.ingest_v2 import citation_pinpoint_store as ps, citation_pinpoints as cp

SCHEMA_FILE = PROJECT_ROOT / "backend" / "ingest_v2" / "citation_pinpoint_schema.sql"
LINES: list[str] = []


def say(line: str = "") -> None:
    print(line)
    LINES.append(line)


def engine_for(a):
    from backend.batch_safety import lower_process_priority, make_limited_engine
    from backend.ingest_v2 import store
    url = store.resolve_url(a.database_url, a.site_dir)
    say("database login: " + store.describe_url(url) + "; priority: " + lower_process_priority())
    return make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-citation-pinpoints")


def report(t: ps.Tally, plan_path: str, plan_sha: str, fingerprint: str) -> None:
    c = t.counts()
    say(f"pinpoint parser {cp.PIN_VERSION}; plan file {Path(plan_path).name} sha256 {plan_sha}")
    say(f"plan fingerprint {fingerprint}")
    say(f"PREDICTED rows {c['rows']}; distinct cited decisions {c['distinct_targets']}")
    say(f"by status: {c['by_status']}")
    say(f"flags: {c['flags']}")
    say("\n20 random rows (fixed order by md5):")
    for r in t.random_rows():
        say(f"  resolution {r['resolution_id']} | {r['source_case_id']} -> {r['target_case_id']} | {r['raw']!r} | paras {r['paragraphs'][:8]} found {r['found'][:8]} missing {r['missing'][:8]} | {r['status']}")
    if t.biggest:
        say(f"\nmost paragraphs named: resolution {t.biggest['resolution_id']} {t.biggest['raw']!r} ({len(t.biggest['paragraphs'])} numbers, capped {t.biggest['capped']})")
    if t.smallest:
        say(f"lowest first paragraph: resolution {t.smallest['resolution_id']} {t.smallest['raw']!r}")
    top = t.targets.most_common(20)
    say("20 most-pinpointed cited decisions (id: times): " + ", ".join(f"{i}: {n}" for i, n in top))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--step", required=True, choices=("export", "sample", "plan", "create", "apply", "undo"))
    ap.add_argument("--site-dir", default=None)
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--expect-sha256", default=None, help="create: hash of citation_pinpoint_schema.sql")
    ap.add_argument("--resolve-run", type=int, default=None, help="the resolve run (ingest_v2.citation_resolve_runs.resolve_run_id)")
    ap.add_argument("--cites-out", default=None)
    ap.add_argument("--targets-out", default=None)
    ap.add_argument("--cites-file", default=None)
    ap.add_argument("--targets-file", default=None)
    ap.add_argument("--ids-file", default=None)
    ap.add_argument("--sample-out", default=None)
    ap.add_argument("--plan-out", default=None)
    ap.add_argument("--plan-file", default=None)
    ap.add_argument("--dry-run-file", default=None)
    ap.add_argument("--code-commit", default=None)
    ap.add_argument("--expect-plan-sha256", default=None)
    ap.add_argument("--expect-fingerprint", default=None)
    ap.add_argument("--expect-rows", type=int, default=None)
    ap.add_argument("--pin-run", type=int, default=None, help="undo: the pin run id")
    ap.add_argument("--undo-file", default=None)
    a = ap.parse_args()

    if a.step == "plan":
        if not (a.cites_file and a.targets_file and a.plan_out):
            raise SystemExit("plan needs --cites-file --targets-file --plan-out")
        targets = ps.load_targets(a.targets_file)
        writer, tally = ps.PlanWriter(a.plan_out), ps.Tally()
        try:
            for rec in ps.plan_records(a.cites_file, targets):
                writer.add(rec)
                tally.add(rec)
        finally:
            fingerprint = writer.close()
        report(tally, a.plan_out, ps.file_sha256(a.plan_out), fingerprint)
        say("dry run: nothing written to any database")
        if a.dry_run_file:
            Path(a.dry_run_file).write_text("\n".join(LINES) + "\n", encoding="utf-8")
        return 0

    engine = engine_for(a)

    if a.step == "export":
        if not (a.resolve_run and a.cites_out and a.targets_out):
            raise SystemExit("export needs --resolve-run --cites-out --targets-out")
        with engine.connect() as conn:
            seen: set[int] = set()
            n = ps.write_jsonl_gz(a.cites_out, (seen.add(r["target_case_id"]) or r for r in ps.export_cites(conn, a.resolve_run)))
            say(f"wrote {n} resolved citations with pinpoint words, {len(seen)} cited decisions -> {a.cites_out}")
            m = ps.write_jsonl_gz(a.targets_out, ps.export_targets(conn, sorted(seen)))
            say(f"wrote {m} cited decisions with their numbered paragraphs -> {a.targets_out}")
        return 0

    if a.step == "sample":
        if not (a.resolve_run and a.ids_file and a.sample_out):
            raise SystemExit("sample needs --resolve-run --ids-file --sample-out")
        ids = [int(x) for x in Path(a.ids_file).read_text().split() if x.strip()]
        with engine.connect() as conn:
            n = ps.write_jsonl_gz(a.sample_out, ps.sample_context(conn, ids, a.resolve_run))
        say(f"wrote {n} of {len(ids)} sample rows -> {a.sample_out}")
        return 0

    if a.step == "create":
        sql = SCHEMA_FILE.read_text(encoding="utf-8")
        digest = hashlib.sha256(SCHEMA_FILE.read_bytes()).hexdigest()
        say(f"{SCHEMA_FILE.name} sha256: {digest}")
        with engine.connect() as conn:
            have = {r[0] for r in conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'ingest_v2'"))}
            conn.rollback()
            say(f"table already there: {ps.TABLE in have}; needed (case_citation_resolutions): {'present' if 'case_citation_resolutions' in have else 'MISSING'}")
            if not a.apply:
                say("dry run: nothing created")
                return 0
            if not a.expect_sha256 or a.expect_sha256.lower() != digest:
                say("STOP: --expect-sha256 missing or different from the file hash. Nothing created.")
                return 2
            if ps.TABLE in have or "case_citation_resolutions" not in have:
                say("STOP: the table exists already or the resolutions table is missing. Nothing created.")
                return 2
            with conn.begin():
                conn.exec_driver_sql(sql)
            n = conn.execute(text(f"SELECT count(*) FROM ingest_v2.{ps.TABLE}")).scalar_one()
            conn.rollback()
            say(f"created {ps.TABLE} with {n} rows")
            return 0 if n == 0 else 3

    if a.step == "undo":
        if a.pin_run is None:
            raise SystemExit("undo needs --pin-run")
        with engine.connect() as conn:
            plan = ps.undo_plan(conn, a.pin_run)
            say(plan["text"])
            if plan["stop"]:
                say("STOP: " + plan["stop"])
                return 2
            if not a.apply:
                say(f"dry run: would delete {plan['n']} rows; nothing deleted")
                return 0
            if a.expect_rows != plan["n"]:
                say(f"STOP: run holds {plan['n']} rows, --expect-rows is {a.expect_rows}. Nothing deleted.")
                return 2
            with conn.begin():
                ps.undo_run(conn, a.pin_run, plan["n"])
            say(f"ACTUAL: deleted {plan['n']} rows of pin run {a.pin_run}")
        return 0

    # apply
    need = (a.plan_file, a.expect_plan_sha256, a.expect_fingerprint, a.expect_rows, a.code_commit, a.undo_file, a.resolve_run)
    if any(v is None for v in need):
        raise SystemExit("apply needs --plan-file --expect-plan-sha256 --expect-fingerprint --expect-rows --code-commit --undo-file --resolve-run")
    sha, fp = ps.file_sha256(a.plan_file), ps.plan_fingerprint(a.plan_file)
    if sha != a.expect_plan_sha256.lower() or fp != a.expect_fingerprint.lower():
        say(f"STOP: plan sha256 {sha} / fingerprint {fp} differ from the approved ones. Nothing written.")
        return 2
    tally, ids = ps.Tally(), []
    for rec in ps.read_plan(a.plan_file):
        tally.add(rec)
        ids.append(rec["resolution_id"])
    if tally.rows != a.expect_rows:
        say(f"STOP: plan holds {tally.rows} rows; approval says {a.expect_rows}. Nothing written.")
        return 2
    with engine.connect() as conn:
        if not ps.table_exists(conn):
            say("STOP: the new table does not exist. Nothing written.")
            return 2
        missing = ps.check_resolutions_exist(conn, a.resolve_run, ids)
        run = ps.next_run(conn)
        if missing:
            say(f"STOP: {missing} planned resolution ids are not resolved rows of resolve run {a.resolve_run}. Nothing written.")
            return 2
        say(f"PREDICTED to write: {tally.rows} rows as pin run {run}; by status {dict(sorted(tally.by_status.items()))}")
        with conn.begin():
            n = ps.insert_run(conn, ps.read_plan(a.plan_file), run, a.code_commit)
            outcomes = ps.run_outcomes(conn, run)
            if n != tally.rows or outcomes != dict(tally.by_status):
                raise SystemExit(f"STOP: counted {n} {outcomes} after writing, predicted {tally.rows} {dict(tally.by_status)}. Rolled back, nothing kept.")
        say(f"ACTUAL pin run {run}: {n} rows; by status {dict(sorted(outcomes.items()))}; actual = predicted")
        Path(a.undo_file).write_text(
            f"pin_run_id {run}\nrows {n}\nundo dry run: python scripts/ingest_v2_citation_pinpoints.py --step undo --site-dir C:\\ilit\\app --pin-run {run}\n"
            f"undo apply (needs Daniel's typed yes): ... --step undo --pin-run {run} --apply --expect-rows {n}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
