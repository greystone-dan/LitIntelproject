"""Law references, extract step (statute wave E3): four cheap fixes for rows that are not law references as printed.
Pure functions on the rows and the decision text: no database, no network, no model.

Each fix removes a row and lists it in `not_laws` with a reason, so the drop can be checked:
  * `span_cut_inside_word`: the words end in the middle of a longer word ("Real and Mixed Act" taken from "Real and Mixed
    Actions", "Women's Legal Education and Act" from "... Action Fund").
  * `number_cut_short`: the section number is cut out of a longer number ("section 101.3" from "section 101.3.7"; Acts
    do not number sections three levels deep, so a number like that belongs to a policy or a code of conduct).
  * `amendment_note`: "as am SC 2002, c 8, s 182(3)(a)" and "as am SOR/98-235, ss 1-6" give sections of the amending
    enactment, not of the law named before.
  * `session_law_tail`: "section 6 of the Canada Recovery Benefits Act, SC 2020 c 12, s 2": the ", s 2" is the enacting section
    in the Act's own citation (Daniel, 12-16: that "s 2" is correct), so it is joined to the section row as one span
    ("session_law_tail_joined") instead of standing as a second row.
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
# "[as am. by S.C. 1984, c. 1, s. 84; idem, c. 45, s. 59]": "idem, c. N," also opens an amendment note
_IDEM_RE = re.compile(r"\bidem,?\s*(?:c\.?|ch\.?)\s*[A-Z0-9][\w.\-]*[,\s]*$", re.IGNORECASE)
# "section 6 of the Canada Recovery Benefits Act, SC 2020 c 12, s 2": the law already has its section (6); the ", s 2" at the
# end of its session-law citation is the section that enacted the Act, not a reference (case 75775, paragraph 47)
_SESSION_TAIL_RE = re.compile(
    r"\b(?:sections?|subsections?|paragraphs?|articles?|ss?|paras?)\.?\s*(\d+(?:\.\d+)*)[\w.()\s,]{0,30}?\s(?:of|under|in|de|du)\s+(?:the\s+|la\s+|l['’]\s*)?"
    r"[^.;\n]{3,140}?(?:Act|Code|Loi|Code)\s*,\s*(?:S\.?\s?C\.?|L\.?\s?C\.?|R\.?\s?S\.?\s?C\.?|S\.?\s?O\.?)\s*\d{4}\s*,?\s*(?:c\.?|ch\.?)\s*[A-Z0-9][\w.\-]*\s*,\s*$",
    re.IGNORECASE,
)
# a case name that holds the words: "Reference re ss. 193 ... of the Criminal Code (Man.), [1990] 1 S.C.R. 1123"
_REFERENCE_RE_BEFORE_RE = re.compile(r"\b(?:Reference\s+re|Reference\s+as\s+to|In\s+re|Renvoi\s+relatif\s+(?:à|au|aux))\s*:?\s*$", re.IGNORECASE)
_CASE_CITE_AFTER_RE = re.compile(r"^[\s,]*\((?:[A-Za-z.]+\s?){1,4}\)[\s,]*(?:\[\d{4}\]|\(\d{4}\))")


def _plural_name(words: str, after: str) -> bool:
    """"the Clean Environment and Clean Air Acts of New Brunswick": a plural is not a cut word."""
    return bool(re.search(r"(?:Act|Code|Regulation)$", words)) and re.match(r"s(?![\w])", after) is not None


def _last_number(words: str) -> str | None:
    m = re.search(r"(\d+(?:\.\d+)*(?:\s?\([A-Za-z0-9.]{1,6}\))*)\s*(?:\([A-Za-z]{2,}\)\s*)?$", words)
    return m.group(1) if m else None


def _number_cut(row, words: str, after: str) -> bool:
    """The span ends in a number that goes on after the span. In a list ("ss. 1, 2, 83.44.1") only the member that is
    the cut number is dropped; the others are read right."""
    if not (words[-1:].isdigit() or words[-1:] == ")"):
        return False
    if not (re.match(r"\.\d", after) or (words[-1:].isdigit() and after[:1].isdigit())):
        return False
    last = _last_number(words)
    if last is None or (getattr(row, "group_size", None) or 1) <= 1:
        return True
    return re.sub(r"\s", "", last) == re.sub(r"\s", "", row.provision or "")


# "articles 21 à 23.3, 480 heures": a number that counts something, not a section
_UNIT_AFTER_RE = re.compile(r"\s+(?:heures?|hours?|jours?|days?|semaines?|weeks?|mois|months?|ans|années?|years?|dollars?|\$|%|pour\s+cent|per\s+cent|per\s*cent)\b", re.IGNORECASE)
# a treaty, an accounting handbook: "paragraph 1015(4)(d) of NAFTA", "s. 1000 of the CICA Handbook"
_NOT_LAW_AFTER_RE = re.compile(r"\s*,?\s*(?:of|under|in)\s+(?:the\s+)?(?:NAFTA|CUSMA|ALENA|ACEUM|Treaty|Vienna\s+Convention|[A-Z]{2,6}\s+Handbook|Handbook)\b")
# a heading, not a law: "Purpose of Act"
_HEADING_NAME_RE = re.compile(r"(?:Purpose|Object|Interpretation|Application|Policy|Constitutionality|Scope|Definitions?|Preamble|Operation|Effect)\s+of\s+(?:the\s+)?(?:Act|Regulations?|Code)$")
_GENERIC_NAME_RE = re.compile(r"(?:the\s+)?Acts?\s+and\s+(?:the\s+)?Regulations?$|^(?:the\s+|an?\s+)?Acts?$|^(?:and|et|or|ou)\s", re.IGNORECASE)
# a pinpoint into a cited decision, with the court's note: "2002 FCA 417 at paragraphs 8 and 9 (F.C.A.)", "paragraph 44 (H.L.)",
# "paragraphs 10, 11 (F.C.A.) (QL)" (reader hunts 12-18: cases 36472, 36248, 44949). A law's paragraph never carries a court note.
_PARA_WORD_RE = re.compile(r"^(?:at\s+)?(?:para(?:graph)?s?|paragraphes?)\b\.?", re.IGNORECASE)
_COURT_NOTE_RE = re.compile(
    r"\(\s*(?:F\.\s?C\.(?:\s?A\.|\s?T\.?\s?D\.)?|C\.\s?A\.|H\.\s?L\.|P\.\s?C\.|S\.\s?C\.\s?C\.|Q\.\s?B\.|T\.\s?D\.|Q\.?\s?L\.?|C\.\s?F\.(?:\s?A\.)?|C\.\s?S\.|C\.\s?Q\.|"
    r"(?:Ont|Alta|Sask|Man|Que|Qc|B\.\s?C|N\.\s?S|N\.\s?B|Nfld|P\.\s?E\.\s?I|Y\.\s?T|N\.\s?W\.\s?T)\.?(?:\s?(?:C\.\s?A|S\.\s?C(?:\.\s?J)?|Div\.?\s?Ct|H\.\s?C\.\s?J|Q\.\s?B|C\.\s?S|Prov\.\s?Ct))?\.?)\s*\)"
)
# a case name written "Privacy Act (Can.) (Re.), [2001] 3 SCR 905"
_RE_AFTER_RE = re.compile(r"\s*(?:\([A-Za-z.]{2,6}\)\s*){0,2}\(\s*Re\.?\s*\)")


def _drop_reason(row: RefinedStatuteReference, text: str) -> str | None:
    s, e = row.offset_start, row.offset_end
    words = text[s:e]
    after = text[e : e + 12]
    if row.provision and (getattr(row, "group_size", None) or 1) > 1 and _UNIT_AFTER_RE.match(text[e : e + 20]) and _last_number(words) and re.sub(r"\s", "", _last_number(words)) == re.sub(r"\s", "", row.provision):
        return "count_not_a_section"
    if _NOT_LAW_AFTER_RE.match(text[e : e + 60]):
        return "treaty_or_handbook_not_a_law"
    if row.provision and _PARA_WORD_RE.match(words) and _COURT_NOTE_RE.search(words + text[e : e + 14].split("\n")[0]):
        return "case_pinpoint_not_a_law"
    if not row.provision and _HEADING_NAME_RE.fullmatch(" ".join(words.split())):
        return "generic_words_not_a_law"
    if not row.provision and _RE_AFTER_RE.match(text[e : e + 40]):
        return "case_name_contains_an_act"
    if not row.provision and _GENERIC_NAME_RE.search(" ".join(words.split())) and (
        _GENERIC_NAME_RE.fullmatch(" ".join(words.split())) or re.match(r"(?:and|et|or|ou)\s", words, re.IGNORECASE)
    ):
        return "generic_words_not_a_law"
    if not row.provision and _GENERIC_NAME_RE.fullmatch(" ".join(words.split())):
        return "generic_words_not_a_law"
    if row.provision and _number_cut(row, words, after):
        return "number_cut_short"
    if words[-1:].isalpha() and _WORD_CHAR_AFTER_RE.match(after[:1]) and not _plural_name(words, after):
        return "span_cut_inside_word"
    before = text[max(0, s - 120) : s]
    if _AS_AM_RE.search(before) or _IDEM_RE.search(before):
        return "amendment_note"
    tail = _SESSION_TAIL_RE.search(before)
    if tail and row.provision and re.match(r"\d+(?:\.\d+)*", row.provision) and re.match(r"\d+(?:\.\d+)*", row.provision).group(0) != tail.group(1):
        return "session_law_tail"
    if _REFERENCE_RE_BEFORE_RE.search(before) or (row.provision and _CASE_CITE_AFTER_RE.match(text[e : e + 60]) and re.search(r"\bre\b", before[-40:], re.IGNORECASE)):
        return "case_name_contains_an_act"
    return None


_CHAPTER_CUT_RE = re.compile(r"(?:,\s*)?\bc\.?\s*[A-Z]$")
_HYPHEN_NUMBER_RE = re.compile(r"[\u2010\u2011\u2012\u2013\u2212]\d+(?:\.\d+)?")


def _extend_chapter_hyphen(row: RefinedStatuteReference, text: str) -> RefinedStatuteReference:
    """"Criminal Code, R.S.C. 1985, c. C" + "\u201146": a hyphen that is not a plain "-" cut the chapter number."""
    words = text[row.offset_start : row.offset_end]
    if not _CHAPTER_CUT_RE.search(words):
        return row
    m = _HYPHEN_NUMBER_RE.match(text, row.offset_end)
    if m is None:
        return row
    from backend.ingest_v2.law_extract import _retarget_span

    return _retarget_span(row, text, row.offset_start, m.end(), "chapter_number_extended_over_hyphen")


# wave R1 (E5 carry-over): a name cut at "Code" / "Rules" before "of" goes on: "Military Rules" + " of Evidence",
# "Lobbyists' Code" + " of Conduct", "Forest Practices Code" + " of British Columbia Act". The name is repaired, not dropped.
_OF_TAIL_RE = re.compile(r"\s+of\s+(?:[A-ZÉ][\w’'\-]*)(?:\s+(?:(?:and|of|the|for|in|on)\s+)?[A-ZÉ][\w’'\-]*){0,5}(?:\s+Act\b)?")


def _repair_name_cut_before_of(row: RefinedStatuteReference, text: str) -> RefinedStatuteReference:
    words = text[row.offset_start : row.offset_end]
    if row.provision or not re.search(r"\b(?:Code|Rules)$", words) or re.search(r"\b(?:Criminal|Civil|Canada|Labour)\s+Code$", words):
        return row
    m = _OF_TAIL_RE.match(text, row.offset_end)
    if m is None or "\n\n" in m.group(0):
        return row
    from backend.ingest_v2.law_extract import _retarget_span

    return _retarget_span(row, text, row.offset_start, m.end(), "name_repaired_over_of")


_NAME_TAIL_RE = re.compile(r"(?:Act|Acts|Code|Regulations?|Rules|Charter)\b")
_HEADING_LINE_RE = re.compile(
    r"^(?:(?:[A-Z][A-Z0-9 .,&'’\-]{2,40}|(?:[A-Z][\w’'\-]*\s+){0,5}[A-Z][\w’'\-]*)\s*\n\s*"
    r"|(?:Relevant|Applicable|Statutory|Legislative)\s+(?:Statutory\s+)?(?:Provisions?|Framework|Legislation)\s*(?:of|under|:)?\s*(?:the\s+)?)"
)


# the list heading of a headnote: "Statutes and Regulations Cited\nCitizenship Act, R.S.C. 1985, c. C-29, s. 10.5(1)" (SCC reports;
# case 53164). Trimmed from any row, with or without a section, because the words after it are the law and its sections.
_CITED_HEADING_RE = re.compile(
    r"^(?:Statutes?|Legislation|Regulations?|Rules|Treaties|Statutory\s+Provisions|Lois|L[ée]gislation|R[èe]glements?|Trait[ée]s)"
    r"(?:\s*(?:,|and|et)\s*(?:Statutes?|Regulations?|Rules|Treaties|R[èe]glements?|Trait[ée]s))*"
    r"\s+(?:Judicially\s+)?(?:Cited|Considered|Referred\s+to|Mentioned|cit[ée]e?s?|invoqu[ée]e?s?|mentionn[ée]e?s?)\s*:?\s*\n\s*",
    re.IGNORECASE,
)


def _trim_heading(row: RefinedStatuteReference, text: str) -> RefinedStatuteReference:
    """"APPENDIX\nTrade-marks Act": a heading line stuck to the front of a name. Keep only the name."""
    from backend.ingest_v2.law_extract import _retarget_span

    m = _CITED_HEADING_RE.match(text[row.offset_start : row.offset_end])
    if m and row.offset_start + m.end() < row.offset_end:
        row = _retarget_span(row, text, row.offset_start + m.end(), row.offset_end, "heading_trimmed_from_name")
    if row.provision:
        return row

    for _ in range(4):  # "ANNEX\nRelevant Statutory Provisions\nEmployment Insurance Act": more than one heading line
        words = text[row.offset_start : row.offset_end]
        m = _HEADING_LINE_RE.match(words)
        if m is None:
            break
        rest = words[m.end() :]
        if not rest.strip() or _NAME_TAIL_RE.match(rest):
            break  # "the Pension\nAct": a name broken over two lines is not a heading
        row = _retarget_span(row, text, row.offset_start + m.end(), row.offset_end, "heading_trimmed_from_name")
    return row


def drop_rows_that_are_not_references(
    rows: list[RefinedStatuteReference], text: str
) -> tuple[list[RefinedStatuteReference], list[tuple[int, int, str, str]]]:
    """Return (kept rows, drops). A drop is (start, end, words, reason)."""
    kept: list[RefinedStatuteReference] = []
    drops: list[tuple[int, int, str, str]] = []
    for r in rows:
        r = _repair_name_cut_before_of(_trim_heading(_extend_chapter_hyphen(r, text), text), text)
        reason = _drop_reason(r, text)
        if reason is None:
            kept.append(r)
            continue
        if reason == "session_law_tail":
            near = [i for i, k in enumerate(kept) if k.provision and 0 <= r.offset_start - k.offset_end <= 40]
            if near:  # one span: the section row takes in the Act's own citation
                from backend.ingest_v2.law_extract import _retarget_span

                i = max(near, key=lambda j: kept[j].offset_end)
                kept[i] = _retarget_span(kept[i], text, kept[i].offset_start, r.offset_end, "session_law_tail_joined")
                continue
        item = (r.offset_start, r.offset_end, text[r.offset_start : r.offset_end], reason)
        if item not in drops:
            drops.append(item)
    return kept, drops
