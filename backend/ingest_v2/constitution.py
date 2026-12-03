"""Constitution Acts text: Justice Laws "Constitutional Documents" page (HTML) in, Justice-style XML out (offline, pure).

The Justice XML repository has no Constitution Acts, so their text comes from the official page
https://laws-lois.justice.gc.ca/eng/const/FullText.html (Reproduction of Federal Law Order, SI/97-5: due diligence on
accuracy, not the official version). This module cuts that one HTML page into three instruments and writes each as XML
in the shape the law reader (laws.read_law) already understands, so the same reader, checks, writer and link step are
used unchanged:

  acts/CONST-1867   Constitution Act, 1867 (sections 1 to 147, six schedules)
  acts/CANADA-1982  Canada Act 1982 (UK Act, sections 1 to 4)
  acts/CONST-1982   Constitution Act, 1982 (Part I is the Canadian Charter of Rights and Freedoms: sections 1 to 34;
                    Parts II to VII: sections 35 to 61; the schedule). The Charter is NOT a separate law: "Charter s. 24"
                    and "Constitution Act, 1982 s. 24" are the same text, so a Charter reference links to
                    acts/CONST-1982 with the same section number (sections 1 to 34 only).

Addresses follow the Justice shape: ``24(1)``, ``11(d)``, ``91(24)`` (the numbered classes of s. 91 are paragraphs).
"""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup, Tag

CONSTITUTION_READER_VERSION = "0.1.0"

SOURCE_URL = "https://laws-lois.justice.gc.ca/eng/const/FullText.html"

INSTRUMENTS = {
    "acts/CONST-1867": ("CONSTITUTION ACT, 1867", "Constitution Act, 1867", "30 & 31 Victoria, c. 3 (U.K.)"),
    "acts/CANADA-1982": ("CANADA ACT 1982", "Canada Act 1982", "1982, c. 11 (U.K.)"),
    "acts/CONST-1982": ("CONSTITUTION ACT, 1982", "Constitution Act, 1982", "Schedule B to the Canada Act 1982 (U.K.)"),
}
CHARTER_LAW_ID = "acts/CONST-1982"
CHARTER_LAST_SECTION = 34

_SPACE = re.compile(r"\s+")
_PARA_CLASSES = {"Paragraph": "Paragraph", "Subparagraph": "Subparagraph", "Clause": "Clause", "Subclause": "Subclause", "Subsection": "Subsection"}
_NEXT_LEVEL = {"Section": "Subsection", "Subsection": "Paragraph", "Paragraph": "Subparagraph", "Subparagraph": "Clause", "Clause": "Subclause", "Subclause": "Subsubclause"}


def _is_note(c: Tag) -> bool:
    """A marginal note paragraph (class MarginalNote, or MarginalNoteDefinedTerm when it names a defined term)."""
    return any(x.startswith("MarginalNote") for x in (c.get("class") or []))


def _squash(s: str) -> str:
    return _SPACE.sub(" ", s).strip()


def _own_text(el: Tag) -> str:
    """Words of ``el`` itself: no label, no end-note link, no nested provision list, no marginal note."""
    c = BeautifulSoup(str(el), "lxml").find()
    for x in list(c.find_all(["ul", "li"])) if c.name not in ("li",) else []:
        x.decompose()
    for x in c.find_all("strong"):
        if x.find("a", class_="sectionLabel"):
            x.decompose()
    for x in c.select("span.lawlabel, span.wb-invisible, div.listItemLabel, p.MarginalNote, p.MarginalNoteDefinedTerm"):
        x.decompose()
    for x in c.find_all("a"):
        if (x.get("href") or "").startswith("#end") or "End note" in x.get_text():
            x.decompose()
    return _squash(c.get_text(""))


def _label_of(p: Tag) -> str:
    lab = p.find("span", class_="lawlabel")
    return _squash(lab.get_text()) if lab else ""


def _section_label(p: Tag) -> str | None:
    a = p.find("a", class_="sectionLabel")
    return _squash(a.get_text()) if a else None


def _li_continued(li: Tag, main: Tag | None, parent: ET.Element) -> None:
    """Words printed after a nested list inside the same list item (\"have the right to ...\" after paragraphs (a) and (b))."""
    for c in li.children:
        if isinstance(c, Tag) and c.name == "p" and c is not main and not _is_note(c):
            txt = _own_text(c)
            if txt:
                t = ET.SubElement(parent, "ContinuedSectionSubsection")
                ET.SubElement(t, "Text").text = txt


class _Doc:
    def __init__(self, key: str):
        self.key = key
        long_title, short_title, number = INSTRUMENTS[key]
        self.root = ET.Element("Statute")
        ident = ET.SubElement(self.root, "Identification")
        ET.SubElement(ident, "LongTitle").text = long_title.title() if long_title.isupper() else long_title
        ET.SubElement(ident, "ShortTitle").text = short_title
        ET.SubElement(ident, "Chapter").append(_el("ConsolidatedNumber", key.split("/")[1]))
        self.body = ET.SubElement(self.root, "Body")
        self.intro: ET.Element | None = None
        self.note: str | None = None
        self.sec: ET.Element | None = None
        self.sub: ET.Element | None = None
        self.last: ET.Element | None = None  # the element a following continued paragraph belongs to
        self.flags: list[str] = []

    def _mn(self, e: ET.Element, note: str | None) -> None:
        if note:
            ET.SubElement(e, "MarginalNote").text = note

    def heading(self, level: int, label: str | None, title: str) -> None:
        h = ET.SubElement(self.body, "Heading", {"level": str(level)})
        if label:
            ET.SubElement(h, "Label").text = label
        ET.SubElement(h, "TitleText").text = title
        self.sec = self.sub = self.last = None

    def section(self, label: str | None, text: str, note: str | None) -> ET.Element:
        s = ET.SubElement(self.body, "Section")
        self._mn(s, note)
        ET.SubElement(s, "Label").text = label or ""
        ET.SubElement(s, "Text").text = text
        self.sec, self.sub, self.last = s, None, s
        return s

    def child(self, parent: ET.Element, tag: str, label: str, text: str, note: str | None) -> ET.Element:
        e = ET.SubElement(parent, tag)
        self._mn(e, note)
        ET.SubElement(e, "Label").text = label
        ET.SubElement(e, "Text").text = text
        self.last = e
        return e

    def plist(self, ul: Tag, parent: ET.Element, tag: str) -> None:
        """A provision list: each li is one provision of level ``tag``; a nested list inside it is the next level."""
        note = None
        for li in ul.find_all("li", recursive=False):
            mn = next((c for c in li.children if isinstance(c, Tag) and c.name == "p" and _is_note(c)), None)
            if mn is not None:
                note = _squash(mn.get_text().replace("Marginal note:", ""))
            p = next((c for c in li.children if isinstance(c, Tag) and c.name == "p" and not _is_note(c)), None)
            blk = li.find("div", class_=re.compile(r"^listItemBlock"), recursive=False)
            if p is not None:
                label = _label_of(p)
                text = _own_text(p)
                level = next((_PARA_CLASSES[c] for c in (p.get("class") or []) if c in _PARA_CLASSES), tag)
            elif blk is not None:
                lab = blk.find("div", class_="listItemLabel")
                label = _squash(lab.get_text()).rstrip(".") if lab else ""
                text = _own_text(blk.find("div", class_=re.compile(r"^listItemText")) or blk)
                level = tag
            else:
                self.flags.append("li_unreadable")
                continue
            e = self.child(parent, level, label, text, note)
            if level == "Subsection":
                self.sub = e
            note = None
            for nested in li.find_all("ul", recursive=False):
                self.plist(nested, e, _NEXT_LEVEL.get(level, "Subsubclause"))
            _li_continued(li, p, e)


def _el(tag: str, text: str) -> ET.Element:
    e = ET.Element(tag)
    e.text = text
    return e


def convert(html: bytes | str) -> dict[str, tuple[bytes, list[str]]]:
    """HTML page -> {law id: (XML bytes, flags)}."""
    soup = BeautifulSoup(html, "lxml")
    a = soup.find("a", id="s-91")
    if a is None:
        raise ValueError("Constitution page: section 91 anchor not found (page layout changed)")
    main = a.find_parent("p").parent
    kids = [k for k in main.children if isinstance(k, Tag)]
    docs = {k: _Doc(k) for k in INSTRUMENTS}
    cur = docs["acts/CONST-1867"]
    note: str | None = None
    for k in kids:
        cls = k.get("class") or []
        name = k.name
        if name == "h2" and "Part" not in cls:
            title = _squash(re.sub(r"End note.*$", "", k.get_text(" ", strip=True)))
            for key, (long_title, _, _) in INSTRUMENTS.items():
                if title.upper().startswith(long_title.upper()):
                    cur = docs[key]
            continue
        if name == "section" and "order" in cls:
            txt = _squash(k.get_text(" ", strip=True))
            if cur.intro is None:
                cur.intro = ET.Element("Introduction")
                cur.intro.text = txt
            continue
        if name == "section":  # a schedule
            sch = ET.SubElement(cur.root, "Schedule")
            head = k.find(class_="scheduleLabel")
            ttl = k.find(class_="scheduleTitleText")
            fh = ET.SubElement(sch, "ScheduleFormHeading")
            ET.SubElement(fh, "Label").text = _squash(re.sub(r"End note.*$", "", head.get_text(" ", strip=True))) if head else _squash(k.get_text(" ", strip=True))[:60]
            if ttl:
                ET.SubElement(fh, "TitleText").text = _squash(ttl.get_text(" ", strip=True))
            body_txt = BeautifulSoup(str(k), "lxml")
            for x in body_txt.select("a, span.wb-invisible, .scheduleLabel, .scheduleTitleText"):
                if x.name != "a" or (x.get("href") or "").startswith("#end"):
                    x.decompose()
            ET.SubElement(sch, "BillPiece").text = _squash(body_txt.get_text(" "))
            continue
        if name in ("h2", "h3", "h4"):
            lab = k.find(class_="HLabel1")
            titles = [x for x in k.find_all("span") if any(c.startswith("HTitleText") for c in (x.get("class") or []))]
            title = _squash(re.sub(r"End note\s*\(\d+\)", "", titles[-1].get_text(" ") if titles else k.get_text(" ")))
            level = {"h2": 1, "h3": 2, "h4": 3}[name]
            cur.heading(level, _squash(lab.get_text()) if lab else None, title)
            continue
        if name == "p" and any(x.startswith("MarginalNote") for x in cls):
            note = _squash(k.get_text().replace("Marginal note:", ""))
            continue
        if name == "p" and "Section" in cls:
            cur.section(_section_label(k), _own_text(k), note)
            note = None
            continue
        if name == "ul" and "Section" in cls:  # a section whose text is its subsections: first li carries the section number
            first = True
            lis = k.find_all("li", recursive=False)
            for li in lis:
                mn = next((c for c in li.children if isinstance(c, Tag) and c.name == "p" and _is_note(c)), None)
                if mn is not None:
                    note = _squash(mn.get_text().replace("Marginal note:", ""))
                p = li.find("p", class_="Subsection", recursive=False)
                if p is None:
                    cur.flags.append("section_list_item_unreadable")
                    continue
                if first:
                    sec_note, note = note, None
                    # the note printed before the list belongs to the section; the first subsection's own note is none
                    s = cur.section(_section_label(p), "", None)
                    cur._mn(s, sec_note) if False else None
                    if sec_note:
                        s.insert(0, _el("MarginalNote", sec_note))
                    first = False
                    sub_note = None
                else:
                    sub_note, note = note, None
                sub = cur.child(cur.sec, "Subsection", _label_of(p), _own_text(p), sub_note)
                cur.sub = sub
                for nested in li.find_all("ul", recursive=False):
                    cur.plist(nested, sub, "Paragraph")
                _li_continued(li, p, sub)
                note = None
            continue
        if name == "ul":  # list of paragraphs (or numbered classes) of the section or last subsection
            parent = cur.sub if cur.sub is not None else cur.sec
            if parent is None:
                cur.flags.append("list_without_section")
                continue
            cur.plist(k, parent, "Paragraph")
            continue
        if name == "p" and (any(c.startswith("indent") for c in cls) or "ContinuedSectionSubsection" in cls or "centered" in cls):
            parent = cur.sub if cur.sub is not None else cur.sec  # words that follow a list belong to the section or subsection, not its last item
            if parent is None:
                cur.flags.append("continued_without_parent")
                continue
            tag = "ContinuedSectionSubsection" if parent.tag in ("Section", "Subsection") else "Continued" + parent.tag
            c = ET.SubElement(parent, tag)
            ET.SubElement(c, "Text").text = _own_text(k)
            continue
        cur.flags.append(f"unhandled:{name}.{'.'.join(cls)}")
    out = {}
    for key, d in docs.items():
        root = d.root
        if d.intro is not None:
            root.insert(1, d.intro)
        # schedules after the body, in order, as read_law expects them as children of the root
        out[key] = (ET.tostring(root, encoding="utf-8", xml_declaration=True), sorted(set(d.flags)))
    return out


# ---- which reference goes to which stored instrument ---------------------------------------------------------------

KEY_TO_LAW = {
    "canada.charter": CHARTER_LAW_ID,
    "canada.constitution_act_1982": CHARTER_LAW_ID,
    "canada.constitution_act_1867": "acts/CONST-1867",
}


_OTHER_CHARTER = re.compile(
    r"qu[eé]bec(?:'s|’s)?\s+(?:human\s+rights\s+)?charter|charter\s+of\s+human\s+rights\s+and\s+freedoms"
    r"|charte\s+des\s+droits\s+et\s+libert[eé]s\s+de\s+la\s+personne|charte\s+qu[eé]b[eé]coise|(?:ontario|alberta|manitoba|saskatchewan|b\.?c\.?|yukon|nunavut)\s+human\s+rights\s+(?:code|act)",
    re.I,
)


def law_for_key(instrument_key: str | None, provision: str | None, words: str | None = None) -> str | None:
    """Stored instrument for a reference that carries an instrument key but no Justice id, or None.

    The Charter is Part I (sections 1 to 34) of the Constitution Act, 1982: a Charter reference whose number is not a whole
    number from 1 to 34 (for example 18.1 or 24.1, which are Quebec Charter numbers) is not mapped. A reference to a
    section that is not stored still gets the instrument, and the link step then says why it did not link.
    ``words`` (the reference as printed): when it names the Quebec Charter (or another province's rights code) the key
    canada.charter is wrong for it (blind read C1, item 61), so nothing is mapped.
    """
    if words and _OTHER_CHARTER.search(words):
        return None
    law = KEY_TO_LAW.get(instrument_key or "")
    if law is None:
        return None
    if instrument_key == "canada.charter" and (provision or "").strip():
        m = re.match(r"\s*(\d+)(?![\d.])", provision or "")
        if not m or not 1 <= int(m.group(1)) <= CHARTER_LAST_SECTION:
            return None
    return law
