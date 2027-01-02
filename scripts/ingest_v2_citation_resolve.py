"""Resolve the stored case citations to library decisions in ingest_v2 (new table beside case_citations), insert-only.

Four steps (--step), all with the site's own login (--site-dir), because the stored citations live in ingest_v2:

  create  DRY RUN by default; --apply --expect-sha256 HASH creates the two new empty tables from
          backend/ingest_v2/citation_resolve_schema.sql in one transaction. Needs Daniel's typed yes (DDL).
  plan    read only (SELECT): reads the library (public.cases, FC/FCA/SCC) and the stored citations of --citation-run, resolves, writes
          the plan file (--plan-out, jsonl.gz) and prints PREDICTED counts, 20 random parts, the 20 most-cited targets, min/max,
          SHA-256 and fingerprint (--dry-run-file saves it). Needs Daniel's typed yes for the site login.
  apply   needs the tables, the plan file and its hashes, the predicted counts, and Daniel's typed yes naming them: checks the
          hashes, that every planned cite id still exists in the extraction run, inserts the run and all rows in ONE
          transaction, counts, rolls back on any difference from the prediction. No UPDATE, no DELETE in this step.
  undo    DRY RUN by default; --apply --expect-rows N deletes that run's rows (its own typed yes) and marks the run undone.

    python scripts/ingest_v2_citation_resolve.py --step plan --site-dir C:\\ilit\\app --citation-run 1 --plan-out PLAN.jsonl.gz --dry-run-file out.txt
    python scripts/ingest_v2_citation_resolve.py --step apply --site-dir C:\\ilit\\app --citation-run 1 --code-commit SHA --plan-file PLAN.jsonl.gz \\
        --expect-plan-sha256 H1 --expect-fingerprint H2 --expect-parts N --expect-resolved R --undo-file undo.txt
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

from backend.batch_safety import lower_process_priority, make_limited_engine
from backend.ingest_v2 import citation_resolve as cr, citation_resolve_store as rs, store
from backend.ingest_v2.runlib import module_file_sha256

SCHEMA_FILE = PROJECT_ROOT / "backend" / "ingest_v2" / "citation_resolve_schema.sql"
LINES: list[str] = []


def say(line: str = "") -> None:
    print(line)
    LINES.append(line)


def report(tally: rs.Tally, lib: dict, plan_path: str, plan_sha: str, fingerprint: str) -> None:
    c = tally.counts()
    say(f"resolver {cr.RESOLVER_VERSION}; library decisions used as targets (FC, FCA, SCC) {len(lib['info'])}; plan file {Path(plan_path).name} sha256 {plan_sha}")
    say(f"plan fingerprint {fingerprint}")
    say(f"decisions {c['decisions']}; PREDICTED resolution rows (parts) {c['parts']}: resolved {c['resolved']}, unresolved {c['unresolved']}; rows split from merged citations {c['merged_row_parts']}")
    say(f"stored rows of kinds not resolved here (left alone): {tally.skipped_kinds}")
    say(f"resolved by rung: {c['by_rung']}")
    say(f"unresolved by reason: {c['by_reason']}")
    say(f"name check on resolved rows (printed name vs library title): {c['name_check']}; distinct library decisions cited {c['distinct_targets']}")
    say("by reader kind / outcome: " + "; ".join(f"{k} {v}" for k, v in c["by_kind_outcome"].items()))
    say("\n20 random parts (fixed order by md5):")
    for p in tally.random_parts():
        say(f"  decision {p['case_id']} | cite {p['cite_id']}.{p['part_seq']} | {p['kind']} | -> {p['target_case_id']} {p['rung'] or p['reason']} | key {p['matched_key']} | name {p['name_check']} | cand {p['candidate_case_id']} | merged {p['merged_row']} | competing {p['competing']}")
    lm = tally.vavilov_counts()
    say(f"\nheld Vavilov short forms refused by the date guard (citing decision older than 2019 SCC 65, or no date): {tally.vavilov_date_refused}")
    if lm:
        say(f"\nPREDICTED Vavilov links (resolver 0.10.0, name check vavilov_scc): {sum(lm.values())} short-form rows now go to the SCC decision {list(lm)}")
        say(f"  held reasons they come from: {dict(tally.flip_was)}; rows with no paragraph window (sentence check skipped): {tally.flip_no_window}")
        say("up to 100 of them (decision | cite | printed words | -> decision (was candidate) | sentence):")
        for p in tally.vavilov_links():
            say(f"  {p['case_id']} | {p['cite_id']} | {p.get('shown')} | -> {p['target_case_id']} (was {p['candidate_case_id']}, held as {p.get('was_reason')}) | {(p.get('sentence') or '').strip()[:300]!r}")
    chain = {k: v for k, v in c["name_check"].items() if k in ("chain_pin", "chain_follow")}
    if chain:
        say(f"\nPREDICTED chain-rule links (resolver 0.11.0, one case at different court levels): {chain}")
        say("up to 100 of them (decision | cite | printed words | -> decision (was candidate) | rule | sentence):")
        for p in tally.chain_links():
            say(f"  {p['case_id']} | {p['cite_id']} | {p.get('shown')} | -> {p['target_case_id']} (was {p['candidate_case_id']}) | {p['name_check']} | {(p.get('sentence') or '').strip()[:300]!r}")
    for rule, n in sorted(tally.evidence_counts.items()):
        say(f"\nPREDICTED rows decided by {rule} (resolver 0.12.0): {n}; 20 of them (decision | cite | printed words | -> decision (candidate) | sentence):")
        for p in tally.evidence_links(rule):
            say(f"  {p['case_id']} | {p['cite_id']} | {(p.get('shown') or '')[:160]!r} | -> {p['target_case_id']} ({p['candidate_case_id']}) | {(p.get('sentence') or '').strip()[:300]!r}")
    say("\n20 most-cited library decisions (id: times):")
    say("  " + ", ".join(f"{i}: {n}" for i, n in tally.most_cited()))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--step", required=True, choices=("create", "plan", "apply", "undo"))
    ap.add_argument("--site-dir", default=None)
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--apply", action="store_true", help="create and undo: really do it (default is a dry run)")
    ap.add_argument("--expect-sha256", default=None, help="create: hash of citation_resolve_schema.sql")
    ap.add_argument("--citation-run", type=int, default=None, help="the extraction run (ingest_v2.citation_runs.run_id) to resolve")
    ap.add_argument("--code-commit", default=None)
    ap.add_argument("--note", default=None)
    ap.add_argument("--plan-out", default=None)
    ap.add_argument("--plan-file", default=None)
    ap.add_argument("--dry-run-file", default=None)
    ap.add_argument("--expect-plan-sha256", default=None)
    ap.add_argument("--expect-fingerprint", default=None)
    ap.add_argument("--expect-parts", type=int, default=None)
    ap.add_argument("--expect-resolved", type=int, default=None)
    ap.add_argument("--undo-file", default=None)
    ap.add_argument("--resolve-run", type=int, default=None, help="undo: the resolve run id")
    ap.add_argument("--expect-rows", type=int, default=None, help="undo --apply: the row count the dry run showed")
    a = ap.parse_args()
    url = store.resolve_url(a.database_url, a.site_dir)
    say("database login: " + store.describe_url(url) + "; priority: " + lower_process_priority())
    engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-citation-resolve")

    if a.step == "create":
        sql = SCHEMA_FILE.read_text(encoding="utf-8")
        digest = hashlib.sha256(SCHEMA_FILE.read_bytes()).hexdigest()
        say(f"{SCHEMA_FILE.name} sha256: {digest}")
        with engine.connect() as conn:
            have = {r[0] for r in conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'ingest_v2'"))}
            conn.rollback()
            existing = [t for t in rs.TABLES if t in have]
            say(f"tables already there: {existing or 'none'}; needed (citation_runs, case_citations): {'present' if {'citation_runs', 'case_citations'} <= have else 'MISSING'}")
            if not a.apply:
                say("dry run: nothing created")
                return 0
            if not a.expect_sha256 or a.expect_sha256.lower() != digest:
                say("STOP: --expect-sha256 missing or different from the file hash. Nothing created.")
                return 2
            if existing or not {"citation_runs", "case_citations"} <= have:
                say("STOP: tables exist already or the extraction tables are missing. Nothing created.")
                return 2
            with conn.begin():
                conn.exec_driver_sql(sql)
            made = rs.tables_exist(conn)
            n = {t: conn.execute(text(f"SELECT count(*) FROM ingest_v2.{t}")).scalar_one() for t in made}
            conn.rollback()
            say(f"created {made} with rows {n}")
            return 0 if len(made) == 2 and not any(n.values()) else 3

    if a.step == "undo":
        if a.resolve_run is None:
            raise SystemExit("undo needs --resolve-run")
        with engine.connect() as conn:
            plan = rs.undo_plan(conn, a.resolve_run)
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
                rs.undo_run(conn, a.resolve_run, plan["n"])
            say(f"ACTUAL: deleted {plan['n']} rows of resolve run {a.resolve_run}; marked undone; left {rs.run_count(conn, a.resolve_run)}")
            conn.rollback()
        return 0

    if a.citation_run is None:
        raise SystemExit("--citation-run is required")
    resolver_sha = module_file_sha256(cr)
    with engine.connect() as conn:
        ext = rs.extraction_run(conn, a.citation_run)
        say(f"extraction run {a.citation_run}: state {ext['state']}, reader {ext['reader_version']}, rows written {ext['rows_written']}")
        if ext["state"] != "finished":
            say("STOP: the extraction run is not finished.")
            return 2
        lib = rs.load_library(conn)
        ids = rs.decision_ids(conn, a.citation_run)
        say(f"library targets {len(lib['info'])}; decisions with citations {len(ids)}")

        if a.step == "plan":
            if not a.plan_out:
                raise SystemExit("plan needs --plan-out")
            writer, tally = rs.PlanWriter(a.plan_out), rs.Tally()
            try:
                for rec in rs.plan_decisions(conn, a.citation_run, ids, lib):
                    writer.add(rec)
                    tally.add(rec)
            finally:
                fingerprint = writer.close()
            report(tally, lib, a.plan_out, rs.file_sha256(a.plan_out), fingerprint)
            problems = []
            if tally.parts + tally.skipped_kinds < ext["rows_written"]["case_citations"]:
                problems.append(f"{tally.parts} parts + {tally.skipped_kinds} left-alone rows are fewer than the {ext['rows_written']['case_citations']} stored citations")
            say("PROBLEMS: " + ("; ".join(problems) if problems else "none") + "\ndry run: nothing written to the database")
            if a.dry_run_file:
                Path(a.dry_run_file).write_text("\n".join(LINES) + "\n", encoding="utf-8")
            return 0

        # apply
        need = (a.plan_file, a.expect_plan_sha256, a.expect_fingerprint, a.expect_parts, a.expect_resolved, a.code_commit, a.undo_file)
        if any(v is None for v in need):
            raise SystemExit("apply needs --plan-file --expect-plan-sha256 --expect-fingerprint --expect-parts --expect-resolved --code-commit --undo-file")
        sha, fp = rs.file_sha256(a.plan_file), rs.plan_fingerprint(a.plan_file)
        if sha != a.expect_plan_sha256.lower() or fp != a.expect_fingerprint.lower():
            say(f"STOP: plan sha256 {sha} / fingerprint {fp} differ from the approved ones. Nothing written.")
            return 2
        tally = rs.Tally()
        cite_ids: set[int] = set()
        for r in rs.read_plan(a.plan_file):   # streamed: the plan is read once for the counts and once for the insert, never held whole
            tally.add(r)
            cite_ids.update(p["cite_id"] for p in r["parts"])
        if (tally.parts, tally.resolved) != (a.expect_parts, a.expect_resolved):
            say(f"STOP: plan holds {tally.parts} parts / {tally.resolved} resolved; approval says {a.expect_parts} / {a.expect_resolved}. Nothing written.")
            return 2
        if len(rs.tables_exist(conn)) != 2:
            say("STOP: the new tables do not exist. Nothing written.")
            return 2
        missing = rs.check_cites_exist(conn, a.citation_run, sorted(cite_ids))
        dup = conn.execute(text("SELECT count(*) FROM ingest_v2.citation_resolve_runs WHERE state <> 'undone' AND source LIKE :s"), {"s": f"%{sha}%"}).scalar_one()
        conn.rollback()
        if missing or dup:
            say(f"STOP: {missing} planned cite ids missing from the extraction run; same-plan runs not undone: {dup}. Nothing written.")
            return 2
        say(f"PREDICTED to write: {tally.parts} rows ({tally.resolved} resolved); by rung {dict(sorted(tally.by_rung.items()))}; by reason {dict(sorted(tally.by_reason.items()))}")
        courts = [r[0] for r in conn.execute(text("SELECT DISTINCT court FROM ingest_v2.citation_decisions WHERE run_id = :r ORDER BY court"), {"r": a.citation_run})]
        conn.rollback()
        run_scope = f"{', '.join(courts)} citing decisions; targets FC, FCA, SCC"  # differs per extraction run: the site keys on the scope text
        say("run scope: " + run_scope)
        with conn.begin():
            run = rs.insert_run(conn, rs.read_plan(a.plan_file), tally, citation_run_id=a.citation_run, code_commit=a.code_commit,
                                source=f"{Path(a.plan_file).name} sha256 {sha} fingerprint {fp}", scope=run_scope,
                                note=a.note, library_decisions=len(lib["info"]), citations_planned=tally.parts,
                                resolver_sha=resolver_sha)
            n = rs.run_count(conn, run)
            outcomes = rs.run_outcomes(conn, run)
            predicted = {**dict(tally.by_rung), **dict(tally.by_reason)}
            if n != tally.parts or outcomes != predicted:
                raise SystemExit(f"STOP: counted {n} {outcomes} after writing, predicted {tally.parts} {predicted}. Rolled back, nothing kept.")
        say(f"ACTUAL resolve run {run}: {n} rows; by outcome {dict(sorted(outcomes.items()))}; actual = predicted")
        Path(a.undo_file).write_text(
            f"resolve_run_id {run}\nrows {n}\nundo dry run: python scripts/ingest_v2_citation_resolve.py --step undo --site-dir C:\\ilit\\app --resolve-run {run}\n"
            f"undo apply (needs Daniel's typed yes): ... --step undo --resolve-run {run} --apply --expect-rows {n}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
