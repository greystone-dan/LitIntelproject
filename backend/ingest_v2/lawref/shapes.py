"""What each stored law holds: its addresses ("34(1)(f)") and a fingerprint of each provision's first words.

Built by scripts/build_law_shapes.py from the pinned Justice XML; no law text is kept, only addresses and 32-bit hashes. It lets the reader
ask "does this law have a section 97(1)(b)?" and "which provision does this quoted line come from?" without the law text.
"""

from __future__ import annotations

import gzip
import json
import math
import re
from functools import lru_cache
from hashlib import blake2b
from pathlib import Path

from backend.ingest_v2.lawref import text

DATA = Path(__file__).resolve().parents[3] / "data" / "statute_index" / "law_shapes.json.gz"
WORDS_DATA = DATA.with_name("law_words.json.gz")
WORDS = 6


def fingerprint(words: str) -> str | None:
    w = text.words(words[:200])[:WORDS]
    if len(w) < WORDS:
        return None
    return blake2b(" ".join(w).encode(), digest_size=4).hexdigest()


_STOP = {"section", "subsect", "paragra", "article", "regulat", "applica", "applies", "provisi", "purpose", "respect", "pursuan", "include", "referre", "describ", "minister", "ministe", "federal", "canada", "person", "persons", "which", "where", "shall",
         "under", "other", "their", "there", "these", "those", "court", "within", "would", "could", "should", "being", "before", "after", "that", "this", "with", "from", "have", "been", "were", "they", "than", "such", "made", "make", "into", "upon", "does", "when", "what",
         "case", "said", "also", "only", "decisio", "respond", "rule", "rules", "act", "acts", "judge", "justice", "whether", "because", "however", "matter", "accorda", "relatio", "provide", "provide", "require", "relevan", "following", "followi"}
_ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def stems(words: str) -> list[str]:
    """Word stems (first seven letters, no plural s) that can say what a passage is about."""
    out = []
    for w in text.words(words):
        if len(w) >= 4 and w.isalpha():
            w = w.rstrip("s")[:7] if len(w) > 4 else w
            if w not in _STOP:
                out.append(w)
    return out


def code(i: int) -> str:
    return _ALPHA[i >> 12] + _ALPHA[(i >> 6) & 63] + _ALPHA[i & 63]


class Subjects:
    """What each section is about, as a few word stems, and how well a passage fits it."""

    def __init__(self, data: dict):
        n = data.get("n", 1)
        self.weight = {w: math.log(n / k) for w, k in zip(data.get("vocab", ()), data.get("df", ()))}
        self.ids = {w: code(i) for i, w in enumerate(data.get("vocab", ()))}
        self.raw = data.get("laws", {})
        self._laws: dict[str, dict[str, str]] = {}

    def fit(self, law: str, section: str, passage: dict[str, float]) -> float | None:
        """Weight of the passage's stems that are telling stems of the section, 0..1 (1 is about three rare shared words); None: unknown section."""
        if law not in self._laws:
            self._laws[law] = dict(x.split("|", 1) for x in self.raw.get(law, "").split("\n") if x)
        s = self._laws[law].get(section)
        if s is None:
            return None
        have = {s[i:i + 3] for i in range(0, len(s), 3)}
        return min(1.0, sum(v for k, v in passage.items() if k in have) / 20.0)

    def passage(self, words: str) -> dict[str, float]:
        """{coded stem: weight} of a passage of a decision."""
        return {self.ids[w]: self.weight[w] for w in dict.fromkeys(stems(words)) if w in self.ids}


@lru_cache(maxsize=1)
def subjects() -> Subjects:
    if not WORDS_DATA.exists():
        return Subjects({})
    with gzip.open(WORDS_DATA, "rt", encoding="utf-8") as fh:
        return Subjects(json.load(fh))


_PARTS = re.compile(r"\([^()]+\)")


class Shapes:
    def __init__(self, data: dict):
        self.raw: dict[str, str] = data["laws"]
        self._addr: dict[str, frozenset] = {}
        self._top: dict[str, frozenset] = {}
        self._prints: dict[str, list[tuple[str, str]]] = {}
        self._by_print: dict[str, dict[str, list[str]]] = {}

    def has_law(self, law: str) -> bool:
        return law in self.raw

    def _load(self, law: str) -> None:
        addr, prints = [], {}
        for line in self.raw.get(law, "").split("\n"):
            if not line:
                continue
            a, _, h = line.partition("|")
            addr.append(a)
            if h:
                prints.setdefault(h, []).append(a)
        self._addr[law] = frozenset(addr)
        self._top[law] = frozenset(re.split(r"\(", a, maxsplit=1)[0] for a in addr)
        self._by_print[law] = prints

    def addresses(self, law: str) -> frozenset:
        if law not in self._addr:
            self._load(law)
        return self._addr[law]

    def tops(self, law: str) -> frozenset:
        if law not in self._top:
            self._load(law)
        return self._top[law]

    def prints(self, law: str) -> dict[str, list[str]]:
        if law not in self._by_print:
            self._load(law)
        return self._by_print[law]

    def depth(self, law: str, address: str) -> float:
        """How much of an address the law holds: 0 none, 1 all, between = only its first parts ("34(1)(z)" -> 34(1) held = 0.67)."""
        a = self.addresses(law)
        if address in a:
            return 1.0
        low = address.lower()
        if low in a:
            return 1.0
        top = address.split("(", 1)[0]
        if top not in self.tops(law):
            m = re.fullmatch(r"(\d+(?:\.\d+)?)([a-z])", top)
            if m and m.group(1) in self.tops(law):  # "109b" is 109(b)
                return 1.0 if f"{m.group(1)}({m.group(2)})" in a else 0.3
            return 0.0
        parts = _PARTS.findall(address)
        n = len(parts)
        for i in range(n - 1, 0, -1):
            if top + "".join(parts[:i]) in a:
                return (1 + i) / (1 + n)
        return 1 / (1 + n)


@lru_cache(maxsize=1)
def shapes() -> Shapes:
    with gzip.open(DATA, "rt", encoding="utf-8") as fh:
        return Shapes(json.load(fh))
