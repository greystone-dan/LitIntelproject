"""Short names the courts use for one case ("Dunsmuir", "Newfoundland Nurses"), learned from the library itself.

data/known_short_names.csv lists the short names that decisions define next to a full citation, with the number of the case they
define it for and how many decisions do so. A name is listed only when at least two decisions define it and nine in ten mean the same
case. scripts/build_case_reference_tables.py makes the file.

The reader uses it for two things: to tell a case from a book or an ordinary word when the decision never cites the case in full, and to join
a short name to a citation of that case in the same decision. It never links a name the decision does not anchor.
"""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).with_name("data")


@lru_cache(maxsize=1)
def known_short_names(path: str | None = None) -> dict[str, tuple[str, int]]:
    """name -> (number key of the case, decisions that define it so)"""
    file = Path(path) if path else DATA / "known_short_names.csv"
    if not file.exists():
        return {}
    with file.open(encoding="utf-8", newline="") as fh:
        return {r["name"]: (r["key"], int(r["decisions"])) for r in csv.DictReader(fh)}


def _rows(name: str):
    file = DATA / name
    if not file.exists():
        return
    with file.open(encoding="utf-8", newline="") as fh:
        yield from csv.DictReader(fh)


@lru_cache(maxsize=1)
def known_numbers() -> dict[str, tuple[str, int]]:
    """Second numbers of library decisions ("174 DLR4TH 193") -> (the library's own number, decisions that print the two together)."""
    return {r["number"]: (r["key"], int(r["decisions"])) for r in _rows("known_numbers.csv")}


def known_case_names() -> dict[str, tuple[str, int]]:
    """Full case names (links.name_key) that decisions print beside the numbers of one case, and hardly ever beside another's."""
    return {r["name"]: (r["key"], int(r["decisions"])) for r in _rows("known_case_names.csv")}


def second_names() -> set[tuple[str, str]]:
    """(name, library number): a name several decisions print beside the number although the library title is another one."""
    return {(r["name"], r["key"]) for r in _rows("second_names.csv")}
