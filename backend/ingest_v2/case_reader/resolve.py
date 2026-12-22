"""One decision's stored citation rows -> a link or a plain reason for each (pure Python, no database).

The rows come from the case reader (rows.py): each says which case of the decision it means. The link is worked out once for the case
(links.py) and every row of the case carries it, so a case is never linked in one paragraph and unlinked in the next.
"""

from __future__ import annotations

from .links import SEVERAL, Library, Link, link_authorities, settle_several
from .numbers import find_numbers
from .rows import refs_from_rows

CASE_KINDS = ("case", "case_short", "case_name", "neutral")


def from_case_reader(rows: list[dict]) -> bool:
    """Were these rows made by the case reader? Rows of the older reader do not say which case they mean."""
    return any(isinstance(f, str) and f.startswith(("case_style:", "fits_case:")) for r in rows for f in r.get("flags") or [])


def resolve_rows(rows: list[dict], source_case_id: int, lib: Library, source_date: str | None = None) -> list[dict]:
    """One part for each row, in the shape ingest_v2.case_citation_resolutions stores."""
    rows = sorted((r for r in rows if r["kind"] in CASE_KINDS), key=lambda r: r["row_seq"])
    refs, case_of, fits_of = refs_from_rows(rows)
    by_index = {a.index: a for a in refs}
    links = link_authorities(refs, lib, source_case_id, source_date)
    full: dict[int, int] = {}      # case -> the first row that cites it in full
    for r in rows:
        g = case_of.get(r["row_seq"])
        if g is not None and r["kind"] in ("case", "neutral"):
            full.setdefault(g, r["row_seq"])
    out = []
    for r in rows:
        seq = r["row_seq"]
        case = case_of.get(seq)
        candidates: tuple[int, ...] = ()
        if case is not None:
            link, anchor = links[case], full.get(case)
        else:
            link, candidates = settle_several(fits_of.get(seq, ()), links, lib, (r.get("pinpoint") or "",), by_index)
            anchor = next((full[i] for i in fits_of.get(seq, ()) if link.target and links.get(i) and links[i].target == link.target and i in full), None)
            if link.split:       # one name, two decisions: a row goes to the decision whose number it prints
                mine = {link.split[k] for n in find_numbers(r.get("citation_text") or "") for k in n.keys if k in link.split}
                candidates = tuple(dict.fromkeys(link.split.values()))
                if len(mine) == 1:
                    link, anchor, candidates = Link(mine.pop(), "reporter", None, link.key, "match"), None, ()
        rung = link.rung
        if link.target and r["kind"] in ("case_short", "case_name") and rung in ("neutral", "reporter"):
            rung = "short_anchor" if r["kind"] == "case_short" else "name_group"
        out.append({
            "row_seq": seq, "part_seq": 0, "target_case_id": link.target, "rung": rung if link.target else None,
            "reason": None if link.target else (link.reason or SEVERAL), "matched_key": link.key,
            "name_check": (link.reason or link.name_check) if link.target else link.name_check,
            "candidate_case_id": None if link.target else (link.candidate or (candidates[0] if candidates else None)),
            "anchor_row_seq": anchor if anchor != seq else None, "merged_row": False, "competing": len(candidates),
        })
    return out
