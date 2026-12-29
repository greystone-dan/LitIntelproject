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
- names of courts, bodies and organizations mean themselves.
"""

from __future__ import annotations

from pathlib import Path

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


class Nesting:
    """The rule of every tag, by the tag's number in `tags`."""

    def __init__(self, topic_of: dict[str, tuple[str, str, str]]):
        """topic_of: each tag to its wording, topic key and flags."""
        self.number = {tag: n for n, tag in enumerate(topic_of)}
        groups: dict[str, int] = {}
        topics: dict[str, int] = {}
        size = len(topic_of)
        self.group, self.narrow, self.topic = (np.zeros(size, dtype=np.int64) for _ in range(3))
        self.needs_elsewhere = np.ones(size, dtype=np.int64)  # words of the subject
        self.ambiguous = np.zeros(size, dtype=bool)
        self.inner_place, self.sure_place = np.zeros(size, dtype=bool), np.zeros(size, dtype=bool)
        self.immigration = np.zeros(size, dtype=bool)
        for n, (wording, key, flags) in enumerate(topic_of.values()):
            parts = key.split(".")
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

    @classmethod
    def of_vocabulary(cls) -> Nesting:
        with (TAG_FILES / "tag_groups.tsv").open(encoding="utf-8") as rows:
            next(rows)
            split = (line.rstrip("\n").split("\t") + [""] * 4 for line in rows)
            return cls({tag: (wording, key, flags) for tag, wording, key, flags, *_ in split})

    def stands(self, decision: np.ndarray, tag: np.ndarray, other_field: np.ndarray) -> np.ndarray:
        """For each pair of a decision and a tag found in it, whether the tag stands under its topic there. The pairs have to be
        all those of a decision, each once; other_field says of each decision that it is not one of immigration law."""
        group = decision.astype(np.int64) << 32 | self.group[tag]
        _, at, words = np.unique(group, return_inverse=True, return_counts=True)
        sure = self.sure_place[tag]
        spots = np.unique(at[sure] << 32 | self.topic[tag[sure]])  # a place can have several names
        places = np.bincount(spots >> 32, minlength=len(words))
        elsewhere = other_field[decision]
        enough = ~elsewhere | (words[at] >= self.needs_elsewhere[tag])
        _, near, near_words = np.unique(decision.astype(np.int64) << 32 | self.narrow[tag], return_inverse=True, return_counts=True)
        enough &= ~self.ambiguous[tag] | (near_words[near] > 1)
        return np.where(self.inner_place[tag], places[at] > sure, enough & ~(self.immigration[tag] & elsewhere))
