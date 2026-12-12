"""Short-name table learned from the library itself (offline, pure).

``defined`` rows print how the decision introduces a law ("... of the Citizenship Act (CA)") and carry the Justice id.
A printed name is kept as an alias only when it was seen 20 or more times and 98% or more of those times meant one
law, and it is not a generic word ("Act", "Regulations", "Code"...). Used for rows that print a name no earlier rule
could match, only when the cited section then links exactly to that law.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

ALIAS_VERSION = "0.1.0"

GENERIC = {"Act", "Regulations", "Rules", "Code", "Loi", "Règlement", "Règles", "Convention", "Charter", "Charte",
           "Constitution", "Regulation", "Statute", "Guidelines", "Policy", "Agreement", "Tariff", "Order", "Plan",
           "Board", "Court", "Minister", "Tribunal"}

_TAIL = re.compile(
    r"(?:\bof|\bunder|\bde|\bdu|\bin|\bto)\s+(?:the |la |l['’])?((?:[A-Z][\w.&'’\-]*)(?:\s+(?:[A-Z(][\w.&'’\-),]*|of|and|for|the|on|de|des|la|et|sur|les))*)\s*$")


def alias_of(words: str | None) -> str | None:
    """The law name printed at the end of a reference ("s. 34 of the Citizenship Act" -> "Citizenship Act")."""
    t = (words or "").replace("\n", " ")
    m = _TAIL.search(t)
    if m:
        return m.group(1).strip()
    if not re.search(r"\d", t):
        return t.strip() or None
    return None


def learn(rows, min_uses: int = 20, min_share: float = 0.98) -> dict[str, tuple[str, int]]:
    """alias -> (law id, uses) from ``defined`` rows."""
    amap: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r.get("result") == "defined" and r.get("law_id"):
            a = alias_of(r.get("text"))
            if a:
                amap[a][r["law_id"]] += 1
    out = {}
    for a, c in amap.items():
        if a in GENERIC or re.fullmatch(r"(the )?(Act|Regulations|Rules|Code)", a):
            continue
        law, n = c.most_common(1)[0]
        if sum(c.values()) >= min_uses and n / sum(c.values()) >= min_share:
            out[a] = (law, n)
    return out


def learn_key_to_id(rows, min_uses: int = 50, min_share: float = 0.95) -> dict[str, str]:
    """instrument_key -> law id, for rows that carry a key but no id (the missing law-code table)."""
    k2: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r.get("law_id") and r.get("instrument_key"):
            k2[r["instrument_key"]][r["law_id"]] += 1
    return {k: c.most_common(1)[0][0] for k, c in k2.items()
            if sum(c.values()) >= min_uses and c.most_common(1)[0][1] / sum(c.values()) >= min_share}


_GENERIC_PREFIX = re.compile(r"^(the\s+)?(old|former|new|previous|prior|current|repealed|amended|earlier|present|predecessor)\b|\bact of \d{4}\b", re.I)


def provincial_names(rows) -> set[str]:
    """Names printed on rows the extraction marked as a non-federal (provincial) law: the same short name can mean a provincial Act."""
    out = set()
    for r in rows:
        if r.get("result") == "not_federal" or r.get("law_note") == "not_federal":
            a = alias_of(r.get("text"))
            if a:
                out.add(a)
    return out


def is_acronym(name: str) -> bool:
    """CHRA, ATIA, CRB Act: an acronym (with or without a trailing "Act"), not an ordinary words name like "Access Act"."""
    core = re.sub(r"\s+Act$", "", name.strip())
    return len(core) >= 2 and core.isupper() and core.isalpha()


def learn_strict(rows, titles: dict | None = None, min_uses: int = 50) -> dict[str, tuple[str, int]]:
    """Round 2 of the short-name table. After the round 1 blind read (homonyms with provincial Acts, generic names such as
    "Old Act", replaced Acts such as PSEA): the name must have meant ONE law every time (100%, not 98%), 50 or more uses
    (not 20), must not be a generic "old/former/new" name or "Act of <year>", must not be printed on a non-federal row
    anywhere in the library, and must not belong to a law whose title is shared by another stored law (an Act and the Act
    that replaced it, e.g. P-33 and P-33.01). ``titles``: law id -> title (Justice index)."""
    base = learn(rows, min_uses=min_uses, min_share=1.0)
    prov = provincial_names(rows)
    shared = set()
    if titles:
        seen = {}
        for law_id, t in titles.items():
            if t:
                seen.setdefault(t, []).append(law_id)
        shared = {i for ids in seen.values() if len(ids) > 1 for i in ids}
    return {a: v for a, v in base.items() if a not in prov and not _GENERIC_PREFIX.search(a) and v[0] not in shared}
