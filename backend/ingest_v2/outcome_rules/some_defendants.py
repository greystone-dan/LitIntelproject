"""Federal Court: the claim is dismissed against one defendant, and the action goes on against the others."""

from __future__ import annotations

import re
from dataclasses import replace

from .model import Answer, Point, Reading
from .point_by_point import ends_the_case, ruling_sentence

HEADING = 7000  # characters in which the names of the parties stand
THE_DEFENDANTS = re.compile(
    r"(?is)\bbetween\b\s*:.{0,3000}?\bplaintiffs?\b(.{3,2500}?)\bdefendants?\b(?!\s*(?:\)|by\s+counterclaim))"
)
BETWEEN_NAMES = re.compile(r"(?i)[,;\n]|\band\b")
A_WORD = re.compile(r"[A-Za-z\u00c0-\u017f]{3,}")
NOT_A_NAME = set(
    "the and for his her their inc ltd limited corp corporation company llc ltee incorporated right behalf represented "
    "docket date citation honourable reasons order judgment canada canadian following respondent defendant "
    "individually collectively plaintiff".split()
)
THE_CROWN = set(
    "queen king majesty crown minister attorney general federal solicitor department agency revenue agc citizenship immigration "
    "affairs northern development safety emergency preparedness excise customs health welfare fisheries oceans transport defence "
    "justice finance labour works services employment environment agriculture".split()
)
A_SHIP = set("ship ships vessel vessels owners interested others".split())
RULED = r"(?:is|are|be|will\s+be|must\s+be)\s+(?:hereby\s+|therefore\s+|accordingly\s+)?(?:dismissed|struck)"
AGAINST_ONE = re.compile(
    rf"(?i)\b(?:claims?|actions?|proceedings?)\b[^.;]{{0,60}}?\bagainst\s+([^.;]{{3,200}}?)\s*,?\s+{RULED}\b|"
    r"\b(?:dismiss|strik)ing\b[^.;]{0,80}?\bagainst\s+([^.;]{3,200}?)\s+(?:is|are)\s+(?:hereby\s+)?(?:granted|allowed)\b|"
    r"\b(?:dismissed|struck(?:\s+out)?)\s+(?:as\s+)?against\s+([^.;,]{3,120})"
)
EVERYONE = re.compile(
    r"(?i)^(?:all|both|each|any|every|him|her(?!\s+majesty)|them|it|that|the\s+(?:proper\s+)?defendants?\b(?!,?\s+(?-i:[A-Z(])))\b"
)
THE_REST = re.compile(r"(?i)\b(?:remaining|other)\s+defendants?\b")
A_MOTION_FAILS = re.compile(
    r"(?i)\bmotions?\b(?:(?!\b(?:granted|allowed)\b)[^.;]){0,160}\b(?:is|are|be)\s+(?:hereby\s+)?(?:dismissed|denied)\b"
)
ON_A_MOTION = re.compile(r"(?i)\bmotions?\b|\bsummary\s+judge?ment\b|\bmov(?:es?|ing)\b|\bin\s+rem\b")


def defendants_named(text: str) -> list[str]:
    """The defendants of an action, from the heading. Empty for an application."""
    match = THE_DEFENDANTS.search(text[:HEADING])
    names = BETWEEN_NAMES.split(match.group(1)) if match else []
    return [" ".join(name.split()) for name in names if _who(name)]


def others_remain(answer: Answer, english: Reading | None) -> Answer:
    """A motion granted, and not the end of the case, where another defendant is still being sued."""
    if not english or (answer.kind, answer.result, answer.level) != ("main", "D", "certain"):
        return answer
    points = [point for point in (ruling_sentence(english), *english.points) if point]
    let_go = [(point, name) for point in points for name in _named_in(point)]
    whole = " ".join(point.words for point in points)
    if any(ends_the_case(point.words, True) for point in points if not _named_in(point)):
        return answer
    if not let_go or THE_REST.search(whole) or A_MOTION_FAILS.search(whole):
        return answer
    if not ON_A_MOTION.search(f"{english.opening} {whole}"):
        return answer
    gone = {word for _, names in let_go for name in BETWEEN_NAMES.split(names) for word in _who(name)}
    if all(_who(name) & gone for name in english.defendants):
        return answer
    shown_by = next((point for point, _ in let_go if point in english.points), None)
    return replace(answer, kind="motion", result="A", ruled=("main", "D"), shown_by=shown_by)


def _named_in(point: Point) -> list[str]:
    """Those against whom the claim is dismissed, when they are named."""
    names = ["".join(filter(None, match.groups())) for match in AGAINST_ONE.finditer(point.words)]
    return [name for name in names if not EVERYONE.search(name) and _who(name)]


def _who(name: str) -> set[str]:
    """The words by which a party is known; every arm of the federal Crown is one party, and so is a ship."""
    words = {word.lower() for word in A_WORD.findall(name)} - NOT_A_NAME
    if words & THE_CROWN:
        return {"the crown"}
    return {"the ship"} if words & A_SHIP else words
