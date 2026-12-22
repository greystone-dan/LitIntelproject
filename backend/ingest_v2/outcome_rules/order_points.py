"""Federal Court: the points of the order, and the judge's own words "allowed in part"."""

from __future__ import annotations

import re
from collections.abc import Iterator

from .both_ways import squeeze
from .dissents import dissents
from .model import Point, Reading

ORDER_LENGTH = 8000
BEFORE_THE_ORDER = 3000  # how far before the order the judge says "the application is allowed in part"

# --- where the order starts, and its points ---
ORDERING_WORDS = re.compile(
    r"(?i)\b(?:(?:this|the)\s+court(?:['\u2019]?s)?\s+(?:hereby\s+|doth\s+|further\s+|also\s+)*(?:orders?|judge?ment|adjudges|declares)|"
    r"it\s+is\s+(?:hereby\s+|here\s+by\s+|further\s+|also\s+)*(?:ordered|adjudged))\b"
    r"(?!\s+(?:of|dated|in|staying|granting|allowing|was)\b)"
)
GOES_ON = re.compile(r"(?i)\b(?:further|also)\b")
# a line that goes on in the next one: "this application for judicial review is", then "dismissed"
LINE = re.compile(r"(?:[^\n;]|(?<=[a-z,])\s*\n\s*(?=[a-z]{2}))+(?:;|\n|$)")
ABBREVIATION = re.compile(r"\b(Mrs?|Ms|Dr|Jr|Sr|Hon|Nos?|nos?|Inc|Ltd|Co|Corp|vs?|St|[A-Z])\.")
SENTENCE_ENDS = re.compile(r"(?<=[a-z)\]]\.)\s+(?=[A-Z\[])")
IN_PART = r"(?:in\s+part|partially|partly|on\s+a\s+partial\s+basis)\b"


# --- "the application is allowed in part", in the judge's own closing words ---
def _this_matter(name: str) -> str:
    """ "This application", "the present appeal", "Mr. Li's motion"."""
    return (
        r"\b(?:this|the|these|present|his|her|their|my|(?-i:[A-Z])[\w.]+['\u2019]s?)\s+(?:(?!other\b)[\w'\u2019.-]+\s+){0,6}?"
        rf"(?P<{name}>applications?(?:\s+for\s+judicial\s+review)?|appeals?|motions?|judicial\s+reviews?|actions?)\b"
    )


SAID_IN_PART = re.compile(
    "(?i)"
    + _this_matter("what")
    + r"(?:(?!\b(?:granted|allowed|dismissed|counter-?\s?claim)\b)[^.;()\"\u201c\u201d]){0,120}?\b(?:is|are|(?:will|must|should|shall|ought\s+to)\s+(?:therefore\s+|accordingly\s+|thus\s+)?be)\s+"
    rf"(?:(?:hereby|therefore|accordingly|thus)\s+)*(?:allowed|granted)\s*,?\s*(?:only\s+|but\s+)?{IN_PART}|"
    r"\bI\s+(?:(?:would|will|shall|must|am|have|decided|to|propose|therefore|hereby|accordingly)\s+)*(?:allow(?:ing)?|grant(?:ing)?)\s*,?\s*"
    r"(?:in\s+part\s*,?\s+"
    + _this_matter("first")
    + "|"
    + _this_matter("last")
    + rf"(?:(?!\bset\b)[^.,;]){{0,60}}?\s*,?\s*{IN_PART})"
    r"(?!\s+(?:on\s+the\s+basis|because|due\s+to)\b)"
)
# argued, held in another case, or the judgment that the court below should have given
NOT_THE_RULING = re.compile(
    r"(?i)\b(?:argu\w+|submit\w*|contend\w*|maintains?|alternativ\w+|suggest\w*|asks?|if|whether|concedes?|request\w*|held|"
    r"should\s+have)\b"
)
BOTH_WAYS = re.compile(  # each side wins something
    r"(?i)\b(?:appeals?|applications?(?:\s+for\s+judicial\s+review)?)\s+(?:should|will|must|is|would)\s+otherwise\s+(?:be\s+)?dismissed\b|"
    r"\bin\s+all\s+other\s+respects,?\s+(?:the|this)\s+(?:appeals?|applications?)\b[^.;]{0,40}\bdismissed\b|"
    r"\bthat\s+part\s+of\s+[^;\n]{0,30}\bappeal\s+(?:must|should|will|is)\s+(?:be\s+)?dismissed\b|"
    r"\bwould\s+dismiss\s+[\w'\u2019]+\s+appeal\b[^.;]{0,60}\bwith\s+respect\s+to\s+the\s+counter-?claim\b|"
    r"\bappeal\s+in\s+Court\s+File\b[^\n]{0,260}\.\s*(?:\[\d+\]\s*)?In\s+view\s+of\s+the\s+divided\s+success\b|"
    r"\bI\s+would\s+(?:therefore\s+|accordingly\s+)?allow\s+(?:both\s+)?the\s+appeals?\s+and\s+(?:the\s+)?cross-?\s?appeals?\b|"
    r"\bcross-?\s?appeal\s+(?:should|will|must)\s+(?:therefore\s+)?also\s+be\s+allowed\b"
)
AT_THE_HEARING = re.compile(  # the reasons follow a ruling from the bench
    r"(?i)\bapplication\s+for\s+judicial\s+review\s+was\s+(?:granted|allowed)\s+in\s+part\s+at\s+(?:a|the)\s+hearing\b"
)
ANOTHER_WROTE = re.compile(  # "the Prothonotary ... wrote:", and then the quotation
    r"(?i)\b(?:wrote|writes|said|stated|states|held|ruled|concluded|found)\b[^.\n]{0,40}:\s*$"
)


def order_points(text: str, reading: Reading) -> list[Point]:
    """The points of the order, from the first "THIS COURT ORDERS" on."""
    end, reasons_end = reading.text_end, reading.reasons_end
    if end is None or reasons_end is None or reading.order_count <= 0 or reasons_end > end:
        return []
    start = _order_starts(text, reasons_end, end)
    return list(_split(text, start, min(end, start + ORDER_LENGTH)))


def _order_starts(text: str, reasons_end: int, end: int) -> int:
    found = list(ORDERING_WORDS.finditer(text, max(0, reasons_end - 6000), end))
    if not found:
        return reasons_end
    first = len(found) - 1
    while first and (
        GOES_ON.search(found[first].group(0)) or found[first].start() - found[first - 1].end() < 60
    ):
        first -= 1
    return min(reasons_end, text.rfind("\n", 0, found[first].start()) + 1)


def _split(text: str, start: int, end: int) -> Iterator[Point]:
    for line in LINE.finditer(text, start, end):
        begin = line.start()
        dots = {match.end() for match in ABBREVIATION.finditer(text, line.start(), line.end())}
        ends = SENTENCE_ENDS.finditer(text, line.start(), line.end())
        cuts = [match.span() for match in ends if match.start() not in dots]
        for stop, after in [*cuts, (line.end(), line.end())]:
            words = ABBREVIATION.sub(r"\1", squeeze(text[begin:stop]).strip())
            if len(words) > 12:
                yield Point(words[:700], begin, stop)
            begin = after


def said_in_part(text: str, reading: Reading) -> Point | None:
    """The judge's own closing words: "I would allow the application in part"."""
    end = reading.text_end
    if end is None or reading.reasons_end is None:
        return None
    order = _order_starts(text, reading.reasons_end, end) if reading.order_count > 0 else end
    for match in SAID_IN_PART.finditer(text, max(0, order - BEFORE_THE_ORDER), end):
        begin = max(text.rfind(". ", 0, match.start()), text.rfind("\n", 0, match.start())) + 1
        if any(first <= match.start() < last for first, last in dissents(text)):
            continue
        if ANOTHER_WROTE.search(text[max(0, begin - 120) : begin]):
            continue
        if not NOT_THE_RULING.search(text[begin : match.end()]):
            what = next(filter(None, match.group("what", "first", "last"))).lower()
            return _sentence(text, match, what, end)
    both = BOTH_WAYS.search(text, max(0, order - BEFORE_THE_ORDER), end)
    if both:
        return _sentence(text, both, "both ways", end)
    told = AT_THE_HEARING.search(text, 0, order)
    return _sentence(text, told, "application", end) if told else None


def _sentence(text: str, match: re.Match[str], what: str, end: int) -> Point:
    begin = max(text.rfind(". ", 0, match.start()), text.rfind("\n", 0, match.start())) + 1
    stops = (text.find(".", match.end()), text.find("\n", match.end()))
    stop = min((stop for stop in stops if stop > 0), default=end)
    return Point(squeeze(text[begin : stop + 1]).strip(), begin, stop + 1, what)
