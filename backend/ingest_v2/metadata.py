"""Metadata reader v2: decision-level facts for FC, FCA and SCC decisions, and for RPD and RAD decisions (the
Board's cover form, country and result), by rules only.

Design (metadata-v2 plan, 2026-11-21):

1. Each fact is read from the part of the decision where it is printed, not from the whole text: the source
   page header (before "Decision Content"), the cover page (up to the start of the reasons), the signature
   and the back sheet ("SOLICITORS OF RECORD"). A "Date:" quoted inside the reasons is never picked up.
2. Every fact keeps the offsets of the words it was read from, so it can be shown word for word, and the
   name of the rule that found it. Derived facts (for example days from hearing to decision) have no offsets.
3. One row per fact: repeated facts (judges, dockets, parties, counsel) are separate rows with a sequence
   number, never one glued string.

No database access, no model calls. ``check_metadata`` checks a result.
"""

from __future__ import annotations

import datetime as _dt
import re
import unicodedata
from dataclasses import dataclass, field

METADATA_VERSION = "1.42.0"

COURTS = {"FC", "FCA", "SCC"}
TRIBUNALS = {"RPD", "RAD"}  # Immigration and Refugee Board cover forms (added on Daniel's word, 2026-11-21)


@dataclass
class Fact:
    name: str
    value: str  # normalised value (ISO date, upper-case docket, clean name ...)
    start: int | None  # offsets of the source words; None for a derived fact
    end: int | None
    rule: str
    seq: int = 0
    attrs: dict[str, str] = field(default_factory=dict)


@dataclass
class MetadataResult:
    version: str
    court: str
    facts: list[Fact]
    flags: list[str] = field(default_factory=list)
    party_block_end: int | None = None  # end of the last cover block of names closed by a role line (repeats included)

    def all(self, name: str) -> list[Fact]:
        return [f for f in self.facts if f.name == name]

    def first(self, name: str) -> Fact | None:
        for f in self.facts:
            if f.name == name:
                return f
        return None

    def value(self, name: str) -> str | None:
        f = self.first(name)
        return f.value if f else None

    def values(self, name: str) -> list[str]:
        return [f.value for f in self.all(name)]


# ---------------------------------------------------------------------------------------------------------------
# Lines and small helpers
# ---------------------------------------------------------------------------------------------------------------


@dataclass
class _Line:
    start: int
    end: int
    text: str


def _lines(text: str, lo: int, hi: int) -> list[_Line]:
    out: list[_Line] = []
    pos = lo
    for raw in text[lo:hi].split("\n"):
        stripped = raw.strip()
        lead = len(raw) - len(raw.lstrip())
        if stripped:
            out.append(_Line(pos + lead, pos + lead + len(stripped), stripped))
        pos += len(raw) + 1
    return out


def _fold(value: str) -> str:
    """Lower case, no accents, single spaces, straight quotes: for matching labels only."""
    value = value.replace(" ", " ").replace(" ", " ").replace("’", "'").replace("‑", "-")
    decomposed = unicodedata.normalize("NFKD", value)
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).lower().split())


_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
    "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10,
    "nov": 11, "dec": 12,
}  # fmt: skip
_MONTH_ALT = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE_PATTERNS = [
    # August 19, 2015 / AUGUST 19TH 2015 / May 11,2006
    (re.compile(rf"\b({_MONTH_ALT})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*[,.]?\s*(\d{{4}})\b"), "mdy"),
    # le 14 octobre 2025 / 1er mars 2019 / 7th of February, 2001 / 19 August 2015
    (re.compile(rf"\b(\d{{1,2}})(?:er|st|nd|rd|th)?\s+(?:day\s+of\s+|of\s+)?({_MONTH_ALT})\.?\s*,?\s*(\d{{4}})\b"), "dmy"),
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "ymd"),
    (re.compile(r"(?<!\d)((?:18|19|20)\d{2})(\d{2})(\d{2})(?!\d)"), "ymd"),
]  # fmt: skip


def _same_length_fold(value: str) -> str:
    """Lower case without accents, one output character per input character (offsets stay valid)."""
    return "".join((unicodedata.normalize("NFKD", c)[0] if c not in "\u00a0\u202f" else " ") for c in value).lower()


def find_dates(value: str) -> list[tuple[str, int, int]]:
    """Every date in a string as (ISO date, start, end), in order of appearance. Impossible dates are skipped."""
    folded = _same_length_fold(value)
    found: list[tuple[str, int, int]] = []
    taken: list[tuple[int, int]] = []
    for pattern, order in _DATE_PATTERNS:
        for m in pattern.finditer(folded):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            try:
                if order == "mdy":
                    d = _dt.date(int(m.group(3)), _MONTHS[m.group(1)], int(m.group(2)))
                elif order == "dmy":
                    d = _dt.date(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1)))
                else:
                    d = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except (ValueError, KeyError):
                continue
            if not 1850 <= d.year <= _dt.date.today().year + 1:
                continue
            found.append((d.isoformat(), m.start(), m.end()))
            taken.append((m.start(), m.end()))
    return sorted(found, key=lambda item: item[1])


_DAY_SEP = r"\s*(?:,|and|&|et|-|–|to|au)\s*"
_DAYS = rf"(\d{{1,2}})(?:er)?((?:{_DAY_SEP}\d{{1,2}}(?:er)?)+)"
_DAY_LIST_MDY = re.compile(rf"(?i)\b({_MONTH_ALT})\.?\s+{_DAYS}\s*,?\s*(\d{{4}})\b")
_DAY_LIST_DMY = re.compile(rf"(?i)\b{_DAYS}\s+({_MONTH_ALT})\.?\s*,?\s*(\d{{4}})\b")


def hearing_days(value: str) -> list[str]:
    """Every day of a hearing printed as one line with a shared month and year, as ISO dates in order:
    "June 12 and 13, 2019", "June 12, 13 and 14, 2019", "June 12-14, 2019", "les 12 et 13 juin 2019",
    "12 to 14 June 2019". A dash or "to" between two days is a range (filled in up to 10 days; a longer one keeps its two ends). Full dates on the line
    are not repeated here (find_dates has them). Nothing is returned for anything else."""
    folded = _fold(value)
    out: list[str] = []
    for pattern, mdy in ((_DAY_LIST_MDY, True), (_DAY_LIST_DMY, False)):
        for m in pattern.finditer(folded):
            month, first, rest, year = (m.group(1), m.group(2), m.group(3), m.group(4)) if mdy else (m.group(3), m.group(1), m.group(2), m.group(4))
            tokens = re.findall(r"(-|–|\bto\b|\bau\b)?\s*(?:,|and|&|et)?\s*(\d{1,2})", rest)
            numbers = [int(first)]
            for dash, num in tokens:
                n = int(num)
                if dash and n > numbers[-1] and n - numbers[-1] <= 9:
                    numbers.extend(range(numbers[-1] + 1, n + 1))
                else:
                    numbers.append(n)
            try:
                found = [_dt.date(int(year), _MONTHS[month], d).isoformat() for d in numbers]
            except (ValueError, KeyError):
                continue
            for iso in found:
                if iso not in out:
                    out.append(iso)
    return sorted(out)


_NEUTRAL_RE = re.compile(r"\b((?:19|20)\d{2})\s+(FCA|CAF|FCT|CFPI|FC|CF|SCC|CSC)\s+(\d{1,5})\b")
_NEUTRAL_COURT = {"FC": "FC", "CF": "FC", "FCT": "FC", "CFPI": "FC", "FCA": "FCA", "CAF": "FCA", "SCC": "SCC", "CSC": "SCC"}  # fmt: skip
_REPORT_RE = re.compile(
    r"\[(\d{4})\]\s*(\d{1,2}\s+)?(S\.?\s?C\.?\s?R\.?|R\.?\s?C\.?\s?S\.?|F\.?\s?C\.?\s?R\.?|F\.?\s?C\.?|R\.?\s?C\.?\s?F\.?)\s+(\d{1,4})\b"
    r"|\((\d{4})\)[, ]\s*(\d{1,3})\s+(S\.?\s?C\.?\s?R\.?)\s+(\d{1,4})\b"
)
_DOCKET_RE = re.compile(r"\b(?:[A-Z]{1,4}-\d{1,6}-\d{2}(?:-[A-Z]{1,3})?|\d{2}-[A-Z]{1,4}-\d{1,5})\b")
# the cover sometimes prints a space after the prefix's hyphen: "Docket: IMM- 4430-07"
_DOCKET_SPACED_RE = re.compile(r"\b(?:[A-Z]{1,4}- ?\d{1,6}-\d{2}(?:-[A-Z]{1,3})?|\d{2}-[A-Z]{1,4}-\d{1,5})\b")
_SCC_DOCKET_RE = re.compile(r"(?<![\d-])(\d{4,6})(?![\d-])")


def _clean(value: str) -> str:
    return " ".join(value.replace(" ", " ").split())


# ---------------------------------------------------------------------------------------------------------------
# Judges
# ---------------------------------------------------------------------------------------------------------------

# A line that names a judge: "DÉCARY J.A.", "DÉCARYJ.A.", "The Honourable Mr. Justice Shore", "LE JUGE NOËL".
_JUDGE_LINE = re.compile(
    r"(?i)(?:J\.\s?A\.|C\.\s?J\.|J\.\s?C\.\s?A\.|JJ\.\s?A\.|\bJ\.?\s?A\.?(?:\W|$)|\bJJ?\.(?:\W|$)|\bJUSTICE\b|\bJUGE\b|\bJUDGE\b)"
)

# Words that are titles, not part of a name.
_TITLE_WORDS = re.compile(
    r"(?i)\b(?:the|right|honourable|honorable|hon\.?|his\s+lordship|par\s+int[ée]rim|l'honorable|mr\.?|mrs\.?|ms\.?|madam|madame|mme\.?|monsieur|m\.|"
    r"associate|acting|deputy|chief|justice|juge|judge|en\s+chef|adjoint|adjointe|adjointe?\s+par\s+interim|"
    r"(?:le|la|les)\s+juges?(?:\s+en\s+chef)?|(?:le|la)\s+proto\w+|case\s+management|senior|prothonotary|protonotaire|protonotaire\s+adjointe?|sir|lord|dame|esquire|esq\.?)\b"
)
_SUFFIX_RE = re.compile(
    r"(?i)[,\s]*\b(?:C\.?\s?J\.?\s?C\.?|A\.?\s?C\.?\s?J\.?|J\.?\s?F\.?\s?C\.?\s?C\.?|J\.?\s?C\.?\s?F\.?|C\.?\s?J\.?\s?A\.?|J\.?\s?C\.?\s?A\.?|"
    r"JJ\.?\s?A\.?|J\.?\s?A\.?|D\.?\s?J\.?|C\.?\s?J\.?|JJ\.?|J\.?\s?C\.?|C\.?\s?M\.?\s?J\.?|A\.?\s?J\.?|A\.?\s?S\.?\s?P\.?|S\.\s?P\.|J\.|J|P\.?|assessment\s+officer|officier\s+taxateur|offici[eè]re\s+taxatrice|liquidat(?:eur|rice)\s+des\s+d[ée]pens)\s*(?:\(ex\s+officio\)|\(ad\s+hoc\))?\s*[.:;]*\s*$"
)
_ROLE_FROM_SUFFIX = [
    (re.compile(r"(?i)\bA\.?\s?C\.?\s?J\.?\s*$"), "associate chief justice"),
    (re.compile(r"(?i)\bC\.?\s?J\.?(?:\s?[CA]\.?)?\s*$"), "chief justice"),
    (re.compile(r"(?i)\bD\.?\s?J\.?\s*$"), "deputy judge"),
    (re.compile(r"(?i)\b(?:A\.?\s?S\.?\s?)?P\.?\s*$"), "prothonotary"),
    (re.compile(r"(?i)\bC\.?\s?M\.?\s?J\.?\s*$"), "associate judge"),
    (re.compile(r"(?i)\bA\.?\s?J\.?\s*$"), "associate judge"),
    (re.compile(r"(?i)assessment\s+officer|officier\s+taxateur|offici[eè]re\s+taxatrice|liquidat(?:eur|rice)\s+des\s+d[ée]pens"), "assessment officer"),
]
_NOT_A_NAME = re.compile(
    r"(?i)^(?:and|et|order|and order|judgment|reasons|the court|la cour|by the court|per curiam|judge|juge|"
    r"federal court.*|cour federale.*|ottawa.*|toronto.*|montreal.*|vancouver.*|n/?a|cmj|aj|by|par)$"
)


def judge_name(raw: str) -> str | None:
    """Reduce 'The Honourable Mr. Justice Shore', 'SHORE J.', 'LE JUGE MCHAFFIE' to a clean name, or None."""
    value = _clean(raw).strip("\"“”«»' .,:;")
    if ":" in value:  # "AND JUDGMENT: SHORE J.", "OF THE COURT BY: MALONE J.A."
        value = value.rsplit(":", 1)[1].strip()
    value = re.sub(r"(?<=[A-Za-zÀ-ÿ])(J\.A\.?|C\.J\.?|JJ\.A\.?)$", r" \1", value)  # "DÉCARYJ.A."
    value = value.replace("’", "'")
    for _ in range(3):
        value = _SUFFIX_RE.sub("", value).strip(" ,.;:")
    folded_titles = _TITLE_WORDS.sub(" ", value.replace("L'honorable", " ").replace("l'honorable", " "))
    value = _clean(folded_titles).strip(" ,.;:-")
    if not value or _NOT_A_NAME.match(_fold(value)) or len(value) > 60:
        return None
    if not re.match(r"^(?:(?:de|du|des|van|von|la|le)\s+|d')*[A-ZÀ-Ý]", value) or re.search(r"\d", value):
        return None
    if len(value.split()) > 5 or len(value.split()[-1].strip(".")) < 2:
        return None
    if re.search(r"(?i)\b(?:bench|ontario|quebec|court|cour|delivered|result|only|by|at|on|from)\b", value):
        return None
    return value


def surname_key(name: str) -> str:
    """Key used to tell whether two printed names are the same judge on one decision: folded last name."""
    folded = _fold(name).replace(".", " ")
    if "," in folded:  # "Wagner, Richard"
        return folded.split(",")[0].strip().replace(" ", "").replace("-", "").replace("'", "")
    words = [w for w in folded.split() if len(w) > 1 or w.isalpha()]
    particles = {"de", "del", "la", "le", "van", "von", "st", "mac", "mc", "o"}
    last = words[-1] if words else folded
    if len(words) >= 2 and words[-2] in particles:
        last = words[-2] + last
        if len(words) >= 3 and words[-3] in particles:
            last = words[-3] + last
    return last.replace("-", "").replace("'", "")


def _judge_role(raw: str) -> str | None:
    cleaned = _clean(raw).strip("\"“”«»' ")
    for pattern, role in _ROLE_FROM_SUFFIX:
        if pattern.search(cleaned.rstrip(" .,:;") + ("." if cleaned.rstrip().endswith(".") else "")) or pattern.search(cleaned):
            return role
    folded = _fold(cleaned)
    if "associate chief" in folded or "juge en chef adjoint" in folded:
        return "associate chief justice"
    if "chief justice" in folded or "juge en chef" in folded:
        return "chief justice"
    if "prothonotary" in folded or "protonotaire" in folded:
        return "prothonotary"
    if "case management judge" in folded or "associate judge" in folded or "juge adjoint" in folded:
        return "associate judge"
    if "deputy judge" in folded or "juge suppleant" in folded:
        return "deputy judge"
    return None


def split_judges(raw: str) -> list[str]:
    """'Wagner C.J. and Moldaver, Karakatsanis, Brown and Martin JJ.' -> each judge as printed."""
    value = _clean(raw).strip(" .—–-")
    value = re.sub(r"\[\d{1,2}\]", "", value)  # footnote number: "Laskin C.J.[1] and Beetz ..."
    value = re.sub(r"\[.*$", " ", value)  # "Patterson JJ.[NOTE.-This and the following cases ..."
    value = re.sub(r"[*†‡]", "", value)  # footnote marks: "Lamer C.J.*", "Cory,* McLachlin"
    value = re.sub(r"(?i),?\s*\b(?:Knight|Knt\.?|Kt\.?)(?=[\s,]|$)", " ", value)  # "Sir W. J. Ritchie, Knt., C.J."
    value = re.sub(r"(?i)\s+ad\s+hoc\b", " ", value)
    value = re.sub(r"(?i),?\s+in\s+chambers\b|,?\s+en\s+chambre\b", " ", value)  # "Rinfret C.J. in Chambers"
    value = re.sub(r"\((?:[^()]*)\)", " ", value)
    value = re.sub(r"(?i)(?<=\S)\s+(?=(?:LE|LA)\s+JUGE\b)", " ; ", value)  # "LE JUGE X LA JUGE Y"
    value = re.sub(r"(?<=J\.A\.)\s+(?=[A-ZÀ-Ý])", " ; ", value)  # "WOODS J.A. MACTAVISH J.A."
    pieces = re.split(r"\s*(?:,|;|\b[Aa]nd\b|\bAND\b|\bet\b|\bET\b|&)\s*", value)
    # "Ritchie C. J." after the honorific is removed leaves the suffix as its own piece: join it back
    joined: list[str] = []
    for piece in pieces:
        if joined and re.fullmatch(r"(?i)C\.\s?J\.?|JJ?\.?", piece.strip()):
            joined[-1] = joined[-1] + " " + piece.strip()
        else:
            joined.append(piece)
    pieces = joined
    return [p.strip() for p in pieces if p.strip()]


# ---------------------------------------------------------------------------------------------------------------
# Zones
# ---------------------------------------------------------------------------------------------------------------

_CONTENT_MARK = re.compile(r"(?m)^[ \t]*(?:Decision Content|Contenu de la décision)[ \t]*$")
_BACK_MARK = re.compile(
    r"(?im)^[ \t]*(?:(?:NAMES? OF )?(?:(?:COUNSEL(?:LORS)?|SOLICITORS) AND )?SOLICITORS (?:OF|ON THE) RECORD|AVOCATS INSCRITS AU DOSSIER|"
    r"NOMS DES AVOCATS ET (?:DES )?(?:AVOCATS|PROCUREURS) INSCRITS AU DOSSIER|PROCUREURS INSCRITS AU DOSSIER)[ \t]*:?[ \t]*$"
)
_FIRST_PARA = re.compile(r"(?m)^[ \t]*(?:[IVX]+\.\s+[^\n]{0,80}?)?\[1\]|^[ \t]*1\.?[ \t]+[A-Z]|^[ \t]*1\s*$")


@dataclass
class Zones:
    header: tuple[int, int]  # source page header, before "Decision Content"
    cover: tuple[int, int]  # from "Decision Content" to the start of the reasons
    back: tuple[int, int] | None  # the "SOLICITORS OF RECORD" sheet
    body_end: int  # where the reasons, order and signatures end


def find_zones(text: str, cover_end: int | None = None, back_start: int | None = None) -> Zones:
    """Where the header, cover page and back sheet are. ``cover_end`` and ``back_start`` come from chunker v2 when
    available (start of the first reasons part; start of the back matter); otherwise they are found by rule."""
    mark = _CONTENT_MARK.search(text[:6000])
    header_end = mark.start() if mark else 0
    cover_start = mark.end() if mark else 0
    first = _FIRST_PARA.search(text, cover_start)
    by_rule = first.start() if first else None
    if by_rule is not None and by_rule - cover_start <= 30000:
        # The chunker sometimes opens the reasons at a title line high on the cover; the first numbered
        # paragraph is the safer end of the cover page.
        cover_end = max(cover_end or 0, by_rule)
    elif cover_end is None or cover_end <= cover_start + 150:
        cover_end = min(len(text), cover_start + 8000)
    cover_end = min(cover_end, cover_start + 30000)
    cover_by_rule = by_rule is not None and by_rule - cover_start <= 30000
    back: tuple[int, int] | None = None
    if back_start is None:
        # The last back-sheet title that is followed by a labelled line (DOCKET: / DOSSIER :).
        # The "SOLICITORS OF RECORD:" label inside a sheet (it follows that sheet's APPEARANCES) is not a title.
        inner_label = None
        for m in reversed(list(_BACK_MARK.finditer(text, cover_end))):
            window = _fold(text[m.end() : m.end() + 400])
            if re.search(r"\b(?:dockets?|dossiers?|court file|file no|styles? of cause|intitules?)\b", window):
                if re.search(r"(?im)^[ \t]*(?:APPEARANCES(?: BY)?|COMPARUTIONS|ONT COMPARU|WRITTEN (?:SUBMISSIONS|REPRESENTATIONS)(?: BY)?)[ \t]*:", text[max(cover_end, m.start() - 2500) : m.start()]):
                    inner_label = inner_label if inner_label is not None else m.start()
                    continue
                back_start = m.start()
                break
        if back_start is None:
            back_start = inner_label
    if back_start is not None and not cover_by_rule and cover_start + 150 < back_start <= cover_end:
        # a short decision with no numbered paragraph: the assumed cover length ran over the back sheet
        cover_end = back_start - 1
    if back_start is not None and back_start > cover_end:
        back = (back_start, len(text))
    return Zones((0, header_end), (cover_start, cover_end), back, back[0] if back else len(text))


def zones_from_chunks(text: str, chunk_result) -> Zones:
    """Zones using chunker v2 output: the cover ends where the first set of reasons (or the order) starts."""
    cover_end = None
    for part in chunk_result.parts:
        if part.kind in {"reasons", "order"}:
            cover_end = part.start
            break
    return find_zones(text, cover_end=cover_end)


# ---------------------------------------------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------------------------------------------

_HEADER_LABELS = {
    "date": "header_date",
    "neutral citation": "header_neutral_citation",
    "reference neutre": "header_neutral_citation",
    "file numbers": "header_file_numbers",
    "numero de dossier": "header_file_numbers",
    "numeros de dossier": "header_file_numbers",
    "report": "header_report",
    "recueil": "header_report",
    "case number": "header_case_number",
    "numero de dossier de la cour": "header_case_number",
    "judges": "header_judges",
    "juges": "header_judges",
    "on appeal from": "header_on_appeal_from",
    "en appel de": "header_on_appeal_from",
    "subjects": "header_subjects",
    "sujets": "header_subjects",
    "notes": "header_notes",
    "collection": "header_collection",
    "court (s) database": "header_collection",
    "base de donnees - cour (s)": "header_collection",
    "base de donnees – cour (s)": "header_collection",
}

_ROLE_WORDS = {
    "applicant": "applicant", "applicants": "applicant", "demandeur": "applicant", "demandeurs": "applicant",
    "demanderesse": "applicant", "demanderesses": "applicant", "partie demanderesse": "applicant",
    "requerant": "applicant", "requerants": "applicant", "requerante": "applicant",
    "respondent": "respondent", "respondents": "respondent", "defendeur": "respondent",
    "defendeurs": "respondent", "defenderesse": "respondent", "defenderesses": "respondent",
    "partie defenderesse": "respondent", "intime": "respondent", "intimes": "respondent", "intimee": "respondent",
    "intimees": "respondent",
    "appellant": "appellant", "appellants": "appellant", "appelant": "appellant", "appelants": "appellant",
    "appelante": "appellant", "appelantes": "appellant",
    "plaintiff": "plaintiff", "plaintiffs": "plaintiff",
    "defendant": "defendant", "defendants": "defendant",
    "intervener": "intervener", "interveners": "intervener", "intervenor": "intervener",
    "intervenors": "intervener", "intervenant": "intervener", "intervenants": "intervener",
    "intervenante": "intervener", "intervenantes": "intervener",
    "respondent to the motion": "respondent", "moving party": "applicant", "responding party": "respondent",
    "third party": "third party", "third parties": "third party", "mis en cause": "mis en cause", "mise en cause": "mis en cause",
}  # fmt: skip
# the second half of a minister's title, printed on its own line after a lone "AND" line
_PORTFOLIO_SECOND_HALF = re.compile(
    r"(?:emergency preparedness|protection civile|immigration|de l'immigration|citizenship|citoyennete|refugees|northern (?:affairs|development)|oceans|agri-?food|"
    r"social development|skills development|communities|multiculturalism|labour|government services|climate change|international trade|official languages|housing)\b"
)
_JOINERS = {"v", "c", "- vs -", "vs", "vs.", "- v. -", "and", "et", "- and -", "-and-", "- et -", "-et-", "and between:", "and between", "et entre :", "et entre:", "et entre", "v.", "c.", "- and", "and -"}  # fmt: skip

_DOC_KIND = re.compile(
    r"(?i)^(?P<amended>(?:FURTHER\s+)?(?:AMENDED|CORRECTED|REVISED)\s+|(?:PUBLIC\s+)?)?(?:PUBLIC\s+|CONFIDENTIAL\s+)?(?:SUPPLEMENTARY\s+|SUPPLEMENTAL\s+|ADDITIONAL\s+)?"
    r"(?:REASONS\s+FOR\s+(?:JUDGMENTS?|ORDERS?|DIRECTION|ASSESSMENT(?:\s+OF\s+COSTS)?)(?:\s+AND\s+(?:JUDGMENTS?|ORDERS?))?(?:\s+OF\s+THE\s+COURT)?|"
    r"ASSESSMENT\s+OF\s+COSTS\s*[-–—]\s*REASONS|TAXATION\s+DES\s+D[ÉE]PENS\s*[-–—]\s*MOTIFS|MOTIFS\s+DE\s+(?:LA\s+)?TAXATION(?:\s+DES\s+D[ÉE]PENS)?|"
    r"JUDGMENTS?\s+AND\s+REASONS?(?:\s+FOR\s+JUDGMENT)?|ORDERS?\s+AND\s+REASONS?(?:\s+FOR\s+ORDER)?|JUDGMENT|ORDER|"
    r"REASONS\s+AND\s+(?:JUDGMENT|ORDER)|"
    r"MOTIFS\s+(?:DU\s+JUGEMENT|DE\s+L['’]ORDONNANCE|DE\s+JUGEMENT)(?:\s+ET\s+(?:JUGEMENT|ORDONNANCE))?(?:\s+DE\s+LA\s+COUR)?|"
    r"JUGEMENT\s+ET\s+MOTIFS|ORDONNANCE\s+ET\s+MOTIFS|JUGEMENT|ORDONNANCE|MOTIFS\s+ET\s+(?:JUGEMENT|ORDONNANCE))"
    r"(?P<mod>\s+(?:MODIFI[ÉE]S?|AMENDED|CORRIG[ÉE]S?))?\s*(?:\(.*\))?\s*:?$"
)
_DOC_KIND_NORMAL = [
    (r"judgments? and reasons?|reasons for judgment and judgment|reasons and judgment|jugement et motifs|motifs du jugement et jugement|motifs et jugement", "judgment and reasons"),
    (r"orders? and reasons?|reasons for orders? and orders?|reasons and order|ordonnance et motifs|motifs de l'ordonnance et ordonnance|motifs et ordonnance", "order and reasons"),
    (r"reasons for judgment|motifs du jugement|motifs de jugement", "reasons for judgment"),
    (r"reasons for order|motifs de l'ordonnance", "reasons for order"),
    (r"reasons for assessment|assessment of costs|taxation", "reasons for assessment of costs"),
    (r"reasons for direction", "reasons for direction"),
    (r"judgment|jugement", "judgment"),
    (r"order|ordonnance", "order"),
]  # fmt: skip

_GOVERNMENT = re.compile(
    r"(?i)\b(?:minist(?:er|re|ry)\b|attorney\s+general|procureur\s+g[ée]n[ée]ral|procureure\s+g[ée]n[ée]rale|"
    r"(?:her|his)\s+majesty|sa\s+majest[ée]|the\s+queen\b|the\s+king\b|la\s+reine\b|le\s+roi\b|"
    r"solicitor\s+general|solliciteur\s+g[ée]n[ée]ral|canada\s+revenue\s+agency|agence\s+du\s+revenu|"
    r"canada\s+border\s+services|agence\s+des\s+services\s+frontaliers|commissioner\s+of|"
    r"canada\s+\(|royal\s+canadian\s+mounted\s+police|director\s+of\s+public\s+prosecutions)"
)

_BACK_LABELS = [
    (r"dockets?|court file(?: no\.?| numbers?)?|dossiers?|n[o°]s? du greffe", "back_docket"),
    (r"style of cause|intitule(?: de la cause)?", "back_style_of_cause"),
    (r"place of hearing|lieu de l'audience", "back_place_of_hearing"),
    (r"dates? of hearing|dates? de l'audience", "back_date_of_hearing"),
    (r"dated|date des motifs|date|date du jugement|date de l'ordonnance|date of (?:reasons|judgment|order)", "back_dated"),
    (r"appearances(?: by)?|comparutions|ont comparu|written (?:submissions|representations) (?:made )?by|observations ecrites par", "back_appearances"),
    (r"solicitors (?:of|on the) record|avocats inscrits au dossier|procureurs inscrits au dossier", "back_solicitors"),
    (r"(?:public |amended |further |supplementary )*(?:reasons for (?:judgments?|orders?|assessment(?: of costs)?)(?: and (?:judgments?|orders?))?(?: of the court)?|judgment and reasons|order and reasons|reasons and (?:judgment|order)|judgment|order)(?: by| of)?", "back_reasons_by"),
    (r"motifs (?:du jugement|de l'ordonnance)(?: et (?:jugement|ordonnance))?(?: de la cour)?(?: par)?|jugement et motifs|ordonnance et motifs", "back_reasons_by"),
    (r"concurred in by|y ont souscrit|y a souscrit|concurring reasons by|motifs concourants", "back_concurred_by"),
    (r"dissenting reasons by|dissenting reasons|motifs dissidents(?: par)?", "back_dissent_by"),
    (r"delivered from the bench by|prononces a l'audience par", "back_bench_by"),
    (r"further written submissions|written (?:submissions|representations)(?: of)?|pretentions ecrites supplementaires|observations ecrites", "back_written_submissions"),
    (r"motion (?:in writing )?(?:dealt with|considered) (?:in writing )?(?:at .*)?(?:without(?: the)? appearance of(?: the)? parties)?.*|requete (?:ecrite )?(?:jugee|examinee|traitee) .*", "back_in_writing"),
]  # fmt: skip
_BACK_LABEL_RES = [(re.compile(rf"^(?:{pattern})\s*:?\s*$"), name) for pattern, name in _BACK_LABELS]
_BACK_INLINE_RES = [(re.compile(rf"^(?:{pattern})\s*:\s*(?P<rest>\S.*)$"), name) for pattern, name in _BACK_LABELS]

_SIDE = re.compile(
    r"(?i)^(?:(?:counsel\s+)?for\s+(?:the\s+)?|pour\s+(?:la\s+|le\s+|les\s+|l['’])?|on\s+behalf\s+of\s+(?:the\s+)?)"
    r"(?P<side>[A-Za-zÀ-ÿ0-9 ,./&'’\-]+?)(?:\(S\)|\(e\)s?|\(es\))?\s*(?:\((?P<note>[^()]*)\)|\((?P<open>[^()]*))?\s*[.,;]?$"
)
_SIDE_OWN = re.compile(
    r"(?i)^(?:the\s+|l[ea]s?\s+)?(?P<side>applicants?|respondents?|appellants?|plaintiffs?|defendants?|demandeurs?|demanderesses?|d[ée]fendeurs?|appelante?s?|intim[ée]e?s?)"
    r"\s*\((?:self[-‑ ]represented|on\s+(?:his|her|their)\s+own\s+behalf|for\s+(?:himself|herself|themselves)|non\s+repr[ée]sent[ée]e?s?|pour\s+(?:son|leur)\s+propre\s+compte)\)\s*$"
)
_SELF_REP = re.compile(
    r"(?i)\bon\s+(?:his|her|their|its)\s+own\s+behalf\b(?!,?\s+and\s+on\s+behalf\b)|\bself[-‑ ]represented\b|\brepresenting\s+(?:himself|herself|themselves)\b|\bfor\s+(?:himself|herself|themselves)\b|\bin\s+person\b(?!\s+hearing)|"
    r"\bpour\s+son\s+propre\s+compte\b|\bse\s+repr[ée]sent(?:e|ant)\s+(?:lui|elle|eux)[- ]m[êe]mes?\b|\bnon\s+repr[ée]sent[ée]e?s?\b|"
    r"\bunrepresented\b|\bagissant\s+pour\s+(?:son|leur)\s+propre\s+compte\b|\ben\s+son\s+propre\s+nom\b"
)
_VIDEO = re.compile(r"(?i)video\s?-?\s?conf|vid[ée]oconf|\bzoom\b|\bteleconf|t[ée]l[ée]conf|by\s+telephone|virtual(?:ly)?\b")
_TRANSLATION = re.compile(
    r"(?i)certified\s+true\s+translation|traduction\s+certifi[ée]e\s+conforme|\[traduction\s+fran[çc]aise(?:\s+certifi[ée]e)?[^\]]*\]|"
    r"\[english\s+translation\]|\[traduction\s+fran[çc]aise\]"
)


# RPD / RAD cover form. Patterns run on lower-case text without accents; "\\w" stands where an accent may be damaged.
_TRIB_WHOLE = re.compile(
    r"^(?:(?P<panel>(?:panel|tribunal|coram|commissaires?|panel tribunal|coram coram|membre\(?s?\)? du tribunal))"
    r"|(?P<stop>reasons for decision|motifs de (?:la )?d\wcision|reasons and decision|motifs et d\wcision|decision and reasons|introduction|overview|apercu|allegations)"
    r"|(?P<skip>immigration and|refugee board(?: of canada)?|immigration and refugee(?: board(?: of canada)?)?|board of canada|refugee (?:protection|appeal) division"
    r"|commission de l'immigration(?: et du statut de r\wfugi\w(?: du canada)?)?|et du statut de r\wfugi\w(?: du canada)?|section d(?:e la protection|'appel) des r\wfugi\ws"
    r"|and reasons|et des motifs|de novo|\d{1,3}))\s*:?\s*$"
)
_TRIB_LABEL = re.compile(
    r"(?P<client>client id no\.?(?:\s*/\s*n\W{0,2}o?\W?\s*id client)?|n\W{0,2}o?\W?\s*id client)"
    r"|(?P<file>^file (?:number|no\.?)|(?:r[pa]d|s[pa]r) file(?: no\.?| number)?(?:\s*/\s*(?:n\W{0,2}o?\W?\s*)?(?:de )?dossier(?: de la)?\s+s[pa]r)?|n\W{0,2}o?\W?\s*(?:de )?dossier(?: de la)? s[pa]r|dossier de la s[pa]r|file no\.?\s*/\s*n\W{0,2}\s*(?:de )?dossier)"
    r"|(?P<private>private proceeding|huis clos|in private|public proceeding|in public|audience publique)"
    r"|(?P<kind>reasons and decision|motifs et d\wcision)"
    r"|(?P<claimant_counsel>counsel for the (?:claimant|person)(?:\(?s?\)?|\|s|\{\|s\})(?: ?who(?: (?:is ?\(are\)|is ?[/|] ?are|\{is\|are\}|is|are)(?:\s?the subject of the appeal)?)?)?|counsel for the respondent\(?s?\)?$|claimant'?s'? counsel|for the claimant\(?s?\)?|pour les? ?\(?s?\)? demandeur\S*(?: ?\(s\))?|appell?ant'?s'? counsel|for the applicant\(?s?\)?|counsel for the protected persons?|counsel for the appellant\(?s?\)?|conseil\(?s?\)? (?:de l'|des |du |de la )appelante?\(?s?\)?|protected persons?$"
    r"|conseil\(?s?\)?\s+(?:du|de la|des|du\s*/\s*de la\s*/\s*des|du \(de la/des\)|\(de la/des\)|du \(de la\)|de la/du)?\s*(?:demandeur\S*(?: d'asile)?|personne\(?s?\)? en cause)|conseil\(?s?\)? (?:du \(de la/des\)|\(de la/des\)|du\s*/\s*de la\s*/\s*des|de la \(des\))$|personnes? protegee\(?s?\)?$|^counsel for the(?! minister))"
    r"|(?P<minister_counsel>counsel for the minister|minister'?s counsel|conseil\(?s?\)? (?:du|de la|du \(de la\)|de la/du|du/de la) ministre)"
    r"|(?P<officer>tribunal officer|refugee protection officer|agent\(?e?\)? (?:du|de|des) tribuna\w+|agent\(?e?\)? de (?:la )?protection des r\wfugi\ws)"
    r"|(?P<representative>designated representative\(?s?\)?|^designated(?= |$)|^representative\(s\)|d\wsign\w\(e\)\(s\)$|repr\wsentant\(e\)\(s\)$|repr\wsentant\(?e?\)?\(?s?\)? d\wsign\w\(?e?\)?\(?s?\)?|representative\(s\) d\wsign\w\(e\)\(s\))"
    r"|(?P<hearing_date>date ?\(?s?\)? of hearing|date ?\(?s?\)? de l'audience)"
    r"|(?P<hearing_place>place of hearing|lieu de l'audience|appeal considered(?:\s*/\s*heard)? at|appel instruit(?:\s*/\s*entendu)? \w(?![a-z]))"
    r"|(?P<decision_date>date of (?:the )?decision|date de la d\wcision|decision and reasons issued)"
    r"|(?P<applicant>^applicant$|^demandeur\(e\)$)"
    r"|(?P<claimant>^appell?ante?\(?e?\)?\(?s?\)?$|claimant ?\(?s?\)?|respondent\(?s?\)?|personne\(?s?\)? protegee\(?s?\)?|demandeur ?\(s\)|demandeure?\(?e?\)?\(?s?\)? d'asile|demandeur\(e?s?\)|persons? who (?:is|are) the subject of the appeal|person\(s\) who is\(are\)(?: the subject of the appeal)?|the subject of the appeal|personne\(?s?\)? en cause)"
)
_TRIB_PANEL_INLINE = re.compile(r"^(?:panel|coram)\s+(?P<v>\S.*?)\s+(?:tribunal|coram)$")
_TRIB_BARE_FILE = re.compile(r"^(?:[A-Z]{1,2}[A-Z0-9]\d?-\d{4,6}[\s/,;]*)+$")
_TRIB_OLD = re.compile(
    r"^(?:HELD (?:AT|IN):\s*(?P<held>\S.*)|(?P<claimantline>\S.*?)\s*[-–]\s*Claimants?|DATE:\s*(?P<date>\S.*)|BEFORE:\s*(?P<before>\S.*?)(?:\s*[-–]\s*(?:Presiding )?Member)?"
    r"|(?P<minister>\S.*?)\s*[-–]\s*Minister['’]s Counsel|(?P<counsel>\S.*?)\s*[-–]\s*Counsel)$"
)
_TRIB_PROCEEDING = [
    (r"cease refugee protection|perte de l'asile|perte d'asile|cessation", "cessation"),
    (r"vacate|annulation", "vacation"),
    (r"abandon\w*|desistement", "abandonment"),
    (r"re-?open\w*|reouverture", "reopening"),
    (r"re-?instate\w*|retablissement", "reinstatement"),
]
_RAD_OUTCOME = [
    (re.compile(r"appeals? (?:is|are) (?:therefore |hereby |thus )?dismissed|dismiss(?:es|ed)? th(?:e|is|ese) appeals?|confirms? the (?:decision|determination) of the (?:rpd|refugee protection division)|rejette l'appel|l'appel est rejete|appeal is rejected|appeals? (?:is|are) (?:therefore |hereby |thus )?denied|appeals? of [^.;]{3,90}? (?:is|are) (?:therefore |hereby |thus )?(?:dismissed|rejected|denied)|dismiss(?:es|ed|ing)? (?:her|his|their) appeals?|dismiss(?:es|ed|ing)? the appeals? of|appeals? (?:therefore |accordingly |thus )?(?:fails?\b|cannot succeed|does not succeed)"), "dismissed"),
    (re.compile(r"appeals? (?:is|are) (?:therefore |hereby |thus )?(?:allowed|granted)|appeals? of [^.;]{3,90}? (?:is|are) (?:therefore |hereby |thus )?(?:allowed|granted)|(?:allow(?:s|ed|ing)?|grant(?:s|ed|ing)?) (?:th(?:e|is|ese)|her|his|their) appeals?|sets? aside the (?:decision|determination)|(?:decision|determination)(?: of the rpd)? is (?:hereby |therefore )?set aside|substitut(?:es?|ed) (?:its|my|the following|our|the) (?:own )?(?:determination|decision)|refers? the (?:matter|case|claims?) (?:back )?to the (?:rpd|refugee protection division)|accueille l'appel|l'appel est accueilli|appeals? (?:therefore |accordingly |thus )?succeeds?\b"), "allowed"),
]
_RPD_OUTCOME = [
    (re.compile(r"(?:not|failed to|fail to|n'a pas|n'ont pas) (?:established?|satisf\w+|demonstrated?|shown?|met|proven?|prove|discharged?|etabli|demontre)[^.]{0,160}?(?:convention refugees?|persons? in need of protection|refugie)|(?:is|are) not (?:a )?\s*convention refugees?|(?:neither|none) of (?:the|these) (?:claimants|applicants)(?: herein)? (?:is|are) (?:a )?\s*convention refugees?|neither claimant is (?:a )?\s*convention refugees?|(?:am|is|are) (?:therefore |hereby )?(?:rejecting|dismissing|denying) (?:the|this|their|these|those|his|her|all \w+) (?:refugee )?(?:protection )?claims?\b|(?:is|are) neither (?:a )?\s*convention refugees?|not (?:to be )?(?:a )?\s*convention refugees?\s* (?:n?or|and not)|rejects? (?:the|this|their|these|those|his|her|all \w+) (?:refugee )?(?:protection )?claims?\b|claims? (?:for refugee protection )?(?:is|are) (?:therefore |hereby |accordingly )?(?:rejected|denied|dismissed)|(?:refugee )?(?:protection )?claims? (?:for refugee protection )?of [^.;\n]{1,80}? (?:is|are) (?:therefore |hereby |accordingly )?(?:rejected|denied|dismissed)|(?:is|are) not (?:a )?refugees? (?:n?or|and not) (?:a )?persons? in need of|n'(?:a|ont) pas (?:la )?qualite de refugie|rejette (?:la|les) demandes?|claims? (?:is|are|has been|have been) (?:declared )?abandoned|application (?:to cease|to vacate)[^.]{0,80}? is (?:allowed|granted)"), "negative"),
    (re.compile(r"(?:is|are) (?:a )?\s*convention refugees?|(?:is|are) (?:a )?\s*persons? in need of protection|(?:accepts?|allows?) (?:the|this|their|these|those|his|her|all \w+) (?:refugee )?(?:protection )?claims?\b(?: for refugee protection)?|claims? (?:for refugee protection )?(?:is|are) (?:therefore |hereby |accordingly )?(?:accepted|allowed|granted)|(?:refugee )?(?:protection )?claims? (?:for refugee protection )?of [^.;\n]{1,80}? (?:is|are) (?:therefore |hereby |accordingly )?(?:accepted|allowed|granted)|(?:a|ont) (?:la )?qualite de refugie|accueille (?:la|les) demandes?"), "positive"),
]
# a result phrase that is a request, a duty or a quoted rule, not this decision's result: "asks the RAD to set
# aside the determination", "the RAD must substitute its own decision", "the appeal should be allowed"
_TRIB_MODAL_BEFORE = re.compile(r"(?:\b(?:must|should|may|might|can|could|would|shall|to|either|doit|peut|devrait)(?: \w+){0,2} ?|\([a-d]\) ?| or |, )$")
_TRIB_DECIDED_TO = re.compile(r"\b(?:decid\w+|conclud\w+|determin\w+|ha(?:s|ve)|going|choos\w+|chose|discretion[^.]{0,60}) to(?: \w+){0,2} ?$")
_TRIB_REQUEST_IN_SENTENCE = re.compile(r"\b(?:asks?|asking|asked|requests?|requesting|requested|seeks?|seeking|sought|submits?|submitted|argues?|argued|wants?|urges?|may|must|should|could|whether|provides that|alleg\w+|contend\w*|claiming|claim(?:s|ed)? (?:that|to be)|stat(?:es|ed|ing) that|maintain\w*|basis for|establish(?:ed|es|ing)? that|to show|unlikely|unable|everyone|anyone|any person|ground that|allows the rad|first decision|previous decision|earlier decision|demandent?|soutien\w+)\b[^.;]*$")
_TRIB_PARTIAL = re.compile(r"(?:allow\w*|dismiss\w*|sets? aside|accueill\w+|rejet\w+)[^.\n]{0,80}?\b(?:in part|en partie)\b|\bsplit decision\b|appeals? (?:is|are) (?:allowed|dismissed) (?:regarding|with respect to|for|as regards) the"
    # "I allow the appeal with respect to the Appellants ... I deny the appeal with respect to ..."
    r"|\b(?:allow(?:s|ed)?|den(?:y|ies|ied)|dismiss(?:es|ed)?|reject(?:s|ed)?) the appeals? (?:with respect to|regarding|as regards|in respect of)\b"
    r"|\bappeals? (?:is|are) (?:allowed|dismissed|denied|rejected) (?:with respect to|regarding|as regards|in respect of)\b"
)
_TRIB_APPLICATION_RESULT = re.compile(
    r"applications?(?: to re-?open[^.\n]{0,80}?| for re-?opening[^.\n]{0,80}?)? (?:is|are|must be) (?:therefore |hereby |accordingly )?(?:(?P<neg>denied|dismissed|rejected|refused)|(?P<pos>allowed|granted))"
    r"|(?:(?P<neg2>den(?:y|ies)|dismiss(?:es)?|rejects?|refuses?)|(?P<pos2>allows?|grants?)) (?:the|this|their|his|her) application"
)
_TRIB_KEYWORD_LINE = re.compile(r"(?m)^[^\n]*?/ ?(NEGATIVE|POSITIVE|NÉGATIF|POSITIF|NÉGATIVE|POSITIVE) ?/[^\n]*$")
# the reasons open with their own result: "[1] I dismiss this appeal.", "These are the reasons I reject the refugee claim of"
_TRIB_OPENING = re.compile(
    r"\b(?:i|we|the panel|the rad|the rpd|the tribunal|the board|the refugee appeal division|the refugee protection division) (?:therefore |hereby |thus )?"
    r"(?:(?P<neg>reject|dismiss)|(?P<pos>allow|accept))(?:s|es|ed)? (?:the|this|his|her|their|these) (?:refugee )?(?:protection )?(?:claim|appeal)s?\b"
)
_TRIB_KEYWORD_WORD = re.compile(r"^(?:(?P<neg>N[A-ZÉ]{1,3}GATI[VF]E?)|(?P<pos>POSITI[VF]E?))$")
# words before a result phrase that make it no result: "I do not accept the claim that...", "whether she is a Convention refugee"
_TRIB_NOT_A_RESULT = re.compile(r"(?:\bnot|n't|\bcannot|\bunable to|\bnever|\bnor|\bneither|\bnone|\bwhether|\bif|\bne|\bpas)(?: (?:the |a )?\w+){0,3} ?$")
_TRIB_SIGNED = re.compile(r"(?im)^\(?(?:signed|sign\w)\)?[ \t]*\n[ \t]*[\"“«]?[ \t]*(?P<v>[A-ZÀ-Ý][^\"”»\n]{2,60}?)[ \t]*[\"”»]?[ \t]*$")
_TRIB_FILE = re.compile(r"\b[A-Z]{1,2}[A-Z0-9]\d?-\d{4,6}\b")
_TRIB_FILE_LOOSE = re.compile(r"\b((?=[A-Z0-9]*\d)[A-Z]{1,2}[A-Z0-9]\d?|[A-Z]{1,2}[A-Z0-9]\d?(?=\s?-))(?:\s?-\s?|\s)(\d{4,6})\b((?:\s*/\s*\d{1,6}\b(?!-))*)")
_TRIB_NONE = re.compile(r"(?i)^\W*(?:not attending|not present|absente?|no appearance|did not (?:participate|appear)|n\s?/\s?a|nil|none|s\s?[/.]\s?o\.?|aucune?|no one|personne|not applicable|sans objet|no counsel(?: identified| of record| present)?|none identified|no representative|unrepresented|self[- ]represented)\W*$")
_TRIB_QUALIFIER = re.compile(r"(?i)^\(?(?:barristers?\b.*|solicitors?\b.*|application\b.*|redetermination\b.*|avocate?s?|counsel|lawyer|filing of documents|deposit of documents|documents only|by documents|in writing|original decision.*|written submissions?|by written submissions?|immigration consultant|consultante? en immigration|student[- ]at[- ]law|[^)]{0,60}\))\.?$")
_TRIB_PERSON = re.compile(r"^(?:Me |Mr\.? |Ms\.? |Mrs\.? |Mme |M\. )?[A-ZÀ-Ý][\w.'’‑-]*(?:[ ,]+(?:[A-ZÀ-Ý][\w.'’‑-]*|de|van|der|la|le|du|di|el|al|bin|von|[a-z]{1,3})){1,6},?(?: (?:Presiding )?Member| commissaire)?$")
_TRIB_COUNTRY = re.compile(
    r"(?:citizens?|nationals?|citoyen(?:ne)?s?|ressortissant(?:e)?s?) (?:of|from|du|de la|des|de l['’]|d['’]|de)\s?(?:both )?(?P<c>(?:the |la |le |les )?[A-ZÉ][\w.'’-]+(?:[ -](?:of|and|the|du|de|et|d['’][A-ZÉ][\w-]+|[A-ZÉ][\w.'’-]+)){0,5})"
)
_COUNTRIES = frozenset(
    "afghanistan|albania|algeria|andorra|angola|antigua and barbuda|argentina|armenia|australia|austria|azerbaijan|bahamas|bahrain|bangladesh|barbados|belarus|belgium|belize|benin|bhutan|bolivia|bosnia and herzegovina|bosnia-herzegovina|botswana|brazil|brunei|bulgaria|burkina faso|burma|burundi|cambodia|cameroon|cameroun|canada|cape verde|central african republic|chad|chile|china|colombia|comoros|congo|costa rica|cote d'ivoire|croatia|cuba|cyprus|czech republic|czechia|czechoslovakia|denmark|djibouti|dominica|dominican republic|east timor|ecuador|egypt|el salvador|equatorial guinea|eritrea|estonia|eswatini|ethiopia|fiji|finland|france|gabon|gambia|georgia|germany|ghana|greece|grenada|guatemala|guinea|guinea-bissau|guyana|haiti|honduras|hong kong|hungary|iceland|india|indonesia|iran|iraq|ireland|israel|italy|ivory coast|jamaica|japan|jordan|kazakhstan|kenya|kiribati|korea|kosovo|kuwait|kyrgyzstan|laos|latvia|lebanon|lesotho|liberia|libya|liechtenstein|lithuania|luxembourg|macedonia|madagascar|malawi|malaysia|maldives|mali|malta|mauritania|mauritius|mexico|moldova|monaco|mongolia|montenegro|morocco|mozambique|myanmar|namibia|nepal|netherlands|new zealand|nicaragua|niger|nigeria|north korea|north macedonia|norway|oman|pakistan|palestine|panama|papua new guinea|paraguay|peru|philippines|poland|portugal|qatar|romania|russia|russian federation|rwanda|saint kitts and nevis|saint lucia|saint vincent|saint vincent and the grenadines|samoa|san marino|sao tome and principe|saudi arabia|senegal|serbia|serbia and montenegro|seychelles|sierra leone|singapore|slovak republic|slovakia|slovenia|solomon islands|somalia|south africa|south korea|south sudan|spain|sri lanka|st. kitts and nevis|st. lucia|st. vincent|st. vincent and the grenadines|sudan|suriname|swaziland|sweden|switzerland|syria|taiwan|tajikistan|tanzania|thailand|togo|tonga|trinidad|trinidad and tobago|tunisia|turkey|turkiye|turkmenistan|uganda|ukraine|united arab emirates|united kingdom|united states|united states of america|uruguay|uzbekistan|vanuatu|venezuela|viet nam|vietnam|yemen|yugoslavia|zaire|zambia|zimbabwe".split("|")
)
_COUNTRY_FORM = re.compile(
    r"^(?:the )?(?:(?:people's |democratic |islamic |federal |federative |socialist |arab |united |bolivarian |co-operative |cooperative |hashemite |democratic socialist |democratic people's |federal democratic )*"
    r"(?:republic|kingdom|state|commonwealth|sultanate|union|emirate|principality) of (?:the )?)?"
)


_NATIONALITY = {
    "chinese": "China", "nigerian": "Nigeria", "indian": "India", "haitian": "Haiti", "hungarian": "Hungary", "pakistani": "Pakistan",
    "colombian": "Colombia", "mexican": "Mexico", "iranian": "Iran", "turkish": "Turkey", "somali": "Somalia", "eritrean": "Eritrea",
    "ethiopian": "Ethiopia", "sri lankan": "Sri Lanka", "bangladeshi": "Bangladesh", "afghan": "Afghanistan", "syrian": "Syria",
    "iraqi": "Iraq", "egyptian": "Egypt", "lebanese": "Lebanon", "ukrainian": "Ukraine", "russian": "Russia", "albanian": "Albania",
    "croatian": "Croatia", "slovak": "Slovakia", "czech": "Czech Republic", "romanian": "Romania", "jamaican": "Jamaica", "cuban": "Cuba",
    "venezuelan": "Venezuela", "ghanaian": "Ghana", "kenyan": "Kenya", "ugandan": "Uganda", "rwandan": "Rwanda", "burundian": "Burundi",
    "cameroonian": "Cameroon", "congolese": "Congo", "zimbabwean": "Zimbabwe", "nepali": "Nepal", "nepalese": "Nepal", "vietnamese": "Vietnam",
    "filipino": "Philippines", "brazilian": "Brazil", "peruvian": "Peru", "honduran": "Honduras", "salvadoran": "El Salvador", "guatemalan": "Guatemala",
}
_TRIB_NATIONALITY = re.compile(
    r"\b(?:[Aa]ppellants?|[Cc]laimants?)\b,? (?:(?:is|are|was|were) )?(?:both |all |each )?(?:an? )?(?P<n>" + "|".join(sorted(_NATIONALITY, key=len, reverse=True)).replace(" ", r"\s") + r")(?i:\s(?:nationals?|citizens?))\b",
    re.I,
)


# "(the appellants) are minor children and US citizens": the United States named by its adjective
_TRIB_US_CITIZEN = re.compile(r"\b(?:[Aa]ppellants?|[Cc]laimants?)\)?,? (?:is|are|was|were) (?:both |all |each )?(?:an? )?(?:minor child(?:ren)? and )?(?P<n>US|U\.S\.|American|United States) (?:citizens?|nationals?)\b")
_OTHER_NATIONALITY = re.compile(r"\b(?:" + "|".join(k.title().replace(" ", r"\s") for k in sorted(_NATIONALITY, key=len, reverse=True)) + r")\b")


def known_country(value: str) -> str | None:
    """The longest leading part of `value` that is a country's name ('the Republic of Senegal', 'Sri Lanka'), or
    None. 'Sri Lanka of Tamil' gives 'Sri Lanka'; 'Tibet' gives None."""
    words = value.split()
    for n in range(len(words), 0, -1):
        candidate = " ".join(words[:n]).strip(" ,.;")
        if _is_country(candidate):
            return candidate
        parts = re.split(r"\s+(?:and|et)\s+(?:(?:of|de|du)\s+|d['’])?", candidate)
        if len(parts) == 2 and all(_is_country(part) for part in parts):
            return candidate  # two citizenships: "Brazil and the United States"
    return None


def _is_country(candidate: str) -> bool:
    folded = _fold(candidate).replace("’", "'").replace("peoples' ", "people's ").replace("peoples ", "people's ").strip(" ,.;")
    folded = re.sub(r"\bst\.(?=\S)", "st. ", folded)
    for form in (folded, folded.replace("-", " ")):
        bare = _COUNTRY_FORM.sub("", form, count=1).strip()
        if bare in _COUNTRIES or bare.replace(".", "") in _COUNTRY_SHORT:
            return True
    return False


_COUNTRY_SHORT = frozenset({"usa", "us", "uk", "uae", "drc", "prc"})
_COUNTRY_SAME = {
    "slovak republic": "slovakia", "czechia": "czech republic", "burma": "myanmar", "ivory coast": "cote d'ivoire", "viet nam": "vietnam",
    "usa": "united states", "us": "united states", "united states of america": "united states", "uk": "united kingdom", "uae": "united arab emirates",
    "drc": "congo", "zaire": "congo", "prc": "china", "russian federation": "russia", "turkiye": "turkey", "swaziland": "eswatini", "cameroun": "cameroon",
    "south korea": "korea", "north macedonia": "macedonia", "saint vincent and the grenadines": "saint vincent", "st. vincent": "saint vincent",
    "st. vincent and the grenadines": "saint vincent", "st. lucia": "saint lucia", "st. kitts and nevis": "saint kitts and nevis", "trinidad": "trinidad and tobago",
    "bosnia-herzegovina": "bosnia and herzegovina", "serbia and montenegro": "serbia", "yugoslavia": "serbia",
}


def _country_key(name: str) -> str:
    """One key for the forms of a country's name: 'the Slovak Republic' and 'SLOVAKIA' give 'slovakia'."""
    folded = _fold(name).replace("’", "'").strip(" ,.;")
    bare = _COUNTRY_FORM.sub("", folded, count=1).strip()
    bare = bare.replace(".", "") if bare.replace(".", "") in _COUNTRY_SHORT else bare
    return _COUNTRY_SAME.get(bare, bare)


_FILE_CLASS = {
    "IMM": "immigration and refugee",
    "T": "Federal Court general file",
    "A": "appeal",
    "DES": "designated proceeding",
    "ITA": "income tax certificate",
    "GST": "goods and services tax",
    "CONF": "confidential file",
    "P": "Parliament of Canada Act",
}
_CERT_NO = re.compile(
    r"(?s)\b(?:no|aucune)\b[^.\n]{0,160}?\b(?:certif\w+|question\s+(?:grave\s+)?de\s+portee\s+generale|question\s+of\s+general\s+importance)"
    r"|n['’]est\s+certifiee|(?:is|are)\s+not\s+certified|not\s+be\s+certified|declin\w+\s+to\s+certify|pas\s+lieu\s+de\s+certifier"
    r"|none\s+(?:is|are|was|were)\s+(?:certified|stated)|does\s+not\s+raise\s+a\s+(?:serious\s+)?question\s+of\s+general\s+importance"
    r"|(?:neither\s+party|the\s+parties\s+(?:did|do|have)\s+not)\s+propose[^.\n]{0,80}?(?:question|certif\w+)[^.\n]{0,120}?(?:none|no)\b[^.\n]{0,60}",
    re.I,
)
_CERT_YES = re.compile(
    r"(?s)following\s+(?:serious\s+)?questions?\b[^.\n]{0,120}?\b(?:is|are)\s+(?:hereby\s+)?certified"
    r"|questions?\s+(?:suivantes?\s+)?(?:est|sont)\s+certifiees?"
    r"|(?<!that )\b(?:I|the\s+court)\s+(?:hereby\s+)?(?:will\s+)?certif(?:y|ies)\s+the\s+following"
    r"|certifie\s+(?:la|les)\s+questions?\s+suivantes?",
    re.I,
)


def _country_parts(value: str) -> set[str]:
    """The countries in a stored value that may name two: "Somalia and of Djibouti" -> somalia, djibouti."""
    return {_country_key(part) for part in re.split(r"\s+(?:and|et)\s+(?:(?:of|de|du)\s+|d['’])?", value)}


class _Reader:
    def __init__(self, text: str, court: str, zones: Zones):
        self.text = text
        self.court = court
        self.zones = zones
        self.facts: list[Fact] = []
        self.flags: list[str] = []
        self._seq: dict[str, int] = {}

    def add(self, name: str, value: str, start: int | None, end: int | None, rule: str, **attrs: str) -> Fact:
        if name == "party":
            # "(Defendant by Counterclaim) APOTEX INC." and "A. C. Rogers (Defendant)." : the bracket is a role, not the name
            value = _PARTY_ROLE_BRACKET_END.sub("", _PARTY_ROLE_BRACKET_START.sub("", value)).strip(" ,") or value
        seq = self._seq.get(name, 0)
        self._seq[name] = seq + 1
        fact = Fact(name, value, start, end, rule, seq, {k: v for k, v in attrs.items() if v})
        self.facts.append(fact)
        return fact

    def has(self, name: str) -> bool:
        return name in self._seq

    # -- RPD and RAD cover form --------------------------------------------------------------------------------

    def tribunal(self) -> None:
        """The Board's cover form: a list of labels, each printed in English and in French, with the value under,
        between or beside them. A value belongs to the last label printed before it."""
        lo, hi = self.zones.cover
        lines = _lines(self.text, lo, hi)
        field: str | None = None
        claimants = 0
        split_counsel = False
        seen: set[str] = set()
        form_end = hi
        for line in lines:
            form_end = line.start
            if len(line.text) > 220 and field != "claimant":
                break  # a paragraph: the form is over
            folded = _same_length_fold(line.text).replace("’", "'")
            whole = _TRIB_WHOLE.match(folded)
            if whole and whole.lastgroup == "skip":
                continue
            if whole and whole.lastgroup == "stop":
                if "decision_date" in seen:
                    break
                continue
            inline_panel = _TRIB_PANEL_INLINE.match(folded)
            if inline_panel:
                self._tribunal_value("panel", line.text[inline_panel.start("v") : inline_panel.end("v")], line.start + inline_panel.start("v"))
                field = "panel"
                continue
            if "file" not in seen and (not self.has("docket") or field == "barefile"):
                bare = _TRIB_BARE_FILE.match(line.text.upper().replace("‑", "-"))
                if bare:
                    self._tribunal_value("file", line.text, line.start)
                    field = "barefile"
                    continue
            old = _TRIB_OLD.match(line.text)
            if old:
                self._tribunal_old(old, line)
                claimants += old.lastgroup == "claimantline"
                field = None
                continue
            if field == "claimant_counsel" and re.fullmatch(r"(?:who )?(?:is ?\(are\) |is |are )?(?:of )?the subject of the appeal", folded.strip()):
                continue  # the counsel label ran on to a second line
            spans = [(0, len(folded), whole.lastgroup)] if whole else [(m.start(), m.end(), m.lastgroup) for m in _TRIB_LABEL.finditer(folded)]
            if split_counsel:
                spans = [(a, b, "claimant_counsel" if name == "claimant" else name) for a, b, name in spans]
            split_counsel = bool(spans) and any(name == "claimant_counsel" and folded[a:b] in {"counsel for the", "counsel for"} for a, b, name in spans)
            pieces: list[tuple[str | None, int, int]] = []  # (field, start, end) of each run of value text
            pos = 0
            for start, end, name in spans:
                if start > pos:
                    pieces.append((field, pos, start))
                field = name
                seen.add(name)
                if name == "private" and not self.has("private_proceeding"):
                    self.add("private_proceeding", "no" if "public" in folded[start:end] else "yes", line.start + start, line.start + end, "tribunal:cover-form")
                elif name == "kind" and not self.has("document_kind"):
                    self.add("document_kind", "reasons and decision", line.start + start, line.start + end, "tribunal:cover-form", as_printed=line.text[start:end])
                pos = end
            if pos < len(folded):
                pieces.append((field, pos, len(folded)))
            for name, start, end in pieces:
                raw = line.text[start:end]
                lead = len(raw) - len(raw.lstrip(" :/-–?"))
                value = raw.strip(" :/-–?")
                if not value or name is None or name in {"applicant", "barefile", "client"}:
                    continue
                if name == "claimant":
                    if not re.match(r"(?i)^\(?\s*(?:a\.?k\.?a|alias|also|and\b|et\b|of the appeal|de l'appel)", value):
                        claimants += 1
                    continue
                if name == "claimant_counsel" and re.fullmatch(r"(?i)(?:of )?the subject of the appeal", value):
                    continue  # the label ran on to a second line
                self._tribunal_value(name, value, line.start + start + lead)
        if "claimant_counsel" in seen and not self.has("claimant_represented"):
            self.flags.append("counsel:label-without-name")  # the form has the counsel label and nothing was read under it
        # Each claimant has a file number of their own, so the file numbers give the count; the name lines of the
        # form are the second source (several names often share one line, so fewer lines is not a conflict).
        files = len(set(self.values_of("docket")))
        if 0 < files <= 25:
            self.add("claimant_count", str(files), None, None, "derived:file-numbers", name_lines=str(claimants))
            if claimants > files:
                self.flags.append("claimant-count:more-name-lines-than-file-numbers")
        cover_text = _fold(self.text[lo:form_end]) if form_end > lo + 200 else _fold(self.text[lo:hi][:3000])
        for pattern, value in _TRIB_PROCEEDING:
            m = re.search(pattern, cover_text)
            if m:
                self.add("proceeding_type", value, None, None, "derived:cover-words", words=m.group(0))
                break
        else:
            opening = _fold(self.text[form_end : form_end + 1500]) if self.court == "RPD" else ""
            asked = re.search(r"(?:application|asks?|applies|applied|request\w*|demande)[^.]{0,200}?\b(?:to (?P<v>vacate)|(?P<v2>annul)er|to (?P<c>cease)|(?:constat\w* )?(?P<c2>la perte) de l'asile)", opening)
            reopen = re.search(r"(?:application|applied|applies|asks?|asked|request\w*|demande)[^.]{0,160}?\b(?:re-?open|reouverture|rouvrir)", _fold(self.text[form_end : form_end + 2500]))
            if asked:
                self.add("proceeding_type", "vacation" if asked.group("v") or asked.group("v2") else "cessation", None, None, "derived:opening-words", words=asked.group(0)[-60:])
            elif reopen and _TRIB_APPLICATION_RESULT.search(_fold(self.text[form_end:])):
                # an application to reopen recites the earlier decision; its own result is that of the application.
                # Only when the reasons also decide an application: a reopened appeal decided on its merits is an appeal.
                self.add("proceeding_type", "reopening", None, None, "derived:opening-words", words=reopen.group(0)[-60:])
            else:
                self.add("proceeding_type", "appeal" if self.court == "RAD" else "refugee claim", None, None, "derived:default")
        if not self.has("panel_member"):
            # Some Vancouver forms leave the Panel line empty; the member's name is under "(signed)" at the end.
            signed = list(_TRIB_SIGNED.finditer(self.text, hi))
            if signed:
                m = signed[-1]
                before = len(self.facts)
                self._tribunal_value("panel", m.group("v").strip(), m.start("v"))
                for f in self.facts[before:]:
                    f.rule = "tribunal:signature"
        self._tribunal_body(min(form_end, hi))

    def _tribunal_old(self, m: re.Match, line: _Line) -> None:
        """The "Record of a Decision" sheet: HELD AT: / DATE: / BEFORE: X - Member / name - Counsel."""
        kind = m.lastgroup
        value = m.group(kind)
        at = line.start + m.start(kind)
        if kind == "held":
            self._tribunal_value("hearing_place", value, at)
        elif kind == "date":
            self._tribunal_value("decision_date", value, at)
        elif kind == "before":
            self._tribunal_value("panel", value, at)
        elif kind == "counsel":
            self._tribunal_value("claimant_counsel", value, at)
        elif kind == "minister":
            self._tribunal_value("minister_counsel", value, at)

    def _tribunal_value(self, name: str, value: str, at: int) -> None:
        end = at + len(value)
        rule = "tribunal:cover-form"
        absent = bool(_TRIB_NONE.match(value))
        if name == "file":
            upper = value.upper().replace("‑", "-")
            for m in _TRIB_FILE_LOOSE.finditer(upper):
                number = f"{m.group(1)}-{m.group(2)}"  # "TB7- 04203", "MB8 20045": a stray space inside the number
                if number not in self.values_of("docket"):
                    self.add("docket", number, at + m.start(), at + m.start() + len(m.group(0)) - len(m.group(3) or ""), rule)
                pos = m.start(3) if m.group(3) else -1
                for extra in re.finditer(r"/\s*(\d{1,6})", m.group(3) or ""):
                    # "TB7-12345/46/47": the later numbers repeat the first with their last digits changed
                    digits = extra.group(1)
                    if len(digits) <= len(m.group(2)):
                        more = f"{m.group(1)}-{m.group(2)[: len(m.group(2)) - len(digits)]}{digits}"
                        if more not in self.values_of("docket"):
                            self.add("docket", more, at + pos + extra.start(1), at + pos + extra.end(1), rule + ">short-form")
        elif name in {"hearing_date", "decision_date"}:
            for iso, start, stop in find_dates(value):
                if name == "decision_date" and self.has("decision_date"):
                    break
                self.add(name, iso, at + start, at + stop, rule)
        elif name == "hearing_place":
            if absent or self.has("hearing_place"):
                return
            place = re.sub(r"(?i)\s*fait par vid\woconf\wrence \w$|^(?:videoconferenc\w+ held in|heard by videoconference in)\s*", "", _clean(value)).strip()
            self.add("hearing_place", place or _clean(value), at, end, rule)
            if _VIDEO.search(value):
                self.add("hearing_mode", "remote", at, end, rule)
        elif name == "panel":
            person = _TRIB_PERSON.match(value) or re.match(r"^[A-ZÀ-Ý][\w'’-]{2,}$", value)
            if person and not absent and not _TRIB_QUALIFIER.match(value) and not re.search(r"(?i)\bsigned\b|\bsign[ée]e?\b|\boriginal\b", value):
                clean = _clean(re.sub(r"^(?:Me|Mr\.?|Ms\.?|Mrs\.?|Mme|M\.(?! [A-Z]\.)(?= \S+ \S))\s+", "", value)).rstrip(",")  # "M. Pettinella" keeps its initial; "M. Jean Roy" is Monsieur
                clean = re.sub(r",?\s*(?:presiding member|member|commissaire|president\w*)$", "", clean, flags=re.I)
                self.add("panel_member", clean, at, end, rule, key=surname_key(clean))
        elif name in {"claimant_counsel", "minister_counsel", "officer", "representative"}:
            fact = {"claimant_counsel": "counsel", "minister_counsel": "counsel", "officer": "tribunal_officer", "representative": "designated_representative"}[name]
            side = {"claimant_counsel": "claimant", "minister_counsel": "minister"}.get(name, "")
            if absent:
                if name == "minister_counsel" and not self.has("minister_participated"):
                    self.add("minister_participated", "no", at, end, rule)
                elif name == "claimant_counsel" and not self.has("claimant_represented"):
                    self.add("claimant_represented", "no", at, end, rule)
                elif name == "representative" and not self.has("designated_representative"):
                    self.add("designated_representative", "no", at, end, rule)
                return
            if _TRIB_QUALIFIER.match(value):
                return  # "Barrister and Solicitor", "(Filing of documents)": describes the line above
            if (name == "minister_counsel" and "no" in self.values_of("minister_participated")) or (name == "claimant_counsel" and "no" in self.values_of("claimant_represented")):
                return  # the form says "N/A" under this label: a later line is not this side's counsel
            if name == "representative":
                if not self.has("designated_representative"):
                    self.add("designated_representative", "yes", at, end, rule)
                return
            plain = _clean(re.sub(r"\((?:for|pour)\b[^()]*\)", " ", value))  # "Jane Doe (for MB7-12345)"
            bare = _clean(re.sub(r"\([^()]*\)", " ", plain))
            if bare != plain and re.search(r"(?i)\((?:[^()]*\b)?(?:law office|law firm|legal|llp|associates|avocats)\b[^()]*\)", plain) and _TRIB_PERSON.match(bare) and not re.search(r"(?i)\b(?:associates|associ[ée]s|llp|law office|law firm|legal|avocats|& )", bare):
                plain = bare  # "Tina Hlimi (Law Office - Tina Hlimi)"
            if re.match(r"(?i)^(?:conseil|counsel|personnes?|appelant|demandeur|du |de la |des )", plain) or re.search(r"(?i)\b(?:associates|associ[ée]s|llp|law office|law firm|legal|avocats|& )", plain):
                return  # half of a printed label ("Conseil de la"), or a firm's name
            if re.search(r"(?i)\b(?:reasons?|decision|d[ée]cision|motifs|oral|hearing|audience|tribunal|officer|agent|representative|claimant|appellant|interpreter|interpr[èe]te|summary|allegations?|all[ée]gations?|issues?|analysis|analyse|introduction|determination|d[ée]termination|background|facts|faits|conclusion|identity|identit[ée]|credibility|cr[ée]dibilit[ée]|overview|aper[çc]u|contexte|questions? en litige)\b", plain):
                return  # a heading ("ORAL REASONS FOR DECISION"), not a person
            if not _TRIB_PERSON.match(_clean(re.sub(r"\([^()]*\)", " ", plain))) and not re.match(r"^[X ]+$", value):
                return
            self.add(fact, plain, at, end, rule, side=side)
            if name == "minister_counsel" and not self.has("minister_participated"):
                self.add("minister_participated", "yes", at, end, rule)
            if name == "claimant_counsel" and not self.has("claimant_represented"):
                self.add("claimant_represented", "yes", at, end, rule)

    def _tribunal_outcome(self, start: int) -> None:
        """The result. RPD: the keyword line under the reasons when there is one; otherwise the last sentence in
        the reasons that states it (footnotes left out). Every other place that states a result is compared with
        it, and a difference is recorded in `agreement` so that the check can flag it."""
        if "reopening" in self.values_of("proceeding_type"):
            self._application_outcome(start)
            return
        kept = self._result_sentences(start)
        opening = self._opening_result(start)
        keyword = _TRIB_KEYWORD_LINE.search(self.text, start)
        if keyword and self.court == "RPD":
            words = [_TRIB_KEYWORD_WORD.match(word.strip().upper()) for word in keyword.group(0).split("/")]
            kinds = {"negative" if m.group("neg") else "positive" for m in words if m}
            # "POSITIVE / NEGATIVE": one claimant accepted and another rejected
            value = "mixed" if len(kinds) > 1 else ("negative" if keyword.group(1).upper().startswith(("NEG", "NÉG")) else "positive")
            agreement = ""
            if value != "mixed" and kept and kept[-1][2] != value:
                agreement = "keyword-differs"
            elif value != "mixed" and opening and opening[0] != value:
                agreement = "opening-differs"
            self.add("outcome", value, keyword.start(1), keyword.end(1), "tribunal:keyword-line", agreement=agreement, places=self._result_places(value, kept, opening, 1), opposite=self._opposite(value, kept))
            return
        if not kept:
            return
        last_start, last_end, value = kept[-1]
        near = {v for a, _b, v in kept[-2:] if last_start - a < 1500}
        agreement = "mixed" if len(near) > 1 else ("opening-differs" if opening and opening[0] != value else "")
        self.add("outcome", value, start + last_start, start + last_end, "tribunal:last-result-sentence", agreement=agreement, places=self._result_places(value, kept, opening, 0), opposite=self._opposite(value, kept), partial=self._partial(start))

    def _partial(self, start: int) -> str:
        """'1' when the reasons word a result as partial or split ("the appeal is allowed in part")."""
        body = _same_length_fold(self.text[start:]).replace("’", "'")
        return "1" if _TRIB_PARTIAL.search(body) else "0"

    def _application_outcome(self, start: int) -> None:
        """An application to reopen: the result is that of the application, never the earlier decision it recites."""
        body = _same_length_fold(self.text[start:]).replace("’", "'")
        found = [(m.start(), m.end(), "dismissed" if m.group("neg") or m.group("neg2") else "allowed") for m in _TRIB_APPLICATION_RESULT.finditer(body) if not self._is_request(body, m.start())]
        if not found:
            return
        a, b, value = found[-1]
        spots: list[int] = []
        for at, _end, v in found:
            if v == value and (not spots or at - spots[-1] > 400):
                spots.append(at)
        self.add("outcome", value, start + a, start + b, "tribunal:application-result", places=str(min(len(spots), 2)), opposite=str(sum(1 for _a, _b, v in found if v != value)))

    @staticmethod
    def _opposite(value: str, kept: list[tuple[int, int, str]]) -> str:
        """How many sentences anywhere in the reasons state the other result. Any at all puts the result in doubt."""
        return str(sum(1 for _a, _b, v in kept if v != value)) if value != "mixed" else "0"

    @staticmethod
    def _result_places(value: str, kept: list[tuple[int, int, str]], opening: list[str], keyword: int) -> str:
        """How many separate places state this result: the keyword line, and up to two result sentences that are
        not next to each other (an opening sentence and the closing one, or the determination and the conclusion).
        A result stated in one place only is kept, and the check marks it as in doubt."""
        spots: list[int] = []
        for a, _b, v in kept:
            if v == value and (not spots or a - spots[-1] > 400):
                spots.append(a)
        sentences = min(len(spots), 2)
        if sentences < 2 and opening and opening[0] == value and not (spots and spots[0] < 2500):
            sentences += 1
        return str(keyword + sentences)

    def _opening_result(self, start: int) -> list[str]:
        body = _same_length_fold(self.text[start : start + 2500]).replace("’", "'")
        m = _TRIB_OPENING.search(body)
        if not m or _TRIB_NOT_A_RESULT.search(body[max(0, m.start() - 45) : m.start()]):
            return []
        if re.search(r"\b(?:that|dated?|20\d\d,?) $", body[max(0, m.start() - 12) : m.start()]):
            return []  # "requests that the RAD allow the appeal"; an earlier decision in the same file
        if ("appeal" in m.group(0)) != (self.court == "RAD"):
            return []  # in a RAD decision "the RPD rejected the claim" is the decision under appeal
        negative, positive = ("dismissed", "allowed") if self.court == "RAD" else ("negative", "positive")
        return [negative if m.group("neg") else positive]

    def _country_doubts(self, start: int) -> None:
        """1.42.0: the stored country is put in doubt when the opening names another nationality for the claimant
        or the family, a birth in another country, or statelessness ("a citizen of the Philippines ... her Haitian
        father", "born in Somalia", "a Somali citizen" beside "Ethiopia")."""
        country = self.first_fact("claimant_country")
        if country is None or "country:other-nationality-named" in self.flags:
            return
        key = _country_key(country.value)
        opening = self.text[start : start + 6000]
        doubt = bool(re.search(r"(?i)\bstateless\b|\bapatride\b|\bwithout (?:any )?citizenship\b|\bno (?:country of )?citizenship\b", opening))
        for m in re.finditer(r"\bborn (?:in|at) (?:the )?([A-Z][A-Za-z'’\-]+(?: [A-Z][A-Za-z'’\-]+){0,3})", opening):
            named = known_country(_clean(m.group(1)))
            if named and _country_key(named) != key and not _country_parts(named) <= _country_parts(country.value):
                doubt = True
        adjectives = [m.group(1) for m in re.finditer(r"\b([A-Z][a-z]+) (?:citizens?|nationals?|citizenship|nationality|father|mother|parents?|origin|descent)\b", opening)]
        adjectives += [m.group(1) for m in re.finditer(r"\b(?:father|mother|parents?)\b[^.\n]{0,60}?\b([A-Z][a-z]+) (?:citizens?|nationals?|citizenship|nationality)\b", opening)]
        for adj in adjectives:
            named = _NATIONALITY.get(adj.lower())
            if named and named != "Canada" and _country_key(named) != key and not _country_parts(named) <= _country_parts(country.value):
                doubt = True
        if doubt:
            self.flags.append("country:other-nationality-named")

    def _country_from_keyword_line(self, start: int) -> None:
        """RPD keyword line under the reasons ("... / MALE / NEGATIVE / RWANDA"): the second place a country is
        printed. It fills the country when the reasons give none, and is compared with it when they do."""
        keyword = _TRIB_KEYWORD_LINE.search(self.text, start) if self.court == "RPD" else None
        if not keyword:
            return
        found: list[tuple[str, int]] = []
        at = keyword.start()
        for word in keyword.group(0).split("/"):
            name = word.strip()
            if name and _is_country(name) and _country_key(name) not in {_country_key(n) for n, _ in found}:
                found.append((name, at + (len(word) - len(word.lstrip()))))
            at += len(word) + 1
        if not found:
            return
        read = self.first_fact("claimant_country")
        if read is None:
            if len(found) == 1 and "country:not-a-known-country" not in self.flags and "country:second-citizenship-unread" not in self.flags:
                name, where = found[0]
                stated = {_NATIONALITY[a.group(1).lower()] for a in re.finditer(r"\b([A-Z][a-z]+) (?:citizens?|nationals?|citizenship|nationality)\b", self.text[: keyword.start()]) if a.group(1).lower() in _NATIONALITY}
                if stated and _country_key(name) not in {_country_key(c) for c in stated}:
                    self.flags.append("country:differs-from-keyword-line")  # "is a Mexican citizen" in the reasons, "/ NIGERIA" on the keyword line
                    return
                self.add("claimant_country", name.title() if name.isupper() else name, where, where + len(name), "tribunal:keyword-line")
            return
        printed = _country_parts(read.value)
        if not printed & {_country_key(n) for n, _ in found}:
            self.flags.append("country:differs-from-keyword-line")

    def _result_sentences(self, start: int) -> list[tuple[int, int, str]]:
        """Each sentence of the reasons that states a result, in order: (start, end, value), offsets from `start`."""
        notes = re.search(r"(?m)^-{10,}\s*$", self.text[start:])
        end = start + notes.start() if notes else len(self.text)
        signed = [m.start() for m in re.finditer(r"(?im)^\(?(?:signed|sign\w)\)?\s*$", self.text[start:end])]
        if signed and signed[-1] > (end - start) // 2:
            end = start + signed[-1]
        body = re.sub(r"[\"“”«»]", " ", _same_length_fold(self.text[start:end]).replace("’", "'"))
        patterns = _RAD_OUTCOME if self.court == "RAD" else _RPD_OUTCOME
        found = [
            (m.start(), m.end(), value)
            for pattern, value in patterns
            for m in pattern.finditer(body)
            if not (value in {"positive", "allowed"} and _TRIB_NOT_A_RESULT.search(body[max(0, m.start() - 45) : m.start()]))
            and not self._is_request(body, m.start())
        ]
        # A "not a Convention refugee" sentence also matches the positive pattern inside it: the longer match wins.
        found.sort(key=lambda f: (f[0], -(f[1] - f[0])))
        kept: list[tuple[int, int, str]] = []
        for f in found:
            if kept and f[0] < kept[-1][1]:
                continue
            kept.append(f)
        return kept

    @staticmethod
    def _is_request(body: str, at: int) -> bool:
        """True when the result phrase at `at` is something asked for or a rule being quoted, not the result."""
        before = body[max(0, at - 260) : at]
        sentence = re.split(r"\.\s|\n|;", before)[-1]
        if _TRIB_MODAL_BEFORE.search(sentence) and not _TRIB_DECIDED_TO.search(sentence):
            return True
        return bool(_TRIB_REQUEST_IN_SENTENCE.search(sentence))

    def _tribunal_body(self, start: int) -> None:
        opening = self.text[start : start + 5000]
        m = _TRIB_COUNTRY.search(opening)
        if m:
            name = re.sub(r"(?:\s+(?:and|et|who|qui|He|She|The|the|They|In|Il|Elle|La|Le))+$", "", _clean(re.split(r"(?<!\bSt)\.|[,;:(]|\d", m.group("c"))[0])).strip()
            known = known_country(name) if name and "XX" not in name else None
            if name and "XX" not in name and not known:
                self.flags.append("country:not-a-known-country")  # left empty: "Tibet", a region, a mangled line
            if known and re.match(r"\s*(?:and|et)\b", name[len(known):]):
                self.flags.append("country:second-citizenship-unread")  # "Haiti and the Turks and Caicos": incomplete
            name = known or ""
            if name and re.search(r"(?i)\b(?:not|never|no) (?:made|making|make|advanced|asserted|filed)?\s?(?:a |any )?(?:refugee )?claim[^.,]{0,40}\bagainst\b|\bagainst which \w+ (?:has|have|had|did) not\b", opening):
                self.flags.append("country:not-the-country-of-the-claim")  # "a citizen of India, a country against which he has not made a claim"
            if name:
                alleged = re.search(r"(?i)\b(?:presumed|alleg(?:es|ed|edly)|claim(?:s|ed|ing)|purport(?:s|ed)|purportedly) (?:to be |that (?:he|she|they) (?:is|are) )?(?:an? |both )?$", opening[max(0, m.start() - 60) : m.start()])
                self.add("claimant_country", name, start + m.start("c"), start + m.start("c") + len(m.group("c").rstrip()), "tribunal:citizen-of", stated_as="alleged" if alleged else "")
                for other in _TRIB_COUNTRY.finditer(opening):
                    named = known_country(_clean(re.split(r"(?<!\bSt)\.|[,;:(]|\d", other.group("c"))[0]))
                    if named and _country_key(named) != _country_key(name) and not _country_parts(named) <= _country_parts(name):
                        # "the Minor Appellants, who are citizens of the United States ... are citizens of Zimbabwe"
                        self.flags.append("country:two-countries-of-citizenship")
                        break
                for other in re.finditer(r"\bcountr(?:y|ies) of (?:citizenship|nationality),? (?:is |are |being |namely )?((?:the )?[A-Z][A-Za-z'’\-]+(?: [A-Z][A-Za-z'’\-]+){0,3})", opening):
                    # "The associate appellant alleges he cannot return to his country of citizenship, Pakistan"
                    named = known_country(_clean(other.group(1)))
                    if named and _country_key(named) != _country_key(name) and not _country_parts(named) <= _country_parts(name) and "country:two-countries-of-citizenship" not in self.flags:
                        self.flags.append("country:two-countries-of-citizenship")
        self._country_from_keyword_line(start)
        if not self.has("claimant_country") and not any(f.startswith("country:") for f in self.flags) and not re.search(r"(?i)\bcitizens?\b|\bnationals?\b|\bstateless\b|\bdual\b|\bother country of\b", opening):
            # "fears returning to Ukraine, his country of nationality". Not where the opening also speaks of a citizen
            # or national ("a Haitian citizen. Her minor child ... the United States, his country of nationality").
            named: dict[str, tuple[int, int]] = {}
            for o in re.finditer(r"((?:[A-Z][A-Za-z'’\-]+)(?: (?:of|and|the|[A-Z][A-Za-z'’\-]+)){0,4}), (?:his|her|their) country of (?:nationality|citizenship)\b", opening):
                words = o.group(1).split()
                for n in range(len(words)):
                    tail = " ".join(words[n:])
                    if _is_country(tail):
                        named.setdefault(tail, (o.end(1) - len(tail), o.end(1)))
                        break
            if len(named) == 1:
                (country, (a, b)), = named.items()
                self.add("claimant_country", country, start + a, start + b, "tribunal:country-of-nationality", stated_as="")
        if not self.has("claimant_country") and "country:not-a-known-country" not in self.flags:
            adjectives = list(_TRIB_NATIONALITY.finditer(self.text[start : start + 2500]))
            countries = {_NATIONALITY[a.group("n").lower()] for a in adjectives}
            american = _TRIB_US_CITIZEN.search(self.text[start : start + 2500])
            if american:
                adjectives = [american] if not adjectives else adjectives
                countries.add("United States")
            if len(countries) == 1:  # "The Appellants, both Chinese nationals, ..."
                a = adjectives[0]
                self.add("claimant_country", countries.pop(), start + a.start("n"), start + a.end("n"), "tribunal:nationality-adjective", as_printed=a.group("n"))
                country = self.facts[-1].value
                rest = self.text[start + a.end() : start + a.end() + 2500]
                others = {_NATIONALITY[o.group(0).lower()] for o in _OTHER_NATIONALITY.finditer(rest)} - {country}
                if country == "United States":
                    rest = re.sub(r"\b(?:American|United States|US) (?:citizens?|nationals?|passports?)\b|\bAmerican\b|\bcountry of citizenship\b", " ", rest)
                if others or re.search(r"(?i)\bcitizenship\b|\bcitizens? of\b|\bnationals? of\b|\bnationalit(?:y|ies)\b|\bdual\b|\bstateless\b|\balso\b[^.]{0,80}\bcitizens?\b|\bAmerican\b|\b(?:United States|American|Canadian|Jordanian|British|French|Italian|Israeli|Saudi|Kuwaiti|South African) (?:citizens?|nationals?|passport)", rest):
                    # "a Syrian citizen who acquired Jordanian citizenship": another citizenship is named and not read
                    self.flags.append("country:second-citizenship-unread")
                key = _country_key(country)
                for place in re.finditer(r"\b(?:return(?:ing|ed|s)? to|removal to|removed to|go(?:ing)? back to|persecution in|risk in) ((?:the )?[A-Z][A-Za-z'’\-]+(?: [A-Z][A-Za-z'’\-]+){0,3})", rest):
                    named = known_country(place.group(1))
                    if named and _country_key(named) != key:
                        self.flags.append("country:not-the-country-of-the-claim")  # the fear is of another country
                        break
                if re.search(r"(?i)\b(?:not|never|no) (?:made|making|make|advanced|asserted|filed)?\s?(?:a |any )?(?:refugee )?claim[^.,]{0,40}\bagainst\b|\bagainst which \w+ (?:has|have|had|did) not\b", self.text[start : start + 5000]):
                    self.flags.append("country:not-the-country-of-the-claim")
        self._country_doubts(start)
        sample = " " + _fold(self.text[start : start + 6000]) + " "
        en = sum(sample.count(w) for w in (" the ", " and ", " of ", " that "))
        fr = sum(sample.count(w) for w in (" le ", " la ", " les ", " des ", " que ", " et "))
        if en or fr:
            self.add("text_language", "fr" if fr > en else "en", None, None, "derived:common-words", fr_words=str(fr), en_words=str(en))
        self._tribunal_outcome(start)
        hearing = [f.value for f in self.facts if f.name == "hearing_date"]
        decision = self.first_fact("decision_date")
        if hearing and decision:
            try:
                days = (_dt.date.fromisoformat(decision.value) - _dt.date.fromisoformat(max(hearing))).days
            except ValueError:
                return
            if 0 <= days <= 3650:
                self.add("days_hearing_to_decision", str(days), None, None, "derived:dates")

    # -- certified question (FC immigration files) -------------------------------------------------------------

    def certified_question(self) -> None:
        """Whether the judge certified a question for appeal. Read from the last statement on certification in
        the closing pages of the reasons and the judgment; nothing is recorded when no statement is found or
        the last statement only leaves the matter open (submissions invited)."""
        if self.court != "FC":
            return
        hi = self.zones.body_end
        lo = max(self.zones.cover[1], hi - 9000)
        window = _same_length_fold(self.text[lo:hi])
        found: list[tuple[int, int, str]] = []
        for pattern, value in ((_CERT_NO, "none"), (_CERT_YES, "certified")):
            found.extend((m.start(), m.end(), value) for m in pattern.finditer(window))
        if not found:
            return
        if any(value == "certified" for _s, _e, value in found):
            # A certified question is usually announced once and followed by "no other question"; it wins.
            start, end, value = [f for f in found if f[2] == "certified"][-1]
        else:
            start, end, value = max(found)
        self.add("certified_question", value, lo + start, lo + end, f"certification.{value}")

    # -- source page header ------------------------------------------------------------------------------------

    def header(self) -> None:
        lo, hi = self.zones.header
        lines = _lines(self.text, lo, hi)
        if not lines:
            return
        self.add("header_title", _clean(lines[0].text), lines[0].start, lines[0].end, "header:first-line")
        current: str | None = None
        for line in lines[1:]:
            label = _HEADER_LABELS.get(_fold(line.text))
            if label:
                current = label
                continue
            if current is None or current in {"header_collection", "header_notes"}:
                continue
            if current == "header_judges":
                offset = line.start
                for piece in line.text.split(";"):
                    name = piece.strip()
                    if name:
                        at = self.text.index(name, offset, line.end)
                        self.add("header_judge", name, at, at + len(name), "header:judges")
                    offset += len(piece) + 1
            elif current == "header_date":
                dates = find_dates(line.text)
                if dates:
                    self.add("header_date", dates[0][0], line.start + dates[0][1], line.start + dates[0][2], "header:date")
            elif current == "header_file_numbers":
                for piece in re.finditer(r"[^,;\s][^,;]*", line.text):
                    value = piece.group(0).strip()
                    self.add("header_file_number", value.upper(), line.start + piece.start(), line.start + piece.start() + len(value), "header:file-numbers")
            else:
                self.add(current, _clean(line.text), line.start, line.end, "header:" + current[7:].replace("_", "-"))

    # -- cover page ----------------------------------------------------------------------------------------------

    def cover(self) -> None:
        lo, hi = self.zones.cover
        lines = _lines(self.text, lo, hi)
        self._cover_labels(lines)
        self._panel(lines)
        self._parties(lines)
        # The chunker starts the reasons at their title line, so the title and the name under it sit just past the cover.
        self._doc_kind_and_author(lines + _lines(self.text, hi, min(len(self.text), hi + 600))[:6])
        self._heard(lines)
        if self.court == "SCC":
            self._scc_cover(lines)
            self._scc_reasons_block(lines)
            self._scc_classic(lines)
            self._scc_counsel()

    def _cover_labels(self, lines: list[_Line]) -> None:
        seen_first_block = False
        for i, line in enumerate(lines):
            folded = _fold(line.text)
            m = re.match(r"^(date|docket|dockets|dossier|dossiers|citation|neutral citation|reference|reference neutre)\s*:\s*(.*)$", folded)
            if not m:
                # "Montréal, Quebec, August 19, 2015" / "Ottawa (Ontario), le 14 octobre 2025"
                if not self.has("decision_place") and i < 12 and len(line.text) < 80:
                    dates = find_dates(line.text)
                    if dates and dates[0][1] > 5 and dates[0][2] >= len(line.text.rstrip(". ")) - 1 and re.match(r"^[A-ZÀ-Ý]", line.text):
                        place = line.text[: dates[0][1]]
                        place = re.sub(r"(?i)[,\s]*\b(?:le|this|ce|the|on|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b[,\s]*$", "", place).rstrip(" ,")
                        place = re.sub(r"(?i)[,\s]*\b(?:le|this|ce|the|on|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b[,\s]*$", "", place).rstrip(" ,")
                        if 2 < len(place) < 50 and not re.search(r"(?i)heard|judgment|audience|entendu|delivered|order|ordonnance|jugement|rendu|dated|hearing", place):
                            self.add("decision_place", _clean(place), line.start, line.start + len(place), "cover:place-date-line")
                            self.add("decision_date", dates[0][0], line.start + dates[0][1], line.start + dates[0][2], "cover:place-date-line")
                continue
            label = m.group(1)
            value_at = line.start + (len(line.text) - len(line.text.split(":", 1)[1].lstrip()))
            rest = self.text[value_at : line.end]
            if label == "date":
                if self.has("date_line"):
                    seen_first_block = True  # FCA repeats the title block; the first one is enough
                    continue
                dates = find_dates(rest)
                if dates:
                    self.add("date_line", dates[0][0], value_at + dates[0][1], value_at + dates[0][2], "cover:date-label")
            elif label in {"docket", "dockets", "dossier", "dossiers"}:
                if seen_first_block:
                    continue
                self._dockets(rest, value_at, "cover:docket-label")
                # further dockets on the following lines ("A-12-20", "and A-13-20")
                for nxt in lines[i + 1 : i + 12]:
                    norm = nxt.text.upper().replace("‑", "-").replace("–", "-").replace("\u00ad", "-")
                    if _DOCKET_SPACED_RE.search(norm) and len(re.sub(r"(?i)\(lead file\)|and|et", "", _DOCKET_SPACED_RE.sub("", norm)).strip(" ,;()")) < 4:
                        self._dockets(nxt.text, nxt.start, "cover:docket-following-line")
                    else:
                        break
            else:
                if self.has("neutral_citation"):
                    continue
                n = _NEUTRAL_RE.search(rest.upper())
                if n:
                    self.add(
                        "neutral_citation", f"{n.group(1)} {n.group(2)} {int(n.group(3))}", value_at + n.start(), value_at + n.end(),
                        "cover:citation-label", court=_NEUTRAL_COURT[n.group(2)], year=n.group(1),
                    )  # fmt: skip
                for r in _REPORT_RE.finditer(rest):
                    self.add("other_citation", _clean(r.group(0)), value_at + r.start(), value_at + r.end(), "cover:citation-label")

    def _dockets(self, value: str, at: int, rule: str) -> None:
        upper = value.upper().replace("‑", "-").replace("–", "-").replace("\u00ad", "-")
        found = False
        for m in _DOCKET_SPACED_RE.finditer(upper):
            found = True
            docket = re.sub(r"\s+", "", m.group(0))  # "IMM- 4430-07" is IMM-4430-07
            if docket not in self.values_of("docket"):
                self.add("docket", docket, at + m.start(), at + m.end(), rule)
        if not found and self.court == "SCC":
            for m in _SCC_DOCKET_RE.finditer(upper):
                if m.group(1) not in self.values_of("docket"):
                    self.add("docket", m.group(1), at + m.start(), at + m.end(), rule)

    def values_of(self, name: str) -> list[str]:
        return [f.value for f in self.facts if f.name == name]

    def _add_judge(self, fact_name: str, raw: str, start: int, end: int, rule: str, **attrs: str) -> bool:
        name = judge_name(raw)
        if not name:
            return False
        key = surname_key(name)
        if any(f.attrs.get("key") == key for f in self.facts if f.name == fact_name and f.attrs.get("type") == attrs.get("type")):
            return False
        self.add(fact_name, display_name(name), start, end, rule, key=key, role=_judge_role(raw) or "", **attrs)
        return True

    def _panel(self, lines: list[_Line]) -> None:
        for i, line in enumerate(lines):
            folded = _fold(line.text)
            m = re.match(r"^(present|coram|before|en presence de|devant)\s*:?\s*(.*)$", folded)
            if not m or (m.group(1) in {"before", "devant"} and ":" not in line.text):
                continue
            if self.has("panel_judge"):
                break
            label_len = len(m.group(1))
            rest_at = line.start + label_len
            rest = self.text[rest_at : line.end].lstrip(" : ")
            rest_at = line.end - len(rest)
            if rest:
                pieces = split_judges(rest) if (self.court != "FC" or re.search(r"\bJJ\.|,", rest)) else [rest]
                offset = rest_at
                for piece in pieces:
                    at = self.text.find(piece, offset, line.end)
                    at = at if at >= 0 else rest_at
                    self._add_judge("panel_judge", piece, at, at + len(piece), "cover:" + m.group(1).replace(" ", "-"))
                    offset = at + len(piece)
                # SCC lists "Wagner C.J. and Moldaver ... JJ.": the shared suffix applies to all
            if not rest or self.court != "FC":
                for nxt in lines[i + 1 : i + 12]:
                    if _fold(nxt.text) in {"between:", "between", "entre :", "entre:", "entre"} or len(nxt.text) > 70:
                        break
                    if not _JUDGE_LINE.search(nxt.text) or ":" in nxt.text:
                        break
                    for piece in ([nxt.text] if not re.search(r",| and | et ", nxt.text) else split_judges(nxt.text)):
                        at = self.text.find(piece, nxt.start, nxt.end)
                        at = at if at >= 0 else nxt.start
                        self._add_judge("panel_judge", piece, at, at + len(piece), "cover:" + m.group(1).replace(" ", "-") + "-lines")
            break

    def _parties(self, lines: list[_Line]) -> None:
        start_idx = None
        for i, line in enumerate(lines):
            if re.match(r"^(?:b e t w e e n|between|entre)\s*:?(?:\s*(?:docket\s*:?\s*)?[a-z0-9-]{4,14})?$", _fold(line.text)) or (self.court in ("FC", "FCA") and re.fullmatch(r"and between\s*:?", _fold(line.text).strip())):
                # ("AND BETWEEN:" opens the cover of some decisions that follow an earlier one in the same file)
                start_idx = i
                break
        if start_idx is None:
            return
        names: list[_Line] = []
        end_idx = start_idx
        role_open = False  # the role line just read ended with "/": the next line may be its second half
        after_role = False  # the line just read was a role line: "to Counterclaim" below it is its second line
        kept_joiners: list[_Line] = []  # lone "and" / "et" lines kept inside a block of names, as printed
        for j in range(start_idx + 1, min(len(lines), start_idx + 120)):
            line = lines[j]
            folded = _fold(line.text).strip(" .")
            if role_open and not names and len(folded) < 60 and re.fullmatch(r"(?:(?:cross|counter)[- ]?)?(?:plaintiffs?|defendants?|applicants?|respondents?|appellants?|claimants?)(?:\s+(?:by|to|in|on)\s+.*)?", folded.strip(" ,;:/")):
                role_open = folded.rstrip().endswith("/")
                continue  # "Plaintiff/" then "Cross-Defendant": the second half of the role, not the next party's name
            role_open = False
            if after_role and not names and re.fullmatch(r"(?:to|by|in|on)\s+(?:the\s+)?(?:counter-?\s?claim|cross-?\s?appeal|cross-?\s?claim|third\s+party\s+claim)", folded.strip(" ,;:/()")):
                continue  # "Plaintiff/Defendant" then "to Counterclaim": the second line of the role, not the next party's name
            after_role = False
            if (
                names
                and folded in {"and", "et"}
                and names[-1] not in kept_joiners
                and re.search(r"(?i)\bminist(?:er|re)\b", names[-1].text)
                and j + 1 < len(lines)
                and _PORTFOLIO_SECOND_HALF.match(_fold(lines[j + 1].text))
            ):
                names.append(line)  # "THE MINISTER OF PUBLIC SAFETY / AND / EMERGENCY PREPAREDNESS": one office over three lines
                kept_joiners.append(line)
                continue
            if folded in _JOINERS or folded.strip(":- ") in {"and", "et", "and between", "et entre", "between", "entre", ""}:
                if names and re.fullmatch(r"-\s*(?:and|et)\s*-", folded) and "party:names-across-a-dividing-line" not in self.flags:
                    self.flags.append("party:names-across-a-dividing-line")  # "A.G. OF ALBERTA / - and - / THE FEDERATION / Intervener": the first has no role word
                continue
            if re.fullmatch(r"(?:and )?(?:between|entre)\s*:?\s*(?:(?:docket|dossier)\s*:?\s*)?[a-z0-9-]{4,14}\s*:?", folded):
                continue  # the heading of a second joined file: "BETWEEN: Docket: A-166-09"
            if re.fullmatch(r"(?:(?:docket|dossier)(?:\s+no\.?)?\s*:?\s*)?(?:[a-z]{1,4}-\d{1,6}-\d{2}|\d{2}-[a-z]{1,4}-\d{1,5})\s*:?", folded):
                continue  # a docket number between two party blocks
            if not names and _PROCEEDING_HEADING.fullmatch(folded.strip(" ,;:()")):
                continue  # "REPRESENTATIVE PROCEEDING" printed between two files of one cover: a heading, not the start of a name
            if re.fullmatch(r"\((?:the\s+)?style of cause\b[^()]*\)|\(intitule\b[^()]*\)", folded.strip(" ,;")):
                continue  # "(Style of Cause was changed by oral Direction in Court)" under a name: a note, not part of it
            if _DOC_KIND.match(line.text) or re.match(r"(?i)^(heard|audience|entendu|judgment delivered|jugement rendu|coram|present|date|docket|dossier|citation)\b", folded) or re.match(r"^\[?1[\].]", folded):
                break
            if re.fullmatch(r"(?:and\s+)?(?:plaintiffs?|defendants?|applicants?|respondents?|appellants?)\s+(?:by|to|in|on)\s+(?:the\s+)?(?:counter-?\s?claim|cross-?\s?appeal|cross-?\s?claim)", folded.strip(" ,;:/")):
                continue  # second half of a role printed over two lines ("Plaintiffs / Defendants to counterclaim")
            if not re.search(r"[a-z]", folded):
                continue  # a rule of underscores or dashes
            if not names and (_LOWER_COURT_ROLE.fullmatch(folded.strip(" ,;")) or re.fullmatch(r"\([^()]*\b(?:appellants?|respondents?|applicants?|plaintiffs?|defendants?)\b[^()]*\)", folded.strip(" ,;"))):
                continue  # "(Respondent in the Trial Division)" under the role line: the role below, not a name
            role = _role_of_line(folded) if len(folded) < 90 else None
            if role:
                while names and names[-1] in kept_joiners:
                    names.pop()  # "A / and / Defendant": the "and" joins two sides, it is not part of the name
                if names:
                    name_text = _clean(" ".join(n.text for n in names)).strip(" ,")
                    if not self._same_party(name_text, role):
                        self.add("party", name_text, names[0].start, names[-1].end, "cover:between", role=role, role_as_printed=_clean(line.text), **_block_attrs(names, name_text, line.text))
                        self._party_names(names, role)
                    self._party_block_end = max(getattr(self, "_party_block_end", 0), names[-1].end)
                    names = []
                end_idx = j
                role_open = line.text.rstrip().endswith("/")
                after_role = True
                continue
            # a name line that ends with its role: "KIRK CHARETTE Appellant"
            tail = re.search(r"\s(Applicants?|Respondents?|Appellants?|Plaintiffs?|Defendants?|Interveners?)$", line.text)
            if tail and re.search(r"(?i)\b(?:the|to|of|said|and|les|des|aux)$", line.text[: tail.start()].rstrip()):
                tail = None  # "... entities unknown to the Plaintiffs": the word is part of the name
            if tail and len(line.text) < 160:
                head = line.text[: tail.start()]
                cut = _ORDINAL_TAIL.search(head)  # "PORT AUTHORITY INC. Third Respondent": the ordinal is role, not name
                if cut:
                    line = _Line(line.start, line.end, head[: cut.start()] + line.text[tail.start() :])
                    tail = re.search(r"\s(Applicants?|Respondents?|Appellants?|Plaintiffs?|Defendants?|Interveners?)$", line.text)
            if tail and len(line.text) < 160:
                if not re.fullmatch(r"(?i)third party (?:plaintiffs?|defendants?)\s*/?|added|proposed|necessary|nominal|putative", line.text[: tail.start()].strip()):
                    # ("Third Party Plaintiffs / Appellants" is all role: no part of it is a name)
                    names.append(_Line(line.start, line.start + tail.start(), line.text[: tail.start()]))
                if not names:
                    continue
                name_text = _clean(" ".join(n.text for n in names)).strip(" ,")
                inline_role = _ROLE_WORDS[_fold(tail.group(1))]
                if not self._same_party(name_text, inline_role):
                    self.add("party", name_text, names[0].start, names[-1].end, "cover:between-inline-role", role=inline_role, role_as_printed=tail.group(1), **_block_attrs(names, name_text, tail.group(1)))
                    self._party_names(names, inline_role)
                self._party_block_end = max(getattr(self, "_party_block_end", 0), names[-1].end)
                names = []
                end_idx = j
                continue
            if len(line.text) > 8000:
                break
            if names and _UNKNOWN_ROLE_LINE.fullmatch(line.text.strip(" .,;:")) and not any(re.search(r"[a-z]", n.text) for n in names if n not in kept_joiners) and "party:unknown-role-line" not in self.flags:
                self.flags.append("party:unknown-role-line")  # "RICHARD WARMAN / Complainant": a role word the reader does not know, read into the name
            names.append(line)
            if len(names) > 60:
                break
        self._after_parties = end_idx + 1
        for party in [f for f in self.facts if f.name == "party"]:
            if _GOVERNMENT.search(party.value):
                party.attrs["government"] = "yes"
        gov_roles = sorted({p.attrs["role"] for p in self.facts if p.name == "party" and p.attrs.get("government")})
        if gov_roles:
            self.add("government_side", " and ".join(gov_roles), None, None, "derived:government-party-role")

    def _same_party(self, name_text: str, role: str) -> bool:
        """The same block of names for the same role already stored (a second cover of joined files repeats it)."""
        return any(f.name == "party" and f.value == name_text and f.attrs.get("role") == role for f in self.facts)

    _NAME_JOINER_END = re.compile(r"(?i)(?:[,&/(-]|\b(?:and|et|of|the|de|du|des|la|le|les|for|in|on|as|by|to|d['’]|l['’]))$")
    _NAME_JOINER_START = re.compile(r"^(?:[,&)/-]|(?i:(?:and|et|of|the|de|du|des|for|in|on|as|by|to|representing|repr[ée]sent)\b)|[a-zà-ÿ])")

    def _party_names(self, names: list[_Line], role: str) -> None:
        """One "party_name" per person or body when the block prints one name per line and nothing joins the lines:
        "KHOSROW BIDGOLI / SOHEILA POUZESHI" gives two names. A block with a line that runs on ("THE MINISTER OF
        CITIZENSHIP AND / IMMIGRATION", "..., on behalf of itself and") stays one name. A block of one line is one name."""
        lines = []
        for n in names:
            if _fold(n.text).strip(" .") in {"and", "et"}:
                continue
            if lines and re.match(r"^\s*\(", n.text):
                # 1.39.0: "(a.k.a. WEN LE CHEN)" under a name is part of that name, not another party
                lines[-1] = _Line(lines[-1].start, n.end, lines[-1].text.rstrip() + " " + n.text.strip())
                continue
            lines.append(n)
        if not lines:
            return
        texts = [_clean(n.text).strip(" ,;") for n in lines]
        split = len(lines) > 1 and all(
            1 <= len(t.split()) <= 6
            and "," not in t
            and not self._NAME_JOINER_END.search(t)
            and not self._NAME_JOINER_START.match(t)
            and not re.search(r"(?i)\b(?:minist(?:er|re)|majesty|majest[ée]|attorney|procureur|commission|board|agency|agence|tribunal|council|conseil|company|compagnie|corporation|inc|ltd|limited|lt[ée]e|llp|society|soci[ée]t[ée]|association|union|government|gouvernement|canada|province|band|nation|estate|succession|trust)\b", t)
            for t in texts
        )
        if split:
            for n, t in zip(lines, texts):
                at = self.text.find(t, n.start, n.end)
                self.add("party_name", t, at if at >= 0 else n.start, (at + len(t)) if at >= 0 else n.end, "cover:one-name-per-line", role=role)
        else:
            text = _clean(" ".join(n.text for n in names)).strip(" ,")
            self.add("party_name", text, names[0].start, names[-1].end, "cover:block", role=role)

    def _doc_kind_and_author(self, lines: list[_Line]) -> None:
        # FCA cover: "REASONS FOR JUDGMENT BY: X", "CONCURRED IN BY: Y", "DISSENTING REASONS BY: Z"
        author_labels = [
            (r"^(?:public |amended )?(?:reasons for (?:judgment|order)(?: and (?:judgment|order))?|motifs (?:du jugement|de l'ordonnance)|judgment and reasons|order and reasons|reasons for judgment and judgment)(?: of the court| de la cour)?(?: delivered)?(?: by| par)\s*:?\s*(.*)$", "author", "majority"),
            (r"^(?:reasons for (?:judgment|order)|motifs (?:du jugement|de l'ordonnance))(?: of the court| de la cour)\s*:\s*(.*)$", "author", "majority"),
            (r"^(?:reasons for (?:judgment|order)|motifs (?:du jugement|de l'ordonnance))\s*:\s*(.*)$", "author", "majority"),
            (r"^(?:concurred in by|concurring|concurred|y ont souscrit|y a souscrit|motifs concourants|motifs concordants)\s*:\s*(.*)$", "concurring_judge", "concurred"),
            (r"^(?:concurred in by|y ont souscrit|y a souscrit)\s*:?\s*(.*)$", "concurring_judge", "concurred"),
            (r"^(?:concurring reasons(?: by)?|concurring in (?:the )?result(?: only)?(?: by)?|motifs concourants par|motifs concordants par)\s*:?\s*(.*)$", "author", "concurring"),
            (r"^(?:dissenting reasons(?: by)?|dissenting|motifs dissidents(?: par)?|dissident)\s*:?\s*(.*)$", "author", "dissenting"),
            (r"^(?:delivered from the bench by|prononces a l'audience par)\s*:?\s*(.*)$", "author", "majority"),
        ]  # fmt: skip
        for i, line in enumerate(lines):
            folded = _fold(line.text)
            for pattern, fact_name, kind in author_labels:
                m = re.match(pattern, folded)
                if not m:
                    continue
                if "of the court" in folded or "de la cour" in folded:
                    if not self.has("by_the_court"):
                        self.add("by_the_court", "yes", line.start, line.end, "cover:reasons-of-the-court")
                rest = line.text[len(line.text) - len(m.group(1)) :] if m.group(1) else ""
                candidates: list[tuple[str, int, int]] = []
                if rest:
                    at = line.end - len(rest)
                    candidates.append((rest, at, line.end))
                for nxt in lines[i + 1 : i + 6]:
                    if (_JUDGE_LINE.search(nxt.text) or _fold(nxt.text).strip(" .") in {"the court", "la cour"}) and len(nxt.text) < 80 and ":" not in nxt.text and not _DOC_KIND.match(nxt.text):
                        candidates.append((nxt.text, nxt.start, nxt.end))
                    else:
                        break
                for raw, at, end in candidates:
                    if _fold(raw).strip(" .") in {"the court", "la cour"}:
                        if not self.has("by_the_court"):
                            self.add("by_the_court", "yes", at, end, "cover:by-the-court")
                        continue
                    offset = at
                    for piece in split_judges(raw):
                        p_at = self.text.find(piece, offset, end)
                        p_at = p_at if p_at >= 0 else at
                        self._add_judge(fact_name, piece, p_at, p_at + len(piece), "cover:" + pattern_name(kind, fact_name), type=kind)
                        offset = p_at + len(piece)
                break
        # Document kind: the first title line after the parties (or anywhere on the cover).
        begin = getattr(self, "_after_parties", 0)
        for idx in list(range(begin, len(lines))) + list(range(0, begin)):
            line = lines[idx]
            m = _DOC_KIND.match(line.text)
            if not m or len(line.text) > 90:
                continue
            folded = _fold(line.text)
            kind = next((label for pattern, label in _DOC_KIND_NORMAL if re.search(pattern, folded)), None)
            if not kind:
                continue
            self.add("document_kind", kind, line.start, line.end, "cover:title-line", as_printed=_clean(line.text))
            if (m.group("amended") or "").strip().lower().startswith(("amended", "corrected", "revised", "further")) or m.group("mod"):
                self.add("amended", "yes", line.start, line.end, "cover:title-line")
            if re.search(r"(?i)\bpublic\b", line.text):
                self.add("public_version", "yes", line.start, line.end, "cover:title-line")
            # Old FC style: the judge's name on the line under the title ("REASONS FOR ORDER" / "GIBSON J.")
            if not any(f.name == "author" for f in self.facts) and idx + 1 < len(lines):
                nxt = lines[idx + 1]
                after = lines[idx + 2].text if idx + 2 < len(lines) else ""
                if len(nxt.text) < 60 and re.search(r"(?i)(?:\bJ\.?\s?A\.?|\bC\.?\s?J\.?|\bJ\.|\bP\.|PROTHONOTARY|PROTONOTAIRE|JUGE|JUSTICE|ASSESSMENT\s+OFFICER|OFFICIER\s+TAXATEUR)[\s:.,]*$|^(?:LE|LA)\s+JUGE\b|^(?:MR\.?|MADAM)\s+JUSTICE", nxt.text) and not _DOC_KIND.match(nxt.text):
                    self._add_judge("author", nxt.text, nxt.start, nxt.end, "cover:name-under-title", type="majority")
                elif len(nxt.text) < 50 and re.match(r"(?i)^(?:assessment\s+officer|officier\s+taxateur|liquidat(?:eur|rice)\s+des\s+d[ée]pens|prothonotary|protonotaire|case\s+management\s+judge|associate\s+judge)\b", after):
                    if self._add_judge("author", nxt.text, nxt.start, nxt.end, "cover:name-under-title", type="majority"):
                        self.facts[-1].attrs["role"] = _judge_role(after) or ""
            break

    def _heard(self, lines: list[_Line]) -> None:
        for line in lines:
            folded = _fold(line.text)
            m = re.match(r"^(?:heard|audience tenue|entendu|entendue?)\s+(?:at|a|by|par)\s+(.+?),?\s+(?:on|le|les)\s+(.+)$", folded)
            if m and not self.has("hearing_date"):
                for iso, s, e in find_dates(line.text):
                    self.add("hearing_date", iso, line.start + s, line.start + e, "cover:heard-at")
                for iso in hearing_days(line.text):
                    if iso not in self.values_of("hearing_date"):
                        self.add("hearing_date", iso, line.start, line.end, "cover:heard-at-days")
                place_m = re.match(r"(?i)^\S+\s+(?:at|à|a|by|par)\s+(.+?),?\s+(?:on|le|les)\s", line.text)
                if place_m and not self.has("hearing_place"):
                    self.add("hearing_place", _clean(place_m.group(1)), line.start + place_m.start(1), line.start + place_m.end(1), "cover:heard-at")
            if re.match(r"^(?:judgment|order) delivered from the bench|^jugement rendu a l'audience|^\(?delivered from the bench", folded) or "prononces a l'audience" in folded:
                if not self.has("from_the_bench"):
                    self.add("from_the_bench", "yes", line.start, line.end, "cover:delivered-from-the-bench")
            if not self.has("in_writing") and re.match(r"^(?:dealt with|decided|determined|considered|disposed of) in writing|^(?:motion|appeal|application) (?:dealt with|decided|determined|disposed of) in writing|^(?:requete|appel|demande)?\s*(?:jugee?|decidee?|tranchee?|examinee?) sur dossier|^decide(?:e)? sur (?:dossier|la base du dossier)", folded):
                self.add("in_writing", "yes", line.start, line.end, "cover:dealt-with-in-writing")
            if not self.has("translation") and _TRANSLATION.search(line.text):
                self.add("translation", "yes", line.start, line.end, "cover:translation-note")
            m2 = re.match(r"^(?:judgment|order|jugement|ordonnance) (?:delivered|rendue?) (?:at|a) .+", folded)
            if m2 and not self.has("judgment_delivered_date"):
                dates = find_dates(line.text)
                if dates:
                    self.add("judgment_delivered_date", dates[-1][0], line.start + dates[-1][1], line.start + dates[-1][2], "cover:judgment-delivered")

    _SCC_COUNSEL_LINE = re.compile(r"(?m)^[ \t]*(?:Written submissions only by\s+|Argued by\s+)?(?P<names>[A-ZÀ-Ý][^\n:]{1,300}?),?\s+for the (?P<side>[^\n.]{3,200}(?:\.[^\n.]{1,80})*?)\.[ \t]*$")
    _SCC_SOLICITOR_LINE = re.compile(r"(?m)^[ \t]*(?:(?:Appeals?|Pourvois?|Judgment|Jugement)[^\n.]{0,60}\.[ \t]+)?(?:(?:Solicitors?|Attorneys?) for (?:the )?|Procureure?s? (?:de |du |des |pour )(?:la |le |les |l['’])?)(?P<side>[^:\n]{3,200}?)[ \t]*:[ \t]*(?P<value>[^\n]{2,600}?)\.?[ \t]*$")
    _NAME_WORD = re.compile(r"^(?:[A-ZÀ-Ý][\w'’.\-‑]*|[A-ZÀ-Ý]\.|and|et|de|du|des|da|di|van|von|der|den|la|le|St\.|Ste\.)$")
    _SCC_CITY = re.compile(
        r",\s*(?:Ottawa|Toronto|Montr[ée]al|Montreal|Qu[ée]bec(?: City)?|Vancouver|Victoria|Calgary|Edmonton|Winnipeg|Regina|Saskatoon|Halifax|"
        r"Fredericton|Moncton|Saint John|St\. John[’']s|Charlottetown|Whitehorse|Yellowknife|Iqaluit|Hamilton|London|Kingston|Windsor|Brampton|Hull|Gatineau|"
        r"Mississauga|Oakville|Burlington|Kitchener|Waterloo|Guelph|Sudbury|Thunder Bay|Gatineau|Laval|Longueuil|Sherbrooke|Trois-Rivi[èe]res|"
        r"Saguenay|Chicoutimi|Rimouski|Kelowna|Kamloops|Nanaimo|Surrey|Burnaby|Richmond|New Westminster|Red Deer|Lethbridge|Prince Albert|"
        r"Brandon|Sydney|Truro|Barrie|Oshawa|Markham|Vaughan|Newmarket|North York|Scarborough|Etobicoke|Belleville|Peterborough|Cornwall|"
        r"Lavaltrie|Repentigny|Terrebonne|St\.? Catharines|Niagara Falls|Sault Ste\. Marie|North Bay|Timmins|Washington|New York|London, England)$"
    )

    def _scc_counsel(self) -> None:
        """SCC reports list counsel in the headnote ("Joel E. Fichaud, Q.C., and Melanie S. Comstock, for the appellants.")
        and solicitors at the end ("Solicitors for the appellants: Patterson Palmer, Halifax."). Each name is stored with
        its side. A line the reader cannot split cleanly is flagged, not guessed."""
        if self.has("counsel") or self.has("solicitor"):
            return
        first_para = re.search(r"(?m)^\s*(?:\[1\]|1\s|The judgment of the Court was delivered by|Le jugement de la Cour a été rendu par)", self.text)
        limit = first_para.start() if first_para else min(len(self.text), 40000)
        for m in self._SCC_COUNSEL_LINE.finditer(self.text, 0, limit):
            names_text, side_text = m.group("names"), m.group("side")
            if re.search(r"(?i)\bsolicitors?\b|\battorneys?\b|\bappeal\b|\bheard\b|\bjudgment\b|\bcourt\b|\bv\.\s", names_text) or len(names_text.split()) > 60:
                continue
            side = _side_role(re.sub(r"(?i)^the\s+", "", side_text))
            cleaned = re.sub(r",?\s*(?:Q\.\s?C\.|K\.\s?C\.|c\.\s?r\.|Ad\.\s?E\.|S\.C\.|LL\.?B\.?)(?=,|\s|$)", "", names_text)
            side_words = re.sub(r"(?i)^the\s+", "", side_text).split()
            side_ok = len(side_words) <= 16 and all(w[:1].isupper() or w[:1].isdigit() or w.lower().strip("(),") in {"the", "of", "and", "for", "de", "du", "des", "la", "le", "in", "right", "et", "case", "cases", "on", "behalf", "their", "own", "as", "represented", "by", "inc.", "ltd."} for w in side_words[1:])
            if not side or not side_ok or not all(self._NAME_WORD.match(w) for w in cleaned.replace(",", " ").split()):
                continue  # a sentence of the reasons that ends "for the appellant.", not a list of counsel
            parts = [p.strip(" ,.") for p in re.split(r",\s*(?:and\s+)?|\s+and\s+", cleaned) if p.strip(" ,.")]
            if not parts or any(len(p.split()) > 5 or not re.match(r"[A-ZÀ-Ý]", p) for p in parts):
                if "counsel:unreadable-line" not in self.flags:
                    self.flags.append("counsel:unreadable-line")
                continue
            at = m.start("names")
            for p in parts:
                p_at = self.text.find(p, at, m.end("names"))
                p_at = p_at if p_at >= 0 else m.start("names")
                if not any(f.name == "counsel" and f.value == p and f.attrs.get("side") == side for f in self.facts):
                    self.add("counsel", p, p_at, p_at + len(p), "scc:headnote-counsel", side=side, kind="person", side_as_printed="for the " + side_text.strip())
                at = p_at + len(p)
        years = [int(y) for y in re.findall(r"\b(19[0-9]{2}|20[0-9]{2})\s+(?:SCC|CSC)\b|\[(19[0-9]{2}|20[0-9]{2})\]\s*\d*\s*(?:S\.?C\.?R|R\.?C\.?S)", self.text[:3000]) for y in ([y] if isinstance(y, str) else y) if y]
        modern = bool(years) and min(years) >= 1975  # from about 1975 the reports print the town after each solicitor
        for m in self._SCC_SOLICITOR_LINE.finditer(self.text):
            side_text = m.group("side")
            side = _side_role(re.sub(r"(?i)^the\s+", "", side_text))
            at = m.start("value")
            for piece in m.group("value").split(";"):
                value = piece.strip(" .")
                if not value:
                    continue
                before = value
                value = re.sub(r",\s*(?:Ontario|Qu[ée]bec|British Columbia|Alberta|Manitoba|Saskatchewan|Nova Scotia|New Brunswick|Newfoundland(?: and Labrador)?|Prince Edward Island|Yukon|Nunavut|Northwest Territories|Vermont|U\.S\.A\.?|England)$", "", value)
                city = self._SCC_CITY.search(value)
                if city:
                    value = value[: city.start()].strip(" ,")
                elif modern and "," in value and not (value != before and re.search(r"(?i),\s*qu[ée]bec$", before)):  # 1.39.0: "Fortin, Le Bouthillier, Québec": once Québec (the town) is off, the rest is the firm
                    last = value.rsplit(",", 1)[1].strip()
                    if 1 <= len(last.split()) <= 3 and not re.search(r"(?i)&|\bllp\b|\binc\b|\bltd\b|\bsection\b|\boffice\b|\bbranch\b|\bcounsel\b|\bservices?\b", last) and all(w[:1].isupper() for w in last.split()):
                        value = value.rsplit(",", 1)[0].strip(" ,")  # "Laurence W. Perry, Smithers": the town after the name
                p_at = self.text.find(value, at, m.end("value"))
                p_at = p_at if p_at >= 0 else m.start("value")
                folded = _fold(value)
                kind = "government" if re.search(r"attorney general|procureur general|department of justice|ministere de la justice|public prosecution|director of", folded) else "firm" if re.search(r"&|\bllp\b|\blaw\b|\blawyers\b|\bavocats?\b|\bassociates\b|\boffice\b|\bclinic\b|\bservices\b|\bs\.e\.n\.c|\bcorporation\b|\bgroup\b|\bco\.?$|,", folded) else "person"
                if not any(f.name == "solicitor" and f.value == value and f.attrs.get("side") == side for f in self.facts):
                    self.add("solicitor", value, p_at, p_at + len(value), "scc:solicitors-line", side=side, kind=kind, side_as_printed="for the " + side_text.strip())
                at = p_at + len(value)

    def _scc_cover(self, lines: list[_Line]) -> None:
        for i, line in enumerate(lines):
            folded = _fold(line.text)
            # "Appeal Heard: October 12, 2018 Judgment Rendered: May 31, 2019 Docket: 37971"
            for label, name in (("appeal heard", "hearing_date"), ("appeals heard", "hearing_date"), ("heard", "hearing_date"), ("judgment rendered", "judgment_rendered_date"), ("appel entendu", "hearing_date"), ("jugement rendu", "judgment_rendered_date"), ("reasons for judgment", "reasons_date"), ("reasons delivered", "reasons_date"), ("motifs de jugement", "reasons_date"), ("motifs deposes", "reasons_date")):
                for m in re.finditer(rf"(?<![a-z]){label}\s*:\s*", folded):
                    if self.has(name) and name != "hearing_date":
                        continue
                    seg_at = _unfold_offset(line.text, m.end())
                    nxt_label = re.search(r"(?i)\b(?:Judgment Rendered|Jugement rendu|Docket|Dossier|Appeal Heard|Reasons)\b[^:]{0,20}:", line.text[seg_at:])
                    seg = line.text[seg_at : seg_at + nxt_label.start()] if nxt_label else line.text[seg_at:]
                    if name == "hearing_date" and any(f.rule == "scc:cover-line" for f in self.all_facts("hearing_date")):
                        continue
                    for iso, s, e in find_dates(seg):
                        self.add(name, iso, line.start + seg_at + s, line.start + seg_at + e, "scc:cover-line")
                        if name != "hearing_date":
                            break
            m = re.search(r"(?i)\b(?:Docket|Dossier)s?\s*:\s*([\d ,;and et]+)", line.text)
            if m and not self.has("docket"):
                self._dockets(m.group(1), line.start + m.start(1), "scc:cover-docket")
            if not self.has("neutral_citation") or not self.has("other_citation"):
                if folded.startswith(("citation:", "reference :", "reference:")) is False and _NEUTRAL_RE.search(line.text.upper()) and i < 12 and not self.has("neutral_citation"):
                    n = _NEUTRAL_RE.search(line.text.upper())
                    self.add("neutral_citation", f"{n.group(1)} {n.group(2)} {int(n.group(3))}", line.start + n.start(), line.start + n.end(), "scc:title-line", court=_NEUTRAL_COURT[n.group(2)], year=n.group(1))
        # Old SCC reports: "Present: Kerwin C.J. and Taschereau ... JJ." is handled by _panel. The title line
        # "Lamb v. Benoit et al., [1959] S.C.R. 321" gives the report citation.
        if not self.has("other_citation"):
            for line in lines[:8]:
                for r in _REPORT_RE.finditer(line.text):
                    self.add("other_citation", _clean(r.group(0)), line.start + r.start(), line.start + r.end(), "scc:title-line")
                if self.has("other_citation"):
                    break

    _SCC_LABEL = re.compile(
        r"^(?:joint |partially |partial )?(?:reasons for judgment|reasons|concurring reasons|reasons concurring in (?:the )?result|"
        r"concurring reasons in (?:the )?result|reasons concurring in part|concurring reasons in part|dissenting reasons|reasons dissenting in part|reasons dissenting|"
        r"(?:joint )?reasons concurring in part and dissenting in part|reasons (?:partially )?dissenting(?: in part)?|"
        r"joint dissenting reasons|joint concurring reasons|partially dissenting reasons|"
        r"motifs de jugement|motifs du jugement|motifs concordants|motifs concourants|motifs dissidents|motifs conjoints|"
        r"motifs conjoints dissidents|motifs dissidents en partie|motifs)(?: of the court)?\s*(?:\(par[^)]*\)\s*)?:\s*(.*)$"
    )
    _SCC_JUDGES_LINE = re.compile(r"^(?:The Chief Justice|La juge en chef|Le juge en chef|[A-ZÀ-Ý][\w'’‑\-]+)(?:[\w'’‑\-., ]| and | et )*?(?:C\.J\.C?\.?|JJ?\.|juges?\b)(?:\s*\(.*\))?\s*$")

    def _scc_reasons_block(self, lines: list[_Line]) -> None:
        """'Reasons for Judgment: (paras. 1 to 35)' then 'LeBel J. (McLachlin C.J. and ... JJ. concurring)'.
        Labels and judge lines are paired in order (some covers print all the labels first, then all the names)."""
        labels: list[tuple[str, str]] = []
        judge_lines: list[_Line] = []
        started = False
        skip_next = False
        for i, line in enumerate(lines):
            folded = _fold(line.text)
            m = self._SCC_LABEL.match(folded)
            if skip_next:
                skip_next = False
                continue
            if not m and ":" not in folded and 1 <= len(folded.split()) <= 6 and len(folded) < 60 and ("reasons" in folded or "motifs" in folded):
                nxt = _fold(lines[i + 1].text) if i + 1 < len(lines) else ""
                joined = self._SCC_LABEL.match(folded.strip() + " " + nxt.strip()) if ":" in nxt and len(nxt) < 80 and not nxt.lstrip().startswith("(") else None
                alone = self._SCC_LABEL.match(folded.strip() + ":") if len(folded.split()) >= 2 else None
                if joined or alone:
                    # "Dissenting Reasons" with no colon; "Joint Reasons / Dissenting in Part:" printed over two lines
                    label = (folded.strip() + " " + nxt.split(":")[0].strip()) if joined else folded.strip()
                    started = True
                    skip_next = bool(joined)
                    labels.append(("dissenting" if ("dissent" in label or "dissid" in label) and "concurring in part" not in label else ("concurring" if "concur" in label or "concord" in label or "concour" in label else "majority"), ""))
                    continue
            if m and len(line.text) < 160:
                if find_dates(line.text):
                    continue
                started = True
                label = folded.split(":")[0]
                kind = "dissenting" if ("dissent" in label or "dissid" in label) and "concurring in part" not in label else ("concurring" if "concur" in label or "concord" in label or "concour" in label else "majority")
                rest = line.text.split(":", 1)[1].strip()
                paras = ""
                pm = re.match(r"^\(?(par[^)]*)\)?:?\s*", rest)
                if pm and re.match(r"(?i)\(?par", rest):
                    paras = pm.group(1).strip()
                    rest = rest[pm.end() :].strip()
                labels.append((kind, paras))
                if rest and self._SCC_JUDGES_LINE.match(rest):
                    judge_lines.append(_Line(line.end - len(rest), line.end, rest))
                continue
            if not started:
                continue
            if re.match(r"^\(?par(?:as?|agraphe)?s?\.?\s", folded) and len(line.text) < 40:
                if labels and not labels[-1][1]:
                    labels[-1] = (labels[-1][0], line.text.strip("():"))
                continue
            if self._SCC_JUDGES_LINE.match(line.text) and len(line.text) < 300:
                judge_lines.append(line)
                continue
            if re.match(r"^_+$|^note\s*:|^appeal heard and judgment rendered|^(?:counsel|coram)\b", folded):
                continue
            if len(judge_lines) >= len(labels):
                break
            if i > 0 and len(judge_lines) < len(labels) and len(line.text) > 200:
                break
        if len(labels) > len(judge_lines) and judge_lines:
            self.flags.append("author:list-may-be-incomplete")  # a reasons label with no judge line read for it
        if len(judge_lines) > len(labels) and labels:
            self.flags.append("author:list-may-be-incomplete")  # a judge line with no reasons label read for it
        for (kind, paras), line in zip(labels, judge_lines):
            raw = line.text
            main = re.sub(r"\([^()]*\)", "", raw)
            offset = line.start
            suffix_all = " J." if re.search(r"\bJJ\.", main) else ""
            for piece in split_judges(main):
                at = self.text.find(piece, offset, line.end)
                at = at if at >= 0 else line.start
                marked = piece if re.search(r"J\.|C\.J|juge", piece) else piece + (suffix_all or " J.")
                self._add_judge("author", marked, at, at + len(piece), "scc:reasons-line", type=kind, paragraphs=paras)
                offset = at + len(piece)
            for conc in re.finditer(r"\(([^()]*?)\s+(?:concurring|souscrivant|souscrivent)[^()]*\)", raw):
                c_off = line.start + conc.start(1)
                for piece in split_judges(conc.group(1)):
                    at = self.text.find(piece, c_off, line.end)
                    at = at if at >= 0 else c_off
                    marked = piece if re.search(r"J\.|C\.J|juge", piece) else piece + " J."
                    self._add_judge("concurring_judge", marked, at, at + len(piece), "scc:reasons-line", type="concurred", with_reasons=kind)

    def _scc_classic(self, lines: list[_Line]) -> None:
        """Report-style cover: 'File No.: 23764.', '1996: January 25; 1996: September 12.', 'X Appellant', 'on appeal from ...'."""
        for i, line in enumerate(lines):
            folded = _fold(line.text)
            m = re.match(r"^(?:file nos?|nos? du greffe|no du greffe)\.?\s*:\s*(.+)$", folded)
            if m and not self.has("docket"):
                at = line.end - len(line.text.split(":", 1)[1].lstrip())
                self._dockets(self.text[at : line.end], at, "scc:file-no")
            # "1991: November 6; 1992: March 12."  /  "1958: June 11, 12; 1959: January 27."
            if re.match(r"^\*?(?:18|19|20)\d{2}\s*:\s*\S", folded) and len(line.text) < 200 and not self.has("scc_date_line"):
                found: list[tuple[str, int, int]] = []
                for seg in re.finditer(r"((?:18|19|20)\d{2})\s*:\s*([^;]+)", line.text):
                    year = seg.group(1)
                    tokens = list(re.finditer(rf"(?i)\b({_MONTH_ALT})\b\.?|\b(\d{{1,2}})(?:er)?\b", _same_length_fold(seg.group(2))))
                    day_first = bool(tokens) and tokens[0].group(2) is not None  # "5 juin" (French) or "June 5"
                    month = None
                    held: list = []
                    for tok in tokens:
                        days: list = []
                        if tok.group(1):
                            month = _MONTHS.get(tok.group(1).lower())
                            if day_first:
                                days, held = held, []
                        elif day_first:
                            held.append(tok)
                        elif month:
                            days = [tok]
                        for day in days:
                            try:
                                d = _dt.date(int(year), month, int(day.group(2)))
                            except (ValueError, TypeError):
                                continue
                            found.append((d.isoformat(), line.start + seg.start(2) + day.start(), line.start + seg.start(2) + day.end()))
                if found:
                    self.add("scc_date_line", _clean(line.text), line.start, line.end, "scc:date-line")
                    for iso, a, b in found:
                        self.add("scc_line_date", iso, a, b, "scc:date-line")
            if folded.startswith(("on appeal from", "en appel de", "on appeal and cross-appeal from", "appeal from", "appeals from")) and len(line.text) < 300 and not self.has("appealed_from"):
                court = re.sub(r"(?i)^(?:on\s+)?appeals?(?:\s+and\s+cross-appeal)?\s+from\s+(?:the\s+|a\s+judgment\s+of\s+the\s+)?|^en\s+appel\s+d[eu]\s+(?:la\s+)?", "", _clean(line.text)).strip(" .")
                if court and i < 60:
                    self.add("appealed_from", court, line.start, line.end, "scc:on-appeal-from")
        # parties printed with the role at the end of the line: "Marc Michaud Appellant"
        if not self.has("party"):
            role_tail = re.compile(r"^(?P<name>.+?)\s*(?:\((?P<below>[^()]{3,40})\),?)?\s+(?P<role>Appellants?|Respondents?|Interveners?|Intervenors?|Intervenants?|Mis en cause|Mise en cause|Third Part(?:y|ies)|Appelante?s?|Intimée?s?|Intervenante?s?|Applicants?|Requérante?s?)(?:\s+[èe]s[ \-]qualit[ée]s?)?\s*(?:\((?P<below2>[^()]{3,40})\))?\s*[;.,]?(?:\s*(?:and|et))?$", re.IGNORECASE)
            role_alone = re.compile(r"(?i)^(?P<role>Appellants?|Respondents?|Interveners?|Intervenors?|Intervenants?|Appelante?s?|Intimée?s?)\s*[;.,]?$")
            # "Canadian Association of Industrial, Mechanical and Allied Workers, Local # 3 (Respondent)."
            role_bracket = re.compile(r"(?i)^(?P<name>.+?)\s+\((?P<role>Appellants?|Respondents?|Interveners?|Intervenors?|Intervenants?|Mis en cause|Mise en cause|Third Part(?:y|ies))\)(?P<below>)(?P<below2>)\s*[;.,]?(?:\s*(?:and|et))?$")
            pending: list[_Line] = []
            through_and = False  # names were carried over an "and" line, waiting for a plural role
            pending_fresh = True  # the pending names began after a separator line, not straight under a party's role
            after_role = False
            carried = 0  # how many pending lines stood before that "and"
            for at, line in enumerate(lines[:80]):
                folded = _fold(line.text)
                if folded.startswith(("indexed as", "repertorie", "file no", "present", "coram", "on appeal", "en appel", "no du greffe")) or re.match(r"^\*?(?:18|19|20)\d{2}\s*:", folded):
                    break
                if folded.strip(" .;-") in {"and", "et"} and pending and len(pending) <= 6 and not any(re.search(r"(?i)[.;:]\s*$|\b(?:appell|appelant|respond|intim|plaintiff|defendant|interven|petitioner|claimant|complainant|debtor|creditor|mise?[ -]en[ -]cause|amicus|curiae|act\b|in re\b)", p.text) for p in pending) and pending_fresh:
                    through_and = True
                    carried = len(pending)  # "The Attorney General of Canada / and / The Attorney General of Quebec Intervenants."
                    continue
                if folded.strip(" .;-") in {"v", "c", "and", "et", "and between", "- and -", "and -"}:
                    after_role = False
                if folded.strip(" .;-") in {"v", "c", "and", "et", "and between", "- and -", "and -"} or _REPORT_RE.search(line.text) or _NEUTRAL_RE.search(line.text.upper()) or re.match(r"^(?:date|supreme court of canada|cour supreme du canada|(?:and )?in the matter of|in re|(?:et )?dans l'affaire)\b", folded):
                    pending = []
                    continue
                viewer = re.match(r"(?i)version with page numbers(?:\s*\(details\))?\s*", line.text)
                if viewer:  # a link label of the page viewer, printed in front of the first name
                    line = _Line(line.start + viewer.end(), line.end, line.text[viewer.end() :])
                    if not line.text.strip():
                        pending = []
                        continue
                if not role_tail.match(line.text) and (re.search(r"\s[vc]\.\s|\b(?:S\.\s?C\.\s?R|R\.\s?C\.\s?S)\.?\s*$", line.text) or re.fullmatch(r"\d{1,4}", line.text.strip())):
                    # "Nelson and others v. C.T.C. Mortgage Corp., [1986] 1 S.C.R." then "749": the title, split in two
                    pending = []
                    continue
                alone = role_alone.match(line.text.strip())
                if alone and pending and len(pending) <= 12:
                    # old reports: the names, then the role on a line of its own
                    name = _clean(" ".join(n.text for n in pending)).strip(" ,;")
                    below_m = re.search(r"\s*\(([^()]{3,40})\)\s*$", name)
                    below = below_m.group(1) if below_m else ""
                    name = name[: below_m.start()].strip(" ,;") if below_m else name
                    if name:
                        self.add("party", name, pending[0].start, pending[-1].end, "scc:names-then-role-line", role=_ROLE_WORDS.get(_fold(alone.group("role")), _fold(alone.group("role"))), role_as_printed=alone.group("role"), below=below, **_block_attrs(pending, name, alone.group("role")))
                    pending = []
                    continue
                if re.match(r"^(?:docket|dossier|appeals? heard|appel entendu|judgment rendered|jugement rendu|citation|reference|official english translation|traduction francaise officielle)s?\b[^:]{0,40}:?", folded) and not role_tail.match(line.text):
                    pending = []  # "Docket: 30382", "Appeal Heard: ... Judgment Rendered: ...": cover labels, never part of a name
                    continue
                between = re.match(r"(?i)^(?:(?:and\s+)?between|(?:et\s+)?entre)\s*:\s*", line.text)
                if between:
                    pending = []
                    line = _Line(line.start + between.end(), line.end, line.text[between.end() :])
                    if not line.text.strip():
                        continue
                m = role_tail.match(line.text)
                if not m and {"appellant", "respondent"} <= {p.attrs.get("role") for p in self.all_facts("party")} and not (at + 1 < len(lines) and role_alone.match(lines[at + 1].text.strip())):
                    # only for a further party once both sides are stored: on old covers a bracket alone is the role
                    # in the court below, and the role here follows on the next line
                    m = role_bracket.match(line.text)
                if m and len(line.text) < 400:
                    if through_and and not _fold(m.group("role")).rstrip(".").endswith(("s", "parties")):
                        pending = pending[carried:]  # a singular role: the names carried over "and" are not this party
                    through_and = False
                    name_lines = pending + [_Line(line.start, line.start + m.end("name"), m.group("name"))]
                    name = _clean(" ".join(n.text for n in name_lines)).strip(" ,;")
                    self.add("party", name, name_lines[0].start, name_lines[-1].end, "scc:name-then-role", role=_ROLE_WORDS.get(_fold(m.group("role")), _fold(m.group("role"))), role_as_printed=m.group("role"), below=m.group("below") or m.group("below2") or "", **_block_attrs(name_lines, name, m.group("role")))
                    pending = []
                    after_role = True
                elif len(line.text) < 200 and len(pending) < 14:
                    if not pending:
                        pending_fresh = not after_role
                    pending.append(line)
                else:
                    pending = []
            for party in self.all_facts("party"):
                if _GOVERNMENT.search(party.value):
                    party.attrs["government"] = "yes"
            gov_roles = sorted({p.attrs["role"] for p in self.all_facts("party") if p.attrs.get("government")})
            if gov_roles and not self.has("government_side"):
                self.add("government_side", " and ".join(gov_roles), None, None, "derived:government-party-role")

    _DELIVERED = re.compile(
        r"(?is)(?:English version of )?(?:the\s+)?(?P<what>judgment|reasons|opinion)s?\s+of\s+(?P<who>.{1,400}?)\s+(?:was|were)?\s*(?:delivered|rendered)(?P<oral>\s+orally)?\s+by\s*[:;]?\s*[—–\-‑]*\s*[/\n ]*\s*(?P<by>.{0,160})"
        r"|(?:the\s+following\s+is\s+the\s+)(?P<what2>judgment|reasons)\s+delivered(?P<oral2>\s+orally)?\s+by\s*[/\n ]*\s*(?P<by2>.{0,160})"
        r"|(?:Version fran[çc]aise (?:du jugement|des motifs) (?:de|du|des)\s+|Le jugement (?:de|du|des)\s+|Les motifs (?:de|du|des)\s+)(?P<who3>.{1,400}?)\s+(?:a [ée]t[ée]|ont [ée]t[ée]|fut|furent)\s+rendus?(?P<oral3>\s+oralement)?\s+par\s*[:;]?\s*[—–\-‑]*\s*[/\n ]*\s*(?P<by3>.{0,160})"
    )
    _OPENER = re.compile(r"^(?P<name>The Chief Justice|L[ea] juge en chef(?:\s+[A-ZÀ-Ý][\w'’‑\-]+)?|L[ea] juge\s+[A-ZÀ-Ý][\w'’‑\-]+(?:\s+[A-ZÀ-Ý][\w'’‑\-]+)?|(?:Sir\s+)?[A-ZÀ-Ý][\w'’‑\-. ]{1,40}?,?\s*(?:C\.\s?J\.(?:\s?C\.)?|JJ?\.|JJ?(?=\s?[,:])))\s*,?\s*(?P<note>\([^)]{0,60}\))?\s*[.,:]?\s*(?:[—–\-‑]|$)", re.IGNORECASE)

    _PARA_NO = re.compile(r"^\s*(?:\[?\d{1,3}\]?)\s*\.?\s+(?=\S)")
    _COURT_OPENER = re.compile(r"(?i)^(?:the\s+court|la\s+cour)\s*[.:]?\s*[—–\-‑]")
    _LINE_OPENER = re.compile(
        r"(?m)^[ \t]*(?P<name>THE CHIEF JUSTICE|The Chief Justice|(?:Sir\s+)?(?:[A-Z]\.\s?){0,3}[A-ZÀ-Ý][A-Za-zÀ-ÿ'’‑\-]+(?:\s[A-ZÀ-Ý][A-Za-zÀ-ÿ'’‑\-]+)?,?\s*(?:C\.\s?J\.|J\.))"
        r"\s*(?P<note>\([^)\n]{0,60}\))?\s*[.:]?\s*[—–]"
    )

    _NUMBER_BEFORE_NAME = re.compile(r"^\s*(?:[IVXLC]{1,7}|\d{1,3})\.\s*(?=(?:[A-ZÀ-Ý][\w'’‑\-]+\s?){1,2},?(?:\s*(?:C\.\s?J\.?|J\.?))+\s*$)")
    _MID_LINE_OPENER = re.compile(r"(?<=[.;\d\]] )(?P<name>The Chief Justice|[A-ZÀ-Ý][A-Za-zÀ-ÿ'’‑\-]+,? (?:C\.\s?J\.|J\.)) ?[.:]? ?[—–]")

    def _opener_in(self, by: str, by_at: int):
        """The judge named at the start of a set of reasons. Tries the first lines after 'delivered by', skipping a
        paragraph number ('1. Wilson J.--') and running-header lines. Returns (name, note, offset) or None."""
        offset = 0
        tried = 0
        for raw_line in by.split("\n"):
            line = raw_line
            lead = len(line) - len(line.lstrip())
            body = line.lstrip()
            num = self._PARA_NO.match(body)
            if num:
                lead += num.end()
                body = body[num.end():]
            if body.strip():
                tried += 1
                opener = self._OPENER.match(body)
                if opener and len(opener.group("name")) < 45:
                    return opener.group("name"), _fold(opener.group("note") or ""), by_at + offset + lead
                if self._COURT_OPENER.match(body):
                    return "", "court", by_at + offset + lead
                if tried >= 4:
                    break
            offset += len(raw_line) + 1
        return None

    def opinions(self, parts: list[tuple[str, int, int, str | None]]) -> None:
        """Authors read from the opening of each set of reasons (the chunker's 'reasons' parts): mainly SCC reports,
        where the cover does not name the author. Only used when the cover gave no author.

        The kind of each set of reasons is stated only when the page states it: 'dissenting' from the printed note,
        'majority' when the reasons are the judgment of the Court or of more than half the panel, else 'other'."""
        if any(f.name == "author" for f in self.facts):
            return
        panel_size = len(self.all_facts("panel_judge")) or len(self.all_facts("header_judge"))
        number = 0
        delivered_seen = False
        for kind, start, end, _title in parts:
            if kind != "reasons":
                continue
            number += 1
            head = self.text[start : min(end, start + 900)]
            m = self._DELIVERED.match(head.lstrip())
            lead = len(head) - len(head.lstrip())
            seg_start = start + lead
            if not m:
                # the chunker may start the reasons at the judge's name, leaving 'The judgment of X and Y JJ.
                # (dissenting) was delivered by' as the last line before it
                pre = self.text[max(0, start - 500) : start]
                at = max(pre.rfind(w) for w in ("The judgment of", "The reasons of", "English version of", "Le jugement d", "Les motifs d", "Version française"))
                if at >= 0 and "\n\n\n" not in pre[at:]:
                    back = self._DELIVERED.match(pre[at:] + head)
                    if back:
                        g = "by" if back.group("by") is not None else "by2" if back.group("by2") is not None else "by3"
                        if abs(back.start(g) - (len(pre) - at)) <= lead + 3:
                            m = back
                            seg_start = start - (len(pre) - at)
            if m:
                who = m.group("who") or m.group("who3") or ""
                if re.search(r"(?i)court\s+of\s+(?!canada)|cour\s+d['’]|appellate|division|council|committee|lords|exchequer|\bbench\b", who):
                    continue  # a quoted "The judgment of the Court of Appeal was delivered by ...": another court
                by_group = "by" if m.group("by") is not None else "by2" if m.group("by2") is not None else "by3"
                by = m.group(by_group) or ""
                by_at = seg_start + m.start(by_group)
                delivered_seen = True
                is_court = bool(re.match(r"(?i)^(?:the\s+|this\s+)?court$|^la\s+cour$", _clean(who)))
                of_majority = bool(re.match(r"(?i)^the\s+majority\s+of\s+the\s+court\b", _clean(who)))
                if of_majority:
                    inner = re.search(r"\(([^()]*)\)", who)
                    who = inner.group(1) if inner else ""
                if m.group("oral") or m.group("oral2") or m.group("oral3"):
                    if not self.has("from_the_bench"):
                        self.add("from_the_bench", "yes", seg_start, seg_start + 60, "opinion:delivered-orally")
                if is_court and not self.has("by_the_court"):
                    self.add("by_the_court", "unanimous", seg_start, seg_start + 60, "opinion:judgment-of-the-court")
                found = self._opener_in(by, by_at)
                if found and not found[0] and not self.has("by_the_court"):
                    self.add("by_the_court", "unanimous", found[2], found[2] + 9, "opinion:the-court-opening")
                if found and found[0]:
                    name_raw, note, at = found
                    who_count = len(split_judges(who)) if who and not is_court else 0
                    if "dissent" in note or "dissid" in note or "dissent" in _fold(who) or "dissid" in _fold(who):
                        kind_ = "dissenting"
                    elif is_court or of_majority or (panel_size and who_count * 2 > panel_size):
                        kind_ = "majority"
                    else:
                        kind_ = "other"
                    pieces = split_judges(name_raw)
                    shared = " JJ." if re.search(r"JJ\.", name_raw) else ""
                    for piece in pieces:
                        p_at = self.text.find(piece, at, at + len(name_raw) + 5)
                        p_at = p_at if p_at >= 0 else at
                        self._opinion_author(piece if re.search(r"(?i)J\.|C\.J|Chief|chef|juge", piece) else piece + (shared or " J."), p_at, p_at + len(piece), kind_, number)
                if who and not is_court:
                    who_at = seg_start + (m.start("who") if m.group("who") else m.start("who3"))
                    authors = {f.attrs.get("key") for f in self.all_facts("author")}
                    who_clean = re.sub(r"\((?:dissenting|dissident)[^)]*\)", " ", who)
                    who_clean = re.sub(r"\band of (?=[A-ZÀ-Ý])", "and ", who_clean)
                    who_clean = re.sub(r"(?i),?\s*\b(?:dissenting|dissidents?)\b(?:\s+in\s+part)?,?", " ", who_clean)  # "Taschereau and Kellock JJ., dissenting,"  # "Fauteux C.J. and of Abbott, ..."
                    for piece in split_judges(who_clean):
                        p_at = self.text.find(piece, who_at, who_at + len(who) + 5)
                        p_at = p_at if p_at >= 0 else who_at
                        piece_ = piece.rstrip(" :")  # "Estey JJ:"
                        if re.match(r"(?i)^(?:the\s+)?chief justice$|^(?:le\s+|la\s+)?juge en chef$", piece_):
                            chiefs = [f for f in self.all_facts("panel_judge") if f.attrs.get("role") == "chief justice"]
                            if len(chiefs) == 1 and chiefs[0].attrs.get("key") not in authors:
                                c = chiefs[0]
                                self.add("concurring_judge", c.value, p_at, p_at + len(piece), "opinion:reasons-of", key=c.attrs.get("key", ""), role="chief justice", type="concurred", opinion=str(number))
                            elif len(chiefs) != 1:
                                self.flags.append("concurring:list-may-be-incomplete")  # the Chief Justice is not named
                            continue
                        marked = piece_ if re.search(r"J\.|C\.J|Chief|chef", piece_) else re.sub(r"\s+JJ?$", "", piece_) + " J."
                        name = judge_name(marked)
                        if not name:
                            self.flags.append("concurring:list-may-be-incomplete")  # a name in the list was not read
                        elif surname_key(name) not in authors:
                            self._add_judge("concurring_judge", marked, p_at, p_at + len(piece), "opinion:reasons-of", type="concurred", opinion=str(number))
                continue
            found = self._opener_in(head[lead:], start + lead)
            if found and found[0]:
                name_raw, note, at = found
                kind_ = "dissenting" if "dissent" in note or "dissid" in note else "other"
                self._opinion_author(name_raw, at, at + len(name_raw), kind_, number)
            elif found and not self.has("by_the_court"):
                self.add("by_the_court", "unanimous", found[2], found[2] + 9, "opinion:the-court-opening")
        if self.court == "SCC" and not delivered_seen:
            self._opinion_line_scan(parts)
        elif self.court == "SCC" and not self.has("by_the_court") and self.all_facts("author"):
            # "Fauteux, J.:-Pour les raisons données par M. le Juge Taschereau, je maintiendrais l'appel": a judge of the
            # panel, named in no 'judgment of ... was delivered by', who wrote a line of his own
            self._opinion_line_scan(parts, skip={f.attrs.get("key") for f in self.all_facts("concurring_judge")})
            panel = {f.attrs.get("key"): f for f in self.all_facts("panel_judge")}
            named = {f.attrs.get("key") for f in self.all_facts("author")} | {f.attrs.get("key") for f in self.all_facts("concurring_judge")}
            first = min((s_ for k_, s_, _e, _t in parts if k_ == "reasons"), default=len(self.text))
            for mid in self._MID_LINE_OPENER.finditer(self.text, max(0, first - 600)):
                # "... Ledoux v. Motors Supply Ltd. 13. The Chief Justice :-J'ai eu l'avantage ...": an opinion that
                # starts in the middle of a line, by a judge of the panel not yet accounted for
                raw = mid.group("name")
                if re.match(r"(?i)^the chief justice$", raw):
                    key = next((k for k, f in panel.items() if f.attrs.get("role") == "chief justice"), None)
                else:
                    name = judge_name(raw)
                    key = surname_key(name) if name else None
                if key in panel and key not in named:
                    self.flags.append("author:list-may-be-incomplete")
                    break
        authors = self.all_facts("author")
        # one judge wrote, nothing says otherwise and the Court spoke as one: these are the reasons of the Court
        if len(authors) == 1 and authors[0].attrs.get("type") == "other" and self.has("by_the_court"):
            authors[0].attrs["type"] = "majority"
        if self.court == "SCC" and authors and not delivered_seen and not self.has("by_the_court"):
            named = {f.attrs.get("key") for f in authors} | {f.attrs.get("key") for f in self.all_facts("concurring_judge")}
            if len(named) < len(self.all_facts("panel_judge")):
                # each judge wrote separately and not every judge of the panel was found at the head of an opinion
                self.flags.append("author:list-may-be-incomplete")
        if self.court == "SCC" and authors and "author:list-may-be-incomplete" not in self.flags:
            # the report says a judge of this panel delivered a judgment, and no reasons of that judge were found
            panel = {f.attrs.get("key") for f in self.all_facts("panel_judge")}
            have = {f.attrs.get("key") for f in authors}
            for m in re.finditer(r"(?:delivered|rendered) by (?:Mr\.? Justice )?([A-Z][\w'’\-]+(?: [A-Z][\w'’\-]+)?),? (?:C\.\s?J|J)\b", self.text):
                key = surname_key(m.group(1))
                if key in panel and key not in have:
                    self.flags.append("author:list-may-be-incomplete")
                    break
        if self.court == "SCC" and authors and "author:list-may-be-incomplete" not in self.flags:
            # the headnote names a dissenting judge of this panel ("Held (Judson J. dissenting)") whose reasons were not read
            panel = {f.attrs.get("key") for f in self.all_facts("panel_judge")} | {surname_key(f.value) for f in self.all_facts("header_judge")}
            have = {f.attrs.get("key") for f in authors} | {f.attrs.get("key") for f in self.all_facts("concurring_judge")}
            for m in _SCC_HEADNOTE_DISSENT.finditer(self.text):
                if any(surname_key(name) in panel and surname_key(name) not in have for name in m.group(1, 2, 3) if name):
                    self.flags.append("author:dissent-in-headnote-not-read")
                    break
            for m in re.finditer(r"\bHeld,?\s*\(([^()]{3,120}?),?\s+(?:dissenting|dissident)", self.text[:20000]):
                # "Held (Anglin C.J.C. and Smith J. dissenting)": each judge carries a title of his own
                for piece in split_judges(m.group(1)):
                    name = judge_name(piece if re.search(r"J\.|C\.\s?J", piece) else piece + " J.")
                    if name and surname_key(name) in panel and surname_key(name) not in have and "author:dissent-in-headnote-not-read" not in self.flags:
                        self.flags.append("author:dissent-in-headnote-not-read")

    def _opinion_line_scan(self, parts: list[tuple[str, int, int, str | None]], skip: set | None = None) -> None:
        """Old reports, where each judge's opinion starts with 'STRONG J.-' on its own line and the chunker gives one
        block. A name counts only when that judge is on the panel read from the cover."""
        panel = {f.attrs.get("key"): f for f in self.all_facts("panel_judge")}
        if not panel:
            return
        starts = [start for kind, start, _e, _t in parts if kind == "reasons"]
        lo = min(starts) if starts else self.zones.cover[1]
        number = 0
        for m in self._LINE_OPENER.finditer(self.text, lo):
            raw = m.group("name")
            note = _fold(m.group("note") or "")
            if re.match(r"(?i)per\s", raw.strip()):
                continue  # "Per Ritchie, C. J.—That neither...": a headnote line, not the start of his reasons
            if re.match(r"(?i)^the chief justice$", raw.strip()):
                key = next((k for k, f in panel.items() if f.attrs.get("role") == "chief justice"), None)
            else:
                name = judge_name(raw)
                key = surname_key(name) if name else None
            if not key or key not in panel or key in (skip or ()):
                continue
            if any(f.attrs.get("key") == key for f in self.all_facts("author")):
                continue
            number += 1
            kind_ = "dissenting" if "dissent" in note or "dissid" in note else "other"
            self._opinion_author(raw, m.start("name"), m.end("name"), kind_, 100 + number)
            for f in self.all_facts("author"):
                if f.start == m.start("name"):
                    f.rule = "opinion:line-scan"

    def _opinion_author(self, raw: str, start: int, end: int, kind: str, number: int) -> None:
        if re.match(r"(?i)^(?:the chief justice|l[ea] juge en chef)(?:\s+J\.)?$", _clean(raw).strip(" .")):
            chiefs = [f for f in self.all_facts("panel_judge") if f.attrs.get("role") == "chief justice"]
            if len(chiefs) == 1:
                c = chiefs[0]
                if not any(f.attrs.get("key") == c.attrs.get("key") and f.attrs.get("type") == kind for f in self.all_facts("author")):
                    self.add("author", c.value, start, end, "opinion:opening-line", key=c.attrs.get("key", ""), role="chief justice", type=kind, opinion=str(number), as_printed=_clean(raw))
            else:
                self.add("author", "The Chief Justice", start, end, "opinion:opening-line", key="chiefjustice", role="chief justice", type=kind, opinion=str(number))
            return
        numbered = self._NUMBER_BEFORE_NAME.match(raw)
        if numbered:  # "II. Le Dain J.--", "I.LAMER C.J. --": a paragraph number printed in front of the name
            raw = raw[numbered.end():]
            start += numbered.end()
        self._add_judge("author", raw, start, end, "opinion:opening-line", type=kind, opinion=str(number))

    def all_facts(self, name: str) -> list[Fact]:
        return [f for f in self.facts if f.name == name]

    # -- signature ---------------------------------------------------------------------------------------------

    def signature(self) -> None:
        lo = max(self.zones.cover[1], self.zones.body_end - 6000)
        hi = self.zones.body_end
        lines = _lines(self.text, lo, hi)
        for i, line in enumerate(lines):
            m = re.match(r"^[\"“«]\s*([^\"“”«»]{3,60}?)\s*[\"”»]\s*$", line.text)
            if not m or i + 1 >= len(lines):
                continue
            title = _fold(lines[i + 1].text).strip(" .")
            if not re.match(r"^(?:judge|juge|chief justice|juge en chef|associate chief justice|j\.?\s?a|j\.?\s?c\.?\s?a|c\.?\s?j|j\.?c\.?f|j\.?f\.?c|prothonotary|protonotaire|associate judge|juge adjointe?|case management judge|deputy judge|juge suppleant|juge responsable de la gestion de l'instance|j)$", title):
                continue
            name = _clean(m.group(1))
            if re.match(r"^[A-ZÀ-Ý]", name) and not re.search(r"\d", name):
                self.add("signature", name, line.start + m.start(1), line.start + m.end(1), "signature:quoted-name", key=surname_key(name), title=_clean(lines[i + 1].text))
        text_tail = self.text[lo:]
        m = _TRANSLATION.search(text_tail)
        if m and not self.has("translation"):
            self.add("translation", "yes", lo + m.start(), lo + m.end(), "signature:translation-note")

    # -- back sheet --------------------------------------------------------------------------------------------

    def back(self) -> None:
        if not self.zones.back:
            return
        lo, hi = self.zones.back
        lines = _lines(self.text, lo, hi)
        current: str | None = None
        blocks: list[tuple[str, list[_Line]]] = []
        for line in lines[1:]:
            folded = _fold(line.text)
            matched = None
            for pattern, name in _BACK_LABEL_RES:
                if pattern.match(folded):
                    matched = (name, None)
                    break
            if not matched and ":" in line.text and len(line.text) < 300:
                for pattern, name in _BACK_INLINE_RES:
                    m = pattern.match(folded)
                    if m:
                        rest = line.text.split(":", 1)[1].strip()
                        matched = (name, _Line(line.end - len(rest), line.end, rest))
                        break
            if matched:
                current = matched[0]
                blocks.append((current, [matched[1]] if matched[1] else []))
                continue
            if current is not None:
                blocks[-1][1].append(line)
        for name, body in blocks:
            if not body:
                continue
            if name == "back_docket":
                for line in body[:6]:
                    before = len(self.values_of("back_docket"))
                    upper = line.text.upper().replace("‑", "-").replace("–", "-").replace("\u00ad", "-")
                    for m in _DOCKET_RE.finditer(upper):
                        if m.group(0) not in self.values_of("back_docket"):
                            self.add("back_docket", m.group(0), line.start + m.start(), line.start + m.end(), "back:docket")
                    if self.court == "SCC" and len(self.values_of("back_docket")) == before:
                        for m in _SCC_DOCKET_RE.finditer(upper):
                            self.add("back_docket", m.group(1), line.start + m.start(), line.start + m.end(), "back:docket")
            elif name == "back_style_of_cause":
                if not self.has("style_of_cause"):
                    self.add("style_of_cause", _clean(" ".join(ln.text for ln in body[:6])), body[0].start, body[min(len(body), 6) - 1].end, "back:style-of-cause")
            elif name == "back_place_of_hearing":
                if not self.has("back_place_of_hearing"):
                    place = _clean(" ".join(ln.text for ln in body[:3]))
                    self.add("back_place_of_hearing", place, body[0].start, body[min(len(body), 3) - 1].end, "back:place-of-hearing")
            elif name == "back_date_of_hearing":
                if not self.has("back_hearing_date"):
                    for line in body[:4]:
                        for iso, s, e in find_dates(line.text):
                            self.add("back_hearing_date", iso, line.start + s, line.start + e, "back:date-of-hearing")
                        # "June 12 and 13, 2019", "12-14 June 2019": every day of the hearing, not only the first
                        for iso in hearing_days(line.text):
                            if iso not in self.values_of("back_hearing_date"):
                                self.add("back_hearing_date", iso, line.start, line.end, "back:date-of-hearing-range")
            elif name == "back_dated":
                if not self.has("back_dated"):
                    for line in body[:2]:
                        dates = find_dates(line.text)
                        if dates:
                            self.add("back_dated", dates[0][0], line.start + dates[0][1], line.start + dates[0][2], "back:dated")
                            break
            elif name in {"back_reasons_by", "back_concurred_by", "back_dissent_by", "back_bench_by"}:
                kind = {"back_reasons_by": "majority", "back_concurred_by": "concurred", "back_dissent_by": "dissenting", "back_bench_by": "majority"}[name]
                for line in body[:5]:
                    if len(line.text) > 120:
                        break
                    if _fold(line.text).strip(" .") in {"the court", "la cour"}:
                        continue
                    if not re.search(r"(?i)(?:\bJ\.?\s?A\.?|\bC\.?\s?J\.?|\bJ\.?\s?C\.?\s?A\.?|\bJJ?\.|\bP\.|\bA\.?\s?J\.?|\bC\.?M\.?J\.?|JUSTICE|JUGE|JUDGE|PROTHONOTARY|PROTONOTAIRE|OFFICER|TAXATEUR|LIQUIDAT)", line.text) and not (line is body[0] and len(line.text) < 40):
                        break
                    # "WOODS J.A. MACTAVISH J.A. BIRINGER J.A." on one line
                    # "OF THE HONOURABLE MR. JUSTICE MARTINEAU", "AND ORDER OF: ..." under the label: label words, not the name
                    lead = re.match(r"(?i)\s*(?:(?:and|et)\s+(?:orders?|judgments?|jugement|ordonnance)\b\s*)?(?:(?:of|by|de|par)\b\s*:?\s*)?(?=\S)", line.text)
                    line_text = line.text[lead.end():] if lead and re.match(r"(?i)\s*(?:and|et|of|by|de|par)\b", line.text) and not re.match(r"(?i)\s*de\s+[A-ZÀ-Ý]", line.text) else line.text
                    if not line_text.strip():
                        continue
                    pieces = re.findall(r"[^\s].*?(?:J\.?\s?A\.?|C\.?\s?J\.?(?:\s?A\.?)?|J\.?\s?C\.?\s?A\.?|J\.|JJ\.A\.)(?=\s+[A-ZÀ-Ý(]|\s*$)", line_text) or [line_text]
                    offset = line.start
                    for piece in pieces:
                        for sub in split_judges(piece) if re.search(r",| and | et ", piece) else [piece]:
                            at = self.text.find(sub, offset, line.end)
                            at = at if at >= 0 else line.start
                            self._add_judge("back_judge", sub, at, at + len(sub), "back:" + name[5:].replace("_", "-"), type=kind)
                            offset = at + len(sub)
            elif name in {"back_appearances", "back_solicitors"}:
                self._counsel(name, body)
                self._settle_two_role_labels()
            elif name == "back_written_submissions" and not self.has("counsel") and any(_SIDE.match(line.text) for line in body[:10]):
                self._counsel("back_appearances", body)  # "WRITTEN REPRESENTATIONS:" used as the appearances label
                self._settle_two_role_labels()
            elif name == "back_in_writing":
                pass
        # "Charles Gordon / Fiorillo Glavin Gordon / FOR THE RESPONDENT": a later line of a group that is printed
        # again under SOLICITORS OF RECORD, when the first name of the group is not, is the firm
        on_record = {_fold(f.value) for f in self.all_facts("solicitor")}
        previous: Fact | None = None
        for f in self.all_facts("counsel"):
            same_group = previous is not None and previous.attrs.get("side_as_printed") == f.attrs.get("side_as_printed") and f.start is not None and previous.end is not None and f.start - previous.end < 4
            shared = previous is not None and set(_fold(f.value).split()) & set(_fold(previous.value).replace(",", " ").split()) - {"and", "et", "mr.", "ms.", "me"}
            if same_group and shared and len(f.value.split()) >= 3 and f.attrs.get("kind") == "person" and _fold(f.value) in on_record and _fold(previous.value) not in on_record:
                f.attrs["kind"] = "firm"
            previous = f
        for name, body in blocks:
            if name == "back_in_writing" and not self.has("in_writing"):
                # the label line itself carries the fact
                pass
        back_text = self.text[lo:hi]
        m = re.search(r"(?i)(?:motion|requ[êe]te)\s+(?:in\s+writing\s+)?(?:dealt\s+with|considered|[ée]crite\s+(?:jug[ée]e|examin[ée]e|trait[ée]e)|jug[ée]e\s+sur\s+dossier)[^\n]{0,80}?(?:in\s+writing|without\s+(?:the\s+)?appearance|sans\s+comparution|sur\s+dossier)", back_text)
        if m and not self.has("in_writing"):
            self.add("in_writing", "yes", lo + m.start(), lo + m.end(), "back:in-writing")

    _ROLE_ALONE = re.compile(r"(?i)^(?:the\s+)?(?P<side>applicants?|respondents?|appellants?|plaintiffs?|defendants?|interveners?|intervenors?|demandeurs?|demanderesses?|d[ée]fendeurs?|d[ée]fenderesses?|appelante?s?|intim[ée]e?s?)(?P<own>\s+in\s+(?:(?:his|her|their)\s+)?own\s+right|\s+in\s+person)?\s*[:.]?$")

    _LOOKS_LIKE_A_PERSON = re.compile(
        r"^(?!.*\b(?:Canada|Commission|Association|Corporation|Inc|Ltd|Limited|Board|Agency|Minister|Attorney|Union|Nation|Band|Company|Society|Council|LLP|Office|Department|Group|Court)\b)"
        r"(?:Mr\.|Ms\.|Mrs\.|Me|Dr\.)?\s*[A-ZÀ-Ý][\w.'’\-]+(?: [A-ZÀ-Ý][\w.'’\-]*){1,3}(?:,? (?:Q\.?C|K\.?C|c\.r)\.?)?$"
    )
    # "The Appellant, on his own behalf": a side label of its own line, for the name above it
    _ROLE_OWN_BEHALF = re.compile(r"(?i)^(?:the\s+)?(?P<side>applicants?|respondents?|appellants?|plaintiffs?|defendants?)\s*,?\s+(?P<own>on\s+(?:his|her|their|its)\s+own\s+behalf|self[- ]represented)\s*\.?$")

    # "(ON HIS OWN BEHALF)" or "(SELF-REPRESENTED)" printed alone on the line under a side label
    _OWN_BEHALF_LINE = re.compile(r"(?i)^\(?\s*(?:(?:on|own)\s+(?:his|her|their|its)\s+own\s+behalf|self[- ]represent(?:ed|ing)|in\s+person|pour\s+(?:lui|elle)[- ]m[êe]me|en\s+personne)\s*\)?\.?$")

    def _settle_two_role_labels(self) -> None:
        """"For the moving party, defendants": the label holds two roles. The side is the one the cover uses for a
        party; when the cover settles nothing, the side read is left as it is and counsel is flagged."""
        cover_roles = {f.attrs.get("role") for f in self.facts if f.name == "party"}
        for f in self.facts:
            if f.name not in ("counsel", "solicitor") or f.attrs.get("two_roles_checked"):
                continue
            roles = _label_roles(f.attrs.get("side_as_printed") or "")
            if len(roles) < 2:
                continue
            f.attrs["two_roles_checked"] = "yes"
            on_cover = [r for r in roles if r in cover_roles]
            if len(on_cover) == 1:
                f.attrs["side"] = on_cover[0]
            elif "counsel:label-holds-two-roles" not in self.flags:
                self.flags.append("counsel:label-holds-two-roles")

    def _counsel(self, name: str, body: list[_Line]) -> None:
        """Names under APPEARANCES / SOLICITORS OF RECORD, each with the side printed for it.

        Two page layouts exist for a side printed at the end of a name line: on the first name of its group
        ('A FOR X / B / C FOR Y / D') or on the last ('A / B FOR X / C / D FOR Y'). Lines before the first such
        label prove the second layout; a name line after the last label proves the first. When neither proof is on
        the page, a name between two labels keeps no side and the decision is flagged."""
        fact = "counsel" if name == "back_appearances" else "solicitor"
        party_names = {_fold(p.value) for p in self.all_facts("party")}
        party_tokens = [set(re.findall(r"[a-z]{3,}", pn)) for pn in party_names]
        pending: list[_Line] = []
        last_side: tuple[str, str] | None = None  # set once a line carries its side at its end ("X FOR THE PLAINTIFF")
        mode: str | None = None  # 'last' = the side is printed on the last name of each group
        carried: list[Fact] = []  # names given the side of the label line above them, since the last label
        doubtful: list[Fact] = []
        after_label = False
        wrapped = False  # the side label above ran on to this line
        connective = re.compile(r"(?i)(?:\b(?:of|and|the|et|de|du|des|for)|[,&])$")
        prev_label = False
        for index, line in enumerate(body[:80]):
            right_under_label, prev_label = prev_label, False
            if fact == "counsel" and len(re.findall(r"(?i)\S\s+(?:for|pour)\s+(?:the\s+|la\s+|le\s+|les\s+|l['’])?(?:applicant|respondent|appellant|plaintiff|defendant|interven|demande|d[ée]fende|intim|appelant)", line.text)) >= 2:
                # "David Roberts for the Respondent Fiona Keith for the Intervenor": two names and sides on one line
                if "counsel:line-may-hold-two-names" not in self.flags:
                    self.flags.append("counsel:line-may-hold-two-names")
            if wrapped or re.match(r"^(?:of|the|de|du|des)\s", line.text):
                if wrapped and name == "back_appearances" and re.match(r"^(?:Mr\.|Ms\.|Mrs\.|Me|Dr\.)?\s*[A-ZÀ-Ý][a-zà-ÿ.]+\s+[A-ZÀ-Ý]", line.text) and "counsel:unreadable-line" not in self.flags:
                    self.flags.append("counsel:unreadable-line")  # may be a name printed beside the rest of the label
                wrapped = bool(connective.search(line.text.strip()))
                continue
            if _BACK_MARK.match(line.text) or re.match(r"(?i)^(?:federal court|cour f[ée]d[ée]rale)", line.text):
                break
            if re.match(r"^\[\d{1,3}\]", line.text.strip()):
                break  # "[1] The claimed relief is reproduced ...": the decision's footnotes start after the sheet
            folded = _fold(line.text)
            if re.fullmatch(r"\([^()]*\b(?:plaintiffs?|defendants?|appellants?|respondents?|applicants?)\b[^()]*\)", folded.replace("’", "'")):
                continue  # "(DEFENDANT BY COUNTERCLAIM)" under a party's name: a role, not a person
            institution = re.search(r"attorney general|procureur|minist|commission|agency|agence|department|ministere|office|bureau|council|conseil|board|tribunal|government|gouvernement|\b(?:inc|ltd|ltee|corp|llp|limited)\b", folded)
            nxt = body[index + 1].text.strip() if index + 1 < len(body) else ""
            own_record = not right_under_label or bool(self._PLACE_LINE.match(nxt) or _SIDE.match(nxt))  # under a label it may only say which party the label is for
            if fact == "solicitor" and institution and own_record and (folded in party_names or any(len(folded) > 8 and folded in pn for pn in party_names)):
                pass  # 1.39.0: "Attorney General of Canada / For The Respondent" where the respondent is the Attorney General: its own solicitor, not a name to skip
            elif folded in party_names or any(len(folded) > 8 and folded in pn for pn in party_names):
                if name == "back_appearances" and not after_label and folded in party_names and not self.has("self_represented") and self._LOOKS_LIKE_A_PERSON.match(line.text.strip()) and not re.search(r"attorney general|procureur|minister|ministre|majesty|majeste|canada|commission|agency|agence|\b(?:inc|ltd|ltee|corp|llp|limited)\b", folded):
                    # "Clotilde Bérubé / FOR THE APPELLANT" where she is the appellant: a party appearing in person
                    label = _SIDE.match(body[index + 1].text) if index + 1 < len(body) else None
                    self.add("self_represented", (_side_role(label.group("side")) if label else "") or "yes", line.start, line.end, "back:party-appears-in-person")
                continue  # the party's name printed under "For the Applicant"
            tokens = set(re.findall(r"[a-z]{3,}", folded)) - {"and", "the", "for"}
            if after_label and line.text.upper() == line.text and len(tokens) >= 2 and any(len(tokens & pt) * 3 >= len(tokens) * 2 for pt in party_tokens):
                continue  # the party's name in capitals under its "FOR THE ..." line
            m = _SIDE.match(line.text)
            own = _SIDE_OWN.match(line.text)
            alone = self._ROLE_ALONE.match(line.text.strip()) or self._ROLE_OWN_BEHALF.match(line.text.strip())
            if m or own or alone:
                side = _side_role(m.group("side") if m else own.group("side") if own else alone.group("side"))
                self_rep = bool(_SELF_REP.search(line.text)) or bool(alone and alone.group("own"))
                if fact == "counsel" and m and line.text.rstrip().endswith(",") and index + 1 < len(body) and re.search(r"(?i)\b(?:on|own)\s+(?:his|her|their|its)\s+own\s+behalf\b(?!,?\s+and\s+on\s+behalf\b)", body[index + 1].text):
                    self_rep = True  # "For The Plaintiff, / OWN HIS OWN BEHALF": the label runs on and says the party appears alone
                if fact == "counsel" and m and index + 1 < len(body) and self._OWN_BEHALF_LINE.match(body[index + 1].text.strip()) and (body[index + 1].text.strip().startswith("(") or not (index + 2 < len(body) and _SIDE.match(body[index + 2].text))):
                    # not when a bare "Self Represented" stands straight above the next side label: it belongs to that one
                    self_rep = True  # "For The Applicant / (ON HIS OWN BEHALF)": the line under the label says the party appears alone
                if right_under_label and not pending and f"{fact}:side-labels-in-a-row" not in self.flags:
                    # "JUSTICE CANADA / FOR THE APPLICANTS / For The Respondent": every name sits above the first label, so which side each belongs to is not shown
                    self.flags.append(f"{fact}:side-labels-in-a-row")
                for item in pending:
                    self._emit_counsel(fact, item, side, _clean(line.text), self_rep)
                pending = []
                last_side = None
                carried = []
                after_label = True
                prev_label = True
                # "FOR THE RESPONDENT, / ATTORNEY GENERAL OF CANADA": the label runs on to the next line
                wrapped = fact == "counsel" and bool(m) and line.text.rstrip().endswith(",")
                if m and m.group("open") is not None:
                    # "For the Appellant (John Susin, President of Trevor / Nicholas Construction ...": a note in brackets
                    # runs on to the next lines, which are not names; the names after it can't be placed safely
                    if f"{fact}:side-note-runs-on" not in self.flags:
                        self.flags.append(f"{fact}:side-note-runs-on")
                    wrapped = True
                continue
            under_label = after_label
            after_label = False
            inline = re.search(r"(?i)\s+((?:counsel\s+)?FOR\s+(?:THE\s+)?[A-Za-zÀ-ÿ ,/'’\-()]+|POUR\s+(?:LA\s+|LE\s+|LES\s+|L['’])[A-Za-zÀ-ÿ ,/'’\-()]+|ON\s+(?:HIS|HER|THEIR|ITS)\s+OWN\s+BEHALF)$", line.text)
            if inline and not re.search(r"\b(?:for|FOR|pour|POUR)\b", line.text[: inline.start()]) and inline.start() > 2:
                side_text = re.sub(r"(?i)^(?:counsel\s+)?(?:for\s+(?:the\s+)?|pour\s+(?:la\s+|le\s+|les\s+|l['’])?)", "", inline.group(1))
                side = _side_role(side_text)
                item = _Line(line.start, line.start + inline.start(), line.text[: inline.start()].strip())
                own_name = _fold(re.sub(r"(?i)^(?:Mr\.?|Ms\.?|Mrs\.?|Mme|M\.|Dr\.?)\s+", "", item.text))
                if name == "back_appearances" and len(own_name) > 5 and any(own_name == pn or (len(own_name) > 8 and own_name in pn) for pn in party_names):
                    # "Éric Mancheron for the defendant" where he is the defendant: a party appearing for himself
                    if not self.has("self_represented") and not re.search(r"attorney general|procureur|minister|ministre|majesty|majeste|canada|commission|agency|agence", own_name):
                        self.add("self_represented", side or "yes", item.start, item.end, "back:party-appears-in-person")
                    last_side = None
                    continue
                wrapped = bool(connective.search(inline.group(1).strip()))
                if mode is None:
                    mode = "last" if pending else "open"
                if mode == "last":
                    for prior in pending:
                        self._emit_counsel(fact, prior, side, _clean(inline.group(1)), False)
                else:
                    # names carried under the label above, now followed by another label: either reading fits
                    doubtful.extend(carried)
                pending = []
                carried = []
                self._emit_counsel(fact, item, side, _clean(inline.group(1)), bool(_SELF_REP.search(line.text)))
                last_side = (side, _clean(inline.group(1))) if mode != "last" else None
                continue
            if _SELF_REP.search(line.text) or re.fullmatch(r"\((?:for|pour)\s+[^()]{2,30}\)", folded):
                if last_side is not None:
                    for f in reversed(self.facts):
                        if f.name == fact and f.attrs.get("side") == last_side[0]:
                            f.attrs["self_represented"] = "yes"
                            break
                else:
                    for item in pending:
                        self._emit_counsel(fact, item, "", _clean(line.text), True)
                    if fact == "counsel" and not pending and re.match(r"(?i)^(?:self[-‑ ]represented|unrepresented)\.?$", line.text.strip()) and not self.has("self_represented") and not any(f.name == "counsel" and f.attrs.get("self_represented") for f in self.facts):
                        # "SELF-REPRESENTED" on a line of its own with no name: the mark is kept; the side only when the
                        # label can be no other one (the next line, and no label straight above)
                        below = next((_SIDE.match(b.text) for b in body[index + 1 : index + 2] if _SIDE.match(b.text)), None)
                        self.add("self_represented", (_side_role(below.group("side")) if below and not under_label else "") or "yes", line.start, line.end, "back:self-represented-line")
                    pending = []
                continue
            if last_side is not None:
                before = len(self.facts)
                self._emit_counsel(fact, line, last_side[0], last_side[1], False)
                carried.extend(self.facts[before:])
                continue
            if fact == "counsel" and re.search(r"[a-zà-ÿ.]\s+(?:FOR|POUR)\s+(?:THE\s+|LES?\s+|LA\s+)?[A-ZÀ-Ý]", line.text) and "counsel:unreadable-line" not in self.flags:
                # "Mr. Tom Hart FOR THE INTERVENERS LFA District 34 Lobster Committee ...": a side the reader could not take
                self.flags.append("counsel:unreadable-line")
            pending.append(line)
        if fact == "counsel":
            left = [p for p in pending if self._LOOKS_LIKE_A_PERSON.match(p.text.strip()) and not self._NOT_COUNSEL.match(p.text) and not self._PLACE_LINE.match(p.text)]
            if left or any(f.name == "counsel" and f.attrs.get("kind") == "person" and not f.attrs.get("side") and not f.attrs.get("self_represented") and not f.attrs.get("side_uncertain") and not re.search(r"(?i)\b(?:for|pour)\b", f.attrs.get("side_as_printed") or "") for f in self.facts):
                # a name with no side label the reader knows ("DÉBITRICE JUDICIAIRE"), or a label it could not place
                if "counsel:side-uncertain" not in self.flags:
                    self.flags.append("counsel:side-uncertain")
        if doubtful and (fact == "counsel" or not carried):
            # a name between two labels: the label may belong to the first, the last or the middle name of a group
            for f in doubtful:
                f.attrs["side_uncertain"] = "yes"
                f.attrs["side"] = ""
            if fact == "counsel":
                self.flags.append("counsel:side-uncertain")

    _NOT_COUNSEL = re.compile(
        r"(?i)^(?:n\s?/\s?a|none|nil|aucune?|and|et|co-?counsel|(?:and\s+)?(?:plaintiffs?|defendants?|applicants?|respondents?|appellants?)\s+(?:by|to|in|on)\s+.*|no\s+one\b.*|no\s+appearance.*|no\s+(?:written\s+)?(?:representations?|submissions?)\b.*|failed\s+to\s+appear.*|did\s+not\s+appear.*|self[- ]represent(?:ed|ing)\b.*|unrepresented\b.*|n['’]a\s+pas\s+comparu.*|not\s+(?:present|appearing|represented)\b.*|non\s+repr[ée]sent[ée]e?s?\b.*|absente?s?|personne|\(.*\)|(?:the\s+)?(?:applicants?|respondents?|appellants?|plaintiffs?|defendants?|interveners?)|"
        r"(?:for|pour)\s+(?:the\s+|l[ae]s?\s+)?.*|(?:barristers?|solicitors?|avocats?)\b.*)$"
    )
    _PLACE_LINE = re.compile(
        r"^[A-ZÀ-Ý][\w.'’\- ]{1,30}(?:,\s*|\s*\(|\s+(?=[A-Z]{2}$))(?:(?i:Ontario|Qu[ée]bec|British Columbia|Colombie-Britannique|Alberta|Manitoba|Saskatchewan|Nova Scotia|Nouvelle-[ÉE]cosse|"
        r"New Brunswick|Nouveau-Brunswick|Newfoundland(?: and Labrador)?|Terre-Neuve(?:-et-Labrador)?|Prince Edward Island|Yukon|Nunavut|Northwest Territories)|"
        r"ON|QC|BC|AB|MB|SK|NS|NB|NL|PE|PEI|YT|NT|NU|Ont\.?|Qu[ée]\.?|Alta\.?|Man\.?|Sask\.?|B\.\s?C\.|N\.\s?S\.|N\.\s?B\.|P\.\s?E\.\s?I\.)\)?\.?$"
    )

    # "Karen Gainer, QC" is Queen's Counsel, not a town in Quebec: two or three name words, none of them a place word
    _QC_PERSON = re.compile(r"^(?!.*\b(?:Montr[ée]al|Qu[ée]bec|Laval|Gatineau|Sherbrooke|Longueuil|Rivi[èe]res?|Saint\w*|Sainte\w*|St|Ste|Ville|Mont|Lac|Val|City|Hull|Trois|Les|La|Le|Baie|Pointe|Rouyn|Port|Cap|Sept|Sault|New|Fort|Grand|Grande|North|South|West|East|Notre|Sorel|Salaberry|Vaudreuil|Deux|Haut|Bois|Mont-\w+|Sainte?-\w+|[A-Z][\w]*-[A-Z][\w\-]*)\b)[A-ZÀ-Ý][\w.'’\-]*(?: [A-ZÀ-Ý][\w.'’\-]*){1,3}(?:,\s*|\s+(?=Q\.?C\.?$|K\.?C\.?$))(?:Q\.?C|K\.?C|c\.r)\.?$")

    def _emit_counsel(self, fact: str, item: _Line, side: str, side_as_printed: str, self_rep: bool) -> None:
        value = re.sub(r"(?i),?\s+(?:and|et)$|^(?:and|et)\s+", "", _clean(item.text).strip(" ,")).strip(" ,")
        value = re.sub(r"\s+(?:AND\s+)?(?:PLAINTIFFS?|DEFENDANTS?)\s+BY\s+COUNTERCLAIM$", "", value)  # second half of the side label
        if fact == "counsel" and self_rep:
            value = re.sub(r"(?i),?\s+(?:the\s+)?(?:appellant|respondent|applicant|plaintiff|defendant)s?$", "", value)  # "Mr. Ian Brown Appellant on his own behalf"
        if fact == "counsel" and "/" in value and all(len(part.split()) >= 2 for part in value.split("/")):
            at = item.start
            for part in value.split("/"):  # "Jamie Mills / Adrian Howard / Chantal Saunders"
                p_at = self.text.find(part.strip(), at, item.end)
                p_at = p_at if p_at >= 0 else item.start
                self._emit_counsel(fact, _Line(p_at, p_at + len(part.strip()), part.strip()), side, side_as_printed, self_rep)
                at = p_at + len(part.strip())
            return
        if fact == "solicitor":
            # two or three sheet lines run together: "Dentons Canada LLP Toronto, Ontario", "Micheal Crane Barrister &
            # Solicitor Toronto, Ontario": the town and the "Barrister and Solicitor" mark are not part of the name
            had_mark = False
            town = re.search(r"\s+(?:(?:St\.?|Ste\.?|Saint|Sainte|Thunder|Niagara|Sault|Pointe|North|West|New|Prince|Fort|Grande?|Red|Medicine|Swift|Trois|Quebec|Port|Rouyn|Mont)[ -])?[A-ZÀ-Ý][\w'’\-]+,\s+(?:Ontario|Qu[ée]bec|British Columbia|Colombie-Britannique|Alberta|Manitoba|Saskatchewan|Nova Scotia|Nouvelle-[ÉE]cosse|New Brunswick|Nouveau-Brunswick|Newfoundland(?: and Labrador)?|Terre-Neuve(?:-et-Labrador)?|Prince Edward Island|Yukon|Nunavut|Northwest Territories|ON|QC|BC|AB|MB|SK|NS|NB|NL|PE)\.?$", value)
            town = town or re.search(r"\s+[A-ZÀ-Ý][\w'’\-]+,?\s*\((?:Ontario|Qu[ée]bec|British Columbia|Colombie-Britannique|Alberta|Manitoba|Saskatchewan|Nova Scotia|Nouvelle-[ÉE]cosse|New Brunswick|Nouveau-Brunswick)\)$", value)
            rest = value[: town.start()].strip(" ,") if town else ""
            # 1.39.0: a short place line ("Richmond Hill, Ontario") is left alone; a name of two words or more, or one
            # with a firm or office word, before the town ("MLT Aikins LLP Calgary, Alberta") has the town taken off
            if town and town.start() > 1 and (len(rest.split()) >= 2 or re.search(r"(?i)\b(?:llp|inc|law|office|department|justice|canada)\b", rest)) and not (self._PLACE_LINE.match(value) and len(rest.split()) < 2):
                value = rest
            mark = re.search(r"(?i),?\s+(?:barristers?|avocate?s?)\s*(?:&|and|et|/)\s*(?:solicitors?|procureurs?)\.?$", value)
            if mark and mark.start() > 1:
                value = value[: mark.start()].strip(" ,")
                had_mark = True
            if had_mark:
                self.add("solicitor_mark", "barrister and solicitor", item.start, item.end, "back:solicitors-of-record-mark", side=side)
            at = self.text.find(value, item.start, item.end)
            if at >= 0:
                item = _Line(at, at + len(value), value)
            value = re.sub(r"(?:\s|Â|\u00a0)+$", "", value)  # 1.41.0: "Deputy Attorney General of CanadaÂ Â Â ..." (spaces read in the wrong code page)
            value = re.sub(r"(?i),\s*(?:counsel|lawyer|avocate?|solicitor|attorney)$", "", value).strip(" ,")  # 1.41.0: "Martine Nantel, Counsel"
            if re.fullmatch(r"(?i)and|et|-", value):
                return  # 1.41.0: a joining word on its own line, not a name
            last = next((f for f in reversed(self.facts) if f.name == "solicitor"), None)
            if last is not None and re.fullmatch(r"(?i)(?:general\s+)?(?:of|du)\s+canada", value) and re.search(r"(?i)\bdeputy\s+attorney(?:\s+general)?$", last.value):
                last.value = f"{last.value} {value}"  # 1.41.0: "DEPUTY ATTORNEY GENERAL" / "OF CANADA": one name over two lines
                last.end = item.end
                return
            if re.search(r"\d", value) or re.fullmatch(r"(?i)n\s?/\s?[ao]|none|nil|aucune?|s\.?o\.?|\([^()]*\)|company representative|professional corporation|self[- ]represented", value):
                return  # "28 Route 132 ouest", "1400-350 7 Ave. SW", "N/A": an address line or no solicitor, not a name
        if not value or len(value) > 120:
            return
        pair = re.match(r"^(?P<a>[A-ZÀ-Ý][\w.'’\-]*(?: [A-ZÀ-Ý][\w.'’\-]*){1,3}) (?:and|et) (?P<b>[A-ZÀ-Ý][\w.'’\-]*(?: [A-ZÀ-Ý][\w.'’\-]*){1,3})$", value)
        if fact == "counsel" and pair and not re.search(r"(?i)\b(?:llp|inc|ltd|associates|company|canada)\b", value):
            for g in ("a", "b"):
                at = item.start + item.text.find(pair.group(g)) if pair.group(g) in item.text else item.start
                self._emit_counsel(fact, _Line(at, at + len(pair.group(g)), pair.group(g)), side, side_as_printed, self_rep)
            return
        if fact == "counsel" and len(re.findall(r"[A-Za-zÀ-ÿ]+", re.sub(r"\([^()]*\)", " ", value))) < 2:
            if re.search(r"[A-Za-zÀ-ÿ]{3}", value) and not self._NOT_COUNSEL.match(value):
                self.flags.append("counsel:unreadable-line")
            return
        if fact == "counsel" and value.upper() == value and re.search(r"\b(?:INC|LTD|LT[ÉE]E|LIMITED|LIMIT[ÉE]E|CORP|CORPORATION|CO|COMPANY|COMPAGNIE|LLC|PLC|GMBH|S\.A|AG|N\.V|B\.V)\.?$", value):
            return  # a party's name printed in capitals inside the appearances block ("JIM BEAM BRANDS CO.")
        if fact == "counsel" and re.search(r"(?i)\((?:himself|herself|themselves|lui-m[êe]me|elle-m[êe]me)\)$", value):
            return  # "Vaudreuil-Dorion, Quebec (himself)": the address line of a party appearing in person
        if fact == "counsel" and re.match(r"(?i)^(?:self[- ]represent(?:ed|ing)|unrepresented)\b", value) and not self.has("self_represented"):
            # "SELF-REPRESENTED" under a side label: no name to store, but the party appears alone
            self.add("self_represented", side or "yes", item.start, item.end, "back:self-represented-line")
        if fact == "counsel" and (re.search(r"\d", value) or self._NOT_COUNSEL.match(value) or (self._PLACE_LINE.match(value) and not self._QC_PERSON.match(value)) or not re.search(r"[A-Za-zÀ-ÿ]{2}", value)):
            return  # a phone number, a city, "N/A", a role word: not a person appearing
        kind = "person"
        folded = _fold(value)
        if re.search(r" & | et associ|\bcompany\b|\bassoci[ée]s\b", folded) or re.search(r"\b(?:llp|l\.l\.p|s\.e\.n\.c\.r\.l|srl|s\.r\.l|law office|law firm|law corporation|associates|avocats|barristers|solicitors|legal (?:aid|services|clinic)|cabinet|& |lawyers|professional corporation|inc\.?$)", folded):
            kind = "firm"
        elif re.search(r"(?:\blaw|\bchambers|\blaw group|\bgroup|\bpc|\bs\.e\.n\.c\.?|\blawyers|\battorneys)$|^(?:office of|legal services|bureau d)|\baffaires juridiques\b|\bdirectorate\b|\bintellectual property law\b", folded):
            kind = "firm"  # "Lehal Law", "Hunter Litigation Chambers", "Bellissimo Law Group PC", "Office of the ...": an office, not a person
        elif fact == "solicitor" and re.search(r"\b(?:law|legal|clinic|centre|center|office|department|branch|services|corp|corporation|inc|attorneys|associates|lawyers|droit)\b", folded):
            kind = "firm"  # 1.41.0: "Aboriginal Law Centre", "YOUSSEFI LAW PROFESSIONAL CORP.", "Law Branch": an office, not a person
        if re.search(r"attorney general|procureur general|procureure generale|department of justice|ministere de la justice|deputy attorney|sous-procureur", folded):
            kind = "government"
        if fact == "solicitor" and kind == "person" and re.fullmatch(r"(?i)ON|QC|BC|AB|MB|SK|NS|NB|NL|PE|Ontario|Qu[ée]bec|Alberta|Manitoba|Saskatchewan|Toronto|Ottawa|Montr[ée]al|Vancouver|Calgary|Edmonton|Winnipeg|Halifax|Mississauga|Hamilton|Victoria|Regina|Saskatoon|Gatineau|Laval|Longueuil|Brampton|Markham|Kitchener|London|Windsor|Fredericton|Moncton|Charlottetown|Canada", value.strip(" .")):
            kind = "place"  # 1.41.0: "Ottawa", "ON" on a line of its own
        if fact == "solicitor" and re.match(r"^[A-ZÀ-Ý][\w'’.\- ]+,\s*(?:[A-Z][\w .]+|\([^)]+\))$", value) and kind == "person" and not re.search(r"(?i)q\.c\.|k\.c\.|c\.r\.", value) and self._PLACE_LINE.match(value):
            kind = "place"  # "Toronto, Ontario" (not "Bertrand, Deslauriers", a firm of two surnames)
        if re.match(r"(?i)^(?:counsel|attorneys?|barristers?|solicitors?|avocats?|lawyers?|barrister\s*(?:&|and)\s*solicitor|avocate?s?)(?:\s*(?:&|and|et)\s*(?:solicitors?|procureurs?))?$", value) or re.match(r"^[A-ZÀ-Ý][\w'’.\- ]+\s*\((?:Ontario|Qu[ée]bec|Quebec|Alberta|Manitoba|Saskatchewan|Colombie-Britannique|British Columbia|Nouvelle-[ÉE]cosse|Nova Scotia|Nouveau-Brunswick|New Brunswick)\)$", value):
            kind = "place" if "(" in value else "label"
        if fact == "counsel" and kind == "firm" and re.search(r"(?i)&|\bassociates\b|\bllp\b|\blaw\b|\bcompany\b|\binc\b|\bltd\b|\blimited\b", value) and not re.search(r"(?i)^(?:Me|Mr\.?|Ms\.?|Mrs\.?|Dr\.?)\s", value):
            return  # 1.39.0: "Thomas McPherson & Associates" under APPEARANCES: the firm, not a lawyer who appeared
        if fact == "solicitor" and re.match(r"(?i)^(?:barristers?|avocate?s?|lawyers?)\b", value):
            kind = "label"  # "Barrister and Solicitor Toronto, Ontario" (two lines run together): a lawyer's mark, not a name
        if kind == "label":
            if fact == "solicitor":
                # kept as a mark only: the side has a lawyer on record (used to confirm counsel; not a name)
                self.add("solicitor_mark", value, item.start, item.end, "back:solicitors-of-record-mark", side=side)
            return
        extra: dict[str, str] = {}
        if fact == "counsel" and kind == "person":
            words = [w for w in re.sub(r"(?i)\b(?:me|mr|ms|mrs|mme|dr|q\.?c|k\.?c|c\.?r|ll\.?b)\b\.?", " ", value).replace(",", " ").split() if len(w.strip(".")) >= 2 and w[:1].isupper() and w.lower().strip(".") not in {"van", "der", "den", "von", "del", "des", "ste", "de", "la", "le", "du", "da", "di", "el", "al", "st", "jr", "sr"}]
            if len(words) >= 4 or re.search(r"\b[A-Z]{2,}\s+(?:INC|LTD|CORP|LLP)\b\.?", value):
                extra["may_hold_two_names"] = "yes"
                self.flags.append("counsel:line-may-hold-two-names")
        if any(f.name == fact and f.value == value and (f.attrs.get("side") or "") == (side or "") for f in self.facts):
            return  # the same name for the same side printed again (a second back sheet for joined files)
        self.add(fact, value, item.start, item.end, "back:" + ("appearances" if fact == "counsel" else "solicitors-of-record"), side=side, kind=kind, side_as_printed=side_as_printed, self_represented="yes" if self_rep else "", **extra)

    # -- derived -----------------------------------------------------------------------------------------------

    def derived(self) -> None:
        if not self.has("party_name"):
            # parties read by the SCC and other cover rules: one name per block, as stored in "party"
            for f in list(self.all_facts("party")):
                self.add("party_name", f.value, f.start, f.end, "cover:block", role=f.attrs.get("role", ""))
        # SCC: "* Major J. took no part in the judgment." under the Coram line. The judge stays in the list as
        # printed and is marked, so that a list of who decided can leave the judge out.
        if self.court == "SCC":
            head = self.text[:12000] + "\n" + self.text[-4000:]  # the note sits under the Coram line or at the very end
            name = r"[A-ZÀ-Ý][\w'’‑\-]+(?: [A-ZÀ-Ý][\w'’‑\-]+)?"
            title = r"(?:C\.\s?J\.(?:\s?C\.)?|JJ?\.)"
            notes = list(re.finditer(rf"(?P<who>The Chief Justice|(?:{name}(?:[ \t]+{title})?(?:[ \t]*,[ \t]*|[ \t]+and[ \t]+))*{name}[ \t]*,?[ \t]*{title})[ \t]*,?[^.\n]{{0,50}}?[ \t]*took\s+no\s+part\s+in\s+the\s+(?:judgment|decision)|(?P<qui>L[ea]s?\s+juges?(?:\s+en\s+chef)?\s+{name}(?:\s+et\s+{name})?)\s+n['’]ont?\s+pas\s+(?:pris\s+part|particip[ée])\s+au\s+jugement", head))
            marked = False
            for note in notes:
                who = note.group("who") or note.group("qui") or ""
                keys = {surname_key(w.strip(" ,")) for w in re.split(r"\s*,\s*|\s+(?:and|et)\s+", re.sub(r"(?i)\bC\.\s?J\.(?:\s?C\.)?|\bJJ?\.|\bl[ea]s?\s+juges?(?:\s+en\s+chef)?|\bthe chief justice", " ", who)) if w.strip(" ,")}
                chief = bool(re.search(r"(?i)chief justice|juge en chef", who))
                for f in self.facts:
                    if f.name == "panel_judge" and (f.attrs.get("key") in keys or (chief and not (keys - {""}) and f.attrs.get("role") == "chief justice")):
                        f.attrs["took_no_part"] = "yes"
                        marked = True
            if (notes or re.search(r"(?i)took\s+no\s+part\s+in\s+the\s+judgment|pas\s+(?:pris\s+part|particip[ée])\s+au\s+jugement", head)) and not marked:
                self.flags.append("panel:took-no-part-not-read")
        # decision date: the labelled date line; SCC "Judgment Rendered"; else the place-date line.
        date_line = self.first_fact("date_line")
        if self.court == "SCC":
            line_dates = self.all_facts("scc_line_date")
            for source in ("date_line", "reasons_date", "judgment_rendered_date"):
                f = self.first_fact(source)
                if f:
                    self.add("decision_date", f.value, f.start, f.end, f.rule)
                    break
            else:
                if line_dates:
                    f = line_dates[-1]
                    self.add("decision_date", f.value, f.start, f.end, f.rule)
            decided = self.first_fact("decision_date")
            if decided and not self.has("hearing_date"):
                for f in line_dates:
                    if f.value < decided.value or (len(line_dates) == 1 and f.value <= decided.value and self.has("from_the_bench")):
                        self.add("hearing_date", f.value, f.start, f.end, f.rule)
        if date_line and self.court != "SCC":
            existing = self.first_fact("decision_date")
            if existing is None:
                self.add("decision_date", date_line.value, date_line.start, date_line.end, date_line.rule)
            elif existing.value != date_line.value:
                self.flags.append("decision-date:date-line-differs-from-place-line")
        if not self.has("decision_date"):
            for source in ("date_line", "back_dated", "header_date"):
                f = self.first_fact(source)
                if f:
                    self.add("decision_date", f.value, f.start, f.end, f.rule + ">fallback")
                    break
        # hearing dates: cover "Heard at" first, else the back sheet.
        if not self.has("hearing_date"):
            for f in self.all_facts("back_hearing_date"):
                self.add("hearing_date", f.value, f.start, f.end, f.rule)
        if not self.has("hearing_place"):
            f = self.first_fact("back_place_of_hearing")
            if f:
                self.add("hearing_place", f.value, f.start, f.end, f.rule)
        place = self.first_fact("hearing_place")
        back_place = self.first_fact("back_place_of_hearing")
        for f in (place, back_place):
            if f and _VIDEO.search(f.value):
                self.add("hearing_mode", "remote", f.start, f.end, "derived:place-mentions-videoconference")
                break
        # dockets: cover first, else back sheet, else the page header.
        if not self.has("docket"):
            for source in ("back_docket", "header_file_number", "header_case_number"):
                for f in self.all_facts(source):
                    value = f.value
                    if source != "back_docket" and not (_DOCKET_RE.fullmatch(value) or (self.court == "SCC" and value.isdigit())):
                        continue
                    self.add("docket", value, f.start, f.end, f.rule + ">fallback")
                if self.has("docket"):
                    break
        if not self.has("neutral_citation"):
            f = self.first_fact("header_neutral_citation")
            if f:
                n = _NEUTRAL_RE.search(f.value.upper())
                if n:
                    self.add("neutral_citation", f"{n.group(1)} {n.group(2)} {int(n.group(3))}", f.start + n.start(), f.start + n.end(), "header:neutral-citation>fallback", court=_NEUTRAL_COURT[n.group(2)], year=n.group(1))
        # authors: cover lines first; else the back sheet "REASONS BY"; else the signature; else a one-judge panel.
        if not any(f.name == "author" for f in self.facts):
            for f in self.all_facts("back_judge"):
                if f.attrs.get("type") in {"majority", "dissenting"} and not (self.court == "FCA" and f.attrs.get("type") == "majority" and f.rule == "back:reasons-by" and self._back_majority_count() > 1 and self.first_fact("by_the_court")):
                    sigs = self.all_facts("signature")
                    if f.attrs["type"] == "majority" and len(sigs) == 1 and f.attrs.get("key") and sigs[0].attrs.get("key") == f.attrs["key"] and len(sigs[0].value) > len(f.value):
                        # the back sheet prints the surname only ("CAMPBELL J."); the signature has the full name
                        s = sigs[0]
                        self.add("author", s.value, s.start, s.end, "signature:quoted-name", key=s.attrs["key"], role=f.attrs.get("role", ""), type="majority")
                        continue
                    panel = self.all_facts("panel_judge")
                    if f.attrs["type"] == "majority" and len(panel) == 1 and f.attrs.get("key") and panel[0].attrs.get("key") == f.attrs["key"] and len(panel[0].value) > len(f.value):
                        # the cover names the one judge in full ("PRESENT: ... DOLORES M. HANSEN"); the back sheet has the surname
                        p = panel[0]
                        self.add("author", p.value, p.start, p.end, p.rule + ">single-judge", key=f.attrs["key"], role=f.attrs.get("role") or p.attrs.get("role", ""), type="majority")
                        continue
                    self.add("author", f.value, f.start, f.end, f.rule, key=f.attrs.get("key", ""), role=f.attrs.get("role", ""), type=f.attrs["type"])
        if not any(f.name == "author" and f.attrs.get("type") == "majority" for f in self.facts):
            sigs = self.all_facts("signature")
            if len(sigs) == 1:
                s = sigs[0]
                self.add("author", s.value, s.start, s.end, "signature:quoted-name", key=s.attrs["key"], type="majority")
            else:
                panel = self.all_facts("panel_judge")
                if len(panel) == 1:
                    p = panel[0]
                    same = [f for f in self.all_facts("author") if f.attrs.get("key") and f.attrs.get("key") == p.attrs.get("key")]
                    if same and len(same) == len(self.all_facts("author")):
                        # the one judge's own opening line is already stored: keep one entry, with the fuller name
                        same[0].attrs["type"] = "majority"
                        if len(p.value) >= len(same[0].value):
                            same[0].value, same[0].start, same[0].end = p.value, p.start, p.end
                        self.facts = [f for f in self.facts if f.name != "author" or f is same[0]]
                    else:
                        self.add("author", p.value, p.start, p.end, p.rule + ">single-judge", key=p.attrs.get("key", ""), role=p.attrs.get("role", ""), type="majority")
        if not any(f.name == "concurring_judge" for f in self.facts):
            for f in self.all_facts("back_judge"):
                if f.attrs.get("type") == "concurred":
                    self.add("concurring_judge", f.value, f.start, f.end, f.rule, key=f.attrs.get("key", ""), type="concurred")
        # panel: cover lines; else SCC header judges; else author + concurring.
        if not self.has("panel_judge"):
            for f in self.all_facts("header_judge"):
                self.add("panel_judge", f.value, f.start, f.end, "header:judges", key=surname_key(f.value))
        if not self.has("panel_judge"):
            for f in [x for x in self.facts if x.name in {"author", "concurring_judge"}]:
                if not any(p.attrs.get("key") == f.attrs.get("key") for p in self.all_facts("panel_judge")):
                    self.add("panel_judge", f.value, f.start, f.end, f.rule + ">from-authors", key=f.attrs.get("key", ""), role=f.attrs.get("role", ""))
        # full name from the signature, when it is the same person as the author
        for sig in self.all_facts("signature"):
            for f in self.facts:
                if f.name in {"author", "panel_judge"} and f.attrs.get("key") == sig.attrs.get("key") and len(sig.value) > len(f.value):
                    f.attrs["full_name"] = sig.value
        # FC: one judge sat and one author is stored with no kind read ("HENEGHAN, J." under a note in brackets):
        # these are that judge's reasons
        if self.court == "FC":
            lone = self.all_facts("author")
            if len(lone) == 1 and lone[0].attrs.get("type") == "other" and len({q.attrs.get("key") for q in self.all_facts("panel_judge")} - {lone[0].attrs.get("key")}) == 0:
                lone[0].attrs["type"] = "majority"
        # one judge printed in capitals in one place ("LEBLANC J." gives "Leblanc") and in mixed case in another
        # ("Mr. Justice LeBlanc"): the mixed-case print is the name
        if self.court in ("FC", "FCA"):
            for f in [x for x in self.facts if x.name in {"author", "concurring_judge"}]:
                for q in self.all_facts("panel_judge"):
                    if q.attrs.get("key") and q.attrs.get("key") == f.attrs.get("key") and q.value != f.value and q.value.lower() == f.value.lower():
                        # printed in capitals: a run of three capitals somewhere ("LEBLANC J.", "von FINCKENSTEIN")
                        f_caps, q_caps = (bool(re.search(r"[A-ZÀ-Ý]{3}", self.text[x.start : x.end])) for x in (f, q))
                        if f_caps and not q_caps:
                            f.value = q.value
                        elif q_caps and not f_caps:
                            q.value = f.value
        # a "counsel" who is the party: "Mr. Wayne Karl Babcock / FOR THE APPLICANT" where he is the applicant
        own = {}
        for party in self.all_facts("party"):
            if party.attrs.get("government"):
                continue
            for piece in [party.value] + re.split(r",\s+|\s+(?:and|et)\s+", party.value):
                if len(piece.split()) >= 2 or (piece == party.value and len(piece) > 8 and not re.search(r"(?i)\b(?:inc|ltd|ltee|corp|llp|limited|canada)\b", piece)):
                    own.setdefault(_fold(piece), party.attrs.get("role") or "")
        for f in [x for x in self.facts if x.name == "counsel" and x.attrs.get("kind") == "person"]:
            titled = re.match(r"(?i)^(?:Mr\.?|Ms\.?|Mrs\.?|Mme|M\.|Dr\.?)\s+", f.value)
            bare = _fold(re.sub(r"(?i)^(?:Mr\.?|Ms\.?|Mrs\.?|Mme|Me|M\.|Dr\.?)\s+", "", f.value))
            if bare not in own:
                # the same person printed a little differently on the cover: "Shelley Ann Gravel" for SHELLY ANN GRAVEL,
                # "Marc Antoine Gagné" for MARC-ANTOINE GAGNÉ, "Mr. Lao" for ANTONIO LAO
                near = next((name for name in own if _same_person(bare, name, bool(titled))), None)
                if near is None:
                    continue
                if len(_name_tokens(bare)) == 1:
                    # a surname alone may as well be a lawyer of the same surname ("Mr. Singh" for an applicant Singh):
                    # no mark is guessed, counsel is held
                    if not f.attrs.get("self_represented") and "counsel:same-name-as-a-party" not in self.flags:
                        self.flags.append("counsel:same-name-as-a-party")
                    continue
                own[bare] = own[near]
            if f.attrs.get("self_represented"):
                continue
            moving = {"appellant", "applicant"}  # "FOR THE APPLICANT" under an appeal's cover: the same party
            side = f.attrs.get("side") or ""
            if own[bare] and (side in {own[bare], ""} or {side, own[bare]} <= moving):
                f.attrs["self_represented"] = "yes"  # kept in the list like every party who appears in person, and marked
            elif "counsel:same-name-as-a-party" not in self.flags:
                self.flags.append("counsel:same-name-as-a-party")
        # self-represented parties
        for mark in [f for f in self.facts if f.name == "self_represented" and f.rule == "back:self-represented-line" and f.value != "yes"]:
            same_side = [f for f in self.facts if f.name == "counsel" and f.attrs.get("kind") == "person" and f.attrs.get("side") == mark.value]
            if len(same_side) == 1:  # "FOR THE APPLICANT / Self-Representing / Ms. Jessica Wegener": the one name on that side is the party
                same_side[0].attrs["self_represented"] = "yes"  # several names: lawyers of another party on that side, left as they are
        for f in self.facts:
            if f.name in {"counsel", "solicitor"} and f.attrs.get("self_represented") and not self.has("self_represented"):
                self.add("self_represented", f.attrs.get("side") or "yes", f.start, f.end, "back:own-behalf")
        # days between hearing and decision
        decision = self.first_fact("decision_date")
        hearings = sorted(f.value for f in self.all_facts("hearing_date"))
        if decision and hearings:
            days = (_dt.date.fromisoformat(decision.value) - _dt.date.fromisoformat(hearings[-1])).days
            if 0 <= days <= 3650:
                self.add("days_hearing_to_decision", str(days), None, None, "derived:decision-minus-last-hearing-day")
            else:
                self.flags.append("dates:decision-before-hearing-or-too-far")
        # language of the text, from its labels
        cover = _fold(self.text[self.zones.cover[0] : self.zones.cover[1]])
        fr = len(re.findall(r"\b(?:dossier|reference|entre|demandeur|demanderesse|defendeur|appelant|intime|motifs|jugement|ordonnance|en presence de)\b", cover))
        en = len(re.findall(r"\b(?:docket|citation|between|applicant|respondent|appellant|reasons|judgment|order|present)\b", cover))
        if fr or en:
            self.add("text_language", "fr" if fr > en else "en", None, None, "derived:cover-labels", fr_labels=str(fr), en_labels=str(en))
        # file class from the first docket's letters (IMM = immigration file, T = other Federal Court file ...)
        docket = self.first_fact("docket")
        if docket and self.court != "SCC":
            m = re.match(r"(?:\d{2}-)?([A-Z]{1,4})-", docket.value)
            if m:
                self.add("file_class", m.group(1), None, None, "derived:docket-letters", meaning=_FILE_CLASS.get(m.group(1), ""))

    def _back_majority_count(self) -> int:
        return sum(1 for f in self.all_facts("back_judge") if f.attrs.get("type") == "majority")

    def first_fact(self, name: str) -> Fact | None:
        for f in self.facts:
            if f.name == name:
                return f
        return None


_PARTY_ROLE_BRACKET_START = re.compile(r"(?i)^\((?:the )?(?:appellants?|respondents?|applicants?|plaintiffs?|defendants?|petitioners?)(?: (?:by|to|in|before|at) [a-z' \-]{3,60})?\)\s+(?=\S)")
_PARTY_ROLE_BRACKET_END = re.compile(r"(?i)(?<=\S)\s*,?\s*\((?:the )?(?:appellants?|respondents?|applicants?|plaintiffs?|defendants?|petitioners?)\)[.;,]?$")
_LOWER_COURT_ROLE = re.compile(r"\((?:the )?(?:appellants?|respondents?|applicants?|plaintiffs?|defendants?|petitioners?|interveners?|intervenors?)(?: (?:in|before|at) [a-z' ]{3,60})?\)")
# a role or label word inside a stored name: the name was not cut cleanly from the page
_ROLE_WORD_IN_NAME = re.compile(
    r"(?i)^(?:appellants?|respondents?|applicants?|plaintiffs?|defendants?|interveners?|intervenors?|intervenants?|mis(?:e|es)? en cause)\b[ :,]"
    r"|[ ,](?:appellants?|respondents?|applicants?|interveners?|intervenors?)$"
    r"|\((?:the )?(?:appellants?|respondents?|applicants?|plaintiffs?|defendants?|petitioners?|interveners?|intervenors?)\b[^()]*\)"
    r"|^\(|\bin the matter\b|^(?:and|et)\b"
)


_ORDINAL_ROLE = re.compile(r"^(?:first|second|third|fourth|fifth|sixth|premier|premiere|deuxieme|troisieme|quatrieme)\s+(?=\S)")
_ORDINAL_TAIL = re.compile(r"(?i)\s+(?:first|second|third|fourth|fifth|sixth)$")
# a heading line of the cover that says what kind of proceeding this is; never part of a party's name
_PROCEEDING_HEADING = re.compile(r"(?:proposed\s+)?(?:class|representative)\s+(?:proceeding|action)s?|simplified\s+action|action\s+simplifiee|recours\s+collectif(?:\s+envisage)?|(?:admiralty\s+)?action\s+in\s+rem(?:\s+and\s+in\s+personam)?")
# the same words anywhere in a stored party value: the heading was read into the name
_PROCEEDING_WORDS_IN_NAME = re.compile(r"(?i)\b(?:(?:class|representative)\s+proceedings?|simplified\s+action|action\s+simplifi[ée]e|recours\s+collectif|in\s+rem|in\s+personam)\b")
# a role word in Title case in the middle of a name printed in capitals: "... DIANE RIVERIN Respondents in the Underlying Application RENÉ SIMON ..."
# "COGECO CONNEXION INC. Non-Party" (from the role line "Non-Party Respondent"), "... Non-Party Respondents (Disclosure Motion Only) WWE STUDIOS FINANCE CORP."
_NON_PARTY_IN_NAME = re.compile(r"(?i)\bnon[- ]part(?:y|ies)\b|\bmotion only\b|\btiers? non[- ]parties?\b")
# a job title on its own line under a person's name, or a bracketed note on how counsel appeared
_COUNSEL_TITLE_OR_NOTE = re.compile(r"(?i)^(?:(?:vice[- ])?president|c\.?e\.?o\.?|c\.?f\.?o\.?|chief executive officer|director|managing director|owner|manager|general manager|secretary|treasurer|chairman|chair|pr[ée]sidente?|directeur|directrice|propri[ée]taire)(?:\s*(?:/|,|and|&|et)\s*(?:c\.?e\.?o\.?|c\.?f\.?o\.?|president|director|owner|secretary|treasurer))*$|\((?:by|via|par|appearing by|on)\s+(?:tele|video|vid[ée]o|phone|zoom|t[ée]l[ée])[^)]*\)")
_ROLE_WORD_MID_NAME = re.compile(r"(?<=[A-ZÀ-Ý.,)] )(?:Applicants?|Respondents?|Plaintiffs?|Defendants?|Appellants?|Interven[eo]rs?|Claimants?)\b(?=.)")
# an address printed inside a party block of the cover ("c/o Justice Department, ... H2Z 1X4"): not part of the name
# a sentence of the text read as a party's name (a filed transcript carries a second cover further down)
_SENTENCE_IN_PARTY = re.compile(r"(?i)\blet the attached\b|\bcertified transcript\b|\bdelivered orally\b|\bto be filed\b|\bbe filed to comply\b|\breasons for (?:judgment|order)\b|\bmotifs (?:du jugement|de l['’]ordonnance)\b")
# another label after the file number on the cover's docket line: "Docket: IMM-2819-02 Cross-reference: IMM-2117-03"
_DOCKET_LINE_OTHER_LABEL = re.compile(r"(?im)^[ \t]*(?:dockets?|dossiers?)[ \t]*:[^\n]*\b(?:cross[- ]?ref(?:erences?)?|see also|voir aussi|related (?:files?|dockets?)|dossiers? connexes?|formerly|anciennement)\b")
# nobody appeared for a side: "HRSDC Legal Services Unit / N/A / FOR THE RESPONDENT"
_NONE_LINE = r"[ \t]*\n[ \t]*(?:N\.?/?A\.?|NIL|NONE|NO ONE(?: APPEAR(?:ING|ED))?|NO APPEARANCE|AUCUNE?|PERSONNE)\.?[ \t]*\n"
_ADDRESS_IN_PARTY = re.compile(r"(?i)\bc/o\b(?!/)|\bcare of\b|\bP\.?\s?O\.?\s+Box\b|\bC\.?\s?P\.?\s+\d{2,}|\b[ABCEGHJ-NPRSTVXY]\d[A-Z] ?\d[A-Z]\d\b|\b(?:suite|bureau|apt\.?|app\.?|apartment)\s+\d+|\b(?:domiciled|residing|domicili[ée]e?)\b|\br[ée]sid[ae]nte?\s+(?:à|au|aux|en|at|in)\b|\b(?:place of business|head office|si[èe]ge social|place d'affaires)\b|\b(?:having|has) an? office\b|\bwhose offices\b|\blocated at\b")
# after the last stored party: its role line, then "and", then another printed line (a further party the reader did not store)
_PARTY_BLOCK_AFTER_LAST = re.compile(r"[ \t]*\n[^\n]{0,80}\n[ \t]*(?:-[ \t]*)?(?:and|et|AND|ET|And|Et)[ \t]*(?:-[ \t]*)?\n[ \t]*[^\s\[(]")
# a side line glued to the name before it, or followed by a bracketed party name
_GLUED_SIDE_LINE = re.compile(
    r"(?m)^[^\n]{2,70}(?:[a-zà-ÿ.]FOR|[ \t]FOR)[ \t]+(?:THE[ \t]+)?(?:APPLICANTS?|RESPONDENTS?|PLAINTIFFS?|DEFENDANTS?|APPELLANTS?)(?:[ \t]*\([^)\n]{0,60}\))?[ \t.,;:]*$"
)
_UNKNOWN_ROLE_LINE = re.compile(r"[A-Z][a-z]{3,}(?: [A-Za-z][a-z]+){0,2}")


_TITLE_AND = re.compile(r"(?i)\b(minist(?:er|re|ry|[èe]re)s? (?:of|for|de la|de l['’]|du|des|de) [\w'’ ,-]+?|newfoundland|terre-neuve) (?:and|et) (?!the\b|le\b|la\b|les\b|l['’]|her\b|his\b|attorney\b|procureur\b|minist|canada\b|[\w.'’-]+ (?:inc|ltd|corp|limited|lt[ée]e)\b)")
_LIST_IN_NAME = re.compile(
    r"(?i)\s(?:and|et)\s|[,;]\s+(?!(?:inc|ltd|llc|l\.?l?\.?p|n\.?v|s\.?a|a\.?g|corp|co|limited|lt[ée]e|jr|sr|a (?:company|corporation|body|municipality|minor|division|partnership)|an? \w+ (?:company|corporation)|by (?:his|her|their|its)|through (?:his|her|their|its)|as represented|in (?:his|her|their|its) capacit\w+|(?:also known|a\.?k\.?a))\b)"
)
_CONTINUATION_LINE = re.compile(r"(?i)\(|a\.?k\.?a\b|also known\b|(?:by|through) (?:his|her|their|its)\b|as represented\b|represented by\b|in (?:his|her|their|its) capacit|on (?:his|her|their|its) own behalf|of the\b")


def _block_attrs(names: list, name_text: str, role_printed: str = "") -> dict:
    """Information, not a flag: a side's entry is the whole printed block, which may name several parties.
    Marked when the role is printed in the plural ("Applicants"); when the block holds a list (a comma, "and",
    "et" that is not inside a minister's title or a company's ending); when it was printed on more than one line
    and is not one government party's name run over two lines; when two government offices are named; or when a
    name with no company or government word runs to seven words or more."""
    plain = _TITLE_AND.sub(lambda m: m.group(1) + " & ", name_text)
    listed = bool(_LIST_IN_NAME.search(plain))
    own_lines = [n for n in names if not _CONTINUATION_LINE.match(n.text.strip()) and not re.match(r"[a-z]", n.text.strip()) and _fold(n.text).strip(" .") not in {"and", "et"}]
    government = bool(_GOVERNMENT.search(name_text))
    plural = bool(re.search(r"(?i)(?:ants|ents|iffs|ers|ors|eurs|eresses|[ée]e?s|parties)\b", role_printed.strip().lstrip("(").split("/")[0].split("(")[0]))
    offices = len(re.findall(r"(?i)\bminist(?:er|re)\b|attorney\s+general|procureure?\s+g[ée]n[ée]rale?|solicitor\s+general|(?:her|his)\s+majesty|sa\s+majest[ée]", name_text))
    long_personal = not government and len(name_text.split()) >= 7 and not re.search(r"(?i)\b(?:inc|ltd|llc|corp|corporation|limited|lt[ée]e|company|compagnie|association|society|soci[ée]t[ée]|union|syndicat|band|nation|council|conseil|board|commission|authority|university|a\.?k\.?a|guardian|tuteur|tutrice)\b", name_text)
    if plural or listed or (len(own_lines) > 1 and not government) or (offices >= 2 and "represent" not in name_text.lower()) or long_personal:
        return {"printed_lines": str(len(names)), "may_hold_several_parties": "yes"}
    return {}


def _name_tokens(folded: str) -> list[str]:
    """Name words for a loose comparison: hyphens and dots opened, single letters (initials) dropped."""
    return [w for w in re.sub(r"[-‑.,'’]", " ", folded).split() if len(w) > 1]


def _same_person(counsel: str, party: str, titled: bool) -> bool:
    """Whether a name in the appearances block is, loosely, a party's name on the cover. Both are folded text.
    True for: the same words once hyphens, spaces and initials are set aside; one letter of difference in one word
    of five letters or more; and a surname alone after "Mr." or "Ms." that is the last word of the party's name."""
    a, b = _name_tokens(counsel), _name_tokens(party)
    if not a or not b or len(b) > 6:
        return False
    if a == b or "".join(a) == "".join(b):
        return True
    if len(a) == 1:
        return titled and len(b) >= 2 and a[0] == b[-1] and len(a[0]) > 2
    if len(a) == len(b) and len(a) >= 2:
        differing = [(x, y) for x, y in zip(a, b) if x != y]
        if len(differing) == 1:
            x, y = differing[0]
            if min(len(x), len(y)) >= 5 and abs(len(x) - len(y)) <= 1:
                short, long_ = sorted((x, y), key=len)
                if len(short) == len(long_):
                    return sum(1 for i in range(len(short)) if short[i] != long_[i]) == 1
                return any(long_[:i] + long_[i + 1 :] == short for i in range(len(long_)))
    return False


def _role_of_line(folded: str) -> str | None:
    """'respondents', '(defendant)', 'appellant (plaintiff)', 'applicant / respondent on cross-appeal' -> role."""
    bare = re.sub(r"\([^()]*\)", " ", folded).strip(" .;,:")
    bare = " ".join(bare.split())
    if not bare:
        inner = re.fullmatch(r"\(([a-z ]+)\)", folded.strip(" .;,:"))
        bare = inner.group(1) if inner else ""
    if bare in _ROLE_WORDS:
        return _ROLE_WORDS[bare]
    bare = _ORDINAL_ROLE.sub("", bare)  # "first respondent", "second respondent": the role, numbered
    if bare in _ROLE_WORDS:
        return _ROLE_WORDS[bare]
    first = re.split(r"\s*/\s*|\s+and\s+|\s+et\s+", bare)[0].strip()
    return _ROLE_WORDS.get(first)


def display_name(name: str) -> str:
    """'MCHAFFIE' -> 'McHaffie', 'DE MONTIGNY' -> 'de Montigny', "O'KEEFE" -> "O'Keefe", 'MacKAY' -> 'MacKay',
    'von FINCKENSTEIN' -> 'von Finckenstein'; a name with no run of three capitals is left alone."""
    whole = name.isupper()
    if not whole and not re.search(r"[A-ZÀ-Ý]{3}", name):
        return name
    words = []
    for word in name.split():
        low = word.lower()
        if not whole:
            # "von FINCKENSTEIN", "MacKAY", "McKEOWN", "Martine ST-LOUIS": only the words printed in capitals change
            mac = re.fullmatch(r"(Ma?c)([A-ZÀ-Ý]{2,})", word)
            if mac:
                words.append(mac.group(1) + mac.group(2).capitalize())
                continue
            if not re.search(r"[A-ZÀ-Ý]{3}", word):
                words.append(word)
                continue
        if low in {"de", "du", "la", "le", "van", "von", "des"} and len(name.split()) > 1:
            words.append(low)
            continue
        parts = re.split(r"([-'’.])", low)
        fixed = "".join(p.capitalize() if p not in "-'’." else p for p in parts)
        fixed = re.sub(r"^Mc([a-z])", lambda m: "Mc" + m.group(1).upper(), fixed)

        words.append(fixed)
    return " ".join(words)


def pattern_name(kind: str, fact_name: str) -> str:
    return {"majority": "reasons-by", "concurred": "concurred-in-by", "concurring": "concurring-reasons-by", "dissenting": "dissenting-reasons-by"}[kind]


def _unfold_offset(original: str, folded_offset: int) -> int:
    """Offset in ``original`` matching an offset in ``_fold(original)`` (folding only drops accents and squeezes spaces)."""
    count = 0
    prev_space = True
    for i, ch in enumerate(original):
        if count >= folded_offset:
            return i
        ch = " " if ch in "  " else ch
        if ch.isspace():
            if not prev_space:
                count += 1
            prev_space = True
            continue
        prev_space = False
        count += len("".join(c for c in unicodedata.normalize("NFKD", "'" if ch == "’" else ("-" if ch == "‑" else ch)) if not unicodedata.combining(c)))
    return len(original)


def _label_roles(side_text: str) -> list[str]:
    """The different roles a counsel label names: 'For The moving party, defendants' -> ['applicant', 'defendant']."""
    folded = re.sub(r"\(s\)|\(e\)s?|\(es\)", "", _fold(side_text))
    folded = re.sub(r"^\s*(?:for|pour)\s+(?:the\s+|le\s+|la\s+|les\s+|l')?", "", folded)
    found: list[str] = []
    for piece in re.split(r"\s*[,/]\s*", folded):
        piece = re.sub(r"^(?:the|le|la|les)\s+", "", piece.strip(" .;:"))
        role = _ROLE_WORDS.get(piece) or _ROLE_WORDS.get(piece.rstrip("s"))
        if role and role not in found:
            found.append(role)
    return found


def _side_role(side_text: str) -> str:
    folded = _fold(side_text).strip(" .,;:")
    folded = re.sub(r"\(s\)|\(e\)s?|\(es\)", "", folded).strip()
    folded = re.sub(r"\s*/.*$", "", folded)
    first = folded.split(",")[0].strip()
    for candidate in (first, first.rstrip("s"), " ".join(first.split()[:1]), " ".join(first.split()[:1]).rstrip("s")):
        if candidate in _ROLE_WORDS:
            return _ROLE_WORDS[candidate]
    return ""


def read_metadata(text: str, court: str, zones: Zones | None = None, parts: list[tuple[str, int, int, str | None]] | None = None) -> MetadataResult:
    """Read the decision-level facts of one decision. ``zones`` should come from ``zones_from_chunks`` when the
    chunker output is at hand; without it the cover page and back sheet are found by rule."""
    if court not in COURTS | TRIBUNALS:
        raise ValueError(f"metadata reader v2 covers FC, FCA, SCC, RPD and RAD only, not {court!r}")
    text = text or ""
    if zones is None:
        cover_end = next((start for kind, start, _end, _title in parts or [] if kind in {"reasons", "order"}), None)
        zones = find_zones(text, cover_end=cover_end)
    reader = _Reader(text, court, zones)
    if court in TRIBUNALS:
        reader.tribunal()
        return MetadataResult(METADATA_VERSION, court, reader.facts, reader.flags)
    reader.header()
    reader.cover()
    reader.signature()
    reader.back()
    reader.certified_question()
    if parts:
        reader.opinions(parts)
    reader.derived()
    result = MetadataResult(METADATA_VERSION, court, reader.facts, reader.flags, getattr(reader, "_party_block_end", None))
    return result


# ---------------------------------------------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------------------------------------------

_ESSENTIAL = {
    "FC": ("neutral_citation", "docket", "decision_date", "author", "party", "document_kind"),
    "FCA": ("neutral_citation", "docket", "decision_date", "panel_judge", "author", "party"),
    "SCC": ("decision_date", "panel_judge", "author", "party"),
    "RPD": ("docket", "decision_date", "panel_member", "outcome"),
    "RAD": ("docket", "decision_date", "panel_member", "outcome"),
}

# Which stored fields a flag puts in doubt. A flagged field is not to be used as a sure value: the write step
# leaves it empty (the facts stay in the audit trail). "missing:" flags have no field to doubt.
_SCC_HEADNOTE_DISSENT = re.compile(
    r"\b([A-Z][\w'’\-]+)(?:, ([A-Z][\w'’\-]+))?(?:,? and ([A-Z][\w'’\-]+))?,? (?:C\.\s?J\.?|JJ?\.),? ?\(?(?:dissenting|dissident)"
)
_SCC_HANDED_OVER = re.compile(r"(?i)\b(?:judgment|decision|reasons)\s+(?:of the Court\s+)?will\s+be\s+(?:pronounced|delivered|given|rendered|read)\s+by\b|\bjugement\s+sera\s+(?:rendu|prononc[ée])\s+par\b")
_SCC_PRESENT_UNNAMED_CHIEF = re.compile(r"(?im)^\s*present\s*:?\s*[—–-]?\s*the chief justice\b(?!\s+(?:of|sir|[A-Z][a-z]+\s+C\.))")
_SCC_COVER_SIDE_ROLE = re.compile(r"(?im)\b(mise?[- ]en[- ]cause|mis[- ]en[- ]cause|third part(?:y|ies))[.;:]?\s*$")
_CITATION_IN_NAME = re.compile(r"\s[vc]\.\s+(?!\d)|\b(?:S\.\s?C\.\s?R|R\.\s?C\.\s?S)\b|\[(?:1[89]|20)\d{2}\]|\b(?:1[89]|20)\d{2} (?:SCC|CSC|FCA?|CAF|CF)\b|(?i:\bversion with page numbers\b)")
_FLAG_FIELDS = {
    "party:": ("party",),
    "author:": ("author",),
    "judge:author-not-on-panel": ("author", "panel_judge"),
    "judge:concurring_judge-not-on-panel": ("concurring_judge", "panel_judge"),
    "panel:": ("panel_judge",),
    "counsel:": ("counsel",),
    "counsel:in-person-fact-outside-the-sheet": ("counsel", "self_represented"),
    "solicitor:": ("solicitor",),
    "concurring:": ("concurring_judge",),
    "claimant-count:": ("claimant_count",),
    "decision-date:": ("decision_date", "days_hearing_to_decision"),
    "dates:": ("decision_date", "hearing_date", "days_hearing_to_decision"),
    "docket:": ("docket",),
    "file-number:": ("docket", "claimant_count"),
    "citation:": ("neutral_citation",),
    "outcome:": ("outcome",),
    "country:": ("claimant_country",),
}
# flags that put no stored field in doubt: a missing field is already empty; an offsets flag is a reader bug
# text saved in one character set and read back in another: "É" turns into "Ã‰", a curly quote into "â€œ"
_GARBLED = re.compile(r"Ã[\u0080-\u00bf‰©¨ª«®¢§´‡ˆ€]|â€[\u0080-\u00bfœ™˜“”]|Â[\u00a0«»°©½]")


_NO_FIELD_FLAGS = ("missing:", "offsets:")


def doubtful_fields(flags: list[str]) -> set[str]:
    """The fields that the given flags put in doubt (see _FLAG_FIELDS)."""
    fields: set[str] = set()
    for flag in flags:
        for prefix, names in _FLAG_FIELDS.items():
            if flag.startswith(prefix):
                fields.update(names)
    return fields


_DOCKET_LABEL_LINE = re.compile(
    r"(?im)^[ \t]*(?:court\s+)?(?:docket|dossier|file|court file)s?(?:\s+(?:no|nos|numbers?|num[ée]ros?))?\.?[ \t]*:?[ \t]*("
    r"(?:[A-Z]{1,4}- ?\d{1,6}-\d{2}(?:-[A-Z]{1,3})?|\d{2}-[A-Z]{1,4}-\d{1,5})(?:[ \t]*(?:,|/|;|and|et|&)[ \t]*(?:[A-Z]{1,4}- ?\d{1,6}-\d{2}(?:-[A-Z]{1,3})?|\d{2}-[A-Z]{1,4}-\d{1,5}))*)[ \t]*$"
)
_APPEARANCES_BLOCK = re.compile(
    r"(?ims)^[ \t]*(?:APPEARANCES|COMPARUTIONS|ONT COMPARU)\b[^\n]*\n(.{0,3000}?)(?=^[ \t]*(?:SOLICITORS? OF RECORD|AVOCATS? INSCRITS?|PROCUREURS? INSCRITS?|AVOCATS? AU DOSSIER|PROCUREURS? AU DOSSIER)\b|\Z)"
)
_ADDRESS_LINE = re.compile(r"(?im)\b[A-Z]\d[A-Z] ?\d[A-Z]\d\b|^[ \t]*\d{1,5},? [A-Za-zÀ-ÿ]|\b(?:suite|bureau|pi[èe]ce|[ée]tage|floor) \d|\bP\.? ?O\.? Box\b|\bC\.? ?P\.? \d")
_ADDRESS_WORD = re.compile(
    r"(?i)\b(?:plaza|tower|tour|towers|centre|center|place|square|building|[ée]difice|complexe?|floor|[ée]tage|suite|street|rue|avenue|boulevard|blvd|road|chemin|drive|box|station|succursale)\b"
)


def _in_closing_paragraph(text: str, outcome: Fact) -> bool:
    """1.41.0: True when a tribunal result stated in one place is the decision's own last numbered paragraph
    ("[7] Therefore, the appeal is dismissed for lack of perfection.", "[28] For these reasons, the claim is
    rejected."): the closing order itself, not a sentence about an earlier decision."""
    if outcome.rule != "tribunal:last-result-sentence" or outcome.start is None or outcome.attrs.get("opposite", "0") != "0" or outcome.attrs.get("partial") == "1":
        return False
    notes = re.search(r"(?m)^-{10,}\s*$", text[outcome.start :])
    end = outcome.start + notes.start() if notes else len(text)
    paragraphs = [m.start() for m in re.finditer(r"(?m)^\[\d{1,3}\]", text[:end])]
    if not paragraphs or outcome.start < paragraphs[-1]:
        return False
    closing = text[paragraphs[-1] : end]
    tail = re.search(r"\n\s*\n|\n(?:\(?signed\)?|[A-Z][\w.'’\- ]{2,60}\n(?:Me |Mr\. |Ms\. )?[A-Z][\w.'’\- ]{2,60}\n)", closing)
    return (outcome.start - paragraphs[-1]) < 1200 and (tail is None or paragraphs[-1] + tail.start() >= outcome.end)


def check_metadata(text: str, result: MetadataResult, *, citation: str | None = None, dataset_date: str | None = None) -> tuple[str, list[str]]:
    """Automatic checks. Returns (status, flags): 'passed' or 'flagged'. A flagged decision is listed, not hidden."""
    flags = list(result.flags)
    for f in result.facts:
        if f.start is None:
            continue
        if not (0 <= f.start < f.end <= len(text)):
            flags.append(f"offsets:{f.name}")
    for name in _ESSENTIAL[result.court]:
        if not result.first(name):
            if name == "author" and result.first("by_the_court") and result.first("by_the_court").rule != "opinion:judgment-of-the-court":
                continue  # "The judgment of the Court was delivered by" names a judge: none read is a miss
            if name == "party" and result.court == "SCC" and re.match(r"(?i)^\s*(?:reference\b|re:?\s|in\s+re\b|in\s+the\s+matter\b|renvoi\b)", result.value("header_title") or ""):
                continue  # a reference has no appellant or respondent
            flags.append(f"missing:{name}")
    if result.court == "SCC" and result.first("party"):
        roles = {(f.attrs.get("role") or "").lower() for f in result.all("party")}
        movers = any(r.startswith(("appellant", "applicant", "petitioner", "plaintiff", "requ", "demande")) for r in roles)
        answers = any(r.startswith(("respondent", "defendant", "intim", "defende")) for r in roles)
        if movers != answers:
            flags.append("party:one-side-missing")  # an appellant with no respondent stored, or the reverse
        elif _SCC_COVER_SIDE_ROLE.search(text[:3000]) and not any(r.startswith(("mis", "third")) for r in roles):
            flags.append("party:role-on-cover-not-stored")  # a mise-en-cause party printed on the cover
        elif re.search(r"(?m)\b(?:Interven(?:e|o)rs?|Intervenante?s?)[.;:]?[ \t]*$", text[:6000]) and not any(r.startswith("interven") for r in roles):
            flags.append("party:role-on-cover-not-stored")  # interveners printed on the cover and not stored
    if result.court == "SCC" and result.first("party") and re.search(r"(?m)^(?:AND )?IN THE MATTER\b", text[:4000]):
        flags.append("party:in-the-matter-cover")  # a reference or a statutory matter: heading text sits among the names
    for field in ("party", "counsel"):
        if any(_ROLE_WORD_IN_NAME.search(f.value) for f in result.all(field)):
            flags.append(f"{field}:name-holds-a-role-word")  # "Intervener The Attorney General ...": not cut cleanly
    if any(re.search(r"(?i)\bpursuant to\b|\[comment\]|\benter style of cause\b|^(?:dockets?|dossiers?)\b|\bconform[ée]ment\b|^(?:court\s+)?file\s+no\b|^n[o°]\s+du\s+dossier\b|\[\d{1,3}\]", f.value) for f in result.all("party")):
        flags.append("party:name-holds-cover-text")  # a note, template text or a docket label read into a party's name
    if "party:name-holds-cover-text" not in flags and any(_ADDRESS_IN_PARTY.search(f.value) for f in result.all("party")):
        flags.append("party:name-holds-cover-text")  # "MANSOOR JAVADINIA, c/o Canadian Legal Services, P.O. Box 32422, Dubaie U.A.E.": an address in the name
    if "party:name-holds-cover-text" not in flags and any(_SENTENCE_IN_PARTY.search(f.value) for f in result.all("party")):
        flags.append("party:name-holds-cover-text")  # "Let the attached certified transcript of my Reasons for Judgment ... be filed": a sentence of a second cover read as a party
    if "party:name-holds-cover-text" not in flags and any(_PROCEEDING_WORDS_IN_NAME.search(f.value) for f in result.all("party")):
        flags.append("party:name-holds-cover-text")  # "PROPOSED CLASS PROCEEDING ANNETTE MCCOMB", "ADMIRALTY ACTION IN REM ...": a heading of the cover in the name
    if any(re.search(r"(?i)\b(?:docket|dossier|appeal heard|judgment rendered|jugement rendu|appel entendu|file no)\b\.?\s*:|(?<![(\d-])\b(?:19|20)\d{2}\b(?![)\d-]).*(?<![(\d-])\b(?:19|20)\d{2}\b(?![)\d-])", f.value) for f in result.all("party")):
        flags.append("party:name-holds-cover-text")  # a date or docket line of the cover run into a party's name
    lawyers = [f for f in result.all("counsel") if f.attrs.get("kind") == "person" and not f.attrs.get("self_represented")]
    on_record = result.all("solicitor")
    for side in sorted({f.attrs.get("side") or "" for f in lawyers}):
        # Counsel is held unless the page itself confirms it: on each side that has a lawyer's name, the solicitors of
        # record must show a firm, a government office, or a person followed by a "Barrister and Solicitor" line.
        # A party in person whose name is printed unlike the cover has none of these.
        confirmed = side and any(
            s.attrs.get("side") == side
            and (s.attrs.get("kind") in ("firm", "government") or (s.attrs.get("kind") == "person" and s.end is not None and re.match(r"(?i)[\s,]*(?:barristers?|solicitors?|avocate?s?|lawyers?|notaire|counsel\b|law\b)", text[s.end : s.end + 40])))
            for s in on_record
        )
        if not confirmed and side:
            # 1.37.0: a lawyer or firm on record for that side whose name is not a party's own name also confirms it
            # ("Stikeman Elliott", "GOODMANS", "Me Ethan A. Friedman"), as long as no counsel name on that side is a
            # party's own name (a party appearing in person, the case this rule is for).
            party_names = {_fold(p.value) for p in result.all("party")}

            def own(name: str) -> str:
                return _fold(re.sub(r"(?i)^(?:Mr\.?|Ms\.?|Mrs\.?|Me|Mme|M\.|Dr\.?|Ma[iî]tre)\s+", "", name)).strip(" ,.")

            def is_party(name: str) -> bool:
                n = own(name)
                return len(n) > 3 and any(n == pn or (len(n) > 8 and n in pn) or (len(pn) > 8 and pn in n) for pn in party_names)

            recorded = [x for x in on_record if x.attrs.get("side") == side and x.attrs.get("kind") in ("person", "firm") and not is_party(x.value)]
            recorded += [x for x in result.all("solicitor_mark") if x.attrs.get("side") == side]
            # the government's own side (Attorney General, Minister, the Crown): its counsel are government lawyers
            government_side = any(p.attrs.get("government") and p.attrs.get("role") == side for p in result.all("party"))
            confirmed = (bool(recorded) or government_side) and not any(is_party(f.value) for f in lawyers if (f.attrs.get("side") or "") == side)
        if not confirmed:
            flags.append("counsel:not-confirmed-by-solicitors-of-record")
            break
    party_folded = [_fold(p.value) for p in result.all("party") if not p.attrs.get("government")]
    if any(f.attrs.get("kind") not in ("government", "place") and not re.search(r"(?i)commission|agency|agence|department|minist|office|bureau|council|conseil|board|tribunal|government|gouvernement|\b(?:inc|ltd|llp|limited|corp)\b", f.value) and len(_fold(f.value)) > 5 and any(_fold(f.value) == pn or (len(_fold(f.value)) > 10 and _fold(f.value) in pn) for pn in party_folded) for f in result.all("solicitor")):
        flags.append("solicitor:name-holds-a-party-name")  # "PATRICK CAIN AND MOLLY HAYES" under a side line: the party, not its solicitor
    if any(not (f.attrs.get("side") or "") for f in result.all("solicitor") if f.attrs.get("kind") != "place"):
        flags.append("solicitor:side-uncertain")  # a firm or name on the sheet with no side the reader could take
    if any(re.match(r"(?i)(?:the\s+)?(?:respondents?|appellants?|applicants?|plaintiffs?|defendants?|interveners?|intervenors?)\b", f.value) for f in result.all("solicitor")):
        flags.append("solicitor:name-holds-a-role-word")  # "Respondent Mosbacher Operating Ltd.": a side line read as a firm
    def names_before_office(value: str) -> int:
        m = re.match(r"(?i)(.*?)\s*(?:(?:deputy|sous-)\s*)?(?:attorney general|procureur)", value)
        return len(m.group(1).split()) if m else 0

    if any(f.attrs.get("kind") == "government" and names_before_office(f.value) >= 4 for f in result.all("solicitor")):
        flags.append("solicitor:names-run-together")  # "Régent Laforest A. François Daigle Deputy Attorney General ...": two names on one line
    if any(f.attrs.get("kind") == "government" and re.match(r"(?:[A-Z][\w.'’-]*\s+){2,4}(?:Attorney General|Procureur(?:e)? général)", f.value) and not re.search(r"(?i)\b(?:the|of|du|de|deputy|sous|ministry|office|department|minist[eè]re|bureau)\s+(?:attorney|procureur)", f.value) for f in result.all("solicitor")):
        flags.append("solicitor:names-run-together")  # "Amanda Lord Attorney General of Canada": counsel's name run into the office, no "Deputy"
    _prov = r"(?:Ontario|Qu[ée]bec|British Columbia|Alberta|Manitoba|Saskatchewan|Nova Scotia|New Brunswick|Newfoundland (?:and|&) Labrador|Newfoundland(?! (?:and|&) Labrador)|Prince Edward Island|Yukon Territory|Yukon(?! Territory)|Nunavut|Northwest Territories|ON|QC|BC|AB|MB|SK|NS|NB|NL|PE|PEI)"
    for f in result.all("solicitor"):
        v = f.value
        if re.search(r"(?i)(?:^|[\s.(\-])(?:for|pour)\s+(?:the\s+|la\s+|le\s+|les\s+|l['’])?(?:\(?coalition\)?\s+)?(?:plaintiff|defendant|respondent|applicant|appellant|interven|proposed|demande|d[ée]fende|intim|minister)", v) or re.search(r"(?i)\((?:for|pour)\s", v):
            flags.append("solicitor:name-holds-a-side-label")  # 1.41.0: "Waldman & Associates for Plaintiff – Kassim Mohamed", "Q.C.FOR THE RESPONDENT"
        elif f.attrs.get("kind") != "place" and not re.match(r"(?i)s\.e\.n\.c|s\.r\.l|l\.l\.p|llp\b", v) and (re.match(r"(?:[a-z]\)|\(|-|c/o\b|and\b|for\b|or\b|at\b|of\b|OF\b|‘|\*)", v) or (re.match(r"[a-z]", v) and not re.match(r"(?:de|du|des|da|di|van|von|le|la|el|al|d['’]|ter|ten|bin|ben)\b", v))
              or (v == v.lower() and re.search(r"[a-z]", v)) or re.search(r"[;=]|:$|\*\*", v) or (v.endswith(".") and len(re.findall(r"\b(?:the|of|to|which|that|is|are|be|been|has|have|by|or|in)\b", v)) >= 3)):
            flags.append("solicitor:unreadable-line")  # 1.41.0: "c) au paiement des droits", "(Cont'd) Dutton ...", "circumstances as prescribed", "As agent for:"
        elif re.search(r"[A-Za-zÀ-ÿ.]\s+[A-ZÀ-Ý][\w'’.\-]+,?\s+" + _prov + r"\b\.?\s+\S", v) and f.attrs.get("kind") != "place":
            flags.append("solicitor:names-run-together")  # 1.41.0: "Stewart McKelvey Saint John NB Linden & Associates ..."
        elif re.search(r"^[A-ZÀ-Ý][\w'’.\- ]+,\s+(?:B\.C\.|" + _prov + r")\s+[^\s(]", v) or re.search(r"(?i)attorney general of canada\s+(?:minister|ministre)\b", v):
            flags.append("solicitor:names-run-together")  # 1.41.0: "Vancouver, B.C. (Communications, Energy ...)", "... of Canada Minister of Public Works"
        elif re.search(r"(?i)\b(?:deputy|ministry of(?: the)?)\s+attorney$|\b(?:for|pour),?$", v):
            flags.append("solicitor:name-cut-at-line-end")  # 1.41.0: "DEPUTY ATTORNEY" / "GENERAL OF CANADA", "Viken G. Artinian for"
    if any(re.search(r"(?i)\s(?:of|and|the|de|du|des|&)$", f.value) for f in result.all("solicitor")):
        flags.append("solicitor:name-cut-at-line-end")  # "Office of the Privacy Commissioner of" / "Canada": one name over two lines, read as two
    for field in ("counsel", "solicitor"):
        if any(re.search(r"(?i)\s(?:for|pour)\s+(?:the|la|le|les|l['’])\b", f.value) for f in result.all(field)):
            flags.append(f"{field}:name-holds-a-side-label")  # "Ms. Julie Perrin for the Respondent, Apotex Inc.": the side line kept in the name
    for field, prefix in (("party", "party"), ("author", "author"), ("panel_judge", "panel"), ("concurring_judge", "concurring"), ("counsel", "counsel"), ("solicitor", "solicitor")):
        if any(_GARBLED.search(f.value) for f in result.all(field)):
            flags.append(f"{prefix}:garbled-characters")  # "Ã‰DITH", "â€œMichel Beaudryâ€": accents or quote marks stored as two or three wrong characters
    if any(re.search(r"(?i)(?:\s(?:and|et|&)|,)$", f.value.strip()) for f in result.all("party")):
        flags.append("party:name-ends-in-a-joining-word")  # "Devon Gary Ell, John Michael Maguire and": a name ran on past the role
    if any(_CITATION_IN_NAME.search(f.value) for f in result.all("party")):
        flags.append("party:name-holds-a-citation")  # "Nelson v. C.T.C. Mortgage Corp., [1986] 1 S.C.R. 749 Robert ...": a title line
    if any(re.match(r"(?:Of|By|Par)\s|(?i:re|in re)\b", f.value) or re.search(r"\s\.(?:\s|$)|(?i:\blordship\b|\bint[ée]rim\b|\border|\bjudgment\b|\bjugement\b|\bdate\b|\bcontra\b|\b[KQ]\.\s?C\b|\bchambers?\b|\bbetween\b|\bentre\b|\bproth?onotar\w+|\bdismiss\w*|\bappeal\b|\brespondent\b|\bappellant\b|\bR\. v\.|\breasons\b|\band\b|\bet\b|\bJJJ\b)", f.value) for f in result.all("author") + result.all("panel_judge")):
        flags.append("author:name-holds-a-stray-word")  # "Of . Martineau": a label word read as part of the name
        if any(re.search(r"(?i)\bbetween\b|\bentre\b|\bJJJ\b|\bproth?onotar\w+", f.value) for f in result.all("panel_judge")):
            flags.append("panel:name-holds-a-stray-word")  # "de Montigny BETWEEN": the next cover line read into the name
    if result.court == "SCC" and any(re.match(r"(?:[IVXLC]{2,}\.|[IVX]\.|\d|Per\s)", f.value) for f in result.all("author")):
        flags.append("author:name-has-a-number-in-front")  # "II. Le Dain": a paragraph number read as part of the name
    by_key = {f.attrs.get("key"): f.value for f in result.all("panel_judge")}
    for f in result.all("author") + result.all("concurring_judge"):
        other = by_key.get(f.attrs.get("key"))
        if other and other != f.value and other.lower() == f.value.lower():
            flags.append(("author" if f.name == "author" else "concurring") + ":letter-case-differs-from-panel")  # "la Forest", "TasChereau"
    if result.court == "SCC":
        if result.first("author") and _SCC_HANDED_OVER.search(text):
            flags.append("author:judgment-handed-to-another-judge")  # "The judgment will be pronounced by Mr. Justice Sopinka"
        if _SCC_PRESENT_UNNAMED_CHIEF.search(text[:6000]) and not any(f.attrs.get("role") == "chief justice" for f in result.all("panel_judge")):
            flags.append("panel:chief-justice-not-named")  # "Present: The Chief Justice and Taschereau, ... JJ."
    if any(re.match(r"(?i)(?:cross|counter)[- ]?(?:plaintiffs?|defendants?|claimants?|applicants?|respondents?|appellants?)\b", f.value) for f in result.all("party")):
        flags.append("party:name-holds-a-role-word")  # "Cross-Defendant SOUCY INTERNATIONAL INC.": half of a role label read into the name
    if "party:name-holds-a-role-word" not in flags and any(re.search(r"(?i),\s*(?:applicant|respondent|plaintiff|defendant|appellant|claimant)s?\b|\b(?:to|by)\s+counter-?\s?claim\b|\bin\s+third\s+party\s+claim\b|\bplaintif\b|\bdefendent\b", f.value) for f in result.all("party")):
        flags.append("party:name-holds-a-role-word")  # "MARY CLANCY, APPLICANT CITIZEN": role words of the cover kept after the name
    if "party:name-holds-a-role-word" not in flags and any(_ROLE_WORD_MID_NAME.search(f.value) or re.search(r"[A-ZÀ-Ý.,)] (?:Added|Proposed|Necessary|Nominal|Putative)$", f.value) or _NON_PARTY_IN_NAME.search(f.value) for f in result.all("party")):
        flags.append("party:name-holds-a-role-word")  # a role line the reader does not know, read into the middle of a block of names
    party_names = {_fold(p.value).strip(" .,") for p in result.all("party")}
    if any(
        re.search(r"[\[\]{}<>]|[a-zà-ÿ]\.[A-ZÀ-Ý][a-zà-ÿ]|(?i:\bet al\b|\bappearances\b|\bcomment\b)", f.value)
        or any(len(n) > 8 and (_fold(re.sub(r"(?i)\s+et al\.?$", "", f.value)).strip(" .,") in n) and f.value.upper() == f.value for n in party_names)
        for f in result.all("counsel")
        if f.attrs.get("kind") == "person" and not f.attrs.get("self_represented")
    ):
        flags.append("counsel:name-holds-a-stray-word")  # template text left in the name, or a party-name line read as a lawyer
    if any(re.search(r"(?i)\bappearing\b|\bacting\b|\bagent\b|\bon behalf\b|\bau nom d|,\s*counsel\b|\bcounter-?\s?claim\b|\bstudents?\b|\bstagiaires?\b|\barticling\b|\bbarrister\s*(?:&|and)\s*solicitor\b(?!s)|,\s*(?:ll\.?\s?[bmd]|b\.?\s?a|j\.?\s?d|b\.?\s?c\.?\s?l|m\.?\s?a|ph\.?\s?d)\.?(?:\s*,.*)?$", f.value) for f in result.all("counsel")):
        flags.append("counsel:name-holds-a-stray-word")  # "Mr. Kirk Charette APPEARING", "Micheal Crane, acting as an agent", "Ion Stancu, Counsel", "(student-at-law)"
    if any(_COUNSEL_TITLE_OR_NOTE.search(f.value.strip()) for f in result.all("counsel")):
        flags.append("counsel:name-holds-a-stray-word")  # "President/CEO" on its own line stored as a person; "Daniel Ovadia (by teleconference)"
    for field, prefix in (("author", "author"), ("panel_judge", "panel")):
        if any(re.search(r"[a-zà-ÿ]j$", f.value) for f in result.all(field)):
            flags.append(f"{prefix}:title-letter-in-name")  # "DAWSONJ." read as the name "Dawsonj"
    if "counsel:name-holds-a-role-word" not in flags and any(
        f.attrs.get("kind") == "person" and (f.value == f.value.lower() or re.search(r"(?i)\bthe (?:defendant|plaintiff|applicant|respondent|appellant|intervener|intervenor)s?\b", f.value)) for f in result.all("counsel")
    ):
        flags.append("counsel:name-holds-a-role-word")  # "fpr the defendant": a mistyped side line read as a name
    counsel = result.all("counsel")
    if any(f.attrs.get("kind") == "person" and _ADDRESS_WORD.search(f.value) for f in counsel):
        flags.append("counsel:address-line-in-names")  # "Scotia Plaza": a line of the firm's address read as a person
    if counsel and result.court in ("FC", "FCA"):
        block = _APPEARANCES_BLOCK.search(text)
        if block and _ADDRESS_LINE.search(block.group(1)):
            # each lawyer printed with the firm and its street address: lines of the address can be read as names
            flags.append("counsel:appearances-block-holds-addresses")
    for i, f in enumerate(counsel[:-1]):
        if f.attrs.get("kind") == "person" and re.search(r"(?i)\bdeputy attorney general\b|\bsous-procureure? g[ée]n[ée]rale?\b", counsel[i + 1].value):
            # "Myles J. Kirvan / Deputy Attorney General of Canada" under APPEARANCES: the office holder, not counsel who appeared
            flags.append("counsel:office-holder-named")
            break
    own_names = [" ".join(re.sub(r"[^\w]+", " ", p.value).lower().split()) for p in result.all("party") if not p.attrs.get("government")]
    for f in counsel:
        if f.attrs.get("kind") == "person" and not f.attrs.get("self_represented"):
            name = " " + " ".join(re.sub(r"[^\w]+", " ", f.value).lower().split()) + " "
            if any(len(own.split()) >= 2 and f" {own} " in name and own != name.strip() for own in own_names):
                flags.append("counsel:name-holds-a-party-name")  # "Jing You Lihui Ma": the applicant's own name joined to another
                break
    if result.court in ("FC", "FCA") and result.first("party"):
        if any(_ORDINAL_TAIL.search(p.value) for p in result.all("party")):
            flags.append("party:name-ends-in-an-ordinal")  # "PORT HARMON AUTHORITY LIMITED Second": part of "Second Respondent"
        cover = [p for p in result.all("party") if (p.rule or "").startswith("cover:between")]
        if cover:
            roles = {(p.attrs.get("role") or "") for p in cover}
            movers = bool(roles & {"applicant", "appellant", "plaintiff"})
            answers = bool(roles & {"respondent", "defendant"})
            if movers != answers:
                flags.append("party:one-side-missing")  # "- and - THE MINISTER ..." with no role printed under it: one side not stored
            after = text[max([p.end for p in cover] + [result.party_block_end or 0]) :][:400]  # a repeated block in a second cover is not stored again but still counts
            if _PARTY_BLOCK_AFTER_LAST.match(after):
                flags.append("party:block-after-last-party-not-stored")  # "Respondent / and / NATIONAL CAPITAL COMMISSION / Tribunal in respect of which ...": a further party under a role line the reader does not know
        if re.search(r"(?im)^\s*(?:plaintiffs?|defendants?|demande(?:ur|resse)s?|d[ée]fende(?:ur|resse)s?) (?:by counterclaim|reconventionnel(?:le)?s?)\s*$", text[:8000]) and re.search(r"(?im)^\s*(?:AND BETWEEN|ET ENTRE)\b", text[:8000]) and not any(
            re.search(r"(?i)counterclaim|reconventionnel", p.attrs.get("role_as_printed") or "") for p in result.all("party")
        ):
            flags.append("party:counterclaim-block-not-stored")  # "AND BETWEEN: ... Plaintiff by Counterclaim": a second set of parties
    if result.court == "FC" and result.first("author") and not any(f.attrs.get("type") == "majority" for f in result.all("author")):
        flags.append("author:no-author-of-the-reasons")  # authors stored, none as the judge who gave the reasons
    by_judge: dict[str, set[str]] = {}
    for f in result.all("author"):
        by_judge.setdefault(f.attrs.get("key") or f.value, set()).add(f.attrs.get("type") or "")
    if any(len(kinds) > 1 for kinds in by_judge.values()):
        flags.append("author:same-judge-two-kinds")  # "Côté" stored as majority and as dissenting
    if result.court in {"FC", "FCA"}:
        if any(f.attrs.get("kind") == "person" and not f.attrs.get("side") and not f.attrs.get("self_represented") for f in result.all("counsel")):
            flags.append("counsel:side-uncertain")  # a counsel name with no side
        sheet = re.search(r"(?ims)^[ \t]*(?:APPEARANCES(?: BY)?|COMPARUTIONS|ONT COMPARU)\b(.*?)(?=^[ \t]*(?:SOLICITORS|AVOCATS|PROCUREURS)\b|\Z)", text)
        if sheet and result.first("counsel"):
            labels = re.findall(r"(?im)^[ \t]*((?:FOR|POUR)\b[^\n]{0,60})\n[ \t]*((?:FOR|POUR)\b[^\n]{0,60})$", sheet.group(1)[:3000])
            if any(_fold(a).split() != _fold(b).split() for a, b in labels):
                flags.append("counsel:side-uncertain")  # "FOR PLAINTIFFS / FOR DEFENDANTS" printed one under the other
    if result.court in TRIBUNALS:
        form = text[:2500]
        if re.search(r"(?i)\bAppell?ant(?:\(s\))?\s+(?:The\s+)?Minister\b|\bAppell?ant[^\n]{0,5}\n\s*(?:The\s+)?Minister\b", form) and result.first("counsel"):
            flags.append("counsel:minister-is-appellant")  # "Counsel for the appellant" is then the Minister's counsel
        if result.first("outcome") and re.search(r"(?i)\bappeal (?:of|by|from) the Minister\b|\bMinister(?: of [A-Z][\w ,]{3,70}?)? (?:\([^)]{0,40}\) )?(?:is appealing|appeals|has appealed|appealed)\b|\bMinister['’]s appeal\b|\bappel du ministre\b|\ble ministre[^.]{0,80} interjette appel\b", text[:6000]):
            flags.append("outcome:appeal-by-the-minister")  # the result is the Minister's appeal, not the claimant's
    neutral = result.first("neutral_citation")
    decision = result.value("decision_date")
    if result.court in TRIBUNALS:
        dockets = set(result.values("docket"))
        if citation and dockets and citation.strip().upper() not in dockets:
            flags.append("file-number:differs-from-dataset")
        hearings = result.values("hearing_date")
        if decision and hearings and min(hearings) > decision:
            flags.append("dates:decision-before-hearing-or-too-far")
        outcome = result.first("outcome")
        if outcome and outcome.attrs.get("agreement") == "mixed":
            flags.append("outcome:result-sentences-disagree")
        elif outcome and outcome.attrs.get("agreement") == "keyword-differs":
            flags.append("outcome:keyword-differs-from-result-sentence")
        elif outcome and outcome.attrs.get("agreement") == "opening-differs":
            flags.append("outcome:opening-differs-from-closing")
        elif outcome and outcome.value != "mixed" and outcome.attrs.get("places") == "1" and not _in_closing_paragraph(text, outcome):
            flags.append("outcome:stated-in-one-place")  # no second place in the decision confirms it
        elif outcome and outcome.attrs.get("opposite", "0") != "0":
            flags.append("outcome:other-result-also-stated")  # some sentence in the reasons states the opposite
        elif outcome and outcome.attrs.get("partial") == "1":
            flags.append("outcome:partial-result-wording")  # "allowed in part", "split decision": not one plain result
    if neutral:
        if neutral.attrs.get("court") != result.court:
            flags.append("citation:court-differs")
        if decision and neutral.attrs.get("year") != decision[:4]:
            flags.append("citation:year-differs-from-decision-date")
        if citation and _NEUTRAL_RE.search(citation.upper()):
            n = _NEUTRAL_RE.search(citation.upper())
            if (n.group(1), _NEUTRAL_COURT[n.group(2)], int(n.group(3))) != (neutral.value.split()[0], neutral.attrs.get("court"), int(neutral.value.split()[2])):
                flags.append("citation:differs-from-dataset")
    if decision:
        if dataset_date and dataset_date != decision:
            flags.append("decision-date:differs-from-dataset")
        if decision > _dt.date.today().isoformat():
            flags.append("decision-date:in-future")
        header = result.value("header_date")
        if header and header != decision:
            flags.append("decision-date:differs-from-page-header")
    header_dockets = {v.replace("‑", "-") for v in result.values("header_file_number")}
    for value in result.values("header_case_number"):
        header_dockets |= set(re.findall(r"\d{4,6}", value))
    if header_dockets and result.first("docket") and not (header_dockets & set(result.values("docket"))):
        flags.append("docket:differs-from-page-header")
    signatures = {f.attrs.get("key") for f in result.all("signature") if len(f.attrs.get("key", "")) > 2}
    authors = {f.attrs.get("key") for f in result.all("author")}
    on_panel = {f.attrs.get("key") for f in result.all("panel_judge")}
    if signatures and authors and not (signatures & authors) and not (result.court == "FCA" and signatures & on_panel):
        flags.append("author:differs-from-signature")
    back_dockets = set(result.values("back_docket"))
    dockets = set(result.values("docket"))
    if dockets and _DOCKET_LINE_OTHER_LABEL.search(text[:6000]):
        flags.append("docket:line-names-another-file")  # the file after "Cross-reference:" is another proceeding, not a file of this decision
    if back_dockets and dockets and not (back_dockets & dockets):
        flags.append("docket:cover-differs-from-back-sheet")
    elif result.court in ("FC", "FCA") and dockets:
        # the page header or the back sheet names a file number the cover list lacks: the list may be short.
        # An appeal's back sheet also names the file of the court below (IMM-, T-): only A- files count there.
        extra = {d for d in (back_dockets | header_dockets) if _DOCKET_RE.fullmatch(d)} - dockets
        if result.court == "FCA":
            extra = {d for d in extra if d.startswith("A-")}
        if not extra:
            # "Docket T-2291-98" above a second set of parties, or "FILE: T-2291-98" on the back sheet: a labelled
            # file number anywhere on the cover or the back sheet that is not among the stored ones
            labelled = {d.replace("- ", "-") for m in _DOCKET_LABEL_LINE.finditer(text[:8000] + "\n" + text[-8000:]) for d in _DOCKET_SPACED_RE.findall(m.group(1))} - dockets
            extra = {d for d in labelled if d.startswith("A-")} if result.court == "FCA" else labelled
        if extra:
            flags.append("docket:cover-list-may-be-incomplete")
    panel_keys = {f.attrs.get("key") for f in result.all("panel_judge")}
    if panel_keys:
        for f in result.all("author") + result.all("concurring_judge"):
            if f.attrs.get("key") not in panel_keys and f.attrs.get("key") != "chiefjustice":
                flags.append(f"judge:{f.name}-not-on-panel")
                break
    if result.court == "FCA" and len(panel_keys) not in {1, 3, 5} and result.first("panel_judge"):
        flags.append("panel:unusual-size")
    if result.court == "SCC":
        # the judges listed in the page header are a second source for the panel printed on the cover
        header_keys = {surname_key(v) for v in result.values("header_judge")}
        cover_panel = {f.attrs.get("key") for f in result.all("panel_judge") if not f.rule.startswith("header:")}
        if header_keys and cover_panel and header_keys != cover_panel:
            flags.append("panel:differs-from-page-header")
        if panel_keys and not (3 <= len(panel_keys) <= 9):
            flags.append("panel:unusual-size")
        report_dates = result.values("scc_line_date")
        # earlier dates of the same year on that line are hearing dates ("1967: October 12; November 28.")
        if decision and report_dates and decision not in report_dates and not (max(report_dates) < decision and max(report_dates)[:4] == decision[:4]):
            flags.append("decision-date:differs-from-report-date-line")
    if result.court in {"FC", "FCA"} and result.first("decision_date"):
        signed = set()
        for m in re.finditer(r"(?m)^[ \t]*(?:Judge|JUDGE|Juge|JUGE|J\.F\.C\.C\.|J\.F\.C\.|J\.C\.F\.C\.|Prothonotary|PROTHONOTARY|Protonotaire)[ \t.]*\n((?:[^\n\d]{0,40}\n)?[^\n]{0,40})$", text):
            if not re.search(r"(?i)translat|traduc|annex|schedule|appendi|date\s*:|docket|dossier|day of", m.group(1)):
                signed.update(d[0] for d in find_dates(m.group(1).split("\n")[-1]))
        if signed and result.first("decision_date").value not in signed:
            flags.append("decision-date:differs-from-signature-date")  # header "20010514", under the signature "May 16, 2001"
    if result.court in {"FC", "FCA"}:
        headings = len(re.findall(r"(?im)^[ \t]*(?:APPEARANCES(?: BY)?|COMPARUTIONS|ONT COMPARU)[ \t]*:", text))
        if not headings and re.search(r"(?m)^[ \t]*(?:APPEARANCES(?: BY)?|COMPARUTIONS|ONT COMPARU)[ \t]*$", text):
            headings = 1  # the heading printed with no colon
        if headings > 1 and result.first("counsel"):
            flags.append("counsel:more-than-one-back-sheet")  # joined files: names from different sheets may be mixed
        elif headings and not result.first("counsel"):
            flags.append("counsel:heading-without-names")
        elif not result.first("counsel"):
            sheet = max(text.rfind("STYLE OF CAUSE"), text.rfind("INTITULÉ"))
            record = [m.start() for m in re.finditer(r"(?i)\bsolicitors of record\b|\bavocats inscrits au dossier\b|\bprocureurs inscrits au dossier\b", text)]
            if sheet < 0 and record and record[-1] > len(text) // 2:
                sheet = max(0, record[-1] - 1500)
            if sheet >= 0 and re.search(
                r"(?im)^[^\n]{0,70}\b(?:(?:for|pour)\s+(?:the\s+|le\s+|la\s+|les\s+|l['’]\s?)?(?:first\s+|second\s+)?(?:applicants?|respondents?|plaintiffs?|defendants?|appellants?|demandeur|demanderesse|d[ée]fendeur|d[ée]fenderesse|requ[ée]rant|intim[ée]|appelant)\w*(?:\s*/\s*[a-zà-ÿ][a-zà-ÿ ]{0,50}|\s+(?:by|to)\s+counter-?\s?claim)*|on\s+(?:his|her|their|its)\s+own\s+behalf|self[- ]represented)[ \t.,;:)]*$",
                text[sheet:],
            ):
                flags.append("counsel:side-lines-without-names")  # a back sheet with side lines and no counsel read: an unknown heading, or no APPEARANCES block at all
            elif sheet >= 0 and _GLUED_SIDE_LINE.search(text[sheet:]):
                flags.append("counsel:side-lines-without-names")  # "Mr. Anthony CreberFOR APPLICANT", "... FOR RESPONDENT (APOTEX)" under "WRITTEN SUBMISSIONS:": side lines the reader did not read

    if result.court in {"FC", "FCA"} and not result.first("counsel") and "counsel:side-lines-without-names" not in flags and "counsel:heading-without-names" not in flags:
        sheet = max(text.rfind("STYLE OF CAUSE"), text.rfind("INTITULÉ"))
        if sheet >= 0 and re.search(r"(?m)^[ \t]*(?:FOR|POUR)[ \t]+(?:THE[ \t]+|LE[ \t]+|LA[ \t]+|LES[ \t]+|L['’][ \t]?)[A-ZÀ-Ý]{4,}(?:[ \t]+[A-ZÀ-Ý]+){0,3}[ \t.,;:)]*$", text[sheet:]):
            flags.append("counsel:side-lines-without-names")  # "FOR THE COMPLAINANT", "FOR THE EMPLOYER": side words the reader does not know, under a heading it does not know
    if result.court in {"FC", "FCA"} and any(len(f.value) > 3 and re.search("(?i)" + re.escape(f.value) + _NONE_LINE, text[-12000:]) for f in result.all("counsel")):
        flags.append("counsel:name-above-a-none-line")  # a name, then "N/A", then the side line: nobody appeared for that side, so the name is not that side's counsel

    if result.court in {"FC", "FCA"} and not result.first("self_represented") and not any(f.attrs.get("self_represented") for f in result.all("counsel")):
        sheet = re.search(r"(?ims)^[ \t]*(?:APPEARANCES(?: BY)?|COMPARUTIONS|ONT COMPARU|WRITTEN (?:SUBMISSIONS|REPRESENTATIONS)(?: BY)?)\b(.*?)(?=^[ \t]*(?:SOLICITORS|AVOCATS|PROCUREURS)\b|\Z)", text[-12000:])
        own = [" " + " ".join(re.sub(r"[^\w]+", " ", _fold(p.value)).split()) + " " for p in result.all("party") if not p.attrs.get("government")]
        stored = {" ".join(re.sub(r"[^\w]+", " ", _fold(f.value)).split()) for f in result.all("counsel")}
        if sheet and own:
            lines = sheet.group(1)[:3000].split("\n")
            sides = {f.attrs.get("side") for f in result.all("counsel")}
            for i, line in enumerate(lines):
                label = re.search(r"(?i)\b(?:for|pour)\b.*$", line)
                name = line[: label.start()] if label else line
                name = " ".join(re.sub(r"[^\w]+", " ", _fold(re.sub(r"(?i)^\s*(?:mr|mrs|ms|miss|dr|me|mme|m)\b\.?", "", name))).split())
                if len(name.split()) < 2 or name in stored or not any(f" {name} " in o for o in own):
                    continue
                # the side line on the same line, or directly under the name
                side = re.match(r"(?i)\s*for\s+(?:the\s+)?(applicant|respondent|plaintiff|defendant|appellant)s?\b", label.group(0) if label else (lines[i + 1] if i + 1 < len(lines) else ""))
                if side and side.group(1).lower() not in sides:
                    flags.append("counsel:party-in-person-not-recorded")  # "Xin Zhou / FOR THE RESPONDENT": the respondent's own name on the sheet, and neither a counsel entry nor an in-person fact stored for that side
                    break

    if result.court in {"FC", "FCA"}:
        # the in-person fact taken from a solicitors-of-record entry that lies far below the heading, or whose side line is a
        # sentence: text printed after the sheet
        # (a schedule of an Act: "may individually for himself or herself ... in his or her own name") read as part of the sheet
        marked = [f for f in result.all("solicitor") if f.attrs.get("self_represented") and f.start is not None]
        if marked and result.first("self_represented") and not any(f.attrs.get("self_represented") for f in result.all("counsel")):
            headings = [m.start() for m in re.finditer(r"(?i)\bsolicitors? o[fn] (?:the )?record\b|\bavocats? inscrits?\b|\bprocureurs? inscrits?\b|\bavocats? au dossier\b|\bprocureurs? au dossier\b", text)]
            for f in marked:
                above = [h for h in headings if h <= f.start]
                # a real side line is short; a sentence of running text is not one
                if not above or f.start - above[-1] > 1500 or len(f.attrs.get("side_as_printed") or "") > 120:
                    flags.append("counsel:in-person-fact-outside-the-sheet")
                    break
        # "Teleconference: Mr. Norm Cuddy": a label ending in a colon stored inside a name
        if any(re.match(r"\s*[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ' -]{2,30}:\s*\S", f.value) for f in result.all("counsel")):
            flags.append("counsel:name-holds-a-label")
        # "Karen Jones / APPLICANT / FOR RESPONDENTS": two side lines of different sides directly under each other; whose counsel the name is cannot be told
        block = re.search(r"(?ims)^[ \t]*(?:APPEARANCES(?: BY)?|COMPARUTIONS|ONT COMPARU|WRITTEN (?:SUBMISSIONS|REPRESENTATIONS)(?: BY)?)\b(.*?)(?=^[ \t]*(?:SOLICITORS|AVOCATS|PROCUREURS)\b|\Z)", text[-12000:])
        if result.first("counsel") and block:
            for m in re.finditer(
                r"(?im)^[ \t]*(?:for[ \t]+(?:the[ \t]+)?)?(applicant|respondent|plaintiff|defendant|appellant)s?[ \t.,;:]*\n[ \t]*for[ \t]+(?:the[ \t]+)?(applicant|respondent|plaintiff|defendant|appellant)s?[ \t.,;:]*$",
                block.group(1)[:3000],
            ):
                if m.group(1).lower() != m.group(2).lower():
                    flags.append("counsel:two-side-lines-under-one-name")
                    break

    flags = sorted(set(flags))
    return ("flagged" if flags else "passed"), flags
