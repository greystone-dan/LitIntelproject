"""Federal Court: the order gives something to the side that lost, so the result is in part (or the other way round)."""

from __future__ import annotations

import re
from dataclasses import replace

from .model import Answer, Point, Reading
from .point_by_point import JUDGED, ON_THE_CASE, ruling_sentence

# --- a patent action: which claims stand, and which were infringed ---
SOME_CLAIMS_INVALID = re.compile(
    r"(?i)(?<!counter)\bclaims?\b[^.;]{0,260}\b(?:is|are)\s+(?:and\s+always\s+have\s+been\s+)?(?:invalid|null|void)\b"
)
STANDS_AND_INFRINGED = re.compile(
    r"(?i)\b(?:valid|enforceable)\s+and\s+(?:have\s+been\s+|has\s+been\s+|is\s+|are\s+)?infringed\b|"
    r"\b(?:has|have)\s+(?:directly\s+|indirectly\s+)?infringed\s+(?:\w+\s+){0,2}?claims?\b|"
    r"\bclaims?\b[^.;]{0,200}\b(?:was|were|has\s+been|have\s+been)\s+infringed\b"
)
NOT_INFRINGED = re.compile(
    r"(?i)\bnone\s+of\b[^.;]{0,120}\bconstitutes?\s+an?\s+infring|\bdefendants?\b[^.;]{0,120}\b(?:did|has|have)\s+not\s+infringed?\b|"
    r"\bclaims?\b[^.;]{0,160}\b(?:is|are|was|were)\s+not\s+infringed\b"
)
PLAINTIFF_GETS = re.compile(
    r"(?i)\bplaintiffs?\b[^.;]{0,120}\b(?:is|are)\s+(?:the\s+(?:sole\s+)?owners?|entitled\s+to)\b|"
    r"\bdefendants?\b[^.;]{0,160}\b(?:enjoined|restrained|shall\s+pay)\b"
)
PLAINTIFF_GETS_NOTHING = re.compile(
    r"(?i)\bplaintiffs?\s+(?:is|are)\s+not\s+entitled\s+to\s+(?:damages|an\s+accounting)\b"
)
CLAIM_GRANTED_IN_PART = re.compile(
    r"(?i)\b(?:grant|allow)(?:ing|ed)?\s+in\s+part\s+(?:[^.;]|\bM[rs]s?\.){0,40}\bclaims?\b"
)
# --- dismissed, but the applicant or the plaintiff still gets something ---
ANOTHER_PART_SENT_BACK = re.compile(
    r"(?i)^(?!.*\bdismissed\b).*?\b(?:applications?|claims?)\b[^.;]{0,200}\b(?:is|are|be)\s+(?:sent\s+back|referred|remitted|returned)\b"
    r"[^.;]{0,80}\b(?:redetermin|reconsider)"
)
LAW_DECLARED_INVALID = re.compile(
    r"(?i)\b(?:code|regulations|by-?law|provisions?|policy)\b(?:(?!\bclaims?\b)[^.;]){0,120}\b(?:is|are)\s+(?:hereby\s+)?declared\s+"
    r"(?:to\s+be\s+)?(?:invalid|unconstitutional|of\s+no\s+force)\b"
)
OTHER_SIDE_PAYS = re.compile(  # "RBC to pay Ms. Biron the amount of $2,500"
    r"(?i)(?<!\bhad\s)(?:\bto|\bshall|\bmust|\bInc|^[^.;]{0,60})\s+pay\b(?:(?!\b(?:costs?|expenses|disbursements|fees)\b)[^.;$])*\$\s?\d"
)
NOT_TO_THE_LOSER = re.compile(  # costs, a payment to the winner, or words quoted from a pleading
    r"(?i)\$\s?\d[\d,.]*\s+(?:in|for|as)\s+(?:\w+\s+){0,3}?costs|\bpay\b.*\bto\s+(?:the\s+)?(?:respondents?|defendants?|minister|crown|attorney)\b|"
    r"\b(?:plaintiffs?|applicants?)\b[^.;$]{0,60}\b(?:shall|must|to)\s+pay\b|\bpay\s+(?:back|(?:the\s+)?(?:respondents?|defendants?|minister|crown|attorney))\b|"
    r"\btranslation\b|\bhad\s+to\s+pay\b"
)
PLAINTIFF_ENTITLED_TO = re.compile(r"(?i)\bplaintiffs?\s+is\s+(?:only\s+)?entitled\s+to\s+\$")


def each_side_wins(answer: Answer, english: Reading | None) -> Answer:
    """The same answer, unless a point of the order gives the other side a part of the case."""
    if not english or answer.level != "certain" or not english.points:
        return answer
    if answer.kind not in ON_THE_CASE and not (answer.kind == "special" and answer.matter in JUDGED):
        return answer
    sentence = ruling_sentence(english)
    if answer.result == "A" and sentence and CLAIM_GRANTED_IN_PART.search(sentence.words):
        ruled = (answer.kind, "A")  # the quoted sentence is the one the answer came from
        return replace(answer, kind="main", matter=None, result="M", why="said to be in part", ruled=ruled)
    if answer.result == "A":
        return _in_a_patent_action(answer, english.points)
    if answer.result == "D":
        return _something_is_given(answer, english.points)
    return answer


def _in_a_patent_action(answer: Answer, points: list[Point]) -> Answer:
    lost = _first(points, SOME_CLAIMS_INVALID) or _first(points, NOT_INFRINGED)
    if not lost:
        return answer
    gets = _first(points, PLAINTIFF_GETS)
    if gets and _first(points, STANDS_AND_INFRINGED):
        return _changed(answer, lost, "M", "some patent claims are lost")
    if _first(points, PLAINTIFF_GETS_NOTHING):
        return _changed(answer, lost, "M", "the plaintiff wins only a declaration")
    if gets:
        return answer
    if _first(points, NOT_INFRINGED):
        return _changed(answer, _first(points, NOT_INFRINGED), "D", "no patent claim is infringed")
    return answer


def _something_is_given(answer: Answer, points: list[Point]) -> Answer:
    for pattern, why in (
        (ANOTHER_PART_SENT_BACK, "one part dismissed, another sent back"),
        (LAW_DECLARED_INVALID, "dismissed, but the law is declared invalid"),
        (OTHER_SIDE_PAYS, "one claim dismissed, money awarded on another"),
        (PLAINTIFF_ENTITLED_TO, "one claim dismissed, money awarded on another"),
    ):
        given = _first(points, pattern)
        if given and not (pattern is OTHER_SIDE_PAYS and NOT_TO_THE_LOSER.search(given.words)):
            return _changed(answer, given, "M", why)
    return answer


def _first(points: list[Point], pattern: re.Pattern[str]) -> Point | None:
    return next((point for point in points if pattern.search(point.words)), None)


def _changed(answer: Answer, point: Point, result: str, why: str) -> Answer:
    return replace(answer, kind="main", matter=None, result=result, why=why, shown_by=point, ruled=None)
