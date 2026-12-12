"""Read-only checks on a planned statute-reference run (SELECT only: no write, no temporary object, no key reading).

1. Decisions of the plan that have no current stored copy (ingest_v2.case_current): who, why, their references.
2. References that do not sit inside one stored paragraph: where they sit (in a heading, between paragraphs inside a part,
   crossing a paragraph boundary, before the first or after the last paragraph), and, for a random sample, whether the words
   at the offsets in the decision's source text (public.cases.full_text) are the words of the reference.

Every statement in this module is a SELECT. A test reads the module and refuses anything else.
"""

from __future__ import annotations

import bisect
import random
from collections import Counter, defaultdict

from sqlalchemy import text
from sqlalchemy.engine import Connection

SCHEMA = "ingest_v2"

CATEGORIES = (
    "crossing_a_paragraph_boundary",
    "in_a_heading",
    "before_the_first_paragraph",
    "after_the_last_paragraph",
    "between_paragraphs_inside_a_part",
    "outside_every_part",
)


def classify_outside(paragraphs: list[tuple[int, int]], headings: list[tuple[int, int]], parts: list[tuple[int, int]], start: int, end: int) -> str | None:
    """Where a reference sits relative to the stored paragraphs of its decision; None when it is inside ONE paragraph.
    ``paragraphs`` are (start, end) sorted by start, end exclusive. Mutually exclusive, tested in this order."""
    starts = [p[0] for p in paragraphs]
    k = bisect.bisect_right(starts, start) - 1
    if k >= 0 and end <= paragraphs[k][1]:
        return None
    if k >= 0 and start < paragraphs[k][1]:
        return "crossing_a_paragraph_boundary"  # begins inside a paragraph, ends after it
    nxt = paragraphs[k + 1][0] if k + 1 < len(paragraphs) else None
    if nxt is not None and end > nxt:
        return "crossing_a_paragraph_boundary"  # begins between paragraphs, runs into the next one
    if any(a <= start and end <= b for a, b in headings):
        return "in_a_heading"
    if not paragraphs or end <= paragraphs[0][0]:
        return "before_the_first_paragraph"
    if start >= paragraphs[-1][1]:
        return "after_the_last_paragraph"
    if any(a <= start and end <= b for a, b in parts):
        return "between_paragraphs_inside_a_part"
    return "outside_every_part"


def no_version_report(conn: Connection, case_ids: list[int]) -> list[dict]:
    """For decisions with no current stored copy: what the database holds about each (SELECT only)."""
    out = []
    for cid in case_ids:
        row = conn.execute(text("SELECT id, court, citation, length(full_text), full_text IS NULL OR full_text = '' FROM public.cases WHERE id = :i"), {"i": cid}).one_or_none()
        vers = conn.execute(
            text(f"SELECT version_id, run_id, status, chunker_version, source_length, flags::text FROM {SCHEMA}.case_versions WHERE case_id = :i ORDER BY run_id"), {"i": cid}
        ).all()
        cur = conn.execute(text(f"SELECT version_id, run_id FROM {SCHEMA}.case_current WHERE case_id = :i"), {"i": cid}).all()
        out.append({"case_id": cid, "in_cases": row is not None, "court": row[1] if row else None, "citation": row[2] if row else None,
                    "text_length": row[3] if row else None, "text_empty": row[4] if row else None, "versions": [tuple(v) for v in vers], "current": [tuple(c) for c in cur]})
    return out


def geometry(conn: Connection, case_ids: list[int], batch: int = 300):
    """Yield (case id, version id, paragraphs, headings, parts) for each decision that has a current version; decisions without are yielded with None."""
    for i in range(0, len(case_ids), batch):
        chunk = case_ids[i:i + batch]
        cur = {c: v for c, v in conn.execute(text(f"SELECT case_id, version_id FROM {SCHEMA}.case_current WHERE case_id = ANY(:ids)"), {"ids": chunk})}
        vids = sorted(cur.values())
        par: dict[int, list] = defaultdict(list)
        head: dict[int, list] = defaultdict(list)
        part: dict[int, list] = defaultdict(list)
        if vids:
            for v, a, b in conn.execute(text(f"SELECT version_id, start_offset, end_offset FROM {SCHEMA}.paragraphs WHERE version_id = ANY(:v) ORDER BY version_id, start_offset"), {"v": vids}):
                par[v].append((a, b))
            for v, a, b in conn.execute(text(f"SELECT version_id, start_offset, end_offset FROM {SCHEMA}.headings WHERE version_id = ANY(:v)"), {"v": vids}):
                head[v].append((a, b))
            for v, a, b in conn.execute(text(f"SELECT version_id, start_offset, end_offset FROM {SCHEMA}.parts WHERE version_id = ANY(:v)"), {"v": vids}):
                part[v].append((a, b))
        for c in chunk:
            v = cur.get(c)
            yield (c, v, par.get(v, []), head.get(v, []), part.get(v, [])) if v is not None else (c, None, [], [], [])


def breakdown(conn: Connection, refs: list[tuple[int, int, int]]):
    """refs: (case id, start, end). Returns (per category: reference count, per category: decision count, outside refs by category)."""
    by_case: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for c, a, b in refs:
        by_case[c].append((a, b))
    refs_by_cat: Counter = Counter()
    cases_by_cat: dict[str, set] = defaultdict(set)
    outside: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
    no_version: list[int] = []
    inside = 0
    for c, v, par, head, part in geometry(conn, sorted(by_case)):
        if v is None:
            no_version.append(c)
            continue
        for a, b in by_case[c]:
            cat = classify_outside(par, head, part, a, b)
            if cat is None:
                inside += 1
                continue
            refs_by_cat[cat] += 1
            cases_by_cat[cat].add(c)
            outside[cat].append((c, a, b))
    return refs_by_cat, {k: len(v) for k, v in cases_by_cat.items()}, outside, no_version, inside


def source_check(conn: Connection, sample: list[tuple[str, int, int, int, str]], context: int = 40):
    """sample: (category, case id, start, end, reference text). Compares the words at the offsets in public.cases.full_text with the
    reference text. Returns (matches, mismatches, rows) with rows = (category, case, start, end, reference text, source words, before, after, length ok)."""
    lengths: dict[int, tuple[int, int | None]] = {}
    rows = []
    ok = bad = 0
    for cat, c, a, b, ref in sample:
        got = conn.execute(
            text("SELECT substring(full_text FROM :s FOR :n), substring(full_text FROM greatest(:s - :k, 1) FOR least(:k, :s - 1)), substring(full_text FROM :e + 1 FOR :k) "
                 "FROM public.cases WHERE id = :i"),
            {"s": a + 1, "n": b - a, "k": context, "e": b, "i": c},
        ).one_or_none()
        if c not in lengths:
            r = conn.execute(text(f"SELECT (SELECT length(full_text) FROM public.cases WHERE id = :i), (SELECT cv.source_length FROM {SCHEMA}.case_current cc JOIN {SCHEMA}.case_versions cv ON cv.version_id = cc.version_id WHERE cc.case_id = :i)"), {"i": c}).one()
            lengths[c] = (r[0], r[1])
        words, before, after = (got if got else (None, None, None))
        same = words == ref
        ok += same
        bad += not same
        rows.append((cat, c, a, b, ref, words, before, after, lengths[c][0] == lengths[c][1]))
    return ok, bad, rows, sum(1 for l, s in lengths.values() if l != s)


def pick_sample(outside: dict[str, list[tuple[int, int, int]]], refs_text: dict, size: int, seed: int, per_category: int = 20):
    """At least ``per_category`` from each category (if it has that many), the rest at random over all outside references."""
    rnd = random.Random(seed)
    chosen: list[tuple[str, int, int, int]] = []
    seen = set()
    for cat in CATEGORIES:
        items = sorted(outside.get(cat, []))
        for c, a, b in rnd.sample(items, min(per_category, len(items))):
            chosen.append((cat, c, a, b))
            seen.add((c, a, b))
    pool = sorted((cat, c, a, b) for cat in CATEGORIES for c, a, b in outside.get(cat, []))
    rnd.shuffle(pool)
    for cat, c, a, b in pool:
        if len(chosen) >= size:
            break
        if (c, a, b) not in seen:
            chosen.append((cat, c, a, b))
            seen.add((c, a, b))
    return [(cat, c, a, b, refs_text[(c, a, b)]) for cat, c, a, b in chosen]
