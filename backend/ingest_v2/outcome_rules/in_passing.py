"""A ruling that no plain sentence states: "an order dismissing the motion will issue", "the certificate is reasonable" ..."""

from __future__ import annotations

import re

from .model import Sign


# whose: "the", "the applicant's", "Mr. Beder's", "this motion's"
WHOSE = (
    r"(?:(?:the|this|that|these|those|his|her|their|its|both|all|each)\s+)?"
    r"(?:(?:[A-Z][\w.&-]*\s+){0,3}[A-Z][\w.&-]*[\u2019']s?\s+|(?:the\s+)?(?:\w+\s+)?(?:applicant|respondent|plaintiff|defendant|"
    r"appellant|minister|crown|party|partie|intervener)s?[\u2019']?s?[\u2019']?\s+)?(?:[a-z]+\s+){0,2}?"
)
A_MOTION = (
    r"(?:motions?(?!\s+judge)|requests?|applications?\s+(?:for\s+(?:a\s+stay|an?\s+extension|leave)|to\s+(?:stay|strike|intervene|amend))|"
    r"extension\s+of\s+time|challenge)\b"
)
THE_CASE = (
    r"(?:(?:applications?|appeals?|actions?)\b(?!\s+(?:books?|records?|for\s+(?:a\s+stay|an?\s+extension|leave)|"
    r"to\s+(?:stay|strike|intervene|amend|proceed)))|judicial\s+reviews?\b|reviews?\b)"
)
# the rest of the sentence; the full stop of "Heneghan J." or "Mr." does not end it
WITHIN = r"(?:(?!\bno\s+costs?\b)(?:[^.;]|\.(?!\s+[A-Z\[])|(?<=\b[A-Z])\.|(?<=\b[MD][rs])\.|(?<=\bMrs)\.))"
ORDER_WILL_ISSUE = (
    r"\borders?\b(?=[^.;]*\b(?:will|shall)\b)(?![^.;]*\b(?:amended|varied|corrected)\b)[^.;]{0,60}\b"
)
IS_RULED = r"\b(?:is|are|will\s+be|shall\s+be|must\s+be|should\s+be)\s+(?:\w+ly\s+|therefore\s+|also\s+)?"
IN_THE_RESULT = (
    r"\b(?:in\s+the\s+result|accordingly|for\s+(?:these|those|that|the\s+(?:foregoing|"
    r"above))\s+reasons?)\b"
)
DISMISSING = (
    ORDER_WILL_ISSUE + r"(?:dismissing|denying|refusing|rejecting)\s+MATTER|"
    r"\b(?:sufficient|suffices?|enough)\s+to\s+dismiss\s+MATTER|"
    r"\bresult\s+of\s+which\s+is\s+to\s+dismiss\s+MATTER|\bthese\s+reasons\s+dismissing\s+MATTER|"
    r"\bconclude\s+to\s+the\s+dismissal\s+of\s+MATTER|\bconclude\s+that\s+MATTER\s+be\s+dismissed\b|"
    r"\b(?:court|I|we)\s+(?:declines?|refuses?)\s+to\s+hear\s+MATTER|"
    rf"\bMATTER{WITHIN}{{0,160}}?\b(?:will|shall)\s+not\s+be\s+(?:heard|considered)\b|"
    rf"\bMATTER{WITHIN}{{0,260}}?{IS_RULED}(?:dismissed|denied)\b|"
    rf"{IN_THE_RESULT}[^.;]{{0,20}}\bMATTER{WITHIN}{{0,160}}?\b(?:was|were)\s+dismissed\b"
)
GRANTING = (
    ORDER_WILL_ISSUE + r"(?:granting|allowing)\s+MATTER|\b(?:it|court)\s+grants\s+MATTER(?!\s+in\s+part)|"
    rf"\bMATTER{WITHIN}{{0,160}}?{IS_RULED}(?:granted|allowed)\b(?!,?\s+(?:to|in\s+part|leave))|"
    rf"{IN_THE_RESULT}[^.;]{{0,20}}\bMATTER{WITHIN}{{0,160}}?\b(?:was|were)\s+(?:granted|allowed)\b(?!,?\s+(?:to|in\s+part|leave))"
)
A_STAY = r"\bstay(?:\s+of\s+(?:his\s+|her\s+|their\s+|the\s+)?(?:removal|deportation|execution))?\b"
# (name, result, kind, pattern)
TOLD: tuple[tuple[str, str, str, re.Pattern[str]], ...] = tuple(
    (name, result, kind, re.compile("(?i)" + pattern))
    for name, result, kind, pattern in (
        ("motion dismissed", "D", "motion", DISMISSING.replace("MATTER", WHOSE + A_MOTION)),
        ("motion granted", "A", "motion", GRANTING.replace("MATTER", WHOSE + A_MOTION)),
        ("case dismissed", "D", "case", DISMISSING.replace("MATTER", WHOSE + THE_CASE)),
        ("case granted", "A", "case", GRANTING.replace("MATTER", WHOSE + THE_CASE)),
        (
            "dismissal asked and given",
            "D",
            "case",
            r"\bgranted\s+the\s+(?:\w+[\u2019']?s?[\u2019']?\s+)?motion\s+to\s+dismiss\b[^.;]{0,60}\b(?:application|action|appeal|claim)\b|"
            r"\binterests?\s+of\s+justice\b[^.;]{0,60}\bserved\s+by\s+dismissing\b",
        ),
        (
            "order sought",
            "A",
            "motion",
            r"\bthe\s+order\s+(?:sought|requested)(?:\s+by\s+the\s+\w+)?\s+(?:is|will\s+be)\s+granted\b|"
            r"\bshould\s+be\s+allowed\s+to\s+proceed\s+with\s+(?:his|her|its|their)\s+(?:application|appeal|action)\b",
        ),
        (
            "threshold not met",
            "D",
            "motion",
            r"\btime\b[^.;]{0,120}\bshould\s+not\s+be\s+(?:extended|enlarged)\b|"
            r"\b(?:motion|application)\s+to\s+strike\s+does\s+not\s+meet\s+the\b",
        ),
        (
            "stay given",
            "A",
            "stay",
            r"\bbalance\s+of\s+convenience\b[^.;]{0,30}\bfavou?rs\s+(?:the\s+)?(?:granting|grant|issuance)\b[^.;]{0,20}\bstay\b|"
            r"\b(?:met|satisfied|satisfies|meets)\s+(?:all\s+)?(?:of\s+)?the\s+(?:\w+\s+)?(?:requirements|conditions|test|criteria)\s+"
            rf"for\s+(?:a|the)\s+stay\b|\bexercised\s+my\s+discretion\s+to\s+grant\s+a\s+stay\b|(?<!\bfor\s)\ba\s+{A_STAY}\s+(?:has\s+been|was|is)\s+"
            rf"(?:issued|granted|in\s+order)\b|\b(?:I|court)\s+(?:hereby\s+)?orders?\s+a\s+{A_STAY}|"
            r"\bI\s+(?:have\s+)?granted\s+an?\s+(?:\w+\s+)?(?:injunction|stay)\b|"
            r"\b(?:order|recommendation|removal)\b[^.;]{0,60}\b(?:was|will\s+(?:therefore\s+)?be)\s+stayed\b",
        ),
        (
            "entitled",
            "A",
            "case",
            r"\b(?:[A-Z]\w+|(?:applicant|appellant|plaintiff|defendant)s?)\s+(?:is|are)\s+(?:therefore\s+)?entitled\s+to\s*"
            r"(?:(?::|the\s+following)\W*$|(?:be\s+paid\s+)?damages\s+in\s+the\s+(?:amount|sum)|be\s+paid\s+damages|an?\s+(?:binding\s+ruling|permanent\s+injunction|accounting)|"
            r"the\s+(?:requested\s+relief|relief\s+(?:sought|requested)))|"
            r"\b(?:is|are)\s+(?:jointly\s+|severally\s+|and\s+|both\s+)*liable\s+to\s+(?:the\s+)?\w+\s+for\s+the\s+(?:damage|loss)|"
            r"\bbe\s+held\s+liable\s+to\b|\bfinds?\s+that\s+the\s+defendants?\s+(?:has|have)\s+infringed\b|"
            r"(?<!\bnot\s)\bsatisfied\s+that\b[^.;]{0,200}\border\s+should\s+(?:issue|be\s+(?:issued|made|granted))\b|"
            r"\bcompliance\s+order\s+(?:will|shall|should)\s+issue\b|"
            r"\brespondent\s+shall\s+comply\s+with\s+the\s+requirement\b|"
            r"\bno\s+reason\s+why\s+the\s+order\s+should\s+not\s+issue\b|"
            r"\bcourt\s+will\s+order\s+the\s+expunge?ment\b|\bbe\s+entered\s+(?:on|in)\s+the\s+register\b|"
            r"\border\s+that\s+a\s+different\s+(?:\w+\s+){0,2}officer\b",
        ),
        ("certificate upheld", "A", "case", r"\bcertificate\b[^;]{0,220}\bis\s+reasonable\b"),
        (
            "citizenship by fraud",
            "A",
            "case",
            r"\bobtained\s+(?:his|her)\s+(?:canadian\s+citizenship|"
            r"permanent\s+residence)\s+by\s+(?:a\s+)?(?:false|fraud)",
        ),
        (
            "no reason to intervene",
            "D",
            "case",
            r"\b(?:not\s+(?:been\s+)?(?:persuaded|convinced|satisfied)\s+that|did\s+not\s+commit\s+any)\b[^.;]{0,200}"
            r"\b(?:warrant|justify|require)s?\s+(?:the\s+|our\s+|this\s+court[\u2019']s\s+)?intervention\b|"
            r"\bnot\s+persuaded\s+that\b[^.;]{0,60}\bjudge\s+committed\s+any\s+error\b|"
            r"\bdid\s+not\s+commit\s+any\s+(?:legal\s+or\s+factual\s+)?errors?\b|"
            r"\bunable\s+to\s+detect\s+any\s+error\b|\bfailed\s+to\s+identify\s+any\s+grounds?\b[^.;]{0,60}\binterfere\b",
        ),
        (
            "decision not unreasonable",
            "D",
            "case",
            r"\bno\s+basis\s+(?:for\s+concluding|to\s+conclude)\s+that\s+the\s+decision\s+(?:was|is)\s+(?:patently\s+)?unreasonable\b|"
            r"\bcannot\s+(?:say|conclude|find)\s+that\s+(?:it|the\s+(?:\w+[\u2019']?s?\s+)?decision)\s+(?:was|is)\s+(?:patently\s+)?"
            r"unreasonable\b|\bno\s+reason\s+to\s+disturb\b",
        ),
        (
            "no error below",
            "D",
            "motion",
            r"\b(?:prothonotary|(?:associate|case\s+management|motions?)\s+judge)\b[^.;]{0,100}\b(?:made\s+no\s+(?:\w+\s+)?error|"
            r"did\s+not\s+(?:err\b|commit))",
        ),
    )
)
HYPOTHESIS = re.compile(
    r"(?i)\b(?:if|whether|unless|until|after|once|when|where|failing\s+which|in\s+the\s+event|otherwise|were\s+to|would|could|might|"
    r"may(?!\s+\d)|mean\s+that|argu(?:es?|ed|ing|ments?)|submit\w*|contend\w*|acknowledg\w+|asks?|asked|seeks?|costs?|"
    r"(?-i:Should)\s+(?:the|he|she|it|they|this))\b"
)
SUPPOSED = re.compile(r"(?i)(?<!\bas\s)\b(?:if|unless|failing\s+which|in\s+the\s+event)\b")
LONGEST = 1500


def told_in_passing(begin: int, stop: int, words: str) -> Sign | None:
    """The first ruling that the sentence text[begin:stop] tells, unless it is only supposed."""
    if len(words) > LONGEST or words.endswith("?"):
        return None
    matches = [(pattern.search(words), entry) for *entry, pattern in TOLD]
    matches = sorted(((m, entry) for m, entry in matches if m), key=lambda found: found[0].start())
    if not matches:
        return None
    match, (name, result, kind) = matches[0]
    for other, entry in matches[1:]:
        # "in commencing their appeal, their motion ... will be denied": the motion is what is ruled on
        if entry[1:] == [result, "motion"] and "," in words[match.start() : other.start()]:
            match, (name, result, kind) = other, entry
    if HYPOTHESIS.search(words[: match.start()]) or SUPPOSED.search(match.group(0)):
        return None
    return Sign(name, result, kind, begin, stop, words[:600], sure=True)
