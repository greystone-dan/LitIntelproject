"""Federal Court: the case, a motion, a stay, costs or a question? The points of the order tell what was decided."""

from __future__ import annotations

import re
from dataclasses import replace

from .model import Answer, Point, Reading
from .point_by_point import (
    ASKED_FOR,
    IS,
    MOTION_TO_END_DISMISSED,
    ON_THE_CASE,
    ends_the_case,
    in_favour,
    ruling_sentence,
)

# --- a stay of removal ---
REMOVAL = r"(?:removal|deportation|(?:execution|enforcement)\s+of\s+(?:the|a|his|her|their)\s+(?:\w+\s+){0,2}?(?:order|removal))"
STAYED = re.compile(
    rf"(?i)\b{REMOVAL}\b[^.;]{{0,120}}\b(?:{IS})?stayed\b|"
    rf"\bstay(?:ing)?\b[^.;]{{0,40}}\b{REMOVAL}\b[^.;]{{0,160}}\b(?:granted|allowed)\b|"
    rf"\b(?:grants?|allows?)\b[^.;]{{0,60}}\bstay\b[^.;]{{0,40}}\b{REMOVAL}\b"
)
# --- an appeal from a prothonotary, or a motion to end the case that fails ---
APPEAL_FROM_A_PROTHONOTARY = re.compile(
    r"(?i)\brule\s+51\s+appeal\b|"
    r"\b(?:appeals?|motion\s+to\s+set\s+aside)\b[^.;]{0,100}\b(?:prothonotary|associate\s+(?:chief\s+)?(?:judge|justice))\b"
)
AN_APPEAL_IS_RULED_ON = re.compile(rf"(?i)\bappeals?\b[^.;]{{0,120}}\b{IS}(?:dismissed|allowed|granted)\b")
IN_AN_ACTION = re.compile(r"(?i)\bplaintiffs?\b")
FROM_A_TRIBUNAL = re.compile(
    r"(?i)\b(?:registrar|commissioner|board|tribunal|assessment|citizenship\s+judge|adjudicator|opposition|customs|border|seiz\w+|excise|section\s+(?:56|135))\b"
)
RULING = re.compile(rf"(?i)\b{IS}(?:dismissed|allowed|granted|denied)\b")
ON_THE_CASE_ITSELF = re.compile(
    r"(?i)\b(?:applications?|judicial\s+reviews?|actions?|claims?|proceedings?)\b[^.;]{0,200}?\b(?:is|are|be)\b[^.;]{0,30}?"
    r"\b(?:dismissed|struck|granted|allowed)\b"
)
# --- papers, witnesses and other steps ---
AFFIDAVITS_STRUCK = re.compile(
    rf"(?i)\baffidavits?\b[^.;]{{0,60}}\b{IS}struck\b(?![^;]*\b(?:decision|judicial\s+review)\b)"
)
PLEADING_CUT = re.compile(
    rf"(?i)\b(?:paragraphs?|allegations|references|portions?|relief)\b[^;]{{0,300}}\b{IS}struck\b|\bmotions?\s+to\s+strike\b"
)
A_PLEADING = re.compile(r"(?i)\bstatement\s+of\s+claim\b|\bnotice\s+of\s+application\b|(?-i:\bthe\s+Claim\b)")
AN_APPLICATION_IS_RULED_ON = re.compile(
    rf"(?i)(?<!notice\sof\s)\b(?:applications?|judicial\s+reviews?|actions?)\b[^.;]{{0,200}}?\b{IS}(?:dismissed|granted|allowed)\b"
)
ON_A_MOTION = re.compile(
    r"(?i)\b(?:brings?|brought|this\s+is)\s+(?:a|this)\s+motion\b|\binterlocutory\b|\bcosts\s+(?:of|on)\s+(?:this|the)\s+motion\b"
)
ONLY_COSTS = re.compile(r"(?i)^[^$]*\bcosts?\b")  # "$13,500 and costs" is a judgment
A_SUM = re.compile(r"(?i)\bpay\b[^$]*\$")
AWARDS_COSTS = re.compile(
    r"(?i)\bcosts?\b[^.;]{0,200}\b(?:fixed|assessed)\b|\bawarded\s+(?:\w+\s+){0,3}costs\b|"
    r"\bcosts\s+in\s+the\s+amount\b"
)
A_QUESTION = re.compile(r"(?i)\bquestions?\b[^.;]{0,60}\bcertified\b|\bcertif\w+\b[^.;]{0,60}\bquestions?\b")
RULING_WORD = re.compile(r"(?i)\b(?:granted|allowed|dismissed|denied|struck|declare[sd]?|set\s+aside)\b")
A_HEADING = re.compile(
    r"(?i)^\W*(?:(?:judge?ment|order)\s+in\b.*|(?:this|the)\s+court(?:['\u2019]s)?\W+(?:orders?|adjudges|judgment)\b.{0,40}|"
    r"it\s+is\s+(?:hereby\s+|further\s+)*(?:ordered|adjudged)\b.{0,20}|for\s+(?:the\s+)?reasons\b.{0,40}|\W*(?-i:[A-Z][\w.]*)(?:\s+(?-i:[A-Z][\w.]*)){1,3}\W*)$"
)


def named_by_the_order(answer: Answer, english: Reading | None) -> Answer:
    """The same answer, with the kind of decision that the order shows."""
    if not english or answer.level != "certain" or not answer.result:
        return answer
    sentence = ruling_sentence(english)
    points = english.points or ([sentence] if sentence else [])
    if answer.kind == "motion":
        stayed = answer.result == "A" and _first([*([sentence] if sentence else []), *points], STAYED)
        return _named(answer, "special", matter="stay") if stayed else _costs_only(answer, english.points)
    if answer.kind == "special" and answer.matter in ("award", "declared"):
        return _by_the_terms(answer, english, points)
    if answer.kind not in ON_THE_CASE:
        return answer
    if any(ends_the_case(point.words, True) for point in points):
        return answer
    step = _an_appeal_from_a_prothonotary(points, sentence) or _a_motion_to_end_fails(answer, points)
    if step:
        return replace(_named(answer, "motion"), shown_by=step)
    appeal = _an_appeal_in_an_action(english.points, english.opening)
    if appeal:
        return replace(_named(answer, "motion"), shown_by=appeal)
    if answer.result == "A" and sentence and AFFIDAVITS_STRUCK.search(sentence.words):
        return _named(answer, "motion")
    if answer.result == "M" and _first(points, PLEADING_CUT) and _first(points, A_PLEADING):
        if not _first(points, AN_APPLICATION_IS_RULED_ON):
            return _named(answer, "motion")
    return answer


def _named(answer: Answer, kind: str, matter: str | None = None) -> Answer:
    return replace(answer, kind=kind, matter=matter, ruled=answer.ruled or (answer.kind, answer.result))


def _first(points: list[Point], pattern: re.Pattern[str]) -> Point | None:
    return next((point for point in points if pattern.search(point.words)), None)


def _an_appeal_from_a_prothonotary(points: list[Point], sentence: Point | None) -> Point | None:
    """The only thing ruled on, by the order and by the sentence the answer comes from."""
    ruled = [point for point in points if RULING.search(point.words)]
    others = [*ruled, sentence] if sentence else ruled
    if any(
        ON_THE_CASE_ITSELF.search(p.words) and not APPEAL_FROM_A_PROTHONOTARY.search(p.words) for p in others
    ):
        return None
    return _first(ruled, APPEAL_FROM_A_PROTHONOTARY)


def _an_appeal_in_an_action(points: list[Point], opening: str) -> Point | None:
    """Plaintiffs and defendants, and only an appeal is ruled on: it is from a prothonotary or an associate judge."""
    ruled = [point for point in points if RULING.search(point.words)]
    if not ruled or not all(AN_APPEAL_IS_RULED_ON.search(point.words) for point in ruled):
        return None
    whole = " ".join(point.words for point in points)
    if not IN_AN_ACTION.search(f"{opening} {whole}") or FROM_A_TRIBUNAL.search(f"{opening} {whole}"):
        return None
    return None if any(ON_THE_CASE_ITSELF.search(point.words) for point in points) else ruled[0]


def _a_motion_to_end_fails(answer: Answer, points: list[Point]) -> Point | None:
    refused = _first(points, MOTION_TO_END_DISMISSED)
    others = [point for point in points if point != refused]
    return refused if answer.result == "D" and not _first(others, ON_THE_CASE_ITSELF) else None


def _by_the_terms(answer: Answer, english: Reading, points: list[Point]) -> Answer:
    """No ruling word, only what must be done: money, a declaration, papers, costs or a question."""
    whole = " ".join(point.words for point in points)
    if A_QUESTION.search(whole) and not RULING_WORD.search(whole):
        return replace(answer, kind="other_question", result=None, matter=None)
    named = _costs_only(answer, english.points)
    if named is not answer or in_favour(points) or _first(points, A_SUM) or ASKED_FOR.search(english.opening):
        return named
    if ON_A_MOTION.search(f"{english.opening} {whole}"):
        return _named(answer, "motion")
    return answer


def _costs_only(answer: Answer, points: list[Point]) -> Answer:
    """Every point of the order is about costs, and nothing else is ruled on."""
    if _first(points, RULING_WORD):
        return answer
    terms = [point.words for point in points if not A_HEADING.search(point.words)]
    if terms and all(ONLY_COSTS.search(words) for words in terms):
        if any(AWARDS_COSTS.search(words) for words in terms):
            return replace(answer, kind="other_costs", result=None, matter=None)
    return answer
