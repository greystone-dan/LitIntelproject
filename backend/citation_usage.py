"""How a case is cited: which of its paragraphs other decisions name, and where in those decisions the citation sits.

Two figures for the Citation intelligence panel in the reader, read from the pipeline v3 tables (ILIT_READ_V3), read only:

* Paragraphs. For every decision that cites the case, the paragraph numbers its pinpoints name ("at para 85") that exist in
  the case (ingest_v2.case_citation_pinpoints, found numbers). Decisions that name no paragraph are counted apart, and so are
  decisions that cite only a page (older reports).
* Where. Each citation's place in the citing decision, two ways: its paragraph's position from the first paragraph to the
  last (0 to 100%), and the part of the decision it sits in, read from the headings above its paragraph ("Standard of
  review", "Analysis", ...). The part comes from word rules on heading text (section_of below), never from a model.

Measured offline on 54,083 FC, FCA and SCC decisions (12-29): 92% of citations inside the reasons sit under a heading, and
the part tells paragraphs apart: Kanthasamy para 44 is cited in a standard of review section 73% of the time, its paras 13
to 39 in the analysis about 75%; Agraira para 48 96% standard of review, paras 94 to 97 about 85% analysis.
"""

from __future__ import annotations

import re
import threading
import time
from collections import Counter, defaultdict
from typing import Any, Iterable

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import v3_read
from .decision_dates import decision_year

USAGE_VERSION = "1.0.0"

# ---------------------------------------------------------------------------------------------------------------
# The part of a decision, from its headings
# ---------------------------------------------------------------------------------------------------------------

SECTIONS = ("background", "framework", "standard", "parties", "analysis", "remedy")  # in reading order
SECTION_NAMES = {
    "background": "Introduction, facts and issues",
    "framework": "Law and test",
    "standard": "Standard of review",
    "parties": "Parties\u2019 arguments",
    "analysis": "Analysis",
    "remedy": "Conclusion, remedy and costs",
}

# "IV.", "A)", "(2)", "3.1" in front of a heading's words.
_LABEL = re.compile(r"^[\s\(\[]*(?:[ivxlcdm]+|[a-z]|\d+(?:\.\d+)*)[\.\)\]:\-\u2013\u2014]+\s*", re.I)
# Two headings glued on one line by the chunker: "IV. Analysis A. Was the decision reasonable?"
_GLUE = re.compile(r"\s+(?=(?:\(?[IVX]+|\(?[A-H]|\(?\d{1,2})[\.\)]\s+[A-Z\u00c0-\u00dd])")
_CONTENTS = re.compile(r"^(?:table of contents|table des mati\w*|contents)$", re.I)
_STANDARD = re.compile(
    r"standards? (?:of|for) (?:appellate |judicial )?review|norme[s]? de contr[ôo]le|applicable standard|standard applicable", re.I
)
# A heading that asks or answers whether the decision maker erred, or names a fairness question, is the analysis.
_ANALYSIS = re.compile(
    r"\?\s*$|^(?:did|was|were|is|are|does|do|has|have|had|should|can|could|must|may|whether)\b.*\b(?:breach|fair|fail)"
    r"|\berr(?:ed|or|s)?\b|\b(?:un)?reasonab\w*|^issue\s*(?:#|no\.?|number)?\s*\d|procedural fairness|duty of fairness"
    r"|natural justice|[ée]quit[ée] proc[ée]durale|^(?:analys|discussion|assessment|merits|application of)",
    re.I,
)
_ISSUES = re.compile(
    r"^(?:the )?(?:issues?|questions? (?:en litige|in issue|at issue)|points? in issue"
    r"|issues? (?:before the court|raised|on (?:judicial review|appeal)))$",
    re.I,
)
_CERTIFY = re.compile(r"certif\w*|question of general importance", re.I)
_APPLYING = re.compile(r"^(?:the )?application of\b|\banalys|\bdiscussion\b", re.I)
_CLOSING = re.compile(r"^(?:conclusions?|summary and conclusion|order|judgment|jugement|ordonnance)\b", re.I)
_RULES = (
    ("remedy", re.compile(
        r"^(?:the )?(?:costs?|d[ée]pens|certified questions?|questions? (?:for|to be|proposed for) certif\w*"
        r"|proposed (?:certified )?questions?|questions? certifi\w*|remed(?:y|ies)|relief|disposition|dispositif)\b", re.I)),
    ("framework", re.compile(
        r"^(?:the )?(?:legal|legislative|statutory|regulatory|relevant|applicable|governing|general) "
        r"(?:framework|scheme|context|provisions|legislation|law|principles|test)"
        r"|^(?:the )?(?:law|legislation|relevant law)(?: on| of| applicable)?\b|^(?:the )?(?:legal|applicable) (?:principles|test)"
        r"|^principles? applicable|^(?:the )?(?:basic|key|guiding|general legal) principles|^cadre (?:l[ée]gislatif|juridique|l[ée]gal)|^dispositions? (?:l[ée]gislatives|pertinentes|applicables)"
        r"|^droit applicable", re.I)),
    ("parties", re.compile(
        r"^(?:(?:the )?(?:parties|applicants?|respondents?|appellants?|plaintiffs?|defendants?|interveners?)[\u2019']?s?[\u2019']? (?:positions?|submissions|arguments)"
        r"|(?:positions?|submissions|arguments?)(?: of the parties| of the (?:applicants?|respondents?|appellants?|plaintiffs?|defendants?))?"
        r"|summary of (?:the )?(?:parties|submissions|arguments)|pr[ée]tentions|th[èe]ses|moyens|observations des parties)\b", re.I)),
    ("background", re.compile(
        r"^(?:the )?(?:background|facts?|factual (?:background|context|history)|overview|introduction|context|decision (?:under review|below|at issue|of the)"
        r"|impugned decision|(?:challenged|contested) decision|judicial history|procedural (?:history|background)|judgments? below|history"
        r"|aper[çc]u|contexte|faits|historique|d[ée]cision (?:contest[ée]e|vis[ée]e|faisant l)"
        r"|nature of the (?:matter|proceeding|application))\b", re.I)),
)


def _pieces(heading: str) -> list[str]:
    out = (_LABEL.sub("", p).strip().rstrip(".:").strip() for p in _GLUE.split((heading or "").strip()))
    return [p for p in out if p]


def _higher(chain: list[str], depth: int, k: int) -> list[str]:
    """The heading pieces above piece k of heading `depth`."""
    return _pieces(chain[depth])[:k] + [p for d in range(depth) for p in _pieces(chain[d])]


def section_of(chain: list[str]) -> str | None:
    """The part of the decision a paragraph sits in, from its headings (top heading first, the paragraph's own heading last).

    The deepest heading that says what it is wins. A heading straight above the paragraph that reads "Issues" means the
    issues are being stated; a heading below "Issues" names one issue and decides it (analysis). "Conclusion" closes the
    decision only as a top heading (inside Analysis it concludes one issue). Any other substantive heading is analysis.
    None when the paragraph sits under no heading."""
    if not chain:
        return None
    first = True
    for depth in range(len(chain) - 1, -1, -1):
        pieces = _pieces(chain[depth])
        for k in range(len(pieces) - 1, -1, -1):
            piece = pieces[k]
            if _CONTENTS.search(piece):
                continue
            if _ISSUES.search(piece):
                return "background" if first else "analysis"
            first = False
            if _CERTIFY.search(piece) and re.search(r"question", piece, re.I):
                return "remedy"
            if _APPLYING.search(piece) and not re.search(r"^(?:standards?|norme)", piece, re.I):
                return "analysis"
            if _STANDARD.search(piece):
                return "standard"
            if _ANALYSIS.search(piece):
                return "analysis"
            if depth == 0 and len(pieces) == 1 and _CLOSING.search(piece):
                return "remedy"
            for name, pattern in _RULES:
                if pattern.search(piece):
                    if name == "background" and any(_APPLYING.search(h) for h in _higher(chain, depth, k)):
                        return "analysis"  # "Introduction" or "Context" inside Analysis opens that analysis
                    return name
    return "analysis"


# ---------------------------------------------------------------------------------------------------------------
# Counting (pure: rows in, figures out)
# ---------------------------------------------------------------------------------------------------------------

TOP_PARAGRAPHS = 12
POSITION_BINS = 10
RECENT_YEARS = 3  # "recent" = the newest three years that hold a citing decision
MAIN_SECTION_SHARE = 0.6  # a paragraph is "mostly" cited in one part when 60% of its placed citations sit there
MAIN_SECTION_MIN = 5


def summarize(
    rows: Iterable[dict[str, Any]],
    paragraph_counts: dict[int, int],
    chains: dict[tuple[int, int], list[str]],
) -> dict[str, Any]:
    """rows: one per resolved citation of the case, with source_case_id, version_id, paragraph_index, year, found (paragraph
    numbers the pinpoint names that exist in the case), pin_status. paragraph_counts: {version_id: paragraphs}. chains:
    {(version_id, paragraph_index): heading texts, top first} for citing paragraphs that sit under a heading."""
    per_case: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        per_case[r["source_case_id"]].append(r)
    citing = len(per_case)
    years = {s: next((r["year"] for r in v if r.get("year")), None) for s, v in per_case.items()}
    newest = max((y for y in years.values() if y), default=None)
    recent_from = newest - RECENT_YEARS + 1 if newest else None
    recent_cases = {s for s, y in years.items() if y and recent_from and y >= recent_from}

    para_cases: dict[int, set[int]] = defaultdict(set)
    para_sections: dict[int, Counter] = defaultdict(Counter)
    with_paragraph = page_only = 0
    sections: Counter = Counter()
    unplaced = outside = 0
    bins = [0] * POSITION_BINS
    reliance = Counter()
    parts: dict[tuple[str, ...], str | None] = {}
    for source, mentions in per_case.items():
        n = len(mentions)
        reliance["once" if n == 1 else "two_three" if n <= 3 else "four_plus"] += 1
        found_any = False
        for r in mentions:
            found = [int(x) for x in (r.get("found") or [])]
            found_any = found_any or bool(found)
            for number in found:
                para_cases[number].add(source)
            ix, version = r.get("paragraph_index"), r.get("version_id")
            if ix is None:
                outside += 1
                continue
            total = paragraph_counts.get(version) or 0
            if total:
                bins[min(POSITION_BINS - 1, int((ix + 0.5) / total * POSITION_BINS))] += 1
            chain = tuple(chains.get((version, ix)) or ())
            section = parts.get(chain, "?")
            if section == "?":  # many citing decisions share the same headings ("Analysis > Standard of review")
                section = parts[chain] = section_of(list(chain))
            if section is None:
                unplaced += 1
                continue
            sections[section] += 1
            for number in set(found):
                para_sections[number][section] += 1
        if found_any:
            with_paragraph += 1
        elif any(r.get("pin_status") == "page_only" for r in mentions):
            page_only += 1

    def pct(n: int, d: int) -> float:
        return round(100 * n / d, 1) if d else 0.0

    recent_total = len(recent_cases)
    paragraphs = []
    for number in sorted(para_cases, key=lambda p: (-len(para_cases[p]), p))[:TOP_PARAGRAPHS]:
        cases = para_cases[number]
        placed = para_sections[number]
        placed_n = sum(placed.values())
        main = placed.most_common(1)[0] if placed else None
        recent = len(cases & recent_cases)
        paragraphs.append({
            "number": number,
            "cases": len(cases),
            "pct": pct(len(cases), citing),
            "recent_cases": recent,
            "recent_pct": pct(recent, recent_total),
            "sections": [{"key": k, "label": SECTION_NAMES[k], "mentions": placed[k], "pct": pct(placed[k], placed_n)} for k in SECTIONS if placed[k]],
            "main_section": main[0] if main and placed_n >= MAIN_SECTION_MIN and main[1] >= MAIN_SECTION_SHARE * placed_n else None,
        })
    placed_total = sum(sections.values())
    positioned = sum(bins)
    median = None
    if positioned:
        half, run = positioned / 2, 0
        for k, b in enumerate(bins):
            run += b
            if run >= half:
                median = round(100 * (k + 0.5) / POSITION_BINS)
                break
    return {
        "version": USAGE_VERSION,
        "citing_cases": citing,
        "mentions": sum(len(v) for v in per_case.values()),
        "with_paragraph": with_paragraph,
        "with_paragraph_pct": pct(with_paragraph, citing),
        "page_only": page_only,
        "no_pinpoint": citing - with_paragraph - page_only,
        "distinct_paragraphs": len(para_cases),
        "paragraphs": paragraphs,
        "recent_years": [recent_from, newest] if newest else None,
        "recent_citing_cases": recent_total,
        "sections": [{"key": k, "label": SECTION_NAMES[k], "mentions": sections[k], "pct": pct(sections[k], placed_total)} for k in SECTIONS],
        "placed_mentions": placed_total,
        "unplaced_mentions": unplaced,
        "outside_paragraphs": outside,
        "position": {"bins": bins, "mentions": positioned, "median_pct": median},
        "reliance": {k: reliance[k] for k in ("once", "two_three", "four_plus")},
    }


# ---------------------------------------------------------------------------------------------------------------
# Reading the database
# ---------------------------------------------------------------------------------------------------------------

# Vavilov is cited about 40,000 times. Each join below is an index probe per row: LATERAL ... LIMIT 1 keeps the planner
# from hashing whole tables (case_citations, paragraphs), which on the live machine's cold disk took most of the 10 seconds
# measured for Vavilov's first load.
_ROWS = f"""
    WITH r AS MATERIALIZED (
        SELECT r.resolution_id, r.cite_id, r.source_case_id, r.resolve_run_id
          FROM ingest_v2.case_citation_resolutions r
         WHERE r.resolve_run_id = {v3_read.RES_IDS}
           AND r.target_case_id = :c AND r.resolution = 'resolved' AND r.source_case_id <> :c),
    cur AS MATERIALIZED (  -- each citing decision's current citation run, looked up once per decision (v3_read.res_current)
        SELECT s.source_case_id,
               (SELECT max(d.run_id) FROM ingest_v2.citation_decisions d
                 WHERE d.source_case_id = s.source_case_id AND d.read_status = 'read' AND d.run_id IN {v3_read.FIN_CIT}) AS run_id
          FROM (SELECT DISTINCT source_case_id FROM r) s)
    SELECT r.source_case_id, cc.case_version_id AS version_id, cc.paragraph_index, ph.heading_index,
           c.citation, c.date, pp.found, pp.status AS pin_status
      FROM r
      JOIN cur cd ON cd.source_case_id = r.source_case_id
      JOIN {v3_read.CUR_RES} cb ON cb.citation_run_id = cd.run_id AND cb.rid = r.resolve_run_id
      CROSS JOIN LATERAL (
            SELECT x.case_version_id, x.paragraph_index FROM ingest_v2.case_citations x WHERE x.cite_id = r.cite_id LIMIT 1) cc
      CROSS JOIN LATERAL (SELECT k.citation, k.date FROM public.cases k WHERE k.id = r.source_case_id LIMIT 1) c
      LEFT JOIN LATERAL (
            SELECT p.heading_index FROM ingest_v2.paragraphs p
             WHERE p.version_id = cc.case_version_id AND p.paragraph_index = cc.paragraph_index LIMIT 1) ph ON true
      LEFT JOIN LATERAL (
            SELECT y.found, y.status FROM ingest_v2.case_citation_pinpoints y
             WHERE y.pin_run_id = ANY(ARRAY(SELECT generate_series(1, (SELECT max(pin_run_id) FROM ingest_v2.case_citation_pinpoints))))
               AND y.resolution_id = r.resolution_id ORDER BY y.pin_run_id DESC LIMIT 1) pp ON true
"""
_COUNTS = "SELECT version_id, count(*) AS n FROM ingest_v2.paragraphs WHERE version_id = ANY(:v) GROUP BY version_id"
_HEADINGS = (
    "SELECT u.v AS version_id, u.i AS heading_index, h.parent_index, h.text "
    "FROM unnest(CAST(:v AS bigint[]), CAST(:i AS integer[])) AS u(v, i) "
    "CROSS JOIN LATERAL (SELECT x.parent_index, x.text FROM ingest_v2.headings x "
    "WHERE x.version_id = u.v AND x.heading_index = u.i LIMIT 1) h"
)
MAX_HEADING_DEPTH = 6


def _chains(db: Session, own: dict[tuple[int, int], int]) -> dict[tuple[int, int], list[str]]:
    """own: {(version_id, paragraph_index): heading_index}. Returns each paragraph's heading chain, top heading first."""
    if not own:
        return {}
    headings: dict[tuple[int, int], tuple[int | None, str]] = {}
    want = {(ver, h) for (ver, _), h in own.items()}
    for _ in range(MAX_HEADING_DEPTH):
        want -= set(headings)
        if not want:
            break
        hv, hi = zip(*sorted(want))
        found = {(r.version_id, r.heading_index): (r.parent_index, r.text) for r in db.execute(text(_HEADINGS), {"v": list(hv), "i": list(hi)})}
        headings.update(found)
        want = {(ver, parent) for (ver, _), (parent, _t) in found.items() if parent is not None}
    out = {}
    for (ver, ix), h in own.items():
        chain: list[str] = []
        while h is not None and (ver, h) in headings and len(chain) < MAX_HEADING_DEPTH:
            parent, words = headings[(ver, h)]
            chain.append(words)
            h = parent
        out[(ver, ix)] = chain[::-1]
    return out


_CACHE: dict[int, tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()
CACHE_SECONDS = 1800  # the tables change only when a new run is stored and the site restarted
CACHE_SIZE = 300
EXCERPT_CHARS = 320


def usage(db: Session, case_id: int) -> dict[str, Any]:
    """The two figures for one case, with the opening words of its most cited paragraphs."""
    if not v3_read.enabled():
        return {"available": False}
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CACHE.get(case_id)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    # JIT compiling these plans cost more than running them (about 1 s of Vavilov's first load); off for this transaction only.
    db.execute(text("SET LOCAL jit = off"))
    rows = [dict(r) for r in db.execute(text(_ROWS), {"c": case_id}).mappings()]
    own: dict[tuple[int, int], int] = {}
    years: dict[int, int | None] = {}
    for r in rows:
        citation, date, heading = r.pop("citation"), r.pop("date"), r.pop("heading_index")
        source = r["source_case_id"]
        if source not in years:
            years[source] = decision_year(citation, date)
        r["year"] = years[source]
        if heading is not None and r["paragraph_index"] is not None:
            own[(r["version_id"], r["paragraph_index"])] = heading
    versions = sorted({r["version_id"] for r in rows if r["paragraph_index"] is not None})
    counts = {r.version_id: int(r.n) for r in db.execute(text(_COUNTS), {"v": versions})} if versions else {}
    chains = _chains(db, own)
    out = summarize(rows, counts, chains)
    numbers = [p["number"] for p in out["paragraphs"]]
    texts = v3_read.pinpoint_texts(db, {case_id: numbers}) if numbers else {}
    for p in out["paragraphs"]:
        words = " ".join((texts.get((case_id, p["number"])) or "").split())
        words = re.sub(r"^\[?\d+\]?\s*", "", words)  # the printed number is shown beside it
        p["excerpt"] = words[:EXCERPT_CHARS].rsplit(" ", 1)[0].rstrip(".,;:") + "\u2026" if len(words) > EXCERPT_CHARS else words
    out["available"] = True
    out["case_id"] = case_id
    with _CACHE_LOCK:
        if len(_CACHE) >= CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[case_id] = (now, out)
    return out
