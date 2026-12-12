"""Coverage check for moving the site to the v3 tables. READ ONLY, counts and names only: no decision text, no keys.

For each v3 layer (paragraphs, details, outcomes, tags, citations, law references, pinpoints) it counts, per court, how
many library decisions with text have a row, and lists the first 20 decision ids that have none. It also prints the
latest run id of each layer, the indexes on the ingest_v2 tables, the field names held in case_metadata_all, the
outcome reason codes with counts, estimated row counts, and how much of the old paragraph keyword index covers the old
paragraph chunks (the search stays on the old index for now). Written for step 1 of the ordered plan
(/mnt/project-files/site-v3-map/SITE_TO_V3_MAP_2026-12-12.md, section 4).

This script cannot write: it holds only SELECT statements, no apply option, no INSERT, UPDATE, DELETE or DDL.
It needs the site's database login, so it runs only after the PC thread has posted this command and Daniel has typed
his yes there.

Usage:
    python scripts/ingest_v2_site_coverage_check.py --site-dir "C:\\Users\\danny\\OneDrive\\Desktop\\AI CaseLibrary" --out coverage.txt
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

SCOPE = ("FC", "FCA", "SCC", "RPD", "RAD")
LINES: list[str] = []

# layer name -> (table, case id column)
LAYERS = [
    ("paragraphs (case_current)", "ingest_v2.case_current", "case_id"),
    ("details (case_metadata_all)", "ingest_v2.case_metadata_all", "case_id"),
    ("outcomes (case_outcomes)", "ingest_v2.case_outcomes", "case_id"),
    ("tags (tag_decisions)", "ingest_v2.tag_decisions", "source_case_id"),
    ("citations (citation_decisions)", "ingest_v2.citation_decisions", "source_case_id"),
    ("citation links (case_citation_resolutions)", "ingest_v2.case_citation_resolutions", "source_case_id"),
    ("pinpoints (case_citation_pinpoints)", "ingest_v2.case_citation_pinpoints", "source_case_id"),
    ("law references (statute_refs)", "ingest_v2.statute_refs", "source_case_id"),
]
RUN_TABLES = [
    ("ingest_v2.runs", "run_id"),
    ("ingest_v2.metadata_all_runs", "run_id"),
    ("ingest_v2.outcome_runs", "run_id"),
    ("ingest_v2.tag_runs", "run_id"),
    ("ingest_v2.citation_runs", "run_id"),
    ("ingest_v2.citation_resolve_runs", "resolve_run_id"),
    ("ingest_v2.statute_runs", "run_id"),
    ("ingest_v2.case_citation_pinpoints", "pin_run_id"),
    ("ingest_v2.law_runs", "run_id"),
]


def say(line: str = "") -> None:
    LINES.append(line)
    print(line)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site-dir", default=None, help="use the site's own database login from its settings in this folder (never printed)")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--out", default=None, help="also write the output to this file")
    args = parser.parse_args()

    from sqlalchemy import bindparam, text

    from backend.batch_safety import lower_process_priority, make_limited_engine
    from backend.ingest_v2 import store

    url = store.resolve_url(args.database_url, args.site_dir)
    say("database login: " + store.describe_url(url))
    say("priority: " + lower_process_priority())
    engine = make_limited_engine(url, statement_timeout_ms=300_000, application_name="ilit-ingest-v2-coverage-check")
    courts = list(SCOPE)

    def rows(conn, sql, params=None):
        try:
            return list(conn.execute(text(sql).bindparams(*[bindparam(k, expanding=True) for k in (params or {}) if isinstance(params[k], list)]), params or {}))
        except Exception as exc:  # a missing table is a finding, not a crash
            conn.rollback()
            say(f"  (could not read: {type(exc).__name__}: {str(exc).splitlines()[0][:160]})")
            return None
        finally:
            conn.rollback()

    with engine.connect() as conn:
        say("\n== library decisions with text, by court (public.cases)")
        base = rows(conn, "SELECT court, count(*) FROM cases WHERE full_text IS NOT NULL AND full_text <> '' GROUP BY court ORDER BY court")
        for r in base or []:
            say(f"  {r[0]!s:<12} {r[1]}")

        say("\n== v3 coverage: library decisions (FC, FCA, SCC, RPD, RAD, with text) that have / lack a row")
        for name, table, col in LAYERS:
            say(f"\n-- {name}")
            res = rows(
                conn,
                f"SELECT c.court, count(*) AS decisions, count(t.k) AS with_row FROM cases c "
                f"LEFT JOIN (SELECT DISTINCT {col} AS k FROM {table}) t ON t.k = c.id "
                f"WHERE c.court IN :courts AND c.full_text IS NOT NULL AND c.full_text <> '' GROUP BY c.court ORDER BY c.court",
                {"courts": courts},
            )
            for r in res or []:
                say(f"  {r[0]:<4} decisions {r[1]:>7}  with row {r[2]:>7}  missing {r[1] - r[2]:>6}")
            miss = rows(
                conn,
                f"SELECT c.id, c.court FROM cases c WHERE c.court IN :courts AND c.full_text IS NOT NULL AND c.full_text <> '' "
                f"AND NOT EXISTS (SELECT 1 FROM {table} t WHERE t.{col} = c.id) ORDER BY c.id LIMIT 20",
                {"courts": courts},
            )
            if miss:
                say("  first missing ids: " + ", ".join(f"{m[0]}({m[1]})" for m in miss))

        say("\n== latest run id per layer")
        for table, col in RUN_TABLES:
            r = rows(conn, f"SELECT max({col}), count(*) FROM {table}")
            if r:
                say(f"  {table:<40} latest {r[0][0]}  rows {r[0][1]}")

        say("\n== indexes on ingest_v2 tables")
        for r in rows(conn, "SELECT tablename, indexname FROM pg_indexes WHERE schemaname = 'ingest_v2' ORDER BY tablename, indexname") or []:
            say(f"  {r[0]:<34} {r[1]}")

        say("\n== estimated rows per ingest_v2 table")
        for r in rows(
            conn,
            "SELECT c.relname, c.reltuples::bigint FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'ingest_v2' AND c.relkind = 'r' ORDER BY c.relname",
        ) or []:
            say(f"  {r[0]:<34} {r[1]}")

        say("\n== field names held in case_metadata_all.fields (decisions per field)")
        for r in rows(conn, "SELECT k, count(*) FROM ingest_v2.case_metadata_all, jsonb_object_keys(fields) AS k GROUP BY k ORDER BY count(*) DESC, k") or []:
            say(f"  {r[0]:<40} {r[1]}")

        say("\n== outcome reason codes (ingest_v2.case_outcomes): outcome, flagged, reason, count")
        for r in rows(conn, "SELECT outcome, flagged, reason, count(*) FROM ingest_v2.case_outcomes GROUP BY 1,2,3 ORDER BY count(*) DESC LIMIT 40") or []:
            say(f"  {r[0]:<16} {'FLAG' if r[1] else '    '} {r[2]:<40} {r[3]}")

        say("\n== old paragraph keyword index vs old paragraph chunks, by court (search stays on the old index)")
        for r in rows(
            conn,
            "SELECT c.court, count(*), count(ps.chunk_id) FROM case_chunks ch JOIN cases c ON c.id = ch.case_id "
            "LEFT JOIN paragraph_search ps ON ps.chunk_id = ch.id WHERE ch.chunk_set = 'paragraph' GROUP BY c.court ORDER BY c.court",
        ) or []:
            say(f"  {r[0]!s:<12} paragraph chunks {r[1]:>9}  indexed {r[2]:>9}  not indexed {r[1] - r[2]:>8}")

    say("\nDone. Read only: nothing was written.")
    if args.out:
        Path(args.out).write_text("\n".join(LINES) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
