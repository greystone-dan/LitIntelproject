"""Finds every ruling in a passage: the verb, what the court rules on, and the result.

A ruling is a clause with a ruling verb ("dismissed", "accueillie") and the matter it applies to. Most of the code
keeps out what only looks like a ruling: history ("the Board had dismissed"), wishes ("asks that it be allowed"),
conditions and quoted relief.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from .vocabulary import ENGLISH, FRENCH, IN_PART_FR, Hit

# --- the words just before a verb that turn it into history, a wish or a condition ---
HISTORY_EN = re.compile(
    r"(?i)(?:\b(?:to|which|who|had|has|have|having|if|whether|could|may|might|cannot|can|"
    r"must\s+not|should\s+not|ought\s+not|that|was|were|been|being|previously|earlier|"
    r"initially)\s+(?:be\s+|been\s+|being\s+|also\s+|hereby\s+|not\s+be\s+|was\s+|were\s+|"
    r"has\s+been\s+|have\s+been\s+|had\s+been\s+|is\s+|are\s+)*(?:summarily\s+|unanimously\s+|"
    r"initially\s+)?)$"
)
HISTORY_FR = re.compile(
    r"(?i)(?:\b(?:a|ayant|avoir)\s+eu\s+|\b(?:visant|vise|visent|tendant|cherchant|cherche|"
    r"sollicit\w+|faire|afin|pour|obtenir)\s+(?:[àa]\s+|en\s+)?(?:(?:faire|de|d['\u2019])\s*)*|"
    r"\b(?:qui|que|si|avait|ayant|avaient|aurait|auraient|a|ont|[ée]t[ée]|[ée]tait|[ée]taient|fut|"
    r"pour|afin\s+de|de|d['\u2019]|ne\s+peut|peut|pourrait|ne\s+doit\s+pas)\s+(?:[êe]tre\s+|"
    r"[ée]t[ée]\s+|a\s+|a\s+[ée]t[ée]\s+|est\s+)*|\beffet\s+d['\u2019]\s*|"
    r"\bo[ùu]\s+(?:j['\u2019]ai|nous\s+avons|la\s+cour\s+a)\s+)$"
)
WISH_EN = re.compile(
    r"(?i)\b(?:if|whether|unless|assuming|in\s+order\s+to|asks?|asked|requests?\s+that|requested\s+that|"
    r"submits?|submitted\s+that|(?<!motion to )argues?|argued|arguing\s+that|(?<!to )contends?|contended|urges?|urged|"
    r"alleges?|convinc(?:e|ed)|persuad(?:e|ed)|not\s+satisfied|would\s+have|could\s+have|"
    r"had\s+(?:he|she|it|they|the)|wishes|prays?)\b"
)
WISH_LOOSE_EN = re.compile(
    r"(?i)\b(?:asking|seeks?|seeking|sought|requested|requesting|submitted|alleged|alleging|"
    r"insufficient|applied\s+for|for\s+an\s+order|reasons?\s+for\s+(?:refusing|dismissing))\b"
)
WISH_FR = re.compile(
    r"(?i)\b(?:en\s+supposant|[àa]\s+supposer|pour\s+qu[e'\u2019]|si|m[êe]me\s+si|s['\u2019]il|demande(?:nt)?\s+(?:que|[àa]|"
    r"qu['\u2019])|sollicit\w+|soutien\w+|pr[ée]tend\w*|all[èe]gue\w*|fait\s+valoir|"
    r"(?<!y )aurai[ts]|(?<!sommes )(?<!suis )(?<!tous )(?<!donc )convain\w+|"
    r"(?<!sommes )(?<!suis )(?<!tous )(?<!donc )persuad\w+|insuffisan\w+|cherche\w*)\b"
)
UNTIL = re.compile(
    r"(?i)\b(?:until|(?<!the )(?<!any )pending|jusqu['\u2019]\w+|en\s+attendant|d['\u2019]ici)\b"
)
ASKED_ORDER_EN = re.compile(
    r"(?i)\b(?:for|seeking|requesting|requests?|seeks?|sought|under|and|to\s+obtain|to\s+issue|"
    r"made|make)\s+(?:(?:an?|the|any|either)\s+)?(?:\w+\s+){0,2}(?:orders?|"
    r"judge?ment)\b[^.;]{0,140}$|\b(?:orders?|judge?ment)\s+(?:of|made\s+by|dated|issued\s+by|"
    r"by)\b[^.;]{0,140}$"
)
ASKED_ORDER_FR = re.compile(
    r"(?i)\b(?:pour|visant|sollicit\w+|demand\w+|tendant|obtenir|"
    r"en\s+vue\s+d\w*)\b[^.;]{0,60}\b(?:ordonnance|jugement)\b[^.;]{0,140}$|\b(?:ordonnance|"
    r"jugement)\s+(?:du|de\s+la|dat[ée]e?|rendue?\s+par)\b[^.;]{0,140}$"
)
# --- the court itself speaks ---
ACTIVE_VERB_EN = re.compile(
    r"(?i)^(?:grants?|allows?|dismiss|dismisses|quash|quashes|remits?|sets?\s+aside|den(?:y|ies)|"
    r"refuses?|rejects?|strikes?(?:\s+out)?|affirms?|upholds?|restores?|vacates?|annuls?|"
    r"overturns?|rescinds?|reverses?|confirms?|declines?|(?:grant|allow|dismiss)(?:s|es)?\s+.*|"
    r"(?:not|never)\s+(?:\w+ly\s+)?(?:grant|allow|accept|dismiss|refuse|deny|strike|quash|remit|"
    r"refer|reject))$"
)
COURT_ACTS_EN = re.compile(
    r"(?i)\b(?:I|we|court|would|will|shall|hereby|must|orders?|judgment\s+is\s+(?:that|to)|"
    r"therefore|accordingly|propose\s+to|of\s+(?:the|a)\s+(?:view|opinion)\s+to|(?:choice|option|alternative)\s+but\s+to|(?:necessary|"
    r"appropriate|proper|just)\s+to|also|and|but\s+otherwise|majority|j\.a\.|jj?\.|c\.j\.)\W*(?:\w+\W+){0,3}$|"
    r"^\W*(?:\(?\w{1,3}[.)]\s*)?$"
)
COURT_SPEAKS_EN = re.compile(
    r"(?i)(?:^|[,;:]\s*|\band\s+|\bthat\s+)(?:\w+ly,?\s+|so,?\s+)?(?:I|we|(?:this|"
    r"the)\s+court)\s+(?:(?:must|will|shall|would|am|are|have|therefore|thus|hereby|accordingly|"
    r"respectfully|obliged|bound|compelled|decided|going|to)\s+)*$|(?:,\s+(?:the|his|her|its|their)|(?:,|\band)\s+(?:this|these)|,\s+"
    r"(?-i:[A-Z])[\w\u2019'-]+)\s+(?:(?!(?:that|which|who|if|whether|and|or|is|"
    r"are)\b)[\w\u2019'-]+\s+){0,4}(?:applications?|motions?|appeals?|"
    r"actions?)(?:\s+for\s+(?:judicial\s+review|an?\s+(?:\w+\s+)?(?:stay|injunction|"
    r"extension\s+of\s+time)))?\s+(?:must|will|shall|is|are|should)\s+(?:therefore\s+|"
    r"accordingly\s+|also\s+)*(?:be\s+)?$|\b(?:we|I)\s+(?:are|am)\s+(?:all\s+)?(?:agreed|"
    r"of\s+the\s+(?:view|opinion))\s+that\s+(?:the|this|these)\s+(?:[\w\u2019'-]+\s+){1,5}(?:must|"
    r"should|ought\s+to)\s+(?:therefore\s+)?be\s+$"
)
COURT_SPEAKS_FR = re.compile(
    r"(?i)(?:^|[,;:]\s*|\bet\s+)(?:je|nous|la\s+cour)\s+(?:(?:dois|devons|doit|suis|vais|donc|"
    r"ainsi|d['\u2019]avis|de|que)\s*)*$|,\s+(?:la|cette|ces|les|le|"
    r"l['\u2019])\s*(?:pr[ée]sentes?\s+)?(?:demandes?|requ[êe]tes?|appels?|"
    r"actions?)(?:\s+de\s+contr[ôo]le\s+judiciaire)?\s+(?:doit|doivent|devrait|devraient|devra|"
    r"devront|sera|seront|serait|est|sont)\s+(?:donc\s+)?(?:[êe]tre\s+)?$"
)
COURT_OPINION_FR = re.compile(
    r"(?i)\b(?:d['\u2019]avis|propose(?:rais|ns)?|oblig[ée]e?s?|tenue?s?|convien\w+|convient|"
    r"d[ée]cid[ée]e?|conclus|faut|y\s+a(?:urait)?\s+(?:donc\s+)?lieu|devoir|contraint\w*|incline|"
    r"port[ée]e?)\b(?:[\s,]+(?:donc|en\s+cons[ée]quence|par\s+cons[ée]quent|ainsi|[ée]galement|"
    r"aussi|qu['\u2019]il\s+(?:y\s+a\s+lieu|convient|faut)))*[\s,]+(?:de\s+|d['\u2019]|[àa]\s+|"
    r"que\s+(?:je\s+dois\s+)?)?$|\b(?:je|nous|cour)\s+(?:dois|devons|doit|vais|allons|"
    r"va)\s+(?:donc\s+)?$"
)
FINITE_VERB_EN = re.compile(
    r"(?i)\b(?:would|is|are|will\s+be|shall\s+be|must\s+be|should\s+be|is\s+to\s+be|must|should|"
    r"will|shall|I|we)\s+(?:\w+ly\s+|therefore\s+|hereby\s+|also\s+)*$"
)
FOR_THESE_REASONS = re.compile(
    r"(?i)\bfor\s+(?:all\s+)?(?:of\s+)?(?:these|the\s+(?:foregoing|above|preceding|following|"
    r"above-mentioned))\s+reasons,?\s+(?:the|this|"
    r"these)\s+(?:\w+\s+){0,2}\w+\s+(?:for\s+judicial\s+review\s+)?(?:was|were)\s+$|"
    r"\b(?:therefore|accordingly|consequently|for\s+(?:all\s+)?(?:these|the\s+(?:foregoing|"
    r"above))\s+reasons|this\s+is\s+why),?\s+(?:the|this)\s+court\s+has\s+$|"
    r"\b(?:in\s+the\s+result|in\s+conclusion|accordingly|therefore|consequently|as\s+a\s+result|"
    r"thus|hence|for\s+(?:all\s+)?(?:of\s+)?(?:these|the\s+(?:foregoing|"
    r"above))\s+reasons)\b,?\s+(?:that\s+)?(?:the|this|these)\s+(?:(?!\b(?:which|that|who)\b)(?:Mrs?\.|Ms\.|"
    r"Dr\.|,\s+(?:19|20)\d\d\b,?|[^.;,])){3,110}\s(?:was|were)\s+$|\b(?:accordingly|therefore|consequently|"
    r"as\s+a\s+result|thus)\b[^;]{0,200}\band\s+(?:this|the\s+present)\s+(?:application|motion|"
    r"appeal|action)(?:\s+for\s+judicial\s+review)?\s+(?:was|were)\s+$|\b(?:was|"
    r"were),?\s+(?:accordingly|therefore|thus|consequently),?\s+$"
)
ORDER_LEAD_IN = re.compile(
    r"(?i)^(?:.{0,60}?\b(?:court|cour|it\s+is|I|we|je|nous)\b.{0,25}?|\W*(?:\d+\W+)?(?:(?:le|the|"
    r"this|la)\s+)?)\b(?:orders?|judge?ment|adjudges|declares?|decrees?|statue|ordonne|jugement|"
    r"ordonnance)\b[^.;\n]{0,70}?\b(?:that|que|is\s+as\s+follows)\b\s*:?|^\W*(?:JUDGMENT|"
    r"ORDER)\s+(?:is|be)\b"
)
I_WILL_ORDER = re.compile(
    r"(?i)\b(?:I|we)\s+(?:(?:will|shall|would|therefore|accordingly|hereby|thus)\s+)*(?:make|issue)\s+"
    r"(?:an|the|my)\s+order\s+$|"
    r"\border\s+(?:will|shall)\s+(?:therefore\s+|accordingly\s+)?(?:be\s+(?:made|issued)|issue|go)\s+$"
)
APPEAL_TOO = re.compile(
    r"(?i)\band\s+(?:the|this)\s+appeal\s+(?:is|are|will|shall|should|must)\s+"
    r"(?:(?:both|therefore|also|hereby|accordingly)\s+)*(?:be\s+)?$"
)
# --- what comes after the verb ---
NOT_A_RULING = re.compile(
    r"(?i)\ballow\w*\s+(?:the|this|these|his|her|its|their)\s+(?:appeals?|applications?|motions?|"
    r"actions?|claims?|matters?)\s+to\s+(?:proceed|continue|go|be|move|advance|run)\b|"
    r"\ballow\w*\s+(?-i:[A-Z][\w\u2019'-]*(?:\s+[A-Z][\w\u2019'-]*){0,4})\s+to\s+(?!that|this|"
    r"the)\w+|\ballowed\s+to\s+(?!(?:that|this|the|an?|some|such)\b)\w+|\ballow(?:s|"
    r"ed)?\s+(?!(?:the|this|these|that|an?|both|all|my|his|her|its|their|in|with|without|by|on|"
    r"and|as|but|only)\b)[a-z]+(?:\s+[a-z]+)?\s+to\s+(?!that\b|this\b|the\s+(?:limited\s+)?extent|a\s)\w+|"
    r"\ballow\w*\s+(?:for\b(?!\s+(?:a\s+declaration|(?:all\s+)?(?:of\s+)?(?:the|these)\s+(?:\w+\s+)?reasons))|no\b|(?:a|an|any|one)\s+(?:further|new|subsequent|fresh|future|second|"
    r"later)\b)|\ballow\w*\s+(?:me|us|him|her|them|one|(?:the|this|a|an|any|its|his|"
    r"their)\s+(?:court|applicants?|respondents?|minister|parties|party|plaintiffs?|defendants?|"
    r"board|officer|person|other|(?!appeal|applic|motion|action|claim|judicial|"
    r"request)\w+))\s+to\b|(?:\bnot\s+(?:be\s+)?)?\baccepted\s+for\s+filing\b|refus\w*\s+(?:to\b|de\b|"
    r"d['\u2019])(?!\s*(?:accueillir|faire\s+droit|accorder|grant|allow))|(?:referred|"
    r"remitted)\s+to\s+(?:the\s+undersigned|me\b|the\s+court)"
)
PERMISSION_EN = re.compile(
    r"(?i)\s+(?!(?:the\s+\w+\s+)?(?:its|his|her|their)\s+costs)"
    r"(?:the\s+\w+\s+)?(?:an?\s+|the\s+|its\s+|his\s+|her\s+|their\s+)?(?:leave|right\s+to|"
    r"permission|liberty|(?:\w+\s+)?extension|adjournment|(?:intervener|party|"
    r"public\s+interest)\s+(?:status|standing)|standing|until|\d+(?!\s*%)|\w+\s+\(\d+\)\s+days|costs)\b"
)
NOT_DONE = re.compile(
    r"(?i)\bno\s+(?:basis|reason|ground)s?\s+(?:for\s+(?:the|this)\s+court\s+)?to\s+(?:intervene\s+(?:and|or|to)\s+)?$|"
    r"^\W*(?:\[?\d+\]?\W*)?had\b[^;]*\bwould\s+$|\bassuming\b[^;]*\bI\s+would\s+$|"
    r"\b(?:en|[\u00e0a])\s+suppos(?:ant|er)\b[^;]*$|"
    r"\bproc[\u00e9e]dures?\s+(?:de\s+)?(?:\w+\s+)?$|"
    r"\bne\s+pas\s+exercer\b[^.;]{0,60}\bd['\u2019]\s*$|"
    r"\bd[\u00e9e]pens\s+de\s+(?:cette|la\s+pr[\u00e9e]sente)\s+\w+\s+(?:sont|seront)\s+$"
)
NOT_AS_A_RULING = re.compile(
    r"(?i)\s+(?:(?:tr[\u00e8e]s\s+)?(?:moins|peu|plus|beaucoup|davantage)\s+(?:de\s+|d['\u2019]\s*)|aucune?\s+|(?:une?|le)\s+(?:\w+\s+)?|"
    r"(?:less|little|no|more|great|considerable|any)\s+)(?:poids|importance|cr\u00e9dibilit\u00e9|weight|deference)\b"
)
OF_THE_BILL_OF_COSTS = re.compile(r"(?i)\b(?:claims?|items?|requests?)\b.*\b\d+\s+units?\b")
IN_DEFAULT = re.compile(
    r"(?i)\b(?:in\s+default\s+of\s+which|failing\s+(?:which|that)|(?:on|under)\s+(?:pain|penalty)\s+of|sous\s+peine|"
    r"[\u00e0a]\s+d[\u00e9e]faut\s+de\s+quoi|faute\s+de\s+quoi)\b[^;]*$|"
    r"^\W*(?:\d+\W+)?otherwise,?\s+(?:the|this|his|her|its|their)\b[^;]*\b(?:will|would)\s+be\s*$"
)
TO_START_A_CASE = re.compile(r"(?i)\s+to\s+(?:institute|commence|initiate|bring|file)\b")
TIME_LIMIT = re.compile(
    r"(?i)\b(?:until|till|pending)\s+(?:such\s+time\s+as\s+|the\s+(?:final\s+)?(?:determination|disposition|outcome)\s+of\s+)?"
    r"(?:the|this|his|her|its|their|any|an?)\s+(?:underlying\s+|main\s+)?$"
)
RELATIVE_CLAUSE = re.compile(  # "reject the proposal, which would have led to an application"
    r"(?i)(?<!\breasons)(?<!\bmotifs)(?<!\bthat),?\s+(?:which|qui)\s+(?:would|w[ae]re?|ha[sd]|is|"
    r"aurai\w*|serai\w*|a|est|[ée]tait)\b"
)
LISTED_IN_IT = re.compile(
    r"(?i)\b(?:defendants?|respondents?|part(?:y|ies)|names?|words|persons?)\s+(?:listed|named|contained|found|appearing|mentioned)\b"
    r"[^.;]{0,60}\bin\s+(?:his|her|the|its|their)\s+(?:[\w\u2019']+\s+)?$"
)
OWN_COSTS = re.compile(r"(?i)\s+(?:the\s+\w+\s+)?(?:its|his|her|their)\s+costs\b")
PERMISSION_FR = re.compile(
    r"(?i)\s+(?:au|aux?\s+\w+|[àa]\s+la|aux|"
    r"[àa]\s+l['\u2019])?\s*(?:\w+\s+)?(?:l['\u2019]\s*autorisation|la\s+permission|le\s+droit|"
    r"un\s+d[ée]lai|une\s+prorogation|jusqu|\d+|la\s+qualit[ée])\b"
)
CONDITION_AFTER_EN = re.compile(
    r"(?i)^\s*,?\s*(?:if\b(?!\s+any)|unless\b|where\s+there\s+(?:is|are)\b|before\s+(?:the|any|an?)\s+(?:motion|application|"
    r"proceeding|appeal)|(?:the|an)\s+appeal\s+in\s+accordance\s+with\s+section)"
)
TO_THE_REGISTRY = re.compile(
    r"(?i)^\s+(?:\w+ment\s+|forthwith\s+)?(?:au|[\u00e0a]\s+la|[\u00e0a]\s+l['\u2019]|to\s+the)\s*"
    r"(?:cabinet\s+du\s+|bureau\s+d[eu]\s+(?:l['\u2019]|la\s+)?)?(?:juge\s+en\s+chef|administrat\w+|greffe\b|greffier|"
    r"juge\s+(?:charg|responsable)|chief\s+justice|(?:office\s+of\s+the\s+)?judicial\s+administrator|registry|registrar|"
    r"case\s+management|(?:an?\s+)?assessment\s+officer)|^\s+[\u00e0a]\s+un\s+officier\s+taxateur"
)
CONDITION_AFTER_FR = re.compile(
    r"(?i)^\s*,?\s*(?:si\b(?!\s+bien)|s['\u2019]il\b|[àa]\s+moins\b|l['\u2019]appel\s+conform[ée]ment)"
)
STRUCK_FROM_LIST = re.compile(
    r"(?i)^\s+(?:as\s+(?:a\s+)?(?:part(?:y|ies)|applicants?|respondents?|defendants?|plaintiffs?)|"
    r"from\b(?!\s+the\s+(?:court\s+)?(?:record|file|registry))|(?:de|du|des)\s+la\s+(?:liste|"
    r"proc[ée]dure)|comme\s+(?:partie|d[ée]fend|demand|intim))"
)
REFUSED_TO_STRIKE = re.compile(
    r"(?i)\b(?:cannot\s+(?:say|find|conclude|agree)|not\s+(?:\w+\s+)?(?:satisfied|persuaded|"
    r"convinced|prepared))\b"
)
FROM_REGISTER = re.compile(
    r"(?i)^[^.;\n]{0,60}\b(?:from\s+the\s+(?:canadian\s+)?(?:trade-?\s?marks?\s+)?register|du\s+registre)\b"
)
IN_PART_AFTER = re.compile(
    r"(?i)\s*,?\s*(?:for\s+judicial\s+review\s*,?\s*)?(?:but\s+)?(?:only\s+)?(?:in\s+part\b|"
    r"partly\b|partially\b|en\s+partie\b|partiellement\b)"
)
EXCEPT_AFTER = re.compile(
    r"(?i)\s*,?\s*(?:with\s+costs\s*,?\s*)?(?:except\b|save\b|sauf\b|"
    r"[\u00e0a]\s+l['\u2019]exception\b)(?![^.;\n]{0,60}\b(?:costs|d[\u00e9e]pens)\b)"
)
SECOND_MATTER = re.compile(
    r"(?i)[^.;,\n]{0,60}?(?:,\s*)?\b(?:and|et)\s+(?:(?:the|this|these|its|his|her|their|le|la|les|"
    r"ce|cet|cette)\s+|l['\u2019]\s*)(?:pr[\u00e9e]sente?\s+)?(appeals?|appels?|applications?|"
    r"demandes?)(?:\s+(?:itself|themselves|for\s+judicial\s+review|"
    r"de\s+contr[\u00f4o]le\s+judiciaire|lui-m[\u00eae]me|elle-m[\u00eae]me))?\s*(?:[.,;]|with\b|"
    r"without\b|avec\b|sans\b|$)"
)
# --- how a clause is built ---
CLAUSE_BREAK = re.compile(
    r"\n+(?!(?<=[a-z,] \n)\s*[a-z]{2,}|(?<=[a-z,]\n)\s*[a-z]{2,})|;\s*|"
    r"(?<!\bMr)(?<!\bM)(?<!\bMM)(?<!\bMme)(?<!\bMrs)(?<!\bMs)(?<!\bDr)(?<!\bNo)(?<!\bno)(?<!\b"
    r"nos)(?<!\bNos)(?<!\bpara)(?<!\bparas)(?<!\bv)(?<!\bc)(?<!\bs)(?<!\bss)(?<!\bJ)(?<!\b"
    r"JJ)(?<!\bA)(?<!\bal)(?<!\bCst)(?<!\bSgt)(?<!\bCpl)(?<!\bLt)(?<!\bCol)(?<!\bCapt)(?<!\b"
    r"Insp)(?<!\bRev)(?<!\bHon)(?<!\bSt)(?<!\bSte)(?<!\bSupt)(?<!\bMessrs)(?<!\bProf)(?<!\b"
    r"Vice)(?<!\b[A-Z])\.\s+(?=[A-Z\u00c0-\u00dc\[\u201c\"(])|"
    r"(?<=\bJ)\.\s+(?=(?:The|This|These|For|In|It|As|Accordingly|Therefore|Consequently)\s)|"
    r"(?<=[a-z])\s+(?=\[\d{1,3}\]\s+(?:[A-Z\u00c0-\u00dc]))"
)
SUBORDINATE = re.compile(
    r"(?i)^\W*(?:\[?\d+[\].]?\s*)?(?:(?:and|but|therefore|accordingly|"
    r"consequently),?\s+)?(?:because|as|since|given|while|although|though|even|in|on|upon|with|"
    r"having|for|after|if|whereas|considering|despite|notwithstanding|vu|compte|puisque|comme|"
    r"[ée]tant|bien|m[êe]me|dans|pour|en|quant|attendu)\b"
)
EXCEPT_BEFORE = re.compile(
    r"(?i)^.{0,45}?\b(?:hormis|sauf|mis\s+[\u00e0a]\s+part|[\u00e0a]\s+l['\u2019]exception\s+d\w*|"
    r"to\s+the\s+limited\s+extent|except(?:\s+(?:for|as|with|to))|save(?:\s+(?:for|as|"
    r"and\s+except))|with\s+the\s+exception\s+of|apart\s+from|other\s+than)\b"
)
THE_REST = re.compile(
    r"(?i)\b(?:otherwise|remaining\s+(?:claims?|relief|requests?|heads?)|in\s+all\s+other\s+(?:respects|regards|aspects)|(?:the\s+)?(?:balance|"
    r"remainder|rest)\s+of(?!\s+(?:(?:in)?(?:convenience|hardship|probabilit)|the\s+(?:issues|arguments|evidence)))|"
    r"[àa]\s+tous\s+(?:les\s+)?autres\s+[ée]gards|autrement|sur\s+tous\s+les\s+autres\s+(?:points|"
    r"aspects)|pour\s+le\s+(?:surplus|reste)|le\s+reste\s+de)\b"
)
NEW_CLAUSE = re.compile(
    r"(?i)(?:\b(?:view|opinion|conclude|satisfied|avis|conclus|convaincue?s?)\s+(?:that|que|"
    r"qu[\u2019'])\s*(?:the|this|these|la|le|les|cette|cet|ces|l[\u2019'])\s*|(?:,|\band|\bet|"
    r"\bbut|\bmais)\s+(?:(?:therefore|accordingly|consequently|thus|hence|donc|"
    r"par\s+cons[\u00e9e]quent|en\s+cons[\u00e9e]quence),?\s+)?(?:that\s+|que\s+|"
    r"qu['\u2019])?(?:(?:the|this|these|his|her|its|their|la|le|les|cette|cet|ces)\s+|l['\u2019]\s*)?(?:present\s+|"
    r"pr[\u00e9e]sente?\s+)?|\band\s+for\s+(?:all\s+)?(?:of\s+)?(?:these|the\s+(?:above|foregoing))\s+reasons,?\s+(?:the|this|these)\s+)$"
)
NEW_SUBJECT = re.compile(
    r"(?i)(?:^|[,;]|\b(?:and|et))\s*(?:and\s+|et\s+)?(?:the|this|these|those|its|his|her|their|la|"
    r"le|les|l['\u2019]|son|sa|ses|leurs?|cette|ces?|cet)\s*(?!(?:said|same|"
    r"m[\u00ea]me)\b)(?:[\w'\u2019-]+\s+){1,7}(?:is|are|will|shall|should|must|be|est|sont|sera|"
    r"seront|doit|doivent)\s+(?:\w+ly\s+|therefore\s+|also\s+|hereby\s+|donc\s+)*(?:be\s+|"
    r"[\u00eae]tre\s+)?$"
)
COMMA = re.compile(r",(?!\s*(?:19|20)\d\d\b)(?!\s*(?:orders?|decisions?|judg\w+|rulings?)\b)(?!\d)")
THE_OTHER_ONE = re.compile(
    r"(?i)^\W*(?:whereas|while|and|but|tandis\s+que|alors\s+que|et|mais)\s+(?:the\s+(?:one|other|second|latter)s?|"
    r"celles?|celui|ceux|l['\u2019]autre|la\s+seconde|la\s+deuxi[\u00e8e]me)\s+"
    r"(?:respecting|regarding|concerning|for|in|relating|will|is|visant|relative|concernant|portant|sera|est)\b"
)
PRONOUN_SUBJECT = re.compile(
    r"(?i)\b(?:it|they|the\s+same|elles?|ils?|celle-ci|celui-ci)\s+(?:(?:is|are|will|must|should|"
    r"shall|be|all|both|therefore|accordingly|also|hereby|est|sont|sera|seront|doit|doivent|"
    r"devrait|donc|[\u00eae]tre|\w+ly)\s+)+$"
)
HELPER_VERBS = re.compile(
    r"(?i)^\s*(?:(?:is|are|be|should|must|will|shall|also|therefore|hereby|accordingly|thus|"
    r"devrait|devraient|devra|doit|doivent|sera|seront|est|sont|soit|soient|donc|"
    r"[\u00eae]tre)\s*)+$"
)
APPEALING_IT = re.compile(
    r"(?i)\s+(?:appealing|challenging)\s+[^,;]{0,80}\b(?:is|are|will\s+be|should\s+be|"
    r"must\s+be)\s+(?:\w+ly\s+)?$"
)
MAIN_VERB_AT_END = re.compile(
    r"(?i)(?:,\s*|\b(?:denied|decided|determined|disposed\s+of|granted|dismissed|heard|rendered|"
    r"made|concluded|completed)\s+)(?:is|be|are)\s+(?:hereby\s+)?$"
)
COSTS_LEAD = re.compile(
    r"(?i)(?:\bwith|\bwithout|\bno|\bplus|\bpayable|\bas\s+to|\bavec|\bsans|\bavec\s+les|\baux?|"
    r"\bincluding|\bbear)\s+(?:the\s+|its\s+|their\s+|his\s+|her\s+|no\s+|les\s+|any\s+)?$"
)
REQUEST_WORD = re.compile(r"(?i)(?:applications?|motions?|requests?|requ[êe]tes?|demandes?)\b")
QUESTION_CERTIFIED = re.compile(
    r"(?i)(?:,|\band\b|\bet\b)[^,;:]{0,60}\bquestions?\b[^:?]{0,120}:|(?:,|\band\b|"
    r"\bet\b)[^,;:]{0,40}\bcertif\w+[^:?]{0,80}\bquestions?\b[^:?]{0,120}:"
)

PROCEEDINGS = ("jr", "app", "action", "appeal", "motion")
RESULT = {"A": "A", "D": "D", "M": "M", "NA": "D", "ND": "A", "SA": "SA", "RB": "RB", "AF": "AF"}


@dataclass
class Ruling:
    matter: str  # what is ruled on (see vocabulary.py)
    result: str  # A granted, D dismissed, M in part, SA set aside, RB sent back, AF upheld
    start: int  # the ruling verb in the text
    end: int
    clause: str
    clause_start: int
    # "I dismissed the motion at the hearing": the judge's own ruling, told in the past
    told_late: bool = False
    is_request: bool = False  # the matter is named as an application, a motion or a request
    words: str = ""  # the words that name the matter

    @property
    def before(self) -> str:
        """The clause up to the ruling verb."""
        return self.clause[: self.start - self.clause_start]

    @property
    def verb(self) -> str:
        return self.clause[self.start - self.clause_start : self.end - self.clause_start]

    @property
    def after(self) -> str:
        """The clause after the ruling verb."""
        return self.clause[self.end - self.clause_start :]


def clauses(text: str, start: int, end: int) -> Iterator[tuple[int, int]]:
    position = start
    for match in CLAUSE_BREAK.finditer(text, start, end):
        if match.start() > position:
            yield position, match.start()
        position = match.end()
    if end > position:
        yield position, end


def find_rulings(text: str, start: int, end: int, lang: str = "en", strict: bool = False) -> list[Ruling]:
    """Every ruling in text[start:end]. strict (for the reasons, not the order) also drops loosely worded ones."""
    vocabulary = ENGLISH if lang == "en" else FRENCH
    found: list[Ruling] = []
    for clause_start, clause_end in clauses(text, start, end):
        clause = text[clause_start:clause_end]
        if clause.rstrip().endswith("?") or text[clause_end : clause_end + 1] == "?":
            # "... is allowed, and the following question is certified: Is there ...?": keep what stands before
            question = QUESTION_CERTIFIED.search(clause)
            if not question:
                continue
            clause = clause[: question.start()]
        if len(clause) < 8:
            continue
        verbs = vocabulary.verbs(clause)
        if verbs:
            _ClauseReader(text, clause_start, clause, verbs, lang, strict, found).read()
    return found


@dataclass
class _Verb:
    """One ruling verb of a clause and the words around it."""

    kind: str
    start: int
    end: int
    word: str
    before: str  # the whole clause before the verb
    since: str  # only the part since the previous ruling verb
    after: str  # the whole clause after the verb
    room: int  # how far the next ruling verb is

    def near(self, reach: int) -> str:
        """The words after the verb, up to `reach` and not past the next ruling verb."""
        return self.after[: min(self.room, reach)]


class _ClauseReader:
    """Reads one clause, ruling verb by ruling verb, and adds what the court rules to `found`."""

    def __init__(
        self,
        text: str,
        start: int,
        clause: str,
        verbs: list[Hit],
        lang: str,
        strict: bool,
        found: list[Ruling],
    ):
        self.text, self.start, self.clause, self.verbs = text, start, clause, verbs
        self.lang, self.strict, self.found = lang, strict, found
        self.vocabulary = ENGLISH if lang == "en" else FRENCH
        self.lead = self._lead_in()
        self.matters = self._matters()
        self.previous = 0  # the end of the ruling verb read before
        self.last: Hit | None = None  # the matter of the ruling read before
        self.used: set[Hit] = set()
        # the end of a verb that hung on "to": "to strike the claim and dismiss"
        self.infinitive: int | None = None

    def read(self) -> None:
        for i in range(len(self.verbs)):
            verb = self._verb(i)
            if self._only_looks_like_a_ruling(verb):
                continue
            if verb.kind == "G":
                self._read_noun_form(verb)
            else:
                self._read_verb(verb, is_last=i == len(self.verbs) - 1)

    def _lead_in(self) -> int:
        """The length of an opening such as "THE COURT ORDERS that"."""
        match = ORDER_LEAD_IN.match(self.clause)
        lead = match.end() if match else 0
        first = self.verbs[0]
        return 0 if first.start < lead and first.key != "G" else lead

    def _matters(self) -> list[Hit]:
        """What the clause names, without the costs that only come with a ruling ("with costs")."""
        return [
            hit
            for hit in self.vocabulary.matters(self.clause)
            if hit.start >= self.lead
            and not (
                hit.key == "costs"
                and COSTS_LEAD.search(self.clause[max(0, hit.start - 14) : hit.start])
                and not re.match(
                    r"(?i)\s+(?:is|are|was|were|will|shall|should|ne\s+(?:sera|seront|sont))\b",
                    self.clause[hit.end :],
                )
            )
        ]

    def _verb(self, i: int) -> _Verb:
        start, end, kind = self.verbs[i]
        next_start = self.verbs[i + 1].start if i + 1 < len(self.verbs) else len(self.clause)
        return _Verb(
            kind,
            start,
            end,
            self.clause[start:end],
            self.clause[:start],
            self.clause[self.previous : start],
            self.clause[end:],
            next_start - end,
        )

    def _add(self, matter: str, result: str, verb: _Verb, is_request: bool = False, words: str = "") -> None:
        place = (self.start + verb.start, self.start + verb.end)
        self.found.append(
            Ruling(matter, result, *place, self.clause, self.start, is_request=is_request, words=words)
        )

    def _last_found_here(self) -> Ruling | None:
        """The ruling read just before, if it stands in this same clause."""
        return self.found[-1] if self.found and self.found[-1].clause_start == self.start else None

    def _only_looks_like_a_ruling(self, verb: _Verb) -> bool:
        kind, word, before, after = verb.kind, verb.word, verb.before, verb.after
        if NOT_A_RULING.match(word + " " + after[:60].lstrip()):
            return True
        if re.match(r"(?i)successful$", word) and re.match(
            r"(?i)\s+(?!in\b|on\b|and\b|with\b|against\b|as\b|for\b|to\b|or\b|but\b|at\b|before\b|"
            r"because\b|only\b|under\b|party|parties)[a-z]+",
            after,
        ):
            return True  # "a successful claimant"
        if kind == "SA" and re.match(
            r"(?i)\s+(?:is|be|are)\s+(?:hereby\s+)?(?:dismissed|allowed|granted|rejected)\b", after
        ):
            return True  # "the application to set aside is dismissed"
        if self.lang == "fr" and re.search(
            r"(?i)\b(?:a|est|sont|ont|doit|peut)-(?:t-)?(?:il|elle|ils|elles|on)\b", before
        ):
            return True  # a question: "la demande doit-elle ..."
        if re.match(r"(?i)maint", word) and re.match(
            r"(?i)\s+(?:en\s+(?:d[\u00e9e]tention|vigueur|l['\u2019][\u00e9e]tat)|in\s+(?:accordance|"
            r"confiden)|on\s+(?!the\s+regist)|as\s+|by\s+|at\s+|confiden)",
            after,
        ):
            return True  # "maintained in detention"
        if (
            kind == "AF"
            and re.match(r"(?i)confirm", word)
            and re.match(r"(?i)\s+(?:that|the\s+(?:agreement|following)|qu|l['\u2019]entente)\b", after)
        ):
            return True  # "confirms that ..."
        if (
            self.lang == "en"
            and re.match(r"(?i)(?:not|never)\s", word)
            and re.search(r"(?i)\b(?:did|does|do|could|had)\s+$", before)
            and not re.search(r"(?i)\b(?:I|we)\s+(?:do|does)\s+$", before)
            and re.search(
                r"(?i)(?:grant|allow|accept|dismiss|refuse|deny|strike|quash|remit|refer|reject)$", word
            )
        ):
            return True  # "the Board did not accept"
        if kind == "RB" and re.search(r"(?i)\bcop(?:y|ies)\s+of\b[^,;]*$", verb.since):
            return True
        if re.match(r"(?i)\W*otherwise,?\s+the\s+court\s+will\b", self.clause):
            return True  # "if the pardon is obtained by June 15 ... Otherwise, the Court will dismiss the application"
        if re.match(
            r"(?i)\s+(?:the|these|this|his|her|its|their|all)\s+(?:[\w'\u2019-]+\s+){1,6}to\s+be\s+"
            r"(?:consolidated|heard|set\s+down|amended)\b",
            after,
        ):
            return True  # "allowing the ten applications to be consolidated and heard together"
        if TO_START_A_CASE.match(after):
            return True  # "will not be allowed to institute further proceedings"
        if re.match(r"(?i)not\b", word) and re.search(
            r"(?i)\bshould\s+(?:an?|any|such|the|this)\s+(?:\w+\s+){1,3}$", before
        ):
            return True  # "... should the stay not be granted"
        if verb.word and re.search(
            r"(?i)\bshould\s+(?:an?|any|such|the|this)\s+(?:\w+\s+){1,3}(?:not\s+)?be\s+$", before
        ):
            return True  # "should an injunction be granted, ..."
        if re.search(
            r"(?i)\bcosts\s+(?:of|on|for)\s+(?:this|the|these|both|its|his|her)\s+(?:\w+\s+)?"
            r"(?:motions?|applications?|appeals?|actions?)\s+(?:is|are|be|will\s+be|shall\s+be)\s+(?:hereby\s+)?$",
            before,
        ):
            return True  # "the costs of this motion are granted to the plaintiff"
        if kind == "AF" and re.search(r"(?i)\bquestions?\b[^.;]{0,60}\bcertif", before):
            return True  # "the determination that no question should be certified is confirmed"
        if NOT_AS_A_RULING.match(after):
            return True  # "j'accorde moins de poids à cet argument"
        if (
            NOT_DONE.search(before)
            or OF_THE_BILL_OF_COSTS.search(self.clause)
            or self._is_a_request_about_costs()
        ):
            return True
        if re.match(r"(?i)granted$", word) and re.search(
            r"(?i)\b(?:procedure|powers?|authority)\s+$", before
        ):
            return True  # "a grievance procedure granted under the collective agreement"
        if re.search(
            r"(?i)\bstay\w*\b[^.;]{0,60}\b(?:operation|effect|execution)\b[^.;]{0,30}\bof\s+this\s+(?:judge?ment|order)\b|"
            r"\b(?:sursis|suspen\w+|surseoir)[^.;]{0,90}\bdu\s+pr[\u00e9e]sent\s+jugement\b",
            before,
        ):
            return True  # "the motion for an order staying the operation of this judgment is dismissed"
        if re.search(r"(?i)\bany\s+(?:orders?|judge?ments?|leave)\s+$", before):
            return True  # "contrary to any order granted by the court"
        if re.search(
            r"(?i),\s*(?:says?|argues?|submits?|contends?)\s+(?:the|counsel|mr|ms)\b[^,.;]{0,60},", before
        ):
            return True  # "not having pleaded facts, says the Crown, such an action cannot succeed"
        if IN_DEFAULT.search(before):
            return True  # "in default of which the action shall be dismissed"
        return (
            kind == "D"
            and bool(re.match(r"(?i)fail", word))
            and bool(re.search(r"(?i)\b(?:bound|doomed|destined|likely|certain)\s+to\s+$", before))
        )

    # --- "an order dismissing the application" ---

    def _is_a_request_about_costs(self) -> bool:
        """The sentence before speaks of costs: "This request is denied", "The claim ... is denied as ..."."""
        ahead = self.text[max(0, self.start - 350) : self.start]
        if self.lang == "fr":
            return bool(
                re.match(r"(?i)^\W*(?:\[?\d+\]?\W*)?cette\s+demande\s+est\b", self.clause)
                and re.search(r"(?i)\bd[\u00e9e]pens\b", ahead)
            )
        return bool(
            re.match(r"(?i)^\W*the\s+claims?\s+(?:as|for)\b", self.clause)
            and re.search(r"(?i)\bbill\s+of\s+costs\b", ahead)
        )

    def _read_noun_form(self, verb: _Verb) -> None:
        if re.match(
            r"(?i)\W*(?:\d+\W+)?(?:if|unless|failing|should|in\s+the\s+event|si|\u00e0\s+d\u00e9faut|"
            r"faute)\b",
            self.clause,
        ):
            return
        if self.lang == "fr":
            self._read_noun_form_fr(verb)
            return
        if re.match(r"(?i)order", verb.word):  # "orders the dismissal of the application"
            self._add_noun_form(verb, "D", reach=60)
            return
        if re.search(
            r"(?i)\b(?:set(?:ting)?\s+aside|vary(?:ing)?|reconsider(?:ing)?|rescind(?:ing)?|"
            r"amend(?:ing)?)\s+(?:the|this|that|an?|my|his|her)\s+(?:[\w'\u2019]+\s+){0,3}(?:order|"
            r"judge?ment|decision)s?\s+$",
            verb.before,
        ):
            return  # "to set aside the order dismissing ..."
        if (
            ASKED_ORDER_EN.search(verb.since)
            and not I_WILL_ORDER.search(verb.since)
            or re.search(
                r"(?i)\bdate\s+of\s+(?:the\s+)?(?:order|judge?ment)\s+$|\beither\s+$|"
                r"\border\s+\w+ing\s+or\s+$",
                verb.since,
            )
        ):
            return
        if re.match(r"(?i)granting", verb.word) and re.match(
            r"(?i)\s+(?:the\s+\w+\s+)?leave\b[^.;]{0,80}\bjudicial\s+review\b", verb.after
        ):
            self._add("leaveapp", "A", verb)
            self.previous = verb.end
            return
        if not re.search(r"(?i)\b(?:orders?|judge?ment)\b[^.;]{0,70}$|\b(?:in|am|by)\s+$", verb.since):
            return
        if (
            re.search(r"(?i)\b(?:in|by)\s+$", verb.since)
            and not re.match(r"(?i)\s+(?:this|the\s+present)\b", verb.after)
            and not re.search(
                r"(?i)\b(?:I|we)\s+(?:would\s+|will\s+)?(?:choose|exercise|allow|grant|"
                r"dismiss)\b[^.;]{0,80}\bby\s+$",
                verb.since,
            )
        ):
            return
        if re.match(
            r"(?i)[^.;]{0,160},?\s+(?:is|be|are)\s+(?:hereby\s+)?(?:quashed|set\s+aside|vacated|"
            r"rescinded)\b",
            verb.after,
        ):
            return  # "that order, dismissing the application for delay, is quashed"
        ahead = self.text[max(0, self.start - 900) : self.start]
        if re.match(r"(?i)\W*\w{1,3}\)\s+an?\s+order\s", self.clause) and re.search(
            r"(?i)\brequests?\s+for\s*:", ahead
        ):
            return  # "the motion is dismissed with respect to the requests for: (a) an order staying ..."
        word = verb.word.lower()
        if word.startswith(("gr", "al")):
            result = "A"
        elif word.startswith(("qu", "se")):
            result = "SA"
        elif word.startswith(("rem", "ref")) and not word.startswith("refus"):
            result = "RB"
        else:
            result = "D"
        self._add_noun_form(verb, result, reach=110, in_part_of=("A", "D"), quash_ends_appeal=True)

    def _read_noun_form_fr(self, verb: _Verb) -> None:
        if re.match(
            r"(?i)[^.;]{0,160},?\s+(?:est|soit|sont)\s+(?:par\s+les\s+pr\u00e9sentes\s+)?(?:annul|"
            r"infirm|cass)\w+",
            verb.after,
        ):
            return  # "l'ordonnance en question, rejetant la demande ..., est annul\u00e9e"
        if ASKED_ORDER_FR.search(verb.since):
            return
        if not re.match(r"(?i)ordonne|propose", verb.word) and not re.search(
            r"(?i)\b(?:ordonnance|jugement|ordonne|statue|propose)\b[^.;]{0,70}$", verb.since
        ):
            return
        word = verb.word.lower()
        if re.search("accue|accord", word):
            result = "A"
        elif "annul" in word:
            result = "SA"
        elif "renvoy" in word:
            result = "RB"
        else:
            result = "D"
        self._add_noun_form(verb, result, reach=110, in_part_of=("D",))

    def _add_noun_form(
        self,
        verb: _Verb,
        result: str,
        reach: int,
        in_part_of: tuple[str, ...] = (),
        quash_ends_appeal: bool = False,
    ) -> None:
        """The matter follows the noun form, within `reach` characters."""
        matter = next((hit for hit in self.matters if verb.end <= hit.start < verb.end + reach), None)
        if not matter:
            return
        if result in in_part_of and IN_PART_AFTER.match(self.clause[matter.end :]):
            result = "M"
        if quash_ends_appeal and matter.key == "appeal" and result == "SA":
            result = "D"
        self._add(matter.key, result, verb)
        self.last = matter
        self.used.add(matter)
        self.previous = verb.end

    # --- "the application is dismissed", "I would allow the appeal" ---

    def _read_verb(self, verb: _Verb, is_last: bool) -> None:
        if is_last and self._closes_long_sentence(verb):
            self.previous = 0
            verb.since = ""
            self.used.discard(self.matters[0])
        if self._is_history_or_wish(verb):
            return
        ahead, after = self._matters_around(verb)
        found = self._subject(verb, ahead, after)
        if found is False:
            return
        subject: Hit | None = found or None
        subject_ahead = subject in ahead if subject else False
        if (
            subject
            and not subject_ahead
            and subject in after
            and re.match(r"(?i)maintain|maintenu", verb.word)
        ):
            subject = None
        if subject_ahead and re.match(r"(?i)maintain|maintenu", verb.word):
            if re.match(
                r"(?i)(?:stays?|sursis|injunctions?|injonctions?)$", self.clause[subject.start : subject.end]
            ):
                # a stay already in place stays in place: not a ruling on a request
                self.previous = verb.end
                self.last = subject
                return
        if subject and not subject_ahead and subject is self.last:
            if verb.kind in ("SA", "RB", "AF") and re.search(
                r"(?i)\b(?:the|this|these|la|le|les|l['\u2019]|ces?|cette)\s*\w+", verb.since
            ):
                subject = None
            elif NEW_SUBJECT.search(verb.since):
                # ", the third party notice will be struck out": a new subject, not the one before
                subject = None
        if self.lang == "en" and re.match(r"(?i)succe", verb.word) and subject in after and not subject_ahead:
            return  # "given that they are successful in the appeal": a person succeeds, not the appeal
        if subject and subject in after:
            self.used.add(subject)
        matter = self._matter(verb, subject, ahead, after, subject_ahead)
        ruled = self._result(verb, subject, subject_ahead, matter)
        if not ruled:
            return
        matter, result, words = ruled
        is_request = bool(subject and REQUEST_WORD.match(self.clause[subject.start : subject.end]))
        self._add(matter, result, verb, is_request=is_request, words=words)
        if subject and subject.start >= verb.end and result in ("A", "D"):
            if matter in ("motion", "side", "ext", "cross", "leaveapp"):
                # "I would dismiss the motion and the appeal"
                second = SECOND_MATTER.match(self.clause[subject.end :])
                if second:
                    name = "appeal" if re.match(r"(?i)app(?:eal|el)", second.group(1)) else "app"
                    self._add(name, result, verb, is_request=True, words=second.group(1))
        if subject_ahead and matter in ("motion", "side", "ext") and APPEAL_TOO.search(verb.before):
            self._add("appeal", result, verb, is_request=True, words="appeal")
        self.last = subject or self.last
        self.previous = verb.end

    def _closes_long_sentence(self, verb: _Verb) -> bool:
        """ "that the application for ... until ..., is denied": the main verb of a long order sentence."""
        first = self.matters[0] if self.matters else None
        if self.strict or not first or first.key not in (*PROCEEDINGS, "leaveapp"):
            return False
        if first.start >= 60 + self.lead or not MAIN_VERB_AT_END.search(verb.before):
            return False
        earlier = self._last_found_here()
        return not (earlier and earlier.is_request)

    def _is_history_or_wish(self, verb: _Verb) -> bool:
        """The verb tells what someone else decided, what a party asks, or what holds only until something else."""
        until = UNTIL.search(verb.since)
        if until and not re.search(
            r",\s+(?:will|shall|is|are|must|should)\s+(?:therefore\s+|also\s+|accordingly\s+|"
            r"hereby\s+)*(?:be\s+)?$|\buntil\s+(?:the\s+)?(?:expiry|expiration)\s+of\s+[^;]{0,120}\d\)?\s+(?:is|be)\s+(?:hereby\s+)?$|"
            r"\bvalid\s+until\b[^;]{0,160}\s(?:is|be)\s+(?:hereby\s+)?$",
            verb.since,
        ):
            waits_for = re.match(r"(?i)pending|en\s", until.group(0)) and any(
                hit.key in ("motion", "app", "jr")
                and self.previous <= hit.start < self.previous + until.start()
                for hit in self.matters
            )
            if not waits_for:
                return True
        if (
            re.match(r"(?i)set\s+aside$|quashed$|annul", verb.word)
            and re.search(r"(?i)\b(?:to\s+have|for\s+an\s+order|to\s+get|faire)\b[^.;]{0,140}$", verb.since)
            and not re.search(r"(?i)\b(?:is|are|be|est|soit|sera)\s+(?:\w+\s+)?$", verb.since)
        ):
            return True
        if self.lang == "en" and self._shares_the_infinitive(verb):
            self.infinitive = verb.end
            return True
        if self._is_history(verb):
            if re.search(r"(?i)(?<!refuse )(?<!decline )\bto\s+$", verb.before):
                self.infinitive = verb.end
            return True
        if self.lang == "en" and not self.lead:
            if WISH_LOOSE_EN.search(verb.since) and not FINITE_VERB_EN.search(verb.since):
                return True
        wish, court_speaks = (WISH_EN, COURT_SPEAKS_EN) if self.lang == "en" else (WISH_FR, COURT_SPEAKS_FR)
        return bool(
            wish.search(verb.since)
            and not court_speaks.search(verb.since)
            and not re.search(
                r"(?i)\bfor\s+(?:these|the\s+(?:above|foregoing|following))\s+reasons|\baccordingly\b|"
                r"\btherefore\b|\bI\s+would\b|\bpour\s+ces\s+motifs\b",
                verb.since[-160:],
            )
        )

    def _shares_the_infinitive(self, verb: _Verb) -> bool:
        """ "the motion to strike the claim and dismiss the action": the second verb hangs on the same "to"."""
        if (
            self.infinitive is None
            or not re.search(r"(?i)(?:\band|\bor|,)\s+(?:to\s+)?$", verb.before)
            or not ACTIVE_VERB_EN.match(verb.word)
        ):
            return False
        if re.search(
            r"(?i)\b(?:is|are|will|shall|would|must|should|I|we|court)\b",
            self.clause[self.infinitive : verb.start],
        ):
            return False
        first = re.match(r"\s+(?:the|this)\s+(\w+)", self.clause[self.infinitive :])
        second = re.match(r"\s+(?:the|this)\s+(\w+)", verb.after)
        return not (first and second and first.group(1) == second.group(1))

    def _is_history(self, verb: _Verb) -> bool:
        guard = (HISTORY_EN if self.lang == "en" else HISTORY_FR).search(verb.before[-45:])
        if not guard:
            return False
        if self.lang == "fr":
            return not COURT_OPINION_FR.search(verb.before)
        if FOR_THESE_REASONS.search(verb.before) or re.search(r"(?i)\bcannot\s+but\s+$", verb.before):
            return False
        if re.search(
            r"(?i)\b(?:propose|proposes|decided|have\s+decided|is|are|agree|ought|inclined|obliged|of\s+(?:the|a)\s+(?:view|opinion)|"
            r"compelled|constrained|bound|have|has|needs?|am\s+going|(?:choice|option|alternative)\s+but|"
            r"cannot\s+help\s+but|(?:it\s+is|it\s+would\s+be)\s+(?:(?:\w+ly|most|therefore|also|thus|"
            r"more|both)\s+)*(?:necessary|appropriate|proper|just)|\b(?:order|judgment)\s+(?:shall|"
            r"will)\s+(?:issue|go|be\s+(?:issued|made)))\s+to\s+(?:be\s+)?$|(?:orders?|"
            r"orders?\s+and\s+adjudges?|adjudges?|declares?|judgment\s+is)\s+that\s*:?\s*$",
            verb.before,
        ):
            return False
        # an order may say "that the application is dismissed"
        in_order = (
            not self.strict
            and not re.search(r"(?i)\b(?:was|were|had|has|have|been|est|a)\b", guard.group(0))
            and re.search(r"(?i)\bthat\b", guard.group(0))
            and re.search(r"(?i)\b(?:is|are|be)\s+$", guard.group(0))
        )
        return not in_order

    def _matters_around(self, verb: _Verb) -> tuple[list[Hit], list[Hit]]:
        """What is named between the previous ruling verb and this one, and what is named just after it."""
        ahead = [
            hit
            for hit in self.matters
            if self.previous <= hit.start and hit.end <= verb.start and hit not in self.used
        ]
        while len(ahead) > 1 and TIME_LIMIT.search(self.clause[self.previous : ahead[0].start]):
            ahead = ahead[
                1:
            ]  # "the stay is allowed until the application is decided and the motion ... is dismissed"
        if len(ahead) > 1 and SUBORDINATE.match(self.clause[self.previous : verb.start]):
            commas = [m.start() for m in COMMA.finditer(self.clause, self.previous, verb.start)]
            comma = commas[-1] if commas else -1
            late = [hit for hit in ahead if hit.start > comma]
            if comma > 0 and late:
                ahead = late
        reach = min(verb.end + verb.room, verb.end + 110)
        aside = RELATIVE_CLAUSE.search(self.clause, verb.end, reach)
        reach = aside.start() if aside else reach
        return ahead, [hit for hit in self.matters if verb.end <= hit.start < reach]

    def _subject(self, verb: _Verb, ahead: list[Hit], after: list[Hit]) -> Hit | None | bool:
        """The matter this verb rules on, None if it is not named, False if the verb is no ruling after all."""
        inside = []  # "grant the application in part": the matter stands inside the words of the verb
        if verb.kind in ("M", "SA"):
            allowed = PROCEEDINGS + (("decision", "none") if verb.kind == "SA" else ())
            inside = [
                hit
                for hit in self.matters
                if verb.start <= hit.start and hit.end <= verb.end and hit.key in allowed
            ]
        nearest = after[0] if after else (ahead[-1] if ahead else None)
        if self.last and THE_OTHER_ONE.match(verb.since):
            return self.last  # "one motion is dismissed, whereas the other one is granted"
        sets_aside = self.lang == "en" and bool(re.match(r"(?i)set\s+aside$", verb.word))
        if inside:
            after[:] = after or inside
            subject = inside[0]
        elif self.lang == "en" and ACTIVE_VERB_EN.match(verb.word) and not sets_aside:
            if not COURT_ACTS_EN.search(verb.before[-60:]) and not self._continues_a_list(verb, after):
                return False
            if not after and self.strict:
                return False
            subject = nearest
        elif (
            sets_aside
            and re.match(r"(?i)\s+(?:the|this|these|his|her|their|its|both)\b", verb.after)
            and after
        ):
            subject = after[0]
        elif self.lang == "fr" and _is_active_fr(verb.word):
            subject = nearest
        elif ahead:
            subject = ahead[0]
        elif self.last:
            subject = self.last
        elif after and after[0].start - verb.end < 60:
            # not "... is dismissed and the decision ...": there a new clause starts
            between = self.clause[verb.end : after[0].start + 1]
            subject = (
                None
                if re.search(
                    r"(?i)(?:,|\band\b|\bet\b)\s*(?:that\s+|qu\w*['\u2019]?\s*)?(?:the|this|these|la|le|"
                    r"les|l['\u2019]|cette|ces?|cet)\b",
                    between,
                )
                else after[0]
            )
        else:
            subject = None
        return self._better_subject(verb, subject, ahead)

    def _continues_a_list(self, verb: _Verb, after: list[Hit]) -> bool:
        """ "dismiss X's appeal for 1995, allow in part Y's appeal": the next verb of the same list."""
        earlier = self._last_found_here()
        return bool(
            earlier
            and ACTIVE_VERB_EN.match(earlier.verb)
            and re.search(r",\s*(?:and\s+)?$", verb.before)
            and after
        )

    def _better_subject(self, verb: _Verb, subject: Hit | None, ahead: list[Hit]) -> Hit | None:
        """The first matter named is not always the one ruled on."""
        minor = ("cert", "decision", "matter", "foreign", "side", "ext", "costs")
        if subject and len(ahead) > 1 and subject is ahead[0] and subject.key in minor:
            better = [
                hit
                for hit in ahead
                if hit.key in PROCEEDINGS
                and (
                    subject.key == "costs"
                    or NEW_CLAUSE.search(self.clause[max(self.previous, hit.start - 40) : hit.start])
                )
                and (
                    subject.key == "cert"
                    or HELPER_VERBS.match(self.clause[hit.end : verb.start])
                    or APPEALING_IT.match(self.clause[hit.end : verb.start])
                )
            ]
            if better:
                subject = better[-1]
        # "cannot be considered a clear winner under this motion, no costs are allowed"
        if (
            subject
            and ahead
            and ahead[-1].key in ("costs", "side")
            and subject is not ahead[-1]
            and subject in ahead
        ):
            between = self.clause[subject.end : ahead[-1].start]
            if (
                HELPER_VERBS.match(self.clause[ahead[-1].end : verb.start])
                and re.search(
                    r"(?i)(?:,|\b(?:and|et|or))\s*(?:(?:no(?:\s+further|\s+other)?|the|its|their|"
                    r"aucuns?|les)\s+)?$",
                    between,
                )
                and re.search(r"(?i)\bno\s+(?:further\s+|other\s+)?$|\baucuns?\s+$", between)
            ):
                subject = ahead[-1]
        if (
            self.last
            and self.last.key in PROCEEDINGS
            and re.search(r"(?i)\band\s+(?:is\s+|are\s+)?otherwise\s+$", verb.since)
        ):
            if subject is None or subject.key in ("side", "cert", "ext", "costs"):
                subject = self.last  # "the motion is granted in part and otherwise dismissed"
        return subject

    def _matter(
        self, verb: _Verb, subject: Hit | None, ahead: list[Hit], after: list[Hit], subject_ahead: bool
    ) -> str:
        """The kind of matter ruled on, once the words around it are taken into account."""
        matter = subject.key if subject else "none"
        if (
            self.lang == "fr"
            and verb.kind in ("A", "NA")
            and re.match(
                r"(?i)(?:ne?\s*['\u2019]?\s*)?(?:sera\s+|est\s+|serait\s+)?(?:pas\s+)?accord", verb.word
            )
        ):
            # "les dépens sont accordés", "accorder les dépens"
            costs_follow = any(
                hit.key == "costs"
                and not re.search(
                    r"(?i)\b(?:avec|sans)\s+(?:[\w\u2019\']+\s+){0,5}$", self.clause[verb.end : hit.start]
                )
                for hit in after
            )
            if (
                costs_follow
                and subject in after
                or ahead
                and ahead[-1].key == "costs"
                or re.match(
                    r"(?i)\s+(?:(?:aucune?s?|pas|de|les|ses|leurs)\s+){0,3}(?:d[ée]pens|frais)\b", verb.after
                )
            ):
                matter = "costs"
        if matter == "none" and verb.kind in ("A", "D", "M") and PRONOUN_SUBJECT.search(verb.since):
            matter = self._what_it_stands_for() or matter
        if verb.kind == "D" and subject and subject.key == "action" and subject_ahead and len(ahead) > 1:
            # "in the action: the affidavit is struck"
            if (
                ahead[-1].key == "side"
                and re.search(
                    r"(?i)(?:\(\w{1,3}\)|[:,])\s*(?:the\s+|le\s+|les\s+)?(?:\w+\s+)?$",
                    self.clause[self.previous : ahead[-1].start],
                )
                and HELPER_VERBS.match(
                    re.sub(r"^\W*(?:\d+\W*)*", "", self.clause[ahead[-1].end : verb.start]) or "x"
                )
            ):
                matter = "side"
        if matter == "action" and verb.kind == "D" and subject_ahead:
            if LISTED_IN_IT.search(self.clause[self.previous : subject.start]):
                return "side"  # "the three defendants listed in the statement of claim are struck out"
        if verb.kind == "A" and OWN_COSTS.match(verb.after):
            return "costs"  # "the band should be granted its costs"
        if verb.kind == "A" and (PERMISSION_EN if self.lang == "en" else PERMISSION_FR).match(verb.after):
            # "is granted leave to ...", but a stay may be granted "until" or "for" something
            if not (
                subject
                and re.search(
                    r"(?i)\b(?:stay|sursis|injunction|injonction)",
                    self.clause[max(0, subject.start - 40) : verb.start],
                )
            ):
                matter = "side"
        return matter

    def _what_it_stands_for(self) -> str | None:
        """ "This application is without merit. Accordingly, it is dismissed.": what "it" stands for."""
        start = max(0, self.start - 500)
        start = max(start, self.text.rfind("\n", start, self.start) + 1)
        for a, b in reversed(list(clauses(self.text, start, self.start))[-2:]):
            named = [hit.key for hit in self.vocabulary.matters(self.text[a:b]) if hit.key != "costs"]
            if named:
                return named[0] if named[0] in PROCEEDINGS else None
        return None

    def _result(
        self, verb: _Verb, subject: Hit | None, subject_ahead: bool, matter: str
    ) -> tuple[str, str, str] | None:
        """(matter, result, words that name the matter), or None if the verb is no ruling after all."""
        kind = verb.kind
        if kind == "A" and re.search(
            r"(?i)\bno\s+(?!(?:other\s+)?(?:choice|option|alternative|difficulty|"
            r"hesitation)\b)(?:\w+\s+){0,4}$|\baucune?\s+(?:\w+\s+){0,4}$",
            verb.since[-60:],
        ):
            kind = "NA"  # "no relief is granted"
        result = RESULT[kind]
        words = self.clause[subject.start : subject.end] if subject else ""
        strikes = bool(re.match(r"(?i)str|radi", verb.word))
        if kind == "ND" and re.search(r"(?i)str(?:uck|ike)|radi", verb.word):
            matter, result, words = "motion", "D", "not struck"
        if kind == "AF" and re.match(r"(?i)restore|r[ée]tabli", verb.word):
            result = "SA"  # the first decision is restored: the one under review falls
        if (
            self.lang == "fr"
            and re.match(r"(?i)renvoie$", verb.word)
            and not re.match(
                r"(?i)\s+(?:(?:[^\s,.;]+\s+){0,2}(?:l['\u2019]\s*|la\s+|le\s+|les\s+|cette\s+|"
                r"ces?\s+)?(?:pr[ée]sente\s+)?(?:affaire|demande|dossier|question|cause|plainte|cas|appel|"
                r"r[ée]clamation|grief)|devant|[àa]\s+une?\b)",
                verb.after,
            )
        ):
            return None  # "renvoie à ...": refers to, does not send back
        near = verb.near(60)
        if (CONDITION_AFTER_EN if self.lang == "en" else CONDITION_AFTER_FR).match(near):
            return None
        if kind == "RB" and TO_THE_REGISTRY.match(verb.near(90)):
            return None  # sent to the court's own office to set a date or name a judge
        if kind == "D" and strikes and FROM_REGISTER.match(near):
            matter, result = "decision", "SA"
        if kind in ("D", "SA") and strikes and STRUCK_FROM_LIST.match(near):
            matter = "side"

        follows = subject is not None and subject.start >= verb.end
        proceeding = matter in PROCEEDINGS
        if result in ("A", "D") and (
            self._limited_before(verb, subject, subject_ahead and proceeding, proceeding, result)
            or follows
            and (
                IN_PART_AFTER.match(self.clause[subject.end :])
                or EXCEPT_AFTER.match(self.clause[subject.end :])
            )
        ):
            result = "M"
        if result == "A" and re.match(r"(?i)maint", verb.word) and matter in ("decision", "none", "matter"):
            result = "AF"
        earlier = self._last_found_here()
        if strikes and subject and subject is self.last and earlier:
            if earlier.matter == "motion" and earlier.result == "A":
                matter = "side"
        if result in ("A", "D") and self._limited_after(verb, near, subject, subject_ahead, matter, result):
            result = "M"
        if result in ("SA", "AF") and IN_PART_AFTER.match(near):
            self._add("decision", "SA" if result == "AF" else "AF", verb)
        if result == "SA":
            matter, result = self._what_is_set_aside(verb, subject, subject_ahead, matter)
        if (
            result == "AF"
            and re.match(r"(?i)maint", verb.word)
            and re.search(r"(?i)\b(?:only|seulement|uniquement)\b", verb.after)
        ):
            self._add("decision", "SA", verb)  # "upheld only in respect of ...": the rest falls
        if matter == "side" and strikes and result == "D" and not REFUSED_TO_STRIKE.search(verb.before):
            result = "A"  # "paragraph 9 is struck": what the motion asked for is granted
        return matter, result, words

    def _limited_before(
        self, verb: _Verb, subject: Hit | None, named_ahead: bool, proceeding: bool, result: str
    ) -> bool:
        """The words before the verb, or right after it, limit the ruling to a part of the matter."""
        if result == "A":
            if re.search(
                r"(?i)^.{0,25}\bto\s+(?:the|this|that)\s+(?:limited\s+extent\b|"
                r"extent\b(?:\s+only\b)?,?\s+(?:the|this|I|we)\b)|"
                r"^.{0,25}\bdans\s+cette\s+(?:seule\s+)?mesure\b",
                verb.before,
            ):
                return True  # "to this extent the application is allowed"
        elif proceeding:
            if re.match(
                r"(?i)^\W*(?:\d+\W+)?(?:the|all)\s+(?:remaining|other)\s+(?:claims?|relief|requests?|heads)\b",
                verb.before,
            ):
                return True  # "the remaining claims for relief, including ..., are dismissed"
            if THE_REST.search(verb.since[-90:] + " "):
                return True  # "the balance of the claim is dismissed"
            if re.match(
                r"(?i)^\W*(?:\[?\d+\]?\W*)?(?:except|save|sauf|hormis)\b(?!.{0,40}\b(?:costs|"
                r"d[\u00e9e]pens|dismissal|rejet)\b)",
                verb.before,
            ):
                return True  # "except for ..., the application is dismissed"
            if (
                self.lang == "en"
                and named_ahead
                and re.match(
                    r"(?i)[^.;,]{0,30}\bin\s+(?:all\s+other|every\s+other)\s+(?:respects?|regards?|"
                    r"aspects?)\b",
                    verb.after,
                )
            ):
                return True  # "is dismissed in all other respects"
            if self.lang == "fr" and re.search(
                r"(?i)[\u00e0a]\s+tous\s+(?:les\s+)?autres\s+[\u00e9e]gards|"
                r"sur\s+tous\s+les\s+autres\s+(?:points|aspects)|"
                r",\s*mais\s+uniquement\s+dans\s+la\s+mesure",
                verb.near(160),
            ):
                return True
        if not named_ahead or not subject:
            return False
        opening = self.clause[self.lead : subject.start]
        return bool(EXCEPT_BEFORE.match(opening)) and not re.search(
            r"(?i)\b(?:costs|d[ée]pens|dismissal|rejet)\b", opening
        )

    def _limited_after(
        self, verb: _Verb, near: str, subject: Hit | None, subject_ahead: bool, matter: str, result: str
    ) -> bool:
        """The words after the verb limit the ruling: "in part", "except", "only with respect to"."""
        if re.match(
            r"(?i)\s*,?\s*(?:with\s+costs\s*,?\s*)?(?:except\b|save\b|sauf\b|"
            r"[àa]\s+l['\u2019]exception\b)(?![^.;,\n]{0,40}\b(?:costs|d[ée]pens)\b)",
            near,
        ) or re.match(
            r"(?i)\s*,?\s*(?:but\s+)?(?:only\s+)?(?:with\s+costs,?\s+)?(?:in\s+part\b|partly\b|"
            r"partially\b|en\s+partie\b|partiellement\b)",
            near,
        ):
            return True
        if (
            subject
            and subject.start >= verb.end
            and re.match(
                r"(?i)\s+(?:for|of|by|brought\s+by|made\s+by|filed\s+by)\s+(?:(?!\b(?:to|and|or|is|are|"
                r"which|that|the\s+(?:order|decision|"
                r"judgment))\b)[^,;]){2,60}?,?\s*(?:but\s+)?in\s+part\b|\s+(?:de|du|des|d['\u2019]|"
                r"en)\s*(?:(?!\b(?:et|ou|est|sont|qui|que)\b)[^,;]){2,60}?,?\s*(?:mais\s+)?en\s+partie\b",
                self.clause[subject.end :],
            )
        ):
            return True
        if result != "A" or matter not in PROCEEDINGS:
            return False
        if re.search(
            r"(?i)[,;]?\s*(?:but\s+)?(?<=[,\s])only\s+(?:with\s+(?:respect|regard)|in\s+(?:respect|"
            r"relation|part)|as\s+(?:to|it|regards|against)|insofar|to\s+the\s+extent|on\s+(?:the|"
            r"this|that)|for\s+the\s+(?:purpose(?!\s+of\s+(?:setting|quashing|remitting|referring|"
            r"sending))|issue))|\b[\u00e0a]\s+la\s+seule\s+fin\b|\bsous\s+ce\s+seul\s+rapport\b|"
            r"^\s*(?:(?:l['\u2019]|la\s+|le\s+|les\s+|cette\s+|cet\s+|ce\s+|"
            r"ces\s+)?(?:pr[\u00e9e]sente?s?\s+)?(?:appels?|demandes?|pourvois?|"
            r"requ[\u00eae]tes?)\s+)?uniquement\s+(?:pour|afin\s+de)\s+(?!annuler|infirmer|renvoyer)|"
            r",\s*mais\s+(?:seulement|uniquement)\s+(?:en\s+ce\s+qui|quant|"
            r"[\u00e0a]\s+l['\u2019][\u00e9e]gard|dans\s+la\s+mesure|pour\s+ce)",
            re.split(r"(?i),?\s+(?:and|et)\s+(?!not\b|only\b|seulement)", verb.after)[0],
        ):
            return True
        # "is granted as to costs and otherwise dismissed"
        return bool(
            subject_ahead
            and re.match(
                r"(?i)[^.;\n]{0,260}?\band\s+(?:is\s+|are\s+)?(?:hereby\s+)?(?:otherwise\s+(?:denied|"
                r"dismissed|refused)|(?:denied|dismissed|refused)\s+(?:in\s+all\s+other|otherwise|"
                r"with\s+(?:respect|regard)\s+to|in\s+respect\s+of|as\s+(?:to|regards)|insofar))|"
                r"[^.;\n]{0,260}?\bet\s+(?:est\s+|doit\s+[êe]tre\s+)?(?:rejet[ée]e?s?|"
                r"refus[ée]e?s?)\s+(?:en\s+ce\s+qui|quant\s+[àa]|pour\s+(?:le\s+(?:reste|surplus)|"
                r"ce\s+qui)|[àa]\s+(?:tous|l['\u2019][ée]gard))",
                verb.after,
            )
        ) and not re.match(
            r"(?i)[^.;\n]*?\band\s+(?:the|an?|its|his|her)\b[^.;\n]*?\b(?:otherwise\s+)?(?:denied|"
            r"dismissed|refused)",
            verb.after,
        )

    def _what_is_set_aside(
        self, verb: _Verb, subject: Hit | None, subject_ahead: bool, matter: str
    ) -> tuple[str, str]:
        """Quashing an appeal or an application ends it; setting aside mostly concerns the decision under review."""
        quashes = bool(re.match(r"(?i)quash|cass|annul", verb.word))
        if quashes and subject and 0 <= subject.start - verb.end < 25 and matter in PROCEEDINGS:
            return matter, "D"
        if quashes and subject_ahead and matter in ("appeal", "cross"):
            if re.search(r"(?i)\band\s+that\s+order,\s[^.;]*,\s+is\s+$", verb.before):
                return "decision", "SA"  # "the appeal is granted and that order, dismissing ..., is quashed"
            return matter, "D"
        if matter in ("jr", "app", "action") and subject_ahead and re.match(r"(?i)quash|annul", verb.word):
            if not re.search(
                r"(?i)\b(?:date|hearing|audience|decision|d[ée]cision|refus\w+|order)\b", verb.since
            ):
                return matter, "D"
        if matter in ("motion", "leaveapp", "jr", "app", "action"):
            return (
                "decision" if re.search(r"(?i)decision|d[ée]cision|order|ordonnance", verb.since) else "none"
            ), "SA"
        return matter, "SA"


def _is_active_fr(word: str) -> bool:
    """ "rejette", "accueillerait": the court is the subject; "rejetée", "accueillie": the matter is."""
    bare = re.sub(r"(?i)\s*,?\s*(?:mais\s+)?(?:seulement\s+)?" + IN_PART_FR + "$", "", word)
    return bool(
        re.search(r"(?i)(?:e|ent|ais|ait|ions|ons|er|ir|rai|ra|ront|droit)$", bare)
    ) and not re.search(r"(?i)(?:ée|ie|ue|lie)$", bare)
