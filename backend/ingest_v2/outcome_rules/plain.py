"""Is there, in the order or the last words of the reasons, a plain sentence that rules on the whole matter?"""

from __future__ import annotations

import re
from collections.abc import Iterator

from .both_ways import squeeze
from .model import Reading

CASE = (
    r"(?:judicial\s+reviews?|applications?|appeals?|actions?|matters?|proceedings?|"
    r"statement\s+of\s+claim|notice\s+of\s+application|petition|reference|claims?)"
)
MOTION = (
    r"(?:motions?|requests?|stays?|injunctions?|extension|applications?|appeals?|leave|"
    r"summary\s+judge?ment|adjournment|judge?ment|relief|declaration|order)"
)
ADVERBS = (
    r"(?:(?:hereby|therefore|accordingly|also|thus|both|each|all|consequently|be|only|summarily|"
    r"respectively|is|are)\s*,?\s+)*"
)
BE = (
    r"(?:is|are|was|were|be|been|shall|will|must|should|s|de|by|hereby|therefore|application|"
    r"has\s+been|have\s+been)"
)
DISMISSED_VERB = r"(?:dismissed|denied|refused|rejected|struck(?:\s+out)?|stricken|quashed)"
GRANTED_VERB = (
    r"(?:allowed|granted|maintained|accepted|upheld|sent\s+back|returned|remitted|referred|vacated)"
)


def _ruling_patterns(noun: str) -> tuple[re.Pattern[str], re.Pattern[str]]:
    """The patterns for "<noun> ... is dismissed" and "<noun> ... is granted"."""
    return (
        re.compile(
            rf"(?i)\b{noun}\b(?:(?!\bcosts?\b)[^;]"
            rf"){{0,800}}?\b{BE}\s*,?\s*{ADVERBS}{DISMISSED_VERB}\b|\b(?:I|court|"
            rf"we)\b[^.;]{{0,60}}\b(?:dismiss(?:es|ed|ing)?|den(?:y|ies|ied)|refuse[sd]?|"
            rf"reject(?:s|ed)?|strikes?)\b[^.;]{{0,120}}?\b{noun}\b|^\W*(?:the\s+)?(?:dismiss(?:es|"
            rf"ing)?|rejects?|den(?:y|ies))\b[^.;]{{0,80}}\b{noun}\b|\b{noun}\s+{DISMISSED_VERB}\b|"
            rf"\bdismissal\s+of\s+(?:the|this)\s+{noun}\b|"
            rf"\b{noun}\b[^.;]{{0,160}}\b(?:cannot\s+succeed|must\s+fail|fails?|(?:cannot|"
            rf"will\s+not|shall\s+not|not)\s+be\s+(?:allowed|granted|heard))\b"
        ),
        re.compile(
            rf"(?i)\b{noun}\b(?:(?!\bcosts?\b)[^;]"
            rf"){{0,800}}?\b{BE}\s*,?\s*{ADVERBS}{GRANTED_VERB}\b|\b(?:I|court|"
            rf"we)\b[^.;]{{0,60}}\b(?:allow(?:s|ed|ing)?|grant(?:s|ed|ing)?|refer|remit|"
            rf"return)\b[^.;]{{0,120}}?\b{noun}\b|^\W*(?:the\s+)?(?:allow(?:s|ing)?|grant(?:s|"
            rf"ing)?)\b[^.;]{{0,80}}\b{noun}\b|\b{noun}\s+(?:allowed|granted)\b|"
            rf"\b{noun}\b[^.;]{{0,80}}\bsucceeds?\b|\b(?:is|"
            rf"are)\s+(?:hereby\s+)?granted\s+[^.;]{{0,40}}\b(?:judge?ment|injunction)\b"
        ),
    )


PATTERNS = {"main": _ruling_patterns(CASE), "motion": _ruling_patterns(MOTION)}
FRENCH_MATTER = (
    r"\b(?:demandes?|appels?|actions?|requ[êe]tes?|recours|contr[ôo]les?\s+judiciaires?|"
    r"d[ée]clarations?)\b"
)
FRENCH_DISMISSED = re.compile(
    rf"(?i){FRENCH_MATTER}[^;]{{0,400}}\b(?:rejet[ée]e?s?|radi[ée]e?s?)\b|"
    rf"\brejet\w+\b[^.;]{{0,80}}{FRENCH_MATTER}"
)
FRENCH_GRANTED = re.compile(
    rf"(?i){FRENCH_MATTER}[^;]{{0,400}}\b(?:accueillie?s?|accord[ée]e?s?)\b|"
    rf"\b(?:accueill\w+|accord\w+|f(?:er\w+|ai\w+|ont)\s+droit)\b[^.;]{{0,80}}{FRENCH_MATTER}"
)
FRENCH_NOT_THE_MATTER = re.compile(
    r"(?i)\b(?:soutien\w+|pr[ée]tend\w*|fait\s+valoir|allègu\w+|reconventionnelle|aurai\w*|m[êe]me\s+si|"
    r"avec\s+(?:l['\u2019]\s*)?autorisation)\b"
)
SET_ASIDE = re.compile(
    r"(?i)\b(?:decisions?|order|assessment|requirement|award|determination|opinion|conviction|"
    r"election|refusal|findings?|matter|case|application)\b[^;]{0,300}?\b(?:set\s+aside|quashed|"
    r"vacated|annulled|sent\s+back|sent\s+for|remitted|returned|referred|reconsidered|"
    r"redetermin\w+)\b|\b(?:set|quash|setting)\b[^.;]{0,80}\b(?:decision|"
    r"requirement)\b[^.;]{0,20}(?:aside)?|\bjudge?ment\s+(?:to|for|"
    r"in\s+favou?r\s+of)\s+the\s+plaintiffs?\b|\b(?:successful|succeeded)\s+in\s+this\s+(?:action|"
    r"application)\b"
)
UPHELD = re.compile(
    r"(?i)\b(?:determination|decision|judge?ment|orders?)\b[^;]{0,200}\b(?:is|are|"
    r"be)\s+(?:hereby\s+|therefore\s+)?(?:upheld|maintained|affirmed|confirmed)\b|"
    r"\bupholds?\s+the\s+(?:\w+['\u2019]?s?\s+)?(?:determination|decision)\b"
)
VERB_ONLY = re.compile(
    rf"(?i)^\W*(?:[A-Z]{{1,3}}[-\u2011\d.,\s"
    rf"a-z]{{0,14}},?\s*)?(?:(?:as\s+am\S*,?\s*)?{BE}\s+)?{ADVERBS}(?:(?P<d>dismissed)|"
    rf"(?P<a>allowed|granted))\b"
)
NOT_THE_MATTER = re.compile(
    r"(?i)\bcounter-?\s?claim|\bcertif|\bobjection|(?<!and\s)\bif\b|\bunless\b|"
    r"\bthird\s+party\s+claim|\bcosts\s+(?:is|are|will|should)\b|"
    r"\bCourt\s+of\s+Appeal\s+(?:dismissed|allowed)|\bpunitive|\baggravated|\bargument|"
    r"\bwhether\b|\bI\s+need\s+not\b|\bsubmi(?:ts?|ssion)|\bplain(?:ly)?\b.{0,30}\bobvious|"
    r"\bproceedings\s+in\s+this\s+Court\b"
)
# --- the closing sentence of a decision in which no ruling was found ---
NOT_A_CLOSING = re.compile(
    r"(?i)\bcosts?\s+of\s+th|\bassess|\btaxed|\bbill\s+of\s+costs|\bCourt\s+(?:of\s+Appeal|below)|"
    r"\bJustice\b|\bJ\.\s|\bsubmit|\bseek|\brequest(?:s|ed|ing)?\s+(?:that|an?|the)\b|\bmoves?\b|"
    r"\bsought|\bmay\b|\bshould\s+the\b|\bif\b|\bwould\s+have\b|\bhad\b|\bcosts\s+on\b|"
    r"\bnot\b(?!\s+(?:satisfied|convinced|persuaded|be\s+heard))|\bterms\b.{0,20}\bgranted|"
    r"\bopportunit|\bpleadings\b|\baffidavit|\bdiscretion\s+to\b|\bproperly\b|\ballows?\s+(?:him|"
    r"her|them|a\s+commens)|\bunpaid\b"
)
CLOSING_START = re.compile(
    r"(?i)^\W*(?:\[?\d+[\].)]*\s*)?(?:(?:for|given|in\s+view\s+of|taking|having|based\s+on|"
    r"in\s+light\s+of)\b[^.;]{0,160},|therefore\b|thus\b|accordingly\b|consequently\b|"
    r"in\s+the\s+result\b|as\s+a\s+result\b|it\s+follows\b|we\s+are\s*,?\s+therefore|as\s+(?:we|"
    r"the\s+applicant|I|,)[^;]{0,200},|(?:the|this|these|his|her|their|both|"
    r"an?)\s+[^.;]{0,60}?\b(?:applications?|appeals?|motions?|judicial\s+review|order|vote|"
    r"matter)\b|this\s+(?:motion|application)|(?:the|this)\s+court\s+(?:orders|refuses)|"
    r"pursuant\s+to\b|\w+['\u2019]s\s+(?:motion|application|appeal))"
)


def is_plain_in_french(sentence: str) -> bool:
    ruled = FRENCH_DISMISSED.search(sentence) or FRENCH_GRANTED.search(sentence)
    return bool(ruled) and not FRENCH_NOT_THE_MATTER.search(sentence)


def _sentences(passage: str) -> Iterator[str]:
    for match in re.finditer(r"[^\n;]+(?:;|\n|$)", passage):
        for sentence in re.split(r'(?<=[a-z)\]]\.)\s+(?=[A-Z\[\u201c"])', match.group(0)):
            sentence = squeeze(sentence).strip()
            if len(sentence) > 9:
                yield sentence[:1500]


def _answers(sentence: str, family: str) -> set[str]:
    """What one sentence says on the case ("main") or on a motion ("motion")."""
    if NOT_THE_MATTER.search(sentence):
        return set()
    if family == "main" and UPHELD.search(sentence):
        return {"D"}
    ruled = re.sub(
        r"(?i)\b(?:decision|order|judge?ment)\b[^.;]{0,160}?\b(?:dismiss|reject|refus|den)(?:ing|"
        r"ed)\b[^.;,]{0,60}",
        "decision ",
        sentence,
    )
    if (
        family == "main"
        and re.search(
            r"(?i)\bmotions?\b|\bstay\b|\bto\s+(?:strike|dismiss|adjourn|extend)\b|\bextension\b", ruled
        )
        and not re.search(r"(?i)\bsummary\b", ruled)
    ):
        ruled = re.sub(
            r"(?i)\b(?:motions?|stay|extension|applications?\s+(?:to|for\s+an?\s+(?:stay|extension|"
            r"adj))\b)[^.;,]*",
            "",
            ruled,
        )
    dismissed, granted = PATTERNS[family]
    found = set()
    if dismissed.search(ruled) or FRENCH_DISMISSED.search(ruled):
        found.add("D")
    if granted.search(ruled) or FRENCH_GRANTED.search(ruled):
        found.add("A")
    elif family == "main" and SET_ASIDE.search(ruled) and not dismissed.search(ruled):
        found.add("A")
    match = VERB_ONLY.search(sentence)
    if match:
        found.add("D" if match.group("d") else "A")
    return (
        {"M"}
        if found and re.search(r"\b[Ii]n\s+part\b|\botherwise\b|\bother\s+respects", sentence)
        else found
    )


def plain_answers(text: str, reading: Reading) -> dict[str, set[str]]:
    """The results of the plain sentences in the order and in the last words of the reasons."""
    answers: dict[str, set[str]] = {"main": set(), "motion": set()}
    if reading.text_end is None or reading.reasons_end is None:
        return answers
    closing = text[max(0, reading.reasons_end - 2500) : reading.text_end][:9000]
    for sentence in _sentences(closing):
        for family in answers:
            answers[family] |= _answers(sentence, family)
    return answers


def closing_sentence(text: str, reading: Reading) -> tuple[str, str] | None:
    """No ruling was found: (result, "main" or "motion") of the one plain ruling sentence at the end, if any."""
    if reading.text_end is None or reading.reasons_end is None:
        return None
    start = max(0, min(reading.reasons_end, reading.text_end) - 900)
    found: list[tuple[str, str]] = []
    for sentence in _sentences(text[start : reading.text_end][:5000]):
        if len(sentence) > 700 or NOT_A_CLOSING.search(sentence) or not CLOSING_START.search(sentence):
            continue
        for family in ("main", "motion"):
            answers = _answers(sentence, family)
            if len(answers) == 1:
                on_motion = family == "motion" or re.search(r"(?i)\bmotions?\b|\bstay\b|\bleave\b", sentence)
                found.append((answers.pop(), "motion" if on_motion else "main"))
                break
    return found[-1] if len({result for result, _ in found}) == 1 else None
