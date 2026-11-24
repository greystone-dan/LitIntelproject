"""Citation reader for ingest_v2: finds the cases, statutes and other authorities a decision cites, and anchors each
one to the paragraph it sits in. Pure function: no database, no network, no model.

Standard (Daniel, 2026-11-23): every value is right or flagged. A value that is not read with confidence is left
empty or flagged, never guessed. The key number is "wrong with no flag".

The finding itself is done by backend.citation_refine (hand-checked in earlier rounds). This module adds:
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

CITATIONS_VERSION = "0.9.8"

# A row below this confidence is never "sure".
SURE_MIN_CONFIDENCE = 0.85
# A short form ("Vavilov at para 85") is scored 0.8 by the engine; it is made sure only by the checks below.
SHORT_MIN_CONFIDENCE = 0.8

NEUTRAL_RE = re.compile(r"\b((?:19|20)\d{2})\s+(FCA|FCT|FC|SCC|CSC|CAF|CF)\s+(\d{1,5})\b")
REPORTER_RE = re.compile(r"\[((?:18|19|20)\d{2})\]\s+(\d{1,3})\s+(S\.?C\.?R\.?|F\.?C\.?|R\.?C\.?S\.?)\s+(\d{1,4})")
CASE_NAME_BEFORE_RE = re.compile(r"(?:\b(?:in\s+re|re|reference\s+re|renvoi)\s*:?\s*|\bv\.?\s+)$", re.IGNORECASE)
CASE_NAME_AFTER_RE = re.compile(r"^[\s,]*(?:and\s+)?(?:in\s+re\b|re\b|v\.?\s)", re.IGNORECASE)
# A mixed-case "Name v. Name" in the body that no row covers (cited by name only, or with a footnote number).
NAME_V_RE = re.compile(r"\b[A-Z][a-z][\w’'.\-]*(?:\s+[\w’'.\-()&]+){0,5}?\s+v\.?\s+[A-Z][a-z][\w’'.\-]+")
PROVISION_BEFORE_RE = re.compile(
    r"(?:\b(?:sections?|subsections?|paragraphs?|articles?|rules?|ss?\b\.?|arts?\.)\s*\d[\w().,&\s–-]{0,70}?,?\s*(?:respectively,?\s*)?(?:of|de|du)\s+(?:the\s+|la\s+|l[’'])?)$",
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
TITLE_AFTER_RE = re.compile(r"^\s+(?:Annotated|Digest|Commentary|Handbook|Guide)\b", re.IGNORECASE)
# Round 5 faults: a numbered company ("6245820 Canada Inc. v Perrella") cut after its number, the number stuck on the
# previous pinpoint, and a pinpoint written "at page 337" right after the stored words that was not read.
DIGITS_BEFORE_RE = re.compile(r"\d{5,}\s+$")
DIGITS_AT_END_RE = re.compile(r";\s*\d{5,}\s*$")
# 0.9.8: "Canada (A.G). v. Carry, 2005 FCA 367, 344 N.R. 142 at para. 5": a parallel report cite sits between the words and the pinpoint.
PARALLEL_PINPOINT_AFTER_RE = re.compile(r"^(?:[,\s]*(?:\[\d{4}\]\s*)?\d{1,4}\s*[A-Za-z.()]+(?:\s*\(\w+\))?\s*\d{1,5}(?:\s*\(\w+\))?)+[,\s]*(?:at\s+)?(?:paras?\.?|paragraphs?|pp?\.?)\s*\d", re.IGNORECASE)
# 0.9.8: a short name that only describes a decision ("Trial Judgment", "the Decision") is not a case name; the bracket that defined it may sit after the wrong cite.
_GENERIC_ALIAS_RE = re.compile(r"^(?:the\s+)?(?:(?:trial|supplemental|appeal|appellate|previous|prior|earlier|first|second|original|impugned|underlying|costs|motion|interim|final|main|reasons?\s+for|federal\s+court|fca|fc|board|tribunal|panel|lower\s+court|court\s+below|decision\s+below|judge'?s?)\s+)*(?:judg(?:e)?ments?|decisions?|reasons|orders?|rulings?|opinion|award)$", re.IGNORECASE)
PINPOINT_AFTER_RE = re.compile(r"^[\s,]*(?:(?:at\s+)?(?:pages?|pp?\.?|paras?\.?|paragraphs?)\s*\d|at\s+\d|\d{1,4}\s+at\s+(?:pages?|pp?\.?|paras?\.?|paragraphs?)\s*\d)", re.IGNORECASE)  # 0.9.2: the last form is a garbled cite, "180 453 at paras 43-45"
# 0.9.2: broken accents (UTF-8 read as Latin-1), replacement characters, control characters and a "?" inside a word, near a row
GARBLED_RE = re.compile(r"\ufffd|Ã[\u0080-\u00ff]|â€|Â[\u00a0-\u00bf]|ï¿½|[\x00-\x08\x0b\x0c\x0e-\x1f\x80-\x9f]|(?<=[A-Za-zÀ-ÿ])\?(?=[a-zà-ÿ])")
# "[the Immigration Act]": the decision's own short name, which may be a different Act than the words suggest.
DEFINED_TERM_RE = re.compile(r"[\[(]\s*(?:the\s+)?[\"“”]?([A-Z][\w ,’'.-]{5,60}?(?:Act|Code|Regulations?|Rules))[\"“”]?\s*[\])]")
TRAILING_LETTERS_RE = re.compile(r"^\s*,\s*\([a-z0-9]{1,4}\)(?:\s*(?:,|or|and|et|ou)\s*\([a-z0-9]{1,4}\))*")
YEAR_FIRST = 1875
COURT_START = {"FC": 2003, "FCT": 1971, "FCA": 1971, "SCC": 1876, "CSC": 1876, "CAF": 1971, "CF": 2003}
MAX_NUMBER = {"FC": 2200, "FCA": 700, "SCC": 140, "CSC": 140, "CAF": 700, "CF": 2200, "FCT": 1500}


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
    # 0.9.0: the case name is not a key. citation_status looks at the citation fields only; the name stays as a flagged candidate.
    citation_status: str = "flagged"    # sure | flagged, name-only flags left out
    link_id: str | None = None          # library decision id when the citation resolves and the name check does not disagree
    link_status: str = "none"           # linked | held (the name differs from the title of the decision the citation resolves to: citation_status is then flagged) | none (not in the library, ambiguous, no name or no title)
    name_as_written: str | None = None  # the extracted name, a candidate only; always carries the flag name_as_written


@dataclass
class CitationResult:
    version: str
    rows: list[CitationRow]
    gaps: list[tuple[int, int, str, str]]   # (start, end, words, reason): citation-shaped text no row covers
    flags: list[str]                        # decision-level flags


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


def _plausible_neutral(year: int, court: str, number: int) -> bool:
    return (
        YEAR_FIRST <= year <= 2030
        and year >= COURT_START.get(court, 1800)
        and number <= MAX_NUMBER.get(court, 99999)
    )


# 0.9.4: a bare "Rule 390" in a Federal Court or Federal Court of Appeal decision. The upstream reader reads it only when the Rules are named nearby.
# The row is a candidate: the instrument is guessed (Federal Courts Rules), so it is always flagged and never sure.
BARE_RULE_RE = re.compile(
    r"\bRules?\s+(\d{1,3}(?:\.\d{1,2})?(?:\(\d{1,2}\))*(?:\([a-z]{1,2}\))*)((?:\s*(?:,|and|or|to|et|ou)\s+\d{1,3}(?:\.\d{1,2})?(?:\(\d{1,2}\))*(?:\([a-z]{1,2}\))*)*)"
)
_RULE_NUMBER_RE = re.compile(r"\d{1,3}(?:\.\d{1,2})?(?:\(\d{1,2}\))*(?:\([a-z]{1,2}\))*")
_OTHER_RULES_NEAR_RE = re.compile(r"\b(?:Refugee Protection Division|Refugee Appeal Division|Immigration Division|Immigration Appeal Division|RPD|RAD|ID|IAD)\s+Rules\b|Rules of (?:Civil Procedure|Court)|Tax Court|Federal Courts? Citizenship|Federal Courts? Immigration|\bPatent Rules?\b|\bTrade-?marks? (?:Regulations|Rules)\b", re.IGNORECASE)


_OTHER_RULES_AFTER_RE = re.compile(r"^\s*(?:of|under|in)\s+(?:the\s+)?(?!Federal Courts?\b)[A-Z][\w ,\-]{0,60}?\bRules\b")  # "Rule 5 of the Pension Appeals Board Rules of Procedure"


def _bare_rule_rows(text: str, court: str, language: str | None, covered: list[tuple[int, int]]):
    if court not in ("FC", "FCA"):
        return []
    from backend.citation_refine.instruments import REGISTRY
    from backend.citation_refine.laws import _build_row
    from backend.citation_refine.models import ACTION_ADDED

    instrument = REGISTRY.get("canada.federal_courts_rules")
    if instrument is None:
        return []
    out = []
    for m in BARE_RULE_RE.finditer(text):
        if any(a < m.end(1) and m.start() < b for a, b in covered):
            continue
        provisions = [m.group(1)] + _RULE_NUMBER_RE.findall(m.group(2) or "")
        end = m.end()
        out.extend(
            _build_row(
                text=text, start=m.start(), end=end, instrument=instrument, fallback_name=None, raw_label=None, provisions=provisions,
                step="rule_bare", action=ACTION_ADDED, confidence=0.5, language=language or "en",
            )
        )
    return out


def _reread_missed(text: str, own_citation, decision_year, gaps) -> list:
    """0.9.4: a citation the upstream reader dropped when two cases sat side by side ("..., 2006 FC 420, at para. 199; 2007 FCA 171, at para. 38"
    was read as the second only). Each uncovered neutral citation is read again on its own window: from the case name before it to the next
    ';' or ')' or line end. Rows come back with their offsets moved into the decision."""
    from dataclasses import replace

    from backend.citation_refine import refine_document

    out = []
    seen = set()
    for g in gaps:
        if g[3] != "neutral_not_read":
            continue
        gs, ge = g[0], g[1]
        w0 = max(0, gs - 170)
        for sep in (": ", ". ", "\n", "; "):
            k = text.rfind(sep, w0, gs)
            if k != -1:
                w0 = max(w0, k + len(sep))
        tail = text[ge : ge + 90]
        cut = min([i for i in (tail.find(";"), tail.find("\n")) if i != -1] or [len(tail)])
        w1 = ge + cut
        window = text[w0:w1]
        res = refine_document(window, source_citations=[own_citation], current_year=decision_year)
        for r in res.cases.rows:
            if r.kind == "docket":
                continue
            a, b = r.offset_start + w0, r.offset_end + w0
            if not (a <= gs and ge <= b) or (a, b) in seen:
                continue  # only a row that covers the missed citation
            seen.add((a, b))
            out.append(replace(r, offset_start=a, offset_end=b))
    return out


def read_citations(
    text: str,
    court: str,
    language: str | None = None,
    own_citation: str | None = None,
    decision_year: int | None = None,
    chunks: ChunkResult | None = None,
    own_dockets: tuple[str, ...] = (),
    titles=None,
    links=None,
) -> CitationResult:
    from backend.citation_refine import refine_document

    chunks = chunks or chunk_decision(text, court, language)
    find = _paragraph_lookup(chunks)
    refined = refine_document(
        text,
        source_citations=[own_citation],
        current_year=decision_year,
        source_dockets=own_dockets or None,
    )
    own_ids: set[str] = set()
    if own_citation:
        from backend.citation_refine import identifier_keys

        own_ids = set(identifier_keys(own_citation))
    rows: list[CitationRow] = []
    decision_flags: list[str] = []
    for r in refined.cases.rows:
        if r.kind == "docket":
            continue  # dockets are metadata, not authorities
        rows.append(_build(r, text, find, own_ids, decision_year, "case", titles, links))
    for r in refined.laws.rows:
        rows.append(_build(r, text, find, own_ids, decision_year, "statute", titles, links))
    covered = [(r.start, r.end) for r in rows if r.kind == "statute"]
    for r in _bare_rule_rows(text, court, language, covered):
        rows.append(_build(r, text, find, own_ids, decision_year, "statute", titles, links))
    rows.sort(key=lambda x: (x.start, x.end))
    for r in _reread_missed(text, own_citation, decision_year, _gaps(text, rows, find, own_citation)):
        rows.append(_build(r, text, find, own_ids, decision_year, "case", titles, links))
    rows.sort(key=lambda x: (x.start, x.end))
    _short_form_checks(rows)
    gaps = _gaps(text, rows, find, own_citation)
    if gaps:
        decision_flags.append("uncovered_citation_shapes")
    if sum(1 for g in gaps if g[3] == "case_name_not_read") >= 3:
        decision_flags.append("many_names_without_citation")  # e.g. old decisions citing by name and footnote number
    if not chunks.paragraphs:
        decision_flags.append("no_paragraphs")
    return CitationResult(CITATIONS_VERSION, rows, gaps, decision_flags)


# Positive checks (0.7.0): a row is "sure" only when it passes them; anything else is held.
ACRONYM_OK = ("irpa", "irpr", "charter", "ccra", "cca")
NAME_MARKER_RE = re.compile(r"\s(?:v\.?|c\.|vs\.?|\(Re\)|Re:?|Reference re|Renvoi)\s|\b(?:In re|Re|R\.|Reference re)\b", re.IGNORECASE)
NAME_START_RE = re.compile(r"^[A-Z0-9À-ÝÉ«“\"\[(]")


def _instrument_named(words: str, normalized: str) -> bool:
    title = (normalized or "").split(",")[0].strip().lower()
    w = (words or "").lower()
    if title and title in w:
        return True
    return any(re.search(r"\b" + a + r"\b", w) for a in ACRONYM_OK)


def _name_passes(words: str, normalized: str) -> bool:
    """A case row with a printed name is sure only if the name starts like a name and carries a party marker."""
    head = re.split(r"\s*(?:\[\d{4}\]|\(\d{4}\)|\d{4}\s+[A-Z]{2,5}\s+\d+|,\s*\d)", words, maxsplit=1)[0]
    if not head.strip():
        return True  # name-less citation (year or reporter first)
    return bool(NAME_START_RE.match(head.strip()) and NAME_MARKER_RE.search(" " + head.strip() + " "))


# "Société Guy Laroche, Société Anonyme v Boutique ...": capitalised words and a comma right before the name mean the name may start earlier.
_NAME_BEFORE_COMMA_RE = re.compile(r"((?:[A-ZÉÈÀ][\w’'\-]*\.?\s+){0,4}[A-ZÉÈÀ][\w’'\-]*),\s*$")
_SENTENCE_WORDS = set(
    "However Indeed Thus Further Moreover Also Finally First Second Third Similarly Accordingly Therefore See Contra Compare Cf Here Again "
    "Instead Additionally Notably Specifically Conversely Rather Yet Hence Likewise Nevertheless Furthermore Otherwise Now Then Today Recently "
    "Previously Consequently Importantly Alternatively Generally Typically Overall Ultimately Of Course Thereafter Lastly Namely".split()
)


def _name_may_start_earlier(text: str, start: int) -> bool:
    m = _NAME_BEFORE_COMMA_RE.search(text[max(0, start - 60) : start])
    if not m:
        return False
    words = [w.strip(".") for w in m.group(1).split()]
    return not (words[0] in _SENTENCE_WORDS or all(w in _SENTENCE_WORDS for w in words))


# "Committee for Justice and Liberty v ...", "Buttes Gas & Oil Co. v ...": a name stored from after an "and" or "&" that was part of the party name.
_AND_BEFORE_RE = re.compile(r"(?:[A-Z][\w.’'\-]*\s+(?:and|et)\s+|&\s*|&amp;\s*)$")
_SENTENCE_START_RE = re.compile(
    r"^(?:Before|After|Pursuant\s+to|Relying\s+on|Relied\s+on|Following|Citing|Applying|Referring\s+to|See|See\s+also|Under|Per|Considering|Compare|Contra|Accord|Whereas|Since|Where|When|At\s+paragraph)\b"
)
_SECTION_START_NAME_RE = re.compile(r"^\(\s*\d{1,3}[a-z]?\s*\)\s*(?:\([a-z0-9]{1,3}\)\s*)?(?:of|et|and|de|du)\b")  # "(4) of IRPA and Canada v. Singh": a section reference glued to the name
_BRACKET_ONLY_NAME_RE = re.compile(r"^\((?!Re\b|\d{4}\))[^)]{1,40}\)\s+(?:v\.?|c\.)\s")  # "(Friends of) v. Alberta": the first party was cut
_PAREN_NAME_RE = re.compile(r"^\((?!Re\b|\d{4}\))[^)]{1,40}\)\s*(?:\([^)]{1,40}\)\s*)*(?:and|et|&)?\s*[A-Z][^,]{1,80}?\s(?:v\.?|c\.)\s")


# "Supreme Court of Canada in R v Mohan": the name starts with the court and "in"; "Cie d'assurance de l'Amérique du Nord v ...": a cut after "du".
_COURT_IN_RE = re.compile(r"^[A-Z][\w’'\-]*\s+in\s+(?:R\.?\s|Re\b|[A-Z])")
_CONNECTOR_BEFORE_RE = re.compile(
    r"[A-ZÉÈÀ][\w’'\-.]*\s+(?:du|de|des|de\s+la|de\s+l[’']|d[’']|of|for|the|and|et|&|au|aux)\s+$"
)


def _name_cut_by_connector(text: str, start: int, words: str) -> bool:
    if not NAME_MARKER_RE.search(" " + words[:90] + " "):
        return False
    return bool(_COURT_IN_RE.match(words) or _CONNECTOR_BEFORE_RE.search(text[max(0, start - 50) : start]))


def _name_after_and(text: str, start: int, words: str) -> bool:
    if not words[:1].isupper() and not words[:1] == "(":
        return False
    return bool(_AND_BEFORE_RE.search(text[max(0, start - 40) : start])) and bool(NAME_MARKER_RE.search(" " + words[:90] + " "))


# "IRPA Regulations" stored as the Act; one span naming two instruments ("Competition Act and Trademarks Act") stored as one.
_REGS_AFTER_NAME_RE = re.compile(r"\b(?:IRPA|Act|Code)\s+(?:Regulations|Rules)\b")
_TWO_INSTRUMENTS_RE = re.compile(r"\b(?:Act|Code|IRPA|IRPR|CHRA|Charter|[A-Z]{3,6})\b[^;:]{0,60}?\b(?:and|et|or)\b\s+(?:the\s+|la\s+|le\s+)?[A-Z][^;:]{0,60}?\b(?:Act|Code|Regulations?|Rules|Loi)\b")


_AMEND_TITLE_BEFORE_RE = re.compile(r"(?:\bAn\s+Act|\bLoi)\s+(?:to\s+amend|modifiant)\s+(?:the\s+|certain\s+|la\s+|le\s+)?(?:\w+\s+){0,3}$|\bamending\s+the\s+$", re.IGNORECASE)
_PROVINCIAL_CHARTER_RE = re.compile(
    r"Charter of Human Rights and Freedoms|Charte des droits et libertés de la personne|R\.S\.Q\.,?\s*c\.\s*C-?12|Quebec Charter|Charte québécoise|"
    r"Human Rights Code|Alberta Bill of Rights|Saskatchewan Human Rights Code",
    re.IGNORECASE,
)


_ACT_AND_REGS_RE = re.compile(r"\b(?:Act|Code|Loi)\s+(?:and|et)\s+(?:the\s+|les?\s+)?(?:Regulations?|Rules|Règlements?)\b")
_PROVINCIAL_CITE_RE = re.compile(
    r"\b(?:R\.?\s?S\.?\s?O\.?|S\.?\s?O\.?|R\.?\s?S\.?\s?Q\.?|L\.?\s?R\.?\s?Q\.?|R\.?\s?S\.?\s?B\.?\s?C\.?|S\.?\s?B\.?\s?C\.?|R\.?\s?S\.?\s?A\.?|S\.?\s?A\.?|"
    r"R\.?\s?S\.?\s?S\.?|S\.?\s?S\.?|C\.?\s?C\.?\s?S\.?\s?M\.?|R\.?\s?S\.?\s?N\.?\s?S\.?|S\.?\s?N\.?\s?S\.?|R\.?\s?S\.?\s?N\.?\s?B\.?|S\.?\s?N\.?\s?B\.?|"
    r"R\.?\s?S\.?\s?P\.?\s?E\.?\s?I\.?|S\.?\s?N\.?\s?L\.?|R\.?\s?S\.?\s?N\.?\s?L\.?|S\.?\s?Y\.?)\s*,?\s*(?:19|20)\d{2}\s*,?\s*c\.?\s*[\w-]"
)


def _instrument_flags(words: str, normalized: str, after: str = "") -> list[str]:
    out = []
    if _PROVINCIAL_CITE_RE.search(((words or "") + " " + (after or "")).strip()) and re.search(r"R\.S\.C\.|S\.C\.|SOR/|C\.R\.C\.", normalized or ""):
        out.append("instrument_provincial_citation")  # "Interpretation Act, R.S.O. 1980, c. 219" stored as the federal Act
    m = re.search(r",\s*s\.\s*([\w.()]+)\s+s\.\s*\1\s*$", normalized or "")
    if m and (
        not re.search(r"(?<![\w.])" + re.escape(m.group(1)) + r"(?![\w])", words or "")
        or re.search(r"\bc\.?\s*[\w.-]+,?\s*s\.?\s*" + re.escape(m.group(1)) + r"(?![\w])", words or "")
    ):
        out.append("provision_not_read")  # the Act's own enacting section ("c 5, s 8") was stored as the provision cited
    if _ACT_AND_REGS_RE.search(words or ""):
        out.append("two_instruments_in_span")  # "the Act and Regulations" stored as the Act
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


# 0.9.5 (hold-only): a statute row is held when (a) the row stores no section but a section is named just before or after the instrument
# ("sections 78.1 and 78.2 of the current Patent Act", "The Indian Act at paragraph 2(3)(b)", "Act, ss. 7, 11"); (b) the words name more sections than the
# row stores and the row is not a list member; (c) the instrument is an amending instrument ("Rules Amending the Federal Courts Rules"); (d) a foreign
# state sits just before ("the laws of the Federation of Nigeria ... the Criminal Code"). These are known shapes, not a closed list.
_SECTION_BEFORE_RE = re.compile(r"(?<![A-Za-z])(?:sections?|paragraphs?|subsections?|subparagraphs?|ss?\.|articles?)\s+[\w.()\-\u2013, ]{1,50}?\s+(?:of|de)\s+(?:the\s+|la\s+|l[\u2019']\s*)?(?:current\s+|former\s+|old\s+)?$", re.IGNORECASE)
_SECTION_AFTER_RE = re.compile(r"^(?:\s*,?\s*\[(?!\d{1,3}\])[^\]]{0,70}\])?\s*,?\s*(?:at\s+)?(?:sections?|paragraphs?|subsections?|ss?\.)\s*\d", re.IGNORECASE)  # 0.9.6: a bracketed citation may stand between the Act and its section
_SECTION_TOKEN_BEFORE_RE = re.compile(r"(?<!Part )(?<!Parts )(?<![\w.])[A-Z]?\.?\d[\d.]*(?:\([\w.]+\))*\s+(?:of|de)\s+(?:the\s+|la\s+)?(?:(?:19|20)\d{2}\s+|current\s+|former\s+|old\s+)?$")  # 0.9.6: "C.08.002.1(1) of the", "7(3.76) of the 1997"
_SECTION_WORD_NUMBERS_RE = re.compile(r"(?:\bsections?|\bsubsections?|\bparagraphs?|\bss?\.)\s*((?:\d+(?:\.\d+)?(?:\(\d+\))?(?:\([a-z]\))?(?:\s*(?:,|and|or|to|et|ou|\u2013|-)\s*)?)+)", re.IGNORECASE)
_AMENDING_INSTRUMENT_RE = re.compile(r"\b(?:Rules|Regulations|Act|Loi|R\u00e8gles|R\u00e8glements)\s+(?:Amending|to\s+Amend|modifiant)\b|\bAmending\s+the\b", re.IGNORECASE)
_FOREIGN_STATE_BEFORE_RE = re.compile(
    r"(?:laws?|statutes?|legislation|Criminal Code|Penal Code|Constitution)\s+of\s+(?:the\s+)?(?:Federation\s+of\s+|Republic\s+of\s+|Islamic\s+Republic\s+of\s+|State\s+of\s+)?"
    r"(?:Nigeria|Lagos|India|Pakistan|Sri Lanka|Bangladesh|Iran|China|Ghana|Kenya|Uganda|Jamaica|Mexico|Colombia|Haiti|Philippines|Egypt|Syria|Nepal|Zimbabwe|Hungary|Israel|England|Australia|Turkey|Ukraine|Russia|Somalia|Ethiopia|Eritrea|Trinidad|Guyana|Zambia|Tanzania|Cameroon|Lebanon|Jordan|Iraq|Afghanistan|Saudi Arabia|United States|U\.S\.A?\.?|United Kingdom|France|Germany|Italy|Brazil|Peru|Argentina|Chile|Venezuela|Cuba|Honduras|Guatemala|El Salvador|Albania|Romania|Bulgaria|Poland|Serbia|Croatia|Bosnia)\b",
    re.IGNORECASE,
)
_NIGERIA_ETC_NEAR_RE = re.compile(r"Federation of Nigeria", re.IGNORECASE)


def _statute_hold_flags(text: str, r, normalized: str) -> list[str]:
    out = []
    words = r.citation_text or ""
    start, end = r.offset_start, r.offset_end
    before = text[max(0, start - 70) : start]
    after = text[end : end + 110]
    provision = (getattr(r, "provision", None) or "").strip()
    has_section = bool(provision) or bool(re.search(r"\bs\.\s*[\w.()]+\s*$", normalized or ""))
    if not has_section and (_SECTION_BEFORE_RE.search(before) or _SECTION_TOKEN_BEFORE_RE.search(before[-40:]) or _SECTION_AFTER_RE.match(after)):
        out.append("section_named_outside_span")
    elif has_section:
        stored = set(re.findall(r"\d+(?:\.\d+)?", provision or normalized or ""))
        named = set()
        for m in _SECTION_WORD_NUMBERS_RE.finditer(words):
            named |= set(re.findall(r"\d+(?:\.\d+)?", m.group(1)))
        if named - stored and (getattr(r, "group_size", None) or 1) <= 1:
            out.append("more_sections_named_than_stored")
    if _AMENDING_INSTRUMENT_RE.search(words) or _AMENDING_INSTRUMENT_RE.search(text[max(0, start - 25) : start + len(words)]):
        out.append("amending_instrument_named")
    if _FOREIGN_STATE_BEFORE_RE.search(text[max(0, start - 90) : start + 5]) or _NIGERIA_ETC_NEAR_RE.search(text[max(0, start - 120) : start]):
        out.append("foreign_state_named_near")
    return out


def _build(r, text, find, own_ids, decision_year, family, titles=None, links=None) -> CitationRow:
    flags: list[str] = []
    verdict = None
    name_for_title = None
    idx, num, ps, pe = find(r.offset_start)
    if idx is None:
        flags.append("outside_paragraphs")  # front matter, headings, back matter
    elif r.offset_end > pe + 1:
        flags.append("spans_paragraphs")
    if text[r.offset_start : r.offset_end] != r.citation_text:
        flags.append("span_text_mismatch")
    if GARBLED_RE.search(text[max(0, r.offset_start - 30) : r.offset_end + 60]):
        flags.append("garbled_text_near")  # 0.9.2: a pinpoint or a name next to broken characters cannot be trusted
    kind = r.kind
    if r.confidence < (SHORT_MIN_CONFIDENCE if kind == "case_short" else SURE_MIN_CONFIDENCE):
        flags.append("low_confidence")
    ids = tuple(getattr(r, "identifiers", ()) or ())
    if family == "case":
        if kind == "case_name" or (not ids and kind != "case_short"):
            flags.append("name_only_no_identifier")
        if kind == "case_short" and not ids:
            flags.append("short_form_unresolved")
        if own_ids and ids and set(ids) & own_ids:
            flags.append("self_citation")
        for m in NEUTRAL_RE.finditer(r.normalized_citation or r.citation_text):
            year, ct, number = int(m.group(1)), m.group(2), int(m.group(3))
            if not _plausible_neutral(year, ct, number):
                flags.append("implausible_neutral_citation")
            if decision_year and year > decision_year:
                flags.append("cites_later_year")
        if kind in ("case", "neutral") and _starts_mid_name(r.citation_text):
            flags.append("name_starts_mid_name")  # "Company v Integrity ..." for "3M Company v Integrity ..."
        if kind in ("case", "neutral") and DIGITS_BEFORE_RE.search(text[max(0, r.offset_start - 14) : r.offset_start]):
            flags.append("name_starts_mid_name")  # "6245820 Canada Inc. v Perrella" cut after the number
        if DIGITS_AT_END_RE.search(r.citation_text or ""):
            flags.append("pinpoint_truncated")  # the start of the next case name is stuck on the pinpoint
        if kind in ("case", "case_short") and not getattr(r, "pinpoints", ()) and PINPOINT_AFTER_RE.match(text[r.offset_end : r.offset_end + 30]):
            flags.append("pinpoint_not_read")  # "RJR-Macdonald, supra at page 337"
        elif kind in ("case", "case_short", "neutral") and not getattr(r, "pinpoints", ()) and PARALLEL_PINPOINT_AFTER_RE.match(text[r.offset_end : r.offset_end + 70]):
            flags.append("pinpoint_after_parallel_cite")  # 0.9.8: "2005 FCA 367, 344 N.R. 142 at para. 5", hold-only
        if kind in ("case", "neutral") and (r.citation_text or "")[:1].isupper() and _name_may_start_earlier(text, r.offset_start):
            flags.append("name_starts_mid_name")  # capitalised words and a comma sit right before the stored name
        if kind in ("case", "neutral") and (_name_after_and(text, r.offset_start, r.citation_text or "") or _PAREN_NAME_RE.match(r.citation_text or "") or _BRACKET_ONLY_NAME_RE.match(r.citation_text or "") or _SENTENCE_START_RE.match(r.citation_text or "") or _SECTION_START_NAME_RE.match(r.citation_text or "")):
            flags.append("name_starts_mid_name")  # stored from after an "and"/"&" in the party name, or from a "(Court)" bracket
        if kind in ("case", "neutral") and _name_cut_by_connector(text, r.offset_start, r.citation_text or ""):
            flags.append("name_starts_mid_name")  # "Canada in R v Mohan", or a name cut after "du", "of the", "&"
        name_for_title = getattr(r, "case_name", None) or re.split(r",\s*(?:\[|\(?\d{4}\b)", r.normalized_citation or "")[0]
        if _is_a_name(name_for_title) and kind in ("case", "neutral"):
            flags.append("name_as_written")  # 0.9.0: the name is a candidate, never a sure value
        if titles and kind == "case" and name_for_title:
            from backend.ingest_v2.title_check import check_row

            verdict = check_row(name_for_title, f"{r.normalized_citation or ''} {r.citation_text or ''}", titles, text[max(0, r.offset_start - 60) : r.offset_start])
            if verdict == "differs":
                verdict = _near_verdict(name_for_title, f"{r.normalized_citation or ''} {r.citation_text or ''}", titles)
                if verdict == "near":
                    flags.append("name_near_title")  # 0.9.3: spelling slips only, and no neighbouring number would pass the same test
            if verdict in ("cut", "differs"):
                flags.append("name_differs_from_library_title")  # the citation is in the library and its title does not agree with this name
            elif verdict == "shorter":
                flags.append("name_shorter_than_title")  # the decision prints a shorter name than the library title
        if kind == "case" and not _name_passes(r.citation_text or "", r.normalized_citation or ""):
            flags.append("name_not_checked")  # the printed name does not start like a name or has no party marker
        if kind == "case" and _name_differs(r.citation_text, r.normalized_citation or ""):
            flags.append("name_differs_from_text")
        pin = getattr(r, "pinpoints", ())
        for p in pin:
            if getattr(p, "truncated", False):
                flags.append("pinpoint_truncated")
            if getattr(p, "open_ended", False):
                flags.append("pinpoint_open_ended")
            if not p.values:
                flags.append("pinpoint_empty")
    else:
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
        if any(a in (r.citation_text or "").lower() for a in _renamed_acts(text)):
            flags.append("instrument_defined_term")  # the decision gives this name to a differently named Act: "[the Immigration Act]"
        if _VERSION_WORD_RE.search(text[max(0, r.offset_start - 16) : r.offset_start]) or _citation_conflict(text, r.normalized_citation or ""):
            flags.append("instrument_version_conflict")  # "Pre-1985 Indian Act", or the decision cites another statute citation for this Act
        sy = _stored_year(r.normalized_citation or "")
        if decision_year and decision_year < 1986:
            flags.append("decision_before_revision")  # today's Acts do not match the law in force before the 1985 revision
        if decision_year and sy and (sy > decision_year or (sy == 1985 and decision_year < 1986)):
            flags.append("instrument_version_after_decision")  # the stored Act or consolidation did not exist when the decision was written
        if _AMEND_TITLE_BEFORE_RE.search(text[max(0, r.offset_start - 45) : r.offset_start]):
            flags.append("instrument_in_title")  # "An Act to amend the Parliament of Canada Act (...)": the title of another Act
        if _title_has_extra_leading_word(r.citation_text or "", r.normalized_citation or ""):
            flags.append("instrument_title_differs")  # a word of the Act's title sits outside the stored title
        flags.extend(_instrument_flags(r.citation_text or "", r.normalized_citation or "", text[r.offset_end : r.offset_end + 40].split("\n")[0]))
        if (r.normalized_citation or "").startswith("Canadian Charter") and "canadian" not in (r.citation_text or "").lower():
            m_sec = re.match(r"\s*(?:ss?\.?|sections?|subsections?|paragraphs?)?\s*(\d+)", getattr(r, "provision", None) or "")
            if _PROVINCIAL_CHARTER_RE.search(text) or (m_sec and int(m_sec.group(1)) > 34 and int(m_sec.group(1)) != 52):
                flags.append("instrument_may_be_provincial")  # "ss. 1, 4 and 49 of the Charter" in a decision about the Quebec Charter
        if not _instrument_named(r.citation_text or "", r.normalized_citation or ""):
            flags.append("instrument_not_named")  # 0.7.0: sure only when the row's own words name the instrument
        if not INSTRUMENT_WORD_RE.search(r.citation_text or ""):
            flags.append("instrument_inferred")  # the words name no instrument: it was guessed from nearby text
        if OLD_YEAR_AFTER_RE.match(after) and "Act" in (r.citation_text or ""):
            flags.append("instrument_old_year")  # "Immigration Act, 1910": an older Act, not the one in the library of statutes
        if TITLE_AFTER_RE.match(after):
            flags.append("instrument_in_title")  # "Canadian Patent Act Annotated": a book title, not the Act
        if getattr(r, "step", "") == "rule_bare":
            flags.append("rule_instrument_guessed")  # 0.9.4: "Rule 390" with no instrument named: the Federal Courts Rules are a guess, held
            if _OTHER_RULES_NEAR_RE.search(text[max(0, r.offset_start - 400) : r.offset_start + 120]) or _OTHER_RULES_AFTER_RE.match(text[r.offset_end : r.offset_end + 90]):
                flags.append("other_rules_named_near")  # the decision names a tribunal's or another court's rules close by
        if not getattr(r, "instrument_key", None):
            flags.append("instrument_unresolved")  # left to the DOJ legislation step
        if getattr(r, "step", "") != "rule_bare":
            flags.extend(_statute_hold_flags(text, r, r.normalized_citation or ""))  # 0.9.5, hold-only
        flags.append("statute_held_pending_checker")  # 0.9.7 (coordinator, 2026-11-24): every statute row is a candidate until the DOJ checker confirms instrument and section
    if (r.citation_text or "")[-1:].isdigit() and text[r.offset_end : r.offset_end + 1].isdigit():
        flags.append("number_cut")  # "section 3501" read as "section 350": the span stops inside a number
    if family != "case" and _AMENDING_CITE_BEFORE_RE.search(text[max(0, r.offset_start - 40) : r.offset_start]):
        flags.append("provision_of_other_act")  # "S.C. 2001, c. 41, s. 48": a section of the amending Act
    if links and family == "case" and kind in ("case", "neutral"):
        from backend.ingest_v2.title_check import citation_keys

        found = [set(links[k]) for k in citation_keys(f"{r.normalized_citation or ''} {r.citation_text or ''}") if links.get(k)]
        if len(found) >= 2 and not set.intersection(*found):
            flags.append("citation_keys_disagree")  # 0.9.3: the neutral citation and a parallel citation in the same words name different library decisions
    flags = list(dict.fromkeys(flags))
    link_id, link_status = _resolve_link(r, kind, family, flags, verdict, links, name_for_title, titles)
    row = CitationRow(
        kind=kind if family == "case" else "statute",
        text=r.citation_text,
        start=r.offset_start,
        end=r.offset_end,
        paragraph_index=idx,
        paragraph_number=num,
        normalized=r.normalized_citation,
        identifiers=ids,
        pinpoint=getattr(r, "pinpoint", None),
        case_name=getattr(r, "case_name", None),
        confidence=r.confidence,
        rule=getattr(r, "step", ""),
        status="flagged" if _blocking(flags) else "sure",
        flags=flags,
        instrument_key=getattr(r, "instrument_key", None),
        provision=getattr(r, "provision", None),
        group_index=getattr(r, "group_index", None),
        group_size=getattr(r, "group_size", None),
        normalized_base=re.sub(r",?\s*at\s+(?:paras?\.|pp?\.).*$", "", r.normalized_citation or ""),
        link_id=link_id,
        link_status=link_status,
        name_as_written=(name_for_title or None) if "name_as_written" in flags else None,
    )
    row.citation_status = "flagged" if _blocking([f for f in flags if f not in _NAME_ONLY_FLAGS]) else "sure"
    if row.link_status == "held":
        row.citation_status = "flagged"  # the name disagrees with the decision the citation resolves to: the number or the name is wrong, so the citation is not sure
    elif row.citation_status != "sure":
        row.link_id, row.link_status = None, "none"  # a link is offered only for a row whose citation fields are sure
    return row


def _is_a_name(value) -> bool:
    """A written case name has a party marker and does not start like a citation: a bare "2020 FC 701" or "[1978] 1 S.C.R. 369" has no name."""
    v = (value or "").strip()
    return bool(v and not re.match(r"^[\[\d]", v) and NAME_MARKER_RE.search(" " + v + " "))


def _near_verdict(name, citation_text, titles):
    """"near" when the name is the library title's name with spelling slips and no decision a number-slip away would pass the name test; else "differs"."""
    from backend.ingest_v2.title_check import citation_keys, near_name, neighbour_would_pass

    for key in citation_keys(citation_text):
        found = titles.get(key)
        if found:
            if len(found) == 1 and near_name(name, found[0]) and not neighbour_would_pass(name, key, titles):
                return "near"
            return "differs"
    return "differs"


def _resolve_link(r, kind, family, flags, verdict, links, name_for_title, titles):
    """Link a full case row to the library decision its citation names. The written name gates the link: it must match the library
    title or be a shorter or cut form of it. "differs" holds the link; no name, no title or no single decision leaves it empty."""
    if family != "case" or kind not in ("case", "neutral") or not links or not _is_a_name(name_for_title):
        return None, "none"
    if "number_cut" in flags or "implausible_neutral_citation" in flags or "name_only_no_identifier" in flags or "citation_keys_disagree" in flags:
        return None, "none"
    from backend.ingest_v2.title_check import citation_keys, shares_distinctive_word

    for key in citation_keys(f"{r.normalized_citation or ''} {r.citation_text or ''}"):
        ids = set(links.get(key) or ())
        if not ids:
            continue
        if len(ids) != 1:
            return None, "none"
        if verdict in ("match", "shorter", "cut") and not any(shares_distinctive_word(name_for_title, t) for t in (titles or {}).get(key, ())):
            return None, "none"  # initials only, or no word in common with the library title: the name cannot vouch for the link (round 13, E.L.D. v. Canada linked to "Djosta v. Canada")
        if verdict in ("match", "shorter", "cut", "near"):
            return next(iter(ids)), "linked"
        if verdict == "differs":
            return next(iter(ids)), "held"
        return None, "none"
    return None, "none"


_NAME_END = re.compile(r",?\s*(?:\(?\d|\[)")


def _name_tokens(value: str) -> list[str]:
    head = _NAME_END.split(value, maxsplit=1)[0]
    return [t for t in re.findall(r"[^\W_]+", head.casefold()) if t not in ("v", "c", "re")]


def _name_differs(words: str, normalized: str) -> bool:
    """The normalized form must keep every word of the name as printed (a dropped "St. Mary's" is a wrong name)."""
    a, b = _name_tokens(words), _name_tokens(normalized)
    return bool(a) and a != b


_SUFFIX_FIRST = {
    "inc", "ltd", "limited", "company", "co", "corp", "corporation", "llc", "llp", "sa", "s.a", "ag", "gmbh",
    "cie", "ulc", "lp", "plc", "bv", "nv", "pty", "incorporated", "ltée", "ltee", "inc.", "ltd.",
}


_JUNK_START = re.compile(r"^(?:\((?:[A-Za-z]\.?){1,6}\)|\)|[a-z]|and\b|or\b|see\b)")


def _starts_mid_name(words: str) -> bool:
    """A case row whose words begin with a company suffix ("Inc v Mattel"), a closing bracket, "(QL) and ..." or a
    lowercase word has lost the start of the name or picked up words that are not part of it."""
    w = words.strip()
    first = re.split(r"[\s,]+", w, maxsplit=1)[0].strip(".,;").lower()
    return first in _SUFFIX_FIRST or bool(_JUNK_START.match(w))


# "instrument_unresolved" and "instrument-only" flags are informational for statutes: they do not make a row unsure.
_INFO_ONLY = {"instrument_unresolved", "pinpoint_open_ended", "list_member", "name_shorter_than_title", "name_as_written"}


def _blocking(flags: list[str]) -> bool:
    return any(f not in _INFO_ONLY for f in flags)


_ALIAS_CUT = re.compile(r"[,\s]*(?:\(|at\s|supra|above|ci-dessus|précité).*$", re.IGNORECASE | re.DOTALL)


_NAME_FLAGS = {"name_starts_mid_name", "name_differs_from_library_title", "name_not_checked", "name_near_title"}
# 0.9.0: flags about the written name only. citation_status ignores them; target_name_disagrees (short form against its full row) is NOT in this set.
_NAME_ONLY_FLAGS = _NAME_FLAGS | {"name_differs_from_text", "name_shorter_than_title", "name_as_written", "target_name_held"}


def _name_only(normalized: str) -> str:
    part = re.split(r",\s*(?:\[|\(?\d{4}\b)", normalized or "")[0]
    return re.sub(r"[^a-z0-9]", "", part.lower())


def _name_head(normalized: str) -> str:
    return re.split(r",\s*(?:\[|\(?\d{4}\b)", normalized or "")[0]


def _alias_head(alias: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.split(r",|\s+at\s|\s+paras?\b|\s+pp?\.", alias.lower())[0])


def _rival_full_cite(r: CitationRow, alias: str, rows: list[CitationRow]) -> bool:
    """0.9.7: another full citation in this decision, with other identifiers, is written with a name that starts with the short name
    ("Free World Trust, para. 13" took 2000 SCC 67 of "Free World Trust and Whirlpool Corp. v. Camco" while "Free World Trust v. Électro Santé, 2000 SCC 66" is the case meant)."""
    head = _alias_head(alias)
    if len(head) < 4 or not r.identifiers:
        return False
    return any(
        x.kind in ("case", "neutral") and x.identifiers and not (set(x.identifiers) & set(r.identifiers))
        and _name_only(x.normalized_base or x.normalized or "").startswith(head)
        for x in rows
    )


def _target_name_agrees(r: CitationRow, rows: list[CitationRow]) -> bool:
    """True when no full citation of this decision shares the short form's identifiers, or one of them carries the same name."""
    mine = _name_only(r.normalized_base or r.normalized or "")
    fulls = [x for x in rows if x.kind in ("case", "neutral") and set(x.identifiers) & set(r.identifiers)]
    names = {_name_only(x.normalized_base or x.normalized or "") for x in fulls}
    if not fulls or not mine or not any(names):
        return True
    for x in fulls:
        own = re.sub(r"[^a-z0-9]", "", (getattr(x, "case_name", None) or "").lower())
        stored = _name_only(x.normalized_base or x.normalized or "")
        if own and stored and stored != own and (own.endswith(stored) or stored.endswith(own)):
            return False  # the full row's extracted name is not the name stored for it ("Merck & Co Inc v Apotex" stored as "Co Inc v Apotex")
    if mine in names:
        return True
    # a different name is held only when it is the same name with words added in front or cut from the front
    return not any(n != mine and (mine.endswith(n) or n.endswith(mine)) for n in names if n)


def _short_form_checks(rows: list[CitationRow]) -> None:
    """A short form is "sure" only when it carries a pinpoint (or supra/above) AND its short name points at one
    case only in this decision. A bare party name ("Apotex") is a mention, not a reference: flagged."""
    targets: dict[str, set[str]] = {}
    for r in rows:
        if r.kind == "case_short":
            alias = _ALIAS_CUT.sub("", r.text.strip("() ")).strip().lower()
            targets.setdefault(alias, set()).add(r.normalized_base or r.normalized or "")
    for r in rows:
        if r.kind != "case_short":
            continue
        alias = _ALIAS_CUT.sub("", r.text.strip("() ")).strip().lower()
        if _GENERIC_ALIAS_RE.match(re.sub(r"\s+", " ", re.split(r",|\s+paras?\b|\s+paragraphs?\b|\s+pp?\.", alias)[0]).strip()):
            r.flags.append("short_name_describes_decision")  # 0.9.8: "Trial Judgment, paragraph 2" took the FCA decision named before the bracket; held
        if re.search(r"\b(?:and|et|&)\b", alias):
            r.flags.append("several_names")  # "Argueles and Kalombo, above": one row cannot stand for two cases
        if not r.pinpoint and not re.search(r"supra|above|ci-dessus|précité", r.text, re.IGNORECASE):
            r.flags.append("bare_name_mention")
        if len(targets.get(alias, ())) > 1:
            r.flags.append("ambiguous_short_name")
        if r.identifiers and any(
            set(x.identifiers) & set(r.identifiers) and set(x.flags) & _NAME_FLAGS for x in rows if x.kind in ("case", "neutral")
        ):
            r.flags.append("target_name_held")  # the full citation this short form points at has a name that is held
        if r.identifiers and alias and _rival_full_cite(r, alias, rows):
            r.flags.append("short_form_rival_target")  # 0.9.7: a full citation with other identifiers starts with the same name
        if r.identifiers and not _target_name_agrees(r, rows):
            r.flags.append("target_name_held")  # the short form's stored name is not the name its full citation was read with
            r.flags.append("target_name_disagrees")
        if r.identifiers:
            overlapping = [x for x in rows if x.kind in ("case", "neutral") and set(x.identifiers) & set(r.identifiers)]
            names = {n for n in (_name_only(x.normalized_base or x.normalized or "") for x in overlapping) if n and not re.match(r"^(?:19|20)?\d", n)}
            if len(overlapping) > 1 and len(names) > 1 and not any(set(r.identifiers) <= set(x.identifiers) for x in overlapping):
                r.flags.append("short_form_two_targets")  # 0.9.6: identifiers taken from two full citations with different names ("Bone" got Bertrand's 2021 FC 287)
        first_full = min(
            (x.start for x in rows if x.kind in ("case", "neutral") and set(x.identifiers) & set(r.identifiers)),
            default=None,
        )
        if r.identifiers and (first_full is None or first_full > r.start):
            r.flags.append("short_form_before_full_cite")
        _refresh(r)
        _short_form_link(r, rows)


def _short_form_link(r: CitationRow, rows: list[CitationRow]) -> None:
    """A short form takes the link of the full row it points at, only when the two written names agree (Reviewer, 2026-11-23).
    A name that differs from the library title does not hold it by itself. Pronoun forms and ambiguous names stay unlinked."""
    r.link_id, r.link_status = None, "none"
    if r.citation_status != "sure" or not r.identifiers or {"short_form_unresolved", "ambiguous_short_name", "several_names", "target_name_disagrees", "short_form_two_targets", "short_form_rival_target", "short_name_describes_decision"} & set(r.flags):
        return
    fulls = [x for x in rows if x.kind in ("case", "neutral") and set(x.identifiers) & set(r.identifiers) and x.link_status != "none"]
    ids = {x.link_id for x in fulls}
    if len(ids) != 1:
        return
    r.link_id = next(iter(ids))
    r.link_status = "linked" if all(x.link_status == "linked" for x in fulls) else "held"
    if r.link_status == "held":
        r.citation_status = "flagged"  # same rule as a full row: a held link is not a sure citation


def _refresh(r: CitationRow) -> None:
    r.flags = list(dict.fromkeys(r.flags))
    r.status = "flagged" if _blocking(r.flags) else "sure"
    r.citation_status = "flagged" if _blocking([f for f in r.flags if f not in _NAME_ONLY_FLAGS]) else "sure"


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
