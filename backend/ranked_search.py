"""Plain-language case search over index files kept in memory maps: no model, no AI, no database work while ranking.

The files are built by scripts/build_search_index.py from the stored paragraphs (read only) into ILIT_SEARCH_INDEX_DIR, one
folder per build. Without that setting, or without a finished build, `search` returns None and the caller keeps the older
paragraph search. The ranking is the one measured in the December 2026 search study:

1. Each paragraph is scored with BM25, which weighs a rare word ("extrinsic") above a common one ("officer"). Synonyms, the
   judges' words for an everyday word (search_words.tsv) and the wordings of the issue the search is about (the tag tree) count
   for less than the typed words.
2. A paragraph holding more of the typed words, and holding them side by side, counts for more.
3. A decision is judged by its five best paragraphs, by how many of the typed words it holds at all, by whether it relies on the
   same authorities as the best results, and a little by how often later decisions cite it.
4. What later judges cite a decision for: the sentences that cite it are searched too, and each citing decision gives it at most
   one vote. That score is added to the decision's own, in full only when several citing decisions agree.
5. The paragraph shown is the one that answers best in the judge's own reasons, rather than in a party's argument or the facts.
6. A search put in everyday words ("police would not help them") is also run in the judges' words for that issue ("state
   protection"), and the two lists are added up (search_everyday.tsv, a fixed list written beforehand).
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

INDEX_VERSION = "2"
READABLE_VERSIONS = ("1", INDEX_VERSION)  # version 1 has no citing passages and no paragraph weights: parts 4 and 5 are left out
K1, B = 1.2, 0.75
SAID_B = 0.5  # B for the passages that cite a decision
PARAGRAPH_WEIGHT_UNIT = 200  # a paragraph's weight of 1 as stored
WORD_BYTES = 24
TOP_PARAGRAPHS = 3000  # paragraphs whose word order is read
ROLLED_UP = 30_000  # paragraphs a decision's score is made from
BEST_PARAGRAPHS = 5
CANDIDATES = 400  # decisions compared by the authorities they cite
MAX_CASES = 300  # always listed, however weak the match
MAX_STRONG_CASES = 3000  # listed at most: past MAX_CASES only decisions with a paragraph holding most of the typed words
STRONG_SHARE = 0.75
MAX_WORDS = 24
SYNONYM_WEIGHT = 0.3
CITED_WEIGHT = 0.05
SHARED_AUTHORITY_WEIGHT = 0.2
OTHER_LAW_FACTOR = 0.85  # decisions stored as not about immigration
LEADERS = 60  # decisions brought in by what later judges cite them for, though their own words may match poorly
LEAST_COVERED = 0.3  # share of the search a citing passage must hold to vote
ISSUES = 3  # issues of the tag tree read into one search
ISSUE_FIT = 0.62  # how well a tag wording must fit the search (0 to 1)
EVERYDAY_FIT = 0.45  # how well an everyday wording must fit the search for the judges' words to be searched too
EVERYDAY_COVERS = 0.5  # the share of the search that the wording must hold: "incompetent former counsel" is not about an interpreter
EVERYDAY_WEIGHT = 1.0
ISSUE_BRANCHES = ("issue.", "proceeding.", "enforcement.", "review.", "evidence.", "fact.", "doctrine.", "standard.", "law.")
UNKNOWN_RARITY = 8.0
FILLER = frozenset("a an the of to in is was were are be been being for on and or by with as at from it its that this these those not no".split())
TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_FOLD = str.maketrans(ACCENTED + "\u2019", UNACCENTED + "'")
_TAG_FILE = Path(__file__).parent / "ingest_v2" / "tag_vocab" / "tag_groups.tsv"
_WORD_FILE = Path(__file__).parent / "search_words.tsv"
_EVERYDAY_FILE = Path(__file__).parent / "search_everyday.tsv"


def words_of(text: str) -> list[str]:
    """The indexed words of a text in order: lower case, no accents, no filler words."""
    return [w[:WORD_BYTES] for w in TOKEN.findall(text.lower().translate(_FOLD)) if w not in FILLER]


def strength(times: np.ndarray, length: np.ndarray, mean_length: float, length_weight: float = B) -> np.ndarray:
    """BM25's part for one word in one paragraph, as 0 to 255: more mentions count for more, less so each time, and a long
    paragraph needs more of them."""
    return np.rint(255 * times / (times + K1 * (1 - length_weight + length_weight * length / mean_length))).astype(np.uint8)


class Index:
    """One finished build. The arrays stay on disk and are paged in as searches touch them."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        if self.meta.get("index_version") not in READABLE_VERSIONS:
            raise ValueError(f"index version {self.meta.get('index_version')} is not one of {READABLE_VERSIONS}")
        self.holds_citing_passages = self.meta["index_version"] != "1"
        citing = ("para_weight", "say_term_start", "say_passage", "say_strength", "say_case", "say_cite_start", "say_cites", "case_cited_by") if self.holds_citing_passages else ()
        for name in (*citing, "words", "word_term", "term_start", "post_para", "post_strength", "para_case", "para_version", "para_index",
                     "token_start", "tokens", "case_id", "case_court", "case_other_law", "case_cited", "cite_start", "cite_case", "cite_weight"):
            setattr(self, name, np.load(folder / f"{name}.npy", mmap_mode="r"))
        self.paragraphs, self.cases = len(self.para_case), len(self.case_id)
        self.para_case = np.asarray(self.para_case)
        self.case_cited, self.case_other_law, self.case_court = np.asarray(self.case_cited), np.asarray(self.case_other_law), np.asarray(self.case_court)
        self._plain: dict[int, dict[int, float]] | None = None
        self._issues: _Issues | None = None
        self._everyday: _Wordings | None = None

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

    def citing_postings(self, term: int) -> tuple[np.ndarray, np.ndarray]:
        """The passages citing a decision that hold a term, and how strongly each does."""
        start, end = int(self.say_term_start[term]), int(self.say_term_start[term + 1])
        return np.asarray(self.say_passage[start:end]), np.asarray(self.say_strength[start:end])

    def citing_rarity(self, term: int) -> float:
        """How rare a term is in the passages that cite a decision; 0 when none holds it."""
        held = int(self.say_term_start[term + 1] - self.say_term_start[term])
        return float(np.log(1 + (len(self.say_case) - held + 0.5) / (held + 0.5))) if held else 0.0

    def plain_words(self) -> dict[int, dict[int, float]]:
        """An everyday word's term to the terms judges use for it, each with how close it is (search_words.tsv)."""
        if self._plain is None:
            plain: dict[int, dict[int, float]] = {}
            with _WORD_FILE.open(encoding="utf-8") as rows:
                next(rows, None)
                for line in rows:
                    word, others = line.rstrip("\n").split("\t")
                    term = self.term(word)
                    pairs = [(self.term(other), float(close)) for other, _, close in (pair.partition(":") for pair in others.split())]
                    if term is not None:
                        plain.setdefault(term, {}).update((other, close) for other, close in pairs if other is not None and other != term)
            self._plain = plain
        return self._plain

    def issues(self) -> _Issues:
        if self._issues is None:
            self._issues = _Issues(self)
        return self._issues

    def everyday(self) -> _Wordings:
        """The judges' words for an issue, found by the everyday wordings of it (search_everyday.tsv)."""
        if self._everyday is None:
            rows = [line.split("\t") for line in _EVERYDAY_FILE.read_text(encoding="utf-8").splitlines()[1:]]
            wordings = [(tuple(words_of(wording)), judges_words) for judges_words, wordings in rows for wording in wordings.split(" | ")]
            # a search that is nearest to a phrase of the judges' own is left as it is
            self._everyday = _Wordings(self, wordings + [(words, "") for words in (*_tag_wordings()[0], *(tuple(words_of(judges_words)) for judges_words, _ in rows))])
        return self._everyday


class _Wordings:
    """Which issue a search is about, from the shares of words that a known wording of the issue and the search have in common."""

    def __init__(self, index: Index, wordings: Iterable[tuple[tuple[str, ...], str]]) -> None:
        columns: dict[int | str, int] = {}  # a term's number, or the word itself when no paragraph holds it
        self.topic: list[str] = []
        held: list[tuple[int, int]] = []
        for words, topic in wordings:
            if terms := _terms_of(index, words):
                held.extend((columns.setdefault(term, len(columns)), len(self.topic)) for term in terms)
                self.topic.append(topic)
        self.columns = columns
        self.rarity = np.array([min(UNKNOWN_RARITY, index.citing_rarity(t) or UNKNOWN_RARITY) if isinstance(t, int) else UNKNOWN_RARITY for t in columns])
        rows = np.array(sorted(held), dtype=np.int64).reshape(-1, 2)
        self.start, self.rows = np.searchsorted(rows[:, 0], np.arange(len(columns) + 1)), rows[:, 1]
        self.whole = np.bincount(rows[:, 1], weights=self.rarity[rows[:, 0]], minlength=len(self.topic))

    def named_in(self, ideas: list[tuple[dict[int, float], float]], least: float = ISSUE_FIT, most: int = ISSUES, of_search_least: float = 0.0) -> list[tuple[str, float]]:
        """The issues that fit the search best, each with its fit (0 to 1)."""
        found, covered = np.zeros(len(self.topic)), np.zeros(len(self.topic))
        for idea, rarity in ideas:
            best = np.zeros(len(self.topic))
            for term, weight in idea.items():
                column = self.columns.get(term)
                if column is not None:
                    rows = self.rows[self.start[column] : self.start[column + 1]]
                    found[rows] += self.rarity[column] * weight
                    best[rows] = np.maximum(best[rows], weight)
            covered += best * rarity
        of_wording = np.minimum(found / self.whole, 1)
        of_search = covered / max(1e-9, sum(rarity for _, rarity in ideas))
        fit = 1.6 * of_wording * of_search / (0.6 * of_wording + of_search + 1e-9)
        fit[of_search < of_search_least] = 0
        issues: dict[str, float] = {}
        for at in np.argsort(-fit, kind="stable")[:200]:
            if fit[at] < least or len(issues) == most:
                break
            issues.setdefault(self.topic[at], float(fit[at]))
        return list(issues.items())


class _Issues(_Wordings):
    """The issues of the tag tree, found by the tag wordings and by their own names."""

    def __init__(self, index: Index) -> None:
        self.wordings: dict[str, list[list[int]]] = {}  # topic to its wordings' terms, shortest first
        entries: list[tuple[tuple[str, ...], str]] = []
        for topic, wordings in _tag_wordings()[1].items():
            if topic.startswith(ISSUE_BRANCHES):
                known = {tuple(terms): None for words in wordings if (terms := _terms_of(index, words))}
                self.wordings[topic] = [[t for t in terms if isinstance(t, int)] for terms in sorted(known, key=len)[:12]]
                entries.extend((words, topic) for words in (*wordings, tuple(words_of(topic.split(".")[-1].replace("_", " ")))))
        super().__init__(index, entries)


def _terms_of(index: Index, words: Iterable[str]) -> list[int | str]:
    return list(dict.fromkeys(term if (term := index.term(word)) is not None else word for word in words if word not in SENTENCE_STOPWORDS))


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


def _ideas(index: Index, typed: list[str]) -> tuple[list[tuple[dict[int, float], float]], dict[int, float]]:
    """The search as judges would put it: each typed word with the words that can stand for it (1 = the word itself) and its
    rarity, and further words of the issues it names, each with its weight."""
    ideas: dict[int, tuple[dict[int, float], float]] = {}
    for word in typed:
        term = index.term(word)
        if term is None or term in ideas:
            continue
        idea = {term: 1.0}
        for synonym in synonyms_for(word):
            parts = [part for part in words_of(synonym) if part not in SENTENCE_STOPWORDS]
            other = index.term(parts[0]) if len(parts) == 1 else None
            if other is not None:
                idea.setdefault(other, 0.7)
        for other, close in index.plain_words().get(term, {}).items():
            idea.setdefault(other, 0.6 * close)
        # an odd everyday word weighs what the judges' word for it weighs
        rarities = [rarity for other, weight in idea.items() if weight >= 0.4 and (rarity := index.citing_rarity(other))]
        ideas[term] = idea, min([index.citing_rarity(term) or UNKNOWN_RARITY, UNKNOWN_RARITY, *([max(rarities)] if rarities else [])])
    extra: dict[int, float] = {}
    for idea, _ in ideas.values():
        for other, weight in list(idea.items())[1:]:
            extra[other] = max(extra.get(other, 0.0), 0.4 * weight)
    for topic, fit in index.issues().named_in(list(ideas.values())):
        for wording in index.issues().wordings[topic]:
            for term in wording:
                extra[term] = max(extra.get(term, 0.0), 0.35 * fit / len(wording) ** 0.5)
    return list(ideas.values()), {term: weight for term, weight in extra.items() if term not in ideas}


def _cited_for(index: Index, ideas: list[tuple[dict[int, float], float]], extra: dict[int, float]) -> np.ndarray:
    """For each decision, how far later judges cite it for what is searched (0 to 1)."""
    passages = len(index.say_case)
    scores, covered = np.zeros(passages, dtype=np.float32), np.zeros(passages, dtype=np.float32)
    for idea, rarity in ideas:
        best, holds = np.zeros(passages, dtype=np.float32), np.zeros(passages, dtype=np.float32)
        for term, weight in idea.items():
            rows, strengths = index.citing_postings(term)
            best[rows] = np.maximum(best[rows], strengths * np.float32(weight / 255))
            holds[rows] = np.maximum(holds[rows], np.float32(weight))
        scores += best * np.float32(rarity)
        covered += holds * np.float32(rarity)
    for term, weight in extra.items():
        rows, strengths = index.citing_postings(term)
        scores[rows] += strengths * np.float32(index.citing_rarity(term) * weight / 255)
    covered /= max(1e-9, sum(rarity for _, rarity in ideas))
    voting = np.flatnonzero((covered >= LEAST_COVERED) & (scores > 0))
    if not len(voting):
        return np.zeros(index.cases, dtype=np.float32)
    voice = scores[voting] * covered[voting] ** 2
    voice /= voice.max()
    # every decision cited in those passages, with one vote for each decision that cites it: its best passage
    starts, ends = np.asarray(index.say_cite_start[voting]), np.asarray(index.say_cite_start[voting + 1])
    sizes = ends - starts
    first = np.cumsum(sizes) - sizes
    cited = np.asarray(index.say_cites[np.arange(int(sizes.sum())) - np.repeat(first - starts, sizes)]).astype(np.int64)
    said, by = np.repeat(voice, sizes), np.repeat(np.asarray(index.say_case[voting]), sizes)
    order = np.lexsort((-said, cited * index.cases + by))
    cited, said, by = cited[order], said[order], by[order]
    vote = np.r_[True, (np.diff(cited) != 0) | (np.diff(by) != 0)]
    votes = np.bincount(cited[vote], weights=said[vote] ** 2, minlength=index.cases)
    agreeing = np.bincount(cited[vote], weights=said[vote] > 0.5, minlength=index.cases)
    # a decision cited for everything is discounted; one that a single decision cites for this is not yet a leading case
    votes /= (index.case_cited_by + 5) ** 0.35
    return (votes / max(1e-9, float(votes.max())) * agreeing / (agreeing + 1)).astype(np.float32)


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


def rank(index: Index, query: str, courts: Iterable[str] | None = None, max_cases: int = MAX_STRONG_CASES) -> list[dict[str, Any]]:
    """The decisions that answer a search, best first; one put in everyday words is also run in the judges' words."""
    courts = None if courts is None else list(courts)
    hits = _rank(index, query, courts, max_cases)
    if not hits or not index.holds_citing_passages:
        return hits
    for judges_words, fit in index.everyday().named_in(_ideas(index, _typed(query))[0], EVERYDAY_FIT, 1, EVERYDAY_COVERS):
        if not judges_words:
            break
        said = _rank(index, judges_words, courts, max_cases)
        found = {hit["case_id"]: hit | {"score": hit["score"] / hits[0]["score"]} for hit in hits}
        for hit in said:
            score = EVERYDAY_WEIGHT * fit * hit["score"] / said[0]["score"]
            typed_hit = found.get(hit["case_id"])
            found[hit["case_id"]] = hit | {"score": score} if typed_hit is None else typed_hit | {
                "score": typed_hit["score"] + score, "best_paragraph": hit["best_paragraph"] or typed_hit["best_paragraph"],
            }
        hits = sorted(found.values(), key=lambda hit: -hit["score"])[:max_cases]
    return hits


def _typed(query: str) -> list[str]:
    return [w for w in dict.fromkeys(words_of(query)) if w not in SENTENCE_STOPWORDS][:MAX_WORDS]


def _rank(index: Index, query: str, courts: Iterable[str] | None, max_cases: int) -> list[dict[str, Any]]:
    typed = _typed(query)
    terms = list(dict.fromkeys(t for t in map(index.term, typed) if t is not None))
    if not terms:
        return []
    extra, phrases = _related([w for w in words_of(query) if w not in SENTENCE_STOPWORDS])
    weights = {term: 1.0 for term in terms}
    for word, weight in extra.items():
        term = index.term(word)
        if term is not None and term not in terms:
            weights[term] = max(weights.get(term, 0.0), weight)
    ideas, issue_words = _ideas(index, typed) if index.holds_citing_passages else ([], {})
    for term, weight in issue_words.items():
        if term not in terms:
            weights[term] = max(weights.get(term, 0.0), 0.8 * weight)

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

    strong = np.zeros(index.cases, dtype=bool)
    strong[index.para_case[touched[share >= STRONG_SHARE]]] = True
    if index.holds_citing_passages:
        cited_for = _cited_for(index, ideas, issue_words)
        if allowed is not None:
            cited_for[~allowed] = 0
        lead = np.argsort(-cited_for, kind="stable")[:LEADERS]
        lead = lead[cited_for[lead] > 0]
        strong[lead] = True
        brought_in = np.setdiff1d(lead, listed)
        final = np.r_[final / max(1e-9, float(final.max())), np.zeros(len(brought_in))]
        listed = np.r_[listed, brought_in]
        final = final + cited_for[listed]
    order = np.argsort(-final, kind="stable")
    order = order[(np.arange(len(order)) < MAX_CASES) | strong[listed[order]]][:max_cases]

    place = np.full(index.cases, -1, dtype=np.int64)
    place[listed[order]] = np.arange(len(order))
    mine = place[index.para_case[touched]]
    kept = np.flatnonzero(mine >= 0)
    speaks = found if not index.holds_citing_passages else found * index.para_weight[touched]
    best = kept[np.lexsort((-speaks[kept], mine[kept]))]
    first = np.r_[True, np.diff(mine[best]) > 0]
    shown = dict(zip(mine[best[first]].tolist(), touched[best[first]].tolist()))
    matching = np.bincount(mine[kept][share[kept] >= 0.6], minlength=len(order))
    hits = []
    for n, case in enumerate(listed[order]):
        row = shown.get(n)
        if row is None:
            # brought in by what later judges cite it for, without a typed word in the paragraphs read: go by the issue's words
            start, end = np.searchsorted(index.para_case, [case, case + 1])
            said = scores[start:end] * index.para_weight[start:end]
            row = int(start + said.argmax()) if len(said) and said.max() > 0 else None
        hits.append({
            "case_id": int(index.case_id[case]),
            "score": float(final[order[n]]),
            "paragraphs": int(matching[n]),
            "best_paragraph": None if row is None else (int(index.para_version[row]), int(index.para_index[row])),
        })
    return hits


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
    if index and index.holds_citing_passages:
        index.plain_words()
        index.issues()
        index.everyday()


def search(query: str, courts: Iterable[str] | None, max_cases: int = MAX_STRONG_CASES) -> list[dict[str, Any]] | None:
    """Decisions of these courts for a plain-language search, best first. None when no index covers the courts (the caller then
    uses the older search)."""
    index = current()
    if index is None or courts is None or not {court.upper() for court in courts} <= set(index.meta["courts"]):
        return None
    return _ranked(index, " ".join(query.split()), tuple(sorted(courts)), max_cases)


HOLDING_BATCH = 20_000  # paragraphs whose word order is read at once when the typed words must stand together


def _known_term(index: Index, word: str) -> int | None:
    """A typed word's term; "detentions" is looked for as "detention" and the other way round when no paragraph holds it as typed."""
    for form in (word, word[:-1] if word.endswith("s") else "", word[:-2] if word.endswith("es") else "", word + "s"):
        if form and (term := index.term(form)) is not None:
            return term
    return None


@lru_cache(maxsize=64)
def _holding(index: Index, text: str) -> np.ndarray:
    terms = [_known_term(index, word) for word in words_of(text)]
    if not terms or None in terms:
        return np.zeros(0, dtype=np.int64)  # a word that no paragraph holds: no decision holds it
    terms = list(dict.fromkeys(terms))
    rows = index.postings(terms[0])[0]
    for term in terms[1:]:
        rows = np.intersect1d(rows, index.postings(term)[0], assume_unique=True)
    if len(terms) > 1:
        # more than one word: the words stand together, as typed (one filler word may stand between them)
        kept = [rows[at : at + HOLDING_BATCH][_side_by_side(index, rows[at : at + HOLDING_BATCH], [], [terms])[1] > 0] for at in range(0, len(rows), HOLDING_BATCH)]
        rows = np.concatenate(kept) if kept else rows[:0]
    return np.unique(np.asarray(index.case_id)[np.unique(index.para_case[rows])]).astype(np.int64)


def holding(index: Index, text: str) -> np.ndarray:
    """The ids of every decision with these words in a paragraph, whatever its name or how well it matches: the word, or the
    words standing together. Words are matched by stem, as in a search. Callers only read the answer."""
    return _holding(index, " ".join(text.split())[:100])


@lru_cache(maxsize=64)
def _ranked(index: Index, query: str, courts: tuple[str, ...], max_cases: int) -> list[dict[str, Any]]:
    """One search asks for its list, its filter counts and its next pages separately; they share one ranking. Callers only read it."""
    return rank(index, query, courts, max_cases)


PARAGRAPH_NUMBER = re.compile(r"\[\d+\](?= )")
SENTENCE_START = re.compile(r"(?<=[.;:?!\u201d])\s+(?=[A-Z\u201c\"\[(])")


def excerpt(paragraph: str, query: str, size: int = 320, seen: int = 230) -> str:
    """The part of a paragraph holding most of the typed words: from the start of a sentence when the words stand near it (a result
    shows about `seen` characters), else from the start of a word. A cut paragraph keeps its number: "[31] \u2026 However"."""
    text = " ".join(paragraph.split())
    if len(text) <= seen:
        return text
    stems = {word[: max(4, len(word) - 3)] for word in words_of(query) if word not in SENTENCE_STOPWORDS}
    places = [(m.start(), stem) for m in re.finditer(r"[^\W_]+", text) for stem in stems if m[0].lower().translate(_FOLD).startswith(stem)]
    if not places:
        return text[:size]

    def holds(start: int) -> int:
        return len({stem for at, stem in places if start <= at < start + seen})

    first = max(places, key=lambda at: (holds(at[0]), -at[0]))[0]
    sentence = max((0, *(m.end() for m in SENTENCE_START.finditer(text))), key=lambda start: (holds(start), start))
    if holds(sentence) * 3 >= holds(first) * 2:
        start = sentence
    else:
        start = max(0, min(first - 60, len(text) - size))
        start = text.find(" ", start) + 1 if start else 0
    number = PARAGRAPH_NUMBER.match(text)
    if number and start <= number.end() + 1:
        start = 0
    return (f"{number[0]} \u2026 " if number and start else "") + text[start : start + size]
