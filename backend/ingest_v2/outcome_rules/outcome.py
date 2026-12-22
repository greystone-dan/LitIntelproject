"""The outcome of one decision: what was decided, the result, how sure it is, and the court's own words."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import hand_read
from .both_ways import squeeze
from .model import Answer, Reading
from .one_text import is_french, read_text, sentence_span
from .rulings import find_rulings
from .supreme_court import Version, is_reference, judgment_of_the_court, read_version, weigh_supreme_court
from .weigh import weigh

READER_VERSION = "4.0.2"
RESULTS = {"A": "granted", "D": "dismissed", "M": "granted_in_part"}
# the case itself, then what else a decision may rule on, then decisions with no win or loss
# a motion that ends the whole action counts as the case; one that lets go only some defendants does not
KINDS = (
    *("case", "motion", "stay", "leave", "contempt", "step"),
    *("costs", "directions", "order", "question", "reference", "no_text", "unknown"),
)
KIND = {
    "main": "case",
    "decision": "case",
    "bare": "case",
    "soft": "case",
    "motion": "motion",
    "leave": "leave",
    "step": "step",
    "costs": "costs",
    "other_costs": "costs",
    "other_directions": "directions",
    "other_order": "order",
    "other_question": "question",
    "other_answers": "question",
    "reference": "reference",
    "no_text": "no_text",
    "none": "unknown",
}
KIND_OF_ORDER = {"stay": "stay", "contempt": "contempt", "notcontempt": "contempt", "certified": "motion"}
KIND_OF_REQUEST = {"cross": "case", "leaveapp": "leave", "costs": "costs"}
# why a person should check it, where the reader's own note is too short to understand
PLAIN_WHY = {
    "split": "the places that state the ruling disagree",
    "agree": "stated in one place only",
    "no votes": "no plain statement of the ruling",
    "opinions only": "no printed result, read from the opinions",
    "no ruling": "no result found",
    "no result": "no result found",
    "both languages": "no plain ruling on the case, both languages agree",
}
QUOTE_LENGTH = 900
NEARBY = 700  # how far from the sentence quoted the other half of a result in part is looked for
IN_PART = re.compile(
    r"(?i)\b(?:in\s+(?:\w+\s+)?part|partly|partially|partial|divided|extent|except\w*|save|only|limited|varied|vary|amended|en\s+partie|partiellement|"
    r"dans\s+la\s+mesure|sauf|modifi[\u00e9e]\w*)\b"
)
NOT_THE_CASE = ("costs", "cert", "side", "ext", "foreign", "none")


@dataclass(frozen=True)
class Outcome:
    kind: str  # one of KINDS
    result: str | None  # granted, dismissed or granted_in_part; None when nothing is won or lost
    flagged: bool  # not certain: a person should check it
    why: str
    quote: str | None = None  # the court's words that state the result
    quote_language: str | None = None
    # where they stand in the text that was read; None for a French version beside it
    quote_start: int | None = None
    quote_end: int | None = None


def read_french(text: str, court: str) -> Reading | Version:
    """What the official French version says, to be passed to read_outcome."""
    return read_version(text, "fr") if court == "SCC" else read_text(text, court, "fr")


def read_outcome(
    text: str, court: str, french: Reading | Version | None = None, citation: str | None = None
) -> Outcome:
    """The outcome of a decision of the Federal Court, the Federal Court of Appeal or the Supreme Court.

    The text is English, or French where no English version was published. The citation finds the few decisions
    of hand_read.csv."""
    text = text or ""
    known = hand_read.load().get((court, citation))
    return _hand_read(known, text) if known else _read(text, court, french)


def _hand_read(known: hand_read.HandRead, text: str) -> Outcome:
    where = hand_read.find(known.words, text)
    quote = (*_span(text, *where, "", "en"),) if where else ()
    return Outcome(known.kind, known.result, True, hand_read.WHY, *quote)


def _read(text: str, court: str, french: Reading | Version | None) -> Outcome:
    if court == "SCC":
        return _read_supreme_court(text, french)
    english = read_text(text, court, "en")
    answer = weigh(english, french, court)
    quote = _quote(text, answer, english) or _french_quote(answer, french)
    return _outcome(answer, quote, final=english.final)


def _read_supreme_court(text: str, french: Version | None) -> Outcome:
    in_french = french is None and is_french(text)
    english, french = read_version(text, "en"), read_version(text, "fr") if in_french else french or Version()
    spoken = judgment_of_the_court(text) if not english.line or english.weak else None
    opinions = read_text(text, "SCC", "en")
    answer = weigh_supreme_court(english, french, spoken, is_reference(text), opinions)
    quote = None
    printed = (english.headnote, english.line) if english.weak else (english.line, english.headnote)
    for found in (
        *printed,
        english.held,
        spoken,
        french.line,
        french.headnote,
        french.held,
    ):
        if found and found.result == answer.result:
            language = "fr" if found in (french.line, french.headnote, french.held) else "en"
            where = (found.start, found.end) if language == "en" or in_french else (None, None)
            quote = (squeeze(found.words).strip(), language, *where)
            break
    if not quote and answer.result:
        quote = _quote(text, answer, opinions)
    return _outcome(answer, quote, final=answer.kind != "reference")


def _outcome(answer: Answer, quote: tuple[str, str, int | None, int | None] | None, final: bool) -> Outcome:
    kind = _kind(answer)
    result = None if kind == "costs" else RESULTS.get(answer.result)
    if result or answer.level in ("likely", "doubt"):
        flagged = answer.level in ("likely", "doubt")
    else:
        flagged = kind == "unknown" or final and kind not in ("no_text", "reference", "step")
    why = PLAIN_WHY.get(answer.why, answer.why) if flagged else answer.why
    return Outcome(kind, result, flagged, why, *(quote if quote and result else ()))


def _kind(answer: Answer) -> str:
    if answer.kind == "special":
        return KIND_OF_ORDER.get(answer.matter, "case")
    if answer.kind == "side":
        return KIND_OF_REQUEST.get(answer.matter, "step")
    return KIND.get(answer.kind, "unknown")


def _quote(text: str, answer: Answer, reading: Reading) -> tuple[str, str, int, int] | None:
    """The sentence of the order, else of the conclusion, else of the opening, that states the result."""
    if not answer.result:
        return None
    if answer.shown_by:
        point = answer.shown_by
        begin, stop = point.start, min(point.end, point.start + QUOTE_LENGTH)
        begin += len(text[begin:stop]) - len(text[begin:stop].lstrip())
        return squeeze(text[begin:stop]).strip(), reading.language, begin, stop
    if reading.unstated and (reading.result is None or reading.matter == "order"):
        sign = reading.unstated
        return squeeze(sign.words).strip(), reading.language, sign.start, sign.end
    for kind, result in filter(None, (answer.ruled, (answer.kind, answer.result))):
        for name in ("order", "conclusion", "opening"):
            place = reading.places.get(name)
            if place and (place.on_motion if kind == "motion" else place.on_case) == result:
                end = place.last_end if result == "M" else place.end
                return _span(text, place.start, end, result, reading.language)
    if reading.start is None or answer.votes and all(v.result != reading.result for v in answer.votes):
        return None
    if reading.result != result and not reading.contrary:
        return None
    words, *where = _span(text, reading.start, reading.end, result, reading.language)
    for contrary in reading.contrary[:1] if reading.result != result else ():
        if squeeze(contrary.words).strip() not in words:
            words = f"{words} [...] {squeeze(contrary.words).strip()}"
    return words, *where


def _span(text: str, start: int, end: int, result: str, language: str) -> tuple[str, str, int, int]:
    begin, stop = sentence_span(text, start, end)
    if result == "M" and not IN_PART.search(text[begin:stop]):
        begin, stop = _with_the_other_ruling(text, begin, stop, language)
    if stop - begin > QUOTE_LENGTH:
        begin, stop = max(begin, start - QUOTE_LENGTH // 2), min(stop, start + QUOTE_LENGTH // 2)
    begin += len(text[begin:stop]) - len(text[begin:stop].lstrip())
    return squeeze(text[begin:stop]).strip(), language, begin, stop


def _with_the_other_ruling(text: str, begin: int, stop: int, language: str) -> tuple[int, int]:
    """ "I would dismiss the appeal. ... The cross-appeal should be allowed.": a result in part needs both sentences."""
    near = find_rulings(text, max(0, begin - NEARBY), min(len(text), stop + NEARBY), language)
    here = {ruling.result for ruling in near if begin <= ruling.start < stop}
    others = [
        r
        for r in near
        if not begin <= r.start < stop and r.result not in here and r.matter not in NOT_THE_CASE
    ]
    if len(here) > 1 or not others:
        return begin, stop
    other = min(
        others, key=lambda ruling: begin - ruling.start if ruling.start < begin else ruling.start - stop
    )
    first, last = sentence_span(text, other.start, other.end)
    return min(begin, first), max(stop, last)


def _french_quote(answer: Answer, french: Reading | None) -> tuple[str, str, None, None] | None:
    if french and french.result == answer.result and french.words:
        return re.sub(r"^\W+", "", squeeze(french.words)).strip(), "fr", None, None
    return None
