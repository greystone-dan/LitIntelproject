"""Outcome reader for ingest_v2: what the court ordered on the proceeding, with a safety flag for every doubt.

It reuses the rules reader the site already has (backend.metadata_outcomes, classifier deterministic_outcome_v2) and
adds three things the old reader lacked: the exact words and character offsets of the ruling in the unchanged
source text, a plain label (A allowed, D dismissed, M mixed, P procedural, ? unclear) and a list of flags. The
rule is "right or flagged": a ruling with any flag must not be shown or counted as a sure answer, and "unclear"
and "procedural" are answers of their own, never a guess. Pure function: no database, no network, no model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend import metadata_outcomes as mo

OUTCOME_VERSION = "2.9.2"
_LETTER = {
    "allowed": "A", "granted": "A", "set_aside": "A", "remitted": "A",
    "dismissed": "D", "mixed": "M", "withdrawn": "W", "procedural": "P", "unclear": "?",
}
_DISSENT = re.compile(r"(?i)\bdissent(?:s|ing|ed)?\b|\bdissidence\b|\bdissident")  # a concurrence agrees with the result, so it is not a reason to hold
_PARTIAL_WORDING = re.compile(r"(?i)\b(?:substantially|largely|mostly|principally|partly|partially)\s+(?:allowed|dismissed|granted)\b|\bas\s+against\b|\bas\s+regards\s+the\s+(?:respondent|appellant)|\bonly\s+to\s+the\s+extent\b|\bto\s+the\s+extent\s+(?:that|of)\b|\bsave\s+(?:for|that)\b|\bexcept\s+(?:for|that|as)\b|\bwith\s+the\s+exception\b|\bbut\s+only\b|\bsauf\b|\bseulement\s+dans\s+la\s+mesure\b")
_MOTION_TO_DISMISS = re.compile(r"(?i)\bmotions?\s+(?:to|for)\s+(?:have\s+(?:the|this)\s+)?(?:appeals?|applications?)\s+(?:be\s+)?(?:dismiss\w*|struck|quash\w*)|\bmotions?\s+to\s+dismiss\b|\brequ[êe]te\s+en\s+rejet\b")  # a granted motion to dismiss is a dismissal, not an allowed ruling
_CROSS = re.compile(r"(?i)\bcross-?appeals?\b|\bappeals?\s+and\s+cross|\bappels?\s+incident")
_JR_CAPTION = re.compile(r"(?i)judicial\s+review|contr[ôo]le\s+judiciaire|appeal\s+from|appeal\s+of")
_MERITS_TAIL = re.compile(r"(?i)\b(?:(?:application|appeal|judicial review)\b[^.\n]{0,80}\b(?:allowed|dismissed|granted)|set aside|quashed|remitted)\b")
_MOTION_NEAR = re.compile(
    r"(?i)\b(?:motions?|summary\s+judgment|default\s+judgment|stays?|strik\w+|struck|lump\s+sum|extension\s+of\s+time|"
    r"requ[êe]te|jugement\s+sommaire|sursis|d[ée]pens)\b"
)
_PROCEDURAL_HEAD = re.compile(
    r"(?i)\bmotions?\b|\bstay\b|\bcosts?\b|assessment|taxation|extension\s+of\s+time|requ[êe]te|sursis|d[ée]pens|[ée]valuation\s+des"
)
_FRENCH = re.compile(r"(?i)\b(?:la\s+demande|l['’]appel|contr[ôo]le\s+judiciaire)\b")


@dataclass
class OutcomeResult:
    label: str  # allowed, dismissed, mixed, procedural, unclear (the old reader's wording)
    letter: str  # A, D, M, W, P, ?
    reason: str
    rule: str  # which cue found it
    rank: int
    start: int | None = None  # offsets of the ruling's words in the source text
    end: int | None = None
    words: str = ""
    flags: list[str] = field(default_factory=list)
    government_role: str | None = None  # "applicant" or "respondent": which side the Minister or Attorney General is on
    winner_side: str | None = None  # "applicant" (brought the proceeding or appeal) or "respondent"
    quote_safe: bool = False  # True only when the quoted words sit in the order, the headline or the last lines

    @property
    def status(self) -> str:
        return "flagged" if self.flags else "passed"


def read_outcome(text: str, court: str) -> OutcomeResult:
    """Read the ruling of one FC, FCA or SCC decision. RPD and RAD have their own reader in metadata.py."""
    decision = mo._decide(text or "")
    if decision is None:
        return OutcomeResult("unclear", "?", "empty_text", "none", 0, flags=["outcome:no-text"])
    result = OutcomeResult(
        decision.label, _LETTER.get(decision.label, "?"), decision.reason, decision.source, decision.rank
    )
    flags = result.flags
    if decision.match is not None:
        start = decision.offset + decision.match.start()
        end = decision.offset + decision.match.end()
        if text[start:end] == decision.match.group(0):
            result.start, result.end, result.words = start, end, decision.match.group(0)
        else:
            flags.append("outcome:offsets-not-found")  # the words were read from a cleaned copy
    tail = text[-mo._TAIL_CHARS:] if text else ""
    letter = result.letter
    if letter in {"A", "D", "M"}:
        if decision.rank < 4 and decision.source not in {"headline", "rad_operative"}:
            if decision.rank < 3:
                flags.append("outcome:weak-cue")
        if letter == "M":
            flags.append("outcome:mixed-result")
        appeal_ruling = court in {"FCA", "SCC"} and re.search(r"(?i)\bappeals?\b|\bjudicial\s+review\b", result.words)  # a Court of Appeal or Supreme Court ruling on the appeal itself: "motion"/"stay" nearby is about the court below
        if appeal_ruling:
            pass
        elif result.start is not None and _MOTION_NEAR.search(text[max(0, result.start - 250) : result.end + 250]):
            flags.append("outcome:motion-or-costs-wording-near-ruling")  # a motion, stay or costs order may not be the case's ruling
        elif result.start is None and _MOTION_NEAR.search(tail[-1500:]):
            flags.append("outcome:motion-or-costs-wording-near-ruling")
        if result.start is not None:
            lo = text.rfind("\n", 0, result.start) + 1
            hi = text.find("\n", result.end)
            sentence = text[max(lo, result.start - 40) : min(hi if hi != -1 else len(text), result.end + 220)]  # the qualifier follows the ruling words
            if _PARTIAL_WORDING.search(sentence):
                flags.append("outcome:partial-wording-in-ruling-sentence")  # "only to the extent of": a partial result, not a plain one
            before = text[lo : result.start]  # the paragraph up to the ruling words
            if before.count("\u201c") > before.count("\u201d") or before.count('"') % 2 == 1:
                flags.append("outcome:ruling-words-inside-a-quotation")  # a quoted order or provision, not this court's ruling
        if re.search(r"(?i)\bleave\b|\bautorisation\b", result.words):
            flags.append("outcome:ruling-is-about-leave")  # "leave denied" in a motion is not the case's ruling
        if result.start is not None and _MOTION_TO_DISMISS.search(text[max(0, result.start - 500) : result.end + 300]):
            flags.append("outcome:motion-to-dismiss-near-ruling")  # "the motion to dismiss the appeal should be granted"
        if _CROSS.search(tail):
            flags.append("outcome:cross-appeal-or-several-appeals")
        if court in {"FCA", "SCC"} and _DISSENT.search(tail) and not (court == "SCC" and (decision.source == "headline" or re.match(r"(?i)\s*appeals?\s+(?:allowed|dismissed)", result.words))):
            flags.append("outcome:dissent-or-concurrence-in-text")  # majority and dissent may be confused
        assessed = mo._assess_outcome(text)
        if assessed is not None:
            best, candidates, operative_start, _offset, _tail = assessed
            classes = {mo._CLASS.get(c[2]) for c in candidates if c[0] >= 3 and c[1] >= operative_start}
            classes |= {"A" for c in candidates if c[0] >= 3 and c[1] >= operative_start and c[2] in {"set_aside", "remitted"}}
            own_headline = court == "SCC" and decision.source == "headline" and re.match(r"(?i)\s*appeals?\s+(?:allowed|dismissed)", result.words)  # the court's own result line; other cues in the reasons are the judges' views
            if {"A", "D"} <= {c for c in classes if c} and not own_headline:
                flags.append("outcome:opposite-ruling-also-in-order")
    elif letter == "P":
        order = None
        for order in re.finditer(r"(?im)^[ \t]*(?:THIS\s+COURT(?:\s+ORDERS|'S\s+JUDGMENT)|ORDER|JUDGMENT|ORDONNANCE|LA\s+COUR\s+ORDONNE)\b", text):
            pass
        block = text[order.start() : order.start() + 700] if order else tail[-1500:]
        if not _PROCEDURAL_HEAD.search(block):
            flags.append("outcome:procedural-not-clearly-a-motion-or-costs-order")  # the order itself names no motion, stay or costs
        if _JR_CAPTION.search(text[:2500]) and not _PROCEDURAL_HEAD.search(text[:2500]):
            flags.append("outcome:procedural-but-caption-is-a-case")
        if _MERITS_TAIL.search(text[-3000:]):
            flags.append("outcome:procedural-but-merits-words-in-order")
    elif letter == "W":
        flags.append("outcome:withdrawal-needs-a-person")  # a withdrawal read from rules only is not stored as a sure answer
    elif letter == "?":
        flags.append("outcome:unclear")
    if decision.reason in {"conflicting_rulings", "weak_cue_only", "split_headline"} and "outcome:unclear" not in flags:
        flags.append(f"outcome:{decision.reason.replace('_', '-')}")
    if result.start is not None:
        operative = 0
        for marker in mo._MARKER_RE.finditer(tail):
            operative = marker.start()
        tail_offset = len(text) - len(tail)
        result.quote_safe = decision.source == "headline" or (operative > 0 and result.start >= tail_offset + operative) or result.start >= len(text) - 1500
    if letter in {"A", "D"}:
        # who brought the case and who won, from main's own role rules (style of cause, solicitor lines)
        detail = mo.derive_outcome_detail(text, {})
        result.government_role = detail.get("government_role")  # None when no government party is named: private parties
        result.winner_side = "applicant" if letter == "A" else "respondent"  # the side that brought the proceeding or appeal won / lost
    result.flags = sorted(set(flags))
    return result


_IN_PART = re.compile(r"(?i)\bin\s+part\b|\bpartly\b|\bpartially\b|\ben\s+partie\b")
_NEG_WORDS = re.compile(r"(?i)\b(?:dismiss\w*|denied|deny|denies|refus\w*|reject\w*|rejet\w*|rejett\w*)\b")
_POS_WORDS = re.compile(r"(?i)\b(?:allow\w*|grant\w*|accueill\w*|accord\w*|set\s+aside|quash\w*)\b")


_ORDER_MARK = re.compile(r"(?m)^[ \t]*(?:THIS\s+COURT(?:['\u2019]S)?\s+(?:ORDERS|JUDGMENT|ORDER)|THE\s+(?:COURT|APPLICANT)[^\n]{0,10}ORDERS|JUDGMENT|ORDER|ORDONNANCE|JUGEMENT)\b(?!\s*(?:AND\s+)?REASONS)(?!\s+IN\s+T-)")
_BLOCK_END = re.compile(r"FEDERAL\s+COURT|SOLICITORS\s+OF\s+RECORD|NAMES\s+OF\s+COUNSEL|\bDOCKET\b|STYLE\s+OF\s+CAUSE|\bJudge\b|\bProthonotary\b|\bAssessment\s+Officer\b")
_ORDER_POS = re.compile(r"(?i)\b(?:granted|allowed|set\s+aside|quashed|accueillie?s?)\b")
_ORDER_NEG = re.compile(r"(?i)\b(?:dismissed|denied|refused|rejected|rejet[\w\u00e9]*)\b")
_OTHERWISE = re.compile(r"(?i)\botherwise\s+(?:dismissed|denied)|\bdismissed\s+(?:in\s+all\s+other|otherwise)")


_MAIN_ITEM = re.compile(r"(?i)\b(?:judicial\s+review|appeal|action|proceeding|claim|application\s+(?:is|be|shall|will)|control[e\u00e9]?)\b")
_SIDE_ITEM = re.compile(r"(?i)\bextension\s+of\s+time\b|\bquestion\b|\bcertif|\bleave\s+to\s+(?:file|intervene)\b")


_VERDICT_THEN_COSTS = re.compile(r"(?i)(?:dismiss|denied|allow|grant|accueill)\w*[^.;\n]*\bcosts?\b")


def _verdict(item: str) -> str | None:
    if re.search(r"(?i)\baccordingly\b", item):
        item = re.sub(r"(?i)[^,;]*\b(?:dismissed|denied)\b\s+accordingly[^,;]*", "", item)  # a consequence of the first ruling
    pos, neg = _ORDER_POS.search(item), _ORDER_NEG.search(item)
    if pos and neg:
        return "granted_in_part"
    if neg and _OTHERWISE.search(item):
        return "granted_in_part"
    return "granted" if pos else "dismissed" if neg else None


def order_ruling(text: str) -> tuple[str, str] | None:
    """The ruling in the final order block of an order or judgment: (answer, words), or None.

    Used only when the main reader found no plain ruling (motions, orders, judgments the
    reader labelled procedural or unclear). Costs, extension, certified-question and similar
    side items are set aside; if the order rules on the case itself, that item decides.
    Two different rulings on main items give "granted_in_part".
    """
    text = text or ""
    marks = [m for m in _ORDER_MARK.finditer(text) if m.start() > len(text) * 0.3 or m.start() > len(text) - 4000]  # an operative order sits near the end, not in the header ("Order delivered at ...")
    for m in reversed(marks[-3:]):
        block = text[m.end() : m.end() + 1600]
        end = _BLOCK_END.search(block)
        if end:
            block = block[: end.start()]
        items = [i for i in re.split(r"[\n;]+", block) if i.strip()]
        main = [i for i in items if not _SIDE_ITEM.search(i) and not (re.search(r"(?i)\bcosts?\b", i) and not _VERDICT_THEN_COSTS.search(i))]
        verdicts = [v for v in (_verdict(i) for i in main) if v]
        if not verdicts:
            continue
        if len(set(verdicts)) > 1 or "granted_in_part" in verdicts:
            return "granted_in_part", block[:160].strip()
        return verdicts[0], block[:160].strip()
    return None


def basic_outcome(result: OutcomeResult, text: str | None = None) -> tuple[str, bool]:
    """The simple field Daniel asked for: how the case ended.

    Returns (answer, check). answer is "granted", "dismissed", "granted_in_part" or "not_stated"
    (nothing in the decision says how it ended, e.g. a costs assessment). check is True when the
    reader had a doubt (any flag): the answer is still given, the mark tells a person to look.
    A motion or order is answered by its own ruling ("motion granted" is granted).
    """
    check = bool(result.flags)
    letter = result.letter
    if letter == "A":
        return "granted", check
    if letter == "D":
        return "dismissed", check
    if letter == "M":
        return "granted_in_part", check
    words = result.words or ""
    if letter in {"P", "W", "?"} and words:
        if _IN_PART.search(words):
            return "granted_in_part", True
        neg, pos = _NEG_WORDS.search(words), _POS_WORDS.search(words)
        if neg and not pos:
            return "dismissed", True
        if pos and not neg:
            return "granted", True
    if letter in {"P", "W", "?"} and text:
        found = order_ruling(text)  # only fills a gap: the loose ruling words gave no answer
        if found:
            return found[0], True
    return "not_stated", check


_LAST_VERDICT = re.compile(r"(?i)\b(?:is|are|be|was|were|shall\s+be|will\s+be|hereby)\s+(?:therefore\s+|accordingly\s+|hereby\s+)?(granted|allowed|dismissed|denied|refused|rejected|set\s+aside|quashed)\b")


_ACCEPTED = re.compile(r"(?i)\b(?:accept(?:s|ing)?\s+(?:your|the|his|her|their)\s+claims?|(?:claims?|appeals?)\s+(?:is|are)\s+(?:accepted|allowed)|(?:are|is)\s+(?:a\s+)?convention\s+refugees?|(?:are|is)\s+(?:a\s+)?persons?\s+in\s+need\s+of\s+protection)")


def best_answer(result: OutcomeResult, text: str) -> tuple[str, bool]:
    """An answer for every case: ("granted" | "dismissed" | "granted_in_part", may_be_inaccurate).

    The unmarked answers are the ones basic_outcome gives with no flag. Everything else is marked
    "may be inaccurate" (True). When basic_outcome has nothing ("not_stated"), the last
    "is granted / dismissed" sentence near the end is used; with none, the most common ruling,
    "dismissed", is given and marked.
    """
    answer, check = basic_outcome(result, text)
    if answer == "granted" and (
        re.search(r"(?i)\bappeals?\s+(?:is\s+|are\s+|be\s+)?(?:hereby\s+)?quashed\b|\bappeal\s+is\s+(?:moot|struck)", result.words or "")
        or re.search(r"(?i)\b(?:appeals?\s+(?:is\s+|are\s+)?(?:hereby\s+)?quashed|accordingly,?\s+this\s+appeal\s+is\s+quashed)", (text or "")[-3500:])
    ):
        return "dismissed", True  # a quashed (moot) appeal ended without winning; best answer, marked
    if answer != "not_stated":
        return answer, check
    tail = (text or "")[-4000:]
    if _ACCEPTED.search(tail):
        return "granted", True  # oral refugee decisions: "I accept your claims"
    found = list(_LAST_VERDICT.finditer(tail))
    if found:
        word = found[-1].group(1).lower()
        return ("granted" if word in {"granted", "allowed", "set aside", "quashed"} else "dismissed"), True
    return "dismissed", True
