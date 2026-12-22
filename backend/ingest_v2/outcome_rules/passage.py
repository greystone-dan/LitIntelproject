"""One answer from the rulings of one passage (an order, the conclusion of the reasons, the opening summary)."""

from __future__ import annotations

import re
from collections.abc import Sequence

from .model import ANSWERS, CASE_MATTERS, Case, Passage
from .rulings import Ruling

# what happens to the decision under review, read as a result for the case
REVIEW_RESULT = {"SA": "A", "RB": "A", "AF": "D"}
APPEAL_WORD = re.compile(r"(?i)appeal|appel|pourvoi")
PROTHONOTARY = re.compile(r"(?i)prothonotary|protonotaire|associate\s+judge|juge\s+adjoint")
APPEAL_FILE_NUMBER = re.compile(r"\bA[-\u2010\u2011\u2013]\s?\d+[-\u2010\u2011\u2013]\d\d")
# the court gives the judgment that the first court should have given: that part is about the case below
JUDGMENT_IT_SHOULD_HAVE_GIVEN = re.compile(
    r"(?i)\b(?:deciding|as)\s+(?:as\s+)?(?:the|it|he|she)\b[^.;,]{0,60}\b(?:should|"
    r"ought\s+to)\s+have\b|\b(?:jugements?|ordonnances?|"
    r"d[\u00e9e]cisions?)\s+qu\w*\b[^.;,]{0,60}\b(?:devait|devrait|aurait\s+d[\u00fbu])\b|"
    r"\b(?:jugements?|ordonnances?|"
    r"d[\u00e9e]cisions?)\s+qu\w*\b[^.;,]{0,60}\baurai\w+\s+d[\u00fbu]\b|\b(?:decisions?|"
    r"judge?ments?|orders?)\s+(?:that\s+|which\s+)?(?:the\s+)?[^.;,]{0,60}\b(?:should|"
    r"ought\s+to)\s+have\b|\b(?:giv|pronounc|render|mak|enter|substitut|issu)(?:ing|es|e|"
    r")\s+(?:(?:the|such|an?)\s+)?(?:judge?ment|order|decision)s?\b[^.;]{0,90}\b(?:should|ought|"
    r"could)\b|\bon\s+the\s+(?:basis|footing|understanding)\s+that\b|\bwith\s+(?:a\s+|"
    r"the\s+)?(?:directions?|instructions?)\s+(?:that|to)\b|\b(?:rendant|pronon[çc]ant|rendrais|"
    r"prononcerais)\b[^.;]{0,25}\b(?:jugement|ordonnance|d[ée]cision)\b[^.;]{0,90}\b(?:aurait|"
    r"aurai|d[ûu])\b|\b(?:afin|pour)\s+qu[e'\u2019][^.;]{0,80}\b(?:ordonnance|jugement)\b|\b(?:to|"
    r"for\s+(?:it|him|her|them)\s+to)\s+(?:issue|enter|make|render)\s+(?:an?|the)\s+(?:order|"
    r"judge?ment)\b|\bfor\s+(?:an?\s+|the\s+issuance\s+of\s+an?\s+)(?:order|judge?ment)\b|"
    r"\ben\s+(?:partant|tenant|pr[ée]sumant)\s+(?:du\s+principe|pour\s+acquis|"
    r"compte\s+(?:du\s+fait\s+)?)[^.;]{0,20}\bqu|\bavec\s+(?:la\s+)?(?:directive|instruction)s?\b"
)
APPEAL_BELOW = re.compile(
    r"(?i)\bappels?\b[^.;]{0,60}\b(?:juge\s+de\s+la\s+citoyennet\w*|"
    r"d[\u00e9e]cision\s+(?:du\s+ministre|de\s+la\s+commission|rendue\s+par\s+la\s+CCI))\b|"
    r"\bappeals?\s+(?:from|against|of)\s+(?:the\s+|a\s+)?(?:\w+\s+){0,2}(?:citizenship\s+judge|"
    r"minister|board|commission|registrar|officer|tribunal|umpire|director|adjudicator)\b|"
    r"\bappeals?\s+(?:brought\s+|made\s+|filed\s+)?(?:from|against|of|in\s+respect\s+of|"
    r"with\s+respect\s+to)\s+(?:the\s+|his\s+|her\s+|its\s+|"
    r"their\s+)?(?:\w+\s+){0,3}(?:re)?(?:assessments?|determinations?)\b|\b(?:taxpayer|"
    r"claimant)['\u2019]?s?['\u2019]?\s+appeals?|\bappeals?\s+(?:to|before|"
    r"in)\s+the\s+(?:tax\s+court|board|federal\s+court)|\bappels?\b[^.;]{0,40}\b(?:cotisations?|"
    r"cour\s+(?:canadienne\s+de\s+l['\u2019]imp[ôo]t|f[ée]d[ée]rale))|\bappels?\s+(?:du|"
    r"de\s+la)\s+contribuable"
)
ASKS_TO_END_CASE = re.compile(
    r"(?i)\bmotions?\s+to\s+(?:dismiss|quash)(?=\s*(?:$|[,;.)]|(?:is|should|will|must|shall|be|therefore)\b))|"
    r"\b(?:motions?|applications?|requests?)\b[^.;]{0,90}\b(?:to|for\s+an\s+order|"
    r"seeking)\s+(?:summarily\s+)?(?:dismiss|quash|strik|terminat)\w*(?:\s+out)?\s+(?:(?:the|this|"
    r"these|that|his|her|its|their|both)\s+)?(?:[\w.'\u2019-]+\s+){0,3}?(?:appeals?|applications?|"
    r"actions?|proceedings?)\b|\brequ[êe]tes?\b[^.;]{0,90}\b(?:en\s+(?:rejet|annulation|cassation|"
    r"radiation)\s+(?:de\s+l['\u2019]|de\s+la|de|d['\u2019]|du|des)|(?:visant|tendant|"
    r"en\s+vue)\s+(?:(?:[àa]|de)\s+(?:faire\s+)?(?:rejeter|annuler|casser|radier)|au\s+rejet|"
    r"(?:[àa]\s+l['\u2019])?\s*(?:rejet|annulation)\s+(?:de\s+l['\u2019]|du|des)))\s*(?:(?:le|la|"
    r"les|l['\u2019]|ces?|cet|cette|son|sa|ses|"
    r"leurs?)\s*)?(?:pr[ée]sent\w*\s+)?(?:avis\s+(?:de\s+|d['\u2019]))?(?:appels?(?!\s+incident)|"
    r"demandes?|actions?|instances?)\b"
)
STRIKES_WHOLE_CLAIM = re.compile(
    r"(?i)\bstrik\w+(?:\s+out)?\s+(?:the\s+|this\s+|his\s+|her\s+|"
    r"their\s+)?(?:(?:plaintiffs?['\u2019]?s?['\u2019]?|amended|fresh|"
    r"entire)\s+){0,3}(?:statement\s+of\s+claim|claim|"
    r"action)\b(?=.*\bwithout\s+leave\s+to\s+amend\b)|"
    r"\border\b[^;]{0,60}\bgranting\b[^;]{0,160}\band\s+dismissing\s+(?:the|this|his|her|their)\s+(?:[\w'\u2019]+\s+)?action\b|"
    r"\bradi\w+\s+(?:de\s+)?(?:la\s+)?(?:d[ée]claration|action)\b(?=.*\bsans\s+(?:autorisation|"
    r"possibilit[ée])\s+de\s+(?:la\s+)?modifi)"
)
SUMMING_UP = re.compile(
    r"(?i)\b(?:for\s+(?:all\s+)?(?:of\s+)?(?:these|those|the\s+(?:foregoing|above|preceding|"
    r"following|reasons)|the\s+above[\w-]*)(?:\s+\w+)?\s*(?:reasons|(?:that|which)\s+follow|"
    r"set\s+out|given|stated)|therefore|accordingly|consequently|thus|in\s+(?:the\s+result|"
    r"conclusion|summary)|as\s+a\s+result|it\s+follows|pour\s+(?:tous\s+)?ces\s+(?:motifs|"
    r"raisons)|pour\s+(?:tous\s+)?les\s+(?:motifs|raisons)|par\s+cons[ée]quent|"
    r"en\s+cons[ée]quence|donc|en\s+conclusion|ainsi|il\s+s['\u2019]ensuit)\b"
)
COURT_RULES = re.compile(
    r"(?i)(?:^|[,;:\]]\s*|\band\s+|\bet\s+)(?:\w+ly,?\s+|so\s+|donc\s+)?(?:I|we|je|nous|"
    r"j['\u2019])\s*(?:(?:would|will|shall|must|hereby|therefore|thus|accordingly|also|am|dois|"
    r"vais|suis\s+d['\u2019]avis\s+d[e'\u2019]|propose\s+(?:to|d[e'\u2019]))\s*)*$"
)
MATTER_FIRST = re.compile(
    r"(?i)^\W*(?:\[?\d+\]?\W*)?(?:the|this|these|both|la|le|les|cette|ces|"
    r"l['\u2019])\s*(?:pr[ée]sente\s+|[\w'\u2019-]+\s+){0,5}(?:applications?|motions?|appeals?|"
    r"actions?|judicial\s+review|claims?|demandes?|requ[êe]tes?|appels?)\b[^.;]{0,140}?\b(?:is|"
    r"are|will\s+be|shall\s+be|must\s+be|est|sont|sera|seront|doit\s+[êe]tre)\s+(?:\w+ly\s+|"
    r"therefore\s+|hereby\s+|donc\s+)*$"
)


# an order made earlier by this court, or a sum for costs: setting it aside is not a win on the case
EARLIER_ORDER = re.compile(
    r"(?i)\b(?:interim|interlocutory|consent|stay|sursis|injunctions?|provisoires?|interlocutoires?|costs|d[\u00e9e]pens|"
    r"justice|judge|juge|prothonotary|protonotaire)\b"
)
OF_A_BOARD = re.compile(
    r"(?i)\b(?:decision|d[\u00e9e]cision|board|tribunal|commission|officer|agent|minister|"
    r"ministre|panel|jeopardy)\b"
)
REST_STRUCK = re.compile(
    r"(?i)\b(?:rest|remainder|balance)\s+of\s+the\b[^.;]*\baction\b[^.;]*\bstruck\b|"
    r"\b(?:reste|solde)\s+de\s+l['\u2019]action\b[^.;]*\bradi[\u00e9e]"
)
LIMITED = re.compile(
    r"(?i)\b(?:with\s+(?:respect|regard)|in\s+(?:relation|respect|regard)|as\s+(?:against|regards|(?:it|they)\s+relates?)|"
    r"in\s?sofar|subject\s+to|except\w*|relating|concerning|en\s+ce\s+qui|relativement|concernant|[\u00e0a]\s+l['\u2019](?:[\u00e9e]gard|exception)|"
    r"dans\s+la\s+mesure|sous\s+r[\u00e9e]serve|quant)\b"
)
AN_APPLICATION_UNDER_A_RULE = re.compile(
    r"(?i)\b(?:respondents?|defendants?)['\u2019]?s?\s+application\s+under\s+rule\b|"
    r"\bdemande\s+(?:de\s+la\s+d[\u00e9e]fenderesse|du\s+d[\u00e9e]fendeur|des\s+d[\u00e9e]fendeurs)[^.;]{0,30}\b(?:article|r[\u00e8e]gle)\b"
)
VACATION_BELOW = re.compile(r"(?i)\bminister['\u2019]?s?\s+(?:vacation|cessation)\s+application\b")
STAY_LIFTED = re.compile(r"(?i)\b(?:vacat|lift|set)\w*\s+(?:aside\s+)?the\s+(?:interim\s+)?stay\b")
OTHER_SIDE_FAILS = re.compile(
    r"(?i)\b(?:that|those)\s+of\s+the\s+(?:respondents?|defendants?)\b|"
    r"\bcelles?\s+(?:de\s+la|du|des)\s+(?:d[\u00e9e]fende\w+|intim\w+)\b|\binterventions?\b"
)


def without_side_rulings(rulings: Sequence[Ruling], case: Case) -> list[Ruling]:
    """Leave out what is decided along with the case in the Federal Court but is not the case itself."""
    on_review = [r for r in rulings if r.matter in ("jr", "app", "action") and r.result in ANSWERS]
    if case.court != "FC" or len(on_review) < 1:
        return list(rulings)
    return [r for r in rulings if not _is_decided_along(r, on_review)]


def _is_decided_along(ruling: Ruling, on_review: list[Ruling]) -> bool:
    others = [r for r in on_review if r is not ruling]
    if not others:
        return False
    if ruling.matter == "appeal":  # "The appeal of Prothonotary X's order is dismissed"
        return bool(PROTHONOTARY.search(ruling.clause))
    if ruling.result == "D" and VACATION_BELOW.search(ruling.before):
        return any(r.result == "A" for r in others)
    if ruling.result == "A" and any(r.result == "D" for r in others):
        if AN_APPLICATION_UNDER_A_RULE.search(ruling.before):
            return True
        # leave is granted, the review itself is dismissed
        return bool(re.search(r"(?i)\bfor\s+leave\s+for\s+judicial\s+review\b", ruling.before))
    if ruling.result == "D" and any(
        r.clause_start == ruling.clause_start and r.result == "A" for r in others
    ):
        # "the plaintiffs' claim will succeed and that of the defendant will fail"
        return bool(OTHER_SIDE_FAILS.search(ruling.before[-90:]) or re.match(r"(?i)annul", ruling.verb))
    return False


def _another_part_succeeds(dismissed: list[Ruling], used: list[Ruling]) -> bool:
    """The application is dismissed, but a decision, or a part of one, is set aside or sent back."""
    for ruling in used:
        if ruling.matter not in ("decision", "matter", "foreign", "action"):
            continue
        if ruling.result == "SA" and (
            not EARLIER_ORDER.search(ruling.before) or OF_A_BOARD.search(ruling.before)
        ):
            return True
        if ruling.result == "RB" and (
            ruling.matter == "foreign" or any(LIMITED.search(d.clause) for d in dismissed)
        ):
            return True
    return False


def without_case_below(rulings: Sequence[Ruling], case: Case) -> list[Ruling]:
    """Leave out what happens to the case below once this court has ruled on its own proceeding."""
    kept: list[Ruling] = []
    for ruling in rulings:
        if not _is_case_below(ruling, kept, case):
            kept.append(ruling)
    return kept


def _is_case_below(ruling: Ruling, kept: list[Ruling], case: Case) -> bool:
    before = ruling.before
    if any(q.result in ("SA", "RB") or q.matter in CASE_MATTERS and q.result in ("A", "M") for q in kept):
        # the decision under review is set aside: the complaint it decided is dismissed, or the proceedings
        # against the applicant are quashed
        if ruling.matter == "app" and re.match(r"(?i)complaint|grievance|plainte|grief", ruling.words):
            return True
        if (
            case.court == "FC"
            and ruling.result == "D"
            and re.match(r"(?i)proceedings?$|instances?$|poursuites?$", ruling.words)
        ):
            if re.search(r"(?i)\b(?:against|contre|disciplin\w+)\b", before):
                return True
        if ruling.result == "AF" and ruling.matter == "none" and re.match(r"(?i)maint", ruling.verb):
            return True
    if JUDGMENT_IT_SHOULD_HAVE_GIVEN.search(before):
        if any(q.matter in CASE_MATTERS or q.result in ("SA", "RB") for q in kept):
            return True
    if case.court == "FC" or ruling.matter not in CASE_MATTERS or ruling.result not in ANSWERS:
        return False
    if case.proceeding == "appeal" and ruling.matter == "app" and _is_party_request(ruling):
        return True
    same_clause = [q for q in kept if q.clause_start == ruling.clause_start]
    names_file = APPEAL_FILE_NUMBER.search(ruling.clause)
    won = [q for q in same_clause if q.matter in CASE_MATTERS and q.result in ("A", "M")]
    if won and not names_file:
        # "the appeal is allowed, the judgment set aside and the application dismissed"
        reviewed = ("decision", "matter", "none", "foreign")
        if any(q.result == "SA" and q.matter in reviewed and q.start > won[0].start for q in same_clause):
            return True
    if ruling.matter != "appeal":
        return False
    won_appeals = [q for q in kept if q.matter == "appeal" and q.result in ("A", "M")]
    if ruling.result == "D" and not names_file:
        # "... I would set aside the judgment and dismiss the appeals (to the Tax Court)"
        sets_aside = any(q.result == "SA" and q.matter in ("decision", "none", "matter") for q in same_clause)
        if sets_aside and any(q.clause_start != ruling.clause_start for q in won_appeals):
            return True
    place = ruling.start - ruling.clause_start
    around = ruling.clause[max(0, place - 140) : ruling.end - ruling.clause_start + 90]
    return bool(won_appeals and APPEAL_BELOW.search(around))


def _is_party_request(ruling: Ruling) -> bool:
    """In an appeal: a request about costs, or one party's own request."""
    if re.search(r"(?i)\b(?:costs|d[\u00e9e]pens)\b", ruling.clause) and not re.search(
        r"(?i)\bwith(?:out)?\s+costs|\b(?:avec|sans)\s+d[\u00e9e]pens", ruling.clause
    ):
        return True
    return bool(
        re.search(r"(?i)\b(?:sa|ses|leurs?|his|her|its|their)\s+$", ruling.before)
        and re.match(r"(?i)demande", ruling.words)
    )


def is_plain(ruling: Ruling) -> bool:
    """A plain ruling: "for these reasons ...", "I would dismiss ...", or "The application is dismissed"."""
    return bool(
        SUMMING_UP.search(ruling.before)
        or COURT_RULES.search(ruling.before)
        or MATTER_FIRST.search(ruling.before)
        or SUMMING_UP.search(ruling.after)
    )


def resolve(rulings: Sequence[Ruling], case: Case) -> Passage | None:
    """One answer from the rulings of one passage, or None if it rules on nothing."""
    rulings = without_side_rulings(without_case_below(rulings, case), case)
    if any(r.matter in CASE_MATTERS and r.result in ANSWERS or r.result in ("SA", "RB") for r in rulings):
        rulings = [r for r in rulings if r.words != "not struck"]
    used = [
        r
        for r in rulings
        if r.matter in (*CASE_MATTERS, "motion", "leaveapp", "decision", "matter", "none")
        or (r.matter == "foreign" and r.result in ("SA", "RB"))
    ]
    on_case = [r for r in used if r.matter in CASE_MATTERS and r.result in ANSWERS]
    if on_case:
        return _resolve_case(rulings, used, on_case, case)
    motions = [r for r in used if r.matter == "motion" and r.result in ANSWERS]
    if motions:
        return _resolve_motion(rulings, used, motions, case)
    for level, matter, chosen in (
        ("leave", "leave", [r for r in used if r.matter == "leaveapp" and r.result in ANSWERS]),
        ("decision", "decision", [r for r in used if _is_on_decision(r)]),
        (
            "bare",
            "none",
            [r for r in used if r.matter in ("none", "decision", "matter") and r.result in ANSWERS],
        ),
    ):
        if chosen:
            result, split = _joint_result(chosen)
            return _passage(rulings, chosen, result, level, matter, split=split)
    return None


def _is_on_decision(ruling: Ruling) -> bool:
    """The decision under review is set aside, sent back or upheld."""
    if ruling.matter in ("decision", "matter", "none", "foreign"):
        return ruling.result in REVIEW_RESULT
    return ruling.matter in CASE_MATTERS and ruling.result == "RB"


def _joint_result(chosen: list[Ruling]) -> tuple[str, bool]:
    """The common result, or "in part" when they differ."""
    results = {REVIEW_RESULT.get(r.result, r.result) for r in chosen}
    return (results.pop(), False) if len(results) == 1 else ("M", True)


def _passage(
    rulings: Sequence[Ruling],
    chosen: list[Ruling],
    result: str,
    level: str,
    matter: str,
    split: bool = False,
    ends_case: bool = False,
) -> Passage:
    said = [r for r in chosen if REVIEW_RESULT.get(r.result, r.result) == result and is_plain(r)]
    lead = said[0] if said else chosen[0]  # the words shown to the reader
    return Passage(
        result=result,
        level=level,
        matter=matter,
        start=lead.start,
        end=lead.end,
        words=lead.clause.strip()[:220],
        pairs=[(r.matter, r.result) for r in rulings],
        split=split,
        plain=all(is_plain(r) for r in chosen),
        ends_case=ends_case,
        last_end=chosen[-1].end,
    )


def _resolve_case(
    rulings: Sequence[Ruling], used: list[Ruling], on_case: list[Ruling], case: Case
) -> Passage:
    """The passage rules on the case itself."""
    if case.court == "FC":
        matter = on_case[0].matter
    else:
        order = (
            ("jr", "app", "appeal", "action")
            if case.proceeding == "jr"
            else ("appeal", "jr", "app", "action")
        )
        matter = min((r.matter for r in on_case), key=order.index)
    if case.court == "FCA" and case.proceeding == "appeal" and matter != "appeal":
        below = [
            r for r in used if r.result == "SA" and r.matter == "decision" and r.start < on_case[0].start
        ]
        if below:
            # the judgment below is set aside and the case then decided anew: the appeal succeeds
            return _passage(rulings, below, "A", "main", "appeal")
    kinds = ("jr", "app") if matter in ("jr", "app") else (matter,)
    chosen = [r for r in on_case if r.matter in kinds]
    result, split = _joint_result(chosen)
    if split and {r.result for r in chosen} == {"D", "M"}:
        rest = [r for r in chosen if r.result == "M"]
        if all(REST_STRUCK.search(r.clause) for r in rest):
            result, split = "D", False  # some claims are struck, and so is the rest of the action
    if matter == "appeal" and result != "M":
        # an appeal and a cross-appeal: each side winning something is a mixed result
        if any(
            r.matter == "cross" and r.result in ("A", "M", "SA") and APPEAL_WORD.search(r.words)
            for r in rulings
        ):
            result = "M"
    if result == "D" and matter in ("jr", "app"):
        # one part dismissed, another part set aside and sent back
        if case.court != "FC":
            reviewed = ("decision", "matter", "foreign", "action")
            if any(
                r.result in ("SA", "RB") and r.matter in reviewed and not STAY_LIFTED.search(r.clause)
                for r in used
            ):
                result, split = "M", True
        elif _another_part_succeeds(chosen, used):
            result, split = "M", True
    if (
        case.court == "FC"
        and matter == "app"
        and result == "A"
        and not any(r.result in ("SA", "RB") for r in used)
    ):
        # the application for summary judgment is allowed and the action dismissed in the same breath
        actions = [r for r in on_case if r.matter == "action"]
        if any(
            r.result == "D" and r.start > chosen[0].start and re.search(r"(?i)summary|sommaire", r.clause)
            for r in actions
        ):
            return _passage(rulings, actions, "D", "main", "action", ends_case=True)
    return _passage(rulings, chosen, result, "main", matter, split=split)


def _resolve_motion(
    rulings: Sequence[Ruling], used: list[Ruling], motions: list[Ruling], case: Case
) -> Passage:
    """The passage rules on a motion, which may itself decide the case."""
    whole_case = "app" if case.court == "FC" else "appeal"
    for motion in motions:
        # one of the motions asked for the case to be dismissed or quashed, and it is granted: the case is over
        if motion.result == "A" and ASKS_TO_END_CASE.search(_own_words(motion, rulings)):
            return _passage(rulings, [motion], "D", "main", whole_case, ends_case=True)
    requests = [
        r
        for r in rulings
        if r.matter in ("side", "ext", "cross", "leaveapp") and r.is_request and r.result in ANSWERS
    ]
    chosen = sorted(motions + requests, key=lambda r: r.start)
    result, split = _joint_result(chosen)
    level = matter = "motion"
    sets_aside = [r for r in used if r.result == "SA" and r.matter in ("decision", "none")]
    if any(PROTHONOTARY.search(r.clause) for r in sets_aside):
        result = "A"  # setting that order aside is the result, whatever happens to the motion below
    if result == "A" and case.court == "FC" and any(STRIKES_WHOLE_CLAIM.search(r.clause) for r in chosen):
        # the claim is struck with no permission to amend it: the action is over
        result, level, matter = "D", "main", "action"
    elif case.court == "FCA" and case.proceeding == "appeal" and sets_aside:
        # the order below is set aside and the motion below is then decided: the appeal succeeds
        result, level, matter = "A", "main", "appeal"
    elif result == "A" and all(ASKS_TO_END_CASE.search(r.clause) for r in chosen):
        result, level, matter = "D", "main", whole_case
    elif all(re.match(r"(?i)relief|remed", r.words) for r in chosen):
        # "the relief sought is granted: the decision is set aside"
        if any(r.result in ("SA", "RB") and r.matter in ("decision", "none", "foreign") for r in used):
            result, level, matter = "A", "decision", "decision"
    return _passage(
        rulings,
        chosen,
        result,
        level,
        matter,
        split=split and result == "M",
        ends_case=level == "main" and any(r.matter == "motion" for r in chosen),
    )


def _own_words(ruling: Ruling, rulings: Sequence[Ruling]) -> str:
    """The part of the clause that belongs to this ruling: from the ruling before it to the one after it."""
    same = [q for q in rulings if q.clause_start == ruling.clause_start]
    start = max((q.end for q in same if q.end <= ruling.start), default=ruling.clause_start)
    end = min((q.start for q in same if q.start > ruling.end), default=ruling.end + 160)
    return ruling.clause[start - ruling.clause_start : end - ruling.clause_start]
