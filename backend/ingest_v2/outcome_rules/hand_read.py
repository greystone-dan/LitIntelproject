"""The few decisions that the rules misread. Each was read one by one; a person should still check the answer.

A line of hand_read.csv gives the kind, the result and the court's words. The answer stays flagged."""

from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

HAND_READ_FILE = Path(__file__).with_name("hand_read.csv")
WHY = "the rules misread it, so it was read one by one"
APOSTROPHE = r"['\u2018\u2019]"
QUOTATION_MARK = r"[\"\u201c\u201d]"


class HandRead(NamedTuple):
    kind: str
    result: str | None
    words: str


@lru_cache(maxsize=1)
def load() -> dict[tuple[str, str], HandRead]:
    with HAND_READ_FILE.open(encoding="utf-8", newline="") as lines:
        return {
            (row["court"], row["citation"]): HandRead(row["kind"], row["result"] or None, row["words"])
            for row in csv.DictReader(lines)
        }


def find(words: str, text: str) -> tuple[int, int] | None:
    """Where the words stand in the text, whatever the spaces, apostrophes and quotation marks."""
    pattern = r"\s+".join(
        re.escape(word).replace("'", APOSTROPHE).replace('"', QUOTATION_MARK) for word in words.split()
    )
    found = list(re.finditer(pattern, text)) if words else []
    return found[-1].span() if found else None
