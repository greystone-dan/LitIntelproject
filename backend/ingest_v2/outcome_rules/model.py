"""The data the outcome reader passes from step to step."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import NamedTuple

from .zones import OrderBlock

# results: A granted, D dismissed, M in part
ANSWERS = ("A", "D", "M")
# the matters that are the case itself (see vocabulary.py for the others)
CASE_MATTERS = ("jr", "app", "action", "appeal")


class Case(NamedTuple):
    court: str  # FC, FCA or SCC
    proceeding: str | None = None  # Court of Appeal only: "appeal", or "jr" for an application to that court


@dataclass
class Passage:
    """What one passage (an order, the conclusion, the opening summary) says."""

    result: str
    level: str  # main (the case), motion, leave, decision (under review), bare, side, special, soft
    matter: str
    start: int
    end: int
    words: str
    pairs: list[tuple[str, str]] = field(default_factory=list)  # every (matter, result) of the passage
    split: bool = False  # it holds different results
    plain: bool = False  # a plain ruling sentence
    ends_case: bool = False  # a motion whose result ends the case
    order: OrderBlock | None = None
    in_order: bool = False
    from_end: int | None = None  # how far before the end of the reasons it stands
    told_late: bool = False  # the judge tells an earlier ruling
    announced: bool = False  # an opening such as "for the reasons that follow, ..."
    last_end: int = 0  # the end of the last ruling that counts


class Place(NamedTuple):
    """One of the three places that state the ruling, reduced to what the weighing needs."""

    level: str
    result: str
    on_case: str | None
    on_motion: str | None
    split: bool
    firm: bool  # the closing words of the reasons, or an opening that announces the result
    results: tuple[str, ...]
    plain: bool
    start: int = 0
    end: int = 0
    last_end: int = 0


class Contrary(NamedTuple):
    """Words of the order that go against the answer."""

    tag: str
    words: str


class Point(NamedTuple):
    """One point of the order, or the sentence that announces it."""

    words: str  # without the full stops of "Mr." and "No.", so that a rule can look for the end of a sentence
    start: int
    end: int
    what: str = ""  # application, appeal, motion ...


class Sign(NamedTuple):
    """A sentence that gives the result away without a ruling word."""

    name: str
    result: str
    kind: str  # case, motion or stay
    start: int
    end: int
    words: str
    sure: bool


@dataclass
class Reading:
    """What one text (the English or the French version) says."""

    result: str | None
    # the level of the main passage, or why there is none: costs, no_text, other_directions, none ...
    kind: str
    matter: str | None = None
    # the place the answer comes from: order, conclusion, opening, special, side, soft
    source: str | None = None
    places: dict[str, Place] = field(default_factory=dict)
    disputed: bool = False  # another place says otherwise
    split: bool = False
    words: str = ""
    start: int | None = None
    end: int | None = None
    pairs: list[tuple[str, str]] = field(default_factory=list)
    in_order: bool = False
    told_late: bool = False
    text_end: int | None = None
    reasons_end: int | None = None
    order_count: int = 0
    order_start: int | None = None  # where the order itself starts
    language: str = "en"
    translated: bool = False  # the text says that it is a translation
    # English text only: checks of the order against the answer
    contrary: list[Contrary] = field(default_factory=list)
    divided: str | None = None  # words that say success was divided
    points: list[Point] = field(default_factory=list)  # Federal Court: the points of the order
    defendants: list[str] = field(default_factory=list)  # Federal Court: those sued in an action
    said_in_part: Point | None = None  # the judge's closing words: "allowed in part"
    sentence: str = ""  # the whole sentence around the ruling
    plain_answers: dict[str, set[str]] | None = None  # results of the plain sentences, by "main" and "motion"
    closing: tuple[str, str] | None = None  # (result, kind) of one plain sentence at the end
    unstated: Sign | None = None  # no ruling word: the result that the order or the findings give away
    final: bool = False  # no ruling word, though this is a judgment, an application or an appeal
    opening: str = ""  # Federal Court: the first two sentences of the reasons
    # Federal Court: the first sentence is the review or action itself, no motion near it
    opens_the_case: bool = False
    on_motion: bool = False  # the heading or the first sentence says that a motion is decided, not the case


class Vote(NamedTuple):
    language: str
    place: str
    result: str
    weight: int


@dataclass
class Answer:
    """The outcome of a decision and how sure it is."""

    result: str | None
    kind: str
    level: str  # certain, likely, doubt, step (a request on the way), none (nothing is ruled on)
    why: str
    votes: list[Vote] = field(default_factory=list)
    matter: str | None = None  # for a kind other than main, decision and motion
    # kind and result as the quoted sentence has them, where they were named anew
    ruled: tuple[str, str] | None = None
    shown_by: Point | None = None  # the point of the order that settles it, where it is not that sentence


def is_sure(reading: Reading | None, family: str) -> bool:
    """One text states the ruling plainly, near the end or in the order, and nothing there says otherwise."""
    return bool(reading) and any(
        place.level == family and place.plain and stands_out(name, place) and len(set(place.results)) == 1
        for name, place in reading.places.items()
    )


def stands_out(name: str, place: Place) -> bool:
    return name == "order" or place.firm
