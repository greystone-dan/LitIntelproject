"""Resolve the case citations the pipeline v3 reader found to the library decision each one points to.

Pure functions: no database, no network, no model. The reader's output is not changed.

Daniel, 2026-12-05: reuse the resolution code the live site uses (backend/citation_refine/resolution.py: resolve_case_rows over a
CaseIndex of the library's own citation fields) as it is, and apply on top of it the fixes that were ready and never applied:

  fix 1  date order and other-court rule: a link is refused when the cited decision is dated after the citing one (unless
         the row prints the target's own citation, then the library date is the doubtful part and the link is kept, flagged),
         and a name+year match is refused when the row prints a neutral citation of another court (ONCA, BCCA, ...), whose
         decisions the library does not hold (finding of 2026-10-21, unlinked-study/wrong-existing-links-finding.md)
  fix 3  the name must fit the title: a full citation links only when the printed name fits the library title of the decision
         its key points to (or is a shorter form of it); a short form links only when its own words fit that title (PR 773 rule)
  fix 4  a bare name or short form with no key joins the ONE full citation in the same decision whose party words contain it,
         and takes that citation's answer (plan item E, 2026-11-02)

Fix 5 (Daniel, 2026-12-05): a short form linked through its anchor is not linked when its words also fit a different full
citation of the same decision ("Apotex", "Moresby"); the candidate is kept. Fix 5 (Daniel, 2026-12-05, added after the first measure): a short form linked through its anchor is not linked when its words
also fit a DIFFERENT full citation of the same decision ("Apotex", "Moresby"); the candidate is kept. The short-form weak-word
rule (PR 336) stays parked. Rows holding two or more citations are not split here: the live code gives
them "conflict" and so does this; they are reported with that reason.

Targets are FC, FCA and SCC decisions only (scope rule): the index is built from those. Every part gets a target or a stated reason.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
import unicodedata
from pathlib import Path
from typing import Iterable

from backend.citation_refine.models import RefinedCitation
from backend.citation_refine.pinpoints import parse_all_pinpoints
from backend.citation_refine.resolution import build_case_index, resolve_case_rows
from backend.ingest_v2.title_check import _tokens, compare_name

RESOLVER_VERSION = "0.11.2"
# B01/B02 release, narrowed (0.5.0): a full citation that prints the library decision's own key links although the printed name
# differs, but only when the FIRST-named party of the printed name fits the first party of the library title. Offline blind reads
# (2026-12-07): 497 right, 0 wrong, 20 unsure of 517 rows. The wider release (any shared word) read 0.3% wrong and 9% unsure and
# without a shared word 5% wrong, so it stays off. A match is the same word set, one inside the other, or half the words shared.
RELEASE_NAME_DIFFERS = True
_PARTY_SPLIT = re.compile(r"\s+(?:v\.?|c\.|vs\.?)\s+", re.IGNORECASE)
SCOPE = ("FC", "FCA", "SCC")
_COURT = {"FCT": "FC", "CF": "FC", "FC": "FC", "FCA": "FCA", "CAF": "FCA", "SCC": "SCC", "CSC": "SCC"}
_OTHER_NEUTRAL = re.compile(r"^\d{4} [A-Z]{2,8} \d+$")
_OWN_COURT_KEY = re.compile(r"^\d{4} (FC|FCT|FCA|SCC|CF|CAF|CSC) \d+$")
_NAME_ONLY_SUPRA = re.compile(r"\b(supra|above|ibid|idem|précité|précitée|op\. cit)\b", re.IGNORECASE)

REASONS = (
    "not_in_library",           # an FC, FCA or SCC neutral/SCR key is printed and the library holds no decision with it
    "pre2001_not_held",         # same, FC or FCA decided before 2001 (the library holds none with text)
    "ambiguous_key",            # the key is held by more than one library decision
    "conflicting_keys",         # the row's keys point at different library decisions (a row holding two or more citations)
    "other_court_neutral",      # a neutral citation of a provincial, tribunal or foreign court: outside the three courts
    "other_reporter",           # only another reporter series is printed (NR, DLR, CPR, FTR, ...): no FC, FCA or SCC key
    "no_key_name_only",         # a bare name with no key and no match to a full citation in the same decision
    "short_form_no_anchor",     # a short form with no key and no full citation to join in the same decision
    "short_form_ambiguous",     # a short form or name that fits two or more different full citations in the same decision
    "short_form_competing_names",  # fix 5: a short form whose name also fits a different full citation in the same decision
    "short_form_generic_name",  # a short form made only of Crown and department words ("Queen", "Canada"): no case is named
    "name_differs_from_title",  # fix 3: the printed name does not fit the library title of the decision the key points to
    "target_dated_after_citing",  # fix 1: the cited decision is dated after the citing one
    "other_court_cite_by_name", # fix 1: a name+year match refused because the row prints another court's neutral citation
    "self_reference",           # (before 0.4.0) points at the decision being read; 0.4.0 reports these as not_a_citation
    "not_a_citation",           # 0.4.0 (Daniel, 2026-12-07): the row points at the decision being read, or restates its own title
    "no_citation",              # nothing resolvable in the row
    # 0.8.0 coverage-gap labels (Daniel, 2026-12-08): the row's own text names a case with a court, year and number that parses
    # cleanly and lies outside the library. This is not a lookup in a court database; the citation is real as printed.
    "gap_irb_tribunal",         # an IRB decision (CA IRB, IAD, RPD, RAD and older markers)
    "gap_pre2001_fc_fca",       # an FC or FCA decision before 2001 (the library starts in 2001)
    "gap_in_scope_not_held",    # a post-2000 FC, FCA or SCC neutral key the library does not hold
    "gap_other_court",          # a provincial, other-tribunal or foreign court, by neutral citation or another reporter
)
GAP_REASONS = ("gap_irb_tribunal", "gap_pre2001_fc_fca", "gap_in_scope_not_held", "gap_other_court")
KIND_RESOLVED = ("case", "case_short", "case_name", "neutral")


def build_library(rows: Iterable[dict], para_max: dict | None = None) -> dict:
    """rows: dicts with id, court, citation, secondary_citation, title, date (iso text or date), docket_number.
    para_max: {case id: highest printed paragraph number of the stored decision} (0.11.0; absent = the chain rules stay off)."""
    recs, info = [], {}
    for r in rows:
        if r.get("court") not in SCOPE:
            continue
        i = int(r["id"])
        d = r.get("date")
        d = d.isoformat() if hasattr(d, "isoformat") else (d or None)
        info[i] = {**r, "date": d}
        recs.append((i, r.get("citation"), r.get("secondary_citation"), r.get("title"), int(d[:4]) if d and d[:4].isdigit() else None, r.get("docket_number")))
    family, freq = Counter(), Counter()
    for v in info.values():
        toks = frozenset(_tokens(v.get("title") or ""))
        family[toks] += 1
        for w in toks:
            freq[w] += 1
    vavilov = [i for i, v in info.items() if v.get("court") == "SCC" and (v.get("citation") == VAVILOV_KEY or v.get("secondary_citation") == VAVILOV_KEY)]
    return {"index": build_case_index(recs), "info": info, "forms": load_forms(), "title_family": family, "word_freq": freq,
            "vavilov_id": vavilov[0] if len(vavilov) == 1 else None, "para_max": dict(para_max or {})}


def _refined(r: dict) -> RefinedCitation:
    return RefinedCitation(
        kind=r["kind"], citation_text=r["citation_text"] or "", normalized_citation=r.get("normalized") or "",
        offset_start=r.get("offset_start", r["row_seq"]), offset_end=r.get("offset_end", r["row_seq"]), step="stored", action="keep",
        confidence=float(r.get("confidence") or 0), identifiers=tuple(_ids(r)), case_name=r.get("case_name"),
    )


def _ids(r: dict) -> list[str]:
    ids = r.get("identifiers") or []
    if isinstance(ids, str):
        ids = [x for x in ids.split("|") if x]
    return list(ids)


_PIN_WORDS = re.compile(
    r"(?:,?\s*\(?\b(?:at|au|aux|à)\s+(?:paras?\.?|paragraphs?|pp?\.?|pages?)\b.*$|,?\s*\b(?:supra|above|ibid|idem|précité[e]?)\b.*$"
    r"|^\W*(?:(?:at|au)\s+)?(?:paras?\.?|paragraphs?|pp?\.?)\s*[\d,\s–-]+\s*(?:of|de|du)\s+|\bparas?\.?\s*\d.*$)",
    re.IGNORECASE,
)


_LEAD_WORDS = re.compile(r"^(?:\W*(?:see(?:\s+also)?|also|cf\.?|e\.g\.,?|voir(?:\s+aussi)?|in|per|and|et)\s+)+", re.IGNORECASE)


def _lead_party_fits(printed: str, title: str) -> bool:
    fa = _tokens(_PARTY_SPLIT.split((printed or "").strip(), maxsplit=1)[0])
    fb = _tokens(_PARTY_SPLIT.split((title or "").strip(), maxsplit=1)[0])
    return bool(fa and fb and (fa <= fb or fb <= fa or len(fa & fb) >= max(1, min(len(fa), len(fb)) // 2)))


_GENERIC_WORDS = {"canada", "minister", "citizenship", "immigration", "attorney", "general", "queen", "crown", "her", "majesty", "the",
                  "and", "inc", "ltd", "limited", "company", "corp", "ministre"}


def _fold(x: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", (x or "").lower()) if not unicodedata.combining(c))


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _lead_slip(printed: str, title: str) -> bool:
    """0.6.0: the first party differs from the title's first party by one letter in a distinctive word of five letters or more
    (Kumara/Kamara, Zhan/Zhang, Carillo/Carrillo), accents ignored. Offline read: 298 right, 0 wrong, 2 unsure of 300 (with swap)."""
    def words(x):
        first = _PARTY_SPLIT.split((x or "").strip(), maxsplit=1)[0]
        return [w for w in re.findall(r"[a-z]{3,}", _fold(first)) if w not in _GENERIC_WORDS]
    return any(len(a) >= 5 and len(b) >= 5 and a != b and _edit_distance(a, b) <= 1 for a in words(printed) for b in words(title))


def _parties_swapped(printed: str, title: str) -> bool:
    """0.6.0: the two parties are named in the other order (Vapour v MacDonald / MacDonald v Vapor)."""
    sa = _PARTY_SPLIT.split((printed or "").strip(), maxsplit=1)
    sb = _PARTY_SPLIT.split((title or "").strip(), maxsplit=1)
    if len(sa) < 2 or len(sb) < 2:
        return False
    a0, a1, b0, b1 = _tokens(sa[0]), _tokens(sa[1]), _tokens(sb[0]), _tokens(sb[1])
    return bool(a0 & b1) and bool(a1 & b0) and not (a0 & b0)


def _name_fits_for_release(printed: str, title: str) -> bool:
    return _lead_party_fits(printed, title) or _lead_slip(printed, title) or _parties_swapped(printed, title)


# 0.7.0 short-form rule (C3): a short form that carries a pinpoint or supra marker keeps its link although another full citation of
# the decision also fits its words, when ALL hold: the candidate is the FIRST full citation of the decision that fits the words;
# it is the ONLY fitting authority before the short form; its library title is unique (no trial/appeal pair of the same name);
# its rarest word is in 19 library titles or fewer. Offline reads: 72 of 72 right on the tuned sample, then fresh 203 rows:
# 195 right, 1 wrong, 7 unsure.
_PINPOINT_MARK = re.compile(r"\b(at\s+paras?\.?|at\s+pp?\.|paras?\.?\s*\d|pp?\.\s*\d|supra|above|ibid|pr\u00e9cit\u00e9|aux?\s+par|ci-dessus|at\s+page)\b|\bat\s+\d", re.IGNORECASE)
SHORT_FORM_RULE = True
RARE_WORD_MAX = 19

FORMS_FILE = Path(__file__).with_name("citation_forms_v1.csv")
_YEAR_ID = re.compile(r"^(19|20)\d{2} \d+ [A-Z]+ \d+$")


def load_forms(path: Path | str | None = None) -> dict[str, int]:
    """Parallel-citation list (0.6.0): year-qualified reporter number -> library decision, learned only from rows that print a
    neutral citation and that number together (no history word after it: aff'd, leave refused, rev'd, sub nom, ...), whose name
    fits the library title, and only numbers seen with the same decision in at least two citing decisions."""
    f = Path(path) if path else FORMS_FILE
    if not f.exists():
        return {}
    with open(f, newline="", encoding="utf-8") as fh:
        return {r["id"]: int(r["target"]) for r in csv.DictReader(fh)}


def _short_name(r: dict) -> str:
    """The case words of a short form ("Smith, at p. 1072" -> "Smith")."""
    words = r.get("citation_text") or ""  # case_name of a short form is its anchor's name, not the words printed
    words = _PIN_WORDS.sub("", words)
    words = words.strip(" ,;()[]\u201c\u201d\"'")
    return _LEAD_WORDS.sub("", words).strip(" ,;()[]")


_COURT_LABEL = re.compile(r"\s+(FCA|FCT|FC|SCC|CAF|CF|CSC|C\.A\.|T\.D\.)\b\s*(?:\d{4})?\s*$")
_ROMAN_TAIL = re.compile(r"\s+(?:I{1,3}|IV|V|\d{4})\s*$")


def _initials(title: str) -> str:
    words = [w for w in re.split(r"[^\w]+", title.split(" v. ")[0] + " " + (title.split(" v. ")[1] if " v. " in title else "")) if w]
    return "".join(w[0].upper() for w in words if w.lower() not in ("of", "the", "and", "et", "de", "du", "la", "le", "des", "v", "for", "on", "in"))


def _short_check(r: dict, target: dict | None) -> str | None:
    """Does the short form's own name fit the library title of the decision its anchor points to?
    generic = the name has no distinctive word; differs = a distinctive word of the short form is not in the title.
    A trailing court label ("Nasogaluak FCA") must be the target's court; a trailing "II" or year is dropped; an
    all-capitals acronym ("COPA") fits when it is the initials of the title's words."""
    name = _short_name(r)
    label = None
    m = _COURT_LABEL.search(name)
    if m:
        label = _COURT[m.group(1)] if m.group(1) in _COURT else None
        name = name[: m.start()]
    name = _ROMAN_TAIL.sub("", name).strip()
    toks = _tokens(name)
    if not toks:
        return "generic"
    if not target or not target.get("title"):
        return None
    if label and target.get("court") != label:
        return "differs"
    if toks <= _tokens(target["title"]):
        return "match"
    if re.fullmatch(r"[A-Z]{2,8}", name.strip()) and name.strip() in _initials(target["title"]):
        return "match"
    return "differs"


def _classify_unheld(keys: list[str], others: list[str]) -> str:
    for k in keys:
        m = re.match(r"^(\d{4}) (FC|FCA|SCC) (\d+)$", k)
        if m and m.group(2) in ("FC", "FCA") and int(m.group(1)) < 2001:
            return "pre2001_not_held"
    if keys:
        return "not_in_library"
    if any(_OTHER_NEUTRAL.match(o) and not _OWN_COURT_KEY.match(o) for o in others):
        return "other_court_neutral"
    if others:
        return "other_reporter"
    return "no_citation"


_IRB_MARK = re.compile(
    r"\(CA IRB\)|\bI\.?A\.?D\.?D\.?\b|\bC\.?R\.?D\.?D\.?\b|\bR\.?P\.?D\.?D\.?\b|\b(?:19|20)\d\d\s+(?:RPD|RAD|IAD|RLLR)\b|\b(?:RPD|RAD|IAD)\s+[A-Z]{1,2}\d")
_FED_TEXT = re.compile(r"\bF\.?C\.?(?:A|T\.?D\.?|J|R)?\b|Federal Court|\bFCTD\b|\bC\.?A\.?F\b|\bF\.?T\.?R\b|\bN\.?R\b")
_FED_KEY = re.compile(r"^(\d{4}) (?:\d+ )?(FC|FCT|FCA|CF|CAF|FCJ|FCR|FTR|NR|ACF)(?: \d+)?$")
_ANY_KEY = re.compile(r"^\d{4} (?:\d+ )?[A-Z0-9]{2,10} \d+$|^\d{4} CANLII \d+$")


def gap_label(reason: str | None, kind: str, text: str, ids: list[str]) -> str | None:
    """Label an unresolved full citation or bare neutral citation as a coverage gap (the text names a case as printed; not looked up in a court database) (0.8.0), or None.

    Only rows already held for lack of a library decision (not_in_library, pre2001_not_held, other_court_neutral, other_reporter)
    with a printed key. A post-2000 FC or FCA row cited only by a reporter number gets no label: the library may hold it."""
    if kind not in ("case", "neutral") or not ids or reason not in ("not_in_library", "pre2001_not_held", "other_court_neutral", "other_reporter"):
        return None
    if reason == "not_in_library":
        return "gap_in_scope_not_held"
    if reason == "pre2001_not_held":
        return "gap_pre2001_fc_fca"
    if _IRB_MARK.search(text or ""):
        return "gap_irb_tribunal"
    years = [int(m.group(1)) for m in (_FED_KEY.match(i) for i in ids) if m]
    if not years and _FED_TEXT.search(text or ""):
        years = [int(i[:4]) for i in ids if i[:4].isdigit()]
    if years:
        return "gap_pre2001_fc_fca" if min(years) < 2001 else None
    if any(_ANY_KEY.match(i) for i in ids):
        return "gap_other_court"
    return None


_WORDS = re.compile(r"[a-zà-ÿ'’\-]{2,}")


def _title_words(text: str | None) -> set:
    return {w for w in _WORDS.findall(_fold((text or "").lower())) if w not in ("v", "vs", "c")}


def _not_a_citation_row(r: dict, toks: set, source_title: str | None, source_court: str | None, first_para_offset: int | None = None) -> str | None:
    """0.9.0 (Phase E-a): reason for a keyless row that is the decision's own name, header text, or a party of this case, else None.
    Each rule has its own reason so each stands or falls alone: own_title, header_caption, party_word."""
    text = r.get("citation_text") or ""
    if _NAME_ONLY_SUPRA.search(text) or _PINPOINT_MARK.search(text) or re.search(r"\d", text):
        return None
    flags = r.get("flags") or []
    if r["kind"] == "case_name" and source_title:
        printed = _WORDS.findall(_fold((r.get("case_name") or text).lower()))
        w = {x for x in printed if x not in ("v", "vs", "c")}
        # the printed name starts with the first party of the decision's own title ("Gao v. Canada" in "Gao v. Canada (Minister of ...)"),
        # not a reversed or partial shape ("Farwell v. The Queen" cited as "Queen v. Farwell")
        first = [x for x in _WORDS.findall(_fold(source_title.lower())) if x not in ("v", "vs", "c")][:1]
        if len(w) >= 2 and w <= _title_words(source_title) and printed[:1] == first:
            return "own_title"
    if (r["kind"] in ("case_name", "case_short") and "outside_paragraphs" in flags and source_court in ("FC", "FCA")
            and first_para_offset is not None and (r.get("offset_start") or 0) < first_para_offset):
        return "header_caption"          # before the first numbered paragraph only: never the footnote zone after the text
    if r["kind"] == "case_short" and toks and source_title and toks <= _tokens(source_title):
        return "party_word"              # a short word that is a party of the citing case ("Apotex" in an Apotex case)
    return None


def _own_keys(ids: list[str]) -> list[str]:
    return [i for i in ids if _OWN_COURT_KEY.match(i) or re.match(r"^\d{4} \d+ SCR \d+$", i)]


def _part(r: dict, target, rung, reason, key, *, name_check=None, candidate=None, anchor=None, competing=0) -> dict:
    return {"row_seq": r["row_seq"], "part_seq": 0, "target_case_id": target, "rung": rung, "name_check": name_check, "reason": reason,
            "matched_key": key, "anchor_row_seq": anchor, "merged_row": False, "candidate_case_id": candidate, "competing": competing}


def resolve_decision(rows: list[dict], source_case_id: int, lib: dict, source_date: str | None = None,
                     source_title: str | None = None) -> list[dict]:
    """One decision's reader rows in (kind, citation_text, normalized, identifiers, case_name, offsets), one part per row out.

    The live resolver decides first; fixes 1 and 3 can only take a link away (they never add one); fix 4 adds a join for rows
    the live resolver could not key."""
    rows = sorted((r for r in rows if r["kind"] in KIND_RESOLVED), key=lambda x: x["row_seq"])
    index, info = lib["index"], lib["info"]
    live = resolve_case_rows([_refined(r) for r in rows], index)
    # resolve_case_rows keeps input order and one result per row
    out: list[dict] = []
    full: list[dict] = []
    in_para = [r.get("offset_start") or 0 for r in rows if "outside_paragraphs" not in (r.get("flags") or [])]
    first_para = min(in_para) if in_para else None      # header zone ends where the first row inside a numbered paragraph starts
    for r, res in zip(rows, live):
        ids = _ids(r)
        others = [i for i in ids if i not in set(_own_keys(ids))]
        keys = _own_keys(ids)
        target, status, method, key = res.target_case_id, res.status, res.method, res.matched_key
        part = None
        if target is not None:
            t = info.get(target) or {}
            if target == source_case_id:
                part = _part(r, None, None, "not_a_citation", key)                                          # 0.4.0 relabel
            elif method == "name_year" and any(_OTHER_NEUTRAL.match(o) and not _OWN_COURT_KEY.match(o) for o in others):
                part = _part(r, None, None, "other_court_cite_by_name", key, candidate=target)              # fix 1
            elif source_date and t.get("date") and t["date"] > source_date and not (key and _prints_own_key(r, t)):
                part = _part(r, None, None, "target_dated_after_citing", key, candidate=target)             # fix 1
            elif r["kind"] == "case_short":
                nc = _short_check(r, t)                                                                       # fix 3
                if nc == "generic":
                    part = _part(r, None, None, "short_form_generic_name", key)
                elif nc == "differs":
                    part = _part(r, None, None, "name_differs_from_title", key, candidate=target)
                else:
                    part = _part(r, target, _rung(method, key), None, key, name_check=nc)
            else:
                nc = compare_name(r["case_name"], t["title"]) if r.get("case_name") and t.get("title") else None   # fix 3
                if (RELEASE_NAME_DIFFERS and nc == "differs" and r["kind"] == "case" and method not in ("name_year", "anchor") and key and _prints_own_key(r, t)
                        and _name_fits_for_release(r["case_name"], t["title"])):
                    # 0.4.0 release (B01/B02): a full citation that prints the library decision's own key links although
                    # the printed name differs (alias, typo, French form). Offline read: 240 of 244 sampled rows right.
                    part = _part(r, target, _rung(method, key), None, key, name_check="differs_released")
                elif nc == "differs":
                    part = _part(r, None, None, "name_differs_from_title", key, candidate=target, name_check=nc)
                else:
                    part = _part(r, target, _rung(method, key), None, key, name_check=nc)
        else:
            reason = {"ambiguous": "ambiguous_key", "conflict": "conflicting_keys"}.get(status)
            forms = lib.get("forms") or {}
            year_ids = [i for i in ids if _YEAR_ID.match(i)]
            ft = forms.get(year_ids[0]) if len(year_ids) == 1 and status not in ("ambiguous", "conflict") and not keys else None
            ftitle = (info.get(ft) or {}).get("title") if ft else None
            if ft and ft != source_case_id and ftitle and r["kind"] == "case" and _name_fits_for_release(r.get("case_name") or r["citation_text"].split(",")[0], ftitle) \
                    and not (source_date and (info[ft].get("date") or "") > source_date):
                # 0.6.0 parallel-citation list: only a reporter number, but the list ties it to one library decision and the name fits
                part = _part(r, ft, "reporter", None, year_ids[0], name_check="parallel_form")
            else:
                if reason is None:
                    if keys or others:
                        reason = _classify_unheld(keys, others)
                    else:
                        reason = None  # no key at all: joined below (fix 4)
                part = _part(r, None, None, reason, None) if reason else None
        if part is not None:
            out.append(part)
            if r["kind"] in ("case", "neutral"):
                full.append(_full(r, part))
        else:
            out.append(None)  # keyless row, decided in the fix 4 pass
    # fix 4: keyless rows join the one full citation in this decision whose party words contain theirs
    for n, r in enumerate(rows):
        if out[n] is not None:
            continue
        toks = _tokens(_short_name(r) if r["kind"] == "case_short" else (r.get("case_name") or r["citation_text"]))
        cands = [f for f in full if toks and toks <= f["tokens"]]
        auths = {f["authority"] for f in cands}
        if len(auths) == 1:
            f = cands[0]
            p = dict(f["part"])
            p.update(row_seq=r["row_seq"], part_seq=0, name_check=None, anchor_row_seq=f["part"]["row_seq"], competing=0)
            p["rung"] = "name_group" if f["part"]["target_case_id"] else None
            out[n] = p
        else:
            short = r["kind"] == "case_short" or _NAME_ONLY_SUPRA.search(r["citation_text"] or "")
            if (not cands and toks and len(toks) >= 2 and source_title and r["kind"] != "case_short"
                    and not _NAME_ONLY_SUPRA.search(r["citation_text"] or "") and toks <= _tokens(source_title)):
                reason = "not_a_citation"      # 0.4.0 relabel: the row restates the decision's own title (heading, caption)
            elif not cands and (_nac := _not_a_citation_row(r, toks, source_title, (lib["info"].get(source_case_id) or {}).get("court"), first_para)):
                reason = _nac                  # 0.9.0 relabel (phase E-a): own_title, header_caption, party_word
            elif not toks and r["kind"] == "case_short":
                reason = "short_form_generic_name"
            elif len(auths) > 1:
                reason = "short_form_ambiguous"
            else:
                reason = "short_form_no_anchor" if short else "no_key_name_only"
            out[n] = _part(r, None, None, reason, None)
    # fix 5 (Daniel, 2026-12-05): a short form linked through its anchor is not linked when its own words also fit a DIFFERENT
    # full citation of this decision ("Apotex", "Moresby" in a decision citing two such cases); the candidate stays visible
    by_seq = {r["row_seq"]: r for r in rows}
    for p in out:
        r = by_seq[p["row_seq"]]
        if r["kind"] == "case_short" and p["target_case_id"] and p["rung"] != "name_group":
            toks = _tokens(_short_name(r))
            # 0.7.1: a full citation that only resolved through a name release (lead party, slip/swap, parallel list) counts under its OLD
            # identity for a short form with no pinpoint or supra marker, so a bare word (caption party, "Systems", "Rail") is not
            # linked just because the release made two full citations agree; with a marker it counts as the library decision.
            marked = bool(_PINPOINT_MARK.search(r.get("citation_text") or ""))
            others = {(f["authority"] if marked else f["legacy_authority"]) for f in full
                      if toks and toks <= f["tokens"] and (f["authority"] if marked else f["legacy_authority"]) != p["target_case_id"]
                      and (f["part"]["target_case_id"] != p["target_case_id"] or (not marked and f["legacy_authority"] != f["authority"]))}
            p["competing"] = len(others)
            if others and SHORT_FORM_RULE and _short_form_first_and_only(r, p, toks, full, lib):
                others = set()          # 0.7.0: the candidate is the first fitting citation and the only one before this short form
                p["name_check"] = p.get("name_check") or "first_only"
            if others:
                p.update(candidate_case_id=p["target_case_id"], target_case_id=None, rung=None, reason="short_form_competing_names")
    vav = lib.get("vavilov_id")
    for p in out:
        r = by_seq[p["row_seq"]]
        if r["kind"] != "case_short":
            continue
        ok, date_refused = _vavilov_short_form(r, p, _tokens(_short_name(r)), vav, source_case_id, source_title, source_date, lib)
        if date_refused:
            p["vavilov_date_refused"] = True
        if ok:
            p.update(was_reason=p["reason"], target_case_id=vav, rung="short_anchor", reason=None, name_check="vavilov_scc", competing=0)
    if CHAIN_RELEASE and lib.get("para_max"):
        _chain_release(out, by_seq, full, lib, source_date)
    for p in out:
        if p["target_case_id"] is None and p["reason"] in ("not_in_library", "pre2001_not_held", "other_court_neutral", "other_reporter"):
            r = by_seq[p["row_seq"]]
            label = gap_label(p["reason"], r["kind"], r.get("citation_text") or "", _ids(r))
            if label:
                p["reason"] = label
    out.sort(key=lambda x: (x["row_seq"], x["part_seq"]))
    return out


def _rung(method: str | None, key: str | None) -> str:
    if method == "anchor":
        return "short_anchor"
    if method == "name_year":
        return "name_year"
    if method == "docket":
        return "docket"
    return "neutral" if key and re.match(r"^\d{4} (FC|FCA|SCC) \d+$", key) else "reporter"


def _prints_own_key(r: dict, target: dict) -> bool:
    text = f"{r.get('citation_text') or ''} {r.get('normalized') or ''}"
    return bool(target.get("citation") and target["citation"] in text)


VAVILOV_KEY = "2019 SCC 65"   # 0.10.0 (Daniel, 2026-12-14): a short form that is just "Vavilov" means this decision
_VAVILOV_HELD = ("short_form_competing_names", "short_form_no_anchor", "short_form_ambiguous", "no_key_name_only")
_STAGE_WORDS = re.compile(r"\b(FCA|FC|CAF|CF|Federal Court(?: of Appeal)?|Court of Appeal|Cour f\u00e9d\u00e9rale(?: d.appel)?|2017 FCA 132)\b")


def _sentence_around(context: str | None, pos: int | None) -> str:
    """The sentence holding position pos in a text window (a window with no position is taken whole)."""
    if not context:
        return ""
    if pos is None or not 0 <= pos <= len(context):
        return context
    start = max(context.rfind(". ", 0, pos), context.rfind("\n", 0, pos)) + 1
    ends = [i for i in (context.find(". ", pos), context.find("\n", pos)) if i >= 0]
    return context[start:(min(ends) + 1 if ends else len(context))]


def _vavilov_short_form(r: dict, p: dict, toks: set, vavilov_id: int | None, source_case_id: int, source_title: str | None,
                        source_date: str | None, lib: dict) -> tuple[bool, str | None]:
    """0.10.0: a short form that is only the word Vavilov, held without a link, goes to the Supreme Court decision (2019 SCC 65)
    unless the printed words or the sentence around them say otherwise (name the Federal Court, the Court of Appeal or 2017 FCA 132),
    and only when the citing decision is dated on or after the SCC decision (a missing date refuses). Returns (link it, refused by the date guard)."""
    if vavilov_id is None or toks != {"vavilov"} or p["target_case_id"] is not None or source_case_id == vavilov_id:
        return False, False
    if p["reason"] not in _VAVILOV_HELD:
        return False, False
    if source_title and toks <= _tokens(source_title):
        return False, False                           # Vavilov is a party of the citing case
    if _STAGE_WORDS.search(r.get("citation_text") or "") or _STAGE_WORDS.search(_sentence_around(r.get("context"), r.get("context_pos"))):
        return False, False                           # the text specifies another stage
    scc_date = (lib["info"].get(vavilov_id) or {}).get("date")
    if not source_date or not scc_date or str(scc_date) > str(source_date):
        return False, True                            # the citing decision is older than 2019 SCC 65: it cannot mean it
    return True, False


# 0.11.0 (Daniel, 2026-12-15): a held short form whose competing full citations are ONE case at different court levels (same title, FC then
# FCA then SCC, decided in that order) is released by evidence in the text, never by court level or by order of citation:
#   chain_pin     the short form prints paragraph numbers that exist in only one of the decisions ("Mason, above at para 117": the Federal
#                 Court decision has 71 paragraphs, the Supreme Court decision 189);
#   chain_follow  the same decision has three or more such pinned short forms, all proving the same decision, so its other held short forms
#                 for this pair take it.
# Offline blind read 2026-12-15 (one reader, 142 fresh mentions in 111 decisions): chain_pin 27 right of 27 decided, chain_follow with three
# or more proofs 11 of 11 (with fewer proofs 9 of 12, so the floor is three). Rules tested and refused: SCC for any same-case pair 84% right,
# nearest earlier full citation 34% right, first full citation 76% right. A short form that names a party, not the case, is not released
# by a rule that never reads it: only the proof rows and decisions with three proofs release others.
CHAIN_RELEASE = True
FOLLOW_MIN_PROOFS = 3
_COURT_RANK = {"FC": 0, "FCA": 1, "SCC": 2}


def _chain_members(p: dict, toks: set, full: list[dict], lib: dict, source_date: str | None) -> frozenset | None:
    """The library decisions one held short form could mean when they are one case at different court levels, else None."""
    info = lib["info"]
    members = {p.get("candidate_case_id")} | {f["part"]["target_case_id"] for f in full if toks and toks <= f["tokens"] and f["part"]["target_case_id"]}
    if len(members) < 2 or not all(isinstance(m, int) and m in info for m in members):
        return None
    titles = {frozenset(_tokens(info[m].get("title") or "")) for m in members}
    courts = [info[m].get("court") for m in members]
    if len(titles) != 1 or not next(iter(titles)) or len(set(courts)) != len(courts) or any(c not in _COURT_RANK for c in courts):
        return None
    ordered = sorted(members, key=lambda m: _COURT_RANK[info[m]["court"]])
    dates = [info[m].get("date") for m in ordered]
    if any(d is None for d in dates) or dates != sorted(dates):
        return None                                   # not an appeal chain (a repeat case of the same title)
    if not source_date or str(source_date) < str(dates[-1]):
        return None                                   # the citing decision is older than the last of them
    return frozenset(members)


def _pin_answer(text_: str | None, members: frozenset, para_max: dict) -> int | None:
    """The one member whose stored decision has every paragraph number the short form prints, else None."""
    nums = [v for pin in parse_all_pinpoints(text_ or "") if pin.kind == "paragraph" for v in pin.values]
    if not nums or any(not para_max.get(m) for m in members):
        return None
    fits = [m for m in members if max(nums) <= para_max[m]]
    return fits[0] if len(fits) == 1 else None


# 0.11.1 (Reviewer, 2026-12-15): the chain rules also read the dotted court forms of older decisions ("(C.A.)", "(F.C.A.)", "(F.C.)",
# "(T.D.)", "Trial Division"), which the Vavilov rule's word list never needed. Kept apart so the Vavilov rule is unchanged.
_CHAIN_STAGE_WORDS = re.compile(_STAGE_WORDS.pattern + r"|\b(?:F\.C\.A\.|F\.C\.|C\.A\.F\.|C\.F\.|C\.A\.|T\.D\.)|\bTrial Division\b|\bCA\b")


_OTHER_NEUTRAL_CITE = re.compile(r"\b\d{4}\s+(?:FCA?|SCC|CAF|CF)\s+\d+\b")
ATTACHED_CHARS = 40


def _blank(text: str) -> str:
    """Another case's neutral citation ("Galindo Camayo, 2022 FCA 50") is not this case's stage: blank it, keeping every position."""
    return _OTHER_NEUTRAL_CITE.sub(lambda m: " " * len(m.group(0)), text)


def _names_stage(r: dict) -> bool:
    """The printed words or the sentence around a short form name a court stage (the short form itself is then left held)."""
    sentence = _sentence_around(r.get("context"), r.get("context_pos"))
    return bool(_CHAIN_STAGE_WORDS.search(_blank(r.get("citation_text") or "")) or _CHAIN_STAGE_WORDS.search(_blank(sentence)))


def _stage_attached(r: dict) -> bool:
    """A court stage printed in the short form or within ATTACHED_CHARS of it ("Janssen-Ortho (C.A.)", "the Court of Appeal in Nelson"):
    the author is telling the two levels apart. A stage word elsewhere in the sentence ("neither the ID nor the Federal Court had the
    benefit of ... Mason") is about the citing case, so it does not switch follow-through off (0.11.2)."""
    text = r.get("citation_text") or ""
    if _CHAIN_STAGE_WORDS.search(_blank(text)):
        return True
    ctx, pos = r.get("context"), r.get("context_pos")
    if not ctx or pos is None:
        return False
    ctx = _blank(ctx)
    return bool(_CHAIN_STAGE_WORDS.search(ctx[max(0, pos - ATTACHED_CHARS):pos + len(text) + ATTACHED_CHARS]))


def _chain_release(out: list[dict], by_seq: dict, full: list[dict], lib: dict, source_date: str | None) -> None:
    para_max = lib["para_max"]
    held: list[tuple[dict, dict, frozenset]] = []
    groups: dict[frozenset, frozenset] = {}                 # members -> the words of their one shared title
    for p in out:
        if p["reason"] != "short_form_competing_names":
            continue
        r = by_seq[p["row_seq"]]
        if r["kind"] != "case_short":
            continue
        members = _chain_members(p, _tokens(_short_name(r)), full, lib, source_date)
        if members is None:
            continue
        held.append((p, r, members))
        groups[members] = frozenset(_tokens((lib["info"][next(iter(members))].get("title")) or ""))
    if not held:
        return
    # 0.11.1: follow-through is off for a pair when ANY short form of its name in this decision names a court stage (held or linked):
    # the author is then telling the two levels apart ("Janssen-Ortho (C.A.)") and a pinned level must not be carried to the others.
    tainted: set[frozenset] = set()
    for r in by_seq.values():
        if r["kind"] == "case_short" and _stage_attached(r):
            toks = _tokens(_short_name(r))
            tainted.update(m for m, tt in groups.items() if toks and toks <= tt)
    proofs: dict[frozenset, set] = {}                       # every pinned level in the decision, stage words or not
    count: Counter = Counter()
    answers: list[tuple[dict, frozenset, int | None, bool]] = []
    for p, r, members in held:
        ans = _pin_answer(r.get("citation_text"), members, para_max)
        staged = _names_stage(r)
        answers.append((p, members, ans, staged))
        if ans is not None:
            proofs.setdefault(members, set()).add(ans)
            if not staged:
                count[members] += 1
    for p, members, ans, staged in answers:
        if staged:
            continue                                         # the text names the stage itself: left held
        check = "chain_pin" if ans is not None else None
        if (ans is None and members not in tainted and count[members] >= FOLLOW_MIN_PROOFS and len(proofs[members]) == 1):
            ans, check = next(iter(proofs[members])), "chain_follow"
        if ans is not None:
            p.update(was_reason=p["reason"], target_case_id=ans, rung="short_anchor", reason=None, name_check=check, competing=0)


def _short_form_first_and_only(r: dict, p: dict, toks: set, full: list[dict], lib: dict) -> bool:
    if not toks or not _PINPOINT_MARK.search(r.get("citation_text") or ""):
        return False
    target = p["target_case_id"]
    fits = sorted((f for f in full if toks <= f["tokens"]), key=lambda f: f["row_seq"])
    if not fits or fits[0]["part"]["target_case_id"] != target:
        return False
    earlier = {f["part"]["target_case_id"] or f["authority"] for f in fits if f["row_seq"] < r["row_seq"]}
    if earlier != {target}:
        return False
    title = (lib["info"].get(target) or {}).get("title") or ""
    if lib["title_family"].get(frozenset(_tokens(title)), 0) != 1:
        return False
    return min(lib["word_freq"].get(w, 0) for w in toks) <= RARE_WORD_MAX


def _full(r: dict, part: dict) -> dict:
    name = r.get("case_name") or r.get("normalized") or r.get("citation_text") or ""
    auth = part["target_case_id"] or part["matched_key"] or " ".join(sorted(_tokens(name)))
    legacy = auth
    if part.get("name_check") in ("differs_released", "parallel_form"):
        legacy = part["matched_key"] or " ".join(sorted(_tokens(name)))
    return {"row_seq": r["row_seq"], "tokens": _tokens(name), "part": part, "authority": auth, "legacy_authority": legacy}
