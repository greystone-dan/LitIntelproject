#!/usr/bin/env python
"""Write the files behind the search filters (backend/filter_index.py): what every FC, FCA and SCC decision can be filtered by.

Reads the site database only (a read-only transaction) and writes one new folder of about 20 MB, filters-<date>, beside the
ranking files. No model and no network. Run it after new decisions are added or a new run of the citations, laws, tags,
outcomes or details is stored, then restart the site; until then the site answers with its slower database filters.

    python scripts/build_filter_index.py --site-dir C:\\ilit\\app --out D:\\ilit_search_index
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import decision_results, v3_read  # noqa: E402
from backend.batch_safety import lower_process_priority, make_limited_engine  # noqa: E402
from backend.case_types.taxonomy import TAXONOMY_VERSION, TYPES_BY_KEY  # noqa: E402
from backend.filter_index import COURTS, FILTERS_VERSION, NOT_SUGGESTED, RESULTS, RULINGS, Filters, result_topic_names, slug, stored_now  # noqa: E402
from backend.ingest_v2 import store  # noqa: E402
from backend.ingest_v2.constitution import CHARTER_LAW_ID  # noqa: E402
from backend.ingest_v2.tag_nesting import TAG_FILES, Home, Nesting, homes  # noqa: E402
from backend.statutes import LEGISLATION_REGISTRY  # noqa: E402

ABOUT_PARAGRAPHS = 2  # a decision deals with a topic that stands in this many paragraphs, or in a heading
# One repeated word is a poor sign of these ("hardship" of moving elsewhere, "mental health", "the rule of law"): two of their words must stand together.
NEED_COMPANY = ("issue.humanitarian_and_compassionate_relief", "issue.charter_and_constitutional_issues")
COUNTRY_PARAGRAPHS = 3  # without a "citizen of", a decision's country is the one named in most paragraphs, if in this many
# Where a hit stands that is in no paragraph. Before the first paragraph come the cover page and, after it, a headnote or an overview:
# each 1,500 characters count as one paragraph. The pages after the reasons (lawyers, statutes, signature) count for nothing.
CLOSING, COVER, STRETCHES, STRETCH = 0xFFFFF, 0xFFFFE, 1_000, 1_500
LAST_PARAGRAPH = COVER - STRETCHES
CLOSING_PARTS = ("back_matter", "signature", "appendix", "tail")
OF_THE_PROCEEDING = ("proceeding.", "actor.parties_and_participants.self_represented_litigant")
OWN_SHARE = 0.5  # a topic found mostly through the topics below it is a heading of the vocabulary, not a choice to offer
NOT_COUNTRIES = ("place.canad", "place.north_america.canada")
# Courts name these for their law and their judgments, so naming one says nothing about the person.
NAMED_FOR_THEIR_LAW = {"United States", "United Kingdom", "France", "Australia", "New Zealand"}
UNKNOWN_DAY = -(10**6)

CASES_SQL = text("SELECT id, court, date, title, citation, SUBSTRING(title FROM 'Canada [(]([^)]*)[)]') AS minister FROM public.cases WHERE court = ANY(:courts) ORDER BY id")
JUDGES_SQL = text(
    "SELECT m.case_id, coalesce(m.fields -> 'author' -> 0 ->> 'value', m.fields -> 'panel_judge' -> 0 ->> 'value', m.fields -> 'header_judge' -> 0 ->> 'value', "
    f"m.fields -> 'back_judge' -> 0 ->> 'value', m.fields -> 'panel_member' -> 0 ->> 'value') FROM {v3_read._LATEST_DETAILS} m"
)
TYPES_SQL = text("SELECT case_id, primary_type, second_type FROM public.case_type_labels WHERE taxonomy_version = :taxonomy AND status = 'classified'")
OTHER_LAW_SQL = text("SELECT case_id FROM public.case_type_labels WHERE taxonomy_version = :taxonomy AND status = 'not_immigration'")
CITES_SQL = text(
    "SELECT DISTINCT r.source_case_id, r.target_case_id FROM ingest_v2.case_citation_resolutions r "
    f"{v3_read.res_current('r', whole_table=True)} WHERE r.resolution = 'resolved' AND r.source_case_id <> r.target_case_id AND r.resolve_run_id = {v3_read.RES_IDS}"
)
LAWS_SQL = text(
    "SELECT DISTINCT s.source_case_id, s.law_id, coalesce(s.address, '') FROM ingest_v2.statute_refs s "
    f"JOIN (SELECT source_case_id, max(run_id) AS run_id FROM ingest_v2.statute_refs WHERE run_id IN {v3_read.FIN_STAT} GROUP BY source_case_id) m "
    "ON m.source_case_id = s.source_case_id AND m.run_id = s.run_id WHERE s.link_status = 'linked' AND NOT s.held_out AND s.law_id IS NOT NULL"
)
ACTS_SQL = text("SELECT law_id, instrument_key, title, short_title FROM ingest_v2.law_versions ORDER BY law_id, version_id")
TAGS_SQL = text(
    "SELECT h.source_case_id, h.topic_key, h.paragraph_index, h.in_heading, h.part_kind, h.offset_start FROM ingest_v2.tag_hits h "
    f"JOIN {v3_read.CUR_TAG} cur ON cur.source_case_id = h.source_case_id AND cur.run_id = h.run_id WHERE h.context IS NULL"
)
# "a citizen of Sri Lanka", "nationals of the United States": the capitalized words after it
CITIZEN_OF = r"\m(?:citizens?|nationals?|natives?) (?:of|from) (?:the )?([[:upper:]][^ .,;:()]+(?: (?:and |of )?[[:upper:]][^ .,;:()]+){0,3})"
CITIZENS_SQL = text(
    "SELECT v.case_id, substring(p.text FROM :citizen_of) FROM ingest_v2.case_current v "
    "JOIN ingest_v2.paragraphs p ON p.version_id = v.version_id AND p.paragraph_index < 60 WHERE p.text ~ :citizen_of ORDER BY v.case_id, p.paragraph_index"
)


def results_sql(db: Any) -> str:
    """Who won, for the government: the decisions where that is known."""
    return f"SELECT w.case_id, w.result FROM {v3_read.government_results(db)} w WHERE w.result IS NOT NULL"


def rulings_sql(db: Any) -> str:
    """What the court did with what was before it, in the words of the search filter."""
    return f"SELECT o.case_id, {decision_results.sql_filter_word('o')} FROM {decision_results.results_table(db)} o"


def topic_tree(nesting: Nesting | None = None) -> tuple[list[dict[str, object]], list[list[int]]]:
    """The topics of the vocabulary, and for each place of a tag its topic and the topics above it. The tags themselves are single
    wordings ("IFA"); the topic says what a wording is about ("Internal flight alternative"), and one above it covers those below.
    Where a wording stands in a given decision is for backend/ingest_v2/tag_nesting.py to say."""
    nesting = nesting or Nesting.of_vocabulary()
    topics: dict[str, dict[str, object]] = {}
    with (TAG_FILES / "old_topics.tsv").open(encoding="utf-8") as rows:
        next(rows)
        for line in rows:
            key, path, _, _, _, flags = (line.rstrip("\n").split("\t") + [""] * 6)[:6]
            names = path.split(" > ")
            topics[key] = {"key": key, "name": names[-1], "under": names[-2] if len(names) > 2 else "", "broad": "broad" in flags or key.count(".") == 0, "wordings": []}
    number = {key: n for n, key in enumerate(topics)}
    above = {key: [number[up] for up in (key.rsplit(".", cut)[0] for cut in range(key.count(".") + 1)) if up in number and "." in up] for key in topics}
    for home in homes():
        for key in dict.fromkeys((home.topic, home.otherwise)):
            if key in number:
                topics[key]["wordings"].append(home.wording)  # type: ignore[attr-defined]
    return list(topics.values()), [(above[key] or [number[key]]) if key in number else [] for key in nesting.topic_of]


def act_names(rows: Iterable[tuple[str, str | None, str, str | None]]) -> dict[str, dict[str, object]]:
    """Each stored law: what it is called on the site and every name it can be found by."""
    known: dict[str, tuple[str, ...]] = {CHARTER_LAW_ID: ("Charter",)}
    for entry in LEGISLATION_REGISTRY.values():
        source = str(entry.get("source_url") or "").rstrip("/").split("/")
        if len(source) > 2 and source[-2] in ("acts", "regulations"):
            known.setdefault("/".join(source[-2:]), tuple(entry["aliases"]))
    acts: dict[str, dict[str, object]] = {}
    for law_id, key, title, short_title in rows:
        act = acts.setdefault(law_id, {"id": law_id, "keys": [], "titles": [], "label": ""})
        aliases = LEGISLATION_REGISTRY[key]["aliases"] if key in LEGISLATION_REGISTRY else known.get(law_id, ())
        act["label"] = str(aliases[0]) if aliases else " ".join((short_title or title).split())
        act["keys"] = sorted({*act["keys"], *([key] if key else [])})  # type: ignore[misc]
        act["titles"] = sorted({*act["titles"], title.lower(), *([short_title.lower()] if short_title else [])})  # type: ignore[misc]
    return acts


def grouped(owner: np.ndarray, value: np.ndarray, size: int) -> tuple[np.ndarray, np.ndarray]:
    """Pairs as (where each owner's values start, the values), each pair once."""
    pairs = np.unique(owner.astype(np.int64) << 32 | value.astype(np.int64))
    owners = (pairs >> 32).astype(np.int64)
    return np.r_[0, np.cumsum(np.bincount(owners, minlength=size))].astype(np.int64), (pairs & 0xFFFFFFFF).astype(np.int32)


def on_one_word(hits: np.ndarray, over: np.ndarray, topic_of: list[str]) -> np.ndarray:
    """The decisions and topics (as decision << 20 | topic) of NEED_COMPANY that rest on one word alone: the topic has no second
    word anywhere in the decision, and no other word of its subject stands in the same paragraph or the one before or after."""
    alone = [np.zeros(0, dtype=np.int64)]
    for subject in NEED_COMPANY:
        mine = hits[np.array([key == subject or key.startswith(subject + ".") for key in topic_of])[hits[:, 1]]]
        if not len(mine):
            continue
        around = np.concatenate([mine[:, 0] << 21 | mine[:, 2] + 1 + step for step in (0, -1, 1)])
        _, window = np.unique(around, return_inverse=True)
        lowest, highest = extremes(window, np.tile(mine[:, 1], 3))
        joined = (lowest != highest)[window[: len(mine)]]
        up = over[mine[:, 1]]
        row, level = np.nonzero(up >= 0)
        pairs, pair = np.unique(mine[row, 0] << 20 | up[row, level], return_inverse=True)
        lowest, highest = extremes(pair, mine[row, 1])
        alone.append(pairs[(lowest == highest) & (np.bincount(pair, joined[row]) == 0)])
    return np.concatenate(alone)


def extremes(group: np.ndarray, value: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The lowest and the highest value of each group, the groups numbered from 0: they differ where a group holds two values."""
    order = np.lexsort((value, group))
    ends = np.flatnonzero(np.diff(group[order], append=-1))
    return value[order][np.concatenate([[0], ends[:-1] + 1])], value[order][ends]


# A short form whose longer wordings filed under these topics mean something else: "ID card", "photo ID" and "national ID" are
# identity cards, not the Immigration Division, so they do not count for the tag "ID" (Daniel, 2027-01-01: yes to the change,
# after 165 decisions showed under "ID" through identity-card wordings alone).
OTHER_SENSE: dict[str, tuple[str, ...]] = {"ID": ("evidence.personal_documents.identity_cards",)}


def tag_list(vocabulary: list[Home]) -> tuple[list[dict[str, object]], list[list[int]]]:
    """The tags the Tag filter offers, one for each wording, and for each word of the vocabulary the tags it counts for: its own and
    every shorter tag whose words stand in it side by side. "Detention review" counts for "detention review", "detention" and
    "review". A tag that is found only in its own capitals ("IT") has to stand in the longer one in the same capitals. A wording
    filed under a topic that OTHER_SENSE names for a short form does not count for that short form."""
    with (TAG_FILES / "flat_terms.tsv").open(encoding="utf-8") as rows:
        next(rows)
        read = {tag: (mode, forms) for tag, _, mode, forms in (line.rstrip("\n").split("\t") for line in rows)}
    tags: dict[str, dict[str, object]] = {}
    number: dict[str, int] = {}
    any_capitals: dict[tuple[str, ...], set[int]] = {}
    own_capitals: dict[tuple[str, ...], set[int]] = {}
    forms_of: list[list[str]] = []
    for home in vocabulary:
        mode, more = read.get(home.tag, ("ci", ""))
        forms_of.append([home.wording, *filter(None, more.split("|"))])
        key = slug(home.wording)
        entry = tags.setdefault(key, {"key": key, "name": home.wording, "wordings": [], "offered": False})
        n = number.setdefault(key, len(number))
        entry["wordings"] = list(dict.fromkeys([*entry["wordings"], *forms_of[-1]]))  # type: ignore[misc]
        entry["offered"] = entry["offered"] or bool(home.topic and not home.flags and not home.topic.startswith(NOT_SUGGESTED))
        for form in forms_of[-1]:
            known, words = (any_capitals, form.lower()) if mode == "ci" else (own_capitals, form)
            known.setdefault(tuple(re.findall(r"\w+", words)), set()).add(n)
    for key in result_topic_names() & tags.keys():
        tags[key]["offered"] = False
    counts_for = []
    for home, forms in zip(vocabulary, forms_of):
        own = number[slug(home.wording)]
        found = {own}
        for form in forms:
            words = re.findall(r"\w+", form)
            for first in range(len(words)):
                for last in range(first + 1, len(words) + 1):
                    part = tuple(words[first:last])
                    found |= own_capitals.get(part, set()) | any_capitals.get(tuple(word.lower() for word in part), set())
        found -= {number[slug(short)] for short, topics in OTHER_SENSE.items() if slug(short) in number and home.topic.startswith(topics)} - {own}
        counts_for.append(sorted(found))
    return list(tags.values()), counts_for


def tags_of_decisions(hits: np.ndarray, counts_for: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    """Every decision with every tag it counts for, as two columns, from the words found in it (read_hits). One place is enough."""
    found = np.unique(hits[:, 0] << 32 | hits[:, 1])
    decision, word = found >> 32, found & 0xFFFFFFFF
    start = np.r_[0, np.cumsum([len(tags) for tags in counts_for])]
    size = np.diff(start)[word]
    at = np.repeat(start[word] - np.r_[0, np.cumsum(size)[:-1]], size) + np.arange(size.sum()) if len(word) else word
    return np.repeat(decision, size), np.concatenate([np.array(tags, dtype=np.int64) for tags in counts_for])[at]


def read_hits(rows: Iterable[tuple[int, str, int | None, bool, str | None, int]], place: dict[int, int], number: dict[str, int]) -> np.ndarray:
    """The tag hits (decision, tag, paragraph, in a heading, part of the decision, where it starts) as rows of three numbers: the
    decision, the word of the vocabulary and the spot where it stands (0 for a heading or the order)."""
    chunks: list[np.ndarray] = [np.zeros((0, 3), dtype=np.int64)]
    batch: list[tuple[int, int, int]] = []
    for case_id, tag, paragraph, in_heading, part, start in rows:
        at, word = place.get(case_id), number.get(tag)
        if at is None or word is None:
            continue
        spot = 0  # a heading, or the order
        if not in_heading:
            if paragraph is not None:
                spot = min(paragraph + 1, LAST_PARAGRAPH)
            elif part == "front_matter":
                spot = COVER - min(start // STRETCH, STRETCHES - 1)
            elif part in CLOSING_PARTS:
                spot = CLOSING
        batch.append((at, word, spot))
        if len(batch) >= 2_000_000:
            chunks.append(np.array(batch, dtype=np.int64))
            batch.clear()
    if batch:
        chunks.append(np.array(batch, dtype=np.int64))
    return np.concatenate(chunks)


def topics_and_countries(
    hits: np.ndarray, citizens: Iterable[tuple[int, str]], place: dict[int, int], other_law: Iterable[int] = (), nesting: Nesting | None = None
) -> tuple[list[dict[str, object]], np.ndarray, np.ndarray, list[str], np.ndarray]:
    """From the tag hits (read_hits): the topics each decision deals with, from the tags that stand under their topic there. And its
    country: the first that the decision says someone is a citizen of ("a citizen of Sri Lanka"), else the one it names most, but
    for the countries whose law the courts discuss. other_law: the decisions that are not about immigration."""
    hits = hits.copy()
    nesting = nesting or Nesting.of_vocabulary()
    topics, of_place = topic_tree(nesting)
    countries = [n for n, t in enumerate(topics) if str(t["key"]).startswith("place.") and str(t["key"]).count(".") == 2 and not str(t["key"]).startswith(NOT_COUNTRIES)]
    elsewhere = np.zeros(len(place), dtype=bool)
    elsewhere[[place[case_id] for case_id in other_law if case_id in place]] = True
    held_words, of_hit = np.unique(hits[:, 0] << 32 | hits[:, 1], return_inverse=True)
    hits[:, 1] = nesting.placed(held_words >> 32, held_words & 0xFFFFFFFF, elsewhere)[of_hit]
    hits = hits[hits[:, 1] >= 0]
    # The cover page and the pages after the reasons name cities, counsel and parties: they count for the proceeding alone.
    of_proceeding, of_a_place = (np.array([key.startswith(trees) for key in nesting.topic_of]) for trees in (OF_THE_PROCEEDING, "place."))
    hits[(hits[:, 2] > LAST_PARAGRAPH) & of_proceeding[hits[:, 1]], 2] = 0
    hits = hits[(hits[:, 2] < CLOSING) & ~((hits[:, 2] == COVER) & of_a_place[hits[:, 1]])]
    # The topic of each place, then those above it, as columns filled up with -1.
    levels = max(map(len, of_place))
    over = np.array([found + [-1] * (levels - len(found)) for found in of_place], dtype=np.int64)
    own = np.unique(hits[:, 0] << 20 | over[hits[:, 1], 0])  # decision and topic, where the decision holds one of the topic's own wordings
    spots = np.unique(np.concatenate([np.unique((hits[:, 0] << 40 | up << 20 | hits[:, 2])[up >= 0]) for up in over[hits[:, 1]].T]))
    pairs, first, times = np.unique(spots >> 20, return_index=True, return_counts=True)
    headed = (spots[first] & 0xFFFFF) == 0
    owner, topic = pairs >> 20, pairs & 0xFFFFF
    about = headed | ((times >= ABOUT_PARAGRAPHS) & ~np.isin(pairs, on_one_word(hits, over, nesting.topic_of)))
    held = np.bincount(topic, minlength=len(topics))
    direct = np.bincount(own & 0xFFFFF, minlength=len(topics))
    for n, entry in enumerate(topics):
        entry["broad"] = bool(entry["broad"] or direct[n] < OWN_SHARE * held[n])
    number = np.full(len(topics), -1)
    number[countries] = np.arange(len(countries))
    by_mention = np.array([n in countries and t["name"] not in NAMED_FOR_THEIR_LAW for n, t in enumerate(topics)])
    named = np.flatnonzero(by_mention[topic] & (times >= COUNTRY_PARAGRAPHS)) if len(topic) else np.zeros(0, dtype=np.int64)
    country = np.full(len(place), -1, dtype=np.int16)
    order = named[np.lexsort((times[named], owner[named]))]  # the most named one of each decision is written last
    country[owner[order]] = number[topic[order]]
    called = {wording.casefold(): number[n] for n in countries for wording in topics[n]["wordings"]}  # type: ignore[attr-defined]
    settled: set[int] = set()
    for case_id, said in citizens:
        at, words = place.get(case_id), said.split()
        if at is not None and at not in settled:
            found = next((called[name] for cut in range(len(words), 0, -1) if (name := " ".join(words[:cut]).casefold()) in called), None)
            if found is not None:
                settled.add(at)
                country[at] = found
    return topics, owner[about], topic[about], [str(topics[n]["name"]) for n in countries], country


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site-dir")
    parser.add_argument("--database-url")
    parser.add_argument("--out", required=True, help="the folder ILIT_SEARCH_INDEX_DIR names; a new folder is made inside it")
    args = parser.parse_args()
    began = time.time()
    print("priority:", lower_process_priority())
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    engine = make_limited_engine(url, statement_timeout_ms=600_000, idle_in_transaction_ms=600_000, application_name="ilit-filter-index")
    with engine.connect() as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        folder = build(db, Path(args.out) / datetime.now().strftime("filters-%Y%m%d-%H%M%S"), began)
    size = sum(f.stat().st_size for f in folder.iterdir()) / 1e6
    print(f"DONE: {folder} ({size:.0f} MB) in {time.time() - began:.0f} s. The site uses it from its next start.")


def build(db, folder: Path, began: float) -> Path:
    def done(what: str) -> None:
        print(f"{what} ({time.time() - began:.0f} s)", flush=True)

    names: dict[str, object] = {"filters_version": FILTERS_VERSION, "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "stored": stored_now(db)}
    cases = db.execute(CASES_SQL, {"courts": list(COURTS)}).all()
    size, place = len(cases), {int(row[0]): n for n, row in enumerate(cases)}
    if not size:
        raise SystemExit("STOP: no decisions were read. Nothing was written.")
    folder.mkdir(parents=True)

    def save(name: str, values: np.ndarray) -> None:
        np.save(folder / f"{name}.npy", values)

    def per_case(rows: Iterable[tuple[int, object]], known: dict[object, int], fill: int, dtype: type) -> np.ndarray:
        values = np.full(size, fill, dtype=dtype)
        for case_id, value in rows:
            if case_id in place and value in known:
                values[place[case_id]] = known[value]
        return values

    save("case_id", np.array([row[0] for row in cases], dtype=np.int64))
    save("court", np.array([COURTS.index(row[1]) for row in cases], dtype=np.uint8))
    save("day", np.array([row[2].toordinal() if row[2] else UNKNOWN_DAY for row in cases], dtype=np.int32))
    save("year", np.array([row[2].year if row[2] else 0 for row in cases], dtype=np.int16))
    names["title"], names["citation"] = [row[3] or "" for row in cases], [row[4] or "" for row in cases]
    save("result", per_case(db.execute(text(results_sql(db))), {r: n for n, r in enumerate(RESULTS) if r}, 0, np.uint8))
    save("ruling", per_case(db.execute(text(rulings_sql(db))), {r: n for n, r in enumerate(RULINGS) if r}, 0, np.uint8))
    judges = {int(c): " ".join(str(j).split()) for c, j in db.execute(JUDGES_SQL) if j and c in place}
    ministers = {int(row[0]): row[5] for row in cases if row[5]}
    for name, said in (("judge", judges), ("minister", ministers)):
        names[name] = sorted(set(said.values()), key=str.casefold)
        save(name, per_case(said.items(), {label: n for n, label in enumerate(names[name])}, -1, np.int32))
    names["case_type"] = list(TYPES_BY_KEY)
    types = db.execute(TYPES_SQL, {"taxonomy": TAXONOMY_VERSION}).all()
    for name, column in (("type_one", 1), ("type_two", 2)):
        save(name, per_case(((row[0], row[column]) for row in types), {t: n for n, t in enumerate(TYPES_BY_KEY)}, -1, np.int16))
    done(f"{size:,} decisions, {len(judges):,} with a judge, {len(types):,} with a case type")

    cites = np.array(db.execute(CITES_SQL).all(), dtype=np.int64).reshape(-1, 2)
    inside = np.array([[place.get(int(a), -1), place.get(int(b), -1)] for a, b in cites], dtype=np.int64).reshape(-1, 2)
    save("cited_by", np.bincount(inside[inside[:, 1] >= 0, 1], minlength=size).astype(np.int32))  # by decisions of any court
    inside = inside[(inside >= 0).all(axis=1)]
    for part, values in zip(("start", "value"), grouped(inside[:, 0], inside[:, 1], size)):
        save(f"cites_{part}", values)
    done(f"{len(inside):,} pairs of decisions")

    acts = act_names(db.execute(ACTS_SQL).all())
    references = [(place[c], law, address) for c, law, address in db.execute(LAWS_SQL) if c in place and law in acts]
    used = {law: n for n, law in enumerate(sorted({law for _, law, _ in references}))}
    provisions: dict[tuple[int, str], int] = {}
    sections: dict[str, int] = {}
    pinned = [(at, provisions.setdefault((used[law], address.lower()), len(provisions))) for at, law, address in references]
    listed: list[tuple[int, int]] = []
    for at, law, address in references:
        label = str(acts[law]["label"])
        listed.append((at, sections.setdefault(label, len(sections))))
        if address[:1].isdigit():
            listed.append((at, sections.setdefault(f"{label} s. {address.split('(')[0]}", len(sections))))
    names["act"] = [{k: acts[law][k] for k in ("id", "keys", "titles")} for law in used]
    names["provision"], names["law"] = list(provisions), list(sections)
    for name, pairs in (("provision", pinned), ("law", listed)):
        table = np.array(pairs, dtype=np.int64).reshape(-1, 2)
        for part, values in zip(("start", "value"), grouped(table[:, 0], table[:, 1], size)):
            save(f"{name}_{part}", values)
    done(f"{len(references):,} references to {len(used):,} laws")

    other_law = [int(row[0]) for row in db.execute(OTHER_LAW_SQL, {"taxonomy": TAXONOMY_VERSION})]
    hits = db.execution_options(stream_results=True, max_row_buffer=50_000).execute(TAGS_SQL)
    vocabulary = homes()
    nesting = Nesting(vocabulary)
    found = read_hits(hits, place, nesting.number)
    names["tag"], counts_for = tag_list(vocabulary)
    tagged, tag = tags_of_decisions(found, counts_for)
    for part, values in zip(("start", "value"), grouped(tagged, tag, size)):
        save(f"tag_{part}", values)
    done(f"{len(values):,} tags of decisions")
    names["topic"], owner, topic, names["country"], country = topics_and_countries(found, db.execute(CITIZENS_SQL, {"citizen_of": CITIZEN_OF}), place, other_law, nesting)
    save("country", country)
    for part, values in zip(("start", "value"), grouped(owner, topic, size)):
        save(f"topic_{part}", values)
    done(f"{len(topic):,} topics of decisions, {int((country >= 0).sum()):,} decisions with a country")
    # Written last: a folder without it is an unfinished build, which the site ignores.
    (folder / "filters.json").write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
    Filters(folder)  # readable by the site
    return folder


if __name__ == "__main__":
    main()
