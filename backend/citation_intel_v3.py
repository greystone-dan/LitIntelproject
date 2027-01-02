"""Citation Intelligence (the panel inside the reader) on the v3 tables (ILIT_READ_V3). DRAFT, read only.

One query returns every mention of the authority (one row per resolved citation in the newest resolve run) with the
citing decision's court, date, judge, ruling and government side; the panels are then counted in Python. Government
win/loss uses backend/ingest_v2/outcome_sides.py on the stored ruling and the stored government side.
"""

from __future__ import annotations

import threading
import time
from collections import Counter, OrderedDict, defaultdict
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import citation_map as cm
from . import decision_results, v3_read
from .database import Case
from .decision_dates import date_is_wrong, decision_year, shown_date
from .ingest_v2 import outcome_sides

_MENTIONS = f"""
    SELECT r.resolution_id, r.cite_id, r.source_case_id, cc.citation_text, cc.paragraph_index,
           c.title, c.citation, c.court, c.date,
           coalesce(m.fields -> 'author' -> 0 ->> 'value', m.fields -> 'panel_judge' -> 0 ->> 'value',
                    m.fields -> 'header_judge' -> 0 ->> 'value', m.fields -> 'back_judge' -> 0 ->> 'value',
                    m.fields -> 'panel_member' -> 0 ->> 'value') AS judge_a,
           NULL::text AS judge_b,
           m.fields -> 'government_side' -> 0 ->> 'value' AS gov_side,
           o.kind, o.result, o.flagged
      FROM ingest_v2.case_citation_resolutions r
      JOIN ingest_v2.case_citations cc ON cc.cite_id = r.cite_id
      {v3_read.res_current('r')}
      JOIN public.cases c ON c.id = r.source_case_id
      LEFT JOIN LATERAL (SELECT fields FROM ingest_v2.case_metadata_all
                          WHERE case_id = r.source_case_id AND run_id IN (SELECT run_id FROM ingest_v2.metadata_all_runs WHERE state = 'finished') ORDER BY run_id DESC LIMIT 1) m ON true
      LEFT JOIN LATERAL {{results}} o ON true
     WHERE r.resolve_run_id = {v3_read.RES_IDS}
       AND r.target_case_id = :c AND r.resolution = 'resolved' AND r.source_case_id <> :c
     ORDER BY c.date DESC NULLS LAST, r.source_case_id, r.cite_id
"""


# Opening the panel asks for the overview, the table and the timeline at once, and each read every mention again: 44,486
# rows for Vavilov, 17 to 25 s for the panel on the PC (01-02). The mentions of a decision are now read once and kept for
# half an hour (as citation_usage does), and a second request for the same decision waits for the first instead of reading
# them again. The key holds the citation run numbers, so a new run is read at once. Nothing is kept when the key cannot be
# read (a fake session in tests). The rows are shared: callers only read them.
MENTIONS_SECONDS = 1800
MENTIONS_KEPT = 12
_KEPT: OrderedDict[tuple[Any, ...], tuple[float, list[dict[str, Any]]]] = OrderedDict()
_KEPT_LOCK = threading.Lock()
_CASE_LOCKS: dict[int, threading.Lock] = {}


def _mentions(db: Session, case_id: int) -> list[dict[str, Any]]:
    runs = v3_read.runs_key(db)
    if runs is None:
        return _read_mentions(db, case_id)
    key = (case_id, runs)
    with _KEPT_LOCK:
        lock = _CASE_LOCKS.setdefault(case_id, threading.Lock())
    with lock:
        with _KEPT_LOCK:
            hit = _KEPT.get(key)
            if hit and time.monotonic() - hit[0] < MENTIONS_SECONDS:
                _KEPT.move_to_end(key)
                return hit[1]
        rows = _read_mentions(db, case_id)
        with _KEPT_LOCK:
            _KEPT[key] = (time.monotonic(), rows)
            _KEPT.move_to_end(key)
            while len(_KEPT) > MENTIONS_KEPT:
                _KEPT.popitem(last=False)
        return rows


def _read_mentions(db: Session, case_id: int) -> list[dict[str, Any]]:
    sql = _MENTIONS.format(results=decision_results.results_table(db, "case_id = r.source_case_id"))
    rows = [dict(r) for r in db.execute(text(v3_read.live(db, sql)), {"c": case_id}).mappings()]
    for r in rows:
        r["judge"] = r["judge_a"] or r["judge_b"]
        r["year"], r["shown_date"] = decision_year(r["citation"], r["date"]), shown_date(r["citation"], r["date"])
        if date_is_wrong(r["citation"], r["date"]):
            r["date"] = None  # not used for the first and latest dates
        side = outcome_sides.normalize_side(r["gov_side"])
        r["gov_result"] = decision_results.government_result(r["kind"], r["result"], r["flagged"], side)
    return rows


def _by_case(rows: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        out[r["source_case_id"]].append(r)
    return out


def overview(db: Session, case_id: int) -> dict[str, Any]:
    rows = _mentions(db, case_id)
    per_case = _by_case(rows)
    counts = [len(v) for v in per_case.values()]
    authority = db.get(Case, case_id)
    top_case = max(per_case.values(), key=len, default=None)
    top_citing = (
        {"case_id": top_case[0]["source_case_id"], "title": top_case[0]["title"], "citation": top_case[0]["citation"], "mention_count": len(top_case)}
        if top_case else None
    )
    court_counts = Counter(v[0]["court"] for v in per_case.values() if v[0]["court"])
    judge_counts = Counter(v[0]["judge"] for v in per_case.values() if v[0]["judge"])
    top_court = {"court": c, "case_count": n} if (c := court_counts.most_common(1)) and (c := c[0][0]) and (n := court_counts[c]) else None
    top_judge = {"judge": j, "case_count": n} if (j := judge_counts.most_common(1)) and (j := j[0][0]) and (n := judge_counts[j]) else None
    statutes = Counter()
    if per_case:
        for ref, n in db.execute(
            text(
                "SELECT s.normalized_reference, count(DISTINCT s.source_case_id) FROM ingest_v2.statute_refs s "
                f"{v3_read.stat_current_join('s', ':ids')} WHERE s.normalized_reference IS NOT NULL "
                "AND s.source_case_id = ANY(:ids) GROUP BY 1 ORDER BY 2 DESC LIMIT 1"
            ),
            {"ids": list(per_case)},
        ):
            statutes[ref] = int(n)
    top_statute = next(iter([{"provision": k, "case_count": v} for k, v in statutes.most_common(1)]), None)
    avg = round(sum(counts) / len(counts), 2) if counts else 0.0
    dates = [r["date"] for r in rows if r["date"]]
    insights = cm._build_citation_intelligence_insights(
        len(per_case), len(rows), avg, max(counts, default=0),
        top_citing_case=top_citing, top_court=top_court, top_judge=top_judge, top_statute=top_statute,
    )
    return {
        "case_id": case_id,
        "title": authority.title if authority else None,
        "citation": authority.citation if authority else None,
        "court": authority.court if authority else None,
        "date": str(authority.date) if authority and authority.date else None,
        "in_degree": len(per_case),
        "pagerank": None,
        "unique_citing_cases": len(per_case),
        "total_occurrences": len(rows),
        "avg_mentions_per_case": avg,
        "max_mentions_in_single_case": max(counts, default=0),
        "top_citing_case": top_citing,
        "top_court": top_court,
        "top_judge": top_judge,
        "top_statute": top_statute,
        "first_citation_date": str(min(dates)) if dates else None,
        "most_recent_citation_date": str(max(dates)) if dates else None,
        "insights": insights,
    }


def timeline(db: Session, case_id: int) -> list[dict[str, Any]]:
    years: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in _mentions(db, case_id):
        if r["year"]:
            years[r["year"]].append(r)
    return [
        {"year": y, "citing_cases": len({m["source_case_id"] for m in v}), "occurrences": len(v)}
        for y, v in sorted(years.items())
    ]


def outcomes(db: Session, case_id: int) -> dict[str, Any]:
    totals: Counter = Counter()
    for v in _by_case(_mentions(db, case_id)).values():
        result = v[0]["gov_result"]
        totals[{"won": "government_win", "lost": "government_loss", "mixed": "mixed"}.get(result, "unknown")] += 1
    total = sum(totals.values())

    def pct(key: str) -> float:
        return round(100 * totals[key] / total, 1) if total else 0.0

    return {
        "government_win": totals["government_win"], "government_loss": totals["government_loss"],
        "mixed": totals["mixed"], "unknown": totals["unknown"], "total_cases": total,
        "government_win_pct": pct("government_win"), "government_loss_pct": pct("government_loss"),
        "mixed_pct": pct("mixed"), "unknown_pct": pct("unknown"),
    }


def courts(db: Session, case_id: int) -> list[dict[str, Any]]:
    per_case = _by_case(_mentions(db, case_id))
    by_court: dict[Any, list[int]] = defaultdict(list)
    for v in per_case.values():
        by_court[v[0]["court"]].append(len(v))
    total = len(per_case)
    return [
        {"court": c, "case_count": len(n), "occurrences": sum(n), "pct": round(100 * len(n) / total, 1) if total else 0.0}
        for c, n in sorted(by_court.items(), key=lambda kv: -len(kv[1]))
    ]


def judges(db: Session, case_id: int, limit: int = 30) -> list[dict[str, Any]]:
    by_judge: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in _mentions(db, case_id):
        if r["judge"]:
            by_judge[r["judge"]].append(r)
    out = []
    for judge, v in by_judge.items():
        dates = [m["date"] for m in v if m["date"]]
        out.append({
            "judge": judge, "case_count": len({m["source_case_id"] for m in v}), "occurrences": len(v),
            "first_use": str(min(dates)) if dates else None, "latest_use": str(max(dates)) if dates else None,
        })
    return sorted(out, key=lambda d: -d["case_count"])[:limit]


def statutes(db: Session, case_id: int, limit: int = 20) -> list[dict[str, Any]]:
    ids = list(_by_case(_mentions(db, case_id)))
    if not ids:
        return []
    rows = db.execute(
        text(
            "SELECT s.normalized_reference, count(DISTINCT s.source_case_id), count(*) FROM ingest_v2.statute_refs s "
            f"{v3_read.stat_current_join('s', ':ids')} WHERE s.normalized_reference IS NOT NULL "
            "AND s.source_case_id = ANY(:ids) GROUP BY 1 ORDER BY 2 DESC, 3 DESC LIMIT :lim"
        ),
        {"ids": ids, "lim": limit},
    )
    return [{"provision": p, "case_count": int(c), "occurrences": int(o)} for p, c, o in rows]


def companions(db: Session, case_id: int, limit: int = 20) -> list[dict[str, Any]]:
    ids = list(_by_case(_mentions(db, case_id)))
    if not ids:
        return []
    rows = db.execute(
        text(v3_read.live(db,
            "SELECT r.target_case_id, count(DISTINCT r.source_case_id) AS shared, count(*) AS occ "
            "FROM ingest_v2.case_citation_resolutions r "
            + v3_read.res_current("r") +
            f" WHERE r.resolve_run_id = {v3_read.RES_IDS} "
            "AND r.resolution = 'resolved' AND r.source_case_id = ANY(:ids) AND r.target_case_id <> :c "
            "GROUP BY 1 ORDER BY 2 DESC, 3 DESC, 1 LIMIT :lim"
        )),
        {"ids": ids, "c": case_id, "lim": limit},
    ).all()
    cases = {c.id: c for c in db.query(Case).filter(Case.id.in_([r[0] for r in rows])).all()}
    return [
        {"authority": cm._case_node(cases[t]), "shared_citing_cases": int(s), "citation_occurrences": int(o)}
        for t, s, o in rows if t in cases
    ]


def table(
    db: Session, case_id: int, *, page: int = 1, page_size: int = 50, year: int | None = None, court: str | None = None,
    judge: str | None = None, gov_outcome: str | None = None, min_mentions: int = 1,
) -> dict[str, Any]:
    rows = _mentions(db, case_id)
    per_case = _by_case(rows)
    keep = []
    for r in rows:
        if len(per_case[r["source_case_id"]]) < min_mentions:
            continue
        if year and r["year"] != year:
            continue
        if court and court.lower() not in (r["court"] or "").lower():
            continue
        if judge and judge.lower() not in (r["judge"] or "").lower():
            continue
        if gov_outcome and (r["gov_result"] or "").lower() != gov_outcome.lower():
            continue
        keep.append(r)
    total = len(keep)
    page_rows = keep[(page - 1) * page_size : page * page_size]
    return {
        "total": total, "page": page, "page_size": page_size, "total_pages": max(1, -(-total // page_size)),
        "rows": [
            {
                "citation_id": r["cite_id"], "case_id": r["source_case_id"], "case_title": r["title"],
                "case_citation": r["citation"], "court": r["court"], "date": str(r["shown_date"]) if r["shown_date"] else None,
                "judge": r["judge"], "gov_outcome": r["gov_result"], "mention_count": len(per_case[r["source_case_id"]]),
                "chunk_id": None, "chunk_index": r["paragraph_index"], "citation_text": r["citation_text"], "chunk_text": None,
            }
            for r in page_rows
        ],
    }
