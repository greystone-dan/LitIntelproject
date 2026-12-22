"""Does the order also rule the other way, or only on a part? Words that go against a plain answer."""

from __future__ import annotations

import re
from collections.abc import Iterator

from .model import Contrary, Reading

BE = (
    r"(?:is|are|be|was|were|shall\s+be|will\s+be|is\s+to\s+be)\s+(?:hereby\s+|therefore\s+|"
    r"accordingly\s+|also\s+|otherwise\s+|thus\s+|only\s+)*"
)
GRANTED = re.compile(
    rf"(?i)\b{BE}(?:granted|allowed|upheld\s+in\s+part)\b|\b(?:court|I)\s+(?:hereby\s+)?(?:grants?|allows?)\b"
)
DISMISSED = re.compile(
    rf"(?i)\b{BE}(?:dismissed|denied|refused|rejected)\b|\b(?:court|"
    rf"I)\s+(?:hereby\s+)?(?:dismiss(?:es)?|den(?:y|ies)|refuses?)\b"
)
SET_ASIDE = re.compile(rf"(?i)\b{BE}(?:set\s+aside|quashed|vacated|annulled|overturned|reversed)\b")
STRUCK = re.compile(rf"(?i)\b{BE}struck\b|\b(?:court|I)\s+strikes?\b|\bstriking\b")
WHOLE_CASE = r"(?:judicial\s+review|applications?|appeals?|actions?|claims?|that\s+of|petition|grievance)"
MOTION = re.compile(
    r"(?i)\bmotions?\b|\brequests?\b|\bleave\b|\bextension\b|\bsummary\s+(?:judge?ment|trial)\b|"
    r"\bstay\b|\binjunct|\badjourn|\bto\s+(?:strike|dismiss|quash|amend|adduce|intervene|"
    r"be\s+added|be\s+removed|join|convert)\b|\bcounter-?\s?claim|\bcosts?\b|\bcertif|"
    r"\bquestions?\b|\bobjections?\b|\bcross-?\s?(?:appeal|application)\b|\bamend(?:ed|ment)?s?\b|"
    r"\bconfidential|\bstruck\b|\bconverted\b|\bheard\b|\bif\b|\bunless\b|\bwhether\b|\bshould\b|"
    r"\bwould\b|\bcannot\b|\bmust\b"
)
UNDER_REVIEW = re.compile(
    r"(?i)\b(?:decisions?|awards?|rulings?|refusals?|determinations?|requirements?|reassessments?|"
    r"assessments?|findings?|orders?|portions?|directions?|paragraphs?|elections?|registrations?|"
    r"levy|penalt(?:y|ies))\b"
)
NOT_UNDER_REVIEW = re.compile(
    r"(?i)\bconsent\s+order|\bnotices?\b|\bdefault\b|\bwarrant|\binjunct|\bjeopardy|\bcertificate|"
    r"\banton|\bgarnish|\bsubpoena|\bpremature|\bcosts?\b|\binterim\b|\bsummons|\bseizure|\bif\b|"
    r"\bunless\b|\bwhether\b|\bshould\b|\bwould\b|\bcannot\b|\bmotion\b|\bshow\s+cause|"
    r"\bappointment|\bdismissing\s+the\s+motion"
)
PROTHONOTARY = re.compile(
    r"(?i)prothonotary|associate\s+(?:chief\s+)?judge|case\s+management\s+judge|assessment\s+officer"
)
# --- a part only, or success that was divided ---
THE_REST = re.compile(
    r"(?i)\b(?:balance|remainder|remaining|rest)\b|\b(?:all\s+)?other\s+(?:claims?|relief|"
    r"requests?|aspects?|grounds?|declarations?|remed)|(?-i:\botherwise\b)|\b(?:other|all)\s+respects\b|"
    r"\bin\s+all\s+other\b|\bas\s+against\b"
)
ONLY_A_PART = re.compile(
    r"(?i)\b(?:as\s+(?:it|they)\s+relates?\s+to|in\s?sofar\s+as|in\s+so\s+far\s+as|"
    r"to\s+the\s+extent\s+that|with\s+the\s+exception|apart\s+from|except\s+(?:for|that|as|with)|"
    r"(?:portion|aspect|part)s?\s+of\s+(?:the|this|his|her|its|their)\b|"
    r"with\s+respect\s+to\s+(?:many|some|certain|part)|save\s+(?:for|that|as|and)|in\s+(?:every|"
    r"all)\s+other\s+respects?)\b"
)
DIVIDED_SUCCESS = re.compile(
    r"(?i)\b(?:divided|mixed)\s+(?:success|results?|outcome)\b|"
    r"\bsuccess\s+(?:\w+\s+){0,6}?(?:divided|mixed|shared)\b|"
    r"\bresults?\s+(?:\w+\s+){0,6}?(?:divided|mixed)\b|\bpartial\s+success\b|\b(?:partially|"
    r"partly)\s+successful\b|\bsuccessful\s+in\s+part\b|\bsuccess\s+in\s+part\b"
)
NOT_DIVIDED = re.compile(
    r"(?i)\b(?:suggest|submit|argu|conten|alleg|if|event|govern|efforts|below|before\s+(?:him|her|"
    r"me)|in\s+cases?\s+where|cannot|not\s+(?:a\s+case\s+of|one\s+of|been|divided)|reject|may|"
    r"should|trial|usually)\w*\b"
)
# --- money ---
CLAIMANT = r"(?:plaintiffs?|applicants?|appellants?)"
OPPONENT = r"(?:defendants?|respondents?|crown|minister|attorney\s+general)"
PAYMENT = re.compile(
    rf"(?is)\b(?:shall|must|(?:is|are)\s+(?:hereby\s+)?(?:ordered|condemned|required|liable|"
    rf"directed)\s+to)\s+(?:forthwith\s+|jointly\s+(?:and\s+severally\s+)?)*pay\b(?:(?!\bcosts?\b|"
    rf"\bdisburse|\bfees?\b)[^;]){{0,160}}?\bto\s+(?:the\s+|each\s+)?{CLAIMANT}\b|"
    rf"\bpay\s+(?:the\s+)?{CLAIMANT}\b(?:(?!\bcosts?\b)[^;]){{0,60}}?\$|"
    rf"\bjudge?ment\s+(?:is\s+(?:hereby\s+)?(?:granted|entered|given)\s+)?(?:for|"
    rf"in\s+favou?r\s+of)\s+(?:the\s+)?{CLAIMANT}\b|\bdamages\s+to\s+the\s+{CLAIMANT}\b|"
    rf"\b{CLAIMANT}\s+(?:is|are|shall\s+be)\s+(?:hereby\s+)?(?:entitled\s+to|"
    rf"awarded)\s+(?:(?!\bcosts?\b)[^;.]){{0,60}}\bdamages\b"
)
AWARD = re.compile(
    r"(?i)\b(?:award|judge?ment|damages|entitled\s+to|"
    r"orders?)\b[^.;]{0,120}\bplaintiffs?\b[^.;]{0,160}\$|\bplaintiffs?\b[^.;]{0,120}\b(?:recover|"
    r"damages|awarded)\b[^.;]{0,120}\$|"
    r"\bdamages\b[^.;]{0,80}\$[\d,. ]+[^.;]{0,30}\bin\s+favou?r\s+of\s+the\s+plaintiffs?|"
    r"\bsuccessful\s+in\s+this\s+action|\bI\s+give\s+judge?ment\s+to\s+the\s+plaintiff"
)
NOT_AN_AWARD = re.compile(
    r"(?i)\bcosts?\b|\bseek|\bclaim(?:s|ed|ing)\b|\btotal\s+claim|\bask|\bif\b|\bwould\b|\bnot\b|"
    r"\bsought|reassess|\btax|counter-?\s?claim|\border\s+the\b|\boffered\b|\bdisburse|"
    r"\bwithout\s+merit|\brequested\b|\blump\s+sum\b|\bplaintiffs?\s+to\s+pay\b"
)
INFRINGED = re.compile(
    rf"(?i)\b(?:has|have|had)\s+(?:been\s+)?(?:deemed\s+to\s+have\s+)?(?:infringed|passed\s+off|"
    rf"directed\s+public\s+attention|depreciated)\b|\bdeemed\s+to\s+have\s+infringed\b"
)
NOT_INFRINGED = re.compile(
    r"(?i)\bnot\s+(?:been\s+)?(?:infring|to\s+have\s+infring)|\bnon-?infring|\bwhether\b|\bif\b|"
    r"\bsince\b|\bdeclaration\s+that\b"
)
MUST_DISCLOSE = re.compile(
    rf"(?i)\b{OPPONENT}[^.;]{{0,80}}\b(?:shall|must|is\s+(?:hereby\s+)?(?:ordered|directed|"
    rf"required)\s+to)\s+(?:disclose|release)\b|\b(?:shall|must|to)\s+be\s+(?:disclosed|"
    rf"released)\s+to\s+the\s+{CLAIMANT}\b"
)
# --- a claim struck out ---
STRIKE = re.compile(r"(?i)\bstr(?:uck|ike|iking|icken)\b")
MAY_FILE_AGAIN = re.compile(
    r"(?i)\b(?:(?:but\s+)?with|granted|have|has|given|"
    r"subject\s+to)\s+(?:the\s+)?leave\b(?:\s+to\s+the\s+\w+)?\s+to\s+(?:\w+\s+and\s+)?(?:amend|"
    r"re-?\s?file|file|serve)\b|\bplaintiff['\u2019]?s?['\u2019]?\s+right\s+to\s+re-?\s?file\b|"
    r"\b(?:plaintiffs?|applicants?)\s+(?:may|shall\s+be\s+(?:allowed|permitted)\s+to|"
    r"(?:is|are)\s+(?:allowed|permitted)\s+to|"
    r"shall\s+have\s+\d+\s+days\s+to)\s+(?:serve\s+and\s+)?file\s+(?:a|an)\s+(?:new|fresh|further|"
    r"amended)\b"
)


# after "without leave to amend so as to ...": leave all the same for the rest
LEAVE_TO_AMEND = re.compile(
    r"(?i)\b(?:plaintiffs?|applicants?)\s+(?:is|are)\s+(?:hereby\s+)?granted\s+leave\s+to\s+(?:serve\s+and\s+)?"
    r"(?:file\s+(?:a|an)\s+(?:\w+\s+)?amended|amend)\b"
)


def _order_items(order: str) -> Iterator[str]:
    """The points of an order, one by one."""
    for match in re.finditer(r"[^\n;]+(?:;|\n|$)", order):
        for item in re.split(r"(?<=[a-z)\]]\.)\s+(?=[A-Z\[])", match.group(0)):
            item = squeeze(item).strip()
            if len(item) > 12:
                yield item[:700]


def squeeze(text: str) -> str:
    """Every run of spaces and line breaks as one space."""
    return re.sub(r"\s+", " ", text)


def against_the_answer(text: str, reading: Reading, court: str) -> tuple[list[Contrary], str | None]:
    """What the order says against the answer, and the words that say success was divided."""
    end, reasons_end = reading.text_end, reading.reasons_end
    if reading.result not in ("A", "D") or reading.kind not in ("main", "motion", "decision"):
        return [], None
    if end is None or reasons_end is None:
        return [], None
    has_order = reading.order_count > 0 and reasons_end < end
    order = text[reasons_end : min(end, reasons_end + 6000)] if has_order else ""
    closing = text[max(0, reasons_end - (1200 if has_order else 1600)) : end]
    found: list[Contrary] = []
    on_case = reading.kind != "motion"
    for item in _order_items(order):
        if re.search(
            r"(?i)\bmotions?\b[^.;]{0,160}\b(?:is|are|be|was)\s+(?:hereby\s+)?(?:allowed|granted)\b", item
        ):
            in_part = re.search(r"(?i)\bin\s+part\b|\bpartially\b|\bpartly\b", item)
            found.append(Contrary("motion granted in part" if in_part else "motion granted", item))
        if on_case:
            tags = _against_dismissal(item) if reading.result == "D" else _against_grant(item)
        else:
            tags = _against_motion_dismissed(item) if reading.result == "D" else _against_motion_granted(item)
        found += [Contrary(tag, item) for tag in tags]
    if on_case and reading.result == "D" and court == "FC":
        found += _money_awarded(text, reasons_end, end) + _may_file_again(text, reading, reasons_end)
    if ONLY_A_PART.search(reading.words) and not re.search(r"(?i)\bcosts?\b", reading.words):
        found.append(Contrary("only a part", reading.words))
    return found, _divided(closing)


def _divided(closing: str) -> str | None:
    for match in DIVIDED_SUCCESS.finditer(closing):
        before, after = closing[max(0, match.start() - 110) : match.start()], closing[match.end() :][:60]
        if not NOT_DIVIDED.search(before) and "?" not in after:
            return squeeze(closing[max(0, match.start() - 80) : match.end() + 40])
    return None


def _against_dismissal(item: str) -> list[str]:
    tags = []
    if (
        GRANTED.search(item)
        and re.search(rf"(?i)\b{WHOLE_CASE}\b", item)
        and not MOTION.search(item)
        and not DISMISSED.search(item)
    ):
        tags.append("granted")
    reviewed = _set_aside(item)
    if reviewed and not re.search(r"(?i)\bnot\b", reviewed[-40:]):
        tags.append("order below set aside" if PROTHONOTARY.search(item) else "decision set aside")
    if PAYMENT.search(item) and (
        not re.search(r"(?i)\bcosts?\b|\blump.{0,2}sum\b", item)
        or re.search(r"(?i)\bdamages\b|\blev(?:y|ies)\b|\bprofits\b|\bjudge?ment\s+(?:in|for)\b", item)
    ):
        tags.append("payment")
    if INFRINGED.search(item) and not NOT_INFRINGED.search(item):
        tags.append("infringed")
    if MUST_DISCLOSE.search(item):
        tags.append("disclosed")
    return tags


def _set_aside(item: str) -> str | None:
    """The words that name the decision under review, if the order sets it aside."""
    match = SET_ASIDE.search(item)
    if match and UNDER_REVIEW.search(item[: match.start()]) and not NOT_UNDER_REVIEW.search(item):
        return item[: match.start()]
    return None


def _against_grant(item: str) -> list[str]:
    match = None if re.search(r"(?i)\bmay\s+order\b", item) else DISMISSED.search(item)
    rest = THE_REST.search(item)
    if (
        match
        and (rest or re.search(rf"(?i)\b{WHOLE_CASE}\b", item[: match.start() + 60]))
        and not re.search(
            r"(?i)\bmotions?\b|\bcosts?\b|\bcertif|\bquestions?\b|\bobjections?\b|\bcounter-?\s?claim|"
            r"\brequests?\s+(?:to|for)\s+(?:adjourn|certif|an\s+adj)|\bstay\b|\bextension\b|\bleave\b|"
            r"\bdecision\b[^.;]{0,120}\b(?:dismiss|den|refus)|\bto\s+(?:strike|dismiss|quash)\b|"
            r"\bcross-?\s?appeal|\bcomplaint|\bgrievance",
            item,
        )
        and not GRANTED.search(item[: match.start()])
    ):
        return ["rest dismissed" if rest else "dismissed"]
    return []


def _against_motion_dismissed(item: str) -> list[str]:
    tags = []
    grants = (
        GRANTED.search(item)
        and re.search(r"(?i)\bmotions?\b|\brequests?\b|\bapplications?\b|\bappeals?\b", item)
        and not DISMISSED.search(item)
    )
    strikes = STRUCK.search(item) and not re.search(r"(?i)\bmotion\b|\bnot\b|\bto\s+strike", item)
    if (grants or strikes) and not re.search(
        r"(?i)\bcosts?\b|\bcertif|style\s+of\s+cause|\bif\b|\bunless\b", item
    ):
        tags.append("granted")
    if _set_aside(item) and PROTHONOTARY.search(item):
        tags.append("order below set aside")
    return tags


def _against_motion_granted(item: str) -> list[str]:
    rest = THE_REST.search(item)
    if (
        DISMISSED.search(item)
        and (rest or re.search(r"(?i)\bmotions?\b|\brequests?\b|\bapplications?\b|\bappeals?\b", item))
        and not re.search(r"(?i)\bcosts?\b|\bcertif|\bif\b|\bunless\b|\bdismissing\b", item)
        and not GRANTED.search(item)
    ):
        return ["rest dismissed" if rest else "dismissed"]
    return []


def _money_awarded(text: str, reasons_end: int, end: int) -> list[Contrary]:
    closing = squeeze(text[max(0, reasons_end - 1800) : end][:6000])
    for match in AWARD.finditer(closing):
        if not NOT_AN_AWARD.search(closing[max(0, match.start() - 60) : match.end() + 40]):
            return [Contrary("award", closing[max(0, match.start() - 60) : match.end() + 60])]
    return []


def _may_file_again(text: str, reading: Reading, reasons_end: int) -> list[Contrary]:
    """The claim is struck, but the plaintiff may amend it or file a new one."""
    start = reading.start or 0
    if not STRIKE.search(reading.words):
        return []
    if re.search(r"(?i)\bwithout\s+(?:\w+\s+){0,3}leave", squeeze(text[start : start + 260])):
        granted = LEAVE_TO_AMEND.search(text, start, start + 1500)
        return [Contrary("may file again", squeeze(granted.group(0)))] if granted else []
    start = start or reasons_end
    around = squeeze(text[max(0, start - 300) : start + 900])
    match = MAY_FILE_AGAIN.search(around)
    if not match:
        return []
    return [Contrary("may file again", around[max(0, match.start() - 160) : match.end() + 60])]
