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
  not_in_body_other_zone the label exists only in an amending, not-in-force or schedule zone of the stored law
  beyond_last_section    the number is higher than the highest numbered section of the law (misread number, or wrong law)
  section_gap            the number is inside the law's numbering but no such section is stored (repealed and removed,
                         renumbered, or a misread label)
Flags on a linked row (information, not failure):
  target_repealed        the stored provision is a "[Repealed]" placeholder: the decision cited wording that is gone
  parent_fallback        same as linked_parent
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from backend.ingest_v2 import laws

LAW_LINK_VERSION = "0.1.0"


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

    def resolved_text(self, law_id: str, address: str) -> str:
        p = self.body_index(law_id).get(address)
        return p.text if p else ""


def _section_number(address: str) -> float | None:
    m = re.match(r"^(\d+)(?:\.(\d+))?", address)
    if not m:
        return None
    return float(m.group(1)) + (float(m.group(2)) / 1000.0 if m.group(2) else 0.0)


_REPEALED_RE = re.compile(r"^\s*\[?\s*Repealed", re.I)


def link_row(law_id: str | None, provision: str | None, store: LawStore) -> LinkResult:
    """Link one (law id, provision) pair to the stored text. Pure and deterministic."""
    if not law_id:
        return LinkResult("not_linked", "no_law", None, None, None, "row_names_no_law")
    if not store.has(law_id):
        return LinkResult("not_linked", "law_not_stored", law_id, None, None, "law_id_not_in_stored_set")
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
