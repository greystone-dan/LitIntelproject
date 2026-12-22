"""Orders that state a result without the words "granted" or "dismissed": a stay, a payment, a declaration ..."""

from __future__ import annotations

import re
from typing import NamedTuple

from .model import Passage

# (name, result, pattern)
_SPECIAL_EN = [
    (
        "stay",
        "A",
        r"\b(?:there\s+(?:will|shall)\s+be|(?:I|we)\s+(?:will|would|shall)\s+(?:make|issue|"
        r"grant))\s+an\s+(?:\w+\s+)?order\s+(?:staying|suspending)\b|\border\s+(?:is\s+made|"
        r"(?:will|shall)\s+(?:issue|go|be\s+(?:made|issued))|issues)\s+(?:staying|suspending)\b|"
        r"\b(?:removals?|deportations?|deported|expulsion|orders?|decisions?|execution|"
        r"enforcement|release|departure|judgments?|permit|direction|proceedings?|claims?|actions?|"
        r"applications?|appeals?|hearing)\b(?:[^.;\n]|\.(?=\w)){0,260}?\b(?:is|are|be|shall\s+be|"
        r"will\s+be)\s+(?:hereby\s+|therefore\s+|accordingly\s+|temporarily\s+)*(?:stayed|"
        r"suspended)\b|\b(?:removal|deportation|expulsion|departure)\b[^.;\n]{0,120}\b(?:is|be|shall\s+be|will\s+be)\s+deferred\b|\bcourt\s+orders\s+(?:that\s+)?a\s+stay\s+of\b|"
        r"\bstay\s+(?:of\s+[^.;\n]{0,80}\s+)?(?:is|shall|will)\s+(?:hereby\s+)?(?:issue[ds]?|"
        r"be\s+issued|ordered|in\s+effect|entered|continued?)\b|\b(?:shall|will|"
        r"must)\s+not\s+(?:be\s+)?(?:remove[d]?|deport(?:ed)?)\b",
    ),
    (
        "award",
        "A",
        r"\b(?:plaintiffs?|applicants?)\b[^.;\n]{0,60}\b(?:is|are)\s+(?:therefore\s+|"
        r"accordingly\s+)?entitled\s+to\s+(?:summary\s+|default\s+)?judge?ment\b|"
        r"\bshall\s+(?:forthwith\s+)?pay\s+to\s+the\s+(?:plaintiffs?|"
        r"applicants?)\b(?:(?!\bcosts?\b)[^.;\n]){0,200}\bdamages\b|\b(?:is|"
        r"are)\s+(?:jointly\s+and\s+severally\s+)?liable\s+(?:for\s+damages\s+to|"
        r"to\s+(?:the\s+)?(?:plaintiffs?|applicants?))\b|\bpayment\s+by\s+the\s+(?:defendants?|"
        r"respondents?)\s+to\s+the\s+(?:plaintiffs?|applicants?)\s+of\b|\bjudge?ment\s+(?:is\s+|"
        r"shall\s+be\s+|be\s+|will\s+be\s+|issues?\s+)?(?:hereby\s+)?(?:(?:entered|given|granted|"
        r"rendered|ordered|issued)\s+)?(?:for|in\s+favou?r\s+of|to)\s+the\s+(?:plaintiffs?|"
        r"applicants?|crown|minister|queen)|\b(?:defendants?|"
        r"respondents?)\b(?:[^.;\n]|\b(?:Inc|Ltd|Corp|Co|Mr|Ms)\.){0,140}\b(?:shall|must|is\s+(?:to|ordered\s+to|liable\s+to)|"
        r"are\s+(?:to|ordered\s+to|liable\s+to)|will)\s+(?:hereby\s+)?(?:(?:jointly|severally|and|"
        r"solidarily|forthwith)\s+)*pay\b(?:(?!\bcosts?\b)[^.;\n]){0,140}?(?:\$|\bdamages|"
        r"\b(?:sum|amount)\s+of(?!\s+costs))|\bdefendants?\b[^.;\n]{0,90}\b(?:is|"
        r"are)\s+(?:jointly\s+|hereby\s+)*(?:liable|condemned)\b|\b(?:plaintiffs?|applicants?|"
        r"m[rs]s?\.\s+\w+)\b[^.;\n]{0,60}\b(?:is|are|shall\s+be|shall\s+have|"
        r"shall\s+recover)\s+(?:hereby\s+)?(?:awarded(?!\s+no\b)|entitled\s+to|"
        r"judgment)\b(?![^.;\n]{0,60}\bcosts?\b)[^.;\n]{0,140}(?:\$|damages|compensation|sum|"
        r"profits|judgment)",
    ),
    (
        "order",
        "A",
        r"\b(?:mandamus|prohibition|certiorari|injunction|declaration|"
        r"order)\b[^.;\n]{0,120}\b(?:shall|will|is|be|hereby|should)\s+(?:hereby\s+|therefore\s+|"
        r"accordingly\s+)*(?:be\s+)?(?:issue[ds]?|made|ordered|granted)\b|\b(?:is|are|be|"
        r"shall\s+be)\s+(?:hereby\s+|permanently\s+|perpetually\s+)*(?:enjoined|restrained|"
        r"prohibited)\b|\b(?:minister|respondents?|registrar|commissioner|"
        r"department)\b[^.;\n]{0,160}\b(?:shall|is\s+(?:hereby\s+)?(?:ordered|directed|required|"
        r"to)|must)\s+(?:be\s+required\s+to\s+)?(?:render|make|process|issue|determine|decide|"
        r"reconsider|release|disclose|furnish|vary|add|provide|complete|consider|finali[sz]e|"
        r"remove|deliver|register|expunge|amend|correct|refund|reassess)\b",
    ),
    (
        "declared",
        "A",
        r"\bof\s+no\s+force\s+(?:and|or|nor)\s+(?:no\s+)?effect\b|"
        r"\b(?:it\s+is\s+(?:hereby\s+)?declared|court\s+(?:hereby\s+)?declares|(?:is|"
        r"are)\s+(?:hereby\s+)?declared|I\s+(?:hereby\s+|therefore\s+)?declare|there\s+(?:is|"
        r"will\s+be|shall\s+be)\s+a\s+declaration|DECLARES)\b|\b(?:is|are|be|shall\s+be|"
        r"should\s+be)\s+(?:hereby\s+)?(?:expunged|(?:struck|removed)\s+from\s+the\s+"
        r"(?:canadian\s+)?(?:trade-?\s?marks?\s+)?register)\b",
    ),
    (
        "certified",
        "A",
        r"\b(?:proceedings?|actions?|applications?|class)\b[^.;\n]{0,80}\b(?:is|are|be|"
        r"shall\s+be)\s+(?:hereby\s+|conditionally\s+)*certified\s+as\s+a\b",
    ),
    (
        "notcontempt",
        "D",
        r"\bnot\s+(?:\w+\s+)?(?:guilty\s+of|in|committed)\s+contempt\b|"
        r"\bfind(?:ing)?\s+of\s+(?:no|not)\s+(?:guilt|contempt)\b|"
        r"\bfail(?:s|ed)?\s+to\s+(?:prove|establish|show|demonstrate)\b[^.;\n]{0,120}\bcontempt\b|"
        r"\bshown\s+cause\s+why\s+(?:he|she|it|they)\s+should\s+not\s+be\s+(?:held|found)\s+in\s+contempt\b",
    ),
    (
        "contempt",
        "A",
        r"(?<!not\s)\bguilty\s+of\s+contempt\b|(?<!not\s)\bin\s+contempt\s+of\b|\b(?:shall|"
        r"to)\s+be\s+(?:imprisoned|committed)\b|(?<!the\sperson\s)\bpay\s+(?:to\s+[^.;\n]{0,60}\s)?an?\s+(?:\w+\s+)?fine\b|\b(?:be|is|are)\s+sentenced\s+to\b",
    ),
    (
        "nointerv",
        "D",
        r"\b(?:no\s+(?:reason|basis|grounds?|justification)\s+(?:to|for)\s+(?:set\s+aside|"
        r"allow\s+the|interfere|intervene|intervening|interfering|intervention|setting\s+aside)|"
        r"intervention\s+(?:of\s+(?:this|the)\s+court\s+)?is\s+not\s+(?:warranted|justified|"
        r"required)|(?:should|will|must|can)\s*not\s+(?:interfere|intervene)|(?:court|"
        r"I)\s+declines?\s+to\s+(?:interfere|intervene)|not\s+be\s+(?:interfered|disturbed))\b",
    ),
]
_SPECIAL_FR = [
    (
        "stay",
        "A",
        r"\b(?:mesures?\s+(?:de\s+renvoi|d['\u2019]expulsion|d['\u2019]interdiction)|renvoi|"
        r"expulsion|ordonnances?|d[ée]cisions?|instances?|proc[ée]dures?|actions?|"
        r"ex[ée]cution)\b[^.;\n]{0,200}\b(?:est|sont|soit|soient|sera|seront)\s+(?:\w+ment\s+|"
        r"donc\s+|par\s+les\s+pr[ée]sentes\s+)*(?:suspendue?s?|sursise?s?|diff[ée]r[ée]e?s?)\b|"
        r"\bil\s+(?:est|sera|soit)\s+(?:donc\s+)?sursis\b|\b(?:ordonner?|ordonnons|"
        r"prononce)\s+(?:le|un|la)\s+(?:sursis|suspension)\b|\bsursis\b[^.;\n]{0,120}\b(?:est|"
        r"soit|sera)\s+(?:\w+\s+)?(?:ordonn|octroy|prononc)\w*|\b(?:suspend|"
        r"sursoit)\b[^.;\n]{0,60}\b(?:renvoi|mesure|expulsion|ex[ée]cution|action|instance)\b",
    ),
    (
        "award",
        "A",
        r"\bjugement\s+(?:(?:est|sera|soit)\s+)?(?:rendu|accord[ée]|prononc[ée]|"
        r"inscrit)?\s*(?:en\s+faveur\s+d[eu]s?|pour)\s+(?:la\s+|les\s+|l['\u2019]\s*)?(?:demand|"
        r"requ[ée]r|ministre|couronne)|\b(?:d[ée]fend\w+|"
        r"intim[ée]e?s?)\b[^.;\n]{0,140}\b(?:(?:est|sont|soit|"
        r"soient)\s+(?:\w+\s+){0,3}(?:condamn[ée]e?s?|tenue?s?)|doit|doivent|devra|"
        r"devront)\s+(?:solidairement\s+)?(?:[àa]\s+|de\s+)?(?:payer|"
        r"verser)\b(?:(?!\bd[ée]pens\b)[^.;\n]){0,140}(?:\$|\bdommages)",
    ),
    (
        "order",
        "A",
        r"\b(?:mandamus|injonction|bref)\b[^.;\n]{0,120}\b(?:est|soit|"
        r"sera)\s+(?:\w+\s+)?(?:d[ée]livr|d[ée]cern|rendu|prononc|accord|ordonn)\w*|"
        r"\bil\s+est\s+interdit\b|\b(?:est|sont|soit|"
        r"soient)\s+(?:par\s+les\s+pr[ée]sentes\s+)?(?:enjoint|interdit)\w*\b|\b(?:ministre|"
        r"d[ée]fend\w+|registraire|commissaire|intim[ée]e?s?)\b[^.;\n]{0,160}\b(?:doit|devra|"
        r"doivent|devront|est\s+(?:tenu|enjoint)\w*\s+(?:de|d['\u2019]))\s*(?:rendre|traiter|"
        r"d[ée]livrer|statuer|r[ée]examiner|divulguer|communiquer|modifier|ajouter|fournir|"
        r"remettre|radier|corriger|rembourser|produire)\b",
    ),
    (
        "declared",
        "A",
        r"\b(?:cour|tribunal)\s+d[ée]clare\b|"
        r"\bil\s+est\s+(?:par\s+les\s+pr[ée]sentes\s+)?d[ée]clar[ée]\b|"
        r"\bjugement\s+d[ée]claratoire\b[^.;\n]{0,60}\b(?:rendu|accord|prononc)\w*|"
        r"\best\s+(?:inop[ée]rant|invalid)\w*|\bradi[ée]e?s?\s+du\s+registre\b|"
        r"^\W*(?:\d+\W+)?d[ée]clare\b",
    ),
    (
        "certified",
        "A",
        r"\bautoris[ée]e?s?\s+(?:comme|en\s+tant\s+que|"
        r"[àa]\s+titre\s+d[e'\u2019])\s*(?:un\s+)?recours\s+collectif",
    ),
    (
        "notcontempt",
        "D",
        r"\b(?:pas|non)\s+coupable\w*\s+d['\u2019]outrage|\bn['\u2019]a\s+pas\s+commis\s+d['\u2019]outrage|"
        r"\bn['\u2019](?:a|ont)\s+pas\s+(?:r[\u00e9e]ussi\s+[\u00e0a]\s+)?(?:prouv|[\u00e9e]tabli|d[\u00e9e]montr)[^.;\n]{0,120}\boutrage",
    ),
    (
        "contempt",
        "A",
        r"\bcoupables?\s+d['\u2019]\s*outrage|\bcommis\s+(?:un\s+)?(?:d['\u2019]\s*)?outrage|"
        r"\bincarc[ée]r[ée]|\bcondamn[ée]e?s?\s+[àa]\s+(?:payer\s+)?une\s+(?:amende|peine)|\bpa(?:yer|ie|iera)\s+une\s+amende",
    ),
    (
        "nointerv",
        "D",
        r"\bn['\u2019](?:est|y\s+a)\s+(?:pas|aucun\w*)\s+(?:justifi\w+|"
        r"lieu\s+(?:d['\u2019]intervenir|que\s+la\s+cour\s+intervienne)|"
        r"motif\s+d['\u2019]intervenir)|\baucun(?:e)?\s+(?:motif|raison)\s+(?:d['\u2019]|"
        r"pour\s+)interven\w+|\bintervention\b[^.;\n]{0,40}\bn['\u2019]est\s+pas\s+(?:justifi|"
        r"requise|n[ée]cessaire)\w*",
    ),
]
# softer signs in the reasons, used only when nothing else is found
_SOFT_EN = [
    (
        "setaside",
        "A",
        r"(?<!\bno\s)\b(?:sufficient|enough|warrants?|warranted|justif\w+|grounds?|reasons?|"
        r"obliged|compelled|appropriate|necessary|led|have)\b[^.;\n]{0,50}\b(?:to|"
        r"for)\s+(?:set(?:ting)?\s+aside|quash(?:ing)?|remit(?:ting)?|refer(?:ring)?\s+back|"
        r"(?:grant|allow)(?:ing)?)\s+(?:the|this|her|his|their|that|these)\s+(?:decision|"
        r"application|matter|motion|appeal|order)",
    ),
    (
        "invalid",
        "A",
        r"\b(?:decision|order|direction|refusal)\s+(?:is|was)\s+(?:therefore\s+|"
        r"thus\s+)?(?:invalid|void|a\s+nullity|ultra\s+vires|unlawful)\b",
    ),
    (
        "balance_a",
        "A",
        r"\bbalance\s+of\s+(?:in)?convenience\b[^.;\n]{0,80}\b(?:favou?rs?|lies\s+(?:with|"
        r"in\s+favou?r\s+of)|tips?\s+in\s+favou?r\s+of|"
        r"is\s+in\s+favou?r\s+of)\s+(?:of\s+)?the\s+(?:applicants?|moving)",
    ),
    (
        "balance_d",
        "D",
        r"\bbalance\s+of\s+(?:in)?convenience\b[^.;\n]{0,80}\b(?:favou?rs?|lies\s+(?:with|"
        r"in\s+favou?r\s+of)|tips?\s+in\s+favou?r\s+of|"
        r"is\s+in\s+favou?r\s+of)\s+(?:of\s+)?the\s+(?:respondents?|minister|public)",
    ),
]


# words of the same sentence that take the sign away: "seeking an order finding ... in contempt", "the declaration is suspended"
NOT_SO = {
    "contempt": re.compile(
        r"(?i)\b(?:whether|why|if|may|could|should|would|power\s+to|allegat\w+|alleg\w+|seek\w*|sought|answer|proof|"
        r"si|pourquoi|peut|pourrait|devrait|all[\u00e9e]gu\w+|all[\u00e9e]gation\w*|sollicit\w+)\b"
    ),
    "declared": re.compile(
        r"(?i)\borders\s+and\s+declares\b"
    ),  # "orders and declares that:" is only a form of words
    "order": re.compile(
        r"(?i)\bany\s+(?:further\s+|other\s+|subsequent\s+)?orders?\b|\bmay\s+be\s+(?:made|"
        r"issued)\b|\bunless\s+it\s+is\b"
    ),
    "stay": re.compile(
        r"(?i)\b(?:unless|declarat\w+|invalidity|penalty|incarceration|imprisonment|"
        r"d[\u00e9e]clarat\w+|invalidit[\u00e9e]|peine)\b"
    ),
}


# money that is only the costs of the case: "shall pay $20,000 in respect of costs"
OTHER_MONEY = re.compile(
    r"(?i)\bplaintiffs?\b[^$]{0,60}\b(?:amount|sum)\s+of\s+\$\s?\d[\d,.]*\s+and\s+(?:an?|the)\b"
)
MONEY_FOR_COSTS = re.compile(
    r"(?i)\$\s?[\d.,\s]*\d[\s,]*(?:inclusive\s+)?(?:for|in|as|of|in\s+respect\s+of|on\s+account\s+of|including)\s+"
    r"(?:(?:its|his|her|their|the|all|legal|lump\s+sum|respect\s+of)\s+){0,3}(?:costs|fees|disbursements|expenses)\b|"
    r"\d\s?\$[\s,]*(?:au\s+titre|\u00e0\s+titre|pour|en)\s+(?:(?:de|des|les|ses|leurs)\s+){0,2}(?:d\u00e9pens|frais|d\u00e9bours)\b|"
    r"\b(?:costs|fees|d[\u00e9e]pens)\s+(?:of|(?:fixed|set|assessed)\s+at|in\s+the\s+(?:amount|sum)\s+of|"
    r"de|au\s+montant\s+de|fix[\u00e9e]s\s+[\u00e0a])\s+(?:\$\s?\d|\d[\d\s,.]*\$)|"
    r"\d\s?\$\s+incluant\s+les\s+d[\u00e9e]bours\w*|\bawarded\s+no\s+damages\b"
)


class Special(NamedTuple):
    name: str
    result: str
    pattern: re.Pattern[str]


SPECIAL = {
    "en": [Special(name, result, re.compile(pattern, re.I)) for name, result, pattern in _SPECIAL_EN],
    "fr": [Special(name, result, re.compile(pattern, re.I | re.M)) for name, result, pattern in _SPECIAL_FR],
}
SOFT = [Special(name, result, re.compile(pattern, re.I)) for name, result, pattern in _SOFT_EN]
# what an order does when it holds no ruling words
COSTS_TERMS = re.compile(
    r"(?i)\bcosts?\b[^.;\n]{0,160}(?:\$|\bfixed\b|\bset\s+at\b|\bpayable\b|\bawarded\b|"
    r"\bin\s+the\s+cause\b|\blump\b|\btax(?:ed|able)\b|\bassessed\b|\bentitled\b|\bfollow\b|"
    r"\bcolumn\b|\breserved\b)|\b(?:awarded|entitled\s+to|pay|fix|award|"
    r"recover)\b[^.;\n]{0,120}\bcosts\b|\bno\s+(?:order|award)?\s*(?:as\s+to\s+|of\s+|"
    r"for\s+)?costs\b|\bcondamn\w+\b[^.;\n]{0,160}\bd[ée]pens\b|"
    r"\bd[ée]pens\b[^.;\n]{0,160}(?:\$|\bfix\w+|\badjug\w+|\bpay\w+)"
)
RECUSAL = re.compile(r"(?i)\brecus(?:e[ds]?|al|ing)\b|\br[ée]cus(?:e[rz]?|ée?|ation)\b")
DIRECTIONS = re.compile(
    r"(?i)\b(?:shall|will|must|is\s+to|are\s+to|may)\s+(?:(?:be|have|also|then|each|jointly|"
    r"forthwith)\s+)*(?:serve|file[d]?|served|provide|produce[d]?|attend|answer(?:ed)?|re-?attend|"
    r"continue|proceed|heard|submit|deliver(?:ed)?|disclose[d]?|appear|set\s+down|fixed|"
    r"determined|scheduled|seized|confer|advise|inform|exchange|complete[d]?|specially\s+managed|"
    r"conducted|treated|held|kept|sealed|redacted|remain|extended|amend(?:ed)?|consolidated|"
    r"adjourned|postponed)\b|\btimetable\b|\bschedule\s+(?:is|shall|for)\b|\bdraft\s+(?:order|"
    r"judgment)\b|\badjourned\b|\bhearing\s+(?:shall|will|date)\b|\bdirections?\b|"
    r"\border\s+(?:will\s+|shall\s+)?(?:issue|go|follow)\w*\s+accordingly\b|\bconsolidated\b|"
    r"\bextended\b|\bremoved\s+from\b|\bamended\b|\bappeal\s+books?\b"
)
CERTIFIED_QUESTION = re.compile(
    r"(?i)\b(?:serious\s+)?questions?\b[^.;\n]{0,80}\b(?:certif\w+|general\s+importance)|"
    r"\bcertif\w+\b[^.;\n]{0,80}\bquestions?\b"
)
QUESTION_ANSWERED = re.compile(
    r"(?i)\banswers?\s*(?:to\s+[^.;\n]{0,60})?\s*(?::|is|are)\s*[\"\u201c]?(?:yes|no|"
    r"in\s+the\s+(?:affirmative|negative))|\bquestions?\b[^.;\n]{0,80}\b(?:is|are|"
    r"should\s+be)\s+answered\b|\bI\s+would\s+(?:therefore\s+)?answer\s+the\s+(?:reference\s+)?questions?\b"
)


def _passage(special: Special, match: re.Match[str], level: str) -> Passage:
    return Passage(
        result=special.result,
        level=level,
        matter=special.name,
        start=match.start(),
        end=match.end(),
        words=match.group(0)[:220],
        pairs=[(special.name, special.result)],
    )


FULL_STOP = re.compile(
    r"(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bDr)(?<!\bM)(?<!\bMme)\.|[;\n]"
)  # not that of "Mr. Lee"


def special_orders(text: str, start: int, end: int, lang: str = "en") -> list[Passage]:
    found = []
    for special in SPECIAL[lang]:
        not_so = NOT_SO.get(special.name)
        for match in special.pattern.finditer(text, start, end):
            before = max(
                0, start - 40
            )  # the order may begin in the middle of "THE COURT ORDERS AND DECLARES"
            sentence = max(
                (stop.end() for stop in FULL_STOP.finditer(text, before, match.start())), default=0
            )
            if not_so and not_so.search(text, max(sentence, before), match.end()):
                continue
            if special.name in ("award", "declared") and _is_for_costs(text, match.start(), end):
                continue
            found.append(_passage(special, match, "special"))
            break
    return found


def _is_for_costs(text: str, start: int, end: int) -> bool:
    """The money is only the costs of the case, or a fine for contempt."""
    sentence = re.split(r"[;\n]|\.\s", text[start : min(end, start + 500)], maxsplit=1)[0]
    if OTHER_MONEY.search(MONEY_FOR_COSTS.sub(" ", sentence)):
        return False  # "shall pay the plaintiff $10,000 and a lump sum of $3,500 for costs"
    return bool(
        MONEY_FOR_COSTS.search(sentence)
        or re.search(r"(?i)\b(?:pay\w*\b[^.;]{0,60}\bfine|amende)\b", sentence)
    )


def soft_result(text: str, start: int, end: int) -> Passage | None:
    """The last soft sign in text[start:end]."""
    best = None
    for special in SOFT:
        for match in special.pattern.finditer(text, start, end):
            if best is None or match.start() > best.start:
                best = _passage(special, match, "soft")
    return best


def what_the_order_does(text: str, start: int, end: int) -> str | None:
    """An order without a ruling: answers, costs, directions, question or order (anything else it asks for)."""
    order = text[start:end]
    if QUESTION_ANSWERED.search(order):
        return "answers"
    costs, directions = COSTS_TERMS.search(order), DIRECTIONS.search(order)
    if CERTIFIED_QUESTION.search(order) and not directions and not costs:
        return "question"
    if directions:
        return "directions"
    if RECUSAL.search(order):
        return "order"
    if costs:
        items = [item for item in re.split(r"\n+|;|\.\s", order) if len(item.strip()) > 25]
        only_costs = all(
            re.search(
                r"(?i)\bcosts?\b|\bdisbursements?\b|\binterest\b|\bpaid\b|\bpay\b|\$|\bcourt\b|\bfees\b|"
                r"\btariff\b|\bd[ée]pens\b|\bpayer\b",
                item,
            )
            for item in items
        )
        return "costs" if only_costs else "order"
    return None
