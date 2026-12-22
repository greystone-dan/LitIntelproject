"""Learn, from the library's own decisions, which numbers and names belong to which library decision. Reads and writes local files only.

Usage:
    python scripts/build_case_reference_tables.py CASES.csv [--out backend/ingest_v2/case_reader/data] [--workers 4]

CASES.csv needs id, court, citation, secondary_citation, title, date, docket_number, full_text (FC, FCA and SCC). Four tables come out,
and hold only names, numbers and counts, never the words of a decision:
  known_numbers.csv      second report numbers printed beside a library number: "174 DLR4TH 193" is 1999 2 SCR 817
  known_case_names.csv   full names printed beside the numbers of one case in 95% of cases or more. The case can be one the library does not
                         hold ("Rasaratnam v. Canada", 1991 CANLII 13517): the linker then says which court decided it
  second_names.csv       a name two or more decisions print beside a library number although the library title is another one
  known_short_names.csv  short names ("Dunsmuir") that two or more decisions define, nine in ten for the same case
Reading the whole library takes about 15 minutes on four cores.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Iterable, Iterator

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ingest_v2.case_reader import read_cases
from backend.ingest_v2.case_reader.known import DATA
from backend.ingest_v2.case_reader.links import Library, form_possible, name_fits, name_key
from backend.ingest_v2.case_reader.numbers import COURTS

DOCKET = re.compile(r"^(?:IMM|T|A|DES|ITA|GST)-")
NEUTRAL = re.compile(r"\d{4} (?:SCC|FCA|FC|FCT) \d+$")
MIN_DECISIONS = 2       # a table line needs this many decisions
NAME_SHARE = 0.95       # full names
SHORT_SHARE = 0.90      # short names
NUMBER_SHARE = 0.80     # second numbers

Seen = tuple[int, list[tuple[str | None, str, list[str], list[str]]]]      # decision id, [(name, style, keys, short names)]


def read_one(row: dict) -> Seen:
    r = read_cases(row["full_text"], row["court"], row["title"], row["citation"])
    return int(row["id"]), [(a.name, a.style, list(a.keys), list(a.aliases)) for a in r.authorities if a.keys]


def same_case(lists: list[list[str]]) -> list[list[list[str]]]:
    """Number lists printed for one name, put together when they share a number: "[1992] 1 FC 706, 140 NR 138" and "140 NR 138"."""
    groups: list[tuple[set[str], list[list[str]]]] = []
    for keys in lists:
        if not keys:
            continue
        touching = [g for g in groups if g[0] & set(keys)]
        merged = (set(keys).union(*(g[0] for g in touching)), [keys] + [x for g in touching for x in g[1]])
        groups = [g for g in groups if g not in touching] + [merged]
    return [g[1] for g in groups]


def _usual_number(lists: list[list[str]]) -> str:
    """The number printed most often, a neutral citation before a report."""
    c = Counter(k for keys in lists for k in keys)
    neutral = [k for k in c if k.count(" ") == 2 and k.split(" ")[1] in COURTS and k[:4].isdigit() and int(k[:4]) >= 1997]
    return min(neutral or c, key=lambda k: (-c[k], k))


def learn(seen: Iterable[Seen], lib: Library) -> dict[str, list[tuple]]:
    """Table name -> its lines, sorted."""
    def own_number(i: int) -> str | None:
        alone = [k for k in lib.info[i].keys if len(lib.by_key[k]) == 1]
        return next((k for k in alone if NEUTRAL.match(k)), alone[0] if alone else None)

    elsewhere: dict[str, list[list[str]]] = defaultdict(list)      # name -> the numbers printed for it, when none is the library's
    memo: dict[tuple, str] = {}
    numbers: dict[str, Counter] = defaultdict(Counter)
    names: dict[str, Counter] = defaultdict(Counter)
    second: Counter = Counter()
    beside: dict[tuple, Counter] = defaultdict(Counter)      # (second name, decision) -> the other numbers printed there
    shorts: dict[str, Counter] = defaultdict(Counter)
    for case_id, cases in seen:
        for name, style, keys, short_names in cases:
            held = [lib.by_key[k][0] for k in keys if len(lib.by_key.get(k, ())) == 1]
            target = held[0] if held and len(set(held)) == 1 and held[0] != case_id else None
            for s in set(short_names):
                shorts[s][own_number(target) if target else keys[0]] += 1
            if target is None:
                if style == "v" and not held:
                    elsewhere[name_key(name)].append([k for k in keys if not DOCKET.match(k)])
                continue
            if (name, target) not in memo:
                memo[(name, target)] = name_fits(name, lib.info[target].title)
            fit = memo[(name, target)]
            if fit == "differs":        # a slip in the number, or a case known by a second name
                if style == "v":
                    names[name_key(name)]["slip"] += 1
                    second[(name_key(name), target)] += 1
                    beside[(name_key(name), target)].update(k for k in keys if k not in lib.by_key and not DOCKET.match(k) and form_possible(k, lib.info[target]))
                continue
            for k in keys:
                if k not in lib.by_key and not DOCKET.match(k) and form_possible(k, lib.info[target]):
                    numbers[k][(target, fit in ("match", "part"))] += 1
            if style == "v":
                names[name_key(name)][target] += 1
    for (name, target), c in beside.items():        # a name that several decisions print beside the number is the same case
        if second[(name, target)] >= MIN_DECISIONS:
            for k, n in c.items():
                numbers[k][(target, True)] += n
    out: dict[str, list[tuple]] = {"known_numbers": [], "known_case_names": [], "second_names": [], "known_short_names": []}
    for k, c in numbers.items():
        by, named = Counter(), Counter()
        for (t, ok), n in c.items():
            by[t] += n
            named[t] += n * ok
        t, n = by.most_common(1)[0]
        if n / sum(by.values()) >= NUMBER_SHARE and (n >= MIN_DECISIONS or named[t]) and own_number(t):
            out["known_numbers"].append((k, own_number(t), n))
    for name, lists in elsewhere.items():
        for group in same_case(lists):
            names[name][_usual_number(group)] += len(group)
    for name, c in names.items():
        t, n = c.most_common(1)[0]
        if name and "|" in name and t != "slip" and n >= MIN_DECISIONS and n / sum(c.values()) >= NAME_SHARE:
            key = own_number(t) if isinstance(t, int) else t
            if key:
                out["known_case_names"].append((name, key, n))
    for (name, t), n in second.items():
        if name and n >= MIN_DECISIONS and own_number(t):
            out["second_names"].append((name, own_number(t), n))
    for name, c in shorts.items():
        k, n = c.most_common(1)[0]
        if n >= MIN_DECISIONS and n / sum(c.values()) >= SHORT_SHARE:
            out["known_short_names"].append((name, k, n))
    return {t: sorted(lines) for t, lines in out.items()}


FIRST_COLUMN = {"known_numbers": "number"}


def write_tables(tables: dict[str, list[tuple]], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for t, lines in tables.items():
        with (folder / f"{t}.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow([FIRST_COLUMN.get(t, "name"), "key", "decisions"])
            w.writerows(lines)
        print(f"{t}: {len(lines):,} lines")


def _cases(path: str, text: bool) -> Iterator[dict]:
    csv.field_size_limit(10**9)
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            if (row.get("court") or "").upper() in ("FC", "FCA", "SCC"):
                if not text:
                    row.pop("full_text", None)
                yield row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cases_csv")
    ap.add_argument("--out", default=str(DATA))
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    lib = Library(_cases(a.cases_csv, text=False))
    with Pool(a.workers) as pool:
        tables = learn(pool.imap_unordered(read_one, _cases(a.cases_csv, text=True), chunksize=50), lib)
    write_tables(tables, Path(a.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
