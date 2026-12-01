"""Law references, extract step (statute wave E3): four cheap fixes for rows that are not law references as printed.
Pure functions on the rows and the decision text: no database, no network, no model.

Each fix removes a row and lists it in `not_laws` with a reason, so the drop can be checked:
  * `span_cut_inside_word`: the words end in the middle of a longer word ("Real and Mixed Act" taken from "Real and Mixed
    Actions", "Women's Legal Education and Act" from "... Action Fund").
  * `number_cut_short`: the section number is cut out of a longer number ("section 101.3" from "section 101.3.7"; Acts
    do not number sections three levels deep, so a number like that belongs to a policy or a code of conduct).
  * `amendment_note`: "as am SC 2002, c 8, s 182(3)(a)" and "as am SOR/98-235, ss 1-6" give sections of the amending
    enactment, not of the law named before.
  * `case_name_contains_an_act`: "Reference re ss. 193 and 195.1(1)(c) of the Criminal Code (Man.), [1990] 1 S.C.R. 1123".
"""

from __future__ import annotations

import re

from backend.citation_refine.models import RefinedStatuteReference

# words that end a name row: the span stops inside a longer word
_WORD_CHAR_AFTER_RE = re.compile(r"[^\W\d_]", re.UNICODE)
# the number goes on: "101.3" followed by ".7", "11.3" followed by ".10", or a digit
_NUMBER_GOES_ON_RE = re.compile(r"\.\d|\d")
# "as am SC 2002, c 8, " / "as amended by SOR/98-235, " / "am. S.C. 2008, c. 28, " right before the row
_AS_AM_RE = re.compile(
    r"\b(?:as\s+)?am(?:ended|\.)?\s*(?:by\s+|in\s+)?"
    r"(?:S\.?\s?C\.?|S\.?\s?O\.?|R\.?\s?S\.?\s?C\.?|SOR|DORS|SI|TR)[\s/]*\d{2,4}(?:[-–]\d+)*"
    r"(?:,?\s*(?:c\.?|ch\.?)\s*[A-Z0-9][\w.\-]*)?[,\s]*$",
    re.IGNORECASE,
)
# a case name that holds the words: "Reference re ss. 193 ... of the Criminal Code (Man.), [1990] 1 S.C.R. 1123"
_REFERENCE_RE_BEFORE_RE = re.compile(r"\b(?:Reference\s+re|Reference\s+as\s+to|In\s+re|Renvoi\s+relatif\s+(?:à|au|aux))\s*:?\s*$", re.IGNORECASE)
_CASE_CITE_AFTER_RE = re.compile(r"^[\s,]*\((?:[A-Za-z.]+\s?){1,4}\)[\s,]*(?:\[\d{4}\]|\(\d{4}\))")


def _drop_reason(row: RefinedStatuteReference, text: str) -> str | None:
    s, e = row.offset_start, row.offset_end
    words = text[s:e]
    after = text[e : e + 12]
    if row.provision:
        # the number is the last thing in the span and it goes on after the span
        if words[-1:].isdigit() or words[-1:] == ")":
            if re.match(r"\.\d", after) or (words[-1:].isdigit() and after[:1].isdigit()):
                return "number_cut_short"
    if words[-1:].isalpha() and _WORD_CHAR_AFTER_RE.match(after[:1]):
        return "span_cut_inside_word"
    before = text[max(0, s - 120) : s]
    if _AS_AM_RE.search(before):
        return "amendment_note"
    if _REFERENCE_RE_BEFORE_RE.search(before) or (row.provision and _CASE_CITE_AFTER_RE.match(text[e : e + 60]) and re.search(r"\bre\b", before[-40:], re.IGNORECASE)):
        return "case_name_contains_an_act"
    return None


def drop_rows_that_are_not_references(
    rows: list[RefinedStatuteReference], text: str
) -> tuple[list[RefinedStatuteReference], list[tuple[int, int, str, str]]]:
    """Return (kept rows, drops). A drop is (start, end, words, reason)."""
    kept: list[RefinedStatuteReference] = []
    drops: list[tuple[int, int, str, str]] = []
    for r in rows:
        reason = _drop_reason(r, text)
        if reason is None:
            kept.append(r)
            continue
        item = (r.offset_start, r.offset_end, text[r.offset_start : r.offset_end], reason)
        if item not in drops:
            drops.append(item)
    return kept, drops
