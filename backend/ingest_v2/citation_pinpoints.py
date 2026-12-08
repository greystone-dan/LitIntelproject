"""Paragraph pinpoints of resolved case citations, checked against the cited decision's stored paragraphs (pure Python, no database).

A resolved citation such as "Baker, 1999 CanLII 699 (SCC) at paras 27-29" names paragraphs 27 to 29 of the library decision it
points to. This module turns the reader's stored pinpoint words into those paragraph numbers (reusing
``backend.citation_refine.pinpoints``, the live parser) and checks each number against the numbers printed in the cited decision's
stored paragraphs (ingest_v2.paragraphs), so a link never names a paragraph that is not there.

Nothing here reads the meaning of the cited paragraph: a link says "the citing text names paragraph N of this decision and
paragraph N exists". Whether the paragraph supports the point is not judged.
"""

from __future__ import annotations

from backend.citation_refine.pinpoints import ParagraphPinpoints, _label, parse_all_pinpoints
from backend.citation_refine.models import PINPOINT_PAGE

PIN_VERSION = "0.2.0"

# A real range like "paras 33-64" is kept whole. The live parser cuts a sweep at 30 paragraphs (a heuristic for the live page);
# here only a sweep past 200 numbers is cut, and it says so (capped). Blind read 2026-12-08: 15 of 15 cut ranges were wrong at 30.
MAX_NUMBERS = 200

# "at para 46, 2002" and "at paras 37, [2007]": a year that follows the real numbers is the next citation's year, not a paragraph.
YEAR_LOW, YEAR_HIGH = 1900, 2035

# status, in the order of the table's CHECK:
#   ok                  every named paragraph exists in the cited decision (one paragraph each)
#   ok_ambiguous        every named paragraph exists but at least one number is printed on more than one paragraph (separate opinions restart numbering)
#   partly_missing      some named paragraphs exist, some do not
#   none_exist          none of the named paragraphs exists
#   target_unnumbered   the cited decision's paragraphs carry no printed numbers: nothing to check against
#   target_not_stored   the cited decision has no stored paragraphs in ingest_v2 yet
#   page_only           the pinpoint is a page (or footnote), kept as words, not linked to a paragraph
#   merged_row          the stored row holds several citations: which one the pinpoint belongs to is not known
STATUSES = ("ok", "ok_ambiguous", "partly_missing", "none_exist", "target_unnumbered", "target_not_stored", "page_only", "merged_row")


def _all_paragraphs(pins) -> ParagraphPinpoints | None:
    merged: list[int] = []
    open_ended = truncated = False
    for pin in pins:
        if pin.kind == PINPOINT_PAGE or pin.kind != "paragraph":
            continue
        open_ended = open_ended or pin.open_ended
        truncated = truncated or pin.truncated
        merged.extend(v for v in pin.values if v not in merged)
    if not merged:
        return None
    capped = truncated or len(merged) > MAX_NUMBERS
    paragraphs = tuple(merged[:MAX_NUMBERS])
    return ParagraphPinpoints(paragraphs, _label(paragraphs) + (" ff" if open_ended else ""), open_ended, capped)


def build(pinpoint: str | None, target: dict | None, *, merged_row: bool = False) -> dict | None:
    """One pinpoint record for one resolved citation, or None when the stored row has no pinpoint words.

    ``target`` is None when the cited decision has no stored paragraphs, else
    ``{"numbering": "bracket|bare|none", "by_number": {number: [paragraph_index, ...]}}``."""
    if not pinpoint or not pinpoint.strip():
        return None
    pins = parse_all_pinpoints(pinpoint)
    pages = sorted({v for p in pins if p.kind == PINPOINT_PAGE for v in p.values})
    para = _all_paragraphs(pins)
    year_dropped = False
    if para is not None and len(para.paragraphs) > 1 and YEAR_LOW <= para.paragraphs[-1] <= YEAR_HIGH:
        kept = tuple(n for n in para.paragraphs if not (YEAR_LOW <= n <= YEAR_HIGH) or n == para.paragraphs[0])
        kept = kept[:-1] if kept[-1] == para.paragraphs[-1] and len(kept) > 1 else kept
        para = ParagraphPinpoints(kept, _label(kept) + (" ff" if para.open_ended else ""), para.open_ended, para.capped)
        year_dropped = True
    rec = {
        "raw": " ".join(pinpoint.split()), "paragraphs": list(para.paragraphs) if para else [], "pages": pages,
        "label": para.label if para else None, "open_ended": bool(para and para.open_ended), "capped": bool(para and para.capped),
        "year_dropped": year_dropped, "found": [], "missing": [], "indexes": [], "ambiguous": [], "status": None,
    }
    if merged_row:
        rec["status"] = "merged_row"
    elif para is None:
        rec["status"] = "page_only"
    elif target is None:
        rec["status"] = "target_not_stored"
    elif target["numbering"] == "none" or not target["by_number"]:
        rec["status"] = "target_unnumbered"
    else:
        by_number = target["by_number"]
        for n in para.paragraphs:
            idx = by_number.get(n)
            if idx:
                rec["found"].append(n)
                rec["indexes"].extend(idx)
                if len(idx) > 1:
                    rec["ambiguous"].append(n)
            else:
                rec["missing"].append(n)
        if rec["open_ended"]:
            # "para 45 ff" names an unstated stretch: only the first number is checked, the rest is not claimed.
            rec["missing"] = [n for n in rec["missing"] if n == para.first]
        if not rec["found"]:
            rec["status"] = "none_exist"
        elif rec["missing"]:
            rec["status"] = "partly_missing"
        else:
            rec["status"] = "ok_ambiguous" if rec["ambiguous"] else "ok"
    return rec
