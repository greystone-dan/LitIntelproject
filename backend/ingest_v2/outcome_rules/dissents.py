"""Appeal decisions with a dissent: find the dissenting reasons and leave them out."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import NamedTuple

from .zones import SIGNATURE, end_of_decision

NAME = r"[A-Z\u00c0-\u00dd][\w\u00c0-\u00ff'\u2019.\-]*"
# a line that opens one judge's reasons: "NADON J.A. (Dissenting)", "LE JUGE NADON (dissident)"
OPINION_HEADING = re.compile(
    r"(?m)^[ \t]*(?:[^\n]{0,60}[\u201d\u00bb][ \t]+)?((?:"
    + NAME
    + r"[ ,]+){1,4}(?:C\.?\s?J\.?A?\.?|J\.?\s?A\.?|D\.?\s?J\.?\s?A?\.?|j\.?\s?a\.?|j\.\s?c\.\s?a\.|"
    r"J\.\s?C\.\s?A\.)|(?:LE|LA|Le|La|MR\.?|MADAM|THE\s+HONOU?RABLE)\s+(?:MR\.?\s+|"
    r"MADAM\s+)?(?:JUGE|JUSTICE|juge)(?:\s+(?:EN\s+CHEF|en\s+chef|SUPPL[\u00c9E]ANTE?|"
    r"suppl[\u00e9e]ante?))?\s+(?:" + NAME + r"[ ,]*){1,4}(?:J\.\s?C\.\s?A\.|"
    r"j\.\s?c\.\s?a\.)?)[ \t]*[:,]?[ \t]*([(\u2013\u2014\-][^\n]{0,70}|(?i:dissent|"
    r"motifs)[^\n]{0,40})?[ \t]*$"
)
DISSENT = re.compile(r"(?i)dissen|dissid")
# "DISSENTING REASONS BY: NADON J.A." on the page that lists the lawyers
DISSENT_ON_COVER = re.compile(
    r"(?im)^[^\n"
    r"]{0,6}((?:reasons?\s+)?dissent\w*(?:\s+reasons)?(?:\s+in\s+part)?(?:\s+(?:reasons\s+)?(?:for\s+judge?ment\s+)?(?:given\s+)?(?:by|of))?|motifs?\s+(?:du\s+jugement\s+)?dissidents?(?:\s+en\s+partie)?(?:\s+par)?|(?:a|ont)\s+exprim[\u00e9e]\w*\s+(?:sa|leur|une?)\s+dissidence|dissidence)\s*:?[ \t]*([^\n]*)(?:\n\s*([^\n]+))?"
)
NOT_A_NAME = {
    "a",
    "by",
    "c",
    "ca",
    "chef",
    "d",
    "de",
    "en",
    "honourable",
    "in",
    "j",
    "ja",
    "jca",
    "juge",
    "justice",
    "la",
    "le",
    "lhonorable",
    "madam",
    "madame",
    "monsieur",
    "mr",
    "part",
    "reasons",
    "suppléant",
    "suppléante",
    "the",
}


class _Opinion(NamedTuple):
    start: int
    judge: str
    marked: bool  # the heading says "dissenting"


def _last_name(line: str) -> str:
    words = [
        word
        for word in re.findall(r"[\w\u00c0-\u00ff'\u2019\-]+", line)
        if len(word) > 1 and word.lower().replace(".", "") not in NOT_A_NAME
    ]
    return words[-1].lower() if words else ""


def _dissenting_judges(text: str, end: int) -> set[str]:
    """The names the cover page gives as dissenting."""
    cover = text[end:] if len(text) - end > 300 else text[:6000] + "\n" + text[-3500:]
    names = set()
    for match in DISSENT_ON_COVER.finditer(cover):
        for line in (match.group(2), match.group(3) if not match.group(2).strip() else ""):
            if line and len(line) < 70 and re.search(r"(?i)\bj\.|\bjuge\b|\bjustice\b|\bC\.J", line):
                names.add(_last_name(line))
    return names


def dissents(text: str, lang: str = "en") -> list[tuple[int, int]]:
    """The start and end of each set of dissenting reasons."""
    end = end_of_decision(text, lang)
    names = _dissenting_judges(text, end)
    opinions = [
        _Opinion(m.start(1), _last_name(m.group(1)), bool(DISSENT.search(m.group(2) or "")))
        for m in OPINION_HEADING.finditer(text, 300, end)
    ]
    opinions = [opinion for opinion in opinions if opinion.judge]
    # "LE JUGE Merci" in a quoted transcript is not a judge of the panel
    panel = {opinion.judge for opinion in opinions if opinion.start < max(7000, end * 0.1)} | names
    found: list[tuple[int, int]] = []
    for i, opinion in enumerate(opinions):
        if not _is_dissent(text, opinion, opinions, names, end):
            continue
        stop = next(
            (other.start for other in opinions[i + 1 :] if _opens_next(text, other, opinion, panel)), end
        )
        if stop - opinion.start < (250 if opinion.marked else 900):
            continue
        if found and opinion.start < found[-1][1]:
            continue
        found.append((opinion.start, _own_signature(text, opinion, stop)))
    if names and not found:
        found = _dissent_by_signature(text, names, end)
    return found


def _is_dissent(text: str, opinion: _Opinion, opinions: list[_Opinion], names: set[str], end: int) -> bool:
    if opinion.marked:
        return True
    if opinion.judge not in names or opinion.start < 900:
        return False
    if any(other.judge == opinion.judge and other.marked for other in opinions):
        return False  # the same judge has a heading that says "dissenting"
    if opinion.start < max(6000, end * 0.12):
        if any(other.judge != opinion.judge and abs(other.start - opinion.start) < 400 for other in opinions):
            return False  # the list of the panel on the cover
    # "I agree / NAME J.A." under the reasons is a signature, not the start of an opinion
    return not re.search(
        r"(?i)(?:agree|concur|accord|souscri\w*)\W*(?:[^\n]{0,30})$",
        text[max(0, opinion.start - 60) : opinion.start],
    )


def _opens_next(text: str, other: _Opinion, opinion: _Opinion, panel: set[str]) -> bool:
    """`other` starts the next judge's reasons."""
    if other.judge == opinion.judge or other.start <= opinion.start + 200:
        return False
    return (
        len(panel) < 2
        or other.judge in panel
        or other.marked
        or bool(re.search(r"(?i)concur|souscri|accord|motif|reason", text[other.start : other.start + 90]))
    )


def _own_signature(text: str, opinion: _Opinion, stop: int) -> int:
    """The majority's reasons may follow the dissent's signature with no heading of their own."""
    for match in SIGNATURE.finditer(text, opinion.start + 900, stop - 1500):
        signed = opinion.judge in text[max(0, match.start() - 80) : match.end() + 80].lower()
        if signed and re.search(r"(?m)^\s*(?:\[\d+\]|\d+\s)", text[match.end() : match.end() + 1200]):
            return min(stop, text.find("\n", match.end()) + 1 or stop)
    return stop


def _dissent_by_signature(text: str, names: set[str], end: int) -> list[tuple[int, int]]:
    """No heading, but the last signature is the dissenting judge's."""
    signatures = list(SIGNATURE.finditer(text, int(end * 0.15), end))
    own = [
        m
        for m in signatures
        if _last_name(m.group(0)) in names
        or any(name in text[max(0, m.start() - 80) : m.end() + 80].lower() for name in names)
    ]
    if not own:
        return []
    earlier = [m.end() for m in signatures if m.end() < own[-1].start() - 600]
    return [(earlier[-1], own[-1].end())] if earlier else []


def without_dissents(text: str, lang: str = "en") -> tuple[str, Callable[[int], int]]:
    """The text without its dissents, and a function that turns a place in it into a place in the full text."""
    cut = dissents(text, lang)
    shorter = text
    for start, end in reversed(cut):
        shorter = shorter[:start] + "\n" + shorter[end:]

    def in_full_text(place: int) -> int:
        for start, end in cut:
            if place > start:
                place += end - start - 1
        return place

    return shorter, in_full_text
