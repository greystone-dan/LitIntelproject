"""The reader's answer as rows for ingest_v2.case_citations, and back again (pure Python).

No new columns are needed. What the linker must know about a case travels with its rows:
  identifiers    every number the decision prints for the case, on every row of the case
  case_name      the name of the case as the decision prints it in full, on every row
  group_index    which case of this decision the row means; group_size: how many times the decision mentions it
  flags          "case_style:v|re|short", "case_court:FCA", "case_year:1999", "case_date:2007-03-31" on the first row of the case;
                 "case_history_of:3" when it is printed as a later or earlier step of another case ("aff'd 2005 FCA 11");
                 "also_named:..." when the decision prints a second full name; "fits_case:4" for a short name that fits several cases;
                 "case_name_from:note" when the number stands alone in a note and the name was taken from the text; "how:..." the rule that joined the row to its case
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from .links import CaseRef, name_key
from .reader import CaseResult

CONFIDENCE = {"number": 0.98, "footnote": 0.95, "history": 0.9, "name": 0.9, "declared": 0.97, "no_full_citation": 0.5, "several": 0.5, "judgment_below": 0.9}


@dataclass
class CaseRow:
    """The fields the pipeline's row builder reads (citations._case_row)."""

    kind: str
    citation_text: str
    offset_start: int
    offset_end: int
    normalized_citation: str
    normalized_base: str
    identifiers: tuple[str, ...]
    pinpoint: str | None
    case_name: str | None
    confidence: float
    step: str
    group_index: int | None
    group_size: int | None
    extra_flags: list[str] = field(default_factory=list)


_NEUTRAL = re.compile(r"(?:19|20)\d\d (?:SCC|FCA|FC|FCT) \d+$")


def _label(name: str | None, shown: list[str]) -> str:
    """The case as people cite it: its name with its neutral citation, else with the first number printed."""
    number = next((x for x in shown if _NEUTRAL.match(x)), shown[0] if shown else "")
    if name and number:
        return name + (" " if number.startswith("(") else ", ") + number
    return name or number


def to_rows(text: str, result: CaseResult) -> list[CaseRow]:
    size: dict[int, int] = {}
    for m in result.mentions:
        if m.authority is not None:
            size[m.authority] = size.get(m.authority, 0) + 1
    seen: set[int] = set()
    out = []
    for m in result.mentions:
        a = result.authorities[m.authority] if m.authority is not None else None
        flags = [f"how:{m.how}"] if m.how else []
        keys: tuple[str, ...] = tuple(a.keys) if a else ()
        name = a.name if a else m.name
        if a is None:
            flags += [f"fits_case:{i}" for i in m.fits]
        elif a.index not in seen:
            seen.add(a.index)
            flags.append(f"case_style:{a.style or 'none'}")
            flags += [f"case_court:{c}" for c in sorted(a.courts)] + [f"case_year:{y}" for y in sorted(a.years)]
            if m.how == "footnote" and m.kind == "neutral":
                flags.append("case_name_from:note")
            if a.dated:
                flags.append(f"case_date:{a.dated}")
            if a.history_of is not None:
                flags.append(f"case_history_of:{a.history_of}")
            keep = {name_key(name)}
            for n in a.names:
                if name_key(n) not in keep:
                    keep.add(name_key(n))
                    flags.append(f"also_named:{n[:120]}")
        pin = "; ".join(m.pins) or None
        normal = _label(name, a.shown if a else [])
        out.append(CaseRow(m.kind, text[m.start : m.end], m.start, m.end, f"{normal} {pin}" if pin else normal, normal, keys, pin, name,
                           CONFIDENCE.get(m.how, 0.9), f"case_{m.how or 'read'}", m.authority, size.get(m.authority) if a else None, flags))
    return out


def refs_from_rows(rows: list[dict]) -> tuple[list[CaseRef], dict[int, int], dict[int, tuple[int, ...]]]:
    """Stored rows -> (the cases of the decision, row_seq -> case, row_seq -> the cases a short name fits)."""
    refs: dict[int, CaseRef] = {}
    of: dict[int, int] = {}
    fits: dict[int, tuple[int, ...]] = {}
    for r in rows:
        flags = [f for f in r.get("flags") or [] if isinstance(f, str)]
        g = r.get("group_index")
        if g is None:
            fits[r["row_seq"]] = tuple(int(f.split(":", 1)[1]) for f in flags if f.startswith("fits_case:"))
            continue
        of[r["row_seq"]] = g
        ref = refs.get(g)
        if ref is None:
            ref = refs[g] = CaseRef(g, r.get("case_name"), "", list(r.get("identifiers") or []), set(), set(), [r["case_name"]] if r.get("case_name") else [])
        for f in flags:
            head, _, value = f.partition(":")
            if head == "case_style":
                ref.style = "" if value == "none" else value
            elif head == "case_court":
                ref.courts.add(value)
            elif head == "case_year":
                ref.years.add(int(value))
            elif head == "case_name_from":
                ref.name_from_note = True
            elif head == "case_date":
                ref.dated = value
            elif head == "case_history_of":
                ref.history_of = int(value)
            elif head == "also_named":
                ref.names.append(value)
    return list(refs.values()), of, fits
