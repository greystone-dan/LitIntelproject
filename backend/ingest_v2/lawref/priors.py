"""How often each section number means each law, counted over the library's own printed references ("s. 97 of the IRPA").

data/statute_index/law_priors.json.gz: court group -> "label class:address" -> [[law, count], ...]. Counts only, no decision text.
"""

from __future__ import annotations

import gzip
import json
import math
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[3] / "data" / "statute_index" / "law_priors.json.gz"


def label_class(label: str) -> str:
    return "r" if label == "rule" else "a" if label == "article" else "s"


def court_group(court: str) -> str:
    return "SCC" if court == "SCC" else "FCA" if court == "FCA" else "FC"


class Priors:
    def __init__(self, data: dict):
        self.t = data.get("tables", {})
        self.total = data.get("totals", {})
        self._c: dict = {}

    def table(self, label: str, address: str, court: str) -> dict | None:
        g = self.t.get(court_group(court), {})
        k = label_class(label) + ":" + address
        if k not in g:
            return None
        ck = (court_group(court), k)
        if ck not in self._c:
            self._c[ck] = dict(g[k])
        return self._c[ck]

    def log_ratio(self, label: str, address: str, law: str, court: str) -> float | None:
        """log P(law | address) with a floor, scaled to about 0..1 (1 = the address always means this law); None when nothing is known."""
        tab = self.table(label, address, court) or self.table(label, address.split("(")[0], court)
        if not tab:
            return None
        n = sum(tab.values())
        p = (tab.get(law, 0) + 0.02) / (n + 1.0)
        return 1.0 + max(-1.0, math.log10(p) / 3)

    def _all_courts(self, label: str, address: str, law: str) -> tuple[int, int]:
        tabs = [t for t in (self.table(label, address, c) for c in ("SCC", "FC", "FCA")) if t]
        return sum(t.get(law, 0) for t in tabs), sum(sum(t.values()) for t in tabs)

    def usual(self, label: str, address: str, law: str) -> bool:
        """The library's own printed references tie this section number to this law (a number the law had before it was renumbered)."""
        c, n = self._all_courts(label, address.split("(")[0], law)
        return c >= 2 and c / n >= 0.4

    def usual_part(self, label: str, address: str, law: str) -> bool:
        """The same for the whole address: "19(1)(f)(iii)" is the former Immigration Act, though "19" alone could be many laws."""
        c, n = self._all_courts(label, address, law)
        return c >= 2 and c / n >= 0.4 if n else self.usual(label, address, law)

    def settled(self, label: str, address: str, law: str) -> bool:
        """The number means this law nearly everywhere in the library, so it can stand alone in a decision that never names the law."""
        c, n = self._all_courts(label, address, law)
        if n < 10:
            c, n = self._all_courts(label, address.split("(")[0], law)
        return c >= 10 and c / n >= 0.85


@lru_cache(maxsize=1)
def priors() -> Priors:
    if not DATA.exists():
        return Priors({})
    with gzip.open(DATA, "rt", encoding="utf-8") as fh:
        return Priors(json.load(fh))
