"""What every decision can be filtered by, held in memory: court, date, who won, case type, judge, country, tags, laws
applied and cases cited. A search picks its decisions once; the filters then narrow that list, and count what each further
choice would leave, without going back to the database.

scripts/build_filter_index.py writes the files (from stored data, no model) into a filters-* folder inside
ILIT_SEARCH_INDEX_DIR. `current` answers only while the files match what is stored: after new decisions or a new run of the
citations, laws, tags, outcomes or details, the search uses its database filters until the files are built again."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections.abc import Iterable
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import text

from . import decision_results, ranked_search
from .case_types.taxonomy import TAXONOMY_VERSION, TYPES_BY_KEY
from .ingest_v2.constitution import CHARTER_LAW_ID
from .instrument_resolver import resolve_instrument_key
from .search_matching import fold_accents, split_law
from .statutes import LEGISLATION_REGISTRY

FILTERS_VERSION = "2"
COURTS = ("FC", "FCA", "SCC")
RESULTS = ("", "won", "lost", "mixed")  # for the government
RULINGS = ("", "allowed", "dismissed", "mixed")
LISTS = ("tag", "law", "cites")  # what a decision can have several of
SHOWN = 8  # choices offered for a list
# A tag, law or case that nearly every result has does not narrow the list, and one in a single result is not a pattern.
NEARLY_ALL, FEWEST = 0.9, 2
# Topics that say how a case or a motion ended. They are results under another name, so they are not offered beside the Outcome
# filter, and the demo refuses them with a judge like any other result (site_view.search_judge_slice_refused).
RESULT_TOPICS = (
    "proceeding.judicial_review.disposition_of_the_application", "proceeding.judicial_review.leave_for_judicial_review.leave_denied",
    "proceeding.judicial_review.leave_for_judicial_review.leave_granted", "proceeding.motions_and_procedure.motion_granted",
    "proceeding.motions_and_procedure.motion_dismissed", "proceeding.appeals_from_court_decisions.appeal_allowed",
    "proceeding.appeals_from_court_decisions.appeal_dismissed", "enforcement.removal_from_canada.stay_of_removal.stay_granted_or_refused",
)
# Tags that say how a case ended though their topic is about something else: treated like those of RESULT_TOPICS.
RESULT_TAGS = (
    "stay is granted", "stay is dismissed", "stay of removal is granted", "granted a stay", "quashed", "quashed the decision", "set aside",
    "set aside the order", "set aside the decision and remit", "remit the matter for redetermination", "for redetermination", "be redetermined",
    "leave was granted", "leave to appeal is granted", "leave to appeal was granted", "leave to appeal is dismissed", "leave to appeal was dismissed",
    "motion to intervene is granted", "motion to intervene is dismissed", "award of costs", "costs awarded", "costs awarded to the applicant",
)
# Topics whose tags can be picked by name but are not offered. The two in the second line stand in the closing formula and on the cover page of
# thousands of decisions, whatever they are about ("no question is certified", "held by videoconference").
NOT_SUGGESTED = (
    "place.", "org.", "actor.", "added", "law.",
    "proceeding.certified_question", "proceeding.motions_and_procedure.videoconference_hearing",
    *RESULT_TOPICS,
)
RECHECK_SECONDS = 300

# What the files were made from. The same statement runs at the build and, now and then, on the site.
STORED_SQL = (
    "SELECT (SELECT count(*) FROM public.cases WHERE court IN ('FC', 'FCA', 'SCC')) AS decisions, "
    "(SELECT max(run_id) FROM ingest_v2.tag_runs WHERE state = 'finished') AS tags, "
    "(SELECT max(run_id) FROM ingest_v2.statute_runs WHERE state = 'finished') AS laws, "
    "(SELECT max(resolve_run_id) FROM ingest_v2.citation_resolve_runs WHERE state = 'finished') AS citations, "
    "(SELECT max(run_id) FROM ingest_v2.metadata_all_runs WHERE state = 'finished') AS details, "
    "{outcomes} AS outcomes, "
    "(SELECT count(*) FROM public.case_type_labels WHERE taxonomy_version = :taxonomy) AS case_types"
)


def stored_now(db: Any) -> dict[str, int]:
    row = db.execute(text(STORED_SQL.format(outcomes=decision_results.latest_run(db))), {"taxonomy": TAXONOMY_VERSION}).mappings().one()
    return {name: int(value or 0) for name, value in row.items()}


MOST_TAGS = 12


TEXT_PREFIX = "text:"  # a picked word that is not a tag: "text:polygraph" keeps the decisions whose text holds it


def _picks(tags: str) -> list[str]:
    return list(dict.fromkeys(part.strip() for part in re.split(r"[,|]", tags or "") if part.strip()))[:MOST_TAGS]


def split_tags(tags: str) -> tuple[list[str], bool]:
    """The picked tags, and whether one of them is enough: "a,b" asks for decisions with both, "a|b" for those with either.
    Words picked from the decisions' text (see split_words) count among the picks for that, but are not tags."""
    picks = _picks(tags)
    return [pick for pick in picks if not pick.startswith(TEXT_PREFIX)], "|" in (tags or "") and len(picks) > 1


def split_words(tags: str) -> list[str]:
    """The words picked from the decisions' text rather than from the tags, in the order picked."""
    return [word for pick in _picks(tags) if pick.startswith(TEXT_PREFIX) and (word := pick[len(TEXT_PREFIX):].strip())]


def slug(name: str) -> str:
    return re.sub(r"\W+", "_", fold_accents(name).lower()).strip("_")


@lru_cache(maxsize=1)
def result_topic_names() -> frozenset[str]:
    """Every key, name and wording that picks a topic of RESULT_TOPICS or one of RESULT_TAGS, as slugs."""
    names: set[str] = {slug(tag) for tag in RESULT_TAGS}
    for file, key_column in (("old_topics.tsv", 0), ("tag_groups.tsv", 2)):
        with (Path(__file__).parent / "ingest_v2" / "tag_vocab" / file).open(encoding="utf-8") as rows:
            for columns in (line.rstrip("\n").split("\t") for line in rows):
                if len(columns) > key_column and columns[key_column].startswith(RESULT_TOPICS):
                    names |= {slug(columns[0]), slug(columns[1].split(" > ")[-1])}
    return frozenset(names)


_GOVERNMENT = re.compile(r"\s*(the )?(canada|minister|attorney general|solicitor general|her majesty|his majesty|the queen|the king|regina)\b|^r\.?$", re.I)


def short_name(title: str) -> str:
    """The name a case goes by: "Vavilov" for "Canada (Minister of Citizenship and Immigration) v. Vavilov"."""
    sides = re.split(r"\s+(?:v|c)\.?\s+", title, maxsplit=1)
    side = sides[1] if len(sides) == 2 and _GOVERNMENT.match(sides[0]) and not _GOVERNMENT.match(sides[1]) else sides[0]
    side = re.sub(r"\s*\([^)]*\)?\s*$", "", side).strip(" ,.")
    return (side.title() if side.isupper() and len(side) > 4 else side) or title


class Filters:
    """One finished build. A decision is known by its place in `case_id`, which is sorted."""

    def __init__(self, folder: Path) -> None:
        self.names = json.loads((folder / "filters.json").read_text(encoding="utf-8"))
        if self.names["filters_version"] != FILTERS_VERSION:
            raise ValueError(f"filters version {self.names['filters_version']} is not {FILTERS_VERSION}")
        for name in ("case_id", "court", "day", "year", "result", "ruling", "type_one", "type_two", "judge", "minister", "country", "cited_by"):
            setattr(self, name, np.load(folder / f"{name}.npy"))
        self.size = len(self.case_id)
        for tag in self.names["tag"]:
            tag["folded"] = [fold_accents(word).lower() for word in tag["wordings"]]
        self.law_number = {label: n for n, label in enumerate(self.names["law"])}
        self.start: dict[str, np.ndarray] = {}
        self.value: dict[str, np.ndarray] = {}
        self.owner: dict[str, np.ndarray] = {}
        self.held: dict[str, np.ndarray] = {}  # how many decisions have each value
        for name in (*LISTS, "topic", "provision"):
            self.start[name], self.value[name] = np.load(folder / f"{name}_start.npy"), np.load(folder / f"{name}_value.npy")
            self.owner[name] = np.repeat(np.arange(self.size, dtype=np.int32), np.diff(self.start[name]))
            self.held[name] = np.bincount(self.value[name], minlength=self.choices(name))

    def choices(self, name: str) -> int:
        return self.size if name == "cites" else len(self.names[name])

    @cached_property
    def titles(self) -> list[str]:
        return [fold_accents(title).lower() for title in self.names["title"]]

    @cached_property
    def topic_numbers(self) -> dict[str, list[int]]:
        """A topic's key, name or any of its wordings, as a slug, to the topic. Two topics can share a name."""
        numbers: dict[str, dict[int, None]] = {}
        for n, topic in enumerate(self.names["topic"]):
            for word in (topic["key"], slug(topic["name"])):
                numbers.setdefault(word, {})[n] = None
        for n, topic in enumerate(self.names["topic"]):
            for word in topic["wordings"]:
                numbers.setdefault(slug(word), {n: None})
        return {word: list(found) for word, found in numbers.items()}

    @cached_property
    def tag_number(self) -> dict[str, int]:
        """A tag's wording, or another form of it ("detention reviews"), as a slug, to the tag."""
        numbers = {tag["key"]: n for n, tag in enumerate(self.names["tag"])}
        for n, tag in enumerate(self.names["tag"]):
            for word in tag["wordings"]:
                numbers.setdefault(slug(word), n)
        return numbers

    # ---- the decisions a choice keeps, each as one True or False per decision

    def places(self, case_ids: Iterable[int]) -> np.ndarray:
        """Where these decisions are, in the same order; decisions of other courts are left out."""
        wanted = np.fromiter(case_ids, dtype=np.int64)
        at = np.minimum(np.searchsorted(self.case_id, wanted), self.size - 1)
        return at[self.case_id[at] == wanted]

    def having(self, name: str, values: Iterable[int]) -> np.ndarray:
        """Decisions with any of these values."""
        wanted = np.zeros(self.choices(name), dtype=bool)
        wanted[list(values)] = True
        kept = np.zeros(self.size, dtype=bool)
        kept[self.owner[name][wanted[self.value[name]]]] = True
        return kept

    def named(self, name: str, typed: str) -> np.ndarray:
        """Decisions whose judge or minister holds the typed words."""
        words = typed.casefold()
        known = np.array([words in label.casefold() for label in self.names[name]] + [False])  # the last is "not known" (-1)
        return known[getattr(self, name)]

    def between(self, first: str, last: str) -> np.ndarray:
        return (self.year >= int(first or 1)) & (self.year <= int(last or 9999))

    def of_types(self, types: Iterable[str]) -> np.ndarray:
        wanted = [self.names["case_type"].index(t) for t in types if t in self.names["case_type"]]
        return np.isin(self.type_one, wanted) | np.isin(self.type_two, wanted)

    def tagged(self, tag: str) -> np.ndarray:
        """Decisions that hold the words of a tag, or a longer tag with those words in it: "detention" also keeps the decisions
        tagged "detention review". A link saved while the filter went by topic ("enforcement.detention") still finds its topic."""
        if tag in self.topic_numbers and "." in tag:
            return self.having("topic", self.topic_numbers[tag])
        return self.having("tag", [self.tag_number[slug(tag)]] if slug(tag) in self.tag_number else [])

    def written(self, text: str) -> np.ndarray | None:
        """Decisions whose text holds these words (the words standing together, when there are several), a case's name or not;
        None when the search files that read the text are not there."""
        index = ranked_search.current()
        if index is None:
            return None
        kept = np.zeros(self.size, dtype=bool)
        kept[self.places(ranked_search.holding(index, text))] = True
        return kept

    def topic_named(self, query: str) -> np.ndarray | None:
        """Decisions that deal with the topic a search names in full, or None when it names none: the topic stands in at least two
        paragraphs or in a heading (scripts/build_filter_index.py). For the search box; the Tag filter goes by the words alone."""
        return self.having("topic", numbers) if (numbers := self.topic_numbers.get(slug(query))) else None

    def in_country(self, country: str) -> np.ndarray:
        wanted = [n for n, name in enumerate(self.names["country"]) if slug(name) == slug(country)]
        return np.isin(self.country, wanted) if wanted else np.zeros(self.size, dtype=bool)

    def applying(self, law: str) -> np.ndarray:
        """Decisions that refer to a law or one section of it, read as the database filter reads it (v3_read.where_law)."""
        if law in self.law_number:
            return self.having("law", [self.law_number[law]])
        name, section = split_law(law)
        key = resolve_instrument_key(name, "FC")
        known = LEGISLATION_REGISTRY.get(key or "", {})
        source = re.search(r"/((?:acts|regulations)/[^/]+)/", str(known.get("source_url") or ""))
        law_id = CHARTER_LAW_ID if key == "canada.charter" else source[1] if source else ""
        titles = {name.lower(), *(str(alias).lower() for alias in known.get("aliases", ()))}
        laws = {
            n for n, stored in enumerate(self.names["act"])
            if (key and key in stored["keys"]) or stored["id"] == law_id or titles & set(stored["titles"])
        }
        return self.having("provision", [
            n for n, (act, address) in enumerate(self.names["provision"])
            if act in laws and (not section or address == section or address.startswith(f"{section}("))
        ])

    def sorted_by(self, listed: np.ndarray, sort_by: str) -> np.ndarray:
        """Newest first unless another order is asked for."""
        newest = (-self.case_id[listed], -self.day[listed])  # an unknown day is the smallest number, so it comes last
        if sort_by == "oldest":
            return listed[np.lexsort((self.case_id[listed], self.day[listed], self.year[listed] == 0))]
        if sort_by == "most_cited":
            return listed[np.lexsort((*newest, -self.cited_by[listed]))]
        if sort_by == "minister":
            labels = [*self.names["minister"], "Unknown"]  # the last is "not known" (-1)
            place = np.argsort(np.argsort([label.casefold() for label in labels], kind="stable"), kind="stable")
            return listed[np.lexsort((*newest, place[self.minister[listed]]))]
        return listed[np.lexsort(newest)]

    # ---- counts

    def tally(self, name: str, kept: np.ndarray) -> np.ndarray:
        return np.bincount(self.value[name][kept[self.owner[name]]], minlength=self.choices(name))

    def telling(self, name: str, kept: np.ndarray) -> list[tuple[int, int]]:
        """The values that set these decisions apart from the rest of the library, each with its count."""
        size, counts = int(kept.sum()), self.tally(name, kept)
        offered = (counts >= FEWEST) & (counts <= NEARLY_ALL * size)
        if name == "tag":
            offered &= self._offered_tags
        if size >= 0.9 * self.size:
            score = counts.astype(float)
        else:
            usual = np.maximum(self.held[name], 1) / self.size
            score = counts**0.75 * np.log(np.maximum(counts / max(1, size) / usual, 1e-9))
        score = np.where(offered, score, 0)
        best = np.argsort(-score, kind="stable")[: 3 * SHOWN]
        return [(int(n), int(counts[n])) for n in best if score[n] > 0]

    @cached_property
    def _offered_tags(self) -> np.ndarray:
        return np.array([tag["offered"] for tag in self.names["tag"]], dtype=bool)

    def label(self, name: str, n: int) -> dict[str, Any]:
        """How a value is shown, and what the search takes to filter by it."""
        if name == "cites":
            return {"value": str(self.case_id[n]), "label": short_name(self.names["title"][n]), "detail": self.names["citation"][n]}
        if name == "tag":
            tag = self.names["tag"][n]
            return {"value": tag["key"], "label": tag["name"][:1].upper() + tag["name"][1:], "detail": ""}
        return {"value": self.names[name][n], "label": self.names[name][n]}


def picked(
    filters: Filters, notices: list[str], *, government_outcome: str, decision_outcome: str, minister: str, judge: str, courts: list[str],
    years: list[tuple[str, str]], law: str, country: str, cites_case_id: int | None, tags: str, case_type: str,
) -> dict[str, np.ndarray]:
    """Each filter in use, with the decisions it keeps."""
    picks: dict[str, np.ndarray] = {}
    everything = np.ones(filters.size, dtype=bool)
    if government_outcome in ("won", "lost"):
        picks["government_outcome"] = filters.result == RESULTS.index(government_outcome)
    if decision_outcome in ("dismissed", "allowed", "granted"):
        picks["decision_outcome"] = filters.ruling == (RULINGS.index(decision_outcome) if decision_outcome in RULINGS else 255)
    if minister:
        picks["minister"] = filters.named("minister", minister)
    if judge:
        picks["judge"] = filters.named("judge", judge)
    if courts:
        picks["court"] = np.isin(filters.court, [COURTS.index(court.upper()) for court in courts])
    for ends in years:
        first, last = (year if re.fullmatch(r"[1-9]\d{3}", year) else "" for year in ends)
        if first and last and first > last:
            first, last = last, first
        if first or last:
            picks["year"] = picks.get("year", everything) & filters.between(first, last)
    if law.strip():
        name, section = split_law(law)
        if section and not name:
            law = f"IRPA s. {section}"
            notices.append(f"Law applied is read as {law}. Type the law's name to choose another.")
        picks["law"] = filters.applying(law)
    if country.strip():
        picks["country"] = filters.in_country(country)
    if cites_case_id:
        case = filters.places([cites_case_id])
        picks["cites"] = filters.having("cites", case)
        tribunals = int(filters.cited_by[case].sum() - filters.held["cites"][case].sum())
        if tribunals and not courts:
            notices.append(f"{tribunals:,} tribunal decisions (RPD and RAD) also cite this case. Pick those courts to see them.")
    names, any_of_them = split_tags(tags)
    masks = [filters.tagged(tag) for tag in names]
    for word in split_words(tags):
        mask = filters.written(word)
        if mask is None:
            notices.append(f"The word \u201c{word}\u201d was left out: the text search files are not ready.")
        else:
            masks.append(mask)
    if masks:
        picks["any_tag" if any_of_them else "tag"] = (np.logical_or if any_of_them else np.logical_and).reduce(masks)
    if case_type.strip(" ,"):
        picks["case_type"] = filters.of_types([value.strip() for value in case_type.split(",") if value.strip()][:8])
    return picks


def kept(filters: Filters, listed: np.ndarray, picks: dict[str, np.ndarray], leave_out: str = "") -> np.ndarray:
    """The listed decisions that every filter in use keeps. The counts of a group leave out its own pick, so that each is the
    number of decisions that choosing it shows. Tags keep theirs, since a further tag narrows the list more, unless any of the tags
    is enough: then the number beside a tag is that of the decisions with it."""
    out = np.zeros(filters.size, dtype=bool)
    out[listed] = True
    for name, mask in picks.items():
        if (name != leave_out or name == "tag") and (name, leave_out) != ("any_tag", "tag"):
            out &= mask
    return out


def facets(filters: Filters, listed: np.ndarray, picks: dict[str, np.ndarray], query: str, count_outcomes: bool) -> dict[str, Any]:
    """The number of decisions beside every choice."""
    def among(name: str) -> np.ndarray:
        return kept(filters, listed, picks, name)

    def counted(labels: Iterable[Any], counts: np.ndarray) -> list[dict[str, Any]]:
        return sorted(({"value": str(label), "count": int(n)} for label, n in zip(labels, counts) if n), key=lambda row: -row["count"])

    def of_either(first: np.ndarray, second: np.ndarray, size: int) -> np.ndarray:
        second = np.where(second == first, -1, second)  # a decision with two types of one group counts once in it
        return np.bincount(first[first >= 0], minlength=size) + np.bincount(second[second >= 0], minlength=size)

    types = filters.names["case_type"]
    groups = list(dict.fromkeys(TYPES_BY_KEY[key].group for key in types))
    group_of = np.array([*(groups.index(TYPES_BY_KEY[key].group) for key in types), -1])
    of_types = among("case_type")
    first, second = filters.type_one[of_types], filters.type_two[of_types]
    years = np.bincount(filters.year[among("year")], minlength=1)
    counts: dict[str, Any] = {
        "total": int(among("").sum()),
        "court": counted(COURTS, np.bincount(filters.court[among("court")], minlength=len(COURTS))),
        "year": counted(range(1, len(years)), years[1:])[:12],
        "years": [[int(year), int(years[year])] for year in np.flatnonzero(years) if year],
        "case_type": [row | {"label": TYPES_BY_KEY[row["value"]].label} for row in counted(types, of_either(first, second, len(types)))],
        "case_type_group": counted(groups, of_either(group_of[first], group_of[second], len(groups))),
    }
    if count_outcomes:
        won_lost = np.bincount(filters.result[among("government_outcome")], minlength=len(RESULTS))
        counts["government_outcome"] = [row for row in counted(RESULTS, won_lost) if row["value"] in ("won", "lost")]
        return counts | {name: offer(filters, name, among(name), query) for name in (*LISTS, "country")}
    return counts  # a judge is named: what that judge's decisions are about is not summed up either


def offer(filters: Filters, name: str, kept: np.ndarray, query: str = "") -> list[dict[str, Any]]:
    """The choices shown under a filter before anything is typed in it."""
    if name == "country":
        counts = np.bincount(filters.country[kept & (filters.country >= 0)], minlength=len(filters.names["country"]))
        return [filters.label(name, int(n)) | {"count": int(counts[n])} for n in np.argsort(-counts, kind="stable")[:SHOWN] if counts[n]]
    said = {word[:5] for word in slug(query).split("_") if word}
    rows: list[dict[str, Any]] = []
    for n, count in filters.telling(name, kept):
        row = filters.label(name, n) | {"count": count}
        if name == "tag":
            words = [word for word in slug(row["label"]).split("_") if len(word) > 2]
            if all(word[:5] in said for word in words) or any(row["label"] == other["label"] for other in rows):
                continue  # what was searched for
        elif any(row["label"] == other["label"] for other in rows):
            row["label"] += f" ({row['detail']})"  # two decisions in one case: Mason, and Mason (2021 FCA 156)
        rows.append(row)
        if len(rows) == SHOWN:
            break
    return rows


def written_choice(typed: str) -> str:
    """What a typed word is picked as when it is not a tag: its words, to be looked for in the decisions' text. Empty when nothing
    searchable was typed."""
    words = re.sub(r"[,|]+", " ", typed or "").split()
    return TEXT_PREFIX + " ".join(words)[:60] if sum(len(word) for word in words) >= 2 else ""


def word_row(value: str, count: int | None = None) -> dict[str, Any]:
    """The choice that looks for a typed word in the decisions' text, shown under the tags that hold it."""
    row = {"value": value, "label": f"\u201c{value[len(TEXT_PREFIX):]}\u201d in the text", "detail": "any word, not only tags"}
    return row if count is None else row | {"count": count}


def matching(filters: Filters, name: str, typed: str, kept: np.ndarray, limit: int = 10) -> list[dict[str, Any]]:
    """The choices that hold what is typed, those most of the listed decisions have first. Judges come without a count."""
    words = fold_accents(typed).lower().split()
    needle = " ".join(words)
    if name == "judge":
        labels = [fold_accents(label).lower() for label in filters.names["judge"]]
        found = [n for n, label in enumerate(labels) if all(w in label for w in words)]
        return [{"value": filters.names["judge"][n], "label": filters.names["judge"][n]} for n in found[:limit]]
    if name == "country":
        counts = np.bincount(filters.country[kept & (filters.country >= 0)], minlength=len(filters.names["country"]))
        texts = [[fold_accents(label).lower()] for label in filters.names["country"]]
    elif name == "cites":
        counts = filters.tally("cites", kept)
        texts = [[title, citation.lower()] for title, citation in zip(filters.titles, filters.names["citation"])]
    elif name == "tag":
        counts = filters.tally("tag", kept)
        texts = [tag["folded"] for tag in filters.names["tag"]]
    else:
        counts = filters.tally("law", kept)
        texts = [[fold_accents(label).lower()] for label in filters.names["law"]]
        name_typed, section = split_law(typed)
        if section:
            key = resolve_instrument_key(name_typed, "FC") if name_typed else None
            aliases = [str(a).lower() for a in LEGISLATION_REGISTRY.get(key or "", {}).get("aliases", ())] or [name_typed.lower()]
            wanted = section.split("(")[0]
            texts = [[needle] if any(a in t[0] for a in aliases) and t[0].endswith(f"s. {wanted}") else [""] for t in texts]
    rows = []
    for n, forms in enumerate(texts):
        fit = max((2 if form == needle else 1 if form.startswith(needle) else 0 for form in forms if all(w in form for w in words)), default=None)
        if fit is not None and counts[n]:
            rows.append((-fit if name != "cites" else 0, -int(counts[n]), n))
    rows.sort()
    found = [filters.label(name, n) | {"count": -count} for _, count, n in rows[:limit]]
    if name == "tag" and (word := written_choice(typed)):
        mask = filters.written(word[len(TEXT_PREFIX):])
        if mask is not None:
            found.append(word_row(word, int((mask & kept).sum())))
    return found


_lock = threading.Lock()
_state: dict[str, Any] = {"folder": None, "filters": None, "checked": 0.0, "fresh": False}


def _open(folder: str) -> Filters | None:
    for build in sorted((p.parent for p in Path(folder).glob("filters-*/filters.json")), reverse=True):
        try:
            return Filters(build)
        except (OSError, ValueError, KeyError):
            continue
    return None


def current(db: Any) -> Filters | None:
    """The newest finished build, or None when there is none or the database has moved on since it was made."""
    folder = os.getenv("ILIT_SEARCH_INDEX_DIR", "").strip()
    if not folder:
        return None
    with _lock:
        if _state["folder"] != folder:
            _state.update(folder=folder, filters=_open(folder), checked=0.0, fresh=False)
        filters = _state["filters"]
        if filters is not None and (not _state["checked"] or time.monotonic() - _state["checked"] > RECHECK_SECONDS):
            stored = stored_now(db)
            _state.update(checked=time.monotonic(), fresh=stored == filters.names["stored"])
            if not _state["fresh"]:
                logging.getLogger(__name__).warning("the filter files were made from other data (%s, now %s): build them again", filters.names["stored"], stored)
        return filters if _state["fresh"] else None


def warm(db: Any) -> None:
    """Reads the files, and what is worked out from them once, before the first visitor needs them."""
    if filters := current(db):
        everything = np.arange(filters.size)
        facets(filters, everything, {}, "", True)
        filters.titles, filters.topic_numbers, filters.tag_number  # noqa: B018
