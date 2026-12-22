"""Read case names (styles of cause) as printed: "Baker v. Canada (Minister of Citizenship and Immigration)", "In re Sproule", "Mercier c. R.".

Everything works on token boundaries outward from a fixed point: leftward from a number or from a "v.", rightward from a "v.". A name
stops at the first word that cannot belong to a name, so a judge, a court or the start of a sentence is never pulled in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CONNECTORS = {
    "of", "and", "the", "for", "de", "du", "des", "la", "le", "les", "et", "&", "&amp;", "al", "al.", "d'", "l'", "del", "von", "van", "der", "den", "bin", "ben", "bint", "el", "y", "e", "dit", "née", "da", "do", "dos", "di",
    "ex", "rel", "rel.", "parte", "re", "ux", "ux.", "uxor", "vir", "vir.", "aux", "au", "no", "no.", "nos", "nos.", "n°", "no°", "sur", "qua", "ès", "dba", "o/a", "a/k/a", "aka", "a.k.a.", "t/a", "c.o.b.", "in", "to", "by", "with", "pour", "à", "en",
}
# These words may sit inside a name but only between two words of it that belong together ("Minister in charge" is rare, "Smith in Jones" is not).
_WEAK_CONNECTORS = {"in", "to", "by", "with", "sur", "pour", "à", "en", "no", "no.", "nos", "nos.", "e", "y", "do", "da", "aux", "au", "qua"}
_WEAK_OK_BEFORE = {
    "sur": {"commission", "régie", "tribunal", "commissaire", "loi", "renvoi"}, "to": {"church", "witnesses", "bank"}, "en": {"commission", "entreprises", "caisse", "services"}, "with": {"people", "persons", "communities"},
    "in": {"trustee", "holdings", "women", "citizens", "council", "students", "persons", "scientists", "physicians", "canadians", "doctors", "investments", "partners", "society", "crown", "minister"},
    "no": {"local", "district", "canada", "ltd.", "ltd", "inc.", "inc", "co.", "(ontario)", "municipality", "lodge", "school", "(alberta)", "section"}, "by": {"represented", "infants", "infant", "represented)"}, "aux": {"ministre", "commissaire", "droit", "aide"}, "au": {"ministre", "commissaire"}, "à": {"ministre", "commission", "office"},
    "pour": {"commission", "centre", "conseil"}, "e": set(), "y": set(), "do": set(), "da": set(), "qua": set(),
}
_WEAK_OK_BEFORE["no."] = _WEAK_OK_BEFORE["no"]
_WEAK_OK_BEFORE["nos"] = _WEAK_OK_BEFORE["nos."] = _WEAK_OK_BEFORE["no"]
SIGNALS = {
    "see", "in", "cf", "cf.", "citing", "quoting", "applying", "following", "per", "also", "contra", "compare", "accord", "but", "as", "under", "from", "unlike", "like", "distinguishing", "approved", "adopted", "affirmed", "considering", "considered",
    "eg", "e.g.", "i.e.", "relying", "relied", "noting", "reviewing", "referring", "referred", "discussing", "discussed", "distinguished", "applied", "followed", "cited", "overruled", "explained", "mentioned", "reversing", "reversed", "affirming", "varied", "varying", "disapproved", "questioned",
    "where", "when", "while", "whereas", "since", "after", "before", "that", "this", "these", "those", "then", "thus", "however", "moreover", "further", "furthermore", "finally", "indeed", "here", "there", "although", "though", "because", "if", "both", "dans", "voir", "aussi",
    "selon", "arrêt", "arrêts", "affaire", "l'affaire", "l’affaire", "l'arrêt", "l’arrêt", "décision", "decision", "decisions", "judgment", "judgments", "judgement", "case", "cases", "held", "found", "is", "was", "are", "were", "has", "had", "have", "by", "to", "with", "on", "at", "nor", "or", "ou", "yet", "so", "it", "he", "she", "they", "we", "i",
    "his", "her", "its", "their", "our", "my", "such", "similarly", "likewise", "accordingly", "consequently", "nevertheless", "nonetheless", "therefore", "hence", "again", "even", "only", "namely", "respecting", "regarding", "concerning", "including", "notably", "recently", "subsequently", "earlier", "later", "first", "second", "third", "secondly", "thirdly", "lastly",
    "authorities", "authority", "jurisprudence", "neither", "either", "decided", "through", "until", "than", "between", "against", "within", "without", "upon", "into", "over", "about", "contrary", "pursuant", "based", "leading", "additionally", "conversely", "specifically", "particularly", "especially", "respectfully", "instead", "rather", "still", "another", "other", "others", "same", "any", "all", "each", "every", "some", "what", "which", "who", "whose", "how", "why",
    "comparer", "comme", "mais", "car", "donc", "ainsi", "cependant", "toutefois", "puisque", "lorsque", "même", "notamment", "c'est", "c’est", "il", "elle", "on", "nous", "ils", "suivant", "distinguer", "contrairement", "conformément", "citant", "appliquant", "referring", "vide", "explaining", "accepting", "adopting", "invoking", "reading", "restating", "summarizing", "reiterating", "recognizing", "finding", "holding", "paraphrasing", "interpreting", "analyzing", "examining", "comparing", "assuming", "given", "despite", "notwithstanding", "besides", "beyond", "among", "amongst", "alternatively", "perhaps", "clearly", "obviously", "significantly", "interestingly", "importantly", "ultimately", "generally", "ordinarily", "originally", "previously", "today", "once", "unless", "whereby", "wherein", "vide", "ibid", "ibid.", "supra", "infra", "idem", "id.", "note", "notes", "footnote", "being", "did", "does", "do", "should", "would", "could", "can", "may", "must", "will", "shall", "said", "says", "stated", "states", "wrote",
    "headnote", "appeal", "appeals", "application", "motion", "plaintiff", "defendant", "respondent", "applicant", "appellant", "counsel", "between", "entre", "relies", "argues", "submits", "citation", "docket", "file", "date", "dated", "decisions:", "cases:", "cited:", "to:", "consideration",
}
# With a capital letter these are words of names ("United States", "Will", "Case"), not the running text.
_NAME_WHEN_CAPITAL = {"states", "may", "will", "still", "said", "case", "first", "second", "third", "other", "others", "leading", "all", "can", "held", "date", "file", "being", "do", "on", "application", "i", "a", "authority", "given", "early", "how", "every", "today", "over", "through"}
# Words that start a sentence or an office, never a party: a leftward scan stops before them.
_OFFICE = {"justice", "justices", "judge", "judges", "j.", "j.a.", "jj.", "jj.a.", "c.j.", "c.j.c.", "c.j.a.", "l.j.", "l.jj.", "m.r.", "l.c.", "v.c.", "madam", "madame", "honourable", "hon.", "chief", "lord", "lords", "prothonotary", "juge", "juges", "j", "ja", "jja", "jj", "dissenting", "concurring", "part", "professor", "prof."}
ABBREVIATIONS = {
    "ltd", "ld", "inc", "co", "corp", "cos", "coy", "st", "ste", "mr", "mrs", "ms", "dr", "jr", "sr", "no", "nos", "bros", "assn", "assoc", "ass'n", "ry", "rly", "rwy", "mfg", "mfrs", "cie", "ltée", "ltee", "dept", "gen", "cdn", "nat", "pk", "hwy", "civ", "lib", "mut", "sav", "terr", "ref", "commn", "ctr", "cent", "northwest", "div", "dep", "auth", "bldg", "agric", "educ", "emp", "fdn", "found", "fr", "gr", "hous", "implt", "indem", "lnd", "merch", "mort", "pres", "prod", "prods", "prop", "props", "rlty", "secs", "sup", "supt", "telegr", "tob", "unif", "warehse", "w", "att", "atty", "ins", "int'l", "intl", "nat'l", "natl", "mun", "dist", "comm", "commr", "comr", "commrs", "min", "univ", "hosp", "soc", "fed", "gov't", "govt", "engr", "engrs", "wm", "jas", "geo", "chas", "thos", "jos", "robt",
    "messrs", "pty", "pte", "mtge", "tel", "elec", "s", "vs", "v", "c", "al", "ux", "vir", "rel", "sask", "alta", "ont", "que", "man", "can", "b.c", "n.b", "n.s", "nfld", "p.e.i", "g.t.r", "c.p.r", "c.n.r", "steam", "sch", "tp", "twp", "bd", "et", "me", "mme", "mlle", "m", "mtl", "prov", "amer", "am", "const", "constr", "dev", "devel", "ent", "equip", "exp", "fin", "hldgs", "imp", "ind", "indus", "inv", "invt", "lab", "labs", "mach", "mgmt", "mkt", "mktg", "navig", "nav", "pac", "pharm", "ph", "pub", "pubs", "r.r", "sec", "secy", "serv", "servs", "ss", "s.s", "stn", "sys", "tech", "transp", "trans", "tr", "trust", "util", "whse", "ch", "chem", "ptg", "publ", "distrib", "distr", "elev", "exch", "gaz", "lbr", "lumb", "pow", "ref", "refrig", "stmp", "s.a", "s.a.r.l", "l.l.p", "l.p", "p.l.c", "a.g", "e.g",
}
SUFFIXES = {"ltd", "ltd.", "pty", "pty.", "limited", "inc", "inc.", "incorporated", "llp", "l.l.p.", "llc", "l.l.c.", "lp", "l.p.", "ulc", "corp", "corp.", "corporation", "co", "co.", "company", "ltée", "ltée.", "ltee", "limitée", "limitee", "s.a.", "s.a", "sa", "s.a.r.l.", "gmbh", "plc", "p.l.c.", "n.v.", "a.g.", "ag", "s.p.a.", "b.v.", "senc", "s.e.n.c.", "jr", "jr.", "sr", "sr.", "et", "and"}
STAND_ALONE_LEFT = {"r.", "r", "regina", "rex", "reg.", "reg", "la", "queen", "king", "reine", "roi"}
_ROMAN = re.compile(r"^(?:I{1,3}|IV|VI{0,3}|IX|X{1,3}(?:IX|IV|V?I{1,3}|V)?|[A-Z]-\d[\d.\-]*|\d+(?:\.\d+)*)[,.;]?$")
# French institutions keep lower-case words inside the name: "Directeur de l'état civil", "Commission des droits de la personne et des droits de la jeunesse".
_FR_HEAD = r"(?:Commission|Conseil|Syndicat|Régie|Procureure?|Ministre|Ministère|Comité|Ordre|Association|Centre|Société|Tribunal|Caisse|Office|Directeur|Directrice|Fédération|Confédération|Union|Collège|Corporation|Commissaire|Bureau|Institut|Agence|Compagnie|Fraternité|Chambre|Barreau|Sous-ministre|Collectif|Coalition|Regroupement|Groupe|Hôpital|Autorité|Administration|Service|Services|Mouvement|Alliance|Ligue|Maison)"
_FR_TAIL = r"(?:\s(?:de|du|des|et|la|le|les|en|à|au|aux|pour|sur|d['’][a-zà-ÿ]+|l['’][a-zà-ÿ]+|droits?|personnes?|jeunesse|santé|sécurité|travail|travailleurs?|travailleuses|construction|publi(?:c|que|cs|ques)|logement|état|civil|poursuites|criminelles|pénales|services?|sociaux|employée?s?|enseignante?s?|professeure?s?|techniciens|techniciennes|fonctionnaires|magistrature|valeurs|mobilières|accidents|industrie|médecins|infirmières|infirmiers|notaires|métiers|policiers|pompiers|ingénieurs|générale?|affaires|municipales|section|locale?|protection|environnement|relations|transport|commune|régionale|scolaire|développement|autoroutes|alcools|loteries|courses|langue|française|justice|administrative|chauffeurs|ouvriers|magasins|cols|bleus|agents|paix|garde|unis|réunis|producteurs|agricoles|assurances?|automobile|auto|collective|consommateurs|défense|marchés|financiers|portuaire|hospitali(?:er|ère)|anciens|combattants|ouvrières|révision|fonction|parapublique|nationa(?:l|le|les|ux)|énergie|transports|lutte|sociale|femmes|citoyens|civile|immigration|citoyenneté|revenu|commerce|enseignement|scolaires|professionnelle?s?|réadaptation|jeunes|aînés|locataires|propriétaires)(?![\w'’]))"
_FR_BACK = re.compile(_FR_HEAD + _FR_TAIL + r"{1,14}[ \u00a0]$")
TOKEN_RE = re.compile(_FR_HEAD + _FR_TAIL + r"{1,14}|\([^()\n]{1,90}(?:\([^()\n]{1,40}\)[^()\n]{0,40})?\)[^\s\w]*|\[(?:(?:Minister|Ministre|Attorney|Procureur|Citizenship|Solicitor)[^\[\]\n]{0,90}|[A-Z][^\[\]\n]{0,40}|sic)\]\S*|[^\s()\[\]—]+|[()\[\]—]")
SEP_RE = re.compile(r"(?:(?<=[\w.)’'\"”\],])[ \u00a0\n]+|(?<=[a-z]{3})(?=v\.\s?Canada))(?P<v>v\.(?=Canada)|v\.?|vs\.?|V\.?|VS\.?|c\.|C\.|c)(?:[ \u00a0\n]+|(?<=v\.)(?=Canada))(?=[(\"“«]?\s?(?:\w|\[))")
_COURT_NOTE = re.compile(r"^\((?:F\.?\s?C\.?\s?T\.?\s?D|F\.?\s?C\.?\s?A|F\.?\s?C|T\.?\s?D|C\.?\s?A|S\.?\s?C\.?\s?C|S\.?\s?C|Q\.?\s?L|Q\.?\s?B|QL|CanLII|H\.?\s?L|P\.?\s?C|C\.?\s?A\.?\s?F|C\.?\s?F|1re inst|1st inst|Div\.? Ct|Gen\.? Div|H\.?\s?C|TD|\d{4})\.?\)")
_INITIAL = re.compile(r"^(?!R\.)[A-Z]{1,2}\.$")   # "R. v. M. (C.A.)": the bracket holds initials, not a court
_LEAD_PUNCT = "\"“”«»'’‘([{*_•–—-"
_DATE_PAREN = re.compile(r"^\((?:\d|[A-Z][a-z]+ \d)")


_LOST_SPACE = re.compile(r"(?:(?<=[a-z]{3})| )v\. ?(?=Canada)")       # "Hilov. Canada", "Lin v.Canada"


@dataclass(frozen=True)
class Name:
    start: int
    end: int
    text: str
    style: str            # v | re | short
    left: str = ""
    right: str = ""

    def __post_init__(self) -> None:
        if self.style == "v":
            object.__setattr__(self, "text", _LOST_SPACE.sub(" v. ", self.text))


def _bare(token: str) -> str:
    return token.strip("\"“”«»‘*_").rstrip(",;:")


def _is_abbreviation(token: str) -> bool:
    """The dot belongs to the word ("Ltd.", "J.", "Q.C.") and does not end a sentence."""
    core = token.rstrip(".").strip("\"“”«»‘’'(")
    if re.fullmatch(r"(?:[A-Za-z]{1,2}\.){2,8}[A-Za-z]{1,2}", core):
        return True
    return len(core) <= 1 or core.casefold() in ABBREVIATIONS or "." in core and len(core) <= 8


def _hard_break(text: str, a: int, b: int, before: str, after: str) -> bool:
    """Is there a line break between two tokens that ends the name? Scanned decisions wrap names over lines, lists do not."""
    gap = text[a:b]
    if "\n" not in gap:
        return False
    if gap.count("\n") > 1:
        return True
    low = before.casefold().rstrip(",")
    return not (low in CONNECTORS or low in ("v.", "v", "c.", "minister", "attorney", "commissioner", "deputy") or after[:1].islower() or after.startswith(("(", "&")) or after.casefold() in SUFFIXES)


def nlow_locale(token: str) -> bool:
    return token.casefold() == "locale"


_LOWER_SUFFIX = {"inc", "inc.", "ltd", "ltd.", "ltée", "ltée.", "ltee", "limitée", "plc", "p.l.c.", "llp", "l.p.", "s.e.n.c.", "s.e.c.", "gmbh"}


# Unions whose own name is a list: "Communications, Energy and Paperworkers Union of Canada".
_LISTED = {("communications", "energy"), ("retail", "wholesale"), ("automobile", "aerospace"), ("aerospace", "transportation"), ("bakery", "confectionery"), ("hotel", "restaurant"), ("fish", "food"), ("oil", "chemical"), ("energy", "chemical"), ("longshoremen's", "warehousemen"), ("chauffeurs", "warehousemen"), ("pulp", "paper"), ("composers", "authors"), ("authors", "composers"), ("steel", "paper")}
_FR_CASE_WORD = re.compile(r"(?:causes?|affaires?|arrêts?|décisions?|jugements?|cas|instances?)\s+$")


_AFTER_SHORT_NAME = re.compile(r"(?P<short>\[[^\]\n]{2,60}\])\s*[,;]?\s+(?:(?:and|et|or)\s+)?")


def left_party(text: str, end: int, floor: int = 0) -> tuple[int, int] | None:
    """The party before "v.": it starts after the short name of the case before it, "... Chief Justice Wagner [Vavilov], and Canada Post Corp v. ..."."""
    span = _left_party(text, end, floor)
    if span is None or "]" not in text[span[0] : span[1]]:
        return span
    told = [m for m in _AFTER_SHORT_NAME.finditer(text, *span) if not _SQUARE_OFFICE.match(m.group("short")) and text[m.end() : m.end() + 1].isupper()]
    return (told[-1].end(), span[1]) if told and told[-1].end() < span[1] else span


def _left_party(text: str, end: int, floor: int = 0) -> tuple[int, int] | None:
    """Span of the party that ends at ``end`` (just before "v."), read leftward."""
    window_start = max(floor, end - 260)
    tokens = []
    for m in TOKEN_RE.finditer(text[window_start:end]):
        x, y, tok = m.start() + window_start, m.end() + window_start, m.group(0)
        lead = len(tok) - len(tok.lstrip(";.,:"))
        if 0 < lead < len(tok):      # "(F.C.A.);.Canada"
            tokens.append((x, x + lead, tok[:lead]))
        tokens.append((x + lead, y, tok[lead:]) if lead < len(tok) else (x, y, tok))
    kept: list[tuple[int, int, str]] = []
    k = len(tokens) - 1
    while k >= 0 and len(kept) < 18:
        a, b, tok = tokens[k]
        nxt = kept[-1][2] if kept else ""
        if kept and _hard_break(text, b, kept[-1][0], tok, nxt):
            break
        if tok in "()[]":
            break
        if tok.startswith("("):
            if (_COURT_NOTE.match(tok) and not (k > 0 and _INITIAL.match(tokens[k - 1][2])) or _DATE_PAREN.match(tok)) and not (re.match(r"^\((?:19|20)\d\d\)$", tok) and _bare(nxt).casefold() in SUFFIXES) or tok[-1] in ".;:,":
                break
            kept.append((a, b, tok))
            k -= 1
            continue
        core = _bare(tok).lstrip("([{'’-–—")
        low = core.casefold()
        if not core:
            break
        if tok[-1] in ";:?!" or tok[-1] in "\"”»" and kept and tok[-2:-1] in ".,;":
            break
        if tok.endswith("."):
            if kept and not _is_abbreviation(tok):
                break
        if tok.endswith(","):
            nlow = _bare(nxt).casefold()
            second = kept[-2][2] if len(kept) > 1 else ""
            if not kept or not (nlow in SUFFIXES or (low, nlow) in _LISTED or second in ("&", "&amp;") or nxt.endswith(",") and any(x[2] in ("&", "&amp;") for x in kept) or nlow in ("société", "societe") and _bare(second).casefold() == "anonyme" or nlow in ("executor", "executors", "administrator", "trustee", "trustees", "assignee", "liquidator", "minister", "local", "branch", "chapter", "lodge", "section")):
                break
            if nlow in ("and", "et") and not (k > 0 and tokens[k - 1][2][:1].isupper() and len(kept) > 1 and kept[-2][2][:1].isupper() and len(kept) <= 4):
                break
        if kept and low in ("v", "v.", "vs", "vs.", "c."):
            # ran into the name before: "... Smith v. Jones and Brown v. Black": this name starts after the last "and" or comma
            cut = next((i for i in range(len(kept) - 1, -1, -1) if kept[i][2].casefold() in ("and", "et", "&")), None)
            kept = kept[:cut] if cut is not None else kept[:0] if len(kept) > 3 else kept[:-1]
            break
        if low in ("another", "others", "autre", "autres") and k > 1 and tokens[k - 1][2].casefold() in ("and", "&", "et") and tokens[k - 2][2][:1].isupper():
            kept += [(a, b, tok), tokens[k - 1]]   # "Salomon and Another v."
            k -= 2
            continue
        if low in ("or", "ou") and len(kept) == 1 and k > 0 and tokens[k - 1][2][:1].isupper() and (k == 1 or _bare(tokens[k - 2][2]).casefold() in SIGNALS or tokens[k - 2][2][-1:] in ".,;:("):
            kept.append((a, b, tok))   # Scottish style: "Watt or Thomas v. Thomas"
            k -= 1
            continue
        if low in SIGNALS and not (core[:1].isupper() and low in _NAME_WHEN_CAPITAL and (k > 0 and tokens[k - 1][2][:1].isupper() and tokens[k - 1][2][-1:] not in ".,;:)" or low in ("will", "case", "may"))) and not (low in CONNECTORS and kept and low in _WEAK_CONNECTORS and k > 0 and _bare(tokens[k - 1][2]).casefold() in _WEAK_OK_BEFORE.get(low, ())):
            break
        if core == "Justice" and k > 1 and _bare(tokens[k - 1][2]).casefold() in ("for", "of", "la", "and", "&") and _bare(tokens[k - 2][2])[:1].isupper():
            kept.append((a, b, tok))   # "Committee for Justice and Liberty v.", "Minister of Justice v."
            k -= 1
            continue
        if low in _OFFICE and not (low in ("lord", "judge", "chief", "part", "hon.", "madam") and kept and low != "part" and len(kept) >= 2 and _bare(kept[-1][2]).casefold() not in ("in",) and k > 0 and tokens[k - 1][2][:1].isupper()):
            break
        if core[:1].isupper() or core[:1] in "ÀÉÈÎÔÇ" or core.startswith(("d'", "d’", "l'", "l’")) and core[2:3].isupper():
            kept.append((a, b, tok))
            if low in ("r.", "regina", "rex") and len(kept) == 1:
                break
        elif low in CONNECTORS or low in ("locale", "section") and kept and nxt[:1].isdigit() or low == "section" and nlow_locale(nxt):
            kept.append((a, b, tok))
        elif not kept and low in _LOWER_SUFFIX and k > 0 and tokens[k - 1][2].lstrip(_LEAD_PUNCT)[:1].isupper():
            kept.append((a, b, tok))        # "Ivanhoe inc. v. UFCW"
        elif re.match(r"^\d{1,3}[-–]\d{1,3}\b", core):
            break           # "paras. 98-122 and Portnov v. Canada"
        elif core[:1].isdigit():
            digits = core.replace("-", "").replace(",", "")
            if kept and digits.isdigit() and (len(digits) >= 5 or nxt[:1].isupper() and low not in ("1", "2") and re.search(r"\d{3}", core) and nxt.casefold() in ("ontario", "canada", "alberta", "québec", "quebec", "british", "manitoba", "saskatchewan", "b.c.")) or re.match(r"^\d+[A-Z]", core) or (not kept or kept[-1][2].startswith("(")) and k > 0 and tokens[k - 1][2].casefold() in ("no.", "no", "nos.", "local", "locale", "branch", "chapter", "lodge", "number"):
                kept.append((a, b, tok))
            else:
                break
        elif kept and _FR_BACK.search(text, window_start, b + 1):
            m = _FR_BACK.search(text, window_start, b + 1)
            kept.append((m.start(), b, text[m.start() : b]))
            break
        else:
            break
        k -= 1
    while kept and (_bare(kept[-1][2]).casefold() in CONNECTORS - {"in", "ex", "la", "le", "les", "the", "el", "de", "van", "von", "del", "di", "da", "re"} or kept[-1][2].startswith("(") or _bare(kept[-1][2]).casefold() == "in" and not (len(kept) > 1 and kept[-2][2].casefold() == "re")):
        kept.pop()
    while kept and kept[-1][2][:1].islower() and _bare(kept[-1][2]).casefold() in ("the", "la", "le", "les") and len(kept) > 1:
        kept.pop()
    if len(kept) > 1 and kept[-1][2] in ("de", "du", "des") and _FR_CASE_WORD.search(text, max(0, kept[-1][0] - 24), kept[-1][0]):
        kept.pop()      # "dans la cause de Mann v. The Queen"
    if not kept or not any(t[2].lstrip(_LEAD_PUNCT)[:1].isupper() or t[2].lstrip(_LEAD_PUNCT)[:1].isdigit() for t in kept):
        return None
    start = kept[-1][0]
    start += len(kept[-1][2]) - len(kept[-1][2].lstrip(_LEAD_PUNCT.replace("(", "").replace("[", "")))
    if text[start : start + 7] in ("Majesty", "MAJESTY") and text[max(0, start - 4) : start - 1] in ("Her", "His", "HER", "HIS"):
        start -= 4
    return start, kept[0][1]


_OPEN_OFFICE = re.compile(r"\((?P<office>(?:Minister|Ministre|Employment|Emploi|Citizenship|Citoyenneté|Attorney|Procureur|Public Safety|Solicitor|Commissioner|National Revenue|Immigration)[^()\n\[\];:]{0,80}?)(?=,?\s*[\[(]?(?:19|20)\d\d\b)")
_FOOT_MARK = re.compile(r"^\(?\s?\[\d{1,3}\]\s?\)?")      # "Danjou v. Marquis ([1])"
_RIGHT_STOP = {"at", "supra", "above", "is", "was", "held", "stated", "states", "found", "set", "sets", "where", "which", "that", "as", "or", "ou", "from", "but", "has", "had", "when", "are", "were", "ci-dessus", "précité", "précitée", "infra", "ibid", "ibid.", "[sic]"}
_RIGHT_CAP_STOP = {"justice", "chief", "lord", "in", "per", "see", "supra", "the", "and", "at", "on", "it", "he", "she", "they", "this", "that", "however", "although", "while", "where", "when", "as", "if", "cf.", "cf", "voir", "mr.", "ms.", "mrs.", "counsel", "applicants", "applicant", "respondent", "test", "dans", "mr", "ms", "considered", "applied", "distinguished", "referred", "followed", "overruled", "by", "page"}


_CROWN = re.compile(r"\s*(?:(?:Her|His|HER|HIS|Sa)\s+(?:Majesty|Majesté|MAJESTY|MAJESTÉ),?\s+(?:the|la|le|THE|LA|LE|The)\s+(?:Queen|King|Reine|Roi|QUEEN|KING|REINE|ROI)\b|(?:[Tt]he|[Ll]a|[Ll]e)\s+(?:Queen|King|Reine|Roi)(?=\s+(?:in\s+[Rr]ight\s+of|du\s+[Cc]hef)\b))"
                    r"(?:\s+(?:in\s+[Rr]ight\s+of|du\s+[Cc]hef\s+d[eu'’])\s*(?:the\s+|la\s+|l['’])?(?:[Pp]rovince\s+(?:of|de|du)\s+)?(?:[A-Z][\w\-]+(?:\s+(?:and\s+|of\s+)?(?=[A-Z][a-z]+\b))?){1,4})?")


_SQUARE_OFFICE = re.compile(r"\[(?:Minister|Ministre|Attorney|Procureur|Citizenship|Solicitor)\b[^\]]*\]")


def right_party(text: str, start: int, limit: int | None = None) -> tuple[int, int] | None:
    """Span of the party that starts at ``start`` (just after "v."), read rightward."""
    stop = min(len(text), start + 240, limit if limit is not None else len(text))
    kept: list[tuple[int, int, str]] = []
    pos = start
    crown = _CROWN.match(text, start, stop)
    if crown:       # "Her Majesty the Queen in right of Ontario"
        a = start + len(crown.group(0)) - len(crown.group(0).lstrip())
        kept.append((a, crown.end(), text[a : crown.end()]))
        pos = crown.end()
        if not re.match(r"\s(?:\(|et\b)", text[pos : pos + 5]):
            return a, pos
    while pos < stop and len(kept) < 18:
        m = TOKEN_RE.search(text, pos, stop)
        if m is None:
            break
        a, b, tok = m.start(), m.end(), m.group(0)
        prev = kept[-1][2] if kept else ""
        if kept and _hard_break(text, kept[-1][1], a, prev, tok):
            break
        if tok == "(" and kept:      # "v. Canada (Minister of Citizenship and Immigration, 2008 FC 432": the bracket is never closed
            open_ = _OPEN_OFFICE.match(text, a, min(len(text), a + 130))
            if open_:
                kept.append((a, open_.end("office"), text[a : open_.end("office")] + ")"))
                return kept[0][0], open_.end("office")
        if kept and _SQUARE_OFFICE.match(tok):      # "v. Canada [Minister of Employment and Immigration]"
            kept.append((a, b, tok))
            break
        if tok in "()[]" or tok.startswith("[") or kept and _FOOT_MARK.match(tok):
            break
        if tok.startswith("(") and (_INITIAL.match(prev) or prev == "R.") and re.match(r"^\([A-Z](?:[.\s]*[A-Z]){0,3}\.?\)", tok):
            kept.append((a, b, tok))
            break
        if tok.startswith("("):
            if not kept or _COURT_NOTE.match(tok) and not _INITIAL.match(prev) or re.match(r"^\(\s*(?:\d|supra|above|cited|the |hereinafter|unreported|unrep|not reported|non publi|inédit|leave |aff|rev|see |voir |ante\b|para|at |per |\"|“|«|ci-après|C\.A|No\.? \d{4})", tok) and not re.match(r"^\(No\.? ?\d{1,2}\)|^\(\d{1,2}\)", tok) or re.match(r"^\(\d{1,2}\)", tok):
                break
            kept.append((a, b, tok))
            pos = b
            if tok[-1] in ",;:." and not (tok[-1] == "," and _next_is_suffix(text, b)):
                break
            continue
        core = _bare(tok).lstrip("([{'’-–—\"“«")
        low = core.casefold()
        if not core:
            break
        if not kept and low in ("the", "la", "le", "l'", "l’", "les", "her", "his", "sa", "un", "une"):
            kept.append((a, b, tok))
            pos = b
            continue
        first = not kept or len(kept) == 1 and kept[0][2].casefold() in ("the", "la", "le", "les", "her", "his", "sa")
        if core[:1].isupper() or core[:1] in "ÀÉÈÎÔÇ" or low.startswith(("d'", "d’", "l'", "l’")) and core[2:3].isupper():
            if kept and not first and low in _RIGHT_CAP_STOP and prev[-1:] != "&" and not (low in ("the", "and") and tok.isupper()):
                break
            if first and low in ("in", "see", "per", "at", "on", "it", "this", "that"):
                break
            kept.append((a, b, tok))
        elif not first and low in _LOWER_SUFFIX:      # "Éditions Vice-Versa inc."
            kept.append((a, b, tok))
            pos = b
            break
        elif low in CONNECTORS:
            if low in _WEAK_CONNECTORS and _bare(prev).casefold() not in _WEAK_OK_BEFORE.get(low, ()):
                break
            nxt = TOKEN_RE.search(text, b, stop)
            if low not in ("al", "al.", "ux", "ux.", "uxor", "vir", "vir.") and (nxt is None or not (nxt.group(0).lstrip(_LEAD_PUNCT)[:1].isupper() or nxt.group(0).lstrip(_LEAD_PUNCT)[:1].isdigit() or _bare(nxt.group(0)).casefold() in CONNECTORS)):
                break
            if low in ("the", "la", "le", "les") and _bare(prev).casefold() not in CONNECTORS:
                break   # "Thomas v. Thomas the House of Lords"
            if low in ("and", "et") and nxt is not None and _starts_another_name(text, nxt.start(), stop):
                break
            kept.append((a, b, tok))
        elif core[:1].isdigit() and (len(re.sub(r"\D", "", core)) >= 5 or re.match(r"^\d+[A-Z]", core) or _bare(prev).casefold() in ("no.", "no", "nos.", "nos", "number", "local", "branch", "chapter", "lodge", "n°", "district") or first and re.match(r"^\d{3,}", core)):
            kept.append((a, b, tok))
        else:
            break
        pos = b
        if tok[-1] in ";:?!" or tok[-1] in "\"”»" or re.search(r"[a-zé.)]\d{1,2}[.,]?$", tok):
            break
        if tok.endswith("."):
            if not _is_abbreviation(tok):
                break
            if low == "r." and first and not re.match(r"\s?\([A-Z]\.(?:\s?[A-Z]\.)*\)", text[b : b + 20]):      # "R. v. R. (D.)"
                break
            nx = TOKEN_RE.search(text, b, min(len(text), b + 40))
            if nx is not None and low.rstrip(".") in ("inc", "ltd", "al", "co", "corp", "ltée") and nx.group(0)[:1].isupper() and nx.group(0).casefold() in _RIGHT_CAP_STOP | SIGNALS:
                break
        if tok.endswith(","):
            if not _next_is_suffix(text, b):
                break
    while kept and _bare(kept[-1][2]).casefold() in CONNECTORS - {"al", "al.", "ux", "ux.", "vir", "vir.", "uxor"}:
        if len(kept) == 1 and _bare(kept[0][2]) in ("Van", "Von", "Ben", "Bin", "El", "Do", "Da", "Di", "Dos"):
            break       # "R. v. Van"
        kept.pop()
    if not kept or not any(t[2].lstrip(_LEAD_PUNCT)[:1].isupper() or t[2].lstrip(_LEAD_PUNCT)[:1].isdigit() for t in kept):
        return None
    end = kept[-1][1]
    last = kept[-1][2]
    trimmed = last.rstrip(",;:\"”»*?!")
    mark = re.search(r"(?<=[a-zé.)])\d{1,2}\.?$", trimmed)
    if mark:
        trimmed = trimmed[: mark.start()]
    if trimmed.endswith(".") and not _is_abbreviation(trimmed) and not re.search(r"\.\w{1,2}\.$", trimmed) and not trimmed.startswith("("):
        trimmed = trimmed[:-1]
    if trimmed.startswith("(") and not trimmed.endswith(")"):
        trimmed = trimmed[: trimmed.rfind(")") + 1] or trimmed
    if trimmed.startswith("["):
        trimmed = trimmed[: trimmed.rfind("]") + 1] or trimmed
    while trimmed.startswith("(") and trimmed.endswith("))") and trimmed.count(")") > trimmed.count("("):
        trimmed = trimmed[:-1]
    return kept[0][0], end - (len(last) - len(trimmed))


def _next_is_suffix(text: str, pos: int) -> bool:
    m = TOKEN_RE.search(text, pos, min(len(text), pos + 30))
    return bool(m) and _bare(m.group(0)).casefold() in SUFFIXES - {"et", "and", "sa", "ag", "co", "a.g."} or bool(re.match(r"\s*(?:Locals?|Local\s+Union|Branch|Chapter|Unit|Lodge|District|Division|section\s+locale)\s+(?:No\.?\s*)?\d", text[pos : pos + 34]))


def _starts_another_name(text: str, pos: int, stop: int) -> bool:
    """After "Smith v. Jones and": is what follows itself "Brown v. Black" or "Brown, [1999] ..."?"""
    m = SEP_RE.search(text, pos, min(stop, pos + 90))
    if m is None:
        return False
    between = text[pos : m.start()]
    return not re.search(r"[.;:]\s|,\s", re.sub(r"\b(?:Ltd|Inc|Co|Corp|St|al|[A-Z](?:\.[A-Z])*)\.", "", between))


def separators(text: str):
    """Every place that can be the "v." of a style of cause."""
    for m in SEP_RE.finditer(text):
        v = m.group("v")
        before, after = text[max(0, m.start() - 24) : m.start()], text[m.end() : m.end() + 24]
        if v in ("V.", "V", "C.", "VS.", "VS"):
            left_word, right_word = re.search(r"\S+$", before), re.match(r"\S+", after)
            if not (left_word and right_word and left_word.group(0).strip(".,").isupper() and right_word.group(0).strip(".,").isupper() and (len(right_word.group(0).strip(".,")) > 1 or right_word.group(0) in ("R.", "R"))):
                continue
            if v == "C." and re.search(r"\bS\.$", before) and re.match(r"R\.", after):
                continue        # "Can. S. C. R."
            if v == "C." and not re.match(r"(?:R\b|LA\s|CANADA|LE\s|QUÉBEC|PROCUREUR|MINISTRE|SA\s|COMMISSION|VILLE)", after):
                continue
            if re.search(r"\bM(?:R|S|RS)\.?\s+(?:[\w.]+\s)?\S*$", before):
                continue
        if v in ("c.", "c"):
            token = re.match(r"\S+", after)
            if token is None or _ROMAN.match(token.group(0)) or re.search(r"(?:[,;]|\d|\b(?:S\.?C|S\.?O|R\.?S\.?\w?|Vict|Geo|Edw|Eliz|L\.?C|L\.?R\.?C)\.?)$", before.rstrip()) or not after.lstrip("(\"“«")[:1].isupper() and not re.match(r"(?:la|le|les|l['’])\s?[A-ZÀ-Þ]", after):
                continue
            if v == "c" and not re.match(r"(?:Canada|R\b|La Reine|Québec|Procureur)", after) and not (re.search(r"(?:^|\s)[A-ZÀ-Þ][\w'’.\-]{2,}\)?$", before.rstrip()) and re.match(r"[A-ZÀ-Þ][a-zà-ÿ]{2,}", after)):
                continue
        if v in ("v", "v.") and (_ROMAN.match(re.match(r"\S+", after).group(0)) and not re.match(r"\d{3,}", after)):
            continue
        yield m


def full_name_at(text: str, sep, floor: int = 0, limit: int | None = None) -> Name | None:
    left = left_party(text, sep.start(), floor)
    if left is None:
        return None
    right = right_party(text, sep.end(), limit)
    if right is None:
        return None
    l, r = text[left[0] : left[1]], text[right[0] : right[1]]
    return Name(left[0], right[1], text[left[0] : right[1]], "v", " ".join(l.split()), " ".join(r.split()))


_RE_BEFORE = re.compile(r"(?P<lead>\b(?:In\s+[Rr]e|in\s+re|IN\s+RE|Re|RE|Reference\s+(?:[Rr]e|as\s+to|concerning|respecting)|Renvoi\s*(?:(?:relatif\s+(?:à|au|aux)|sur|:|concernant)(?:\s+(?:la|le|les)(?=\s)|\s+l['’])?)?|Ex\s+[Pp]arte|In\s+the\s+[Mm]atter\s+of|Dans\s+l['’]affaire\s+(?:de|du))\b:?\s+)(?P<party>[\"“(]?[A-Z0-9][^;\[\]\n]{1,170}?)$")
_RE_AFTER = re.compile(r"(?P<party>(?:[A-Z][\w.'’&\-]*,?\s+(?:(?:of|and|the|de|du|des|la|le|et|&|for)\s+)*){1,12})\((?:Re|RE|re|In re)\)$")
_RE_COMMA = re.compile(r"(?P<party>(?:[A-Z][\w.'’&\-]*\s+){0,7}[A-Z][\w.'’&\-]*),\s+(?:Re|In re|\(Re\)|re)$")
_LINK_WORDS = re.compile(r"(?:,?\s*(?:\(\s*)?(?:now\s+)?(?:reported|recorded|indexed|published|unreported|cited|publiée?|rapportée?)\s*(?:as|at|in|sub nom\.?|à|dans|decision)?\s*[:,]?|,?\s*(?:Court\s+)?(?:File|Docket|Action|Appeal)\s*(?:Nos?\.?|Number|No)?:?|,?\s*(?:neutral\s+citation\s*:?)|,?\s*dossiers?\s*(?:no|n°)?\.?)\s*$", re.I)
_TRAIL_DATE = re.compile(r"[,\s]*\(?\s*(?:(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+\w{3,9}\.?\s+\d{4})\)?[\s,;]*$")
_NOTE_MARK = re.compile(r"\s*(?:\[\d{1,3}\]|\((?:supra|above)\)|,?\s*supra|,?\s*above)[\s,]*$")
NOT_ONE_NAME = {
    "act", "code", "charter", "convention", "regulations", "regulation", "rules", "rule", "court", "canada", "tribunal", "board", "commission", "minister", "ontario", "quebec", "québec", "alberta", "manitoba", "appeal", "appeals", "schedule", "section", "constitution", "parliament", "crown", "division", "canlii", "decision",
    "part", "article", "applicant", "respondent", "plaintiff", "defendant", "appellant", "judge", "justice", "reasons", "toronto", "ottawa", "montreal", "montréal", "vancouver", "calgary", "edmonton", "winnipeg", "halifax", "ibid", "supra", "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december", "guidelines", "policy", "manual", "vol",
    "judgment", "order", "citation", "reference", "no", "scc", "fca", "fc", "fct", "canadian", "english", "federal", "supreme", "exchequer", "privy", "council", "house", "lords", "statutes", "headnote", "held", "vict", "geo", "united", "states", "law", "laws", "review", "journal", "evidence", "edition", "ed", "toronto:", "carswell", "butterworths",
}


# Words between a party and the number that belong to the name: no new sentence, no other case, no verb, no pointer to another place.
_RUNS_ON = re.compile(
    r"(?!\s*,?\s*(?:and(?!\s+(?:others|another|The\s+[A-Z][\w.]*)\b)|et(?!\s+al\b)|or|ou|aff|rev|conf|inf)\b)(?!\s*;)(?:(?!;|\?|\bv\b|\bc\.\s|\bvs\b|(?<=[a-zé]{3})\.\s+[A-Z][a-z]+\s|(?i:\b(?:was|were|is|are|has|had|have|held|holds|said|says|states?|stated|that|which|who|where|when|this|these|those|he|she|it|they|we|i|"
    r"cited|citing|following|followed|follows|applied|applying|approved|affirmed|affirming|reversed|overruled|distinguished|referred|see|also|judgments?|decisions?|decided|paragraphs?|paras?|pages?|pp|supra|above|note|quoted|ibid|"
    r"case|cases|between|because|before|after|if|but|not|to|as|from|est|sont|dans|où|que|qui|cité|citée|voir|juge|arrêt|affaire|précité|précitée|selon|ainsi|aussi)\b))[^\[\]]){1,170}"
)
_GAP_NUMBER = re.compile(r"\d{1,4}\s+[A-Z][\w.&\s]{0,14}\s*\d|\b(?:1[6-9]|20)\d\d\b(?!\)?\s*(?:Inc|Ltd|Lt[ée]e|Limited|Co\b))|\bNos?\.\s*\d{3}|\bunreported\b|\d-\d")


def name_before(text: str, end: int, floor: int = 0) -> Name | None:
    """The case name printed right before the number that starts at ``end``."""
    lo = max(floor, end - 330)
    pre = text[lo:end]
    stripped = pre.rstrip(" \u00a0\n,([:–—-")
    for _ in range(3):
        m = _LINK_WORDS.search(stripped) or _TRAIL_DATE.search(stripped) or _NOTE_MARK.search(stripped)
        if m is None or m.start() == 0:
            break
        stripped = stripped[: m.start()].rstrip(" \u00a0\n,([:")
    if not stripped:
        return None
    stop = lo + len(stripped)
    gap = text[stop:end]
    if gap.count("\n") > 1 or "\n" in gap and text[stop - 1 : stop] in ".;:":
        return None
    stray_dot = False
    if stripped[-1] in ".;:?!" and not _is_abbreviation(re.search(r"\S+$", stripped).group(0)):
        if stripped[-1] != "." or len(gap) > 2:
            return None
        stray_dot = True        # "Lemay v. The King. [1952] 1 S.C.R. 232": believed only when a full name ends right here
        stripped, stop = stripped[:-1], stop - 1
    seps = [m for m in separators(pre[: len(stripped) + 1] + " x") if m.end() < len(stripped)]
    if seps:
        last = seps[-1]
        right = right_party(text, lo + last.end(), stop)
        if right is not None and text[right[1] : stop].strip(" \u00a0\n,.\"”»)’'*") == "":
            left = left_party(text, lo + last.start(), floor)
            if left is not None:
                return Name(left[0], right[1], text[left[0] : right[1]], "v", " ".join(text[left[0] : left[1]].split()), " ".join(text[right[0] : right[1]].split()))
        # "National Automobile, Aerospace, Transportation and General Workers Union of Canada, [1997]": the party runs on to the number
        gap = text[right[1] : stop] if right is not None else ""
        if gap and len(gap) <= 170 and gap.count("\n") < 2 and _RUNS_ON.fullmatch(gap):
            left = left_party(text, lo + last.start(), floor)
            if left is not None:
                whole = not _GAP_NUMBER.search(gap)
                e = stop if whole else right[1]
                return Name(left[0], e, text[left[0] : e], "v", " ".join(text[left[0] : left[1]].split()), " ".join(text[right[0] : e].split()))
        # "Baker v. Canada (Minister), supra note 3, [1999]": name kept when only a short alias or court sits between
        if right is not None and len(text[right[1] : stop]) <= 40 and re.fullmatch(r"[\s,]*(?:\([^()]{1,36}\)|\[[^\[\]]{1,36}\])[\s,]*", text[right[1] : stop]):
            left = left_party(text, lo + last.start(), floor)
            if left is not None:
                return Name(left[0], right[1], text[left[0] : right[1]], "v", " ".join(text[left[0] : left[1]].split()), " ".join(text[right[0] : right[1]].split()))
    if stray_dot:
        return None
    sentence = stripped[max(stripped.rfind("\n"), stripped.rfind("; "), stripped.rfind("? ")) + 1 :]
    base = stop - len(sentence)
    leads = list(re.finditer(r"\b(?:In\s+[Rr]e|in\s+re|IN\s+RE|Re|RE|Reference\s+(?:[Rr]e|as\s+to|concerning|respecting)|Renvoi\s+(?:relatif\s+(?:à|au|aux)|sur|:|concernant)|Ex\s+[Pp]arte|In\s+the\s+[Mm]atter\s+of|Dans\s+l['’]affaire\s+(?:de|du))\b:?\s+(?=[\"“(]?(?:(?:the|la|le|les)\s|l['’])?[A-ZÉ0-9]|(?:(?<=à )|(?<=au )|(?<=aux )|(?<=sur ))(?:(?:la|le|les)\s|l['’])?\w)", sentence))
    if leads:
        m = leads[-1]
        for earlier in leads[:-1]:   # "In re Smith, Ex parte Jones"
            if m.start() - earlier.start() < 60 and not re.search(r"\.\s", re.sub(r"\b\w{1,4}\.", "", sentence[earlier.start() : m.start()])):
                m = earlier
                break
        party = sentence[m.end() :]
        long_title = m.group(0).startswith(("Reference", "Renvoi", "In the"))
        if len(party) <= (190 if long_title else 110) and not re.search(r"(?<!\b[A-Z])(?<!\b(?:No|Co|St))(?<!\b(?:Ltd|Inc|Ont|Alt))\.\s+[A-Z]", party) and (long_title or not re.search(r"\s(?!of\b|and\b|the\b|for\b|de\b|du\b|des\b|la\b|le\b|les\b|et\b|ex\b|parte\b|to\b|in\b|re\b|v\b|by\b|al\b|on\b)[a-z]{2,}", party)):
            s = base + m.start()
            return Name(s, stop, text[s:stop], "re", " ".join(party.split()))
    m = _RE_AFTER.search(sentence) or _RE_COMMA.search(sentence)
    if m:
        span = left_party(text, base + m.end("party"), max(floor, base))
        if span:
            party = " ".join(text[span[0] : span[1]].split()).rstrip(",")
            return Name(span[0], stop, text[span[0] : stop], "re", party)
    if text[stop : stop + 1] and not re.match(r"[\s\u00a0]*(?:,|\(|\[|:)", text[stop:end + 1]):
        # "Vavilov 2019 SCC 65" without a comma is still a name when it follows a signal word
        if not re.search(r"\b(?:in|see|per|following|also|and|or|dans|voir|both)\s+[A-Z][\w'’\-]+$", stripped):
            return None
    if re.match(r"\s*,?\s*\((?!\d{4}\)|\[)", text[stop : end + 8]) and not re.search(r"\b(?:in|see|per|following|dans|voir)\s+[A-Z][\w'’\-]+$", stripped):
        return None   # "the Plan (2008 FC 624)"
    span = left_party(text, stop, floor)
    if span is None or _JUDGE_BEFORE.search(text[max(0, span[0] - 40) : span[0]]):
        return None
    words = text[span[0] : span[1]]
    toks = [t for t in re.split(r"\s+", words) if t]
    plain = [re.sub(r"[^\w'’\-]", "", t).casefold() for t in toks]
    if not plain or len(toks) > 6 or len(words) < 3 or all(p in NOT_ONE_NAME or p in CONNECTORS or not p for p in plain) or plain[-1] in NOT_ONE_NAME and (len(plain) < 3 or plain[-1] in ("act", "code", "court", "board", "regulations", "rules", "appeal", "appeals", "section", "tribunal", "division", "decision", "judgment")) or plain[0] in ("section", "rule", "article", "part", "schedule", "chapter", "exhibit", "tab") or any(p in ("act", "code", "regulations", "rules", "charter", "loi", "règlement") for p in plain):
        return None
    if re.fullmatch(r"[A-Z]{2,5}\.?", words) and words not in ("CUPE", "RJR", "NTI", "CCR", "MNR"):
        return None
    if _NOT_A_SHORT_NAME.search(words):
        return None
    if len(toks) == 1 and not re.search(r"\b(?:in|see|per|following|applying|citing|dans|voir)\s+[\"“(]?$", text[max(0, span[0] - 14) : span[0]]) and re.search(rf"(?<![\w’'\-]){re.escape(words.strip('.,').lower())}s?(?![\w’'\-])", text):
        return None     # "the Plan, 2006 ONCA ...": an ordinary word of this decision
    return Name(span[0], span[1], words, "short", " ".join(words.split()))


# A court, a judge, a tribunal or a heading before the number is not the name of the case: "A. Ontario Superior Court of Justice, 2016 ONSC 1".
_NOT_A_SHORT_NAME = re.compile(
    r"[\"”»]$|^\[|^[A-D]\.\s|\b(?:Courts?|Cour|Tribunal|Council|Board|Division|Committees?|Panel|Commission|Collection|Emphasis|Inquiry|Ministers?|SOQUIJ|AZ|TMOB|Expiry|per|Coram|Master|Privy|Right\s+of\s+Canada|Plaintiffs?|Defendants?|Applicants?|Respondents?|Appellants?)\b(?!\s*\((?:Re|Trustee))"
    r"|\b(?:J|JJ|C\.J|J\.A|JJ\.A|C\.J\.\w|J\.C\.Q|A\.C\.J|J\.T\.C\.C|C\.J\.S\.C|C\.C\.Q|R\.S\.\w|S\.\w)\.?\)?$"
)
_JUDGE_BEFORE = re.compile(r"\b(?:Justices?|Judges?|[Jj]uges?|Prothonotary|Protonotaire|Madame|Madam|Mr\.?|Ms\.?|Mrs\.?|Mme|M\.|Lord|Dr\.?)\s+(?:[A-Z][\w.'’\-]*\s+)?$")      # "Mr. Justice Gibson, 2004 FC 597"


_FREE_RE = re.compile(r"\b(?:In\s+[Rr]e|in\s+re|(?<![Ii]n )Re|Ex\s+[Pp]arte)\s+(?P<party>(?:[A-Z][\w'’&\-]*\.?(?:\s+(?:(?:of|and|the|de|du|la|le|et|&)\s+)?(?=[A-Z&]))?){1,7})|(?P<after>(?:[A-Z][\w'’&\-]*\.?\s+(?:(?:of|and|the|de|du|la|le|et|&)\s+)?){1,7})\((?:Re|RE|In re)\)|\b(?P<ref>(?:Reference\s+re|Renvoi\s+relatif\s+(?:à|au|aux))\s+[A-Z][^,.;:\[\]()\n]{4,110}(?:\([^()\n]{2,30}\))?)")


def free_names(text: str, taken) -> list[Name]:
    """Names printed without a number: "Tulk v. Moxhay", "In re Sproule", "Smith (Re)". ``taken(start, end)`` says a span is used."""
    out: list[Name] = []
    floor = 0
    for sep in separators(text):
        if taken(sep.start(), sep.end()):
            continue
        name = full_name_at(text, sep, floor)
        if name is None or taken(name.start, name.end):
            continue
        out.append(name)
        floor = name.end
    spans = [(n.start, n.end) for n in out]
    for m in _FREE_RE.finditer(text):
        s, e = m.start(), m.end()
        if m.group("after"):
            span = left_party(text, m.end("after"), 0)
            if span is None:
                continue
            s = span[0]
            party = " ".join(text[span[0] : span[1]].split())
        else:
            party = " ".join((m.group("party") or re.sub(r"^\S+\s+(?:re|relatif\s+\S+)\s+", "", m.group("ref"))).split())
        if taken(s, e) or any(a < e and s < b for a, b in spans):
            continue
        if party.casefold().split(" ")[0] in ("the", "judicial", "application", "applicant", "your", "my", "our", "a", "examination", "costs", "issue", "certified"):
            continue
        end = e
        while end > s and text[end - 1] in " ,\n":
            end -= 1
        if text[end - 1] == "." and not _is_abbreviation(re.search(r"\S+$", text[s:end]).group(0)):
            end -= 1
        out.append(Name(s, end, text[s:end], "re", party))
    out.sort(key=lambda n: n.start)
    return out
