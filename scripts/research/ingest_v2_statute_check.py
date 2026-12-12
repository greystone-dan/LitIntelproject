"""Read-only checks before a statute-reference write (SELECT only; the connection is opened read-only; nothing is written).

  1. every decision of the plan with no current stored copy: who it is, why (what the database holds about it), its references
     and, with --xml-root, their planned status, so the written counts without them can be worked out;
  2. the references that do not sit inside one stored paragraph, by where they sit (crossing a paragraph boundary, in a
     heading, before the first or after the last paragraph, between paragraphs inside a part, outside every part), with
     reference and decision counts, and a random sample checked against the decision's source text (words at the offsets).

    python scripts/ingest_v2_statute_check.py --rows "EXPORT_part*.jsonl.gz" --site-dir C:\\ilit\\app --out check.txt
        [--xml-root DIR --xml-root DIR2] [--sample-size 300 --seed 20261203 --expect-outside 120130]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.batch_safety import make_limited_engine
from backend.ingest_v2 import law_link, statute_loader as L, store
from backend.ingest_v2.research import statute_checks as C


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", required=True, nargs="+")
    ap.add_argument("--xml-root", action="append", default=[])
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--site-dir", default=None)
    ap.add_argument("--sample-size", type=int, default=300)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--expect-outside", type=int, default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    if not (args.database_url or args.site_dir):
        raise SystemExit("needs a database login (--database-url or --site-dir)")
    files = L.export_files(args.rows)
    rows, seen = L.read_export(files)
    refs, texts, keep, folded = [], {}, set(), 0
    for r in rows:  # the same fold as the plan: one reference per (case, offsets, label, range end)
        k = (r["decision_id"], r["start"], r["end"], r.get("provision") or "", r.get("provision_to") or "")
        if k in keep:
            folded += 1
            continue
        keep.add(k)
        refs.append((r["decision_id"], r["start"], r["end"]))
        texts[(r["decision_id"], r["start"], r["end"])] = r.get("text") or ""
    out: list[str] = []
    P = out.append
    P(f"read-only checks: {len(rows)} export rows in scope ({dict(seen)}), {folded} folded, {len(refs)} references from {len({c for c, _, _ in refs})} decisions")
    url = store.resolve_url(args.database_url, args.site_dir)
    P("database login: " + store.describe_url(url))
    engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-statute-check")
    with engine.connect().execution_options(postgresql_readonly=True) as conn:
        by_cat, cases_by_cat, outside, no_version, inside = C.breakdown(conn, refs)
        no_ver_refs = sum(1 for c, _, _ in refs if c in set(no_version))
        n_out = sum(by_cat.values())
        P(f"\nREFERENCES inside one stored paragraph: {inside}; outside: {n_out}" + (f" (expected {args.expect_outside}: {'MATCH' if n_out == args.expect_outside else 'DIFFERENT'})" if args.expect_outside is not None else "")
          + f"; on decisions with no current stored copy: {no_ver_refs}")
        P("Outside, by where they sit (references / decisions):")
        for cat in C.CATEGORIES:
            P(f"  {cat:36} {by_cat.get(cat, 0):8} / {cases_by_cat.get(cat, 0)}")
        P(f"  total outside {n_out}; decisions with at least one outside reference {len({c for v in outside.values() for c, _, _ in v})}")
        P(f"\nDECISIONS WITH NO CURRENT STORED COPY: {len(no_version)}")
        info = C.no_version_report(conn, no_version)
        planned = {}
        if args.xml_root and no_version:
            tmp = L.union_root(args.xml_root)
            ids = set(no_version)
            sub = [r for r in rows if r["decision_id"] in ids]
            plan = L.Plan(sub, law_link.LawStore(tmp.name), known_path=None)
            planned = {c: [b for b in plan.built if b["source_case_id"] == c] for c in ids}
        for d in info:
            P(f"  case {d['case_id']}: in public.cases {d['in_cases']}; court {d['court']}; citation {d['citation']}; text length {d['text_length']}; text empty {d['text_empty']}")
            P(f"    ingest_v2 versions (version, run, status, chunker, source_length, flags): {d['versions'] or 'none'}; current: {d['current'] or 'none'}")
            for b in planned.get(d["case_id"], []):
                P(f"    {b['offset_start']}:{b['offset_end']} {b['reference_text'][:60]!r} -> {b['link_status']}/{b['link_level'] or '-'} {b['law_id'] or '-'} {b['address'] or '-'} reason={b['reason_code'] or '-'}")
            if planned.get(d["case_id"]):
                P("    planned statuses: " + str(dict(Counter(b["link_status"] for b in planned[d["case_id"]]))))
        sample = C.pick_sample(outside, texts, args.sample_size, args.seed)
        ok, bad, srows, len_bad = C.source_check(conn, sample)
        P(f"\nSOURCE CHECK of {len(sample)} random outside references (seed {args.seed}; at least 20 per category): words at the offsets in public.cases.full_text equal the reference text on {ok}, differ on {bad}; decisions whose source length differs from the stored copy's source_length {len_bad}")
        per: dict[str, Counter] = defaultdict(Counter)
        for cat, c, a, b, ref, words, before, after, lok in srows:
            per[cat]["same" if words == ref else "differs"] += 1
        for cat in C.CATEGORIES:
            P(f"  {cat:36} sample {sum(per[cat].values()):4}: same {per[cat]['same']}, differs {per[cat]['differs']}")
        P("\nExamples (3 per category; the words in the source with 40 characters either side):")
        shown: Counter = Counter()
        for cat, c, a, b, ref, words, before, after, lok in srows:
            if shown[cat] < 3:
                shown[cat] += 1
                P(f"  [{cat}] case {c} [{a}:{b}] ref {ref[:60]!r} source {None if words is None else words[:60]!r} ...{(before or '')[-40:]!r} >>> {(after or '')[:40]!r}")
        P("\nDifferences (up to 20):")
        for cat, c, a, b, ref, words, before, after, lok in [r for r in srows if r[5] != r[4]][:20]:
            P(f"  [{cat}] case {c} [{a}:{b}] ref {ref[:80]!r} source {None if words is None else words[:80]!r}")
        conn.rollback()
    text_out = "\n".join(out) + "\n"
    if args.out:
        Path(args.out).write_text(text_out, encoding="utf-8")
    print(text_out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
