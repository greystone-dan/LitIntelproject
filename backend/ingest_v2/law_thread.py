"""Section thread: a bare section number takes the law its own decision ties that number to (offline, no database).

Pure and deterministic: no database, no network, no model.

A person reading a decision treats a section number as a running topic: once the decision has written "section 34 of
the Immigration and Refugee Protection Act", a later (or earlier) bare "s. 34" or "34(1)(f)" means the same law. This
module applies that habit to statute reference rows (citations.py / law_resolve.py rows as dicts).

A *tie* is another row of the same decision that names its law in the decision's own words (result named, defined or
not_federal) and cites the same top-level section number, with the same kind of label (a court "Rule 5" never ties a
"section 5"). The row takes the tied law only when every tie agrees on one law. The grade says how safe that is:

  tight          the full label (e.g. 34(1)(f)) is stored in the tied law, and no other law the decision names stores
                 it (or exactly one other does and the tie is made three times or more)
  tight_unstored the tied law has no stored text (Charter, repealed or provincial law), the tie is made three times
                 or more and no named law stores the label: a law is picked, nothing can be linked yet
  loose          one agreed law, but not safe enough to assign (measured 93 to 98% on hide-and-guess)
  conflict       the decision ties this section number to more than one law
  none           the decision never ties this section number to a law

Only ``tight`` and ``tight_unstored`` are meant to be assigned. The rule never reads decision text; words beside the
number that point elsewhere ("of the Act" inside a quoted regulation) are the caller's job, as for the other rules.
"""

from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path
from dataclasses import dataclass
from typing import Callable, Iterable

THREAD_VERSION = "0.2.0"  # 0.2.0 = 0.1.0 + library habit (habit_law) and index_fit

_TOP = re.compile(r"\d+(?:\.\d+)*")
_RULE_LABEL = re.compile(r"\s*(?:(?:rules?|r[èe]gles?)\b|rr?\.)", re.I)
_TRAILING_PROVISION = re.compile(r"\s+(?:s|ss|para|paras|art|arts|r|rr|subs|subpara)\.\s.*$")
OWN_WORDS = ("named", "defined", "not_federal")
MIN_TIES_WITH_ONE_RIVAL = 3
MIN_TIES_UNSTORED = 3


def top_section(provision: str | None) -> str | None:
    m = _TOP.match(provision or "")
    return m.group(0) if m else None


def is_rule_label(words: str | None) -> bool:
    return bool(_RULE_LABEL.match(words or ""))


def law_key(row: dict) -> str | None:
    """The law a row names in the decision's own words: the Justice id, else the instrument key, else (provincial and
    other non-federal laws) the printed title. None for rows that do not name their law themselves."""
    if row.get("result") not in OWN_WORDS:
        return None
    key = row.get("law_id") or row.get("instrument_key")
    if key:
        return key
    if row.get("result") == "not_federal":
        return "NF:" + _TRAILING_PROVISION.sub("", row.get("normalized") or "").strip()[:40]
    return None


@dataclass
class ThreadResult:
    grade: str  # tight | tight_unstored | loose | conflict | none
    law: str | None
    ties: int = 0
    rivals: int = 0
    fit: str | None = None

    @property
    def assign(self) -> bool:
        return self.grade in ("tight", "tight_unstored")


def thread_law(row: dict, decision_rows: Iterable[dict], fit: Callable[[str, str], str]) -> ThreadResult:
    """``fit(law_key, provision)`` returns 'exact' (the full label is stored in that law), 'parent' (only a parent
    label is), 'absent' (the law is stored without it) or 'unstored' (no stored text for that law)."""
    provision = row.get("provision")
    top = top_section(provision)
    if not top:
        return ThreadResult("none", None)
    rule_label = is_rule_label(row.get("text"))
    others = [x for x in decision_rows if x is not row]
    keyed = [(x, law_key(x)) for x in others]
    ties = [k for x, k in keyed if k and top_section(x.get("provision")) == top and is_rule_label(x.get("text")) == rule_label]
    if not ties:
        return ThreadResult("none", None)
    laws = set(ties)
    if len(laws) != 1:
        return ThreadResult("conflict", None, len(ties))
    law = ties[0]
    how = fit(law, provision)
    named = {k for _x, k in keyed if k}
    rivals = sum(1 for other in named if other != law and fit(other, provision) == "exact")
    n = len(ties)
    if how == "exact" and (rivals == 0 or (rivals == 1 and n >= MIN_TIES_WITH_ONE_RIVAL)):
        return ThreadResult("tight", law, n, rivals, how)
    if how == "unstored" and n >= MIN_TIES_UNSTORED and rivals == 0:
        return ThreadResult("tight_unstored", law, n, rivals, how)
    return ThreadResult("loose", law, n, rivals, how)


def store_fit(store) -> Callable[[str, str], str]:
    """A cached ``fit`` over a law_link.LawStore: the exact label must be a stored body address of the law."""
    cache: dict[tuple[str, str], str] = {}

    def fit(law: str, provision: str) -> str:
        got = cache.get((law, provision))
        if got is None:
            body = store.body_index(law) if store.has(law) else None
            if not body:
                got = "unstored"
            elif provision in body:
                got = "exact"
            else:
                got = "parent" if top_section(provision) in body else "absent"
            cache[(law, provision)] = got
        return got

    return fit


def index_fit(index) -> Callable[[str, str], str]:
    """A cached ``fit`` over the pinned Justice section index (statute_check.StatuteIndex), the test the reader can run
    without the law XML: the section and its first sub-level must exist in the law. Coarser than ``store_fit`` (it does
    not see deeper sub-levels), and that cuts both ways: rivals are more likely (more cautious), but the tied law also
    passes when only the section and first sub-level are in it, so a row can grade tight although its full label is
    not stored (measured 2026-12-03 on 458 decisions: 192 of 3,927 thread rows, mostly repealed sub-paragraphs and
    French labels). Those rows carry the right law more often than the right stored wording."""
    from .statute_check import _section_exists

    cache: dict[tuple[str, str], str] = {}

    def fit(law: str, provision: str) -> str:
        got = cache.get((law, provision))
        if got is None:
            entry = index.laws.get(law)
            if not entry or not entry.get("s"):
                got = "unstored"
            else:
                got = "exact" if _section_exists(entry, "s. " + provision) else "absent"
            cache[(law, provision)] = got
        return got

    return fit


# ---- library habit: what a label means across the whole library ------------------------------------------------------

HABIT_PATH = Path(__file__).resolve().parents[2] / "data" / "statute_index" / "label_habit.json.gz"
HABIT_MIN_DECISIONS = 20
HABIT_MIN_SHARE = 0.97


def habit_key(court: str | None, rule_label: bool, provision: str) -> str:
    return f"{court or ''}|{'R' if rule_label else 'S'}|{provision}"


@lru_cache(maxsize=1)
def load_habit(path: str | None = None) -> dict[str, str]:
    """label key -> the one law that label goes to in at least HABIT_MIN_SHARE of at least HABIT_MIN_DECISIONS decisions
    of that court that name the label's law in their own words (built by scripts/build_label_habit.py)."""
    target = Path(path) if path else HABIT_PATH
    if not target.exists():
        return {}
    with gzip.open(target, "rt", encoding="utf-8") as fh:
        return json.load(fh)["labels"]


def habit_law(row: dict, decision_rows: Iterable[dict], fit: Callable[[str, str], str], habit: dict[str, str], court: str | None) -> str | None:
    """For a row the thread leaves at ``none``: the law, when exactly one law the decision names stores the label AND the
    library-wide habit of that exact label (same court, same kind of label) is that same law. One named law fitting is
    not enough on its own (measured 17 to 49% wrong); the habit is what makes it safe ("s. 8" fails it, "72(1)" passes)."""
    provision = row.get("provision")
    if not provision or not habit:
        return None
    usual = habit.get(habit_key(court, is_rule_label(row.get("text")), provision))
    if not usual:
        return None
    named = {k for k in (law_key(x) for x in decision_rows if x is not row) if k}
    fitting = [k for k in named if fit(k, provision) == "exact"]
    return usual if fitting == [usual] else None


def build_habit(rows: Iterable[dict], min_decisions: int = HABIT_MIN_DECISIONS, min_share: float = HABIT_MIN_SHARE) -> dict[str, str]:
    """The habit table from reference rows (dicts with decision_id, court, text, provision, result, law_id): each
    decision counts once per (label, law); only rows that name a Justice law in the decision's own words count."""
    from collections import Counter, defaultdict

    seen: set[tuple] = set()
    counts: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r.get("result") not in ("named", "defined") or not r.get("law_id") or not r.get("provision"):
            continue
        key = habit_key(r.get("court"), is_rule_label(r.get("text")), r["provision"])
        mark = (r.get("decision_id"), key, r["law_id"])
        if mark in seen:
            continue
        seen.add(mark)
        counts[key][r["law_id"]] += 1
    out: dict[str, str] = {}
    for key, c in counts.items():
        law, n = c.most_common(1)[0]
        total = sum(c.values())
        if total >= min_decisions and n / total >= min_share:
            out[key] = law
    return out
