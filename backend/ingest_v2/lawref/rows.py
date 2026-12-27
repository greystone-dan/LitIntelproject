"""From a decision's text to its rows in ingest_v2.statute_refs: read (reader.py), then link each reference to the stored law text.

Two steps, as before: export_rows() is what the reader found (it needs only the decision's text), build() turns one export row into one
statute_refs row (it needs the stored laws). Every row ends linked, or says why not (explain.py has the sentence for each reason code).
"""

from __future__ import annotations

import re

from backend.ingest_v2 import law_link
from backend.ingest_v2.lawref import agreed, explain
from backend.ingest_v2.lawref import names as N
from backend.ingest_v2.lawref import reader

VERSION = "lawref-" + reader.READER_VERSION
LINKED, SOURCE_NA, UNDETERMINED = "linked", "source_not_available", "could_not_determine"

# The Revised Statutes of Canada, 1985 (in force 12 December 1988) renumbered most federal Acts: see statute_rows.EARLIER_VERSION_BEFORE.
REVISION_DATE = "1988-12-12"
REVISIONS = frozenset({"1886", "1906", "1927", "1952", "1970"})  # any other year ("R.S.C. 1983, c. F-7") is a slip for 1985
KEPT_NUMBERS = frozenset({"acts/CONST-1867", "acts/CONST-1982", "acts/CANADA-1982", "acts/C-12.3"})

# The parts of two treaties that are printed in the schedule to the IRPA, so their words can be shown from there.
IRPA_SCHEDULE = {("int/refugee-convention", "1E"), ("int/refugee-convention", "1F"), ("int/cat", "1")}


def _treaty_part(law_id: str, address: str | None) -> str | None:
    if not address:
        return None
    m = re.match(r"1\(?([EF])\)?(?![A-Za-z])", address)
    if law_id == "int/refugee-convention" and m:
        return "1" + m.group(1)
    if law_id == "int/cat" and re.match(r"1(?:\(|$)", address):
        return "1"
    return None


def export_rows(case_id: int, court: str, date: str | None, full_text: str, **parts) -> list[dict]:
    """The law references of one decision, in the statute export format (statute_loader.read_export)."""
    r = reader.Reader(full_text, court, date, **parts)
    refs = r.refs()
    old_edition = _old_edition_laws(r)
    out = []
    seen = set()
    for x in refs:
        key = (x.start, x.end, x.address or "", x.to or "")
        if key in seen:
            continue
        seen.add(key)
        second = agreed.law_for(case_id, x)
        if second:
            (x.law, x.score), x.rule, x.reason = second, agreed.RULE, None
        law = r.law(x.law)
        label = _label(x)
        flags = []
        if x.relative_to:
            flags.append("relative:" + x.relative_to)
        if x.law in old_edition and not (x.plain and r.date >= "1994") and not re.search(r"(?i)\bnow (?:the )?$", r.t[max(0, x.start - 9):x.start]):  # years after the revision, only the mention that prints the old volume means it
            flags.append("cited_from_old_revision")
        flags += [f"option:{r.law(k).title}" for k, p in x.options if p >= 0.15 and r.law(k)]
        out.append({
            "decision_id": int(case_id), "court": court, "date": date, "start": x.start, "end": x.end, "text": full_text[x.start:x.end],
            "result": "named" if x.law and x.rule.startswith(("after", "before", "name")) else "context" if x.law else "unresolved", "rule": x.rule or None,
            "status": "sure" if x.score >= 0.95 else "likely" if x.law else "open", "score": x.score, "reason": x.reason, "flags": flags,
            "group_index": x.index, "group_size": x.size, "law_id": x.law, "law_name": law.title if law else None, "law_juris": law.juris if law else None, "law_kind": law.kind if law else None,
            "law_since": law.since if law else None, "law_note": None, "instrument_key": None,
            "normalized": ((law.title + (", " if label else "")) if law else "") + label, "provision": x.address, "provision_to": x.to, "reader_version": VERSION,
        })
    return out


_LABEL_WORD = {"rule": "r. ", "article": "art. "}


def _label(x: reader.Ref) -> str:
    if not x.address:
        return ""
    return _LABEL_WORD.get(x.label, "s. ") + x.address + (f" to {x.to}" if x.to else "")


def _old_edition_laws(r: reader.Reader) -> set[str]:
    """Federal Acts this decision only cites from the 1970 or older revision ("Criminal Code, R.S.C. 1970, c. C-34")."""
    old, new = set(), set()
    for n in r.names:
        c = n.cite
        if c is None or c.juris != "CA" or c.kind != "act" or not n.law:
            continue
        (old if c.revision and c.year in REVISIONS else new).add(n.law)
    if r.date >= REVISION_DATE:
        old.discard("acts/I-3.3")  # "R.S.C. 1952, c. 148" stayed the right citation until 1994, with today's section numbers
        if r.date >= "1992-02":
            old.discard("acts/F-7")  # section 18.1 and the rest came in 1992: a later decision that prints the 1970 citation means today's Act
    return old - new


def is_ours(r: dict) -> bool:
    return str(r.get("reader_version") or "").startswith("lawref-")


def build(r: dict, store: law_link.LawStore, out: dict) -> dict:
    """Fill the link columns of one statute_refs row (out, made by statute_rows.build_row) from an export row of this reader."""
    law_id, prov = r.get("law_id"), r.get("provision") or None
    out["reference_kind"] = "provision" if prov else "law"
    if not law_id:
        out.update(link_status=UNDETERMINED, reason_code=r.get("reason") or "no_clear_law")
        out["notice_key"] = out["reason_code"]
        out["link_flags"] = [f for f in r.get("flags") or () if f.startswith("option:")]
        return out
    name = r.get("law_name")
    out["law_note"] = name
    part = _treaty_part(law_id, prov)
    if part and (law_id, part) in IRPA_SCHEDULE and "S1" in store.other_index("acts/I-2.5"):
        row = store.other_index("acts/I-2.5")["S1"]  # the treaty's own words, printed in the schedule to the IRPA
        out.update(link_status=LINKED, link_level="parent", law_id="acts/I-2.5", address="S1", provision_index=row.provision_index, instrument_key=law_id,
                   link_rule="irpa_schedule", notice_key="printed_in_irpa_schedule")
        return out
    if not law_id.startswith(("acts/", "regulations/")) or not store.has(law_id):
        out["instrument_key"] = law_id
        code = explain.why_not_stored(N.Law(law_id, name or "", r.get("law_juris") or "?", r.get("law_kind") or "act"), law_id)
        out.update(link_status=SOURCE_NA, reason_code=code, notice_key=code)
        return out
    notice = "repealed_law" if store.law_notice(law_id) else None
    if prov is None:
        out.update(link_status=LINKED, link_level="law", law_id=law_id, reason_code="whole_law_reference", notice_key=notice)
        return out
    if r.get("reason") == "only_in_schedule":  # "paragraph 2(e) of Part I of Schedule VI to the ETA" is not section 2 of that Act
        out.update(link_status=SOURCE_NA, law_id=law_id, reason_code="only_in_schedule", notice_key="only_in_schedule")
        return out
    res = _link(law_id, prov, store)
    out["link_rule"], out["link_flags"], out["law_id"], out["notice_key"] = res.rule, out["link_flags"] + list(res.flags), law_id, notice
    date = str(r.get("date") or "")[:10]
    older = None
    if law_id.startswith("acts/") and law_id not in KEPT_NUMBERS:
        older = ("before_1985_revision" if date and date < REVISION_DATE else "cited_from_old_revision" if "cited_from_old_revision" in (r.get("flags") or ())
                 else "enacted_after_decision" if _enacted_later(r.get("law_since"), date) else None)
    elif law_id.startswith("regulations/") and _enacted_later(r.get("law_since"), date):
        older = "enacted_after_decision"  # the Supreme Court's rules of 2002 in a decision of 1995
    if older:
        out["link_flags"] = out["link_flags"] + [older]
        out.update(link_status=SOURCE_NA, reason_code="earlier_version", notice_key="earlier_version")
    elif res.status in ("linked", "linked_parent"):
        out.update(link_status=LINKED, link_level="provision" if res.status == "linked" else "parent", address=res.address, provision_index=res.provision_index)
        if res.status == "linked_parent":
            out["notice_key"] = notice or "part_not_in_current_text"
    elif res.cause in ("law_repealed_stub", "law_has_no_body"):
        out.update(link_status=SOURCE_NA, reason_code="law_text_repealed", notice_key="law_text_repealed")
    elif res.cause == "not_in_body_other_zone":
        out.update(link_status=SOURCE_NA, reason_code="only_in_schedule", notice_key="only_in_schedule")
    else:
        out.update(link_status=SOURCE_NA, reason_code="section_not_in_current_text", notice_key="section_not_in_current_text")
        out["link_flags"] = out["link_flags"] + ["cause:" + str(res.cause)]
    return out


def _link(law_id: str, prov: str, store: law_link.LawStore) -> law_link.LinkResult:
    """law_link's own lookup, remembered per store: the same section is cited thousands of times."""
    cache = store.__dict__.setdefault("_lawref_links", {})
    if (law_id, prov) not in cache:
        cache[(law_id, prov)] = law_link._link_row(law_id, prov, store)
    return cache[(law_id, prov)]


def _enacted_later(since: str | None, date: str) -> bool:
    """The stored Act was passed after the decision: the decision means the law it replaced."""
    y = str(since or "")[:4]
    return y.isdigit() and int(y) > 1985 and bool(date) and int(date[:4]) < int(y)
