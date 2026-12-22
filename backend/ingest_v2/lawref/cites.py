"""Printed law citations: "R.S.C., 1985, c. F-14", "SC 2001, c 27", "SOR/2002-227", "C.R.C., c. 663", "R.S.O. 1990, c. H.8".

find(text, pos) reads one at a position; the result says whose law it is and, for a federal one, which chapter or number.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# code printed (letters only) -> (jurisdiction, True when it is a revision, False when it is an annual volume)
_CODES = {
    "RSC": ("CA", True), "SC": ("CA", False), "LRC": ("CA", True), "LC": ("CA", False), "SRC": ("CA", True), "RS": ("CA", True), "LR": ("CA", True),
    "RSO": ("ON", True), "SO": ("ON", False), "LRO": ("ON", True), "LO": ("ON", False),
    "RSBC": ("BC", True), "SBC": ("BC", False), "RSA": ("AB", True), "SA": ("AB", False),
    "RSM": ("MB", True), "SM": ("MB", False), "CCSM": ("MB", True), "CPLM": ("MB", True), "LRM": ("MB", True), "LM": ("MB", False),
    "RSS": ("SK", True), "SS": ("SK", False), "RSNB": ("NB", True), "SNB": ("NB", False), "LRNB": ("NB", True), "LNB": ("NB", False),
    "RSNS": ("NS", True), "SNS": ("NS", False), "RSN": ("NL", True), "SN": ("NL", False), "RSNL": ("NL", True), "SNL": ("NL", False),
    "RSPEI": ("PE", True), "SPEI": ("PE", False), "RSY": ("YT", True), "SY": ("YT", False), "RSYT": ("YT", True), "SYT": ("YT", False),
    "RSNWT": ("NT", True), "SNWT": ("NT", False), "SNU": ("NU", False),
    "RSQ": ("QC", True), "SQ": ("QC", False), "LRQ": ("QC", True), "LQ": ("QC", False), "CQLR": ("QC", True), "RLRQ": ("QC", True),
}


def _dotted(code: str) -> str:
    return r"".join(re.escape(c) + r"\.? ?-?" for c in code)


_LAW_CODES = "|".join(_dotted(c) for c in sorted(_CODES, key=len, reverse=True))
_YEAR = r"(?:1[789]|20)\d\d(?: ?[-/] ?\d{2,4})*"
_PROV_NAME = {"CANADA": "CA", "ONTARIO": "ON", "UPPERCANADA": "ON", "BRITISHCOLUMBIA": "BC", "ALBERTA": "AB", "MANITOBA": "MB", "SASKATCHEWAN": "SK", "NEWBRUNSWICK": "NB", "NOVASCOTIA": "NS",
              "NEWFOUNDLAND": "NL", "PRINCEEDWARDISLAND": "PE", "QUEBEC": "QC"}
_WORDS_OF = r"(?P<rev>Revised |Consolidated )?(?:Statutes?|Ordinances) of (?P<of>Canada|Ontario|Upper Canada|British Columbia|Alberta|Manitoba|Saskatchewan|New Brunswick|Nova Scotia|Newfoundland|Prince Edward Island|Qu[eé]bec)"
STATUTE = re.compile(
    r"(?<![A-Za-z.])(?P<code>" + _LAW_CODES + r"|R\. ?S\. ?Nfld\.?|S\. ?Nfld\.?|R\.S\.P\.E\.I\.?|C\. ?S\. ?C\.|C\. ?S\. ?L\. ?C\.|C\. ?S\. ?U\. ?C\.|" + _WORDS_OF + r")[ .,;]*"
    r"(?:\(?(?P<year>" + _YEAR + r")\)?)?[ .,;]*(?:(?<=[,\d])\n[ ]?(?=c\.? ?[A-Z\d]))?(?:\((?P<sup0>\d\w* ?Supp?\.?|U\. ?K\.|[^()\n]{1,18})\)[ .,;]*)?"
    r"(?:cc?|ch|cap|chaps?|chapters?|chapitre)\b\.?,? ?(?P<ch>C\.C\.S\.M|[A-Z]{1,3} ?[-. ]{0,2} ?\d+(?:[.,]\d+)*(?!\d)|\d+(?:\.\d+)*|[A-Z]{3}-\d+)"
    r"(?:,? ?\(?(?P<sup>(?:\d\w*|\d(?:st|nd|rd|th|er|e)) ?(?:Supp?|suppl)\.?)\)?)?(?P<r>,? r\.? ?\d+(?:\.\d+)?(?![\d(]))?"
)
# "chapter 61 of the Revised Statutes of Ontario, 1937", "ch. 89, Statutes of Canada, 1912", "ch. 61 R.S.O."
BACKWARD = re.compile(
    r"\b(?:cc?|ch|chaps?|chapters?|Chap|Chapter|Ch)\b\.? ?(?P<ch>[A-Z]{1,2}-?\d+(?:\.\d+)?|\d{1,4}[a-zA-Z]?)(?:,| ?\([^()\n]{1,60}\),?)? (?:of (?:the )?)?(?:" + _WORDS_OF + r"|(?P<code>" + _LAW_CODES + r")(?![A-Za-z]))"
    r"(?:(?:,| of| for|\.)? ?\(?(?P<year>" + _YEAR + r")\)?)?(?![ ,.]*(?:c|ch|chap|chapter)\b)"
)
REG = re.compile(
    r"(?<![A-Za-z.])(?:(?P<sor>S\.? ?O\.? ?R\.?|D\.? ?O\.? ?R\.? ?S\.?|SI|S\.I\.|TR)[ ./-]{0,3}(?P<y>\d{2,4}) ?- ?(?P<n>\d{1,4})\b"
    r"|(?P<crc>C\.? ?R\.? ?C\.?)[ ,.]*(?:\(?(?:Vol\. [IVX]+,? ?)?(?:19\d\d)?\)?)[ ,.]*(?:c|ch|chap)?\.? ?(?P<cn>\d{1,4})\b"
    r"|(?P<rrs>R\.? ?R\.? ?S\.?(?:,? 1978)?,? c\.? ?[\w.-]+,? Reg\.? ?\d+)"
    r"|(?P<rrq>(?:R\.? ?R\.? ?Q\.?|R\.? ?Q\.?|C\.? ?Q\.? ?L\.? ?R\.?|R\.? ?L\.? ?R\.? ?Q\.?)[ ,]*(?:\(?(?:19|20)\d\d\)?)?[ ,]*(?:cc?|ch|chap)\b\.? ?[A-Z]{1,3}[-\u2011]\d+(?:\.\d+)*,? ?rr?\. ?\d+(?:\.\d+)?(?![\d(]))"
    r"|(?P<prov>(?:R\.? ?R\.? ?O\.?|O\.|Ont\.|Ontario|B\. ?C\.|Alta\.|Alberta|A\.|Man\.|M\.|Manitoba|N\. ?S\.|N\. ?B\.|N\.B\.|Sask\.|S\.|Nfld\.?|N\.L\.|P\.?E\.?I\.?|OC|O\. ?C\.|R\.? ?R\.? ?Q\.?|C\.?Q\.?L\.?R\.?|Yukon)"
    r"[ ,]*(?:1990|1980|1981|(?:19|20)\d\d)?[ ,]*Regs?\.?(?:ulation)?,? ?(?:No\.? ?)?\d+(?:[-/]\d+)?(?:/\d+)?))"
)
BARE_REG = re.compile(r"(?<![\w.])(?:Regulation|Reg\.|REGULATION),? (?:No\. ?)?\d{1,4}/\d{2}(?:\d\d)?\b(?!/)")  # "Regulation 175/83": the province is not printed
US = re.compile(r"\b\d+ ?U\. ?S\. ?C\.?(?:A\.?)?(?: ?(?:§+|ss?\.?))? ?\d+[\w()]*|\b\d+ ?C\. ?F\. ?R\.? ?(?:§+)? ?\d+[\w.()]*")
REGNAL = re.compile(
    r"\b\d{1,2}(?:(?: ?& ?|-| and )\d{1,2})? ?(?:Vict?\.?|Victoria|Geo\.?|George|Edw?\.?|Edward|Hen\.?|Henry|Car\.?|Charles|Eliz\.?|Elizabeth|Jac\.?|James|Jas\.?|W(?:ill?|m)?\.? ?(?:& ?(?:M(?:ar)?\.?|Mary))?|William(?: and Mary)?|Anne)"
    r" ?(?:[IVX]+|[1-8](?:st|nd|rd|th|d)?(?= ?[,.(]| c))?\.?[ ,]*(?:\((?:Imp|D|Can|Ont|Que|N\.S|N\.B|Dom|U\.K)\.?\)[ ,]*)?(?:st\. ?\d+,? ?)?(?:cc?|ch|cap|chap)\b\.? ?(\d+|[A-Z]\b)"
)
_PROV_WORD = {"O": "ON", "ONT": "ON", "ONTARIO": "ON", "RRO": "ON", "BC": "BC", "ALTA": "AB", "ALBERTA": "AB", "A": "AB", "MAN": "MB", "M": "MB", "MANITOBA": "MB",
              "NS": "NS", "NB": "NB", "SASK": "SK", "S": "SK", "NFLD": "NL", "NL": "NL", "PEI": "PE", "RRQ": "QC", "CQLR": "QC", "YUKON": "YT", "OC": "NL"}


@dataclass(frozen=True)
class Cite:
    start: int
    end: int
    juris: str  # "CA", "ON", ...
    kind: str  # "act" or "reg"
    year: str | None  # first year as printed
    number: str  # chapter ("I-2.5", "27") or regulation number ("SOR-2002-227", "C.R.C.,_c._663")
    revision: bool  # an R.S. volume (a revision), not an annual one
    supplement: str | None = None


def _chapter(ch: str) -> str:
    ch = ch.replace(",", ".")
    m = re.match(r"([A-Z]{1,3}) ?[-. ]{0,2} ?(\d.*)$", ch)
    return f"{m.group(1)}-{m.group(2)}" if m else ch


def _prov(name: str) -> str:
    return _PROV_NAME[re.sub(r"[^A-Z]", "", name.upper().replace("É", "E"))]


def _statute(m: re.Match) -> Cite:
    raw = m.group("code")
    code = re.sub(r"[^A-Za-z]", "", raw).upper()
    if "NFLD" in code:
        juris, rev = "NL", code.startswith("R")
    elif code in ("CSC", "CSLC", "CSUC"):  # the consolidated statutes of 1859 to 1861
        juris, rev = {"CSC": "CA", "CSLC": "QC", "CSUC": "ON"}[code], True
    elif m.group("of"):
        juris, rev = _prov(m.group("of")), bool(m.group("rev"))
    elif code == "RSPEI":
        juris, rev = "PE", True
    else:
        juris, rev = _CODES[code]
    year = (m.group("year") or "")[:4] or None
    if m.group("r") and juris == "QC":  # "CQLR, c. S-3.5, r. 2": a regulation under chapter S-3.5
        return Cite(m.start(), m.end(), "QC", "reg", year, _chapter(m.group("ch")) + m.group("r"), rev)
    end = m.start("r") if m.group("r") else m.end()
    return Cite(m.start(), end, juris, "act", year, _chapter(m.group("ch")), rev, m.group("sup") or m.group("sup0"))


def _backward(m: re.Match) -> Cite:
    year = (m.group("year") or "")[:4] or None
    if m.group("of"):
        juris, rev = _prov(m.group("of")), bool(m.group("rev"))
    else:
        juris, rev = _CODES[re.sub(r"[^A-Za-z]", "", m.group("code")).upper()]
    return Cite(m.start(), m.end(), juris, "act", year, _chapter(m.group("ch")), rev)


def _reg(m: re.Match) -> Cite:
    if m.group("sor"):
        s = re.sub(r"[^A-Z]", "", m.group("sor"))
        s = {"DORS": "SOR", "TR": "SI"}.get(s, s)
        y = m.group("y")
        return Cite(m.start(), m.end(), "CA", "reg", y if len(y) == 4 else "19" + y[-2:], f"{s}-{y}-{int(m.group('n'))}", False)
    if m.group("crc"):
        return Cite(m.start(), m.end(), "CA", "reg", "1978", f"C.R.C.,_c._{int(m.group('cn'))}", True)
    if m.group("rrs"):
        return Cite(m.start(), m.end(), "SK", "reg", None, m.group("rrs"), False)
    if m.group("rrq"):  # "R.R.Q. 1981, c. P-30, r. 15": regulation 15 under chapter P-30, not "rule 15"
        return Cite(m.start(), m.end(), "QC", "reg", None, m.group("rrq"), False)
    head = re.match(r"[A-Za-z. ]+", m.group("prov")).group(0)
    w = re.sub(r"[^A-Z]", "", re.sub(r"\bRegs?\b.*", "", head).upper())
    return Cite(m.start(), m.end(), _PROV_WORD.get(w, "?"), "reg", None, m.group("prov"), False)


def _regnal(m: re.Match) -> Cite:
    return Cite(m.start(), m.end(), "REGNAL", "act", None, m.group(0), False)


def match(text: str, pos: int) -> Cite | None:
    m = STATUTE.match(text, pos)
    if m:
        return _statute(m)
    m = REGNAL.match(text, pos)
    if m:
        return _regnal(m)
    m = BACKWARD.match(text, pos)
    if m:
        return _backward(m)
    m = REG.match(text, pos)
    return _reg(m) if m else None


def _bare(m: re.Match) -> Cite:
    return Cite(m.start(), m.end(), "?", "reg", None, m.group(0), False)


def find_all(text: str) -> list[Cite]:
    out = [_statute(m) for m in STATUTE.finditer(text)]
    out += [_backward(m) for m in BACKWARD.finditer(text)]
    out += [_reg(m) for m in REG.finditer(text)]
    out += [_regnal(m) for m in REGNAL.finditer(text)]
    out += [_bare(m) for m in BARE_REG.finditer(text)]
    out.sort(key=lambda c: (c.start, -c.end))
    keep: list[Cite] = []
    for c in out:
        if not keep or c.start >= keep[-1].end:
            keep.append(c)
    return keep


def reg_key(juris: str, number: str) -> str:
    """One key for a provincial regulation however it is printed: "O. Reg. 4/00", "Ont. Reg. 4/2000" -> "ON:4/00"; "S-3.5, r. 2" -> "QC:S-3.5 r2"."""
    if juris == "QC":
        m = re.search(r"([A-Z]{1,3}-\d[\d.]*|\d{4}C\d+)\W+r\.? ?(\d+(?:\.\d+)?)", number)
        return f"QC:{m.group(1)} r{m.group(2)}" if m else "QC:" + number
    m = re.search(r"\bc\.? ?([A-Z]{1,3}[-\u2011]\d[\d.]*)\W+Reg\.? ?(\d+)", number)
    if m:  # Saskatchewan: "R.R.S., c. C-39.2, Reg. 1"
        return f"{juris}:{m.group(1)} reg{m.group(2)}"
    m = re.search(r"(\d+)(?:[-/](\d+))?(?:/(\d+))?\D*$", number)
    if not m:
        return f"{juris}:{number}"
    a, b = m.group(1), m.group(3) or m.group(2)
    return f"{juris}:{int(a)}" + (f"/{b[-2:]}" if b else "")
