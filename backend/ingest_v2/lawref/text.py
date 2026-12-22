"""Text helpers of the law reference reader: one-to-one character cleaning (offsets never move) and name keys."""

from __future__ import annotations

import re
import unicodedata

# Every replacement is one character for one character, so an offset in the cleaned text is an offset in the stored text.
_MAP = {
    **{c: " " for c in "\u00a0\u202f\u2009\u2007\u2008\u200a\u2002\u2003\u2004\u2005\u2006\u3000\t\r\x0b\x0c\u200b\ufeff"},
    **{c: "-" for c in "\u00ad\u2010\u2011\u2012\u2013\u2014\u2015\u2212"},
    **{c: "'" for c in "\u2018\u2019\u201b\u02bc\u00b4`"},
    **{c: '"' for c in "\u201c\u201d\u201e\u201f\u00ab\u00bb"},
}
_TABLE = str.maketrans(_MAP)

TOKEN = re.compile(r"[A-Za-z\u00c0-\u00ff0-9]+(?:['&-][A-Za-z\u00c0-\u00ff0-9]+)*")
_SPLIT = re.compile(r"['&-]")


# "British North\n[page 300]\nAmerica Act": a page mark in the middle of a sentence
_PAGE_MARK = re.compile(r"(?<=[A-Za-z,])\n\[(?:page|Page) \d{1,4}\]\n(?=[A-Za-z(])")


def clean(text: str) -> str:
    return _PAGE_MARK.sub(lambda m: " " * len(m.group(0)), (text or "").translate(_TABLE))


def fold(s: str) -> str:
    """Lower case without accents, apostrophes or hyphens: one key for "Trade-marks", "Trade Marks" is made by key()."""
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return s.lower()


def words(s: str) -> list[str]:
    """The words of a law name, folded: "Québec's Trade-marks Act" -> ["quebec", "s", "trade", "marks", "act"]."""
    out: list[str] = []
    for m in TOKEN.finditer(s):
        out.extend(x for x in _SPLIT.split(fold(m.group(0))) if x)
    return out


def key(s: str) -> str:
    w = words(s)
    while w and w[0] in ("the", "la", "le", "les", "l"):
        w = w[1:]
    return " ".join(w)
