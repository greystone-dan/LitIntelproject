"""Run the citation reader over a CSV of decisions. Reads and writes local files only.

Usage:
    python scripts/ingest_v2_citations_offline.py CASES.csv --out rows.csv [--gaps gaps.csv] [--court FC]

CASES.csv needs id, court, citation, full_text (date optional). Writes one row per citation found (with paragraph,
status and flags), optionally the uncovered citation-shaped text, and prints counts per court.
"""

from __future__ import annotations

import argparse
import collections
import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ingest_v2.citations import CITATIONS_VERSION, read_citations


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cases_csv")
    ap.add_argument("--out", required=True)
    ap.add_argument("--gaps")
    ap.add_argument("--court")
    ap.add_argument("--titles", help="read-only export CSV (citation, secondary_citation, title) for the name-vs-library-title check; keep it out of git")
    args = ap.parse_args()
    csv.field_size_limit(10**9)
    titles = None
    links = None
    if args.titles:
        from backend.ingest_v2.title_check import load_titles

        titles = load_titles(args.titles)
        from backend.ingest_v2.title_check import load_links

        links = load_links(args.titles)
    stat: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    t0 = time.time()
    gfh = open(args.gaps, "w", newline="", encoding="utf-8") if args.gaps else None
    gw = csv.writer(gfh) if gfh else None
    if gw:
        gw.writerow(["id", "citation", "court", "start", "end", "words", "reason", "context"])
    with open(args.cases_csv, encoding="utf-8-sig") as fh, open(args.out, "w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow(["id", "citation", "court", "kind", "status", "flags", "para_index", "para_number", "start",
                    "end", "words", "normalized", "identifiers", "pinpoint", "case_name", "confidence", "rule",
                    "group_index", "group_size", "context", "citation_status", "link_id", "link_status", "name_as_written", "decision_date"])
        for row in csv.DictReader(fh):
            court = (row.get("court") or "").upper()
            if args.court and court != args.court:
                continue
            text = row.get("full_text") or ""
            year = None
            if (row.get("date") or "")[:4].isdigit():
                year = int(row["date"][:4])
            stat[court]["decisions"] += 1
            try:
                res = read_citations(text, court, row.get("language"), row.get("citation"), year, titles=titles, links=links)
            except Exception as exc:  # one bad decision must not stop a run
                stat[court]["exception"] += 1
                w.writerow([row.get("id"), row.get("citation"), court, "EXCEPTION", "failed", repr(exc)])
                continue
            for r in res.rows:
                stat[court]["rows"] += 1
                stat[court]["rows_" + r.status] += 1
                for f in r.flags:
                    stat[court]["flag:" + f] += 1
                ctx = text[max(0, r.start - 80) : r.end + 80].replace("\n", " ")
                w.writerow([row.get("id"), row.get("citation"), court, r.kind, r.status, "|".join(r.flags),
                            r.paragraph_index, r.paragraph_number, r.start, r.end, r.text[:300], r.normalized,
                            "|".join(r.identifiers), r.pinpoint, r.case_name, r.confidence, r.rule, r.group_index, r.group_size, ctx, r.citation_status, r.link_id or "", r.link_status, r.name_as_written or "", (row.get("date") or "")[:10]])
            for s, e, words, reason in res.gaps:
                stat[court]["gaps"] += 1
                if gw:
                    gw.writerow([row.get("id"), row.get("citation"), court, s, e, words, reason,
                                 text[max(0, s - 80) : e + 80].replace("\n", " ")])
    if gfh:
        gfh.close()
    print(f"citation reader {CITATIONS_VERSION}, {round(time.time() - t0, 1)} s")
    for court, c in sorted(stat.items()):
        print(court, dict(sorted(c.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
