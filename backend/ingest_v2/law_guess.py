"""Law guess from the whole decision (offline, pure, no database, no network, no model).

A statute reference row that names a section but no law ("s. 34(1)(f)") can be matched against the laws the SAME
decision names in its own words. For each named law the section label (with its sub-levels) is looked up in the stored
law text (law_link.link_row); the law is guessed only when exactly one named law holds that exact label.

Tags returned (the law is assigned only for ``unique_exact``; the others are counted so the rule can be judged):
  unique_exact   exactly one named law stores the full label (e.g. 34(1)(f))
  unique_parent  no law stores the full label, exactly one stores its parent (e.g. 34(1)) - weaker, not assigned
  multi_exact    several named laws store the full label (the decision's most named law is reported as ``top``)
  multi_parent   several laws store only a parent
  none           no named law holds the section
  no_laws        the decision names no stored law in its own words
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

GUESS_VERSION = "0.1.0"

_RULE_LABEL = re.compile(r"\s*(?:(?:rules?|r[èe]gles?)\b|rr?\.)", re.I)


def is_rule_label(words: str | None) -> bool:
    """The reference is written as a court-rule label ("rule 5", "r. 12"): those belong to rules, never to this guess."""
    return bool(_RULE_LABEL.match(words or ""))


@dataclass
class Guess:
    tag: str
    law_id: str | None
    exact: list[str] = field(default_factory=list)
    parent: list[str] = field(default_factory=list)
    top: str | None = None


def guess_law(provision: str | None, named: Counter, link: Callable[[str, str], object]) -> Guess:
    """``named``: law id -> number of times the decision names it in its own words. ``link(law_id, provision)`` is
    law_link.link_row (cached); a result with status linked is an exact fit, linked_parent a parent fit."""
    if not named:
        return Guess("no_laws", None)
    exact, parent = [], []
    for law_id in named:
        res = link(law_id, provision)
        if res.status == "linked":
            exact.append(law_id)
        elif res.status == "linked_parent":
            parent.append(law_id)
    if len(exact) == 1:
        return Guess("unique_exact", exact[0], exact, parent, exact[0])
    if len(exact) > 1:
        return Guess("multi_exact", None, exact, parent, max(exact, key=lambda k: named[k]))
    if len(parent) == 1:
        return Guess("unique_parent", None, exact, parent, parent[0])
    if len(parent) > 1:
        return Guess("multi_parent", None, exact, parent, max(parent, key=lambda k: named[k]))
    return Guess("none", None)
