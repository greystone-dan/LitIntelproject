"""Read every reference to another decision, grouped by the case it means (pure Python, no database, no model).

    read_cases(text, court=..., title=..., own_citation=...) -> CaseResult(mentions, authorities)

The order of work:
  1. numbers     every citation number (numbers.py); numbers that stand side by side are one citation (a "chain")
  2. names       the case name printed right before each chain (names.py)
  3. footnotes   older decisions print the name in the text and the number in a note: the two are joined (footnotes.py)
  4. authorities chains and names that mean the same case are one authority: shared number, or same name and same year
  5. bare names  "Tulk v. Moxhay" printed without a number is a mention of its authority, or an authority with no number
  6. short names "Dunsmuir at para 48", "the Baker decision", "Oakes, supra", "ibid.": only names of an authority already read,
                 used as a case and not as a person or a party
A mention that fits more than one authority keeps the list of the ones it fits (``fits``) and is settled when the links are made.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field

from backend.citation_refine.pinpoints import _LIST, _PAGE_LABEL, _PARAGRAPH_LABEL

from . import names as N
from .aliases import SURNAMES_TOO, FirstWords, _near, fold, lone_surname, never_alone, own_party_names, party_aliases, party_words, same_parties, shorter_name, title_parties
from .footnotes import read_notes
from .known import known_short_names
from .numbers import COURTS, FRENCH_COURTS, Number, find_numbers, letters

READER_VERSION = "1.0.0"

# "(F.C.A.)", "(CanLII)", "(5th Cir. 1983)", "(QL)", "[Sask. Q.B.]": notes after a number that say which court or database, never a short name.
_COURT_TAGS = {
    "CA", "SC", "SCC", "QB", "KB", "TD", "FCTD", "FCT", "FCA", "FC", "CFCA", "CAF", "CF", "HL", "PC", "SCTD", "AD", "HC", "HCJ", "HCA", "DC", "DIVCT", "GENDIV", "CS", "CSC", "CSQ", "CQ", "CP", "CTAPP", "CANLII", "QL", "LEXIS", "WL", "WLCAN", "ONCA", "ONTCA", "ONSC", "ONTHC", "ONTHCJ", "ONTGENDIV", "ONTDIVCT", "ONTSC", "ONTSCJ", "SCJ", "OCJ", "OCA",
    "BCCA", "BCSC", "ALTACA", "ALTAQB", "ALTASC", "ALTASCAD", "ABCA", "ABQB", "SASKCA", "SASKQB", "SKCA", "SKQB", "MANCA", "MANQB", "MBCA", "MBQB", "QUECA", "QUESC", "QUECS", "QCCA", "QCCS", "NSCA", "NSSC", "NSTD", "NSSCAD", "NBCA", "NBQB", "NFLDCA", "NFLDSC", "NLCA", "PEICA", "PEISC", "PEISCAD", "YTCA", "YTSC", "NWTCA", "NWTSC", "FEDCA", "FEDTD", "FEDCT", "FEDCIR",
    "EXCT", "EXCHCT", "TCC", "TCDA", "CMAC", "CHRT", "CITT", "CIRB", "CAIRB", "CACISR", "CISR", "IRB", "RPD", "RAD", "IAD", "PSLRB", "PSSRB", "CLRB", "OLRB", "OLRBD", "USSC", "ENGCA", "ENGHL", "ENGQB", "CHD", "CH", "QBD", "KBD", "CIV", "CRIM", "SCAD", "SCCA", "UKHL", "UKPC", "UKSC", "EWCA", "EWHC", "FCAD", "CCI", "CSJ", "CCRI", "BR", "COMMDIV", "COMPTRIB", "TMOB", "SDNY", "BC", "NB", "NS", "PB", "HLSC", "HLE",
    "INRE", "UNREPORTED", "OCGD", "OTC", "SK", "CTMARTIAL", "SCO", "SCOTL", "NZCA", "FULLCT", "AUST", "AUSTHC", "WESTLAW", "FCTDCA", "CASCAN", "DCA", "NLSC", "NLSCTD", "NSCTD", "ONTCTGENDIV", "ONTCTJ", "ONTPROVCT", "PROVCT", "COCT", "COUNTYCT", "ICJ", "PCIJ",
}
_TAG_RE = re.compile(r"\s?(?:\(|\[)\s*(?P<t>(?:[A-Z][A-Za-z'’]{0,6}\.?,?\s?(?:&\s?)?){1,7}|\d{1,2}(?:st|nd|rd|th|d)\s+Cir\.?,?\s*(?:\d{4})?|(?:C\.?F\.?\s*)?\(?1(?:re|ère)\s+inst\.?\)?|(?:unreported|non publié|inédit)[^()\[\]]{0,30}|QL|C\.A\.F\.|en banc|per curiam|WL Can\.?|(?:19|20)\d\d|(?:F\.?C\.?|T\.?D\.?|C\.?A\.?),?\s*(?:18|19|20)\d\d)\s*(?:\)|\])")
_LABEL = rf"(?:{_PARAGRAPH_LABEL}|{_PAGE_LABEL})"
_PIN_NOTE = r"(?:\s*(?:ff\b\.?|et\s+seq\b\.?|and\s+following\b|et\s+suiv(?:ants?)?\b\.?))?"
_PIN_CORE = rf"(?:(?:at|aux?|à|see|par|in|dans)\s+)?(?:the\s+)?{_LABEL}\s*(?:n[°o]s?\s*)?{_LIST}{_PIN_NOTE}"
PIN_AFTER_RE = re.compile(rf"\s*[,;:.]?\s*(?P<open>[\[(]\s*)?(?P<pin>{_PIN_CORE}(?:\s*(?:,|and|et|;)?\s*{_PIN_CORE})*)(?(open)(?:\s*[\])])?)", re.I)
PIN_BARE_RE = re.compile(r"\s*,?\s*\(?(?:at|à)\s+(?P<pin>(?:\d{1,4}(?:\s*[-–—‑]\s*\d{1,4})?(?:\s*(?:,|and|et|&)\s*\d{1,4}(?:\s*[-–—‑]\s*\d{1,4})?(?![\w/]|\s+[A-Z][A-Za-z]?\.))*)|[ivxl]{1,6}\b)(?![\w/]|\s+(?:CanLII|[A-Z]{2,}\s\d))")
# "the Court's reasons at paras 12-14 of Baker", "paragraph 48 of the Dunsmuir decision"
PIN_BEFORE_RE = re.compile(rf"(?P<pin>{_LABEL}\s*{_LIST})\s*(?:,\s*)?(?:of|in|from|de|dans|du)\s+(?:the\s+(?:Court['’]s\s+)?(?:decision|judgment|reasons|case)\s+in\s+|the\s+|its\s+(?:decision|judgment)\s+in\s+|l['’](?:arrêt|affaire)\s+|la\s+décision\s+)?$", re.I)
_CHAIN_GAP = re.compile(r"\s*[)\]]?\s*(?:[,;:.=]|\bet\b|\band\b|\balso\b|\bor\b|--?|–)?\s*(?:(?:also\s+|now\s+)?(?:reported|cited|published|indexed)\s+(?:at|in|as)|sub\s+nom\.?|or|aussi|e\.g\.)?\s*[(\[]?\s*$", re.I)
_HISTORY = re.compile(r"(?:aff(?:irm(?:ed|ing|ant)|['’]?[dg]|irmé)?|rev(?:ers(?:ed|ing)|['’]?[dg])?|var(?:ied|['’]?[dg]|ying)?|conf(?:irm\w*|\.)|inf(?:irm\w*|\.)|leave\s+to\s+appeal|application\s+for\s+leave|autorisation|appeal\s+(?:to|dismissed|allowed|refused)|pourvoi|set\s+aside|upheld|overturned|overruled|restoring|quashed)\b[^;\n]{0,170}$", re.I)
_ALIAS_RE = re.compile(
    r"[\s,]*(?:"
    r"\[\s*(?:hereinafter|hereafter|ci-après|cited\s+(?:to|as)|the)?\s*:?,?\s*(?:the\s+)?[\"“«'‘]?\s*(?P<a>[A-ZÀ-Þ][^\[\]\n]{1,70}?)\s*[\"”»'’]?\s*\]"
    r"|\(\s*(?:(?:hereinafter|hereafter|herein|ci-après|collectively|together|referred\s+to\s+(?:as|herein\s+as|hereinafter\s+as)|or|known\s+as|cited\s+as|the|also|l['’]arrêt|l['’]affaire|arrêt|affaire)[\s,:]*)*(?:the\s+)?[\"“«'‘]\s*(?P<b>[A-ZÀ-Þ][^()\n\"”»]{1,70}?)[,.]?\s*[\"”»'’]\s*(?:(?:case|decision|judgment|test|ou|or)[^()]{0,40})?\)"
    r"|\(\s*(?:hereinafter|hereafter|herein|ci-après|referred\s+to\s+(?:as|herein\s+as|hereinafter\s+as)|cited\s+as|the|l['’]arrêt|l['’]affaire|arrêt|affaire)[\s,:]+(?:called\s+|the\s+)?(?P<d>[A-ZÀ-Þ][^()\n\"”»]{1,60}?)\s*(?:case|decision|judgment)?\)"
    r"|\(\s*(?P<c>[A-ZÀ-Þ][\w'’.&\- ]{1,50}?)\s*\)"
    r"|,?\s*(?:hereinafter|hereafter|ci-après)\s*(?:referred\s+to\s+as\s+|called\s+|the\s+)*[,:]?\s*[\"“«'‘]?\s*(?P<e>[A-ZÀ-Þ][\w'’.&\- ]{1,50}?)[\"”»'’,.;]"
    r")"
)
_LAW_WORDS = re.compile(r"\b(?:Acts?|Code|Charter|Regulations?|Rules?|Loi|Règlement|Convention|R\.?S\.?C|IRPA|IRPR|LIPR|s\.|ss\.|sections?|art\.|articles?)\b")
_SUPRA = r"(?:supra|above|précitée?s?|ci-dessus|cited\s+(?:above|earlier)|already\s+cited|op\.?\s*cit\.?|loc\.?\s*cit\.?|susmentionnée?|infra|note)"
_SUPRA_AFTER = re.compile(rf"[\s,]*[(\[]?\s*,?\s*(?P<s>{_SUPRA})\b\.?,?\s*(?:(?:at\s+|,\s*)?(?:foot)?(?:note|n\.?)\s*(?P<note>\d{{1,3}}))?\s*(?P<close>[)\]])?", re.I)
_CASE_AFTER = re.compile(
    r"\s*(?:\((?:SCC|FCA|FC|FCTD|CA|TD|CAF|CSC|CF)\)\s*)?(?:['’]s?\s+)?(?:(?:type|like|line|two|three|four|five|six|seven)[\s-]+(?:part|step|stage|prong(?:ed)?)?\s*)?"
    r"(?:case|cases|decision|decisions|judgment|judgement|ruling|test|tests|framework|factors?|principles?|analysis|standard|approach|criteria|criterion|majority|minority|dissent|reasons|line|trilogy|doctrine|rule|requirements?|presumption|inquiry|formula|guidelines|directions|warning|hearing|defence|exception|"
    r"undertaking|order|application|motion|para(?:graph)?s?\b|holding|ratio|jurisprudence|report|reference)\b", re.I)
_CASE_VERB = re.compile(r"\s*(?:,\s*(?:the\s+(?:Supreme\s+|Federal\s+)?Court|the\s+S\.?C\.?C|this\s+Court|my\s+colleague|(?:Mr\.?|Madam|Chief)?\s*(?:Justice|Lord)|[A-Z][\w'’\-]+,?\s+(?:C\.?)?J\.?)|(?:is|was)\s+(?:distinguishable|decided|clear|binding|authority|not\s+(?:applicable|authority|binding|helpful)|applicable|rendered|released|overruled|followed|cited|applied|instructive|illustrative|informative|persuasive|apposite|on\s+point|on\s+all\s+fours|good\s+law|the\s+leading|an\s+example|a\s+case|of\s+(?:no|little)\s+assistance|determinative|dispositive)|(?:teaches|establish(?:es|ed)|stands?\s+for|sets?\s+out|held|holds|makes?\s+(?:it\s+)?clear|confirm(?:s|ed)|recogni[sz]e[sd]|requires?|instructs?|did\s+not\s+(?:overrule|change|decide|address|alter)|dealt\s+with|concerned|involved|does\s+not\s+(?:stand|assist|apply|support|require|change)|overruled|emphasi[sz]e[sd]|articulate[sd]|reaffirm(?:s|ed)|directs?|tells?\s+us|applies|governs|remains?\s+(?:good|the)))\b", re.I)
_CASE_BEFORE = re.compile(
    r"(?:\b(?:in|see|see\s+also|per|following|follow(?:ed|s)?|under|applying|appl(?:y|ied|ies)|cit(?:ed|ing|es)|quoting|quoted\s+in|from|distinguish(?:ed|ing|es|able)?|unlike|since|after|before|both|and|or|dans|voir|selon|depuis|cf\.?|e\.g\.,?|compare|contrast|of|to|by|with|on|that|as|than|overruled|adopted\s+in|relies\s+on|upon|like|where|post|pre|suivant|both|also|contra|although|while|because|but|if|whether|when|then|"
    r"decision|judgment|arrêts?|affaires?|décision|jugement|case\s+of|cases\s+of|cases\s+like|cases\s+such\s+as|framework|reasoning|ruling|principles?)|[;(,:\"“]|[Tt]he)\s*[\"“«(]?$", re.I)
_STRONG_BEFORE = re.compile(r"\b(?:decision|decisions|judgment|judgments|arrêts?|affaires?|décision|jugement|case|cases|ruling|holding|principles?|reasoning|test|framework|ratio|reasons|Court|majority|language|laid\s+down|set\s+out|articulated|established|enunciated|developed|outlined|described|stated|explained|discussed|applied|followed|held|cited|established)\s+(?:of|in|from|by|dans|de|du|like|such\s+as|to)\s+(?:the\s+)?[\"“«(]?$|\b(?:see|see\s+also|voir|cf\.?|citing|quoting|applying|distinguishing|following|arrêt|affaire|per)\s+[\"“«(]?$", re.I)
_PERSON_BEFORE = re.compile(r"(?:\b(?:Mr|Ms|Mrs|Mx|Dr|Mme|Mlle|Messrs|Miss|Madame|Monsieur|Me|Prof|Professor|Justice|Justices|Judge|Lord|Lady|Officer|Constable|Cst|Sgt|Sergeant|Inspector|Insp|Agent|Captain|Capt|Major|Colonel|Lieutenant|Lt|Chief|Minister|Senator|Prothonotary|Master|counsel|witness|interven[eo]rs?|appellant|respondent|applicant|plaintiff|defendant|brother|sister|accused|inmate|son|daughter|father|mother|wife|husband|companies?|firm)\.?|\bM\.|\b[A-Z]\.)\s*(?:[A-Z][\w'’\-]+\s+){0,2}$")
_PERSON_AFTER = re.compile(r"(?:\s+(?:testified|submits|submitted|argues|argued|alleges|alleged|claims|claimed|filed|wrote|signed|applied\s+for|appealed|asserts|asserted|contends|contended|deposed|swore|stated\s+that\s+(?:he|she)|told|says|said|arrived|left|moved|came|was\s+(?:born|arrested|convicted|charged|employed|hired|dismissed|injured|a\s+citizen|married)|and\s+(?:his|her)\b|et\s+al\.?|a\s+soutenu|soutient|prétend|J\.|JJ\.|J\.A\.|C\.J\.|JA\b|J\b|CJ\b))|\s*(?:,\s*(?:J\.|JJ\.|J\.A\.|C\.J\.|JA\b|CJ\b|J\b|Q\.C\.|QC\b))|['’]s\s+(?:counsel|lawyer|evidence|testimony|claim|application|affidavit|wife|husband|family|name|employment|submissions?|argument|position|appeal|grievance|complaint|statement|father|mother|son|daughter|products?|patent|motion|conduct|refugee|credibility|file|letter|solicitors?)\b", re.I)
_JOINED_BEFORE = re.compile(r"(?:[A-ZÀ-Þ][\w'’.&\-]*[ \u00a0]|[&/]\s?|[A-Za-z]-|\b(?:Mc|Mac|St\.|Ste\.|de|la|le|van|von)\s)$")
_JOINED_AFTER = re.compile(r"(?:[ \u00a0](?!(?:The|In|At|This|That|It|He|She|They|We|I|A|An|As|But|And|If|Court|Justice|Lord|J|JA|CJ|SCC|FCA|FC|CA|FCTD|TD|FCT|CAF|CSC|CF|II|I|III|IV|No)\b)\(?[A-ZÀ-Þ][a-zà-ÿ'’\-]+|\s?&|-[A-Za-zÀ-ÿ]|/[A-Z]|\.[a-z])")
_LEAD_IN = re.compile(r"(?:^|[.;:,(\"“\n]\s*|\s)(?:In|See|Also|The|And|But|Under|Following|Applying|Unlike|Both|Dans|Voir|As|While|Although|Since|When|Like|From|To|Per|If|Moreover|However|Finally|Cf\.?|Paragraph|Whether|After|Before|Until|Before|By|Court|SCC|Neither|Nor|Or|Citing|Quoting|Contra|Compare|Considering|Because|Where|With|Arrêt|Affaire|Post|Pre|Decision|Case|Id|Even|That|Thus|Here|One|Each|Another|These|Those|Such|Some|All|Two|Regarding|Concerning|Interpreting|Despite|Notwithstanding|Given|Between|Among|Against|About|Into|Through|Pursuant|Thus|Therefore|Again|Indeed|Accordingly|Discussing|Relying|Distinguishing|Test|Is|Did|Does|For|On|Of|At|L['’]arrêt|L['’]affaire|Selon|SCR|SCC,)\s$")
_IBID = re.compile(r"(?<![\w.])(?:[Ii]bid(?:em)?|IBID|[Ii]dem|Id\.)(?=[\s.,;:)\]])\.?")
_THAT_CASE = re.compile(r"\b(?:the\s+same\s+(?:case|decision)|that\s+(?:case|decision|judgment)|this\s+latter\s+(?:case|decision))\s*,?\s*(?:,\s*supra\s*,?\s*)?(?=(?:\(?at\s+)?(?:paras?\.?|paragraphs?|pp?\.|pages?)\s*\d)", re.I)


@dataclass
class Authority:
    """One case the decision refers to: its printed names, its numbers, and the mentions of it."""

    index: int
    name: str | None = None
    names: list[str] = field(default_factory=list)
    left: str = ""
    right: str = ""
    style: str = ""
    keys: list[str] = field(default_factory=list)
    shown: list[str] = field(default_factory=list)
    numbers: list[Number] = field(default_factory=list)
    years: set[int] = field(default_factory=set)
    courts: set[str] = field(default_factory=set)
    aliases: list[str] = field(default_factory=list)   # the short names the decision itself gives the case: "[Vavilov]"
    first: int = 0
    history_of: int | None = None
    dated: str | None = None        # "2007-03-31", printed beside a court file number: one file can hold several decisions

    @property
    def has_number(self) -> bool:
        return bool(self.numbers)      # "[1990] 2 S.C.R. 000" is a number too: the page was not known yet


@dataclass
class Mention:
    start: int
    end: int
    kind: str                       # case | neutral | case_name | case_short
    authority: int | None
    name: str | None = None
    keys: tuple[str, ...] = ()
    shown: str = ""                 # the numbers printed here
    pins: list[str] = field(default_factory=list)
    alias: str | None = None        # the short name declared here
    fits: tuple[int, ...] = ()      # authorities a short name fits when it fits several
    how: str = ""
    strong: bool = True


@dataclass
class CaseResult:
    mentions: list[Mention]
    authorities: list[Authority]
    skipped: list[tuple[int, int, str]] = field(default_factory=list)   # (start, end, why): looked like a citation and is not one


@dataclass
class _Header:
    title: str
    end: int                        # where the reasons start: everything before it is the front of the decision
    keys: set[str]
    dockets: set[str]
    quiet: list[tuple[int, int]] = field(default_factory=list)   # the list of books and articles, the solicitors' page: names there are not citations


_REASONS_START = re.compile(r"^\s*(?:REASONS\b.*|JUDGMENT\b.*|ORDER\b.*|MOTIFS\b.*|\[1\].*|1\.?\s+[A-Z].*|The (?:judgment|following)\b.*|Cases Cited.*|[A-Z][\w .'’\-]{2,40}\b(?:J|JJ|C\.J|J\.A)\.?\s*[:.—\-].*)$", re.M)


_BOOKS = re.compile(r"^(?:Authors?\s+Cited|Doctrine\s+citée|Doctrine\s+et\s+autres\s+documents\s+cités)\s*$", re.M | re.I)
_AFTER_BOOKS = re.compile(r"^(?:APPEALS?\b|POURVOIS?\b|REFERENCE\b|CROSS|MOTION|The\s+judgment|The\s+reasons|English\s+version|\[?1\]?\s)", re.M | re.I)
_SOLICITORS = re.compile(r"^\s*(?:(?:NAMES\s+OF\s+COUNSEL\s+AND\s+)?(?:SOLICITORS|COUNSEL|LAWYERS)\s+OF\s+RECORD|STYLE\s+OF\s+CAUSE|APPEARANCES|AVOCATS\s+INSCRITS\s+AU\s+DOSSIER)\b", re.M | re.I)


def _quiet_zones(text: str, start: int, court: str | None) -> list[tuple[int, int]]:
    out = []
    for m in _BOOKS.finditer(text):
        stop = _AFTER_BOOKS.search(text, m.end())
        out.append((m.start(), min(stop.start() if stop else m.end() + 6000, m.end() + 60000)))
    if court != "SCC":
        for m in _SOLICITORS.finditer(text, start):
            note = re.compile(r"^\s*\[\d{1,3}\]\s", re.M).search(text, m.end())
            out.append((m.start(), min(m.start() + 3500, note.start() if note else len(text))))
            break
    return out


def read_header(text: str, title: str | None, own_citation: str | None, court: str | None = None) -> _Header:
    head_end = text.find("Decision Content")
    head = text[: head_end if 0 <= head_end < 3000 else 0]
    first = text[: text.find("\n")].strip() if "\n" in text[:400] else ""
    title = title or (first if head else "") or first
    end = len(head)
    m = _REASONS_START.search(text, len(head) + 40, len(head) + 9000)
    if m:
        end = m.start()
    if court == "SCC" or court is None:   # the headnote and counsel's argument cite cases too: only the caption is skipped
        m = re.compile(r"^(?:Present|PRESENT|Coram|CORAM)\b[^\n]*\n|^(?:ON )?APPEALS?\b", re.M).search(text, len(head), len(head) + 6000)
        if m:
            end = min(end, m.end()) if end > len(head) else m.end()
        m = re.compile(r"^(?:Indexed as|Répertorié)\b[^\n]*\n", re.M).search(text, len(head), len(head) + 15000)
        if m:       # newer judgments list every party between the judges and this line
            end = max(end, m.end())
    keys: set[str] = set()
    for value in (own_citation or "", head):
        for num in find_numbers(value + " "):
            if num.kind == "docket":
                continue
            keys.update(num.keys)
    if court in ("FC", "FCA"):   # the caption can be printed twice; the reasons start at paragraph 1
        m = re.compile(r"(?:^|\s)\[1\]\s*\S|^\s*1\.?[ \t\u00a0]+(?!(?:RE|IN|BETWEEN)\b)[A-Z]", re.M).search(text, len(head), len(head) + 14000)
        if m:
            end = m.start()
    dockets = {k for num in find_numbers(text[: min(len(text), max(end, 1500))]) if num.kind == "docket" for k in num.keys}
    # the first lines of the reasons repeat the decision's own title and report number
    line = re.search(re.escape(title[:40]) + r"[^\n]{0,160}", text[len(head) : len(head) + 420]) if title and head else None
    if line:
        for num in find_numbers(line.group(0) + " "):
            if num.kind in ("report", "neutral"):
                keys.update(num.keys)
    return _Header(title, end, keys, dockets, _quiet_zones(text, end, court))


@dataclass
class _Chain:
    numbers: list[Number]
    start: int
    end: int
    tags: list[str] = field(default_factory=list)
    pins: list[str] = field(default_factory=list)
    alias: str | None = None
    name: N.Name | None = None
    history: bool = False
    note: int | None = None
    second: list[N.Name] = field(default_factory=list)      # "(sub nom. R. v. James)"
    front: str | None = None                                # "ITO" of "ITO -- International Terminal Operators Ltd. v. ..."

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(k for n in self.numbers for k in n.keys))


def _is_tag(words: str) -> bool:
    raw = letters(re.sub(r"\d{4}", "", words))
    if raw in _COURT_TAGS or raw in COURTS or raw in FRENCH_COURTS or not raw:
        return True
    if "Cir" in words or "inst" in words or re.search(r"unreported|publié|banc|curiam", words, re.I):
        return True
    # "(Ont. Gen. Div.)", "(Alta. S.C., A.D.)": short dotted words only
    parts = re.findall(r"[A-Za-z'’]+\.?", words)
    return len(parts) > 1 and all(p.endswith(".") and len(p) <= 6 for p in parts) and raw[-1:] in "ABCDJHLT"


def _pin_text(m) -> str:
    return " ".join(m.group("pin").split())


_SUB_NOM = re.compile(r"\s*,?\s*[(\[]\s*sub\.?\s+nom\.?\s*[:,]?\s*(?P<n>[^()\n]{3,120}(?:\([^()\n]{1,90}(?:\([^()\n]*\)[^()\n]*)?\)[^()\n]{0,60}){0,3})[)\]]", re.I)
_SUB_NOM_BEFORE = re.compile(r"\s*[(\[]\s*sub\.?\s+nom\.?\s*[:,]?\s*(?:First\s+)?$", re.I)
_FRONT = re.compile(r"(?<![\w.])(?P<a>[A-Z]{3,6}|(?:[A-Z]\.){3,5})\s?(?:--|—|–|‑‑|(?<=\s)-(?=\s))\s?$")


_JUDGE_NOTE = re.compile(r"\s?\((?P<j>[A-ZÀ-Þ][\w'’\-]+)(?:,?\s+(?:C\.?)?J\.?(?:A\.?)?)?\)(?=\s?\[)")


def _names_in(text: str, start: int, end: int) -> list[N.Name]:
    out = []
    for sep in N.SEP_RE.finditer(text, start, end):
        name = N.full_name_at(text, sep, start, end)
        if name is not None:
            out.append(name)
    return out


def _whole_name(text: str, chain: _Chain, floor: int) -> None:
    """Two more ways a case is printed: under a second name, and with its initials in front."""
    name = chain.name
    sub = _SUB_NOM_BEFORE.search(text[max(0, name.start - 20) : name.start])
    if sub:      # "X v. Y (sub nom. Z v. W), 2013 FCA 75": the case is X v. Y, also printed as Z v. W
        first = N.name_before(text, name.start - len(sub.group(0)), floor)
        if first is not None and first.style == "v":
            chain.second.append(name)
            chain.name = name = first
    front = _FRONT.search(text[max(floor, name.start - 12) : name.start]) if name.style == "v" else None
    if front and letters(front.group("a")) not in COURTS and not party_words(name.left) == frozenset():
        chain.front = front.group("a").replace(".", "")
        start = name.start - len(front.group(0))
        chain.name = N.Name(start, name.end, text[start : name.end], "v", name.left, name.right)


def _read_tail(text: str, end: int, chain: _Chain, stop: int) -> int:
    """What follows a number: court notes, pinpoints and the short name the decision gives the case."""
    last = chain.numbers[-1]
    for _ in range(7):
        if end >= stop:
            break
        m = _TAG_RE.match(text, end, stop)
        if m and _is_tag(m.group("t")) and not re.match(r"\s?[\[(]\s*[\"“]", m.group(0)):
            chain.tags.append(m.group("t").strip())
            end = m.end()
            continue
        m = _SUB_NOM.match(text, end, stop)
        if m:
            chain.second.extend(_names_in(text, m.start("n"), m.end("n")))
            end = m.end()
            continue
        m = PIN_AFTER_RE.match(text, end, stop)
        if m and not (m.group(0).lstrip()[:1] in ".;" and not re.match(r"\s*[.;]\s*(?:at|para|p\.|pp)", m.group(0))):
            if not re.match(r"\s*\((?:[a-z]|\d+)\)|\s+of\s+(?:the\s+)?(?:Act|IRPA|Regul|Charter|Code)", text[m.end() : m.end() + 30]) and not re.match(r"\s*[,;.]\s*(?:see|in|dans)\s", m.group(0), re.I):
                chain.pins.append(_pin_text(m))
                end = m.end()
                continue
        if last.kind == "report" or last.kind == "neutral" or last.kind == "db":
            m = PIN_BARE_RE.match(text, end, stop)
            if m and not (last.kind == "neutral" and last.group == "scope" and not re.match(r"\s*,?\s*\(?(?:at|à)\s+\d", m.group(0))):
                chain.pins.append(("at para. " if last.kind in ("neutral", "canlii") else "at p. ") + " ".join(m.group("pin").split()))
                end = m.end()
                continue
        m = _JUDGE_NOTE.match(text, end, stop)
        if m and chain.alias is None and _ALIAS_RE.match(text, m.end(), stop) and m.group("j") not in (chain.name.text if chain.name else ""):
            end = m.end()       # "2011 FC 1163 (Harrington) [Palomo]"
        m = _ALIAS_RE.match(text, end, stop)
        if m and chain.alias is None:
            words = " ".join((m.group("a") or m.group("b") or m.group("c") or m.group("d") or m.group("e") or "").split()).strip(" ,.;\"“”'‘’")
            plain = m.group("c") is not None
            if _good_alias(words, chain, plain, text, m.end()):
                chain.alias = words
                end = m.end() - (1 if m.group("e") else 0)
                continue
        break
    if chain.alias is None and text[end : end + 1] == ")":      # "(... 2019 SCC 65 at para 10) [Vavilov]"
        m = _ALIAS_RE.match(text, end + 1, min(len(text), end + 90))
        words = " ".join((m.group("a") or m.group("b") or "").split()).strip(" ,.;\"“”'‘’") if m else ""
        if words and _good_alias(words, chain, False, text, m.end()) and party_words(words) & party_words(chain.name.text if chain.name else ""):
            chain.alias = words
            end = m.end()
    return end


_NOT_ALIAS = re.compile(r"^(?:Emphasis|Citations?|References?|Footnotes?|See|The (?:Act|Court|Board|Tribunal|Minister|Commission|Applicant|Respondent)|Per|Leave|Appeal|Application|My|Our|Translation|TRADUCTION|TRANSLATION|EMPHASIS|Quebec|Ontario|Alberta|Canada|Trial|Unreported|Dissent\w*|In |At |No |Not |Vol|Chief|Justice|Judge|Lord|Mr|Ms|Mme|Hon|CQLR|RLRQ|Tab|Exhibit|Book|Schedule|Section|Rule|Affidavit|Applicant|Respondent|Paragraph|Para|Supreme Court|Federal Court|Court|(?:January|February|March|April|May|June|July|August|September|October|November|December)\b)")


def _good_alias(words: str, chain: _Chain, plain: bool, text: str = "", at: int = 0) -> bool:
    if not plain and len(words) > 3 and chain.name is not None and words in ("Alberta", "Ontario", "Quebec", "Québec", "Manitoba", "Saskatchewan") and words in chain.name.text:
        return True   # "2016 SCC 53 [Alberta]"
    if never_alone(words):
        return False
    if len(words) < 2 or len(words) > 70 or _NOT_ALIAS.match(words) or re.search(r"\b\d{4}\b.*\d{3}|\bv\.? .*\d{4}|;", words) or re.search(r"\b(?:J|JJ|JA|CJ|J\.A|C\.J|C\.J\.C|LJ|JJ\.A)\.?$", words):
        return False
    if not plain and chain.name is not None and party_words(words) == frozenset() and re.sub(r"\W", "", words).casefold() in {re.sub(r"\W", "", w).casefold() for w in chain.name.text.split()}:
        return True
    if words.isdigit() or _is_tag(words) and words not in ("CUPE",):
        return False
    if plain:   # "(Vavilov)": no quotation marks or "hereinafter", so it has to be a word of the case name or its initials
        if chain.name is None:
            return False
        have = party_words(chain.name.text)
        new = party_words(words)
        if new and new <= have or words.isupper() and len(words) <= 9:
            return True
        raw = {re.sub(r"\W", "", w).casefold() for w in chain.name.text.split()}
        if new and any(w in raw for w in new):
            return True
        # "(TD Bank)" for Toronto Dominion Bank: kept when the decision goes on to use it
        return bool(at) and len(words) >= 4 and len(words.split()) <= 4 and all(w[:1].isupper() or w in ("of", "and", "de") for w in words.split()) and len(re.findall(rf"(?<!\w){re.escape(words)}(?!\w)", text[at:])) >= 1
    return len(words.split()) <= 9


def _agree(x: Number, n: Number) -> bool:
    """Do two numbers print the same place? A number whose page was not known yet has no key: "[1990] 2 S.C.R. 000"."""
    if not x.keys and not n.keys:
        return (x.report, x.year, x.volume) == (n.report, n.year, n.volume)
    if x.report == n.report and x.page and (x.volume, x.page) == (n.volume, n.page) and (x.year is None or n.year is None):
        return True       # "[1863] 3 B. & S. 826", later "3 B. & S. 826"
    return bool(set(x.keys) & set(n.keys))


def _neutral_conflict(a: list[Number], b: Number) -> bool:
    """A chain cannot hold two decisions: "2008 FC 1, 2009 FCA 3" is two, "2008 SCC 9, [2008] 1 S.C.R. 190" is one."""
    for x in a:
        if x.kind == "neutral" and b.kind == "neutral" and not _agree(x, b):
            return True
        if x.kind == b.kind == "canlii" and x.keys != b.keys:
            return True
        if x.report and x.report == b.report and x.kind == b.kind and not _agree(x, b):
            return True
        if x.report in ("FC", "FCR") and b.report in ("FC", "FCR") and not _agree(x, b) and x.year == b.year:
            return True
        if x.year and b.year and abs(x.year - b.year) > 4:
            return True
        if {"scr", "scope"} >= {x.group, b.group} and x.kind != b.kind and (x.court or "SCC") != (b.court or "SCC"):
            return True
        if x.court and b.report == "SCR" and x.court != "SCC" and b.volume and b.volume > 0:
            return True
        if b.court and x.report == "SCR" and b.court != "SCC":
            return True
    return False


def _chains(text: str, numbers: list[Number]) -> list[_Chain]:
    out: list[_Chain] = []
    n = len(numbers)
    for i, num in enumerate(numbers):
        stop = numbers[i + 1].start if i + 1 < n else len(text)
        prev = out[-1] if out else None
        joined = False
        if prev is not None and num.kind != "docket" and prev.numbers[-1].kind != "docket" or prev is not None and num.start - prev.end < 14:
            gap = text[prev.end : num.start]
            if len(gap) <= 40 and _CHAIN_GAP.fullmatch(gap) and gap.count("\n") <= (1 if not re.search(r"[.;]\s*\n", gap) else 0) and not _neutral_conflict(prev.numbers, num) and prev.alias is None:
                loose = re.search(r"[;.]|\band\b|\bet\b|\bor\b", gap)
                if not loose or prev.numbers[-1].report != num.report and (not num.year or not prev.numbers[-1].year or abs(num.year - prev.numbers[-1].year) <= 1) and not (re.search(r"\band\b|\bet\b|\bor\b", gap) and num.kind == "neutral"):
                    joined = True
        if joined:
            prev.numbers.append(num)
            prev.end = _read_tail(text, num.end, prev, stop)
        else:
            chain = _Chain([num], num.start, num.end)
            chain.name = N.name_before(text, num.start, prev.end if prev is not None else 0)
            if chain.name is not None:
                _whole_name(text, chain, prev.end if prev is not None else 0)
            if chain.name is not None and chain.name.style == "short" and _generic_name(chain.name.text):
                chain.name = None
            chain.end = _read_tail(text, num.end, chain, stop)
            out.append(chain)
    return out


def _tag_courts(chain: _Chain) -> set[str]:
    out: set[str] = set()
    for n in chain.numbers:
        if n.court:
            out.add("FC" if n.court == "FCT" else n.court)
        if n.report == "SCR":
            out.add("SCC")
        if n.report in ("SCJ", "ACS"):
            out.add("SCC")
    federal = any(n.report in ("FC", "FCR", "FTR", "NR", "FCJ", "ACF", "FCTD") for n in chain.numbers) or not any(n.group in ("prov", "uk", "us") for n in chain.numbers)
    for t in chain.tags:
        raw = letters(re.sub(r"\d{4}", "", t))
        if raw in ("SCC", "CSC"):
            out.add("SCC")
        elif raw in ("FCA", "CAF", "FEDCA", "CFCA", "FCAD") or raw in ("CA", "AD") and federal and any(n.report in ("FC", "FCR", "FCJ", "ACF", "NR") for n in chain.numbers):
            out.add("FCA")
        elif raw in ("FCTD", "FEDTD") or raw in ("TD", "FCT", "FC", "CF") and federal or "inst" in t:
            out.add("FC")
        elif raw in ("ONCA", "ONTCA", "BCCA", "ABCA", "ALTACA", "SASKCA", "SKCA", "MANCA", "MBCA", "QUECA", "QCCA", "NSCA", "NBCA", "HL", "PC", "ONTHC", "ONTGENDIV", "BCSC", "ABQB", "QB", "HCJ", "TCC", "UKHL", "UKPC", "ENGCA", "CMAC"):
            out.add(raw)
        elif raw in ("IRB", "CAIRB", "CISR", "CACISR", "RPD", "RAD", "IAD"):
            out.add("IRB")
    return out


class _Book:
    """The authorities read so far, found by number or by name."""

    def __init__(self) -> None:
        self.items: list[Authority] = []
        self.by_key: dict[str, int] = {}

    def new(self, pos: int) -> Authority:
        a = Authority(len(self.items), first=pos)
        self.items.append(a)
        return a

    def add_numbers(self, a: Authority, chain: _Chain) -> None:
        for n in chain.numbers:
            if not any(_agree(x, n) for x in a.numbers):
                a.numbers.append(n)
                a.shown.append(n.text)
                if n.year:
                    a.years.add(n.year)
            for k in n.keys:
                if k not in a.keys:
                    a.keys.append(k)
                self.by_key.setdefault(k, a.index)
        a.courts |= _tag_courts(chain)

    def add_name(self, a: Authority, name: N.Name | None) -> None:
        if name is None:
            return
        words = " ".join(name.text.split())
        if words not in a.names:
            a.names.append(words)
        better = a.name is None or a.style == "short" and name.style != "short"
        if better:
            a.name, a.left, a.right, a.style = words, name.left, name.right, name.style

    def find_by_number(self, chain: _Chain) -> Authority | None:
        hits = [self.by_key[k] for n in chain.numbers for k in n.keys if k in self.by_key]
        return self.items[hits[0]] if hits else None

    def find_by_name(self, name: N.Name, chain: _Chain | None = None) -> list[Authority]:
        return [a for a in self.items if any(same_parties(name, x, a) for x in (a,))] if name else []


_MONTHS = {m: i for i, names in enumerate((("january", "janvier"), ("february", "février"), ("march", "mars"), ("april", "avril"), ("may", "mai"), ("june", "juin"), ("july", "juillet"),
           ("august", "août"), ("september", "septembre"), ("october", "octobre"), ("november", "novembre"), ("december", "décembre")), 1) for m in names}
_DATE = re.compile(r"\b(?:(?P<m>[A-Z][a-z]{2,8})\.?\s+(?P<d>\d{1,2}),?\s+(?P<y>(?:19|20)\d\d)|(?P<d2>\d{1,2})(?:er|st|nd|rd|th)?\s+(?P<m2>[A-Za-zéû]{3,9})\.?,?\s+(?P<y2>(?:19|20)\d\d))\b")


def _date_beside(text: str, floor: int, start: int, chain: _Chain) -> str | None:
    """The date of the order in "an order made on March 31, 2007, in Jenner v. The Queen, docket A-601-06", or right after the file number."""
    def first(found) -> str | None:
        for m in found:
            month = _MONTHS.get((m.group("m") or m.group("m2")).lower())
            if month and 1 <= int(m.group("d") or m.group("d2")) <= 31:
                return f"{m.group('y') or m.group('y2')}-{month:02d}-{int(m.group('d') or m.group('d2')):02d}"
        return None

    before = re.split(r";|\.\s+[A-Z]|\n", text[max(floor, start - 90) : start])[-1]
    after = re.split(r";|\.\s+[A-Z]|\n", text[chain.end : chain.end + 50])[0]
    inside = text[start : chain.end]
    return first(_DATE.finditer(inside)) or first(_DATE.finditer(after)) or first(reversed(list(_DATE.finditer(before))))


def _names_another(name: N.Name, a: Authority, book: _Book) -> bool:
    words = " ".join(name.text.split())
    return any(b is not a and b.style == "v" and b.has_number and dict(party_aliases(b)).get(words) in ("strong", "declared") for b in book.items)


def _compatible(a: Authority, chain: _Chain) -> bool:
    """Could these numbers be other numbers of the same decision?"""
    if not a.numbers:
        return True
    courts = _tag_courts(chain)
    if courts and a.courts and not courts & a.courts:
        return False
    if any(_agree(x, n) and x.keys and n.keys for n in chain.numbers for x in a.numbers):
        return True
    for n in chain.numbers:
        if _neutral_conflict(a.numbers, n):
            return False
        for x in a.numbers:
            if x.year and n.year and abs(x.year - n.year) > 1:
                return False
            if x.report == n.report and x.kind == n.kind == "report" and not _agree(x, n):
                return False      # a decision has one number in each series of reports
    return any(n.year for n in chain.numbers) and bool(a.years) or not a.years


def read_cases(text: str, court: str | None = None, title: str | None = None, own_citation: str | None = None) -> CaseResult:
    header = read_header(text, title, own_citation, court)
    own = title_parties(header.title)
    skipped: list[tuple[int, int, str]] = []
    numbers = []
    for n in find_numbers(text):
        if n.kind == "journal":
            skipped.append((n.start, n.end, "journal"))
        elif header.keys & set(n.keys) and n.kind != "docket":
            skipped.append((n.start, n.end, "own_number"))
        elif n.kind == "docket" and (header.dockets & set(n.keys) or n.start < header.end):
            skipped.append((n.start, n.end, "own_docket"))
        else:
            numbers.append(n)
    notes = read_notes(text, header.end)
    chains = _chains(text, numbers)

    # names right before the numbers
    kept: list[_Chain] = []
    below = _APPEAL_LINE.search(text)       # "APPEAL from a judgment of ...": the first number there is no later step of the case cited before it
    floor = 0
    for chain in chains:
        name = chain.name
        first = chain.numbers[0]
        if name is not None and notes and notes.is_note_start(chain.start) and name.start < notes.notes[notes.note_at(chain.start)].start:
            name = None     # the last words of the reasons, not part of the first note
        if name is None and notes and notes.is_note_start(chain.start):
            chain.note = notes.note_at(chain.start)
        if all(n.kind == "docket" for n in chain.numbers) and (name is None or name.style == "short" and (len(name.text) < 4 or re.match(r"[A-Z]{1,4}-\d", name.text) or not text[name.end : chain.start].strip(" \u00a0") == "" and text[name.end : chain.start].strip(" \u00a0") != "," or re.search(r"\b(?:Docket|File|No|Nos|Court|Order|Appeal|Action|Matter|Matters|Files|Dockets|Application|Case|Cases|Proceeding)\b", name.text)) or name.start < header.end):
            floor = max(floor, chain.start)
            continue
        if all(n.weak for n in chain.numbers) and (name is None or name.style == "short") and chain.note is None:
            skipped.append((chain.start, chain.end, "unknown_report"))
            continue
        if name is None and first.kind == "report" and re.search(r"\b(?:s|ss|c|ch|art|r|Reg|Order|Bill|Form|Rule|Rules|para|No)\.?\s*$", text[max(0, chain.start - 8) : chain.start]):
            continue
        if name is None or name.style != "v" or "”" in text[name.end - 1 : chain.start]:
            title_at = _article_title(text, chain.start) if first.kind == "report" and first.group not in ("fed", "scr") else None
            if title_at is not None:
                skipped.append((title_at, chain.end, "article"))
                floor = max(floor, chain.start)
                continue
        if any(a <= chain.start < b for a, b in header.quiet) and (first.kind in ("report", "docket") or name is None):
            skipped.append((chain.start, chain.end, "book_list"))
            continue
        if name is not None and name.end <= header.end and own and name.style == "v" and own_party_names(name, own) and first.kind == "report" and first.group in ("fed", "scr"):
            header.keys.update(chain.keys)
            skipped.append((name.start, chain.end, "own_number"))
            continue
        between = text[max(floor, chain.start - 230) : chain.start]
        chain.history = bool(_HISTORY.search(between)) and floor > 0 and name is None and not (below and below.start() <= chain.start < below.end() and floor < below.start())
        chain.name = name
        kept.append(chain)
        floor = chain.end
    chains = kept

    book = _Book()
    mentions: list[Mention] = []
    spans: list[tuple[int, int]] = []

    def take(start: int, end: int) -> None:
        bisect.insort(spans, (start, end))

    def taken(start: int, end: int) -> bool:
        i = bisect.bisect_left(spans, (start, end))
        return i < len(spans) and spans[i][0] < end or bool(i) and spans[i - 1][1] > start

    for s, e, _why in skipped:
        take(s, e)
    for chain in chains:
        take(chain.name.start if chain.name else chain.start, chain.end)

    # names printed without a number
    loose = [n for n in N.free_names(text, taken) if not _own_or_header(n, own, header, text)]
    loose = [n for n in loose if not _generic_name(n.left if n.style != "v" else n.text) and not (n.style == "re" and _LAW_WORDS.search(n.text) and "eference" not in n.text)]

    # older decisions: the name is in the text, the number is in the note
    noted: dict[int, N.Name] = {}
    if notes:
        by_note: dict[int, list[_Chain]] = {}
        for chain in chains:
            if chain.note is not None:
                by_note.setdefault(chain.note, []).append(chain)
        for name in loose:
            idx = notes.note_for(name.end)
            if idx is not None and idx in by_note and idx not in noted:
                noted[idx] = name

    events: list[tuple[int, str, object]] = [(c.name.start if c.name else c.start, "chain", c) for c in chains] + [(n.start, "name", n) for n in loose]
    events.sort(key=lambda e: e[0])
    last_chain: tuple[_Chain, Authority] | None = None
    fronts: dict[int, set[str]] = {}
    pending_names: list[tuple[Mention, N.Name]] = []
    for pos, what, item in events:
        if what == "chain":
            chain = item
            a = book.find_by_number(chain)
            name = chain.name
            if name is None and chain.note in noted and by_note[chain.note][0] is chain:
                name = noted[chain.note]
            if a is None and name is not None and name.style != "short":
                same = [x for x in book.find_by_name(name) if _compatible(x, chain)]
                a = same[-1] if len(same) >= 1 and (same[-1].numbers or len(same) == 1) else None
            if a is not None and a.name is None and name is not None and name is chain.name and name.style == "short" and _names_another(name, a, book):
                spans.remove((name.start, chain.end))       # "in this Court's judgment in Fraser: (2009), 96 O.R. (3d) 20": Fraser is another case
                take(chain.start, chain.end)
                name = chain.name = None
            made = a is None
            if made:
                a = book.new(pos)
                if chain.history and last_chain is not None:
                    a.history_of = last_chain[1].index
                    base = last_chain[1]
                    a.name, a.left, a.right, a.style = base.name, base.left, base.right, base.style
            book.add_numbers(a, chain)
            book.add_name(a, name)
            if a.dated is None and all(n.kind == "docket" for n in a.numbers):
                a.dated = _date_beside(text, last_chain[0].end if last_chain else 0, chain.name.start if chain.name else chain.start, chain)
            for other in chain.second:
                book.add_name(a, other)
            if chain.front:
                fronts.setdefault(a.index, set()).add(chain.front)
            if chain.alias and chain.alias not in a.aliases:
                a.aliases.append(chain.alias)
            start = chain.name.start if chain.name else chain.start
            mentions.append(Mention(start, chain.end, "case" if chain.name else "neutral", a.index, " ".join(chain.name.text.split()) if chain.name else a.name, chain.keys, ", ".join(n.text for n in chain.numbers), chain.pins, chain.alias, how="history" if a.history_of is not None and made else "footnote" if chain.name is None and name is not None else "number"))
            last_chain = (chain, a)
        else:
            m = Mention(item.start, item.end, "case_name", None, " ".join(item.text.split()), how="name")
            tail = _short_tail(text, item.end, spans)
            m.end, m.pins, _s, _n = tail
            alias = _ALIAS_RE.match(text, m.end, min(len(text), m.end + 90))
            if alias:
                words = " ".join((alias.group("a") or alias.group("b") or alias.group("c") or alias.group("d") or alias.group("e") or "").split()).strip(" ,.;\"“”'‘’")
                fake = _Chain([], 0, 0, name=item)
                if words and _good_alias(words, fake, alias.group("c") is not None):
                    m.alias = words
                    m.end = alias.end() - (1 if alias.group("e") else 0)
            mentions.append(m)
            take(m.start, m.end)
            pending_names.append((m, item))

    # bare names: an authority already read, or an authority the decision never gives a number for
    noted_ids = {id(n): idx for idx, n in noted.items()}
    for m, name in pending_names:
        if id(name) in noted_ids:
            chain = by_note[noted_ids[id(name)]][0]
            a = book.find_by_number(chain)
            if a is not None:
                m.authority, m.keys, m.how = a.index, chain.keys, "footnote"
                continue
        same = book.find_by_name(name) or [x for x in book.items if x.numbers and shorter_name(name, x)]
        if len({x.index for x in same}) == 1:
            m.authority = same[0].index
        elif len(same) > 1:
            numbered = [x for x in same if x.has_number] or same
            if len(numbered) == 1:
                m.authority = numbered[0].index
            else:
                m.fits = tuple(x.index for x in numbered)
        else:
            a = book.new(m.start)
            book.add_name(a, name)
            m.authority = a.index
        if m.alias:
            a = book.items[m.authority] if m.authority is not None else None
            if a is not None and m.alias not in a.aliases:
                a.aliases.append(m.alias)

    if notes:
        _nicknames(text, header, notes, by_note, book)
    _below(text, header, book, mentions, taken, take)
    for i, words in fronts.items():      # "ITO -- International Terminal ...": "ITO" is this case, unless another case here has those initials too
        for w in sorted(words):
            if not any(b.index != i and (w.casefold() in party_words(b.left or "") or w in b.aliases) for b in book.items) and w not in book.items[i].aliases:
                book.items[i].aliases.append(w)
    _short_names(text, header, own, book, mentions, spans, taken, take, notes, court)
    _unanchored(text, header, own, book, mentions, taken, take)
    _back_references(text, header, book, mentions, taken, take, notes)
    mentions.sort(key=lambda m: (m.start, m.end))
    return CaseResult(mentions, book.items, skipped)


_GENERIC_NAME = re.compile(r"^(?:The |Le |La )?(?:Act|Court|Board|Minister|Charter|Convention|Canada|Crown|Queen|Parliament|Supreme Court|Federal Court|Court of Appeal|Tribunal|Commission|Applicant|Respondent|Respondents|Applicants|Decision|Regulations?|Rules?|Code|Citation|Case Report|Date|Report|Judgment|Order|Appeal)$", re.I)


def _generic_name(words: str) -> bool:
    return bool(_GENERIC_NAME.match(words.strip(" ,."))) or not party_words(words) and not re.search(r"\b(?:v|c)\.?\s", words)


def _article_title(text: str, pos: int) -> int | None:
    """"“McDonnell and the Methodology of Sentencing” (1997), 6 C.R. (5th) 277": an article printed in a law report."""
    before = text[max(0, pos - 320) : pos].rstrip(" \u00a0,([")
    if not before.endswith(("”", '"', "»")):
        return None
    opening = max(before.rfind("“"), before[:-1].rfind('"'), before.rfind("«"))
    if opening < 0:
        return None
    start = max(0, pos - 320) + opening
    inner = before[opening + 1 : -1].strip(" ,.")
    long = [w for w in re.findall(r"[^\W\d_][\w'’\-]{3,}", inner)]
    if len(long) > 2 and sum(w[:1].isupper() for w in long) * 2 < len(long):
        return None         # words quoted from the case, then its number: "... lived there” (2014 ONSC 2033, at para. 17)"
    if re.search(r"[:?]|\s[—–]\s", inner) or re.match(r"[^\n]{0,40}\bL\.?\s?J\.?\s\d", text[pos : pos + 50]):
        return start        # "Non-Existing Payee — Boma v. CIBC" (1997), 28 Can. Bus. L.J. 177
    return start if len(inner.split()) > 3 and not re.fullmatch(r"[^“”]{0,90}\s(?:v|c)\.?\s[^“”]{0,90}", inner) else None


def _own_or_header(name: N.Name, own, header: _Header, text: str) -> bool:
    """The decision's own title, its caption ("BETWEEN: A v. B") or a running head."""
    if name.end <= header.end or any(a <= name.start < b for a, b in header.quiet):
        return True
    if name.style == "v" and own and own_party_names(name, own):
        return True
    return False


def _short_tail(text: str, end: int, spans) -> tuple[int, list[str], bool, int | None]:
    """After a short name: "supra", "note 12", pinpoints. Returns (end, pinpoints, had_supra, note number)."""
    i = bisect.bisect_left(spans, (end, 0))
    stop = min(len(text), end + 220, spans[i][0] if i < len(spans) else len(text))
    pins: list[str] = []
    supra, note = False, None
    for _ in range(5):
        m = _SUPRA_AFTER.match(text, end, stop)
        if m and not supra and not (m.group("s").lower() in ("note", "above", "infra") and not re.match(r"[\s,(\[]*(?:above|note\s*\d|infra)", text[end:stop], re.I)) and not (m.group("s").lower() == "above" and re.match(r"\s+(?:the|all|and beyond)\b", text[m.end() : m.end() + 14])):
            supra = True
            note = int(m.group("note")) if m.group("note") else None
            end = m.end()
            if m.group("close") is None and text[end - 1 : end] in " ,":
                while text[end - 1] in " ,":
                    end -= 1
            continue
        m = re.compile(r"\s?\(\s*(?:SCC|FCA|FC|FCTD|CA|TD|F\.?C\.?A\.?|F\.?C\.?|F\.?C\.?T\.?D\.?|C\.?A\.?|T\.?D\.?|S\.?C\.?C\.?|CAF|CSC|CF)\s*\)").match(text, end, stop)
        if m:
            end = m.end()
            continue
        m = PIN_AFTER_RE.match(text, end, stop)
        if m and not (m.group(0).lstrip()[:1] in ".;" and not re.match(r"\s*[.;]\s*(?:at)\b", m.group(0))) and not re.match(r"\s*[,;.]\s*(?:see|in|dans)\s", m.group(0), re.I) and not re.match(r"\s*\((?:[a-z]|\d+)\)|\s+of\s+(?:the\s+)?(?:Act|IRPA|Regul|Charter|Code)", text[m.end() : m.end() + 30]):
            pins.append(_pin_text(m))
            end = m.end()
            continue
        m = PIN_BARE_RE.match(text, end, stop)
        if m and not re.match(r"\s*(?:%|years|days|months|a\.m|p\.m|hours|o'clock)", text[m.end() : m.end() + 10]) and re.match(r"\s*,?\s*\(?(?:at|à)\s+\d{1,4}", m.group(0)):
            pins.append("at p. " + " ".join(m.group("pin").split()))
            end = m.end()
            continue
        break
    return end, pins, supra, note


_HINT_AFTER = re.compile(r"\s*[,(]?\s*(?:\(?(?P<court>SCC|S\.C\.C\.|FCA|F\.C\.A\.|FC|F\.C\.|FCTD|FCT|F\.C\.T\.D\.|CAF|CF|CSC|CA|C\.A\.|TD|T\.D\.|Trial|Appeal|HL|H\.L\.|QB|ONCA|BCCA)\)?|\(?(?P<year>(?:19|20)\d\d)\)?(?!\s*(?:FC|SCC|FCA|CanLII))|(?:\#|No\.?\s)?(?P<ord>[123]|I{1,3}|IV)\b(?!\s*(?:S\.?C\.?R|F\.?C|[A-Z]\.)))")
_COURT_HINT = {"SCC": "SCC", "CSC": "SCC", "FCA": "FCA", "CAF": "FCA", "CA": "FCA", "APPEAL": "FCA", "FC": "FC", "FCTD": "FC", "FCT": "FC", "CF": "FC", "TD": "FC", "TRIAL": "FC"}


def _short_names(text, header, own, book: _Book, mentions, spans, taken, take, notes, court) -> None:
    table: dict[str, dict[int, str]] = {}
    for a in book.items:
        for words, strength in party_aliases(a):
            slot = table.setdefault(words, {})
            if slot.get(a.index) != "declared":
                slot[a.index] = strength
    if not table:
        return
    persons = FirstWords(text, table)
    own_words = {w for party in own for w in party.words}
    own_full = {p.full for p in own}
    parts = sorted(table, key=len, reverse=True)
    rx = re.compile(r"(?<![\w’'\-])(?:" + "|".join(re.escape(p).replace(r"\ ", r"\s+").replace("'", "['’]").replace("’", "['’]") for p in parts) + r")(?![\w])")
    norm = {" ".join(p.replace("’", "'").split()): p for p in parts}
    starts = sorted((m.start, m.authority) for m in mentions if m.authority is not None)
    seen: list[_Seen] = []
    as_case: dict[str, int] = {}     # how often this decision clearly uses the word as a case
    as_person: dict[str, int] = {}   # ... and as a person or a party
    count: dict[str, int] = {}       # ... at all, outside a person's name
    as_pinned: dict[str, int] = {}   # ... with "supra" or a paragraph
    untitled: dict[str, int] = {}    # ... as a person without "Mr.", "Justice" or another title
    for m in rx.finditer(text, header.end):
        s, e = m.start(), m.end()
        if taken(s, e) or any(a <= s < b for a, b in header.quiet):
            continue
        words = norm.get(" ".join(m.group(0).replace("’", "'").split()))
        if words is None:
            continue
        options = table[words]
        before, after = text[max(0, s - 60) : s], text[e : e + 60]
        end, pins, supra, note = _short_tail(text, e, spans)
        if not supra and (words in _A_BODY or words in _MONTH_NAMES and _DAY_AFTER.match(after) or _LAW_OF.search(before)):
            continue        # "the Tribunal finds", "On May 14, 2013", "Gillese, The Law of Trusts"
        front = None if pins else PIN_BEFORE_RE.search(text[max(0, s - 90) : s])
        if front:
            pins = [" ".join(front.group("pin").split())]
        x = _Seen(s, e, end, words, pins, supra, note, before, after)
        x.declared = [i for i, v in options.items() if v == "declared"]
        x.weak = not x.declared and all(v == "weak" for v in options.values())
        x.pinned = bool(pins) or supra
        x.case_word = bool(_CASE_AFTER.match(after))
        x.plain_case_word = bool(_PLAIN_CASE_AFTER.match(after))
        x.strong_before = bool(_STRONG_BEFORE.search(before))
        x.held_in = bool(_HELD_IN.search(before)) or bool(_IN_COMMA.search(before)) and after.startswith(",") or bool(_IS_THE_CASE.match(after))
        x.verb = bool(_CASE_VERB.match(after))
        if _BOOK_AFTER.match(after) and not supra:
            continue        # "Baudouin, Deslauriers and Moore, vol. 1, at No. 1-192"
        joined_before = bool(_JOINED_BEFORE.search(before)) and not _LEAD_IN.search(before)
        joined_after = bool(_JOINED_AFTER.match(after)) and not x.case_word and not x.pinned
        x.slash = before.endswith("/") or after.startswith("/")
        if (joined_after or joined_before and not (x.pinned and supra)) and not (x.slash and not (joined_before and not before.endswith("/"))):
            continue
        x.person = bool(_PERSON_BEFORE.search(before)) and not _IN_COMMA.search(before) and not re.search(r"(?:^|\s)(?:Mc|v)\.?\s*$", before) and not supra or bool(_PERSON_AFTER.match(after)) and not x.pinned
        if x.person:
            as_person[words] = as_person.get(words, 0) + 1
            if not _TITLED.search(before):
                untitled[words] = untitled.get(words, 0) + 1
            continue
        if x.pinned:
            as_pinned[words] = as_pinned.get(words, 0) + 1
        if x.pinned or x.plain_case_word or x.held_in:
            as_case[words] = as_case.get(words, 0) + 1
        count[words] = count.get(words, 0) + 1
        seen.append(x)
    found: list[Mention] = []
    unsure: list[tuple[_Seen, dict[int, str]]] = []

    def accept(x: _Seen, options: dict[int, str], strong: bool) -> None:
        before = text[max(0, x.start - 170) : x.start]
        choice, fits, how = _choose(x.words, options, x.declared, x.start, x.after, x.note, book, starts, notes, x.pins)
        if choice is None and how == "several":
            named = _court_in_words(before, text[x.tail : x.tail + 90], court)
            hit = [i for i in fits if named in book.items[i].courts] if named else []
            if len(hit) == 1 and all(book.items[i].courts for i in fits):
                choice, fits, how = hit[0], (), "court_in_words"
        found.append(Mention(x.start, x.tail, "case_short", choice, x.words, pins=x.pins, fits=fits, how=how, strong=strong))

    def well_known(x: _Seen) -> bool:
        """"Oakes", "Khosa": the courts themselves use the word for this very case."""
        key, decisions = known_short_names().get(x.words, ("", 0))
        return decisions >= 20 and any(key in book.items[i].keys for i in table[x.words])

    def only_a_case(words: str) -> bool:
        """"In Smith, Teitelbaum J. ...": no Mr. Smith in this decision, and "smith" is no word of it either."""
        return words in SURNAMES_TOO and words not in persons.titles and not as_person.get(words) and as_case.get(words, 0) >= 1 and not re.search(rf"(?<![\w’'\-]){words.lower()}(?![\w’'\-])", text)

    def nobody_here(words: str) -> bool:
        """"R. v. Dunn" is cited and no Dunn takes part in this decision: every "Dunn" is the case, whatever the words around it."""
        return not as_person.get(words) and words not in persons.titles and not persons.is_common(words) and all(lone_surname(words, book.items[i]) for i in table[words])

    for x in seen:
        options = table[x.words]
        surname = nobody_here(x.words)
        proven = as_case.get(x.words, 0) >= 2 and as_case[x.words] > as_person.get(x.words, 0) or as_case.get(x.words, 0) >= 5
        if not proven and as_case.get(x.words) and as_person.get(x.words) and not untitled.get(x.words):
            proven = True       # the decision writes "Mr. Oickle" for the man, so a bare "Oickle" is the case
        # A company, a person or a place this decision talks about far more often than it cites the case ("Apotex", "PSAC", "New Brunswick").
        # Checked on 49 names used 20 times or more: a case is cited as one ("in Pemsel", "Pemsel, supra") at least once in eight times.
        n, cited = count[x.words], as_case.get(x.words, 0)
        if not surname and ((n >= 8 and cited * 8 < n) if not x.declared else (n >= 20 and not cited and as_person.get(x.words, 0) * 10 > n)):
            if not (x.pinned or x.plain_case_word or x.held_in):
                continue
            proven = False
        evidence = x.pinned or x.case_word or x.strong_before or x.held_in
        has_words = party_words(x.words)
        if x.words in own_full or has_words and has_words <= own_words:   # a party of this very decision
            if not (x.supra or x.pins or (x.declared or as_pinned.get(x.words)) and (x.held_in or x.plain_case_word)):
                continue
        if not proven and (surname or only_a_case(x.words)):
            proven = True
        doubtful = not x.declared and (persons.is_person(x.words) or persons.is_common(x.words))
        if x.weak and not (x.pinned or x.plain_case_word or proven):
            continue
        if x.slash and not (proven or evidence):
            continue
        if not x.pinned:
            if doubtful and not proven and not (x.held_in or x.plain_case_word):
                continue
            if x.declared and not proven and persons.is_common(x.words) and not evidence and not x.verb and not _CASE_BEFORE.search(x.before):
                continue
            if not evidence and not x.declared and not proven and not (_CASE_BEFORE.search(x.before) or x.verb):
                continue
            if proven and not evidence and not x.declared and re.search(r"(?:^|[.!?]\s|\n)$", x.before) and persons.is_common(x.words) and not x.verb and not _CASE_AFTER_SUBJECT.match(x.after):
                continue
        if not evidence and not x.declared and not proven and not x.verb and _BARE_BEFORE.search(x.before) and not _RELIED_ON.search(x.before) and not _SAYS.match(x.after) and not (well_known(x) and x.words not in as_person):
            unsure.append((x, options))
            continue
        accept(x, options, evidence or bool(x.declared) or proven)
    # "of Apotex" says nothing; "Ernewein and Nicholson", next to a case, does
    known = {e for _, e in spans} | {f.end for f in found}, {s for s, _ in spans} | {f.start for f in found}
    for run in (unsure, unsure[::-1]):
        for x, options in run:
            left, right = _LISTED_BEFORE.search(x.before), _LISTED_AFTER.match(text, x.end)
            if x.start in known[1] or not (left and x.start - len(left.group(0)) in known[0] or right and right.end() in known[1]):
                continue
            accept(x, options, False)
            known[0].add(x.end)
            known[1].add(x.start)
    for f in found:
        take(f.start, f.end)
    mentions.extend(found)


_BARE_BEFORE = re.compile(r"(?:\b(?:of|to|by|with|that|than|and|or|where|when|then|if|but|because|while|whether|both|on|as|before|after)|[Tt]he)\s*[\"“«(]?$")
_RELIED_ON = re.compile(r"\b(?:cases\s+such\s+as|those\s+in|(?:is|was|be)\s+made\s+to|points?\s+to|(?:interpretation|application|extension|reading|discussion|effect|facts)\s+of|as\s+early\s+as|as\s+recently\s+as|consistent\s+with|inconsistent\s+with|in\s+accordance\s+with|light\s+of|rel(?:y|ies|ied|ying|iance)\s+(?:up)?on|refer(?:s|red|ring)?\s+to|analogous\s+to|similar\s+to|comparable\s+to|contrary\s+to|line\s+with|result\s+of|basis\s+of|since\s+the\s+release\s+of|bound\s+by|guided\s+by|governed\s+by|overruled\s+by|departed?\s+from)\s*[\"“«(]?$", re.I)
_SAYS = re.compile(
    r"\.?\s*,?\s*(?:['’]s?\s+|\.\s+)?(?:\[\d+\]\s*)?(?i:case|cases|decision|judgment)\b"
    r"|,?\s+(?:(?:also|actually|further|clearly|merely|simply|only)\s+)?(?:indicates?|informs?|suggests?|illustrates?|demonstrates?|deals?\s+with|dealt|turned\s+on|provides?\s+that|shows?\s+that|(?:do|does|did)\s+not\s+(?:help|assist|apply|stand|turn|support|deal|involve|concern)|"
    r"(?:are|were)\s+(?:distinguishable|binding|cases|decisions|not\s+(?:applicable|helpful))|did\s+say\s+that|predates?|post-?dates?|holds?\s+that|sets?\s+out|makes?\s+(?:it\s+)?clear)\b")
_LISTED_BEFORE = re.compile(r"(?:,|,?\s+(?:and|or|et|ou|as\s+well\s+as)|\s*/)\s?$")
_LISTED_AFTER = re.compile(r"(?:,\s+(?:(?:and|or|et|ou)\s+)?|\s+(?:and|or|et|ou|as\s+well\s+as)\s+)")


@dataclass
class _Seen:
    """One place where a short name stands, and what the words around it say."""

    start: int
    end: int
    tail: int
    words: str
    pins: list[str]
    supra: bool
    note: int | None
    before: str
    after: str
    declared: list[int] = field(default_factory=list)
    weak: bool = False
    pinned: bool = False
    case_word: bool = False
    plain_case_word: bool = False
    strong_before: bool = False
    held_in: bool = False
    verb: bool = False
    slash: bool = False
    person: bool = False


# Words a decision defines for a body, a group or a step in the file; used alone they are never the name of a case.
_A_BODY = frozenset("Board Tribunal Commission Commissioner Commissioners President Class Members Action Hearing Discipline Injunction Affidavit Constitution Provincial Schools Agency Committee Council Department Minister Union Association Corporation Company Employer Applicants Respondents Case".split())
_MONTH_NAMES = frozenset(("March", "April", "May", "June", "August"))
_DAY_AFTER = re.compile(r"\s+\d{1,2}(?:\b|,)|\s+(?:19|20)\d\d\b|,\s+(?:19|20)\d\d\b")
_LAW_OF = re.compile(r"\b(?:Laws?|Droit)\s+(?:of|on|des?)\s+(?:the\s+)?$")
_BOOK_AFTER = re.compile(r"\s*,?\s*(?:vol\.|\d{1,2}(?:st|nd|rd|th)\s+ed\b|op\.\s*cit)", re.I)
_PLAIN_CASE_AFTER = re.compile(r"\s+(?:[\w-]+\s)?(?:case|decision|judgment|judgement|tests?|framework|factors?|analysis|principles?|trilogy|ruling|criteria|standard|approach|exception|presumption|requirements?|rule|warnings?|line\s+of\s+(?:cases|authority)|inquiry|doctrine|regime)\b")
_HELD_IN = re.compile(r"\b(?:held|stated|decided|contemplated|decision|decisions|judgment|judgments|reasons|noted|observed|explained|discussed|articulated|established|enunciated|set\s+out|laid\s+down|described|outlined|developed|affirmed|confirmed|cited|applied|followed|adopted|recogni[sz]ed|concluded|found|said|wrote|summari[sz]ed|identified|formulated|majority|dissent|Court|J\.|C\.J\.|JJ\.|J\.A\.|principles?|test|approach|reasoning|framework|language|facts|issue|situation|case|cases|law|as|arrêts?|affaires?|jugement|décision)\s+(?:by\s+[\w.’' ]{3,40}\s)?(?:in|of|from|dans)\s+(?:the\s+)?[\"“«(]?$", re.I)
_IN_COMMA = re.compile(r"(?:^|[.;:]\s+|\n\s*|\]\s+)(?:In|Dans)\s$")
_IS_THE_CASE = re.compile(r"\s+(?:itself\b|(?:was|is)\s+(?:a|the)\s+case\b)")
_TITLED = re.compile(r"\b(?:Mr|Ms|Mrs|Mx|Dr|Mme|Mlle|Messrs|Miss|Madame|Monsieur|Prof|Professor|Justice|Justices|Judge|Lord|Lady|Officer|Constable|Cst|Sgt|Sergeant|Inspector)\.?\s*(?:[A-Z][\w'’\-]+\s+){0,2}$")
_CASE_AFTER_SUBJECT = re.compile(r"\s+(?:is|was|does|did|has|had|can|cannot|also|makes?|says?|states?|sets?|holds?|held|dealt|deals|concern(?:s|ed)|involv(?:es|ed)|and|itself|at)\b")
# "Dunsmuir, at para. 48" in a decision that never cites Dunsmuir in full
_NO_ANCHOR = re.compile(r"(?<![\w’'\-.])(?P<n>[A-ZÀ-Þ][\w’'\-]{2,}(?:\s+(?:(?:of|and|the|de|&)\s+)?[A-ZÀ-Þ][\w’'.\-]+){0,4}(?:\s+(?:I{1,3}|IV|\(No\.\s?\d\)))?)(?P<t>\s*,?\s*\(?(?:supra|above)\b(?!\s+(?:the|all|mentioned|average))|\s*,\s+at\s+(?:paras?\.?|paragraphs?)\s*\d|\s+at\s+paras?\.?\s*\d)")
_NOT_A_CASE_WORD = re.compile(
    r"\b(?:Affidavit|Reasons?|Decision|Transcript|Record|Report|Exhibit|Tab|Memorandum|Factum|Submissions?|Statement|Claim|Defence|Order|Judgment|Notice|Guidelines?|Manual|Policy|Act|Code|Charter|Rules?|Regulations?|Convention|Agreement|Schedule|Section|Article|Part|Paragraph|Note|Notes|Application|Motion|Letter|Award|Interview|CTR|Appeal|Book|Brief|Evidence|Testimony|Guide|Handbook|UNHCR|Treaty|Directive|Bulletin|Table|Figure|Appendix|Annex|Volume|Vol|Court|Board|Tribunal|Minister|Applicants?|Respondents?|Appellants?|Plaintiffs?|Defendants?|Crown|Canada|Commission|Officer|Panel|Judge|Justice|Department|Government|Parliament|"
    r"I(?:b|B)(?:id|ID)|Idem|See|Issues?|Grounds?|Questions?|Facts?|Analysis|Conclusion|Background|Introduction|Law|Statute|Constitution|Clause|Item|Chapter|Page|Line|Step|Stage|Factors?|Criteria|Principles?|Test|Quoted|Cited|Emphasis|The|As|In|This|That|And|But|Also|However|IRPA|IRPR|RAD|RPD|IAD|PIF|BOC|PRRA|NDP|CMR|FCMR|TRV|AMR|MR|RR|CR|AR|JR|Doc|Document|Patent|Construction|Trial|Dissent|Professor|Prof|Dr|Mr|Ms|Mrs|J|JA|CJ|TJR|CAR|ROP|Instructions|Commentary|Recommendations?|January|February|March|April|May|June|July|August|September|October|November|December)\b")


def _cited_here(name: str, known, book: _Book) -> Authority | None:
    """The one case cited here in full that this short name belongs to: "Newfoundland Nurses" for "Newfoundland and Labrador Nurses' Union v. ..."."""
    if name in known and known[name][0] in book.by_key:
        return book.items[book.by_key[known[name][0]]]
    words = party_words(name)
    if len(words) < 2:
        return None
    hits = [a for a in book.items if a.has_number and a.style == "v" and any(words <= party_words(side) for side in (a.left or "", a.right or ""))]
    return hits[0] if len(hits) == 1 else None


def _misspelt(name: str, book: _Book) -> Authority | None:
    """The one case cited here whose short name is a letter away: "Kanathasamy at para 41" for Kanthasamy."""
    if " " in name or len(name) < 6:
        return None
    hits = {a.index: a for a in book.items if a.has_number for words, how in party_aliases(a) if how in ("declared", "strong") and " " not in words and _near(fold(name), fold(words))}
    return next(iter(hits.values())) if len(hits) == 1 else None


def _unanchored(text, header, own, book: _Book, mentions, taken, take) -> None:
    """A short name with "supra" or a paragraph number whose case is never cited in full. Kept, and said to be so."""
    own_words = {w for party in own for w in party.words}
    known = known_short_names()
    made: dict[str, Authority] = {}
    for m in _NO_ANCHOR.finditer(text, header.end):
        name = m.group("n")
        s = m.start("n")
        lead = re.match(r"(?:See|In|Also|Voir|Dans|Following|Applying|Citing|Per|And|But|Under|Cf|Quoting|From|Unlike|Both|Like)\s+", name)
        if lead:
            s += lead.end()
            name = name[lead.end() :]
        if not name or not name[:1].isupper() or taken(s, m.end()) or _NOT_A_CASE_WORD.search(name) or not party_words(name) or party_words(name) <= own_words or any(a <= s < b for a, b in header.quiet):
            continue
        if _PERSON_BEFORE.search(text[max(0, s - 60) : s]) or name.isupper() and len(name) < 4:
            continue
        a = made.get(name)
        if a is None:
            a = _cited_here(name, known, book) or _misspelt(name, book)
            if a is None:
                if name not in known:
                    continue        # a book, an author or an ordinary word: "Hogg, supra", "Indeed, at para. 5"
                a = book.new(s)
                a.name, a.names, a.left, a.style = name, [name], name, "short"
            made[name] = a
        end, pins, _supra, _note = _short_tail(text, s + len(name), [])
        mentions.append(Mention(s, end, "case_short", a.index, name, pins=pins, how="part_of_name" if a.has_number else "no_full_citation"))
        take(s, end)
    if not made:
        return
    # the other places this decision prints the same short name
    rx = re.compile(r"(?<![\w’'\-])(?:" + "|".join(re.escape(n) for n in sorted(made, key=len, reverse=True)) + r")(?![\w’'\-])")
    persons = FirstWords(text, made)
    for m in rx.finditer(text, header.end):
        words = m.group(0)
        if taken(m.start(), m.end()) or persons.is_person(words):
            continue
        before, after = text[max(0, m.start() - 60) : m.start()], text[m.end() : m.end() + 60]
        if _PERSON_BEFORE.search(before) or _PERSON_AFTER.match(after) or _JOINED_BEFORE.search(before) and not _LEAD_IN.search(before) or _JOINED_AFTER.match(after) and not _CASE_AFTER.match(after):
            continue
        if not (_PLAIN_CASE_AFTER.match(after) or _HELD_IN.search(before) or _CASE_BEFORE.search(before) and not persons.is_common(words)):
            continue
        end, pins, _supra, _note = _short_tail(text, m.end(), [])
        a = made[words]
        mentions.append(Mention(m.start(), end, "case_short", a.index, words, pins=pins, how="part_of_name" if a.has_number else "no_full_citation"))
        take(m.start(), end)


_NICKNAME = re.compile(r"\b[Tt]he\s+[\"“]?(?P<n>[A-Z][\w’'\-]+(?:\s+(?:of\s+)?[A-Z][\w’'\-]+){0,3})[\"”]?\s+[Cc]ase[\"”]?(?=,?\s?[\[(]?\d)")


def _nicknames(text, header, notes, by_note, book: _Book) -> None:
    """Older decisions: "the Kirkpatrick Case[2]", with the number in note 2. The nickname is that case's short name."""
    for m in _NICKNAME.finditer(text, header.end):
        idx = notes.note_for(m.end(), 4)
        if idx is None or idx not in by_note or _generic_name(m.group("n")):
            continue
        a = book.find_by_number(by_note[idx][0])
        if a is None:
            continue
        if m.group("n") not in a.aliases:
            a.aliases.append(m.group("n"))
        if a.name is None:
            a.name, a.left, a.style = m.group("n"), m.group("n"), "short"
            a.names = [a.name]


_APPEAL_LINE = re.compile(r"^(?:CROSS-)?(?:APPEALS?|POURVOIS?)\b[^\n]{40,}", re.M)
_BELOW = re.compile(
    r"(?<![\w.])(?:(?P<up>(?:(?:Que|Ont|Alta|Man|Sask)\.\s)?(?:C\.\s?A\.|F\.\s?C\.\s?A\.|FCA|ONCA|BCCA|ABCA|QCCA)|[Aa]ppeal|Court\s+of\s+Appeal(?:[’']s)?)|"
    r"(?P<down>[Tt]rial|T\.J\.|T\.D\.|S\.C\.|S\.C\.J\.|F\.C\.|FC|Sup\.\s?Ct\.|C\.Q\.|Q\.B\.|Prov\.\s?Ct\.|T\.C\.C\.|(?:[Aa]pplication|[Cc]hambers|[Mm]otions?|[Tt]rial)\s+judge[’']s))"
    r"\s+(?:reasons|decision|judgment),?\s+(?:at\s+)?(?=(?:paras?\.?|paragraphs?|pp?\.)\s*\d)")


def _below(text, header, book: _Book, mentions, taken, take) -> None:
    """Supreme Court of Canada: "C.A. reasons, at para. 45" and "trial reasons, at para. 12" are the judgments under appeal, whose numbers the
    line "APPEAL from a judgment of ..." prints in that order."""
    line = _APPEAL_LINE.search(text)
    if line is None:
        return
    order: list[int] = []
    for m in sorted(mentions, key=lambda m: m.start):
        if line.start() <= m.start < line.end() and m.authority is not None and m.kind in ("neutral", "case") and m.authority not in order:
            order.append(m.authority)
    if not order or len(re.findall(r"\baffirming\b|\bsetting aside\b|\ballowing\b|\bdismissing\b|\bvarying\b|\breversing\b|\bconfirming\b", line.group(0))) + 1 < len(order):
        return      # several appeals in one line: which judgment is meant is not clear
    for m in _BELOW.finditer(text, line.end()):
        i = 0 if m.group("up") else 1
        if i >= len(order) or taken(m.start(), m.end()):
            continue
        end, pins, _supra, _note = _short_tail(text, m.end(), [])
        words = " ".join(m.group(0).split()).rstrip(",").removesuffix(" at").rstrip(",")
        mentions.append(Mention(m.start(), max(end, m.end()), "case_short", order[i], words, pins=pins, how="judgment_below"))
        take(m.start(), max(end, m.end()))


def _choose(words, options, declared, pos, after, note, book, starts, notes, pins):
    """Which authority a short name means. Returns (authority or None, the ones it fits, how)."""
    pool = declared or list(options)
    if len(pool) == 1:
        return pool[0], (), "declared" if declared else "short"
    numbered = [i for i in pool if book.items[i].has_number]
    if len(numbered) == 1:
        return numbered[0], (), "declared" if declared else "short"
    pool = numbered or pool
    hint = _HINT_AFTER.match(after)
    if hint:
        court = _COURT_HINT.get(re.sub(r"\W", "", hint.group("court") or "").upper())
        if court:
            hit = [i for i in pool if court in book.items[i].courts]
            if len(hit) == 1:
                return hit[0], (), "court_named"
            pool = hit or pool
        if hint.group("year"):
            hit = [i for i in pool if int(hint.group("year")) in book.items[i].years]
            if len(hit) == 1:
                return hit[0], (), "year_named"
            pool = hit or pool
    if note is not None and notes:
        hit = [i for i in pool if any(notes.note_at(p) == notes.index_of(note) for p, a in starts if a == i)]
        if len(hit) == 1:
            return hit[0], (), "note_named"
    best = [i for i in pool if options.get(i) == "strong"]
    if len(best) == 1 and not declared:
        return best[0], (), "short"
    return None, tuple(sorted(pool)), "several"


_COURT_WORDS = r"(?P<c>(?:this|our)\s+Court|(?:the\s+)?Supreme\s+Court(?:\s+of\s+Canada)?|(?:the\s+)?SCC|(?:the\s+)?Federal\s+Court\s+of\s+Appeal|(?:the\s+)?FCA|(?:the\s+)?Federal\s+Court(?!\s+of))(?:['’]s)?"
# "this Court's decision in Robinson", "the Supreme Court observed in Thomson Newspapers"
_COURT_BEFORE = re.compile(_COURT_WORDS + r"(?:\s+(?:unanimous\s+|recent\s+|earlier\s+|subsequent\s+|leading\s+)?(?:decision|judgment|reasons|ruling|holding|analysis|statement|guidance|direction|teaching|finding|conclusion|approach|majority|observation|comment|pronouncement|test|framework|jurisprudence)s?|\s+(?:has\s+|had\s+|also\s+)*(?:held|stated|said|observed|explained|noted|confirmed|decided|found|concluded|set\s+out|established|affirmed|reaffirmed|emphasized|recognized|ruled|did|wrote|articulated|addressed|considered|clarified|indicated|reiterated))?,?\s+(?:in|by)\s+[\"“]?$")
# "In Kanthasamy, the Supreme Court held ..."
_COURT_AFTER = re.compile(r"\s*,\s*" + _COURT_WORDS + r"\s+(?:has\s+|had\s+|also\s+|recently\s+|again\s+|itself\s+)*(?:held|stated|said|observed|explained|noted|confirmed|decided|found|concluded|set\s+out|established|affirmed|reaffirmed|emphasized|recognized|ruled|did|wrote|articulated|addressed|considered|clarified|indicated|reiterated|was|made|provided|adopted|applied|rejected|dismissed|allowed|upheld|declined|determined|described|discussed|identified|outlined|overturned|reviewed|summarized|dealt)\b")


def _court_in_words(before: str, after: str, court: str | None) -> str | None:
    """The court the sentence itself names for the short name: SCC, FCA or FC."""
    m = _COURT_BEFORE.search(before) or re.search(r"\bIn\s+[\"“]?$", before) and _COURT_AFTER.match(after)
    if not m:
        return None
    words = m.group("c").lower()
    if words.startswith(("this", "our")):
        return court
    return "SCC" if "supreme" in words or "scc" in words else "FCA" if "appeal" in words or "fca" in words else "FC"


def _back_references(text, header, book: _Book, mentions, taken, take, notes) -> None:
    """"Ibid. at para 5" and "that decision at para 12" mean the case named just before."""
    order = sorted(mentions, key=lambda m: m.start)
    begin = [m.start for m in order]
    found: list[Mention] = []
    for m in sorted([*_IBID.finditer(text, header.end), *_THAT_CASE.finditer(text, header.end)], key=lambda x: x.start()):
        s, e = m.start(), m.end()
        if taken(s, e):
            continue
        i = bisect.bisect_left(begin, s) - 1
        prev = order[i] if i >= 0 else None
        if found and (prev is None or found[-1].start > prev.start):
            prev = found[-1]
        if prev is None or prev.authority is None and not prev.fits:
            continue
        gap = text[prev.end : s]
        is_ibid = m.re is _IBID
        if len(gap) > (420 if is_ibid else 500) or gap.count("\n") > (2 if is_ibid else 1) or _LAW_WORDS.search(gap) or is_ibid and re.search(r"\b(?:Report|Exhibit|Transcript|Affidavit|L\.J\.|Rev\.|ed\.|Tab)\b", gap):
            continue
        if not is_ibid and re.search(r"\bv\.? ", gap):
            continue
        end, pins, _s, _n = _short_tail(text, e, [])
        if is_ibid and re.match(r"[\s,]*(?:at\s+)?(?:s|ss|c|art|r)\.?\s*\d", text[e : e + 12]):
            continue
        found.append(Mention(s, end, "case_short", prev.authority, m.group(0), pins=pins, fits=prev.fits, how="ibid" if is_ibid else "that_case"))
    mentions.extend(found)
