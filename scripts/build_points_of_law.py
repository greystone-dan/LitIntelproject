#!/usr/bin/env python
"""Write the file behind the Points of law pages (backend/points_of_law.py): each paragraph that Federal Court immigration rulings
rely on, what the judges who cite it say it stands for, and who won those rulings.

Reads the site database only (a read-only transaction) and writes one new file of about 60 MB, points-<date>.sqlite, beside the
search files. No model and no network. Run it after new decisions are added or a new run of the citations, links, pinpoints or
outcomes is stored, then restart the site.

    python scripts/build_points_of_law.py --site-dir C:\\ilit\\app --out D:\\ilit_search_index
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import v3_read  # noqa: E402
from backend.batch_safety import lower_process_priority, make_limited_engine  # noqa: E402
from backend.ingest_v2 import store  # noqa: E402
from backend.point_statements import Choice, Said, choose, names_in, names_someone, of_review, reads_whole, said_of, telling_words, words  # noqa: E402
from backend.points_of_law import NOT_REVIEW, POINTS_VERSION, REVIEW_BEFORE_VAVILOV, REVIEW_TODAY, SCHEMA, Points  # noqa: E402

FEWEST = 3  # rulings that must cite a paragraph before it is a point
WIDEST = 4  # a citation of more paragraphs than this ("paras 85-101") does not say what any one of them stands for
VOICES = 250  # rulings read to choose the wording of a much-cited paragraph: the newest
LEAST = 0.55  # score below which no wording is good enough to show
SAME = 0.62  # how alike two paragraphs must be, in what they are cited for, to be one point
OTHER_WORDINGS = 4
BATCH = 400
TO_READ = 60  # random points written to a list for a person to read before the restart
VAVILOV = date(2019, 12, 19)

IMMIGRATION_SQL = text(
    f"SELECT m.case_id FROM {v3_read._LATEST_DETAILS} m JOIN public.cases c ON c.id = m.case_id "
    "WHERE c.court = 'FC' AND (m.fields -> 'docket')::text ~* 'IMM[^a-z0-9]{0,4}[0-9]' ORDER BY m.case_id"
)
CASES_SQL = text("SELECT id, title, citation, court, date FROM public.cases WHERE court IN ('FC', 'FCA', 'SCC')")
CITES_SQL = text(
    "SELECT cc.source_case_id, cc.paragraph_index, cc.offset_start, cc.offset_end, r.target_case_id, pp.found, pp.status "
    "FROM ingest_v2.case_citations cc "
    f"{v3_read.cit_current('cc')} "
    "LEFT JOIN LATERAL (SELECT x.resolution_id, x.target_case_id, x.resolution FROM ingest_v2.case_citation_resolutions x "
    f"WHERE x.cite_id = cc.cite_id AND x.resolve_run_id = {v3_read.RES_IDS} ORDER BY x.resolve_run_id DESC, x.part_seq LIMIT 1) r ON r.resolution = 'resolved' "
    "LEFT JOIN LATERAL (SELECT y.found, y.status FROM ingest_v2.case_citation_pinpoints y "
    "WHERE y.pin_run_id = ANY(ARRAY(SELECT generate_series(1, (SELECT max(pin_run_id) FROM ingest_v2.case_citation_pinpoints)))) "
    "AND y.resolution_id = r.resolution_id ORDER BY y.pin_run_id DESC LIMIT 1) pp ON true "
    "WHERE cc.source_case_id = ANY(:ids) AND cc.kind IN ('case', 'case_short', 'case_name', 'neutral') AND cc.paragraph_index IS NOT NULL "
    "ORDER BY cc.source_case_id, cc.paragraph_index, cc.offset_start"
)
PARAGRAPHS_SQL = text(
    "SELECT v.case_id, p.paragraph_index, p.number, p.start_offset, p.text FROM ingest_v2.case_current v "
    "JOIN ingest_v2.paragraphs p ON p.version_id = v.version_id WHERE v.case_id = ANY(:ids) ORDER BY v.case_id, p.paragraph_index"
)
CITED_SQL = text(
    "SELECT v.case_id, p.number, p.text FROM ingest_v2.case_current v JOIN ingest_v2.paragraphs p ON p.version_id = v.version_id "
    "WHERE v.case_id = ANY(:ids) AND p.number IS NOT NULL ORDER BY v.case_id, p.paragraph_index"
)


@dataclass
class Case:
    title: str
    citation: str
    court: str
    day: date | None


@dataclass
class Citing:
    """One paragraph of a ruling and the citations in it."""

    case_id: int
    number: int | None
    body: str
    cites: list[tuple[int, int]]  # where each citation stands
    pins: list[tuple[int, int, int, list[int]]]  # those that name paragraphs: start, end, case cited, paragraphs


@dataclass
class Voice:
    case_id: int
    number: int | None
    said: Said | None


@dataclass
class Point:
    case_id: int
    number: int
    voices: list[Voice]
    paragraph: str = ""
    choices: list[Choice] = field(default_factory=list)
    group: int = -1


def gather(paragraphs: Iterable[Citing]) -> dict[tuple[int, int], list[Voice]]:
    """For each cited paragraph, one voice per ruling that cites it: the citation with the most to say."""
    found: dict[tuple[int, int], dict[int, Voice]] = defaultdict(dict)
    for citing in paragraphs:
        for start, end, target, numbers in citing.pins:
            if target == citing.case_id or not 1 <= len(numbers) <= WIDEST:
                continue
            said = said_of(citing.body, citing.cites, start, end)
            for number in numbers:
                held = found[target, number].get(citing.case_id)
                if held is None or (said and (held.said is None or (held.said.party and not said.party))):
                    found[target, number][citing.case_id] = Voice(citing.case_id, citing.number, said)
    return {key: list(voices.values()) for key, voices in found.items()}


def about_review(statement: str, day: date | None) -> int:
    """Whether a point is about the standard of review, and then whether it was stated before Vavilov, 2019 SCC 65, changed it."""
    if not of_review(statement):
        return NOT_REVIEW
    return REVIEW_TODAY if day and day >= VAVILOV else REVIEW_BEFORE_VAVILOV


def unlike(text_a: str, text_b: str) -> bool:
    a, b = words(text_a), words(text_b)
    return len(a & b) < 0.6 * max(1, min(len(a), len(b)))


def group(points: list[Point], rarity: Callable[[str], float]) -> None:
    """Paragraphs cited for the same thing become one point, named after the paragraph most rulings cite."""
    number: dict[str, int] = {}
    held: list[tuple[int, int, float]] = []
    for n, point in enumerate(points):
        profile: Counter[str] = Counter()
        said = [words(v.said.text) for v in point.voices[:VOICES] if v.said and not v.said.party]
        for one in said:
            profile.update(one)
        best = words(point.choices[0].text)
        for word in set(profile) | best:
            share = 0.5 * profile[word] / max(1, len(said)) + (0.5 if word in best else 0.0)
            if share >= 0.12:
                held.append((n, number.setdefault(word, len(number)), share * rarity(word)))
    table = np.zeros((len(points), len(number)), dtype=np.float32)
    rows, columns, values = zip(*held)
    table[list(rows), list(columns)] = values
    table /= np.maximum(np.linalg.norm(table, axis=1, keepdims=True), 1e-9)
    for n in sorted(range(len(points)), key=lambda n: -len(points[n].voices)):
        if points[n].group < 0:
            points[n].group = n
            for other in np.flatnonzero(table @ table[n] >= SAME):
                if points[other].group < 0:
                    points[other].group = n


def build(
    cases: dict[int, Case], paragraphs: Iterable[Citing], cited: Callable[[set[tuple[int, int]]], dict[tuple[int, int], str]], results: dict[int, str], rulings: int,
    out: Path, done: Callable[[str], None] = lambda what: None,
) -> dict[str, Any]:
    found = {key: voices for key, voices in gather(paragraphs).items() if len(voices) >= FEWEST and key[0] in cases}
    done(f"{len(found):,} paragraphs cited by {FEWEST} or more rulings")
    for voices in found.values():
        voices.sort(key=lambda v: (cases[v.case_id].day or date.min, v.case_id), reverse=True)
    texts = cited(set(found))
    rarity = telling_words(words(v.said.text) for voices in found.values() for v in voices[:5] if v.said)
    points: list[Point] = []
    for key in sorted(found):
        point = Point(*key, found[key], texts.get(key, ""))
        read = [v.said and replace(v.said, party=v.said.party or names_someone(v.said.text, names_in(cases[v.case_id].title))) for v in point.voices[:VOICES]]
        ranked = [c for c in choose(read, point.paragraph, rarity, range(min(10, len(read)))) if c.score >= LEAST]
        for choice in ranked:
            if len(point.choices) <= OTHER_WORDINGS and all(unlike(choice.text, c.text) for c in point.choices):
                point.choices.append(choice)
        if point.choices and point.paragraph:
            points.append(point)
    if not points:
        raise SystemExit("STOP: no points were found. Nothing was written.")
    group(points, rarity)
    done(f"{len(points):,} points with a clear wording, {len({p.group for p in points}):,} different ones")

    unfinished = out.with_suffix(".part")
    unfinished.unlink(missing_ok=True)
    db = sqlite3.connect(unfinished)
    db.executescript(SCHEMA)
    decided = Counter(results.values())
    newest = max((c.day for c in cases.values() if c.day), default=date.min)
    for n, point in enumerate(points):
        case = cases[point.case_id]
        ends = Counter(results.get(v.case_id, "") for v in point.voices)
        days = [cases[v.case_id].day for v in point.voices if cases[v.case_id].day]
        recent = sum(1 for day in days if (newest - day).days <= 365)
        best = point.voices[point.choices[0].by]
        db.execute(
            "INSERT INTO points VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (n, point.group, point.case_id, point.number, case.title, case.citation, case.court, case.day.year if case.day else None, point.choices[0].text, best.case_id, best.number,
             cases[best.case_id].citation, len(point.voices), ends["won"], ends["lost"], ends["mixed"], recent, min(days).year if days else None, max(days).year if days else None, about_review(point.choices[0].text, case.day)),
        )
        for choice in point.choices[1:]:
            voice = point.voices[choice.by]
            db.execute("INSERT INTO wordings VALUES (?,?,?,?,?)", (n, choice.text, voice.case_id, voice.number, cases[voice.case_id].citation))
        for voice in point.voices:
            citing = cases[voice.case_id]
            db.execute(
                "INSERT INTO rulings VALUES (?,?,?,?,?,?,?,?)",
                (n, voice.case_id, voice.number, citing.title, citing.citation, citing.day.isoformat() if citing.day else None, results.get(voice.case_id) or None, voice.said.text if voice.said and not voice.said.party and reads_whole(voice.said.text) else None),
            )
        db.execute(
            "INSERT INTO points_text (rowid, statement, wordings, paragraph, name) VALUES (?,?,?,?,?)",
            (n, point.choices[0].text, " ".join(c.text for c in point.choices[1:]), point.paragraph, f"{case.title} {case.citation}"),
        )
    about = {
        "points_version": POINTS_VERSION, "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rulings": rulings, "won": decided["won"], "lost": decided["lost"],
        "mixed": decided["mixed"], "points": len(points), "groups": len({p.group for p in points}), "newest": newest.isoformat(), "fewest": FEWEST,
    }
    db.executemany("INSERT INTO about VALUES (?,?)", [(name, json.dumps(value)) for name, value in about.items()])
    db.execute("INSERT INTO points_text (points_text) VALUES ('optimize')")
    db.commit()
    db.execute("VACUUM")
    db.close()
    unfinished.replace(out)  # the site ignores an unfinished file
    Points(out).close()  # readable by the site
    return about


def write_sample(built: Path, sample: Path) -> None:
    """Random points that the search can show, with the whole paragraph, for a person to read."""
    db = sqlite3.connect(built)
    rows = db.execute(
        "SELECT p.statement, p.said_citation, p.said_paragraph, p.title, p.citation, p.paragraph, p.rulings, p.won, p.lost, t.paragraph FROM points p JOIN points_text t ON t.rowid = p.id "
        f"WHERE p.grouped = p.id AND p.review < {REVIEW_BEFORE_VAVILOV} ORDER BY p.id"
    ).fetchall()
    db.close()
    with sample.open("w", newline="", encoding="utf-8-sig") as file:
        out = csv.writer(file)
        out.writerow("statement,said in,said in paragraph,decision,citation,paragraph,rulings,government won,individual won,whole paragraph".split(","))
        out.writerows(random.sample(rows, min(TO_READ, len(rows))))


def read_rulings(db: Any, ids: list[int], done: Callable[[str], None]) -> Iterator[Citing]:
    misplaced = 0
    for at in range(0, len(ids), BATCH):
        batch = ids[at : at + BATCH]
        cites: dict[tuple[int, int], list[Any]] = defaultdict(list)
        for row in db.execute(CITES_SQL, {"ids": batch}):
            cites[int(row[0]), int(row[1])].append(row)
        for case_id, index, number, start, body in db.execute(PARAGRAPHS_SQL, {"ids": batch}):
            rows = cites.pop((int(case_id), int(index)), None)
            if not rows:
                continue
            inside = [r for r in rows if start <= r[2] < start + len(body)]
            misplaced += len(rows) - len(inside)
            yield Citing(
                int(case_id), number, body, [(r[2] - start, r[3] - start) for r in inside],
                [(r[2] - start, r[3] - start, int(r[4]), [int(n) for n in r[5]]) for r in inside if r[4] is not None and r[5] and r[6] in ("ok", "partly_missing")],
            )
        misplaced += sum(len(rows) for rows in cites.values())
        if at // BATCH % 10 == 9:
            done(f"{at + len(batch):,} of {len(ids):,} rulings read")
    done(f"all rulings read; {misplaced:,} citations stood outside their stored paragraph and were left out")


def cited_paragraphs(db: Any, wanted: set[tuple[int, int]]) -> dict[tuple[int, int], str]:
    ids, out = sorted({case_id for case_id, _ in wanted}), {}
    for at in range(0, len(ids), BATCH):
        for case_id, number, body in db.execute(CITED_SQL, {"ids": ids[at : at + BATCH]}):
            if (int(case_id), int(number)) in wanted:
                out.setdefault((int(case_id), int(number)), body)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site-dir")
    parser.add_argument("--database-url")
    parser.add_argument("--out", required=True, help="the folder ILIT_SEARCH_INDEX_DIR names; a new file is made inside it")
    args = parser.parse_args()
    began = time.time()

    def done(what: str) -> None:
        print(f"{what} ({time.time() - began:.0f} s)", flush=True)

    print("priority:", lower_process_priority())
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    engine = make_limited_engine(url, statement_timeout_ms=600_000, idle_in_transaction_ms=600_000, application_name="ilit-points-of-law")
    out = Path(args.out) / datetime.now().strftime("points-%Y%m%d-%H%M%S.sqlite")
    with engine.connect() as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        about = build_from(db, out, done)
    sample = out.with_name(out.stem + "-to-read.csv")
    write_sample(out, sample)
    print(json.dumps(about, indent=1))
    print(f"{TO_READ} random points to read: {sample}")
    print(f"DONE: {out} ({out.stat().st_size / 1e6:.0f} MB) in {time.time() - began:.0f} s. The site uses it from its next start.")


def build_from(db: Any, out: Path, done: Callable[[str], None]) -> dict[str, Any]:
    cases = {int(i): Case(title or "", citation or "", court, day) for i, title, citation, court, day in db.execute(CASES_SQL)}
    ids = [int(row[0]) for row in db.execute(IMMIGRATION_SQL) if int(row[0]) in cases]
    listed = set(ids)
    results = {int(i): result for i, result in db.execute(text(f"SELECT w.case_id, w.result FROM {v3_read.government_results(db)} w WHERE w.result IS NOT NULL")) if int(i) in listed}
    done(f"{len(cases):,} decisions, {len(ids):,} Federal Court immigration rulings, {len(results):,} with a known result")
    return build(cases, read_rulings(db, ids, done), lambda wanted: cited_paragraphs(db, wanted), results, len(ids), out, done)


if __name__ == "__main__":
    main()
