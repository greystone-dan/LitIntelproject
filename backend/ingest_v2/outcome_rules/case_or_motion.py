"""Is it the case that is decided, or only a motion in it?

"The appeal is dismissed", "this application is dismissed" and "the order is set aside" may speak of a motion, and
"the motion is granted" may end the case. The opening of the reasons and the sentence itself tell which."""

from __future__ import annotations

import re
from dataclasses import replace

from .model import Answer, Reading, is_sure
from .without_trial import judgment_for, judgment_without_trial, motion_to_strike_allowed

# "The motion is dismissed" at the end of a judicial review is the review, "the motion to strike" is not
A_KIND_OF_MOTION = re.compile(
    r"(?i)\b(?:motions?\s+(?:for|to|by|record)|stay|interim|interlocutory|strik\w+|struck|interven\w+|extension|anonym\w+|confidential\w*|"
    r"adjourn\w*|video\w*|irreparable|balance\s+of|costs\s+of\s+th(?:e|is)\s+motion|affidavits?|amend\w*|request\s+to|removed\s+as|documents?)\b"
)


OF_THIS_COURT = re.compile(
    r"(?i)\b(?:orders?|judge?ments?|motions?|requ[\u00eae]tes?|prothonotar\w+|associate\s+judge|"
    r"justice|ordonnances?|jugements?|protonotaires?|juges?\s+adjoint\w*)\b"
)
# "this motion is dismissed": the review itself, when the decision is set aside or a writ was asked for
THE_REVIEW_ITSELF = re.compile(
    r"(?i)^(?!.*\b(?:interim|interlocutory|requests?\s+that|save\s+that|motions?\s+(?:for|to))\b).*?(?:\bmandamus\b|\bcertiorari\b|"
    r"\bdecision\b[^.;]{0,40}\b(?:set\s+aside|quashed)\b[^.;]{0,80}\b(?:return|remit|refer|sent))",
    re.DOTALL,
)


# "This is an appeal from the order of Prothonotary ...", "a motion under Rule 51 ..."
FROM_A_PROTHONOTARY = re.compile(
    r"(?i)\bappeal\w*\b.{0,250}?\b(?:prothonotary|associate\s+judge|case\s+management\s+judge)\b|"
    r"\bprothonotary\b.{0,250}?\bappeal(?:s|ed|ing)?\b|\brule\s+51\b|"
    r"\bset\s+aside\s+(?:the|an)\s+(?:order|decision)\s+of\s+(?:the\s+)?prothonotary\b"
)
ORDER_OF_THIS_COURT = re.compile(
    r"(?i)\b(?:my|prothonotary|justice|associate\s+judge)\b[^.;]{0,80}\border\b|\border\b[^.;]{0,60}\b(?:of|by)\s+"
    r"(?:the\s+|mr\.?\s+|madam\s+)*(?:justice|prothonotary|associate\s+judge)\b"
)
NOT_AN_ORDER_BELOW = re.compile(  # "referred to a prothonotary for assessment", "my reasons for order", "the exclusion order"
    r"(?i)\b(?:refer\w*\s+to|assess\w*\s+by|reference\s+to|before)\s+(?:an?|the)\s+(?:prothonotary|associate\s+judge)\b[^;]*|"
    r"\breasons\s+for\s+order\b|\b(?:exclusion|departure|deportation|removal|consent)\s+orders?\b"
)
AN_ACTION = re.compile(r"(?i)\b(?:plaintiffs?|defendants?|actions?|statement\s+of\s+claim)\b")
BY_A_PLAINTIFF = re.compile(  # in an action, whatever is applied for on the way is a motion
    r"(?i)\b(?:plaintiff|defendant)s?['\u2019]?s?['\u2019]?\s+applications?\b"
)
MOTION_REFUSED = re.compile(
    r"(?i)\b(?:deny|denied|denying|dismiss(?:ed|ing)?|refuse[d]?)\s+(?:the|this|these)\s+motions?\b|"
    r"\bmotions?\s+(?:is|are|will\s+be)\s+(?:dismissed|denied)\b"
)
A_REQUEST_FOR_LESS = re.compile(  # not the case itself, whatever it is called
    r"(?i)\bapplications?\s+(?:[\w'\u2019]+\s+){0,4}?(?:for\s+(?:an?\s+|the\s+)?(?:stay|hearing|security|interim|interlocutory|appeal|adjournment)|"
    r"to\s+set\s+aside\s+(?:my|justice|mr|madam))\b|\brecuse\b|\bleave\s+sought\b"
)
A_PROTHONOTARY = re.compile(
    r"(?i)\b(?:prothonotary|associate\s+(?:chief\s+)?judge|case\s+management\s+judge)\b|\brule\s+51\b"
)
JUDGMENT_CORRECTED = re.compile(
    r"(?i)\bmotions?\b.{0,120}?\bto\s+(?:correct|modify|vary|amend)\s+(?:the|"
    r"my)\s+(?:\w+\s+of\s+my\s+)?judge?ment\b"
)
SETTLEMENT_APPROVED = re.compile(
    r"(?i)\bapprov(?:al|e|ing)\s+(?:of\s+)?(?:an?\s+|the\s+)?(?:\w+\s+){0,5}?settlement\b"
)
# the settlement of a class action: "the claims are dismissed ... and such dismissal shall be a defence to any
# subsequent action"
SETTLED_BY_DISMISSAL = re.compile(
    r"(?i)\bsuch\s+dismissal\s+shall\s+be\s+a\s+defence\b|\bun\s+tel\s+rejet\s+constituera\s+un\s+moyen\s+de\s+d[e\xe9]fense\b"
)
THE_CASE_ENDS = re.compile(
    r"(?i)\b(?:actions?|claims?|judicial\s+review|notices?\s+of\s+application|proceedings?|"
    r"prohibition|mandamus)\b"
)
ONE_CLAIM_ONLY = re.compile(
    r"(?i)\b(?:one\s+of\s+the|part\s+of\s+the|portions?\s+of\s+the|some\s+of\s+the)\s+(?:plaintiffs?['\u2019]?s?['\u2019]?\s+)?"
    r"(?:claims?|actions?|statement\s+of\s+claim)\b|"
    r"\bclaims?\s+for\s+breach\s+of\s+(?:[\w\s]{0,30}?)\bis\s+struck\b|\bany\s+claims?\s+to\s+damages\b|"
    r"\bclaims?\s+(?:in\s+this\s+action\s+)?(?:that\s+are\s+founded|of\s+vicarious|for\s+punitive|relat(?:ing|ed)\s+to|under\s+paragraph)|"
    r"\baction\s+is\s+dismissed\s+in\s+so\s+far\s+as\b"
)
STAYED_A_REMOVAL = re.compile(  # "On Tuesday, March 15, 2011, I stayed ...'s removal"
    r"(?i)\W*(?:\d+\W+)?(?:I\s+will\s+(?:briefly\s+)?explain\s+why\s+)?on\b[^.]{0,40}\bI\s+(?:stayed|granted\s+(?:a|the)\s+stay\s+of)\b"
    r"[^.]{0,60}\b(?:removal|deportation)\b"
)
THE_WHOLE_CASE = re.compile(
    r"(?i)\b(?:actions?|statements?\s+of\s+claim|(?:notices?\s+of\s+)?applications?(?:\s+for\s+judicial\s+review)?)\b(?:(?!\bappeal)[^.;]){0,80}"
    r"\b(?:dismissed|struck)\b|^\W*(?:\[?\d+\]?\W*)?the\s+(?:plaintiffs?['\u2019]?s?\s+)?claim\s+is\s+(?:\w+\s+)?dismissed\b"
)
A_MOTION_ALLOWED = re.compile(
    r"(?i)\bmotions?\b[^.;]{0,120}\b(?:allowed|granted)\b|\b(?:allow|grant)\s+(?:the|"
    r"this)\s+(?:[\w'\u2019]+\s+){0,2}?motions?\b"
)
FINAL_INJUNCTION = re.compile(
    r"(?i)\binjunctions?\b[^.;]{0,40}\buntil\s+(?:the\s+)?expir|\bdeliver\s+up\b[^.;]{0,120}\binfring"
)
A_STAY_GRANTED = re.compile(
    r"(?i)^(?!.*\b(?:refus\w+|den(?:y|ied)|lift\w*|vacat\w+|judge?ment|appeal)\b).*?(?:"
    r"\bstays?\b(?:(?!\bstay)[^.;]){0,220}?\b(?:is|are|be|was|were|will\s+be)\s+(?:\w+\s+)?(?:granted|allowed|ordered)\b|"
    r"\bgrant\s+(?:a|the|this)\s+(?:motion\s+for\s+(?:a|the)\s+)?stay\b|"
    r"\b(?:is|are|be|will\s+be)\s+(?:\w+\s+)?stayed\b|\bto\s+stay\b[^.;]{0,200}\b(?:is|are|be)\s+(?:\w+\s+)?(?:granted|allowed)\b)",
    re.DOTALL,
)
REVIEW_GRANTED_TOO = re.compile(
    r"(?i)\band\s+(?:the|this)\s+application\s+for\s+judicial\s+review\s+(?:is|are)\s+(?:granted|"
    r"allowed)\b"
)
PAPERS_STRUCK = re.compile(
    r"(?i)^\W*(?:\[?\d+\]?\W*)?(?:(?:the|these|this|whereas[^:]{0,160}?,)\s+){0,2}(?:documents?|pages?|(?:sub)?paragraphs?|passages?|exhibits?|tabs?|affidavits?)\b"
    r"[^.;]{0,250}\b(?:struck|stricken|expunged)\b"
)
PARTY_STRUCK = re.compile(
    r"(?i)\b(?:strik\w+|struck)\b(?:[^.;]|\b[A-Z]\.){0,80}\bas\s+a\s+(?:party\b|defendant\b|respondent\b)"
)
MOTION_DISMISSED = re.compile(r"(?i)\bmotions?\s+(?:is|are|be|will\s+be)\s+(?:hereby\s+)?dismissed\b")
STRUCK_ONLY_IN_PART = re.compile(
    r"(?i)\bstr(?:uck|icken)\b[^.;]{0,20}\b(?:to\s+the\s+extent\s+only|only\s+(?:to\s+the\s+extent|"
    r"in\s?so\s?far))\b"
)
FOUND_IN_CONTEMPT = re.compile(
    r"(?i)\b(?:found|find|finds|declare[sd]?|is|are|be)\b[^.;]{0,60}\b(?:guilty\s+of|in)\s+contempt\b"
)


def case_or_motion(answer: Answer, english: Reading, french: Reading | None, court: str) -> Answer:
    """The same ruling, under the name of what it decides."""
    if not answer.result:
        return answer
    readings = [r for r in (english, french) if r and r.result]
    sentence = english.sentence or ""
    if english.on_motion:
        if court == "FC":
            answer = _on_a_motion_in_fc(answer, readings)
        elif answer.kind == "main":
            answer = _on_a_motion(answer, readings)
    if answer.kind == "motion":
        if english.opens_the_case:
            answer = answer if A_KIND_OF_MOTION.search(sentence) else _named(answer, kind="main")
        elif court == "FC" and THE_REVIEW_ITSELF.search(sentence):
            answer = _named(answer, kind="main")
    if court == "FC":
        answer = _in_federal_court(answer, english, french, readings)
    if answer.kind == "motion" and answer.result == "A" and A_STAY_GRANTED.search(sentence):
        answer = _named(answer, kind="special", matter="stay")
    return answer


def _in_federal_court(
    answer: Answer, english: Reading, french: Reading | None, readings: list[Reading]
) -> Answer:
    if answer.kind in ("main", "decision", "special"):
        answer = _about_this_courts_own_order(answer, english)
        if any(SETTLED_BY_DISMISSAL.search(r.sentence or "") for r in readings):
            answer = _named(answer, kind="motion", result="A")
    if answer.result in ("A", "M") and answer.kind in ("main", "decision", "bare", "motion"):
        answer = _judgment_or_order_of_this_court(answer, english, readings)
    if answer.kind == "main" and answer.result in ("A", "M") and english.matter == "app":
        if BY_A_PLAINTIFF.search(english.sentence or ""):
            answer = _named(answer, kind="motion")
    if answer.kind == "motion" or answer.kind == "main" and answer.result == "M":
        answer = _more_than_a_motion(answer, english)
    if answer.result == "D" and STRUCK_ONLY_IN_PART.search(english.sentence or ""):
        return _named(answer, kind="motion", result="M")
    if answer.kind in ("main", "bare") and answer.result == "D":
        answer = _only_a_motion_fails(answer, english, french)
    if answer.kind == "motion" and answer.result == "D":
        won = judgment_for(english.sentence or "")
        if won:
            answer = _named(answer, kind="main", result=won)
    return answer


def _named(answer: Answer, **changes: str) -> Answer:
    """The same ruling under another name: the quote is still the sentence that was read."""
    return replace(answer, ruled=answer.ruled or (answer.kind, answer.result), **changes)


def _judgment_or_order_of_this_court(answer: Answer, english: Reading, readings: list[Reading]) -> Answer:
    """Federal Court: a judgment given without a trial decides the case, an order of this court set aside decides a motion."""
    if answer.why.startswith("struck, but may"):
        return answer
    won = judgment_without_trial(english.opening, english)
    if won and answer.level in ("certain", "likely"):
        return _named(answer, kind="main", result=won)
    if (
        answer.kind == "main"
        and answer.result == "M"
        and ONE_CLAIM_ONLY.search(english.sentence or "")
        and "struck" in english.sentence
    ):
        if re.search(r"(?i)\bmotions?\b", english.opening):
            return _named(answer, kind="motion")
    if answer.kind == "motion" or any(r.kind == "main" and r.matter == "jr" for r in readings):
        return answer
    sentence = NOT_AN_ORDER_BELOW.sub(" ", english.sentence or "")
    if (
        FROM_A_PROTHONOTARY.search(english.opening)
        or english.matter == "appeal"
        and A_PROTHONOTARY.search(english.opening)
        or re.search(r"(?i)\bprothonotary|\bassociate\s+judge", sentence)
        or answer.kind == "decision"
        and ORDER_OF_THIS_COURT.search(sentence)
        and not re.search(r"(?i)\bjudicial\s+review\b", english.opening)
    ):
        return _named(answer, kind="motion")
    if FOUND_IN_CONTEMPT.search(sentence):
        return _named(answer, kind="special", matter="contempt")
    return answer


def _more_than_a_motion(answer: Answer, english: Reading) -> Answer:
    """Federal Court: an order set aside or a motion granted, and the case itself ends in the same order."""
    order, sentence = english.places.get("order"), english.sentence or ""
    if answer.kind == "motion" and answer.result == "A" and REVIEW_GRANTED_TOO.search(sentence):
        return _named(answer, kind="main")
    set_aside = " ".join(contrary.words for contrary in english.contrary)
    if (
        A_PROTHONOTARY.search(f"{english.opening} {set_aside}")
        and english.kind == "main"
        and english.matter not in ("appeal", None)
    ):
        if order and order.result == "D" and order.plain and THE_WHOLE_CASE.search(sentence):
            return _named(answer, kind="main", result="D")
    if answer.kind == "motion" and answer.result == "A" and FINAL_INJUNCTION.search(sentence):
        return _named(answer, kind="main")
    return answer


def _the_case_ends_with_the_appeal(sentence: str) -> bool:
    """ "The appeal is dismissed and the statement of claim is struck out"."""
    return bool(
        THE_WHOLE_CASE.search(sentence) and re.search(r"(?i)\bappeal\b[^.;]*\bdismissed\s+and\b", sentence)
    )


def _only_a_motion_fails(answer: Answer, english: Reading, french: Reading | None) -> Answer:
    """Federal Court: "the appeal is dismissed", "this application is dismissed" may only refuse a motion."""
    opening, sentence = english.opening, english.sentence or ""
    if STAYED_A_REMOVAL.match(opening):
        return replace(
            answer, result="A", kind="special", matter="stay", why="the opening announces it", ruled=None
        )
    ends = THE_CASE_ENDS.search(sentence)
    if PAPERS_STRUCK.search(sentence):
        in_part = any(place.level == "motion" and place.result == "M" for place in english.places.values())
        return _named(answer, kind="motion", result="M" if in_part else "A")
    if PARTY_STRUCK.search(sentence):
        return _named(answer, kind="motion", result="A")
    if (
        not english.opens_the_case
        and MOTION_DISMISSED.search(sentence)
        and not THE_WHOLE_CASE.search(sentence)
    ):
        return _named(answer, kind="motion")
    if english.matter == "appeal":
        only_the_motion = A_PROTHONOTARY.search(opening) and not _the_case_ends_with_the_appeal(sentence)
        return _named(answer, kind="motion") if only_the_motion else answer
    if re.search(r"(?i)\brule\s+51\b", opening) and not ends:
        return _named(answer, kind="motion")
    if A_REQUEST_FOR_LESS.search(sentence) or MOTION_REFUSED.search(opening) and not ends:
        return _named(answer, kind="motion")
    if not re.search(r"(?i)\bmotions?\b|\bmoves?\s+(?:under|pursuant|to|the\s+court)\b", opening):
        return answer
    orders = [r.places["order"] for r in (english, french) if r and "order" in r.places]
    if (
        answer.why == "clear conclusion"
        and orders
        and all(p.level == "motion" and p.result == "D" for p in orders)
    ):
        return _named(answer, kind="motion")
    whole = THE_WHOLE_CASE.search(sentence) or motion_to_strike_allowed(opening, sentence)
    if ONE_CLAIM_ONLY.search(sentence) or ONE_CLAIM_ONLY.search(opening) and not whole:
        return _named(answer, kind="motion", result="A")  # judgment on one claim, the rest goes on
    if (
        english.matter == "app"
        and AN_ACTION.search(opening)
        and not ends
        and not A_MOTION_ALLOWED.search(sentence)
    ):
        return _named(answer, kind="motion")
    return answer


def _about_this_courts_own_order(answer: Answer, english: Reading) -> Answer:
    """Federal Court: contempt of an order, a judgment corrected, a settlement approved."""
    opening, sentence = english.opening, english.sentence or ""
    if re.search(r"(?i)\bcontempt\b", opening):
        if answer.result == "D" and re.search(r"(?i)\bcontempt\b|\bshow[\s-]cause\b", sentence):
            return _named(answer, kind="special", matter="contempt")
        if answer.result == "A" and (
            FOUND_IN_CONTEMPT.search(opening) or re.search(r"(?i)\bcontempt\b|\bfines?\b", sentence)
        ):
            return _named(answer, kind="special", matter="contempt")
    if JUDGMENT_CORRECTED.search(opening) and not re.search(
        r"(?i)\b(?:motion|application|request)\b", sentence
    ):
        return _named(answer, kind="motion", result="A")  # the sentence is quoted from the corrected judgment
    if SETTLEMENT_APPROVED.search(opening) and re.search(r"(?i)\bdiscontinued\b|\bpay\b", sentence):
        return _named(answer, kind="motion", result="A")
    return answer


def _on_a_motion(answer: Answer, readings: list[Reading]) -> Answer:
    """ "Reasons for order" of the Court of Appeal: an "application" there is a motion, not the case."""
    on_case = [r for r in readings if r.kind == "main"]
    if any(r.matter != "app" and is_sure(r, "main") for r in on_case):
        return answer
    if answer.result == "D" and any(r.kind == "motion" and r.result == "A" for r in readings):
        return answer  # the motion to dismiss the appeal is granted
    motions = [r for r in readings if is_sure(r, "motion")]
    if len({r.result for r in motions}) == 1:
        return replace(answer, kind="motion", result=motions[0].result)
    if all(r.matter == "app" for r in on_case) or any(r.kind == "motion" for r in readings):
        return replace(answer, kind="motion")
    if (
        on_case
        and answer.level == "certain"
        and not any(place.firm for r in on_case for place in r.places.values())
    ):
        return replace(answer, level="likely", why="the case named, but a motion is decided")
    return answer


def _on_a_motion_in_fc(answer: Answer, readings: list[Reading]) -> Answer:
    """The reasons open with a motion: an "application", an "order" or an "appeal" from a prothonotary is that motion."""
    on_order = answer.kind == "special" and any(r.matter in ("award", "declared") for r in readings)
    if not on_order and answer.kind not in ("main", "decision", "bare", "soft"):
        return answer
    if any(r.kind == "main" and r.matter in ("jr", "action") for r in readings):
        return answer
    if answer.kind == "decision" and not any(
        OF_THIS_COURT.search(r.sentence or r.words or "") for r in readings
    ):
        return answer  # a decision under review is set aside
    if answer.result == "D" and any(r.kind == "motion" and r.result == "A" for r in readings):
        return answer  # the motion to dismiss the case is granted
    if answer.result == "D" and any(_the_case_ends_with_the_appeal(r.sentence or "") for r in readings):
        return answer
    return _named(answer, kind="motion")
