"""Citation reader for ingest_v2: finds the cases, statutes and other authorities a decision cites, and anchors each
one to the paragraph it sits in. Pure function: no database, no network, no model.

Standard (Daniel, 2026-11-23): every value is right or flagged. A value that is not read with confidence is left
empty or flagged, never guessed. The key number is "wrong with no flag".

Cases are found by backend.ingest_v2.case_reader, laws by backend.citation_refine (hand-checked in earlier rounds). This module adds:
  * the paragraph anchor (paragraph_index and printed number, from the ingest_v2 chunker's offsets),
  * a clear status per row: "sure" or "flagged", with the reasons,
  * a gap check: citation-shaped text that no row covers is reported (a miss is never silent).
Statute rows are passed through as raw spans (instrument text and provision text); resolving them against
legislation is the DOJ statute thread's job.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.ingest_v2.chunker import ChunkResult, chunk_decision

CITATIONS_VERSION = "1.0.0"  # 1.0.0 = cases are read by a new reader (backend/ingest_v2/case_reader): one grammar for every law report and court, every mention of a case joined to that case (full citation, second number, footnote, name alone, short name, "ibid"), a reason instead of a guess for a short name that fits two cases, and no row for a company, a board or a word that is not a case; law rows are read as before; 0.14.6 = a case name starts at the case, not at the judge or court before it ("Justice Near in Garcia v Canada", "Supreme Court in R v Anderson") nor at the court label that closes the citation before ("(F.C.T.D.) and Mitra v. Canada"); 0.14.5 = a name read up to "v. The" / "v. Her" / "v. His" runs on to the word after it ("Prosko v. The King", "v. Her Majesty the Queen"); 0.14.4 = 0.14.3 + a headnote list heading ("Statutes and Regulations Cited") is trimmed from the law name after it (case 53164); "paragraphs 8 and 9 (F.C.A.)" and other paragraph pinpoints with a court's note are pinpoints into a cited decision, not law references; 0.14.3 = 0.14.2 + a Charter-shaped number ("ss 24(1) analysis") in a decision that never names the Charter takes the law the decision itself ties the section to (thread only, never the habit); "..., SC 2020 c 12, s 2" after a section of the Act is the Act's own enacting section: one span with the section row, not a second row, and not in the stored citation text; 0.14.2 = 0.14.1 + the thread and habit never take a law when the words after the number name a different one ("87(3) of the Regulations" is not the Act, "of the PLTA", "of the 1947 Act": blind read T4), nor when the number belongs to a report, manual, guideline or named Statute; 0.14.1 = 0.14.0 + the thread and habit leave a number alone when it is "of the same Act", "of that Act", "de la même loi", "de cette loi" (blind read T2: "la même loi" was the 1952 Income Tax Act); 0.14.0 = 0.13.0 + section thread and library habit (law_thread.py): a bare section number takes the law this decision ties that same section number to in its own words when every tie agrees, the label is in that law and no other named law has it (context:thread), else the only fitting named law when the library-wide habit of that exact label is that law (context:habit); never when the words beside the number point elsewhere ("of the Charter", "former", an amending chapter note, French "la section"); 0.13.0 = 0.12.0 + statute wave R4: a bare number inside quoted law text takes the quoted law, from a law heading over the quote or from a named reference just before it whose section is one of the quote's provision lines (context:quote); 0.12.0 = 0.11.2 + statute wave R3: a quote lead-in counts only in the same paragraph; "s. 7 rights" and other Charter shapes go to the Charter when the decision names it (context:charter); a bare number goes to the only law named in its paragraph or the two before that has the section (context:6); undefined Quebec code abbreviations (C.C.Q., C.p.c.) are provincial and "Cr. C." is the Criminal Code; "what is now" is an earlier version; 0.11.2 = 0.11.1 + R2 final fixes: a section inside quoted law text takes only the quote's lead-in; a law named later in the sentence never wins; amending notes, land descriptions, unit names and manuals are not sections; "previously Rule 419" and laws made after the decision are the earlier version; 0.11.1 = 0.11.0 + R2 fix pass: "of the Rules" is a law, not a label; an Act is not given to a bare number its regulations also have (IRPR 78(4)); "the Rules" never goes to unlisted rules; a book's "[s. 17]" is not a statute; "Pre-1985 Indian Act" and R.S.C. 1970 citations are the earlier version, not today's law; 0.11.0 = 0.10.1 + statute wave R2: "the Act" and bare numbers by a ladder (context:act, context:1 to 4, see law_context.py), no "nearest Act" or "IRPA anywhere" guess; Act words printed after a bare number ("section 242(2) of the Code") are read; "Part III of the Canada Labour Code (the Code)" learned; 0.10.1 = 0.10.0 + R1 fix pass: constitutional statutes with a province name (Manitoba Act, 1870; Alberta and Saskatchewan Acts; Terms of Union) are named, not provincial; 0.10.0 = 0.9.10 + statute wave R1 (resolve: names): Act words matched against the whole Justice Laws list, the decision's own short names learned ("[CTA]", "(the Act)"), provincial and foreign citations give not_federal, repealed federal Acts named (see law_resolve.py); E5 carry-over: names cut before "of" repaired, "Judges Act,\nv." not a case name; 0.9.10 = 0.9.9 + E5 round 3 candidates: a name broken over two lines is not trimmed as a heading, party words ("and Rules"), "An Act" alone and "X Act (Can.) (Re.)" case names are not laws; 0.9.9 = 0.9.8 + E5 round 2: stuck heading lines (more than one, any capitalised words), heading names ("Purpose of Act"), names cut at Code/Rules before "of", treaty and handbook sections are not laws; 0.9.8 = 0.9.7 + statute wave E5: hour/day counts in a list, heading lines and "Act and Regulations" are not law words; four-digit regulation sections (8503, 8517(4)(a)) and "art. N para. 1 C.C.Q." get rows; 0.9.7 = 0.9.6 + statute wave E4: plural "Acts" kept, a cut number in a list drops only that member, "idem, c. N," amendment notes, c. C‑46 with a non-breaking hyphen, French "l’article N" gets a row; 0.9.6 = 0.9.5 + statute wave E3: cut words, cut section numbers, "as am" amendment notes and "Reference re" case names are not law references (see law_cleanup.py); 0.9.5 = 0.9.4 + statute wave E2: a row for every law mention, none for non-laws (see law_sweep.py); 0.9.4 = 0.9.3 + statute wave E1: section numbers and Act names read as printed (see law_extract.py); ranges kept as two ends

# A row below this confidence is never "sure".
SURE_MIN_CONFIDENCE = 0.85

NEUTRAL_RE = re.compile(r"\b((?:19|20)\d{2})\s+(FCA|FCT|FC|SCC|CSC|CAF|CF)\s+(\d{1,5})\b")
REPORTER_RE = re.compile(r"\[((?:18|19|20)\d{2})\]\s+(\d{1,3})\s+(S\.?C\.?R\.?|F\.?C\.?|R\.?C\.?S\.?)\s+(\d{1,4})")
CASE_NAME_BEFORE_RE = re.compile(r"(?:\b(?:in\s+re|re|reference\s+re|renvoi)\s*:?\s*|\bv\.?\s+)$", re.IGNORECASE)
CASE_NAME_AFTER_RE = re.compile(r"^[\s,]*(?:and\s+)?(?:in\s+re\b|re\b|v\.?\s)", re.IGNORECASE)
# A mixed-case "Name v. Name" in the body that no row covers (cited by name only, or with a footnote number).
NAME_V_RE = re.compile(r"\b[A-Z][a-z][\w’'.\-]*(?:\s+[\w’'.\-()&]+){0,5}?\s+v\.?\s+[A-Z][a-z][\w’'.\-]+")
PROVISION_BEFORE_RE = re.compile(
    r"(?:\b(?:sections?|subsections?|paragraphs?|articles?|rules?|ss?\b\.?|arts?\.)\s*\d[\w().,\s–-]{0,70}?,?\s*(?:respectively,?\s*)?(?:of|de|du)\s+(?:the\s+|la\s+|l[’'])?)$",
    re.IGNORECASE,
)
# "s 81(1) the Parliament of Canada Act": the word "of" was left out of the text, the number sits right before "the".
PROVISION_TYPO_RE = re.compile(r"\bss?\b\.?\s*\d[\w()]{0,12}\s+the\s+$", re.IGNORECASE)
# Words that name an instrument. A statute row whose own words carry none ("sections 27 to 31", "subsection 7") got its
# instrument from the nearest mention in the text, which round 4 showed is often wrong.
INSTRUMENT_WORD_RE = re.compile(
    r"\b(?:Acts?|Codes?|Regulations?|Rules|Charter|IRPA|IRPR|Convention|Constitution|Bill of Rights|Loi|Lois|Règlements?|Charte|Code)\b",
    re.IGNORECASE,
)
OLD_YEAR_AFTER_RE = re.compile(r"^,?\s*(?:18\d\d|19(?:[0-7]\d|8[0-4]))\b(?!,?\s*c\.)")
TITLE_AFTER_RE = re.compile(r"^\s+(?:Annotated|Digest|Commentary|Handbook|Guide|Screening|Reports?|Guidelines?|Manual|Policy|Review)\b", re.IGNORECASE)
# "[the Immigration Act]": the decision's own short name, which may be a different Act than the words suggest.
DEFINED_TERM_RE = re.compile(r"[\[(]\s*(?:the\s+)?[\"“”]?([A-Z][\w ,’'.-]{5,60}?(?:Act|Code|Regulations?|Rules))[\"“”]?\s*[\])]")
TRAILING_LETTERS_RE = re.compile(r"^\s*,\s*\([a-z0-9]{1,4}\)(?:\s*(?:,|or|and|et|ou)\s*\([a-z0-9]{1,4}\))*")


@dataclass
class CitationRow:
    kind: str                       # case | case_short | statute | instrument | other
    text: str                       # the words as in the decision
    start: int
    end: int
    paragraph_index: int | None
    paragraph_number: int | None
    normalized: str | None
    identifiers: tuple[str, ...]
    pinpoint: str | None
    case_name: str | None
    confidence: float
    rule: str
    status: str                     # sure | flagged
    flags: list[str] = field(default_factory=list)
    instrument_key: str | None = None
    provision: str | None = None
    normalized_base: str | None = None
    group_index: int | None = None   # position inside a list such as "ss. 13, 15" (one row per provision)
    group_size: int | None = None
    result: str | None = None        # statutes: named | defined | context | not_federal | unresolved (wave 0 restates today's answer)
    result_rule: str | None = None   # statutes: the rule that gave the result ("legacy_*" until the resolve waves)
    provision_to: str | None = None  # statutes: the far end of a range ("18(1) to (28)" is one row, provision "18(1)", provision_to "18(28)")
    law_id: str | None = None        # Justice Laws id of the Act or regulation the row's own words name ("acts/I-2.5"); None if none or several
    law_candidates: tuple[str, ...] = ()  # statutes, wave R1: the laws an unresolved title could be (two laws share the title)
    law_note: str | None = None      # statutes, wave R1: "repealed_not_in_current_list", "constitution_not_in_list"


@dataclass
class CitationResult:
    version: str
    rows: list[CitationRow]
    gaps: list[tuple[int, int, str, str]]   # (start, end, words, reason): citation-shaped text no row covers
    flags: list[str]                        # decision-level flags
    not_laws: list[tuple[int, int, str, str]] = field(default_factory=list)  # (start, end, words, reason): law-shaped text dropped as not a law reference


def _paragraph_lookup(chunks: ChunkResult):
    spans = sorted((p.start, p.end, p.index, p.number) for p in chunks.paragraphs)

    def find(pos: int):
        lo, hi = 0, len(spans)
        while lo < hi:
            mid = (lo + hi) // 2
            if spans[mid][0] <= pos:
                lo = mid + 1
            else:
                hi = mid
        if lo:
            s, e, idx, num = spans[lo - 1]
            if pos < e:
                return idx, num, s, e
        return None, None, None, None

    return find


def read_citations(
    text: str,
    court: str,
    language: str | None = None,
    own_citation: str | None = None,
    decision_year: int | None = None,
    chunks: ChunkResult | None = None,
    own_dockets: tuple[str, ...] = (),
) -> CitationResult:
    from backend.citation_refine import refine_document

    chunks = chunks or chunk_decision(text, court, language)
    find = _paragraph_lookup(chunks)
    refined = refine_document(
        text,
        source_citations=[own_citation],
        current_year=decision_year,
        source_dockets=own_dockets or None,
        keep_ranges=True,
        longer_span_wins=True,
    )
    from backend.ingest_v2.law_extract import repair_law_rows

    law_rows, not_laws = repair_law_rows(refined.laws.rows, text)
    from backend.ingest_v2.law_sweep import drop_names_that_are_not_laws, sweep_missing_mentions

    law_rows, name_drops = drop_names_that_are_not_laws(law_rows, text)  # wave E2: orders, policies, case names are not laws
    law_rows, sweep_drops = sweep_missing_mentions(law_rows, text, not_laws + name_drops)  # wave E2: a row for every law mention
    from backend.ingest_v2.law_cleanup import drop_rows_that_are_not_references

    law_rows, cleanup_drops = drop_rows_that_are_not_references(law_rows, text)  # wave E3: cut words, cut numbers, amendment notes, case names
    not_laws = not_laws + name_drops + sweep_drops + cleanup_drops
    law_rows.sort(key=lambda r: (r.offset_start, r.offset_end, r.group_index or 0))
    from backend.ingest_v2.case_reader import read_cases
    from backend.ingest_v2.case_reader.rows import to_rows

    # 1.0.0: cases are read by backend/ingest_v2/case_reader, which groups every mention under the case it means. The first line of a
    # stored decision is its title: the decision's own name is not a citation.
    title = text.lstrip().split("\n", 1)[0][:300]
    decision_flags: list[str] = []
    rows: list[CitationRow] = [_case_row(r, find, decision_year) for r in to_rows(text, read_cases(text, court, title, own_citation))]
    rows.extend(resolve_law_rows(extract_law_rows(law_rows, text, find), text, decision_year))
    rows = _split_two_instrument_rows(rows)
    rows.sort(key=lambda x: (x.start, x.end))
    from backend.ingest_v2.law_resolve import resolve_names

    resolve_names(rows, text)  # wave R1: the Justice list, the decision's own short names, provincial citations
    from backend.ingest_v2.law_context import resolve_context

    _label_law_results(rows)  # the older labeller's answer for the rows R1 did not settle, so R2 can read them
    resolve_context(rows, text, decision_year, find)  # wave R2 (and R3): "the Act" and bare numbers by a short ladder, no guess
    from backend.ingest_v2.law_context import resolve_thread

    resolve_thread(rows, text, court)  # 0.14.0: the decision's own section thread, then the library habit of the label
    _section_fit(rows, text)
    _label_law_results(rows)
    gaps = _gaps(text, rows, find, own_citation)
    if gaps:
        decision_flags.append("uncovered_citation_shapes")
    if sum(1 for g in gaps if g[3] == "case_name_not_read") >= 3:
        decision_flags.append("many_names_without_citation")  # e.g. old decisions citing by name and footnote number
    if not chunks.paragraphs:
        decision_flags.append("no_paragraphs")
    return CitationResult(CITATIONS_VERSION, rows, gaps, decision_flags, not_laws)


# Positive checks (0.7.0): a row is "sure" only when it passes them; anything else is held.
ACRONYM_OK = ("irpa", "irpr", "charter", "ccra", "cca")


def _instrument_named(words: str, normalized: str) -> bool:
    title = (normalized or "").split(",")[0].strip().lower()
    w = (words or "").lower()
    if title and title in w:
        return True
    return any(re.search(r"\b" + a + r"\b", w) for a in ACRONYM_OK)




# "IRPA Regulations" stored as the Act; one span naming two instruments ("Competition Act and Trademarks Act") stored as one.
_REGS_AFTER_NAME_RE = re.compile(r"\b(?:IRPA|Act|Code)\s+(?:Regulations|Rules)\b")
_TWO_INSTRUMENTS_RE = re.compile(r"\b(?:Act|Code|IRPA|IRPR|CHRA)\b[^;:]{0,60}?\b(?:and|et|or)\b\s+(?:the\s+|la\s+|le\s+)?[A-Z][^;:]{0,60}?\b(?:Act|Code|Regulations?|Rules|Loi)\b")


def _instrument_flags(words: str, normalized: str) -> list[str]:
    out = []
    title = (normalized or "").split(",")[0]
    if _REGS_AFTER_NAME_RE.search(words or "") and not re.search(r"Regulations|Rules", title):
        out.append("instrument_regulation_named")
    if _TWO_INSTRUMENTS_RE.search(words or ""):
        out.append("two_instruments_in_span")
    return out


def _stored_year(normalized: str):
    """Year of the stored statute citation: S.C. 1991, R.S.C. 1985, SOR/2002-227."""
    import re as _re

    m = _re.search(r"(?:S\.C\.|R\.S\.C\.|C\.R\.C\.)\s*(\d{4})", normalized or "") or _re.search(r"SOR/(\d{2,4})-", normalized or "")
    if not m:
        return None
    y = int(m.group(1))
    return y if y > 100 else (1900 + y if y >= 50 else 2000 + y)


def _title_has_extra_leading_word(words: str, normalized: str) -> bool:
    """"International Transfer of Offenders Act" stored as "Transfer of Offenders Act": a capitalised word sits before the stored title."""
    title = (normalized or "").split(",")[0].strip()
    if len(title) < 6:
        return False
    m = re.search(r"([A-Z][A-Za-zÉé’'-]+)\s+" + re.escape(title), words or "")
    return bool(m and m.group(1) not in ("The", "An", "Rule", "Section", "Article", "Rules", "Subsection", "Paragraph", "Part"))


_AMENDING_CITE_BEFORE_RE = re.compile(r"(?:S\.?\s?C\.?|R\.?\s?S\.?\s?C\.?)\s*(?:18|19|20)\d{2},?\s*c\.?\s*[\w-]+,?\s*$", re.IGNORECASE)
_VERSION_WORD_RE = re.compile(r"\b(?:pre-?\d{4}|former|old|previous|repealed|prior|historic\w*)\s+(?:the\s+)?$", re.IGNORECASE)
_EXPLICIT_CITE_RE = r",?\s*\(?((?:R\.?\s?S\.?\s?C\.?|S\.?\s?C\.?|SOR/|C\.?\s?R\.?\s?C\.?)[^;)\]\n]{0,25})"


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _citation_conflict(text: str, normalized: str) -> bool:
    """The decision cites this Act with a statute citation that differs from the one stored (SOR/96-423 vs SOR/2019-251)."""
    title = (normalized or "").split(",")[0].strip()
    if len(title) < 6 or "," not in (normalized or ""):
        return False
    stored = _alnum(normalized.split(",", 1)[1])
    for m in re.finditer(re.escape(title) + _EXPLICIT_CITE_RE, text):
        explicit = _alnum(re.split(r"\bs\.?\s*\d|\bss\.", m.group(1))[0])
        if len(explicit) >= 6 and explicit[:8] not in stored and stored[:8] not in explicit:
            return True
    return False


_TITLE_BEFORE_RE = re.compile(r"([A-Z][\w ,’'.-]{4,70}?(?:Act|Code|Regulations?))\b[^\]\[]{0,80}$")


def _renamed_acts(text: str) -> set[str]:
    """Short names the decision itself defines for an Act with a different title ("... Protection Act (SC 2001, c 27) [the Immigration Act]")."""
    out: set[str] = set()
    for m in DEFINED_TERM_RE.finditer(text):
        alias = m.group(1).strip()
        if len(alias) <= 8:
            continue
        title = _TITLE_BEFORE_RE.search(text[max(0, m.start() - 160) : m.start()])
        if not title:
            continue
        t = title.group(1).strip().lower()
        a = alias.lower()
        if a in t or t in a:
            continue  # same name repeated, or a shortening of the title: not a different Act
        out.add(a)
    return out


def _case_row(r, find, decision_year) -> CitationRow:
    """One row of the case reader. "sure" means the reader knows which case the words mean; whether the library holds it is the linker's answer."""
    idx, num, _start, stop = find(r.offset_start)
    flags = list(r.extra_flags)
    if idx is None:
        flags.append("outside_paragraphs")  # front matter, headings, back matter
    elif r.offset_end > stop + 1:
        flags.append("spans_paragraphs")
    years = [int(k[:4]) for k in r.identifiers if re.match(r"(?:19|20)\d\d [A-Z]+ \d+$", k)]
    if decision_year and years and min(years) > decision_year:
        flags.append("cites_later_year")   # printed so in the decision: usually a slip in the year
    known = r.group_index is not None and "cites_later_year" not in flags and r.step != "case_no_full_citation"
    return CitationRow(
        kind=r.kind, text=r.citation_text, start=r.offset_start, end=r.offset_end, paragraph_index=idx, paragraph_number=num,
        normalized=r.normalized_citation, identifiers=r.identifiers, pinpoint=r.pinpoint, case_name=r.case_name, confidence=r.confidence,
        rule=r.step, status="sure" if known else "flagged", flags=flags, normalized_base=r.normalized_base, group_index=r.group_index, group_size=r.group_size,
    )


# ---------------------------------------------------------------------------------------------------------------------
# Law references, in two steps (0.9.3). Step 1 finds each reference and records only what is printed: where it is, the
# section, and the Act words. Step 2 works out which law the words name and whether the row is sure. Same answers as
# before the split; the row also carries a plain `result` (see _label_law_results) next to the old `status`.
# ---------------------------------------------------------------------------------------------------------------------

# Extraction flags added after the instrument flags in the old single function; kept last so the flag order is unchanged.
_LATE_EXTRACT_FLAGS = ("number_cut", "cut_from_statute_citation", "provision_of_other_act")


def extract_law_rows(laws, text: str, find) -> list[CitationRow]:
    """Step 1. One row per law reference the first pass found: the words as printed, the section, where it sits, and the
    old fixed-list key it came from. No decision about which law it is (law_id empty, status provisional)."""
    out: list[CitationRow] = []
    for r in laws:
        flags: list[str] = []
        idx, num, ps, pe = find(r.offset_start)
        if idx is None:
            flags.append("outside_paragraphs")  # front matter, headings, back matter
        elif r.offset_end > pe + 1:
            flags.append("spans_paragraphs")
        if text[r.offset_start : r.offset_end] != r.citation_text:
            flags.append("span_text_mismatch")
        if r.confidence < SURE_MIN_CONFIDENCE:
            flags.append("low_confidence")
        before = text[max(0, r.offset_start - 25) : r.offset_start]
        after = text[r.offset_end : r.offset_end + 40]
        if CASE_NAME_BEFORE_RE.search(before) or CASE_NAME_AFTER_RE.match(after):
            flags.append("inside_case_name")  # "In re Citizenship Act and ...": words of a case name, not a statute
        if (getattr(r, "group_size", None) or 1) > 1:
            flags.append("list_member")  # one of several rows made from "ss. 13, 15": the other members are separate rows
        if not getattr(r, "provision", None) and (
            PROVISION_BEFORE_RE.search(text[max(0, r.offset_start - 120) : r.offset_start])
            or PROVISION_TYPO_RE.search(text[max(0, r.offset_start - 40) : r.offset_start])
        ):
            flags.append("provision_not_read")  # "sections 96 and 97, respectively, of the Act": the numbers were left out
        if getattr(r, "provision", None) and TRAILING_LETTERS_RE.match(text[r.offset_end : r.offset_end + 60]):
            flags.append("provision_not_read")  # "paragraph 18.1(4)(a), (b) or (e)": only the first letter was read
        if (r.citation_text or "")[-1:].isdigit() and text[r.offset_end : r.offset_end + 1].isdigit():
            flags.append("number_cut")  # "section 3501" read as "section 350": the span stops inside a number
        if re.match(r"S\.?\s*\d", r.citation_text or "") and re.search(r"\bR\.\s*$", text[max(0, r.offset_start - 4) : r.offset_start]):
            flags.append("cut_from_statute_citation")  # "S. 198" is the end of "R.S. 1985": not a section
        if _AMENDING_CITE_BEFORE_RE.search(text[max(0, r.offset_start - 40) : r.offset_start]):
            flags.append("provision_of_other_act")  # "S.C. 2001, c. 41, s. 48": a section of the amending Act
        if getattr(r, "provision_to", None):
            flags.append("range")  # "ss. 18(1) to (28)": one row, both ends kept; the numbers between are not made up
        flags = list(dict.fromkeys(flags))
        out.append(
            CitationRow(
                kind="statute",
                text=r.citation_text,
                start=r.offset_start,
                end=r.offset_end,
                paragraph_index=idx,
                paragraph_number=num,
                normalized=r.normalized_citation,
                identifiers=tuple(getattr(r, "identifiers", ()) or ()),
                pinpoint=getattr(r, "pinpoint", None),
                case_name=getattr(r, "case_name", None),
                confidence=r.confidence,
                rule=getattr(r, "step", ""),
                status="flagged" if _blocking(flags) else "sure",
                flags=flags,
                instrument_key=getattr(r, "instrument_key", None),
                provision=getattr(r, "provision", None),
                provision_to=getattr(r, "provision_to", None),
                group_index=getattr(r, "group_index", None),
                group_size=getattr(r, "group_size", None),
                normalized_base=re.sub(r",?\s*at\s+(?:paras?\.|pp?\.).*$", "", r.normalized_citation or ""),
                law_id=None,
            )
        )
    return out


def resolve_law_rows(rows: list[CitationRow], text: str, decision_year: int | None = None) -> list[CitationRow]:
    """Step 2. Work out which law each row's own words name (law_id), add the instrument flags, and set sure or held.
    Changes the rows in place and returns them."""
    for row in rows:
        early = [f for f in row.flags if f not in _LATE_EXTRACT_FLAGS]
        late = [f for f in row.flags if f in _LATE_EXTRACT_FLAGS]
        flags = list(early)
        words, normalized = row.text or "", row.normalized or ""
        after = text[row.end : row.end + 40]
        if any(a in words.lower() for a in _renamed_acts(text)):
            flags.append("instrument_defined_term")  # the decision gives this name to a differently named Act: "[the Immigration Act]"
        if _VERSION_WORD_RE.search(text[max(0, row.start - 16) : row.start]) or _citation_conflict(text, normalized):
            flags.append("instrument_version_conflict")  # "Pre-1985 Indian Act", or the decision cites another statute citation for this Act
        sy = _stored_year(normalized)
        if decision_year and decision_year < 1986:
            flags.append("decision_before_revision")  # today's Acts do not match the law in force before the 1985 revision
        if decision_year and sy and (sy > decision_year or (sy == 1985 and decision_year < 1986)):
            flags.append("instrument_version_after_decision")  # the stored Act or consolidation did not exist when the decision was written
        if _title_has_extra_leading_word(words, normalized):
            flags.append("instrument_title_differs")  # a word of the Act's title sits outside the stored title
        flags.extend(_instrument_flags(words, normalized))
        if not _instrument_named(words, normalized):
            flags.append("instrument_not_named")  # 0.7.0: sure only when the row's own words name the instrument
        if not INSTRUMENT_WORD_RE.search(words):
            flags.append("instrument_inferred")  # the words name no instrument: it was guessed from nearby text
        if OLD_YEAR_AFTER_RE.match(after) and "Act" in words:
            flags.append("instrument_old_year")  # "Immigration Act, 1910": an older Act, not the one in the library of statutes
        if TITLE_AFTER_RE.match(after):
            flags.append("instrument_in_title")  # "Canadian Patent Act Annotated": a book title, not the Act
        named_laws, further_instrument = _words_name_laws(words, after)
        words_only = re.sub(r"\b(?:the|and|et|under|both|part|of|acts?|regulations|rules|[ivx]+)\b|[^A-Za-z]", "", words, flags=re.IGNORECASE)
        if len(named_laws) > 1 or (further_instrument and words_only):  # "the Act and the Regulations" names no instrument: not two
            named_laws = []  # a second instrument in the words (even one not in the library) means one row cannot name one law
            flags.append("two_instruments_in_span")  # "s. 5 of the Patent Act and the Official Languages Act": one row holds one Act
        if text[row.end : row.end + 1].isalpha() and words[-3:] in ("Act", "ode"):
            flags.append("span_cut_inside_word")  # "Judicial Review of Administrative Act" cut from "Action"
        law_id = named_laws[0] if len(named_laws) == 1 else None
        if any(f in flags for f in ("instrument_in_title", "span_cut_inside_word", "two_instruments_in_span")):
            law_id = None  # a book or report title, a cut word or two Acts: no single law is named
        if not row.instrument_key and not law_id:
            flags.append("instrument_unresolved")  # not in the registry and not a named federal law
        row.law_id = law_id
        row.flags = list(dict.fromkeys(flags + late))
        row.status = "flagged" if _blocking(row.flags) else "sure"
    return rows


def _label_law_results(rows: list[CitationRow]) -> None:
    """Set `result` and `result_rule` on every statute row, from what the two steps decided. Wave 0 only restates today's
    answer in the plan's plain words so before and after can be compared; it changes no row. `defined` and `not_federal`
    are not produced until wave R1. The `legacy_*` rule says where the answer came from, so it can be filtered later."""
    from backend.ingest_v2.law_resolve import wave_rule

    for r in rows:
        if r.kind != "statute" or wave_rule(r.result_rule):
            continue  # rows the resolve waves settled keep their answer
        if "instrument_reassigned_by_section" in r.flags:
            r.result, r.result_rule = "context", "legacy_moved_by_section"
        elif r.law_id:
            r.result, r.result_rule = "named", "legacy_words_name_law"
        elif r.instrument_key and "instrument_inferred" in r.flags:
            r.result, r.result_rule = "context", "legacy_nearest_act"
        elif r.instrument_key and "instrument_not_named" in r.flags:
            r.result, r.result_rule = "context", "legacy_act_word"
        elif r.instrument_key:
            r.result, r.result_rule = "named", "legacy_fixed_list"
        else:
            r.result, r.result_rule = "unresolved", "legacy_no_law"


_NOT_A_NAME_PREFIX = {
    "under", "see", "in", "pursuant", "section", "sections", "subsection", "subsections", "part", "parts", "rule", "rules",
    "paragraph", "paragraphs", "para", "article", "articles", "the", "of", "and", "or", "to", "by", "with", "for", "from",
    "s", "ss", "r", "c", "ch", "sch", "schedule", "division", "also", "per", "pursuant", "within",
}
_DEFINED_TERM_BRACKET_RE = re.compile(r"(?<=[\d)])\s*\([^()]*\)|\(\s*(?:the|hereinafter)\b[^()]*\)|\(\s*[\"“][^()]*\)", re.IGNORECASE)
_YEAR_AFTER_RE = re.compile(r"^,?\s*((?:19|20)\d\d)\b")


def _words_name_laws(words: str, after: str = "") -> tuple[list[str], bool]:
    """(Justice Laws ids of the federal Acts and regulations the row's own words name, whether the words name a further
    instrument beyond them). Matched on title, abbreviation and French title; current consolidation only. Offline: reads
    the pinned index, never a database. Not counted: defined terms in brackets ("(the Act)"), "Rules 54 and 343" (a
    provision label), the same Act named twice. Not matched: a title with capitalised words right before it ("Supreme and
    Exchequer Court Act" is not the Exchequer Court Act). A printed ", 2012" after the words picks the Act whose title
    carries that year ("Canadian Aviation Security Regulations, 2012")."""
    from .statute_check import _norm, load_index

    ix = load_index()
    plain = re.sub(r"^the\s+", "", (words or "").replace("\n", " "), flags=re.IGNORECASE)
    plain = _DEFINED_TERM_BRACKET_RE.sub(" ", plain)
    plain = re.sub(r"\bIRPA\s+Regulations\b", "Immigration and Refugee Protection Regulations", plain, flags=re.IGNORECASE)  # the regulations, not the Act
    plain = re.sub(r"\bRules?\s+\d", " ", plain, flags=re.IGNORECASE)
    ids: list[str] = []
    rest = _norm(plain)
    year = _YEAR_AFTER_RE.match(after or "")
    matched_any = False
    for _s, _e, name in ix.find_all(plain):
        matched_any = True
        law_id = ix.law_for_name(name)
        if law_id and year:
            law_id = ix.law_for_name(f"{name} {year.group(1)}") or law_id
        if law_id:
            # capitalised words directly before the title mean the printed title is longer than the one matched
            m = re.search(re.escape(name).replace(r"\ ", r"[\s,’'.-]*"), _norm(plain))
            before = plain[: max(0, plain.lower().find(name.split()[0]))].rstrip() if m else ""
            prev = re.search(r"([A-Z][\w’'-]*)(?:\s+(?:and|of|&))?$", before)
            if prev and prev.group(1).lower() not in _NOT_A_NAME_PREFIX and before.rstrip()[-1:] not in ",;:.":
                law_id = None
        if law_id and law_id not in ids:
            ids.append(law_id)
        if law_id:
            rest = rest.replace(name, " ")
    left = len(re.findall(r"\b(?:acts?|codes?|regulations|rules)\b", rest))
    return ids, (left > 0 if ids else left > 1)


def _law_id_from_normalized(normalized: str) -> str | None:
    """Justice Laws id for the title at the start of a normalized citation ("Immigration and Refugee Protection Act, S.C. 2001 ... s. 96")."""
    from .statute_check import _norm, load_index

    ix = load_index()
    title = re.sub(r"\s+(?:s|ss|para|r)\.\s.*$", "", re.split(r",\s*(?:S\.?C\.?|R\.?S\.?C\.?|SOR|C\.R\.C)", normalized or "")[0])
    ids = ix.by_title.get(_norm(title))
    return ids[0] if ids and len(ids) == 1 else None


def _section_fit(rows: list[CitationRow], text: str = "") -> None:
    """A row with a section is checked against the Act it points at (current text of the Justice Laws index). If that Act
    has no such section the row is held (section_not_in_instrument); if the Act was only guessed from nearby text and an
    Act named earlier in the decision does have the section, the guess is moved to it. A moved or dropped guess stays held."""
    from .statute_check import _section_exists, load_index

    ix = load_index()
    recent: list[str] = []
    for r in rows:
        if r.kind != "statute":
            continue
        from backend.ingest_v2.law_resolve import wave_rule

        r1 = wave_rule(r.result_rule)  # settled by a resolve wave: never moved to another law
        if r1 and not r.law_id:
            continue  # wave R1 settled it as provincial, repealed, shared or constitutional: no federal section to check
        guessed = "instrument_inferred" in r.flags and not r1  # the words name no instrument; a row that names one is never moved
        cand = r.law_id or _law_id_from_normalized(r.normalized or "")
        if r.provision and cand in ix.laws and "two_instruments_in_span" not in r.flags:
            probe = "s. " + r.provision
            if _section_exists(ix.laws[cand], probe) is False:
                alts = [l for l in reversed(recent) if l != cand and _section_exists(ix.laws[l], probe) is True]
                tail = re.match(r"\s*(?:of|de|du)\s+(?:the|la|l[’'])\s*(Act|Regulations?|Rules|Loi|Règlements?)\b", text[r.end : r.end + 40], re.IGNORECASE)
                if tail:  # "30(3) of the Act" names the Act, "of the Regulations" the regulations
                    want = "act" if tail.group(1).lower() in ("act", "loi") else "reg"
                    alts = [l for l in alts if ix.laws[l]["k"] == want]
                if guessed and alts:
                    r.law_id = alts[0]
                    r.normalized = f"{ix.laws[alts[0]]['t']} {probe}"
                    r.flags.append("instrument_reassigned_by_section")
                else:
                    r.flags.append("section_not_in_instrument")  # the Act has no such section today: a wrong provision, a repealed or renumbered section
                    if guessed:
                        r.law_id = None
                _refresh(r)
        law_here = r.law_id if (r.law_id and not guessed) else None
        if law_here:
            if law_here in recent:
                recent.remove(law_here)
            recent.append(law_here)


_PAIR_SPLIT_RE = re.compile(r"\s*(?:,|;|\band\b|\bet\b|\bas well as\b)\s*(?:the\s+)?", re.IGNORECASE)
_IRPR_ID = "regulations/SOR-2002-227"
_IRPA_ID = "acts/I-2.5"


def _fragment_kind(part: str, prev_law: str | None):
    """(fragment, law_id, bare) when the fragment is understood, else None."""
    ids, further = _words_name_laws(part)
    if len(ids) == 1 and not further:
        return (part, ids[0], False)
    core = re.sub(r"^(?:Under|Both|Part\s+\w+\s+of)\s+(?:the\s+)?", "", part.strip(), flags=re.IGNORECASE)
    if not ids and re.fullmatch(r"(?:(?:the|its|his|her)\s+)?(?:Act|Regulations|Rules)", core, re.IGNORECASE):
        is_regs = bool(re.search(r"Regulations|Rules", part, re.IGNORECASE))
        return (part, _IRPR_ID if (is_regs and prev_law == _IRPA_ID) else None, True)
    if not ids and re.search(r"\b(?:Act|Code|Regulations|Rules)\b", part) and len(part.split()) >= 2:
        return (part, None, False)  # an instrument the library does not hold (provincial, repealed): its own held row
    return None


def _pair_fragments(flat: str):
    """Cut the span at its "and" / comma joints so every fragment names one instrument ("Corrections and Conditional
    Release Act and Regulations" has an "and" inside the title). First cut that works wins; none -> None (stays held)."""
    from itertools import combinations

    seps = [(m.start(), m.end()) for m in _PAIR_SPLIT_RE.finditer(flat)]
    for n in (1, 2):
        for cut in combinations(seps, n):
            pts = [0] + [x for c in cut for x in c] + [len(flat)]
            frags = [flat[pts[i] : pts[i + 1]] for i in range(0, len(pts), 2)]
            kids = []
            for f in frags:
                k = _fragment_kind(f, kids[-1][1] if kids else None) if f.strip() else None
                if not k:
                    break
                kids.append(k)
            else:
                return kids
    return None


def _split_two_instrument_rows(rows: list[CitationRow]) -> list[CitationRow]:
    """A span that names two instruments with no section ("the Customs Act and the IRPA", "IRPA and Regulations") is two
    mentions, not one reference to an unclear Act: make one row per instrument. A fragment that is only "Regulations"
    belongs to the Act before it (IRPA's are known; any other stays unresolved and held). A span that carries a section is
    left held: whose section it is cannot be told from the words. Nothing is split unless every fragment is understood."""
    from .statute_check import load_index

    ix = load_index()
    out: list[CitationRow] = []
    for r in rows:
        if r.kind != "statute" or "two_instruments_in_span" not in r.flags or r.provision or " s. " in (r.normalized or ""):
            out.append(r)
            continue
        flat = re.sub(r",?\s*(?:S\.?C\.?|R\.?S\.?C\.?|SOR/|C\.R\.C\.).*$", "", r.text.replace("\n", " ")).strip()
        if re.search(r"\d", flat) or len(flat) > 160:
            out.append(r)  # a printed citation inside the span: not a plain pair of names
            continue
        kids = _pair_fragments(flat)
        ok = kids is not None
        named = [k for k in (kids or []) if k[1]]
        if not ok or not named or len({k[1] for k in kids if k[1]}) < len([k for k in kids if k[1]]):
            out.append(r)  # not understood, or the same law twice: stays held
            continue
        pos = 0
        for fragment, law_id, bare in kids:
            frag = re.sub(r"^(?:Under|Both|Part\s+\w+\s+of)\s+(?:the\s+)?", "", fragment.strip(), flags=re.IGNORECASE) or fragment.strip()
            at = r.text.replace("\n", " ").find(frag, pos)
            if at < 0:
                at = pos
            pos = at + len(frag)
            kid_flags = [f for f in r.flags if f != "two_instruments_in_span"] + ["split_from_two_instruments"]
            if bare:
                kid_flags.append("instrument_not_named")  # the bare word names no instrument: any id is an inference from the neighbour, so held
            elif not law_id:
                kid_flags.append("instrument_not_in_library")
            kid = CitationRow(
                kind="statute", text=frag, start=r.start + at, end=r.start + at + len(frag),
                paragraph_index=r.paragraph_index, paragraph_number=r.paragraph_number,
                normalized=(ix.laws[law_id]["t"] if law_id else frag), identifiers=r.identifiers, pinpoint=None, case_name=None,
                confidence=r.confidence, rule=r.rule, status=r.status, flags=kid_flags, instrument_key=None, provision=None,
                normalized_base=None, group_index=None, group_size=None, law_id=law_id,
            )
            if not law_id:
                kid.flags.append("instrument_unresolved")
            _refresh(kid)
            out.append(kid)
    return out








# "instrument_unresolved" and "instrument-only" flags are informational for statutes: they do not make a row unsure.
_INFO_ONLY = {"instrument_unresolved", "pinpoint_open_ended", "list_member", "name_shorter_than_title", "split_from_two_instruments", "range"}


def _blocking(flags: list[str]) -> bool:
    return any(f not in _INFO_ONLY for f in flags)


def _refresh(r: CitationRow) -> None:
    r.flags = list(dict.fromkeys(r.flags))
    r.status = "flagged" if _blocking(r.flags) else "sure"


def _gaps(text: str, rows: list[CitationRow], find, own_citation: str | None = None) -> list[tuple[int, int, str, str]]:
    covered = sorted((r.start, r.end) for r in rows)

    def is_covered(s: int, e: int) -> bool:
        if s < 3000 and find(s)[0] is None:
            return True  # the decision's own header (its own citation and style of cause), not an authority
        return any(cs < e and s < ce for cs, ce in covered)

    out: list[tuple[int, int, str, str]] = []
    own = re.sub(r"\s+", " ", own_citation or "").strip()
    for m in NEUTRAL_RE.finditer(text):
        if not is_covered(m.start(), m.end()):
            if own and m.group(0) == own and find(m.start())[0] is None:
                continue  # the decision's own citation in its header is not an authority it cites
            out.append((m.start(), m.end(), m.group(0), "neutral_not_read"))
    for m in REPORTER_RE.finditer(text):
        if not is_covered(m.start(), m.end()):
            out.append((m.start(), m.end(), m.group(0), "reporter_not_read"))
    for m in NAME_V_RE.finditer(text):
        if is_covered(m.start(), m.end()) or find(m.start())[0] is None:
            continue
        out.append((m.start(), m.end(), m.group(0), "case_name_not_read"))
    out.sort()
    return out
