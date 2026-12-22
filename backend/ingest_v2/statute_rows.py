"""Turn statute-reference export rows into the rows of ingest_v2.statute_refs (pure, offline: no database, no network).

One export row (a reference the reader found in a decision) becomes one output row, always: linked, "law known but its
text is not stored" or "could not determine" with the reason. Nothing is dropped and nothing is guessed here: the law
is the one the reader gave (or the Charter / Constitution Act the instrument key names), and the link step
(law_link.link_row) only looks the pair up in the stored law text.

What the loader adds at write time (needs the database): case_version_id, paragraph_index, law_version_id. Everything
else is decided here, so the dry run and the write produce the same rows and the same counts.

Held-out rows (written, flagged, never hidden) follow Daniel's choices and the Reviewer's blind reads of 2026-12-03:
  inferred_parent_only        the law was inferred and only a parent label is stored (blind reads T2, T3 failed)
  letter_glued_context_quote  a glued letter ("109b") reached its law through context:quote or context:3 (G3: the 2 wrong rows)
  inferred_old_act            the row looks like the former Immigration Act but only from context (3 of 94 wrong): Daniel
                              2026-12-03 "lets hold out for now on those"
The leftover groups with no tier yet (bare-title provincial-looking names, other treaties, other constitutional
documents) are NOT held out: nothing is known to be wrong with them; they are written as could_not_determine with their
reason, and a later pass reads them again (Daniel, 2026-12-03: "lets not lock in those 38 k yet").
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from backend.ingest_v2 import constitution, law_gap, law_link
from backend.ingest_v2.lawref import rows as lawref_rows

ROW_BUILDER_VERSION = "0.3.1"  # 0.3.1: an earlier-version row whose law the decision names only by another title gets no law (old_title_laws); 0.3.0: a row the reader read as a provincial title never takes the Charter from an older key; a section of a federal law cited by a decision dated before 1988-12-12 is an earlier version (see EARLIER_VERSION_BEFORE); 0.2.0: optional link-gap overlay (apply_link_gap); without an overlay the rows are those of 0.1.0

# The Revised Statutes of Canada, 1985 came into force on 12 December 1988 and renumbered most federal Acts (the Criminal Code's
# murder section went from 212 to 229). A decision dated before that cites the sections of an earlier revision, so today's text
# at the same number is usually another provision: a blind read of 25 such links in SCC decisions of 1921 to 1988 found 11 of
# the 14 non-constitutional ones wrong (Criminal Code 251, 278, 72, 573, 592; Patent Act 40, 14; Supreme Court Act 2(b), 41),
# while 30 links of 1989 to 1999 were right. Such a row is "source not available" (earlier_version), with its law kept. The
# Constitution Acts and the Canadian Bill of Rights kept their numbering, and a whole-law reference names the same law: those
# stay linked. Rows with no decision date are not touched (only the 12-03 export and later ones carry it).
EARLIER_VERSION_BEFORE = "1988-12-12"
EARLIER_VERSION_KEEP = frozenset({"acts/CONST-1867", "acts/CONST-1982", "acts/CANADA-1982", "acts/C-12.3"})


def _names_a_provincial_title(r: dict) -> bool:
    """The reader found that the row's own words, or the words right after a bare number, name a provincial law ("s. 10" followed by
    "of the Quebec Charter": rule R2_words_after:province_in_title). An older key on the row (canada.charter) must not turn it back
    into the Canadian Charter (case 53791: 48 rows; blind read of old SCC links, 12-18)."""
    return r.get("result") == "not_federal" and "province_in_title" in str(r.get("rule") or "")


def is_earlier_version(r: dict, law_id: str | None) -> bool:
    d = str(r.get("date") or "")[:10]
    return bool(d) and d < EARLIER_VERSION_BEFORE and bool(law_id) and law_id not in EARLIER_VERSION_KEEP


EARLIER_LAW_OTHER_TITLE = "earlier_law_other_title"


def old_title_laws(rows: list[dict]) -> set:
    """(decision, law) pairs of decisions dated before EARLIER_VERSION_BEFORE where every row that names the law carries the
    reader's flag instrument_title_differs: the decision never prints today's title, so the law is probably another, older one
    that the reader's fixed list mapped to a modern law by a shared word (case 58120, 1949: "The Unfair Competition Act, 1932"
    became the Competition Act; 29 rows; Reviewer, 12-18). On such a decision's earlier-version rows the law is not kept."""
    # The reader leaves the law empty on a row that names a law it maps only by its fixed-list key; rows elsewhere in the export
    # that carry both the key and a law give that key's law (the most common one).
    pairs: Counter = Counter((r.get("instrument_key"), r.get("law_id")) for r in rows if r.get("instrument_key") and r.get("law_id"))
    key_law: dict = {}
    for (k, law), _ in pairs.most_common():
        key_law.setdefault(k, law)
    seen: dict = defaultdict(lambda: [0, 0])  # (decision, law) -> [rows with another title, rows with today's title]
    for r in rows:
        d = str(r.get("date") or "")[:10]
        if r.get("decision_id") is None or not d or d >= EARLIER_VERSION_BEFORE or r.get("result") != "named":
            continue
        law = r.get("law_id") or constitution.law_for_key(r.get("instrument_key"), r.get("provision"), r.get("text")) or key_law.get(r.get("instrument_key"))
        if law:
            seen[(r["decision_id"], law)][0 if "instrument_title_differs" in (r.get("flags") or ()) else 1] += 1
    return {k for k, (other, same) in seen.items() if other and not same}

# Laws Justice's current list does not hold on purpose (same set the coverage run uses).
OUTSIDE_KEYS = {"canada.charter", "canada.immigration_act", "canada.constitution_act_1867", "canada.constitution_act_1982"}
GLUED_HOLD_OUT_RULES = ("context:quote", "context:3")

LINKED, SOURCE_NA, UNDETERMINED = "linked", "source_not_available", "could_not_determine"

# Column order of the insert (without ids that the database gives or the loader looks up).
COLUMNS = (
    "source_case_id", "offset_start", "offset_end", "reference_text",
    "extract_result", "extract_rule", "extract_status", "extract_flags", "group_index", "group_size", "law_note",
    "instrument_key", "normalized_reference", "reference_kind", "pinpoint", "provision_to",
    "provision_section", "provision_subsection", "provision_paragraph", "provision_is_range_or_list",
    "link_status", "link_level", "reason_code", "law_id", "address", "provision_index", "link_rule", "link_flags",
    "notice_key", "held_out", "hold_out_reason",
)

_SECTION_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)*|[A-Za-z]+\.[0-9.]+)")
_PAREN_RE = re.compile(r"\(([^()]*)\)")


def split_pinpoint(provision: str | None) -> tuple[str | None, str | None, str | None]:
    """"34(1)(b.1)" -> ("34", "(1)", "(b.1)"). Only a simple label is split; anything else gives (None, None, None)."""
    p = (provision or "").strip()
    m = _SECTION_RE.match(p)
    if not m:
        return None, None, None
    rest = p[m.end():]
    parts = _PAREN_RE.findall(rest)
    if "".join(f"({x})" for x in parts) != rest.strip():
        return m.group(1), None, None
    sub = f"({parts[0]})" if len(parts) >= 1 else None
    para = f"({parts[1]})" if len(parts) >= 2 else None
    return m.group(1), sub, para


@dataclass
class Decision:
    """The inputs of one row's classification, kept apart so a test can build them by hand."""
    law_id: str | None
    provision: str | None
    result: law_link.LinkResult | None = None
    gap: law_gap.Gap | None = None
    inferred_gap: law_gap.Gap | None = None
    extra: dict = field(default_factory=dict)


def named_laws_by_decision(rows: list[dict]) -> dict:
    """Laws each decision names itself (rows whose law was not inferred), for the parent-twin check on inferred rows."""
    named: dict = defaultdict(set)
    for r in rows:
        if r.get("decision_id") is None or (r.get("rule") in law_link.INFERRED_RULES) or r.get("result") == "unresolved":
            continue
        law = r.get("law_id") or constitution.law_for_key(r.get("instrument_key"), r.get("provision"), r.get("text"))
        if law:
            named[r["decision_id"]].add(law)
    return named


def _gap_with_inferred(r: dict) -> tuple[law_gap.Gap | None, law_gap.Gap | None]:
    """(gap as the pinned rules give it, the gap that exists only when guessed former-Act rows are let in)."""
    gap = law_gap.classify(r)
    if gap is not None:
        return gap, None
    old = law_gap.INCLUDE_INFERRED_OLD_ACT
    law_gap.INCLUDE_INFERRED_OLD_ACT = True
    try:
        g2 = law_gap.classify(r)
    finally:
        law_gap.INCLUDE_INFERRED_OLD_ACT = old
    return None, g2


def build_row(r: dict, store: law_link.LawStore, named: dict, cache: dict | None = None, old_titles: set | None = None) -> dict:
    """One export row -> one statute_refs row (a dict keyed by COLUMNS). old_titles: old_title_laws(rows) of the same export."""
    cache = cache if cache is not None else {}
    prov = (r.get("provision") or None)
    key = r.get("instrument_key") or ""
    law_id = r.get("law_id") or (None if _names_a_provincial_title(r) else constitution.law_for_key(key or None, prov, r.get("text")))
    section, sub, para = split_pinpoint(prov)
    is_list = bool(r.get("provision_to")) or bool(law_link._compound_labels(prov))
    out = {
        "source_case_id": r["decision_id"], "offset_start": r["start"], "offset_end": r["end"], "reference_text": r.get("text") or "",
        "extract_result": r.get("result"), "extract_rule": r.get("rule"), "extract_status": r.get("status"),
        "extract_flags": list(r.get("flags") or []), "group_index": r.get("group_index"), "group_size": r.get("group_size"),
        "law_note": r.get("law_note"), "instrument_key": key or None, "normalized_reference": r.get("normalized"),
        "reference_kind": None, "pinpoint": prov, "provision_to": r.get("provision_to") or None,
        "provision_section": section, "provision_subsection": sub, "provision_paragraph": para, "provision_is_range_or_list": is_list,
        "link_status": UNDETERMINED, "link_level": None, "reason_code": None, "law_id": None, "address": None,
        "provision_index": None, "link_rule": None, "link_flags": [], "notice_key": None, "held_out": False, "hold_out_reason": None,
    }
    if lawref_rows.is_ours(r):  # the second reader decided the law and says why when there is none
        return lawref_rows.build(r, store, out)
    if not law_id:
        gap, inferred = _gap_with_inferred(r)
        if gap is not None:
            out.update(link_status=SOURCE_NA, reason_code=gap.group, notice_key=gap.group)
        elif inferred is not None:
            out.update(reason_code="outside_justice", notice_key=None, held_out=True, hold_out_reason="inferred_old_act",
                       link_flags=["inferred_" + inferred.group])
        elif key in OUTSIDE_KEYS or key.startswith("international.") or r.get("law_note") in ("federal_not_in_current_list", "constitution_not_in_list", "not_federal") or r.get("result") == "not_federal":
            out["reason_code"] = "outside_justice"
        elif key:
            out["reason_code"] = "law_id_missing"
        else:
            out["reason_code"] = "no_law"
        return out
    rule = r.get("rule")
    ck = (law_id, prov, rule, r.get("text") if law_link.member_of_cited_range(prov, r.get("text")) else None, tuple(sorted(named.get(r["decision_id"], ()))) if rule in law_link.INFERRED_RULES else None)
    res = cache.get(ck)
    if res is None:
        res = law_link.link_row(law_id, prov, store, r.get("text"), rule, named.get(r["decision_id"]))
        cache[ck] = res
    out["link_rule"] = res.rule
    out["link_flags"] = list(res.flags)
    out["notice_key"] = "repealed_law" if store.law_notice(law_id) else None
    if res.status in ("linked", "linked_parent") and is_earlier_version(r, res.law_id):
        if old_titles and (r["decision_id"], res.law_id) in old_titles:
            out.update(link_status=UNDETERMINED, reason_code=EARLIER_LAW_OTHER_TITLE, notice_key=None, law_id=None,
                       link_flags=out["link_flags"] + ["earlier_law_title_differs"])
            return out
        out.update(link_status=SOURCE_NA, reason_code=law_gap.EARLIER_VERSION, notice_key=law_gap.EARLIER_VERSION, law_id=res.law_id)
        return out
    if res.status in ("linked", "linked_parent"):
        out.update(link_status=LINKED, link_level="provision" if res.status == "linked" else "parent", law_id=res.law_id,
                   address=res.address, provision_index=res.provision_index)
        if "inferred_parent_only" in res.flags:
            out.update(held_out=True, hold_out_reason="inferred_parent_only")
        elif "letter_glued" in res.flags and rule in GLUED_HOLD_OUT_RULES:
            out.update(held_out=True, hold_out_reason="letter_glued_context_" + rule.split(":")[1])
        return out
    if res.cause == "no_provision":
        out.update(link_status=LINKED, link_level="law", law_id=law_id, reason_code="whole_law_reference")
        return out
    out.update(link_status=UNDETERMINED, reason_code=res.cause, law_id=res.law_id)
    if res.cause == "inferred_law_dropped":
        out["link_flags"] = list(res.flags)
    return out


def build_rows(rows: list[dict], store: law_link.LawStore) -> list[dict]:
    named = named_laws_by_decision(rows)
    cache: dict = {}
    old = old_title_laws(rows)
    return [build_row(r, store, named, cache, old) for r in rows]


def duplicate_keys(built: list[dict]) -> int:
    """How many rows share the table's unique key (case, offsets, pinpoint, range end) with an earlier row."""
    seen = set()
    dup = 0
    for b in built:
        k = (b["source_case_id"], b["offset_start"], b["offset_end"], b["pinpoint"] or "", b["provision_to"] or "")
        if k in seen:
            dup += 1
        seen.add(k)
    return dup


# ---- link-gap overlay (T1/T2 picks of the overnight method, ported in backend/ingest_v2/link_gap_*.py) ----
OVERLAY_TIERS = ("T1", "T2")
# Only rows the reader gave no law at all (or only a key with no Justice id) can take a pick. Rows that are outside Justice or not
# federal stay as they are.
OVERLAY_ELIGIBLE_REASONS = ("no_law", "law_id_missing")


def overlay_key(r: dict) -> tuple:
    """The key a link-gap pick carries: (decision, start, end, pinpoint or None, group_index or None)."""
    return (int(r["decision_id"]), int(r["start"]), int(r["end"]), (r.get("provision") or None), r.get("group_index"))


def overlay_entry(line: dict) -> tuple[tuple, dict]:
    """One overlay record -> (key, entry). Record: decision_id, start, end, provision, group_index, tier, law, rules."""
    if line.get("tier") not in OVERLAY_TIERS:
        raise ValueError(f"overlay tier must be one of {OVERLAY_TIERS}, got {line.get('tier')!r}")
    law = line.get("law") or ""
    law = law[2:] if law.startswith("K:") else law
    if not law:
        raise ValueError("overlay record without a law")
    return overlay_key(line), {"tier": line["tier"], "law": law, "rules": sorted(line.get("rules") or [])}


def apply_link_gap(b: dict, r: dict, entry: dict, store: law_link.LawStore, named: dict, cache: dict | None = None) -> str:
    """Try to link one could_not_determine row (b, built from export row r) with a link-gap pick. Changes b only when the
    pick's law holds the label in the stored text; returns what happened: "linked", "linked_whole_law", "held_parent",
    or "not_linked:<cause>" (b untouched). Nothing is guessed: the same stored-text check as every other row."""
    if b["link_status"] != UNDETERMINED or b["held_out"]:
        return "not_eligible"
    if b["reason_code"] not in OVERLAY_ELIGIBLE_REASONS:
        return "skipped_reason:" + str(b["reason_code"])
    law_id, prov = entry["law"], (r.get("provision") or None)
    if not law_id.startswith(("acts/", "regulations/")):
        # the run names the Charter and the Constitution Acts by key; map them as every other row does (same Quebec-Charter and
        # section 1-34 rules), so a key the store cannot hold is a visible "not linked", never a silent loss
        law_id = constitution.law_for_key(law_id, prov, r.get("text"))
        if not law_id:
            return "not_linked:law_not_mappable"
    cache = cache if cache is not None else {}
    ck = ("gap", law_id, prov, r.get("text") if law_link.member_of_cited_range(prov, r.get("text")) else None)
    res = cache.get(ck)
    if res is None:
        res = law_link.link_row(law_id, prov, store, r.get("text"), None, None)
        cache[ck] = res
    tag = ["link_gap", "link_gap_" + entry["tier"]] + ["gap_rule:" + x for x in entry["rules"]]
    if res.status in ("linked", "linked_parent"):
        b.update(link_status=LINKED, link_level="provision" if res.status == "linked" else "parent", law_id=res.law_id, address=res.address,
                 provision_index=res.provision_index, link_rule="link_gap:" + entry["tier"], link_flags=list(res.flags) + tag,
                 reason_code=None, notice_key="repealed_law" if store.law_notice(law_id) else None)
        if res.status == "linked_parent":
            b.update(held_out=True, hold_out_reason="link_gap_parent_only")
            return "held_parent"
        return "linked"
    if res.cause == "no_provision":
        b.update(link_status=LINKED, link_level="law", law_id=law_id, reason_code="whole_law_reference", link_rule="link_gap:" + entry["tier"],
                 link_flags=tag, notice_key="repealed_law" if store.law_notice(law_id) else None)
        return "linked_whole_law"
    return "not_linked:" + str(res.cause)
