"""Read one text (English or French): find the places that state the ruling and pick the one to rely on."""

from __future__ import annotations

import re
from dataclasses import replace

from .adjust import is_plain_sentence
from .both_ways import against_the_answer, squeeze
from .dissents import without_dissents
from .model import ANSWERS, CASE_MATTERS, Case, Passage, Place, Reading
from .passage import REVIEW_RESULT, resolve
from .plain import closing_sentence, plain_answers
from .order_points import order_points, said_in_part
from .reasons import (
    closing_far_from_end,
    conclusion,
    earlier_signatures,
    end_of_reasons,
    opening,
    own_rulings,
)
from .rulings import Ruling, find_rulings
from .some_defendants import defendants_named
from .special import MONEY_FOR_COSTS, soft_result, special_orders, what_the_order_does
from .unstated import is_final, unstated_result
from .zones import OrderBlock, end_of_decision, order_blocks

NO_TEXT = re.compile(
    r"(?i)javascr?i?p?t\s+is\s+disabled|please\s+download\s+the\s+pdf|"
    r"only\s+available\s+in\s+pdf\s+format"
)
ENGLISH_WORD = re.compile(r"\bthe\b", re.I)
FRENCH_WORD = re.compile(r"\b(?:la|le|les|des)\b", re.I)
COSTS_ASSESSMENT = re.compile(
    r"(?im)^[^\n]{0,40}(?:\b(?:assessment|taxing)\s+officer\b|\bofficier\s+taxateur\b|"
    r"\bofficière\s+taxatrice\b)[^\n]{0,12}$|"
    r"\bassessment\s+of\s+costs\s*[-\u2013\u2014:]?\s*reasons\b|\breasons\s+for\s+(?:assessment|"
    r"taxation)\b|\btaxation\s+des\s+d[ée]pens\s*[-\u2013\u2014:]?\s*motifs\b"
)
COSTS_WORDS = re.compile(
    r"(?i)\bbills?\s+of\s+costs\b|\bassess\w*|\btaxation\b|\bm[ée]moires?\s+de\s+(?:frais|d[ée]pens)\b"
)
# "IMM-1234-05": one file number for each of several judgments
FILE_NUMBER = re.compile(r"(?i)\b(?:IMM|T|A|DES|ITA|GST)[-\u2010\u2011\u2013]\s?\d+[-\u2010\u2011\u2013]\d\d")
PART_OF_APPEAL = re.compile(
    r"(?i)\bparts?\s+of\s+(?:the|this|these)\s+(?:appeals?|applications?)\b|"
    r"\bpart(?:ie)?s?\s+(?:de\s+l['\u2019]|du|des)\s*(?:appels?|pourvois?)\b"
)
SETTLEMENT = {
    "en": re.compile(
        r"(?i)\bsettlement\b(?:(?!\b(?:notices?|fees?|"
        r"hearing)\b)[^;]){0,420}?\b(?:fair\b[^.;]{0,25}\breasonable\b[^;]{0,140}?\bapproved|"
        r"(?:is|are|be)\s+(?:hereby\s+)?approved\s+(?:under|pursuant|"
        r"and\s+shall\s+be\s+implemented))|"
        r"\b"
        r"fair,?\s+(?:and\s+)?reasonable,?\s+(?:and\s+)?(?:is\s+)?in\s+the\s+best\s+interests?\s+of\b"
    ),
    "fr": re.compile(
        r"(?i)\b[\u00e9e]quitables?\b[^.;]{0,25}\braisonnables?\b[^.;]{0,60}\b(?:int[\u00e9e]"
        r"r[\u00eae]ts?)\b|\b(?:entente|convention|accord|"
        r"transaction)\s+de\s+r[\u00e8e]glement\b(?:(?!\b(?:avis|honoraires|"
        r"audience)\b)[^;.]){0,240}?\b(?:est|sont|"
        r"soit)\s+(?:par\s+les\s+pr[\u00e9e]sentes\s+)?approuv"
    ),
}
# "the order should read as follows:": the block after it is another court's order or a correction
QUOTED_ORDER = re.compile(
    r"(?i)\b(?:read|as)\s+(?:\w+\s+)?(?:as\s+)?follows\W*$|"
    r"\bshall\s+read\W*(?:it\s+is\s+(?:hereby\s+)?ordered\s*)?$|\bsuit\W*$|\bsuivante?\W*$|"
    r"\bshould\s+have\b[^.\n]{0,40}\W*$|\)\s*:\s*$"
)
TRANSLATED = {
    "en": re.compile(
        r"(?i)certified\s+(?:true\s+)?translation|true\s+translation|\btranslation\s+certified|"
        r"\[?\btranslation\b\]?\s*\n|translated\s+by|\btranslator\b|reviser|revised\s+translation"
    ),
    "fr": re.compile(
        r"(?i)traduction\s+certifi|traduit\s+par|\btraduct(?:rice|eur)\b|\btrad\.\s*a|"
        r"r[ée]vis[ée]e?\s+par|\br[ée]viseure?\b|jurilinguiste|\btraduction\b\W*\n"
    ),
}
WHO_BRINGS = {
    "en": (re.compile(r"\bAppell?ants?\b", re.I), re.compile(r"\bApplicants?\b", re.I)),
    "fr": (re.compile(r"\bappelante?s?\b", re.I), re.compile(r"\bdemande(?:urs?|resses?)\b", re.I)),
}
# --- the Court of Appeal: "Reasons for order" decide a motion, "Reasons for judgment" the case ---
FOR_JUDGMENT = re.compile(r"(?i)\breasons?\s+for\s+(?:the\s+)?judge?ment")
FOR_ORDER = re.compile(
    r"(?i)\breasons?\s+for\s+(?:the\s+)?orders?\b|\borders?\s+and\s+reasons\b|\breasons\s+and\s+orders?\b"
)
MOTION_OPENING = re.compile(
    r"(?i)\b(?:motions?|mov(?:es?|ing|ed)|stay|leave\s+to|exten(?:d\w*|sion)|interven\w+|reconsider\w*|"
    r"new\s+evidence|adduce|consolidat\w+|interim|permission|intent\s+to\s+revoke|"
    r"revo(?:ke|king|cation)\b[^.]{0,40}\b(?:registration|charitable))\b"
)
END_OF_CASE_ASKED = re.compile(
    r"(?i)(?:(?<!\bI\s)\b(?:dismiss|quash|strike)|\border\s+(?:dismiss|quash|strik)ing)\s+(?:out\s+)?"
    r"(?:(?:the|this|his|her|its|their|both|an?)\s+)?(?:[\w\u2019'-]+\s+){0,3}?"
    r"(?:appeals?|applications?|notices?)\b|\bdismissal\s+(?:of|for)\b|\bmoot(?:ness)?\b|\bstatus\s+review\b"
)
MOTION_IN_FC = re.compile(
    r"(?i)\b(?:motions?|mov(?:es?|ing)|rules?\s+(?:51|312|369|397|399)|extension\s+of\s+time|prothonotary|associate\s+judge|"
    r"case\s+management\s+judge|interlocutory\s+injunction|interim\s+injunction|"
    r"reconsider\w*(?=[^.]{0,80}\b(?:order|judge?ment|my|justice|rule|court[\u2019']s))|stay\s+of)\b"
)
END_ASKED_IN_FC = re.compile(
    r"(?i)\b(?:dismiss\w*|quash\w*|strik\w+|struck|summary\s+(?:judge?ment|trial|dismissal)|"
    r"(?<!set\saside\s)(?<!set\saside\sa\s)(?<!set\saside\sthe\s)default\s+judge?ment|judge?ment\s+by\s+default|"
    r"status\s+review|moot\w*|settle\w*|discontinu\w+|consent|jurisdiction|contempt|prematur\w+|determination\s+of|declar\w+)\b"
)
REVIEW_IN_FC = re.compile(
    r"(?i)\bjudicial\s+review\b|\bappeals?\b(?![^.]{0,160}\b(?:prothonotary|associate\s+judge|case\s+management|rule\s+51))|"
    r"\bactions?\s+(?:for|in|against|by|arising|under)\b"
)
# one judge sits in the Federal Court: "we would allow the appeal" is another court, quoted
ANOTHER_COURT = re.compile(
    r"\b[Ww]e\s+(?:would|must|will|shall)\s+(?:\w+\s+)?(?:allow|dismiss|grant|set\s+aside|deny|refuse)\b"
)
NUMBERED = re.compile(r"(?m)^\s*\[(\d+)\]")
THE_CASE_ITSELF = re.compile(
    r"(?i)^\W*(?:(?:this|the)\s+(?:is\s+|within\s+|present\s+|instant\s+)?|these\s+are\s+|[^.]{0,140}?\b(?:seeks?|appl(?:y|ies)\s+for)\s+)"
    r"[^.]{0,120}?\b(?:judicial\s+review|applications?|actions?|redetermination)\b"
)
A_MOTION_NEAR = re.compile(
    r"(?i)\b(?:motions?|moved|stay\w*|rule\s+369|interlocutory|interim|strik\w+|interven\w+|extension\s+of\s+time|reconsider\w*|defer\w*|"
    r"adjourn\w*|suspend\w*|approv\w+|underlying|prothonotary|associate\s+judge|cross-examin\w+|vexatious|jeopardy|cease\s+to\s+(?:act|represent)|representing)\b"
)
RULED_EARLIER = re.compile(
    r"(?i)\b(?:I|we)\s+(?:also\s+|further\s+|then\s+)?(?:ordered|dismissed|allowed|granted)\b|"
    r"\b(?:was|were)\s+(?:dismissed|allowed|granted)\b"
)
SECRECY = re.compile(
    r"(?i)\bprohibition\s+(?:of|on)\s+(?:the\s+)?disclosure\b[^;\n]{0,400}?\b(?:is|are)\s+(?:not\s+)?confirmed\b|"
    r"\bconfirms\b[^;\n]{0,120}?\bprohibition\s+(?:of|on)\s+(?:the\s+)?disclosure\b"
)
SECRECY_ASKED = re.compile(
    r"(?i)\b(?:application|motion|request)s?\b[^.;\n]{0,160}\b(?:is|are)\s+(?:granted|allowed|"
    r"dismissed|denied)\b"
)
SOME_DISCLOSED = re.compile(
    r"(?i)38\.06\s*\(2\)|\b(?:is|are)\s+(?:authorized|ordered\s+disclosed|lifted)\b|\b(?:may|shall)\s+be\s+(?:disclosed|lifted)\b|"
    r"\bsubject\s+to\s+the\s+exceptions?\b"
)
SENTENCE_END = re.compile(
    r"\n|;|"
    r"(?<![A-Z])(?<!\bNo)(?<!\bnos)(?<!\bno)(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\bSt)(?<!\b"
    r"Jr)(?<!\bv)(?<!\bInc)(?<!\bLtd)(?<!\bCo)(?<!\bCorp)(?<!\bpara)(?<!\bs)(?<!\bss)\."
    r"\s+(?=[A-Z\[\u201c\"(])"
)
A_REQUEST = re.compile(r"(?i)\b(?:this|the|its|their)\s+(?:request|relief)\b")
QUOTED_WORDS = 600
FIRM_LEVELS = ("main", "motion", "leave")


def read_text(text: str, court: str, lang: str = "en") -> Reading:
    """What one text says, with the checks of the English order against the answer."""
    case = Case(court, _proceeding(text, lang) if court == "FCA" else None)
    reading = _read(text, case, lang)
    reading.translated = bool(TRANSLATED[lang].search(text[:1500]) or TRANSLATED[lang].search(text[-5000:]))
    if lang == "fr":
        if reading.result is None:
            reading.unstated = unstated_result(text, reading)
        elif reading.kind in ("special", "soft") and reading.start is not None:
            reading.words = _sentence_around(text, reading.start, reading.end)[:QUOTED_WORDS]
        return reading
    reading.on_motion = _decides_a_motion(text, case)
    if court == "FC":
        reading.opens_the_case = _opens_with_the_case(text)
        reading.opening = _first_two_sentences(text)
    reading.contrary, reading.divided = against_the_answer(text, reading, court)
    if court == "FC":
        reading.points = order_points(text, reading)
        reading.defendants = defendants_named(text)
    if court != "SCC":
        reading.said_in_part = said_in_part(text, reading)
    if reading.start is not None:
        reading.sentence = _sentence_around(text, reading.start, reading.end)
    if reading.result is None:
        if reading.kind in ("none", "other_order", "other_directions", "other_question"):
            reading.closing = closing_sentence(text, reading)
    if reading.result is None and reading.kind not in ("no_text", "costs") or reading.matter == "order":
        reading.unstated = unstated_result(text, reading)
        reading.final = is_final(text, reading)
    elif reading.kind in ("main", "decision", "motion"):
        if not is_plain_sentence(squeeze(reading.sentence or reading.words)):
            reading.plain_answers = plain_answers(text, reading)
    return reading


def _proceeding(text: str, lang: str) -> str | None:
    """Court of Appeal: an application for judicial review names an applicant, an appeal names an appellant."""
    match = re.search(r"\[1\]|\n1[.\s]", text[:6000])
    heading = text[: match.start()] if match and match.start() > 200 else text[:1500]
    appellant, applicant = (pattern.search(heading) for pattern in WHO_BRINGS[lang])
    if applicant and not appellant:
        return "jr"
    return "appeal" if appellant else None


def _decides_a_motion(text: str, case: Case) -> bool:
    """The heading or the first sentence says that a motion is decided, and it was not to end the case."""
    if case.court == "FC":
        return _opens_with_a_motion(text)
    first = re.search(r"\[1\]|\n1[.\s]", text[:9000])
    if not first or first.start() < 200:
        return False
    heading, opening_words = text[: first.start()], text[first.start() + 3 : first.start() + 600]
    first_two = " ".join(SENTENCE_END.split(opening_words)[:2])
    if MOTION_OPENING.search(first_two):
        opening_words = first_two
    if (
        FOR_JUDGMENT.search(heading)
        or not FOR_ORDER.search(heading)
        or END_OF_CASE_ASKED.search(opening_words)
    ):
        return False
    return case.proceeding == "appeal" or bool(MOTION_OPENING.search(opening_words))


def _opens_with_a_motion(text: str) -> bool:
    """Federal Court: "This is a motion for ...", "The plaintiff appeals the order of Prothonotary ..."."""
    first = re.search(r"\[1\]|\n1[.\s]", text[:9000])
    if not first:
        return False
    sentence = SENTENCE_END.split(text[first.end() : first.end() + 900].lstrip())[0]
    asked = MOTION_IN_FC.search(sentence)
    if not asked or END_ASKED_IN_FC.search(sentence):
        return False
    review = REVIEW_IN_FC.search(sentence)
    return not (review and review.start() < asked.start())


def _first_two_sentences(text: str) -> str:
    first = re.search(r"\[1\]|\n1[.\s]", text[:9000])
    words = text[first.end() : first.end() + 900] if first else ""
    return squeeze(". ".join(SENTENCE_END.split(words.lstrip())[:2]))[:600]


def _opens_with_the_case(text: str) -> bool:
    """Federal Court: "This is an application for judicial review of ...", and no motion in the first paragraphs."""
    first = re.search(r"\[1\]|\n1[.\s]", text[:9000])
    if not first:
        return False
    opening = text[first.end() : first.end() + 2500].lstrip()
    return bool(THE_CASE_ITSELF.search(SENTENCE_END.split(opening)[0])) and not A_MOTION_NEAR.search(opening)


def sentence_span(text: str, start: int, end: int) -> tuple[int, int]:
    """Where the whole sentence around text[start:end] begins and ends."""
    search_from = max(0, start - 900)
    before = [match.end() for match in SENTENCE_END.finditer(text, search_from, start)]
    after = SENTENCE_END.search(text, end)
    stop = after.start() if after else end + 200
    return max(before, default=search_from), min(stop + 1, len(text))


def _sentence_around(text: str, start: int, end: int) -> str:
    begin, stop = sentence_span(text, start, end)
    return squeeze(text[begin:stop]).strip()[:600]


def _read(text: str, case: Case, lang: str) -> Reading:
    if lang == "en" and is_french(text):
        return replace(_read(text, case, "fr"), language="fr")  # the English file holds the French text
    if case.court == "FC" and lang == "en":
        text = ANOTHER_COURT.sub(lambda match: "_" * len(match.group()), text)
    if case.court != "FCA":
        return _read_places(text, case, lang)
    shorter, in_full_text = without_dissents(text, lang)
    reading = _read_places(shorter, case, lang)
    if reading.kind == "special" and reading.matter in ("order", "declared") and not reading.in_order:
        # a step in the appeal, no result stated
        end = reading.reasons_end
        side = side_ruling(own_rulings(shorter, max(0, end - 1800), end, lang), case)
        if side:
            reading = replace(
                reading,
                result=side.result,
                kind="side",
                matter=side.matter,
                source="side",
                words=side.words,
                start=side.start,
                end=side.end,
                pairs=side.pairs,
            )
        else:
            reading = replace(reading, result=None, kind="other_order", places={})
    for name in ("start", "end", "text_end", "reasons_end"):
        place = getattr(reading, name)
        if place is not None:
            setattr(reading, name, in_full_text(place))
    reading.places = {
        name: place._replace(
            start=in_full_text(place.start),
            end=in_full_text(place.end),
            last_end=in_full_text(place.last_end),
        )
        for name, place in reading.places.items()
    }
    return reading


def is_french(text: str) -> bool:
    return _count(FRENCH_WORD, text) > _count(ENGLISH_WORD, text)


def _count(word: re.Pattern[str], text: str) -> int:
    return len(word.findall(text[:20000]))


def side_ruling(rulings: list[Ruling], case: Case) -> Passage | None:
    """Only a side request is ruled on (more time, an amendment, costs): the answer to that request."""
    parts = [r for r in rulings if r.matter == "side" and r.result in ANSWERS and _is_part_of_appeal(r)]
    if parts:
        results = {r.result for r in parts}
        result = "D" if results == {"D"} else "M"
        return _side_passage(rulings, parts, result, "main", "app" if case.court == "FC" else "appeal")
    for wanted in ("ext", "side", "leaveapp", "cross", "costs", "foreign"):
        chosen = [
            r
            for r in rulings
            if r.matter == wanted and r.result in ANSWERS and not NAMES_ONLY.search(r.words)
        ]
        if chosen:
            results = {r.result for r in chosen}
            result = results.pop() if len(results) == 1 else "M"
            return _side_passage(rulings, chosen, result, "side", wanted)
    return None


NAMES_ONLY = re.compile(
    r"(?i)\bstyle\s+of\s+cause\b|\bintitul[\u00e9e]\b"
)  # the title of the file is corrected


def _is_part_of_appeal(ruling: Ruling) -> bool:
    """ "that part of the appeal is dismissed"."""
    start, end = ruling.start - ruling.clause_start, ruling.end - ruling.clause_start
    return bool(PART_OF_APPEAL.search(ruling.clause[max(0, start - 110) : end + 110]))


def _side_passage(
    rulings: list[Ruling], chosen: list[Ruling], result: str, level: str, matter: str
) -> Passage:
    return Passage(
        result=result,
        level=level,
        matter=matter,
        start=chosen[0].start,
        end=chosen[0].end,
        words=chosen[0].clause.strip()[:220],
        pairs=[(r.matter, r.result) for r in rulings],
        split=len(chosen) > 1 if level == "main" else len({r.result for r in chosen}) > 1,
    )


def _read_places(text: str, case: Case, lang: str) -> Reading:
    if len(text) < 400 or len(text) < 3000 and NO_TEXT.search(text[-1500:]):
        return Reading(None, "no_text")
    if lang == "fr" and not is_french(text):
        return Reading(None, "english_text")  # the French file holds the English text
    if COSTS_ASSESSMENT.search(text[-3500:]) and COSTS_WORDS.search(text[:4000] + text[-3500:]):
        return Reading(None, "costs")
    reader = _TextReader(text, case, lang)
    reading = reader.read()
    reading.order_start = reader.orders[0].body if reader.orders else None
    return reading


class _TextReader:
    """Reads the order, the conclusion and the opening summary of one text."""

    def __init__(self, text: str, case: Case, lang: str):
        self.text, self.case, self.lang = text, case, lang
        self.text_end = end_of_decision(text, lang)
        blocks = order_blocks(text, self.text_end, lang)[:12]
        self.orders = [
            o for o in blocks if self._is_order(o) and not self._goes_on_with_a_quoted_one(o, blocks)
        ]
        self.reasons_end = self.text_end
        self.order: Passage | None = None
        self.closing: Passage | None = None
        self.announced: Passage | None = None
        self.side_order: Passage | None = None

    def read(self) -> Reading:
        settled = self._settlement_in_order() or self._secrecy_in_order()
        if settled:
            return settled
        self._read_orders()
        self._read_reasons()
        chosen, source = self._choose()
        if not chosen:
            return self._read_without_ruling()
        if not self.order and (source in ("special", "side") or chosen.level in ("bare", "decision")):
            settled = self._settlement_at_end()
            if settled:
                return settled
        places = {} if source == "special" else self._places()
        special, places = self._special_order(chosen, source, places)
        if special:
            chosen, source = special, "special"
        return self._reading(chosen, source, places)

    # --- the order blocks ---

    def _is_order(self, order: OrderBlock) -> bool:
        """Not the whole reasons under a heading, and not an order quoted from elsewhere."""
        body = self.text[order.body : order.end]
        numbered = len(re.findall(r"(?m)^\s*\[\d+\]", body)) if len(body) > 5000 else 0
        if self._stands_in_the_reasons(order):
            return False
        if self.case.court != "FCA":
            return numbered <= 3
        return numbered <= 2 and not QUOTED_ORDER.search(self.text[max(0, order.mark - 160) : order.mark])

    def _stands_in_the_reasons(self, order: OrderBlock) -> bool:
        """The numbered paragraphs run on for long after it: an older order quoted in the reasons."""
        before = NUMBERED.findall(self.text, 0, order.mark)
        after = NUMBERED.findall(self.text, order.mark, self.text_end)
        if self.case.court == "SCC" or len(after) < 10 or not before or int(before[-1]) < 3:
            return False
        return int(after[0]) == int(before[-1]) + 1

    def _goes_on_with_a_quoted_one(self, order: OrderBlock, blocks: list[OrderBlock]) -> bool:
        """The decision quotes a whole order: "ORDER [1] The application is granted ... THIS COURT ORDERS that"."""
        if self.case.court != "FCA" or order.mark > self.text_end * 0.8:
            return False
        return any(
            before.end == order.mark
            and QUOTED_ORDER.search(self.text[max(0, before.mark - 160) : before.mark])
            for before in blocks
        )

    def _is_late(self, position: int) -> bool:
        return position > self.text_end * 0.3

    @property
    def last_order(self) -> OrderBlock | None:
        """The order at the end of the decision, if there is one."""
        return self.orders[0] if self.orders and self._is_late(self.orders[0].mark) else None

    def _rulings(self, order: OrderBlock) -> list[Ruling]:
        return find_rulings(self.text, order.body, order.end, self.lang)

    def _read_orders(self) -> None:
        """The last order that rules on the case, a motion or leave; else the last one that rules on anything."""
        weak = None
        for order in self.orders:
            rulings = self._rulings(order)
            passage = resolve(rulings, self.case)
            if not passage:
                self.side_order = self.side_order or side_ruling(rulings, self.case)
                continue
            passage.order = order
            if passage.level in FIRM_LEVELS:
                self.order = passage
                break
            weak = weak or passage
        self.order = self.order or weak
        if self.order and self.order.level != "bare":
            self._join_judgments()

    def _join_judgments(self) -> None:
        """Several judgments one after the other, one per file number: read them together."""
        last = self.order.order
        earlier: list[OrderBlock] = []
        i = self.orders.index(last)
        for order in self.orders[i + 1 : i + 8]:
            following = earlier[-1].mark if earlier else last.mark
            if (
                following - order.end > 260
                or order.mark < self.text_end * 0.3
                or not self._has_file_number(order)
            ):
                break
            earlier.append(order)
        if earlier and self._has_file_number(last):
            rulings = [r for order in (*reversed(earlier), last) for r in self._rulings(order)]
            passage = resolve(rulings, self.case)
            if passage:
                passage.order = OrderBlock(earlier[-1].mark, earlier[-1].body, last.end)
                self.order = passage

    def _has_file_number(self, order: OrderBlock) -> bool:
        return bool(FILE_NUMBER.search(self.text[order.mark : order.body]))

    # --- the reasons ---

    def _read_reasons(self) -> None:
        text, case, lang = self.text, self.case, self.lang
        order_ends_reasons = self.order and self._is_late(self.order.order.mark)
        end = self.order.order.mark if order_ends_reasons else end_of_reasons(text, self.text_end)
        closing = conclusion(text, end, case, lang)
        if not order_ends_reasons and (closing is None or closing.from_end > 2500):
            for signature in earlier_signatures(text, end):
                nearer = conclusion(text, signature, case, lang, reach=3000)
                if nearer and nearer.from_end < 1800:
                    closing, end = nearer, signature
                    break
        announced = opening(text, end, case, lang)
        self.reasons_end = end
        if (
            closing
            and announced
            and case.court == "FCA"
            and closing.level == "motion"
            and announced.level == "main"
        ):
            if len(closing.pairs) == 1 and A_REQUEST.search(closing.words):
                closing = None  # "I would nonetheless grant the relief it seeks": the case was decided before
        if self.order is None:
            # an order that only sets costs or a timetable: older rulings far back in the reasons are not its ruling
            only_does = None
            if self.last_order and not self.side_order and lang == "en":
                only_does = what_the_order_does(text, self.last_order.body, self.last_order.end)
            if closing and only_does == "costs" and RULED_EARLIER.search(closing.words):
                closing = None  # only the costs of a case decided before
            if closing and closing.from_end > (1500 if only_does else 3500):
                if not (announced and announced.result == closing.result):
                    closing = None
            if announced and only_does and closing is None and not announced.announced:
                announced = None
        self.closing, self.announced = closing, announced

    # --- the passage to rely on ---

    def _choose(self) -> tuple[Passage | None, str]:
        chosen, source = self.order, "order"
        if self.closing and (not chosen or chosen.level == "bare"):
            chosen, source = self.closing, "conclusion"
            if (not chosen.plain or chosen.from_end > 2500) and self._order_on_a_side_request():
                self.closing = None
                return self.side_order, "side"
            last = self._last_side_ruling() if not chosen.plain and self.case.court == "FCA" else None
            if last:
                self.closing = None
                return last, "side"
        if not chosen and self.announced:
            chosen, source = self.announced, "opening"
        if chosen is None or chosen.level == "bare":
            special = self._special_in_orders()
            if chosen is None and self.side_order and (not special or special.matter == "order"):
                chosen, source = self.side_order, "side"
            if chosen is None and special:
                chosen, source = special, "special"
        # "I have decided to grant the stay" in the opening, and the order itself stays the removal
        stay_announced = (
            source == "opening" and chosen and re.search(r"(?i)\bstay\b|\bsursis\b", chosen.words)
        )
        if (
            chosen is None
            or stay_announced
            or chosen.level in ("leave", "decision", "bare", "special", "side")
        ):
            stay = self._stay()
            if stay:
                chosen, source = stay, "special"
        if chosen is None:
            end = self.reasons_end
            last_words = own_rulings(self.text, max(0, end - 1800), end, self.lang)
            chosen, source = side_ruling(last_words, self.case), "side"
        if chosen is None:
            chosen, source = (
                closing_far_from_end(self.text, self.reasons_end, self.case, self.lang),
                "conclusion",
            )
            self.closing = chosen or self.closing
        return chosen, source

    def _order_on_a_side_request(self) -> bool:
        """The order itself rules, but only on a side request ("the application for an extension of time is dismissed")."""
        side = self.side_order
        return bool(
            side and side.level == "side" and side.matter not in ("costs", "cross", "cert") and side.result
        )

    def _last_side_ruling(self) -> Passage | None:
        """The reasons end with a ruling on a side request, long after the sentence taken for the ruling."""
        end = self.reasons_end
        side = side_ruling(own_rulings(self.text, max(0, end - 700), end, self.lang), self.case)
        if (
            not side
            or side.level != "side"
            or side.matter in ("costs", "cross")
            or self.closing.level != "main"
        ):
            return None
        ruled = re.search(r"\b(?:I|we|is|are|will|should|must)\b", side.words)
        return side if ruled and side.start > self.closing.last_end + 400 else None

    def _special_in_orders(self) -> Passage | None:
        end = self.reasons_end
        zones = [(max(o.mark, o.body - 45), o.end) for o in self.orders[:3] if self._is_late(o.mark)]
        for start, stop in zones or [(max(0, end - 2500), end)]:
            found = special_orders(self.text, start, stop, self.lang)
            if found:
                found.sort(key=lambda passage: passage.matter == "order")
                return replace(found[0], in_order=self.last_order is not None)
        return None

    def _stay(self) -> Passage | None:
        end = self.reasons_end
        zones = [(o.body, o.end) for o in self.orders[:3]] or [(max(0, end - 1800), end)]
        for start, stop in zones:
            for passage in special_orders(self.text, start, stop, self.lang):
                if passage.matter == "stay":
                    return replace(passage, in_order=bool(self.orders))
        return None

    def _special_order(
        self, chosen: Passage, source: str, places: dict[str, Place]
    ) -> tuple[Passage | None, dict[str, Place]]:
        """The order itself stays, declares or awards something: that is the result, not a sentence of the reasons."""
        if not self.orders:
            return None, places
        from_reasons = source == "conclusion" and self.order is None
        motion_refused = (
            chosen is self.order and chosen.level == "motion" and (chosen.result == "D" or chosen.split)
        )
        if not from_reasons and not motion_refused:
            return None, places
        special = special_orders(self.text, self.orders[0].body, self.orders[0].end, self.lang)
        if from_reasons:
            for passage in special:
                if passage.matter == "stay":
                    self.closing = None
                    return replace(passage, in_order=True), places
        if self.last_order and (motion_refused or not chosen.plain):
            for passage in special:
                if passage.matter in ("award", "declared", "contempt", "notcontempt", "certified"):
                    return replace(passage, in_order=True), {}
        return None, places

    def _read_without_ruling(self) -> Reading:
        """No ruling words: a soft sign, or what the order does instead."""
        end = self.reasons_end
        order = self.last_order
        zone = (order.body, order.end) if order else (max(0, end - 1300), end)
        does = what_the_order_does(self.text, *zone)
        if self.lang == "en":
            soft = None if self.orders and does else soft_result(self.text, max(0, end - 2500), end)
            settled = self._settlement_at_end() if soft or self.case.court == "FC" else None
            if settled:
                return settled
            if soft:
                return self._reading(soft, "soft", self._places())
        if (
            not does
            and self.lang == "en"
            and MONEY_FOR_COSTS.search(self.text, max(0, end - 600), max(end, self.text_end))
        ):
            does = "costs"
        kind = f"other_{does}" if does else "none"
        return Reading(None, kind, text_end=self.text_end, reasons_end=end, order_count=len(self.orders))

    # --- a settlement approved by the court ---

    def _settlement_in_order(self) -> Reading | None:
        """The motion for approval succeeds, and any dismissal that follows is only its effect."""
        for order in self.orders[:4]:
            match = SETTLEMENT[self.lang].search(self.text, order.body, order.end)
            if match and self._is_late(order.mark):
                self.reasons_end = order.mark
                return self._settlement(match, "order")
        return None

    def _secrecy_in_order(self) -> Reading | None:
        """The Attorney General asks that information stay secret (section 38 of the Canada Evidence Act)."""
        for order in self.orders[:1] if self.lang == "en" and self.case.court == "FC" else ():
            words = self.text[order.body : order.end]
            match = SECRECY.search(words)
            if match and self._is_late(order.mark) and not SECRECY_ASKED.search(words):
                kept = "D" if re.search(r"(?i)\bnot\s+confirmed\b", match.group(0)) else "A"
                result = "M" if kept == "A" and SOME_DISCLOSED.search(words) else kept
                start, end = order.body + match.start(), order.body + match.end()
                self.reasons_end = order.mark
                return Reading(
                    result=result,
                    kind="main",
                    matter="secrecy",
                    source="order",
                    places={
                        "order": Place("main", result, result, None, True, True, (result,), True, start, end)
                    },
                    words=squeeze(match.group(0))[:220],
                    start=start,
                    end=end,
                    in_order=True,
                    text_end=self.text_end,
                    reasons_end=self.reasons_end,
                )
        return None

    def _settlement_at_end(self) -> Reading | None:
        start = max(0, self.reasons_end - 3500)
        match = SETTLEMENT[self.lang].search(self.text, start, self.text_end)
        return self._settlement(match, "conclusion") if match else None

    def _settlement(self, match: re.Match[str], source: str) -> Reading:
        in_order = source == "order"
        place = Place("motion", "A", None, "A", False, not in_order, ("A",), True, match.start(), match.end())
        return Reading(
            result="A",
            kind="motion",
            matter="settlement",
            source=source,
            places={source: place},
            words=squeeze(match.group(0))[:220],
            start=match.start(),
            end=match.end(),
            in_order=in_order,
            text_end=self.text_end,
            reasons_end=self.reasons_end,
            order_count=len(self.orders),
        )

    # --- the result ---

    def _places(self) -> dict[str, Place]:
        found = {"order": self.order, "conclusion": self.closing, "opening": self.announced}
        return {name: self._place(name, passage) for name, passage in found.items() if passage}

    def _reading(self, chosen: Passage, source: str, places: dict[str, Place]) -> Reading:
        on = {"main": "main", "decision": "main", "motion": "motion"}.get(chosen.level)
        others = [p for p in (self.order, self.closing, self.announced) if p and p is not chosen]
        disputed = (
            bool(on)
            and chosen.result != "M"
            and any(self._answer_on(passage, on) not in (None, chosen.result) for passage in others)
        )
        return Reading(
            result=chosen.result,
            kind=chosen.level,
            matter=chosen.matter,
            source=source,
            places=places,
            disputed=disputed,
            split=chosen.split,
            words=chosen.words,
            start=chosen.start,
            end=chosen.end,
            pairs=chosen.pairs,
            in_order=chosen.in_order,
            told_late=chosen.told_late,
            text_end=self.text_end,
            reasons_end=self.reasons_end,
            order_count=len(self.orders),
        )

    def _place(self, name: str, passage: Passage) -> Place:
        if name == "conclusion":
            near_end = passage.from_end is not None and passage.from_end < 1500
            firm = near_end and not passage.told_late and passage.level in ("main", "motion", "decision")
        else:
            firm = name == "opening" and passage.announced
        return Place(
            level=passage.level,
            result=passage.result,
            on_case=self._answer_on(passage, "main"),
            on_motion=self._answer_on(passage, "motion"),
            split=passage.split,
            firm=firm,
            results=tuple(
                r for matter, r in passage.pairs if matter in (*CASE_MATTERS, "motion") and r in ANSWERS
            ),
            plain=passage.plain,
            start=passage.start,
            end=passage.end,
            last_end=passage.last_end or passage.end,
        )

    def _answer_on(self, passage: Passage, family: str) -> str | None:
        """What this passage says on the case ("main") or on a motion ("motion")."""
        on_case = family == "main"
        if passage.ends_case:
            return passage.result if on_case else None
        if on_case and passage.level == "main":
            if passage.result == "M" and passage.matter in ("jr", "app"):
                if any(result in ("SA", "RB") for _, result in passage.pairs):
                    return "M"  # one part dismissed, another set aside
            if self.case.proceeding == "jr":
                return passage.result  # an application to the Court of Appeal: its own result
        if on_case and passage.matter == "appeal":
            return passage.result  # an appeal: its own result, not what happens to the case below
        matters = CASE_MATTERS if on_case else ("motion",)
        results = {result for matter, result in passage.pairs if matter in matters and result in ANSWERS}
        if not results and on_case:
            results = {REVIEW_RESULT[result] for _, result in passage.pairs if result in REVIEW_RESULT}
        if not results:
            return None
        return results.pop() if len(results) == 1 else "M"
