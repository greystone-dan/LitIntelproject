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

import re
from dataclasses import dataclass
from typing import Callable, Iterable

THREAD_VERSION = "0.1.0"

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
