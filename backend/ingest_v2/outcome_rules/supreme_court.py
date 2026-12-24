"""Supreme Court: the one-line result printed after the reasons, the headnote's "Held", and the same two in French."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace

from .model import ANSWERS, Answer, Case, Passage, Reading, Vote, is_sure
from .passage import resolve
from .reasons import own_rulings, paragraphs
from .rulings import Ruling, find_rulings

SUPREME_COURT = Case("SCC")

# --- the printed result line: "Appeal dismissed with costs.", just before the lawyers' names ---
LAWYERS = re.compile(
    r"(?im)^[ \t]*(?:\*+[ \t]*)?(?:solicitors?|attorneys?|agents?|counsel|procureurs?|"
    r"avocats?)\b[^\n]{0,60}\b(?:for|of|de|du|des|pour)\b|^[ \t]*(?:Solicitors?|"
    r"Procureurs?)\b[^\n]{0,80}:"
)
MATTER_EN = (
    r"(?:the\s+)?(?:main\s+|principal\s+|crown['\u2019]?s?\s+|first\s+|second\s+|both\s+|two\s+|"
    r"all\s+)?(?:appeals?|cross-?\s?appeals?|motions?|applications?|judge?ment|order|action|petition|"
    r"rehearing|reference|leave|questions?|conviction|new\s+trial|constitutional\s+questions?|"
    r"the\s+(?:first|second)\s+question)"
)
MATTER_FR = (
    r"(?:le\s+|la\s+|les\s+|l['\u2019])?(?:pourvois?|appels?|contre-?appels?|requ[êe]tes?|demandes?|"
    r"jugement|ordonnance|renvoi|autorisation|questions?)"
)
VERDICT_EN = (
    r"(?:allowed|dismissed|quashed|granted|refused|accordingly|answered|struck|denied|maintained|"
    r"varied|restored|affirmed|set\s+aside|rejected|ordered|reversed|adjourned)"
)
VERDICT_FR = (
    r"(?:accueilli|rejet[ée]|cass[ée]|accord[ée]|refus[ée]|en\s+cons[ée]quence|annul[ée]|r[ée]pon[ds]|"
    r"maintenu)"
)
RESULT_LINE_EN = re.compile(
    r"(?im)^[ \t]*(?:\[?\d+[\].]?[ \t]+)?"
    + MATTER_EN
    + r"\b[^\n]{0,300}?\b"
    + VERDICT_EN
    + r"\b[^\n]{0,400}$"
)
RESULT_LINE_FR = re.compile(
    r"(?im)^[ \t]*(?:\[?\d+[\].]?[ \t]+)?"
    + MATTER_FR
    + r"\b[^\n]{0,300}?\b"
    + VERDICT_FR
    + r"\w*\b[^\n]{0,400}$"
)
OPINION_SENTENCE = re.compile(
    r"(?i)^[ \t]*\[?\d+[\].]|\b(?:should|would|must|ought|devrait|devraient|doit|serait|"
    r"in\s+my\s+(?:opinion|view|judgment)|I\s+(?:am|think|agree|concur)|for\s+(?:these|"
    r"the\s+above|the\s+foregoing)\s+reasons|in\s+the\s+result|[\xe0a]\s+mon\s+avis|je\s+suis|"
    r"pour\s+ces\s+motifs)\b"
)
DISSENT_NOTE = re.compile(
    r"(?i)[,;.]?\s*(?:\(?(?:the\s+)?(?:chief\s+justice|"
    r"[A-Z][\w'\u2019\-\u00c0-\u017f]+(?:\s+and\s+[A-Z][\w'\u2019\-\u00c0-\u017f"
    r"]+)*(?:,?\s+C\.?J\.?C?\.?|"
    r"\s+JJ?\.)*)[^;.\n]{0,160}\bdissent\w*(?:\s+in\s+part)?(?:\s+on\s+the\s+[\w-]+)?\)?)|\b(?:le|"
    r"la|les)\s+juges?\b[^;.\n]{0,160}\bdissident\w*"
)
BOTH_WAYS = re.compile(
    r"(?i)\bappeals?\b(?:(?!cross)[^.;])*?\ballowed\b(?:(?!cross|costs)[^.;]){0,160}\b(?:but|"
    r"and)\s+(?:\w+\s+)?dismissed\s+(?:with\s+(?:costs\s+)?)?(?:respect|as|in|against|for)|"
    r"\bappeals?\b(?:(?!cross)[^.;])*?\bdismissed\b(?:(?!cross|costs)[^.;]){0,160}\b(?:but|"
    r"and)\s+(?:\w+\s+)?allowed\s+(?:as|in|with|against|for)|\b(?:pourvoi|"
    r"appel)s?\b(?:(?!incident)[^.;])*?\baccueilli\w*\b(?:(?!incident|"
    r"d[ée]pens)[^.;]){0,160}\b(?:mais|et)\s+(?:\w+\s+)?rejet[ée]\w*\s+(?:en|quant|[àa]|pour|"
    r"contre)"
)
# "Motion granted as to the divorce action, and refused as to the alimony action", "Appeal allowed with costs as to
# by-law 601; dismissed without costs as to by-law 602"
MATTER_OF_THE_LINE = r"\b(?:appeals?|motions?|applications?)\b(?:(?!cross)[^.;])*?"
WITH_COSTS = r"(?:\s+with(?:out)?\s+costs)?"
ONE_PART_EACH_WAY = re.compile(
    rf"(?i){MATTER_OF_THE_LINE}\b(?:allowed|granted){WITH_COSTS}\s+as\s+(?:to|against|regards)\b[^.;]{{0,120}}[,;]?\s+"
    rf"(?:but\s+|and\s+)?(?:dismissed|refused){WITH_COSTS}\s+as\s+(?:to|against|regards)\b|"
    rf"{MATTER_OF_THE_LINE}\b(?:dismissed|refused){WITH_COSTS}\s+as\s+(?:to|against|regards)\b[^.;]{{0,120}}[,;]?\s+"
    rf"(?:but\s+|and\s+)?(?:allowed|granted){WITH_COSTS}(?:,[^,]{{0,30}},)?\s+as\s+(?:to|against|regards)\b"
)
# "City of Montreal's appeal dismissed with costs. Montreal Locomotive Works Ltd.'s appeals allowed with costs."
APPEALS_BY_NAME = re.compile(r"['\u2019]s?\s+appeals?\s+(allowed|dismissed)\b")
# "Application for a stay of proceedings dismissed and application for an expedited hearing ... granted"
STAY_AND_ANOTHER = re.compile(
    r"(?i)^\W*applications?\s+for\s+a\s+stay\b[^.;]*\b(?:dismissed|refused)\s+and\s+application\b[^.;]*\bgranted\b"
)
# --- the headnote ---
HEADNOTE_LINE = re.compile(
    r"(?i)^\s*(?:(?:cross-?)?appeals?|motions?|applications?|pourvois?|appels?|"
    r"requ[\xeae]tes?)\b[^.]{0,120}\b(?:from|by\s+way|to\s+(?:quash|vary|dismiss|set)|"
    r"for\s+(?:leave|an?\s+order|re-?hearing)|under|pursuant|contre|interjet|"
    r"[\xe0a]\s+l['\u2019]encontre|visant|en\s+vue|pour)\b.*?\.\s*(?:\[\d+\]\s*)?(?=[A-Z])",
    re.S,
)
# "... would allow the appeal. Appeal allowed with costs.": the reporter's line, at the end of the last opinion
PRINTED_AFTER_THE_OPINION = re.compile(
    r"(?m)(?:^[ \t]*|[.\])*\d][ \t]+)((?:Cross-appeals?|Appeals?|Motions?|Applications?)[ ]+(?:dismissed|allowed|"
    r"quashed|refused|granted)\b[^\n]{0,160})$"
)
# "APPEAL from a judgment of the Alberta Court of Appeal (...). Appeal allowed, Gascon J. dissenting."
HEADNOTE_PARAGRAPH = re.compile(
    r"(?m)^[ \t]*(?:CROSS-)?(?:APPEAL|MOTION|APPLICATION|POURVOI|APPEL|REQU[\xcaE]TE|DEMANDE)S?\b[^\n]{10,}$"
)
HEADNOTE_VERDICT = re.compile(
    r"(?i)[.;]\s*(?:\[\d+\]\s*)?((?:the\s+)?(?:cross-?)?(?:appeals?|motions?|applications?|"
    r"pourvois?|appels?|requ[\xeae]tes?)\s+(?:is\s+|are\s+|to\s+quash\s+|est\s+)?(?:allowed|"
    r"dismissed|quashed|granted|refused|accueilli|rejet|accord|refus)[^\n]{0,160})$"
)
HELD_EN = re.compile(r"(?m)^[ \t]*(?:Per\s+Curiam\s*[:.,]?\s*)?\W{0,3}(?:\[\d+\]\s*)?(?:Held|HELD)\b")
HELD_FR = re.compile(r"(?m)^[ \t]*\W{0,3}(?:Arr[êe]t|ARR[ÊE]T|Jug[ée])\b")
# "allowed in part", "allowed as against the city and dismissed as against the association", "the first appeal should be
# dismissed; the second appeal should be allowed"
HELD_IN_PART = re.compile(
    r"(?i)\b(?:allowed|dismissed)\s+in\s+part\b|"
    r"\bappeals?\b(?:(?!cross)[^.])*?\ballowed\s+(?:as\s|against\b|with\s+respect)(?:(?!cross)[^.])*?\bdismissed\s+as\b|"
    r"\bappeals?\b(?:(?!cross)[^.])*?\bdismissed\b(?:(?!cross)[^.])*?\bappeals?\b(?:(?!cross)[^.])*?\ballowed\b|"
    r"\bappeals?\b(?:(?!cross)[^.])*?\ballowed\b(?:(?!cross)[^.])*?\bappeals?\b(?:(?!cross)[^.])*?\bdismissed\b"
)
# --- a motion to quash the appeal, granted, ends the appeal ---
MOTION_TO_QUASH = re.compile(
    r"(?i)\bapplications?\s+to\s+quash\b|\bmotions?\b[^.;]{0,60}\bto\s+(?:quash|dismiss|strike)|"
    r"\brequ[\xeae]tes?\b[^.;]{0,60}\b(?:en\s+(?:annulation|cassation|rejet)|"
    r"pour\s+(?:faire\s+)?(?:annuler|casser|rejeter))"
)
MOTION_TO_QUASH_APPEAL = re.compile(
    r"(?i)\bmotions?\b[^.;]{0,80}\bto\s+(?:quash|dismiss)\s+(?:the|this|an?|these)\s+"
    r"(?:\w+['\u2019]s\s+)?(?:appeals?|applications?\s+for\s+leave)|"
    r"\brequ[\xeae]tes?\b[^.;]{0,80}\b(?:en\s+(?:annulation|cassation|rejet)|"
    r"pour\s+(?:faire\s+)?(?:annuler|casser|rejeter))[^.;]{0,20}\b(?:appel|pourvoi)"
)
# "Motion to quash granted with costs. Motion for special leave to appeal dismissed with costs."
QUASHED_AND_NO_LEAVE = re.compile(
    r"(?i)\b(?:motion|application)\s+to\s+quash\s+(?:the\s+appeal\s+)?granted\b.{0,40}?"
    r"\b(?:motion|application)\s+for\s+(?:special\s+)?leave\s+to\s+appeal\s+(?:dismissed|refused)\b"
)
# --- no printed result: the judgment of the Court itself ---
COURT_SPEAKS = re.compile(
    r"(?i)\bmajority\b|\bwe\s+(?:are\s+)?all\b|\bwe\s+would\b|\bwe\s+(?:therefore|accordingly|"
    r"hereby)?\s*(?:dismiss|allow|quash)|\bcourt\s+(?:is|orders|dismisses|allows)|\b(?:is|"
    r"are)\s+(?:\w+ly\s+|therefore\s+|also\s+|thus\s+|,\s*)*(?:dismissed|allowed|quashed|granted|"
    r"refused)|\bunanimous"
)
ONE_JUDGE_SPEAKS = re.compile(
    r"(?i)\bdissent|\bwould\s+have\b|\bminority\b|\bI\s+would\b|\bmy\s+colleagues?\b"
)
# the words of a statute, or what an answer would be: "Whenever an appeal under this section is dismissed ..."
NOT_THIS_APPEAL = re.compile(
    r"(?i)\bwhenever\b|\bno\s+such\s+appeal\b|\bprovided\s+that\b|\bapply\s+the\s+provisions\s+of\b|"
    r"\bground\s+of\s+appeal\b"
)
IN_OTHER_RESPECTS = re.compile(r"(?i)\bin\s+(?:all\s+)?other\s+respects\b")
MAJORITY_WOULD = re.compile(  # "... would allow the appeal, for the reasons of Hardy J.A., dissenting"
    r"(?i)\bmajority\s+of\s+(?:the|this)\s+court\s+(?:would|is\s+of\s+the\s+view\s+to)\s+$"
)
JUDGMENT_OF_THE_COURT = re.compile(
    r"(?i)\bjudgment\s+of\s+the\s+court\s+(?:was\s+|is\s+)?(?:rendered\s+|delivered\s+|"
    r"pronounced\s+|given\s+)?(?:orally\s+)?(?:by|delivered)|"
    r"\bthe\s+following\s+is\s+the\s+judgment\s+(?:delivered\s+)?by\s+the\s+court|"
    r"\bby\s+the\s+court\b|^\W*the\s+court\s*[:\u2014-]"
)
LATE_RESULT = re.compile(
    r"(?i)\bappeals?\s+(?:was|were|being|having\s+been)\s+(?:\w+\s+){0,3}(dismissed|allowed|"
    r"quashed)\b|\b(dismissed|allowed|quashed)\s+the\s+(?:said\s+)?appeals?\b"
)
SHORT_NOTE = 4000  # a note without reasons: "... on a subsequent day dismissed the appeal with costs"
REFERENCE = re.compile(
    r"(?i)\b(?:in\s+the\s+matter\s+of\s+(?:a|the)\s+reference|special\s+case\s+referred|references?\s+(?:re|by|as\s+to|"
    r"to\s+the|concerning|under)|governor(?:\s+|-)general(?:\s+|-)in(?:\s+|"
    r"-)council[^.]{0,200}\b(?:refer|submit|question)|questions?\s+(?:were\s+|are\s+)?referred|"
    r"referred\s+to\s+(?:the|"
    r"this)\s+(?:supreme\s+)?court[^.]{0,80}(?:hearing\s+and\s+consideration))"
)


@dataclass
class Version:
    """What the English or the French version prints."""

    line: Passage | None = None  # the printed result
    weak: bool = False  # the line reads like a sentence of the reasons
    line_text: str | None = None
    held: Passage | None = None  # the headnote's "Held"
    # "Appeal allowed, Gascon J. dissenting", at the end of the headnote's "APPEAL from a judgment of ..."
    headnote: Passage | None = None
    several: bool = False  # several appeals, told apart there, with different results


@dataclass
class Spoken:
    """What the judgment of the Court says about the appeal."""

    result: str
    sure: bool
    start: int
    end: int
    words: str


def read_version(text: str, lang: str) -> Version:
    version = Version(held=_held(text, lang))
    version.headnote, version.several = _headnote_verdict(text, lang)
    lines = _result_lines(text, lang)
    if len(lines) > 1:
        lines = [m for m in lines if not HEADNOTE_LINE.match(m.group(0))] or lines
    passage = _read_line(_joined(lines), lang) if lines else None
    if passage and passage.level == "motion" and passage.result == "A":
        around = text[max(0, lines[0].start() - 2500) : lines[-1].end()]
        if MOTION_TO_QUASH_APPEAL.search(around + " " + text[:3500]):
            passage = _quashed(passage)
    if not passage and lang == "en":
        # some English files print the result in French only
        french_lines = _result_lines(text, "fr")
        passage = _read_line(_joined(french_lines), "fr") if french_lines else None
        lines = french_lines if passage else lines
    if not passage and lang == "en":
        printed = list(PRINTED_AFTER_THE_OPINION.finditer(text, int(len(text) * 0.35)))
        printed = [m for m in printed if printed[-1].start() - m.start() < 300]
        passage = _read_line(" ; ".join(_tidy(m.group(1)) for m in printed), lang) if printed else None
        lines = printed if passage else lines
    if passage:
        version.weak = all(OPINION_SENTENCE.search(m.group(0)) for m in lines)
        words = " / ".join(_verdict_only(m.group(0).strip().lstrip(".])* ")) for m in lines)[:300]
        version.line = replace(passage, start=lines[0].start(), end=lines[-1].end(), words=words)
    version.line_text = _joined(lines) if lines else None
    return version


def _headnote_verdict(text: str, lang: str) -> tuple[Passage | None, bool]:
    """What the headnote prints after each "APPEAL from ...", and whether several appeals ended differently."""
    told = []
    for paragraph in HEADNOTE_PARAGRAPH.finditer(text):
        verdict = HEADNOTE_VERDICT.search(DISSENT_NOTE.sub(" ", paragraph.group(0)).strip())
        passage = _read_line(verdict.group(1), lang) if verdict else None
        if passage and passage.level == "motion" and passage.result == "A":
            if MOTION_TO_QUASH.match(paragraph.group(0).strip()):
                passage = _quashed(passage)
        if passage:
            told.append((paragraph, verdict.group(1), passage))
    if not told:
        return None, False
    first, last = told[0][0], told[-1][0]
    words = " / ".join(_verdict_only(paragraph.group(0).strip()) for paragraph, _, _ in told)[:300]
    several = len({passage.result for _, _, passage in told if passage.level == "main"}) > 1
    passage = told[-1][2]
    if several:
        passage = replace(next(p for _, _, p in told if p.level == "main"), result="M", split=True)
    return replace(passage, start=first.start(), end=last.end(), words=words), several


def _result_lines(text: str, lang: str) -> list[re.Match[str]]:
    """The last result line that stands just before the lawyers' names, or else the last one."""
    pattern = RESULT_LINE_EN if lang == "en" else RESULT_LINE_FR
    lines = list(pattern.finditer(text, int(len(text) * 0.35)))
    lines = [m for m in lines if not OPINION_SENTENCE.search(m.group(0))] or lines
    for lawyers in LAWYERS.finditer(text, int(len(text) * 0.4)):
        near = [m for m in lines if -900 < m.end() - lawyers.start() <= 2]
        if near:
            return [m for m in near if near[-1].start() - m.start() < 700]
    return lines[-1:]


def _joined(lines: list[re.Match[str]]) -> str:
    return " ; ".join(_tidy(m.group(0)) for m in lines)


def _read_line(line: str, lang: str) -> Passage | None:
    line = re.sub(r"\s*\n\s*", " ", line)
    passage = resolve(find_rulings(line, 0, len(line), lang), SUPREME_COURT)
    if (
        passage
        and passage.result in ("A", "D")
        and (BOTH_WAYS.search(line) or ONE_PART_EACH_WAY.search(line))
    ):
        on_motion = line.lower().startswith(("motion", "the motion"))
        passage = replace(passage, result="M", level="motion" if on_motion else passage.level)
    if passage and STAY_AND_ANOTHER.search(line):
        return replace(passage, result="M", level="motion", matter="motion")
    if passage and QUASHED_AND_NO_LEAVE.search(line):
        return _quashed(passage)
    return _if_quashed(passage, line)


def _if_quashed(passage: Passage | None, words: str) -> Passage | None:
    if passage and passage.result == "A" and MOTION_TO_QUASH.search(words):
        if passage.level == "motion" or passage.matter == "app":
            return _quashed(passage)
    return passage


def _quashed(passage: Passage) -> Passage:
    """The motion to quash is granted: the appeal itself is over."""
    return replace(passage, result="D", level="main", matter="quashed")


def _verdict_only(line: str) -> str:
    """The words to quote: the last sentence of a headnote paragraph, or the line itself."""
    in_headnote = HEADNOTE_LINE.match(line) or HEADNOTE_PARAGRAPH.match(line)
    match = HEADNOTE_VERDICT.search(line) if in_headnote else None
    return match.group(1) if match else line


def _tidy(line: str) -> str:
    """ "APPEAL from a judgment of ... dismissing ... Appeal dismissed." keeps its last sentence."""
    line = DISSENT_NOTE.sub(" ", line).strip()
    if not HEADNOTE_LINE.match(line):
        return line
    match = HEADNOTE_VERDICT.search(line)
    return match.group(1) if match else line


def _held(text: str, lang: str) -> Passage | None:
    """ "Held: The appeal should be dismissed." """
    for match in (HELD_EN if lang == "en" else HELD_FR).finditer(text, 0, min(len(text), 60000)):
        headnote = re.split(
            r"(?m)\n\s*(?:\(?[12]\)|Per\b|APPEAL|MOTION|POURVOI|APPEL|REQU|Le\s+juge|Les\s+juges|"
            r"La\s+juge)",
            text[match.start() : match.start() + 900],
        )[0]
        headnote = re.sub(r"\([^()]{0,260}\)", " ", headnote)
        for sentence in re.split(r"(?<=[a-z\u00e0-\u00ff])\.\s+|\n\s*\n", headnote)[:3]:
            if not re.search(
                r"(?i)\b(?:should|must|is|are|be|ought|devrait|devraient|doit|doivent|est|sont|"
                r"soit)\b[^.;]{0,40}$",
                re.split(
                    r"(?i)\b(?:allowed|dismissed|quashed|granted|refused|accueilli|rejet|cass|annul|"
                    r"accord)",
                    sentence,
                )[0][-60:],
            ):
                continue
            rulings = [
                r
                for r in find_rulings(sentence, 0, len(sentence), lang)
                if r.matter in ("appeal", "cross", "motion", "app", "jr", "leaveapp")
            ]
            passage = _if_quashed(resolve(rulings, SUPREME_COURT), sentence)
            if passage and passage.level in ("main", "motion", "leave"):
                end = match.start() + len(headnote)
                return replace(passage, start=match.start(), end=end, words=sentence.strip()[:300])
    return None


def judgment_of_the_court(text: str) -> Spoken | None:
    """No printed result: what the judgment of the Court says about the appeal."""
    lawyers = LAWYERS.search(text, int(len(text) * 0.4))
    spoken_after = lawyers and re.search(
        r"(?m)^JUDGMENT[ \t]*$", text[lawyers.end() :]
    )  # a judgment given orally
    end = lawyers.start() if lawyers and not spoken_after else len(text)
    by_name = list(APPEALS_BY_NAME.finditer(text, max(0, end - 400), end))
    if len({match.group(1) for match in by_name}) > 1:
        words = text[by_name[0].start() : by_name[-1].end()]
        return Spoken("M", True, by_name[0].start(), by_name[-1].end(), words)
    rulings: list[Ruling] = []
    for start, stop in paragraphs(text, 0, end):
        rulings += [
            r
            for r in own_rulings(text, start, stop, "en")
            if r.matter in ("appeal", "motion", "app", "jr")
            and r.result in ANSWERS
            or r.matter == "appeal"
            and r.result in ("SA", "AF")
        ]
        rulings += [
            r
            for r in find_rulings(text, start, stop, "en")
            if r.matter == "appeal"
            and r.result in ANSWERS
            and COURT_SPEAKS.search(r.clause)
            and not any(known.start == r.start for known in rulings)
        ]
    rulings = [r for r in rulings if not NOT_THIS_APPEAL.search(r.clause)]
    rulings.sort(key=lambda r: r.start)
    on_appeal = [r for r in rulings if r.matter == "appeal"]
    ruled = [r for r in on_appeal if r.result in ANSWERS]
    firm = [
        r
        for r in ruled
        if MAJORITY_WOULD.search(r.before)
        or COURT_SPEAKS.search(r.clause)
        and not ONE_JUDGE_SPEAKS.search(r.clause)
    ]
    if len({r.result for r in firm}) == 1:
        in_part = IN_OTHER_RESPECTS.search(firm[-1].clause)
        return _spoken(firm[-1], "M" if in_part else firm[-1].result, sure=True)
    if len({r.result for r in ruled}) == 1 and JUDGMENT_OF_THE_COURT.search(text[:12000]):
        return _spoken(on_appeal[-1], ruled[-1].result, sure=True)
    late = list(LATE_RESULT.finditer(text, max(0, end - 900), len(text)))
    if late:
        start, stop = late[-1].span()
        word = (late[-1].group(1) or late[-1].group(2)).lower()
        words = text[max(0, start - 100) : stop + 60]
        told = {(m.group(1) or m.group(2)).lower() == "allowed" for m in late}
        note = len(text) < SHORT_NOTE and len(told) == 1 and not re.search(r"(?i)\bcross-?\s?appeal", text)
        return Spoken("A" if word == "allowed" else "D", note, start, stop, words)
    return _spoken(firm[-1], firm[-1].result, sure=False) if firm else None


def _spoken(ruling: Ruling, result: str, sure: bool) -> Spoken:
    return Spoken(result, sure, ruling.start, ruling.end, ruling.clause.strip()[:300])


def is_reference(text: str) -> bool:
    """The government asks the Court a question: there is no winner."""
    return bool(REFERENCE.search(text[:6000]))


def weigh_supreme_court(
    english: Version, french: Version, spoken: Spoken | None, reference: bool, opinions: Reading
) -> Answer:
    votes = []
    for language, version, weight in (("en", english, 5), ("fr", french, 4)):
        if version.line:
            votes.append(Vote(language, "line", version.line.result, 2 if version.weak else weight))
    for language, version in (("en", english), ("fr", french)):
        if version.headnote:
            votes.append(Vote(language, "headnote", version.headnote.result, 3))
        if version.held:
            votes.append(Vote(language, "held", version.held.result, 2))
    base = english.line or english.headnote or french.line or french.headnote or english.held or french.held
    from_opinions = None
    if opinions.source in ("conclusion", "order", "opening") and opinions.kind in ("main", "motion"):
        from_opinions = opinions.result
    if from_opinions:
        votes.append(Vote("en", "opinions", from_opinions, 1))
    if not base:
        return _without_printed_result(english, spoken, reference, opinions, from_opinions, votes)
    strong_line = english.line if english.line and not english.weak else None
    if strong_line or english.headnote:
        return _printed_result(strong_line or english.headnote, english, french, spoken, from_opinions, votes)
    if _held_in_part(english):
        return Answer("M", english.held.level, "certain", "several appeals, or a result in part", votes)
    printed = [vote for vote in votes if vote.place != "opinions"]
    totals: Counter[str] = Counter()
    for vote in votes:
        totals[vote.result] += vote.weight
    heaviest = totals.most_common(1)[0][0]
    if len({vote.result for vote in printed}) > 1:
        return Answer(heaviest, base.level, "doubt", "split", votes)
    result = base.result
    first = votes[0]
    if len(votes) >= 2 and totals[result] >= 3:
        return Answer(result, base.level, "certain", "agree", votes)
    if spoken and spoken.result == result:
        return Answer(result, base.level, "certain", "agrees with the judgment", votes)
    if (first.language, first.place) != ("en", "line") and (first.language, first.place) != ("fr", "held"):
        if {from_opinions, result} != {"A", "D"}:
            why = "headnote" if first.place == "held" else "result line"
            return Answer(result, base.level, "certain", why, votes)
    return Answer(result, base.level, "likely", "one source only", votes)


def _held_in_part(english: Version) -> bool:
    held = english.held
    return bool(held and held.result == "M" and HELD_IN_PART.search(held.words))


def _printed_result(
    ruling: Passage,
    english: Version,
    french: Version,
    spoken: Spoken | None,
    from_opinions: str | None,
    votes: list[Vote],
) -> Answer:
    """The printed result is the ruling, unless what else is printed says that it is a misprint or tells only a half."""
    others = (english.headnote, english.held, french.line or french.headnote)
    witnesses = [passage for passage in others if passage and passage is not ruling]
    told = [passage.result for passage in witnesses]
    result, why = ruling.result, "result line" if ruling is english.line else "headnote"
    if english.several or _held_in_part(english) or result != "M" and told.count("M") >= 2:
        result, why = "M", "several appeals, or a result in part"
    elif result == "M" and len(told) >= 2 and len(set(told)) == 1:
        result, why = told[0], "the other places agree"
    level = next((p.level for p in (ruling, *witnesses) if p.result == result), ruling.level)
    against = [passage for passage in witnesses if {passage.result, result} == {"A", "D"}]
    if ruling is english.headnote and spoken and spoken.sure and {spoken.result, result} == {"A", "D"}:
        if from_opinions == spoken.result:
            return Answer(spoken.result, level, "likely", "the judgment against the printed result", votes)
    both_languages = bool(french.line and french.line.result == result)
    only_held = against == [english.held] and from_opinions == result
    if not against or told.count(result) > len(against) or both_languages and len(against) < 2 or only_held:
        return Answer(result, level, "certain", why, votes)
    return Answer(result, level, "doubt", "line against another place", votes)


def _without_printed_result(
    english: Version,
    spoken: Spoken | None,
    reference: bool,
    opinions: Reading,
    from_opinions: str | None,
    votes: list[Vote],
) -> Answer:
    if reference and not (spoken and spoken.sure):
        return Answer(None, "reference", "none", "reference", votes)
    if spoken:
        certain = spoken.sure and (spoken.result == "M" or from_opinions in (None, spoken.result, "M"))
        votes = votes + [Vote("en", "judgment", spoken.result, 3)]
        return Answer(
            spoken.result, "main", "certain" if certain else "likely", "judgment of the court", votes
        )
    if not opinions.result:
        return Answer(None, opinions.kind, "none", "no result", votes)
    if english.line_text and re.search(r"(?i)judgment\s+accordingly", english.line_text):
        if opinions.kind in ("main", "motion") and is_sure(opinions, opinions.kind):
            why = "ruling sentence, judgment accordingly"
            return Answer(opinions.result, opinions.kind, "certain", why, votes)
    level = "doubt" if opinions.disputed else "likely"
    return Answer(opinions.result, opinions.kind, level, "opinions only", votes)
