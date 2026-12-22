"""Last step: an order that rules both ways, or a ruling on one part only, is not a plain win or loss."""

from __future__ import annotations

import re
from dataclasses import replace

from .both_ways import squeeze
from .model import Answer, Reading
from .passage import AN_APPLICATION_UNDER_A_RULE, PROTHONOTARY
from .plain import is_plain_in_french

# --- words of an order that only look like a contrary ruling ---
COURTS_OWN_ORDER = re.compile(
    r"(?i)\border(?:\s+of\s+this\s+court|\s+dated|\s+issued)?\b[^.;]{0,120}\b(?:of\s+this\s+court|"
    r"staying|scheduling|adjourning|granting\s+leave|allowing\s+the\s+applicant)|"
    r"\bthis\s+court[\u2019']?s?\s+(?:previous\s+)?order|\bstay\s+of\b|\bscheduling\b|"
    r"\bbifurcation\b|\badjourn"
)
STATUTE_TEXT = re.compile(r"^\W*(?:\d+(?:\.\d+)?\W*)?\(\w{1,4}(?:\.\d)?\)\s|^\W*\d+\.?\s*\(\d")
NOT_A_GRANT = re.compile(
    r"(?i)\bstanding\b|\bgranted\s+(?:access|leave)|\bissued\s+under\b|\bturned\s+down\b|"
    r"\bis\s+denied\b|\bpatent\s+shall\s+be\b|\bintervene\b|\blump\s+sum|\bpermission\b"
)
NOT_A_REFUSAL = re.compile(
    r"(?i)\btrade-?\s?marks?\b|\bopposition\b|\bcitizenship\b|\brefugee|\bregistration\b|"
    r"\bclaim\s+for\s+protection|\bheld\b|\bprescribed\b|\bdeemed\b|\bclaims?\s+(?:in\s+conflict|"
    r"\d)|\ballegations?\b|\bunless\b|\bif\b|\bwill\s+not\b|\bshall\s+not\b|\bconfirming\b|"
    r"\bshould\b"
)
# --- the ruling covers a part only ---
NOUN = r"(?:applications?|actions?|appeals?|motions?|claims?|judicial\s+review)"
ALLOWED_ON_A_PART = re.compile(
    rf"(?i)\b{NOUN}\b[^.;]{{0,120}}\b(?:is|are|be)\s+(?:\w+ly\s+)?(?:allowed|"
    rf"granted)\s*,?\s+(?:but\s+)?(?:only\s+)?(?:with\s+respect\s+to|in\s+respect\s+of|"
    rf"in\s+relation\s+to|as\s+(?:it|they)\s+relates?\s+to|in\s?sofar\s+as|to\s+the\s+extent|"
    rf"for\s+the\s+applicant)\b(?!\s+(?:the\s+)?costs)|\b{NOUN}\s+as\s+(?:it|"
    rf"they)\s+relates?\s+to\b[^;]{{0,300}}\b(?:allowed|granted)\b|\bin\s+(?:every|"
    rf"all)\s+other\s+respects?\b[^;]{{0,200}}\b(?:allowed|granted)\b|"
    rf"\bonly\s+in\s+relation\s+to\b|\b(?:allow|grant)\s+(?:the\s+|this\s+|these\s+|"
    rf"[\w.\s]{{0,30}}['\u2019]s?\s+)?(?:applications?(?:\s+for\s+judicial\s+review)?|"
    rf"appeals?)\s+(?:as\s+(?:it|they)\s+relates?\s+to|with\s+respect\s+to\s+the\s+\w+\s+claims|"
    rf"in\s?sofar\s+as)\b"
)
PURPOSE_ONLY = re.compile(
    r"(?i)\bonly\s+for\s+the\s+purpose\s+of\s+setting\s+aside|\bto\s+the\s+extent\s+(?:set\s+out|"
    r"described|indicated)"
)
ONE_DECISION = re.compile(
    r"(?i)\b(?:in\s+respect\s+of|in\s+relation\s+to|with\s+respect\s+to)\s+(?:both\b|all\b|"
    r"(?:the\s+|this\s+|that\s+)?(?:\w+\s+)?decisions?\b)|\binterrogator"
)
WITH_EXCEPTION = re.compile(
    r"(?i)\bwith\s+the\s+exception|\bapart\s+from|\bexcept\s+(?:for|that|as|with|insofar|claims?)|"
    r"\b(?-i:save)\s+(?:for|that|as)|\bin\s+(?:every|all)\s+other\s+respects?|\bin\s+part\b"
)
EXCEPT_CLAIMS = re.compile(r"(?i)\bexcept\s+(?:for\s+)?(?:the\s+)?claims?\b")
INSOFAR = re.compile(
    r"(?i)\bin\s?sofar\s+as|\bin\s+so\s+far\s+as|\bto\s+the\s+extent\s+that|\bas\s+(?:it|"
    r"they)\s+relates?\s+to|\bas\s+against\b"
)
PART_STRUCK = re.compile(
    r"(?i)\b(?:some|certain|several|many|most|parts?|portions?)\s+of\s+the\s+(?:\w+\s+){0,2}?(?:claims?|allegations|"
    r"pleadings?|action)\b|\bin\s+respect\s+of\s+all\s+plaintiffs\s+who\b"
)
STRUCK = re.compile(r"(?i)\bstr(?:uck|ike|iking)\b|\bradi")
# --- a plain ruling on the whole matter ---
PLAIN_NOUN = (
    r"(?:(?:the|this|these|both|each|all|any|my|his|her|their|its|said|present|"
    r"instant)\s+(?:\w+[\w'\u2019-]*\s+){0,5}?|"
    r"(?:[\w.\u2019'-]+\s+){0,4}?[\w'\u2019.-]+['\u2019]s?\s+(?:\w+\s+){0,3}?)"
)
RULING_VERB = r"(?:dismissed|denied|refused|rejected|allowed|granted|quashed|struck|set\s+aside)"
WHOLE_MATTER = re.compile(
    rf"(?i)\b{PLAIN_NOUN}?(?:applications?|appeals?|motions?|actions?|judicial\s+reviews?|claims?|"
    rf"requests?|relief|stay|proceedings?|refusal|decision|reviews?)\b(?!\s+to\s+(?:add|convert|"
    rf"amend|join|lift|file|extend))[^;]{{0,260}}?\b(?:is|are|was|were|be|been|will|shall|"
    rf"must)\b\s*(?:\w+ly\s+|therefore\s*,?\s+|also\s+|thus\s+|hereby\s+|"
    rf",[^,]{{0,60}},\s*)*{RULING_VERB}\b|\b(?:dismiss(?:es|ing)?|allow(?:s|ing)?|grant(?:s|ing)?|"
    rf"den(?:y|ies|ying)|refus(?:e|es|ing)|quash(?:es|ing)?|strik(?:e|es|"
    rf"ing))\s+(?:out\s+)?{PLAIN_NOUN}?(?:applications?|appeals?|motions?|actions?|"
    rf"judicial\s+reviews?|claims?|stay|statement\s+of\s+claim|notice\s+of\s+application|request|"
    rf"relief)\b|\b(?:application|appeal|motion|action|"
    rf"judicial\s+review)\b[^.;]{{0,120}}\b(?:cannot|must|will\s+not|will|"
    rf"should)\s+(?:therefore\s+|accordingly\s+)?(?:succeed|fail|be\s+allowed)\b|\b(?:injunction|"
    rf"declaration|(?:summary\s+|default\s+)?judge?ment|order|stay|leave)\b[^.;]{{0,160}}?\b(?:is|"
    rf"are|will\s+be|shall\s+be)\s*,?\s*(?:\w+ly\s*,?\s+|therefore\s*,?\s+|hereby\s+)*(?:granted|"
    rf"entered|issued|denied|refused|dismissed)\b|\b(?:court|I)\s+(?:hereby\s+)?(?:grants?|"
    rf"declares?|den(?:y|ies))\s+(?:a|an|the)\s+(?:declaration|injunction|stay)|\bdiscontinued\b|"
    rf"\b(?:will|shall)\s+not\s+be\s+entertained\b|\breject\s+[^.;]{{0,60}}\b(?:application|appeal|"
    rf"motion|action)\b|\bfair\b[^.;]{{0,30}}\breasonable\b|\bprohibition\s+(?:of|"
    rf"on)\s+disclosure\b[^;]{{0,200}}\bconfirmed\b|\b(?:order|"
    rf"striking\s+out)\s+[^.;]{{0,60}}\bas\s+a\s+(?:party|defendant)|\breview\s+is\s+(?:dismissed|"
    rf"allowed)|\breference\s+is\s+granted|\bmatter\s+is\s+(?:hereby\s+)?(?:referred|sent|"
    rf"remitted)\s+back|\bdid\s+not\s+succeed\s+in\s+(?:its|his|her|their)\s+(?:appeal|"
    rf"application)|\bjudicial\s+review\s+dismissed|\bsettlement\b|\bset\s+aside\b|\b(?:decision|"
    rf"order|judgment|award|assessment)\b[^.;]{{0,160}}\b(?:upheld|affirmed|confirmed|quashed)\b|"
    rf"\bquash\s+(?:the|this)\s+[^.;]{{0,60}}\b(?:decision|determination|order|award)\b[^;]{{0,120}}\breturn\b"
)
SHAKY = re.compile(
    rf"(?i)\bunable\s+to\s+(?:say|conclude|find)\b|\bplain\b[^.]{{0,20}}\bobvious\b|"
    rf"\bshould\s+be\s+(?:allowed|granted)\s+(?:at\s+any|in\s+the\s+interests)|\bif\s+granted\b|"
    rf"\bunless\b|\bto\s+dismiss\s+for\b|\bdefined\s+by\b|\bunits?\s+under\b|"
    rf"\bclaims?\s+of\s+(?:in)?validity\b|\barguments?\s+regarding\b|\bany\s+amend|"
    rf"\bnot\s+(?:be\s+)?(?:necessary|appropriate)\s+to\s+(?:dismiss|grant|allow)|"
    rf"\bhow(?:ever)?\s*,?\s+I\s+will\s+not\s+grant\s+an?\b|\bcannot\s+be\s+(?:granted|"
    rf"allowed)\s+summarily|\bboth\s+claims\b|\bsome\s+claims\b|\breasonable\s+efforts\b|"
    rf"\bapplication\s+for\s+amendment\b|\bthis\s+request\b|\brelief\s+sought\s+in\s+para|"
    rf"\bremedy\s+in\s+para|\bthe\s+first\s+(?:ground|argument)|\bclaim\s+in\s+rem\b|"
    rf"\bwould\s+be\s+(?:dismissed|granted|allowed|denied)\s+(?:if|had|were)\b"
)
PLAIN_MOTION = re.compile(
    r"(?i)^[^.;]{0,120}\b(?:motion|request|application\s+for\s+a\s+stay|stay|injunction|execution|"
    r"removal|adjournment)\b[^;]{0,400}\b(?:is|are|be|was|were)\s+(?:hereby\s+|"
    r"temporarily\s+)?(?:granted|allowed|stayed|dismissed|denied)\b|"
    r"\bdismissed\s+the\s+(?:application|motion)\b|"
    r"\bjudge?ment\s+in\s+favou?r\s+of\s+the\s+plaintiffs?\s+will\s+issue|"
    r"\bgrant(?:ing)?\s+(?:an?\s+)?(?:summary\s+judge?ment|injunction)|"
    r"\bdeclar\w+\s+[^.;]{0,60}\bin\s+contempt|\bFINDS\s+the\s+respondent\s+in\s+contempt"
)

ON_CASE = ("main", "decision")


def is_plain_sentence(sentence: str) -> bool:
    return bool(WHOLE_MATTER.search(sentence)) and not SHAKY.search(sentence)


def adjust(answer: Answer, english: Reading | None, court: str) -> Answer:
    """Check a sure answer against the order and the wording of the English text."""
    if answer.why == "plain ruling in the french text" and answer.level == "certain" and court == "FC":
        # the English text was read otherwise, or as no ruling at all
        if not (english and english.kind == "motion" and english.result == answer.result):
            return replace(answer, level="likely", why="only the french text rules")
        answer = replace(answer, kind="motion", why="both languages")
    if answer.level != "certain" or answer.result not in ("A", "D") or not english:
        return answer
    found = _contrary(answer, english)
    if answer.kind in ON_CASE:
        check = _dismissed_but if answer.result == "D" else _granted_but
        changed = check(answer, english, found, court)
    elif answer.kind == "motion":
        changed = _motion_but(answer, english, found)
    else:
        changed = None
    return changed or _check_the_sentence(answer, english)


def _contrary(answer: Answer, english: Reading) -> dict[str, list[str]]:
    """The words of the order against the answer, by tag, without those that only look like it."""
    found: dict[str, list[str]] = {}
    read_otherwise = english.result and english.result not in (answer.result, "M")
    for tag, words in english.contrary:
        if (
            tag == "only a part"
            and read_otherwise
            or STATUTE_TEXT.search(words)
            or tag == "granted"
            and NOT_A_GRANT.search(words)
            or tag == "decision set aside"
            and COURTS_OWN_ORDER.search(words)
            or tag in ("dismissed", "rest dismissed")
            and NOT_A_REFUSAL.search(words)
        ):
            continue
        found.setdefault(tag, []).append(words)
    if ("appeal", "D") in english.pairs:
        found.pop("payment", None)
        found.pop("infringed", None)
    if _counterclaim_granted(english):
        found.pop("infringed", None)  # the action itself is dismissed
    return found


def _counterclaim_granted(english: Reading) -> bool:
    return any(matter == "cross" and result in ("A", "M") for matter, result in english.pairs)


def _dismissed_but(
    answer: Answer, english: Reading, found: dict[str, list[str]], court: str
) -> Answer | None:
    """The case is read as dismissed: does the order say more?"""
    if answer.kind == "main" and "may file again" in found:
        in_part = "motion granted in part" in found
        why = "struck, but may be filed again"
        return replace(answer, result="M" if in_part else "A", kind="motion", why=why)
    if answer.kind == "decision" and "payment" in found:
        return replace(answer, result="A", kind="special", why="the order awards money", matter="award")
    below = " ".join(found.get("order below set aside", []))
    if below and not COURTS_OWN_ORDER.search(below):
        in_part = (
            english.divided
            or ("appeal", "D") in english.pairs
            or re.search(r"(?i)\bportion|\bparagraphs?\b|\bin\s+part\b", below)
        )
        return replace(answer, result="M" if in_part else "A", why="the order below is set aside")
    if any(
        re.search(r"(?i)\bthis\s+application\s+is\s+(?:allowed|granted)", words)
        for words in found.get("granted", [])
    ):
        return replace(answer, result="A", why="the application itself is allowed")
    along = found.get("granted", [])
    if along and all(AN_APPLICATION_UNDER_A_RULE.search(words) for words in along):
        found = {name: words for name, words in found.items() if name != "granted"}
    if found.keys() & {"granted", "decision set aside", "payment", "infringed", "disclosed"}:
        return replace(answer, result="M", why="the order rules both ways")
    if STRUCK.search(english.words) and (
        PART_STRUCK.search(english.words) or EXCEPT_CLAIMS.search(english.words)
    ):
        return _part_struck(answer, english.words, found)
    if "only a part" in found:
        if STRUCK.search(english.words):
            return _part_struck(answer, english.words, found)
        if WITH_EXCEPTION.search(english.words):
            return replace(answer, result="M", why="dismissed, with an exception")
    if "award" in found and not _counterclaim_granted(english):
        why = "dismissed in one respect, and money awarded"
        return replace(answer, result="M", level="likely", why=why)
    return None


def _part_struck(answer: Answer, words: str, found: dict[str, list[str]]) -> Answer:
    """Only a part of the claim is struck: a motion granted, not the end of the case."""
    if re.search(r"(?i)\bas\s+they\s+relate\s+to\s+all\b", words):
        return answer
    in_part = "motion granted in part" in found
    full = "motion granted" in found and not in_part and not re.search(r"(?i)\bin\s+part\b", words)
    return replace(
        answer,
        result="A" if full else "M",
        kind="motion",
        level="certain" if full or in_part or WITH_EXCEPTION.search(words) else "likely",
        why="only a part of the claim is struck",
    )


def _granted_but(answer: Answer, english: Reading, found: dict[str, list[str]], court: str) -> Answer | None:
    """The case is read as granted: is the rest dismissed, or is only a part allowed?"""
    if court != "FCA" and "rest dismissed" not in found and "dismissed" in found:
        if all(
            PROTHONOTARY.search(words) and re.search(r"(?i)\bappeal", words) for words in found["dismissed"]
        ):
            found = {name: words for name, words in found.items() if name != "dismissed"}
    if court != "FCA" and found.keys() & {"dismissed", "rest dismissed"}:
        # "the appeal is allowed and the action is dismissed" is one result
        whole = "rest dismissed" not in found and re.search(
            r"(?i)\baction\s+is\s+(?:hereby\s+)?dismissed|"
            r"\bthe\s+application\s+is\s+(?:hereby\s+)?dismissed",
            " ".join(found["dismissed"]),
        )
        if whole and ("appeal", "A") in english.pairs:
            return answer
        return replace(answer, result="M", why="the order rules both ways")
    words = english.words
    if answer.kind == "main" and _allowed_on_a_part(words) and not PURPOSE_ONLY.search(words):
        if court != "FCA" or re.search(
            r"(?i)\b(?:appeals?|judicial\s+review)\s+(?:as\s+(?:it|they)|with\s+respect|in\s?sofar)", words
        ):
            return replace(answer, result="M", why="allowed on a part only")
    return None


def _allowed_on_a_part(words: str) -> bool:
    return bool(ALLOWED_ON_A_PART.search(words)) and not ONE_DECISION.search(words)


def _motion_but(answer: Answer, english: Reading, found: dict[str, list[str]]) -> Answer | None:
    if answer.result == "D":
        if "order below set aside" in found:
            return replace(answer, result="A", why="the order below is set aside")
        if any(
            re.search(
                r"(?i)\bstruck\b|\bmotions?\b[^.;]{0,160}\b(?:is|are|be)\s+(?:hereby\s+)?(?:granted|"
                r"allowed)",
                words,
            )
            and not re.search(
                r"(?i)\bextension\b|\bextend\b|\bleave\b|\bas\s+(?:a\s+)?(?:part(?:y|ies)|respondents?)\b|"
                r"\brespondent\b",
                words,
            )
            for words in found.get("granted", [])
        ):
            return replace(answer, result="M", why="the order rules both ways")
        if "only a part" in found and re.search(
            r"(?i)\bin\s+(?:every|all)\s+other\s+respects?|\bwith\s+the\s+exception|\bapart\s+from|"
            r"\bsave\s+(?:for|that)|\bexcept\s+(?:for|that)",
            english.words,
        ):
            return replace(answer, result="M", why="dismissed, with an exception")
        return None
    if found.keys() & {"rest dismissed", "dismissed"}:
        return replace(answer, result="M", why="the order rules both ways")
    if _allowed_on_a_part(english.words):
        return replace(answer, result="M", why="allowed on a part only")
    return None


def _check_the_sentence(answer: Answer, english: Reading) -> Answer:
    """The sentence relied on must be a plain ruling on the whole matter, or the order must hold one."""
    sentence = english.sentence or english.words
    on_motion = answer.kind == "motion"
    one_place = len({vote.language + vote.place for vote in answer.votes}) == 1 and answer.why in (
        "clear conclusion",
        "agree",
        "plain ruling sentence",
        "the opening announces it",
    )
    if one_place and answer.votes[0].language == "en":
        if english.divided and (on_motion or INSOFAR.search(sentence) or not WHOLE_MATTER.search(sentence)):
            return replace(answer, level="likely", why="one sentence, and success was divided")
        # the text is French where no English version was published
        is_plain = is_plain_in_french if english.language == "fr" else is_plain_sentence
        if not is_plain(sentence):
            return replace(answer, level="likely", why="one sentence, not a plain ruling")
    elif (
        english.divided
        and on_motion
        and not re.search(
            r"(?i)\bmotions?\b[^.;]{0,200}\b(?:is|are|be)\s+(?:\w+ly\s+)?(?:dismissed|denied|granted|"
            r"allowed)",
            english.words,
        )
    ):
        return replace(answer, level="likely", why="success was divided")
    if english.plain_answers is not None and answer.kind in (*ON_CASE, "motion"):
        same = answer.result in english.plain_answers["motion" if on_motion else "main"]
        if not same and not PLAIN_MOTION.search(squeeze(sentence)):
            return replace(answer, level="likely", why="no plain ruling sentence")
    return answer
