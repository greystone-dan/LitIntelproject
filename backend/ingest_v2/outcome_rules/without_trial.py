"""Federal Court: judgment without a trial. When the plaintiff gets it the action succeeds, when the defendant gets it the action is over."""

from __future__ import annotations

import re

from .model import Reading

JUDGMENT = (
    r"(?:summary\s+(?:judge?ment|trial|dismissal)|default\s+judge?ment|judge?ment\s+(?:by|"
    r"in)\s+default|judge?ment\s+sommaire|jugement\s+par\s+d\u00e9faut)"
)
# the motion before the court asks for such a judgment: "moves for summary judgment", "a motion by the plaintiff for default judgment"
ASKED = re.compile(
    r"(?i)\b(?:motions?|applications?|mov(?:es?|ed|ing)|seek(?:s|ing)?|sought|requests?|requested|applies|applied)\b[^.]{0,200}?"
    r"(?<!partial\s)\b" + JUDGMENT
)
GRANTED = re.compile(r"(?i)\b(?:grant\w*|allow\w*|entitled\s+to|accueill\w+|accord\w+)\b")
ONLY_A_PART = re.compile(
    r"(?i)\bpartial\b|\bin\s+part\b|\bpartially\b|\bcounter-?claim\w*|\bissues?\b|\bpoints?\b|\binsofar\b|\bexcept\b|\botherwise\b|"
    r"\bcertain\b|\bsome\s+of\b|\bclaims?\s+\d|\bparagraphs?\s+\d|\bas\s+follows\b|\bset(?:ting)?\s+aside\b|\bvacat\w+"
)
FOR_THE = r"\b(?:to|in\s+favou?r\s+of|for)\s+(?:the\s+)?"
PLAINTIFF = r"(?:plaintiffs?|minister|crown|administrator|her\s+majesty|his\s+majesty)"
WINNER = (
    (
        "A",
        re.compile(
            r"(?i)"
            + FOR_THE
            + r"plaintiffs?\b|\bagainst\s+(?:each\s+of\s+)?(?:the\s+)?(?:following\s+)?defendants?\b|"
            r"\bplaintiffs?['\u2019]?s?\s+favou?r\b|\bplaintiffs?\s+(?:is|are)\s+(?:hereby\s+)?(?:granted|entitled)"
        ),
    ),
    (
        "D",
        re.compile(
            r"(?i)"
            + FOR_THE
            + r"defendants?\b|\bagainst\s+(?:the\s+)?plaintiffs?\b|\bdefendants?['\u2019]?s?\s+favou?r\b|"
            r"\bdefendants?\s+(?:is|are)\s+(?:hereby\s+)?(?:granted|entitled)"
        ),
    ),
)
MOVING_PARTY = (
    ("A", re.compile(r"(?i)\b" + PLAINTIFF + r"['\u2019]?s?['\u2019]?\s+(?:motion|application|request)")),
    ("D", re.compile(r"(?i)\bdefendants?['\u2019]?s?['\u2019]?\s+(?:motion|application|request)")),
)
WHO_ASKS = (
    (
        "A",
        re.compile(
            r"(?i)\b(?:by|on\s+behalf\s+of)\s+(?:the\s+)?plaintiffs?\b|\bplaintiffs?\b[^.]{0,80}?\b(?:brings?|brought|mov(?:es?|ed)|seeks?|sought|"
            r"requests?|requested|appl(?:y|ies|ied)|filed|presented|has\s+presented)\b|\bplaintiffs?['\u2019]s?\s+(?:motion|application)"
        ),
    ),
    (
        "D",
        re.compile(
            r"(?i)\b(?:by|on\s+behalf\s+of)\s+(?:the\s+)?defendants?\b|\bdefendants?\b[^.]{0,80}?\b(?:brings?|brought|mov(?:es?|ed)|seeks?|sought|"
            r"requests?|requested|appl(?:y|ies|ied)|filed|presented)\b|\bdefendants?['\u2019]s?\s+(?:motion|application)|"
            r"\bdismiss\w*\s+(?:the\s+|this\s+)?(?:plaintiffs?['\u2019]?s?\s+)?(?:action|claim|statement\s+of\s+claim)"
        ),
    ),
)
ACTION_DISMISSED = re.compile(
    r"(?i)\b(?:grant|allow)\w*\b[^;]{0,200}\b(?:summary|motions?|applications?)\b[^;]{0,200}\bdismiss(?:ed|ing|es)?\s+"
    r"(?:the\s+|this\s+)?(?:plaintiffs?['\u2019]?s?\s+)?action\b|"
    r"\bmotions?\b[^;]{0,120}\b(?:grant|allow)ed\b[^.;]{0,20}\band\s+(?:the|this)\s+(?:underlying\s+)?"
    r"(?:application|action|appeal|notice\s+of\s+application|statement\s+of\s+claim)[^.;]{0,60}\b(?:is|are|be)\s+(?:hereby\s+)?"
    r"(?:dismissed|struck(?!\s+(?:out\s+)?(?:in\s+part|with\s+leave)))"
)


JUDGMENT_FOR = re.compile(
    r"(?i)\bjudge?ment\s+(?:is|be|shall\s+be|will\s+be)\s+(?:hereby\s+)?(?:granted|entered|given|rendered)\s+"
    r"(?:in\s+favou?r\s+of|for)\s+the\s+(plaintiff|defendant)"
)
TO_END_IT = re.compile(
    r"(?i)\b(?:motion|application|order|seek\w*|request\w*)\b.{0,200}?\b(?:strik\w+(?:\s+out)?|dismiss\w*|quash\w*)\b.{0,60}?"
    r"\b(?:applications?|appeal|action|statement\s+of\s+claim|claim)\b"
)


THE_CASE = (
    r"(?:(?:further\s+)?(?:re-?)?(?:amended\s+)?(?:statements?\s+of\s+claims?|notices?\s+of\s+applications?)|claims?|actions?|proceedings?|"
    r"applications?(?:\s+for\s+(?:leave\s+and\s+(?:for\s+)?)?judicial\s+review)?)"
)
STRIKE_IT = (
    r"\b(?:strik(?:e|ing)|dismiss(?:ing)?)(?:\s+out)?\s+(?:(?:the|this|these|his|her|their|its|both|all|two)\s+)*"
    r"(?:(?!\w*(?:defence|counter))[\w.'\u2019-]+\s+){0,4}?" + THE_CASE + r"\b"
)
MOTION_TO_STRIKE_ALLOWED = re.compile(
    r"(?i)\bmotions?\b[^.;]{0,90}?"
    + STRIKE_IT
    + r"[^;]{0,160}?\b(?:is|are|be)\s+(?:\w+\s+)?(?:granted|allowed)\b|"
    r"\b(?:grants?|allows?)\b[^.;]{0,60}\bmotions?\b[^.;]{0,60}?" + STRIKE_IT + r"|"
    r"\bmotions?\b[^.;]{0,60}\b(?:granted|allowed)\b[^.;]{0,20}\bstriking\s+(?:out\s+)?the\s+(?:[\w'\u2019]+\s+)?"
    + THE_CASE
    + r"\b|"
    r"\bmotions?\b[^;]{0,160}\ballow\w*\b[^;]{0,120}\b"
    + THE_CASE
    + r"\b[^;]{0,60}\b(?:be\s+)?(?:struck|dismissed)\b|"
    r"\b(?:grant|allow)s?\b[^.;]{0,60}\bmotions?\b[^.;]{0,60}\border\s+that\b[^;]{0,60}\b"
    + THE_CASE
    + r"\b[^;]{0,90}\bbe\s+(?:struck|dismissed)\b"
)
MOTION_ALLOWED = re.compile(  # "the defendants' motion is granted with costs"
    r"(?i)^\W*(?:\[?\d+\]?\W*)?(?:(?:it\s+is|this|the)\s+(?:court\S*\s+)?(?:order\w*|judge?ment\s+is)\s+that\s+)?(?:the|this|these)\s+"
    r"(?:(?:defendants?|respondents?|crown|attorney\s+general)['\u2019]?s?['\u2019]?\s+)?motions?(?:\s+to\s+strike(?:\s+out)?)?\s+(?:is|are|be)\s+"
    r"(?:hereby\s+)?(?:granted|allowed)\b"
)
TO_STRIKE = re.compile(
    r"(?i)\b(?:motions?|seeks?|mov(?:es?|ed)|requests?|asks?|asking|order)\b[^.]{0,160}?" + STRIKE_IT
)
NOT_THE_WHOLE_OF_IT = re.compile(
    r"(?i)(?<!\bat\s)\b(?:sub)?para(?:graph)?s?\b"
    r"(?!\s+\d[\d.]*\s?\([^.;]{0,40}\bof\s+the\b[^.;]{0,60}\b(?:Rules|Regulations|Act)\b)|"
    r"\bportions?\b|\bparts?\b|\bpartial\w*|\bcertain\b|\bsome\s+of\b|\baffidavits?\b|\breports?\b|"
    r"\bmemorandum\b|\bdefence\b|\bcounter-?claim|\ball\s+references\b|\bas\s+a\s+(?:party|defendant|respondent)\b|\bas\s+against\b|"
    r"\bin\s?so\s?far\b|\bwithout\s+prejudice\b|(?<!without\s)\bleave\s+to\s+(?:file|serve|amend|re)|\b(?:may|opportunity\s+(?:for|to))\b|"
    r"\bright\s+to\s+re|\bappeal\w*|\bset(?:ting)?\s+aside\b|\bvar(?:y|ied)\b|\bprothonotary|\bassociate\s+judge|\bextension\b"
)


def motion_to_strike_allowed(opening: str, sentence: str) -> bool:
    """The whole claim or application is struck on a motion, and nothing says that it may be filed again."""
    if NOT_THE_WHOLE_OF_IT.search(sentence):
        return False
    if MOTION_TO_STRIKE_ALLOWED.search(sentence):
        return True
    return bool(
        MOTION_ALLOWED.search(sentence)
        and TO_STRIKE.search(opening)
        and not NOT_THE_WHOLE_OF_IT.search(opening)
        and not re.search(r"(?i)\balternativ\w+|\bor\s+stay|\bstaying\b", opening)
    )


def _motion_granted_and_case_dismissed(reading: Reading) -> bool:
    """ "The motion to strike is allowed. The application is struck out.": one ruling, not a divided one."""
    dismissed = {matter for matter, result in reading.pairs if result == "D"}
    granted = {matter for matter, result in reading.pairs if result == "A"}
    return bool(
        dismissed
        and granted
        and dismissed <= {"jr", "appeal", "action", "app"}
        and granted <= {"motion", "app", "decision", "none"}
        and not dismissed & granted
    )


def judgment_for(sentence: str) -> str | None:
    """ "The defendants' motion is dismissed and judgment is granted in favour of the plaintiffs"."""
    found = JUDGMENT_FOR.search(sentence)
    return {"plaintiff": "A", "defendant": "D"}[found.group(1).lower()] if found else None


def judgment_without_trial(opening: str, reading: Reading) -> str | None:
    """A when the plaintiff gets judgment on a motion, D when the defendant does, None when it is not that or not clear."""
    sentence = reading.sentence or ""
    if re.search(r"(?i)\bdismissing\b[^.;]{0,60}\bas\s+against\s+the\s+defendant", sentence):
        return None  # one of several defendants is out
    if TO_END_IT.search(opening) and _motion_granted_and_case_dismissed(reading):
        return "D"
    if motion_to_strike_allowed(opening, sentence):
        return "D"
    if ACTION_DISMISSED.search(sentence) and not re.search(
        r"(?i)\bin\s+part\b|counter-?claim|\bagainst\s+the\s+defendant", sentence
    ):
        return "D"
    named = re.search(JUDGMENT, sentence, re.IGNORECASE)
    asked = ASKED.search(opening)
    if not (named or asked) or not GRANTED.search(sentence) or ONLY_A_PART.search(sentence):
        return None
    if re.search(r"(?i)\bpartial\s+summary|\bcounter-?claim|\bon\s+(?:the\s+)?issues?\b", opening):
        return None
    if not re.search(
        r"(?i)\b(?:motions?|applications?|requests?|judge?ment|trial|requ[\u00eae]tes?)\b", sentence
    ):
        return None
    for place, sides in ((sentence, WINNER), (sentence, MOVING_PARTY), (opening if asked else "", WHO_ASKS)):
        found = {result for result, pattern in sides if pattern.search(place)}
        if len(found) == 1:
            return found.pop()
        if found:
            return None
    return None
