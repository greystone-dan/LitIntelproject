"""The words of a ruling: what the court rules on (matters) and how it rules (verbs), in English and French.

Matters: jr (judicial review), app (application), action, appeal, cross (cross-appeal, counterclaim), motion, leaveapp
(leave to apply), ext (more time), side (other requests on the way), cert (certified question), costs, foreign (a visa,
a patent and the like), decision (the decision under review), matter (the file as such).
Verbs: A granted, D dismissed, M in part, NA not granted, ND not dismissed, SA set aside, RB sent back, AF upheld,
G a noun form ("an order dismissing ...").
"""

from __future__ import annotations

import re
from typing import NamedTuple

MATTERS_EN = [
    (
        "ext",
        r"\b(?:(?:motion|request|application|order)s?\s+for\s+)?(?:an?\s+|"
        r"the\s+)?(?:extension\s+of\s+(?:the\s+)?(?:time|deadline)|time\s+extension)(?:\s+(?:to|"
        r"for|in\s+which\s+to|within\s+which\s+to)\s+(?:bring|file|filing|bringing|commence|"
        r"commencing|serve|serving|make|seek|apply|submit|initiate|"
        r"the)\b"
        r"[^.;,]{0,60}?(?:applications?(?:\s+for\s+(?:leave(?:\s+and\s+(?:for\s+)?judicial\s+review)?|judicial\s+review))?|appeals?|judicial\s+review|proceedings?|motions?|records?|notices?\s+of\s+\w+))?\b",
    ),
    (
        "costs",
        r"\b(?:request|motion|claim|application|demand|submission)s?\b(?:(?!\b(?:is|are|be|was|"
        r"were|will|shall|must|should|dismiss\w*|grant\w*|allow\w*|den(?:y|ied)|"
        r"order)\b)[^.;,]){0,40}?\s+(?:for|as\s+to|on|regarding)\s+(?:an?\s+(?:award|"
        r"order)\s+(?:of|for)\s+)?(?:(?:its|his|her|their|the|special|increased|elevated|"
        r"lump[\s-]sum|solicitor[\s-](?:and[\s-])?client|full|punitive)\s+)*costs\b|\b(?:costs?|"
        r"disbursements?)\b|\bclaims?\s+for\s+(?:the\s+)?(?:costs|disbursements|counsel\s+fees)\b",
    ),
    (
        "ext",
        r"\b(?:application|motion|request)s?\b(?:(?!\b(?:is|are|be|was|were|will|shall|must|"
        r"should|dismiss\w*|grant\w*|allow\w*|den(?:y|ied)|order)\b)[^.;,]){0,60}?\s+(?:for|"
        r"to)\s+(?:an?\s+|the\s+)?(?:order\s+)?(?:for\s+an\s+|extending\s+|"
        r"granting\s+an\s+)?(?:extend\w*|extensions?)\b(?:\s+(?:of|the)\s+(?:the\s+)?(?:time|"
        r"deadline)\w*)?|\bextensions?\s+of\s+(?:the\s+)?(?:time|deadline)s?\b|\btime\s+(?:for|to|"
        r"limit)\b|\bdeadline\b",
    ),
    (
        "side",
        r"\bamendments?\s+to\s+(?:the|its|his|her|their)\s+(?:notice\s+of\s+(?:appeal|application)|statement\s+of\s+(?:claim|defen[cs]e))\b|"
        r"\b(?:application|motion|request)s?\s+(?:to|for\s+leave\s+to)\s+(?:amend|intervene|file|"
        r"adduce|introduce|admit|tender|re-?open|adjourn|vary|convert|be\s+added|cross-examine)\b|"
        r"\b(?:application|motion|request)s?\s+for\s+(?:an?\s+)?(?:adjournment|intervention|"
        r"confidentiality|directions?|leave\s+to\s+(?:amend|intervene|file|adduce|introduce))\b|"
        r"\bstyle\s+of\s+cause\b|\bintervention\b|\baffidavits?\b|\bparagraphs?\b|"
        r"(?<!\bin )\b(?:portions?|parts?|passages?|allegations?|sections?|words|"
        r"references?)\s+(?:\w+\s+){0,2}(?:of|in|from|relating)\b|\bexhibits?\b|\bevidence\b|"
        r"\bobjections?\b|\badjournments\b|\b(?:all\s+|any\s+)?other\s+(?:\w+\s+)?(?:claims?|relief|remed(?:y|ies)|"
        r"requests?|motions?|heads?|grounds?|forms?)\b|\badjournment\b|\bconfidentiality\b",
    ),
    (
        "cert",
        r"\b(?:request|motion)s?\s+(?:for\s+certification\s+of|to\s+certify)\s+(?:an?|the|this|"
        r"any|\w+)\s+(?:\w+\s+){0,4}questions?|\bcertif(?:ied|y|ication)\b|\bquestions?\b",
    ),
    (
        "leaveapp",
        r"\b(?:(?:application|motion|request)s?\s+for\s+)?leave\s+to\s+(?:bring|commence|pursue|"
        r"file|proceed\s+with|initiate)\s+(?:the|an?|this|his|her|their|its|these|"
        r"such)\s+(?:present\s+)?applications?\s+for\s+(?:leave\s+and\s+)?judicial\s+review\b|"
        r"\b(?:application|motion|request)s?\s+(?:for|seeking)\s+leave\s+to\s+appeal\b|"
        r"\bleave\s+to\s+appeal\b|\bleave\s+for\s+judicial\s+review\b|\b(?:application|motion|"
        r"request)s?\s+for\s+leave\b(?!\s+(?:and|to))|\bleave\b(?=\s+(?:to\s+commence[^.;]{0,60}|"
        r"to\s+apply[^.;]{0,60}|sought\s+)?(?:is|be|should|will|must|shall|cannot|are)\b)",
    ),
    (
        "jr",
        r"\b(?:application|request|petition|demand|motion|proceeding|appeal|"
        r"claim)s?\s+(?:for\s+leave\s+and\s+)?(?:for|of|seeking|in)\s+(?:(?:an?|"
        r"the)\s+)?(?:order\s+(?:of|for)\s+)?judicial\s+review\b(?:\s+applications?)?|"
        r"\bjudicial\s+review(?:\s+(?:applications?|proceedings?))?\b",
    ),
    (
        "cross",
        r"\bcross[-\u2010\u2011\u2012\u2013\s]?(?:appeal|application|motion|request)s?\b|"
        r"\bincidental\s+appeals?\b|(?<!by\s)\bcounter-?\s?claims?\b(?:\s+of\s+the\s+\w+)?|"
        r"\bthird[- ]party\s+(?:claims?|proceedings?|actions?)\b|\bset-?off\b",
    ),
    (
        "motion",
        r"\bremed(?:y|ies)\s+(?:sought|requested)\b|\bmotions?\b|\brequests?\b|\bstays?\b|"
        r"(?<!permanent\s)\binjunctions?\b|\bsummary\s+(?:judgment|trial|dismissal)\b|\brelief\b|"
        r"\bapplications?\s+for\s+(?:dismissal\b|(?:partial\s+)?(?:summary|default)\s+judge?ment\b|reconsideration\b(?!\s+of\s+(?:his|her|their)))|"
        r"\bapplications?\s+to\s+(?:strike|dismiss|stay)\b(?![^.;]{0,40}\b(?:registrations?|trade-?\s?marks?|patents?)\b)|"
        r"\bapplications?\s+for\s+(?:an?\s+)?(?:stay|(?:interim|interlocutory)\s+(?:relief|"
        r"injunction|order)|interlocutory)\b",
    ),
    (
        "appeal",
        r"(?<!cross-)(?<!cross\u2011)(?<!cross\s)(?<!leave\sto\s)(?<!right\sof\s)(?<!rights\sof\s"
        r")(?<!ourt\sof\s)(?<!efugee\s)(?<!mmigration\s)(?<!proposed\s)(?<!intended\s)\bappeals?\b(?!\s+(?:division|decision|"
        r"board|tribunal|panel|officer|books?|levels?|courts?|period))",
    ),
    (
        "action",
        r"\bactions?\b|\bstatements?\s+of\s+claim\b|\bproceedings?\b|"
        r"(?<!refugee\s)(?<!protection\s)(?<!asylum\s)\bclaims?\b(?!\s+(?:officer|"
        r"for\s+(?:refugee|protection|convention|asylum)|of\s+refugee|\d|process|that\s))",
    ),
    (
        "foreign",
        r"\b(?:visas?|residence|sponsorships?|citizenship|permits?|PRRA|H\s?&\s?C|humanitarian|"
        r"compassionate|trade-?marks?|patents?|refugee|passports?|landing|TRP|asylum|protection|"
        r"future|pardon|benefits?|disability|pension)\s+(?:\w+\s+)?(?:applications?|claims?|"
        r"requests?)\b|\b(?:applications?|claims?|requests?)\s+(?:for|to\s+(?:sponsor|obtain|"
        r"become))\s+(?:an?\s+|the\s+|his\s+|her\s+|their\s+)?(?:\w+\s+)?(?:permanent(?!\s+injunction)|residence|"
        r"citizenship|visas?|refugee|protection|(?:work|study|temporary|resident)\s+\w+|landing|"
        r"humanitarian|asylum|sponsor\w*|restoration|pardon|benefits?|registration|"
        r"convention)\b(?:\s+residen\w+|\s+status)?",
    ),
    (
        "app",
        r"\bIMM-\d{1,5}-\d\d\b|\bapplications?\b|\bdeclarations?\b(?!\s+(?:of\b|\d))|"
        r"\bdeclaratory\s+relief\b|\bsection\s+\d+(?:\.\d+)?\s+review\b|\bpetitions?\b|\b(?:this|"
        r"the)\s+(?:present\s+)?references?\b(?!\s+to)|\bcomplaints?\b",
    ),
    (
        "decision",
        r"\bdecisions?\b|\bdeterminations?\b|\borders?\b|\brulings?\b|\bjudgments?\b|"
        r"(?<!\bof the )(?<!\bmy )(?<!\bof )\bopinions?\b|\b(?:re)?assessments?\b|"
        r"\bconvictions?\b|\bsentences?\b|\bverdicts?\b|\bacquittals?\b|\bcertificates?\b|"
        r"\bawards?\b|\brefusals?\b|\bfindings?\b",
    ),
    ("matter", r"\bmatters?\b|\bcases?\b|\bfiles?\b"),
]
IN_PART_EN = r"(?:in\s+(?:\w+\s+)?part|partly|partially|in\s+(?:its|their)\s+part)"
VERBS_EN = [
    (
        "M",
        r"\b(?:allowed|granted)\s+(?:but\s+)?only\s+(?:for|with\s+respect|in\s+respect|"
        r"as\s+(?:it\s+)?(?:relates|against|regards)|to\s+the\s+extent|insofar|in\s+so\s+far|"
        r"on\s+the\s+(?:issue|question|point|ground)s?)\b|\b(?:grant|allow)\s+(?:the|this|his|her|"
        r"its|their)\s+(?:appeal|application|motion)\s+to\s+(?:that|the|this|"
        r"a)\s+(?:limited\s+)?extent\b(?:\s+only)?|\b(?:granted|"
        r"allowed)\s*,?\s*(?:but\s+)?(?:only\s+)?(?:only\s+(?:with\s+respect|in\s+respect|insofar|"
        r"as\s+it|to\s+the\s+extent|as\s+(?:regards|against))|to\s+the\s+(?:(?:limited\s+)?extent|limits?\s+stated)\b|"
        r"insofar\s+as\b|in\s+so\s+far\s+as\b|solely\s+(?:with\s+respect|in\s+respect|"
        r"to\s+the\s+extent))\b",
    ),
    (
        "M",
        r"\b(?:granted|allowed|succeeds?|upheld|dismissed|maintained|successful|"
        r"accepted)\s*,?\s*(?:but\s+)?(?:only\s+)?"
        + IN_PART_EN
        + r"\b|\b(?:in\s+part|partly|partially)\s+(?:grant|allow|dismiss|granted|allowed|successful|"
        r"dismissed|succeeds?)\b|\b(?:grant|allow|dismiss)(?:s|es)?\s+" + IN_PART_EN + r"\b",
    ),
    (
        "NA",
        r"\b(?:do|does)\s+not\s+(?:propose|intend)\s+to\s+(?:grant|allow)\b|"
        r"\bnot\s+(?:\w+ly\s+)?(?:inclined|prepared|disposed|ready|willing)\s+to\s+(?:grant|"
        r"allow)\b|\bdeclines?\s+to\s+(?:grant|allow)\b|\b(?:not|never)\s+(?:\w+ly\s+)?(?:be\s+|"
        r"been\s+)?(?:granted|allowed|succeed|successful|grant|allow|accepted|entertained)\b|"
        r"(?<=removal application )not\s+be\s+heard\b|\bnot\s+be\s+(?:heard|examined)$|"
        r"\bcannot\s+(?:\w+ly\s+)?(?:succeed|be\s+(?:granted|allowed))\b",
    ),
    (
        "ND",
        r"\b(?:not|never)\s+(?:\w+ly\s+)?(?:be\s+|been\s+)?(?:dismissed|denied|refused|refuse|"
        r"struck|stricken|set\s+aside|quashed|dismiss|deny|strike|quash|remitted|remit|referred|refer|"
        r"overturn(?:ed)?|reversed?|vacated?|reject(?:ed)?)\b",
    ),
    (
        "SA",
        r"\b(?:cannot|can\s+not|should\s+not|may\s+not|"
        r"must\s+not)\s+(?:be\s+allowed\s+to\s+)?stand\b|\b(?:set\s+aside|sets\s+aside|quash(?:ed|"
        r"es)?|vacate[ds]?|annul(?:led|s)?|overturn(?:ed|s)?|rescind(?:ed|s)?|reverse[ds]?|"
        r"invalidate[ds]?|nullified)\b",
    ),
    (
        "SA",
        r"\bsets?\s+(?:the|this|that|these|those|its|his|her|their)\s+(?:[\w\u2019'-]+\s+){1,6}aside\b",
    ),
    (
        "RB",
        r"\b(?:remit(?:ted|s)?|(?:re-?)?refer(?:red|s)?\s+back|re-?refer(?:red|s)?|(?:refer(?:red|"
        r"s)?|return(?:ed|s)?|sen[dt]s?)\s+(?:(?:the|this|these|his|her|their|both|"
        r"all)\s+(?:\w+\s+){0,3}(?:matter|application|case|claim|file|appeal|decision|complaint|"
        r"grievance)s?\s+)?(?:back|to|for)\b(?=[^.;\n]{0,90}?\b(?:re-?(?:consider\w*|determin\w*|"
        r"assess\w*|hear\w*|examin\w*|evaluat\w*|view\w*|decid\w*|visit\w*|calculat\w*|open\w*|"
        r"do\w*|adjudicat\w*|trial|investigat\w*)|reconsideration|another|different\w*|new|fresh|"
        r"differently|determination|consideration|trial|panel|assessment|back)\b))",
    ),
    ("A", r"\b(?:granted|allowed|grants?|allows?|succeeds?|successful|maintained|accepted)\b"),
    (
        "D",
        r"\b(?:dismissed|dismiss(?:es)?|denied|den(?:y|ies)|refuse[ds]?|reject(?:ed|s)?|"
        r"(?:struck|stricken)(?:\s+out)?|strikes?(?:\s+out)?|fails?(?!\s+to\b)|unsuccessful|"
        r"(?<=is )discontinued|(?<=be )discontinued|(?<=hereby )discontinued|"
        r"(?<=hereby, )discontinued)\b",
    ),
    (
        "G",
        r"\border(?:s|ed)?\s+the\s+dismissal\s+of\b|\b(?:dismissing|granting|allowing|quashing|"
        r"setting\s+aside|denying|refusing|rejecting|striking(?:\s+out)?|remitting|"
        r"referring\s+back)\b",
    ),
    (
        "AF",
        r"\b(?:will|shall|must|should|is\s+to|are\s+to)\s+(?:therefore\s+)?stand\b|"
        r"\b(?:affirm(?:ed|s)?|upheld|uphold|upholds|confirm(?:ed|s)?|restore[ds]?)\b",
    ),
]
MATTERS_FR = [
    (
        "costs",
        r"\b(?:demande|requ[êe]te|r[ée]clamation)s?\s+(?:de|d['\u2019]|relatives?\s+aux|visant|"
        r"au\s+titre\s+des|pour|concernant|en\s+vue\s+d['\u2019])\s*(?:(?!avec\b|sans\b|"
        r"contr[ôo]le|r[ée]vision|rejet|radiation|sursis)[\w'\u2019]+\s+){0,3}d[ée]pens\b|"
        r"\b(?:demande|requ[êe]te)s?\s+(?:pr[ée]sent[ée]es?\s+par\s+[^.;,]{0,40}?\s+)?(?:afin|"
        r"pour)\s+que\s+[^.;,]{0,40}?d[ée]pens\b|\b(?:sommes?|montants?)\b|\bd[ée]pens\b|"
        r"\bfrais\b|\bd[ée]bours\b",
    ),
    (
        "ext",
        r"\b(?:demande|requ[êe]te)s?\s+(?:de|en|visant|tendant|pour|"
        r"en\s+vue\s+d[e'\u2019]\s*(?:obtenir)?)\s*(?:l['\u2019]obtention\s+d[e'\u2019]"
        r"\s*)?(?:une\s+|la\s+)?(?:prorogations?|prolongations?)(?:\s+(?:de|du)\s+d[ée]lais?)?\b|"
        r"\bprorogations?\b|\bprolongations?\b|\bd[ée]lais?\b",
    ),
    (
        "side",
        r"\bmentions?\b|\bobjections?\b|\bautres\s+(?:conclusions|r[ée]parations|mesures|demandes|"
        r"requ[êe]tes|redressements|motifs|chefs)\b|\bintitul[ée]\b|\baffidavits?\b|"
        r"\bparagraphes?\b|\b(?:parties|passages?|portions?|all[ée]gations?|extraits?|"
        r"mots)\s+(?:\w+\s+){0,2}(?:de|du|des|dans)\b|\bpreuves?\b|\bconfidentialit[ée]\b|"
        r"\bautorisation\s+(?:de|d['\u2019])\s*(?:l[ae]s?\s+)?(?:d[ée]poser|modifier|intervenir|"
        r"produire)\w*",
    ),
    ("cert", r"\bcertifi\w+\b|\bquestions?\b"),
    (
        "leaveapp",
        r"\b(?:demande|requ[êe]te)s?\s+d['\u2019]\s*autorisation\s+(?:d['\u2019]\s*appel|"
        r"d['\u2019]\s*en\s+appeler|de\s+(?:pourvoi|se\s+pourvoir))\w*|"
        r"\bdemandes?\s+d['\u2019]\s*autorisation\b(?!\s+et)|\bautorisation\b(?!\s+et)",
    ),
    (
        "jr",
        r"\b(?:demande|requ[êe]te|recours|"
        r"pr[ée]sente\s+demande)s?\s+(?:d['\u2019]\s*autorisation\s+et\s+)?(?:de|"
        r"en)\s+(?:contr[ôo]les?|r[ée]vision)\s+judiciaires?\b|\bcontr[ôo]les?\s+judiciaires?\b|"
        r"\br[ée]vision\s+judiciaire\b",
    ),
    (
        "cross",
        r"\bcontre-?\s?(?:appels?|pourvois?)\b|\b(?:appels?|pourvois?)\s+(?:incidents?|"
        r"reconventionnels?)\b|\bappels?-incidents?\b|\bdemandes?\s+reconventionnelles?\b|"
        r"\bmise\s+en\s+cause\b",
    ),
    (
        "motion",
        r"\bdemandes?\s+(?:du|de\s+la|des|de\s+l['\u2019])\s*(?:\w+\s+){1,3}(?:en|"
        r"de)\s+(?:radiation|rejet|sursis|suspension)\b|\bdemandes?\s+(?:de|en)\s+(?:radiation|"
        r"rejet|sursis|suspension)\b|\brequ[êe]tes?\b|\bsursis\b|\bsuspensions?\b(?!\s+(?:de|"
        r"du)\s+(?:permis|casier|peine))|\binjonctions?\b|\b(?:jugement|proc[èe]s)\s+sommaires?\b",
    ),
    (
        "appeal",
        r"(?<!avis\sd['\u2019])(?<!omit[ée]\sd['\u2019])(?<!ommission\sd['\u2019])(?<!ribunal\s"
        r"d['\u2019])(?<!onseil\sd['\u2019])(?<!ivision\sd['\u2019])(?<!nstance\sd['\u2019]"
        r")(?<!cour\sd['\u2019])(?<!section\sd['\u2019])(?<!interjeter\s)(?<!interjet[ée]\s"
        r")(?<!porter\sen\s)(?<!porte\sen\s)(?<!en\s)(?<!r[ée]fugi[ée]s\s)\bappels?\b"
        r"(?!\s+(?:propos|projet|envisag)[ée])|"
        r"\bpourvois?\b",
    ),
    (
        "action",
        r"\bactions?\b|\bd[ée]clarations?\b|\br[ée]clamations?\b|"
        r"(?<!en\sl['\u2019])(?<!en\sla\spr[ée]sente\s)\binstances?\b",
    ),
    (
        "foreign",
        r"\bdemandes?\s+(?:de\s+(?:r[ée]sidence|visa|permis|citoyennet[ée]|protection|parrainage|"
        r"statut|brevet|prestations?|passeport)|d['\u2019]\s*(?:asile|[ée]tablissement|"
        r"immigration|enregistrement|ERAR|examen\s+des\s+risques)|CH|fond[ée]e\s+sur\s+des)\b",
    ),
    (
        "app",
        r"\bdemandes?\b|\bplaintes?\b|(?<!voie\sde\s)(?<!voies\sde\s)\brecours\b(?!\s+(?:collectif|"
        r"administratif|internes?))",
    ),
    (
        "decision",
        r"\bd[ée]cisions?\b|\bjugements?\b|\bordonnances?\b|\bordres?\b|\barr[êe]ts?\b|"
        r"\b(?:nouvelles?\s+)?cotisations?\b|\bsentences?\b|\bverdicts?\b|\bacquittements?\b|"
        r"\bcondamnations?\b|\bd[ée]clarations?\s+de\s+culpabilit[ée]\b|\bcertificats?\b",
    ),
    ("matter", r"\baffaires?\b|\bdossiers?\b|\bcauses?\b"),
]
IN_PART_FR = r"(?:en\s+partie|pour\s+(?:une\s+)?partie|partiellement|dans\s+la\s+mesure)"
ENDING_FR = r"(?:ais|ait|ions|iez|aient|ai|a|ons|ont)"
VERBS_FR = [
    (
        "M",
        r"\bn['\u2019]\s*(?:accueill|accord)\w+\s+(?:donc\s+)?qu['\u2019]\s*en\s+partie\b|"
        r"\bne\s+fer\w+\s+(?:donc\s+)?droit\s+qu['\u2019]\s*en\s+partie\b|\b(?:n['\u2019]\s*|"
        r"ne\s+)(?:est|sera|sont|seront|devrait\s+[\u00ea]tre|doit\s+[\u00ea]tre)\s+(?:accueilli|"
        r"accord)\w*\s+qu(?:e\b|['\u2019])|\b(?:accueilli|"
        r"accord)\w*\s*,?\s*(?:mais\s+)?(?:(?:seulement|uniquement)(?!\s+(?:jusqu|pour\s+une))|"
        r"dans\s+la\s+(?:seule\s+)?mesure)\b",
    ),
    (
        "M",
        r"\b(?:accueill\w+|accord\w+|rejet\w+(?!\s+dans)|maintenu\w*|annul\w+|radi[ée]\w*|"
        r"fait\s+droit)\s*,?\s*(?:mais\s+)?(?:seulement\s+)?"
        + IN_PART_FR
        + r"|\b(?:en\s+partie|partiellement)\s+(?:accueill\w+|accord\w+|rejet[ée]\w*|droit)\b|"
        r"\bfait\s+(?:en\s+partie|partiellement)\s+droit\b",
    ),
    (
        "NA",
        r"\b(?:ne|n['\u2019])\s*(?:accord\w+|accueill\w+|fer\w+|fais)\s+(?:donc\s+)?pas\b(?:\s+droit\b)?",
    ),
    (
        "NA",
        r"\b(?:ne|n['\u2019])\s*(?:sera|est|sont|saurait|peut|peuvent|"
        r"seront)\s+(?:pas\s+)?(?:[êe]tre\s+)?(?:pas\s+)?(?:accueilli|accord|fait\s+droit)\w*",
    ),
    (
        "ND",
        r"\b(?:ne|n['\u2019])\s*(?:sera|est|sont|saurait|peut|peuvent|"
        r"seront)\s+(?:pas\s+)?(?:[êe]tre\s+)?(?:pas\s+)?(?:rejet|annul|radi)\w*",
    ),
    (
        "SA",
        r"\bne\s+(?:peut|peuvent|saurai\w*|"
        r"pourrai\w*)\s+(?:donc\s+)?(?:pas\s+)?(?:[êe]tre\s+(?:maintenue?s?|confirm[ée]e?s?)|"
        r"tenir|subsister)\b|\b(?:annul(?:[ée]e?s?|e|ons|erais?|erait|erions|er)|"
        r"infirm(?:[ée]e?s?|e|ons|erais?|erait|er)|cass(?:[ée]e?s?|e|er)|[ée]cart[ée]e?s|"
        r"invalid[ée]e?s?|r[ée]form[ée]e?s?)\b",
    ),
    (
        "RB",
        r"\b(?:renvo(?:y[ée]e?s?|ie|yons|yer|errais?|errait)|retourn[ée]e?s?|d[ée]f[ée]r[ée]e?s?)\b",
    ),
    (
        "A",
        r"\b(?:accueilli(?:e|s|es)?(?:et)?|accueille(?:nt)?|accueillons|accordons|accueiller"
        + ENDING_FR
        + r"|accueillir"
        + ENDING_FR
        + r"|accueillir|accueillera|accord[ée]e?s?|accorde|accorder"
        + ENDING_FR
        + r"|accorder|fait(?:es)?\s+droit|fer(?:ais|ait|ions|a|ai)\s+(?:(?:donc|aussi|[ée]galement|"
        r"par\s+cons[ée]quent|en\s+cons[ée]quence|ainsi)\s+)?droit|fai(?:s|t|sons)\s+(?:donc|"
        r"par\s+cons[ée]quent|en\s+cons[ée]quence|ainsi)\s+droit|faire\s+droit|octroy[ée]e?s?|"
        r"maintenue?s?|gain\s+de\s+cause)\b",
    ),
    (
        "D",
        r"\b(?:rejet[ée]e?s?|rejett?e(?:nt)?|rejett?ons|refusons|radions|rejetter"
        + ENDING_FR
        + r"|rejeter"
        + ENDING_FR
        + r"|rejettera|rejeter|refus[ée]e?s?|refuse|d[ée]bout[ée]e?s?|[ée]choue(?:nt)?|radi[ée]e?s?|radier"
        + ENDING_FR
        + r"|radier|radie)\b",
    ),
    (
        "G",
        r"\b(?:rejetant|accueillant|accordant|annulant|refusant|radiant|renvoyant)\b|\b(?:ordonne|"
        r"propose)\s*:?\s+(?:donc\s+)?(?:le\s+rejet|la\s+radiation|l['\u2019]annulation)\b",
    ),
    ("AF", r"\b(?:confirm[ée]e?s?|confirmons|confirme|r[ée]tabli(?:e|s|es|t)?)\b"),
]


class Hit(NamedTuple):
    start: int
    end: int
    key: str


class Vocabulary:
    """The patterns of one language, compiled."""

    def __init__(self, matters: list[tuple[str, str]], verbs: list[tuple[str, str]]):
        self._matters = [(key, re.compile(pattern, re.I)) for key, pattern in matters]
        self._verbs = [(key, re.compile(pattern, re.I)) for key, pattern in verbs]

    def matters(self, clause: str) -> list[Hit]:
        return _hits(self._matters, clause)

    def verbs(self, clause: str) -> list[Hit]:
        return _hits(self._verbs, clause)


def _hits(patterns: list[tuple[str, re.Pattern[str]]], clause: str) -> list[Hit]:
    """Every match in reading order. Where two overlap the longer one stays, and then the one listed first."""
    rank = {key: i for i, (key, _) in enumerate(patterns)}
    found = [Hit(m.start(), m.end(), key) for key, pattern in patterns for m in pattern.finditer(clause)]
    found.sort(key=lambda hit: (hit.start, hit.start - hit.end))
    kept: list[Hit] = []
    for hit in found:
        if kept and hit.start < kept[-1].end:
            last = kept[-1]
            longer = (hit.end - hit.start) - (last.end - last.start)
            if longer > 0 or longer == 0 and rank[hit.key] < rank[last.key]:
                kept[-1] = hit
        else:
            kept.append(hit)
    return kept


ENGLISH = Vocabulary(MATTERS_EN, VERBS_EN)
FRENCH = Vocabulary(MATTERS_FR, VERBS_FR)
