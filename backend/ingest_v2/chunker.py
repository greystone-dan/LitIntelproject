"""Chunker v2: split an FC, FCA or SCC decision into parts, headings and paragraphs.

Design (chunking-v2 plan, 2026-11-21):

1. The source text is never changed. Every part, heading and paragraph is a pair of character offsets into it,
   trimmed of surrounding white space, so its text is always word-for-word from the decision.
2. Paragraph numbers are chosen as one sequence over the whole decision ("1, 2, 3 ... N"), not one marker at a
   time. A quoted "[33]" that does not fit the sequence stays inside the paragraph that quotes it. Numbering may
   restart at 1 only after a new set of reasons begins (FCA concurring reasons, some SCC opinions).
3. Headings are short lines that sit directly before a paragraph (or before the number on the same line). They
   are stored apart from paragraphs, with a label ("II."), a level and a parent. Each paragraph records the
   heading it sits under; a paragraph's text never contains a heading.
4. The decision is split into parts first: front matter, each set of reasons, signatures, order, appendix and
   back matter. Paragraph numbers are only looked for inside reasons, so street addresses in a headnote, a
   statute appendix or a counsel list are never paragraphs.

No database access, no model calls. ``backend.ingest_v2.checks.check_result`` checks a result.
"""

from __future__ import annotations

import collections
import itertools
import re
from dataclasses import dataclass, field

CHUNKER_VERSION = "2.7.0"

# ---------------------------------------------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------------------------------------------


@dataclass
class Part:
    index: int
    kind: str  # front_matter | reasons | signature | order | appendix | back_matter | tail
    start: int
    end: int
    title: str | None = (
        None  # e.g. "REASONS FOR JUDGMENT", "The reasons of X were delivered by"
    )
    title_spans: list[tuple[int, int]] = field(
        default_factory=list
    )  # offsets of the title lines inside the part
    opinion_number: int | None = None  # 1, 2, 3 ... for reasons parts


@dataclass
class Heading:
    index: int
    part_index: int
    start: int
    end: int
    text: str
    label: str | None  # "II", "A", "1", "a", "iv" ... or None for an unlabelled heading
    style: str  # roman | upper | digit | lower | lroman | paren_digit | paren_upper | caps | plain
    level: int = 1
    parent_index: int | None = None


@dataclass
class Paragraph:
    index: int
    part_index: int
    number: int | None  # printed paragraph number; None for unnumbered decisions
    start: int
    end: int
    heading_index: int | None = None
    kind: str = "numbered"  # numbered | unnumbered


@dataclass
class ChunkResult:
    version: str
    text_length: int
    parts: list[Part]
    headings: list[Heading]
    paragraphs: list[Paragraph]
    numbering: str  # bracket | bare | none
    missing_numbers: list[int] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def text_of(self, text: str, item) -> str:
        return text[item.start : item.end]


# ---------------------------------------------------------------------------------------------------------------
# Lines
# ---------------------------------------------------------------------------------------------------------------


@dataclass
class _Line:
    index: int
    start: int  # trimmed start offset
    end: int  # trimmed end offset (exclusive)
    text: str  # trimmed text


def _lines(text: str) -> list[_Line]:
    out: list[_Line] = []
    pos = 0
    for index, raw in enumerate(text.split("\n")):
        lead = len(raw) - len(raw.lstrip())
        stripped = raw.strip()
        start = pos + lead
        out.append(_Line(index, start, start + len(stripped), stripped))
        pos += len(raw) + 1
    return out


# ---------------------------------------------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------------------------------------------

_UP = "A-ZÀ-ÖØ-Ý"
_BRACKET_START_RE = re.compile(r"^\[(\d{1,4})\](?=\s|$|[" + _UP + r"“\"‘'(\[«])")
_BARE_FORM_RE = re.compile(r"^\d{1,4}([.)]?)")
_BARE_START_RE = re.compile(
    r"^(\d{1,4})(?:\.|\))?\s+(?=[" + _UP + r"“\"‘(\[«]|\d{1,2}[.)]\s)"
)
_MIDLINE_RE = re.compile(r"\s\[(\d{1,4})\]\s+(?=[" + _UP + r"0-9“\"‘(\[«])")
# "... Regulations, 1978.[3] The Respondent appealed", "FACTS[6] I summarize": the number glued to the text before.
_GLUED_MIDLINE_RE = re.compile(r"(?<=\S)\[(\d{1,4})\]\s+(?=[" + _UP + r"“\"‘(«])")
_ANY_MARKER_RE = re.compile(r"\[\d{1,4}\]")

_OPINION_INTRO_RES = [
    re.compile(
        r"(?i)^(?:the\s+)?(?:joint\s+)?(?:judgment|reasons)\b.{0,400}?\b(?:was|were)\s+(?:delivered|given)(?:\s+orally)?\s+by\b"
    ),
    re.compile(
        r"(?i)^(?:le\s+jugement|les\s+motifs|motifs)\b.{0,400}?\b(?:a|ont)\s+été\s+(?:rendus?|prononcés?)(?:\s+oralement)?\s+par\b"
    ),
    re.compile(r"(?i)^version\s+française\s+(?:du\s+jugement|des\s+motifs)"),
    re.compile(
        r"(?i)^the\s+following\s+(?:are|is)\s+the\s+(?:reasons|judgment)\b.{0,200}?\bdelivered(?:\s+orally)?\s+by\b"
    ),
    re.compile(r"(?i)^(?:voici\s+les\s+motifs|les\s+motifs\s+suivants)\b.{0,200}$"),
    # The author line that opens a set of SCC reasons: "Fish J. (dissenting) —", "The Chief Justice and Brown J. —".
    re.compile(
        r"^.{2,120}\b(?:J\.|JJ\.|C\.J\.|Chief\s+Justice|juge\s+en\s+chef|juges?)\s*(?:\([^)]{0,60}\))?\s*(?:[—–]+|--)\s*$"
    ),
    re.compile(r"(?i)^english\s+version\s+of\s+the\s+(?:reasons|judgment)"),
    re.compile(
        r"^(?:PUBLIC\s+|CONFIDENTIAL\s+|AMENDED\s+)?(?:JUDGMENT\s+AND\s+REASONS|REASONS\s+FOR\s+JUDGMENT(?:\s+AND\s+JUDGMENT)?(?:\s+OF\s+THE\s+COURT)?"
        r"|ORDER\s+AND\s+REASONS|REASONS\s+FOR\s+ORDER(?:\s+AND\s+ORDER)?|REASONS\s+FOR\s+JUDGMENT\s+AND\s+ORDER|JUDGMENT\s+AND\s+REASONS\s+FOR\s+JUDGMENT"
        r"|REASONS\s+FOR\s+DECISION|REASONS|CONCURRING\s+REASONS(?:\s+FOR\s+JUDGMENT)?|DISSENTING\s+REASONS(?:\s+FOR\s+JUDGMENT)?"
        r"|JUGEMENT\s+ET\s+MOTIFS|ORDONNANCE\s+ET\s+MOTIFS|MOTIFS\s+DU\s+JUGEMENT(?:\s+ET\s+JUGEMENT)?(?:\s+DE\s+LA\s+COUR)?"
        r"|MOTIFS\s+DE\s+L[’']ORDONNANCE(?:\s+ET\s+ORDONNANCE)?|MOTIFS\s+(?:CONCORDANTS|DISSIDENTS)|MOTIFS)"
        r"(?:\s*\(.*\))?\s*:?\s*$"
    ),
    re.compile(r"(?i)^\((?:delivered|rendered|prononcés?|rendus?)\b.*\)$"),
    re.compile(
        r"^[" + _UP + r"0-9 ,.’'()\-–]{2,70}\s[-–]\s(?:REASONS|MOTIFS)$"
    ),  # ASSESSMENT OF COSTS - REASONS
    # A judge's name alone before the reasons: "BOIVIN J.A.", "O'KEEFE J.", "STRATAS J.A. (concurring reasons)".
    re.compile(
        r"^["
        + _UP
        + r"]["
        + _UP
        + r"’'\-. ]{1,60}\s(?:J\.A\.|J\.C\.A\.|JJ\.A\.|C\.J\.|J\.|JUGE|C\.J\.C\.)\s*(?:\((?:[^)]{0,60})\))?\s*:?$"
    ),
]

_SIGNATURE_RES = [
    re.compile(r"^[“\"«].{1,80}[”\"»]$"),  # “Peter G. Pamel”
    re.compile(
        r"^[“\"«]?(?:I\s+agree|I\s+concur|Je\s+suis\s+d[’']accord|Je\s+souscris|J[’']y\s+souscris)\b.{0,80}$",
        re.IGNORECASE,
    ),
    re.compile(r"^.{2,80}\b(?:J\.A\.|J\.C\.A\.|J\.)[”\"»]$"),  # Johanne Gauthier J.A.”
    re.compile(
        r"^(?:Judge|Juge|Justice|J\.A\.|J\.C\.A\.|J\.|C\.J\.|Chief\s+Justice|Juge\s+en\s+chef|Associate\s+Chief\s+Justice|Prothonotary|Protonotaire|Associate\s+Judge|Juge\s+adjoint(?:e)?|Deputy\s+Judge|Juge\s+suppléant(?:e)?)\.?$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:Certified\s+true\s+translation|Traduction\s+certifiée\s+conforme|Blank|Translation)\b.{0,80}$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^[“\"«][^”\"»]{1,80}$"
    ),  # opening quote of a two-line signature: “I agree
    re.compile(
        r"^A[^@]{1,80}@$"
    ),  # old exports write “ and ” as A and @: AA.M. Linden@
]
_DATE_LINE_RE = re.compile(
    r"^(?:(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}"
    r"|\d{1,2}(?:er)?\s+(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+\d{4}"
    r"|(?:Ottawa|Toronto|Montréal|Montreal|Vancouver|Calgary|Winnipeg|Halifax|Québec|Quebec|Edmonton)[^.]{0,60}\d{4})\.?$"
)
_TRANSLATION_RE = re.compile(
    r"(?i)^(?:Certified\s+true\s+translation|Traduction\s+certifiée\s+conforme)"
)
_CLOSING_RE = re.compile(
    r"(?i)^(?:(?:the\s+)?(?:appeals?|applications?|motions?|cross-appeals?)\s+(?:is\s+|are\s+)?(?:allowed|dismissed|granted|quashed|refused)\b.{0,200}"
    r"|judgment\s+accordingly\.?|pourvois?\s+(?:accueillis?|rejetés?)\b.{0,200}|jugement\s+en\s+conséquence\.?)$"
)
_ORDER_HEAD_RE = re.compile(
    r"^(?:JUDGMENT|ORDER|JUGEMENT|ORDONNANCE|JUDGMENT\s+AND\s+ORDER|AMENDED\s+JUDGMENT|AMENDED\s+ORDER)\s*:?\s*$"
    r"|^(?:JUDGMENT|ORDER|JUGEMENT|ORDONNANCE)\s+(?:in|IN|dans|DANS|for|FOR)\s+(?:(?:the|le|les)\s+)?(?:files?|FILES?|dossiers?|DOSSIERS?|dockets?|DOCKETS?)?\s*[A-Z]{1,5}-\d.*$"
    r"|^THIS\s+COURT[’']?S\s+(?:JUDGMENT|ORDER)\b.*$|^THIS\s+COURT\s+(?:ORDERS|ADJUDGES)\b.*$"
    r"|^LA\s+COUR\s+(?:STATUE|ORDONNE|REND)\b.*$|^LE\s+JUGEMENT\s+DE\s+LA\s+COUR\b.*$"
)
_APPENDIX_RE = re.compile(
    r"^(?:APPENDIX|ANNEX|SCHEDULE|ANNEXE|Appendix|Annex|Schedule|Annexe)(?:\s+[\"“]?[A-Z0-9IVX]{1,4}[\"”]?)?\b.{0,120}$"
)
_BACK_MATTER_RE = re.compile(
    r"^(?:SOLICITORS?\s+OF\s+RECORD|COUNSEL\s+OF\s+RECORD|NAMES\s+OF\s+COUNSEL\s+AND\s+SOLICITORS\s+OF\s+RECORD|APPEARANCES|"
    r"AVOCATS\s+INSCRITS\s+AU\s+DOSSIER|AVOCATS\s+AU\s+DOSSIER|COMPARUTIONS)\s*:?.*$"
    r"|^(?:Solicitors?|Procureurs?|Procureure?s?|Avocats?)\s+(?:for|pour|de)\s+(?:the\s+|l[’']|la\s+|le\s+|les\s+)?.{0,200}$",
)
# Immigration and Refugee Board (RPD, RAD) decisions open with a bilingual cover table ("Counsel for the Minister",
# "N/A", "Conseil du (de la) ministre") and close with a signature, endnotes and a repeated form footer
# ("IRB translation", "Disponible en français", "RAD.25.02 (April 4, 2019)", "RAD File No. / ...").
_IRB_COVER_RE = re.compile(
    r"(?i)^(?:N/?A|Nil|Conseil(?:\(s\))?\s+d.{0,60}|Agent\(e\).{0,60}|Représentant.{0,60}|Demandeu.{0,60}|Date\(s\).{0,60}"
    r"|Date\s+de\s+la\s+décision|Lieu\s+de\s+l.audience|Tribunal|Panel|Counsel\s+for\s+the\s+.{0,60}|Tribunal\s+Officer"
    r"|Designated\s+Representative.{0,10}|Minister.?s\s+Counsel.{0,60}|Place\s+of\s+Hearing|Date\s+of\s+Decision|Claimant\(s\)"
    r"|Appellant\(s\)|Respondent\(s\)|Appelant.{0,40}|Intimé.{0,40}|Interpr[eè]te?r?)$"
)
_IRB_TAIL_RE = re.compile(
    r"(?i)^(?:IRB\s+translation|Traduction\s+de\s+la\s+CISR|Original\s+language\s*:.{0,40}|Langue\s+d.origine.{0,40}"
    r"|Disponible\s+en\s+(?:français|anglais)|Available\s+in\s+English|R[AP]D\.\d{1,2}\.\d{1,2}\b.{0,40}|[-_]{5,}"
    r"|R[AP]D\s+File\s+No\..{0,80}|\((?:signed|signé|signée)(?:\s+by|\s+par)?\)|-*\s*REASONS\s+CONCLUDED\s*-*)$"
)
# An endnote block: "1 RPD record, page 136." then "2 Canada (...) v. Huruglica, 2016 FCA 93." ("10Dan-Ash v. ..." can
# lose its space). "1." and "1)" are list items, not endnotes.
_ENDNOTE_RE = re.compile(
    r"^(?:\[(\d{1,3})\]\s*|(\d{1,3})(?:\s+|(?=[A-Z“\"(\[])))(?=[^\s.)])"
)


def _endnote_number(text: str) -> int | None:
    m = _ENDNOTE_RE.match(text)
    if not m:
        return None
    return int(m.group(1) or m.group(2))


IRB_COURTS = frozenset({"RPD", "RAD"})

_COURT_LINE_RE = re.compile(
    r"^(?:FEDERAL\s+COURT(?:\s+OF\s+APPEAL)?|COUR\s+FÉDÉRALE|COUR\s+D[’']APPEL\s+FÉDÉRALE)$"
)

_LABEL_RE = re.compile(
    r"^(?:(?P<roman>[IVXLCDM]{1,7})|(?P<upper>[A-Z])|(?P<digit>\d{1,2}(?:\.\d{1,2}){0,3})|(?P<lower>[a-z])|(?P<lroman>[ivxl]{1,6}))[.)]\s+(?P<title>\S.*)$"
    r"|^\((?:(?P<proman>[ivxl]{1,6})|(?P<plower>[a-z])|(?P<pdigit>\d{1,2})|(?P<pupper>[A-Z]))\)\s+(?P<ptitle>\S.*)$"
)
_CITATION_LIKE_RE = re.compile(
    r"\b(?:1[89]|20)\d{2}\s+(?:FC|FCA|SCC|FCT|CF|CAF|CSC|CanLII|ONCA|BCCA|QCCA)\b|\bS\.C\.R\.|\bR\.C\.S\.|\bF\.C\.R\.|\bat\s+paras?\b|\bpara\.\s*\d"
)
_QA_RE = re.compile(r"^(?:Q|A|Q\.|A\.)\s")
_COURT_HISTORY_RE = re.compile(
    r"^(?:\d{1,2}(?:\.\d{1,2}){0,3}\.?\s+)?(?:(?:Federal|Superior|Provincial|Tax|Supreme|Ontario|Divisional)\s+Court\b"
    r"|(?:(?:Quebec|Québec|Ontario|Alberta|Manitoba|Saskatchewan|British\s+Columbia|Nova\s+Scotia|New\s+Brunswick)\s+)?"
    r"Court\s+of\s+(?:Appeal|Queen|King|Qu[ée]bec)\b"
    r"|Cour\s+(?:d[’']appel|sup[ée]rieure|du\s+Qu[ée]bec|f[ée]d[ée]rale)\b)"
    r"[^.;:]{0,120}?(?:\([^)]{0,120}\))?,?\s*(?:\(\d{4}\),?\s*)?(?:\[\d{4}\]|\d{1,4}\s+[A-Z][A-Za-z.]*|\d{4}\s+[A-Z]{2,6}\s+\d)"
)
# Other numbered heading shapes seen in IRB and FC reasons: "1- Regarding the criteria in Zeng", "1st question -
# Confusion ...", "4th Requirement", "97(1)(a) - Danger of Torture", "1E exclusion - permanent residence".
_NUMBERED_TITLE_RE = re.compile(
    r"^(?:(?:[1-9]|1\d|20)\s?[-–‑]{1,2}\s*[" + _UP + r"]"
    r"|\d{1,2}(?:st|nd|rd|th|er|re|e)\s+[A-Za-z" + _UP + r"]"
    r"|\d{2,3}(?:\(\w{1,4}\))+\s*[-–]\s+[" + _UP + r"]"
    r"|1[EF](?:\([a-c]\))?\s+(?:[Ee]xclu|EXCLU))"
)
_PARTY_RE = re.compile(
    r"(?i)^(?:applicants?|respondents?|appellants?|intervene(?:r|rs|ner|ners)|plaintiffs?|defendants?|demand(?:eur|eresse|eurs|eresses)|défend(?:eur|eresse|eurs|eresses)|intimée?s?|appelante?s?)$"
)
_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def _roman_value(label: str) -> int | None:
    label = label.upper()
    if not label or any(ch not in _ROMAN_VALUES for ch in label):
        return None
    total = 0
    for i, ch in enumerate(label):
        value = _ROMAN_VALUES[ch]
        if i + 1 < len(label) and _ROMAN_VALUES[label[i + 1]] > value:
            total -= value
        else:
            total += value
    return total


# Older SCC reports open each judge's reasons on a line that starts with the author and runs on into the text:
# "IDINGTON J.—The Alberta Legislature ...", "DAVIES J. (dissenting):—The single question ...". Headnote lines that
# summarise each judge ("Per Duff and Anglin JJ.—...") start with "Per" and are not reasons.
_INLINE_AUTHOR_RE = re.compile(
    r"^(?!Per\b)((?:(?:The\s+)?[A-Z][A-Za-z’'.\- ]{1,60}?\s(?:J|JJ|C\.J|C\.J\.C|C\.J\.O|J\.A)\."
    r"|(?:The|THE)\s+(?:judgment|JUDGMENT)\s+of\s+.{3,150}?\s+(?:was|were)\s+delivered\s+by\s+"
    r"(?:The\s+)?[A-Z][A-Za-z’'.\- ]{1,60}?\s(?:J|JJ|C\.J|C\.J\.C|C\.J\.O|J\.A)\."
    r"|THE\s+CHIEF\s+JUSTICE\.?|The\s+Chief\s+Justice\.?)(?:\s*\([^)]{0,40}\)\.?)?\s*:?\s*[—–]+)\s*\S"
)


_PAGE_MARKER_RE = re.compile(r"^\[(?:Page|p\.)\s*\d{1,5}\]$")


# What follows a number that is a footnote or a list of paragraph references, not a paragraph: "[1] [1955] S.C.R.
# 637.", "1 (1910) 43 Can. S.C.R. 536", "[1] [14] [17] [26]" (paragraph references in an SCC headnote).
_FOOTNOTE_REST_RE = re.compile(
    r"^\s*(?:\[\d{1,4}\](?:\s|$)|[\[(]\d{4}[\])]|[-–—]\s*\[\d{1,4}\])"
)  # also a table of contents range "[1] - [4]"


def opens_reasons(text: str) -> bool:
    """A line that clearly opens a set of reasons: "... was delivered by" or an author line running into the text.

    Judge names on their own ("NADON J.A.") are left out, since they also appear in the list of judges at the top."""
    if _INLINE_AUTHOR_RE.match(text):
        return True
    return _is_opinion_intro(text) and bool(
        re.search(r"(?i)\b(?:delivered|given|rendus?|prononcés?)\b", text)
    )


def _labelled_title(text: str) -> bool:
    """A title that starts with a roman numeral or capital letter label and a capitalised word ("C. The RAD ...")."""
    match = _LABEL_RE.match(text.strip())
    return bool(
        match
        and (match.group("roman") or match.group("upper"))
        and match.group("title")[:1].isupper()
    )


def _glued_title(prefix: str) -> bool:
    """Text before a paragraph number on the same line that reads as a title: short, not a sentence."""
    p = prefix.strip()
    # "B. Whether the sale of grey goods ... by the Defendant [34]": a lettered issue title can run long.
    limit = 70 if _labelled_title(p) else 30
    return (
        0 < len(p.split()) <= limit
        and not p.endswith((".", ",", ";", "?", "!", "”", '"', "…"))
        and not re.search(r"\[\d{1,4}\]", p)
    )


def _label_style(text: str) -> str | None:
    match = _LABEL_RE.match(text or "")
    if not match:
        return None
    for key in (
        "roman",
        "upper",
        "digit",
        "lower",
        "lroman",
        "proman",
        "plower",
        "pdigit",
        "pupper",
    ):
        if match.group(key):
            return {"proman": "plroman"}.get(key, key)
    return None


def _label_values(text: str) -> dict[str, int]:
    """The styles a line's label may belong to, with its value in each.

    A single "C", "D", "L" or "M" is a letter, not a roman numeral; a single "I", "V" or "X" may be either.
    """
    match = _LABEL_RE.match(text or "")
    if not match:
        return {}
    style = _label_style(text)
    if style == "roman":
        label = match.group("roman")
        if len(label) == 1:
            letter = {"upper": ord(label) - 64}
            if label in "CDLM":
                return letter
            return {"roman": _roman_value(label) or 0, **letter}
        return {"roman": _roman_value(label) or 0}
    if style == "upper":
        return {"upper": ord(match.group("upper")) - 64}
    return {style: 0} if style else {}


def _title_case_after_lower_list(previous: str, item: str) -> bool:
    prev_match, item_match = _LABEL_RE.match(previous), _LABEL_RE.match(item)
    if not (prev_match and item_match):
        return False
    prev_title = prev_match.group("title") or prev_match.group("ptitle") or ""
    title = item_match.group("title") or item_match.group("ptitle") or ""
    if not title[:1].isupper() or title.endswith((".", ",", ";", ":", "?")):
        return False
    # "B. Standard of review" after "A. whether the officer erred in finding that ...": the list items
    # are lower-case clauses, the short title-case line after them is a heading.
    lower_items = prev_title[:1].islower() and len(prev_title.split()) >= 8
    return lower_items and len(title.split()) <= 6


def _is_caps_line(text: str) -> bool:
    """A heading in capitals: no digits ("TOTAL 56" is a table row) and no redaction marks ("XXXX")."""
    letters = [ch for ch in text if ch.isalpha()]
    return (
        len(letters) >= 4
        and all(ch.isupper() for ch in letters)
        and not re.search(r"\d|XXX", text)
        and not text.rstrip().endswith(".")
    )


def _item_keys(text: str) -> dict[str, tuple[int, ...]]:
    """The list styles a line's label may belong to, with its value: "10.4." is digit (10, 4), "D." upper (4),
    "IV." roman (4), "(c)" plower (3). A single "I", "V" or "X" may be roman or a letter."""
    match = _LABEL_RE.match(text or "")
    if not match:
        return {}
    if match.group("roman") or match.group("upper"):
        return {style: (value,) for style, value in _label_values(text).items()}
    if match.group("digit"):
        return {"digit": tuple(int(n) for n in match.group("digit").split("."))}
    for key, kind in (
        ("lower", "letter"),
        ("lroman", "roman"),
        ("plower", "letter"),
        ("proman", "roman"),
        ("pdigit", "digit"),
        ("pupper", "letter"),
    ):
        label = match.group(key)
        if label:
            if kind == "letter":
                value = ord(label.lower()) - 96
            elif kind == "roman":
                value = _roman_value(label.upper()) or 0
            else:
                value = int(label)
            keys = {key: (value,)}
            if key in ("lower", "plower") and label in "ivx":
                roman = "lroman" if key == "lower" else "proman"
                keys[roman] = (_roman_value(label.upper()) or 0,)
            return keys
    return {}


def _successor(a: tuple[int, ...], b: tuple[int, ...]) -> bool:
    """b is the item right after a at the same depth: (2,) -> (3,), (10, 3) -> (10, 4)."""
    return len(a) == len(b) and a[:-1] == b[:-1] and a[-1] > 0 and b[-1] == a[-1] + 1


def _next_item(body_line: str, last: str) -> bool:
    """True when ``last`` is the next item of the list ``body_line`` belongs to ("B." after "A. ...", "4." after
    "3."). "IV. Standard of Review" after "D. Did the RAD err ...?" and "10.4. Item (a)" after "10. The
    adjustments ..." are not: those are headings after the list."""
    body, head = _item_keys(body_line), _item_keys(last)
    return any(_successor(body[s], head[s]) for s in body.keys() & head.keys())


def _is_opinion_intro(text: str) -> bool:
    return (
        bool(text)
        and len(text) <= 500
        and any(rx.match(text) for rx in _OPINION_INTRO_RES)
    )


def _is_signature(text: str) -> bool:
    return (
        bool(text) and len(text) <= 120 and any(rx.match(text) for rx in _SIGNATURE_RES)
    )


# ---------------------------------------------------------------------------------------------------------------
# Heading shape
# ---------------------------------------------------------------------------------------------------------------


@dataclass
class _Shape:
    label: str | None
    style: str


def heading_shape(text: str, prev_text: str = "", next_text: str = "") -> _Shape | None:
    """Return the label and style when ``text`` looks like a heading line, else None.

    Only the line's own shape is judged here; where it sits (directly before a paragraph) is checked by the caller.
    """
    s = text.strip()
    if not s or len(s) > 200 or "\t" in s:
        return None
    if s.startswith(("[", "“", '"', "«", "‘", "(Emphasis", "…", "...", ". . .")):
        return None
    words = s.split()
    # SCC "Judgments below" sections: "Superior Court, [1991] R.J.Q. 2206", "Federal Court of Appeal (Mahoney,
    # Stone and McDonald JJ.A.), [1994] 2 F.C. 720" head the summary of each lower court's decision.
    if _COURT_HISTORY_RE.match(s) and len(words) <= 25 and not s.endswith("."):
        return _Shape(None, "plain")
    match = _LABEL_RE.match(s)
    # Citations rule out a heading, except in a labelled one that names a lower court's decision
    # ("C. Court of Appeal for Ontario, 2022 ONCA 476 ...", common in SCC judicial histories).
    ends_with_judge = bool(
        re.search(
            r"\b(?:J|JJ|J\.A|JJ\.A|C\.J|C\.J\.O|C\.J\.Q|C\.J\.A|J\.C\.A|C\.J\.B\.C)\.\)?$",
            s,
        )
    )
    labelled_court = (
        bool(match)
        and bool(match.group("roman") or match.group("upper"))
        and (not s.endswith(".") or ends_with_judge)
    )
    if _CITATION_LIKE_RE.search(s) and not labelled_court:
        return None
    # A paragraph number inside the line rules it out; a report year such as "[2000] 9 W.W.R." does not.
    if re.search(r"\[\d{1,3}\]", s) or (
        _ANY_MARKER_RE.search(s) and not labelled_court
    ):
        return None
    if match:
        if len(words) > 35:
            return None
        title = match.group("title") or match.group("ptitle") or ""
        if _QA_RE.match(s) and (
            _QA_RE.match(prev_text or "") or _QA_RE.match(next_text or "")
        ):
            return None  # transcript: "Q. How old are you?" / "A. I'm 22."
        quoted_ellipsis = re.search(r"[“\"][^”\"]*(?:…|\. \. \.)[^”\"]*[”\"]", title)
        if title.endswith((",", ";", "…")) or (
            ("…" in title or ". . ." in title)
            and not (quoted_ellipsis and not title.startswith(("“", '"')))
        ):
            return None  # an ellipsis cuts a quotation; inside a quoted phrase in a title it does not
        if (
            title.endswith("]")
            and not re.search(r"\[[A-Za-zÀ-ÿ’' .\-]{1,30}\]$", title)
            or re.search(r"(?i)\[(?:emphasis|my emphasis|soulignement)", title)
        ):
            return None  # "[Emphasis added]" ends a quote; "[SIA]" may end a heading
        if title.endswith((".", ":")) and len(title.split()) < 3:
            return None  # "A. Yes." / "(a) the Act:"
        if title.endswith(".") and len(title.split()) > 8 and not labelled_court:
            return None  # a numbered sentence in a list: "4. There is no prejudice to the other party ..."
        if title[0].islower() and not (
            match.group("roman")
            and len(title.split()) <= 8
            and not title.endswith((".", ",", ";", ":"))
        ):
            return None  # "(a) the applicant ...": a list item inside a paragraph; "IV. the Issues" is a heading
        for key, style in (
            ("roman", "roman"),
            ("upper", "upper"),
            ("digit", "digit"),
            ("lower", "lower"),
            ("lroman", "lroman"),
            ("proman", "lroman"),
            ("plower", "lower"),
            ("pdigit", "paren_digit"),
            ("pupper", "paren_upper"),
        ):
            value = match.group(key)
            if value:
                return _Shape(value, style)
        return None
    # Unlabelled heading.
    if len(words) > 15:
        return None
    first = s[0]
    if not (first.isupper() or first.isdigit()):
        return None
    if (
        s.endswith((".", ",", ";", ":", ")", "]", "”", '"', "»", "—", "-"))
        and not s.isupper()
    ):
        return None
    if re.match(r"^\d", s) and not (
        re.match(r"^\d+(?:\.\d+)*\s+[" + _UP + "]", s) or _NUMBERED_TITLE_RE.match(s)
    ):
        return None  # a number, date or amount, not a heading
    if _QA_RE.match(s) and (
        _QA_RE.match(prev_text or "") or _QA_RE.match(next_text or "") or s[1:2] == "."
    ):
        return None  # transcript line; "A Recent Decision of this Court" is still a heading
    letters = [ch for ch in s if ch.isalpha()]
    if letters and all(ch.isupper() for ch in letters):
        return _Shape(None, "caps")
    return _Shape(None, "plain")


# ---------------------------------------------------------------------------------------------------------------
# Paragraph numbering
# ---------------------------------------------------------------------------------------------------------------


@dataclass
class _Marker:
    line: int
    pos: int  # offset where the paragraph starts (the "[" or the digit)
    num: int
    midline: bool
    bare: bool
    bonus: float = 0.0  # small preference used only to break near-ties
    gap_fill: bool = (
        False  # glued or full-stop-less number used only to fill a one-number gap
    )


def _unbalanced_close(text: str) -> bool:
    """A closing bracket with no opening one in ``text`` ("... at page 326.]"); labels such as "a)" are ignored."""
    bare = re.sub(r"(?<![\w(])[a-z0-9ivxA-Z]{1,4}\)", "", text)
    return (
        bare.count("]") > bare.count("[")
        or bare.count(")") > bare.count("(")
        or bare.count("»") > bare.count("«")
    )


def _candidates(lines: list[_Line], *, bare: bool) -> list[_Marker]:
    out: list[_Marker] = []
    start_numbers: set[int] = set()
    for ln in lines:
        m = _BRACKET_START_RE.match(ln.text)
        if m:
            if _FOOTNOTE_REST_RE.match(ln.text[m.end() :]):
                continue
            out.append(_Marker(ln.index, ln.start, int(m.group(1)), False, False))
            start_numbers.add(int(m.group(1)))
            continue
        if bare:
            m = _BARE_START_RE.match(ln.text)
            if (
                m
                and 0 < int(m.group(1)) <= 2000
                and not _FOOTNOTE_REST_RE.match(ln.text[m.end() :])
            ):
                out.append(_Marker(ln.index, ln.start, int(m.group(1)), False, True))
                start_numbers.add(int(m.group(1)))
    # A line-start number right under a line ending in ":" is usually a quoted paragraph or the first item of a
    # list; the items that follow it line by line ("2.", "3." ...) are the same list.
    prev_text = ""
    prev_listed: _Marker | None = None
    by_line = {mk.line: mk for mk in out}
    for ln in lines:
        mk = by_line.get(ln.index)
        if mk is not None:
            if prev_text.endswith(":") or (
                prev_listed is not None and mk.num == prev_listed.num + 1
            ):
                mk.bonus -= 0.2
                prev_listed = mk
            else:
                prev_listed = None
        elif ln.text:
            prev_listed = None if not prev_text.endswith(":") else prev_listed
        if ln.text:
            prev_text = ln.text
    # Bare numbers: the court writes either "12 The ..." or "12. The ..."; the other form is a list inside a paragraph.
    if bare:
        forms = collections.Counter(
            _BARE_FORM_RE.match(lines[mk.line].text).group(1) != ""
            for mk in out
            if mk.bare
        )
        if forms:
            dotted_is_main = forms[True] > forms[False]
            for mk in out:
                if (
                    mk.bare
                    and (_BARE_FORM_RE.match(lines[mk.line].text).group(1) != "")
                    != dotted_is_main
                ):
                    mk.bonus -= 0.3
    # A number glued to the end of a heading on the same line ("VI. Analysis [33] The parties ...").
    glued_markers: list[_Marker] = []
    for ln in lines:
        found = [(m, 1, False) for m in _MIDLINE_RE.finditer(ln.text)] + [
            (m, 0, True) for m in _GLUED_MIDLINE_RE.finditer(ln.text)
        ]
        for m, lead, glued in found:
            if glued and int(m.group(1)) in start_numbers:
                continue
            if _FOOTNOTE_REST_RE.match(ln.text[m.end() :]):
                continue  # "... under s. 24(2) of the Charter . [1] [17]": paragraph references in a headnote
            num = int(m.group(1))
            prefix = ln.text[: m.start()].strip()
            tail = re.split(r"(?<=[.?!:])\s+", prefix)[-1] if prefix else ""
            ends_sentence = prefix.endswith((".", "?", "!", ":", "”", '"'))
            if heading_shape(prefix) is not None or (
                tail != prefix and heading_shape(tail) is not None
            ):
                bonus = 0.2
            elif num not in start_numbers and _unbalanced_close(prefix):
                # "... (Toronto: Carswell, 2000) at page 326.] [41] I am guided": the end of a citation or
                # quotation opened on an earlier line (its closing bracket has no opening one here). Gap-filling
                # only, and never a heading.
                glued_markers.append(
                    _Marker(
                        ln.index, ln.start + m.start() + lead, num, True, False, -0.1
                    )
                )
                continue
            elif num not in start_numbers and ends_sentence:
                bonus = 0.0
            elif _glued_title(prefix) and (
                num not in start_numbers or _labelled_title(prefix)
            ):
                # An unlabelled heading the shape rules do not know ("Adverse inference provided for in Rule
                # 81(2) [116] In addition ..."): used only when the number is missing from the line starts.
                bonus = -0.1
            elif ends_sentence:
                # The same number also starts a line later (often the points of the order): weakly allowed.
                bonus = -0.3
            elif num not in start_numbers:
                # "... in that regard [99] Chief Picard stated" (the full stop is missing from the source), "...
                # (F.C.A.).] [41] I am guided", "(Dossier du demandeur, p. 85) [5] Le 13 mars" (a citation wrapped
                # onto this line). Used only to fill a one-number gap, like a glued number, and the text before
                # it stays in the previous paragraph.
                glued_markers.append(
                    _Marker(
                        ln.index, ln.start + m.start() + lead, num, True, False, -0.2
                    )
                )
                continue
            else:
                continue
            marker = _Marker(
                ln.index, ln.start + m.start() + lead, num, True, False, bonus
            )
            if glued:
                marker.bonus = min(bonus, 0.0) - 0.1
                glued_markers.append(marker)
            else:
                out.append(marker)
    # A glued number only fills a one-number gap between two other candidates ("[2]" ... ".[3] The" ... "[4]");
    # anywhere else it is far more often a footnote reference ("... (Minister of National Defence).[1] The").
    others = {mk.num for mk in out}
    for mk in glued_markers:
        if mk.num - 1 in others and mk.num + 1 in others:
            mk.gap_fill = True
            out.append(mk)
    out.sort(key=lambda mk: mk.pos)
    return out


def _choose_sequence(
    markers: list[_Marker], boundary_lines: list[int]
) -> list[_Marker]:
    """Pick the run of markers that best reads 1, 2, 3 ... N.

    Score: +1 per paragraph, -0.5 per skipped number. A step may skip up to 3 numbers. Numbering may restart at
    1 after a line that begins a new set of reasons. Ties go to the later marker, so a quoted "[33]" inside
    paragraph 32 loses to the real paragraph 33 that follows it.
    """
    if not markers:
        return []
    n = len(markers)
    score = [float("-inf")] * n
    back: list[int | None] = [None] * n
    by_num: dict[int, list[int]] = {}
    prefix_best: list[int] = []  # index of best-scoring marker among markers[0..i]
    bounds = sorted(boundary_lines)

    def last_boundary_before(line: int) -> int | None:
        lo, hi, found = 0, len(bounds) - 1, None
        while lo <= hi:
            mid = (lo + hi) // 2
            if bounds[mid] < line:
                found = bounds[mid]
                lo = mid + 1
            else:
                hi = mid - 1
        return found

    line_to_last_marker: list[tuple[int, int]] = []  # (line, marker index) in order
    for i, mk in enumerate(markers):
        best, best_j = float("-inf"), None
        if mk.num <= 3:
            best = 1.0 - 0.5 * (mk.num - 1) + mk.bonus
        for gap in range(1, 5):
            for j in by_num.get(mk.num - gap, ()):
                if markers[j].pos >= mk.pos or score[j] == float("-inf"):
                    continue
                cand = score[j] + 1.0 - 0.5 * (gap - 1) + mk.bonus
                if cand >= best:
                    best, best_j = cand, j
        if mk.num == 1:
            boundary = last_boundary_before(mk.line)
            if boundary is not None and mk.line - boundary <= 6:
                # best marker that lies before the boundary line
                k = None
                for line, idx in reversed(line_to_last_marker):
                    if line < boundary:
                        k = idx
                        break
                if k is not None:
                    j = prefix_best[k]
                    if score[j] != float("-inf") and score[j] + 1.0 + mk.bonus >= best:
                        best, best_j = score[j] + 1.0 + mk.bonus, j
        score[i] = best
        back[i] = best_j
        by_num.setdefault(mk.num, []).append(i)
        if not prefix_best or score[i] >= score[prefix_best[-1]]:
            prefix_best.append(i)
        else:
            prefix_best.append(prefix_best[-1])
        line_to_last_marker.append((mk.line, i))
    end = max(range(n), key=lambda i: (score[i], i))
    if score[end] == float("-inf"):
        return []
    chain: list[_Marker] = []
    cur: int | None = end
    while cur is not None:
        chain.append(markers[cur])
        cur = back[cur]
    chain.reverse()
    return chain


# ---------------------------------------------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------------------------------------------


def chunk_decision(
    text: str, court: str | None = None, language: str | None = None
) -> ChunkResult:
    """Split one decision's text into parts, headings and paragraphs (offsets into ``text``)."""
    text = text or ""
    lines = _lines(text)
    intro_lines = [ln.index for ln in lines if _is_opinion_intro(ln.text)]
    builder = _Builder(text, lines, court)

    chain = _choose_sequence(_candidates(lines, bare=False), intro_lines)
    numbering = "bracket"
    if chain and not _chain_is_believable(
        chain, intro_lines, bracket=True, text=text, lines=lines
    ):
        chain = []
    if len(chain) < 3:
        # Bare numbers ("12 The Court ..."): only after the first reasons title when there is one, so numbers in a
        # headnote or a list of addresses are not read as paragraphs.
        after = intro_lines[0] if intro_lines else -1
        bare = [mk for mk in _candidates(lines, bare=True) if mk.line > after]
        bare_chain = _choose_sequence(bare, intro_lines)
        # FC and FCA number with brackets; bare numbers there are usually the points of an order, so they count
        # only right after a reasons title.
        title_first = bool(bare_chain) and any(
            bare_chain[0].line - 6 <= idx < bare_chain[0].line for idx in intro_lines
        )
        scc = (court or "").upper() == "SCC"
        if (
            bare_chain
            and _chain_is_believable(
                bare_chain, intro_lines, bracket=False, text=text, lines=lines
            )
            and len(bare_chain) > len(chain)
            and (scc or title_first)
            and not _chain_is_numbered_sections(bare_chain, lines)
        ):
            chain, numbering = bare_chain, "bare"
    if not chain:
        return builder.unnumbered(court)
    return builder.numbered(chain, numbering)


def _chain_is_believable(
    chain: list[_Marker],
    intro_lines: list[int],
    *,
    bracket: bool,
    text: str = "",
    lines: list[_Line] | None = None,
) -> bool:
    first = chain[0]
    # Footnotes "[1] [1955] S.C.R. 637." at the end of an old unnumbered decision are not the paragraph numbering:
    # a run of numbers that leaves most of the decision before it is believed only right after a reasons title,
    # and not when the "Solicitors for ..." lines stand between the title and the number (a short oral judgment
    # followed by its notes).
    after_title = any(
        first.line - 6 <= idx < first.line
        and not (
            lines
            and any(
                _BACK_MATTER_RE.match(ln.text) for ln in lines[idx + 1 : first.line]
            )
        )
        for idx in intro_lines
    )
    if text and not after_title and first.pos > 3 * (len(text) - first.pos):
        return False
    if len(chain) >= 3:
        return True
    # One or two paragraphs: the first must be "1". "[1]" is strong evidence on its own; a bare "1" also needs a
    # reasons title shortly before it.
    if first.num != 1:
        return False
    if bracket:
        return True
    # A bare "1." in a long decision is a quoted clause or list ("1. The Company undertakes ..."), not the
    # numbering of a short oral judgment.
    if text and len(text) - first.pos > 8000:
        return False
    return after_title


def _chain_is_numbered_sections(chain: list[_Marker], lines: list[_Line]) -> bool:
    """Bare numbers that open sections ("1. The Standard of Review") or long lists, not paragraphs.

    Older SCC reports have no paragraph numbers; their bare numbers are section headings, so each "paragraph" is
    a whole section. Signs: most numbered lines are short heading-like lines, or the pieces are very long."""
    if len(chain) < 2:
        return False
    starts = [lines[mk.line].start for mk in chain] + [lines[-1].end if lines else 0]
    sizes = sorted(b - a for a, b in itertools.pairwise(starts))
    if sizes[len(sizes) // 2] > 4000:
        return True
    # A short run with a very long piece: the numbers open a few sections or a list, not every paragraph.
    if len(chain) < 15 and sizes[-1] > 15000:
        return True
    heading_like = 0
    for mk in chain:
        rest = lines[mk.line].text[mk.pos - lines[mk.line].start :]
        rest = re.sub(r"^\d{1,4}[.)]?\s*", "", rest)
        if rest and len(rest.split()) <= 10 and not rest.endswith((".", ";", ",", ":")):
            heading_like += 1
    return heading_like * 2 >= len(chain)


class _Builder:
    def __init__(self, text: str, lines: list[_Line], court: str | None = None):
        self.text = text
        self.lines = lines
        # RPD and RAD (Immigration and Refugee Board) decisions get the IRB cover, endnote and footer rules.
        self.irb = (court or "").upper() in IRB_COURTS
        self.scc = (court or "").upper() == "SCC"
        self.parts: list[Part] = []
        self.headings: list[Heading] = []
        self.paragraphs: list[Paragraph] = []
        self.notes: list[str] = []
        self._last_line_end = -1
        self._join_next = False

    # -- helpers ---------------------------------------------------------------------------------------------

    def _text_at(self, idx: int) -> str:
        return self.lines[idx].text if 0 <= idx < len(self.lines) else ""

    def _prev_nonblank(self, idx: int) -> str:
        j = idx - 1
        while j >= 0 and not self.lines[j].text:
            j -= 1
        return self._text_at(j)

    def _next_nonblank(self, idx: int) -> str:
        j = idx + 1
        while j < len(self.lines) and not self.lines[j].text:
            j += 1
        return self._text_at(j)

    def _add_part(self, kind: str, start: int, end: int, **kw) -> Part | None:
        if end <= start:
            return None
        part = Part(index=len(self.parts), kind=kind, start=start, end=end, **kw)
        self.parts.append(part)
        return part

    def _add_heading(self, part: Part, start: int, end: int, shape: _Shape) -> None:
        self.headings.append(
            Heading(
                index=len(self.headings),
                part_index=part.index,
                start=start,
                end=end,
                text=self.text[start:end],
                label=shape.label,
                style=shape.style,
            )
        )

    def _add_paragraph(
        self, part: Part, number: int | None, start: int, end: int, kind: str
    ) -> None:
        start, end = _trim(self.text, start, end)
        if end <= start:
            return
        self.paragraphs.append(
            Paragraph(
                index=len(self.paragraphs),
                part_index=part.index,
                number=number,
                start=start,
                end=end,
                kind=kind,
            )
        )

    def _classify_gap(
        self, first: int, last: int, extra_heading: tuple[int, int] | None
    ) -> tuple[int, list[tuple[str, int]]]:
        """Walk back from line ``last`` to ``first`` and label the lines that are not paragraph body.

        Returns (index of the first labelled line, labels). Labels are ("heading"|"intro"|"signature"|"blank", line).
        Stops at the first body line. A run of labelled lines that sits under a body line ending in ":" is a list
        inside the paragraph, not headings.
        """
        labels: list[tuple[str, int]] = []
        idx = last
        while idx >= first:
            ln = self.lines[idx]
            if not ln.text:
                labels.append(("blank", idx))
            elif _is_opinion_intro(ln.text):
                labels.append(("intro", idx))
            elif _is_signature(ln.text) or _CLOSING_RE.match(ln.text):
                labels.append(("signature", idx))
            elif (
                heading_shape(
                    ln.text, self._prev_nonblank(idx), self._next_nonblank(idx)
                )
                is not None
            ):
                labels.append(("heading", idx))
            else:
                break
            idx -= 1
        # A run of headings directly under a line that ends with ":" is a list inside the paragraph.
        body_line = self._text_at(idx) if idx >= first else ""
        nearest_heading = next(
            (self.lines[i].text for kind, i in reversed(labels) if kind == "heading"),
            "",
        )
        in_list = body_line.endswith(":") or _next_item(body_line, nearest_heading)
        if in_list and labels:
            # Labels are in reverse order; the ones nearest the body line come last. Drop the list items (same
            # label style as the first item) and keep any real headings that follow the list.
            # An item belongs to the list only if it is the next value after the item above it ("B." after "A.",
            # "(3)" after "(2)"): "VI. Analysis" after "D. Did ...?" is a heading after the list, not item E.
            previous = body_line if not body_line.endswith(":") else None
            cut = len(labels)
            while cut > 0 and labels[cut - 1][0] in {"heading", "blank"}:
                kind, line_idx = labels[cut - 1]
                if kind == "heading":
                    item = self.lines[line_idx].text
                    unlabelled_run = (
                        previous is not None
                        and not _item_keys(previous)
                        and not _item_keys(item)
                    )
                    if (
                        previous is not None
                        and not _next_item(previous, item)
                        and not unlabelled_run
                    ):
                        break
                    # An all-capitals line after a list item that is not in capitals ends the list: it is a
                    # heading ("... for new facts." then "CONCLUSION").
                    if (
                        previous is not None
                        and _is_caps_line(item)
                        and not _is_caps_line(previous)
                        and all(
                            k != "heading"
                            or _is_caps_line(self.lines[i].text)
                            or _LABEL_RE.match(self.lines[i].text)
                            for k, i in labels[:cut]
                        )
                    ):
                        break
                    # "3. Analysis" after "1. whether ..." and "2. whether ...": the list items start in lower case,
                    # the short title after them is a heading even though its number continues the list.
                    if previous is not None and _title_case_after_lower_list(
                        previous, item
                    ):
                        break
                    previous = item
                cut -= 1
            labels = labels[:cut]
        # A translator's name after "Certified true translation" is part of the signature.
        relabelled: list[tuple[str, int]] = []
        for kind, line_idx in labels:
            if kind == "heading" and _TRANSLATION_RE.match(
                self._prev_nonblank(line_idx)
            ):
                kind = "signature"
            relabelled.append((kind, line_idx))
        labels = relabelled
        labels.reverse()
        first_labelled = labels[0][1] if labels else last + 1
        return first_labelled, labels

    # -- numbered decisions ----------------------------------------------------------------------------------

    def numbered(self, chain: list[_Marker], numbering: str) -> ChunkResult:
        text, lines = self.text, self.lines
        # Pre-reasons: headings and reasons titles directly above paragraph 1.
        first = chain[0]
        glued_body, glued_heads = (None, [])
        if first.midline:
            glued_body, glued_heads = self._split_glued(
                lines[first.line].start, first.pos
            )
        _, pre_labels = self._classify_gap(0, first.line - 1, None)
        # Above paragraph 1, only what follows the first reasons title belongs to the reasons (the names and
        # "Respondent" of the style of cause sit above it). Without a title, keep only headings, and never
        # signatures (those belong to an order placed before the reasons).
        intro_positions = [i for i, lab in enumerate(pre_labels) if lab[0] == "intro"]
        if intro_positions:
            pre_labels = pre_labels[intro_positions[0] :]
        else:
            cut = len(pre_labels)
            while cut > 0 and pre_labels[cut - 1][0] in {"heading", "blank"}:
                cut -= 1
            pre_labels = pre_labels[cut:]
            if any(
                _PARTY_RE.match(lines[i].text)
                or (self.irb and _IRB_COVER_RE.match(lines[i].text))
                for _, i in pre_labels
            ):
                pre_labels = []
        while pre_labels and pre_labels[0][0] == "blank":
            pre_labels.pop(0)
        if glued_body is not None:
            pre_labels = []  # text before the glued heading on the same line: not reasons yet
        if pre_labels:
            reasons_start = lines[pre_labels[0][1]].start
        elif glued_heads:
            reasons_start = glued_heads[0][0]
        else:
            reasons_start = first.pos
        self._front_and_order(0, reasons_start)

        opinion = 1
        part = self._add_part(
            "reasons", reasons_start, len(text), opinion_number=opinion
        )
        assert part is not None
        self._emit_labels(part, pre_labels)
        self._emit_glued(part, glued_heads)

        for k, mk in enumerate(chain):
            nxt = chain[k + 1] if k + 1 < len(chain) else None
            if nxt is None:
                end_offset, tail_start = self._last_paragraph_end(mk)
                self._add_paragraph(part, mk.num, mk.pos, end_offset, "numbered")
                part.end = tail_start
                self._tail(tail_start)
                break
            if nxt.gap_fill:
                # The text before a gap-filling number is the end of the previous paragraph (often a wrapped
                # citation such as "114 at pages 116-117 (F.C.A.).]"), never a heading.
                self._add_paragraph(part, mk.num, mk.pos, nxt.pos, "numbered")
                continue
            glued_body, glued_heads = (None, [])
            if nxt.midline:
                line_start = mk.pos if nxt.line == mk.line else lines[nxt.line].start
                glued_body, glued_heads = self._split_glued(line_start, nxt.pos)
            if nxt.line == mk.line:
                labels = []
                body_end = glued_body if glued_body is not None else mk.pos
                if not glued_heads:
                    body_end = nxt.pos
            else:
                gap_first, labels = self._classify_gap(mk.line + 1, nxt.line - 1, None)
                if glued_body is not None and nxt.midline:
                    # Body text sits on the same line as the glued heading, so the lines above are body too.
                    labels = []
                    body_end = glued_body
                else:
                    body_end = (
                        lines[gap_first - 1].end if gap_first - 1 >= mk.line else mk.pos
                    )
            if nxt.midline and not glued_heads and nxt.line != mk.line:
                body_end = nxt.pos  # the number simply follows text on the same line
            self._add_paragraph(part, mk.num, mk.pos, body_end, "numbered")
            intro_at = next(
                (i for i, lab in enumerate(labels) if lab[0] == "intro"), None
            )
            if intro_at is not None:
                # A new set of reasons begins: close this part; closing lines before the title form a signature part.
                closing = [lab for lab in labels[:intro_at] if lab[0] != "blank"]
                intro_start = lines[labels[intro_at][1]].start
                if closing:
                    sig_start = lines[closing[0][1]].start
                    part.end = sig_start
                    self._add_part("signature", sig_start, intro_start)
                else:
                    part.end = intro_start
                opinion += 1
                new_part = self._add_part(
                    "reasons", intro_start, len(text), opinion_number=opinion
                )
                assert new_part is not None
                part = new_part
                self._emit_labels(part, labels[intro_at:])
            else:
                self._emit_labels(part, labels)
            self._emit_glued(part, glued_heads)

        self._finish(numbering, chain)
        return self._result(numbering, chain)

    def _split_glued(
        self, line_start: int, pos: int
    ) -> tuple[int | None, list[tuple[int, int, _Shape]]]:
        """Text on the same line before a paragraph number: heading(s), and any body text before them.

        Returns (end of body text or None, heading spans). "VI. Analysis [33]" gives one heading; "...as I said.
        Applicant's Position [29]" gives body text then the heading "Applicant's Position".
        """
        text = self.text
        start, end = _trim(text, line_start, pos)
        if end <= start:
            return None, []
        prefix = text[start:end]
        shape = heading_shape(prefix) or _question_heading(prefix)
        if shape is not None:
            return None, [(start, end, shape)]
        at_line_start = start == self.lines[self._line_of(start)].start
        if (
            "\n" not in prefix
            and at_line_start
            and _labelled_title(prefix)
            and _glued_title(prefix)
            and not re.search(r"[.?!:]\s", _LABEL_RE.match(prefix).group("title"))
        ):
            return None, [(start, end, _Shape(None, _label_style(prefix) or "plain"))]
        pieces = list(re.finditer(r"(?<=[.?!:])\s+", prefix))
        if not pieces:
            if (
                "\n" not in prefix
                and start == self.lines[self._line_of(start)].start
                and _glued_title(prefix)
            ):
                return None, [
                    (start, end, _Shape(None, _label_style(prefix) or "plain"))
                ]
            return end, []
        cut = pieces[-1].end()
        tail = prefix[cut:]
        tail_shape = heading_shape(tail)
        if tail_shape is None and "\n" not in tail and _glued_title(tail):
            tail_shape = _Shape(None, _label_style(tail) or "plain")
        if tail_shape is None:
            return end, []
        head_start, head_end = _trim(text, start, start + cut)
        head = text[head_start:head_end]
        head_shape = heading_shape(head) or _question_heading(head)
        heads = [(start + cut, end, tail_shape)]
        if head_shape is not None:
            # Only a heading if it starts the line (otherwise it is the end of the paragraph above).
            if head_start == self.lines[self._line_of(head_start)].start:
                return None, [(head_start, head_end, head_shape)] + heads
        return head_end, heads

    def _line_of(self, offset: int) -> int:
        lo, hi = 0, len(self.lines) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.lines[mid].start <= offset:
                lo = mid
            else:
                hi = mid - 1
        return lo

    def _emit_glued(self, part: Part, heads: list[tuple[int, int, _Shape]]) -> None:
        for start, end, shape in heads:
            self._add_heading(part, start, end, shape)

    def _emit_labels(self, part: Part, labels: list[tuple[str, int]]) -> None:
        for kind, idx in labels:
            ln = self.lines[idx]
            if kind == "heading":
                shape = heading_shape(
                    ln.text, self._prev_nonblank(idx), self._next_nonblank(idx)
                )
                if shape is None:  # cannot happen, kept for safety
                    shape = _Shape(None, "plain")
                self._add_heading(part, ln.start, ln.end, shape)
            elif kind in {"intro", "signature"}:
                part.title_spans.append((ln.start, ln.end))
                if kind == "intro":
                    part.title = (part.title + " / " if part.title else "") + ln.text

    def _irb_end(self, idx: int) -> bool:
        """In an RPD or RAD decision, line ``idx`` ends the reasons: a form footer line, or note 1 of the endnote
        block in the second half of the text, with note 2 within the next 30 lines (a quoted provision can sit
        under note 1)."""
        if not self.irb:
            return False
        ln = self.lines[idx]
        if _IRB_TAIL_RE.match(ln.text):
            return True
        # The member's signature block: "Diane Sokolyk" / "15 janvier 2014" / "Date".
        if ln.text.rstrip(" :") == "Date" and _DATE_LINE_RE.match(
            self._prev_nonblank(idx)
        ):
            return True
        if _endnote_number(ln.text) != 1 or ln.start < len(self.text) // 2:
            return False
        rest = []
        for nxt in self.lines[idx + 1 :]:
            if _IRB_TAIL_RE.match(nxt.text):
                break
            if nxt.text:
                rest.append(nxt)
        # A single note: nothing but a few short lines after it.
        if len(rest) <= 3 and all(len(nxt.text) < 120 for nxt in rest):
            return True
        return any(_endnote_number(nxt.text) == 2 for nxt in rest[:30])

    def _scc_notes_start(self, idx: int) -> bool:
        """In an older SCC report without paragraph numbers, line ``idx`` opens the footnote block at the end:
        note 1 ("[1] [1922] 2 K.B. 530.") in the second half of the text, with most lines after it notes too."""
        if not self.scc:
            return False
        ln = self.lines[idx]
        if _endnote_number(ln.text) != 1 or ln.start < len(self.text) // 2:
            return False
        rest = [nxt.text for nxt in self.lines[idx + 1 :] if nxt.text]
        notes = sum(1 for t in rest if _endnote_number(t) is not None)
        return notes >= 1 and notes >= 0.6 * len(rest)

    def _last_paragraph_end(self, mk: _Marker) -> tuple[int, int]:
        """End of the last numbered paragraph and the start of what follows it (signatures, order, back matter)."""
        lines = self.lines
        idx = mk.line + 1
        while idx < len(lines):
            t = lines[idx].text
            if t and (
                _is_signature(t)
                or _CLOSING_RE.match(t)
                or _ORDER_HEAD_RE.match(t)
                or _APPENDIX_RE.match(t)
                or _BACK_MATTER_RE.match(t)
                or _COURT_LINE_RE.match(t)
                or _is_opinion_intro(t)
                or self._irb_end(idx)
            ):
                break
            idx += 1
        # A last paragraph cannot end with a heading: short heading-shaped lines, names, dates and places just
        # before the terminator ("Richard Morneau", "TRIAL DIVISION", "March 2, 2004") belong to what follows.
        j = idx - 1
        while j > mk.line:
            t = lines[j].text
            if (
                not t
                or _DATE_LINE_RE.match(t)
                or _is_signature(t)
                or heading_shape(t, self._prev_nonblank(j), "") is not None
            ):
                j -= 1
                continue
            break
        idx = j + 1
        while idx < len(lines) and not lines[idx].text:
            idx += 1
        end = lines[j].end if j > mk.line else lines[mk.line].end
        tail_start = lines[idx].start if idx < len(lines) else len(self.text)
        tail_start = max(tail_start, end)
        return end, tail_start

    def _tail(self, start: int) -> None:
        """Split what follows the last paragraph into signature, order, appendix, back matter and tail parts."""
        lines = [ln for ln in self.lines if ln.start >= start]
        if not lines:
            return
        current_kind: str | None = None
        current_start = start
        for ln in lines:
            t = ln.text
            if not t:
                continue
            kind = current_kind
            if _BACK_MATTER_RE.match(t) or (
                _COURT_LINE_RE.match(t)
                and _BACK_MATTER_RE.match(self._next_nonblank(ln.index))
            ):
                kind = "back_matter" if current_kind != "back_matter" else current_kind
            elif current_kind == "back_matter":
                kind = "appendix" if _APPENDIX_RE.match(t) else "back_matter"
            elif _APPENDIX_RE.match(t) or current_kind == "appendix":
                kind = "appendix"
            elif _ORDER_HEAD_RE.match(t) or _CLOSING_RE.match(t):
                kind = "order"
            elif _is_signature(t):
                kind = (
                    "signature" if current_kind in {None, "signature"} else current_kind
                )
            elif current_kind is None:
                kind = "tail"
            if kind != current_kind:
                if current_kind is not None:
                    self._add_part(current_kind, current_start, ln.start)
                current_kind, current_start = kind, ln.start
        if current_kind is not None:
            self._add_part(current_kind, current_start, len(self.text))

    def _front_and_order(self, start: int, end: int) -> None:
        """Front matter before the reasons, with an order placed before the reasons split out."""
        if end <= start:
            return
        order_start = None
        for ln in self.lines:
            if ln.start < start or ln.end > end or not ln.text:
                continue
            if _ORDER_HEAD_RE.match(ln.text):
                order_start = ln.start
                break
        if order_start is not None and order_start > start:
            self._add_part("front_matter", start, order_start)
            self._add_part("order", order_start, end)
        elif order_start == start:
            self._add_part("order", start, end)
        else:
            self._add_part("front_matter", start, end)

    # -- unnumbered decisions --------------------------------------------------------------------------------

    def unnumbered(self, court: str | None) -> ChunkResult:
        """No usable paragraph numbers: each line of the reasons is a paragraph, heading-shaped lines are headings.

        Each set of reasons starts at a reasons title ("The judgment of the Court was delivered by") or, in older
        reports, at a line that opens with its author ("IDINGTON J.—The Alberta Legislature ...")."""
        text, lines = self.text, self.lines
        if not text.strip():
            return self._result("none", [])

        def opens_reasons(ln: _Line) -> bool:
            return _is_opinion_intro(ln.text) or bool(_INLINE_AUTHOR_RE.match(ln.text))

        starts = [ln.index for ln in lines if ln.text and opens_reasons(ln)]
        if starts:
            start_line = starts[0]
        elif self.irb:
            # The IRB cover (file numbers, names, hearing dates, counsel) is all short lines: the reasons start
            # at the first full line of text, with a heading just above it ("DECISION") kept in the reasons.
            first_long = next(
                (ln.index for ln in lines[:120] if len(ln.text) >= 120), 0
            )
            start_line = first_long
            if (
                first_long > 0
                and lines[first_long - 1].text
                and not _IRB_COVER_RE.match(lines[first_long - 1].text)
                and heading_shape(lines[first_long - 1].text) is not None
                and lines[first_long - 1].text.isupper()
            ):
                start_line = first_long - 1
            starts = [start_line]
        else:
            start_line = next(
                (ln.index + 1 for ln in lines if ln.text == "Decision Content"), 0
            )
            starts = [start_line]
        # The reasons end at the back matter or an appendix; signature, date and closing lines just before that
        # end belong to the tail, wherever they are inside the reasons they stay paragraphs.
        end_line = len(lines)
        for ln in lines[start_line + 1 :]:
            t = ln.text
            if t and (
                _BACK_MATTER_RE.match(t)
                or _APPENDIX_RE.match(t)
                or self._irb_end(ln.index)
                or self._scc_notes_start(ln.index)
            ):
                end_line = ln.index
                break
        j = end_line - 1
        while j > start_line and (
            not lines[j].text
            or _is_signature(lines[j].text)
            or _CLOSING_RE.match(lines[j].text)
            or _DATE_LINE_RE.match(lines[j].text)
        ):
            j -= 1
        end_line = j + 1
        reasons_start = (
            lines[start_line].start if start_line < len(lines) else len(text)
        )
        reasons_end = lines[end_line].start if end_line < len(lines) else len(text)
        self._front_and_order(0, reasons_start)
        bounds: list[int] = []
        for i in starts:
            if not start_line <= i < end_line:
                continue
            # "The judgment of the Court was delivered by" and the author line just after it open one set of reasons.
            if (
                bounds
                and _is_opinion_intro(lines[bounds[-1]].text)
                and all(
                    not ln.text or _is_opinion_intro(ln.text)
                    for ln in lines[bounds[-1] : i]
                )
            ):
                continue
            bounds.append(i)
        bounds = bounds or [start_line]
        for number, first in enumerate(bounds, start=1):
            last = bounds[number] if number < len(bounds) else end_line
            p_start = lines[first].start if first < len(lines) else len(text)
            p_end = lines[last].start if last < len(lines) else reasons_end
            p_end = min(p_end, reasons_end)
            part = self._add_part("reasons", p_start, p_end, opinion_number=number)
            if part is None:
                continue
            for ln in lines[first:last]:
                if not ln.text:
                    continue
                if _is_opinion_intro(ln.text):
                    part.title_spans.append((ln.start, ln.end))
                    part.title = (part.title + " / " if part.title else "") + ln.text
                    continue
                last = self.paragraphs[-1] if self.paragraphs else None
                last_open = (
                    last is not None
                    and last.part_index == part.index
                    and last.end == self._last_line_end
                )
                # Old reports insert "[Page 1145]" where the printed page turns, often mid-sentence: the marker and
                # the line after it stay in the paragraph it interrupts.
                if _PAGE_MARKER_RE.match(ln.text) and last_open:
                    self._join_next = not self.text[last.start : last.end].endswith(
                        (".", ":", ";", "?", "!", "”", '"')
                    )
                    last.end = ln.end
                    self._last_line_end = ln.end
                    continue
                if self._join_next and last_open:
                    self._join_next = False
                    last.end = ln.end
                    self._last_line_end = ln.end
                    continue
                self._join_next = False
                # Older SCC reports sometimes break a line mid-sentence ("... in which" / "it was urged ..."): a
                # line that starts in lower case continues a paragraph that ends in a word or a comma.
                if (
                    self.scc
                    and last_open
                    and ln.text[:1].islower()
                    and len(ln.text) >= 25
                ):
                    prev = self.text[last.start : last.end].rstrip()
                    prev_line = prev.rsplit("\n", 1)[-1]
                    if (
                        prev
                        and (prev[-1].isalnum() or prev[-1] == ",")
                        and not _PARTY_RE.match(prev_line)
                    ):
                        last.end = ln.end
                        self._last_line_end = ln.end
                        continue
                author = _INLINE_AUTHOR_RE.match(ln.text)
                if author and not part.title:
                    part.title = author.group(1).strip()
                shape = heading_shape(
                    ln.text,
                    self._prev_nonblank(ln.index),
                    self._next_nonblank(ln.index),
                )
                if shape is not None and (shape.label or shape.style == "caps"):
                    self._add_heading(part, ln.start, ln.end, shape)
                    self._last_line_end = -1
                else:
                    self._add_paragraph(part, None, ln.start, ln.end, "unnumbered")
                    self._last_line_end = ln.end
        self._tail(reasons_end)
        self.notes.append("unnumbered")
        self._finish("none", [])
        return self._result("none", [])

    # -- finishing -------------------------------------------------------------------------------------------

    def _finish(self, numbering: str, chain: list[_Marker]) -> None:
        self.parts.sort(key=lambda p: p.start)
        # Re-index parts and fix references.
        old_to_new = {p.index: i for i, p in enumerate(self.parts)}
        for i, p in enumerate(self.parts):
            p.index = i
        for h in self.headings:
            h.part_index = old_to_new[h.part_index]
        for para in self.paragraphs:
            para.part_index = old_to_new[para.part_index]
        self.headings.sort(key=lambda h: h.start)
        for i, h in enumerate(self.headings):
            h.index = i
        self.paragraphs.sort(key=lambda p: p.start)
        for i, p in enumerate(self.paragraphs):
            p.index = i
        _assign_levels(self.headings)
        # Link each paragraph to the heading it sits under (same part, nearest heading above).
        hi = 0
        current: dict[int, int] = {}
        for para in self.paragraphs:
            while hi < len(self.headings) and self.headings[hi].start < para.start:
                h = self.headings[hi]
                current[h.part_index] = h.index
                hi += 1
            para.heading_index = current.get(para.part_index)

    def _result(self, numbering: str, chain: list[_Marker]) -> ChunkResult:
        missing: list[int] = []
        nums = [mk.num for mk in chain]
        for a, b in zip(nums, nums[1:]):
            if b > a + 1:
                missing.extend(range(a + 1, b))
        return ChunkResult(
            version=CHUNKER_VERSION,
            text_length=len(self.text),
            parts=self.parts,
            headings=self.headings,
            paragraphs=self.paragraphs,
            numbering=numbering,
            missing_numbers=missing,
            notes=self.notes,
        )


def _question_heading(text: str) -> _Shape | None:
    """An unlabelled question used as a heading on the same line as a paragraph number (up to 30 words)."""
    s = text.strip()
    if (
        s.endswith("?")
        and len(s.split()) <= 30
        and s[:1].isupper()
        and not _ANY_MARKER_RE.search(s)
    ):
        return _Shape(None, "plain")
    return None


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _assign_levels(headings: list[Heading]) -> None:
    """Level by order of first appearance of each label style within a part; parent = nearest higher heading."""
    by_part: dict[int, list[Heading]] = {}
    for h in headings:
        by_part.setdefault(h.part_index, []).append(h)
    for items in by_part.values():
        last_upper: str | None = None
        last_roman: int | None = None
        for h in items:
            # "I", "C", "D" ... may be a Roman numeral or a letter: decide from the neighbours.
            if h.style in {"roman", "upper"} and h.label and len(h.label) == 1:
                value = _roman_value(h.label)
                if last_upper is not None and ord(h.label) == ord(last_upper) + 1:
                    h.style = "upper"
                elif value is not None and (
                    (last_roman is None and value == 1)
                    or (last_roman is not None and value == last_roman + 1)
                ):
                    h.style = "roman"
                else:
                    h.style = "upper"
            if h.style == "upper" and h.label:
                last_upper = h.label
            if h.style == "roman" and h.label:
                last_roman = _roman_value(h.label)
        order: list[str] = []
        for h in items:
            if h.style not in order:
                order.append(h.style)
            h.level = order.index(h.style) + 1
        stack: list[Heading] = []
        for h in items:
            while stack and stack[-1].level >= h.level:
                stack.pop()
            h.parent_index = stack[-1].index if stack else None
            stack.append(h)
