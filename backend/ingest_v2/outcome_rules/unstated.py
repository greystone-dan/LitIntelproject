"""No ruling word: read the result from what the court orders, or from what it finds about the decision under review."""

from __future__ import annotations

import re
from collections.abc import Iterator

from .both_ways import squeeze
from .in_passing import told_in_passing
from .model import Reading, Sign
from .special import MONEY_FOR_COSTS


DECIDER = (
    r"(?:respondents?(?:\s+\w+)?|ministers?|commissioner(?:\s+of\s+\w+)?|board|commission|registrar(?:\s+of\s+[\w-]+)?|"
    r"tribunal|(?:visa\s+|immigration\s+|citizenship\s+)?officer|department|attorney\s+general(?:\s+of\s+canada)?)"
)
# what a decider may be ordered to do that gives the applicant what was asked
ACT = (
    r"(?:(?:re-?)?consider|(?:re-?)?determine|(?:re-?)?assess|decide|process|complete\s+(?:the|its|his|her)\s+processing|"
    r"(?:make|render|provide\s+\w+\s+\w+\s+with|issue)\s+an?\s+(?:\w+\s+)?decision|further\s+consider|correct|vary|publish|re-?list|revoke|"
    r"initiate|reinstate|restore|disclose|release|grant|issue\s+(?:the|an?|to)|register|expunge|strike|cancel|return)"
)
DO = r"(?:shall|is\s+to|are\s+to|is\s+(?:hereby\s+)?(?:directed|ordered|required|compelled)\s+to)"
REVIEWED = (
    r"(?:decision|determination|conclusion|finding|order|refusal|assessment|vote|election|appointment|resolution|"
    r"report|by-?law|direction|panel|board|tribunal|commission|officer|member|judge|adjudicator|minister|analysis)"
)
# --- what the court orders: (name, result, kind, pattern) ---
REMEDIES: tuple[tuple[str, str, str, re.Pattern[str]], ...] = tuple(
    (name, result, kind, re.compile("(?i)" + pattern))
    for name, result, kind, pattern in (
        (
            "writ issued",
            "A",
            "case",
            r"\b(?:mandamus|certiorari|writ|prohibition)\b[^.;]{0,40}\b(?:is|shall|will|"
            r"do)\b[^.;]{0,20}\bissued?\b",
        ),
        (
            "minister prohibited",
            "A",
            "case",
            r"\b(?:court|order|minister|judgment)\b[^.;]{0,60}\b(?:prohibiting|prohibited\b[^.;]{0,90}?\s+from|prohibits)\b[^.;]{0,80}"
            r"\bissu\w+[^;]{0,80}\b(?:notices?\s+of\s+compliance|NOC)\b",
        ),
        (
            "money to pay",
            "A",
            "case",
            r"\b(?:defendants?|ship|vessel)\b[^.;]{0,160}\b(?:liable\s+to\s+pay|shall\s+pay|(?:is|are)\s+to\s+pay|"
            r"(?:is|are)\s+(?:hereby\s+)?ordered\s+to\s+pay|(?:is|are)\s+condemned\s+to\s+pay|pay\s+to\s+the\s+plaintiffs?|"
            r"liable\s+to\s+the\s+plaintiffs?\s+for)\b(?!(?:(?!\$)[^.;])*\b(?:costs?|fees?|counsel|disbursements?)\b)",
        ),
        (
            "judgment for the plaintiff",
            "A",
            "case",
            r"\bjudge?ment\b[^.;]{0,40}\b(?:in\s+favou?r\s+of|for)\s+the\s+plaintiffs?\b|"
            r"\bjudge?ment\s+(?:will|shall|is|be)\b[^.;]{0,60}\bagainst\s+the\s+(?:\w+\s+)?defendants?\b|\bdeclaration\s+"
            r"(?:shall|will|is)\s+(?:hereby\s+)?(?:issued?|made|granted)\b",
        ),
        (
            "decider told to act",
            "A",
            "case",
            rf"^\W*(?:\W?\d+\W*)?(?:\w+\s+court[^.;:]{{0,60}}?(?:orders?|adjudges|declares|judgment\s+is)[^.;:]{{0,30}}"
            rf"?(?:that)?\W*)?(?:the\s+)?{DECIDER}\s+(?:[^.;]{{0,90}}?,?\s+)?{DO}\s+(?:\w+ly\s+)?{ACT}\b(?![^.;]{{0,40}}\b(?:confidential|sealed|costs)\b)|"
            rf"\borders?\b[^.;]{{0,40}}\bthe\s+{DECIDER}\s+(?:render|make)\s+a\s+decision\b|"
            rf"\border\s+(?:will|shall)\s+(?:\w+\s+)?(?:be\s+made|issue|go)\s+directing\s+(?:the\s+{DECIDER}|m[rs]s?\.?\s+\w+)\s+to\s+"
            rf"{ACT}\b",
        ),
        (
            "sent back",
            "A",
            "case",
            r"\b(?:must|should|will|shall|is|are|be|and|matter|decision|file|claim)\s+(?:\w+ly\s+|therefore\s+)?(?:be\s+)?"
            r"(?:sent|remitted|referred|returned)\s+back\b|\b(?:refer|remit|send|return)(?:ring|ting|ing)?\s+(?:the|this|"
            r"their|his|her)\s+(?!applicant|plaintiff)(?:\w+\s+){1,3}back\b|\bsetting\s+(?:the\s+)?(?:\w+\s+)?decisions?\s+aside\s+and\b|"
            r"\bshall\s+have\s+a\s+new\s+hearing\b|\breferral\s+back\s+for\s+redetermination\b|"
            r"\bfor\s+(?:a\s+)?(?:re-?determination|re-?consideration)\s+(?:by|before)\s+(?:a\s+|an\s+)?(?:different|"
            r"another|new)",
        ),
        (
            "must be quashed",
            "A",
            "case",
            rf"\b(?:the|this|that)\s+(?:\w+\s+){{0,3}}?{REVIEWED}s?\b[^.;]{{0,60}}\b(?:must|shall|will|should)\s+(?!not\b)(?:\w+\s+)?be\s+"
            rf"(?:quashed|set\s+aside|vacated|annulled|overturned)\b|\bquashing\s+the\s+(?:\w+\s+)?decision\b|"
            rf"\b(?:the|this)\s+(?:\w+\s+){{0,3}}?{REVIEWED}\b[^.;]{{0,80}}\bis\s+(?:hereby\s+)?(?:invalid|void|unlawful|"
            rf"null\s+and\s+void|of\s+no\s+(?:force|effect))\b",
        ),
        (
            "infringed",
            "A",
            "case",
            r"^\W*(?:this\s+court[^:]{0,60}:\s*)?(?:\W?\d+\W*)?(?-i:[A-Z])[^.;]{0,200}\b(?:infringes?|ha(?:s|ve)\s+infringed)\b[^.;]{0,120}"
            r"\b(?:trade-?\s?marks?|patents?|copyrights?|goodwill)\b",
        ),
        (
            "collection authorized",
            "A",
            "case",
            r"\bauthori[sz]\w+\s+the\s+minister\b[^.;]{0,60}\bto\s+(?:take|collect)\b",
        ),
        (
            "access blocked",
            "A",
            "motion",
            r"\bshall\s+block\b[^.;]{0,60}\baccess\b",
        ),
        (
            "relief due",
            "A",
            "case",
            r"\bplaintiffs?\b[^;]{0,200}\bis\s+entitled\s+to\s+payment\b|"
            r"\b(?:applicants?|appellants?|plaintiffs?)\s+(?:is|are)\s+(?:therefore\s+)?entitled\s+to\s+(?:the\s+)?"
            r"(?:requested\s+relief|relief\s+(?:sought|requested)|following\s+declaration|a\s+declaration|an?\s+order)",
        ),
        (
            "citizenship by fraud",
            "A",
            "case",
            r"\b(?:find|conclude|declare|declares|satisfied|conclusion|judge?ment)\b[^;]{0,220}\b(?:obtained|acquired)\s+"
            r"(?:his\s+|her\s+)?(?:canadian\s+)?citizenship\s+by\b[^;]{0,60}\b(?:false|fraud|knowingly\s+concealing)",
        ),
        (
            "enjoined",
            "A",
            "stay",
            r"\b(?:is|are|shall\s+be)\s+(?:hereby\s+)?(?:enjoined|restrained|prohibited)(?:\s+and\s+(?:restrained|prohibited))?\s+from\b|"
            r"\bprohibits\s+the\s+(?:defendants?|respondents?)\b[^.;]{0,120}\bfrom\b|"
            r"\border\w*\b[^.;]{0,40}\binterim\s+stay\s+of\b",
        ),
        (
            "settlement approved",
            "A",
            "motion",
            r"\bapprov(?:ing|es)\s+(?:of\s+)?(?:the|this)\s+(?:proposed\s+)?(?:settlement|agreement)",
        ),
        (
            "not heard",
            "D",
            "case",
            r"\b(?:court|I)\s+(?:will\s+|must\s+|therefore\s+|hereby\s+)?declines?\s+to\s+(?:exercise\s+(?:its|my|the)\s+"
            r"(?:\w+\s+)?discretion\s+to\s+)?(?:hear|entertain|determine|consider)\s+(?:this|the|these)\s+(?:applicat|"
            r"matter|judicial|appeal|applicant[\u2019']s\s+applic)|\b(?:this|the)\s+(?:\w+\s+)?(?:application|appeal|matter)\b[^.;]{0,40}\b(?:is|are)\s+"
            r"(?:therefore\s+|now\s+)?moot\b(?=\W*$|\s+(?:and|because|as|since))|\b(?:application|appeal)\b[^.;]{0,80}\bmay\s+not\s+be\s+accepted\s+for\s+filing",
        ),
        (
            "taken off the file",  # Rule 74: a document that opened the case is removed, which ends it
            "D",
            "case",
            r"\b(?:notice\s+of\s+(?:appeal|application)|statement\s+of\s+claim|appeal(?!\s+book)|application\s+for\s+"
            r"(?:leave\s+and\s+)?(?:for\s+)?judicial\s+review)\b[^.;]{0,60}\b(?:be|is|are)\s+(?:therefore\s+|hereby\s+)?removed\s+"
            r"from\s+(?:the|this)\s+(?:court[\u2019']?s?[\u2019']?\s+)?(?:files?|records?)\b|"
            r"\b(?:avis\s+(?:d[\u2019']\s*appel|de\s+demande)|d[ée]claration)\b[^.;]{0,80}\b(?:soit|est|sera)\s+(?:donc\s+)?"
            r"retir[ée]e?\s+du\s+(?:pr[ée]sent\s+)?dossier\b",
        ),
        (
            "cannot succeed",
            "D",
            "case",
            r"\b(?:application|appeal|judicial\s+review|action)\b[^.;]{0,60}\b(?:cannot\s+(?:succeed|be\s+(?:allowed|"
            r"granted))|must\s+fail|fails|is\s+without\s+merit|has\s+no\s+merit)\b|\bno\s+merit\s+(?:to|in)\s+(?:the|this)\s+"
            r"(?:application|appeal)\b|\b(?:applicant|appellant|plaintiff)s?\s+(?:has|have)\s+failed\s+on\s+the\s+merits",
        ),
        (
            "relief refused",
            "D",
            "case",
            r"\b(?:not\s+propose\s+to|will\s+not|would\s+not|decline\s+to|cannot)\s+grant\s+the\s+(?:\w+\s+){0,2}?"
            r"(?:relief|remedy|remedies|declarations?)\b",
        ),
        (
            "dismissal justified",
            "D",
            "case",
            r"(?<!decision\sto\s)(?<!sufficient\sto\s)\bdismiss(?![^.;]{0,60}\bwould\b)(?:al\s+of|ed)?\s+(?:this\s+(?:application|appeal)|"
            r"the\s+(?:present\s+)?(?:application\s+for\s+judicial\s+review))\b|\bno\s+choice\b[^.;]{0,60}\bto\s+"
            r"dismiss\b|\bapplication\b[^.;]{0,40}\bhereby\s+dismissed\b|\bthey\s+are\s+all\s+dismissed\b",
        ),
        (
            "ruled earlier",
            "",
            "case",
            r"\b(?:this|the)\s+(?:application\s+for\s+judicial\s+review|appeal)\s+(?:was|"
            r"were)\s+(?P<v>dismissed|allowed|granted)\b(?:\s+(?:by|on)\b)?",
        ),
        (
            "allegation justified",
            "D",
            "case",
            r"\bfailed\s+to\s+(?:demonstrate|establish|show|prove)\s+that\b[^.;]{0,120}\ballegations?\b[^.;]{0,60}\bnot\s+"
            r"justified",
        ),
    )
)
# --- what the court finds about the decision under review ---
BAD = re.compile(
    r"(?i)\b(?:unreasonabl[ey]|erred|err|errors?|mistakes?|perverse|capricious|breach(?:ed|es)?|unfair(?:ly|ness)?|incorrect|"
    r"flaw(?:s|ed)?|wrong|vitiated?|without\s+regard|deni(?:ed|al)\s+(?:of\s+)?(?:natural|procedural|fundamental|a\s+fair)|"
    r"interven(?:e|tion|ing)|interfere(?:nce)?|interfering|set(?:ting)?\s+aside|unjustified|unintelligible|"
    r"shortcomings?|defects?|disturb\w*|overturn\w*)\b"
)
GOOD = re.compile(
    r"(?i)\b(?:reasonabl[ey]|reasonableness|intelligib\w+|transparen\w+|justified|justification|within\s+(?:the|a)\s+(?:\w+\s+)?range|"
    r"(?:reasonably\s+)?open\s+to|entitled\s+to\s+(?:\w+ly\s+)?(?:conclude|find|reach|make|prefer|reject|draw|rely|give|"
    r"come|determine|decide|weigh|assess)|correct(?:ly)?|well-?founded|stand|merits?|upheld)\b"
)
NEGATION = re.compile(
    r"(?i)\b(?:no|not|cannot|never|neither|nor|nothing|unable|without|impossible|lacks?|lacking|(?:has|have|had)\s+failed|"
    r"fails?|failed|failure|absen(?:t|ce)|hardly|far\s+from|difficult\s+to|unconvinced|unpersuaded|declines?|unwarranted|unjustified|unnecessary)\b|n[\u2019']t\b"
)
INTERVENTION = re.compile(r"(?i)interven|interfer|set|disturb|overturn")
# "not only", "whether or not": no negation
NO_NEGATION = re.compile(
    r"(?i)\bnot\s+(?:only|merely|simply|just)\b|\bor\s+not\b|\bno\s+doubt\b|\bwithout\s+doubt\b"
)
WHOLE_DECISION = re.compile(
    r"(?i)\b(?:decision|determination|result|outcome|order|report|reasons)\b|\breviewable\b|\breversible\b|\binterven|"
    r"\binterfer|\b(?:duty|principles?|breach|denial)\b[^.;]{0,30}\b(?:fairness|justice)\b"
)
CLAUSE = re.compile(
    r"(?i),?\s+\b(?:but|however|because|since|as|which|who|although|while|whereas|given|and\s+(?:the|I|it|he|she|"
    r"they|there|that))\b|:|\s[\u2013\u2014-]\s"
)
NO_REMEDY = re.compile(
    r"(?i)\b(?:no\s+(?:need|reason|basis|purpose|point)|not|nor|neither|even\s+assuming|does\s+not|seeks?|sought|seeking|asks?|"
    r"asking|requests?|requested|requesting|applied\s+for|application\s+for\s+an?\s+(?:order|declaration)|had\s+been|has\s+been|"
    r"previous\w*|so\s+long\s+as|rather\s+than|could|would|may|might|power\s+to|discretion\s+to|before\s+(?:it|the)|"
    r"where|when|unless|cause\s+of\s+action|pleaded|costs?\s+order|judge?ment\s+and\s+reasons\s+in\s+this\s+matter|released)\b"
)
NO_ERROR = re.compile(r"(?i)\bdid\s+not\s+(?:commit\s+an?\s+(?:\w+\s+)?error|err)\b")
UNTIL_EXPIRY = re.compile(r"(?i)\buntil\b[^.;]{0,60}\b(?:expir\w+|patents?)\b")
ANOTHER_CASE = re.compile(r"\b(?:[Ss]ee|[Ss]upra)\b|\b(?:19|20)\d\d\s+(?:FCA?|FCT|SCC)\b|\bF\.C\.")
PENDING = re.compile(r"(?i)\b(?:interim|interlocutory|pending|until|meantime)\b")
DIVIDED = re.compile(
    r"(?i)\b(?:success|results?)\b[^.;]{0,40}\b(?:divided|mixed|shared)\b|\bdivided\s+success\b|"
    r"\bfinds\s+claims?\b[^.;]{0,80}\binvalid\b"
)
MOOT = re.compile(r"(?i)\bmoot\b")
DISMISSED = re.compile(r"(?i)\b(?:dismissed|denied|refused|rejected)\b")
NOT_THE_COURTS_FINDING = re.compile(
    r"(?i)\b(?:argu\w+|says|submit\w*|submission|alleg\w+|contend\w*|claims?\s+that|claimed|assert\w*|counsel|if|whether|"
    r"suggest\w*|may\s+have|might|could\s+have|would\s+have|must\s+show|onus|burden|test|standard|asks?|raises?|"
    r"(?:applicant|respondent|plaintiff|defendant)s?[\u2019']?s?\s+(?:position|view|argument))\b"
)
ASIDE = re.compile(
    r"(?i)\bhowever\b|\balthough\b|\bwhile\b|\beven\s+(?:if|though)\b|\bdespite\b|\bnotwithstanding\b"
)
# paragraphs after the finding that say nothing about the result
AFTERWORD = re.compile(
    r"(?i)\bcertif\w+|\bgeneral\s+importance\b|\bcosts?\b|\bserve\s+and\s+file\b|\border\s+(?:will|shall)\s+(?:be\s+)?issue|"
    r"\bjudge?ment\s+will\s+(?:be\s+)?issue"
)
SENTENCE = re.compile(
    r"(?s).+?(?:(?<=[a-z)\]\u201d\"])(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\bMme)(?<!\bMadam)\."
    r"(?=\s)|;|\n|$)"
)
LONGEST = 1500
FINDING_REACH = 1600
LAST_WORDS = 1300
NEAR = 60


def _sentences(text: str, start: int, end: int) -> Iterator[tuple[int, int, str]]:
    for match in SENTENCE.finditer(text, start, end):
        words = squeeze(match.group(0)).strip()
        if len(words) > 12:
            yield match.start(), match.end(), words


def remedies(text: str, start: int, end: int) -> list[Sign]:
    """The sentences of text[start:end] in which the court orders something that settles the result."""
    found = []
    for begin, stop, words in _sentences(text, start, end):
        if text[begin:stop].rstrip().endswith("?"):
            continue  # a question the class action will answer
        words = words[:LONGEST]
        for name, result, kind, pattern in REMEDIES:
            match = pattern.search(words)
            if (
                not match
                or result == "A"
                and (
                    NO_REMEDY.search(words[_clause_start(words, match.start()) : match.end()])
                    or DISMISSED.search(words)
                )
            ):
                continue
            if name == "enjoined" and re.match(r"[^.;]{0,120}\bunless\b", words[match.end() :]):
                continue
            if NOT_THE_COURTS_FINDING.search(words[: match.start()]):
                continue
            if name == "must be quashed" and NO_ERROR.search(words[: match.start()]):
                continue  # "did not err ... or come to a conclusion so unreasonable that her decision should be vacated"
            if name in ("money to pay", "relief due") and MONEY_FOR_COSTS.search(words[match.start() :]):
                continue
            if name == "ruled earlier" and ANOTHER_CASE.search(words):
                continue
            if name in (
                "enjoined",
                "minister prohibited",
            ):  # an injunction for good is the relief of the case itself
                kind = "stay" if PENDING.search(words) and not UNTIL_EXPIRY.search(words) else "case"
            if not result:
                result = "D" if match.group("v").lower() == "dismissed" else "A"
            found.append(Sign(name, result, kind, begin, stop, words[:600], sure=True))
            break
    if found:
        return found
    told = (told_in_passing(*sentence) for sentence in _sentences(text, start, end))
    return [sign for sign in told if sign]


def _clause_start(words: str, before: int) -> int:
    """Where the clause that holds words[before] begins, at most NEAR characters earlier."""
    start = max(0, before - NEAR)
    return max((clause.end() for clause in CLAUSE.finditer(words, start, before)), default=start)


def finding(sentence: str) -> str | None:
    """A when the sentence finds fault with the decision under review, D when it finds none, None when it is unclear."""
    sentence = NO_NEGATION.sub(" ", sentence)
    results = set()
    start = 0
    for clause in (*CLAUSE.finditer(sentence), None):
        part = sentence[start : clause.start() if clause else len(sentence)]
        for pattern, result, opposite in ((BAD, "A", "D"), (GOOD, "D", "A")):
            for word in pattern.finditer(part):
                # "the Court's intervention is not warranted": the negation follows
                before = part if INTERVENTION.match(word.group(0)) else part[: word.start()]
                negations = len(NEGATION.findall(before))
                results.add(opposite if negations % 2 else result)
        start = clause.start() if clause else 0
    return results.pop() if len(results) == 1 else None


def findings(text: str, end: int) -> list[Sign]:
    """What the last words of the reasons say about the decision under review, last first."""
    found: list[Sign] = []
    for begin, stop, words in _sentences(text, max(0, end - FINDING_REACH), end):
        if NOT_THE_COURTS_FINDING.search(words) or AFTERWORD.search(words) or len(words) > 700:
            continue
        result = finding(words)
        if result:
            name = "decision" if WHOLE_DECISION.search(words) else "point"
            found.append(Sign(name, result, "case", begin, stop, words, sure=False))
    return found[::-1]


ASKED_FROM = 2500
INVITATION_REACH = 1500
INVITATION = re.compile(
    r"(?i)\b(?:parties|counsel|part(?:y|ies)|minister|applicants?|respondents?|m[rs]s?\.?\s+[\w-]+)\b[^.\n]{0,80}\b(?:shall|will|may|(?:is|are)\s+"
    r"(?:requested|invited))\b[^.\n]{0,160}\b(?:certif\w+|questions?|costs)\b"
)
REVIEW = re.compile(
    r"(?i)\b(?:this\s+is\s+an?|these\s+are|in\s+this|the\s+(?:applicants?|appellants?)\b[^.]{0,80}|seeks?|seeking|brings?|"
    r"brought|by\s+way\s+of|hearing\s+of|before\s+me[^.]{0,30}|for)\s+(?:an?\s+|this\s+|the\s+|two\s+)?(?:applications?\s+"
    r"(?:for\s+judicial\s+review|(?:under|pursuant\s+to|made|brought)\s)|appeals?\b|judicial\s+review)"
)
STEP_ASKED = re.compile(
    r"(?i)\bmotions?\b|\bextension\s+of\s+time|\bstay\b|\bstatus\s+review|\bdiscovery\b|\bcosts\b|"
    r"\bcertif\w+\s+(?:of\s+)?(?:a\s+)?question|supplementary|adjourn|interlocutory|confidentiality|\bamend"
)
FIRST_PARAGRAPH = re.compile(r"(?m)^\s*\[?1\]?[.\s]")


HEADING = 1500
JUDGMENT = re.compile(
    r"(?m)(?i:^\W*(?:reasons\s+for\s+judge?ment|judge?ment(?:\s+and\s+reasons)?)\W*$)|\b(?:ADJUDGES|"
    r"JUDGMENT\s+is)\b"
)
SUPPLEMENTARY = re.compile(r"(?i)\bsupplement\w+|\bfurther\s+reasons|\bcosts\b")


def is_final(text: str, reading: Reading) -> bool:
    """A judgment, or an application or appeal decided: some result must be there."""
    if asks_for_review(text) or is_judgment(text):
        return True
    order = text[reading.reasons_end or len(text) : reading.text_end]
    return bool(JUDGMENT.search(order)) and not SUPPLEMENTARY.search(text[:HEADING] + order[:600])


def is_judgment(text: str) -> bool:
    """The heading calls the decision a judgment, and it is not a judgment on costs or a supplementary one."""
    heading = text[:HEADING]
    return bool(JUDGMENT.search(heading)) and not SUPPLEMENTARY.search(heading)


def asks_for_review(text: str) -> bool:
    """The first paragraphs name an application or an appeal, and no motion or other step."""
    first = FIRST_PARAGRAPH.search(text, 0, 9000)
    start = first.start() if first else 600
    opening = text[start : start + ASKED_FROM]
    return bool(REVIEW.search(opening)) and not STEP_ASKED.search(opening[:1500])


def _whole_sentence_from(text: str, position: int) -> int:
    """Where the sentence that holds this position begins."""
    return max(text.rfind("\n", 0, max(0, position)), text.rfind(". ", 0, max(0, position))) + 1


def _before_the_afterword(text: str, end: int) -> int:
    """The last paragraphs may only give the parties days to propose a question or to speak to costs."""
    invitation = INVITATION.search(text, max(0, end - INVITATION_REACH), end)
    return text.rfind("\n", 0, invitation.start()) + 1 or end if invitation else end


def unstated_result(text: str, reading: Reading) -> Sign | None:
    """The result that the order, the last words or the last findings of the reasons give away."""
    if reading.text_end is None or reading.reasons_end is None:
        return None
    end = _before_the_afterword(text, min(reading.reasons_end, reading.text_end))
    zones = [(end, reading.text_end), (_whole_sentence_from(text, end - LAST_WORDS), end)]
    if reading.order_start and reading.order_start < end:
        zones.insert(0, (reading.order_start, end))
    for start, stop in zones:
        found = remedies(text, start, stop)
        if found and (
            DIVIDED.search(text, start, reading.text_end) or start < end and MOOT.search(found[-1].words)
        ):
            return found[-1]._replace(sure=False)
        if found:
            if len({(sign.result, sign.kind) for sign in found}) == 1:
                return found[-1]
            return next(
                (s._replace(sure=False) for s in reversed(found) if s.kind == "case"),
                found[-1]._replace(sure=False),
            )
    if not asks_for_review(text):
        return None
    found = findings(text, end)
    on_decision = [sign for sign in found if sign.name == "decision"]
    telling = on_decision or (found if len(found) > 1 else [])
    return telling[0] if len({sign.result for sign in telling}) == 1 else None
