"""Rulings the judge states in the reasons: the conclusion at the end and the summary at the start."""

from __future__ import annotations

import re
from dataclasses import replace

from .model import ANSWERS, CASE_MATTERS, Case, Passage
from .passage import MATTER_FIRST, is_plain, resolve
from .rulings import ACTIVE_VERB_EN, FOR_THESE_REASONS, Ruling, find_rulings
from .zones import SIGNATURE

# --- the words that make a verb a ruling of this court ---
RULING_HELPER_EN = re.compile(
    r"(?i)\b(?:is|are|be|am|will|shall|must|should|would|hereby|I|we|court|panel|majority|gets?|"
    r"stands?)\b(?:[\s,]+(?:is|are|be|not|also|therefore|thus|accordingly|consequently|hereby|"
    r"hence|then|all|both|each|of\s+the\s+(?:opinion|view)\s+that|will|would|shall|must|should|"
    r"have|propose\s+to|respectfully|unanimously|summarily|now|only|rather|otherwise|nevertheless|"
    r"nonetheless|however|still|again|"
    r"in\s+the\s+result|in\s+consequence|as\s+a\s+result|for\s+\w+\s+reasons?|,|\(\w{1,3}\)|"
    r"\w+ly))*[\s,]*$"
)
PAST_HELPER_EN = re.compile(
    r"(?i)\b(?:was|were|been|had|has|have\s+(?:already\s+)?been|would\s+have|could\s+have|might|"
    r"may|could|cannot|if|whether)\b[^,;]{0,25}$"
)
RULING_HELPER_FR = re.compile(
    r"(?i)\b(?:est|sont|soit|soient|sera|seront|serait|seraient|doit|dois|devons|doivent|devrait|"
    r"devraient|devra|devront|vais|allons|je|j['\u2019]|nous|cour|formation|majorit[ée]|"
    r"d['\u2019]avis\s+(?:de|d['\u2019])|propose(?:rais|rions|ns)?|j['\u2019]ai|"
    r"y\s+a(?:urait)?\s+(?:donc\s+)?lieu|convient|oblig[ée]e?s?|contraint\w*|"
    r"choix\s+que)(?:[\s,]*(?:propose(?:rais|rions|ns)?|[êe]tre|donc|par\s+cons[ée]quent|"
    r"en\s+cons[ée]quence|aussi|[ée]galement|ainsi|d['\u2019]avis|de|d['\u2019]|que|alors|"
    r"[àa]\s+regrets?|par\s+les\s+pr[ée]sentes|fait|respectueusement|par\s+ailleurs|\w+ment|"
    r"toutes?|tous|deux|,))*[\s,]*$"
)
MATTER_THEN_VERB = re.compile(
    r"(?i)^\W*(?:\[?\d+\]?\W*)?(?:the\s+|this\s+)?(?:\w+\s+){0,3}(?:appeals?|applications?|"
    r"motions?|actions?|judicial\s+review|appel|pourvoi|demande|requ[êe]te)(?:\s+\w+){0,4}\s*$"
)
LIST_OPENING = re.compile(
    r"(?i)\b(?:I|we|court|judge?ment|je|nous|cour)\s+(?:\w+ly\s+|therefore\s+|"
    r"accordingly\s+)?(?:would|will|shall|should|propose|orders?|(?:accueill|rejett?|ordonn|"
    r"propos|fer)\w+)\b"
)
LIST_OF_REQUESTS = re.compile(
    r"(?i)\b(?:asks?|asked|seeks?|sought|requests?|requested|submits?|argues?|relief|"
    r"demande(?:nt)?|sollicit\w+|notice\s+of)\b"
)
COURT_RULES_EN = re.compile(
    r"(?i)(?:^|[,;:\]]\s*|\band\s+|\bfollows\s+that\s+)(?:\w+ly,?\s+|so\s+)?(?:I|"
    r"we)\s+(?:(?:would|will|shall|must|hereby|therefore|thus|accordingly|also|respectfully|nevertheless|"
    r"nonetheless|simply|then)\s+)+$"
)
COURT_RULES_FR = re.compile(
    r"(?i)(?:^|[,;:\]]\s*|\bet\s+|\bque\s+)(?:donc\s+)?(?:(?:je|nous)\s+|j['\u2019]\s*)(?:(?:vais|"
    r"allons|dois|devons|donc)\s+)?$"
)
ORDER_ISSUES = re.compile(
    r"(?i)\b(?:will|shall|goes?|going|issues?|issued|hereby|makes?|made|making|therefore|"
    r"accordingly|is\s+entered|follows?|granted?|have|has|I|we)\b"
)
AND_THAT = re.compile(
    r"(?i)\b(?:I|we)\b[^.;]{0,30}\b(?:opinion|view|conclude|satisfied|"
    r"agree)\b[^.;]*\band\s+that\s+(?:the|this|"
    r"these)\s+\w+(?:\s+for\s+judicial\s+review)?\s+(?:should|must|ought\s+to|will|"
    r"is\s+to)\s+(?:therefore\s+)?be\s+$"
)
ORDER_TO = re.compile(
    r"(?i)\b(?:order|judgment)\s+(?:shall|will)\s+(?:issue|go|be\s+(?:issued|made))\s+to\s+$"
)
ORDER_WAS_GIVEN = re.compile(
    r"(?i)(?:^\W*(?:\[?\d+\]?\W*)?|\breasons,?\s+|\baccordingly,?\s+|\btherefore,?\s+)(?:the\s+|"
    r"an?\s+)?(?:order|judgment)\s+(?:was|has\s+been)\s+(?:given|issued|rendered|pronounced|made|"
    r"signed)\s+(?:(?:on|dated|by\s+me|from\s+the\s+bench|at\s+the\s+hearing|orally|"
    r"\w+\s+\d{1,2},?|\d{4},?)\s+)*$"
)
TOLD_COUNSEL = re.compile(
    r"(?i)\bI\s+(?:\w+ly\s+)?(?:advised|informed|told|indicated\s+to|"
    r"announced\s+to)\s+(?:both\s+)?(?:counsel|the\s+parties)\b[^.;]{0,40}\bthat\s+(?:the|this|"
    r"these|I)\b[^.;]{0,120}\b(?:would|was|were)\s+(?:be\s+|being\s+)?$"
)
DETERMINER_EN = re.compile(
    r"(?i)\b(?:the|this|these|those|both|all|each|present|said|instant|that|my|his|her|its|their|"
    r"no|it|they|court|I|we|\w+['\u2019]s)\b|\w+s['\u2019]\s|\w+[xz]['\u2019]\s"
)
# "the judgment will be affirmed and the appeal dismissed": the verb is said once
SHARED_VERB_EN = re.compile(
    r"(?i)\b(?:will|shall|must|should|is|are|be)\b[^.;]{0,60}\b(?:\w+ed|upheld|set\s+aside|"
    r"struck(?:\s+out)?)\b[^.;]{0,40},?\s*\band\s+(?:the|this|these|its|his|her|"
    r"their)\s+(?:[\w'\u2019-]+\s+){1,6}$"
)
# "..., the actions are dismissed": the ruling stands on its own after the comma
CONCLUDES_EN = re.compile(
    r"(?is)^\W*(?:\[?\d+\]?\W*)?(?:because|as|since|given|having|in\s+(?:view|light)\s+of)\s.*,\s+"
    r"(?:the|this|these)\s+(?:present\s+)?(?:applications?|motions?|appeals?|actions?)(?:\s+for\s+judicial\s+"
    r"review)?\s+should\s+(?:therefore\s+)?be\s+$|\bso\s+that\s+this\s+(?:application|motion|appeal|action)"
    r"\s+(?:will|must)\s+be\s+$"
)
RULING_AFTER_COMMA = re.compile(
    r"(?i)(?<!that),\s+(?:the|this|these)\s+(?:present\s+)?(?:applications?|motions?|appeals?|"
    r"actions?)(?:\s+for\s+(?:judicial\s+review|an?\s+stay))?\s+(?:must|will|shall|is|"
    r"are)\s+(?:therefore\s+|accordingly\s+|also\s+|hereby\s+)*(?:be\s+)?$|\b(?:we|I)\s+(?:are|"
    r"am)\s+(?:all\s+)?agreed\s+that\s+(?:the|this|these)\s+(?:[\w\u2019'-]+\s+){1,5}(?:must|"
    r"should|ought\s+to)\s+(?:therefore\s+)?be\s+$"
)
# --- the words that make it someone else's, a condition or background ---
NOT_THIS_COURT_EN = re.compile(
    r"(?i)\berred\s+(?:in|by|when)\b|\bno\s+(?:basis|reason|grounds?|justification)\s+(?:for|"
    r"to)\b[^.;]*\bintervene,\s+(?:\w+\s*){1,2}$|\bfailing\s+which\b|"
    r"\bin\s+the\s+event\b(?!\s+of\s+(?:divided|mixed))|\bin\s+respect\s+of\s+which\b[^,;]{0,60}$|"
    r"\bon\s+the\s+day\s+(?:that|on\s+which)\b|\bduring\s+the\s+(?:time\s+)?period\b[^,;]*$|"
    r"\bstand\s+to\b|\bshould\s+(?:the|this|these|their|his|her|its|such|any|"
    r"my)\s+(?:[\w'\u2019-]+\s+){1,7}(?:fails?|succeed)\b|"
    r"\bmay\s+(?:well\s+)?(?:not\s+)?(?:well\s+)?(?:succeed|fail)\b|\bhad\s+(?:I|we|it|he|"
    r"she)\s+(?:not\b|\w+ed\b)|\bnot\s+(?:one\s+of\s+(?:the|those)|an?|such\s+an?|the\s+(?:kind|"
    r"type|sort)\s+of)\s+(?:[\w-]+\s+){0,6}(?:cases?|circumstances?|situations?)\s+(?:in\s+which|"
    r"where|when)\b|\b(?:grounds?|reasons?)\s+(?:for\s+believing|to\s+(?:believe|assume|"
    r"suppose))\b|\beither\s+(?:granting|allowing|dismissing|denying)\b|\bwhen\s+(?:\w+\s+){1,3}(?:is|"
    r"are)\s+$|\bcould\s+and\s+should\b|\bit\s+(?:appears|seems)\s+that\b|"
    r"^\W*(?:\[?\d+\]?\W*)?should\s+(?:the|this|that|he|she|it|they|any)\s|"
    r"\b(?:order|judgment)\b[^.;]{0,60}\b(?:says|reads)\b|\b(?:judge|board|officer|minister|tribunal|panel|he|she)\s+had\s+no\s+(?:choice|"
    r"alternative|option)\b|\bnot,?\s+(?:of\s+course,?\s+|necessarily,?\s+)?mean\b|"
    r"\bdoes\s+not\s+follow\b|(?<!can\s)\bonly\s+be\b|\bunless\b|(?<!is )\bwhy\b[^,;.]{0,90}$|"
    r"\bcan\s+only\b(?!\s+be\s+(?:allowed|dismissed|granted))|\bshould\s+only\b|\bwill\s+only\b|"
    r"\bif\b(?!\s+(?:any|so|not\b))|\?\s*$|\bwhere\s+(?:a|an|the)\b|\bwhen\s+(?:a|an)\b|"
    r"\bgenerally\b|\bwhen\s+such\b|\bshould\s+(?!be\b|the\s+\w+\s+be\b|(?:\w+ly|therefore|thus|"
    r"also|not|now|hence|nonetheless|nevertheless|both|all|each|likewise|still|then|"
    r"consequently)\s)[\w'\u2019]+\s+be\b|\bprospect\s+of\b|\bnot\s+(?:convinced|satisfied|"
    r"persuaded)\s+that\s+it\s+is\b|\bplain\s+and\s+obvious\s*[\"\u201d]?\s+(?:that\s+)?(?:the|"
    r"this|these)\s+\w+\s+(?:will|cannot)\b(?=[^.;]{0,20}$)|\beven\s+(?:assuming|if)\b|"
    r"\bassuming\s+that\b|\bpossible\s+outcomes?\b|"
    r"\balleg(?:e[sd]?|ing)\b|\ballegations?\s+that\b|\binformed\s+that\b|\bmust\s+not\b|"
    r"\b(?:asks?|requests?|seeks?|submits?|argues?|contends?)\s+(?:that|this|the)\b|\bmay\s+(?:be|"
    r"dismiss|allow|grant)\b|\bso\s+that\b|\bin\s+order\s+(?:to|for)\b|"
    r"(?<!\bstay )(?<!\bsuspension )(?<!\binjunction )(?<!\bremoval )(?<!\bexecution )(?<!\b"
    r"order )(?<!\bjudgment )(?<!\bdeportation )(?<!\bdecision )\bpending\b"
)
NOT_THIS_COURT_FR = re.compile(
    r"(?i)\bpeu\s+importe\b|\brien\s+ne\s+justifie\b|\bchances?\s+(?:que|de|d['\u2019])|"
    r"\braisons?\s+pour\s+lesquelles\s+(?!je\b|nous\b|j['\u2019]|la\s+cour)|"
    r"\ba\s+demand[\u00e9e]\b[^.;]*\bqu|\bne\s+pouv\w+\s+pas\b|"
    r"\bdans\s+l['\u2019][\u00e9e]ventualit[\u00e9e]\b|\b[\u00e0a]\s+d[\u00e9e]faut\s+de\s+quoi\b|"
    r"\bfaute\s+de\s+quoi\b|\bil\s+va\s+sans\s+dire\b|\bfont\s+valoir\b|\bfaisai\w+\s+valoir\b|"
    r"\ba\s+(?:commis\s+une\s+erreur|err[\u00e9e])\b|\bsuppos\w+\s+qu|\b(?:cas|situations?|"
    r"circonstances)\s+(?:o[\u00f9u]|dans\s+lesquel\w+)\b|"
    r"\bpourrai\w*\s+(?:bien\s+)?(?:[\u00eae]tre|ne\s+pas)\b|\bpeu(?:t|vent)\s+(?:aussi\s+|"
    r"[ée]galement\s+)?(?:ordonner|rejeter|accueillir|annuler|faire)\b|\bs['\u2019]il\b|"
    r"\bsi\s+(?:le|la|les|l['\u2019])|\bque\s+si\b|\bsoumet\w*\s+que\b|\bpr[ée]ten\w+\s+que\b|"
    r"\ball[èe]gu\w+\s+que\b|\bfait\s+valoir\b|\bdans\s+le\s+cas\s+o[ùu]\b|\ben\s+supposant\b|"
    r"\bsupposons\b|\bseraient\b|\?\s*$|\blorsqu\w+|\bdemande(?:nt)?\s+(?:que|[àa]\s+la|"
    r"[àa]\s+notre)|\bsoutien\w+|\bpeu(?:t|vent)\s+[êe]tre\b|\bà\s+moins\b|"
    r"\btoute\s+autre\s+(?:demande|requ[êe]te)\b"
)
OTHER_DECIDER_EN = re.compile(
    r"(?i)\b(?:RPD|RAD|IAD|IRB|CISR|PRRA|H&C|Board|panel|tribunal|officers?|member|minister|"
    r"commission(?:er)?|agency|delegate|investigator|adjudicator|arbitrator|CFIA|CRA|CIC|judge|"
    r"prothonotary|registrar|committee|counsel|applicants?|respondents?|plaintiffs?|defendants?|"
    r"Justice\s+\w+|he|she|they|it)\b[^.;]{0,60}\b(?:found|finds?|(?:\w+\s+)?satisfied|held|"
    r"holds?|concluded?|concludes|determined|determination|decided|decision|suggest\w*|"
    r"recommend\w*|believes?|believed|wrote|writes|stated|states|states?|noted|notes|indicated|"
    r"informed|agree[sd]?|expectation|insist\w*|say|says|said|expects?|wants?|wished|submits?|"
    r"argues?|request\w*|asks?)\b[^.;]{0,30}\bthat\b|\b(?:expectation|allegation|argument|"
    r"submission|suggestion|finding|conclusion|determination|proposition|recommendation|"
    r"view\s+of\s+the\s+\w+)\b[^.;]{0,50}\bthat\b"
)
PARTY_SAYS_FR = re.compile(
    r"(?i)\b(?:font|faisai\w+|fait)\s+valoir\s+qu|\b(?:soutien\w+|pr[\u00e9e]ten\w+|"
    r"all[\u00e8e]gu\w+|affirm\w+|plaid\w+)\s+qu"
)
CONDITION_AFTER_EN = re.compile(
    r"(?i)^\W*(?:if|unless|only\s+(?:if|when|where)|where|when|solely|"
    r"in\s+(?:the\s+)?(?:absence\s+of|(?:circumstances|cases?)\s+(?:where|when|in\s+which|of|"
    r"such\s+as))|whenever|or)\b"
)
COURT_THEN_PAST_VERB = re.compile(
    r"(?i)\b(I|we|(?:this|the)\s+court|court|panel|majority)\s+(?:\w+ly\s+|also\s+|then\s+)?$"
)
BACKGROUND_CLAUSE = re.compile(
    r"(?i)^\W*(?:\[?\d+\]?\W*)?(?:as(?!\s+(?:a\s+(?:result|consequence)|such|well|stated|noted|"
    r"explained|indicated|set|I|mentioned|discussed|for|above)\b)|since|because|given\s+that|"
    r"although|though|while|comme|puisque|[\u00e9e]tant\s+donn[\u00e9e]\s+qu\w*|vu\s+que|"
    r"bien\s+que)\s"
)
CORRECTED_TEXT = re.compile(
    r"(?i)\b(?:orders?|judge?ment)\b[^.;]{0,120}\b(?:now\s+reads?|should\s+read)\s*:\s*$|"
    r"\bjugement\b[^.;]{0,120}\bse\s+li(?:re|t)\b[^.;]{0,30}:\s*$"
)
THIS_REQUEST = re.compile(
    r"(?i)(?:requests?|relief)$"
)  # "I am not inclined to grant this request": rarely the conclusion
# --- how the reasons are laid out ---
PARAGRAPH_BREAK = re.compile(r"\n[ \t]*(?:\n[ \t]*)*")
LIST_ITEM = re.compile(r"^\s*\(?(?:[a-z]|[ivx]{1,4}|\d{1,2})[.)]\s")
HEADING_LINE = re.compile(r"^\s*(?:\d{1,2}|[A-Z]|[ivxIVX]{1,4}|\([a-z\d]\))[.)]\s+[^.;\n]{3,90}$")
BARE_NUMBER = re.compile(r"^\s*\d{1,3}\s+[A-Z\u00c0-\u00dc\[]")
PARAGRAPH_NUMBER = re.compile(r"(?m)^[ \t]*\[(\d{1,4})\]")
DISPOSITION_HEADING = re.compile(
    r"(?m)^[ \t]*(?:[A-Z\d]{1,4}[.)][ \t]*)?(?i:(?:proposed\s+)?disposition(?:\s+(?:of|"
    r"on)\s+the\s+appeals?)?|(?:overall\s+|final\s+)?conclusions?|"
    r"(?:le\s+)?dispositif(?:\s+propos[ée])?|d[ée]cision\s+propos[ée]e|"
    r"summary)[ \t]*:?[ \t]*(?:\[\d+\]|$)"
)
COSTS_HEADING = re.compile(
    r"(?m)^[ \t]*(?:[A-Z\d]{1,4}[.)][ \t]*)?(?i:costs|d[\u00e9e]pens|relief|remed(?:y|ies)|"
    r"r[\u00e9e]parations?|certified\s+questions?|"
    r"questions?\s+certifi[\u00e9e]es?)[ \t]*:?[ \t]*(?:\[\d+\]|$)"
)
# --- how a conclusion or an opening summary begins ---
CLOSING_WORDS = re.compile(
    r"(?i)\b(?:on\s+the\s+basis\s+of\s+(?:the|this|my)\s+(?:foregoing|forgoing|above|brief)|"
    r"for\s+(?:all\s+)?(?:of\s+)?(?:these|those|the\s+(?:foregoing|above|preceding|"
    r"following))\s+reasons|therefore|accordingly|consequently|in\s+(?:the\s+result|conclusion|"
    r"summary)|as\s+a\s+result|pour\s+(?:tous\s+)?ces\s+motifs|pour\s+les\s+motifs|"
    r"par\s+cons[ée]quent|en\s+cons[ée]quence|donc|en\s+conclusion|conform[ée]ment)\b"
)
ANNOUNCES_EN = re.compile(
    r"(?i)\bfor\s+(?:the\s+)?(?:following\s+reasons|reasons\s+(?:that\s+follow|which\s+follow|"
    r"set\s+out|outlined|given|explained|discussed|stated|below|detailed)|"
    r"the\s+reasons\s+(?:that\s+follow|which\s+follow|set\s+out|outlined|below|given|stated|"
    r"explained|detailed|discussed)|these\s+reasons|those\s+reasons)|\bas\s+(?:explained|"
    r"set\s+out|discussed|I\s+will\s+explain)\b|\breasons\s+(?:that\s+)?follow\b|"
    r"\bI\s+(?:have\s+(?:concluded|determined|decided)|conclude|find|am\s+(?:satisfied|"
    r"of\s+the\s+(?:view|opinion)))\b"
)
ANNOUNCES_FR = re.compile(
    r"(?i)\bpour\s+les\s+(?:motifs|raisons)\b|\bpour\s+ces\s+(?:motifs|raisons)\b|"
    r"\bmotifs\s+(?:qui\s+suivent|suivants|expos[ée]s|[ée]nonc[ée]s)\b|\bj['\u2019](?:ai\s+conclu|"
    r"estime|en\s+viens|arrive)|\bje\s+(?:conclus|suis\s+d['\u2019]avis)\b"
)
REASONS_FOLLOW = re.compile(
    r"(?i)\breasons?\s+(?:that|which)\s+follows?\b|\bfollowing\s+reasons\b|"
    r"\breasons?\s+(?:(?:set\s+out|given|stated|outlined|expressed|explained|provided|described|"
    r"discussed)\s+)?(?:below|hereafter|hereunder)\b|\bmotifs\s+(?:qui\s+suivent|suivants|"
    r"(?:\w+\s+)?ci-(?:apr[èe]s|dessous))\b"
)


# --- which rulings are the court's own ---


def in_list(text: str, ruling: Ruling) -> bool:
    """ "I would: (a) allow the appeal; (b) dismiss ...": a later item of a list the judge has opened."""
    if not re.match(r"(?i)^\W*(?:and\s+|et\s+)?(?:\(?\w{1,4}[.)]\s*)?(?:and\s+|et\s+)?$", ruling.before):
        return False
    lead = text[max(0, ruling.clause_start - 500) : ruling.clause_start]
    if not re.search(r"[;:,]\s*(?:and\s*|et\s*)?$", lead):
        return False
    openings = list(LIST_OPENING.finditer(lead))
    return bool(openings) and not LIST_OF_REQUESTS.search(lead[openings[-1].start() :])


def is_operative(ruling: Ruling, lang: str) -> bool:
    """The verb is worded as a ruling made here and now."""
    return _is_operative_en(ruling) if lang == "en" else _is_operative_fr(ruling)


def _is_operative_en(ruling: Ruling) -> bool:
    before, verb = ruling.before, ruling.verb
    near = before[-120:]
    if re.search(
        r"(?i)\b(?:is|are|order\s+(?:shall|will)\s+(?:issue|go|be\s+(?:issued|made))|propose|proposes|"
        r"of\s+(?:the|a)\s+(?:view|opinion)|agree|ought|inclined|obliged|compelled|constrained|bound|has|have|needs?|(?:choice|option|"
        r"alternative)\s+but|necessary|appropriate|proper|just)\s+(?:\w+ly\s+|"
        r"therefore\s+)?to\s+(?:be\s+)?$",
        near,
    ) or re.match(r"(?i)\w+ing\b|order", verb):
        return True
    if re.match(r"(?i)\W*(?:and\s+)?$", before) and re.match(r"(?:[A-Z]+S|[A-Z][a-z]+s)$", verb):
        return True  # "ALLOWS this action;"
    if re.search(r"(?i)\band\s+(?:is\s+|are\s+)?otherwise\s+$", near) or re.search(
        r"(?i)\bcannot\s+but\s+$", near
    ):
        return True
    if re.search(
        r"(?i)\b(?:I|we)\s+have\s+(?:\w+ly\s+|therefore\s+)?(?:decided|determined|resolved)\s+to\s+$", near
    ):
        return True  # "I have decided to allow in part this application"
    if not PAST_HELPER_EN.search(near) and SHARED_VERB_EN.search(near):
        return True
    if RULING_HELPER_EN.search(near) and not PAST_HELPER_EN.search(near[-45:]):
        return True
    if (
        re.search(
            r"(?i)(?:\b(?:therefore|accordingly|hereby|and|consequently)|,)\s+(?:\(\w{1,3}\)\s*)?$", near
        )
        and ACTIVE_VERB_EN.match(verb)
        and re.search(r"(?i)\b(?:I|we|would|will|shall|should|court)\b", before)
    ):
        return True  # "I would ... and dismiss the appeal"
    return bool(re.match(r"(?i)succeeds?|fails?|cannot|not\s", verb) or MATTER_THEN_VERB.search(before))


def _is_operative_fr(ruling: Ruling) -> bool:
    before, verb = ruling.before, ruling.verb
    near = before[-120:]
    if re.match(r"(?i)\w+ant\b|ordonne|propose|ne\s", verb) or re.search(
        r"(?i)(?:rais|rait|rions|raient|rai|rons)(?:\s+(?:[\w']+\s+){0,2}droit)?$", verb
    ):
        return True
    if (
        re.match(r"(?i)\w+(?:er|ir)\b|faire\s+droit", verb)
        and re.search(r"(?i)(?:\bet\s+|,\s*)(?:de\s+|d['\u2019]\s*)$", near)
        and re.search(
            r"(?i)\b(?:(?:suis|sommes|est)\s+(?:\w+\s+|par\s+cons[\u00e9e]quent\s+|"
            r"en\s+cons[\u00e9e]quence\s+){0,2}d['\u2019]avis|propose(?:rais|ns)?)\s+(?:de\s|d['\u2019])",
            before,
        )
    ):
        return True  # "je suis d'avis de rejeter l'appel ..., et d'accueillir en partie ..."
    return bool(
        RULING_HELPER_FR.search(near) or MATTER_THEN_VERB.search(before) or re.match(r"(?i)[ée]choue", verb)
    )


def own_rulings(text: str, start: int, end: int, lang: str) -> list[Ruling]:
    """The rulings of text[start:end] that this court makes, without history, submissions and conditions."""
    is_own = _is_own_en if lang == "en" else _is_own_fr
    return [r for r in find_rulings(text, start, end, lang, strict=True) if is_own(text, r)]


def _is_own_fr(text: str, ruling: Ruling) -> bool:
    before, verb = ruling.before, ruling.verb
    near = before[-260:] + verb
    if not is_operative(ruling, "fr") and not in_list(text, ruling):
        return False
    if (
        COURT_RULES_FR.search(before)
        and re.search(r"(?i)(?:rais|rions|rons|rai|er|ir|ons|e)$", verb)
        and not re.search(
            r"(?i)\b(?:si|s'il|s\u2019il|sauf|aurais|aurions|rien\s+ne\s+justifie|raisons?\s+pour)\b",
            before[-60:],
        )
    ):
        return True
    if NOT_THIS_COURT_FR.search(near) or ruling.clause.rstrip().endswith("?"):
        return False
    says = None
    for says in PARTY_SAYS_FR.finditer(before):
        pass
    if says and not re.search(r"(?i)\b(?:je|j['\u2019]|nous|la\s+cour)\b", before[says.end() :]):
        return False
    if re.search(r"(?i)\bj['\u2019]ai\s+(?:\w+\s+)?$", before[-24:]) and re.search(
        r"\b(?:19|20)\d\d\b", ruling.clause
    ):
        return False  # "j'ai rejeté ... en 2003": an earlier ruling
    if re.match(r"(?i)\w+ant\b|ordonne", verb):
        return True
    return _names_the_matter(ruling) and not _is_background(ruling) and not _in_open_quotation(near)


def _is_own_en(text: str, ruling: Ruling) -> bool:
    before, verb, after = ruling.before, ruling.verb, ruling.after
    if TOLD_COUNSEL.search(before) or ORDER_WAS_GIVEN.search(before):
        ruling.told_late = True  # "I advised counsel that the appeal would be dismissed"
        return True
    listed = in_list(text, ruling)
    for_these_reasons = FOR_THESE_REASONS.search(before)
    if not is_operative(ruling, "en") and not listed and not for_these_reasons:
        return False
    near = before[-260:] + verb
    concludes = CONCLUDES_EN.search(before)
    direct = (concludes or COURT_RULES_EN.search(before)) and not re.search(
        r"(?i)\b(?:if|unless|were|had\s+(?:I|we|the|it|he|she|they)|otherwise)\b", before
    )
    if not direct and NOT_THIS_COURT_EN.search(near) or ruling.clause.rstrip().endswith("?"):
        return False
    if CONDITION_AFTER_EN.match(after[:40]) or _is_another_deciders(ruling):
        return False
    past = (
        COURT_THEN_PAST_VERB.search(before[-60:])
        if re.match(r"(?i)(?:\w+ed|struck|quashed|set\s+aside)\b", verb)
        else None
    )
    if past and not for_these_reasons:
        if not re.match(r"(?i)I|we", past.group(1)) or re.search(r"\b(?:19|20)\d\d\b", ruling.clause):
            return False
        ruling.told_late = True  # "I granted the motion at the hearing"
    if re.match(r"(?i)\w+ing\b", verb) and re.search(r"(?i)\b(?:I|we)\s+(?:would\s+)?propose\s+$", before):
        return True  # "I propose dismissing the appeal"
    if re.match(r"(?i)\w+ing\b|setting\s+aside", verb) and not ORDER_ISSUES.search(before):
        return False  # "an order setting aside ..." with no verb is only the relief asked
    if not _names_the_matter(ruling):
        return False
    if (
        re.search(
            r"(?i)\bor\s+(?:they|it)\s+(?:will|shall|may)\s+be\s+$|\bwould\s+have\s+(?:been\b|\w+ed\b)|\bnot\s+(?:\w+\s+)?(?:satisfied|persuaded|"
            r"convinced)\s+that\s+(?:(?!\band\b|,|;).){0,220}$|\b(?:reasonable|open)\s+(?:for|"
            r"to)\s+(?:the|it|him|her)\b(?:(?!,\s|;|\band\s+(?:that\s+)?(?:the|this|"
            r"these)\s+(?:present\s+)?(?:applic|appeal|motion|action|judicial)).){0,220}$",
            before,
        )
        and not RULING_AFTER_COMMA.search(before)
        and not re.search(r"(?i)\b(?:I|we)\s+(?:would|will|must)\s+(?:\w+ly\s+|therefore\s+)?$", before)
    ):
        return False  # "would have been dismissed", "I am not satisfied that ..."
    if re.search(
        r"(?i)\bmotions?\s+to\s+$|\bthe\s+(?:\w+\s+)?order\s+$|\bwhat\b[^,;]{0,50}\bwould\s+$|"
        r"\bwhen\s+(?:this|the)\s+court\s+$",
        before,
    ):
        return False  # "the motion to dismiss", "the order dismissing"
    if re.match(r"(?i)successful$", verb) and re.search(
        r"(?i)\b(?:it|he|she|they|will|would|more|largely|partly|been)\s+(?:\w+ly\s+|be\s+)*$", before
    ):
        return False  # "the applicant was successful"
    if _is_background(ruling) or _in_open_quotation(near):
        return False
    return bool(
        re.match(r"(?i)\w+ing\b", verb)
        or listed
        or ORDER_TO.search(before)
        or DETERMINER_EN.search(near)
        or MATTER_THEN_VERB.search(before)
        or (CLOSING_WORDS.search(before) or re.match(r"(?i)\W*(?:\[?\d+\]?\W*)?thus\b", ruling.clause))
        and re.search(r"(?i)\b(?:will|shall|is|must)\s+(?:therefore\s+|accordingly\s+)?(?:be\s+)?$", before)
    )


def _is_another_deciders(ruling: Ruling) -> bool:
    """The Board, the Minister or another judge decides, not this court."""
    before, verb = ruling.before, ruling.verb
    ahead = before[-260:]
    near = ahead + verb
    own_words = (
        AND_THAT.search(before)
        or CONCLUDES_EN.search(before)
        or RULING_AFTER_COMMA.search(before)
        and not re.search(r"(?i)\b(?:if|unless)\b", before)
    )
    other = None if own_words else OTHER_DECIDER_EN.search(near)
    if (
        other
        and not re.search(r"(?i)\b(?:I|we|my|our)\b", near[: other.start()][-80:] + other.group(0))
        and not re.search(
            r"(?i),\s+(?:I|we)\s+(?:would|will|must|am|are|have)\b[^,;]{0,40}$", ahead[other.end() :]
        )
    ):
        return True
    if re.search(r"(?i)\bwould\s+(?:not\s+)?(?:\w+\s+)?be\s+(?:\w+\s+)?$", ahead) and not re.search(
        r"(?i)\b(?:therefore|accordingly|reasons|consequently|result|I)\b", near
    ):
        return True  # "would be dismissed", with no word of the court's own conclusion
    # the decision under review, told as history: "the Board rejected"
    return bool(
        re.match(r"(?i)\w+ed\b|quashed|set\s+aside|struck", verb)
        and re.search(
            r"(?i)\b(?:Division|Board|Tribunal|Commission|Officer|Minister|Umpire|Referee|Panel|Registrar|"
            r"Judge|Prothonotary)\s+(?:then\s+|also\s+|\w+ly\s+)?$",
            before[-60:],
        )
    )


def _names_the_matter(ruling: Ruling) -> bool:
    """Not only "it is dismissed" or "the claim for a visa is refused"."""
    if ruling.matter in ("decision", "matter", "foreign"):
        return ruling.result not in ANSWERS
    return ruling.matter != "none"


def _is_background(ruling: Ruling) -> bool:
    """ "As the underlying application will be dismissed, ..."."""
    before = ruling.before
    return bool(
        BACKGROUND_CLAUSE.match(before)
        and "," not in before
        and re.search(r"(?i)\b(?:underlying|sous[-\u2010\u2011\s]?jacente?s?)\b", before)
    )


def _in_open_quotation(near: str) -> bool:
    return near.count("\u201c") > near.count("\u201d") or near.count("\u00ab") > near.count("\u00bb")


# --- the layout of the reasons ---


def paragraphs(text: str, start: int, end: int) -> list[tuple[int, int]]:
    position = start
    found = []
    for match in PARAGRAPH_BREAK.finditer(text, start, end):
        if (
            match.start() > position
            and re.match(r"[a-z]{2,} ", text[match.end() : match.end() + 30])
            and re.search(r"[a-z,] ?$", text[max(position, match.start() - 3) : match.start()])
        ):
            continue  # a line broken in mid-sentence
        if match.start() > position:
            found.append((position, match.start()))
        position = match.end()
    if end > position:
        found.append((position, end))
    return found


def end_of_reasons(text: str, end: int) -> int:
    """The position before the signature, date and translator lines that follow the last paragraph."""
    signatures = list(SIGNATURE.finditer(text, int(end * 0.25), end))
    if not signatures:
        return end
    i = len(signatures) - 1
    while i > 0 and signatures[i].start() - signatures[i - 1].end() < 400:
        i -= 1
    start = signatures[i].start()
    return start if end - start < max(2500, end * 0.12) else end


def earlier_signatures(text: str, end: int) -> list[int]:
    """Signatures before the last one, nearest first: an annex or a schedule may follow the judge's own."""
    found: list[int] = []
    for match in reversed(list(SIGNATURE.finditer(text, int(end * 0.3), max(0, end - 400)))):
        if not found or found[-1] - match.start() > 400:
            found.append(match.start())
        if len(found) > 5:
            break
    return found


class _Layout:
    """Tells the decision's own paragraphs from headings and from paragraphs quoted from another decision."""

    def __init__(self, text: str):
        self.text = text
        self.numbers_in_brackets = len(re.findall(r"(?m)^\s*\[\d{1,3}\]", text[:60000])) > 4
        self.quoted = _quoted_paragraphs(text)

    def is_quoted(self, start: int, end: int) -> bool:
        if self.numbers_in_brackets and BARE_NUMBER.match(self.text[start:end]):
            return True
        return any(
            start <= mark <= start + 3 or start <= mark < end and not self.text[start:mark].strip()
            for mark in self.quoted
        )


def _quoted_paragraphs(text: str) -> set[int]:
    """Starts of numbered paragraphs that do not follow the decision's own numbering: they are quoted."""
    marks = [(match.start(), int(match.group(1))) for match in PARAGRAPH_NUMBER.finditer(text)]
    count = len(marks)
    if not 6 <= count <= 900:
        return set()
    # the longest run of rising numbers is the decision's own numbering (some may be missing after headings)
    numbers = [number for _, number in marks]
    rising_to, rising_from = [1.0] * count, [1.0] * count
    for i in range(count):
        for j in range(max(0, i - 60), i):
            gap = numbers[i] - numbers[j]
            if 1 <= gap <= 7:
                rising_to[i] = max(rising_to[i], rising_to[j] + 1 - 0.1 * (gap - 1))
    for i in range(count - 1, -1, -1):
        for j in range(i + 1, min(count, i + 61)):
            gap = numbers[j] - numbers[i]
            if 1 <= gap <= 7:
                rising_from[i] = max(rising_from[i], rising_from[j] + 1 - 0.1 * (gap - 1))
    longest = max(rising_to)
    odd = {marks[i][0] for i in range(count) if longest - (rising_to[i] + rising_from[i] - 1) > 1.5}
    return odd if len(odd) <= 0.35 * count else set()


# --- the conclusion ---


def conclusion(text: str, end: int, case: Case, lang: str, reach: int = 6000) -> Passage | None:
    """The last rulings of the reasons, read backwards from `end`."""
    layout = _Layout(text)
    got: list[Ruling] = []
    missed = 0  # paragraphs without a ruling since the last one that had some
    is_first_read = False
    for start, stop in reversed(paragraphs(text, max(0, end - reach), end)[-60:]):
        paragraph = text[start:stop]
        if len(paragraph) < 12 or HEADING_LINE.match(paragraph):
            continue
        is_last, is_first_read = not is_first_read, True
        if not is_last and layout.is_quoted(start, stop):
            continue  # (the reasons do not end with a quotation)
        if CORRECTED_TEXT.search(text, max(0, start - 200), start):
            continue  # "The judgment should now read:"
        rulings = own_rulings(text, start, stop, lang)
        weighty = [r for r in rulings if _is_weighty(r, case)]
        if weighty:
            if got and missed and _is_aside(weighty, got, case):
                missed += 1
                continue
            got = rulings + got
            missed = 0
        elif got:
            if LIST_ITEM.match(paragraph) and len(paragraph) < 400:
                continue  # another item of the same list
            missed += 1
            if _is_far_enough(got, missed, got[0].start - start, case):
                break
    if not got:
        return None
    if case.court != "FC":
        got = _after_disposition_heading(text, got)
    passage = resolve(got, case)
    if not passage:
        return None
    costs = COSTS_HEADING.search(text, got[-1].end, end)
    return replace(
        passage,
        from_end=(costs.start() if costs else end) - got[-1].end,
        told_late=all(r.told_late for r in got if r.result in ANSWERS),
    )


def _is_weighty(ruling: Ruling, case: Case) -> bool:
    """It decides the case or a motion, not only costs or a question."""
    return (
        ruling.matter in (*CASE_MATTERS, "motion", "leaveapp")
        or ruling.matter == "cross"
        and case.court != "FC"
        or ruling.result in ("SA", "RB")
    )


def _is_aside(weighty: list[Ruling], got: list[Ruling], case: Case) -> bool:
    """A ruling some paragraphs up that does not belong to the conclusion already found."""
    if not any(r.matter in (*CASE_MATTERS, "motion") and r.result in ANSWERS for r in weighty):
        return True
    return (
        case.court != "FC"
        and not any(r.matter == "appeal" for r in weighty)
        and any(r.matter in CASE_MATTERS and r.result in ANSWERS for r in got)
    )


def _is_far_enough(got: list[Ruling], missed: int, distance: int, case: Case) -> bool:
    """Stop reading backwards, unless only the relief or the case below is found so far."""
    main = (*CASE_MATTERS, "motion") if case.court == "FC" else ("appeal", "motion")
    aside = [r for r in got if r.matter == "motion" and THIS_REQUEST.match(r.words)]
    if any(r.matter in main and r.result in ANSWERS and r not in aside for r in got):
        return True
    if case.court != "FC" and (aside or any(r.matter == "cross" for r in got)):
        return missed >= 12 or distance > 12000
    return missed >= 4 or distance > 2500


def _after_disposition_heading(text: str, got: list[Ruling]) -> list[Ruling]:
    """The judge deals with the points one by one and then states the disposition: read the disposition."""
    if len({r.result for r in got if r.matter in CASE_MATTERS and r.result in ANSWERS}) < 2:
        return got
    headings = list(DISPOSITION_HEADING.finditer(text, max(0, got[0].start - 400), got[-1].start))
    if headings:
        after = [r for r in got if r.start > headings[-1].start()]
        if any(r.matter in CASE_MATTERS and r.result in ANSWERS for r in after):
            return after
    return got


def closing_far_from_end(text: str, end: int, case: Case, lang: str) -> Passage | None:
    """Notes, annexes or a transcript follow the reasons: the last summing-up sentence of the second half."""
    for start, stop in reversed(paragraphs(text, int(end * 0.4), end)):
        if stop - start < 20:
            continue
        rulings = [r for r in own_rulings(text, start, stop, lang) if _sums_up(r)]
        passage = resolve(rulings, case) if rulings else None
        if passage and passage.level in ("main", "motion"):
            return replace(passage, from_end=end - rulings[-1].end, told_late=True)
    return None


def _sums_up(ruling: Ruling) -> bool:
    if CLOSING_WORDS.search(ruling.clause):
        return True
    return (
        is_plain(ruling)
        and ruling.matter in ("jr", "appeal", "motion")
        and not re.search(
            r"\u2026|\.\.\.|\b(?:costs|d[\u00e9e]pens|also|aussi|granted\s+leave)\b", ruling.clause
        )
        and (ruling.matter != "motion" or bool(MATTER_FIRST.search(ruling.before)))
    )


# --- the opening summary ---


def opening(text: str, end: int, case: Case, lang: str) -> Passage | None:
    """The judge announces the result: "for the reasons that follow, the application is dismissed"."""
    limit = min(max(int(end * 0.45), min(end, 5000)), 60000)
    layout = _Layout(text)
    for match in (ANNOUNCES_EN if lang == "en" else ANNOUNCES_FR).finditer(text, 300, limit):
        line_start = text.rfind("\n", 0, match.start()) + 1
        line_end = text.find("\n", match.end())
        line_end = line_end if line_end > 0 else end
        if layout.is_quoted(line_start, line_end):
            continue
        rulings = own_rulings(text, line_start, line_end, lang)
        passage = resolve([r for r in rulings if r.end > match.start() - 250], case)
        if passage and passage.level in ("main", "motion", "leave"):
            announced = bool(REASONS_FOLLOW.search(text[line_start:line_end]))
            return replace(passage, announced=announced and not any(r.told_late for r in rulings))
    return None
