"""Compare a printed case name with the library's own title for the same decision (pure functions, used by citation_resolve.py)."""

from __future__ import annotations

import re
import unicodedata

_STOP = {"the", "of", "and", "et", "le", "la", "les", "de", "du", "des", "inc", "ltd", "ltee", "corp", "limited", "llp", "ulc", "lp", "al", "re", "ex", "rel", "in", "on", "for", "v"}
# Words that carry no information about WHICH case it is (the Crown and its departments are in most titles in this library).
_GENERIC = {
    "canada", "minister", "ministre", "citizenship", "immigration", "attorney", "general", "public", "safety", "emergency", "preparedness",
    "national", "revenue", "mci", "ag", "agency", "border", "services", "service", "correctional", "queen", "king", "crown", "r", "regina",
    "citoyennete", "procureur", "ministry", "department", "refugee", "protection", "board", "her", "his", "majesty", "mcpi", "mps",
}
_ABBREV = {"co": "company", "assn": "association", "assoc": "association", "cie": "company", "bros": "brothers", "st": "saint", "ste": "sainte", "intl": "international"}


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
        return "match"
    missing = t - e
    before = set(_plain(text_before).replace("-", " ").split()) | {w for w in re.split(r"\W+", _plain(text_before)) if w}
    if missing & before:
        return "cut"
    if e - t:
        return "differs"
    return "shorter"
