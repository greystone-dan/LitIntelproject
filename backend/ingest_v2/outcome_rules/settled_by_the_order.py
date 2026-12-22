"""Federal Court: an answer that is not sure, settled by an order that says it in plain words."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import NamedTuple

from .model import Answer, Point, Reading
from .point_by_point import (
    ANOTHER_SUBJECT,
    CLAUSE,
    FROM_A_PROTHONOTARY,
    IS,
    ON_CONDITION,
    ON_THE_CASE,
    whose,
)

# --- one point of the order that rules on the case, or on a motion ---
RESULT = rf"\b{IS}(?P<result>allowed|granted|dismissed|denied|refused|rejected)\b"
THE_CASE = re.compile(
    r"(?i)\b(?:applications?(?:\s+for\s+(?:leave\s+and\s+(?:for\s+)?)?judicial\s+review)?|judicial\s+reviews?|appeals?|actions?)\b"
    rf"(?P<between>[^.;]{{0,200}}?){RESULT}"
)
A_MOTION = re.compile(rf"(?i)\bmotions?\b(?P<between>[^.;]{{0,300}}?){RESULT}")
NOT_THE_CASE = re.compile(  # "the application to convert", "the application for a stay", "the appeal period"
    r"(?i)^\s*(?:to|period)\b|\b(?:motions?|requests?|extension|stays?|leave|injunction|summary|costs|questions?|if|unless|was|were|may)\b|"
    r"\bfor\s+(?:an?|the)\b"
)
UNDER_REVIEW = re.compile(
    r"(?i)\b(?:trade-?\s?mark|permit|visa|residence|patent)\s+$"
)  # "the trade-mark applications"
# --- what the ruling words of the other points are about ---
RULES = re.compile(
    r"(?i)\b(?:allowed|granted|grants?|dismissed|denied|refused|rejected|struck|quashed|set\s+aside|stayed|declares?|declared|"
    r"varied|removed|judge?ment\s+(?:against|for|in\s+favou?r))\b"
)
FOLLOWS_FROM_IT = re.compile(  # what happens to the decision under review, costs, papers, time and questions
    r"(?i)\bdecisions?\b[^.;]{0,300}\b(?:set\s+aside|quashed)\b|\bset(?:s|ting)?\s+aside\b[^.;]{0,60}\bdecision|\bcosts?\b|"
    r"\bquestions?\b|\bcertif|\bstyle\s+of\s+cause\b|\bextension\s+of\s+time\b|\bextend\w*\b[^.;]{0,60}\btime\b|"
    r"\baffidavits?\b|\bexhibits?\b|\bconfidential|\banonym|\bleave\s+to\s+(?:file|commence|bring|appeal|intervene|represent)\b|"
    r"^\W*(?:\d+\W*)?leave\b"
)
ONLY_FOR_SOME = re.compile(
    r"(?i)\bin\s+part\b|\bpartially\b|\bpartly\b|\botherwise\b|\bexcept|\bonly\b|\bwith\s+respect\b|\bin\s+respect\b|\bas\s+regards\b|"
    r"\bagainst\b|\bin\s?sofar\b|\bin\s+so\s+far\b|\bto\s+the\s+extent\b|\bsave\b|\bsubject\s+to\b|\bregarding\b|\bbut\b|\bas\s+follows\b|"
    r"\bunless\b|\bif\b|\bon\s+condition|\bother\b|\bremainder\b|\bfor\s+all\b|\bin\s+that\b|\bin\s+terms\b|\brelat\w+\b"
)
OF_A_WIN = re.compile(r"(?i)\b(?:set\s+aside|quashed|declar\w+)\b")  # what a granted application brings
COSTS_OF = re.compile(r"(?i)\bcosts\s+(?:of|on|for)\s+(?:\w+\s+)?$")
MOTION_OF = re.compile(
    r"\b([A-Z]\w+)(?:,?\s+[A-Z]\w+)*['\u2019]s?\s+(?:[\w-]+\s+){0,3}[Mm]otion"
)  # "Teva's motion"
THE_REST = re.compile(r"(?i)\botherwise\s+(?:dismissed|denied)\b")
WON = ("allowed", "granted")
RULED_ON = (*ON_THE_CASE, "motion", "bare")


class Ruling(NamedTuple):
    result: str
    whole: bool  # nothing limits it to a part, a person or a condition
    point: Point


def settled_by_the_order(answer: Answer, english: Reading | None) -> Answer:
    """Sure, when every ruling point of the order is a plain ruling and they give one result."""
    if not english or answer.level not in ("likely", "doubt") or not english.points:
        return answer
    on_case: list[Ruling] = []
    on_motion: list[Ruling] = []
    others: list[Point] = []
    for point in english.points:
        motion, case = A_MOTION.search(point.words), THE_CASE.search(point.words)
        if motion and not COSTS_OF.search(point.words[: motion.start()]):
            on_motion.append(_ruling(motion, point))
        elif case and _is_the_subject(case):
            on_case.append(_ruling(case, point))
        elif RULES.search(point.words) and not FOLLOWS_FROM_IT.search(point.words):
            others.append(point)
    kind, rulings = ("main", on_case) if on_case else ("motion", on_motion)
    if kind == "main" and FROM_A_PROTHONOTARY.search(english.opening):
        kind = "motion"
    if not rulings or kind == "main" and answer.kind == "motion":
        return answer
    results = {ruling.result for ruling in rulings}
    if answer.result == "M" and _rules_both_ways(rulings, others):
        return _sure(answer, answer.kind, "M", rulings[0])
    if len(results) > 1 or not all(ruling.whole for ruling in rulings):
        return answer
    result = results.pop()
    if any(result != "A" or kind != "main" or not OF_A_WIN.search(point.words) for point in others):
        return answer
    if answer.kind in RULED_ON:
        return _sure(answer, kind, result, rulings[0])
    return _sure(answer, answer.kind, result, rulings[0]) if answer.result == result else answer


def _is_the_subject(match: re.Match[str]) -> bool:
    """ "The application is dismissed", and not "leave to file the application is granted"."""
    before = match.string[: match.start()]
    if (
        ON_CONDITION.search(before)
        or UNDER_REVIEW.search(before)
        or ANOTHER_SUBJECT.search(CLAUSE.split(before)[-1])
    ):
        return False
    return not NOT_THE_CASE.search(match.group("between"))


def _rules_both_ways(rulings: list[Ruling], others: list[Point]) -> bool:
    """One is granted and another dismissed for the same side, or a part is granted and the rest "otherwise dismissed"."""
    granted = {_whose(ruling.point) for ruling in rulings if ruling.result == "A"}
    dismissed = {_whose(ruling.point) for ruling in rulings if ruling.result == "D"}
    if any(THE_REST.search(ruling.point.words) for ruling in rulings) and (granted or others):
        return True
    if any(A_MOTION.search(ruling.point.words) for ruling in rulings):
        return bool(granted & dismissed - {None})
    return bool(granted and dismissed) and (None in granted | dismissed or bool(granted & dismissed))


def _whose(point: Point) -> str | None:
    named = MOTION_OF.search(point.words)
    return whose(point.words) or (named.group(1) if named else None)


def _ruling(match: re.Match[str], point: Point) -> Ruling:
    result = "A" if match.group("result").lower() in WON else "D"
    return Ruling(result, not ONLY_FOR_SOME.search(point.words), point)


def _sure(answer: Answer, kind: str, result: str, ruling: Ruling) -> Answer:
    named_anew = {} if kind == answer.kind else {"matter": None}
    why = "the order says it plainly"
    return replace(
        answer,
        kind=kind,
        result=result,
        level="certain",
        why=why,
        ruled=None,
        shown_by=ruling.point,
        **named_anew,
    )
