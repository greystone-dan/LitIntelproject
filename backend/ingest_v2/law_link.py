"""Law links: tie a decision's law reference row to a stored provision (offline, no database, no network, no model).

The extract and resolve waves (citations.py, law_resolve.py) give each reference row a Justice law id (``law_id``) and
the provision as printed (``provision``, e.g. "34(1)(b.1)"). This step looks that pair up among the stored law text
(laws.py: ``resolve_reference``) and records one plain result per row, plus the reason when it did not link.

It never decides which law a row means and never changes a row. Result per row:
  linked          the exact provision is stored (address returned)
  linked_parent   a deeper label was cited that is not stored; the nearest stored parent is returned (e.g. 34(1)(z) -> 34(1))
  not_linked      with one ``cause`` below
Causes of not_linked (so the failures can be counted, not only the successes):
  no_law                 the row names no law (extraction side; nothing to link)
  law_not_stored         the row names a law that is not in the stored set (Charter, repealed Acts, foreign or provincial law)
  no_provision           the row names a law but no provision (a whole-Act reference)
  law_repealed_stub      the law is stored as a Justice stub that only says "[Repealed, ...]": nothing to link to; a reader shows REPEALED_NOTICE
  law_has_no_body        the law is stored but has no body provisions and is not a repealed stub: nothing to link to
  not_in_body_other_zone the label exists only in an amending, not-in-force or schedule zone of the stored law
  beyond_last_section    the number is higher than the highest numbered section of the law (misread number, or wrong law)
  range_member_not_stored the row is one member of a cited range or list ("ss. 626 to 644" gives one row per section) and
                         that member is not in the current law (e.g. repealed); the rest of the range links on its own rows
  section_gap            the number is inside the law's numbering but no such section is stored (repealed and removed,
                         renumbered, or a misread label)
  inferred_law_dropped   the row's law was inferred by the section thread or library habit (result rule context:thread
                         or context:habit) and the label is absent from that law (section_gap, beyond_last_section or
                         not_in_body_other_zone): the inference is not trusted, so the result carries no law at all
                         (``law_id`` None). A stored run must treat such a row as having no law.
Flags on a linked row (information, not failure):
  target_repealed        the stored provision is a "[Repealed]" placeholder: the decision cited wording that is gone
  parent_fallback        same as linked_parent
  inferred_parent_only   the law was inferred (context:thread, context:habit) and only a parent label is stored. Blind
                         read T2 (2026-12-03, 33 rows) found 2 wrong laws and about a third older versions in this
                         group, so a stored run must hold these rows out until a later read passes.
  inferred_parent_twin   (on an ``inferred_law_dropped`` row) the law was inferred, only a parent label is stored in it,
                         and another law the decision names holds the full label exactly (the twin Regulations, the
                         Charter). Blind read T3 (2026-12-03, 80 rows): 2 of the 3 wrong laws were of this kind
                         ("117(1)(h)" is the Regulations, "2(a)" is the Charter). The inferred law is not taken.
  letter_glued           the label was written with the paragraph letter glued to the number ("109b", "74d)", French
                         compact style); it did not resolve as written, and "109(b)" did, so that was linked. Blind read G3 (2026-12-03,
                         all 63 label forms): the letter conversion was right every time; 2 rows reached the wrong law through
                         the older context rules (context:quote, context:3). A stored run can hold the context:quote rows out.
  range_first            the provision was a range or list ("626 to 644", "58, 60, 63 and 64"); the first label that is
                         stored was linked (the others are not looked up). Tried only when the whole string did not link.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from backend.ingest_v2 import laws

LAW_LINK_VERSION = "0.3.2"  # 0.3.2: an inferred parent-only law is dropped when another named law holds the full label. 0.3.1: a letter glued to the number ("109b", "74d)") links to 109(b) when stored. 0.3.0: an inferred law (context:thread, context:habit) is dropped when its label is absent from that law

# Shown as the body of a reference to a repealed law whose text is not stored (Daniel's wording, 2026-12-03, apostrophe and capital fixed with his yes).
REPEALED_NOTICE = "Data suggests this law has since been repealed, iLit does not currently store its text"


@dataclass
class LinkResult:
    status: str  # linked | linked_parent | not_linked
    cause: str | None
    law_id: str | None
    address: str | None
    provision_index: int | None
    rule: str
    flags: list[str] = field(default_factory=list)


class LawStore:
    """Stored laws read from the Justice XML (the same reader that built the stored rows), loaded on first use."""

    def __init__(self, xml_root: str | Path):
        self.root = Path(xml_root)
        self._laws: dict[str, laws.LawResult | None] = {}
        self._body: dict[str, dict[str, laws.Provision]] = {}
        self._other: dict[str, dict[str, laws.Provision]] = {}
        self._max_section: dict[str, float] = {}
        self._kids: dict[str, dict[int, list[laws.Provision]]] = {}
        self._stub: dict[str, bool] = {}

    def has(self, law_id: str | None) -> bool:
        return bool(law_id) and self.get(law_id) is not None

    def get(self, law_id: str) -> laws.LawResult | None:
        if law_id not in self._laws:
            path = self.root / "eng" / f"{law_id}.xml"
            if not path.exists():
                self._laws[law_id] = None
            else:
                data = path.read_bytes()
                law = laws.read_law(data, path.stem)
                law.law_id = law_id  # the file name is the Justice id
                self._laws[law_id] = law
                self._stub[law_id] = b"<Repealed" in data
                self._body[law_id] = laws.build_address_index(law.provisions)
                self._other[law_id] = {p.address: p for p in law.provisions if p.zone != "body"}
                nums = [_section_number(p.address) for p in law.provisions if p.zone == "body" and p.level == "section"]
                self._max_section[law_id] = max([n for n in nums if n is not None], default=0.0)
        return self._laws[law_id]

    def body_index(self, law_id: str) -> dict[str, laws.Provision]:
        self.get(law_id)
        return self._body.get(law_id, {})

    def other_index(self, law_id: str) -> dict[str, laws.Provision]:
        self.get(law_id)
        return self._other.get(law_id, {})

    def max_section(self, law_id: str) -> float:
        self.get(law_id)
        return self._max_section.get(law_id, 0.0)

    def is_repealed_stub(self, law_id: str) -> bool:
        """Stored with no body and Justice marks it "[Repealed, ...]" (a stub file with only the title)."""
        return self.has(law_id) and not self.body_index(law_id) and self._stub.get(law_id, False)

    def law_notice(self, law_id: str | None) -> str | None:
        """The line a reader shows as the body of any reference to this law, or None when the law has its own text."""
        return REPEALED_NOTICE if law_id and self.is_repealed_stub(law_id) else None

    def display_provisions(self, law_id: str, address: str) -> list[laws.Provision]:
        """What a reader shows for a linked address: the provision itself when it has words, otherwise the provisions
        below it (document order) that have words. Empty only when nothing at or below the address has any."""
        p = self.body_index(law_id).get(address)
        if p is None:
            return []
        if p.text.strip():
            return [p]
        kids = self._kids.get(law_id)
        if kids is None:
            kids = {}
            for q in self._laws[law_id].provisions:
                if q.zone == "body" and q.parent_index is not None:
                    kids.setdefault(q.parent_index, []).append(q)
            self._kids[law_id] = kids
        out: list[laws.Provision] = []
        stack = list(reversed(kids.get(p.provision_index, [])))
        while stack:
            q = stack.pop()
            if q.text.strip():
                out.append(q)
            stack.extend(reversed(kids.get(q.provision_index, [])))
        return out

    def resolved_text(self, law_id: str, address: str) -> str:
        p = self.body_index(law_id).get(address)
        return p.text if p else ""


def _section_number(address: str) -> float | None:
    m = re.match(r"^(\d+)(?:\.(\d+))?", address)
    if not m:
        return None
    return float(m.group(1)) + (float(m.group(2)) / 1000.0 if m.group(2) else 0.0)


_REPEALED_RE = re.compile(r"^\s*\[?\s*Repealed", re.I)


_COMPOUND_RE = re.compile(r"\s+to\s+|\s*,\s*|\s+and\s+|\s+or\s+", re.I)


def _compound_labels(provision: str | None) -> list[str]:
    """"626 to 644" -> ["626", "644"]; "58, 60, 63, 64 and 71" -> five labels. Quoted defined terms are never split."""
    raw = (provision or "").strip()
    if not raw or '"' in raw or "\u201c" in raw:
        return []
    parts = [x.strip(" .;") for x in _COMPOUND_RE.split(raw)]
    parts = [x for x in parts if x]
    return parts if len(parts) > 1 and all(re.match(r"^[0-9A-Za-z]", x) for x in parts) else []


def _one(law_id: str, provision: str | None, store: LawStore) -> LinkResult:
    res = laws.resolve_reference(law_id, provision, {law_id: store.body_index(law_id)})
    if res.status == "no_provision":
        return LinkResult("not_linked", "no_provision", law_id, None, None, res.rule)
    if res.status in ("found", "found_parent"):
        flags = []
        p = store.body_index(law_id)[res.address]
        if p.status == "repealed":
            flags.append("target_repealed")
        if res.status == "found_parent":
            flags.append("parent_fallback")
        if not p.text.strip() and p.status != "repealed":
            flags.append("own_text_empty")  # the link is right; show the subsections (LawStore.display_provisions)
        return LinkResult("linked" if res.status == "found" else "linked_parent", None, law_id, res.address, res.provision_index, res.rule, flags)
    # section_missing: say why
    addr = laws.normalize_address(provision)
    top = re.match(r"^[0-9]+(?:\.[0-9]+)*|^[A-Za-z]+\.[0-9.]+", addr)
    other = store.other_index(law_id)
    if addr in other or (top and any(a == top.group(0) or a.endswith(":" + top.group(0)) for a in other)):
        return LinkResult("not_linked", "not_in_body_other_zone", law_id, None, None, "label_only_outside_body")
    num = _section_number(addr)
    if num is not None and num > store.max_section(law_id):
        return LinkResult("not_linked", "beyond_last_section", law_id, None, None, "number_above_last_section")
    return LinkResult("not_linked", "section_gap", law_id, None, None, "no_such_section_in_body")


_RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:to|à|-|\u2013|\u2014)\s*(\d+(?:\.\d+)?)", re.I)


def member_of_cited_range(provision: str | None, words: str | None) -> bool:
    """The decision's own words cite a range ("626 to 644") or a list ("58, 60, 63 and 71") that includes this label."""
    if not words:
        return False
    num = _section_number(laws.normalize_address(provision))
    if num is None:
        return False
    for m in _RANGE_RE.finditer(words):
        lo, hi = float(m.group(1)), float(m.group(2))
        if lo <= num <= hi and hi - lo >= 1:
            return True
    top = re.match(r"^[0-9]+(?:\.[0-9]+)?", laws.normalize_address(provision))
    if top and len(re.findall(r"(?<![0-9.])\d+(?:\.\d+)?(?![0-9])", words)) >= 2:
        return bool(re.search(r"(?<![0-9.])" + re.escape(top.group(0)) + r"(?![0-9])", words))
    return False


INFERRED_RULES = ("context:thread", "context:habit")
_LABEL_ABSENT = ("section_gap", "beyond_last_section", "not_in_body_other_zone", "range_member_not_stored")


_GLUED_RE = re.compile(r"^(\d+(?:\.\d+)*)([A-Za-z])\)?$")


def link_row(
    law_id: str | None, provision: str | None, store: LawStore, words: str | None = None, result_rule: str | None = None, named_laws=None
) -> LinkResult:
    """Link one (law id, provision) pair to the stored text. Pure and deterministic. ``words`` (the reference as the
    decision printed it) is used only to say that a missing label was one member of a cited range or list.
    ``result_rule`` (the reader's rule for the row): when the law was inferred by the section thread or library habit
    and the label is absent from that law, the result is ``inferred_law_dropped`` with no law (the reader tested the
    label against the coarser section index only; measured 2026-12-03: 8 such rows in 458 decisions, all misread labels
    such as "alinéa 40k" or "742.1of"). ``named_laws`` (ids of the laws the same decision names itself, optional): when
    the inferred law holds only a parent of the label and one of those laws holds the full label, the inferred law is
    dropped the same way (flag ``inferred_parent_twin``)."""
    got = _link_row(law_id, provision, store, words)
    if result_rule in INFERRED_RULES and got.status == "not_linked" and got.cause in _LABEL_ABSENT:
        return LinkResult("not_linked", "inferred_law_dropped", None, None, None, "inferred_law_label_absent:" + got.cause)
    if result_rule in INFERRED_RULES and got.status == "linked_parent":
        twin = parent_twin(law_id, provision, named_laws, store)
        if twin:
            return LinkResult("not_linked", "inferred_law_dropped", None, None, None, "inferred_parent_twin:" + twin, ["inferred_parent_twin"])
        got.flags = got.flags + ["inferred_parent_only"]  # hold out of a stored run: blind reads T2 and T3 failed on this group
    return got


def parent_twin(law_id: str | None, provision: str | None, named_laws, store: LawStore) -> str | None:
    """The first other law among ``named_laws`` (laws the same decision names itself) whose stored body holds the full
    label exactly, or None. Used only for an inferred law where just a parent label is stored."""
    addr = laws.normalize_address(provision)
    if not addr:
        return None
    for other in sorted(set(named_laws or ())):
        if other and other != law_id and store.has(other) and addr in store.body_index(other):
            return other
    return None


def _link_row(law_id: str | None, provision: str | None, store: LawStore, words: str | None = None) -> LinkResult:
    if not law_id:
        return LinkResult("not_linked", "no_law", None, None, None, "row_names_no_law")
    if not store.has(law_id):
        return LinkResult("not_linked", "law_not_stored", law_id, None, None, "law_id_not_in_stored_set")
    if not store.body_index(law_id):
        if not laws.normalize_address(provision):
            return LinkResult("not_linked", "no_provision", law_id, None, None, "no_provision_in_row")
        if store.is_repealed_stub(law_id):
            return LinkResult("not_linked", "law_repealed_stub", law_id, None, None, "law_is_repealed_stub")
        return LinkResult("not_linked", "law_has_no_body", law_id, None, None, "law_stored_without_body_text")
    first = _one(law_id, provision, store)
    if first.status != "not_linked" or first.cause == "no_provision":
        return first
    glued = _GLUED_RE.match(laws.normalize_address(provision))
    if glued:  # "109b" or "74d)" -> 109(b), only when the label as written did not resolve and the spelled-out one does
        got = _one(law_id, f"{glued.group(1)}({glued.group(2)})", store)
        if got.status == "linked":
            got.flags = got.flags + ["letter_glued"]
            got.rule = "letter_glued_to_number"
            return got
    labels = _compound_labels(provision)  # a range or list: the whole string did not link, try its labels in order
    for lab in labels:
        got = _one(law_id, lab, store)
        if got.status != "not_linked":
            got.flags = got.flags + ["range_first"]
            got.rule = "range_or_list_first_stored_label"
            return got
    if first.cause in ("section_gap", "beyond_last_section", "not_in_body_other_zone") and member_of_cited_range(provision, words):
        return LinkResult("not_linked", "range_member_not_stored", law_id, None, None, "member_of_cited_range_not_in_current_law")
    return first
