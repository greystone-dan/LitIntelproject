"""Independent measures for chunker v2 and for the stored paragraph rows. Reads files only: no database, no network.

Usage:
    python scripts/ingest_v2_measures.py v2 CASES.csv --out measures.csv
    python scripts/ingest_v2_measures.py stored CASES.csv --chunks CHUNKS.csv --out measures.csv

The same per-decision measures as the chunking baseline of 2026-11-21 (chunking-v2/baseline), so the new chunker
is not graded only by its own checks:
  stuck_heading_real  a heading-shaped line (today's chunker's own rule, scripts/chunk_cases.py) at the end of a
                      paragraph that is not the last one, and is not a signature, date, place or list item
  stuck_end_lines     signature, date, place or name lines left at the end of the last paragraph
  parts_tile_text     v2 only: 1 if the parts cover the text in order with no overlap and only white space between
The signature and date patterns are copied here, not imported from backend.ingest_v2.
"""

from __future__ import annotations

import argparse
import collections
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import itertools

import chunk_cases as cc

_SIGNATURE_RES = [
    re.compile(r"^[“\"«].{1,80}[”\"»]$"),
    re.compile(
        r"^[“\"«]?(?:I\s+agree|I\s+concur|Je\s+suis\s+d[’']accord|Je\s+souscris|J[’']y\s+souscris)\b.{0,80}$",
        re.IGNORECASE,
    ),
    re.compile(r"^.{2,80}\b(?:J\.A\.|J\.C\.A\.|J\.)[”\"»]$"),
    re.compile(
        r"^(?:Judge|Juge|Justice|J\.A\.|J\.C\.A\.|J\.|C\.J\.|Chief\s+Justice|Juge\s+en\s+chef|Associate\s+Chief\s+Justice|Prothonotary|Protonotaire|Associate\s+Judge|Juge\s+adjoint(?:e)?|Deputy\s+Judge|Juge\s+suppléant(?:e)?)\.?$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:Certified\s+true\s+translation|Traduction\s+certifiée\s+conforme|Blank|Translation)\b.{0,80}$",
        re.IGNORECASE,
    ),
    re.compile(r"^[“\"«][^”\"»]{1,80}$"),
    re.compile(r"^A[^@]{1,80}@$"),
]
_DATE_LINE_RE = re.compile(
    r"^(?:(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}"
    r"|\d{1,2}(?:er)?\s+(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+\d{4}"
    r"|(?:Ottawa|Toronto|Montréal|Montreal|Vancouver|Calgary|Winnipeg|Halifax|Québec|Quebec|Edmonton)[^.]{0,60}\d{4})\.?$"
)


def _is_signature(text):
    return (
        bool(text) and len(text) <= 120 and any(rx.match(text) for rx in _SIGNATURE_RES)
    )


PLACE_RE = re.compile(r"^[A-ZÀ-Ý][\w’'\.\- ]{1,40}, [A-ZÀ-Ý][\w’'\.\- ]{1,40}$")
NAME_RE = re.compile(
    r"^[A-ZÀ-Ý][a-zà-ÿ’'\-]+(?: [A-ZÀ-Ý]\.)?(?: [A-ZÀ-Ý][a-zà-ÿ’'\-]+){1,3}$"
)
TRANSL_RE = re.compile(
    r"(?i)^(certified true translation|traduction certifiée|blank|judge|juge|j\.a\.|prothonotary)"
)


def end_line_kind(line):
    if (
        _is_signature(line)
        or _DATE_LINE_RE.match(line)
        or PLACE_RE.match(line)
        or TRANSL_RE.match(line)
    ):
        return "end"
    return None


def looks_like_real_heading(last, prev):
    """A real heading glued to the end of a paragraph: the old short-line rule, minus signatures, dates, places,
    list items (a line after one ending in ; , : and or), transcript lines, lines ending in a full stop, page or
    paragraph references, and bare numbers or table cells."""
    if not cc._is_hanging_heading_line(last) or end_line_kind(last):
        return False
    if last.endswith(".") or re.search(
        r"(?i)\bparas?\b|\[emphasis|\[my emphasis", last
    ):
        return False
    if re.search(r"(?:[;,:]|\band|\bor|\bet|\bou)$", prev) or prev.endswith(":"):
        return False
    if re.match(r"^(?:Q|A)\.?\s", last) or re.match(r"^(?:Q|A)\.?\s", prev):
        return False
    return not re.match(r"^[\d\s,.$%/\-]+$|^\d+\s+(?:month|day|year|week)s?\b", last)


def metrics(rows):
    """rows: list of (label, number, text) in order; label 'heading'/'intro'/'tail'/'document' or a number."""
    special = ("heading", "intro", "tail", "document")
    paras = [
        (lab, n, t)
        for lab, n, t in rows
        if (lab or "") not in special and n not in (None, "", 0, "0")
    ]
    nums = [int(n) for _, n, _ in paras]
    gaps = sum(1 for a, b in itertools.pairwise(nums) if b != a + 1)
    real = endl = anyold = inner = 0
    for i, (lab, n, t) in enumerate(paras):
        lines = [l.strip() for l in t.split("\n") if l.strip()]
        if re.search(r"[a-z?]\s*\n?\s*\[\d+\]\s+[A-Z]", t[5:]):
            inner += 1
        if len(lines) < 2:
            continue
        last, prev = lines[-1], lines[-2]
        if cc._is_hanging_heading_line(last):
            anyold += 1
        is_last = i == len(paras) - 1
        if is_last:
            if end_line_kind(last) or (
                cc._is_hanging_heading_line(last) and NAME_RE.match(last)
            ):
                endl += 1
            continue
        if looks_like_real_heading(last, prev):
            real += 1
    heads = [t for lab, n, t in rows if lab == "heading"]
    return {
        "rows": len(rows),
        "numbered": len(nums),
        "heading_rows": len(heads),
        "gaps": gaps,
        "stuck_heading_real": real,
        "stuck_end_lines": endl,
        "stuck_any_old_check": anyold,
        "marker_inside_row": inner,
        "heading_row_over_250": sum(1 for t in heads if len(t) > 250),
        "rows_over_8000": sum(1 for _, _, t in rows if len(t) > 8000),
        "fewer_than_3_numbered": int(len(nums) < 3),
        "no_headings": int(not heads),
    }


def parts_tile_text(text, parts):
    pos = 0
    for part in sorted(parts, key=lambda p: p.start):
        if part.start < pos or text[pos : part.start].strip():
            return 0
        pos = part.end
    return int(not text[pos:].strip())


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("mode", choices=["v2", "stored"])
    parser.add_argument("cases_csv")
    parser.add_argument("--chunks", help="stored mode: export of case_chunks rows")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    csv.field_size_limit(10**9)
    by_case = collections.defaultdict(list)
    if args.mode == "stored":
        if not args.chunks:
            parser.error("stored mode needs --chunks")
        with open(args.chunks, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r["chunk_set"] == "paragraph":
                    by_case[r["case_id"]].append(r)
    else:
        from backend.ingest_v2 import chunk_decision
    totals = collections.defaultdict(collections.Counter)
    cols = None
    with (
        open(args.cases_csv, encoding="utf-8") as fh,
        open(args.out, "w", newline="", encoding="utf-8") as out,
    ):
        w = csv.writer(out)
        for m in csv.DictReader(fh):
            court = (m.get("court") or "").upper()
            if court not in {"FC", "FCA", "SCC", "RPD", "RAD"}:
                continue
            extra = {}
            if args.mode == "stored":
                rows = [
                    (x["chunk_label"], x["paragraph_start"], x["text"])
                    for x in sorted(
                        by_case.get(m["id"], []), key=lambda x: int(x["chunk_index"])
                    )
                ]
            else:
                t = m.get("full_text") or ""
                res = chunk_decision(t, court, m.get("language"))
                items = sorted(
                    [
                        (h.start, "heading", None, t[h.start : h.end])
                        for h in res.headings
                    ]
                    + [
                        (
                            p.start,
                            str(p.number) if p.number else "unnumbered",
                            p.number,
                            t[p.start : p.end],
                        )
                        for p in res.paragraphs
                    ]
                )
                rows = [(lab, n, tx) for _, lab, n, tx in items]
                extra = {"parts_tile_text": parts_tile_text(t, res.parts)}
            d = metrics(rows) | extra
            if cols is None:
                cols = list(d)
                w.writerow(["id", "citation", "court", "language"] + cols)
            w.writerow(
                [m.get("id"), m.get("citation"), court, m.get("language")]
                + [d[c] for c in cols]
            )
            tot = totals[court]
            tot["decisions"] += 1
            tot["stuck_heading_real"] += d["stuck_heading_real"] > 0
            tot["stuck_end_lines"] += d["stuck_end_lines"] > 0
            if "parts_tile_text" in d:
                tot["parts_not_tiling"] += 1 - d["parts_tile_text"]
    for court in sorted(totals):
        t = totals[court]
        n = t["decisions"] or 1
        line = (
            f"{court}: {t['decisions']} decisions; real heading stuck to a paragraph in {t['stuck_heading_real']}"
            f" ({100 * t['stuck_heading_real'] / n:.1f}%); signature or date lines in the last paragraph in"
            f" {t['stuck_end_lines']} ({100 * t['stuck_end_lines'] / n:.1f}%)"
        )
        if args.mode == "v2":
            line += f"; parts not tiling the text in {t['parts_not_tiling']}"
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
