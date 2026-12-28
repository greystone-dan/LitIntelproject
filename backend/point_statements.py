"""What a judge says a cited paragraph stands for, in the judge's own words, and which wording says it best. No model, no database.

A judge who cites paragraph 25 of a decision nearly always says the point first: "Findings of misrepresentation must be made on clear
and convincing evidence (Xu at para 16)". `said_of` finds those words for one citation and `choose` picks, from every decision that
cites a paragraph, the wording that states the law most clearly. A wording is cut, never reworded.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

CITED = "\x01"  # stands for one letter of a citation while the words around it are read
SHORTEST, LONGEST = 45, 330
FEWEST_WORDS = 7  # once the citations are out
CLEAR = 0.5  # `clarity` below which a wording is not used

_SHORT_FORMS = "".join(
    rf"(?<!\b{word}\.)"
    for word in ("v", "c", "para", "paras", "No", "no", "Mr", "Ms", "Mrs", "Dr", "Me", "s", "ss", "p", "pp", "St", "al", "cf", "e.g", "i.e", "r", "rr", "Inc", "Ltd", "Corp", "art", "[A-Z]")
)
_SENTENCE_END = re.compile(r"(?<=[.?!])" + _SHORT_FORMS + r"[\"\u201d\u2019')\]]*\s*(?:\[\d{1,3}\]\s*)?\s+(?=[A-Z\u201c\"\u2018\[(\x01])|\n+")
_WORD = re.compile(r"[a-z]{3,}")
_COMMON = frozenset(
    "the and that was for with not are has have had which from this case para paras also see such any may will its their they been were being "
    "than then there these those who whom whose can could would should must does did into upon only other when where whether while under "
    "canada court courts judge justice federal appeal supreme decision decisions paragraph citizenship immigration minister refugees applicant applicants respondent".split()
)

_SAYS = (
    r"(?:has|have|had|also|again|recently|repeatedly|consistently|previously|clearly|correctly|further|since|then|long|often|explicitly|succinctly|properly|\s)*\s*"
    r"(?:held|holds?|found|finds?|stated?|states|noted?|notes|wrote|writes|observed?|observes|explained?|explains|confirmed?|confirms|concluded?|concludes|emphasi[sz]ed?|emphasi[sz]es"
    r"|reiterated?|reiterates|established?|establishes|recogni[sz]ed?|recogni[sz]es|determined?|affirmed?|affirms|ruled|reminded? us|reminds us|made (?:it )?clear|makes? (?:it )?clear"
    r"|provided?|provides|teaches|instructs|indicated?|indicates|cautioned?|cautions|stressed|underlined|underscored|said|put it (?:this way|thus|well|succinctly|as follows)|summari[sz]ed|accepted|acknowledged|clarified|clarifies|pointed out|specified|warned|decided)"
)
_WHO = (
    r"(?:this court|the court|our court|the federal court(?: of appeal)?|the supreme court(?: of canada)?|the fca|the scc|(?:mr\.? |madam |associate )?(?:chief )?justice [\w\u2019'\- ]{2,30}|the majority"
    r"|my colleagues?(?:,? justice [\w\u2019'\- ]{2,30},?)?|[A-Z][\w\u2019'\-]+ (?:JA?|CJ|ACJ|J\.A?\.?)|the (?:case ?law|jurisprudence|authorities|courts?)|courts?|it|he|she|they|parliament)"
)
_LEADS = re.compile(
    r"^(?:(?:however|moreover|further|furthermore|finally|indeed|additionally|in addition|thus|therefore|hence|accordingly|consequently|similarly|likewise|rather|again|in turn|conversely|by contrast|in contrast|stated simply|as noted|as mentioned|as stated|first|firstly|second|secondly|third|thirdly"
    r"|lastly|also|as well|in other words|in short|in sum|in fact|of course|nevertheless|nonetheless|that said|as such|as a result|in this regard|in this respect|in that regard|on the other hand|at the same time|to be clear"
    r"|simply put|put simply|put another way|stated differently|in general|as a general rule|and|but|or|yet|so|in essence|specifically|in particular|notably|importantly|more recently|recently|to begin with|in any event|after all|in conclusion|equally important(?:,? however)?|that being said|having said that|in general terms"
    r"|in my (?:view|opinion|respectful view)|with respect|by way of background|as a starting point|on this point|for example|for instance)\s*,\s*"
    r"|(?:and|but|or|yet|also|thus|therefore|hence|moreover|rather)\s+(?=[a-z])"
    r"|\[\d{1,4}\]\s*|(?:\(?[a-z0-9ivx]{1,4}[.)]|[-\u2013\u2022\u25cf])\s+)",
    re.I,
)
_OPENINGS = tuple(
    re.compile(pattern, re.I)
    for pattern in (
        # "It is well established that", "There is no doubt that"
        r"^(?:it is|it's|it has (?:long )?been|it was)\s+(?:also |now |equally |generally |indeed |further |thus |therefore )*(?:trite(?: law)?|well[- ](?:established|settled|recogni[sz]ed|known|accepted)|settled(?: law)?|established|clear|accepted|recogni[sz]ed|common ground|undisputed|not disputed|axiomatic|beyond dispute|held|important to note|worth noting|noteworthy|worth recalling|important to remember)"
        r"(?: (?:in|by|under|from|law|at|and settled)[^,.;]{0,45}?)?\s*,?\s+that\s+",
        r"^(?:there is no (?:doubt|dispute|question)|there can be no (?:doubt|dispute|question))\s+that\s+",
        # "The Federal Court of Appeal has held that", "As Justice X noted in <case>,", "In <case>, the Court held that"
        rf"^(?:in|at)\s+[^.;]{{0,140}}?\x01[^.;]{{0,60}}?,?\s*{_WHO}\s*,?\s*{_SAYS}(?:[^.;:]{{0,50}}?)?\s*,?\s+(?:that\s+|:\s*)",
        rf"^{_WHO}(?:\s*,?\s*(?:in|at|per)\s+[^.;]{{0,100}}?)?\s*,?\s*{_SAYS}(?:[^.;:]{{0,60}}?)?\s*,?\s+(?:that\s+|:\s*)",
        rf"^as\s+(?:(?:was |were |has been |have been )?{_SAYS}|{_WHO}[^.;,]{{0,80}}?\s*{_SAYS}|the (?:respondent|minister|applicants?)[^,;.]{{0,60}})[^.;,]{{0,130}}?,\s*",
        r"^(?:as|pursuant to|according to|following|under|per)\s+[^.;,a-z]{0,20}\x01[\x01\s,()\[\]]*,\s*",
        r"^(?:according to|pursuant to|in accordance with|based on|on the basis of|consistent with)\s+(?:the |this court's |established |settled |prevailing |relevant )*(?:case ?law|jurisprudence|authorities)[^,;.]{0,40},\s*",
        r"^(?:the|this court's|our|established|settled|well-settled|recent|prevailing|a long line of)\s*(?:\w+\s){0,3}(?:case ?law|jurisprudence|authorit(?:y|ies)|decisions?|cases)[^.;,:]{0,70}?\s(?:is clear|makes? (?:it )?clear|establish(?:es|ed)?|holds?|held|confirms?|confirmed|indicates?|provides?|shows?|teaches|recogni[sz]es?|has recogni[sz]ed|has established|has held|demonstrates?|suggests?|states?|stands? for the (?:proposition|principle))\s+that\s+",
        r"^\x01[\x01\s,()\[\]]*(?:is (?:also )?authority for the proposition|stands? for the (?:proposition|principle)|" + _SAYS + r")[^.;:]{0,30}?\s*(?:that\s+|:\s*)",
        r"^in the words of [^,;.]{2,60},\s*",
        # "I agree with the Respondent that", "I would add that"
        r"^i\s+(?:also |further |would |must |do |fully |therefore |accordingly |generally |should )*(?:agree|note|accept|acknowledge|recogni[sz]e|observe|recall|add|find|am mindful|am aware|am also mindful|emphasi[sz]e|appreciate|understand|reiterate|begin by noting|start by noting|am of the view|am of the opinion|hasten to add)"
        r"(?:\s+(?:with|and|here|at the outset|first)[^,;.]{0,60}?)?\s*,?\s+that\s+",
        r"^(?:the )?(?:parties|applicants?|respondents?|both parties)\s+(?:\w+\s){0,2}(?:agree|accept|acknowledge|concede|correctly (?:note|state|point out|submit)|rightly (?:note|state|point out|submit))s?\s+that\s+",
        r"^(?:one must (?:remember|recall|bear in mind)|it (?:must|should|bears) (?:also |not )?be (?:remembered|recalled|noted|emphasi[sz]ed|forgotten|kept in mind|borne in mind|stressed)|it bears (?:noting|repeating|emphasi[sz]ing)|suffice it to say|this is because|this means|the reason is|recall|keep in mind)\s*(?:that)?\s+",
        r"^(?:the (?:general |basic |guiding |governing |applicable |legal |established )*(?:principle|rule|proposition|law) (?:is|remains)(?: clear| well settled| settled)?|the law is (?:clear|settled|well settled|well established))\s*,?\s*that\s+",
    )
)
_TRAILS = re.compile(
    r"(?:\b(?:see|see also|see generally|see for example|see for instance|see e\.?g\.?|for example|for instance|e\.?g\.?|citing|quoting|cited in|referring to|relying on|per|as (?:stated|noted|held|explained|set out|established|discussed|described|found|confirmed|outlined|summari[sz]ed|articulated|observed|recogni[sz]ed|determined|reiterated)"
    r"(?: by [\w\u2019'. ]{2,50}?)?(?: in| at)?|(?:and|or|in|at|by|from|under|also|as in|as per|cf|following|pursuant to|according to|both|among others|inter alia|and more recently|more recently|most recently|recently|above|supra|ibid|emphasis (?:added|in original|mine)))\b|\b(?:see,?\s+(?:also,?\s+)?)?(?:e\.g|i\.e)\.)[\s,;:(\[\u2013\u2014-]*$",
    re.I,
)

# Words of a party, or about one person's facts: not a statement of law.
_PARTY = re.compile(
    r"\b(?:applicants?|respondents?|minister|appellants?|defendants?|plaintiffs?|claimants?|counsel|crown|attorney general|she|he|they|parties)(?:\u2019s|'s|s\u2019|')?\s+(?:\w+ly |also |further |now |then |first |again |do |does |did |has |have |had |would )*"
    r"(?:submit|submits|submitted|argue|argues|argued|rel(?:y|ies|ied)|contends?|contended|asserts?|asserted|says?|said|maintains?|maintained|alleges?|alleged|disagrees?|disputes?|complains?|cites?|cited|refers?|referred|points? to|pointed|takes? (?:issue|the position)|took|suggests?|suggested|challenges?|urges?|counters?|replies|responds?|claims? that|claimed|believes?|seeks?|sought|raises?|raised|notes?|noted|points? out|emphasi[sz]es?|emphasi[sz]ed|stress(?:es|ed)|is correct|are correct|agrees?|agreed|put|filed|adduced|provided|failed|did|was|were|had)\b"
    r"|\b(?:submissions?|arguments?|argument is|position is|contention) (?:is|are|was|were|that|of)\b|\b(?:suggested|argued|advanced|submitted|raised) by the \w+|\baccording to (?:the|counsel|him|her)\b|\b(?:is|are|was|were) (?:\w+ )?(?:argued|submitted|alleged|said) (?:to|that)\b",
    re.I,
)
_PARTY_SPEAKS = re.compile(  # "The applicant, citing <case>, submits that", "The Applicants invoke jurisprudence", also in French
    r"^(?:(?:the|both|all|counsel for the|l[ea]s?|the principal)\s+)?(?:applicants?|respondents?|minister|appellants?|claimants?|parties|counsel|crown|intervener|demandeurs?|demanderesses?|d\u00e9fendeurs?|d\u00e9fenderesses?|ministre)\b(?:(?!\b(?:must|has|have|bears?|is|are|can|cannot|may|should|needs?|who|whose|whom|doit|doivent|a|peut)\b)[^.;]){0,80}?\b"
    r"(?:submits?|submitted|argues?|argued|invokes?|invoked|claims?|claimed|contends?|contended|asserts?|asserted|maintains?|alleges?|alleged|rel(?:y|ies|ied) (?:up)?on|points? to|urges?|suggests?|says?|states?|stated|explains?|explained|advances?|advanced|interprets?|adds?|added|insists?|believes?|acknowledges?|concedes?|observes?|reminds?"
    r"|soutien(?:t|nent)|soumet(?:tent)?|pr\u00e9tend(?:ent)?|all\u00e8guent?|affirment?|invoquent?|pla?ident?|font valoir|fait valoir)\b(?! (?:to|for|must|is|are|was|were)\b)",
    re.I,
)
_NAME_SPEAKS = re.compile(  # "Kaur submits that", "The Brownes next argue"
    r"^(?:(?:The|Both|Mr|Ms|Mrs|Mme|Dr)\.? )?(?!Applicants?|Claimants?|Officers?|Courts?|Parties|Counsel|Parliament)[A-Z][\w\u2019'-]+(?: (?:and )?[A-Z][\w\u2019'-]+){0,3} (?:\w+ )?(?:submits?|argues?|contends?|asserts?|alleges?|maintains?|claims|pleads?|suggests?|relies|soumet|soutient|pr\u00e9tend)\b"
)
_ONE_SIDE = re.compile(  # "The Applicant is inviting this Court to": about the one before the court, unless it says what a party must do
    r"^the (?:applicants?|respondents?|appellants?|claimants?)\b(?!\u2019|')(?!(?: \w+){0,4} (?:must|onus|burden|bears?|may|cannot|can|should|entitled|required?|needs?|obliged|duty|presumed|carr(?:y|ies)|responsible|bound|who)\b)", re.I
)
_FACTS = re.compile(
    r"\b(?:Mr|Ms|Mrs|Dr|Mme|Madam)\b\.?|\b(?:in (?:this|the (?:present|instant|current)) (?:case|matter|application|instance|situation|circumstances?|file|proceeding)|in the (?:case|matter) (?:at bar|before)|here,|before me|at hand|at issue here|in (?:this|that) (?:regard|respect)|the application (?:is|fails|must|should|will|for judicial review)|statement \[\d|the case at bar|the present (?:case|matter|application|circumstances)"
    r"|on the facts|(?-i:I) [a-z]+|my (?:view|opinion|colleague|reasons)|me\b|(?:situation|circumstances|evidence|facts|applicants?|officer|case) here\b|we (?:have|are|find)|today|does not apply|as (?:discussed|noted|mentioned|stated|set out|indicated|explained) (?:above|below|earlier)|the (?:above|following|foregoing|aforementioned|impugned)|above-noted|principal applicant|the court (?:will|therefore|also|further|now|is (?:of|not|satisfied|persuaded|also)|finds|agrees|accepts|concludes|notes)|therefore,? (?:i|the)|this (?:officer|application|decision|applicant|judicial review|argument|error|finding|issue|matter)|these (?:applicants?|reasons|errors|findings|documents|facts))\b",
    re.I,
)
_HISTORY = re.compile(r"\b(?:the (?:officer|rad|rpd|board|panel|tribunal|member|iad|id|delegate|agent|visa officer|court|judge|irb|cbsa)|justice [\w\u2019'-]+|[A-Z][\w\u2019'-]+ J\.?)(?:\u2019s|'s)?\s+(?:\w+ly |also |then |further )*(?:was|did|had|found|held|erred|failed|considered|concluded|noted|stated|determined|rejected|refused|applied|relied|could|cannot|neither|believed|accepted|doubted|reached|came|provided|is|has|gave|made|ignored|assessed|reviewed|wrote|observed|explained|dismissed|allowed|granted|set aside|upheld|reiterated|quoted)\b", re.I)
_RULE = re.compile(
    r"\b(?:must|may|should|shall|cannot|can|is|are|requires?|do(?:es)? not|need not|has|have|will|would|bears?|applies|apply|entitled|presum\w+|onus|burden|test|threshold|duty|obligation|required?|obliged|owed?|deference|considered|sufficient|insufficient|unreasonable|reasonable|open to|incumbent|depends?|arises?|include[sd]?|refers?|means|constitutes?)\b",
    re.I,
)
_POINTS_BACK = re.compile(
    r"^(?:this(?! court (?:must|should|cannot|can|will|may|owes|is not))|that|these|those(?! who)"
    r"|it(?! is (?:not |also |only |therefore |generally |always |equally |thus |solely |then |never )*(?:open|incumbent|for|up to|necessary|sufficient|insufficient|enough|an? \w+|unreasonable|reasonable|possible|impossible|appropriate|important|essential|permissible|improper|proper|unnecessary|presumed|within|when|where|perverse|unfair|the (?:role|function|duty|responsibility|task|job|applicant|claimant|officer|board|burden|onus)|unlawful|inappropriate|impermissible|clear)\b)|he|she|they|his|her|their|its|here|there(?:in|after|fore)|such|both|neither|either|another|one such|the (?:same|latter|former|other|second|third|first|next|answer|reason|result|exception|case|cases|point|panel|member|provision|section|passage)\b(?= (?:is|are|was|were|has|does|did|can|also|here)\b)|in (?:that|this|these|those|such)|for (?:this|that|these|those) reasons?|to (?:this|that) end|as (?:such|this)|if so|when (?:this|that)|at that|doing so|nor|otherwise|instead)\b",
    re.I,
)
_POINTS_BACK_SOON = re.compile(r"^(?:[\w\u2019'-]+ ){1,3}(?:this|these|those)\b(?! (?:court|act|country|who|whose|that|which|section|provision|regulations?))", re.I)
_NAMES_A_CASE = re.compile(r"^[A-Z][a-z]+ (?:notes?|relies|argues|holds|stands|concerned|involved|dealt|also|was|is (?:a|the) (?:case|decision))\b")
_ONE_PERSON = re.compile(r"\b[Tt]he (?:Applicant|Respondent|Claimant|Appellant)s?\b")  # capitals: the one before the court
_ONE_DECISION = re.compile(r"^(?:the (?:officer|board|rad|rpd|panel|member|iad|tribunal|delegate|agent)(?:\u2019s|'s) (?:\w+ )?(?:analysis|reasoning|conclusion|view|approach|finding|assessment)\b(?! (?:must|should|may|need|cannot|can|will|does not have))|(?:together|along) with\b)", re.I)
_ABOUT_CASES = re.compile(r"^(?:there are|there is|many|several|some|other|numerous|a number of|in a number of) (?:\w+ ){0,2}(?:decisions?|cases?|jurisprudence)\b", re.I)
_NOT_A_STATEMENT = re.compile(r"^(?:the parties|both parties|because [\u201c\"]|(?:how|why|who)\b|what (?!is required|matters|is important|constitutes|is reasonable)|does|do|is|are|was|were|has|have|had|we know from|examples? include|see|citing|quoting|cf|emphasis|footnotes?|references?|analysis|issues?|background|overview|conclusion|decision)\b|\?$|\b(?:as follows|the following|set out below|reproduced below|reads?|states|stated|wrote|said)\s*[.:]?$", re.I)
_JUDGE = re.compile(  # "As Justice X put it", "per X J.A.": these words stand beside who won, and a judge's name must not
    r"\b(?:[Jj]ustices?|[Jj]udges?|[Jj]uges?|[Pp]rothonotary|[Pp]rothonotaries|[Pp]rotonotaire|Member|Madam|JUSTICE|[Hh]onou?rable|[Cc]olleagues?,?|[Cc]oll\u00e8gues?,?) (?!Canada|Centre|Laws|Act\b|Advocate|States?\b|and\b)(?:(?:[Dd]e|[Vv]on|[Vv]an|[Ll]e|[Ll]a) |[Ll][\u2019'])*[A-Z\u00c0-\u00dc]"
    r"|^[A-Z][a-z][\w\u2019'-]+ and [A-Z][a-z][\w\u2019'-]+, [a-z]|\b[Cc]hief [Jj]ustice\b|\b[Jj]uge en chef\b|\bsee,?(?: also)?(?: e\.?g\.?,?)? \([A-Z][\w\u2019'-]+\)|\b[A-Z][\w\u2019'-]+,? (?:JJ?\.? ?A?|C\.? ?J\.? ?C?|A\.? ?C\.? ?J|D\.? ?J)(?:\.|(?=[\s,:;)\u2019'\]]|$))"
)
_NOT_NAMES = frozenset("Canada Canadian Council Refugee Refugees Association Lawyers Law Act Court Federal Attorney General Public Safety Emergency Preparedness Citizenship Immigration Employment Social Development International Committee Little Case The And Doe Inc Ltd Corp".split())
_SLOT = re.compile(  # "The Court in remarked that", "cited this decision in for the principle": the name of a decision was taken out
    r"\b(?:in|of|by|from|see) (?:remarked|noted|stated|held|said|wrote|observed|explained|concluded|addressed|indicated|affirmed|confirmed|considered that|found that|seems?|suggests?|which suggest|for the (?:principle|proposition)|v\.|c\.)(?= |$)"
    r"|\b(?:held|stated|said|noted|observed|explained|concluded|affirmed|confirmed|court|appeal|decision|judgment) in (?:that (?!case|decision|matter|regard|respect|context|judgment)|is |was |for |observed|and )|\b(?:relying on|refers to|refer to) (?:for|in|and)\b|(?:^| )(?:v|c)\. \(", re.I
)
_FRAGMENT = re.compile(r"^(?:(?:and|but|or|so|yet|nor)\b|when (?:it|they|he|she) (?:is|are|was|were|does|do|did)(?: not)?,)|\b(?:by|of|for|from|on|in|to|with) (?:this|that|these|those|such an?) (?:failure|error|omission|mistake|breach|argument|submission|allegation)s?[.\u201d]*$", re.I)
_HOLE = re.compile(r"\b(?:in|with|by|to|at|of|from|see|and|or|as|per|under|including|citing|quoting|following|such as|namely) ?[,:;](?! (?:for example|for instance|inter alia|among|if|when|where|at|in|by|or|on|to)\b)|\b(?:stated|held|noted|said|set out|explained|per) in \u201c", re.I)  # where a citation was taken out
_CUT_SHORT = re.compile(r"\b(?:the|a|an|of|to|in|by|for|with|from|and|or|that|which|at|as|on|see|is|are|was|were|be|has|have|justice|mr|ms|than|because|if|when|where|while|although|its|their|his|her|under|between|not|para|paras|section|subsection|paragraph|including|citing|quoting|following|such as|namely|see (?:also )?(?:the )?(?:decisions?|cases?|reasons|authorities|jurisprudence)|(?:that|whether|if|because|which) (?:he|she|it|they|the \w+))[.\s]*$", re.I)
_OF_REVIEW = re.compile(r"\b(?:standards? of review|reviewable (?:on|against|under)|review(?:ed)? (?:on|against|under|for|by applying) (?:a |the )?(?:standard|reasonableness|correctness)|(?:reasonableness|correctness) (?:standard|review|is|applies|as)|standard of (?:reasonableness|correctness)|presumption (?:of|that) reasonableness|presumptively|patent(?:ly)? unreasonable|reasonableness simpliciter|(?:applicable|appropriate|deferential) standard|that of (?:reasonableness|correctness)|(?:considerable|significant|great|substantial|degree of|entitled to|owed|show|accord\w*|afford\w*|due) deference|norme de)\b", re.I)
_FRENCH = re.compile(r"\b(?:est|les|des|que|une|dans|qui|la|le|du|pour|sur|pas|aux?|par|sont|cette)\b", re.I)
_LAW_NAMED = re.compile(r"\b(?:v\.?|c\.) [A-Z]|\b(?:19|20)\d\d (?:FC|FCA|SCC|CanLII)\b|\bparas?\.? \d", re.I)


def words(text: str) -> set[str]:
    """The words that say something, cut to a common beginning so that "refused" and "refuses" are one."""
    return {re.sub(r"(?:ations?|ically|ment|ness|ings?|edly|ies|ied|ed|es|ly|al|s|e|y)$", "", w) if len(w) > 5 else w for w in _WORD.findall(text.lower()) if w not in _COMMON}


def _tidy(text: str) -> str:
    """The words without the citations in them."""
    text = re.sub(r"\s*[(\[][^()\[\]\x01]{0,40}\x01[^()\[\]]*[)\]]", "", text)  # (Vavilov at para 100)
    text = re.sub(r"[\s,;:]*\x01+(?:[\s,;&]*(?:and|see also|also|or)?[\s,;]*\x01+)*", " ", text)
    text = re.sub(r"\[\s*(?:emphasis|citations?|my emphasis|underlin|footnotes?|references?|translation|sic)[^\]]*\]|\(\s*(?:emphasis|citations?|footnotes?|underlin)[^)]*\)", "", text, flags=re.I)
    text = re.sub(r"\(\s*(?:and\s+)?(?:the\s+)?(?:cases|authorities|decisions|jurisprudence)[^)]{0,30} cited[^)]*\)", "", text, flags=re.I)
    text = re.sub(r"\(\s*[,;.]*\s*\)|\[\s*[,;.]*\s*\]", "", text)
    text = re.sub(r"\s+([,.;:)\]])", r"\1", " ".join(text.split()))
    return re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", text)


def _open(text: str) -> str:
    """Cut what only introduces the statement."""
    for _ in range(6):
        before = text
        text = _LEADS.sub("", text, count=1)
        for opening in _OPENINGS:
            text = opening.sub("", text, count=1)
        text = text.lstrip(" ,;:.\x01)]-\u2013\u2014")
        if text == before:
            break
    return text


def _close(text: str) -> str:
    before = None
    while text != before:
        before, text = text, _TRAILS.sub("", text).rstrip(" ,;:([\u2013\u2014-")
    opened, closed = text.count("\u201c"), text.count("\u201d")
    if opened == closed + 1:
        text += "\u201d"
    elif closed == opened + 1 and text.endswith("\u201d"):
        text = text[:-1]
    if text.count('"') == 1:
        text = text.replace('"', "")
    if text.count("(") == text.count(")") + 1:
        at = text.rfind("(")
        text = text[:at].rstrip(" ,;:") if len(text) - at < 60 else text
    if len(text) > 2 and text[0] in "\u201c\"" and text[-1] in "\u201d\"" and text.count("\u201c") <= 1 and text.count('"') in (0, 2):
        text = text[1:-1].strip()
    if text and text[-1] not in ".!?\u201d\u2019)\"]":
        text += "."
    text = re.sub(r"[\s,;:]+\.$", ".", text)
    return text[:1].upper() + text[1:]


@dataclass(frozen=True)
class Said:
    text: str
    party: bool = False  # a party says it
    quote: bool = False  # the cited decision's own words, set out in full


def _said(raw: str, quote: bool = False) -> Said | None:
    if "\x01" in raw[:1] and len(raw.strip("\x01 ,.;()[]")) < 25:
        return None
    opened = _open(raw)
    text = _close(_tidy(opened))
    party = bool(_PARTY.search(_tidy(opened)) or _PARTY_SPEAKS.search(text) or _NAME_SPEAKS.search(text) or _PARTY_SPEAKS.search(_tidy(raw).strip()))
    if len(_WORD.findall(text.lower())) < 5:
        return None
    return Said(text, party, quote)


def said_of(body: str, cites: Sequence[tuple[int, int]], at: int, end: int) -> Said | None:
    """What the paragraph `body` says the citation at (at, end) stands for. `cites`: every citation in the paragraph."""
    masked = list(body)
    for a, b in cites:
        for n in range(max(0, a), min(len(masked), b)):
            masked[n] = CITED
    text = "".join(masked)
    text = re.sub(r"^\s*\[?\d{1,4}\]?\.?\s", lambda m: " " * len(m[0]), text)
    cuts = [0, *(m.end() for m in _SENTENCE_END.finditer(text)), len(text)]
    here = max(n for n, cut in enumerate(cuts[:-1]) if cut <= at)
    sentence, before, after = text[cuts[here] : cuts[here + 1]], text[cuts[here] : at], text[end : cuts[here + 1]]

    def telling(part: str) -> int:
        return len(_WORD.findall(_tidy(part).lower()))

    # "As the Court said in Kanthasamy at paragraph 33:" and then the words themselves, set out below
    if re.search(r":\s*(?:\[\.\.\.\]|\.\.\.|\u2026)?\s*$", _tidy(after) or _tidy(before)) and here + 2 < len(cuts) and telling(after) < 14 and telling(before) < 24:
        below = re.sub(r"^\s*(?:\[?\d{1,4}\]?\.?|\[\.\.\.\]|\u2026|\.\.\.)\s*", "", text[cuts[here + 1] : cuts[here + 2]])
        if telling(below) >= 6 and CITED not in below:
            return _said(below, quote=True)
    if telling(before) >= 6:
        whole = telling(after) >= 4 and not re.match(r"\s*[;.]", _tidy(after)[:3])
        return _said(sentence if whole and len(_tidy(sentence)) <= LONGEST else before)
    if telling(after) >= 5:
        return _said(sentence)
    for n in range(here - 1, max(-1, here - 3), -1):  # "Deference is owed to the officer. See Baker at para 62."
        if telling(text[cuts[n] : cuts[n + 1]]) >= 6:
            return _said(text[cuts[n] : cuts[n + 1]])
    return None


def clarity(text: str) -> float:
    """How far a wording stands on its own as a statement of law: 1 for a clean one, 0 for one never to be shown."""
    if not SHORTEST <= len(text) <= LONGEST or len(text.split()) < FEWEST_WORDS or _NOT_A_STATEMENT.search(text) or _CUT_SHORT.search(text.rstrip(".")) or _HOLE.search(text) or _SLOT.search(text) or _FRAGMENT.search(text) or _JUDGE.search(text) or len(_FRENCH.findall(text)) >= 4:
        return 0.0
    if text.count("\u201c") != text.count("\u201d") or text.count("(") != text.count(")") or text.count("[") != text.count("]") or _PARTY.search(text) or _PARTY_SPEAKS.search(text) or _NAME_SPEAKS.search(text) or _ONE_SIDE.search(text):
        return 0.0
    if not _RULE.search(text) or not re.match(r"[A-Z\u201c\[\"\u2018]", text):
        return 0.0
    out = 1.0
    if _FACTS.search(text):
        out *= 0.25
    if _HISTORY.search(text):
        out *= 0.35
    if re.match(r"(?:having|given|since|while|although|despite|absent|without) ", text, re.I) and not re.match(r"(?:absent|without|although|while) (?:\w+ ){0,6}(?:must|may|evidence|exceptional|clear)", text, re.I):
        out *= 0.6
    if _POINTS_BACK.search(text) or _POINTS_BACK_SOON.search(text) or _NAMES_A_CASE.search(text):
        out *= 0.4
    if _ONE_PERSON.search(text):
        out *= 0.6
    if _ABOUT_CASES.search(text) or _ONE_DECISION.search(text):
        out *= 0.4
    if _LAW_NAMED.search(text):
        out *= 0.4
    if re.search(r"\.\.\.|\u2026|\[\u2026\]", text):
        out *= 0.6
    if len(text) > 260:
        out *= 0.85
    if text.startswith(("\u201c", '"')) or text.count("\u201c") > 1:
        out *= 0.85
    return out


def names_in(title: str) -> set[str]:
    """The names of the person in a ruling's title: "Kaur v. Canada (Citizenship and Immigration)" gives Kaur. None for a longer title, an organization's."""
    side = re.sub(r"\bCanada\b.*?(?=\bv\b|\bc\b|$)|\bMinister\b.*?(?=\bv\b|\bc\b|$)", " ", title)
    names = re.findall(r"[A-Z][\w\u2019'-]{2,}", side)
    return set() if len(names) > 4 else {n for n in names if n not in _NOT_NAMES}


def names_someone(text: str, names: Iterable[str]) -> bool:
    """Does a wording name a person in the ruling it comes from, or a person known by a letter and a number (A44)?"""
    return bool(re.search(r"\b[A-Z]\d{2,}\b|^(?!Canada|Parliament|Counsel|Officer|Applicant|Claimant)[A-Z][a-z]+(?:\u2019s?|'s?) (?:failure|evidence|claim|application|fear|testimony|basic|situation|circumstances)\b", text)) or any(re.search(rf"\b{re.escape(n)}(?:s|es)?\b", text) for n in names)


def reads_whole(text: str) -> bool:
    """Is a wording a whole sentence, fit to show beside the ruling that says it, whether or not it states law?"""
    return len(text) <= 2 * LONGEST and text[:1].isupper() and not (_NOT_A_STATEMENT.search(text) or _CUT_SHORT.search(text.rstrip(".")) or _HOLE.search(text) or _SLOT.search(text) or _JUDGE.search(text) or re.search(r"\bsuch as\W*$|\bat paras? \d", text))


def of_review(text: str) -> bool:
    """About how closely the court looks at a decision, which every ruling says and which changed in 2008 and 2019."""
    return bool(_OF_REVIEW.search(text))


@dataclass(frozen=True)
class Choice:
    text: str
    by: int  # which of the wordings
    score: float


def choose(said: Sequence[Said | None], paragraph: str, rarity: Callable[[str], float], newest: Iterable[int] = ()) -> list[Choice]:
    """The wordings that say best what the paragraph is cited for, best first: the words most citing decisions share, that also stand in
    the paragraph itself, in a sentence that reads as law. `rarity`: how telling a word is."""
    held = [words(s.text) if s else set() for s in said]
    sharing = Counter(w for h in held for w in h)
    voices = max(1, sum(1 for h in held if h))
    own = words(paragraph)
    recent = set(newest)
    out = []
    for n, (s, h) in enumerate(zip(said, held)):
        if s is None or not h or s.party or (clean := clarity(s.text)) < CLEAR:
            continue
        weight = {w: rarity(w) for w in h}
        total = sum(weight.values()) or 1.0
        shared = sum(weight[w] * (sharing[w] - 1) / max(1, voices - 1) for w in h) / total ** 0.6 if voices > 1 else 0.0
        grounded = sum(weight[w] for w in h if w in own) / total if own else 0.5
        out.append(Choice(s.text, n, clean * (0.25 + shared) * (0.35 + grounded) * (1.05 if n in recent else 1.0)))
    return sorted(out, key=lambda c: -c.score)


def telling_words(documents: Iterable[set[str]]) -> Callable[[str], float]:
    """Rarity of a word among wordings: ln(total / holding it)."""
    counts: Counter[str] = Counter()
    total = 0
    for held in documents:
        counts.update(held)
        total += 1
    return lambda word: math.log((total + 1) / (counts.get(word, 0) + 1))
