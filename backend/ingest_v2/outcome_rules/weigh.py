"""Weigh every place that states the ruling, in both languages, and say how sure the answer is."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace

from .adjust import adjust
from .case_or_motion import case_or_motion
from .decided_by_the_order import named_by_the_order
from .each_side_wins import each_side_wins
from .model import Answer, Place, Reading, Vote, is_sure, stands_out
from .point_by_point import point_by_point
from .settled_by_the_order import settled_by_the_order
from .side_matters import a_side_matter
from .some_defendants import others_remain

WEIGHT = {"order": 3, "conclusion": 2, "opening": 2}
FIRM_LEVELS = ("main", "motion", "leave", "decision")
# orders that are a result of their own, as soon as they stand in the order block
FIRM_ORDERS = ("stay", "award", "declared", "notcontempt", "contempt", "certified")
SIGN_KIND = {"case": "main", "motion": "motion", "stay": "special"}
# requests along the way: more time, an amendment, documents, an adjournment ...
STEP = re.compile(
    r"(?i)\b(?:leave|extension|adjourn\w*|confidential\w*|interven\w+|amend\w*|affidavits?|"
    r"examin\w+|cross-examin\w+|disclos\w+|produc\w+|documents?|directions?|autorisation|"
    r"prorogation|prolongation|d[ée]lai|ajourn\w+|confidenti\w+|modifi\w+|intervenir|"
    r"interrogatoires?|contre-interrog\w+|production|directives?)\b"
)
ALONG_THE_WAY = re.compile(r"(?i)\b(?:motions?|requests?|leave|interven\w+|extension)\b")
PART_STRUCK = re.compile(r"(?i)\bstruck\b|\bradi[ée]e?s?\b")  # paragraphs or passages of a pleading
COURT_RULES_FIRST = re.compile(
    r"(?i)\b(?:I|we)\s+(?:(?:would|will|shall|must|hereby|therefore|thus|accordingly|also|"
    r"propose\s+to)\s*,?\s*)+(?:allow|dismiss|grant|deny|refuse|"
    r"reject)\s+(?:\w+\s+in\s+part\s+)?(?:the|this|these|both|\w+\.?(?:\s+\w+)?['\u2019]s?)\b|"
    r"\b(?:je|nous)\s+(?:rejetter|accueiller|fer|propos)\w+|\bj['\u2019]\s*accueiller\w+"
)


TAKEN_OFF_THE_FILE = re.compile(
    r"(?i)\bremoved\s+from\s+the\s+(?:court\s+)?file\b|\bmotions?\s+to\s+(?:dismiss|strike|quash)\b"
)
# what the order does that only a judgment on the case can do, even when it is given on a motion
SETTLES_THE_CASE = (
    "infringed",
    "money to pay",
    "judgment for the plaintiff",
    "relief due",
    "citizenship by fraud",
)


def weigh(english: Reading | None, french: Reading | None, court: str) -> Answer:
    answer = adjust(_weigh(english, french), english, court)
    if answer.level == "none" and english and english.closing:
        result, kind = english.closing
        return Answer(result, kind, "likely", "one plain sentence at the end")
    if answer.level == "none" and english and english.unstated:
        return _a_last_look(_unstated(answer, english), english, court)
    if english:
        answer = case_or_motion(answer, english, french, court)
    if answer.kind == "main" and answer.result == "A":
        if any(r and r.kind == "special" and r.matter == "contempt" and r.result for r in (english, french)):
            # one language only says "the application is granted"
            answer = replace(
                answer, kind="special", matter="contempt", ruled=answer.ruled or (answer.kind, answer.result)
            )
    if answer.kind in ("special", "side", "soft") and not answer.matter:
        ruled = [r for r in (english, french) if r and r.result and r.kind == answer.kind]
        matters = [r.matter for r in ruled]
        # one language only shows an order, the other says what it is: a stay, a declaration
        answer.matter = next(
            (m for m in matters if m not in ("order", "contempt")), matters[0] if matters else None
        )
    return _a_last_look(answer, english, court)


def _a_last_look(answer: Answer, english: Reading | None, court: str) -> Answer:
    """The points of the order against the answer."""
    if court == "FC":
        answer = settled_by_the_order(answer, english)
    answer = point_by_point(answer, english, court)
    if court != "FC":
        return answer
    answer = each_side_wins(answer, english)
    answer = a_side_matter(named_by_the_order(answer, english), english)
    return others_remain(answer, english)


def _unstated(answer: Answer, english: Reading) -> Answer:
    """No ruling word: what the court orders, or finds, gives the result away."""
    sign = english.unstated
    level, why = ("certain", "what the court orders") if sign.sure else ("likely", "what the court finds")
    kind = SIGN_KIND[sign.kind]
    ends_it = sign.name in SETTLES_THE_CASE or sign.result == "D" and TAKEN_OFF_THE_FILE.search(sign.words)
    if kind == "main" and english.on_motion and not ends_it:
        kind = "motion"
    return Answer(sign.result, kind, level, why, answer.votes, matter=sign.kind)


def _without_bare_order(reading: Reading | None) -> Reading | None:
    """An order that says what must be done, not who won, is no ruling."""
    if reading and reading.kind == "special" and reading.matter == "order":
        return replace(reading, result=None, kind="other_order", places={})
    return reading


def _no_ruling(kind: str, votes: list[Vote] | None = None) -> Answer:
    return Answer(None, kind, "none", "no ruling", votes or [])


def _weigh(english: Reading | None, french: Reading | None) -> Answer:
    english, french = _without_bare_order(english), _without_bare_order(french)
    en = english if english and english.result else None
    fr = french if french and french.result else None
    if not en and not fr:
        return _no_ruling((english or french).kind)
    if en and fr and fr.kind == "main" and fr.matter == "app" and _same_sentence(en, fr):
        # French has one word, "demande", for an application and for a motion
        if en.kind == "motion" and en.result == fr.result and is_sure(fr, "main") | is_sure(en, "motion"):
            return Answer(en.result, "motion", "certain", "plain ruling, same answer in both")
        if en.kind == "motion":
            french = fr = None
        elif en.kind == "side" and en.result == fr.result and ALONG_THE_WAY.search(en.words):
            if STEP.search(en.words):
                return _step(en.result)
            return Answer(en.result, "motion", "certain", "plain ruling, same answer in both")
    if (
        en
        and fr
        and en.kind == "main"
        and en.matter == "app"
        and fr.kind == "motion"
        and en.result == fr.result
    ):
        if is_sure(fr, "motion") and not is_sure(en, "main"):
            english = en = None  # "his application should fail": the French text calls it a motion
    family = {"main": "main", "decision": "main", "motion": "motion"}.get((en or fr).kind)
    if family == "motion" and en and fr and fr.kind == "main":
        case_stated = any(p.level == "main" and stands_out(name, p) for name, p in fr.places.items())
        plain_motion = english.on_motion or is_sure(en, "motion") and not is_sure(fr, "main")
        if plain_motion:
            french = fr = None  # the French reading picked up a passing sentence
        elif case_stated and en.source != "order":
            # the French text states the ruling on the case itself, the English reader only found a motion
            family, en, english = "main", None, replace(english, result=None)
    if family is None:
        return _weigh_other(en, fr)
    votes = _votes(english, "en", family) + _votes(french, "fr", family)
    if votes and not en and english and english.kind not in ("no_text", "english_text"):
        return _only_french(english, french, votes)
    if not votes:
        return Answer((en or fr).result, (en or fr).kind, "doubt", "no votes")
    return _Scale(english, french, en, fr, family, votes).answer()


def _same_sentence(english: Reading, french: Reading) -> bool:
    """Both texts rule in the paragraph with the same number, or at about the same distance from the end."""
    numbers = [re.match(r"\W*(\d+)\]", reading.words) for reading in (english, french)]
    if all(numbers):
        return numbers[0].group(1) == numbers[1].group(1)
    if None in (english.end, french.end, english.reasons_end, french.reasons_end):
        return False
    return abs((english.reasons_end - english.end) - (french.reasons_end - french.end)) < 500


def _votes(reading: Reading | None, language: str, family: str) -> list[Vote]:
    votes = []
    for name, place in (reading.places if reading else {}).items():
        result = place.on_case if family == "main" else place.on_motion
        if result:
            weight = WEIGHT[name] - (1 if place.level in ("decision", "bare") else 0)
            votes.append(Vote(language, name, result, weight))
    return votes


def _weigh_other(en: Reading | None, fr: Reading | None) -> Answer:
    """No ruling on the case or on a motion: a request along the way, a stay, a declaration ..."""
    readings = [reading for reading in (en, fr) if reading]
    side = [reading for reading in readings if reading.kind == "side"]
    if en and en.kind == "special" and en.in_order and en.matter in FIRM_ORDERS and side == [fr]:
        return Answer(en.result, "special", "certain", "the order itself")
    if len(side) == 1 and side[0].matter == "costs":
        others = [r for r in readings if r is not side[0]]
        if all(r.kind == "special" and r.matter in ("declared", "award") for r in others):
            return _no_ruling("other_costs")
    if side and len(side) == len(readings):
        if all(r.matter == "costs" for r in side):
            return _no_ruling("other_costs")
        if any(STEP.search(r.words) for r in side):
            results = {r.result for r in side if r.matter != "costs"}
            return _step(results.pop() if len(results) == 1 else "M")
    same = len(readings) == 2 and en.result == fr.result
    if same:
        for reading in readings:
            if reading.kind in ("main", "motion") and is_sure(reading, reading.kind):
                why = "plain ruling, same answer in both"
                return Answer(reading.result, reading.kind, "certain", why)
    if len(side) == 1 and len(readings) == 2:
        other = fr if side[0] is en else en
        a_step = side[0].matter == "ext" or (
            side[0].matter != "costs" and (STEP.search(side[0].words) or PART_STRUCK.search(side[0].words))
        )
        if a_step and not is_sure(other, "main") and not is_sure(other, "motion"):
            return _step(side[0].result)
    if same:
        if en.kind == "soft":
            certain = False
        elif en.kind == "bare":
            certain = any(place.plain for reading in readings for place in reading.places.values())
        elif en.kind == "special":
            certain = en.in_order or en.matter in FIRM_ORDERS
        else:
            certain = True
        return Answer(en.result, en.kind, "certain" if certain else "likely", "both languages")
    if len(readings) == 2 and fr.kind in FIRM_LEVELS:
        if en.kind == "special" and en.matter in ("contempt", "notcontempt"):
            return Answer(en.result, "special", "certain", "the finding on contempt", matter=en.matter)
        if en.kind == "special" and en.in_order and en.matter in ("stay", "declared"):
            if not is_sure(fr, "main") and not is_sure(fr, "motion"):
                return Answer(en.result, "special", "certain", "the order itself")
        return Answer(fr.result, fr.kind, "doubt", "french ruling, english " + en.kind)
    first = readings[0]
    if first.kind == "special":
        if first.in_order and first.matter in FIRM_ORDERS:
            return Answer(first.result, "special", "certain", "the order itself")
        if (
            first.matter == "stay"
            and first.reasons_end
            and first.start
            and first.reasons_end - first.start < 1500
        ):
            return Answer(first.result, "special", "certain", "the stay itself, at the end")
    return Answer(first.result, first.kind, "doubt", f"only {first.kind} {'en' if en else 'fr'}")


def _step(result: str) -> Answer:
    return Answer(result, "step", "step", "a step in the case")


def _only_french(english: Reading, french: Reading, votes: list[Vote]) -> Answer:
    """The French text rules and the English one was read as no ruling."""
    places = {vote.place: french.places[vote.place] for vote in votes if vote.language == "fr"}
    if english.kind.startswith("other_") and "order" not in french.places:
        if not any(place.plain or place.firm for place in french.places.values()):
            return _no_ruling(english.kind, votes)
    if len(votes) == 1:
        backed = any(place.firm or name == "order" and not place.split for name, place in places.items())
    else:
        backed = len({vote.result for vote in votes}) == 1
    plain = any(
        place.plain and place.level in ("main", "motion") and stands_out(name, place)
        for name, place in places.items()
    )
    if backed and plain:
        return Answer(french.result, french.kind, "certain", "plain ruling in the french text", votes)
    level = "likely" if backed else "doubt"
    return Answer(french.result, french.kind, level, "only the french text rules", votes)


class _Scale:
    """Weighs the votes on the case, or on the motion, and says why the heavier side wins."""

    def __init__(
        self,
        english: Reading | None,
        french: Reading | None,
        en: Reading | None,
        fr: Reading | None,
        family: str,
        votes: list[Vote],
    ):
        self.readings = {"en": english, "fr": french}
        self.base = en or fr  # the reading that rules, English first
        self.fr, self.family, self.votes = fr, family, votes
        totals: Counter[str] = Counter()
        for vote in votes:
            totals[vote.result] += vote.weight
        self.results = set(totals)
        self.top = totals.most_common(1)[0][0]
        self.orders = {vote.language: vote.result for vote in votes if vote.place == "order"}
        self.original = self._original_language()
        # closing sentences plain enough to stand against an order
        self.closings = {
            language: place
            for language in ("en", "fr")
            if (place := self._place(language, "conclusion")) and place.firm and place.level == family
        }

    def answer(self) -> Answer:
        for rule in (
            self._one_result,
            self._two_rulings,
            self._orders_agree,
            self._said_in_part,
            self._mixed_closing,
            self._orders_differ,
            self._all_but_one,
            self._one_order,
            self._closing_words,
        ):
            answer = rule()
            if answer:
                return answer
        return self._out(self.base.result, "doubt", "split")

    def _original_language(self) -> str | None:
        """The language the judge wrote in, when only the other text says that it is a translation."""
        translated = {
            language for language, reading in self.readings.items() if reading and reading.translated
        }
        if translated == {"fr"}:
            return "en"
        return "fr" if translated == {"en"} else None

    def _place(self, language: str, name: str) -> Place | None:
        reading = self.readings[language]
        return reading.places.get(name) if reading else None

    def _backing(self, result: str) -> int:
        """How many places outside the orders say so."""
        return sum(1 for vote in self.votes if vote.result == result and vote.place != "order")

    def _out(self, result: str, level: str, why: str) -> Answer:
        if self.base.result == result:
            kind = self.base.kind
        elif self.fr and self.fr.result == result:
            kind = self.fr.kind
        else:
            kind = "main" if self.family == "main" else self.base.kind
        return Answer(result, kind, level, why, self.votes)

    def _one_result(self) -> Answer | None:
        """Every place says the same."""
        if len(self.results) > 1:
            return None
        first = self.votes[0]
        place = self._place(first.language, first.place)
        if len(self.votes) >= 2 or self.orders and (not self.base.split or "M" in place.results):
            return self._out(self.top, "certain", "agree")
        if first.place == "opening":
            if place.firm:
                return self._out(self.top, "certain", "the opening announces it")
            return self._out(self.top, "doubt", "only the opening says it")
        if self.closings and (not place.split or "M" in place.results):
            return self._out(self.top, "certain", "clear conclusion")
        if place.firm and place.level == "decision":
            return self._out(self.top, "certain", "clear conclusion on the decision under review")
        if place.plain and place.level == self.family:
            own_ruling = not self.base.told_late and COURT_RULES_FIRST.search(self.base.words)
            if place.level == "main" and (not self.base.told_late or self.base.matter in ("jr", "appeal")):
                own_ruling = True
            if place.firm and not place.split or len(set(place.results)) == 1 and own_ruling:
                return self._out(self.top, "certain", "plain ruling sentence")
        if place.firm and self.top == "M" and {"A", "D"} <= set(place.results):
            return self._out("M", "certain", "two rulings")
        return self._out(self.top, "likely", "agree")

    def _two_rulings(self) -> Answer | None:
        """One text names two rulings (one refused, one allowed), the reading of the other found only one of them."""
        if self.orders or self.results not in ({"M", "D"}, {"M", "A"}):
            return None
        two = [
            language
            for language in ("en", "fr")
            if (place := self._place(language, "conclusion"))
            and place.result == "M"
            and place.level == self.family
            and place.plain
            and len(set(place.results)) > 1
        ]
        if not two:
            return None
        if self.original and self.original not in two:
            named = set(self._place(two[0], "conclusion").results)
            if any(not set(place.results) <= named for place in self.readings[self.original].places.values()):
                return None
        return self._out("M", "certain", "two rulings")

    def _orders_agree(self) -> Answer | None:
        if len(self.orders) == 2 and self.orders["en"] == self.orders["fr"]:
            return self._out(self.orders["en"], "certain", "both orders agree")
        return None

    def _said_in_part(self) -> Answer | None:
        """One text says "in part" in so many words, the reading of the other lost it."""
        if self.orders and "M" not in self.orders.values() or self.results not in ({"M", "A"}, {"M", "D"}):
            return None
        saying = [
            language
            for language in ("en", "fr")
            if any(
                place.result == "M" and set(place.results) == {"M"} and place.level == self.family
                for name in ("order", "conclusion")
                if (place := self._place(language, name))
            )
        ]
        if saying and (self.original is None or self.original in saying):
            return self._out("M", "certain", "said to be in part")
        return None

    def _mixed_closing(self) -> Answer | None:
        closings = self.closings.values()
        if any("M" in place.results for place in closings) and {place.result for place in closings} == {"M"}:
            if "D" not in self.orders.values():
                return self._out("M", "certain", "mixed disposition")
        return None

    def _orders_differ(self) -> Answer | None:
        if len(self.orders) < 2:
            return None
        if not self.original:
            for language, other in (("en", "fr"), ("fr", "en")):
                if self._backing(self.orders[language]) and not self._backing(self.orders[other]):
                    return self._out(self.orders[language], "likely", "order backed by the reasons")
            return self._out(self.orders["en"], "doubt", "split")
        own = self.orders[self.original]
        other = self.orders["fr" if self.original == "en" else "en"]
        own_order = self._place(self.original, "order")
        backing, against = self._backing(own), self._backing(other)
        if against > backing + 1 or against > backing == 0 and not own_order.plain:
            level = "certain" if against >= 3 and not backing else "likely"
            return self._out(other, level, "the other order and the reasons")
        closing = self._place(self.original, "conclusion")
        in_other = self._place("fr" if self.original == "en" else "en", "conclusion")
        settled = own_order.plain and in_other and in_other.result == own
        if other == "M" and own != "M" and closing and {own, closing.result} == {"A", "D"} and not settled:
            return self._out("M", "certain", "two rulings, read whole in the other language")
        level = "certain" if backing or not own_order.split else "likely"
        return self._out(own, level, "order in the original language")

    def _all_but_one(self) -> Answer | None:
        """One of the agreeing places is plain and at the end; the odd one is a slip of reading or translation."""
        if len(self.votes) < 3 or self.top == "M" or sum(vote.result != self.top for vote in self.votes) != 1:
            return None
        if self.orders and self.top not in self.orders.values():
            return None
        readings = self.readings.values()
        if any(is_sure(reading, self.family) and reading.result == self.top for reading in readings):
            return self._out(self.top, "certain", "all but one place")
        return None

    def _one_order(self) -> Answer | None:
        if not self.orders:
            return None
        ((language, result),) = self.orders.items()
        if any(place.result != result for place in self.closings.values()):
            return self._out(result, "doubt", "split")
        level = "likely" if self._place(language, "order").split else "certain"
        return self._out(result, level, "order, nothing plain against it")

    def _closing_words(self) -> Answer | None:
        """No order block: the closing words decide."""
        results = {place.result for place in self.closings.values()}
        if len(results) == 1:
            result = results.pop()
            against = [vote for vote in self.votes if vote.result != result]
            weak = all(self._is_weak(vote) for vote in against)
            certain = all(vote.place == "opening" for vote in against) or result == self.top and weak
            return self._out(result, "certain" if certain else "likely", "closing words")
        if self.original in self.closings:
            closing = self.closings[self.original]
            announced = self._place(self.original, "opening")
            certain = (
                is_sure(self.readings[self.original], self.family)
                and closing.plain
                and len(set(closing.results)) == 1
                and (not announced or announced.result == closing.result)
            )
            level = "certain" if certain else "likely"
            return self._out(closing.result, level, "closing words in the original language")
        return None

    def _is_weak(self, vote: Vote) -> bool:
        """A vote on the decision under review only, and not in plain closing words."""
        place = self._place(vote.language, vote.place)
        return place.level in ("decision", "bare") and not (place.firm and place.plain)
