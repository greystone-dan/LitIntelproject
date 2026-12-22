"""Federal Court: "this application" is only a request on the way: a stay, a new party, more time, costs, contempt."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import NamedTuple

from .decided_by_the_order import A_HEADING
from .model import Answer, Point, Reading
from .point_by_point import JUDGED, ON_THE_CASE, ends_the_case, ruling_sentence

FAR = 400  # the request is named at the start of the opening
ASKS = r"\b(?:applications?|motions?|requests?|requesting|appl(?:y|ies|ied)|seeks?|seeking|sought|asks?|asked|moves?|moved)\b"
# --- the hearing is a review of someone else's ruling, or the case itself ---
UNDER_REVIEW = re.compile(
    r"(?i)\bjudicial\s+review\b|(?<!\bmy\s)\bdecisions?\b|\b(?:division|board|tribunal|panel|officer|commission|registrar|director)\b|"
    r"\bIAD\b|\bjudge?ments?\b|\bdeclarat\w+|"
    r"\b(?:dismiss|strik)(?:e|ing)?\s+(?:out\s+)?(?:this|the)\s+(?:underlying\s+)?(?:application|action|proceeding)"
)
WHOLE_CASE = r"(?:judicial\s+reviews?|actions?|claims?|proceedings?)"
RULED = r"(?:dismiss\w*|den(?:y|ied)|grant\w*|allow\w*)"
ON_THE_WHOLE = re.compile(
    rf"(?i)\b{WHOLE_CASE}\b[^.;]{{0,120}}\b(?:{RULED}|struck)\b|\b{RULED}\b[^.;]{{0,40}}\b{WHOLE_CASE}\b|\bstruck\b|"
    r"\bdecision\b[^.;]{0,200}\b(?:set\s+aside|quashed)\b|\bset(?:s|ting)?\s+aside\b[^.;]{0,60}\bdecision\b|"
    r"\bwithout\s+leave\b|\bmotion\b[^.;]{0,120}\band\s+(?:the|this)\s+application\b|"
    r"\b(?:sent|referred|remitted|returned)\s+(?:back|to)\b|\bjudge?ment\s+(?:for|against|in\s+favou?r)\b"
)


class Request(NamedTuple):
    pattern: re.Pattern[str]
    kind: str = "motion"
    matter: str | None = None
    never_the_case: bool = False  # so the order need not be searched for a ruling on the case


def _asked(what: str) -> re.Pattern[str]:
    return re.compile(rf"(?i){ASKS}(?:(?!\bjudicial\s+review\b)[^.;]){{0,90}}?{what}")


REQUESTS = (
    Request(
        _asked(
            r"\bstay(?:ing)?\b[^.;]{0,60}\b(?:removal|deportation|departure\s+order|proceedings?|execution)\b"
        )
    ),
    Request(_asked(r"\b(?:lift|vary|extend)\s+(?:the|a)\s+(?:stay|injunction)\b")),
    Request(
        _asked(r"(?<!\bfinal\sor\s)\b(?:interlocutory|interim)\s+(?:relief|(?:\w+\s+){0,2}injunct\w+)"),
        never_the_case=True,
    ),
    Request(_asked(r"\binjunction\b[^.;]{0,80}\b(?:pending|until)\b")),
    Request(
        re.compile(r"(?i)^\W*this\s+is\s+an\s+application\s+for\s+an\s+injunction\b[^.;]*\bdefendants?\b")
    ),
    Request(_asked(r"\bto\s+be\s+(?:added|joined)\s+as\b")),
    Request(_asked(r"\b(?:to\s+intervene|interven[eo]r\s+status|status\s+as\s+(?:an\s+)?interven\w+)\b")),
    Request(_asked(r"\bto\s+remove\b[^.;]{0,120}\b(?:counsel|solicitors?|attorneys?)\s+of\s+record\b")),
    Request(_asked(r"\bfor\s+(?:an?\s+)?extension\s+of\s+(?:the\s+)?time\b")),
    Request(_asked(r"\bleave\s+to\s+(?:file|amend|serve|adduce|call)\b")),
    Request(_asked(r"\bissu\w+\s+(?:of\s+)?subpoenas?\b")),
    Request(
        _asked(r"\b(?:pursuant\s+to|under)\s+rules?\s+(?:369\s+and\s+)?(?:41|51|97|151|397|399)\b"),
        never_the_case=True,
    ),
    Request(_asked(r"\b(?:confidentiality|protective)\s+order\b")),
    Request(_asked(r"\bcarriage\s+of\b"), never_the_case=True),
    Request(_asked(r"\bsecurity\s+for\s+costs\b")),
    Request(re.compile(r"(?i)\b(?:inability|unable|waiv\w+|exempt\w+)\b[^.;]{0,60}\bfiling\s+fees?\b")),
    Request(_asked(r"\bin\s+contempt\b"), "special", "contempt"),
    Request(
        re.compile(r"(?i)\b(?:found|pled|pleaded)\b[^.;]{0,20}\b(?:in|to)\s+contempt\b"),
        "special",
        "contempt",
        True,
    ),
)
# --- "the amendments ... ought to be allowed": the ruling itself names a step ---
AMENDMENTS = re.compile(r"(?i)\bamendments\b[^.;]{0,300}\b(?:allowed|permitted)\b")
AN_OBJECTION = re.compile(
    r"(?i)(?<!conscientious\s)\bobjection\b[^.;]{0,200}\b(?:allowed|upheld|sustained|dismissed|overruled)\b"
)
OBJECTION_REFUSED = re.compile(r"(?i)\b(?:dismissed|overruled)\b")
THE_CASE_RULED_ON = re.compile(rf"(?i)\b(?:applications?|appeals?|{WHOLE_CASE})\b[^.;]{{0,120}}\b{RULED}\b")
THE_TEST_FOR_A_STAY = re.compile(r"(?i)\bToth\s+test\b|\birreparable\s+harm\b")
A_PLEADING_STRUCK = re.compile(r"(?i)\bstr(?:uck|icken|ik\w+)\b")
# --- only the costs are left ---
ABOUT_COSTS = re.compile(
    r"(?i)\b(?:motions?\b.{0,60}?\bfor|submissions?\s+(?:on|regarding|about|concerning)|(?:amount|award|issue|matter|question|quantum|"
    r"assessment|determination)\s+of|claimed\s+its|address\w*(?:\s+interest\s+and)?|entitle\b[^.;]{0,60}\bto)\s+(?:the\s+|its\s+)?(?:issue\s+of\s+)?costs\b"
)
RULED_BEFORE = re.compile(r"(?i)\b(?:was|were)\s+(?:dismissed|allowed|granted)\b")
TOLD_IN_THE_OPENING = re.compile(r"(?i)\bI\s+(?:found\s+in\s+favou?r|released\s+my)\b")
A_SIGNATURE = re.compile(
    r"(?i)^\W*(?:[\"\u201c\u00ab]|certified\b|(?:chief\s+)?(?:justice|judge|prothonotary)\W*$|[^,;$]{3,40},\s*(?:senior\s+)?(?:juri\w+|translat\w+|revis\w+|LL\.?\s?[BL])\b)"
)
ON_COSTS = re.compile(r"(?i)\bcosts?\b|\ball-inclusive\s+amount\b|\binterest\b|\btariff\b")
A_JUDGMENT = re.compile(
    r"(?i)\bdamages\b|\bjudge?ment\s+(?:for|against|in\s+favou?r)\b|\bpermanent\w*\b|\binfring\w+"
)


def a_side_matter(answer: Answer, english: Reading | None) -> Answer:
    """The same answer, under the name of the request, when nothing else was before the judge."""
    if not english or answer.level != "certain" or not answer.result:
        return answer
    if answer.kind not in ON_THE_CASE and not (answer.kind == "special" and answer.matter in JUDGED):
        return answer
    sentence = ruling_sentence(english)
    if _only_costs_are_left(english, sentence):
        return replace(answer, kind="other_costs", result=None, matter=None)
    said = [point for point in (answer.shown_by, sentence, *english.points) if point]
    if any(ends_the_case(point.words, False) or A_PLEADING_STRUCK.search(point.words) for point in said):
        return answer
    named = _by_the_ruling(answer, english, sentence)
    if named:
        return named
    request = _request(english.opening[:FAR]) or sentence and _request(sentence.words)
    if request and (request.never_the_case or not any(ON_THE_WHOLE.search(point.words) for point in said)):
        return _named(answer, request)
    return answer


def _only_costs_are_left(english: Reading, sentence: Point | None) -> bool:
    """The case was ruled on before, and every point of this order is about costs or interest."""
    said = [point.words for point in english.points]
    terms = [words for words in said if not A_HEADING.search(words) and not A_SIGNATURE.search(words)]
    if not terms and sentence and ABOUT_COSTS.search(english.opening):
        return bool(ON_COSTS.search(sentence.words))
    if not terms or not all(ON_COSTS.search(words) and not A_JUDGMENT.search(words) for words in terms):
        return False
    told = ABOUT_COSTS.search(english.opening) or TOLD_IN_THE_OPENING.search(english.opening)
    return bool(told or sentence and RULED_BEFORE.search(sentence.words))


def _by_the_ruling(answer: Answer, english: Reading, sentence: Point | None) -> Answer | None:
    """The ruling itself is about evidence or a pleading."""
    if not sentence:
        return None
    if AN_OBJECTION.search(sentence.words):
        return _named(answer, Request(AN_OBJECTION))
    if answer.result == "D" and THE_TEST_FOR_A_STAY.search(sentence.words):
        return _named(answer, Request(THE_TEST_FOR_A_STAY))
    if AMENDMENTS.search(sentence.words) and not english.points:
        return _named(answer, Request(AMENDMENTS))
    objection = next((point for point in english.points if AN_OBJECTION.search(point.words)), None)
    if objection and not any(
        THE_CASE_RULED_ON.search(point.words) or point.start <= sentence.start < point.end
        for point in english.points
    ):
        result = "D" if OBJECTION_REFUSED.search(objection.words) else "A"
        return _named(answer, Request(AN_OBJECTION), result=result, shown_by=objection)
    return None


def _request(words: str) -> Request | None:
    for request in REQUESTS:
        match = request.pattern.search(words)
        if match and not UNDER_REVIEW.search(words[: match.end()]):
            return request
    return None


def _named(answer: Answer, request: Request, **changes: str | Point | None) -> Answer:
    ruled = answer.ruled or (answer.kind, answer.result)
    return replace(answer, kind=request.kind, matter=request.matter, ruled=ruled, **changes)
