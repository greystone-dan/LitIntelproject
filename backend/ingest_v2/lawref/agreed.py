"""Links two readers agree on.

A section printed without its law ("Section 48 provides:") is linked by reader.py only when one law is almost certain (reader.TAKE). Below that
line its best guess alone is right too seldom. But the reader before this one ("sure" names, linking rules and the picks of statute runs 2 and 3)
worked in another way, and a law that both find likely is right far more often than either guess alone.

data/statute_index/law_agreed_links.json.gz lists those places: decision, start, end, address and law, no words of any decision. It is made
offline by scripts/research/lawref_agreed.py, which says when a place is listed (docs/LAW_REFERENCES.md, "Links two readers agree on"). A place
counts only while this reader still finds that law likely there, so a better reading always wins over the list, and a decision that is not in the
list is simply not touched.
"""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path

LIKELY = 0.2  # the least chance this reader must give the listed law
PATH = Path(__file__).resolve().parents[3] / "data" / "statute_index" / "law_agreed_links.json.gz"
RULE = "context:agreed"


@lru_cache(maxsize=1)
def places() -> dict[int, dict[tuple, str]]:
    """{decision id: {(start, end, address): law id}}"""
    if not PATH.exists():
        return {}
    with gzip.open(PATH, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    return {int(d): {(s, e, a): law for s, e, a, law in xs} for d, xs in data["decisions"].items()}


def law_for(case_id: int, ref) -> tuple[str, float] | None:
    """The listed law of a reference this reader could not decide, and the chance this reader gives it."""
    if ref.law or not ref.options:
        return None
    law = places().get(case_id, {}).get((ref.start, ref.end, ref.address or ""))
    p = dict(ref.options).get(law, 0.0) if law else 0.0
    return (law, p) if p >= LIKELY else None
