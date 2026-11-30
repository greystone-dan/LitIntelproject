"""Law references, extract step repairs (statute wave E1). Pure functions on the rows the finder returns plus the
decision text: no database, no network, no model.

The finder (backend.citation_refine) reads most law references right. The faults repaired here are the ones the
2026-11-30 audit found in how the section number and the Act's name are READ (which law a row is, is a later wave):
  * a row inside an amendment note ("[repl. 1997, c. 12, s. 81]") is not a reference: dropped;
  * the end of "R.S. 1985", a chapter number ("c. S.1") or a series ("U.N.T.S. 3") read as a section: dropped;
  * a bracketed short name read as a provision ("13(psea)", "12.3(above)"): removed from the provision and the span;
  * a space before a bracket ("subsection 99 (3.1)") that cut the section number: the span is extended;
  * Act names cut short: "Constitution Act" without ", 1982", "Civil Code" without "of Québec", "Information Act" without
    "Access to", "Harmonization Act" without ", No. 1";
  * French "article 272 de la Loi sur les chemins de fer" cut at "la Loi": the whole title is kept and the guessed
    Act is cleared (the words name it, or nothing does).
Every dropped row is returned with its reason, so a drop can be checked (it is not silent).
"""

from __future__ import annotations

import re
from dataclasses import replace

from backend.citation_refine.laws import _normalize_provision, _provision_parts
from backend.citation_refine.models import ACTION_CORRECTED, RefinedStatuteReference

# --------------------------------------------------------------------------- drops
# An unclosed "[am. ...", "[rep. & sub. ...", "[repl. ...", "[ad. ...", "[en. ..." before the row: the row is in an amendment note.
_AMEND_OPEN_RE = re.compile(r"\[\s*(?:am|rep|ad|repl|en|re-en|sub|rep\.\s*&\s*sub|idem)\b[^\[\]]{0,100}$", re.IGNORECASE)
_R_BEFORE_RE = re.compile(r"(?:\b[A-Z]\.){1,5}$")  # "R." of "R.S. 1985", "U.N.T." of "U.N.T.S. 3"
_CHAPTER_BEFORE_RE = re.compile(r"\b(?:c|ch|chap|chapter)\.?\s*$", re.IGNORECASE)
_CHAPTER_NUMBER_RE = re.compile(r"^[A-Z]{1,2}[.\-‑]?\s?\d")


def _drop_reason(row: RefinedStatuteReference, text: str) -> str | None:
    s, e = row.offset_start, row.offset_end
    words = text[s:e]
    before = text[max(0, s - 160) : s]
    if _AMEND_OPEN_RE.search(before) and "]" not in before[before.rfind("[") :]:
        return "amendment_note"
    if re.match(r"S\.\s?\d", words) and _R_BEFORE_RE.search(before):
        return "series_or_revision_year"  # "R.S. 1985", "U.N.T.S. 3": the S is the end of an abbreviation
    if _CHAPTER_BEFORE_RE.search(before) and _CHAPTER_NUMBER_RE.match(words):
        return "chapter_number"  # "R.S.O. 1990, c. S.1"
    if re.match(r"r\.?\s?\d", words) and re.search(r"\bc\.\s*[A-Z0-9][\w.\-‑–]*,\s*$", before):
        return "regulation_number_in_citation"  # "CQLR, c. P-38.0001, r. 1": the regulation's number, not a rule
    return None


# --------------------------------------------------------------------------- provision clean-up
_ROMAN_RE = re.compile(r"[ivxlc]{1,8}")
_LABEL_GROUP_RE = re.compile(r"\(\s*([A-Za-z]{3,})\s*\)")


def _is_junk_label(word: str) -> bool:
    """A bracketed group of three or more letters that is a short name or a word, not a paragraph label."""
    w = word.lower()
    if _ROMAN_RE.fullmatch(w):
        return False
    if len(set(w)) == 1:
        return False  # "(bbb)": Alberta-style repeated letters are real paragraph labels
    return True


def _clean_provision(provision: str | None) -> str | None:
    if not provision:
        return provision
    return re.sub(r"\(([A-Za-z]{3,})\)", lambda m: "" if _is_junk_label(m.group(1)) else m.group(0), provision)


def _set_provision(row: RefinedStatuteReference, provision: str) -> RefinedStatuteReference:
    parts = _provision_parts(provision)
    return replace(
        row,
        provision=provision,
        section=parts[0] if parts else None,
        subsection=parts[1] if len(parts) > 1 else None,
        paragraph=parts[2] if len(parts) > 2 else None,
        subparagraph=parts[3] if len(parts) > 3 else None,
        nested_depth=max(len(parts) - 1, 0) if parts else None,
    )


def _retarget_span(row: RefinedStatuteReference, text: str, start: int, end: int, action_note: str) -> RefinedStatuteReference:
    new_group = {}
    if row.group_start is not None:
        new_group = dict(group_start=start, group_end=end)
    return replace(
        row,
        offset_start=start,
        offset_end=end,
        citation_text=text[start:end],
        notes=(*row.notes, action_note),
        action=ACTION_CORRECTED,
        replaces=(*row.replaces, (row.offset_start, row.offset_end, row.normalized_citation)),
        **new_group,
    )


# --------------------------------------------------------------------------- numbers: a space before a bracket
_MORE_BRACKETS_RE = re.compile(r"(?:\s*\(\s*(?:[a-z]{1,2}|[ivx]{1,5}|[A-Z]|\d{1,3}(?:\.\d{1,2})?|[a-z]\.\d{1,2})\s*\))+")
_TAIL_PROVISION_RE = re.compile(r"\d{1,3}(?:\.\d{1,3})?[A-Za-z]?(?:\s*\(\s*[A-Za-z0-9.]{1,6}\s*\))*$")


def _extend_number(row: RefinedStatuteReference, text: str) -> RefinedStatuteReference:
    if not row.provision or row.group_size or row.provision_to:
        return row
    words = text[row.offset_start : row.offset_end]
    tail = _TAIL_PROVISION_RE.search(words)
    if tail is None or _normalize_provision(tail.group(0)) != row.provision:
        return row  # the span does not end at its own section number
    m = _MORE_BRACKETS_RE.match(text, row.offset_end)
    if m is None:
        return row
    new_end = m.end()
    new_provision = _normalize_provision(text[row.offset_end - len(tail.group(0)) : new_end])
    if not re.fullmatch(r"\d{1,3}(?:\.\d{1,3})?[a-z]?(?:\([a-z0-9.]{1,6}\))*", new_provision):
        return row
    moved = _retarget_span(row, text, row.offset_start, new_end, "number_extended_over_space")
    moved = _set_provision(moved, new_provision)
    if row.normalized_citation.endswith(row.provision):
        moved = replace(moved, normalized_citation=row.normalized_citation[: -len(row.provision)] + new_provision)
    return moved


# --------------------------------------------------------------------------- names
_YEAR_AFTER_RE = re.compile(r"^(?:,\s*|\s+\(\s*)(1867|1982)\s*\)?")
_QUEBEC_AFTER_RE = re.compile(r"^\s+(?:of|du|de)\s+(?:Quebec|Québec|Lower Canada)\b")
_NO_AFTER_RE = re.compile(r"^,\s*No\.\s*\d{1,2}\b")
_NAME_WORD_RE = re.compile(r"(?:[A-Z][\w’'\-]*|of|to|and|for|on|in|the|et|de|la|des|du)")


def _name_tail_start(words: str) -> int:
    """Where the Act's name begins inside the row's words (after any "section 12 of the")."""
    m = None
    for m in re.finditer(r"\b(?:of|under|in)\s+(?:the\s+)?(?=[A-Z])", words):
        pass
    return m.end() if m else 0


def _extend_name_end(row: RefinedStatuteReference, text: str) -> RefinedStatuteReference:
    words = text[row.offset_start : row.offset_end]
    after = text[row.offset_end : row.offset_end + 40]
    name = words[_name_tail_start(words) :]
    new_end = None
    if re.search(r"\bConstitution Act$", name):
        m = _YEAR_AFTER_RE.match(after)
        if m:
            new_end = row.offset_end + m.end()
    elif re.search(r"\bCivil Code$", name) and _QUEBEC_AFTER_RE.match(after):
        new_end = row.offset_end + _QUEBEC_AFTER_RE.match(after).end()
    elif re.search(r"\bHarmonization Act$", name) and _NO_AFTER_RE.match(after):
        new_end = row.offset_end + _NO_AFTER_RE.match(after).end()
    if new_end is None:
        return row
    return _retarget_span(row, text, row.offset_start, new_end, "name_extended")


def _index_titles():
    from backend.ingest_v2.statute_check import _norm, load_index

    idx = load_index()
    return idx, _norm


def _extend_name_start(row: RefinedStatuteReference, text: str) -> RefinedStatuteReference:
    """A name that starts mid-title ("Information Act" after "Access to"): join it when the longer words are a title in
    the Justice Laws list. Only rows that are a bare name (no provision) are tried."""
    if row.provision:
        return row
    words = text[row.offset_start : row.offset_end]
    m = re.match(r"([A-Z][\w’'\-]*(?:\s+[\w’'\-]+){0,5}?\s(?:Act|Code))\b", words)
    if m is None:
        return row
    idx, norm = _index_titles()
    if norm(m.group(1)) in idx.by_title:
        return row  # already a whole title
    before = text[max(0, row.offset_start - 60) : row.offset_start]
    # one to four words straight before, capitalised or joining words, never across a sentence end
    for n in range(1, 5):
        mb = re.search(r"((?:(?:[A-Z][\w’'\-]*|of|to|and|for|on|in|et|de|la|des|du)\s+){%d})$" % n, before)
        if mb is None:
            break
        if not re.match(r"[A-Z]", mb.group(1)):
            continue
        if norm(mb.group(1) + m.group(1)) in idx.by_title:
            start = row.offset_start - len(mb.group(1))
            return _retarget_span(row, text, start, row.offset_end, "name_joined_before")
    return row


# --------------------------------------------------------------------------- French: "de la Loi sur ..."
_FR_GENERIC_END_RE = re.compile(r"(?:\bde\s+la\s+|\bdu\s+|\bde\s+l['’]\s*|\bdes\s+)?(?:Loi|Règlement|Règlements)$")
_FR_TITLE_AFTER_RE = re.compile(
    r"^\s+(?:sur|concernant|relative?s?|visant|de\s+l['’]|des|d['’])\s*[^,;.()\[\]\n]{2,90}?(?=$|[,;.()\[\]\n]|\s+(?:pour|qui|dans|est|ne|ont|afin|lorsque|alors|ou|a|ainsi|que|et\s+que|mais|donc)\b|\s+(?:prévo|dispos|énonc|stipul|exig|permet|port|vis|s['’]appliq|précis|indiqu|défin|autoris|impos|confèr|prescri|établi|exprim|demand|requi|exclu|inclu|garanti|protèg|interdi)\w*)"
)


def _extend_french_title(row: RefinedStatuteReference, text: str) -> RefinedStatuteReference:
    if not row.provision or row.language != "fr" and not re.search(r"\b(?:article|alinéa|paragraphe)s?\b", text[row.offset_start : row.offset_end], re.IGNORECASE):
        return row
    words = text[row.offset_start : row.offset_end]
    if not _FR_GENERIC_END_RE.search(words):
        return row
    m = _FR_TITLE_AFTER_RE.match(text[row.offset_end : row.offset_end + 140])
    if m is None:
        return row
    new_end = row.offset_end + m.end()
    moved = _retarget_span(row, text, row.offset_start, new_end, "french_title_kept")
    # the generic "Loi" had been given a guessed Act; the printed title names its own law
    return replace(moved, instrument_key=None, instrument_citation=None, legislation_url=None, normalized_citation=" ".join(text[row.offset_start : new_end].split()), confidence=min(row.confidence, 0.5))


# --------------------------------------------------------------------------- entry point
def repair_law_rows(rows: list[RefinedStatuteReference], text: str) -> tuple[list[RefinedStatuteReference], list[tuple[int, int, str, str]]]:
    """Return (repaired rows, not_laws). `not_laws` lists (start, end, words, reason) for every row dropped as not a law
    reference, so each drop can be checked."""
    kept: list[RefinedStatuteReference] = []
    not_laws: list[tuple[int, int, str, str]] = []
    trimmed: dict[tuple[int, int], tuple[int, int]] = {}
    for row in rows:
        reason = _drop_reason(row, text)
        if reason:
            span = (row.offset_start, row.offset_end, text[row.offset_start : row.offset_end], reason)
            if span not in not_laws:
                not_laws.append(span)
            continue
        cleaned = _clean_provision(row.provision)
        if cleaned != row.provision:
            row = _set_provision(row, cleaned or "")
            row = replace(row, normalized_citation=_LABEL_GROUP_RE.sub(lambda m: "" if _is_junk_label(m.group(1)) else m.group(0), row.normalized_citation), notes=(*row.notes, "bracketed_name_removed"))
            words = text[row.offset_start : row.offset_end]
            m = re.search(r"\s*\(\s*([A-Za-z]{3,})\s*\)\s*$", words)
            if m and _is_junk_label(m.group(1)):
                key = (row.offset_start, row.offset_end)
                trimmed.setdefault(key, (row.offset_start, row.offset_end - len(m.group(0))))
        kept.append(row)
    # one trimmed span for every row of a list ("ss. 12, 13 (PSEA)")
    fixed: list[RefinedStatuteReference] = []
    for row in kept:
        key = (row.offset_start, row.offset_end)
        if key in trimmed:
            s, e = trimmed[key]
            row = _retarget_span(row, text, s, e, "bracketed_name_trimmed")
        fixed.append(row)
    out: list[RefinedStatuteReference] = []
    for row in fixed:
        row = _extend_number(row, text)
        row = _extend_name_end(row, text)
        row = _extend_name_start(row, text)
        row = _extend_french_title(row, text)
        out.append(row)
    out.sort(key=lambda r: (r.offset_start, r.offset_end, r.group_index or 0))
    return out, not_laws
