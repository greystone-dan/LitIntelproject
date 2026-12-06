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

import re
from typing import Iterable

from backend.citation_refine.models import RefinedCitation
from backend.citation_refine.resolution import build_case_index, resolve_case_rows
from backend.ingest_v2.title_check import _tokens, compare_name

RESOLVER_VERSION = "0.4.0"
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
    "self_reference",           # points at the decision being read
    "no_citation",              # nothing resolvable in the row
)
KIND_RESOLVED = ("case", "case_short", "case_name", "neutral")


_GENERIC_WORDS = frozenset(
    "v c and et of the de du des la le les canada canadian minister citizenship immigration attorney general ministre "
    "procureur ltd ltee inc corp company co limited limitee queen her his majesty crown commission board bd comm".split()
)


def _norm_words(s: str) -> list[str]:
    import unicodedata

    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower().replace("&", " and ")
    return re.findall(r"[a-z0-9]+", s)


def _edit_le(a: str, b: str, k: int) -> bool:
    if abs(len(a) - len(b)) > k:
        return False
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] <= k


def _word_fits(w: str, others: list[str]) -> bool:
    """One word of one name against the words of the other: same word, one-or-two-letter slip, library abbreviation
    (prefix, or letters in order from the same first letter: Comm./Commission, Ins./Insurance) or an apostrophe-split part."""
    for o in others:
        if w == o:
            return True
        k = 1 if min(len(w), len(o)) >= 5 else 0
        if min(len(w), len(o)) >= 9:
            k = 2
        if k and _edit_le(w, o, k):
            return True
        a, b = (w, o) if len(w) <= len(o) else (o, w)
        if len(a) >= 2 and b.startswith(a):
            return True
        if len(a) >= 3 and a[0] == b[0] and _subseq(a, b):
            return True
    return False


def _subseq(a: str, b: str) -> bool:
    it = iter(b)
    return all(c in it for c in a)


def _key_exact_fit(name: str, title: str) -> bool:
    """Fix 3 relaxed (Daniel, 2026-12-05, fix round): used ONLY where the printed key matched the library decision exactly and
    the strict name check said "differs". Fits when the names share a distinctive word after spelling, accent, abbreviation
    and French "c." allowances, and at least half of the distinctive words of the shorter name are matched. Names with no
    distinctive word in common stay held: those are the real wrong-key cases (a key that belongs to another case)."""
    a, b = _norm_words(name), _norm_words(title)
    da = [w for w in a if w not in _GENERIC_WORDS and len(w) > 1 and not w.isdigit()]
    db = [w for w in b if w not in _GENERIC_WORDS and len(w) > 1 and not w.isdigit()]
    if not da or not db:
        return False
    short, long_ = (da, db) if len(da) <= len(db) else (db, da)
    hits = sum(1 for w in short if _word_fits(w, long_))
    return hits >= 1 and hits * 2 >= len(short)


def build_library(rows: Iterable[dict]) -> dict:
    """rows: dicts with id, court, citation, secondary_citation, title, date (iso text or date), docket_number."""
    recs, info = [], {}
    for r in rows:
        if r.get("court") not in SCOPE:
            continue
        i = int(r["id"])
        d = r.get("date")
        d = d.isoformat() if hasattr(d, "isoformat") else (d or None)
        info[i] = {**r, "date": d}
        recs.append((i, r.get("citation"), r.get("secondary_citation"), r.get("title"), int(d[:4]) if d and d[:4].isdigit() else None, r.get("docket_number")))
    by_cy: dict = {}
    for i, rec in info.items():
        y = int(rec["date"][:4]) if rec.get("date") and rec["date"][:4].isdigit() else None
        if y and rec.get("title"):
            by_cy.setdefault((rec["court"], y), []).append((i, _party_words(rec["title"])))
    max_no: dict = {}
    for rec in info.values():
        m = re.match(r"^(\d{4}) (FC|FCT|FCA|SCC) (\d+)$", rec.get("citation") or "")
        if m:
            k = (_COURT[m.group(2)], int(m.group(1)))
            max_no[k] = max(max_no.get(k, 0), int(m.group(3)))
    return {"index": build_case_index(recs), "info": info, "by_court_year": by_cy, "max_no": max_no}


def _party_words(name: str) -> tuple:
    """Distinctive words of the first and the later parties of a case name, exact words after accent and case folding."""
    parts = _PARTY_SPLIT.split(name or "", maxsplit=1)
    f = frozenset(w for w in _norm_words(parts[0]) if w not in _GENERIC_WORDS and len(w) > 1 and not w.isdigit())
    s = frozenset(w for w in _norm_words(parts[1] if len(parts) > 1 else "") if w not in _GENERIC_WORDS and len(w) > 1 and not w.isdigit())
    return f, s


_CANLII_COURT = re.compile(r"\b((?:19|20)\d\d)\s+CanLII\s*\d+\s*\(\s*(FCA|FCT|FCTD|FC|SCC|CSC|CAF|CF)\s*\)", re.IGNORECASE)
_FCJ_YEAR = re.compile(r"\[?((?:19|20)\d\d)\]?\s*(?:\d+\s*)?F\.?C\.?J\.?\s*(?:No|n)", re.IGNORECASE)
_FCR_YEAR = re.compile(r"\[((?:19|20)\d\d)\]\s*\d*\s*F\.?C\.?R?\.?\s*\d+|\(((?:19|20)\d\d)\),?\s*\d+\s*(?:F\.?T\.?R|N\.?R)\.?", re.IGNORECASE)
_COURT_WORD = {"FCA": ("FCA",), "CAF": ("FCA",), "FC": ("FC",), "CF": ("FC",), "FCT": ("FC",), "FCTD": ("FC",), "SCC": ("SCC",), "CSC": ("SCC",)}


def _name_before_cite(r: dict) -> str:
    name = r.get("case_name") or ""
    if not name:
        name = re.split(r",?\s*(?:\(?(?:19|20)\d\d\)?|\[)", r.get("citation_text") or "")[0]
    name = re.sub(r"^\W*[A-ZÉ][\w'’-]+(?:\s+(?:C\.?J\.?|J\.?A?\.?))?,?\s+in\s+(?=\S+.*\s(?:v\.?|c\.)\s)", "", name.strip())   # "Fauteux in Duke v. The Queen"
    return name.strip()


def _year_off(r: dict, lib: dict, courts: tuple, y: int, n: int, citing_year: int | None) -> tuple[int | None, str | None]:
    f, s = _party_words(_name_before_cite(r))
    if not f:
        return None, None
    for yy in (y + 1, y - 1):
        if citing_year and yy > citing_year:
            continue
        key = f"{yy} {courts[0]} {n}"
        for i, (tf, ts) in lib["by_court_year"].get((courts[0], yy), []):
            rec = lib["info"][i]
            if (rec.get("citation") or "") == key and tf == f and (bool(s) == bool(ts)) and (s <= ts or ts <= s):
                return i, "key_typo"
    return None, None


def _fallback_target(r: dict, lib: dict, citing_year: int | None) -> tuple[int | None, str | None]:
    """A cite that the key cannot resolve (CanLII id, FCJ number, FCR/FTR/NR page, or a key mistyped in the decision) is an
    alternate form of a decision the library may hold under its neutral citation. Link it by name, court and year when exactly
    one library decision fits the name exactly (distinctive words of the first party equal, later parties contained).
    Returns (target, how)."""
    text = f"{r.get('citation_text') or ''} {r.get('normalized') or ''}"
    courts: tuple = ()
    years: list[int] = []
    how = None
    m = _CANLII_COURT.search(text)
    if m:
        courts, years, how = _COURT_WORD[m.group(2).upper()], [int(m.group(1)), int(m.group(1)) - 1, int(m.group(1)) - 2, int(m.group(1)) - 3], "canlii"   # CanLII adds decisions later; nearest year first
    else:
        m = _FCJ_YEAR.search(text)
        if m:
            courts, years, how = ("FC", "FCA"), [int(m.group(1))], "fcj"   # the journal number is issued in the year of the decision
        else:
            m = _FCR_YEAR.search(text)
            if m:
                y = int(m.group(1) or m.group(2))
                courts, years, how = ("FC", "FCA"), [y, y - 1], "fcr"
            else:
                m = re.search(r"\b((?:19|20)\d\d) (FCA|FC|FCT|SCC) (\d+)\b", " ".join(_ids(r)))
                if m:                      # a neutral key the library does not hold: a typo in the decision
                    c = _COURT_WORD[m.group(2).upper()]
                    y, n = int(m.group(1)), int(m.group(3))
                    top = lib.get("max_no", {}).get((c[0], y), 0)
                    if top and n > top * 1.25:
                        courts, years, how = c, [y], "key_typo"          # a number the court never reached that year
                    else:
                        # the same number one year off ("2018 SCC 65" for 2019 SCC 65): the key must name that decision
                        return _year_off(r, lib, c, y, n, citing_year)
    if not how:
        return None, None
    f, s = _party_words(_name_before_cite(r))
    if not f and s:
        f, s = s, frozenset()            # "A.G. (Nova Scotia) v. MacIntire": only the second party carries a distinctive word
        tf_second = True
    else:
        tf_second = False
    if not f:
        return None, None
    for y in years:                      # years come nearest first; the first year that holds a fit decides, two fits stop
        if citing_year and y > citing_year:
            continue
        cands = set()
        for c in courts:
            for i, (tf, ts) in lib["by_court_year"].get((c, y), []):
                if tf_second:
                    if ts == f and not tf:
                        cands.add(i)
                elif tf == f and (bool(s) == bool(ts)) and (s <= ts or ts <= s):
                    cands.add(i)
        if cands:
            return (next(iter(cands)), how) if len(cands) == 1 else (None, None)
    return None, None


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
    r"|^\W*(?:(?:at|au)\s+)?(?:paras?\.?|paragraphs?|pp?\.?)\s*[\d,\s–-]+(?:(?:to|and|à|et)\s*[\d,\s–-]+)?\s*(?:of|de|du|in|from)\s+|\bparas?\.?\s*\d.*$|,?\s*\(?\bcited\s+(?:above|supra)\b.*$|,?\s*\(?\bcited\b\s*$|,?\s*\bparagraphs?\s*\d.*$|,?\s*\bpp?\.\s*\d.*$)",
    re.IGNORECASE,
)


_LEAD_WORDS = re.compile(r"^(?:\W*(?:see(?:\s+also)?|also|cf\.?|e\.g\.,?|voir(?:\s+aussi)?|in|per|and|et)\s+)+", re.IGNORECASE)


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


def _short_check(r: dict, target: dict | None, aliases: Iterable = ()) -> str | None:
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
    if any(toks <= a for a in aliases if a):
        return "match"                     # the decision itself defines the short name: ... ("Plavix")
    tw = _norm_words(target["title"])
    if all(_word_fits(w, tw) for w in _norm_words(name) if w not in _GENERIC_WORDS and len(w) > 1) and any(
        w not in _GENERIC_WORDS and len(w) > 1 for w in _norm_words(name)
    ):
        return "match"                     # spelling slip or library abbreviation (Simpson-Sears, Hoffmann-La Roche)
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


def _own_keys(ids: list[str]) -> list[str]:
    return [i for i in ids if _OWN_COURT_KEY.match(i) or re.match(r"^\d{4} \d+ SCR \d+$", i)]


def _part(r: dict, target, rung, reason, key, *, name_check=None, candidate=None, anchor=None, competing=0) -> dict:
    return {"row_seq": r["row_seq"], "part_seq": 0, "target_case_id": target, "rung": rung, "name_check": name_check, "reason": reason,
            "matched_key": key, "anchor_row_seq": anchor, "merged_row": False, "candidate_case_id": candidate, "competing": competing}


def resolve_decision(rows: list[dict], source_case_id: int, lib: dict, source_date: str | None = None) -> list[dict]:
    """One decision's reader rows in (kind, citation_text, normalized, identifiers, case_name, offsets), one part per row out.

    The live resolver decides first; fixes 1 and 3 can only take a link away (they never add one); fix 4 adds a join for rows
    the live resolver could not key."""
    rows = sorted((r for r in rows if r["kind"] in KIND_RESOLVED), key=lambda x: x["row_seq"])
    index, info = lib["index"], lib["info"]
    live = resolve_case_rows([_refined(r) for r in rows], index)
    # resolve_case_rows keeps input order and one result per row
    out: list[dict] = []
    full: list[dict] = []
    for r, res in zip(rows, live):
        ids = _ids(r)
        others = [i for i in ids if i not in set(_own_keys(ids))]
        keys = _own_keys(ids)
        target, status, method, key = res.target_case_id, res.status, res.method, res.matched_key
        part = None
        if target is not None:
            t = info.get(target) or {}
            if target == source_case_id:
                part = _part(r, None, None, "self_reference", key)
            elif method == "name_year" and any(_OTHER_NEUTRAL.match(o) and not _OWN_COURT_KEY.match(o) for o in others):
                part = _part(r, None, None, "other_court_cite_by_name", key, candidate=target)              # fix 1
            elif source_date and t.get("date") and t["date"] > source_date and not (key and _prints_own_key(r, t)):
                part = _part(r, None, None, "target_dated_after_citing", key, candidate=target)             # fix 1
            elif r["kind"] == "case_short":
                al = [a for f in full if f["part"]["target_case_id"] == target for a in f["aliases"]]
                nc = _short_check(r, t, al)                                                                       # fix 3
                if nc == "generic":
                    part = _part(r, None, None, "short_form_generic_name", key)
                elif nc == "differs":
                    part = _part(r, None, None, "name_differs_from_title", key, candidate=target)
                else:
                    part = _part(r, target, _rung(method, key), None, key, name_check=nc)
            else:
                nc = compare_name(r["case_name"], t["title"]) if r.get("case_name") and t.get("title") else None   # fix 3
                if nc == "differs" and method == "identifier" and _key_exact_fit(r["case_name"], t["title"]):
                    nc = "fits_key_exact"                                                                     # fix 3 relaxed
                if nc == "differs":
                    part = _part(r, None, None, "name_differs_from_title", key, candidate=target, name_check=nc)
                else:
                    part = _part(r, target, _rung(method, key), None, key, name_check=nc)
        else:
            reason = {"ambiguous": "ambiguous_key", "conflict": "conflicting_keys"}.get(status)
            if reason is None:
                if keys or others:
                    reason = _classify_unheld(keys, others)
                else:
                    reason = None  # no key at all: joined below (fix 4)
            part = _part(r, None, None, reason, None) if reason else None
            if reason in ("other_court_neutral", "other_reporter", "not_in_library", "pre2001_not_held") and r["kind"] in ("case", "neutral", "case_name"):
                tgt, how = _fallback_target(r, lib, int(source_date[:4]) if source_date else None)
                if tgt and tgt != source_case_id:
                    part = _part(r, tgt, "name_year", None, None, name_check="fallback_" + how)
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
            if not toks and r["kind"] == "case_short":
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
            others = {f["authority"] for f in full if toks and toks <= f["tokens"] and f["authority"] != p["target_case_id"]
                      and f["part"]["target_case_id"] != p["target_case_id"]}
            p["competing"] = len(others)
            # fix 5 narrowed (Daniel, 2026-12-06: short forms link through their long form): the reader's anchor stands unless another
            # full citation of a different case has the short name as its FIRST party (Gadwa v. Kehewin against Joly v. Gadwa,
            # Doré v. Verdun against Doré v. Barreau, Teva v. Janssen against Teva v. Pfizer). A name that sits only inside later
            # parties of the rivals ("Bank" in Toronto Dominion Bank and Amex Bank of Canada) does not compete.
            if others:
                first_rivals = {f["authority"] for f in full if toks <= f["first"] and f["authority"] in others}
                others = first_rivals
            if others:
                # the nearest earlier full citation that fits the short name is the one the writer has in mind: when that is the
                # anchor's own case, the short form links (measured on the sealed competing set; see PR notes)
                before = [f for f in full if toks <= f["tokens"] and f["offset"] <= r.get("offset_start", r["row_seq"])]
                if _HAS_PIN.search(r.get("citation_text") or "") and before and max(before, key=lambda f: f["offset"])["part"]["target_case_id"] == p["target_case_id"]:
                    others = set()
            if others:
                p.update(candidate_case_id=p["target_case_id"], target_case_id=None, rung=None, reason="short_form_competing_names")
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


_HAS_PIN = re.compile(r"\b(?:at|au|aux|paras?|paragraphs?|supra|above|ibid|cited|pp?\.)\b|\d", re.IGNORECASE)   # a real short form carries a pinpoint or supra
_PARTY_SPLIT = re.compile(r"\s+(?:v\.?|c\.|vs\.?)\s+", re.IGNORECASE)


def _first_party(name: str) -> frozenset:
    """Words of the first-named party ("Joly v. Gadwa" -> Joly); a short form normally takes the first party's name.
    "R. v. X" and names with no first-party word fall back to the whole name."""
    first = _PARTY_SPLIT.split(name or "", maxsplit=1)[0]
    toks = _tokens(first)
    if toks:
        return frozenset(toks)
    if re.fullmatch(r"\W*(?:R|Regina|The Queen|Her Majesty|His Majesty|The King|La Reine)\W*", first.strip(), re.IGNORECASE):
        return frozenset(_tokens(name))     # "R. v. Stinchcombe": the Crown is not the name people shorten to
    return frozenset()                      # "Canada (Minister of National Revenue) v. ...": only generic words in the first party


def _full(r: dict, part: dict) -> dict:
    name = r.get("case_name") or r.get("normalized") or r.get("citation_text") or ""
    auth = part["target_case_id"] or part["matched_key"] or " ".join(sorted(_tokens(name)))
    return {"row_seq": r["row_seq"], "offset": r.get("offset_start", r["row_seq"]), "tokens": _tokens(name), "first": _first_party(name), "part": part, "authority": auth,
            "aliases": [_tokens(a) for a in re.findall(r"[\u201c\"]([^\u201d\"]{2,40})[\u201d\"]", r.get("citation_text") or "")]}
