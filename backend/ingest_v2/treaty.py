"""Treaties as stored laws (offline): the Refugee Convention (UNTS 189) and its 1967 Protocol (UNTS 606).

Source: the English text in data/reference_library/non_xml_authorities/*.txt, which is the OCR text layer of the United
Nations Treaty Series scan. It is an UNOFFICIAL source (reading errors are possible; the page says so, UNOFFICIAL_NOTICE).
The text is cut into articles and their numbered or lettered parts and written as Justice-style XML, so the same reader,
checks and writer as the federal laws apply. Nothing here touches a database.

Addresses: article N is "N"; a numbered paragraph is "N(1)"; a lettered item is "N(a)" or "N(1)(a)". Article 1 has
sections A to F: "1(A)", "1(A)(1)", "1(F)(a)". Protocol articles keep their Roman numbers: "I", "I(1)".
OCR repairs are listed in OCR_FIXES (each one is a reading error checked against the scan) and every word the splitter
rejoined across a line break is returned in the join log so a reviewer can read them.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

TREATY_READER_VERSION = "0.1.0"

UNOFFICIAL_NOTICE = (
    "Unofficial text. This is a machine-read copy of the {name} from the United Nations Treaty Series ({vol}). "
    "It may contain reading errors. Check the official text before relying on it."
)

INSTRUMENTS = {
    "international.refugee_convention": {
        "law_id": "treaties/UNTS-189",
        "file": "refugee_convention_1951_unts_189.txt",
        "title": "Convention relating to the Status of Refugees (Geneva, 28 July 1951)",
        "short": "1951 Refugee Convention",
        "name": "1951 Refugee Convention",
        "vol": "vol. 189",
        "roman": False,
    },
    "international.refugee_protocol": {
        "law_id": "treaties/UNTS-606",
        "file": "refugee_protocol_1967_unts_606.txt",
        "title": "Protocol relating to the Status of Refugees (New York, 31 January 1967)",
        "short": "1967 Refugee Protocol",
        "name": "1967 Protocol relating to the Status of Refugees",
        "vol": "vol. 606",
        "roman": True,
    },
}

# Reading errors in the scan's text layer, each checked against the scan page image (see the hand-check table).
# (article, text as read, text as printed)
OCR_FIXES: list[tuple[str, str, str]] = [
    ("1", "(V) \"events occurring in Europe or elsewhere", "(b) \"events occurring in Europe or elsewhere"),
    ("1", "1926 ! and 30 June 19282", "1926 and 30 June 1928"),
    ("1", "28 October 1933s", "28 October 1933"),
    ("1", "and 10 February 1938 4, the Protocol of 14 September 19395", "and 10 February 1938, the Protocol of 14 September 1939"),
    ("1", "of the Internationa] Refugee Organization ;6", "of the International Refugee Organization ;"),
    ("1", "the projection of one of the countries", "the protection of one of the countries"),
    ("1", "ai", ""),
    ("1", "Organ ization", "Organization"),
    ("31", "a reason able period", "a reasonable period"),
    ("33", "OK RETURN", "OR RETURN"),
    ("II", "(6) The implementation of the present Protocol", "(b) The implementation of the present Protocol"),
    ("pre", "28 July 195P", "28 July 1951"),
    ("19", "staying in theii territory", "staying in their territory"),
    ("41", "provisions shaJl apply", "provisions shall apply"),
    ("17", "three years© residence", "three years' residence"),
    ("7", "three years© residence", "three years' residence"),
    ("24", "women©s work", "women's work"),
    ("37", "1922, * 31 May", "1922, 31 May"),
    ("37", "1926,z 30 June 1928s and", "1926, 30 June 1928 and"),
    ("37", "1933* and 10 February 1938,5 the Protocol of 14 September 19396 and", "1933 and 10 February 1938, the Protocol of 14 September 1939 and"),
    ("37", "of 15 October 1946. ©", "of 15 October 1946."),
    ("7", "-t. The Contracting States shall consider favourably", "4. The Contracting States shall consider favourably"),
    ("46", "(/) Of denunciations", "(f) Of denunciations"),
]

_HDR = re.compile(r"^\s*(No\. \d+\s*$|\d+_*\s+United Nations\b|United Nations\s+—?\s*Treaty Series\s+\d{4}\s+\d+\s*$)")
_FOOT = re.compile(r"^(\S{1,3}\s+(League of Nations|United Nations), Treaty Series|\d\s+On the recommendation of the Executive Committee)")
_TAIL_MARKERS = ("and each Contracting State shall make a declaration",)
_ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]


def _clean(lines: list[str]) -> list[str]:
    """Drop page headers and footnotes. Footnotes sit at the foot of a page, so a footnote block runs to the next page header."""
    out: list[str] = []
    in_foot = False
    for l in lines:
        s = l.rstrip()
        if not s.strip() or s.strip() == "/":
            continue
        if _HDR.match(s):
            in_foot = False
            continue
        if _FOOT.match(s):
            in_foot = True
        if in_foot:
            continue
        out.append(s.strip())
    return out


def _join(parts: list[str], is_word, log: list[tuple[str, str, str]], where: str) -> str:
    """Join wrapped lines. The scan dropped the hyphen at line ends, so "treat" + "ment" must become "treatment": a join is
    made only when the first piece alone is not a word or the second piece alone is not a word, and the whole is."""
    text = ""
    for p in parts:
        if not text:
            text = p
            continue
        a = re.search(r"([A-Za-z]+)$", text)
        b = re.match(r"([a-z]+)", p)
        if a and b and is_word is not None:
            left, right = a.group(1), b.group(1)
            whole = (left + right).lower()
            if is_word(whole) and (not is_word(right.lower(), True) or not is_word(left.lower(), True)) and len(right) >= 2:
                text += p
                log.append((where, left + " " + right, left + right))
                continue
        text += " " + p
    text = re.sub(r"\s+", " ", text).strip()
    m = re.match(r"art([IVX0-9]+)", where)
    if m:  # wording repairs that span a line break are applied to the joined words
        for art, bad, good in OCR_FIXES:
            if art == m.group(1) and good and " " in bad and bad in text and "\n" not in bad:
                text = text.replace(bad, good)
    return text


def _letter_next(prev: str | None) -> str:
    return "a" if prev is None else chr(ord(prev) + 1)


class _Unit:
    def __init__(self, kind: str, label: str, first: str):
        self.kind, self.label = kind, label
        self.parts = [first] if first else []
        self.children: list[_Unit] = []
        self.tail: list[str] = []  # words printed after this unit's list of items (they belong to the unit, not the last item)
        self.in_tail = False


def _match(kind: str, line: str):
    if kind == "SEC":
        return re.match(r"^([A-F])\.\s+(.*)$", line)
    if kind == "NUM":
        return re.match(r"^(\d+)\.\s+(.*)$", line)
    if kind == "PNUM":
        return re.match(r"^\((\d+)\)\s+(.*)$", line)
    if kind == "PALPHA":
        return re.match(r"^\(([a-z])\)\s+(.*)$", line)
    return None


def _expected(kind: str, prev: str | None) -> str:
    if kind == "SEC":
        return "A" if prev is None else chr(ord(prev) + 1)
    if kind in ("NUM", "PNUM"):
        return "1" if prev is None else str(int(prev) + 1)
    return _letter_next(prev)


def _split_first_child(unit: _Unit, stack: list) -> None:
    """Article 1 B prints "B. (1) For the purposes ...": the "(1)" is the first child of section B, not part of its words."""
    if unit.kind == "SEC" and unit.parts:
        m = re.match(r"^\(1\)\s+(.*)$", unit.parts[0])
        if m:
            unit.parts = []
            kid = _Unit("PNUM", "1", m.group(1))
            unit.children.append(kid)
            stack.append(kid)


def _parse_units(lines: list[str], article1: bool) -> _Unit:
    root = _Unit("ROOT", "", "")
    stack: list[_Unit] = [root]
    kinds_first = ["SEC"] if article1 else ["NUM", "PNUM", "PALPHA"]
    for line in lines:
        placed = False
        # candidates, deepest first: next sibling of each open unit, or first child of the deepest unit
        for depth in range(len(stack) - 1, -1, -1):
            unit = stack[depth]
            # next sibling of unit (unit's parent is stack[depth-1])
            if depth >= 1:
                m = _match(unit.kind, line)
                if m and m.group(1) == _expected(unit.kind, unit.label):
                    parent = stack[depth - 1]
                    new = _Unit(unit.kind, m.group(1), m.group(2))
                    parent.children.append(new)
                    del stack[depth:]
                    stack.append(new)
                    _split_first_child(new, stack)
                    placed = True
                    break
            if depth == len(stack) - 1:
                for kind in (kinds_first if unit.kind == "ROOT" else (["PNUM", "PALPHA"] if unit.kind in ("SEC", "NUM") and article1 else ["PALPHA"] if unit.kind != "PALPHA" else [])):
                    m = _match(kind, line)
                    if m and m.group(1) == _expected(kind, None):
                        new = _Unit(kind, m.group(1), m.group(2))
                        unit.children.append(new)
                        stack.append(new)
                        placed = True
                        break
                if placed:
                    break
        if not placed:
            tgt = stack[-1]
            if tgt.kind == "PALPHA" and len(stack) >= 2 and line.startswith(_TAIL_MARKERS) and stack[-2].kind != "ROOT":
                tgt.in_tail = False
                stack[-2].in_tail = True  # "and each Contracting State shall make a declaration ..." closes article 1 B (1)
                stack[-2].tail.append(line)
            elif any(u.in_tail for u in stack):
                next(u for u in reversed(stack) if u.in_tail).tail.append(line)
            else:
                tgt.parts.append(line)
    return root


def _emit(parent: ET.Element, unit: _Unit, level_tags: list[str], is_word, log, where: str) -> None:
    for ch in unit.children:
        tag = level_tags[0]
        e = ET.SubElement(parent, tag)
        ET.SubElement(e, "Label").text = ch.label
        ET.SubElement(e, "Text").text = _join(ch.parts, is_word, log, f"{where}({ch.label})")
        _emit(e, ch, level_tags[1:] or ["Subsubclause"], is_word, log, f"{where}({ch.label})")
        if ch.tail:
            c = ET.SubElement(e, "Continued" + tag)
            ET.SubElement(c, "Text").text = _join(ch.tail, is_word, log, f"{where}({ch.label})")


def _fix(article: str, lines: list[str]) -> list[str]:
    out = list(lines)
    for art, bad, good in OCR_FIXES:
        if art != article:
            continue
        for i, l in enumerate(out):
            if good == "":
                if l == bad:
                    out[i] = ""
            elif bad in l:
                out[i] = l.replace(bad, good)
    return [l for l in out if l]


def _articles(lines: list[str], roman: bool):
    """[(article label, title, [body lines])] from the cleaned lines; Convention articles are numbered by sequence because
    the scan misreads two headings ("Article li" = 14, "Article .1-5" = 15)."""
    heads = []
    if roman:
        for i, l in enumerate(lines):
            m = re.match(r"^Article\s+([IVX]+)\s*$", l)
            if m:
                heads.append((i, m.group(1)))
    else:
        for i, l in enumerate(lines):
            if re.match(r"^Article\s+\S+\s*$", l):
                heads.append((i, str(len(heads) + 1)))
    out = []
    for k, (i, label) in enumerate(heads):
        j = heads[k + 1][0] if k + 1 < len(heads) else len(lines)
        body = _fix(label, lines[i + 1 : j])
        title_lines = []
        while body and (body[0].isupper() or re.match(r'^[A-Z"“(’‘ ,\-\)\'”]+$', body[0].replace(".", "")) and not re.match(r"^\(?[a-z0-9]\)?\.? ", body[0])):
            title_lines.append(body.pop(0))
        out.append((label, " ".join(title_lines).strip(), body))
    return out


def convert(instrument_key: str, text: str, is_word=None) -> tuple[bytes, list[str], list[tuple[str, str, str]]]:
    """OCR text -> (Justice-style XML, flags, join log)."""
    spec = INSTRUMENTS[instrument_key]
    lines = text.split("\n")
    if spec["roman"]:
        start = next(i for i, l in enumerate(lines) if re.match(r"^Have agreed as follows", l))
        end = next((i for i, l in enumerate(lines) if i > start and re.match(r"^IN FAITH WHEREOF", l)), len(lines))
    else:
        start = next(i for i, l in enumerate(lines) if re.match(r"^HAVE AGREED as follows", l))
        end = next(i for i, l in enumerate(lines) if i > start and re.match(r"^IN FAITH WHEREOF", l))
    pre_start = next((i for i, l in enumerate(lines) if re.match(r"^(PREAMBLE|The States Parties to the present Protocol)", l)), None)
    clean = _clean(lines[start + 1 : end])
    flags: list[str] = ["unofficial_source_ocr"]
    log: list[tuple[str, str, str]] = []
    root = ET.Element("Statute")
    ident = ET.SubElement(root, "Identification")
    ET.SubElement(ident, "LongTitle").text = spec["title"]
    ET.SubElement(ident, "ShortTitle").text = spec["short"]
    ET.SubElement(ident, "Chapter").append(_el("ConsolidatedNumber", spec["law_id"].split("/")[1]))
    note = ET.SubElement(ident, "ReaderNote")
    ET.SubElement(note, "Note").text = UNOFFICIAL_NOTICE.format(name=spec["name"], vol=spec["vol"])
    if pre_start is not None and pre_start < start:
        pre = _clean(lines[pre_start:start + 1])
        intro = _join(pre, is_word, log, "preamble")
        for art, bad, good in OCR_FIXES:
            if art == "pre" and bad in intro:
                intro = intro.replace(bad, good)
        ET.SubElement(root, "Introduction").text = intro
    body = ET.SubElement(root, "Body")
    chap_re = re.compile(r"^CHAPTER\s+([IVX]+)\s*$")
    arts = _articles(clean, spec["roman"])
    # chapter headings sit between articles (last lines of the previous article's body)
    first_chapter = next((l for l in clean if chap_re.match(l)), None)
    if first_chapter and clean.index(first_chapter) < next((i for i, l in enumerate(clean) if re.match(r"^Article\s+\S+\s*$", l)), 10**9):
        i0 = clean.index(first_chapter)
        h0 = ET.SubElement(body, "Heading", {"level": "1"})
        ET.SubElement(h0, "Label").text = "CHAPTER " + chap_re.match(first_chapter).group(1)
        ET.SubElement(h0, "TitleText").text = clean[i0 + 1] if i0 + 1 < len(clean) else ""
    for label, title, blines in arts:
        blines = _fix(label, blines)
        chap = None
        keep = []
        for i, l in enumerate(blines):
            m = chap_re.match(l)
            if m:
                chap = (m.group(1), blines[i + 1] if i + 1 < len(blines) else "")
                keep = blines[:i]
                rest = blines[i + 2 :]
                blines = keep
                pending_chapter = chap
                break
        else:
            pending_chapter = None
        sec = ET.SubElement(body, "Section")
        if title:
            ET.SubElement(sec, "MarginalNote").text = title  # as printed (capitals)
        ET.SubElement(sec, "Label").text = label
        unit = _parse_units(blines, article1=(label == "1" and not spec["roman"]))
        ET.SubElement(sec, "Text").text = _join(unit.parts, is_word, log, f"art{label}")
        if label == "1" and not spec["roman"]:
            _emit(sec, unit, ["Subsection", "Paragraph", "Subparagraph"], is_word, log, f"art{label}")
        else:
            # numbered paragraphs are Subsections; lettered items are Paragraphs of the section or the subsection
            _emit(sec, unit, ["Subsection", "Paragraph", "Subparagraph"] if any(c.kind == "NUM" for c in unit.children) else ["Paragraph", "Subparagraph"], is_word, log, f"art{label}")
        if pending_chapter:
            h = ET.SubElement(body, "Heading", {"level": "1"})
            ET.SubElement(h, "Label").text = "CHAPTER " + pending_chapter[0]
            ET.SubElement(h, "TitleText").text = pending_chapter[1].title() if pending_chapter[1].isupper() else pending_chapter[1]
    n_articles = len(arts)
    if not spec["roman"] and n_articles != 46:
        flags.append(f"article_count_{n_articles}")
    if spec["roman"] and n_articles != 11:
        flags.append(f"article_count_{n_articles}")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), flags, log


def _el(tag: str, text: str) -> ET.Element:
    e = ET.Element(tag)
    e.text = text
    return e


def convert_file(instrument_key: str, source_dir: str | Path, is_word=None):
    return convert(instrument_key, (Path(source_dir) / INSTRUMENTS[instrument_key]["file"]).read_text(encoding="utf-8"), is_word)


# ---- which reference goes to which stored treaty, and how its label is read -------------------------------------------

KEY_TO_LAW = {k: v["law_id"] for k, v in INSTRUMENTS.items()}

_ART1 = re.compile(r"^1\s*\(?([A-Fa-f])\)?\s*(.*)$")


def law_for_key(instrument_key: str | None) -> str | None:
    return KEY_TO_LAW.get(instrument_key or "")


def normalize_provision(instrument_key: str | None, provision: str | None) -> str | None:
    """Read a reference label the way the treaty prints it: "1E" and "1(e)" are article 1, section E ("1(E)"), "1F(b)"
    and "1(f)(a)" are "1(F)(b)" and "1(F)(a)"; "1A(2)" is "1(A)(2)"; "33(2)" is unchanged. Anything else is returned as
    written (the link step then walks up to the parent)."""
    if provision is None or instrument_key not in KEY_TO_LAW:
        return provision
    p = re.sub(r"\s+", "", provision).strip(".,;")
    p = re.sub(r"^1([A-Fa-f])(?=[a-z]\)?$)", r"1(\1)", p)  # glued "1Fa)" -> "1(F)a)"
    m = _ART1.match(p)
    if m and (p.startswith("1(") and re.match(r"^1\([A-Fa-f]\)", p) or re.match(r"^1[A-Fa-f]", p)):
        letter = m.group(1).upper()
        rest = re.sub(r"^\(?[A-Fa-f]\)?", "", p[1:], count=1)
        rest = rest.strip()
        rest = re.sub(r"^\(?([a-z0-9]+)\)?$", r"(\1)", rest) if rest else ""
        rest = re.sub(r"\)\)+", ")", rest)
        return f"1({letter}){rest}"
    return p
