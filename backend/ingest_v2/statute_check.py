"""Offline checker for statute references: which federal Act, and does the cited section exist?

Pure functions. No database, no network, no model. Data: data/statute_index/doj_laws_index.json.gz, built from
justicecanada/laws-lois-xml (Open Government Licence - Canada) at the commit named in the index meta file.

Honest limits, which the statuses are built around:
* Current text only. The index cannot say what a section read like on the decision date, so old decisions are
  flagged, not resolved.
* "checkable_ok" means only: the Act is named in the row's own words and the section exists in the current text.
  It does not mean the stored value is right.
* An Act guessed from nearby text ("carried forward") is never checkable_ok; it comes back as flagged with the
  flag carried_forward_candidate. On hand-graded rounds that guess was wrong 25-50% of the time.
* Pass the row's own words (the Act as written, e.g. "the IRPA Regulations") as instrument_text, not only the
  normalized title: once a title is normalized, "IRPA Regulations" has already become the Act and the check
  cannot see the difference. A span naming two instruments comes back flagged (two_instruments_in_span).
* decision_year is optional. When given, current_text_newer_than_decision fires for most decisions before about
  2018, so few rows stay checkable_ok; counts must say whether decision_year was used.
"""

from __future__ import annotations

import gzip
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterable

INDEX_PATH = Path(__file__).resolve().parents[2] / "data" / "statute_index" / "doj_laws_index.json.gz"

# Acronyms and informal names that point at one Act or regulation (matched on normalized text).
_ALIASES = {
    "irpa": "Immigration and Refugee Protection Act",
    "irpr": "Immigration and Refugee Protection Regulations",
    "ita": "Income Tax Act",
    "noc regulations": "Patented Medicines (Notice of Compliance) Regulations",
    "federal court act": "Federal Courts Act",
    "federal court rules": "Federal Courts Rules",
}
# Acts that existed but are not in the current consolidation (so a section check is impossible).
_NOT_IN_INDEX = {
    "immigration act": "repealed Immigration Act (replaced by IRPA in 2002)",
    "tobacco products control act": "repealed Tobacco Products Control Act",
    "winding up act": "repealed Winding-up Act",
}
# Constitutional texts are not in the DOJ consolidation XML. Only the range of section numbers is checked,
# from a short fixed list written by hand (not from DOJ data): the Charter is ss. 1-34 of the Constitution Act, 1982 (s. 52 is outside the Charter; it is flagged with the Constitution Act, 1982 as a candidate),
# that Act runs to s. 61, and the Constitution Act, 1867 to s. 147. Subsections are not checked.
_FIXED_RANGES = {
    "canadian charter of rights and freedoms": ("Canadian Charter of Rights and Freedoms", 34),
    "charter": ("Canadian Charter of Rights and Freedoms", 34),
    "constitution act 1982": ("Constitution Act, 1982", 61),
    "constitution act 1867": ("Constitution Act, 1867", 147),
}
_SUBORDINATE = re.compile(r"\s*(regulations?|regs|rules|règlements?)\b")
_AMENDING = re.compile(r"^\s*(an act to amend|act to amend|amend the|to amend the)\b", re.I)
_PROVISION = re.compile(r"(\d+(?:\.\d+)*)\s*((?:\(\w+\))*)")
_SOR = re.compile(r"SOR/(\d{2,4})-(\d+)")
_CASECITE = re.compile(
    r"(\b(?:19|20)\d\d\s+(?:FC|FCA|FCT|SCC|CSC|CF|CAF)\b|\[(?:19|20)\d\d\]|\bCanLII\b|\bS\.?C\.?R\.?\b|\bF\.?C\.?\b"
    r"|\bA\.C\.W\.S\.|\bFTR\b|\bCarswell\b|\bQL\b|\bU\.?S\.?\s*$)",
    re.I,
)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", s.lower().replace("’", "'"))).strip()


@dataclass
class StatuteCheck:
    status: str  # checkable_ok | flagged | ambiguous | unresolved
    instrument_file: str | None = None  # e.g. "acts/I-2.5"
    instrument_title: str | None = None
    section_in_current_text: bool | None = None
    candidates: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


class StatuteIndex:
    def __init__(self, data: dict):
        self.laws: dict[str, dict] = data["laws"]
        self.numbers: dict[str, str] = data["numbers"]
        self.meta: dict = data.get("meta", {})
        self.by_title: dict[str, list[str]] = {}
        for law_id, law in self.laws.items():
            if law["t"]:
                self.by_title.setdefault(_norm(law["t"]), []).append(law_id)
        for alias, full in _ALIASES.items():
            if _norm(full) in self.by_title:
                self.by_title[alias] = self.by_title[_norm(full)]
        # titles that are ambiguous between several files are never used
        self.by_title = {k: v for k, v in self.by_title.items() if len(set(v)) == 1}
        names = sorted([k for k in set(self.by_title) | set(_NOT_IN_INDEX) | set(_FIXED_RANGES) if len(k) >= 6 or k in ("irpa", "irpr", "ita")], key=len, reverse=True)
        self._pat = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(n) for n in names) + r")(?![a-z0-9])")

    def find_all(self, text: str) -> list[tuple[int, int, str]]:
        """Named Acts in text: (start, end, normalized name) in order."""
        norm = _norm(text)
        return [(m.start(), m.end(), m.group(1)) for m in self._pat.finditer(norm)]

    def law_for_name(self, name: str) -> str | None:
        ids = self.by_title.get(name)
        return ids[0] if ids else None


@lru_cache(maxsize=1)
def load_index(path: str | None = None) -> StatuteIndex:
    with gzip.open(path or INDEX_PATH, "rt", encoding="utf-8") as fh:
        return StatuteIndex(json.load(fh))


def _section_exists(law: dict, provision_text: str) -> bool | None:
    m = _PROVISION.search(provision_text or "")
    if not m:
        return None
    section, sub = m.group(1), m.group(2)
    subs = law["s"].get(section)
    if subs is None:
        return False
    first = re.match(r"\((\w+)\)", sub or "")
    if first and subs and f"({first.group(1)})" not in subs:
        return False
    return True


def looks_like_decision_pinpoint(before: str, word: str, number_text: str, after: str) -> bool:
    """True for "at paragraph 52" after a case citation, "paragraph 11 above", or a US Reports page ("483 U.S. 435")."""
    word = word.lower().rstrip(".")
    plain = bool(re.fullmatch(r"\d{1,3}", number_text.strip()))
    if re.search(r"\b\d+\s+U\.?S\.?\s*$", before):
        return True
    if word.startswith("para") and plain:
        if _CASECITE.search(before[-100:]) or re.search(r"\bat\s*$", before) or re.search(r"\b(above|below|ci-dessus|ci-dessous)\b", after[:30], re.I):
            return True
    return False


def check_provision(
    instrument_text: str,
    provision_text: str,
    *,
    decision_year: int | None = None,
    context: str = "",
    decision_cites: str = "",
    index: StatuteIndex | None = None,
) -> StatuteCheck:
    ix = index or load_index()
    flags: list[str] = []
    instrument_text = (instrument_text or "").strip()
    how = "named"
    law_id: str | None = None
    not_in_index: str | None = None

    if _AMENDING.match(instrument_text):
        flags.append("title_of_amending_act")

    sor = _SOR.search(instrument_text) or (None if instrument_text else _SOR.search(decision_cites or ""))
    if sor:
        year = sor.group(1)
        year = year[2:] if len(year) == 4 and int(year) < 2000 else year
        num = f"SOR/{year}-{sor.group(2)}"
        law_id = ix.numbers.get(num)
        if law_id is None:
            not_in_index = f"{num} not in the current index"
        how = "named" if instrument_text else "weak"

    if law_id is None and not_in_index is None and instrument_text:
        hits = ix.find_all(re.sub(r"^the\s+", "", instrument_text, flags=re.I))
        if hits:
            norm_text = _norm(re.sub(r"^the\s+", "", instrument_text, flags=re.I))
            name = hits[0][2]
            # "IRPA Regulations", "the Act Rules": the Act's name followed by regulations/rules names another instrument
            if _SUBORDINATE.match(norm_text[hits[0][1]:]) and name not in _FIXED_RANGES:
                return StatuteCheck(
                    "flagged",
                    candidates=[ix.laws[ix.law_for_name(name)]["t"] + " (regulations or rules made under it)"] if ix.law_for_name(name) else [],
                    flags=["regulations_or_rules_named_not_the_act"],
                )
            groups = {("constitution" if h[2] in _FIXED_RANGES else h[2]) for h in hits}
            if len(groups) > 1:
                return StatuteCheck(
                    "flagged",
                    candidates=sorted({h[2] for h in hits}),
                    flags=["two_instruments_in_span"],
                )
            if name in _FIXED_RANGES:
                title, top = _FIXED_RANGES[name]
                pm = _PROVISION.search(provision_text or "")
                n = None if not pm else int(pm.group(1).split(".")[0])
                ok = None if n is None else 1 <= n <= top
                cands: list[str] = []
                if ok is False:
                    flags.append("section_not_in_fixed_list")
                    if top == 34 and n is not None and n <= 61:
                        cands.append(f"Constitution Act, 1982 s. {n}")  # a candidate only, never a value
                return StatuteCheck("flagged" if flags else "checkable_ok", instrument_file="fixed:" + name.replace(" ", "_"),
                                    instrument_title=title, section_in_current_text=ok, candidates=cands, flags=flags)
            if name in _NOT_IN_INDEX:
                not_in_index = _NOT_IN_INDEX[name]
            else:
                law_id = ix.law_for_name(name)

    if law_id is None and not_in_index is None and instrument_text:
        ch = re.search(r"\bc\.?\s*([A-Z]-[\d\.]+)", instrument_text)
        if ch and ch.group(1) in ix.numbers:
            law_id = ix.numbers[ch.group(1)]

    if law_id is None and not_in_index is None and not instrument_text:
        # bare provision: Acts named in the nearby text that have this section (a candidate list, never a value)
        pm = _PROVISION.search(provision_text or "")
        cands: list[str] = []
        if pm:
            for _s, _e, name in ix.find_all(context or ""):
                lid = ix.law_for_name(name)
                if lid and pm.group(1) in ix.laws[lid]["s"] and lid not in cands:
                    cands.append(lid)
        if len(cands) == 1:
            law_id, how = cands[0], "weak"
            flags.append("carried_forward_candidate")
        elif len(cands) > 1:
            return StatuteCheck("ambiguous", candidates=cands, flags=["several_acts_have_this_section"])
        else:
            return StatuteCheck("unresolved", flags=["no_instrument_in_row_or_context"])

    if not_in_index:
        flags.append("old_name_repealed_act" if not_in_index.startswith("repealed") else "not_in_index_current_instrument")
        if decision_year and decision_year < 1985:
            flags.append("pre_1985_decision")
        return StatuteCheck("flagged", instrument_title=not_in_index, flags=flags)

    if law_id is None:
        return StatuteCheck("unresolved", flags=flags + ["not_in_federal_list"])

    law = ix.laws[law_id]
    exists = _section_exists(law, provision_text)
    if exists is False:
        flags.append("section_not_in_current_text")
    if decision_year and decision_year < 1985:
        flags.append("pre_1985_decision")  # the Act may be an older revision than the current text
    if decision_year and law["y"].isdigit() and decision_year < int(law["y"]):
        flags.append("current_text_newer_than_decision")
    if how == "weak" and "carried_forward_candidate" not in flags:
        flags.append("weak_match_from_context")
    status = "checkable_ok" if not flags and exists is not False else "flagged"
    return StatuteCheck(status, instrument_file=law_id, instrument_title=law["t"], section_in_current_text=exists, flags=flags)


def check_many(rows: Iterable[dict], *, index: StatuteIndex | None = None) -> list[StatuteCheck]:
    """rows: dicts with instrument_text, provision_text and optional decision_year, context, decision_cites."""
    return [
        check_provision(
            r.get("instrument_text", ""),
            r.get("provision_text", ""),
            decision_year=r.get("decision_year"),
            context=r.get("context", ""),
            decision_cites=r.get("decision_cites", ""),
            index=index,
        )
        for r in rows
    ]
