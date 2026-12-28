"""Points of law: the paragraphs Federal Court immigration rulings rely on, what the judges who cite them say they stand for, and
who won those rulings. Read from one file that scripts/build_points_of_law.py writes into ILIT_SEARCH_INDEX_DIR; without it the
pages do not exist. No model, and the search text is matched in memory and not kept."""

from __future__ import annotations

import json
import logging
import math
import os
import sqlite3
import threading
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

from .point_statements import words
from .ranked_search import words_of
from .search_matching import SENTENCE_STOPWORDS
from .search_thesaurus import synonyms_for

POINTS_VERSION = "1"
FOLDER = "ILIT_SEARCH_INDEX_DIR"
NOT_REVIEW, REVIEW_TODAY, REVIEW_BEFORE_VAVILOV = 0, 1, 2  # points.review: about how closely the court looks at a decision
MAX_WORDS = 16
MAX_FOUND = 60
SYNONYM_WEIGHT = 0.3
BESIDE_WEIGHT = 0.6  # two typed words side by side
ELSEWHERE = 0.6  # what holding a word counts for when only the paragraph holds it, not the statement
CITED_WEIGHT = 0.5
LEAST_COVERED = 0.5  # share of the search, by how telling its words are, that a point must hold
EVERYDAY_FIT = 0.5
EVERYDAY_WEIGHT = 0.9
IN_STATEMENT, IN_WORDINGS, IN_PARAGRAPH, IN_NAME = 6.0, 3.0, 1.0, 3.0  # what a word counts for by where it stands
SURE = 1.64  # how far from the usual share of government wins, in standard errors, before a point is said to lean
WORTH_SAYING = 0.1  # and by how much at least
SORTS = ("match", "government", "individual", "cited", "recent")
SIDES = ("won", "lost", "other")
_SIDE_SQL = {"won": "result = 'won'", "lost": "result = 'lost'", "other": "(result IS NULL OR result NOT IN ('won', 'lost'))"}
SHORT_FOR = {  # what judges write for a name once they have given it in full
    "ifa": "internal flight alternative", "prra": "pre-removal risk assessment", "pif": "personal information form", "boc": "basis of claim", "h&c": "humanitarian and compassionate",
    "trp": "temporary resident permit", "trv": "temporary resident visa", "pfl": "procedural fairness letter", "ctr": "certified tribunal record", "rpd": "refugee protection division",
    "rad": "refugee appeal division", "iad": "immigration appeal division", "id": "immigration division", "lmia": "labour market impact assessment",
}
_EVERYDAY_FILE = Path(__file__).parent / "search_everyday.tsv"
SCHEMA = """
CREATE TABLE about (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE points (
    id INTEGER PRIMARY KEY, grouped INTEGER NOT NULL, case_id INTEGER NOT NULL, paragraph INTEGER NOT NULL, title TEXT NOT NULL, citation TEXT NOT NULL, court TEXT NOT NULL, year INTEGER,
    statement TEXT NOT NULL, said_case INTEGER NOT NULL, said_paragraph INTEGER, said_citation TEXT NOT NULL,
    rulings INTEGER NOT NULL, won INTEGER NOT NULL, lost INTEGER NOT NULL, mixed INTEGER NOT NULL, recent INTEGER NOT NULL, first INTEGER, last INTEGER, review INTEGER NOT NULL
);
CREATE UNIQUE INDEX points_place ON points (case_id, paragraph);
CREATE INDEX points_group ON points (grouped);
CREATE TABLE wordings (point INTEGER NOT NULL, said TEXT NOT NULL, case_id INTEGER NOT NULL, paragraph INTEGER, citation TEXT NOT NULL);
CREATE INDEX wordings_point ON wordings (point);
CREATE TABLE rulings (point INTEGER NOT NULL, case_id INTEGER NOT NULL, paragraph INTEGER, title TEXT NOT NULL, citation TEXT NOT NULL, day TEXT, result TEXT, said TEXT);
CREATE INDEX rulings_point ON rulings (point);
CREATE INDEX rulings_case ON rulings (case_id);
CREATE VIRTUAL TABLE points_text USING fts5 (statement, wordings, paragraph, name, tokenize = 'porter unicode61 remove_diacritics 2');
"""


class Points:
    """One finished file, opened read only."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.about: dict[str, Any] = {row["name"]: json.loads(row["value"]) for row in self.db.execute("SELECT name, value FROM about")}
        if self.about.get("points_version") != POINTS_VERSION:
            raise ValueError("another version")

    def close(self) -> None:
        self.db.close()

    def rows(self, sql: str, *values: Any) -> list[sqlite3.Row]:
        with self.lock:
            return self.db.execute(sql, values).fetchall()

    @property
    def usual(self) -> float:
        """The share of all Federal Court immigration rulings that the government won."""
        return self.about["won"] / max(1, self.about["won"] + self.about["lost"])

    def _point(self, row: sqlite3.Row) -> dict[str, Any]:
        point = dict(row)
        decided = point["won"] + point["lost"]
        point["share"] = point["won"] / decided if decided else None
        off = (point["share"] - self.usual) * math.sqrt(decided / (self.usual * (1 - self.usual))) if decided else 0.0
        clear = decided and abs(off) >= SURE and abs(point["share"] - self.usual) >= WORTH_SAYING
        point["leans"] = ("won" if off > 0 else "lost") if clear else ""
        point["lean"] = off
        return point

    def _holding(self, match: str) -> dict[int, float]:
        found = self.rows(f"SELECT rowid, -bm25(points_text, {IN_STATEMENT}, {IN_WORDINGS}, {IN_PARAGRAPH}, {IN_NAME}) FROM points_text WHERE points_text MATCH ?", match)
        return {row[0]: row[1] for row in found}

    def _matches(self, query: str) -> dict[int, float]:
        """Points that hold most of the search, each with its strength."""
        typed = [w for w in dict.fromkeys(words_of(query)) if w not in SENTENCE_STOPWORDS][:MAX_WORDS]
        total = self.about["points"]
        strength: dict[int, float] = defaultdict(float)
        covered: dict[int, float] = defaultdict(float)
        whole = 0.0
        for word in typed:
            match = _with_short_forms(word, query)
            held, said = self._holding(match), self._holding(f"{{statement wordings}} : ({match})")
            rarity = math.log(1 + total / (len(held) + 1))
            whole += rarity
            for n, score in held.items():
                strength[n] += score
                covered[n] += rarity * (1 if n in said else ELSEWHERE)
            others = " OR ".join(_quoted(other) for other in synonyms_for(word))
            for n, score in self._holding(others).items() if others else ():
                strength[n] += SYNONYM_WEIGHT * score
                if n not in held:
                    covered[n] += SYNONYM_WEIGHT * rarity
        for a, b in zip(typed, typed[1:]):
            for n, score in self._holding(f"NEAR({_quoted(a)} {_quoted(b)}, 2)").items():
                strength[n] += BESIDE_WEIGHT * score
        return {n: score * (covered[n] / whole) ** 2 for n, score in strength.items() if covered[n] >= LEAST_COVERED * whole}

    def search(self, query: str) -> list[dict[str, Any]]:
        """The points that answer a search, best first, one for each group of paragraphs that say the same."""
        scores = self._matches(query)
        if judges_words := _judges_words(query):
            said = self._matches(judges_words)
            top, said_top = max(scores.values(), default=1.0), max(said.values(), default=1.0)
            scores = {n: scores.get(n, 0.0) / top + EVERYDAY_WEIGHT * said.get(n, 0.0) / said_top for n in scores.keys() | said.keys()}
        best = sorted(scores, key=lambda n: -scores[n])[: 4 * MAX_FOUND]
        rows = {row["id"]: row for row in self.rows(f"SELECT * FROM points WHERE review < {REVIEW_BEFORE_VAVILOV} AND id IN ({','.join(map(str, best))})")}
        ranked = sorted(rows, key=lambda n: -scores[n] * (1 + CITED_WEIGHT * math.log10(rows[n]["rulings"])))
        groups: dict[int, dict[str, Any]] = {}
        for n in ranked:
            point = groups.setdefault(rows[n]["grouped"], self._point(rows[n]) | {"also": 0})
            point["also"] += point["id"] != n
        return list(groups.values())[:MAX_FOUND]

    def relied_on_lately(self, most: int = 40) -> list[dict[str, Any]]:
        """The points most rulings of the last twelve months rely on, those about the standard of review left out."""
        rows = self.rows(f"SELECT * FROM points WHERE review = {NOT_REVIEW} AND grouped = id ORDER BY recent DESC, rulings DESC, id LIMIT ?", most)
        return [self._point(row) | {"also": 0} for row in rows]

    def page(self, case_id: int, paragraph: int, side: str = "", number: int = 1, size: int = 25, beside: int = 8) -> dict[str, Any] | None:
        """Everything about one point: the newest rulings of each side next to each other, or with `side` all of that side's."""
        found = self.rows("SELECT * FROM points WHERE case_id = ? AND paragraph = ?", case_id, paragraph)
        if not found:
            return None
        point = self._point(found[0])
        n = point["id"]
        counts = {"won": point["won"], "lost": point["lost"], "other": point["rulings"] - point["won"] - point["lost"]}
        side = side if side in SIDES else ""
        pages = max(1, math.ceil(counts[side] / size)) if side else 1
        number = min(max(1, number), pages)
        shown = {side: (size, size * (number - 1))} if side else {"won": (beside, 0), "lost": (beside, 0)}
        rulings = {
            key: [dict(r) for r in self.rows(f"SELECT * FROM rulings WHERE point = ? AND {_SIDE_SQL[key]} ORDER BY day DESC, case_id DESC LIMIT ? OFFSET ?", n, most, skipped)]
            for key, (most, skipped) in shown.items()
        }
        return {
            "point": point, "text": self.rows("SELECT paragraph FROM points_text WHERE rowid = ?", n)[0][0], "wordings": [dict(r) for r in self.rows("SELECT * FROM wordings WHERE point = ?", n)],
            "same": [self._point(r) for r in self.rows("SELECT * FROM points WHERE grouped = ? AND id <> ? ORDER BY rulings DESC LIMIT 12", point["grouped"], n)],
            "beside": [self._point(r) for r in self.rows("SELECT *, max(rulings) FROM points WHERE case_id = ? AND grouped <> ? GROUP BY grouped ORDER BY rulings DESC LIMIT 8", case_id, point["grouped"])],
            "rulings": rulings, "counts": counts, "side": side, "page": number, "pages": pages, "usual": self.usual,
        }


def ordered(points: list[dict[str, Any]], sort: str) -> list[dict[str, Any]]:
    """The points in the chosen order, or only those one side wins clearly more than usual."""
    if sort in ("government", "individual"):
        side = "won" if sort == "government" else "lost"
        return sorted((p for p in points if p["leans"] == side), key=lambda p: -abs(p["lean"]))
    if sort in ("cited", "recent"):
        return sorted(points, key=lambda p: -p["rulings" if sort == "cited" else "recent"])
    return points


def _with_short_forms(word: str, query: str) -> str:
    """The word to look for, or the short form that stands for the name it is part of: "flight" in "internal flight alternative", or IFA."""
    query = f" {query.lower()} "
    match = [_quoted(word)]
    for short, name in SHORT_FOR.items():
        if f" {name} " in query and word in words_of(name):
            match.append(_quoted(short))
        elif f" {short} " in query and word in words_of(short):
            match.append(_quoted(name))
    return " OR ".join(match)


def _quoted(words: str) -> str:
    return '"' + words.replace('"', "") + '"'


@lru_cache(maxsize=1)
def _everyday() -> list[tuple[frozenset[str], str]]:
    rows = [line.split("\t") for line in _EVERYDAY_FILE.read_text(encoding="utf-8").splitlines()[1:]]
    return [(frozenset(_content(wording)), judges_words) for judges_words, wordings in rows for wording in wordings.split(" | ")]


def _content(text: str) -> set[str]:
    return words(" ".join(w for w in words_of(text) if w not in SENTENCE_STOPWORDS))


def _judges_words(query: str) -> str:
    """The judges' words for a search put in everyday words, from the fixed list the main search uses; "" for none."""
    asked = _content(query)
    best, topic = EVERYDAY_FIT, ""
    for wording, judges_words in _everyday():
        shared = len(asked & wording)
        fit = 2 * shared / max(1, len(asked) + len(wording))
        if shared >= 2 and fit > best:
            best, topic = fit, judges_words
    return topic


_lock = threading.Lock()
_loaded: dict[str, Points | None] = {}


def current() -> Points | None:
    """The newest finished file, opened once; a new one is picked up at the next start."""
    folder = os.getenv(FOLDER, "").strip()
    if not folder:
        return None
    with _lock:
        if folder not in _loaded:
            _loaded[folder] = None
            for path in sorted(Path(folder).glob("points-*.sqlite"), reverse=True):
                try:
                    _loaded[folder] = Points(path)
                    break
                except (OSError, ValueError, sqlite3.Error):
                    logging.getLogger(__name__).warning("a points of law file could not be opened", exc_info=True)
        return _loaded[folder]
