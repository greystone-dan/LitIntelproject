"""Federal Court: a last look at the order, point by point. Does it end the case, give judgment, or rule both ways?"""

from __future__ import annotations

import re
from dataclasses import replace

from .both_ways import INFRINGED, NOT_INFRINGED, PAYMENT
from .model import Answer, Point, Reading
from .order_points import ABBREVIATION, IN_PART

IS = (
    r"(?:is|are|be|was|were|will\s+be|shall\s+be|must\s+be)\s+"
    r"(?:(?:hereby|therefore|accordingly|peremptorily|thus|also|only|hence|otherwise)\s+)*"
)
# --- the whole claim or application is struck or dismissed ---
PLEADING = (
    r"(?:(?:second\s+|further\s+)?(?:fresh\s+as\s+|re-?)?amended\s+)?(?:statements?\s+of\s+claim|notices?\s+of\s+application)|"
    r"claims?|actions?|proceedings?|applications?\s+for\s+(?:leave\s+and\s+(?:for\s+)?)?judicial\s+review"
)
WHICH = (
    r"(?:\s+(?:in\s+(?:court\s+)?files?|filed|dated|commenced|issued|bearing|requesting|as\s+amended|itself|herein|"
    r"of\s+the\s+(?:plaintiffs?|applicants?))\b[^.;]{0,120}?)?"
)
CASE_ENDS = re.compile(
    rf"(?i)\b(?:{PLEADING}|(?P<bare>applications?)){WHICH}\s*,?\s*{IS}(?P<how>struck|dismissed|quashed|stricken)\b"
)
ENDING_WORD = re.compile(r"(?i)\b(?:struck|dismissed|quashed|stricken)\b")
STRUCK = re.compile(r"(?i)\b(?:struck|stricken)\b")
RULED_BEFORE = re.compile(r"(?i)\b(?:granted|allowed|struck|dismissed|quashed|set\s+aside)\b")
CLAUSE = re.compile(r"(?i)\bthat\b|\band\b|[,;:.)\]]")
ANOTHER_SUBJECT = re.compile(
    r"(?i)\b(?:to|of|for|in|on|from|by|with|under|or|may|relating|other|third|if|unless|motions?|appeals?|requests?|"
    r"stays?|leave|extension|reference|injunction|interlocutory|removal|dismiss\w*|strik\w+|quash\w*|convert\w*|join\w*|amend)\b"
)
STRIKING_ORDER = re.compile(
    r"(?i)\bcourt\s+issued\s+an\s+order\b[^.;]{0,40}\b(?:striking|dismissing)\s+(?:out\s+)?the\s+(?:application|action)\b"
)
# "the motion to strike the statement of claim, without leave to amend, is granted"
MOTION_TO_END = (
    r"(?i)\bmotions?\b[^.;]{0,60}?\bto\s+(?:strike|dismiss|quash)\s+(?:out\s+)?(?:(?!\bparts?\b|\bportions?\b)[\w'\u2019]+\s+){0,4}?"
    rf"(?:{PLEADING}|applications?(?!\s+(?:record|for)\b))\b(?:(?!\b(?:granted|allowed)\b)[^.;]){{0,120}}?\b"
)
MOTION_TO_END_GRANTED = re.compile(rf"{MOTION_TO_END}{IS}(?:granted|allowed)\b")
MOTION_TO_END_DISMISSED = re.compile(rf"{MOTION_TO_END}{IS}(?:dismissed|denied|refused)\b")
ON_CONDITION = re.compile(
    r"(?i)\bif\b|\bunless\b|\bfailing\b|\bin\s+default\b|\bin\s+the\s+event\b|\bshould\s+the\b"
)
WITHOUT_LEAVE = re.compile(
    r"(?i)\bwithout\s+(?:\w+\s+){0,3}(?:leave|possibility|opportunity)(?:\s+(?:to|for|of)\s+\w+)?"
)
MAY_COME_BACK = re.compile(
    r"(?i)\bleave\b[^.;]{0,80}?\bto\s+(?:\w+\s+and\s+)?(?:amend|re-?\s?file)\b|"
    r"\b(?:leave|may|shall|must|permitted|allowed|opportunity|days?|right)\b[^.;]{0,80}?\b(?:file|serve|submit|commence|start)\b[^.;]{0,40}?"
    r"\b(?:amended|fresh|new)\b|\bwithout\s+prejudice\b|\bright\s+to\s+re"
)
MAY_FILE_ANOTHER = re.compile(
    r"(?i)\b(?:plaintiffs?|applicants?|he|she|they)\s+(?:is|are|may|shall|has|have)\b[^.;]{0,80}?\b(?:file|re-?\s?file|serve|apply|re-?apply)\b"
    r"[^.;]{0,60}?\b(?:amended|fresh|new)\s+(?:statement\s+of\s+claim|notice\s+of\s+application|claim|application|pleading)"
)
A_SETTLEMENT = re.compile(
    r"(?i)\bsettlement\b[^.;]{0,120}\bapprov|\bapprov\w+\b[^.;]{0,120}\bsettlement|\breleasees?\b"
)
A_GROUP = (
    r"(?:the\s+)?(?:individual|corporate|following|said|personal|moving)?\s*(?:defendants?|respondents?)"
)
AGAINST_SOME = re.compile(
    rf"(?i)\bas\s+against\b|\bagainst\s+(?:them|{A_GROUP}\s*,?\s*(?-i:[A-Z(]))|"
    r"\b(?:dismissed|struck(?:\s+out)?)\s+against\s+(?!(?:the|all(?:\s+(?:of\s+)?the)?)\s+(?:defendants?|respondents?|crown)\b)"
)
SOME_DEFENDANTS = re.compile(  # "the co-defendant", "two of the defendants", "the personal defendants", "the Nunavut Defendants' motion"
    r"\b(?i:co-defendant|(?:some|one|two|three|four|several|certain)\s+of\s+the\s+defendants|(?:personal|individual)\s+defendants)\b|"
    r"\bThe\s+[A-Z]\w+\s+Defendants['\u2019]\s+motion|\bseveral\s+but\s+not\s+all\b"
)
ONLY_SOME_OF_IT = re.compile(
    r"(?i)\bwith\s+the\s+exception|\bexcept\b|\bin\s?sofar\b|\bin\s+so\s+far\b|\bthis\s+defendant\b|\bparagraphs?\b|"
    r"\bother\s+claims?|\bclaims?\s+(?:for|in|relating|that|based|under|of)\b|\bportions?\b|\bin\s+part\b|\bto\s+the\s+extent\b"
)
IN_RESPECT_OF = re.compile(r"(?i)\b(?:in|with)\s+respect\s+(?:of|to)\b")
OF_A_COUNTERCLAIM = re.compile(r"(?i)\bcounter[-\s]*$")
# --- a motion, an application or an appeal, granted, dismissed, or granted in part ---
MOTION = r"\b(?:(?:cross-?)?motions?|appeals?)\b"
MOTION_GRANTED = re.compile(rf"(?i){MOTION}(?:(?!\bmotions?\b)[^.;]){{0,400}}?\b{IS}(?:allowed|granted)\b")
MOTION_DISMISSED = re.compile(
    rf"(?i){MOTION}(?:(?!\bmotions?\b)[^.;]){{0,400}}?\b{IS}(?:dismissed|denied|refused|rejected)\b"
)
ANY_MOTION_GRANTED = re.compile(
    r"(?i)\bmotions?\b[^;]{0,300}?\b(?:granted|allowed)\b|\b(?:grants?|allows?)\b[^.;]{0,60}\bmotions?\b"
)
CASE_GRANTED = re.compile(
    rf"(?i)\b(?:applications?|judicial\s+reviews?|appeals?|actions?)\b[^.;]{{0,200}}?\b{IS}(?:allowed|granted)\b"
)
PARTLY_GRANTED = re.compile(
    rf"(?i)\b(?P<what>motions?|applications?|appeals?|actions?|judicial\s+review|requests?)\b(?:(?!\bcounter)[^.;]){{0,260}}?"
    rf"\b{IS}(?:allowed|granted|dismissed|maintained|upheld)\s*,?\s*(?:only\s+|but\s+)?{IN_PART}"
)
RULED_ON = r"(?P<what>motions?|applications?|appeals?|actions?|judicial\s+review)"
THE_REST_FAILS = re.compile(
    rf"(?i)\b{RULED_ON}\b(?:(?!\b(?:granted|allowed)\b)[^.;]){{0,200}}?\botherwise\s+(?:be\s+)?(?:dismissed|denied)\b"
)
THE_BALANCE_FAILS = re.compile(
    rf"(?i)\b(?:(?:balance|remainder|rest)\s+of|in\s+all\s+other\s+respects,?)\s+(?:the|this)\s+(?:[\w'\u2019]+\s+){{0,2}}?{RULED_ON}\b"
    rf"[^.;]{{0,60}}?\b{IS}(?:dismissed|denied)\b"
)
WITH_AN_EXCEPTION = re.compile(
    rf"(?i)\b{RULED_ON}\b[^.;]{{0,200}}?\b{IS}(?:granted|allowed|dismissed|denied)\b[^.;]{{0,120}}?"
    r"\b(?:except(?!\s+(?:that\s+(?:there|no)|against))|with\s+the\s+exception|apart\s+from)\b"
)
A_CLASS_ACTION = re.compile(r"(?i)\bcertified\s+as\s+a\s+class\b")
GOES_TO_TRIAL = re.compile(
    r"(?i)\baction\s+(?:shall|will|is\s+to|may)\s+proceed\s+to\s+trial\b|\bclaims?\b[^.;]{0,80}\bunaffected\b|"
    r"\bpartial\s+success\s+of\s+this\s+motion\b"
)
PARAGRAPHS_STRUCK = re.compile(
    rf"(?i)\bparagraphs?\b[^;]{{0,200}}?\bof\s+the\s+(?:\w+\s+){{0,3}}(?:claim|application)\b[^;]{{0,60}}?\b{IS}struck\b"
)
A_PART_OF_THE_MOTION = re.compile(
    rf"(?i)\bportions?\s+of\s+(?:the|this|his|her|their)\s+[^.;]{{0,40}}\bmotions?\b[^.;]{{0,300}}\b{IS}(?:dismissed|denied)\b|"
    rf"\bmotions?\b[^.;]{{0,80}}?\b{IS}(?:granted|dismissed)\s+(?:in\s?sofar|in\s+so\s+far|to\s+the\s+extent)\b|"
    rf"\bmotions?\b[^.;]{{0,80}}?\b{IS}(?:dismissed|denied)\s+for\s+all\b[^.;]{{0,60}}\bexcept\b"
)
A_SIDE_MATTER = re.compile(  # costs, evidence, papers, confidentiality: not what the decision is about
    r"(?i)\bcosts?\b[^.;]{0,80}\b(?:granted|allowed|denied|refused|dismissed)|\bstyle\s+of\s+cause|\bcertif|"
    r"(?<!\bconstitutional\s)\bquestions?\b|"
    r"\bamend\s+(?:his|her|its|their|the)\s+notice\s+of\s+motion|\border\s+(?:of|dated|granting|dismissing)\b|\bwas\b|"
    r"\bin\s+writing\b|\bheard\b|\bconsent\b|\baffidavits?\b|\bevidence\b|\bwhere\b|\bunless\b|"
    r"\bextension\s+of\s+time\s+(?:to|for)\s+\w+\s+(?:the|this|its|his|her)\s+(?:within\s+)?(?:appeal|motion)\b"
)
EVIDENCE = re.compile(
    r"(?i)\baffidavits?\b|\bevidence\b|\bcounter-?\s?claim|\bcosts?\b[^.;]{0,80}\bin\s+part"
)
FROM_A_PROTHONOTARY = re.compile(r"(?i)\bprothonotary|\bassociate\s+judge|\brule\s+51\b")
AN_APPEAL = re.compile(r"(?i)\bappeals?\b")
WHOSE = re.compile(
    r"(?i)\b(?:(plaintiffs?|applicants?|appellants?)|(defendants?|respondents?|attorney\s+general|crown|minister))\b"
)
# "dismissed in file IMM-1, and granted in file IMM-2"
FILE = r"(?:files?|dockets?|IMM-\d|T-\d|application\s+No)"
EACH_FILE = re.compile(
    rf"(?i)\b{IS}(?:(dismissed|denied)|(granted|allowed))\b[^.;]{{0,120}}\b{FILE}[^.;]{{0,120}}\b(?:and|but|while)\b"
    rf"[^.;]{{0,120}}\b(?(1)(?:granted|allowed)|(?:dismissed|denied))\b[^.;]{{0,60}}\b{FILE}"
)
# "the application of the male applicant is dismissed"; "the applications of the female applicant ... are sent back"
EACH_APPLICANT = re.compile(
    rf"(?i)\bapplications?\b[^.;]{{0,60}}\b(?:of|by|for)\s+the\s+(?:\w+\s+){{1,3}}?applicants?\b[^.;]{{0,60}}?\b{IS}"
    r"(?:(?P<lost>dismissed|denied)|(?:granted|allowed|sent\s+back|referred\s+back))\b"
)
# "the appeal on application No. 1 is allowed"; "the decisions on applications No. 2 and No. 3 stand"
OTHERS_STAND = re.compile(r"(?i)\bdecisions?\b[^.;]{0,140}\bstands?\W*$")
# --- judgment without a trial ---
JUDGMENT = r"(?:(?:summary|default)\s+(?:judge?ments?|trials?)|judge?ment\s+(?:by|in)\s+default)"
ASKED_FOR = re.compile(rf"(?i)(?<!partial\s)\b{JUDGMENT}|\brules?\s+(?:210|213|215|216)\b")
JUDGMENT_GIVEN = re.compile(
    rf"(?i)(?<!partial\s)\b{JUDGMENT}\b[^;]{{0,250}}?\b{IS}(?:granted|allowed)\b|"
    rf"\b(?:grant|allow)\w*\b[^.;]{{0,80}}(?<!partial\s)\b{JUDGMENT}"
)
NO_DEFENCE_LEFT = re.compile(
    r"(?i)\bliable\s+for\s+(?:the\s+)?infring|\bstatement\s+of\s+defence\b[^.;]{0,60}\bstruck\b"
)
BY_DEFAULT = re.compile(r"(?i)\bdefault\s+judge?ment|\bjudge?ment\s+(?:by|in)\s+default")
RULED_FOR = re.compile(r"(?i)\b(?:granted|allowed)\b")
PARTIAL_JUDGMENT = re.compile(r"(?i)\bpartial\s+(?:summary\s+)?judge?ment")
THE_REST_GOES_ON = re.compile(
    r"(?i)\b(?:proceeds?|continues?|go(?:es)?|entitled\s+to\s+proceed)\b[^.;]{0,60}\b(?:trial|action|issues?|claims?)\b|"
    r"\bas\s+this\s+action\s+proceeds|\bon\s+this\s+point\b|\bsummary\s+trial\s+is\s+to\s+be\b|\breferred\s+to\s+the\s+trial\b|"
    r"\bdismissing\s+the\s+defendants?['\u2019]?s?\s+defence\b|\bfixed\s+for\s+hearing\b|\badjourned\b"
)
ONE_QUESTION_ONLY = re.compile(
    r"(?i)\bissues\b|\b(?:this|that|the|an|genuine)\s+issue\b|\bparagraphs?\s+\d[^.;]{0,60}\b(?:claim|defence|pleadings?)\b|"
    r"\bdefence\s+at\b|\ball\s+claims\s+relating\b|\bduty\s+of\s+care\b"
)
NO_ISSUE = re.compile(r"(?i)\bno\s+(?:genuine\s+)?(?:serious\s+)?issues?\b")
AN_EARLIER_JUDGMENT = re.compile(
    r"(?i)\brules?\s+39[79]\b|\bset(?:ting)?\s+aside\b[^.]{0,60}\bjudge?ment|\bmodify\s+the\s+terms|\bcontempt\b"
)
# --- the plaintiff gets something that only a judgment gives ---
CITIZENSHIP_BY_FRAUD = re.compile(
    r"(?i)\bobtained\b[^.;]{0,60}\bcitizenship\b[^.;]{0,60}\b(?:false|fraud|knowingly)"
)
PERMANENT_INJUNCTION = re.compile(
    r"(?i)\bpermanent(?:ly)?\s+(?:injunct|enjoin|restrain|prohibit)|\benjoined\s+permanently"
)
ENTITLED = re.compile(
    r"(?i)\bplaintiffs?\s+(?:is|are)\s+entitled\s+to\s*(?::|$|(?:the\s+following|an?\s+(?:declaration|accounting)|judge?ment|payment|damages|recover)\b)"
)
HAS_JUDGMENT = re.compile(
    r"(?i)\bplaintiffs?\s+(?:shall\s+have|is\s+granted|are\s+granted)\s+(?:(?:(?:summary|default)\s+)?judge?ment|damages|an\s+injunction)\b|"
    r"\bjudge?ment\s+in\s+favou?r\s+of\s+the\s+plaintiffs?\s+(?:will|shall)\s+issue\b"
)
AGAINST_THE_DEFENDANT = re.compile(
    r"(?i)\bdefendants?\b[^.;]{0,160}\b(?:is|are)\s+liable\s+for\s+(?:passing|infring|copyright|trade)|\bdeclares?\s+that\s+the\s+defendants?\b|\bdefendants?\b[^.;]{0,120}\b(?:enjoined|restrained)\b"
)
PAYS = re.compile(
    r"(?i)(?<!plaintiff)\s(?:shall|will|must)\s+(?:\w+\s+){0,4}?pay\b(?![^.;]*\b(?:costs?|fees|disbursements)\b)"
    r"[^.;]*(?:\$|\bdamages\b|\bsums?\b)"
)
NOT_INFRINGED_IT = re.compile(r"(?i)\bdefendants?\b[^.;]{0,160}\b(?:has|have)\s+not\s+infringed\b")
A_CLAIM_IS_LOST = re.compile(
    r"(?i)(?<!counter)(?<!counter-)(?<!counter\s)\b(?:claims?|actions?|applications?)\b[^.;]{0,600}\b(?:is|are)\s+(?:hereby\s+)?dismissed\b"
)
SIDES = (
    (
        "A",
        re.compile(
            r"(?i)\b(?:for|to|in\s+favou?r\s+of)\s+(?:the\s+)?plaintiffs?\b|"
            r"\bplaintiffs?['\u2019]?s?['\u2019]?\s+(?:favou?r|motions?|requests?)\b"
        ),
    ),
    (
        "D",
        re.compile(
            r"(?i)\b(?:for|to|in\s+favou?r\s+of)\s+(?:the\s+)?(?:defendants?|crown)\b|"
            r"\b(?:defendants?|crown)['\u2019]?s?['\u2019]?\s+(?:favou?r|motions?|requests?)\b"
        ),
    ),
)
WHO_MOVES = (
    (
        "A",
        re.compile(
            r"(?i)\b(?:motions?|brought|made|filed|moved)\b[^.]{0,40}\bby\s+(?:the\s+)?plaintiffs?\b|"
            r"\bplaintiffs?\b(?:(?!\bdefendants?\b)[^.]){0,200}?\b(?:mov(?:es?|ed)|seeks?|(?:brings?|filed)\s+(?:a|this)\s+motion)\b"
        ),
    ),
    (
        "D",
        re.compile(
            r"(?i)\b(?:motions?|brought|made|filed|moved)\b[^.]{0,40}\bby\s+(?:the\s+)?(?:defendants?|crown)\b|"
            r"\b(?:defendants?|crown)\b(?:(?!\bplaintiffs?\b)[^.]){0,200}?\b(?:mov(?:es?|ed|ing\s+party)|seeks?|"
            r"(?:brings?|brought|filed)\s+(?:a|this)\s+motion)\b|"
            r"\b(?:strik|dismiss)\w*\s+(?:the\s+)?plaintiffs?['\u2019]?s?['\u2019]?\s+(?:action|claim)"
        ),
    ),
)
JUDGMENT_VARIED = re.compile(r"(?i)\bI\s+(?:would|will)\s+vary\s+the\s+judge?ment\s+(?:rendered|dated|of)\b")

ON_THE_CASE = ("main", "decision")
JUDGED = ("award", "declared")  # special orders that are a judgment on the case


def ends_the_case(words: str, a_motion_is_granted: bool) -> bool:
    """The whole claim or application is struck or dismissed, and it is the subject of the sentence."""
    if MOTION_TO_END_DISMISSED.search(words):
        return False
    if not ENDING_WORD.search(words) or _is_a_part(WITHOUT_LEAVE.sub("", words)):
        return False
    for match in CASE_ENDS.finditer(words):
        before = words[: match.start()]
        if ANOTHER_SUBJECT.search(CLAUSE.split(before)[-1]) or ON_CONDITION.search(before):
            continue
        if OF_A_COUNTERCLAIM.search(before):
            continue
        if re.search(r"(?i)\band\s+\W*(?:\w+\s+){0,3}$", before) and not RULED_BEFORE.search(before):
            if not re.search(r"(?i)\bare\b", match.group(0)):
                continue  # "the motion for an extension and the application ... is dismissed"
        if match.group("bare") and match.group("how").lower() != "struck" and not a_motion_is_granted:
            continue  # "this application is dismissed" may be the motion itself
        return True
    return False


def _is_a_part(words: str) -> bool:
    return bool(AGAINST_SOME.search(words) or ONLY_SOME_OF_IT.search(words))


def point_by_point(answer: Answer, english: Reading | None, court: str) -> Answer:
    """Check a sure answer against every point of the order."""
    if not english or answer.level != "certain" or answer.result not in ("A", "D", "M"):
        return answer
    if court == "FCA":
        found = english.said_in_part
        if answer.kind == "motion" and found and JUDGMENT_VARIED.search(found.words):
            return _changed(answer, found, "the judgment is varied", kind="motion", result="A")
        return _said(answer, english) or answer
    if court != "FC":
        return answer
    rules = (_each_file, _each_applicant, _the_case_ends, _the_plaintiff_wins, _judgment)
    for rule in (*rules, _only_a_part_ends, _partly, _said, _each_way):
        changed = rule(answer, english)
        if changed:
            return changed
    return answer


def _changed(answer: Answer, point: Point, why: str, **changes: str | None) -> Answer:
    return replace(answer, why=why, shown_by=point, ruled=None, **changes)


def _first(points: list[Point], pattern: re.Pattern[str]) -> Point | None:
    return next((point for point in points if pattern.search(point.words)), None)


def _on_the_case(answer: Answer) -> bool:
    return answer.kind in ON_THE_CASE or answer.kind == "special" and answer.matter in JUDGED


def ruling_sentence(english: Reading) -> Point | None:
    words = ABBREVIATION.sub(r"\1", english.sentence)
    return Point(words, english.start, english.end) if english.start is not None else None


def _each_file(answer: Answer, english: Reading) -> Answer | None:
    """ "The application is dismissed in file IMM-1, and granted in file IMM-2"."""
    sentence = ruling_sentence(english)
    found = _first([*english.points, *([sentence] if sentence else [])], EACH_FILE)
    if answer.result == "M" or not found:
        return None
    return _changed(answer, found, "one file granted, another dismissed", result="M")


def _each_applicant(answer: Answer, english: Reading) -> Answer | None:
    """One applicant wins and another loses, or some of the decisions under appeal stand."""
    if answer.kind not in ON_THE_CASE or answer.result == "M":
        return None
    found = [(m, p) for p in english.points for m in EACH_APPLICANT.finditer(p.words)]
    if len({bool(match.group("lost")) for match, _ in found}) == 2:
        return _changed(answer, found[0][1], "one applicant wins, another loses", result="M")
    stands = _first(english.points, OTHERS_STAND)
    if answer.result == "A" and stands:
        return _changed(answer, stands, "some of the decisions stand", result="M")
    return None


def _the_case_ends(answer: Answer, english: Reading) -> Answer | None:
    """The answer names a motion or an appeal, but the order strikes or dismisses the whole case."""
    points = english.points
    on_appeal = (
        answer.kind == "main" and answer.result == "A" and answer.why == "the order below is set aside"
    )
    if answer.kind == "motion":
        if STRIKING_ORDER.search(english.sentence):
            return replace(answer, kind="main", result="D", ruled=answer.ruled or ("motion", answer.result))
    elif not on_appeal and not (answer.kind == "main" and answer.result == "M"):
        return None
    granted = [point for point in points if ANY_MOTION_GRANTED.search(point.words)]
    ending = [
        point
        for point in points
        if ends_the_case(point.words, bool(granted))
        or MOTION_TO_END_GRANTED.search(point.words)
        and not _is_a_part(WITHOUT_LEAVE.sub("", point.words))
    ]
    whole = WITHOUT_LEAVE.sub("", " ".join(point.words for point in points))
    if not ending or MAY_COME_BACK.search(whole) or A_SETTLEMENT.search(f"{english.opening} {whole}"):
        return None
    if answer.kind == "main" and not on_appeal:
        on_the_case = [p for p in points if CASE_GRANTED.search(p.words) and p not in granted]
        if not granted or on_the_case or in_favour(points):
            return None
    return _changed(answer, ending[0], "the order ends the case", kind="main", result="D")


def in_favour(points: list[Point]) -> Point | None:
    """The plaintiff gets money, a declaration of infringement or a permanent injunction."""
    for point in points:
        words = point.words
        if PAYMENT.search(words) and not re.search(r"(?i)\bcosts?\b|\blump\s+sum\b", words):
            return point
        if INFRINGED.search(words) and not NOT_INFRINGED.search(words):
            return point
        if any(p.search(words) for p in (PERMANENT_INJUNCTION, CITIZENSHIP_BY_FRAUD, HAS_JUDGMENT)):
            return point
    return None


def _the_plaintiff_wins(answer: Answer, english: Reading) -> Answer | None:
    """Read as dismissed, from a counterclaim, one defendant or one head of damages, but the plaintiff has judgment."""
    points = english.points
    on_a_counterclaim = answer.kind == "side" and answer.matter == "cross"
    if answer.result != "D" or answer.kind not in (*ON_THE_CASE, "motion") and not on_a_counterclaim:
        return None
    if any(ends_the_case(point.words, True) for point in points):
        return None
    entitled = _first(points, ENTITLED)
    won = entitled
    if answer.kind != "motion":
        won = in_favour(points) or entitled or _first(points, AGAINST_THE_DEFENDANT)
    if not won:
        return None
    result = "M" if _first(points, A_CLAIM_IS_LOST) or _first(points, NOT_INFRINGED_IT) else "A"
    return _changed(answer, won, "the order gives judgment", kind="main", result=result)


def _judgment(answer: Answer, english: Reading) -> Answer | None:
    """The motion asks for judgment without a trial, and the order gives it: that decides the case."""
    if answer.kind != "motion" or answer.result not in ("A", "M"):
        return None
    points, opening = english.points, english.opening
    sentence = ruling_sentence(english)
    rulings = points or ([sentence] if sentence else [])
    whole = " ".join(point.words for point in points)
    if AN_EARLIER_JUDGMENT.search(f"{opening}\n{whole}") or PARTIAL_JUDGMENT.search(f"{opening} {whole}"):
        return None
    if THE_REST_GOES_ON.search(f"{whole} {english.sentence}"):
        return None
    given = _first(rulings, JUDGMENT_GIVEN)
    if not given and sentence:
        said = JUDGMENT_GIVEN.search(sentence.words)
        if said or ASKED_FOR.search(opening) and RULED_FOR.search(sentence.words):
            given = sentence
    asked = given or ASKED_FOR.search(f"{opening} {whole}") or NO_DEFENCE_LEFT.search(whole)
    won = in_favour(rulings)
    if won and (asked or answer.result == "A" and not PAYMENT.search(won.words)):
        return _for_one_side(answer, english, given or won, "A", won)
    if not given or ONE_QUESTION_ONLY.search(NO_ISSUE.sub("", f"{whole} {english.sentence}")):
        return None
    if answer.result == "A" and (ONLY_SOME_OF_IT.search(given.words) or AGAINST_SOME.search(given.words)):
        return None
    side = _side(given.words, SIDES) or _side(whole, SIDES) or _side(opening, WHO_MOVES)
    if not side and (BY_DEFAULT.search(given.words) or _first(points, PAYS)):
        side = "A"
    return _for_one_side(answer, english, given, side, given) if side else None


def _for_one_side(answer: Answer, english: Reading, given: Point, side: str, shown: Point) -> Answer | None:
    """Judgment for one side: the whole of it, unless the order says "in part" or refuses that side something."""
    in_part = any(
        PARTLY_GRANTED.search(point.words) and not EVIDENCE.search(point.words)
        for point in (*english.points, given)
    )
    if answer.result == "M" and not in_part:
        lost = {whose(p.words) for p in english.points if MOTION_DISMISSED.search(p.words)}
        in_part = not lost or None in lost or whose(given.words) in lost
    if side == "A":
        return _changed(
            answer, shown, "the order gives judgment", kind="main", result="M" if in_part else "A"
        )
    if in_part:
        return None
    return _changed(answer, shown, "judgment for the defendant", kind="main", result="D")


def _side(words: str, sides: tuple[tuple[str, re.Pattern[str]], ...]) -> str | None:
    found = {result for result, pattern in sides if pattern.search(words)}
    return found.pop() if len(found) == 1 else None


def _lost_whole(points: list[Point]) -> bool:
    """A claim, an action or an application is dismissed, with no word that limits it."""
    return any(
        A_CLAIM_IS_LOST.search(point.words)
        and not ONLY_SOME_OF_IT.search(point.words)
        and not IN_RESPECT_OF.search(point.words)
        for point in points
    )


def _only_a_part_ends(answer: Answer, english: Reading) -> Answer | None:
    """Read as dismissed, but only one claim or some of the defendants are out: a motion granted in part."""
    points = english.points
    if answer.kind not in ON_THE_CASE or answer.result != "D":
        return None
    struck = _first(points, STRUCK)
    if struck and _first(points, MAY_FILE_ANOTHER):
        return _changed(answer, struck, "struck, and a new claim may be filed", kind="motion", result="A")
    if any(ends_the_case(point.words, True) for point in points):
        return None
    against_some = [p for p in points if AGAINST_SOME.search(p.words) and ENDING_WORD.search(p.words)]
    if against_some and SOME_DEFENDANTS.search(f"{english.opening}\n{points[0].words}"):
        return _changed(answer, against_some[0], "only some defendants are out", kind="motion", result="A")
    goes_on = _first(points, GOES_TO_TRIAL) or not _lost_whole(points) and _first(points, PARAGRAPHS_STRUCK)
    if goes_on and _first(points, ENDING_WORD):
        return _changed(answer, goes_on, "only a part of the case ends", kind="motion", result="M")
    for point in points:
        partly = PARTLY_GRANTED.search(point.words)
        if partly and partly.group("what").lower().startswith("motion") and not EVIDENCE.search(point.words):
            return _changed(answer, point, "a motion granted in part", kind="motion", result="M")
    point = _first(points, A_PART_OF_THE_MOTION)
    if not point and against_some:
        refused = [
            p for p in points if MOTION_DISMISSED.search(p.words) and not MOTION_GRANTED.search(p.words)
        ]
        point = _first(points, MOTION_GRANTED) and _first(refused, ASKED_FOR)
    return _changed(answer, point, "a motion granted in part", kind="motion", result="M") if point else None


def _partly(answer: Answer, english: Reading) -> Answer | None:
    """The order itself says "in part"."""
    if answer.result == "M" or not (_on_the_case(answer) or answer.kind == "motion"):
        return None
    for point in english.points:
        partly = PARTLY_GRANTED.search(point.words)
        if not partly or EVIDENCE.search(point.words) and answer.kind != "motion":
            continue
        on_motion = partly.group("what").lower().startswith(("motion", "request"))
        if on_motion and answer.kind != "motion":
            if answer.result == "D" or any(CASE_GRANTED.search(p.words) for p in english.points):
                continue
        return _changed(answer, point, "said to be in part", result="M")
    return _the_rest_fails(answer, english)


def _the_rest_fails(answer: Answer, english: Reading) -> Answer | None:
    """ "The motion is otherwise dismissed", or "dismissed, with the exception of ..."."""
    points = english.points
    if any(ends_the_case(point.words, True) or A_CLASS_ACTION.search(point.words) for point in points):
        return None
    for point in points:
        if AGAINST_SOME.search(point.words):
            continue
        for pattern in (THE_REST_FAILS, THE_BALANCE_FAILS, WITH_AN_EXCEPTION):
            found = pattern.search(point.words)
            if found:
                kind = "motion" if found.group("what").lower().startswith("motion") else answer.kind
                if kind != answer.kind and _lost_whole(points):
                    return None
                return _changed(answer, point, "the rest is dismissed", kind=kind, result="M")
    return None


def _said(answer: Answer, english: Reading) -> Answer | None:
    """The order only says "allowed" or "set aside", the reasons say "allowed in part"."""
    said = english.said_in_part
    if not said or answer.result == "M" or answer.kind not in (*ON_THE_CASE, "motion"):
        return None
    if said.what.startswith("motion") and answer.kind != "motion":
        return None
    if said.what == "both ways" and english.points:
        return None  # the points of the order say it better
    if said.what == "both ways":
        return _changed(answer, said, "each side wins something", result="M")
    return _changed(answer, said, "said to be in part", result="M")


def _each_way(answer: Answer, english: Reading) -> Answer | None:
    """One motion is granted and another of the same party is dismissed."""
    if answer.kind != "motion":
        return None
    part = _first(english.points, A_PART_OF_THE_MOTION)
    if part and answer.result == "D":
        return _changed(answer, part, "a motion granted in part", result="M")
    granted = [p for p in english.points if _only(p, MOTION_GRANTED, MOTION_DISMISSED)]
    dismissed = [p for p in english.points if _only(p, MOTION_DISMISSED, MOTION_GRANTED)]
    if not granted or not dismissed:
        return None
    if FROM_A_PROTHONOTARY.search(english.opening) and _first(granted, AN_APPEAL):
        if not _first(dismissed, AN_APPEAL):
            return None  # the appeal is allowed, so the motion below fails
    sides = {whose(p.words) for p in granted}, {whose(p.words) for p in dismissed}
    if None not in sides[0] | sides[1] and not sides[0] & sides[1]:
        if answer.result == "A" or _first(english.points, PARTLY_GRANTED) or english.said_in_part:
            return None  # one side wins its own motion and defeats the other
        return _changed(answer, granted[0], "one side wins both motions", result="A")
    if answer.result == "M":
        return None
    return _changed(answer, granted[0], "one motion granted, another dismissed", result="M")


def _only(point: Point, this: re.Pattern[str], that: re.Pattern[str]) -> bool:
    words = point.words
    return bool(this.search(words)) and not that.search(words) and not A_SIDE_MATTER.search(words)


def whose(words: str) -> str | None:
    match = WHOSE.search(words[:120])
    return None if not match else "plaintiff" if match.group(1) else "defendant"
