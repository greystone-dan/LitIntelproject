"""Keyword tags for pipeline v3: find every vocabulary spelling in a decision and say exactly where it is.

Pure function: no database, no network, no model. Tags are explicit word matches only (Daniel, 6 Dec 2026).

Matching rules (all mechanical):
  * text and spellings are folded the same way: accents removed, ligatures split (œ -> oe), curly apostrophes
    straightened, every dash or hyphen read as a space, runs of white space as one;
  * words are compared whole, as tokens: "race" never matches inside "embrace", and punctuation must match
    ("fear, of persecution" is not "fear of persecution");
  * a spelling in mode ``ci`` matches in any case; ``proper`` (names) needs its capitalised words capitalised in
    the text (or the text in capitals); ``cs`` (short forms such as IFA, PRRA) needs the exact capitals;
  * leftmost-longest wins: once a match is taken, nothing inside it is matched again, so "refugee protection"
    inside "Refugee Protection Division" is stored once, as the longer wording.
Every occurrence is returned on its own, with its offsets in the full text and its paragraph.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from backend.ingest_v2.chunker import ChunkResult, chunk_decision
from backend.ingest_v2.tag_vocab import Vocabulary, build, fold_char

TAGS_VERSION = "0.1.0"
_TOKEN = re.compile(r"[^\W_]+|[^\w\s]|_")
_END = "\x00"


def fold_with_offsets(text: str) -> tuple[str, list[int]]:
    """Folded text (case kept) and, for each folded character, the offset of the original character."""
    out: list[str] = []
    offs: list[int] = []
    for i, c in enumerate(text):
        f = fold_char(c)
        out.append(f)
        offs.extend([i] * len(f))
    return "".join(out), offs


def tokens(folded: str) -> list[tuple[str, int, int]]:
    return [(m.group(), m.start(), m.end()) for m in _TOKEN.finditer(folded)]


@dataclass
class Hit:
    start: int                 # offset in the full text (original characters)
    end: int
    surface: str               # the text exactly as found
    spelling: int              # index into Matcher.vocab.spellings
    topic: str
    lang: str
    paragraph_index: int | None = None
    paragraph_number: int | None = None
    para_start: int | None = None      # offset of the hit inside its paragraph
    part_index: int | None = None
    part_kind: str | None = None       # front_matter | reasons | signature | order | appendix | back_matter | tail
    heading_index: int | None = None   # the heading the paragraph sits under, or the heading the hit is in
    in_heading: bool = False


class Matcher:
    def __init__(self, vocab: Vocabulary | None = None):
        self.vocab = vocab or build()
        self.trie: dict = {}
        self.max_len = 1
        for idx, sp in enumerate(self.vocab.spellings):
            folded, _ = fold_with_offsets(sp.text)
            toks = [t for t, _, _ in tokens(folded)]
            if not toks:
                continue
            node = self.trie
            for t in toks:
                node = node.setdefault(t.lower(), {})
            node.setdefault(_END, []).append((idx, sp.mode, toks))
            self.max_len = max(self.max_len, len(toks))

    @staticmethod
    def _case_ok(mode: str, pattern: list[str], found: list[str]) -> bool:
        if mode == "ci":
            return True
        if mode == "cs":
            return pattern == found
        for p, f in zip(pattern, found):   # proper: a capitalised word must be capitalised (or in capitals) in the text
            if p[:1].isupper() and not f[:1].isupper():
                return False
            if p.isupper() and len(p) > 1 and f != p:
                return False
        return True

    def find(self, text: str) -> list[Hit]:
        folded, offs = fold_with_offsets(text)
        toks = tokens(folded)
        low = [t.lower() for t, _, _ in toks]
        hits: list[Hit] = []
        i, n = 0, len(toks)
        while i < n:
            node = self.trie.get(low[i])
            best = None
            j = i
            while node is not None:
                for idx, mode, pattern in node.get(_END, ()):
                    if self._case_ok(mode, pattern, [toks[k][0] for k in range(i, j + 1)]):
                        if best is None or j > best[1] or (j == best[1] and idx < best[0]):
                            best = (idx, j)
                j += 1
                if j >= n:
                    break
                node = node.get(low[j])
            if best is None:
                i += 1
                continue
            idx, j = best
            s, e = offs[toks[i][1]], offs[toks[j][2] - 1] + 1
            sp = self.vocab.spellings[idx]
            hits.append(Hit(s, e, text[s:e], idx, sp.topic, sp.lang))
            i = j + 1
        return hits


def _locate(hits: list[Hit], chunks: ChunkResult) -> None:
    paras = sorted(chunks.paragraphs, key=lambda p: p.start)
    heads = sorted(chunks.headings, key=lambda h: h.start)
    parts = sorted(chunks.parts, key=lambda p: p.start)
    pi = hi = qi = 0
    for h in sorted(hits, key=lambda x: x.start):
        while pi < len(paras) and paras[pi].end <= h.start:
            pi += 1
        if pi < len(paras) and paras[pi].start <= h.start < paras[pi].end:
            p = paras[pi]
            h.paragraph_index, h.paragraph_number, h.para_start = p.index, p.number, h.start - p.start
            h.heading_index = p.heading_index
        while hi < len(heads) and heads[hi].end <= h.start:
            hi += 1
        if hi < len(heads) and heads[hi].start <= h.start < heads[hi].end:
            h.in_heading, h.heading_index = True, heads[hi].index
        while qi < len(parts) and parts[qi].end <= h.start:
            qi += 1
        if qi < len(parts) and parts[qi].start <= h.start < parts[qi].end:
            h.part_index, h.part_kind = parts[qi].index, parts[qi].kind


_DEFAULT: Matcher | None = None


def default_matcher() -> Matcher:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Matcher()
    return _DEFAULT


def tag_decision(text: str, court: str | None = None, language: str | None = None,
                 chunks: ChunkResult | None = None, matcher: Matcher | None = None) -> list[Hit]:
    """Every tag occurrence in one decision, with offsets, paragraph, part and heading."""
    text = text or ""
    m = matcher or default_matcher()
    hits = m.find(text)
    _locate(hits, chunks or chunk_decision(text, court, language))
    return hits
