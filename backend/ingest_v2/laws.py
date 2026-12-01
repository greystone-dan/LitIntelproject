"""Offline reader for the text of federal laws: Justice Laws XML in, headings and provisions out.

Pure functions. No database, no network, no model. It is to a law what chunker.py is to a decision: the law's text
is cut into parts, headings and provisions (section, subsection, paragraph, subparagraph, clause, definition...),
in order, each with its printed label, its address (``34(1)(b.1)``), its marginal note and its exact text.
Plan: /mnt/project-files/V3_LAW_TEXT_STEP_LIST_2026-12-01.md. Current text only (Daniel, 2026-11-30): no past versions.

Source: justicecanada/laws-lois-xml (Open Government Licence - Canada; reuse is also covered by the Reproduction of
Federal Law Order, SI/97-5: due diligence on accuracy, and the copy must not be presented as the official version).

Flat text rule (``flat_text``), fixed here and tested: blocks in document order, one per heading and per provision,
separated by one blank line. A block is its label (if any), one space, then its text. Tags are removed; inline
links, emphasis and defined terms keep their words; footnote marks are dropped; runs of white space become one space.
Nothing else is changed. A provision with no words of its own (a section that only holds subsections) has no block. Offsets of a provision or heading point at its text inside the flat text, so
``flat_text[start:end] == text`` always.

Zones. A provision is in the ``body`` unless it is quoted: ``related-not-in-force`` (blocks that quote other Acts'
sections), ``amendment-quote`` (text inside amendment wording) or ``schedule``. Quoted sections repeat body
numbers, so each zone has its own address space (prefix ``R1:``, ``A1:``, ``S1:``). Counts and checks use the body.
Schedules are kept as one provision of their own text (tables and forms are flattened, not cut); sections nested in
a schedule are provisions in the ``schedule`` zone.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

READER_VERSION = "1.1.0"

LIMS = "{http://justice.gc.ca/lims}"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

LEVEL_TAGS = {
    "Section": "section",
    "Subsection": "subsection",
    "Paragraph": "paragraph",
    "Subparagraph": "subparagraph",
    "Clause": "clause",
    "Subclause": "subclause",
    "Subsubclause": "subsubclause",
    "Definition": "definition",
    "ContinuedSectionSubsection": "continued",
    "ContinuedParagraph": "continued",
    "ContinuedSubparagraph": "continued",
    "ContinuedDefinition": "continued",
}
# Elements whose words never belong to a provision's own text.
_SKIP_IN_TEXT = frozenset({"Label", "MarginalNote", "HistoricalNote", "FootnoteRef", "Footnote", "ScheduleFormHeading", "OriginatingRef"})
# Quoted blocks: their sections become provisions in their own zone.
_ZONE_BLOCKS = {"RelatedOrNotInForce": ("related-not-in-force", "R"), "AmendedText": ("amendment-quote", "A")}
_INLINE = frozenset({"Emphasis", "XRefExternal", "XRefInternal", "DefinitionRef", "DefinedTermEn", "DefinedTermFr", "Sub", "Sup", "Language", "Repealed", "Leader", "LeaderRightJustified"})

_SPACE = re.compile(r"\s+")


def _tag(e: ET.Element) -> str:
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def _squash(text: str) -> str:
    return _SPACE.sub(" ", text).strip()


@dataclass
class Part:
    part_index: int
    kind: str  # enacting | body | schedule
    title: str | None
    start_offset: int = 0
    end_offset: int = 0


@dataclass
class Heading:
    heading_index: int
    part_index: int
    parent_index: int | None
    level: int
    label: str | None
    text: str
    start_offset: int = 0
    end_offset: int = 0


@dataclass
class Provision:
    provision_index: int
    part_index: int
    heading_index: int | None
    parent_index: int | None
    zone: str  # body | related-not-in-force | amendment-quote | schedule | enacting
    level: str
    label: str | None
    address: str
    marginal_note: str | None
    text: str
    in_force_from: str | None  # inforce-start-date of this wording, when the XML carries one
    status: str  # normal | repealed
    notes: list[str] = field(default_factory=list)  # amendment history notes and footnotes, kept apart from the text
    defined_term: str | None = None
    start_offset: int = 0
    end_offset: int = 0


@dataclass
class LawResult:
    law_id: str  # Justice id such as acts/I-2.5 or regulations/SOR-98-106
    kind: str  # Act | Regulation
    lang: str
    title: str
    short_title: str | None
    number: str | None
    current_date: str | None
    pit_date: str | None
    last_amended: str | None
    source_sha256: str
    reader_version: str
    flat_text: str
    flat_sha256: str
    parts: list[Part]
    headings: list[Heading]
    provisions: list[Provision]
    flags: list[str]

    def body_provisions(self) -> list[Provision]:
        return [p for p in self.provisions if p.zone == "body"]

    def counts(self) -> dict:
        zones: dict[str, int] = {}
        for p in self.provisions:
            zones[p.zone] = zones.get(p.zone, 0) + 1
        return {
            "parts": len(self.parts),
            "headings": len(self.headings),
            "provisions": len(self.provisions),
            "body_sections": sum(1 for p in self.provisions if p.zone == "body" and p.level == "section"),
            "zones": zones,
            "flat_chars": len(self.flat_text),
        }


# ---- text helpers -------------------------------------------------------------------------------------------------


def _collect(e: ET.Element, top: bool = True) -> str:
    """Words of ``e`` that belong to its own text: nested provisions (direct children only), quoted blocks, labels,
    notes and footnotes are left out; everything else keeps its words."""
    parts: list[str] = []
    if e.text:
        parts.append(e.text)
    for c in e:
        t = _tag(c)
        skip = t in _SKIP_IN_TEXT or t in _ZONE_BLOCKS or (top and t in LEVEL_TAGS)
        if not skip:
            inner = _collect(c, top=False)
            parts.append(inner if t in _INLINE else f" {inner} ")
        if c.tail:
            parts.append(c.tail)
    return "".join(parts)


def _segments(e: ET.Element) -> list[tuple[str, object]]:
    """Walk the direct children of ``e`` in order. Returns ("text", str) runs of the provision's own words, ("prov",
    element) for each nested provision, and ("block", element) for each quoted block found at any depth below a
    non-provision child. Words that follow a nested provision become their own run, so document order is kept."""
    segs: list[tuple[str, object]] = []
    buf: list[str] = [e.text or ""]

    def flush() -> None:
        txt = _squash("".join(buf))
        buf.clear()
        if txt:
            segs.append(("text", txt))

    def blocks_below(x: ET.Element) -> None:
        for y in x:
            t = _tag(y)
            if t in _ZONE_BLOCKS:
                segs.append(("block", y))
            elif t not in LEVEL_TAGS and t not in _SKIP_IN_TEXT:
                blocks_below(y)

    for c in e:
        t = _tag(c)
        if t in LEVEL_TAGS:
            flush()
            segs.append(("prov", c))
        elif t in _ZONE_BLOCKS:
            segs.append(("block", c))
        elif t in _SKIP_IN_TEXT:
            pass
        else:
            inner = _collect(c, top=False)
            buf.append(inner if t in _INLINE else f" {inner} ")
            blocks_below(c)
        buf.append(c.tail or "")
    flush()
    return segs


def _own_text(e: ET.Element) -> str:
    return _squash(_collect(e))


def _label_text(e: ET.Element) -> str | None:
    lab = e.find("Label")
    if lab is None:
        return None
    parts = [lab.text or ""]
    for c in lab:
        if _tag(c) != "FootnoteRef":
            parts.append("".join(c.itertext()))
        parts.append(c.tail or "")
    value = _squash("".join(parts)).strip("*").strip()
    return value or None


def _note_texts(e: ET.Element) -> list[str]:
    notes = []
    for c in e:
        if _tag(c) in ("HistoricalNote", "Footnote"):
            n = _squash("".join(c.itertext()))
            if n:
                notes.append(n)
    return notes


def _in_force_from(e: ET.Element) -> str | None:
    return e.get(LIMS + "inforce-start-date")


# ---- builder ------------------------------------------------------------------------------------------------------


class _Builder:
    def __init__(self) -> None:
        self.parts: list[Part] = []
        self.headings: list[Heading] = []
        self.provisions: list[Provision] = []
        self.flags: list[str] = []
        self._addr_seen: dict[str, int] = {}
        self._zone_counter = {"R": 0, "A": 0, "S": 0}
        self._heading_stack: list[tuple[int, int]] = []  # (level, heading_index)
        self.current_part = 0

    def new_part(self, kind: str, title: str | None) -> int:
        self.parts.append(Part(len(self.parts), kind, title))
        self.current_part = len(self.parts) - 1
        self._heading_stack = []
        return self.current_part

    def _unique(self, address: str) -> str:
        n = self._addr_seen.get(address, 0) + 1
        self._addr_seen[address] = n
        if n == 1:
            return address
        if "duplicate_address" not in self.flags:
            self.flags.append("duplicate_address")
        return f"{address}#{n}"

    def add_heading(self, e: ET.Element) -> None:
        level = int(e.get("level") or 1)
        title_el = e.find("TitleText")
        title = _squash("".join(title_el.itertext())) if title_el is not None else _squash("".join(e.itertext()))
        label = _label_text(e)
        while self._heading_stack and self._heading_stack[-1][0] >= level:
            self._heading_stack.pop()
        parent = self._heading_stack[-1][1] if self._heading_stack else None
        h = Heading(len(self.headings), self.current_part, parent, level, label, title)
        self.headings.append(h)
        self._heading_stack.append((level, h.heading_index))

    @property
    def current_heading(self) -> int | None:
        return self._heading_stack[-1][1] if self._heading_stack else None

    def add_provision(self, e: ET.Element, parent: Provision | None, zone: str, prefix: str) -> Provision:
        level = LEVEL_TAGS[_tag(e)]
        label = _label_text(e)
        term = None
        if level == "definition":
            te = e.find(".//DefinedTermEn")
            term = _squash("".join(te.itertext())) if te is not None else None
        pa = parent.address if parent is not None and parent.zone == zone else ""
        if level == "section":
            base = label or "unlabelled"
        elif level == "definition":
            base = f'{pa}"{term or "?"}"'
        elif level == "continued":
            base = f"{pa}~continued"
        else:
            base = f"{pa}{label}" if (label or "").startswith("(") else f"{pa}({label or '?'})"
        address = self._unique(prefix + base)
        mn = e.find("MarginalNote")
        segs = _segments(e)
        first_text = segs[0][1] if segs and segs[0][0] == "text" else ""
        text = str(first_text)
        # "[Repealed, 2013, c. 16, s. 13]" alone, or a defined term followed by it ("student[Repealed, SOR/2014-14, s. 1]")
        status = "repealed" if (re.match(r"^\[?\s*Repealed", text) or (len(text) < 160 and re.search(r"\[Repealed[^\]]*\]\s*$", text))) else "normal"
        p = Provision(
            provision_index=len(self.provisions),
            part_index=self.current_part,
            heading_index=self.current_heading,
            parent_index=parent.provision_index if parent is not None else None,
            zone=zone,
            level=level,
            label=label,
            address=address,
            marginal_note=_squash("".join(mn.itertext())) if mn is not None else None,
            text=text,
            in_force_from=_in_force_from(e),
            status=status,
            notes=_note_texts(e),
            defined_term=term,
        )
        self.provisions.append(p)
        self._children(segs[1:] if first_text else segs, p, zone, prefix)
        return p

    def _children(self, segs: list[tuple[str, object]], parent: Provision, zone: str, prefix: str) -> None:
        """Nested provisions, words that follow them (kept as ``continued`` provisions, in order) and quoted blocks."""
        for kind, obj in segs:
            if kind == "prov":
                self.add_provision(obj, parent, zone, prefix)  # type: ignore[arg-type]
            elif kind == "block":
                self._zone_block(obj, parent)  # type: ignore[arg-type]
            else:
                if "trailing_text_split" not in self.flags:
                    self.flags.append("trailing_text_split")
                self.provisions.append(
                    Provision(
                        provision_index=len(self.provisions),
                        part_index=self.current_part,
                        heading_index=self.current_heading,
                        parent_index=parent.provision_index,
                        zone=zone,
                        level="continued",
                        label=None,
                        address=self._unique(f"{prefix}{parent.address[len(prefix):] if parent.address.startswith(prefix) else parent.address}~text"),
                        marginal_note=None,
                        text=str(obj),
                        in_force_from=parent.in_force_from,
                        status="normal",
                    )
                )

    def _zone_block(self, block: ET.Element, parent: Provision | None) -> None:
        zone, letter = _ZONE_BLOCKS[_tag(block)]
        self._zone_counter[letter] += 1
        prefix = f"{letter}{self._zone_counter[letter]}:"
        for top in self._first_level(block):
            self.add_provision(top, None, zone, prefix)

    def _first_level(self, e: ET.Element):
        for c in e:
            if _tag(c) in LEVEL_TAGS:
                yield c
            elif _tag(c) not in _SKIP_IN_TEXT:
                yield from self._first_level(c)

    def add_schedule(self, e: ET.Element) -> None:
        self._zone_counter["S"] += 1
        k = self._zone_counter["S"]
        title_parts = []
        for h in e.iter():
            if _tag(h) == "ScheduleFormHeading":
                label = _label_text(h)
                tt = h.find("TitleText")
                title_parts.append(_squash(((label or "") + " " + ("".join(tt.itertext()) if tt is not None else ""))))
                break
        title = title_parts[0] if title_parts else None
        self.new_part("schedule", title)
        prefix = f"S{k}:"
        sched = Provision(
            provision_index=len(self.provisions),
            part_index=self.current_part,
            heading_index=None,
            parent_index=None,
            zone="schedule",
            level="schedule",
            label=None,
            address=self._unique(f"S{k}"),
            marginal_note=title,
            text=_own_text(e),
            in_force_from=_in_force_from(e),
            status="normal",
        )
        self.provisions.append(sched)
        self._children([x for x in _segments(e) if x[0] != "text"], sched, "schedule", prefix)


def _identification(root: ET.Element) -> dict:
    ident = root.find("Identification")
    out = {"title": "", "short_title": None, "number": None}
    if ident is None:
        return out
    lt = ident.find("LongTitle")
    st = ident.find("ShortTitle")
    out["title"] = _squash("".join(lt.itertext())) if lt is not None else ""
    out["short_title"] = _squash("".join(st.itertext())) if st is not None else None
    num = ident.findtext("Chapter/ConsolidatedNumber") or ident.findtext("InstrumentNumber")
    out["number"] = _squash(num) if num else None
    return out


def law_id_for(root: ET.Element, stem: str = "") -> str:
    """Justice id: ``acts/I-2.5`` or ``regulations/SOR-98-106`` (the folder and file names of laws-lois-xml)."""
    ident = _identification(root)
    num = ident["number"] or stem
    folder = "acts" if _tag(root) == "Statute" else "regulations"
    if folder == "regulations":
        if num.upper().startswith("C.R.C"):
            m = re.search(r"c\.\s*(\d+)", num)
            num = f"C.R.C.,_c._{m.group(1)}" if m else stem
        else:
            num = num.replace("/", "-")
    return f"{folder}/{num}"


def read_law(xml_bytes: bytes, stem: str = "") -> LawResult:
    """Cut one law's XML into parts, headings and provisions, and build its flat text."""
    root = ET.fromstring(xml_bytes)
    b = _Builder()
    ident = _identification(root)

    intro = root.find("Introduction")
    if intro is not None:
        text = _squash("".join(_collect(intro, top=False)))
        if text:
            b.new_part("enacting", None)
            b.provisions.append(
                Provision(0, b.current_part, None, None, "enacting", "enacting", None, "enacting", None, text, None, "normal")
            )

    body = root.find("Body")
    if body is None:
        b.flags.append("no_body")
    else:
        b.new_part("body", None)
        for c in body:
            t = _tag(c)
            if t == "Heading":
                b.add_heading(c)
            elif t == "Section":
                b.add_provision(c, None, "body", "")
            elif t == "Schedule":
                b.add_schedule(c)
                b.current_part = 0 if not b.parts else b.current_part
            elif t == "Reserved":
                b.flags.append("reserved_skipped")
    for s in root.findall("Schedule"):
        b.add_schedule(s)
    if root.find("Order") is not None:
        b.flags.append("order_not_read")

    # Provision indexes are in creation order; sort so that document order is kept for the flat text.
    provisions = b.provisions
    blocks: list[tuple[str, object]] = []
    # Headings and provisions interleave in document order; rebuild that order from creation: a heading precedes the
    # provisions that name it. Headings only occur in the body part, so merge by heading_index on the provisions.
    seen_heading: set[int] = set()
    for p in provisions:
        if p.heading_index is not None and p.heading_index not in seen_heading:
            # emit this heading and any earlier ones not yet emitted (parents first)
            for h in b.headings:
                if h.heading_index <= p.heading_index and h.heading_index not in seen_heading and h.part_index == p.part_index:
                    seen_heading.add(h.heading_index)
                    blocks.append(("h", h))
        blocks.append(("p", p))
    for h in b.headings:
        if h.heading_index not in seen_heading:
            blocks.append(("h", h))

    out_parts: list[str] = []
    pos = 0
    for kind, obj in blocks:
        label = obj.label if obj.label else None  # type: ignore[attr-defined]
        text = obj.text  # type: ignore[attr-defined]
        if not text:
            continue
        if out_parts:
            out_parts.append("\n\n")
            pos += 2
        if label:
            out_parts.append(label + " ")
            pos += len(label) + 1
        obj.start_offset = pos  # type: ignore[attr-defined]
        out_parts.append(text)
        pos += len(text)
        obj.end_offset = pos  # type: ignore[attr-defined]
    flat = "".join(out_parts)

    for part in b.parts:
        spans = [(p.start_offset, p.end_offset) for p in provisions if p.part_index == part.part_index and p.end_offset > p.start_offset]
        spans += [(h.start_offset, h.end_offset) for h in b.headings if h.part_index == part.part_index and h.end_offset > h.start_offset]
        if spans:
            part.start_offset = min(s for s, _ in spans)
            part.end_offset = max(e for _, e in spans)

    return LawResult(
        law_id=law_id_for(root, stem),
        kind="Act" if _tag(root) == "Statute" else "Regulation",
        lang=root.get(XML_LANG) or "en",
        title=ident["title"],
        short_title=ident["short_title"],
        number=ident["number"],
        current_date=root.get(LIMS + "current-date"),
        pit_date=root.get(LIMS + "pit-date"),
        last_amended=root.get(LIMS + "lastAmendedDate"),
        source_sha256=hashlib.sha256(xml_bytes).hexdigest(),
        reader_version=READER_VERSION,
        flat_text=flat,
        flat_sha256=hashlib.sha256(flat.encode("utf-8")).hexdigest(),
        parts=b.parts,
        headings=b.headings,
        provisions=provisions,
        flags=b.flags,
    )


def read_law_file(path: str | Path) -> LawResult:
    p = Path(path)
    return read_law(p.read_bytes(), p.stem)


# ---- checks -------------------------------------------------------------------------------------------------------


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


def independent_body_text(xml_bytes: bytes) -> str:
    """Body text made a second, different way: copy the Body, delete labels, marginal notes, notes, footnotes, quoted
    blocks, schedules and body headings, then take every word. White space is ignored by the caller."""
    root = ET.fromstring(xml_bytes)
    body = root.find("Body")
    if body is None:
        return ""
    drop = _SKIP_IN_TEXT | set(_ZONE_BLOCKS) | {"Schedule", "Heading", "Reserved"}
    # Headings nested in provisions stay (they are part of that provision's text); only Body's own children go.
    def prune(e: ET.Element, top: bool) -> None:
        for c in list(e):
            t = _tag(c)
            if t in (_SKIP_IN_TEXT | set(_ZONE_BLOCKS)) or (top and t in ("Schedule", "Heading", "Reserved")):
                tail = c.tail
                idx = list(e).index(c)
                e.remove(c)
                if tail:
                    if idx == 0:
                        e.text = (e.text or "") + tail
                    else:
                        prev = list(e)[idx - 1]
                        prev.tail = (prev.tail or "") + tail
            else:
                prune(c, False)
    prune(body, True)
    return "".join(body.itertext())


def run_checks(xml_bytes: bytes, law: LawResult, index_sections: list[str] | None = None) -> list[Check]:
    checks: list[Check] = []
    # offsets
    bad = [p.address for p in law.provisions if p.text and law.flat_text[p.start_offset:p.end_offset] != p.text]
    bad += ["heading:" + h.text[:30] for h in law.headings if h.text and law.flat_text[h.start_offset:h.end_offset] != h.text]
    checks.append(Check("offsets_point_at_text", not bad, f"{len(bad)} wrong; first: {bad[:3]}" if bad else ""))
    # addresses unique
    addrs = [p.address for p in law.provisions]
    dup = len(addrs) - len(set(addrs))
    checks.append(Check("addresses_unique", dup == 0, f"{dup} repeated" if dup else ""))
    # independent text comparison (white space ignored)
    mine = re.sub(r"\s+", "", "".join(p.text for p in law.provisions if p.zone == "body"))
    theirs = re.sub(r"\s+", "", independent_body_text(xml_bytes))
    if mine == theirs:
        checks.append(Check("body_text_matches_independent_read", True, f"{len(mine)} characters"))
    else:
        i = next((k for k, (a, b) in enumerate(zip(mine, theirs)) if a != b), min(len(mine), len(theirs)))
        checks.append(Check("body_text_matches_independent_read", False, f"differs at {i}: stored ...{mine[max(0, i - 40):i + 40]}... vs ...{theirs[max(0, i - 40):i + 40]}... (lengths {len(mine)} vs {len(theirs)})"))
    # body sections against the offline index
    if index_sections is not None:
        mine_s = {re.sub(r"#\d+$", "", re.sub(r"^[RAS]\d+:", "", p.address)) for p in law.provisions if p.level == "section"}
        mine_s.discard("unlabelled")  # quoted sections with no label: the index skips them by design
        idx = set(index_sections)
        only_mine = sorted(mine_s - idx)
        only_idx = sorted(idx - mine_s)
        checks.append(Check(
            "section_labels_vs_offline_index",
            not only_mine and not only_idx,
            f"reader {len(mine_s)}, index {len(idx)}; only reader: {only_mine[:12]}; only index: {only_idx[:12]}",
        ))
    return checks


def load_index(path: str | Path) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


# ---- resolving a law reference to a stored provision ----------------------------------------------------------------
# The law-side twin of resolving a case citation to a stored decision. A citation row (citations.py) that names one
# law (``law_id``) and a provision (``provision``, e.g. "34(1)(b.1)") is looked up among that law's stored body
# provisions. Pure function: it reads only the provisions it is given and never decides which law a row means.

RESOLVE_STATUSES = (
    "found",              # the exact address exists in the body
    "found_parent",       # a deeper address was cited that is not stored; the nearest stored parent is returned
    "section_missing",    # the law is stored but has no such section in its body (repealed, renumbered or misread)
    "law_not_stored",     # the law is not in the stored set
    "no_provision",       # the row names the law but no provision
)


@dataclass
class ResolveResult:
    status: str
    law_id: str | None
    address: str | None  # stored address the reference resolved to
    provision_index: int | None
    rule: str


def _squeeze_outside_quotes(s: str) -> str:
    """Remove white space outside double quotes; inside quotes collapse runs of white space to one space."""
    out, inq = [], False
    for ch in s.replace("\u201c", '"').replace("\u201d", '"'):
        if ch == '"':
            inq = not inq
            out.append(ch)
        elif ch.isspace():
            if inq and (not out or out[-1] != " "):
                out.append(" ")
        else:
            out.append(ch)
    return "".join(out).strip(".,;")


def normalize_address(provision: str | None) -> str:
    """"34 (1) (b.1)" -> "34(1)(b.1)"; a quoted defined term keeps its inner spaces. Letter case is NOT changed here:
    clause labels are printed in capitals ((A), (B)), so ``resolve_reference`` tries the label as written first and only
    then the lower-case form."""
    return _squeeze_outside_quotes(provision or "")


def _lower_brackets(addr: str) -> str:
    """Fallback key: bracket labels and quoted defined terms in lower case."""
    addr = re.sub(r"\(([A-Za-z0-9.]+)\)", lambda m: f"({m.group(1).lower()})", addr)
    return re.sub(r'"([^"]*)"', lambda m: '"' + m.group(1).lower() + '"', addr)


def _parent_address(addr: str) -> str | None:
    """34(1)(b) -> 34(1); 2(1)"foreign national" -> 2(1); 34 -> None."""
    if addr.endswith(")"):
        m = re.search(r"\([^()]*\)$", addr)
        return addr[: m.start()] if m else None
    if addr.endswith('"'):
        k = addr.rfind('"', 0, len(addr) - 1)
        return addr[:k] if k > 0 else None
    return None


def build_address_index(provisions: list[Provision]) -> dict[str, Provision]:
    """Body provisions by address (the first one wins if an address repeats; repeats carry a #n suffix anyway)."""
    return {p.address: p for p in provisions if p.zone == "body"}


def resolve_reference(law_id: str | None, provision: str | None, stored: dict[str, dict[str, Provision]]) -> ResolveResult:
    """Resolve (law id, provision) against ``stored`` = {law_id: build_address_index(...)}."""
    if not law_id or law_id not in stored:
        return ResolveResult("law_not_stored", law_id, None, None, "law_id_not_in_stored_set")
    addr = normalize_address(provision)
    if not addr:
        return ResolveResult("no_provision", law_id, None, None, "no_provision_in_row")
    index = stored[law_id]
    lowered = {}
    for a, p in index.items():  # fallback table: lower-case brackets, no spaces (range labels such as "(3) to (5)"), first wins
        lowered.setdefault(_lower_brackets(_squeeze_outside_quotes(a)), p)

    def lookup(a: str):
        hit = index.get(a)  # the label as printed (capital clause labels) first
        return hit if hit is not None else lowered.get(_lower_brackets(a))

    hit = lookup(addr)
    if hit is not None:
        return ResolveResult("found", law_id, hit.address, hit.provision_index, "exact_address")
    cur: str | None = addr
    while True:  # walk up: 34(1)(z) -> 34(1) -> 34; 2(1)"x" -> 2(1)
        cur = _parent_address(cur) if cur else None
        if not cur:
            break
        up = lookup(cur)
        if up is not None:
            return ResolveResult("found_parent", law_id, up.address, up.provision_index, "nearest_stored_parent")
    return ResolveResult("section_missing", law_id, None, None, "no_such_section_in_body")
