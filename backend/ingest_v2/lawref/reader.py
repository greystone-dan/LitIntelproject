"""Read every law reference of one decision and decide which law each one means (offline, deterministic, no model).

Steps: find the law names (names.py) and the cited sections (pins.py); tie a section to the law printed beside it ("s. 34 of the IRPA",
"Criminal Code, ss. 7 and 8"); work out quoted law blocks; then weigh the evidence for each section that names no law, over the laws the
decision talks about. A law is taken only when it clearly wins; otherwise the reference says why no law could be picked.
"""

from __future__ import annotations

import bisect
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from backend.ingest_v2.lawref import names as N
from backend.ingest_v2.lawref import pins as P
from backend.ingest_v2.lawref import curated, priors, shapes, text

READER_VERSION = "1.0.4"

DOC = "document"

# words that may stand between a section and the law it belongs to
_PART = r"(?:(?:[Pp]art|[Pp]artie|[Dd]ivision|[Ss]chedule|Appendix|Annexe?|[Cc]hapter|[Cc]hapitre|Title|[Tt]itre|the (?:First |Second )?Schedule|Column|Table|Form)(?: [IVXLC\dA-Z.]+)?(?: |, ))"
_AFTER = re.compile(
    r"(?:\)(?= (?:of|du|de)\b))?[ \n]*(?:\[(?=(?:of|under|in) ))?(?P<br>\((?:[^()\n]{1,110})\) ?)?,? ?(?:(?:both|each|all|respectively|inclusive|et seq\.?|ff\.?|and following|thereof)[ ,]*)?"
    r"(?P<of>(?:of|to|under|in|from|within|pursuant to|found in|set out in|contained in|as set out in|provided (?:for )?(?:in|by)|enacted by|made under|(?:was|were) (?:removed|deleted) from|du|de la|de l'|des|de|d'|dans|OF|UNDER|TO|IN)[ \n]+)?"
    r"(?:(?:both|each|all|the schedule|schedule [\dIVX]+|" + _PART + r"(?:of |to |in |de |du )?)[ ]?)*(?:(?:[Tt]he|THE|la|le|les|l'|both the|said)[ \n]?)?(?:(?:federal|former|old|new|current|said|same|Canadian|amended|present|then|provincial|applicable|relevant|1976|1985|[A-Z][a-z]+(?: [A-Z][a-z]+)?'s)[ \n])*(?P<q>[\"'(\[]?)"
)
_OF_ONLY = re.compile(r"[ \n]*,? ?(?:of|under|in|to|from)[ \n]+")
_BEFORE = re.compile(
    r"(?:'s?)?[ \n,;:.)\]\"'(\[-]*(?:(?:at|in|under|and|[Pp]reamble|see|especially|namely|specifically|particularly|in particular|more particularly|notably|including|by|as amended|by its|its|supra|the|with|being|on|per|through|"
    r"other than|except(?: for)?|excluding|exception faite de|sauf|à l'exception de|provides? (?:in|at|under)|states? (?:in|at)|and in particular|, and)[ \n,]*){0,3}[\"'(\[]*$"
)
_CHAIN = re.compile(
    r"[ \n]*[,;]?[ \n]*(?:\((?:and |or |now |later |then |formerly |previously |subsequently |presently |currently |which became |also ){1,3})?(?:(?:and|or|and/or|as well as|nor|to|read with|read together with|read in conjunction with|in conjunction with|combined with|along with|together with|in combination with|coupled with|with|under|both|also|"
    r"aux?|du|des|de la|de l'|à l'|l'|alternatively|and not|but not|and also|et|ou|ainsi que|plus|and under|or under|and/or under|the|either|,)[ \n]*){0,4}$"
)
_LIST_GAP = re.compile(r"(?:[ ]*(?:\"[^\"\n]{1,60}\"|(?:Part|Schedule|Sch\.|Form|Division) [\dIVXLC.]+[A-Z]?|[Pp]reamble|\[[^\]\n]{1,60}\]|,|;|and)){1,8}[ ]*")
_DOC_NOUN = re.compile(
    r"(?:(?:the|this|that|these|those|its|his|her|their|an?|each|such|said|any|la|le|cette|my|our|your)[ \n]+|(?=[A-Z][\w'.&-]+ (?:[\w'.&-]+ )?(?:Agreement|Policy|Contract|Manual)))(?:(?!(?:(?:and|or) (?![A-Z])|(?:et|ou|that|which|is|was|are|to)\b))[\w'.&-]+[ \n]+){0,4}?"
    r"(?P<noun>collective agreement|agreements?|contracts?|lease|policy|policies|plan|affidavits?|statement of (?:claim|defence)|claim|statement|defence|manual|guide|guidelines?|report|decision|reasons(?: for [a-z]+)?|judgments?|award|"
    r"application|motion|memorandum|factum|letter|licen[cs]e|permit|notice|will|trust|handbook|bulletin|patent|specification|questionnaire|PIF|BOC|narrative|record|exhibit|undertaking|minutes|resolution|MOU|deed|indenture|terms|"
    r"RFP|circular|tender|proposal|procedures?|directive|instructions?|complaint|charter party|bill of lading|settlement|pleadings?|schedule of|memorial|brief|submissions?|order|ruling|reply|opinion|book|text|paper|article|warrant|form|document|"
    r"collective|summary|appendix|petition|information|indictment|certificate|assessment|analysis|disclosure|testimony|transcript|dissent|by-laws of the|constitution of the|dress code|code of (?:conduct|ethics|discipline)|proposal|bill)\b",
    re.I,
)
_OF_FCA = re.compile(r"[ \n]*,? ?(?:of|under|in|to)[ \n]+(?:the )?(FCA)\b(?! (?:in|at|held|stated|decision)\b|'| ?\d)")
# papers with sections of their own: "section 4 in the collective agreement"
_OWN_SECTIONS = re.compile(r"(?i)collective agreement|agreements?|contracts?|lease|polic(?:y|ies)|plan|affidavits?|statement of (?:claim|defence)|manual|guide|guidelines?|handbook|directive|memorandum|MOU|deed|indenture|will|PIF|BOC|narrative|questionnaire|RFP")
_BILL = re.compile(r"[ \n]*(?:of|to|in|du|de)[ \n]+(?:the |le )?(?:Bill|projet de loi) ([CSc][- ]?\d{1,3})\b")
_FR_DOC = re.compile(r"[ \n]*(?:du|de la|de l'|des|de cette|de ce|de son|de sa)[ \n]*(?:[\w'-]+ ){0,2}?(guide|politique|convention collective|contrat|entente|manuel|directive|lignes directrices|déclaration|affidavit|décision|jugement|rapport|bail|mémoire|avis|lettre|formulaire|statuts)\b", re.I)
_SOME_LAW = re.compile(r"[ \n]*(?:of|under|in)[ \n]+(?:the )?((?:[A-Z][\w'-]+ ){1,4}Law)\b(?! (?:Society|Reform|Reports?|Clerk|Commission))")
_POWERS = re.compile(r"(?i)\bprovinc|\blegislative (?:power|authority|competence|jurisdiction)|\bproperty and civil rights|\bparliament\b|\bintra vires|\bultra vires|\bdivision of powers")
_CIVIL_CODES = ("prov/QC/cclc", "prov/QC/ccq", "prov/QC/ccp")
_FRENCH_CHARTER = ("prov/QC/C-11", "prov/QC/charter-french-language")
_LAW_OF_COUNTRY = re.compile(r" of (?:the )?(?:People's Republic of |Islamic Republic of |Republic of |Kingdom of )?([A-Z][a-z]+(?: [A-Z][a-z]+)?)")
_NAMED_RULE = re.compile(r"(?<![\w.])((?:[A-Z][\w'-]+ ){0,4}[A-Z][\w'-]+) $")
_LAND = re.compile(r"[ ]?,? ?(?:township|tp\.?|twp|block|range|rge|west of|lot|concession|in the (?:county|township))\b", re.I)
_DOCS_PROPER = re.compile(r"(?:(?:the |this |that |its |their )?\[?)(?:IP|OP|ENF|PP|CP|IR|IL)[ -]?\d+\b|(?:the )?(?:IP|OP|ENF) Manual|(?:(?:the |this |that |its |their )?\[?)(?:[A-Z][\w'&-]+ |and |of |for |on ){0,6}(?:Agreement|Policy|Manual|Guidelines?|Guide|Plan|Lease|Contract|Handbook|Standards?|Directive|Program|Patent|Port|Constitution of the Band|Collective Agreement|Bylaws|By-laws|Code of Conduct|Terms of Reference)\b(?! (?:Act|Regulations?|Rules|Code))|the Tariff\b(?! [A-Z\dB])")

_SOURCE_NOTE = re.compile(r"(?:^|\n|[;\[\](,] ?|\b(?:ss?|art)\. ?\d[\d(),.-]{0,20} |(?<=[a-z\n])\. )(?:(?:1[89]|20)\d\d(?:-\d\d(?:\d\d)?)*|(?:L\.R|R\.S|S\.R)\.?(?:, ?1985|\(1985\))?),? ?(?:c|ch|chap)(?:\.|(?=[ \d])) ?[\w.-]+(?: \(\d\w* (?:Supp|suppl)\.?\))?(?:, (?:[Ss]ched|Sch|[Aa]nnexe|ann)\.? ?[A-Z\d]{1,3})?,? ?$")
_MANUAL_BEFORE = re.compile(r"\b(?:IP|OP|ENF|PP|CP|IR|IL)[ -]?\d+[a-z]?[ ,:(-]{1,4}(?:at )?$|\bManual[ ,:(-]{1,3}(?:at )?$|\b(?:Policy|[Gg]uidelines?|Guide|Agreement|Contract|Lease)[ ,(]{1,2}(?:at )?$|\b(?:[Aa]ppeal [Bb]ook|[Vv]ol(?:ume|\.) ?\d+)[ ,]{1,3}(?:at )?$")
# "2010 FC 119 at para 33(6)", "Smith Affidavit, para. 5(k)": the paragraph of a decision or of a paper
_PARA_AT = re.compile(r"(?<!provides)(?<!provided)(?<!out)(?<!found)(?<!specifically)(?<!listed)(?<!described)(?<!stated)(?<!states)(?<!defined)(?<!enumerated)(?<!contained)(?<!specified)(?<!particularly)(?<!namely)(?<!appears) at $")
_PARA_OF_PAPER = re.compile(r"[\d\])],? at $|\b(?:Report|Affidavit|Record|Factum|Memorandum|Submissions|Exhibit|Tab)(?: [\w\"']{1,4})?[ ,;(]{1,3}$")
# "Policy on Access to Information, sections 3.1, 6.2.1": a government paper's own numbers
_PAPER_BEFORE = re.compile(r"\b(?:Policy|Directive|Guidelines?|Manual|Framework|Standard|Handbook) (?:on|for|respecting|regarding) (?:the )?[A-Z](?:[\w'&-]* ){0,9}[\w'&-]+(?: \([^()\n]{1,40}\))?, (?:at )?$")
_IN_FORCE = re.compile(r"\b(?:comes?|came) into force\b|\bdeemed to have come into force\b|\bentren?t? en vigueur\b|réputée?s? être entrée?s? en vigueur")
_BOOK_BEFORE = re.compile(r"(?:\((?:[Rr]evised|\d+\w\w|[Ss]econd|[Tt]hird|[Ff]ourth) [Ee]d(?:ition|\.)?[^()\n]{0,30}\)|\bpage \d+|\bat p(?:p|age)?\.? ?\d+|\b\d(?:st|nd|rd|th) ed\.?)[ ,]{1,3}$")
# "the body section 12 of the plug", "Prior Art 31", "2 Sand, R. 147"
_THING_BEFORE = re.compile(r"\b(?:(?:body|end|front|rear|tube|pipe|wall|upper|lower|middle|central|side|frame|neck|cylindrical|conical|housing|straight|curved|tail|nose|transition|filter|valve|control) (?:portions? )?|Prior )$")
_OLD_REPORT = re.compile(r"\b\d+ [A-Z][a-z]+\.?, $")
# "the CSIS Act", "the NOC Regulations": a short title that still says what it names ("IRPA" and "the Act" are read only next to a section)
_SHORT_TITLE = re.compile(r"[A-Z][\w&().'-]*(?: [\w&().'-]+){0,6} (?:Act|Code|Regulations?|Regs|Rules|Convention|Order)")
# "paragraph 2(e) of Part I of Schedule VI to the ETA"
_IN_SCHEDULE = re.compile(r"[ ,]*(?:of|in|to|du|de la|de l')[ ](?:the )?(?:(?:Part|Partie|Division|Class|Group) [IVXLC\d]+(?:\.\d+)?,? (?:of|to|in|de|du) )?(?:the |l')?(?:Schedule|Annexe|annexe|Appendix)(?: [IVXLCA-H\d]+(?:\.\d+)?)?,? (?:of|to|de|du|à)\b")
_LOOSE_PARA = re.compile(r"[Pp]aras?\.?")
_STREET = re.compile(r"\s+(?:[A-Z][\w'-]+ ){1,3}(?:Street|St\.|Avenue|Ave\.?|Road|Rd\.|Boulevard|Blvd|Drive)\b")
_ACRONYM = re.compile(r"(?:the |this )?([A-Z][A-Za-z]{0,3}[A-Z&][A-Za-z&]{0,6})(?![\w'])")
_LAW_WORD = re.compile(r"\b(?:Act|Loi|Regulations?|R[èe]glement|Code|Rules|Charter|Convention|Order|Ordinance|Statute|Protocol|Treaty)\b")
# an unknown title counts as a law when it reads like one ("Veteran Hiring Act", "Big River Band Election Act")
_LAW_TITLE = re.compile(
    r"(?!(?:Nations?|Neither|Act|Would|Impugned|Applicable|Relevant|Amended|Proposed|Draft|Several|Provincial|Federal|Provincial|Both|Said|Enabling|Parent|Home|Model|Current|New|Old|This|Our|Their|Parties|Citizenship or|Plan|Fees|BMS)\b)(?!.*\b(?:Unlawful|Criminal) Act$)(?!.*(?:^|[ -])Supreme Court)"
    r"(?:An Act .+|Loi .+|(?:[A-Z(][\w'&.,()-]*|and|of|the|for|to|in|on|or|respecting) (?:.+ )?(?:Act(?:,? (?:of )?\d{4})?|Ordinance(?:,? (?:of )?\d{4})?|(?:Penal|Criminal|Election|Electoral|Membership|Building|Civil|Labou?r|Evidence|Highway|Tax|Family|Commercial) Code|(?:\S+ ){2,}Regulations?))")
_FORMER = re.compile(r"\b(?:[Ff]ormer|[Oo]ld) $")
_NUMBERED = re.compile(r"\[\d{1,4}\]")
_PROV_LINE = re.compile(
    r"[ \"'*\u2022\[]*(?:(?:[Ss]ections?|[Ss]\.|[Aa]rticles?|[Rr]ule|[Ss]ubsection)? ?(?P<num>\d{1,4}(?:\.\d{1,4})*[A-Z]?)(?P<dot>\.|-)?[ ]*(?P<subs>(?:\([ ]?[\w.]{1,6}[ ]?\)[ ]*)*)|(?P<only>(?:\([ ]?[\w.]{1,6}[ ]?\)[ ]*)+)|(?P<dots>\.\.\.|\[ ?\. ?\. ?\. ?\]|\u2026|\[\u2026\]))"
)
_HEAD_LEAD = re.compile(r"[ \"'*\u2022(\[-]*(?:(?:The|LA|Extracts?|From|Excerpts?|Relevant (?:provisions|sections)(?: of)?|\d{1,2}[.)]|[A-Za-z][.)]|[ivx]+[.)]|\([a-z\d]{1,3}\))[ :]*){0,3}(?:the )?[\"']?")
_HEAD_TAIL = re.compile(r"[ \"'*)\].,;:-]*(?:(?:as amended|[Ss]ections?|ss?\.|[Rr]ules?|[Aa]rticles?|\(?[Ee]mphasis added\)?|\[?IRPA\]?|and Regulations)[ \d.,()a-z:-]*)?(?:\.\.\.)?")
_PART_OF = re.compile(r"\b(?:Parts?|Parties?|Divisions?|Schedules?|Annexes?|Appendix|Chapters?|Titles?|part|partie|division|schedule|annexe)[ ](?:[IVXLC]+|\d{1,3})(?:\.\d+)?[A-Z]?(?:(?:, | and | or | to | et | ou | à )(?:[IVXLC]+|\d{1,3})(?:\.\d+)?[A-Z]?)*,? (?:of|to|de|du|à)[ ]?(?:the |la |l')?$")
_PAIR = re.compile(r"[ ]?,?[ ]?(?:and|or|and/or|et|ou)(?: (?:to |with |of |under |in |also )?(?:the|its|la|le|les|associated|accompanying|related))?[ ]")
_SCHED = re.compile(r"[ ]?(?:schedule|annex|appendix)", re.I)


@dataclass
class Ref:
    start: int
    end: int
    address: str | None  # None: the whole law is named
    to: str | None = None
    law: str | None = None
    rule: str = ""  # how the law was found
    score: float = 1.0
    options: list[tuple[str, float]] = field(default_factory=list)
    label: str = ""
    group: int = 0
    index: int = 0
    size: int = 1
    part_of_range: bool = False
    dropped: str | None = None  # why this is not a law reference
    reason: str | None = None  # why no law was picked
    relative_to: str | None = None  # "paragraph (b)": the section it was read against
    plain: bool = False  # tied to the law's title printed without a citation


@dataclass
class _G:
    """A group of pins with what the resolver learns about it."""
    g: P.Group
    line: int
    after: N.Name | None = None
    before: N.Name | None = None
    doc: str | None = None
    name: N.Name | None = None  # the name it is tied to
    law: str | None = None
    rule: str = ""
    score: float = 1.0
    options: list = field(default_factory=list)
    drop: str | None = None
    reason: str | None = None
    relative: bool = False
    chain: int = 0
    inner_start: int | None = None
    near: tuple | None = None
    passage: dict | None = None
    vague: bool = False  # tied to words that name no law ("the Special Act"): the reader does not guess


def _number(address: str) -> float | None:
    m = re.match(r"\d+(?:\.\d+)?", address)
    return float(m.group(0)) if m else None


GENERIC_KIND = {"act": ("act", "code", "statute"), "reg": ("reg",), "rules": ("reg", "rules", "treaty"), "code": ("code", "act"), "charter": ("charter", "act"), "treaty": ("treaty",), "constitution": ("act",), "order": ("reg", "order"),
                "agreement": ("treaty", "agreement"), "bylaw": ("bylaw", "reg")}


class Reader:
    def __init__(self, full_text: str, court: str = "", date: str | None = None, gaz: N.Gazetteer | None = None, sh: shapes.Shapes | None = None, prior: "priors.Priors | None" = None,
                 subj: "shapes.Subjects | None" = None):
        self.g = gaz or N.gazetteer()
        joined, self.cuts = N.rejoin(full_text or "", self.g)
        self.t = text.clean(joined)
        self.court = (court or "").upper()
        self.date = (date or "")[:10]
        self.sh = sh or shapes.shapes()
        self.subj = subj if subj is not None else shapes.subjects()
        self.prior = prior if prior is not None else priors.priors()
        t = self.t
        self.lines = [0] + [m.end() for m in re.finditer("\n", t)]
        self.scan = N.Scan(t, self.g, self.date, tuple(m.end() - 1 for m in re.finditer("\u2014|--", joined)))
        self.names = self.scan.names
        self.nstart = [n.start for n in self.names]
        self._fix_generic_names()
        busy = [(n.cite.start, n.cite.end) for n in self.names if n.cite] + [(c.start, c.end) for c in self.scan.cites]
        gs = P.find(t, busy)
        gs += P.find_bare(t, [(g.start, g.end) for g in gs] + busy)
        gs.sort(key=lambda g: g.start)
        for g in gs:
            if g.label == "section" and re.match(r"[Ss]ub", g.label_text) and all(re.fullmatch(r"\d{1,2}(?:\.\d)?", p.address) and float(p.address) <= 12 for p in g.pins) and not re.match(r"[ \n]*(?:of|under|in|to) (?:the |this |that )?(?!(?:Section|Article|Rule)\b)(?:[A-Z]|act\b)", t[g.end:g.end + 24]):
                g.subs_only = g.weak = True  # "subsection 2" is subsection (2) of the section under discussion
                for p in g.pins:
                    p.address = f"({p.address})"
            elif g.label == "paragraph" and all(re.fullmatch(r"\d{1,2}(?:\([a-z]+\))*", p.address) for p in g.pins) and re.match(r" (?:of|de l'|to|du) ?(?:the said |said |the )?[Aa]rticle \d", t[g.end:g.end + 26]):
                g.subs_only = True  # "paragraph 1 of Article 6", "paragraph 1(a) of Article 2"
                for p in g.pins:
                    p.address = re.sub(r"^\d+", lambda m: f"({m.group(0)})", p.address)
        gs = [g for g in gs if not (g.label == "section" and self._french_heading(g))]
        self.groups = [_G(g, self.line_of(g.start)) for g in gs]
        self._compose()
        self.extra: list[_G] = []
        self._last_after: N.Name | None = None
        self.doc_words: dict[str, bool] = {}
        for x in self.groups:
            self._attach(x)
        if self.extra:
            self.groups = sorted(self.groups + self.extra, key=lambda y: y.g.start)
        self._blocks()
        self._chains()
        self._explicit()

    def _french_heading(self, g: P.Group) -> bool:
        """"Section 10" alone on its line in quoted French law is the name of a division."""
        s, e = self.line_span(self.line_of(g.start))
        if t0 := self.t[s:g.start].strip() or self.t[g.end:e].strip():
            return not t0
        return bool(re.match(r"\s*(?:[A-ZÉ]\w+ )?(?:[Dd]ispositions|[Ii]nterprétation|[A-ZÉ][\wéèê']+(?: (?:de|du|des|et|la|le|les|à|au|aux|l'\w+|d'\w+|\w*[éèêàç]\w*)\b)+)", self.t[e:e + 80]))

    def _in_force_list(self, x: _G) -> bool:
        """"339 (1) Subsections 302(1), 303(1) and (3) ... come into force on": one long list in a quoted amending Act."""
        s, e = self.line_span(x.line)
        return bool(re.match(r"[\"']?(?:\(\d+\)|\d+[ .]\(\d+\)|\d+)[ ]", self.t[s:s + 12]) and _IN_FORCE.search(self.t, s, e)) and sum(len(y.g.pins) for y in self.groups if y.line == x.line) >= 8

    # ---- small helpers
    def line_of(self, pos: int) -> int:
        return bisect.bisect_right(self.lines, pos) - 1

    def line_span(self, i: int) -> tuple[int, int]:
        return self.lines[i], (self.lines[i + 1] - 1 if i + 1 < len(self.lines) else len(self.t))

    def law(self, law_id: str | None) -> N.Law | None:
        return self.scan.law(law_id) if law_id else None

    def _fix_generic_names(self) -> None:
        """"the Charter" is the Canadian Charter unless the decision only knows the Quebec one; a declared generic word gets its law."""
        laws = Counter(n.law for n in self.names if n.law)
        # "the Charter" of a city or a company, in a decision that never names the Canadian one
        other_charter = not laws.get("acts/CONST-1982") and (bool(self.date) and self.date < "1981" or re.search(r"\b[Cc]harter of the (?:City|Town|Company|Bank|Corporation|Village|Society)\b|\b[Cc]ity [Cc]harter\b", self.t))
        for n in self.names:
            if n.law == "prov/QC/ccq" and self.date and self.date < "1980" and n.cite is None:
                n.law = "prov/QC/cclc"  # the code in force then was the Civil Code of Lower Canada
            if n.how != "generic":
                continue
            noun = text.key(n.words)
            if noun in ("act", "loi", "statute", "legislation", "code", "rules", "regles", "regulations", "regulation", "regs", "reglement", "charter", "charte", "convention", "order", "constitution", "tariff", "agreement", "protocol", "treaty", "covenant", "by law", "ordinance") and "former" not in n.note and "old" not in n.note.split() and "previous" not in n.note:
                noun2 = {"regs": "regulations", "regulation": "regulations"}.get(noun, noun)
                law = self.scan.defined(noun, n.start) or self.scan.defined(noun2, n.start)
                L = self.law(law)
                if L and ("federal" in n.note and L.juris != "CA" or "provincial" in n.note and L.juris not in N.PROVINCE_NAMES):
                    continue  # "the federal Act" next to "Corporations Tax Act, S.O. 1972, c. 143 (the Act)"
                if law and not (n.note.startswith(("this", "ce")) and n.words[:1].islower()):
                    n.law, n.how = law, "defined"
                    continue
            if noun in ("charter", "charte") and n.words[:1].isupper() and not other_charter:
                qc = laws.get("prov/QC/charter", 0) + laws.get("prov/QC/C-12", 0)
                n.law, n.how = ("acts/CONST-1982", "title") if not qc or laws.get("acts/CONST-1982") else ("prov/QC/charter", "title")

    # ---- "subsection (1) of section 34", "paragraph (b) of subsection 5(1)"
    def _compose(self) -> None:
        out: list[_G] = []
        i, gs = 0, self.groups
        while i < len(gs):
            x = gs[i]
            if x.g.subs_only and i + 1 < len(gs):
                chain = [x]
                j = i
                while gs[j].g.subs_only and j + 1 < len(gs) and re.fullmatch(r",?[ \n]*(?:of|to|in|du|de la|de l'|de)[ \n]+(?:the )?(?:said )?", self.t[gs[j].g.end:gs[j + 1].g.start]):
                    j += 1
                    chain.append(gs[j])
                last = chain[-1]
                if len(chain) > 1 and not last.g.subs_only and last.g.pins:
                    base = last.g.pins[0].address
                    for mid in reversed(chain[1:-1]):
                        base += mid.g.pins[0].address
                    ng = P.Group(x.g.start, last.g.end, last.g.label, x.g.plural, [P.Pin(base + p.address, p.start, p.end, (base + p.to) if p.to else None, p.part_of_range) for p in x.g.pins], last.g.weak and "(" not in base, False, x.g.label_text)
                    y = _G(ng, x.line)
                    y.inner_start = last.g.start
                    out.append(y)
                    if len(last.g.pins) > 1:
                        rest = P.Group(last.g.pins[1].start, last.g.end, last.g.label, True, last.g.pins[1:], last.g.weak, False, last.g.label_text)
                        out.append(_G(rest, last.line))
                    i = j + 1
                    continue
            out.append(x)
            i += 1
        self.groups = out

    # ---- the law printed beside a group
    def _attach(self, x: _G) -> None:
        t, g = self.t, x.g
        e = g.end
        i = bisect.bisect_left(self.nstart, e)
        m = _AFTER.match(t, e)
        nxt = self.names[i] if i < len(self.names) else None
        if nxt is not None and nxt.start - e < 200:
            f = _AFTER.fullmatch(t, e, nxt.start)
            m = f or m
        has_of = bool(m.group("of"))
        if nxt is not None:
            gap = t[e:nxt.start]
            ok = nxt.start - e < 200 and f is not None
            if ok and "\n" in gap and not has_of:
                ok = False
            if ok and (has_of or not gap.strip(" ") or gap.strip() in ("(", "[", "/") ):
                x.after = nxt
            elif ok and gap.strip() == ",":
                x.after = nxt if nxt.how in ("short", "defined") and t[nxt.start - 1] == " " and nxt.law else None
                if x.after is None and i == 0:
                    x.after = nxt
        if x.after is None:
            bm = _BILL.match(t, e)
            if bm:  # "section 39 of Bill C-18"
                w = "Bill " + bm.group(1).upper().replace(" ", "")
                x.after = N.Name(bm.start(1) - 5, bm.end(1), self.scan._new("bill/" + bm.group(1).lower().replace(" ", ""), w, "CA", "bill"), "unknown", w, "bill", full_end=bm.end(1))
                return
        if x.after is None and has_of:
            lm = _SOME_LAW.match(t, e)
            if lm:  # "s. 59 of the Zaire Law"
                w = lm.group(1)
                of = _LAW_OF_COUNTRY.match(t, lm.end())
                if of and text.key(of.group(1)) not in N.PROVINCES and of.group(1) != "Canada":  # "Article 310 of the Criminal Law of the People's Republic of China"
                    w = t[lm.start(1):of.end()]
                    x.after = N.Name(lm.start(1), of.end(), self.scan._new("foreign/" + text.key(w).replace(" ", "-"), w, "FOREIGN", "act"), "unknown", w, "act", full_end=of.end())
                    return
                k = text.key(w)
                pre = "foreign/" if any(k.startswith(f + " ") for f in N.FOREIGN) else "unknown/"
                x.after = N.Name(lm.start(1), lm.end(1), self.scan._new(pre + k.replace(" ", "-"), w, "FOREIGN" if pre == "foreign/" else "?", "act"), "unknown", w, "act", full_end=lm.end(1))
                return
        if x.g.label == "rule" and x.after is None:
            rm = _NAMED_RULE.search(t, max(0, g.start - 60), g.start)
            if rm:  # "Patent Rule 3.1"
                ids = self.g.names.get(text.key(rm.group(1) + " Rules"))
                law = ids[0] if ids else self.scan.defined(rm.group(1) + " Rules", g.start) or self.g.short.get(rm.group(1) + " Rules")
                if law:
                    probe = N.Name(rm.start(1), g.start, law, "title", rm.group(1) + " Rules", "rules", tuple(ids or (law,)), full_end=g.start)
                    probe.law = self.scan._pick_option(probe) if ids else law
                    x.before = probe
                    return
        if x.after is None and x.g.label in ("section", "paragraph") and (fm := _OF_FCA.match(t, e)) and any(self.sh.depth("acts/F-7", p.address) > 0 and float(p.address.split("(")[0]) >= 17 for p in g.pins if re.match(r"\d+(?:\.\d+)?(?:\(|$)", p.address)):
            x.after = N.Name(fm.start(1), fm.end(1), "acts/F-7", "short", "FCA", "act", full_end=fm.end(1))  # "section 18.5 of the FCA": the Act, not the Court of Appeal
            has_of = True
        if x.after is None:
            m2 = _OF_ONLY.match(t, e)
            if m2 is None:
                d = _FR_DOC.match(t, e)
                if d and not t[e:d.start(1)].count("oi "):
                    x.doc = d.group(1).lower()
            if m2:
                of = re.match(r"[ \n]*,? ?of\b", m2.group(0)) is not None
                d = _DOC_NOUN.match(t, m2.end())
                if d and not of and not (g.label != "rule" and _OWN_SECTIONS.fullmatch(d.group("noun"))):
                    d = None
                if d and g.label != "rule" and not of and len(t[m2.end():d.start("noun")].split()) > 3:
                    d = None  # "the application of s 236 to the issues raised in the Statement of Claim"
                by = g.label == "section" and re.search(r"\b(?:under|pursuant to|by|with) (?:the |[A-Z]{2,6} )?$", t[max(0, g.start - 20):g.start])
                if d and (not of and g.label == "paragraph" or by) and "(" in g.pins[0].address and re.fullmatch(r"(?i)decision|complaint|application|judgments?|claim|order|ruling|petition|information|indictment", d.group("noun")):
                    d = None  # "a reconsideration under s. 84(2) of the 1997 decision"
                if d and g.label == "section" and re.match(r"(?i)[ \n]*,? ?of an? (?:complaint|application|petition|request)\b", t[e:d.end()]):
                    d = None  # "a notice under section 32 of a complaint": the notice is of the complaint
                if d and not of and (not re.match(r"(?:the|this|that|these|those|its|his|her|their|an?|each|such|said|any|my|our|your|la|le)\b|[A-Z]", t[m2.end():]) or g.label == "section" and re.fullmatch(r"(?i)statement of (?:claim|defence)", d.group("noun"))):
                    d = None  # "used section 231.2 to pursue policy objectives", "not pleaded in respect of section 48 in the Statement of Claim" (its numbers are paragraphs)
                if d and (nxt is None or nxt.start >= d.end() - 3 or nxt.how == "generic" and nxt.kind in ("order", "agreement")) and not re.search(r"[.;]", t[m2.end():d.start("noun")]):
                    x.doc = d.group("noun").lower()
                elif not re.match(r"[ \n]*,? ?from\b", m2.group(0)) and _DOCS_PROPER.match(t, m2.end()) or not re.match(r"[ \n]*,? ?(?:from|to)\b", m2.group(0)) and self._document_acronym(m2.end()):
                    x.doc = "document"
        elif x.after.words.endswith("Constitutional Order"):
            x.after = None  # "sections 92(14) and 96 in Canada's Constitutional Order"
        elif x.after.how == "generic" and x.after.kind == "code" and x.after.note.split()[-1:] == ["criminal"]:
            x.after.law, x.after.how = "acts/C-46", "short"  # "section 320.16(1) of the Criminal code"
        elif x.after.how == "generic" and x.after.kind in ("agreement", "bylaw", "order") or (x.after.how == "generic" and x.after.words.islower() and x.after.kind in ("code", "constitution", "charter") and "criminal" not in x.after.note):
            x.doc, x.after = x.after.words.lower(), None
        elif x.after.how == "generic" and x.after.kind == "code" and re.match(r" (?:of|on) (?:[Pp]rofessional )?(?:[Cc]onduct|[Ee]thics|[Dd]iscipline|[Pp]ractice)\b", t[x.after.end:x.after.end + 34]):
            x.doc, x.after = "code of conduct", None
        elif (x.after.how == "document" or (x.after.law or "").startswith("doc/")) and t[e:x.after.start].strip() == "(" and "(" in g.pins[0].address:
            x.after = None  # "deported under paragraph 45(d) (Deportation Orders and Hearing Decision, Tab 6B)": the source of the statement
        elif x.after.how == "document" or (x.after.law or "").startswith("doc/"):
            x.doc, x.after = x.after.words, None
        elif x.after.how == "vague":  # "s. 6 of the Special Act"
            x.vague, x.after = True, None
            return
        if x.after is None and x.before is None and self._in_force_list(x):
            x.doc = "in_force_list"  # a quoted amending Act listing its own sections
        if g.label_text.strip() in ("section", "sections") and re.match(r",? de la (?:partie|Partie) [IVX\d]", t[e:e + 16]):
            x.doc, x.after = "document", None  # "la section 9 de la partie 1 de la Loi" is Division 9 of Part 1: a French Act counts its sections as articles
        if _LAND.match(t, e):
            x.doc = "land"
        nb = bisect.bisect_left(self.nstart, g.start) - 1
        titled = nb >= 0 and self.names[nb].cite is not None and self.names[nb].end < self.names[nb].cite.start and g.start - self.names[nb].cite.end in range(0, 4)
        if not titled and _SOURCE_NOTE.search(t[max(0, g.start - 40):g.start]):
            x.doc = "source_note"  # "[Repealed, 2001, c. 10, s. 2]": the printer's note of an amending law, not a reference
        elif x.after is None and g.label == "paragraph" and (_PARA_OF_PAPER.search(t[max(0, g.start - 30):g.start]) or re.match(r"paras?\b", g.label_text) and _PARA_AT.search(t[max(0, g.start - 30):g.start])):
            x.doc = "paper"  # unless a law is printed just before it, below
        elif x.after is None and (_MANUAL_BEFORE.search(t[max(0, g.start - 30):g.start]) or self._in_a_book(g) or _THING_BEFORE.search(t[max(0, g.start - 30):g.start]) or g.label_text.startswith("art") and t[max(0, g.start - 6):g.start] == "prior " or g.label == "rule" and _OLD_REPORT.search(t[max(0, g.start - 30):g.start]) or self._paper(g.start) or g.label_text.startswith("§") and re.search(r"\bat $", t[max(0, g.start - 4):g.start])):
            x.doc = "manual"
        elif x.after is None and (_STREET.match(t, e) or re.match(r"[\"']?\.(?:[a-z]\.|[A-Z]\b)", t[e:e + 4])):
            x.doc = "document"  # "Section 99 Bank Street", "Section 1.e." of a report
        # the law printed just before
        j = bisect.bisect_left(self.nstart, g.start) - 1
        if j >= 0:
            p = self.names[j]
            s = max(p.full_end, p.end)
            if p.how == "vague":
                if s <= g.start and _BEFORE.fullmatch(t[s:g.start]) and g.start - s <= 4 and x.after is None and not x.doc:
                    x.vague = True
            elif p.how == "document" or (p.law or "").startswith("doc/"):
                if s <= g.start and g.start - s <= 4 and x.after is None and not x.doc and not re.search(r"\w", t[s + (t[s:s + 2] == "'s") * 2:g.start]):
                    x.doc = p.words
            elif s <= g.start and g.start - s <= 60:
                gap = t[s:g.start]
                if _BEFORE.fullmatch(gap) and gap.count("\n") <= 1 and not re.search(r"\.\s+(?:[A-Z]|$)", gap.replace("c. ", "")) and not (gap.strip() == "" and "\n" in gap and False):
                    if g.label == "paragraph" and "(" in gap and not any("(" in q.address for q in g.pins) and re.match(r"(?i)par", g.label_text):
                        x.doc = x.doc or "document"  # "the Criminal Code (para. 7)": a paragraph of a pleading or of a decision
                    elif x.doc == "paper" and (p.how == "generic" or not p.law or "(" in gap):
                        pass
                    elif not (p.how == "generic" and gap.strip() in ("", "in", "and") and not re.fullmatch(r"[ ]?\(?", gap)):
                        x.before = p
                        if x.doc == "paper":
                            x.doc = None  # "the IRPA at para 3(1)(i)"
            elif s > g.start and p.end <= g.start:  # inside its citation tail: "(R.S.C. 1985, c. F-7), s. 18" handled above; "Act, S.C. 2001, c. 27, s. 34"
                x.before = p
        if x.after is not None and x.after.how != "generic" and x.before is not None and x.before.how != "generic" and has_of and len(g.pins) > 1 and (t[x.before.end:x.before.end + 2] in ("'s", "s'") or x.before.cite is not None) and x.before.law != x.after.law:
            # "the IRPA's section 65 and paragraph 130(1)(b) of the Regulations"
            cut = next((k for k in range(1, len(g.pins)) if re.search(r"[A-Za-z]{4,}", t[g.pins[k - 1].end:g.pins[k].start])), None)
            if cut:
                first = P.Group(g.start, g.pins[cut - 1].end, g.label, g.plural, g.pins[:cut], g.weak, False, g.label_text)
                lab = re.search(r"[A-Za-z]{4,}", t[g.pins[cut - 1].end:g.pins[cut].start])
                y = _G(first, x.line)
                y.before = x.before
                self.extra.append(y)
                x.g = P.Group(g.pins[cut - 1].end + lab.start(), g.end, g.label, g.plural, g.pins[cut:], g.weak, False, lab.group(0))
                x.before = None
        if x.before is not None and x.g.label == "rule" and x.before.how != "generic" and not self._has_rules(x.before.law) and re.search(r"\)|\band\b", t[x.before.end:g.start]):
            x.before = None  # "under Rule 26 (possible exclusion under Article 1E of the Refugee Convention) and Rule 27": an Act or a treaty has no rules
        if x.before is not None and x.after is None and x.g.label == "section" and x.before.kind == "treaty" and re.search(r"\w|[):]", t[x.before.end:g.start]) and re.match(r"(?i)s", x.g.label_text):
            x.before = None  # "a nexus to the Convention under s 96", "the Hague-Visby Rules and section 43": treaties have articles
        if x.before is not None and x.after is None and t[x.before.end:g.start].strip() == "." and x.g.label_text[:1].isupper():
            x.before = None  # "s. 19(1) of the FAA.Subsection 295(3) reads"
        if x.before is not None and x.after is None and x.before.law and re.fullmatch(r"old/s-\d{4}.*", x.before.law) and x.before.words[:2] in ("S.", "SC") and re.search(r" ?\) ?,", t[x.before.end:g.start]):
            x.before = None  # "s. 25(1.3), added in 2010 (S.C. 2010, c. 8), s. 25(1) is not meant ...": the chapter that made the change
        if x.after is not None and not has_of and x.after.how == "cite" and t[e:x.after.start].strip() == "(" and (x.after.law or "").startswith("old/") and x.after.law not in curated.LAWS and (x.after.cite and x.after.cite.year or "") > "1988" and t[x.after.full_end:x.after.full_end + 1] == ")":
            x.after = None  # "inadmissible under sections 34, 35 or 37 (Faster Removal of Foreign Criminals Act, S.C. 2013, c. 16)": the Act that changed them
        if x.after is not None and not has_of and x.after.how == "cite" and t[e:x.after.start].strip() == "(" and re.match(r"[^()\n]{0,40}, ?ss?\.? ?\d[^()\n]{0,30}\)", t[x.after.full_end:x.after.full_end + 90]):
            x.after = None  # "the further amendment to s. 742.1(b) (Criminal Law Improvement Act, 1996, S.C. 1997, c. 18, s. 107.1)"
        if x.before is not None and x.after is None and re.match(r" (?:of|de) (?:the |la |l')?[A-Z]{2,7}\b(?! ?\d)", t[e:e + 16]):
            x.before = None  # "section 75 of the IRPA and section 22.3 of the CA": the unknown initials after it are its law, not the IRPA
        # "s. 34 IRPA" beats "Charter, s. 34 ... "; "of the X" always wins
        if x.after is not None and x.before is not None and not has_of and x.before.how != "generic":
            if self._last_after is x.before and re.search(r"[a-z]", t[x.before.full_end:g.start]) and not t[e:x.after.start].strip(" "):
                x.before = None  # "s. 227(4.1) ITA and s. 86(2.1) EIA"
            else:
                x.after = None
        self._last_after = x.after

    def _paper(self, pos: int) -> bool:
        m = _PAPER_BEFORE.search(self.t, max(0, pos - 130), pos)
        if not m or "\n" in m.group(0):
            return False
        i = bisect.bisect_left(self.nstart, m.start())
        return not any(n.how != "generic" and n.law for n in self.names[i:bisect.bisect_left(self.nstart, pos)])

    def _in_a_book(self, g: P.Group) -> bool:
        """"Smith on Evidence (4th ed. 1999), s. 12"; but in "According to Paciocco, at p. 340, s. 24(2) cannot ..." the section starts a new clause."""
        m = _BOOK_BEFORE.search(self.t[max(0, g.start - 60):g.start])
        return bool(m) and not (m.group(0).startswith(("at p", "page")) and re.match(r" (?!of\b|in\b|to\b|and\b|or\b|et\b|du\b|de\b)[a-z]{2,}| \"", self.t[g.end:g.end + 8]))

    def _has_rules(self, law_id: str | None) -> bool:
        """Can "Rule 5" be a part of this law? Not of an Act, a Charter or a convention, unless its title says so."""
        L = self.law(law_id)
        return L is None or L.kind not in ("act", "charter", "treaty", "code", "amending") or bool(re.search(r"\b(?:Rules?|R[èe]gles|Regulations?|Code of Civil Procedure|Code of Practice|Judicature)\b", L.title))

    def _document_acronym(self, pos: int) -> bool:
        """"paragraph 3(c) of the AAJR": initials the decision explains with words that name no law."""
        m = _ACRONYM.match(self.t, pos)
        if not m or m.group(1) in self.g.short:
            return False
        w = m.group(1)
        if w not in self.doc_words:
            d = re.search(r"([^\n]{4,120})[(\[](?:the |collectively |together |hereinafter |herein )*[\"']{0,2}" + re.escape(w) + r"[\"']{0,2}[)\]]", self.t)
            words = d.group(1)[-90:] if d else ""
            self.doc_words[w] = bool(d) and not _LAW_WORD.search(words)
        return self.doc_words[w]

    def _chains(self) -> None:
        """Groups joined by "and"/"or" share the law printed once: "s. 96 and s. 97 of the IRPA"."""
        gs, t = self.groups, self.t
        cid = 0
        for i in range(1, len(gs)):
            a, b = gs[i - 1], gs[i]
            if a.g.end > b.g.start:
                continue
            gap = t[a.g.end:b.g.start]
            if b.g.label == "bare" and a.after is None and a.before is not None and a.before.how != "generic" and b.after is None and b.before is None and len(gap) < 200 and _LIST_GAP.fullmatch(gap):
                b.before = a.before  # 'ss. 2(1) "secured creditor", 3(1), 6(3), Part XII, 36'
                continue
            if len(gap) <= 60 and _CHAIN.fullmatch(gap) and "\n\n" not in gap and a.after is None:
                if not a.chain:
                    cid += 1
                    a.chain = cid
                b.chain = a.chain
        by = defaultdict(list)
        for x in gs:
            if x.chain:
                by[x.chain].append(x)
        for xs in by.values():
            for k in range(len(xs) - 2, -1, -1):
                y = xs[k + 1]
                if y.after is not None and y.after.kind == "treaty" and y.g.label == "article" and xs[k].g.label == "section":
                    continue  # "Part 6 such as sections 71 and 77, or under Article 3 of the Bunkers Convention"
                if xs[k].after is None and xs[k].doc is None and (y.after is not None or y.doc) and not (xs[k].g.label == "rule") != (y.g.label == "rule"):
                    b = self.block.get(xs[k].line)
                    own = b is not None and b[2] == "words" and y.after is not None and y.after.how != "generic" and y.after.law != b[0] and re.search(r"\b(?:de|of|in|under|à)\b", t[xs[k].g.end:y.g.start])
                    law = y.after.law if y.after is not None and y.after.how != "generic" else None
                    apart = law and self.sh.has_law(law) and all(self.sh.depth(law, p.address) == 0 for p in xs[k].g.pins) and re.search(r"\b(?:and|or) (?:under|pursuant to|in|of|by) ", t[xs[k].g.end:y.g.start])
                    if apart:
                        break  # "under section 81 or subsection 84(2) or under subsection 27.1(2) of the Old Age Security Act": that Act has no section 81
                    if xs[k].before is None and not (own and all(self.sh.depth(b[0], p.address) == 1.0 for p in xs[k].g.pins)):
                        xs[k].after, xs[k].doc = y.after, y.doc
            for k in range(1, len(xs)):
                if xs[k].after is None and xs[k].before is None and xs[k].doc is None and xs[k - 1].before is not None and xs[k - 1].after is None and (xs[k].g.label == "rule") == (xs[k - 1].g.label == "rule"):
                    xs[k].before = xs[k - 1].before

    # ---- quoted law
    def _blocks(self) -> None:
        """For each line: the law it quotes and the section it stands in, from headings that name a law and from the words themselves."""
        t = self.t
        n = len(self.lines)
        self.block: dict[int, tuple[str, str, str]] = {}  # line -> (law, section, how)
        cand = [x for x in dict.fromkeys([nm.law for nm in self.names if nm.law]) if x and self.sh.has_law(x)]
        for law in list(cand):
            for p in self.g.laws[law].parents if law in self.g.laws else ():
                if p not in cand and self.sh.has_law(p):
                    cand.append(p)
        if "FC" in self.court and "regulations/SOR-98-106" not in cand:
            cand.append("regulations/SOR-98-106")
        prints = [(law, self.sh.prints(law)) for law in cand[:60]]
        hits: dict[int, list[tuple[str, str]]] = {}
        starts = {}
        for i in range(n):
            s, e = self.line_span(i)
            if e - s < 25:
                continue
            head = t[s:s + 60]
            if _NUMBERED.match(head):
                continue
            m = _PROV_LINE.match(t, s, e)
            p = m.end() if m and not m.group("dots") else s
            starts[i] = m
            fp = shapes.fingerprint(t[p:min(p + 200, e)])
            if not fp:
                continue
            got = [(law, a) for law, pr in prints for a in pr.get(fp, ())]
            if got:
                hits[i] = got
        # runs of quoted lines
        i = 0
        while i < n:
            if i not in hits:
                i += 1
                continue
            j, last = i, i
            while j + 1 < n and j + 1 - last <= 6:
                j += 1
                s, e = self.line_span(j)
                if _NUMBERED.match(t, s):
                    break
                if j in hits:
                    last = j
            votes: Counter = Counter()
            for k in range(i, last + 1):
                for law in dict.fromkeys(x[0] for x in hits.get(k, ())):  # in the order found, so a tie always falls the same way
                    votes[law] += 1
            # a line that only one law holds counts more
            sec = None
            runlaw = votes.most_common(1)[0][0]
            for k in range(i, last + 1):
                own = [a for law, a in hits.get(k, ()) if law == runlaw]
                if own:
                    m = starts.get(k)
                    num = m.group("num") if m and m.groupdict().get("num") else None
                    pick = next((a for a in own if num and a.split("(")[0] == num), None) or next((a for a in own if sec and a.split("(")[0] == sec), None) or own[0]
                    sec = pick.split("(")[0]
                elif hits.get(k):
                    self.block[k] = (hits[k][0][0], hits[k][0][1].split("(")[0], "words")
                    continue
                self.block[k] = (runlaw, sec or "", "words")
            # quoted lines right after the run that look like the law's own lines
            k = last + 1
            while k < n and k not in hits and k - last <= 12:
                s, e = self.line_span(k)
                if _NUMBERED.match(t, s) or not re.match(r"[ \"']*\([\w.]{1,5}\)", t[s:e]):
                    break
                self.block[k] = (runlaw, sec or "", "after")
                k += 1
            i = last + 1
        # headings that name a law
        for nm in self.names:
            if nm.how == "generic" or not nm.law:
                continue
            i = self.line_of(nm.start)
            s, e = self.line_span(i)
            tail_from = max(nm.full_end, nm.end)
            if e - tail_from > 60 or _NUMBERED.match(t, s) or not _HEAD_LEAD.fullmatch(t[s:nm.start]) or not _HEAD_TAIL.fullmatch(t[tail_from:e]):
                continue
            k, sec, blank = i + 1, "", 0
            while k < n and k - i <= 60:
                a, b = self.line_span(k)
                ln = t[a:b]
                if _NUMBERED.match(ln):
                    break
                m = _PROV_LINE.match(ln)
                if k == i + 1 and not m and len(ln) > 80:
                    break
                if m:
                    if m.group("num") and not m.group("dot") and not m.group("subs") and len(ln) > 260:  # "61 Paragraph (c) ...": a paragraph of the reasons
                        break
                    if m.group("num") and not (m.group("dot") or m.group("subs") or re.match(r"[ ]*[A-Z\"']", ln[m.end():])):
                        break
                    sec = m.group("num") or sec
                    blank = 0
                elif len(ln) > 110 or blank >= 2:
                    break
                else:
                    blank += 1
                j = self.line_of(self.names[bisect.bisect_left(self.nstart, a)].start) if bisect.bisect_left(self.nstart, a) < len(self.names) else -1
                if j == k and not m and len(ln) < 140 and self.names[bisect.bisect_left(self.nstart, a)].start - a < 6 and self.names[bisect.bisect_left(self.nstart, a)].how in ("title", "cite", "cite_elsewhere"):
                    break
                if k not in self.block:
                    self.block[k] = (nm.law, sec, "heading")
                k += 1

    # ---- groups whose law is settled by the words beside them
    def _explicit(self) -> None:
        prev: _G | None = None
        t0 = self.t
        self.enacted: dict[int, int] = {}  # a law name -> the end of the "s. 2" its citation closes with
        for x in self.groups:
            nm = x.after
            if x.g.label == "rule" and nm is None and self.court in ("FC", "FCA") and self.date >= "1998-04-25" and _FORMER.search(t0, max(0, x.g.start - 8), x.g.start):
                x.law, x.rule, x.name, prev = "old/federal-court-rules", "context:former_rule", None, x  # "former Rule 331A": the rules before 1998
                continue
            if nm is not None and nm.how == "generic" and not nm.law and re.search(r"\b(?:same|même)\b", nm.note) and prev is not None and prev.law and x.g.start - prev.g.end < 900:
                x.name = nm
                if self._kind_fits(x, prev.law):
                    x.law, x.rule = prev.law, "after:same_law"
                    continue
            if nm is not None and nm.how == "generic" and not nm.law:
                got = self._pointed_at(x, nm)
                if got:
                    x.law, x.name, x.rule = got, nm, "after:that_law"
                    prev = x
                    continue
            if x.doc:
                x.drop = x.doc if x.doc in ("land", "source_note") else "document"
                continue
            if x.vague and x.before is None:
                x.reason = "no_clear_law"
                continue
            nm = x.after or x.before
            if nm is not None and nm.how not in ("generic",) and nm.law:
                law = nm.law
                b = self.block.get(x.line)
                if nm.how == "defined" and nm.words and nm.words[:1].isupper() and nm.kind == "act" and text.key(nm.words) == "act" and b and b[2] == "words" and b[0] != law and self.law(b[0]):
                    # "the Act" inside a quoted regulation is the Act the regulation was made under
                    par = self.law(b[0]).parents
                    law = b[0] if self.law(b[0]).kind == "act" else (law if law in par or not par else par[0])
                if nm.how == "defined" and nm.words and text.key(nm.words) in ("act", "loi", "regulations", "rules") and self.sh.has_law(law):
                    other = self._moved(x, law)
                    if other:
                        x.law, x.name, x.rule, prev = other, nm, "after:that_law", x
                        continue
                if x.before is nm and nm.cite is not None and not nm.cite.revision and [p.address for p in x.g.pins] == self.g.enacting.get(law) and t0[max(nm.cite.end, nm.end):x.g.start].strip(" ,") == "":
                    x.drop = "source_note"  # "S.C. 2003, c. 22, s. 2": where the law was enacted, not its section 2
                    self.enacted[nm.start] = x.g.end
                    continue
                x.law, x.name = law, nm
                prev = x
                x.rule = ("after:" if x.after is not None else "before:") + nm.how
            elif nm is not None:
                x.name = nm

    def _moved(self, x: _G, law: str) -> str | None:
        """"s. 69.1(11) of the Act" in a quoted older decision: this decision's Act has no such section, another law it names has."""
        a = x.g.pins[0].address
        if any(self.sh.depth(law, p.address.split("(")[0]) > 0 for p in x.g.pins) or self.prior.usual(x.g.label, a, law):
            return None
        got = [n for n in dict.fromkeys(n.law for n in self.names if n.law and n.how != "generic") if n != law and self._kind_fits(x, n) and self.prior.usual(x.g.label, a, n)]
        return got[0] if len(got) == 1 else None

    def _pointed_at(self, x: _G, nm: N.Name) -> str | None:
        """"that Act" is the law named just before; "the Act of 1956" the one with that year."""
        x.name, keep = nm, x.name
        try:
            y = re.match(r" of ((?:1[789]|20)\d\d)\b", self.t[nm.end:nm.end + 9])
            if y:
                got = {n.law for n in self.names if n.law and n.how != "generic" and self._kind_fits(x, n.law) and (n.year == y.group(1) or n.cite is not None and (n.cite.year or "").startswith(y.group(1)) or y.group(1) in self.law(n.law).title)}
                return next(iter(got)) if len(got) == 1 else None
            if not re.match(r"(?:that|said|such|cette)\b", nm.note):
                return None
            j = bisect.bisect_left(self.nstart, x.g.start) - 1
            while j >= 0 and x.g.start - self.names[j].end < 300 and self.line_of(self.names[j].start) == x.line:
                n = self.names[j]
                if n.law and n.how != "generic" and not n.law.startswith("doc/") and self._kind_fits(x, n.law):
                    return n.law
                j -= 1
            return None
        finally:
            x.name = keep

    # ---- evidence for the rest
    def candidates(self) -> list[str]:
        c = Counter()
        for n in self.names:
            if n.law and not n.law.startswith("doc/"):
                c[n.law] += 1
        out = [k for k, _ in c.most_common(40)]
        for law in list(out):
            L = self.law(law)
            for p in (L.parents if L else ()):
                if p not in out and p in self.g.laws:
                    out.append(p)
        if "acts/B-3" in c and "regulations/C.R.C.,_c._368" not in out:
            out.append("regulations/C.R.C.,_c._368")  # "Rule 36" of a bankruptcy decision: the Bankruptcy and Insolvency General Rules
        if self.court in ("FC", "FCA", "TCC"):
            r = "regulations/SOR-98-106" if self.date >= "1998-04-25" else "old/federal-court-rules"
            for k in (r, "acts/F-7"):
                if k not in out:
                    out.append(k)
        for x in self.groups:
            if x.law and x.law not in out:
                out.append(x.law)
        for b in self.block.values():
            if b[0] not in out:
                out.append(b[0])
        if any(n.how == "generic" and n.kind == "constitution" for n in self.names):
            for k in ("acts/CONST-1982", "acts/CONST-1867"):
                if k not in out:
                    out.append(k)
        return out

    def prepare(self) -> None:
        """Counts over the groups whose law is printed beside them."""
        self.cands = self.candidates()
        self.mention = Counter(n.law for n in self.names if n.law)
        self.papers = sum(c for k, c in self.mention.items() if re.match(r"doc/.*(?:agreement|settlement|contract|lease|policy|plan|protocol|by-?law)", k))
        self.implied = {p for k in self.mention if self.law(k) for p in self.law(k).parents}  # the Act behind a regulation the decision names
        self.tied = Counter()
        self.addr_law: dict[str, Counter] = defaultdict(Counter)
        self.top_law: dict[str, Counter] = defaultdict(Counter)
        self.doc_top: Counter = Counter()
        for x in self.groups:
            if x.law and x.rule:
                self.tied[x.law] += 1
                for p in x.g.pins:
                    self.addr_law[p.address][x.law] += 1
                    self.top_law[p.address.split("(")[0]][x.law] += 1
            elif x.drop == "document":
                for p in x.g.pins:
                    self.doc_top[p.address.split("(")[0]] += 1
        self.law_pos: list[tuple[int, str]] = sorted([(n.start, n.law) for n in self.names if n.law] + [(x.g.start, x.law) for x in self.groups if x.law])
        self.law_pos_s = [p for p, _ in self.law_pos]
        self.tied_num: dict[str, list[tuple[float, int]]] = defaultdict(list)
        for x in self.groups:
            if x.law and x.rule:
                for p in x.g.pins:
                    v = _number(p.address)
                    if v is not None:
                        self.tied_num[x.law].append((v, x.g.start))

    def _around(self, x: _G) -> str:
        """The words around x inside its own paragraph (the law names cut out: they are counted elsewhere)."""
        a, b = self.line_span(x.line)
        a, b = max(a, x.g.start - 350), min(b, x.g.end + 350)
        if b - a < 160:  # a short line of a quoted provision: take its neighbours too
            a, b = max(0, x.g.start - 220), min(len(self.t), x.g.end + 220)
        out, pos = [], a
        i = bisect.bisect_left(self.nstart, a)
        while i < len(self.names) and self.names[i].start < b:
            out.append(self.t[pos:self.names[i].start])
            pos = max(pos, self.names[i].end)
            i += 1
        out.append(self.t[pos:b])
        return " ".join(out)

    def _near(self, x: _G, hide: bool) -> tuple[dict[str, float], dict[str, float]]:
        """Shares of the law mentions around x: by distance (about two paragraphs each way), and inside its own line."""
        skip = {x.g.start} | ({x.name.start} if hide and x.name is not None else set())
        near: dict[str, float] = defaultdict(float)
        line: dict[str, float] = defaultdict(float)
        i = bisect.bisect_left(self.law_pos_s, x.g.start - 5000)
        while i < len(self.law_pos) and self.law_pos_s[i] < x.g.start + 2500:
            pos, law = self.law_pos[i]
            i += 1
            if pos in skip:
                continue
            d = x.g.start - pos
            near[law] += math.exp(-d / 1200) if d >= 0 else 0.6 * math.exp(d / 700)
            if self.line_of(pos) == x.line:
                line[law] += 1.0
        for z in (near, line):
            tot = sum(z.values())
            for k in z:
                z[k] /= tot
        return near, line

    FEATURES = ("exists", "partial", "absent", "unstored", "thread_addr", "thread_top", "block_words", "block_head", "block_other", "last", "last_same_line", "prev_line", "next_same_line", "tied_share", "mention_share",
                "prior", "prior_none", "rule_yes", "rule_no", "article_treaty", "reg_yes", "reg_no", "old_after", "named_none", "near_share", "line_share", "prior_p", "num_near", "subject", "implied_generic", "section_treaty")

    def features(self, x: _G, law: str, hide: bool = False) -> dict[str, float]:
        """Evidence that group x belongs to law. hide: act as if the words beside x named no law (used to learn the weights)."""
        f: dict[str, float] = {}
        L = self.law(law)
        own = Counter()
        if hide and x.law:
            own[x.law] = 1
        pins = x.g.pins[:6]
        stored = self.sh.has_law(law)
        if stored:
            d = [self.sh.depth(law, p.address) for p in pins]
            if 0.0 in d:  # not in today's text, but the number the law had when it was cited ("s. 178.14" of the Criminal Code)
                d = [0.5 if v == 0.0 and self.prior.usual(x.g.label, p.address, law) else v for v, p in zip(d, pins)]
            m = sum(d) / len(d)
            f["exists"] = float(m == 1.0)
            f["absent"] = sum(1 for v in d if v == 0.0) / len(d)
            f["partial"] = 0.0 if m in (0.0, 1.0) else 1 - m
        else:
            f["unstored"] = 1.0
        a_n = a_l = t_n = t_l = 0
        for p in pins:
            top = p.address.split("(")[0]
            ca, ct = self.addr_law.get(p.address, {}), self.top_law.get(top, {})
            a_n += sum(ca.values()) - (1 if hide and x.law else 0)
            a_l += ca.get(law, 0) - own.get(law, 0)
            t_n += sum(ct.values()) - (1 if hide and x.law else 0)
            t_l += ct.get(law, 0) - own.get(law, 0)
        f["thread_addr"] = (a_l / a_n) * min(1.0, 0.6 + 0.2 * a_l) if a_n > 0 and a_l > 0 else 0.0
        f["thread_top"] = (t_l / t_n) * min(1.0, 0.6 + 0.2 * t_l) if t_n > 0 and t_l > 0 else 0.0
        b = self.block.get(x.line)
        if b:
            if b[0] == law:
                f["block_words" if b[2] in ("words", "after") else "block_head"] = 1.0
            else:
                f["block_other"] = 1.0
        i = bisect.bisect_left(self.law_pos_s, x.g.start) - 1
        skip = {x.g.start} | ({x.name.start} if hide and x.name is not None else set())
        while i >= 0 and self.law_pos[i][0] in skip:
            i -= 1
        if i >= 0:
            pos, l0 = self.law_pos[i]
            ln = self.line_of(pos)
            if l0 == law:
                f["last"] = 1.0
                if ln == x.line:
                    f["last_same_line"] = 1.0
                elif ln >= x.line - 1:
                    f["prev_line"] = 1.0
        i = bisect.bisect_right(self.law_pos_s, x.g.end)
        while i < len(self.law_pos) and self.law_pos[i][0] in skip:
            i += 1
        if i < len(self.law_pos) and self.law_pos[i][1] == law and self.line_of(self.law_pos[i][0]) == x.line:
            f["next_same_line"] = 1.0
        if x.near is None or hide:
            x.near = self._near(x, hide)
        f["near_share"] = x.near[0].get(law, 0.0)
        f["line_share"] = x.near[1].get(law, 0.0)
        v = _number(pins[0].address)
        if v is not None:
            d = min((abs(v - w) for w, at in self.tied_num.get(law, ()) if not (hide and at == x.g.start)), default=None)
            f["num_near"] = 0.0 if d is None else 1.0 / (1.0 + d / 3)
        if stored and self.subj is not None:
            if x.passage is None:
                x.passage = self.subj.passage(self._around(x))
            fit = self.subj.fit(law, pins[0].address.split("(")[0], x.passage)
            if fit:
                f["subject"] = fit
        if x.name is not None and not hide and self.mention.get(law, 0) == 0 and law not in self.implied:
            f["implied_generic"] = 1.0  # "the Act" is a law the decision names somewhere
        nt = sum(self.tied.values()) - (1 if hide and x.law else 0)
        lt = self.tied.get(law, 0) - own.get(law, 0)
        f["tied_share"] = max(0, lt) / nt if nt > 0 else 0.0
        nm = sum(self.mention.values())
        ml = self.mention.get(law, 0) - (1 if hide and x.law == law else 0)
        f["mention_share"] = max(0, ml) / nm if nm else 0.0
        if ml <= 0 and lt <= 0 and not (x.name is not None and law in self.implied):
            f["named_none"] = 1.0
        pr = self.prior.log_ratio(x.g.label, pins[0].address, law, self.court)
        if pr is None:
            f["prior_none"] = 1.0
        else:
            f["prior"] = pr
            tab = self.prior.table(x.g.label, pins[0].address, self.court) or self.prior.table(x.g.label, pins[0].address.split("(")[0], self.court)
            n = sum(tab.values())
            f["prior_p"] = tab.get(law, 0) / n * min(1.0, n / 5)
        kind = L.kind if L else "act"
        rules = bool(L and re.search(r"\b(?:Rules?|Règles)\b", L.title))
        if x.g.label == "rule":
            f["rule_yes" if rules else "rule_no"] = 1.0
        elif rules and x.g.label != "bare":
            f["rule_no"] = 0.3
        if x.g.label == "article" and (kind in ("treaty", "code") or law.startswith(("prov/QC", "int/", "foreign/"))):
            f["article_treaty"] = 1.0
        if x.g.label == "section" and kind == "treaty" and re.match(r"(?i)sub|sec|s", x.g.label_text):
            f["section_treaty"] = 1.0  # treaties have articles
        if x.g.label == "regulation":
            f["reg_yes" if kind == "reg" else "reg_no"] = 1.0
        if self.date and L and law == "old/immigration-act" and self.date > "2004-06":
            f["old_after"] = 1.0
        return f

    # ---- decide
    def _kind_fits(self, x: _G, law: str) -> bool:
        """Can the generic word beside x ("the Regulations") mean this law at all?"""
        n = x.name
        if n is None or n.how != "generic":
            return True
        L = self.law(law)
        if L is None:
            return False
        rules = bool(re.search(r"\b(?:Rules?|Règles)\b", L.title))
        noun = n.kind
        if "provincial" in n.note and L.juris in ("CA", "INT", "US", "UK", "FOREIGN"):
            return False
        if "federal" in n.note and L.juris != "CA":
            return False
        if noun == "act":
            if law == "acts/CONST-1982" and (n is x.after and re.search(r"\w", self.t[x.g.end:n.start]) or n is x.before and re.fullmatch(r"[ ,]*\(?", self.t[n.end:x.g.start])):
                return False  # nobody calls the Charter "the Act"
            return L.kind in ("act", "code", "charter") and not rules or L.title.startswith("Order")
        if noun == "reg":
            return L.kind == "reg" and not rules
        if noun == "rules":
            return rules
        if noun == "code":
            return L.kind == "code" or bool(re.search(r"\bCode\b", L.title))
        if noun == "charter":
            return "Charter" in L.title or law == "acts/CONST-1982"
        if noun == "treaty":
            return L.kind == "treaty"
        if noun == "constitution":
            return "Constitution" in L.title
        return True

    def pool(self, x: _G) -> list[str]:
        """The laws group x could belong to: those the decision names, and those the library usually means by its number."""
        pool = list(self.cands)
        for p in x.g.pins[:2]:
            tab = self.prior.table(x.g.label, p.address, self.court) or self.prior.table(x.g.label, p.address.split("(")[0], self.court) or {}
            tot = sum(tab.values())
            for law, c in list(tab.items())[:3]:
                if c >= 3 and c / tot >= 0.3 and law not in pool:
                    pool.append(law)
        if x.g.label == "rule" and self.date >= "1998-06":
            tied = self.top_law.get(x.g.pins[0].address.split("(")[0], {})
            old, new, general = "old/federal-court-rules", "regulations/SOR-98-106", "regulations/C.R.C.,_c._368"
            for law in (old, "old/exchequer-court-rules"):
                if law in pool and not tied.get(law) and (law != old or not self.mention[law]):
                    pool.remove(law)  # the decision only says "former Rule 1214": its other rules are those in force
            if new in pool and self.mention[general] > self.mention[new] and not tied.get(new):
                pool.remove(new)  # a trustee's discipline: "section 13.5 of the Act and Rule 45"
        return pool

    def _score(self, x: _G, hide: bool = False) -> dict[str, float]:
        out, gone, held = {}, [], False
        for law in self.pool(x):
            if not hide and not self._kind_fits(x, law):
                continue
            L = self.law(law)
            if L is None or (L.since and self.date and L.since > self.date and law in self.g.laws and self.mention.get(law, 0) == 0):
                continue
            if x.g.label == "rule" and x.name is None and not self._has_rules(law):
                continue
            f = self.features(x, law, hide)
            if f.get("absent", 0) == 1.0 and not hide and x.name is None:
                if f.get("thread_top", 0) < 0.5:
                    continue
                gone.append(law)  # a section since repealed, which the decision itself cites with this law's name
            elif f.get("thread_top"):
                held = True
            out[law] = sum(WEIGHTS.get(k, 0.0) * v for k, v in f.items())
        if held:
            for law in gone:
                del out[law]
        return out

    def decide(self) -> None:
        """Pick a law for every group that names none, together for groups that must mean the same law."""
        self.prepare()
        open_ = [x for x in self.groups if x.law is None and x.drop is None and not x.reason and not x.g.subs_only and not (x.g.weak and x.name is None)]
        scores = {id(x): self._score(x) for x in open_}
        clusters: dict[tuple, list[_G]] = defaultdict(list)
        for x in open_:
            if x.name is not None and x.name.how == "generic":
                clusters[("noun", x.name.kind, "old" if re.search(r"old|former|previous", x.name.note) else "")].append(x)
            else:
                clusters[("top", x.g.label == "rule", x.g.pins[0].address.split("(")[0])].append(x)
        for key, xs in clusters.items():
            lam = 0.8 if key[0] == "noun" else 0.5
            for x in xs:
                s = dict(scores[id(x)])
                others = [y for y in xs if y is not x][:40]
                if others:
                    w = [0.15 + math.exp(-abs(y.g.start - x.g.start) / 5000) for y in others]
                    for law in s:
                        vals = [scores[id(y)].get(law, min(scores[id(y)].values(), default=0.0) - 2.0) for y in others]
                        s[law] += lam * sum(a * b for a, b in zip(w, vals)) / sum(w) * min(1.0, 0.4 + 0.2 * len(vals))
                self._choose(x, s)

    def _choose(self, x: _G, s: dict[str, float]) -> None:
        if x.name is None:  # "para. 1(1)": the constitution never changes its numbers, and its section 1 has no subsection
            s = {law: v for law, v in s.items() if law not in ("acts/CONST-1982", "acts/CONST-1867") or any(self.sh.depth(law, p.address) == 1.0 for p in x.g.pins)}
        near = self._cited_for(x) if s and x.name is None else None
        if near in s:
            s = {**s, near: s[near] + CITED_FOR}
        if not s:
            x.reason = "no_law_named"
            return
        top = max(s.values())
        z = sum(math.exp(v - top) for v in s.values())
        ranked = sorted(((law, math.exp(v - top) / z) for law, v in s.items()), key=lambda y: (-y[1], y[0]))
        x.options = ranked[:3]
        law, p = ranked[0]
        x.score = p
        if x.name is None and x.g.label != "rule" and self.mention.get(law, 0) == 0 and not self.prior.settled(x.g.label, x.g.pins[0].address, law):
            x.reason = "no_law_named"
            return
        if x.name is None and x.g.label != "rule" and self.mention.get(law, 0) == 0 and self.papers >= 5:
            x.reason = "no_clear_law"  # "(Sections 12.01-12.02)" in a decision about a settlement agreement: the agreement's own sections
            return
        if x.name is None and not self.tied.get(law) and not self.sh.has_law(law) and (self.block.get(x.line) or ("",))[0] != law and not self.prior.usual_part(x.g.label, x.g.pins[0].address, law) and not (x.g.label == "article" and law in _CIVIL_CODES and re.match(r"\d{2,4}(?:\.\d{1,2})?(?![\d.])", x.g.pins[0].address)):
            x.reason = "no_clear_law"  # a law whose text is not held and which the decision never cites by section: too weak to name it
            return
        if p >= TAKE.get(self.court, 0.8):
            x.law, x.rule = law, "context" + (":the_" + x.name.kind if x.name is not None else "")
        elif x.name is None and p >= QUOTED and self._in_quote_of(law, x):
            x.law, x.rule = law, "context:quoted"  # inside a section of that very law, quoted word for word
        else:
            x.reason = "two_laws_fit" if len(ranked) > 1 and ranked[1][1] >= 0.15 and ranked[0][1] + ranked[1][1] > 0.8 else "no_clear_law"

    def _cited_for(self, x: _G) -> str | None:
        """"the CTA is binding on Her Majesty (s. 2)": a section in brackets backs what was just said of the one law named before it."""
        t, g = self.t, x.g
        if t[g.end:g.end + 1] not in tuple("),;") or not re.search(r"\((?:see |at |e\.g\. |cf\. )?$", t[max(0, g.start - 7):g.start]):
            return None
        k = bisect.bisect_left(self.nstart, g.start)
        if k < len(self.names) and self.names[k].start - g.end < 6:
            return None  # "(section 12, Interpretation Act)"
        s = max(self.line_span(x.line)[0], g.start - 350)
        near = {n.law for n in self.names[max(0, k - 12):k] if n.start >= s and n.law and n.how != "generic" and not n.law.startswith("doc/")}
        law = near.pop() if len(near) == 1 else None
        return law if law and all(self.sh.depth(law, p.address) == 1.0 for p in g.pins) else None

    def _in_quote_of(self, law: str, x: _G) -> bool:
        """The number stands inside a section of that law quoted word for word, and the law has the section it names."""
        b = self.block.get(x.line)
        if not b or b[0] != law or b[2] != "words" or not all(self.sh.depth(law, q.address) == 1.0 for q in x.g.pins):
            return False
        if re.match(r"(?i)sub", x.g.label_text) and "(" not in x.g.pins[0].address or re.search(r"\b[Tt]his $", self.t[max(0, x.g.start - 6):x.g.start]):
            return False  # "clause of sub-section 29" is class 29 of section 91; "This s. 77" is not in the quotation
        m = re.match(r"\W{0,3}(\d+(?:\.\d+)?)[. ]?\s?\(1\)", self.t[self.line_span(x.line)[0]:self.line_span(x.line)[0] + 14])
        return m is None or m.group(1) == b[1] or b[1] == ""  # another section starts on this line: perhaps of another law

    def _no_such_charter_section(self, x: _G) -> None:
        """The Constitution Act, 1982 ends at section 61: "92(5)" or "s. 91(24)" of "the Constitution" is the Act of 1867."""
        if x.law != "acts/CONST-1982":
            return
        v = [_number(p.address) for p in x.g.pins]
        if not v or any(n is None or n <= 61 for n in v):
            return
        if all(91 <= n <= 147 for n in v) and (self.mention.get("acts/CONST-1867") or _POWERS.search(self._around(x))):
            x.law, x.rule = "acts/CONST-1867", "context:constitution"
        elif any(self.mention.get(k) for k in _FRENCH_CHARTER) and not (x.name is not None and "1982" in x.name.words):
            x.law, x.rule = max(_FRENCH_CHARTER, key=lambda k: self.mention.get(k, 0)), "context:the_charter"
        elif not (x.name is not None and "1982" in x.name.words):
            x.law, x.reason, x.rule, x.options = None, "no_clear_law", "", []

    # ---- result
    def _whole_laws(self, out: list[Ref], used: set[int], gid: int) -> int:
        """A short or generic name that stands for the whole law without a section: "Part III of the Code", "the IRPA and the Regulations".
        "The Act" and "IRPA" alone are not listed: they are on every line of a decision and say nothing a reader could open."""
        t, names = self.t, self.names
        said: dict[str, Counter] = defaultdict(Counter)
        for x in self.groups:
            if x.law and x.name is not None and x.name.how == "generic":
                said[x.name.kind][x.law] += 1

        def law_of(n: N.Name) -> str | None:
            if n.law:
                return None if n.law.startswith(("doc/", "unknown/")) or n.how in ("document", "place", "vague") else n.law
            i = bisect.bisect_left(self.nstart, n.start)
            if n.how == "generic" and n.kind == "reg" and i and self._paired(names[i - 1], n) and names[i - 1].law:
                own = self._own_regulations(names[i - 1].law)
                if own:
                    return own
            c = said.get(n.kind) if n.how == "generic" and n.words[:1].isupper() and not re.search(r"old|former|previous|provincial", n.note) else None
            law, k = c.most_common(1)[0] if c else (None, 0)
            if not c and n.how == "generic" and n.words == "Regulations":  # "Schedule II of the Regulations" where the decision discusses one regulation
                c = Counter({x: v for x, v in self.mention.items() if x.startswith("regulations/") and x != "regulations/SOR-98-106"})
                law, k = c.most_common(1)[0] if c else (None, 0)
            if k < 3 or k < 0.9 * sum(c.values()):
                return None
            near = next((x for x in reversed(names[max(0, i - 6):i]) if x.law and x.how != "generic" and x.kind == n.kind and n.start - x.end < 400), None)
            return law if near is None or near.law == law else None  # "provisions of the Income Tax Act. For example, Part XIX of the Act": not the bank's Act

        for i, n in enumerate(names):
            if n.start in used or n.how not in ("generic", "defined", "short") or n.how != "generic" and _SHORT_TITLE.fullmatch(n.words) or not n.words[:1].isupper():
                continue
            law = law_of(n)
            if not law:
                continue
            part = _PART_OF.search(t, max(0, n.start - 60), n.start)
            pair = part is None and any(self._paired(a, b) and law_of(a if b is n else b) not in (None, law) and ({"reg", "rules"} & {a.kind, b.kind} or "generic" in (a.how, b.how)) for a, b in ((names[i - 1], n) if i else (n, n), (n, names[i + 1]) if i + 1 < len(names) else (n, n)) if a is not b)
            if part or pair:
                gid += 1
                used.add(n.start)
                out.append(Ref(part.start() if part else n.start, n.end, None, None, law, "name:part" if part else "name:pair", 1.0, [], "law", gid))
        return gid

    def _own_regulations(self, law_id: str) -> str | None:
        """The regulations that carry the Act's own name: "the Income Tax Act and Regulations"."""
        L = self.law(law_id)
        k = text.key(re.sub(r" Act$", "", L.title)) if L and L.title.endswith(" Act") else ""
        ids = [x for w in (k, re.sub(r"\bdrugs$", "drug", k)) if w for x in self.g.names.get(w + " regulations", ()) if x.startswith("regulations/")]
        return ids[0] if ids else None

    def _paired(self, a: N.Name, b: N.Name) -> bool:
        return _PAIR.fullmatch(self.t[a.end:b.start]) is not None

    def refs(self) -> list[Ref]:
        self.decide()
        out: list[Ref] = []
        used: set[int] = set()
        strong = defaultdict(Counter)
        for x in self.groups:
            if x.law and not x.g.weak:
                for p in x.g.pins:
                    strong[p.address][x.law] += 1
        for x in self.groups:
            self._no_such_charter_section(x)
        gid = 0
        last: _G | None = None
        for x in self.groups:
            if x.drop:
                continue
            if x.law is None and x.name is None and not x.g.subs_only and (_LOOSE_PARA.fullmatch(x.g.label_text.strip()) or x.g.label_text.startswith("§") and "(" not in x.g.pins[0].address or x.g.pins[0].address == "0"):
                continue  # "2006 FCA 107, at para. 65(6)", "Wigmore, § 826": a decision's or book's own number
            if x.name is not None:
                used.add(x.name.start)
            if x.g.weak and x.law is None:
                if x.g.label == "bare" and "(" in x.g.pins[0].address and len(strong.get(x.g.pins[0].address, ())) == 1 and x.name is None:
                    x.law, x.rule, x.score = next(iter(strong[x.g.pins[0].address])), "same_label", 0.95
                    self._no_such_charter_section(x)
                elif x.g.subs_only and last is not None and last.law and x.name is None and x.line == last.line and x.g.start - last.g.end < 700 and self.sh.has_law(last.law):
                    base = last.g.pins[-1].address.split("(")[0]
                    ad = base + x.g.pins[0].address
                    if x.g.label == "paragraph" and not self.sh.depth(last.law, ad) == 1.0:
                        sub = P._PIN.match(last.g.pins[-1].address)
                        parts = P.subs_of(sub.group(2)) if sub else []
                        ad = base + (f"({parts[0]})" if parts else "") + x.g.pins[0].address
                    if self.sh.depth(last.law, ad) != 1.0:
                        continue
                    pre = ad[: len(ad) - len(x.g.pins[0].address)]
                    for p in x.g.pins:
                        p.address = pre + p.address
                        p.to = pre + p.to if p.to else None
                    x.law, x.rule, x.score, x.relative = last.law, "same_section", 0.9, True
                else:
                    continue
            gid += 1
            last_base = x.g.pins[0].address.split("(")[0]
            last = x
            n = len(x.g.pins)
            if x.law and _IN_SCHEDULE.match(self.t, x.g.end):
                x.reason = "only_in_schedule"
            for i, p in enumerate(x.g.pins):
                s = x.g.start if i == 0 else p.start
                e = x.g.end if n == 1 or i == n - 1 and x.inner_start is not None else p.end  # "(a) and [(b) of section 37(1)]"
                out.append(Ref(s, e, p.address, p.to, x.law, x.rule, round(x.score, 3), x.options if x.law is None else [], x.g.label, gid, i, n, p.part_of_range, None, x.reason, last_base if x.relative else None,
                               x.name is not None and x.name.how in ("title", "cite_elsewhere") and x.name.cite is None))
        gid = self._whole_laws(out, used, gid)
        for nm in self.names:
            if nm.start in used or nm.how in ("generic", "document", "place") or not nm.law or nm.law.startswith("doc/") or nm.how in ("short", "defined") and not _SHORT_TITLE.fullmatch(nm.words):
                continue
            if nm.law.startswith("unknown/") and nm.cite is None and not _LAW_TITLE.fullmatch(nm.words):
                continue
            gid += 1
            e = max(nm.end, nm.cite.end if nm.cite and nm.cite.end - nm.end < 80 else 0)
            e = self.enacted.get(nm.start, e)
            e += self.t[e:e + 1] == ")" and self.t[nm.start:e].count("(") > self.t[nm.start:e].count(")")
            out.append(Ref(nm.start, e, None, None, nm.law, "name:" + nm.how, 1.0, [], "law", gid))
        out.sort(key=lambda r: (r.start, r.end))
        if self.cuts:
            for r in out:
                r.start, r.end = N.unshift(self.cuts, r.start), N.unshift(self.cuts, r.end, True)
        return out


# Learned from the library's own printed references with the law's name hidden (scripts/research/lawref_corpus.py).
WEIGHTS: dict[str, float] = {
    "exists": 0.6, "partial": -0.7, "absent": -1.0, "unstored": 0.8, "thread_addr": 1.7, "thread_top": 2.4, "block_words": 3.0, "block_head": 2.0, "block_other": -0.5, "last_same_line": 0.65, "prev_line": 0.7, "next_same_line": 0.55, "mention_share": 0.1, "prior": 3.1, "prior_none": 1.5, "rule_yes": 1.7, "rule_no": -2.5, "article_treaty": 2.3, "reg_yes": 2.0, "reg_no": -3.0, "old_after": -1.0, "named_none": -2.0, "near_share": 0.3, "line_share": 0.2, "prior_p": 0.5, "num_near": 0.8, "subject": 3.7, "implied_generic": -2.0, "section_treaty": -2.0,
}
# How sure the reader must be before it names a law the words do not name. Supreme Court decisions discuss more laws at once, many of them old or
# provincial, and the same chance is right less often there (lawref_corpus.py fit: 93.8% at 0.8, 95.8% at 0.9; Federal Courts 97.9% at 0.8).
TAKE = {"SCC": 0.9}
CITED_FOR = 2.5  # added to the law that a section in brackets backs (of 330 places the reader was already sure of, 95% meant that law)
QUOTED = 0.45  # enough when the number stands inside a quoted section of that law and the law has it


def read(full_text: str, court: str = "", date: str | None = None) -> list[Ref]:
    return Reader(full_text, court, date).refs()
