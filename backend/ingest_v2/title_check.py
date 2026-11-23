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


def _damerau(a: str, b: str) -> int:
    """Edit distance counting one swap of two neighbouring letters as one edit; 9 when the lengths are far apart."""
    if abs(len(a) - len(b)) > 2:
        return 9
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def _near_word(w: str, words: set[str]) -> bool:
    """A word matches exactly, or, when both it and the title word have 5 letters or more, within one letter (two when it has 9 or more); a plural "s" is allowed. Short words must match
    exactly: "Li"~"Lu", "Wang"~"Yang", "Kaur"~"Kaul" are different people."""
    if w in words:
        return True
    if len(w) < 5:
        return False
    limit = 1 if len(w) <= 8 else 2
    return any(w == u + "s" or u == w + "s" or (len(u) >= 5 and _damerau(w, u) <= limit) for u in words)  # both words 5 letters or more: "Singh"~"Sing" is not a slip


def _party_words(title: str) -> set[str]:
    """Distinctive words of the title outside brackets: the Crown side ("(Minister of Human Resources Development)") is not used to excuse a slip."""
    return _tokens(re.sub(r"\([^)]*\)", " ", title))


def near_name(extracted: str, title: str) -> bool:
    """True when the name is the title's name with spelling slips: every distinctive word of the name is a word of the title, or, for words of
    5 letters or more, within one letter of a word of the title outside brackets (two letters for words of 9 or more), and a name of two or
    more words has at least one word spelled exactly. Words of 4 letters or fewer must match exactly."""
    e, t = _tokens(extracted), _tokens(title)
    if not e or not t:
        return False
    parties = _party_words(title)
    for w in e:
        if w in t:
            continue
        if not _near_word(w, parties):
            return False
    return len(e) == 1 or bool(e & t)


_NEIGHBOUR_KEY_RE = re.compile(r"^(\d{4}) (FC|FCA|SCC) (\d+)$")


def _neighbour_numbers(n: int) -> set[int]:
    """Numbers a slip of the pen or a mis-keyed digit could turn n into: one digit changed, two neighbouring digits swapped, or n within 5."""
    s = str(n)
    out = {n + d for d in range(-5, 6)}
    for i in range(len(s)):
        out |= {int(s[:i] + c + s[i + 1 :]) for c in "0123456789"}
    for i in range(len(s) - 1):
        out.add(int(s[:i] + s[i + 1] + s[i] + s[i + 2 :]))
    out.discard(n)
    return {o for o in out if o > 0}


def neighbour_would_pass(name: str, key: str, titles) -> bool:
    """True when another decision whose number is a likely slip for this key has a title the name would pass against (exactly or with spelling
    slips). Then a mis-typed number could pass the name check too, so a link that rests on spelling slips is not offered."""
    m = _NEIGHBOUR_KEY_RE.match(key)
    if not m:
        return False  # report keys: no neighbour test, the caller does not use the near rule for them
    year, court, n = m.group(1), m.group(2), int(m.group(3))
    for o in _neighbour_numbers(n):
        for t in titles.get(f"{year} {court} {o}", ()):
            if (compare_name(name, t) in ("match", "shorter", "cut") and shares_distinctive_word(name, t)) or near_name(name, t):
                return True
    return False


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
