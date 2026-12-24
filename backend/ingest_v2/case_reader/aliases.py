"""Which short names a case can go by, and whether two printed names are the same case (pure Python)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from .known import known_short_names

_STOP = {
    "the", "of", "and", "et", "le", "la", "les", "l", "d", "de", "du", "des", "inc", "ltd", "ld", "ltee", "limitee", "corp", "corporation", "limited", "llp", "ulc", "lp", "co", "cos", "company", "cie", "compagnie", "al", "re", "ex", "rel", "in", "on", "for", "v", "vs", "c", "a", "an", "to", "ux", "vir", "uxor", "incorporated", "plc", "llc", "gmbh", "sa", "ag", "nv", "parte", "or", "no", "jr", "sr",
    "reference", "renvoi", "matter", "relatif", "aux", "au", "messrs", "mr", "mrs", "ms", "dr",
}
GENERIC = {
    "canada", "canadian", "minister", "ministre", "citizenship", "immigration", "immigrant", "attorney", "general", "solicitor", "public", "safety", "emergency", "preparedness", "national", "revenue", "mci", "ag", "agency", "border", "services", "service", "correctional", "queen", "king", "crown", "r", "reg", "regina", "rex", "reine", "roi", "sa", "majeste", "majesty",
    "citoyennete", "procureur", "ministry", "department", "refugee", "refugees", "protection", "board", "her", "his", "mcpi", "mps", "psep", "mpsep", "minist", "employment", "mei", "ministere", "securite", "publique", "protection", "civile", "deputy", "sous", "customs", "excise", "human", "resources", "development", "director", "directeur", "commissioner", "commissaire", "patents", "patent", "competition",
    "rcmp", "royal", "mounted", "police", "tribunal", "commission", "council", "conseil", "government", "gouvernement", "province", "ontario", "quebec", "alberta", "british", "columbia", "manitoba", "saskatchewan", "nova", "scotia", "brunswick", "newfoundland", "labrador", "yukon", "territories", "northwest", "nunavut", "prince", "edward", "island", "state", "united", "states", "america", "kingdom",
    "secretary", "home", "health", "labour", "transport", "justice", "finance", "fisheries", "oceans", "agriculture", "environment", "indian", "affairs", "northern", "defence", "industry", "treasury", "affaires", "etrangeres", "foreign", "international", "trade", "commerce", "multiculturalism", "social", "security", "city", "ville", "town", "municipality", "district", "county", "township", "village", "corporation",
    "bank", "banque", "union", "association", "society", "federal", "court", "chief", "officer", "agent", "information", "privacy", "access", "tax", "taxation", "assessment", "appeal", "registrar", "governor", "commons", "house", "parliament", "senate", "language", "official", "languages", "trustee", "estate", "succession", "local", "school", "university", "hospital", "first", "nation", "nations", "band",
    "people", "persons", "person", "director", "prosecutions", "penal", "criminal", "superintendent", "warden", "institution", "penitentiary", "parole", "alliance", "workers", "group", "holdings", "trust", "industries", "company", "systems", "technologies", "foods", "products", "enterprises", "investments", "energy", "resources", "management", "marine", "shipping", "lines", "railway", "insurance", "assurance", "life", "motor", "motors", "oil", "gas", "power", "electric", "telephone", "paper", "steel", "mines", "mining", "construction",
}
# The Crown, its ministers and its places: a party made only of these can never be a short name.
CROWN = GENERIC - {
    "bank", "banque", "union", "association", "society", "alliance", "workers", "group", "holdings", "trust", "industries", "company", "systems", "technologies", "foods", "products", "enterprises", "investments", "energy", "resources", "management", "marine", "shipping", "lines", "railway", "insurance", "assurance", "life", "motor", "motors", "oil", "gas", "power",
    "electric", "telephone", "paper", "steel", "mines", "mining", "construction", "general", "royal", "university", "hospital", "school", "nation", "nations", "band", "home", "city", "ville", "town", "county", "township", "village", "people", "persons",
}
_ABBREV = {"assn": "association", "assoc": "association", "bros": "brothers", "st": "saint", "ste": "sainte", "intl": "international", "int'l": "international", "ry": "railway", "rly": "railway", "rwy": "railway", "mfg": "manufacturing", "ins": "insurance", "univ": "university", "hosp": "hospital", "dept": "department", "govt": "government", "gen": "general", "atty": "attorney", "att": "attorney", "min": "minister", "commr": "commissioner", "que": "quebec", "ont": "ontario", "alta": "alberta", "sask": "saskatchewan", "man": "manitoba"}
_SUFFIX_RE = re.compile(r",?\s+(?:Ltd|Ld|Inc|Limited|Incorporated|LLP|L\.L\.P|LLC|LP|L\.P|ULC|Corp|Corporation|Co|Company|Lt[ée]e|Limit[ée]e|S\.A(?:\.R\.L)?|GmbH|plc|PLC|N\.V|A\.G|AG|SA|et\s+al|and\s+Others|and\s+[Aa]nother|Jr|Sr)\b\.?", re.U)
_PAREN = re.compile(r"\s*\([^()]*(?:\([^()]*\)[^()]*)?\)")


@lru_cache(maxsize=200_000)
def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return s.replace("’", "'").replace("‘", "'")


@lru_cache(maxsize=200_000)
def _words(name: str) -> frozenset:
    out = set()
    for t in re.split(r"[^\w']+", re.sub(r"\b([a-z])\.(?=[a-z]\.)", r"\1", fold(name))):
        t = t.strip("'")
        t = t[:-2] if t.endswith("'s") else t
        t = _ABBREV.get(t, t)
        if t and t not in _STOP and not (len(t) == 1 and not t.isdigit()):
            out.add(t)
    return frozenset(out)


def party_words(name: str) -> frozenset:
    """The words that say which case it is: no "the", no "Ltd.", no Crown or department words."""
    got = frozenset(w for w in _words(name) if w not in GENERIC)
    if not got and (_words(name) - CROWN) and len(_words(name)) >= 2 and not re.match(r"(?i)\W*(?:canada|r\b|the (?:queen|king)|minister|attorney|procureur|ministre|solicitor|director|deputy|commissioner)", name or ""):
        got = _words(name)   # "General Motors of Canada": ordinary words, but not the Crown
    if not got:   # "X v. Canada", "M. (C.A.)": initials are all there is
        flat = re.sub(r"[^a-z]", "", fold(name)) if re.fullmatch(r"\W*(?:[A-Z]\W*){1,6}", name or "") else ""
        if flat and flat not in ("r", "ag", "mci", "mei", "mnr", "hmq", "sa"):
            return frozenset({flat})
    return got


@dataclass(frozen=True)
class Party:
    full: str
    words: frozenset


def split_title(title: str) -> list[str]:
    return [p.strip() for p in re.split(r"\s+(?:v\.?|c\.|vs\.?|V\.|VS\.?)\s+", title or "") if p.strip()]


def title_parties(title: str | None) -> list[Party]:
    out = []
    for p in split_title(title or ""):
        plain = _SUFFIX_RE.sub("", _PAREN.sub("", p)).strip(" ,.")
        out.append(Party(plain, party_words(p)))
    return out


def _near(a: str, b: str) -> bool:
    """One letter apart, in a word long enough for that to be a misprint."""
    if a == b:
        return True
    if min(len(a), len(b)) < 6 or abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return a[i + 1 :] == b[i + 1 :] or a[i:] == b[i + 1 :] or a[i + 1 :] == b[i:]


def _side(a: frozenset, b: frozenset) -> bool | None:
    """Same party? None when neither side says anything specific ("Canada" and "Minister of Immigration")."""
    if not a and not b:
        return None
    if not a or not b:
        return False
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    hits = sum(1 for w in small if w in big or any(_near(w, x) for x in big))
    return hits == len(small) or hits >= 2 and hits / len(small) >= 0.6


_GOVERNMENT = re.compile(r"(?i)\W*(?:the\s+)?(?:province\s+of\s+)?(alberta|british\s+columbia|manitoba|new\s+brunswick|newfoundland|nova\s+scotia|nunavut|ontario|prince\s+edward\s+island|qu[eé]bec|saskatchewan|yukon|canada)\b(?!\s+[A-Z][a-z])")


def other_government(a: str, b: str) -> bool:
    """"Alberta" and "Manitoba (Attorney General)" are two parties, although neither has a word of its own."""
    x, y = _GOVERNMENT.match(a or ""), _GOVERNMENT.match(b or "")
    return bool(x and y) and fold(" ".join(x.group(1).split())) != fold(" ".join(y.group(1).split()))


def _same(l1: str, r1: str, l2: str, r2: str) -> bool:
    a, b, c, d = party_words(l1), party_words(r1), party_words(l2), party_words(r2)
    for x, y, left2, right2 in ((c, d, l2, r2), (d, c, r2, l2)):
        if other_government(l1, left2) or other_government(r1, right2):
            continue
        left, right = _side(a, x), _side(b, y)
        if left is None and right is None:
            continue
        if left is not False and right is not False:
            return True
    if not a and not b and not c and not d:
        return _words(l1) | _words(r1) == _words(l2) | _words(r2)
    return False


def same_parties(name, authority, _a=None) -> bool:
    """Is this printed name the authority's name?"""
    if name.style == "v":
        if authority.style == "v":
            return _same(name.left, name.right, authority.left, authority.right)
        if authority.style == "short":
            w = party_words(authority.name or "")
            return bool(w) and (w <= party_words(name.left) or w <= party_words(name.right))
        return False
    w, x = party_words(name.left or name.text), party_words(authority.left or authority.name or "")
    if authority.style == "v":
        return False
    return bool(w) and bool(x) and (w <= x or x <= w)


_CROWN_START = re.compile(r"(?i)\W*(?:the\s+|la\s+|le\s+)?(?:canada|r\b|regina|rex|queen|king|reine|roi|crown|(?:her|his|sa)\s+maj|minist|attorney|procureur|a\.?g\b|p\.?g\b|solicitor|commissioner|deputy|director)")


def _blank_side(a: str, b: str) -> bool:
    """One of two printings of a party leaves out the words that tell more: "Canada" for "Canada (Prime Minister)", "Nova" for "Nova Chemicals Corporation"."""
    if party_words(a) and party_words(b):
        return False
    if _CROWN_START.match(a) and _CROWN_START.match(b):
        return True
    first = [re.findall(r"[^\W_]+", re.sub(r"^\W*(?:the|la|le|les)\s", "", fold(x)))[:1] for x in (a, b)]
    return bool(first[0]) and first[0] == first[1]


def shorter_name(name, authority) -> bool:
    """Is this full name a shorter printing of the authority's name ("Stevens v. Canada" for "Stevens v. Canada (Prime Minister)"), or one the
    decision itself gave it ("hereinafter Sparling v. Quebec")? Looser than same_parties: used only when one case alone fits."""
    if name.style != "v" or authority.style != "v":
        return False
    for alias in authority.aliases:
        sides = split_title(alias)
        if len(sides) == 2 and [fold(x) for x in sides] == [fold(name.left), fold(name.right)]:
            return True
    for l, r in ((authority.left, authority.right), (authority.right, authority.left)):
        a, b = _side(party_words(name.left), party_words(l)), _side(party_words(name.right), party_words(r))
        if other_government(name.left, l) or other_government(name.right, r):
            continue
        if (a or a is None or _blank_side(name.left, l)) and (b or b is None or _blank_side(name.right, r)) and (a or b):
            return True
    return False


def own_party_names(name, own: list[Party]) -> bool:
    """Is this name just the decision's own title?"""
    if len(own) < 2:
        return False
    a, b = party_words(name.left), party_words(name.right)
    c, d = own[0].words, own[-1].words
    for x, y in ((c, d), (d, c)):
        left, right = _side(a, x), _side(b, y)
        if (left or right) and left is not False and right is not False:
            return True
    return False


_TRADE_NAME = re.compile(r"\s\((?P<n>[A-ZÀ-Þ][\w'’&\-]+(?:\s+[A-ZÀ-Þ][\w'’&\-]+){0,3})\)")
_NOT_TRADE = re.compile(r"\b(?:Re|Trustees?|Estate|Succession|Litigation|Guardian|Next|Friend|Rural|Municipality|Regional|County|Township|Parish|City|Town|Village|Receiver|Liquidator|Local|Division|Department|Office|Region|Western|Eastern|Northern|Southern|Toronto|Montreal|Montréal|Vancouver|Calgary|Edmonton|Ottawa|Hamilton|London|Halifax|Winnipeg|Regina|Metropolitan|Greater|North|South|East|West|USA|US|UK|Overseas|Bermuda|International|Quebec|Québec|Europe|Asia|Committee|Commission|Congregation|Tribunal|Board|Council|Court|Panel|Division)\b|^(?:No|Nos)\b|^(?:CITT|CHRT|CIRB|CRTC|TCC|PSLREB|PSLRB|PSSRB|CLRB|OLRB|IRB|IAD|RAD|RPD|CTA|NEB|CRA|CBSA|RCMP|MCI|MPSEP|FIFRA|HMQ)$")
_TOKEN = re.compile(r"[^\s,]+")
_NOT_ALONE = {
    "the", "in", "re", "ex", "parte", "st", "st.", "ste", "ste.", "new", "north", "south", "east", "west", "city", "town", "van", "von", "de", "la", "le", "du", "des", "les", "del", "al", "el", "mr", "mr.", "john", "james", "william", "george", "robert", "thomas", "charles", "david", "michael", "paul", "peter", "mary", "act", "code",
    "great", "grand", "old", "general", "first", "second", "american", "national", "canada", "canadian", "atlantic", "pacific", "western", "eastern", "northern", "southern", "central", "association", "company", "hotel", "church", "saint", "holy", "united", "imperial", "standard", "universal", "global", "dominion", "imm", "id", "ii", "iii", "iv", "jr", "sr", "co", "bros", "sons",
}


# An office, a court, a law or a common noun: even as one side of a case name it is not what the case is called ("the Board" is the board).
_NEVER_ALONE = re.compile(
    r"(?i)^(?:the\s+)?(?:national\s+energy\s+|department\s+of\s+|copyright\s+|labou?r\s+relations\s+|parole\s+|tax\s+|federal\s+|appeal\s+|general\s+|immigration\s+|refugee\s+(?:protection\s+)?|band\s+|city\s+|town\s+|prime\s+|human\s+rights\s+|first\s+|supreme\s+|superior\s+|divisional\s+|anti-dumping\s+)?"
    r"(?:boards?|syndicat|commission\s+scolaire|ville|tribunal|committees?|commission(?:er)?|councils?|court|division|panel|plan|charter|administrator|indians?|minist(?:er|re|ry|ers)|employers?|employees?|union|catholics?|nations?|guidelines?|by-laws?|section|company|bank|agency|department|directors?|officers?|governor|parliament|legislature|police|crown|province|government|trustee|register|registrar|applicants?|respondents?|appellants?|plaintiffs?|defendants?|act|rad|rpd|iad|irb|irpa|irpr|lipr|sar|spr|sai|agc|pgc|fca|scc|fct|tcc|onca|bcca|caf|csc|qcca|abca|cra|arc|cic|cbsa|asfc|csis|rcmp|prra|c\.?c\.?q\.?|c\.?c\.?|dp4|u\.?s\.?|u\.?s\.?a\.?|canada|ontario|quebec|québec|leave\s+court|ca\s+leave\s+court|creation|umpire|jcpc|u\.?k\.?|adjudicator|arbitrator|canlii|judge|chief\s+justice)$")


def never_alone(words: str) -> bool:
    return bool(_NEVER_ALONE.match(words.strip(" .,'’s") if words.endswith(("’s", "'s")) else words.strip(" .,"))) or bool(re.search(r"(?i)\b(?:Act|Regulations?|Code|Convention)$", words))


def party_aliases(authority) -> list[tuple[str, str]]:
    """Short names of one authority: [(words, "declared" | "strong" | "medium" | "weak")]."""
    out: dict[str, str] = {}
    rank = {"weak": 0, "medium": 1, "strong": 2, "declared": 3}

    def add(words: str, how: str) -> None:
        words = " ".join(words.split())
        if not words.endswith(")") or words.count("(") != words.count(")"):
            words = words.strip(" ,;:'’\"“”()")
            words = words if re.search(r"\.\w{1,2}\.$", words) else words.rstrip(".")
        if words in _TWO_LETTERS:
            out.setdefault(words, "weak")       # "R. v. Vu"
            return
        if len(words) < 3 or not words[:1].isupper() and not words[:1].isdigit():
            return
        if how != "declared" and never_alone(words):
            return
        if rank[how] > rank.get(out.get(words, "weak"), -1) or words not in out:
            out[words] = how

    for alias in authority.aliases:
        out[" ".join(re.sub(r"^[Tt]he\s+", "", alias).split())] = "declared"
        plain = re.sub(r"\s+(?:case|decision|Case|Decision)$", "", alias)
        add(plain, "declared")
    seen = set()
    for printed in authority.names[:4]:
        if printed in seen:
            continue
        seen.add(printed)
        parties = split_title(printed)
        if len(parties) >= 2:
            sides = [parties[0], parties[-1]]
        elif re.match(r"(?:Reference|Renvoi)\b", printed):
            body = re.sub(r"^(?:Reference\s+(?:re|as to)|Renvoi\s+(?:relatif\s+(?:à|au|aux)|sur|:)?)\s*:?\s*", "", _PAREN.sub("", printed))
            add(body, "medium")
            for w in re.findall(r"[A-ZÀ-Þ][\w'’\-]+(?:\s+[A-ZÀ-Þ][\w'’\-]+){0,3}", body):
                if party_words(w) or len(w.split()) > 1:
                    add(f"{w} Reference", "strong")
            continue
        else:
            sides = [re.sub(r"^(?:In\s+[Rr]e|Re|RE|Ex\s+[Pp]arte|IN RE)\b:?\s+|\s*\((?:Re|RE|In re)\)|,\s+(?:Re|In re)$", "", printed)]
            if authority.style == "short":
                add(sides[0], "strong" if printed in known_short_names() else "medium")
        for side in sides:
            _side_aliases(side, add, single=len(sides) == 1)
            school = re.match(r"(?:The\s+)?(?:Board\s+of\s+)?Governors\s+of\s+(?:the\s+)?([A-ZÀ-Þ].+)$", side)
            if school and party_words(school.group(1)):
                add(school.group(1), "strong")      # "Board of Governors of Olds College"
            trade = _TRADE_NAME.search(side)
            if trade and party_words(side[: trade.start()]) and party_words(trade.group("n")) and not _NOT_TRADE.search(trade.group("n")):
                add(trade.group("n"), "strong")     # "Canadian Copyright Licensing Agency (Access Copyright)"
    return list(out.items())


def lone_surname(words: str, authority) -> bool:
    """Is this the last name of the one person the case is about ("R. v. Dunn", "Kachi v. Canada"), not a company, a place or initials?"""
    if authority.style != "v" or not re.fullmatch(r"[A-ZÀ-Þ][a-zà-ÿ]+(?:[-'’][A-ZÀ-Þ]?[a-zà-ÿ]+)?|(?:Mc|Mac|O['’]|D['’]|De|Le)[A-ZÀ-Þ][a-zà-ÿ]+", words):
        return False
    for side, other in ((authority.left, authority.right), (authority.right, authority.left)):
        plain = re.sub(r"\s+et\s+(?:al|ux|vir)\.?.*$", "", side or "")
        tokens = _TOKEN.findall(plain)
        if tokens and tokens[-1].strip(".") == words and len(tokens) <= 3 and "(" not in plain and not _SUFFIX_RE.search(" " + plain) and not party_words(other or "") and _AGAINST_A_PERSON.match(other or "") and all(re.fullmatch(r"[A-ZÀ-Þ][\w'’.\-]*", t) for t in tokens):
            return len(tokens) > 1 or not _PLACE.fullmatch(words)
    return False


# the other side of a criminal, refugee or immigration case: the first side is a person, not a company
_AGAINST_A_PERSON = re.compile(r"(?i)\W*(?:R\.?$|Regina\b|Rex\b|(?:the\s+|la\s+|le\s+|(?:her|his)\s+majesty\s+the\s+)?(?:queen|king|reine|roi)$|.*\b(?:citizenship|citoyennet[ée]|immigration|public\s+safety|s[ée]curit[ée]\s+publique|M\.?C\.?I|M\.?P\.?S\.?E\.?P|M\.?E\.?I)\b|(?:deputy\s+)?attorney\s+general|(?:canada|alberta|ontario|qu[eé]bec|manitoba|saskatchewan|newfoundland|nova\s+scotia|new\s+brunswick|british\s+columbia)$|canada\s+\((?:attorney\s+general|procureur|(?:national\s+)?revenue|agence\s+du\s+revenu|solicitor\s+general|solliciteur|a\.?g\.?|minister\s+of\s+human\s+resources|human\s+resources|social\s+development|national\s+defen[cs]e))")
_PLACE = re.compile(r"(?i)canada|ontario|quebec|québec|alberta|manitoba|saskatchewan|toronto|montreal|montréal|vancouver|ottawa|halifax|winnipeg|calgary|edmonton|regina|hamilton|victoria|london|israel|china|india|iran|iraq|cuba|haiti|jordan|chad|mali|colombia|mexico|peru|nigeria|kenya|ghana|pakistan|turkey|russia|ukraine|poland|hungary")


_TWO_LETTERS = {"Vu", "Li", "Wu", "Xu", "Yu", "Hu", "Lu", "Ng", "Ly", "Su", "Fu", "Gu", "Ye", "Qi", "Yi", "Ko"}
_BODY_NAME = re.compile(r"\b(?:Council|Association|Society|Federation|Congress|Institute|League|Coalition|Alliance|Union)\b")


def _side_aliases(side: str, add, single: bool) -> None:
    plain = _PAREN.sub("", side)
    plain = re.sub(r"\s+et\s+(?:al|ux|vir)\.?.*$", "", plain)
    company = bool(_SUFFIX_RE.search(" " + plain)) or "&" in plain
    if company and party_words(plain):
        add(re.sub(r"^(?:The|La|Le|Les)\s+", "", plain), "strong")   # "Cinar Corporation"
    plain = _SUFFIX_RE.sub("", plain).strip(" ,.")
    plain = re.sub(r"^(?:The|La|Le|Les)\s+", "", plain)
    if re.fullmatch(r"(?!Canada)[A-ZÀ-Þ][\w. ]+ \((?!Attorney|Procureur|Minister|Ministre)[^()]+\)", side.strip()) and not party_words(plain):
        add(side.strip(), "strong")   # "Alberta (Education)"
        return
    if re.fullmatch(r"[A-Z]{1,2}\.?(?:\s?[A-Z]\.?){0,2}\s?\([A-Z][A-Z.\s]{0,8}\)", side.strip()):
        add(side.strip(), "strong")   # "M. (C.A.)"
        return
    if re.fullmatch(r"(?:[A-Z]\.?\s?){2,5}", side.strip()) and len(re.sub(r"\W", "", side)) >= 2 and party_words(side):
        add(side.strip(), "medium")
        return
    if re.fullmatch(r"[A-ZÀ-Þ][a-zà-ÿ]{3,}", plain) and not party_words(plain) and not never_alone(plain) and not _CROWN_START.match(plain):
        add(plain, "weak")      # "R. v. Power"
        return
    if len(plain.split()) >= 3 and not party_words(plain) and _BODY_NAME.search(plain) and not re.search(r"(?i)\b(?:canada|minister|attorney)\b", plain):
        add(plain, "strong")      # "Canadian Council for Refugees"
        return
    office = re.fullmatch(r"Canada \((?!Attorney|Procureur|Minist|Commission|Department|Secretary|Solicitor|Solliciteur|Governor)([A-ZÀ-Þ][\w'’\-]+(?:\s+[A-ZÀ-Þ][\w'’\-]+){1,4})\)", side.strip())
    if office:
        add(office.group(1), "weak")      # "Canada (Chief Pensions Advocate)"
    if not plain or not party_words(plain):
        # "Canada (Attorney General) v. Canada (Human Rights Commission)": nothing in this side names the case
        return
    place = re.search(r"\b(?:City|Town|Village|Municipality|District|Township|County|Corporation|Ville|University)\s+(?:of|de)\s+((?:St|Ste)?\.?\s?[A-ZÀ-Þ][\w'’\-]+(?:\s+[A-ZÀ-Þ][\w'’\-.]+){0,2})$", plain)
    if place and not re.search(r"\bUniversity", place.group(0)) and party_words(place.group(1)):
        add(place.group(1), "strong" if " " in place.group(1) else "weak")      # "City of Sault Ste. Marie"
    tokens = _TOKEN.findall(plain)
    if len(tokens) == 1:
        add(tokens[0], "strong" if len(tokens[0]) > 2 else "weak")
        if "-" in tokens[0]:
            for half in tokens[0].split("-"):
                if len(half) > 2:
                    add(half, "weak")
        return
    if len(tokens) <= 6:
        add(" ".join(tokens), "strong")
    special = [t for t in tokens if party_words(t) and t.casefold().strip(".") not in _NOT_ALONE and t[:1].isupper()]
    looks_company = company or len(party_words(plain)) < len([t for t in tokens if fold(t) not in _STOP]) or len(tokens) > 4 or any(t[:1].islower() and fold(t) not in ("de", "la", "van", "von", "al", "el", "del", "der", "bin", "da") for t in tokens)
    if looks_company:
        for n in range(len(tokens) - 1, 0, -1):
            head = tokens[:n]
            if head[-1].casefold() in ("of", "and", "the", "for", "de", "&", "et", "du", "la", "le", "des"):
                continue
            words = " ".join(head)
            if not party_words(words):
                continue
            if n == 1 and head[0].casefold().strip(".") in _NOT_ALONE:
                continue
            add(words, "strong" if n > 1 or len(head[0]) > 3 else "medium")
        for t in special[1:]:
            add(t, "weak")
        tail = re.search(r"\bof\s+((?:[A-ZÀ-Þ][\w'’\-]+\s+){1,3}[A-ZÀ-Þ][\w'’\-]+)$", plain)
        if tail and party_words(tail.group(1)):
            add(tail.group(1), "weak")      # "Board of Governors of Olds College"
        return
    # a person: "Mavis Baker" goes by the last word, two-part surnames by either
    last = tokens[-1]
    if last.casefold().strip(".") not in _NOT_ALONE and len(last) > 2:
        add(last, "strong")
    for t in special[:-1]:
        add(t, "medium" if len(tokens) == 2 else "weak")
    if len(tokens) > 2:
        add(" ".join(tokens[-2:]), "strong")


_COMMON = set(
    "law hill king queen may best long young black white brown green gray grey rose stone wood field ford church price power small little rich day winter summer north south east west bell hall ward page cook baker butler carter cooper fisher mason miller parker potter smith taylor turner walker weaver wright bishop knight pope judge marshall major sergeant english french scott irish german chance grace hope faith love joy moody sharp short strong swift "
    "wise good goodman newman fox wolf bird fish lamb bull lake rivers bridge gates house street park forest marsh moor heath glen dale mills post cross chase hunt trust bond bank star moon sun sky rice wheat salt reading bath london york halifax hamilton victoria regina windsor kingston sydney perth melbourne ottawa calgary edmonton vancouver toronto winnipeg montreal ontario quebec manitoba alberta china india iran iraq israel jordan chad mali cuba "
    "general reform health schedule general case matter rule rules part parts section council board minister crown commission act code charter convention policy order article notice tribunal member panel officer applicant respondent plaintiff defendant appellant regulations program plan agreement contract patent mark marks work works water land lands road air sea ship ships boat news times press star journal review public private union local central royal imperial standard".split()
)

# Of those, the ones that are far more often a surname than anything else when they stand with a capital letter.
SURNAMES_TOO = frozenset(w.capitalize() for w in "hill young black brown green gray grey rose wood ford church price day cook baker butler carter cooper fisher mason miller parker potter smith taylor turner walker weaver wright bishop knight pope scott good goodman newman fox wolf bird lamb bull marsh moor glen dale mills hunt bond".split())


# Capital letter or not, these are more often something else than a party's name in a judgment.
NOT_A_SURNAME = frozenset("Law May March April June August King Queen White Black Power Church Bank Park Street State Justice Rule Section Board Branch Post Union House Major Constable Best Case Page Field North South East West English French Christian Sun Bill Grace Hope Will Mark Art Bay Lake Church Senate Marshall Judge Temple Ice".split())


class FirstWords:
    """What the rest of this decision says about a short name: is it a person or an ordinary word here?"""

    def __init__(self, text: str, table) -> None:
        self.text = text
        self._person: dict[str, bool] = {}
        self._common: dict[str, bool] = {}
        self.titles: set[str] = set()
        for m in re.finditer(r"\b(?:Mr|Ms|Mrs|Mx|Dr|Mme|Mlle|Miss|Messrs|Madam|Madame|Monsieur|M|Me|Professor|Prof|Justice|Judge|Lord|Constable|Cst|Sgt|Officer|Captain|Inspector)\.?\s+((?:[A-ZÀ-Þ][\w'’\-]*\.?\s+){0,2}[A-ZÀ-Þ][\w'’\-]+)", text):
            for w in m.group(1).split():
                self.titles.add(w.strip(".,"))
        for m in re.finditer(r"\b([A-ZÀ-Þ][\w'’\-]+)(?:,)?\s+(?:JJ?\.?(?:A\.?)?|C\.?J\.?(?:C\.?|A\.?)?)(?=[\s,.:;)])", text):
            self.titles.add(m.group(1))

    def is_person(self, words: str) -> bool:
        return words.split()[-1] in self.titles

    def is_common(self, words: str) -> bool:
        if " " in words:
            return False
        got = self._common.get(words)
        if got is None:
            low = words.casefold()
            got = low in _COMMON or bool(re.search(rf"(?<![\w’'\-]){re.escape(low)}(?![\w’'\-])", self.text))
            self._common[words] = got
        return got
