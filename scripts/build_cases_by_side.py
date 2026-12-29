#!/usr/bin/env python3
"""Write the file behind the Cases by side pages (backend/cases_by_side.py) from the finished list of citations by side.

The list is made offline, once: rules find the sentences where a judge says that a side cites a case and sort them by issue, and one
reading by AI checks and completes the sorting. This script does none of that. It reads the list (one JSON line for each citation,
after a first line with the areas, issues, points and cited cases), adds the counts and the search tables, and writes one file.
No database and no network. The list holds sentences of decisions, so it never goes into the repository.

    python scripts/build_cases_by_side.py --entries cases_by_side_entries.jsonl.gz --out D:\\ilit_search_index
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.cases_by_side import GOVERNMENT, INDIVIDUAL, JUDGE, SCHEMA, SIDES_VERSION, Sides, fold, slug_of  # noqa: E402

LEAST_FOR_AN_ISSUE = 3  # decisions, both sides together; an issue with fewer is left out
LEAST_FOR_A_POINT = 2  # a point with fewer is shown with the other cases on its issue


def build(head: dict[str, Any], entries: Iterable[dict[str, Any]], path: Path) -> dict[str, Any]:
    """Write the file and return what it holds. It appears under its own name only when it is finished."""
    entries = list(entries)
    releases: dict[Any, set[int]] = defaultdict(set)
    for e in entries:
        if e["side"] not in (INDIVIDUAL, GOVERNMENT, JUDGE):
            raise ValueError(f"not a side: {e['side']}")
        if e["side"] != JUDGE:
            area, issue = e["issue"]
            for key in ((area, issue), (area, issue, e["side"]), (area, issue, "point", e["point"]), ("case", e["cited"], e["side"])):
                releases[key].add(e["release"])
    unfinished = path.with_suffix(".part")
    unfinished.unlink(missing_ok=True)
    db = sqlite3.connect(unfinished)
    db.executescript(SCHEMA)
    issues: dict[tuple[int, int], int] = {}
    points: dict[tuple[int, int, int], int] = {}
    for a, area in enumerate(head["areas"]):
        for i, issue in enumerate(area["issues"]):
            if len(releases[a, i]) < LEAST_FOR_AN_ISSUE:
                continue
            n = issues[a, i] = len(issues) + 1
            db.execute("INSERT INTO issues VALUES (?, ?, ?, ?, ?, ?)", (n, slug_of(issue["name"]), area["name"], issue["name"], len(releases[a, i, INDIVIDUAL]), len(releases[a, i, GOVERNMENT])))
            db.execute("INSERT INTO issues_text (rowid, name, points) VALUES (?, ?, ?)", (n, f"{area['name']} {issue['name']}", " ".join(issue["points"])))
            for p, name in enumerate(issue["points"]):
                if len(releases[a, i, "point", p]) >= LEAST_FOR_A_POINT:
                    points[a, i, p] = len(points) + 1
                    db.execute("INSERT INTO points VALUES (?, ?, ?)", (points[a, i, p], n, name))
    kept = [e for e in entries if tuple(e["issue"]) in issues]
    known = {case["id"]: case for case in head["cited"]}
    for n in sorted({e["cited"] for e in kept}):
        case = known[n]
        db.execute(
            "INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (n, case["name"], fold(f"{case['name']} {case['title']}"), case["title"], case["citation"], case["day"], len(releases["case", n, INDIVIDUAL]), len(releases["case", n, GOVERNMENT])),
        )
    for n, e in enumerate(kept, 1):
        a, i = e["issue"]
        db.execute(
            "INSERT INTO uses VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (n, issues[a, i], points.get((a, i, e["point"])), e["side"], e["note"], e["cited"], e["decision"], e["release"], e["title"], e["citation"], e["paragraph"], e["day"],
             e["before"], e["cite"], e["after"], e["label"], json.dumps(e["cited_paragraphs"]), e["fit"], e.get("decisions")),
        )
        if e["side"] != JUDGE:
            db.execute("INSERT INTO uses_text (rowid, sentence) VALUES (?, ?)", (n, f"{e['before']} {e['after']}"))
    sided = [e for e in kept if e["side"] != JUDGE]
    about = {
        "sides_version": SIDES_VERSION, "made": head["made"], "newest": head["newest"], "decisions_read": head["decisions_read"], "uses": len(sided), "decisions": len({e["decision"] for e in sided}),
        "individual": sum(e["side"] == INDIVIDUAL for e in sided), "government": sum(e["side"] == GOVERNMENT for e in sided), "judges": len(kept) - len(sided),
        "issues": len(issues), "points": len(points), "cases": len({e["cited"] for e in kept}),
    }
    db.executemany("INSERT INTO about VALUES (?, ?)", [(name, json.dumps(value)) for name, value in about.items()])
    db.commit()
    db.execute("VACUUM")
    db.close()
    os.replace(unfinished, path)
    return about


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--entries", type=Path, required=True, help="the finished list (.jsonl.gz)")
    parser.add_argument("--out", type=Path, required=True, help="the folder of the search files (ILIT_SEARCH_INDEX_DIR)")
    args = parser.parse_args()
    with gzip.open(args.entries, "rt", encoding="utf-8") as lines:
        head = json.loads(next(lines))
        path = args.out / f"sides-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
        about = build(head, map(json.loads, lines), path)
    Sides(path).close()
    print(json.dumps(about, indent=1))
    print(f"DONE {path} ({path.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
