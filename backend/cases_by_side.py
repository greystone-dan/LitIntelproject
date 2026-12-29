"""Cases by side: which cases individuals cite and which ones the government cites, issue by issue, each with the judge's sentence
that says so. Read from one file that scripts/build_cases_by_side.py writes into ILIT_SEARCH_INDEX_DIR; without it the pages do not
exist. The list was sorted once, offline. No model runs here, and this module keeps no search text."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import sqlite3
import threading
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .points_of_law import _judges_words, _quoted, _with_short_forms
from .ranked_search import words_of
from .search_matching import SENTENCE_STOPWORDS

SIDES_VERSION = "1"
FOLDER = "ILIT_SEARCH_INDEX_DIR"
INDIVIDUAL, GOVERNMENT, JUDGE = "I", "G", "J"
MAX_WORDS = 12
MAX_FOUND = 8
MAX_CASES, MAX_ONCE, MAX_SENTENCES = 30, 12, 4  # for one side of one exact point
NAME_WEIGHT, POINT_WEIGHT, SENTENCE_WEIGHT, TOGETHER_WEIGHT = 3.0, 2.0, 4.0, 4.0
RAREST = 4.0  # what the most telling word can count for
FEW = 12  # keeps an issue with three sentences from beating one with three hundred
LEAST = 1.0
LEAST_COVERED = 0.45  # share of the search, by how telling its words are, that an issue must hold
FAR_AHEAD = 5  # how many times the next case of the same name a case must be used to be the one meant
SURE_TOGETHER = 3  # sentences that hold every word typed, before the search page names an issue
SCHEMA = """
CREATE TABLE about (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE issues (id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, area TEXT NOT NULL, name TEXT NOT NULL, individual INTEGER NOT NULL, government INTEGER NOT NULL);
CREATE TABLE points (id INTEGER PRIMARY KEY, issue INTEGER NOT NULL, name TEXT NOT NULL);
CREATE TABLE cases (id INTEGER PRIMARY KEY, name TEXT NOT NULL, folded TEXT NOT NULL, title TEXT NOT NULL, citation TEXT NOT NULL, day TEXT, individual INTEGER NOT NULL, government INTEGER NOT NULL);
CREATE TABLE uses (
    id INTEGER PRIMARY KEY, issue INTEGER NOT NULL, point INTEGER, side TEXT NOT NULL, note TEXT NOT NULL, cited INTEGER NOT NULL, decision INTEGER NOT NULL, release INTEGER NOT NULL,
    title TEXT NOT NULL, citation TEXT NOT NULL, paragraph INTEGER, day TEXT, before TEXT NOT NULL, cite TEXT NOT NULL, after TEXT NOT NULL, label TEXT NOT NULL,
    cited_paragraphs TEXT NOT NULL, fit REAL NOT NULL, decisions INTEGER
);
CREATE INDEX uses_issue ON uses (issue);
CREATE INDEX uses_cited ON uses (cited);
CREATE VIRTUAL TABLE issues_text USING fts5 (name, points, tokenize = 'porter unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE uses_text USING fts5 (sentence, tokenize = 'porter unicode61 remove_diacritics 2');
"""


def fold(text: str) -> str:
    """Lower case, no accents, single spaces, with a space in front so that a match can start at a word."""
    plain = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    return " " + " ".join(plain.replace("’", "'").split())


class Sides:
    """One finished file, opened read only."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.about: dict[str, Any] = {row["name"]: json.loads(row["value"]) for row in self.db.execute("SELECT name, value FROM about")}
        if self.about.get("sides_version") != SIDES_VERSION:
            raise ValueError("another version")
        self.issues: dict[int, dict[str, Any]] = {row["id"]: dict(row) for row in self.db.execute("SELECT * FROM issues ORDER BY id")}
        self.points: dict[int, dict[str, Any]] = {row["id"]: dict(row) for row in self.db.execute("SELECT * FROM points ORDER BY id")}
        self.by_slug = {issue["slug"]: issue for issue in self.issues.values()}
        self.sentences = Counter({row[0]: row[1] for row in self.db.execute("SELECT issue, count(*) FROM uses WHERE side <> 'J' GROUP BY issue")})

    def close(self) -> None:
        self.db.close()

    def rows(self, sql: str, *values: Any) -> list[sqlite3.Row]:
        with self.lock:
            return self.db.execute(sql, values).fetchall()

    def argued_most(self, most: int = MAX_FOUND) -> list[dict[str, Any]]:
        """The issues on which both sides are most often said to cite a case."""
        return sorted(self.issues.values(), key=lambda i: -min(i["individual"], i["government"]))[:most]

    def _sentences(self, match: str) -> Counter[int]:
        return Counter({row[0]: row[1] for row in self.rows("SELECT u.issue, count(*) FROM uses_text t JOIN uses u ON u.id = t.rowid WHERE uses_text MATCH ? GROUP BY u.issue", match)})

    def _named(self, column: str, match: str) -> set[int]:
        return {row[0] for row in self.rows("SELECT rowid FROM issues_text WHERE issues_text MATCH ?", f"{{{column}}} : ({match})")}

    def _scores(self, query: str) -> tuple[dict[int, float], Counter[int]]:
        """How well each issue answers the words, and in how many of its sentences they all stand."""
        typed = [w for w in dict.fromkeys(words_of(query)) if w not in SENTENCE_STOPWORDS][:MAX_WORDS]
        matches = [_with_short_forms(word, query) for word in typed]
        scores: dict[int, float] = defaultdict(float)
        covered: dict[int, float] = defaultdict(float)
        whole = 0.0
        total = sum(self.sentences.values())
        for match in matches:
            held = self._sentences(match)
            rarity = min(RAREST, math.log(1 + total / (1 + sum(held.values()))))
            names, points = self._named("name", match), self._named("points", match)
            whole += rarity
            for n in names | points | held.keys():
                covered[n] += rarity
            for n in names | points:
                scores[n] += rarity * (NAME_WEIGHT if n in names else POINT_WEIGHT)
            for n, count in held.items():
                scores[n] += SENTENCE_WEIGHT * rarity * math.sqrt(count / (self.sentences[n] + FEW))
        together = self._sentences(" AND ".join(f"({match})" for match in matches)) if matches else Counter()
        if len(matches) > 1:
            for n, count in together.items():
                if count > 1:
                    scores[n] += TOGETHER_WEIGHT * math.log2(1 + count)
        return {n: score for n, score in scores.items() if covered[n] >= LEAST_COVERED * whole}, together

    def search(self, query: str) -> list[dict[str, Any]]:
        """The issues that answer a search, closest first, with `together`: the sentences that hold every word."""
        scores, together = self._scores(query)
        if judges_words := _judges_words(query):
            for n, score in self._scores(judges_words)[0].items():
                scores[n] = scores.get(n, 0.0) + score
        best = sorted((n for n in scores if scores[n] > LEAST), key=lambda n: (-scores[n], n))[:MAX_FOUND]
        return [self.issues[n] | {"together": together[n]} for n in best]

    def cases(self, query: str) -> list[dict[str, Any]]:
        """The cases whose name starts a word with the search, or whose citation it is, most used first."""
        asked = fold(query)
        if len(asked) < 4:
            return []
        found = self.rows("SELECT * FROM cases WHERE individual + government > 0 AND (instr(folded, ?) > 0 OR lower(citation) = ?) ORDER BY individual + government DESC, id LIMIT ?", asked, asked.strip(), MAX_FOUND)
        return [dict(row) for row in found]

    def answer(self, query: str) -> dict[str, Any] | None:
        """The one page to offer above the search results: the case that was typed, or an issue whose sentences hold every word."""
        asked = fold(query).strip()
        named = [case for case in self.cases(query) if asked in (fold(case["name"]).strip(), fold(case["title"]).strip(), case["citation"].lower())]
        if named:
            uses = [case["individual"] + case["government"] for case in named]
            return {"case": named[0]} if len(named) == 1 or uses[0] >= FAR_AHEAD * uses[1] else None
        found = [issue for issue in self.search(query) if issue["together"] >= SURE_TOGETHER]
        return {"issue": found[0]} if found else None

    def _by_case(self, rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
        """The uses put together case by case, most decisions first; near-identical decisions released together count once."""
        held: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for row in rows:
            held[row["cited"]].append(row)
        wanted = ",".join(map(str, held))
        known = {row["id"]: dict(row) for row in self.rows(f"SELECT * FROM cases WHERE id IN ({wanted})")}
        cards = []
        for case_id, uses in held.items():
            best: dict[int, sqlite3.Row] = {}
            for use in sorted(uses, key=lambda u: -u["fit"]):
                best.setdefault(use["release"], use)
            places = Counter(n for use in best.values() for n in json.loads(use["cited_paragraphs"]))
            cards.append({
                "case": known[case_id], "decisions": uses[0]["decisions"] or len(best), "sentences": [dict(use) for use in best.values()][:MAX_SENTENCES],
                "paragraphs": sorted(n for n, count in places.most_common(2) if count >= 2),
                "other_side_says_no": len({u["release"] for u in uses if u["note"] == "other side"}), "judge_says_no": len({u["release"] for u in uses if u["note"] == "judge"}),
            })
        return sorted(cards, key=lambda c: (-c["decisions"], -c["sentences"][0]["fit"], c["case"]["id"]))

    def issue(self, slug: str) -> dict[str, Any] | None:
        """Everything about one issue: its exact points, and the cases each side cites on each."""
        issue = self.by_slug.get(slug)
        if issue is None:
            return None
        held: dict[int | None, dict[str, list[sqlite3.Row]]] = defaultdict(lambda: defaultdict(list))
        elsewhere: dict[int, set[int]] = defaultdict(set)
        for row in self.rows("SELECT * FROM uses WHERE issue = ? ORDER BY id", issue["id"]):
            held[row["point"]][row["side"]].append(row)
            if row["side"] != JUDGE:
                elsewhere[row["cited"]].add(row["release"])
        points = []
        for point, sides in held.items():
            shown: dict[str, Any] = {"id": point, "name": self.points[point]["name"] if point else ""}
            for side in (INDIVIDUAL, GOVERNMENT):
                cards = self._by_case(sides[side])
                for card in cards:
                    card["others"] = len(elsewhere[card["case"]["id"]] - {use["release"] for use in card["sentences"]})
                often = [card for card in cards if card["decisions"] > 1]
                once = sorted((card for card in cards if card["decisions"] == 1), key=lambda c: -c["others"])
                shown[side] = {"often": often[:MAX_CASES], "once": once[:MAX_ONCE], "left_out": max(0, len(often) - MAX_CASES) + max(0, len(once) - MAX_ONCE), "decisions": len({r["release"] for r in sides[side]})}
            shown[JUDGE] = self._by_case(sides[JUDGE])
            points.append(shown)
        points.sort(key=lambda p: (not p["name"], -(p[INDIVIDUAL]["decisions"] + p[GOVERNMENT]["decisions"])))
        return {"issue": issue, "points": points}

    def case(self, case_id: int) -> dict[str, Any] | None:
        """What each side cites one case for."""
        found = self.rows("SELECT * FROM cases WHERE id = ?", case_id)
        uses = self.rows("SELECT * FROM uses WHERE cited = ? AND side <> 'J' ORDER BY id", case_id)
        if not found or not uses:
            return None
        sides: dict[str, list[dict[str, Any]]] = {}
        for side in (INDIVIDUAL, GOVERNMENT):
            held: dict[tuple[int, int | None], list[sqlite3.Row]] = defaultdict(list)
            for row in uses:
                if row["side"] == side:
                    held[row["issue"], row["point"]].append(row)
            cards = [self._by_case(rows)[0] | {"issue": self.issues[issue], "point": self.points[point] if point else None} for (issue, point), rows in held.items()]
            sides[side] = sorted(cards, key=lambda c: (-c["decisions"], c["issue"]["id"]))
        return {"case": dict(found[0]), "sides": sides}

    def for_reader(self, case_id: int, most: int = 10) -> dict[str, Any]:
        """For the panel beside a decision: the issues it is cited on, by side, and the paragraphs named for each."""
        issues: dict[int, dict[str, Any]] = {}
        for row in self.rows("SELECT issue, side, release, cited_paragraphs FROM uses WHERE cited = ? AND side <> 'J'", case_id):
            held = issues.setdefault(row["issue"], {INDIVIDUAL: set(), GOVERNMENT: set(), "places": defaultdict(set)})
            held[row["side"]].add(row["release"])
            for n in json.loads(row["cited_paragraphs"]):
                held["places"][n].add(row["release"])
        listed = [
            {
                "name": self.issues[n]["name"], "area": self.issues[n]["area"], "url": issue_address(self.issues[n]), "individual": len(held[INDIVIDUAL]), "government": len(held[GOVERNMENT]),
                "paragraphs": [{"number": p, "decisions": len(d)} for p, d in sorted(held["places"].items(), key=lambda x: (-len(x[1]), x[0]))[:4]],
            }
            for n, held in issues.items()
        ]
        listed.sort(key=lambda i: (-(i["individual"] + i["government"]), i["name"]))
        return {"issues": listed[:most], "more": max(0, len(listed) - most), "url": case_address(case_id) if listed else ""}


def issue_address(issue: dict[str, Any]) -> str:
    return f"/cases-by-side/issue/{issue['slug']}"


def case_address(case_id: int) -> str:
    return f"/cases-by-side/case/{case_id}"


def slug_of(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", fold(name).replace("'", "")).strip("-")


_lock = threading.Lock()
_loaded: dict[str, Sides | None] = {}


def current() -> Sides | None:
    """The newest finished file, opened once; a new one is picked up at the next start."""
    folder = os.getenv(FOLDER, "").strip()
    if not folder:
        return None
    with _lock:
        if folder not in _loaded:
            _loaded[folder] = None
            for path in sorted(Path(folder).glob("sides-*.sqlite"), reverse=True):
                try:
                    _loaded[folder] = Sides(path)
                    break
                except (OSError, ValueError, sqlite3.Error):
                    logging.getLogger(__name__).warning("a cases by side file could not be opened", exc_info=True)
        return _loaded[folder]
