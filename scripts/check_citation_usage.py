"""Read-only live checks for "how a case is cited" (backend/citation_usage.py) before the site serves it.

1. Timing: the usage figures for 2019 SCC 65 (Vavilov) and two mid-size cases (citing decisions nearest 500 and 5,000), first
   call (no cache, with the time of each query in it) and second call (cache), then the Python memory peak of a third
   uncached call (measured apart, because tracing memory slows Python down several times).
2. Sample: 60 random linked citations that sit inside a citing decision's paragraphs, each with its heading chain and the
   part assigned to it, for a person to grade.

Every statement is a SELECT. Nothing is written to the database. Run from the site folder so the site's .env is read:

    python scripts/check_citation_usage.py --out D:\\ilit_checks\\citation_usage_check.txt
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("ILIT_READ_V3", "1")

from sqlalchemy import text  # noqa: E402

from backend import citation_usage as cu, v3_read  # noqa: E402
from backend.database import SessionLocal  # noqa: E402

_CITING_COUNTS = f"""
    SELECT r.target_case_id, count(DISTINCT r.source_case_id) AS n
      FROM ingest_v2.case_citation_resolutions r
      {v3_read.res_current('r', whole_table=True)}
     WHERE r.resolve_run_id = {v3_read.RES_IDS} AND r.resolution = 'resolved' AND r.source_case_id <> r.target_case_id
     GROUP BY r.target_case_id
"""
_SAMPLE = f"""
    SELECT r.source_case_id, s.citation AS citing, t.citation AS cited, cc.case_version_id, cc.paragraph_index, p.heading_index, p.number,
           left(regexp_replace(p.text, '\\s+', ' ', 'g'), 160) AS words
      FROM ingest_v2.case_citation_resolutions r
      {v3_read.res_current('r')}
      JOIN ingest_v2.case_citations cc ON cc.cite_id = r.cite_id
      JOIN ingest_v2.paragraphs p ON p.version_id = cc.case_version_id AND p.paragraph_index = cc.paragraph_index
      JOIN public.cases s ON s.id = r.source_case_id
      JOIN public.cases t ON t.id = r.target_case_id
     WHERE r.resolve_run_id = {v3_read.RES_IDS} AND r.resolution = 'resolved' AND r.source_case_id <> r.target_case_id
       AND cc.paragraph_index IS NOT NULL AND r.resolution_id IN (
           SELECT resolution_id FROM ingest_v2.case_citation_resolutions TABLESAMPLE BERNOULLI ({{pct}}) REPEATABLE (:seed))
     ORDER BY md5(r.resolution_id::text || :seed) LIMIT :n
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, help="also write the report to this file")
    ap.add_argument("--sample", type=int, default=60)
    ap.add_argument("--seed", type=int, default=1229)
    ap.add_argument("--case-ids", type=int, nargs="*", help="time these cases instead of the default three")
    args = ap.parse_args()
    lines: list[str] = []

    def say(line: str = "") -> None:
        print(line, flush=True)
        lines.append(line)

    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        if args.case_ids:
            picks = [(f"case {i}", i) for i in args.case_ids]
        else:
            t0 = time.perf_counter()
            counts = {int(t): int(n) for t, n in db.execute(text(_CITING_COUNTS))}
            say(f"citing counts for {len(counts):,} cited cases ({time.perf_counter() - t0:.1f} s)")
            vav = db.execute(text("SELECT id FROM public.cases WHERE citation = '2019 SCC 65' ORDER BY id LIMIT 1")).scalar()
            near = lambda goal: min(counts, key=lambda t: (abs(counts[t] - goal), t))  # noqa: E731
            picks = [("2019 SCC 65", vav), ("about 5,000", near(5000)), ("about 500", near(500))]
        say("\n== 1. Timing (first call without cache, second call from cache)")
        plain_execute = db.execute
        steps: dict[str, float] = {}

        def timed_execute(statement, *a, **k):  # noqa: ANN001, ANN002, ANN003
            t = time.perf_counter()
            result = plain_execute(statement, *a, **k)
            key = " ".join(str(statement).split())[:48]
            steps[key] = steps.get(key, 0.0) + time.perf_counter() - t
            return result

        for label, case_id in picks:
            cu._CACHE.clear()
            steps.clear()
            db.execute = timed_execute
            t0 = time.perf_counter()
            u = cu.usage(db, case_id)
            first = time.perf_counter() - t0
            db.execute = plain_execute
            t0 = time.perf_counter()
            cu.usage(db, case_id)
            second = time.perf_counter() - t0
            # Memory is measured on a third call of its own: tracing every allocation slows Python several times over,
            # and the first check (12-29) timed the first call with tracing on.
            cu._CACHE.clear()
            tracemalloc.start()
            cu.usage(db, case_id)
            peak = tracemalloc.get_traced_memory()[1] / 1e6
            tracemalloc.stop()
            cite = db.execute(text("SELECT citation FROM public.cases WHERE id = :i"), {"i": case_id}).scalar()
            say(f"{label}: case {case_id} {cite}: citing {u.get('citing_cases'):,}, mentions {u.get('mentions'):,}; "
                f"first {first:.2f} s, second {second:.4f} s, memory peak {peak:.0f} MB")
            say(f"   with a paragraph {u.get('with_paragraph_pct')}%; top paragraphs "
                + ", ".join(f"{p['number']} ({p['cases']}, {p['main_section'] or 'mixed'})" for p in u.get("paragraphs", [])[:5]))
            say("   parts " + ", ".join(f"{s['key']} {s['pct']}%" for s in u.get("sections", [])) + f"; no heading {u.get('unplaced_mentions')}")
            say("   queries: " + "; ".join(f"{v:.2f} s {k}" for k, v in sorted(steps.items(), key=lambda x: -x[1])))
            say(f"   outside the queries (Python): {first - sum(steps.values()):.2f} s")

        say(f"\n== 2. {args.sample} random linked citations inside paragraphs: heading chain and the part assigned")
        for pct in (0.05, 0.5, 5, 100):  # a small sample of the whole table first; widen it when too few rows are current
            rows = list(db.execute(text(_SAMPLE.replace("{pct}", str(pct))), {"seed": args.seed, "n": args.sample}).mappings())
            if len(rows) >= args.sample:
                break
        own = {(r["case_version_id"], r["paragraph_index"]): r["heading_index"] for r in rows if r["heading_index"] is not None}
        chains = cu._chains(db, own)
        for k, r in enumerate(rows, 1):
            chain = chains.get((r["case_version_id"], r["paragraph_index"])) or []
            part = cu.section_of(chain) or "(no heading)"
            say(f"{k:>2}. {part:<11} | {' > '.join(chain) or '-'}")
            say(f"    {r['citing']} para {r['number']} cites {r['cited']}: {r['words']}")
        db.rollback()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
