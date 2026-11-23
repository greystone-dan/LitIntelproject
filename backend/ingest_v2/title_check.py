"""Compare a case name the citation reader extracted with the library's own title for the same decision.

Pure functions. The title is a check only: a matching name may stay "sure", a mismatch is held. It is never copied into a row.
The lookup (citation -> title) comes from a read-only export that stays out of the repository.
"""

from __future__ import annotations

import re
import unicodedata

_COURT = {"FCT": "FC", "CF": "FC", "FC": "FC", "FCA": "FCA", "CAF": "FCA", "SCC": "SCC", "CSC": "SCC"}
_NEUTRAL_RE = re.compile(r"\b(\d{4})\s+(FCT|CF|FCA|CAF|FC|SCC|CSC)\s+(\d+)\b")
_REPORT_RE = re.compile(r"\[(\d{4})\]\s*(\d+)\s*(S\.?C\.?R\.?|R\.?C\.?S\.?)\s*(\d+)\b", re.IGNORECASE)
_REPORT_NOVOL_RE = re.compile(r"\[(\d{4})\]\s*(S\.?C\.?R\.?|R\.?C\.?S\.?)\s*(\d+)\b", re.IGNORECASE)
_STOP = {"the", "of", "and", "et", "le", "la", "les", "de", "du", "des", "inc", "ltd", "ltee", "corp", "limited", "llp", "ulc", "lp", "al", "re", "ex", "rel", "in", "on", "for", "v"}
# Words that carry no information about WHICH case it is (the Crown and its departments are in most titles in this library).
_GENERIC = {
    "canada", "minister", "ministre", "citizenship", "immigration", "attorney", "general", "public", "safety", "emergency", "preparedness",
    "national", "revenue", "mci", "ag", "agency", "border", "services", "service", "correctional", "queen", "king", "crown", "r", "regina",
    "citoyennete", "procureur", "ministry", "department", "refugee", "protection", "board", "her", "his", "majesty", "mcpi", "mps",
}
_ABBREV = {"co": "company", "assn": "association", "assoc": "association", "cie": "company", "bros": "brothers", "st": "saint", "ste": "sainte", "intl": "international"}


def citation_keys(text: str) -> list[str]:
    """Lookup keys found in a citation string: neutral ("2019 FC 1") and Supreme Court report ("1953-1-scr-31")."""
    keys = []
    for m in _NEUTRAL_RE.finditer(text or ""):
        keys.append(f"{m.group(1)} {_COURT[m.group(2)]} {int(m.group(3))}")
    for m in _REPORT_RE.finditer(text or ""):
        keys.append(f"[{m.group(1)}] {int(m.group(2))} SCR {int(m.group(4))}")
    for m in _REPORT_NOVOL_RE.finditer(text or ""):
        keys.append(f"[{m.group(1)}] SCR {int(m.group(3))}")
    return list(dict.fromkeys(keys))


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"\b(?:v|vs|c)\.?\s", " v ", " " + s + " ")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _tokens(name: str) -> set[str]:
    """Distinctive words of a name: no stop words, no Crown/department words, abbreviations spelled out."""
    out = set()
    for t in _plain(name).split():
        t = _ABBREV.get(t, t)
        if t in _STOP or t in _GENERIC or len(t) < 2 or t.isdigit():
            continue
        out.add(t)
    return out


def _ordered_tokens(name: str) -> list[str]:
    out = []
    for t in _plain(name).split():
        t = _ABBREV.get(t, t)
        if t in _STOP or t in _GENERIC or len(t) < 2 or t.isdigit():
            continue
        out.append(t)
    return out


def _extra_leading_words(extracted: str, title: str) -> bool:
    """The extracted first party starts with words the library title's first party does not have ("Malenfant Royal Bank of Canada v ...",
    library "Royal Bank of Canada v ..."): a neighbouring word was taken into the name."""
    pe, pt = _plain(extracted), _plain(title)
    if " v " not in pe or " v " not in pt:
        return False
    left_t = set(_ordered_tokens(pt.split(" v ", 1)[0]))
    left_e = _ordered_tokens(pe.split(" v ", 1)[0])
    if not left_t or not left_e:
        return False
    for i, tok in enumerate(left_e):
        if tok in left_t:
            return i > 0
    return False


def compare_name(extracted: str, title: str, text_before: str = "") -> str:
    """Compare the extracted name with the library title for the same citation.

    match   every distinctive word of the title is in the extracted name (extra words are fine: the library shortens titles)
    shorter the extracted name is a part of the title and the missing words are not in the text just before it: the decision
            prints a shorter name ("Zepeda" for "Flores Zepeda"); the extracted words are what the decision prints
    cut     a word of the title sits right before the extracted name in the text: the name was cut at the front
    differs the extracted name has a word the title lacks and the title has a word the extracted name lacks (a misspelling,
            another party, or another case under the same citation)
    """
    t, e = _tokens(title), _tokens(extracted)
    if not t or t <= e:
        return "cut" if _extra_leading_words(extracted, title) else "match"
    missing = t - e
    before = set(_plain(text_before).replace("-", " ").split()) | {w for w in re.split(r"\W+", _plain(text_before)) if w}
    if missing & before:
        return "cut"
    if e - t:
        return "differs"
    return "shorter"


def shares_distinctive_word(extracted: str, title: str) -> bool:
    """True when the name and the title have at least one distinctive word in common. Initials ("E.L.D.") are not words: a name made of
    them cannot confirm a link."""
    return bool(_tokens(extracted) & _tokens(title))


def names_match(extracted: str, title: str) -> bool:
    return compare_name(extracted, title) == "match"


def load_titles(csv_path) -> dict[str, list[str]]:
    """Read the read-only export (columns citation, secondary_citation, title) into {citation key: [titles]}. The file stays out of git."""
    import csv

    csv.field_size_limit(10**9)
    out: dict[str, list[str]] = {}
    with open(csv_path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            title = (row.get("title") or "").strip()
            if not title:
                continue
            for field in ("citation", "secondary_citation"):
                for key in citation_keys(row.get(field) or ""):
                    if title not in out.setdefault(key, []):
                        out[key].append(title)
    return out


def load_links(csv_path) -> dict[str, list[str]]:
    """Read the same export (columns id, citation, secondary_citation) into {citation key: [library decision ids]}. The file stays out of git."""
    import csv

    csv.field_size_limit(10**9)
    out: dict[str, list[str]] = {}
    with open(csv_path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            did = (row.get("id") or "").strip()
            if not did:
                continue
            for field in ("citation", "secondary_citation"):
                for key in citation_keys(row.get(field) or ""):
                    if did not in out.setdefault(key, []):
                        out[key].append(did)
    return out


def check_row(case_name: str, citations_text: str, titles, text_before: str = ""):
    """None when the citation is not in the library (the other rules decide); otherwise 'match', 'shorter', 'cut' or 'differs'."""
    for key in citation_keys(citations_text):
        found = titles.get(key)
        if found:
            results = [compare_name(case_name, t, text_before) for t in found]
            for best in ("match", "shorter"):
                if best in results:
                    return best
            return results[0]
    return None
