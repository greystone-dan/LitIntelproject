"""Which tagged words stand under their topic in a decision, and which do not.

A tag is only the words found ("cessation", "Shan"). What such a word is about depends on the decision: "cessation" of
refugee protection or of an employment, Shan the state in Myanmar or a person of that name. The vocabulary says which
topic each word would stand under; here the decision itself has to bear it out. Fixed rules, no model:

- a topic of immigration and refugee law needs a decision of that field;
- a place inside a country needs that country, or another place in it, named in the same decision, and where the name
  is also that of a place elsewhere (Hyderabad), the other place has to be one that is not;
- a word with several meanings needs a second word of the same subject in the decision; for the issues that means the narrow
  subject: "compelling reasons" needs one of cessation, not just of refugee protection;
- the lists of issues and facts were written for immigration law, so in a decision of another field a general or single
  word of theirs needs one more word of its subject;
- names of courts, bodies and organizations mean themselves;
- a word that reading showed to be filed under the wrong topic, or under the right one only in some decisions, has its own line
  in tag_vocab/nesting.tsv: its topic, the topics of which an immigration decision has to hold another, unmistakable word, and
  the topic it stands under otherwise if the decision is about a refugee claim. "Assault" is the person's own offence where the
  decision also speaks of serious criminality, and else a crime suffered; "detention" is detention in Canada where there is a
  detention review, and else an arrest abroad.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import numpy as np

TAG_FILES = Path(__file__).parent / "tag_vocab"
IMMIGRATION_TOPICS = (
    "issue.refugee_protection", "issue.humanitarian_and_compassionate_relief", "issue.pre_removal_risk_assessment", "issue.temporary_residence",
    "issue.permanent_residence", "issue.citizenship", "issue.representation_and_advice", "issue.employer_compliance_regime", "issue.status_documents",
    "issue.ircc_processing_and_officer_practice", "enforcement", "fact.claim_type", "fact.country_conditions_and_harm_suffered", "proceeding.iad_appeals",
    "proceeding.tribunal_procedure", "evidence.forms_and_applications", "law.ircc_manuals", "law.irb_guidelines", "doctrine.refugee_doctrines",
    "doctrine.h_c_and_family_doctrines", "doctrine.inadmissibility_and_enforcement_doctrines",
)  # fmt: skip
SUBJECTS = ("issue", "review", "enforcement", "proceeding", "doctrine", "standard", "evidence", "fact", "law")


def within(key: str, topics: tuple[str, ...]) -> bool:
    return any(key == topic or key.startswith(topic + ".") for topic in topics)


class Home(NamedTuple):
    """Where a tag stands: its topic ("" for none), its flags, and what tag_vocab/nesting.tsv says of it."""

    tag: str
    wording: str
    topic: str
    flags: str = ""
    needs: tuple[str, ...] = ()  # an immigration decision has to hold a sure word of one of these topics
    otherwise: str = ""  # its topic where the decision does not, but is about a refugee claim


def homes() -> list[Home]:
    """Every tag of the vocabulary with its home."""
    with (TAG_FILES / "nesting.tsv").open(encoding="utf-8") as rows:
        next(rows)
        read = {tag: rest for tag, *rest in (line.rstrip("\n").split("\t") for line in rows)}
    found = []
    with (TAG_FILES / "tag_groups.tsv").open(encoding="utf-8") as rows:
        next(rows)
        for line in rows:
            tag, wording, topic, flags = (line.rstrip("\n").split("\t") + [""] * 4)[:4]
            _, own, needs, otherwise = read.get(tag, ("", topic, "", ""))
            found.append(Home(tag, wording, "" if own == "-" else own, flags, tuple(needs.split()), otherwise))
    return found


class Nesting:
    """The places where tags stand, numbered: first every tag under its own topic, in the order of `homes`, then those that have
    another topic under that one. `topic_of` holds the topic of each."""

    def __init__(self, homes: list[Home]):
        self.number = {home.tag: n for n, home in enumerate(homes)}
        groups: dict[str, int] = {}
        topics: dict[str, int] = {}
        size = len(homes)
        self.topic_of = [home.topic for home in homes]
        self.group, self.narrow, self.topic = (np.zeros(size, dtype=np.int64) for _ in range(3))
        self.needs_elsewhere = np.ones(size, dtype=np.int64)  # words of the subject
        self.ambiguous = np.zeros(size, dtype=bool)
        self.inner_place, self.sure_place = np.zeros(size, dtype=bool), np.zeros(size, dtype=bool)
        self.immigration = np.zeros(size, dtype=bool)
        self.other = np.full(size, -1)  # the number of a tag under its other topic
        rules: dict[tuple[str, ...], list[int]] = {}
        for n, (tag, wording, key, flags, needs, otherwise) in enumerate(homes):
            parts = key.split(".") if key else [tag]  # a word of no topic is alone
            place = parts[0] == "place"
            self.group[n] = groups.setdefault(".".join(parts[: 3 if place else 2]), len(groups))
            self.narrow[n] = groups.setdefault(".".join(parts[: 3 if parts[0] in ("issue", "place") else 2]), len(groups))
            self.topic[n] = topics.setdefault(key, len(topics))
            self.immigration[n] = within(key, IMMIGRATION_TOPICS)
            self.inner_place[n] = place and len(parts) > 3
            self.sure_place[n] = place and (len(parts) <= 3 or "ambiguous" not in flags)
            if parts[0] in SUBJECTS:
                self.ambiguous[n] = "ambiguous" in flags
                self.needs_elsewhere[n] = 1 + ("ambiguous" in flags) + (parts[0] in ("issue", "fact") and (bool(flags) or " " not in wording))
            if needs:
                rules.setdefault(needs, []).append(n)
            if otherwise:
                self.other[n] = len(self.topic_of)
                self.topic_of.append(otherwise)
        self.none = np.array([not home.topic for home in homes])

        def sure(under: tuple[str, ...]) -> np.ndarray:
            return np.array([not home.flags and not home.needs and within(home.topic, under) for home in homes])

        self.rules = [(sure(needs), np.isin(np.arange(size), held)) for needs, held in rules.items()]
        self.refugee = sure(("issue.refugee_protection",))

    @classmethod
    def of_vocabulary(cls) -> Nesting:
        return cls(homes())

    def placed(self, decision: np.ndarray, tag: np.ndarray, other_field: np.ndarray) -> np.ndarray:
        """For each pair of a decision and a tag found in it, the number of the place where the tag stands there, or -1. The pairs
        have to be all those of a decision, each once; other_field says of each decision that it is not one of immigration law."""
        elsewhere = other_field[decision]
        stands = self._stands(decision, tag, elsewhere) & ~self.none[tag]
        borne_out = np.ones(len(tag), dtype=bool)
        for sure, held in self.rules:
            has = np.zeros(len(other_field), dtype=bool)
            has[decision[sure[tag]]] = True
            borne_out &= ~held[tag] | has[decision] | elsewhere
        claim = np.zeros(len(other_field), dtype=bool)
        claim[decision[self.refugee[tag]]] = True
        return np.where(borne_out, np.where(stands, tag, -1), np.where(claim[decision], self.other[tag], -1))

    def _stands(self, decision: np.ndarray, tag: np.ndarray, elsewhere: np.ndarray) -> np.ndarray:
        group = decision.astype(np.int64) << 32 | self.group[tag]
        _, at, words = np.unique(group, return_inverse=True, return_counts=True)
        sure = self.sure_place[tag]
        spots = np.unique(at[sure] << 32 | self.topic[tag[sure]])  # a place can have several names
        places = np.bincount(spots >> 32, minlength=len(words))
        enough = ~elsewhere | (words[at] >= self.needs_elsewhere[tag])
        _, near, near_words = np.unique(decision.astype(np.int64) << 32 | self.narrow[tag], return_inverse=True, return_counts=True)
        enough &= ~self.ambiguous[tag] | (near_words[near] > 1)
        return np.where(self.inner_place[tag], places[at] > sure, enough & ~(self.immigration[tag] & elsewhere))
