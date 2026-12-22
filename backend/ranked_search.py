"""Plain-language case search over index files kept in memory maps: no model, no AI, no database work while ranking.

The files are built by scripts/build_search_index.py from the stored paragraphs (read only) into ILIT_SEARCH_INDEX_DIR, one
folder per build. Without that setting, or without a finished build, `search` returns None and the caller keeps the older
paragraph search. The ranking is the one measured in the December 2026 search study:

1. Each paragraph is scored with BM25, which weighs a rare word ("extrinsic") above a common one ("officer"). Synonyms and the
   other wordings of a tag named in the search count for less than the typed words.
2. A paragraph holding more of the typed words, and holding them side by side, counts for more.
3. A decision is judged by its five best paragraphs, by how many of the typed words it holds at all, by whether it relies on the
   same authorities as the best results, and a little by how often later decisions cite it.
"""

from __future__ import annotations

import json
import os
import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from .search_matching import ACCENTED, SENTENCE_STOPWORDS, UNACCENTED
from .search_thesaurus import synonyms_for

INDEX_VERSION = "1"
K1, B = 1.2, 0.75
WORD_BYTES = 24
TOP_PARAGRAPHS = 3000  # paragraphs whose word order is read
ROLLED_UP = 30_000  # paragraphs a decision's score is made from
BEST_PARAGRAPHS = 5
CANDIDATES = 400  # decisions compared by the authorities they cite
MAX_CASES = 300
MAX_FILTERED_CASES = 3000  # ranked when a judge, year or other filter narrows the list afterwards
MAX_WORDS = 24
SYNONYM_WEIGHT = 0.3
CITED_WEIGHT = 0.05
SHARED_AUTHORITY_WEIGHT = 0.2
OTHER_LAW_FACTOR = 0.85  # decisions stored as not about immigration
FILLER = frozenset("a an the of to in is was were are be been being for on and or by with as at from it its that this these those not no".split())
TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_FOLD = str.maketrans(ACCENTED + "\u2019", UNACCENTED + "'")
_TAG_FILE = Path(__file__).parent / "ingest_v2" / "tag_vocab" / "tag_groups.tsv"


def words_of(text: str) -> list[str]:
    """The indexed words of a text in order: lower case, no accents, no filler words."""
    return [w[:WORD_BYTES] for w in TOKEN.findall(text.lower().translate(_FOLD)) if w not in FILLER]


def strength(times: np.ndarray, length: np.ndarray, mean_length: float) -> np.ndarray:
    """BM25's part for one word in one paragraph, as 0 to 255: more mentions count for more, less so each time, and a long
    paragraph needs more of them."""
    return np.rint(255 * times / (times + K1 * (1 - B + B * length / mean_length))).astype(np.uint8)


class Index:
    """One finished build. The arrays stay on disk and are paged in as searches touch them."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        if self.meta.get("index_version") != INDEX_VERSION:
            raise ValueError(f"index version {self.meta.get('index_version')} is not {INDEX_VERSION}")
        for name in ("words", "word_term", "term_start", "post_para", "post_strength", "para_case", "para_version", "para_index",
                     "token_start", "tokens", "case_id", "case_court", "case_other_law", "case_cited", "cite_start", "cite_case", "cite_weight"):
            setattr(self, name, np.load(folder / f"{name}.npy", mmap_mode="r"))
        self.paragraphs, self.cases = len(self.para_case), len(self.case_id)
        self.para_case = np.asarray(self.para_case)
        self.case_cited, self.case_other_law, self.case_court = np.asarray(self.case_cited), np.asarray(self.case_other_law), np.asarray(self.case_court)

    def term(self, word: str) -> int | None:
        """The number of a word's stem, or None when no stored paragraph holds the word."""
        key = np.array(word[:WORD_BYTES].encode("ascii", "ignore"), dtype=self.words.dtype)
        at = int(np.searchsorted(self.words, key))
        return int(self.word_term[at]) if at < len(self.words) and self.words[at] == key else None

    def rarity(self, term: int) -> float:
        held = int(self.term_start[term + 1] - self.term_start[term])
        return float(np.log(1 + (self.paragraphs - held + 0.5) / (held + 0.5)))

    def postings(self, term: int) -> tuple[np.ndarray, np.ndarray]:
        """The paragraphs holding a term, and how strongly each does (0 to 255: see `strength`)."""
        start, end = int(self.term_start[term]), int(self.term_start[term + 1])
        return np.asarray(self.post_para[start:end]), np.asarray(self.post_strength[start:end])


@lru_cache(maxsize=1)
def _tag_wordings() -> tuple[dict[tuple[str, ...], frozenset[str]], dict[str, tuple[tuple[str, ...], ...]]]:
    """Tag wordings as word tuples: wording to its topics, and topic to its wordings (broad ones left out)."""
    by_wording: dict[tuple[str, ...], set[str]] = {}
    by_topic: dict[str, dict[tuple[str, ...], None]] = {}
    with _TAG_FILE.open(encoding="utf-8") as rows:
        next(rows, None)
        for line in rows:
            _, wording, topic, flags = (line.rstrip("\n").split("\t") + ["", "", ""])[:4]
            words = tuple(words_of(wording))
            if words and "broad" not in flags and not topic.startswith(("place.", "added")):
                by_wording.setdefault(words, set()).add(topic)
                by_topic.setdefault(topic, {})[words] = None
    return {k: frozenset(v) for k, v in by_wording.items()}, {k: tuple(v) for k, v in by_topic.items()}


def _related(words: list[str]) -> tuple[dict[str, float], list[tuple[str, ...]]]:
    """Other words for what was typed, each with its weight, and the phrases worth finding whole."""
    extra: dict[str, float] = {}
    for word in words:
        for synonym in synonyms_for(word):
            parts = [part for part in words_of(synonym) if part not in SENTENCE_STOPWORDS]
            for part in parts:
                extra[part] = max(extra.get(part, 0.0), SYNONYM_WEIGHT / len(parts))
    by_wording, by_topic = _tag_wordings()
    phrases: dict[tuple[str, ...], None] = {}
    topics: dict[str, None] = {}
    for size in range(min(6, len(words)), 0, -1):
        for at in range(len(words) - size + 1):
            wording = tuple(words[at : at + size])
            if wording in by_wording:
                if size > 1:
                    phrases[wording] = None
                topics.update(dict.fromkeys(sorted(by_wording[wording])))
    for topic in topics:
        if len(by_topic[topic]) > 40:
            continue
        for wording in by_topic[topic]:
            if len(wording) > 1:
                phrases[wording] = None
            for part in wording:
                extra[part] = max(extra.get(part, 0.0), SYNONYM_WEIGHT / len(wording) ** 0.5)
    return extra, list(phrases)[:30]


def _side_by_side(index: Index, rows: np.ndarray, pairs: list[tuple[int, int]], phrases: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    """For each paragraph: the share of typed neighbours standing within three words, and how many whole phrases it holds (0 to 1)."""
    starts, ends = np.asarray(index.token_start[rows]), np.asarray(index.token_start[rows + 1])
    sizes = ends - starts
    owner = np.repeat(np.arange(len(rows)), sizes)
    first = np.cumsum(sizes) - sizes
    tokens = np.asarray(index.tokens[np.arange(int(sizes.sum())) - np.repeat(first - starts, sizes)])

    def near(left: np.ndarray, right: np.ndarray, gap: int) -> np.ndarray:
        """Where a right word stands `gap` words after a left one in the same paragraph."""
        out = np.zeros(len(tokens), dtype=bool)
        out[gap:] = left[:-gap] & right[gap:] & (owner[:-gap] == owner[gap:])
        return out

    beside = np.zeros(len(rows), dtype=np.float32)
    for a, b in pairs:
        left, right = tokens == a, tokens == b
        found = near(left, right, 1) | near(left, right, 2) | near(left, right, 3) | near(right, left, 1)
        beside += np.bincount(owner[found], minlength=len(rows)) > 0
    whole = np.zeros(len(rows), dtype=np.float32)
    for phrase in phrases:
        reached = tokens == phrase[0]
        for term in phrase[1:]:
            here = tokens == term
            reached = near(reached, here, 1) | near(reached, here, 2)
        whole += np.bincount(owner[reached], minlength=len(rows)) > 0
    return beside / max(1, len(pairs)), np.minimum(whole, 3) / 3


def _best_paragraphs(index: Index, rows: np.ndarray, scores: np.ndarray) -> np.ndarray:
    """Each decision's score: its best paragraph, plus half the second, a third of the third, up to five."""
    order = np.lexsort((-scores, index.para_case[rows]))
    cases, ranked = index.para_case[rows][order], scores[order]
    start = np.r_[0, np.flatnonzero(np.diff(cases)) + 1]
    place = np.arange(len(cases)) - np.repeat(start, np.diff(np.r_[start, len(cases)]))
    keep = place < BEST_PARAGRAPHS
    return np.bincount(cases[keep], weights=ranked[keep] / (1 + place[keep]), minlength=index.cases).astype(np.float32)


def _cited_rows(index: Index, cases: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(position in `cases`, cited decision, weight) for every authority those decisions cite."""
    starts, ends = np.asarray(index.cite_start[cases]), np.asarray(index.cite_start[cases + 1])
    sizes = ends - starts
    first = np.cumsum(sizes) - sizes
    at = np.arange(int(sizes.sum())) - np.repeat(first - starts, sizes)
    return np.repeat(np.arange(len(cases)), sizes), np.asarray(index.cite_case[at]), np.asarray(index.cite_weight[at])


def rank(index: Index, query: str, courts: Iterable[str] | None = None, max_cases: int = MAX_CASES) -> list[dict[str, Any]]:
    typed = [w for w in dict.fromkeys(words_of(query)) if w not in SENTENCE_STOPWORDS][:MAX_WORDS]
    terms = list(dict.fromkeys(t for t in map(index.term, typed) if t is not None))
    if not terms:
        return []
    extra, phrases = _related([w for w in words_of(query) if w not in SENTENCE_STOPWORDS])
    weights = {term: 1.0 for term in terms}
    for word, weight in extra.items():
        term = index.term(word)
        if term is not None and term not in terms:
            weights[term] = max(weights.get(term, 0.0), weight)

    allowed = None
    if courts is not None:
        wanted = [index.meta["courts"].index(c.upper()) for c in courts if c.upper() in index.meta["courts"]]
        allowed = np.isin(index.case_court, wanted)
    scores = np.zeros(index.paragraphs, dtype=np.float32)
    held = np.zeros(index.paragraphs, dtype=np.float32)
    in_case = np.zeros(index.cases, dtype=np.float32)
    rarities = {term: index.rarity(term) for term in weights}
    for term, weight in weights.items():
        rows, strengths = index.postings(term)
        scores[rows] += strengths * np.float32(rarities[term] * weight / 255)
        if term in terms:
            held[rows] += 1
            has = np.zeros(index.cases, dtype=bool)
            has[index.para_case[rows]] = True
            in_case[has] += rarities[term]
    in_case /= sum(rarities[t] for t in terms)

    touched = np.flatnonzero(held)
    if allowed is not None:
        touched = touched[allowed[index.para_case[touched]]]
    if not len(touched):
        return []
    share = held[touched] / len(terms)
    found = scores[touched] * (share**2 + 0.05)
    if len(found) > ROLLED_UP:
        kept = np.sort(np.argpartition(-found, ROLLED_UP)[:ROLLED_UP])
        touched, share, found = touched[kept], share[kept], found[kept]
    top = np.sort(np.argpartition(-found, TOP_PARAGRAPHS)[:TOP_PARAGRAPHS]) if len(found) > TOP_PARAGRAPHS else np.arange(len(found))
    beside, whole = _side_by_side(
        index, touched[top], list(zip(terms, terms[1:])),
        [numbers for numbers in ([index.term(w) for w in phrase] for phrase in phrases) if None not in numbers],
    )
    found[top] *= 1 + beside + 0.5 * whole

    case_scores = _best_paragraphs(index, touched, found)
    case_scores = case_scores / max(1e-9, float(case_scores.max())) * in_case**2
    case_scores[index.case_other_law > 0] *= OTHER_LAW_FACTOR
    listed = np.flatnonzero(case_scores)
    listed = listed[np.argsort(-case_scores[listed], kind="stable")][: max(CANDIDATES, max_cases)]
    final = case_scores[listed] + CITED_WEIGHT * index.case_cited[listed]
    leaders = np.argsort(-final, kind="stable")[:20]
    authority = np.zeros(index.cases, dtype=np.float32)
    at, cited, weight = _cited_rows(index, listed[leaders])
    np.add.at(authority, cited, weight / (1 + at))
    at, cited, weight = _cited_rows(index, listed)
    shared = np.bincount(at, weights=weight * authority[cited], minlength=len(listed))
    if shared.max() > 0:
        final = final + SHARED_AUTHORITY_WEIGHT * shared / shared.max()
    order = np.argsort(-final, kind="stable")[:max_cases]

    place = np.full(index.cases, -1, dtype=np.int64)
    place[listed[order]] = np.arange(len(order))
    mine = place[index.para_case[touched]]
    kept = np.flatnonzero(mine >= 0)
    best = kept[np.lexsort((-found[kept], mine[kept]))]
    first = np.r_[True, np.diff(mine[best]) > 0]
    strong = np.bincount(mine[kept][share[kept] >= 0.6], minlength=len(order))
    return [
        {
            "case_id": int(index.case_id[listed[order[n]]]),
            "score": float(final[order[n]]),
            "paragraphs": int(strong[n]),
            "best_paragraph": (int(index.para_version[touched[row]]), int(index.para_index[touched[row]])),
        }
        for n, row in enumerate(best[first])
    ]


_lock = threading.Lock()
_loaded: dict[str, Index | None] = {}


def current() -> Index | None:
    """The newest finished build in ILIT_SEARCH_INDEX_DIR, opened once; a new build is picked up at the next start."""
    folder = os.getenv("ILIT_SEARCH_INDEX_DIR", "").strip()
    if not folder:
        return None
    with _lock:
        if folder not in _loaded:
            _loaded[folder] = None
            for build in sorted((p.parent for p in Path(folder).glob("*/meta.json")), reverse=True):
                try:
                    _loaded[folder] = Index(build)
                    break
                except (OSError, ValueError, KeyError):
                    continue
        return _loaded[folder]


def warm() -> None:
    """Read the files once at the site's start, so that the first searches do not wait for the disk."""
    index = current()
    for file in sorted(index.folder.glob("*.npy")) if index else []:
        with file.open("rb", buffering=0) as data:
            while data.read(1 << 24):
                pass


def search(query: str, courts: Iterable[str] | None, max_cases: int = MAX_CASES) -> list[dict[str, Any]] | None:
    """Decisions of these courts for a plain-language search, best first. None when no index covers the courts (the caller then
    uses the older search)."""
    index = current()
    if index is None or courts is None or not {court.upper() for court in courts} <= set(index.meta["courts"]):
        return None
    return _ranked(index, " ".join(query.split()), tuple(sorted(courts)), max_cases)


@lru_cache(maxsize=64)
def _ranked(index: Index, query: str, courts: tuple[str, ...], max_cases: int) -> list[dict[str, Any]]:
    """One search asks for its list, its filter counts and its next pages separately; they share one ranking. Callers only read it."""
    return rank(index, query, courts, max_cases)


def excerpt(paragraph: str, query: str, size: int = 320) -> str:
    """The part of a paragraph holding most of the typed words, from the start of a word."""
    text = " ".join(paragraph.split())
    if len(text) <= size:
        return text
    stems = {word[: max(4, len(word) - 3)] for word in words_of(query) if word not in SENTENCE_STOPWORDS}
    places = [(m.start(), stem) for m in re.finditer(r"[^\W_]+", text) for stem in stems if m[0].lower().translate(_FOLD).startswith(stem)]
    if not places:
        return text[:size]
    first = max(places, key=lambda at: (len({stem for start, stem in places if at[0] <= start < at[0] + size - 60}), -at[0]))[0]
    start = max(0, min(first - 60, len(text) - size))
    start = text.find(" ", start) + 1 if start else 0
    return text[start : start + size]
