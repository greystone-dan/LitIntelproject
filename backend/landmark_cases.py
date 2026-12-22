"""Often-cited federal decisions the library does not hold, and who cites them.

The Federal Court numbered its decisions from 2001, and the library starts there, so the cases counsel cite most (Cepeda-Gutierrez,
Aguebor, Rasaratnam ...) have no page. The list of those cases is a file in the repository (``scripts/build_landmark_cases.py``): a
name, the ways the case is printed and nothing else. Who cites each one is counted here from the stored citation rows, so a new
decision or a new citation run shows up by itself. Read only; no model is called.
"""

from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import decision_results, v3_read
from .citation_refine.cases import identifier_keys
from .decision_dates import decision_year, shown_date
from .ingest_v2 import outcome_sides

DATA_FILE = Path(__file__).resolve().parents[1] / "data" / "landmark_cases" / "landmark_cases_v1.json"
COURT_NAMES = {"FC": "Federal Court", "FCA": "Federal Court of Appeal", "SCC": "Supreme Court of Canada"}
CACHE_SECONDS = 6 * 3600
PAGE_SIZE = 20
_COMMON_WORDS = {"canada", "canadian", "minister", "attorney", "federal", "national", "united", "first", "public", "northern"}  # start too many names
_LONGEST_TEXT = 900  # characters of a paragraph shown around the citation

# Every stored citation whose identifiers name one of the listed cases. The identifiers are unpacked first and matched against the
# list in one hash join; matching row by row (an array comparison or a LATERAL unnest) takes minutes on 1.3 million rows.
_MENTIONS = f"""
    WITH named AS (SELECT cc.cite_id, unnest(cc.identifiers) AS identifier
                     FROM ingest_v2.case_citations cc
                    WHERE cc.run_id IN {v3_read.FIN_CIT} AND cc.identifiers <> '{{}}'),
         wanted AS MATERIALIZED (SELECT * FROM unnest(CAST(:keys AS text[]), CAST(:numbers AS int[])) AS w(identifier, case_no)),
         hits AS MATERIALIZED (SELECT DISTINCT w.case_no, n.cite_id FROM named n JOIN wanted w ON w.identifier = n.identifier)
    SELECT h.case_no, cc.source_case_id, cc.cite_id, cc.case_version_id, cc.paragraph_index, cc.kind, cc.offset_start, cc.citation_text
      FROM hits h
      JOIN ingest_v2.case_citations cc ON cc.cite_id = h.cite_id
      {v3_read.cit_current('cc', whole_table=True)}
      JOIN public.cases c ON c.id = cc.source_case_id AND c.court IN ('FC', 'FCA', 'SCC')
"""
_CITING = """
    SELECT c.id, c.title, c.citation, c.court, c.date,
           m.fields -> 'government_side' -> 0 ->> 'value' AS gov_side, o.kind, o.result, o.flagged
      FROM public.cases c
      LEFT JOIN LATERAL (SELECT fields FROM ingest_v2.case_metadata_all
                          WHERE case_id = c.id AND run_id IN (SELECT run_id FROM ingest_v2.metadata_all_runs WHERE state = 'finished')
                          ORDER BY run_id DESC LIMIT 1) m ON true
      LEFT JOIN LATERAL {results} o ON true
     WHERE c.id = ANY(:ids) AND c.court IN ('FC', 'FCA', 'SCC')
"""
_PARAGRAPHS = """
    SELECT p.version_id, p.paragraph_index, p.number, p.text
      FROM ingest_v2.paragraphs p
      JOIN unnest(CAST(:versions AS bigint[]), CAST(:indexes AS int[])) AS w(version_id, paragraph_index)
        ON w.version_id = p.version_id AND w.paragraph_index = p.paragraph_index
"""


def _plain(value: str) -> str:
    folded = "".join(c for c in unicodedata.normalize("NFKD", value or "") if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", folded).strip()


@lru_cache(maxsize=1)
def cases() -> list[dict[str, Any]]:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))["cases"]


@lru_cache(maxsize=1)
def by_slug() -> dict[str, dict[str, Any]]:
    return {case["slug"]: case for case in cases()}


@lru_cache(maxsize=1)
def _key_slugs() -> dict[str, str]:
    return {key: case["slug"] for case in cases() for key in case["keys"]}


def named_by(identifiers: list[str] | None) -> dict[str, Any] | None:
    """The listed case a citation names, from the identifiers stored with it."""
    slugs = {slug for key in identifiers or [] if (slug := _key_slugs().get(key))}
    return by_slug()[slugs.pop()] if len(slugs) == 1 else None


class _Cache:
    """One stored answer per key for a few hours. A second visitor waits for the first one's count instead of starting another."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._held: dict[str, tuple[float, Any]] = {}

    def get(self, key: str, make) -> Any:
        held = self._held.get(key)
        if held and time.monotonic() - held[0] < CACHE_SECONDS:
            return held[1]
        with self._lock:
            held = self._held.get(key)
            if held and time.monotonic() - held[0] < CACHE_SECONDS:
                return held[1]
            value = make()
            if value:
                self._held[key] = (time.monotonic(), value)
            return value

    def clear(self) -> None:
        with self._lock:
            self._held.clear()


_mentions_cache, _citing_cache = _Cache(), _Cache()


def _mentions(db: Session) -> dict[str, dict[int, list[dict[str, Any]]]]:
    """slug -> citing decision -> its citations of the case, in reading order."""

    def make() -> dict[str, dict[int, list[dict[str, Any]]]]:
        keys, numbers = [], []
        for number, case in enumerate(cases()):
            for key in case["keys"]:
                keys.append(key)
                numbers.append(number)
        out: dict[str, dict[int, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
        for row in db.execute(text(_MENTIONS), {"keys": keys, "numbers": numbers}).mappings():
            out[cases()[row["case_no"]]["slug"]][int(row["source_case_id"])].append(dict(row))
        for citing in out.values():
            for rows in citing.values():
                rows.sort(key=lambda r: (r["offset_start"], r["cite_id"]))
        return {slug: dict(citing) for slug, citing in out.items()}

    return _mentions_cache.get("all", make)


def citing_counts(db: Session) -> dict[str, int]:
    mentions = _mentions(db)
    return {case["slug"]: len(mentions.get(case["slug"], ())) for case in cases()}


def _summary(case: dict[str, Any], count: int) -> dict[str, Any]:
    return {
        "slug": case["slug"], "name": case["name"], "short": case["short"], "year": case["year"], "court": COURT_NAMES.get(case["court"] or ""),
        "citations": case["citations"], "cited_by": count, "url": f"/cited-case/{case['slug']}",
    }


def listing(db: Session) -> list[dict[str, Any]]:
    counts = citing_counts(db)
    return sorted((_summary(case, counts[case["slug"]]) for case in cases() if counts[case["slug"]]), key=lambda c: (-c["cited_by"], c["name"]))


def find(db: Session, query: str, limit: int = 3) -> list[dict[str, Any]]:
    """Listed cases a search names: the case's own name (or its first words), or one of the ways its citation is printed."""
    wanted = _plain(re.sub(r"\s+(?:v|vs|c)\.?\s+.*$", "", query.strip(), flags=re.I))
    named = named_by(identifier_keys(query))
    hits = [named] if named else []
    if not named and len(wanted) >= 2:
        starts = wanted + " " if len(wanted) >= 4 and wanted not in _COMMON_WORDS else None
        hits = [case for case in cases() if (short := _plain(case["short"])) == wanted or (starts and short.startswith(starts))]
    if not hits:
        return []
    counts = citing_counts(db)
    found = [_summary(case, counts[case["slug"]]) for case in hits if counts[case["slug"]]]
    return sorted(found, key=lambda c: -c["cited_by"])[:limit]


def _citing(db: Session, slug: str) -> list[dict[str, Any]]:
    """The decisions that cite the case, newest first, with the first full citation in each."""

    def make() -> list[dict[str, Any]]:
        mentions = _mentions(db).get(slug) or {}
        if not mentions:
            return []
        out = []
        for row in db.execute(text(_CITING.format(results=decision_results.results_table(db, "case_id = c.id"))), {"ids": list(mentions)}).mappings():
            rows = mentions[int(row["id"])]
            first = next((r for r in rows if r["kind"] == "case" and r["paragraph_index"] is not None), None) or rows[0]
            side = outcome_sides.normalize_side(row["gov_side"])
            result = decision_results.government_result(row["kind"], row["result"], row["flagged"], side)
            out.append(
                {
                    "case_id": int(row["id"]), "title": row["title"], "citation": row["citation"], "court": row["court"],
                    "date": shown_date(row["citation"], row["date"]), "year": decision_year(row["citation"], row["date"]),
                    "result": result if result in ("won", "lost", "mixed") else None, "mentions": len(rows),
                    "version_id": first["case_version_id"], "paragraph_index": first["paragraph_index"], "citation_text": first["citation_text"],
                }
            )
        out.sort(key=lambda r: (str(r["date"] or ""), r["case_id"]), reverse=True)
        return out

    return _citing_cache.get(slug, make)


def _around(paragraph: str, citation: str) -> tuple[str, str, str]:
    """The paragraph cut into (before, the citation, after), shortened to the words around the citation when it is long."""
    paragraph = re.sub(r"^\s*\[\d+\]\s*", "", re.sub(r"\s+", " ", paragraph or "")).strip()  # the page prints the number itself
    citation = re.sub(r"\s+", " ", citation or "").strip()
    at = paragraph.find(citation) if citation else -1
    if at < 0:
        return (paragraph if len(paragraph) <= _LONGEST_TEXT else paragraph[:_LONGEST_TEXT].rsplit(" ", 1)[0] + " …"), "", ""
    before, after = paragraph[:at], paragraph[at + len(citation):]
    room = max(200, _LONGEST_TEXT - len(citation))
    keep_after = min(len(after), max(room // 3, room - len(before)))
    keep_before = min(len(before), room - keep_after)
    if keep_before < len(before):
        before = "… " + before[len(before) - keep_before:].split(" ", 1)[-1]
    if keep_after < len(after):
        after = after[:keep_after].rsplit(" ", 1)[0] + " …"
    return before, citation, after


def page(db: Session, slug: str, *, court: str = "", result: str = "", year: int | None = None, sort: str = "newest", number: int = 1) -> dict[str, Any] | None:
    """Everything the page of one case shows, or None for a case that is not listed."""
    case = by_slug().get(slug)
    if case is None:
        return None
    citing = _citing(db, slug)
    kept = [
        r for r in citing
        if (not court or r["court"] == court) and (not year or r["year"] == year) and (not result or (r["result"] or "unknown") == result)
    ]
    if sort == "oldest":
        kept = kept[::-1]
    elif sort == "mentions":
        kept = sorted(kept, key=lambda r: -r["mentions"])
    pages = max(1, -(-len(kept) // PAGE_SIZE))
    number = min(max(1, number), pages)
    shown = [dict(r) for r in kept[(number - 1) * PAGE_SIZE : number * PAGE_SIZE]]
    wanted = [(r["version_id"], r["paragraph_index"]) for r in shown if r["paragraph_index"] is not None]
    texts = {}
    if wanted:
        rows = db.execute(text(_PARAGRAPHS), {"versions": [w[0] for w in wanted], "indexes": [w[1] for w in wanted]}).mappings()
        texts = {(int(r["version_id"]), int(r["paragraph_index"])): r for r in rows}
    for r in shown:
        paragraph = texts.get((r.pop("version_id"), r.pop("paragraph_index")))
        r["paragraph"] = int(paragraph["number"]) if paragraph and paragraph["number"] is not None else None
        r["before"], r["cited"], r["after"] = _around(paragraph["text"] if paragraph else "", r.pop("citation_text"))
    results = Counter(r["result"] or "unknown" for r in citing)
    years = Counter(r["year"] for r in citing if r["year"])
    return {
        "case": _summary(case, len(citing)), "mentions": sum(r["mentions"] for r in citing),
        "results": {k: results[k] for k in ("won", "lost", "mixed", "unknown")},
        "years": [(y, years[y]) for y in range(min(years), max(years) + 1)] if years else [],
        "courts": [(c, n) for c, n in Counter(r["court"] for r in citing).most_common()],
        "total": len(kept), "page": number, "pages": pages, "rows": shown,
        "filters": {"court": court, "result": result, "year": year, "sort": sort},
    }
