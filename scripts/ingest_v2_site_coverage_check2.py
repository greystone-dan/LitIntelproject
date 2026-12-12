"""Second coverage check (follow-up to ingest_v2_site_coverage_check.py). READ ONLY: SELECT statements, counts and ids only.

Settles which "missing" rows in the first check are real gaps and which are natural (a decision with no citations has
no citation links; a decision naming no law has no law references):
1. decisions where citations were found but no citation link row exists, by court (plus 20 ids);
2. resolved citations that print a pinpoint but have no pinpoint row, by court of the citing decision;
3. decisions with zero citations found (so no links expected), by court;
4. what each statute run covered (scope text cut to 300 characters, run counts, rows);
5. decisions whose text names IRPA or the Regulations (plain text match, counted only) but have no law reference row, by court.
It cannot write. It needs the site login, so it runs only after the PC thread posts this command and Daniel types his yes.

Usage:
    python scripts/ingest_v2_site_coverage_check2.py --site-dir "C:\\Users\\danny\\OneDrive\\Desktop\\AI CaseLibrary" --out coverage2.txt
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

LINES: list[str] = []
COURTS = ["FC", "FCA", "SCC", "RPD", "RAD"]


def say(line: str = "") -> None:
    LINES.append(line)
    print(line)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site-dir", default=None)
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    from sqlalchemy import bindparam, text

    from backend.batch_safety import lower_process_priority, make_limited_engine
    from backend.ingest_v2 import store

    url = store.resolve_url(args.database_url, args.site_dir)
    say("database login: " + store.describe_url(url))
    say("priority: " + lower_process_priority())
    engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-coverage-check2")

    def rows(conn, sql, params=None):
        try:
            stmt = text(sql)
            if params and "courts" in params:
                stmt = stmt.bindparams(bindparam("courts", expanding=True))
            return list(conn.execute(stmt, params or {}))
        except Exception as exc:
            say(f"  (could not read: {type(exc).__name__}: {str(exc).splitlines()[0][:160]})")
            return None
        finally:
            conn.rollback()

    with engine.connect() as conn:
        say("\n== 1. citations found but no citation link row (by court of the citing decision)")
        for r in rows(
            conn,
            "SELECT c.court, count(*) FROM ingest_v2.citation_decisions d JOIN cases c ON c.id = d.source_case_id "
            "WHERE d.citations_found > 0 AND NOT EXISTS (SELECT 1 FROM ingest_v2.case_citation_resolutions r WHERE r.source_case_id = d.source_case_id) "
            "GROUP BY c.court ORDER BY c.court",
        ) or []:
            say(f"  {r[0]:<4} {r[1]}")
        say("  first ids: " + ", ".join(str(r[0]) for r in rows(
            conn,
            "SELECT d.source_case_id FROM ingest_v2.citation_decisions d WHERE d.citations_found > 0 AND NOT EXISTS "
            "(SELECT 1 FROM ingest_v2.case_citation_resolutions r WHERE r.source_case_id = d.source_case_id) ORDER BY 1 LIMIT 20") or []))

        say("\n== 2. decisions with zero citations found, by court (no links expected)")
        for r in rows(
            conn,
            "SELECT c.court, count(*) FROM ingest_v2.citation_decisions d JOIN cases c ON c.id = d.source_case_id "
            "WHERE d.citations_found = 0 GROUP BY c.court ORDER BY c.court",
        ) or []:
            say(f"  {r[0]:<4} {r[1]}")

        say("\n== 3. resolved citations that print a pinpoint but have no pinpoint row (by court of the citing decision)")
        for r in rows(
            conn,
            "SELECT c.court, count(*) AS resolved_with_pinpoint, count(*) FILTER (WHERE p.pinpoint_id IS NULL) AS no_pinpoint_row "
            "FROM ingest_v2.case_citation_resolutions r JOIN ingest_v2.case_citations cc ON cc.cite_id = r.cite_id "
            "JOIN cases c ON c.id = r.source_case_id LEFT JOIN ingest_v2.case_citation_pinpoints p ON p.resolution_id = r.resolution_id "
            "WHERE r.resolution = 'resolved' AND cc.pinpoint IS NOT NULL AND cc.pinpoint <> '' GROUP BY c.court ORDER BY c.court",
        ) or []:
            say(f"  {r[0]:<4} resolved with pinpoint {r[1]:>8}  without a pinpoint row {r[2]:>8}")

        say("\n== 4. statute runs: what each covered")
        for r in rows(
            conn,
            "SELECT run_id, state, left(coalesce(scope, ''), 300), refs_planned, refs_written, rows_written::text FROM ingest_v2.statute_runs ORDER BY run_id",
        ) or []:
            say(f"  run {r[0]} state {r[1]} planned {r[3]} written {r[4]} rows {r[5]}")
            say(f"    scope: {r[2]}")

        say("\n== 5. decisions with no law reference row whose text names the Immigration and Refugee Protection Act or its Regulations (count only), by court")
        for r in rows(
            conn,
            "SELECT c.court, count(*) FROM cases c WHERE c.court IN :courts AND c.full_text ~* "
            "'(immigration and refugee protection (act|regulations)|loi sur l.immigration et la protection des r.fugi)' "
            "AND NOT EXISTS (SELECT 1 FROM ingest_v2.statute_refs s WHERE s.source_case_id = c.id) GROUP BY c.court ORDER BY c.court",
            {"courts": COURTS},
        ) or []:
            say(f"  {r[0]:<4} {r[1]}")

    say("\nDone. Read only: nothing was written.")
    if args.out:
        Path(args.out).write_text("\n".join(LINES) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
