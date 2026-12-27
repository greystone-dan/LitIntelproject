"""Find every law named in a decision: full titles, unknown titles, short names, generic words ("the Act"), citations and definitions.

Offline and deterministic. A Name says where the words stand and which law they mean when the words alone (or the citation printed right
after them, or the decision's own definition) settle it. "the Act" stays generic: reader.py decides it from the decision's context.
"""

from __future__ import annotations

import bisect
import gzip
import json
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from backend.ingest_v2.lawref import cites, curated, text

DATA = Path(__file__).resolve().parents[3] / "data" / "statute_index" / "law_names.json.gz"

KIND_WORD = r"Acts?|Code|Regulations?|Regs\.?|Rules|Orders?|Charter|Convention|Protocol|Covenant|Declaration|By-?[Ll]aws?|Ordinances?|Treaty|Constitution|Tariff|Agreement"
_KIND = re.compile(r"(?<![\w-])(?:" + KIND_WORD + r"|ACTS?|CODE|REGULATIONS?|RULES|CHARTER|CONVENTION)(?:(?![\w-])|(?=\d{1,2}[;,.\s]))")  # "the Canadian Environmental Assessment Act1;": a footnote number
_CAP = re.compile(r"(?:(?<![A-Za-z\u00c0-\u00ff0-9])|(?<=\bthe))[A-Z\u00c0-\u00dd][A-Za-z\u00c0-\u00ff]*|(?<![\w.,-])1[89]\d\d(?= (?:Convention|Protocol|Geneva|Refugee))")
_COURT_RULES = re.compile(r"(?:Federal|Exchequer|Supreme) Courts?(?: of Canada)? rules")  # "rule 66 of the Exchequer Court rules"; not "the Federal Court rules that ..."
_RULE_OF_THE = re.compile(r"\b[Rr]ules? \d[^.;\n]{0,40} of the $")
_WORD = re.compile(r"[A-Za-z\u00c0-\u00ff0-9]+")
_GAP = re.compile(r" {5,24}|(?:[ '&(),\"/-]|\n(?!\n)|\. (?=\d)|\. (?=Act\b)|\.(?=[A-Z])){0,4}")
_YEAR_AFTER = re.compile(r"(?:,? ?\(?|,? of )((?:1[789]|20)\d\d)(?:-\d\d(?:\d\d)?)*\)?(?![\d(])")

PROVINCES = {
    "ontario": "ON", "quebec": "QC", "british columbia": "BC", "b c": "BC", "bc": "BC", "alberta": "AB", "manitoba": "MB", "saskatchewan": "SK", "nova scotia": "NS", "new brunswick": "NB",
    "newfoundland": "NL", "newfoundland and labrador": "NL", "prince edward island": "PE", "p e i": "PE", "pei": "PE", "yukon": "YT", "northwest territories": "NT", "nunavut": "NU", "ont": "ON", "que": "QC",
    "alta": "AB", "man": "MB", "sask": "SK", "nfld": "NL", "n s": "NS", "n b": "NB", "lower canada": "QC", "upper canada": "ON",
}
PROVINCE_NAMES = {"ON": "Ontario", "QC": "Quebec", "BC": "British Columbia", "AB": "Alberta", "MB": "Manitoba", "SK": "Saskatchewan", "NS": "Nova Scotia", "NB": "New Brunswick",
                  "NL": "Newfoundland and Labrador", "PE": "Prince Edward Island", "YT": "Yukon", "NT": "Northwest Territories", "NU": "Nunavut"}
_PROVINCE_WORD = re.compile(r"\b(?:Ontario|ONTARIO|Qu[eé]bec|QU[EÉ]BEC|British Columbia|BRITISH COLUMBIA|Alberta|ALBERTA|Manitoba|MANITOBA|Saskatchewan|SASKATCHEWAN|Nova Scotia|NOVA SCOTIA|New Brunswick|NEW BRUNSWICK|Newfoundland|NEWFOUNDLAND|Prince Edward Island|PRINCE EDWARD ISLAND|Yukon|Northwest Territories|Nunavut|Lower Canada|Upper Canada|Ont|Que|Alta|Sask|Nfld|Man(?=\.))\b")
FOREIGN = {
    "american", "u s", "us", "united states", "united kingdom", "u k", "uk", "british", "english", "australian", "new zealand", "french", "german", "indian penal", "pakistan", "pakistani", "romanian", "cuban", "israeli",
    "chinese", "russian", "ukrainian", "mexican", "iranian", "turkish", "sri lankan", "nigerian", "hungarian", "polish", "italian", "spanish", "brazilian", "colombian", "jamaican", "irish", "scottish", "dutch", "swiss",
    "india", "india s", "indian citizenship", "indian income", "indian evidence", "indian contract", "indian criminal", "indian passport", "indian companies", "czech", "cuba", "cuba s", "ghana", "ghanaian", "danish", "rwandan", "rwanda", "thai", "malaysian", "china s", "djibouti", "south africa", "south african", "st lucia", "st lucia s", "kenyan", "ugandan", "tanzanian", "afghan",
    "ethiopian", "eritrean", "haitian", "peruvian", "chilean", "argentine", "argentinian", "ecuadorian", "venezuelan", "honduran", "salvadoran", "guatemalan", "nicaraguan", "costa rican", "panamanian", "dominican", "trinidadian", "guyanese", "barbadian",
    "grenadian", "vincentian", "japanese", "korean", "south korean", "north korean", "vietnamese", "philippine", "indonesian", "burmese", "cambodian", "nepalese", "nepali", "bhutanese", "iraqi", "jordanian", "saudi", "kuwaiti", "yemeni", "libyan", "tunisian",
    "moroccan", "sudanese", "somali", "congolese", "cameroonian", "senegalese", "ivorian", "togolese", "guinean", "malian", "angolan", "zimbabwean", "zambian", "namibian", "burundian", "gambian", "liberian", "serbian", "croatian", "bosnian", "kosovar",
    "macedonian", "bulgarian", "slovak", "slovakian", "slovenian", "austrian", "swedish", "norwegian", "finnish", "icelandic", "estonian", "latvian", "lithuanian", "moldovan", "belarusian", "georgian", "armenian", "azerbaijani", "kazakh", "uzbek", "portuguese",
    "maltese", "cypriot", "gold coast",
    "belgian", "greek", "egyptian", "lebanese", "syrian", "algerian", "albanian", "bangladeshi", "bangladesh", "imperial", "california", "new york", "florida", "texas", "delaware", "massachusetts", "hong kong", "singapore",
}
_COUNTRY = re.compile(r"\b(?:India|Indian|Pakistani?|Bangladeshi?|Sri Lankan?|Nigerian?|Kenyan?|Ghana|Ghanaian|Israeli?|Jamaican?|Trinidad|Guyana|Nepal|Nepalese|Bhutan|Tibetan?|Malaysian?|Singapore|Australian?|New Zealand|United Kingdom|British|England|Uganda|Tanzania|Zimbabwe|South African?|Lebanese|Lebanon|Iranian?|Haitian?|Burma|Myanmar)\b")
_ADJ = {"former", "old", "new", "current", "present", "federal", "canadian", "canada", "dominion", "amended", "said", "same", "previous", "then", "revised", "existing", "parliament", "canada's", "proposed", "applicable", "relevant", "governing", "principal", "original", "provincial"}
# "the Special Act", "the Amending Act", "an International Treaty": a role, not a title; which law it is, is not said
_ROLE = {"special", "private", "amendment", "amending", "consolidated", "consolidation", "repealing", "subsequent", "earlier", "later", "respective", "corresponding", "similar", "particular", "international", "peace"}
_ROLE_KIND = {"act", "acts", "statute", "statutes", "treaty", "convention"}
# "the Ontario Act", "an English Act": a law of that place, but not which one. Three of them are also real titles, with their year:
_FOUNDING = {"manitoba act": ("1870", "unknown/manitoba-act-1870"), "alberta act": ("1905", "unknown/alberta-act-1905"), "saskatchewan act": ("1905", "unknown/saskatchewan-act-1905"), "quebec act": ("1774", "unknown/quebec-act-1774")}
_PREFIX = re.compile(r"((?:[A-Z][A-Za-z\u00c0-\u00ff.]*|former|old|new|current|federal|present|previous)(?: (?:and |of )?[A-Z][A-Za-z\u00c0-\u00ff.]*){0,2})(?:'s)? (?:the )?$")
_SUFFIX = re.compile(r" ?(?:\(([A-Z][A-Za-z\u00c0-\u00ff. ]{1,28})\)|of (?:the )?(?:Province of )?(Ontario|Qu[eé]bec|British Columbia|Alberta|Manitoba|Saskatchewan|Nova Scotia|New Brunswick|Newfoundland(?: and Labrador)?|Prince Edward Island|Yukon|the United States|the United Kingdom|Israel|Lower Canada))(?![\w])")

_LEAD = {
    "Every", "Le", "La", "Cette", "My", "His", "Her", "Our", "Your", "He", "She", "It", "We", "They", "There", "Here", "Once", "Until", "After", "Before", "During", "Thus", "Therefore", "Accordingly", "So", "Then",
    "Under", "In", "The", "Section", "Sections", "Subsection", "Pursuant", "See", "While", "Although", "If", "As", "However", "And", "But", "For", "To", "By", "On", "Of", "With", "Since", "When", "Where", "Whether",
    "This", "That", "These", "Both", "Such", "Its", "Their", "An", "A", "Any", "Each", "No", "Rule", "Regarding", "Because", "Unlike", "Like", "Contrary", "According", "Part", "Schedule", "Paragraph", "Whereas", "Does", "Did", "Is",
    "Even", "Thus", "Therefore", "Also", "Then", "From", "At", "Per", "Or", "Nor", "So", "Once", "Until", "Before", "After", "Within", "Through", "Upon", "Our", "His", "Her", "Minister", "Parliament", "Court", "Bill", "First", "Second", "Third",
    "Finally", "Moreover", "Further", "Accordingly", "Consequently", "Having", "Given", "Applying", "Considering", "Violation", "Breach", "Subject", "Re", "Cf", "Also",
}
_OWNERS = {"Applicant", "Applicants", "Respondent", "Plaintiff", "Defendant", "Court", "Board", "Tribunal", "Minister", "Prothonotary", "Judge", "Appellant", "Commission", "Officer", "Today", "Canada", "Parliament"}
_DOC_TITLE = re.compile(r"\b(?:Orders?|Agreements?|Declaration|Protocol|By-?[Ll]aws?|Constitution|Tariff|Proclamation)$")
# "Re B.C. Motor Vehicle Act, [1985] 2 S.C.R. 486", "Reference re ss. 193 and 195.1(1)(c) of the Criminal Code (Man.), [1990] 1 S.C.R. 1123": a case named after a law
_REFERENCE = re.compile(r"\b(?:(?:Reference|REFERENCE|Renvoi)(?: [Rr][Ee]\b:?| relatif \u00e0| sur)?|(?:In )?(?:Re|RE|re)\b:?) (?:(?:the|la|le) |[A-Z][\w.]*\.? ){0,4}(?:(?:ss?\.|[Ss]ections?|art\.) ?\d[^\n;]{0,60} (?:of|de) (?:the |la |le )?)?$")
_REPORTED = re.compile(r"(?: ?\([^()\n]{1,60}\))*(?:, (?:19|20)\d\d)?(?:,? (?:ss?\.|[Ss]ections?|art\.) ?\d[^\n\[;]{0,40})?[,.]? ?(?:\[(?:18|19|20)\d\d\]|\((?:18|19|20)\d\d\),? \d+ [A-Z]|(?:19|20)\d\d [A-Z][A-Za-z]{1,5} \d+\b)")
# "Reference re Securities Act", "Re Residential Tenancies Act, 1979", "Renvoi relatif \u00e0 la Loi ...": the case itself, with or without its citation
_CASE_RE = re.compile(r"(?:\b(?:Reference|reference|REFERENCE) (?:[Rr][Ee]\b:?|respecting) (?:the )?|\b[Rr]envoi relatif (?:\u00e0 (?:la |l')?|aux? ))[\"']?$")
_CASE_SHORT_RE = re.compile(r"(?<!\w )(?:In )?\b(?:Re|RE) [\"']?$|\b(?:In|IN) (?:re|Re|RE) [\"']?$")
_COURT_CODE = r"(?:SCC|CSC|FCA?|CAF|CF|FCT|CFPI|TCC|CCI|ONCA|ONSC|BCCA|BCSC|ABCA|ABQB|ABKB|SKCA|SKQB|MBCA|MBQB|QCCA|QCCS|NBCA|NSCA|NSSC|NLCA|PECA|PESCAD|UKHL|UKSC|UKPC)"
_CASE_CITED = re.compile(r"[\"')]{0,2},? ?(?:\[(?:18|19|20)\d\d\] ?(?:\d ?)?[A-Z]|(?:19|20)\d\d " + _COURT_CODE + r" \d)")
# a regnal year before Confederation: no Act of Canada
_OLD_REIGN = re.compile(r"\b(?:Hen|Car|Charles|Jac|James|Jas|Anne|Mary)|\bW(?:ill?|m|illiam)?\b|(?:Geo|George)\.? ?(?:I{1,3}|IV|[1-4](?!\d))\b|(?:Edw?|Edward)\.? ?(?:I{1,3}|IV|VI?|[1-6](?!\d))\b|\b[12]?\d ?(?:Vict?\b|Victoria)")
_CASE_CITED_YEAR = re.compile(r"[\"')]{0,2} " + _COURT_CODE + r" \d")  # "Securities Act, 2011" + " SCC 66"
# a protocol of an office, a project or the parties, unless its words are those of a treaty
_TREATY_WORDS = re.compile(r"(?i)Convention|Treaty|Covenant|International|United Nations|Suppress|Smuggling|Traffick|Refugee|Economic Relations|Fiscal|Death Penalty|Poppy|Lake of the Woods|Government of|Nationality|Signature|States|Privileges|Agreement on|to the Agreement")
_OWNED = re.compile(r"((?:[A-Z][\w.&-]* |and ){0,5}[A-Z][\w.&-]*)(?:'s|s') ((?:[A-Z(][\w'&.,()-]*|and|of|the|for|to|in|on|or|respecting)(?: .*)?)")
_SMALL_TITLES = re.compile(r"\b(?:of|under|to) the (federal courts (?:act|rules)|immigration and refugee protection (?:act|regulations))\b")
_TWO_SHORT = re.compile(r"([A-Z]{3,}) and (.+)")
_ELECTIONS = re.compile(r"(?:Band )?Elections? (?:Act|Code|Regulations?|Law)")
_NATION = re.compile(r"\b(?:First Nations?|Indian Band|Band Council|Cree Nation|Band [Ee]lections?)\b")
_BOOK = re.compile(r"(?:.*\b)?Annotated\b.*|(?:.* )?(?:Crankshaw|Tremeear|Taschereau|Martin|Snow|Watt|Gowling)(?:'s|s') .*")
_DOC_CODE = re.compile(r"(?:.* )?(?:National Occupation(?:al)?(?: Classification)?|NOC|N\.O\.C\.|Job|CSA|Rail|Postal|Area|Zip|Bar|Source|Dress|Product|Position|Occupation(?:al)?) Code")
_NOT_OUR_COURT = re.compile(r"\b(?:UK|U\.K\.|United Kingdom|British|Home Secretary|New Zealand|Australian)\b[^\n]{0,80}\bImmigration Rules\b")
# "the Charter of the City of Montreal", "la Charte de la Ville de Montréal": a city's or company's own Act, never the Canadian or Quebec Charter
_LOWER_TITLE = re.compile(r"Charter of (?:the French [Ll]anguage|[Hh]uman rights and freedoms)")
_OF_THE_PLAN = re.compile(r"\b(?:[Ss]ub)?(?:[Ss]ections?|[Pp]aragraphs?|ss?\.) ?\d[\d().a-z]*(?:(?:, | and | or | to )[\d(][\d().a-z]*)* (?:of|under|in) the (Plan)\b(?! (?:of|for|Text|text|[A-Z]))")
_HAGUE_ON = re.compile(r"[ ,]*(?:of [^\n.;]{4,30}?,? ?)?(?:on|for|relating to|concerning|respecting) (?:the )?[A-Z][^\n.;()]{4,110}")
_COURTS = {"Provincial", "Supreme", "Superior", "County", "Federal", "Exchequer", "District", "Family", "Youth", "Surrogate", "Territorial", "Magistrates", "Municipal", "Juvenile", "Division", "Claims", "Appeal"}
_OWN_CHARTER = re.compile(r"\b(?:[Cc]harter of the (?:[Cc]ity|[Tt]own|[Vv]illage|[Mm]unicipality|[Cc]ompany|[Cc]orporation|[Bb]ank)\b(?: of (?:the )?(?:St\.? |la |Portage la )?[A-Z][\w\u00c0-\u00ff-]+)?|[Cc]harte de la (?:[Vv]ille|[Cc]it[\u00e9e]) de [A-Z][\w\u00c0-\u00ff-]+)")
_CONNECT = {"of", "and", "the", "for", "to", "in", "on", "with", "respecting", "by", "from", "at", "or", "against", "under", "certain", "other", "an", "a", "its", "as", "between", "relating", "concerning", "de", "la", "du", "des", "le", "et"}


@dataclass
class Law:
    id: str
    title: str
    juris: str  # CA, a province code, INT, US, UK, FOREIGN, ? (unknown)
    kind: str  # act, reg, code, charter, treaty, agreement
    stored: bool = False
    parents: tuple[str, ...] = ()
    since: str = ""  # when the law began, as far as its number or Justice's dates tell


@dataclass
class Name:
    start: int
    end: int
    law: str | None  # law id, or None for a generic word / an unsettled title
    how: str  # title | cite | short | defined | generic | unknown | document
    words: str = ""
    kind: str = ""  # act, reg, rules, code, charter, treaty, ... (for matching a generic word)
    options: tuple[str, ...] = ()  # other laws of the same title
    cite: cites.Cite | None = None
    year: str | None = None
    full_end: int = 0  # end of the citation / bracket that belongs to the name
    note: str = ""


@dataclass
class Definition:
    pos: int  # valid from here on
    words: str  # as printed, without "the"
    law: str
    generic: bool  # "the Act", "the Regulations"
    start: int = 0
    end: int = 0


class Gazetteer:
    def __init__(self, data: dict):
        self.laws: dict[str, Law] = {}
        self.names: dict[str, list[str]] = {}
        self.years: dict[tuple[str, str], list[str]] | None = None
        self.aliases: dict[str, list[str]] | None = None  # law id -> its name keys, made when first asked
        self.annual: dict[str, list[str]] = data["annual"]
        self.chapters: dict[str, list[str]] = data["chapters"]
        self.children: dict[str, list[str]] = {}
        for law_id, (title, kind, names, parents) in data["federal"].items():
            self.laws[law_id] = Law(law_id, title, "CA", kind, True, tuple(parents), data.get("since", {}).get(law_id, ""))
            for n in names:
                self._add(n, law_id)
            for p in parents:
                self.children.setdefault(p, []).append(law_id)
        for law_id, (title, _kind, names, _cit) in data["provincial"].items():
            title = _AMENDED_NOTE.sub("", title)
            self.laws[law_id] = Law(law_id, title, law_id.split("/")[1], "act")
            for n in names:
                self._add(n, law_id)
        self.prov_regs: dict[str, str] = {}
        for title, law_id, cit in data.get("provincial_regs", ()):
            juris = law_id.split("/")[1]
            shown = f"{cit} ({title.capitalize() if title.upper()[:-1] == title[:-1] else title})" if len(title.split()) < 3 else title  # "General" alone says nothing
            self.laws[law_id] = Law(law_id, shown, juris, "reg")
            self.prov_regs.setdefault(cites.reg_key(juris, cit), law_id)
            if len(title.split()) >= 4 and re.search(r"\b(?:Regulations?|Rules)\b", title):  # "General Regulation" alone says nothing
                k = text.key(title)
                if not any(self.laws[x].juris == "CA" for x in self.names.get(k, ())):
                    self.names.setdefault(k, []).append(law_id)
        for law_id, (title, juris, kind, names) in curated.LAWS.items():
            base = law_id.split("#")[0]
            if base not in self.laws:
                self.laws[base] = Law(base, title, juris, kind, base.startswith(("acts/", "regulations/")))
            for n in names:
                k = text.key(n)
                old = self.names.get(k, [])
                # a curated name goes first; federal laws of the same title stay as options
                self.names[k] = [base] + [x for x in old if x != base]
        stored: dict[str, set[str]] = {}
        for k, ids in self.names.items():
            for x in ids:
                if x.startswith("acts/"):
                    stored.setdefault(loose_key(k), set()).add(x)
        for title, law_id, info in (data.get("mined") or {}).get("names", []):
            same = stored.get(loose_key(text.key(title)), set())
            if law_id.startswith("old/") and law_id not in curated.LAWS and len(same) == 1:
                law_id = next(iter(same))  # "Canada Recovery Benefit Act": a misprint of a stored Act's title, not a former law
            if law_id not in self.laws:
                self.laws[law_id] = Law(law_id, info or title, "CA", "reg" if re.search(r"Regulation|Rules|Order|R[èe]glement", title) else "act")
            k = text.key(title)
            if law_id not in self.names.get(k, []):
                self.names.setdefault(k, []).insert(0, law_id)
        for child, parent in curated.MADE_UNDER.items():
            self.laws[child].parents = (parent,)
            self.children.setdefault(parent, []).append(child)
        self.enacting: dict[str, list[str]] = data.get("enacting", {})
        self.short: dict[str, str] = dict((data.get("mined") or {}).get("short", {}))
        self.short.update(curated.SHORT)
        self.loose: dict[str, set[str]] = {}
        for k, ids in self.names.items():
            fed = [x for x in ids if self.laws[x].juris in ("CA", "INT")]
            if fed and len(k.split()) >= 3:
                self.loose.setdefault(loose_key(k), set()).add(fed[0])
        self.words = {w for k in self.names for w in k.split()} | _LABEL_WORDS
        self._trie()

    def _add(self, name: str, law_id: str) -> None:
        k = text.key(re.sub(r"\s*\((?:Canada|Can\.)\)\s*$", "", name))
        w = k.split()
        if k.startswith("loi n ") or k == "loi n":
            return
        if len(w) < 2 or (len(w) < 4 and not re.search(r"\b(?:act|code|regulations?|rules?|order|charter|plan|tariff|bylaw|loi|reglement|proclamation|remission)\b", k)):
            return
        ids = self.names.setdefault(k, [])
        if law_id not in ids:
            ids.append(law_id)

    def _trie(self) -> None:
        self.trie: dict = {}
        for k in self.names:
            node = self.trie
            for w in k.split():
                node = node.setdefault(w, {})
            node[""] = k

    def dated(self, juris: str, key: str) -> list[str]:
        """The law of a province whose title is this one with a year: ("ON", "limitations act") -> the Limitations Act, 2002. Nothing when there are two."""
        if self.years is None:
            self.years = {}
            for k, ids in self.names.items():
                m = re.fullmatch(r"(.+) (?:19|20)\d\d", k)
                for x in ids if m else ():
                    if x in self.laws and x not in self.years.setdefault((self.laws[x].juris, m.group(1)), []):
                        self.years[(self.laws[x].juris, m.group(1))].append(x)
        got = self.years.get((juris, key), [])
        return got if len(got) == 1 else []

    def titled(self, words: str, law_id: str, strict: bool = False) -> bool:
        """Can the printed title be this law's? One chapter can hold several Acts, and a chapter number can be reused or misprinted.

        strict: a treaty, where one word makes it another one ("Canada-Austria" and "Canada-Korea Income Tax Convention").
        """
        k = text.key(words)
        if law_id in self.names.get(k, ()) or _FR_START.match(words) or re.search(r"(?<![A-Za-z])(?:[A-Z]{2,6}|[A-Z]\.(?: ?[A-Z]\.)+)(?![A-Za-z])", words):
            return True
        a = _content(k)
        if not a:
            return True
        if self.aliases is None:
            self.aliases = {}
            for key, ids in self.names.items():
                for x in ids:
                    self.aliases.setdefault(x, []).append(key)
        for key in {text.key(self.laws[law_id].title), *self.aliases.get(law_id, ())}:
            b = _content(key)
            same = len(a & b)
            if b and same / min(len(a), len(b)) > 0.5 and not (strict and a - b and b - a) or SequenceMatcher(None, k, key).ratio() > 0.8 and not (strict and same):
                return True
        return not _content(text.key(self.laws[law_id].title)) and not self.aliases.get(law_id)

    def by_cite(self, c: cites.Cite | None) -> tuple[str | None, str]:
        """(law id or None, why). A federal chapter or number gives its Justice law; anything else is reported by its jurisdiction."""
        if c is None:
            return None, ""
        if c.juris == "CA":
            if c.kind == "reg":
                law_id = "regulations/" + c.number
                if c.number in curated.OLD_NUMBERS:
                    return curated.OLD_NUMBERS[c.number], "number"
                if law_id in self.laws:
                    return law_id, "number"
                y = c.number.split("-")
                if len(y) == 3 and len(y[1]) == 2 and f"regulations/{y[0]}-20{y[1]}-{y[2]}" in self.laws:
                    return f"regulations/{y[0]}-20{y[1]}-{y[2]}", "number"
                for tail in "ab":
                    if law_id + tail in self.laws:
                        return law_id + tail, "number"
                return None, "reg_not_stored"
            if re.match(r"[A-Z]+-", c.number):
                law_id = "acts/" + c.number
                if law_id in self.laws and (c.year in (None, "1985") or not c.revision):
                    return law_id, "chapter"
                return None, "old_revision" if c.revision and c.year not in (None, "1985") else "chapter_not_stored"
            ids = self.annual.get(f"{c.year}:{c.number}", []) if not c.revision else []
            return (ids[0], "annual") if len(ids) == 1 else (None, "annual_many" if ids else "annual_not_stored")
        if c.kind == "reg":
            if re.match(r"R\.? ?R\.? ?Q", c.number):  # the Quebec regulations of 1981 were renumbered since: "r. 20" is another regulation today
                return None, "provincial_not_listed"
            law_id = self.prov_regs.get(cites.reg_key(c.juris, c.number))
            return (law_id, "provincial") if law_id else (None, "provincial_not_listed")
        for key in (f"{c.juris}:{c.year}:{c.number}", f"{c.juris}::{c.number}"):
            ids = self.chapters.get(key)
            if ids:
                return ids[0], "provincial"
        return None, "provincial_not_listed"


_AMENDED_NOTE = re.compile(r"\s+amended (?:19|20)\d\d\b.*$")  # a list's own note after the title
_SMALL = {"of", "and", "the", "for", "to", "in", "on", "a", "an", "or", "de", "la", "du", "des", "sur", "et", "les", "le", "l", "d", "canada", "canadian"}


def _made_in(law_id: str) -> str:
    """The year in a provincial law's own number ("prov/BC/2012-13", "prov/ON/RRO-1990-Reg-194"), or ""."""
    m = re.match(r"prov/[A-Z]+/(?:RRO-|RRNWT-|RRNB-)?((?:19|20)\d\d)-", law_id)
    return m.group(1) if m else ""


def loose_key(k: str) -> str:
    """One key for near misses of a title: word order, plurals and small words do not count ("Financial Administrations Act")."""
    w = {re.sub(r"(?:al|s|es)$", "", x) if len(x) > 4 else re.sub(r"s$", "", x) if x in ("acts", "rules", "drugs") else x for x in k.split() if x not in _SMALL}
    return " ".join(sorted(w))


_SAYS_NOTHING = {"act", "regulation", "rule", "code", "law", "reg", "respecting", "former", "old", "new", "federal"}


def _content(k: str) -> set[str]:
    """The telling words of a title, cut short: "implement" and "implementation", "animal" and "animals" are one word."""
    words = {re.sub(r"al$", "", x.rstrip("s"))[:7] for x in k.replace("queen", "king").split() if x not in _SMALL and not x.isdigit()}
    return {x for x in words if x not in _SAYS_NOTHING}


_LABEL_WORDS = {"section", "sections", "subsection", "subsections", "paragraph", "paragraphs", "article", "articles", "rule", "rules", "regulation", "regulations", "clause", "schedule", "provincial", "federal", "former", "present", "previous"}
_SOFT = re.compile(r"[A-Za-z]+(?:\u00ad[a-z]+)+")


def rejoin(t: str, g: Gazetteer) -> tuple[str, list[int]]:
    """"Crimi\u00adnal Code" -> "Criminal Code": a law word cut by the printer's soft hyphen is made whole again.

    Returns the text and the places (in the original text) of the characters taken out: see unshift(). "trade\u00admark" keeps its hyphen.
    """
    if "\u00ad" not in t:
        return t, []
    out, cuts, pos = [], [], 0
    for m in _SOFT.finditer(t):
        halves = [text.fold(x) for x in m.group(0).split("\u00ad")]
        if "".join(halves) not in g.words or all(x in g.words for x in halves):
            continue
        for i in range(m.start(), m.end()):
            if t[i] == "\u00ad":
                out.append(t[pos:i])
                cuts.append(i)
                pos = i + 1
    out.append(t[pos:])
    return "".join(out), cuts


def unshift(cuts: list[int], pos: int, end: bool = False) -> int:
    """A place in the rejoined text -> the same place in the original text."""
    for c in cuts:
        if c < pos or c == pos and not end:
            pos += 1
        else:
            break
    return pos


@lru_cache(maxsize=1)
def gazetteer() -> Gazetteer:
    with gzip.open(DATA, "rt", encoding="utf-8") as fh:
        return Gazetteer(json.load(fh))


def kind_of(words: str) -> str:
    w = text.fold(words)
    for pat, kind in ((r"\bcharter|charte\b", "charter"), (r"\brules?\b|\bregles?\b", "rules"), (r"\bregulations?\b|\bregs?\b|\breglements?\b", "reg"), (r"\bcode\b", "code"),
                      (r"\bconvention|protocol|covenant|treaty|declaration\b", "treaty"), (r"\bconstitution\b", "constitution"), (r"\bacts?\b|\blois?\b|\bstatutes?\b|\blegislation\b", "act"), (r"\border|decret\b", "order"),
                      (r"\bagreement\b", "agreement"), (r"\bby-?laws?\b", "bylaw"), (r"\btariff\b", "act")):
        if re.search(pat, w):
            return kind
    return "act"


def _walk(g: Gazetteer, t: str, pos: int) -> tuple[int, str] | None:
    """The longest known name that starts at pos: (end, key)."""
    node, best, p = g.trie, None, pos
    while True:
        m = _WORD.match(t, p)
        if not m:
            break
        w = text.fold(m.group(0))
        node = node.get(w)
        if node is None:
            break
        p = m.end()
        if "" in node:
            best = (p, node[""])
        gm = _GAP.match(t, p)
        p = gm.end()
    return best


def _ok_case(words: str) -> bool:
    """A title is printed with capitals: its last content word starts with one ("the Citizenship act" is not a title)."""
    w = [x for x in re.findall(r"(?<![-'\w])[A-Za-z\u00c0-\u00ff0-9]+", words) if text.fold(x) not in _CONNECT and x != "no"]
    if len(w) > 2 and words[:1].isupper() and _FR_START.match(words) or _LOWER_TITLE.fullmatch(words):
        return True
    caps = sum(1 for x in w if x[0].isupper() or x[0].isdigit())
    return caps >= max(1, (len(w) + 1) // 2) if text.fold(w[0]) in ("loi", "reglement", "regles", "charte", "convention", "code", "regime", "declaration", "tarif", "pacte") or len(w) > 6 else caps == len(w)


_FR_START = re.compile(r"^(?:Loi|R[èe]glement|R[èe]gles|Charte|D[ée]cret|D[ée]claration|Pacte|R[ée]gime|Tarif)\b")


def _generic_left(t: str, end_kind: re.Match, dashes: tuple[int, ...] = ()) -> int | None:
    """Start of an unknown title that ends at the kind word ("Balanced Refugee Reform Act"), or None when only the bare word stands."""
    lo = max(0, end_kind.start() - 160)
    chunk = t[lo:end_kind.start()]
    nl = chunk.rfind("\n")
    if nl >= 0:
        lo, chunk = lo + nl + 1, chunk[nl + 1:]
    k = bisect.bisect_left(dashes, end_kind.start()) - 1
    if k >= 0 and dashes[k] >= lo:  # "Lien-Land Registry Act": a headnote's dash ends the topic before it
        lo, chunk = dashes[k] + 1, t[dashes[k] + 1:end_kind.start()]
    toks = list(re.finditer(r"\([^()]{1,60}\)|[^\s()]+", chunk))
    start, i, seen_cap = None, len(toks) - 1, False
    while i >= 0:
        w = toks[i].group(0)
        if chunk[toks[i].end():(toks[i + 1].start() if i + 1 < len(toks) else len(chunk))] != " ":
            break
        core = w.strip("'\"")
        quoted = re.match(r"[\"']+(?=[A-Z][\w'&-]*,?$)", w)
        if quoted and core not in _LEAD:  # '"Workmen's Compensation Act"': the title starts at its quote
            return lo + toks[i].start() + quoted.end()
        prev = [x.group(0) for x in toks[max(0, i - 2):i]]
        if w == "the" and len(prev) == 2 and prev[1] in ("against", "for") and re.fullmatch(r"[A-Z][a-z]{3,}", prev[0]) and not _KIND.fullmatch(prev[0]) and prev[0] not in _LEAD | {"Application", "Applications", "Reasons"}:
            i -= 1  # "Offences against the Person Act", "Homes for the Aged Act"
            continue
        if w in ("the", "THE") or core.endswith("'s") and core[:-2] in _OWNERS or re.fullmatch(r"[IVXL]+|[A-Z]\.?", core) and i + 1 < len(toks) and toks[i + 1].group(0) in ("of", "to", "de"):
            break
        if w.startswith("("):
            if not re.match(r"\([A-Z]", w):
                break
        elif w.isupper() and len(w) > 1 and w.lower() in _CONNECT and i + 1 < len(toks):  # "ARTICLE 803 OF THE CHARTER"
            i -= 1
            continue
        elif core[:1].isupper() and re.fullmatch(r"[A-Z][\w'&-]*(?:\.(?=$))?,?", core) and '"' not in w:
            if core.rstrip(",.") in _LEAD and not (core == "First" and i + 1 < len(toks) and toks[i + 1].group(0).startswith("Nation")) and not (core == "Court" and i and toks[i - 1].group(0).strip("'\"") in _COURTS) or (core.endswith(".") and len(core) > 4):
                break
            if core.endswith(","):  # "Immigration, Refugees and Citizenship Act": a comma is taken only inside "X, Y and Z"
                rest = [x.group(0) for x in toks[i + 1:]]
                if "and" not in rest[:3]:
                    break
            seen_cap = True
        elif w in _CONNECT and i + 1 < len(toks):
            i -= 1
            continue
        else:
            break
        start = i
        i -= 1
    if start is None or not seen_cap:
        return None
    return lo + toks[start].start()


# titles that start with their kind word, or run on in lower case
_NOT_IN_TITLE = r"(?:(?!\bR\. v\.)[^\n;\"\u2026])"
_AN_ACT = re.compile(r"(?<![\w-])(?:Act to (?:Amend|amend)(?= the [A-Z][^\n]{4,150},? [SR]\.? ?[SC])|Act to Amend\b)|(?<![\w-])An Act (?:further )?(?:to|respecting|for|relating to|in relation to|in respect of|in amendment|concerning|amending|providing|intituled)\b")
_REG_ABOUT = re.compile(r"(?<![\w-])(?:General )?(?:(?:Regulations?|Decree|Rules|Order) (?:respecting|concerning|relating to|governing)|Tariff of|Code of [Ee]thics of|Rules of [Pp]ractice (?:of|in)) ")
_AMENDS = re.compile(r" (?:to )?(?:[Aa]mend|[Aa]mending) ")
_FR_TITLE = re.compile(r"(?<![\w-])(?:Loi|R[\u00e8e]glement|D[\u00e9e]cret|R[\u00e8e]gles) (?:(?:canadienne |g[\u00e9e]n[\u00e9e]rale )?(?:sur|concernant|visant|portant|modifiant|constituant|relative?s? (?:aux?|\u00e0)|sp[\u00e9e]cial\w*|no \d)|de \d{4} sur)\b")
_CAPS_RUN = r"(?:the |les? |la )?[A-Z][\w'-]*(?:,? (?:(?:of|the|on|for|and|to|in|against|from|by|with|at|or|other|certain|relating|respecting|all) ){0,3}[A-Z][\w'-]*)*"
_KIND_FIRST = re.compile(
    r"(?<![\w-])(?:(?:1[89]|20)\d\d )?(?:(?:United Nations|UN|International|European|Inter-American|American|African|Vienna|Hague|Geneva|Rome|Brussels|Rotterdam|Tokyo|Montreal|Optional|Additional|Second|First|Third|Framework|Unidroit|Draft|Supplementary) ){0,3}"
    r"(?:Convention|Covenant|Protocol|Treaty) (?:on|relating to|relative to|for|against|to|of|concerning|between|respecting) " + _CAPS_RUN)
_AMENDING = re.compile(r"(?:An )?Act (?:further )?(?:to amend|to repeal|in amendment|amending)|Loi modifiant", re.I)
_MONTHS = re.compile(r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b")

_GENERIC = re.compile(
    r"\b(?P<det>(?i:the|this|that|said|such|its|new|old|former|present|current|same|both|la|le|les|de la|du|des|cette|ce|l'ancienne)) (?:(?P<adj>(?i:said|same|new|old|former|present|current|federal|provincial|dominion|above|municipal|"
    r"applicable|impugned|entire|whole|1976|1978|1985|amended|amending|enabling|parent|criminal|previous|predecessor)) )?"
    r"(?P<noun>Acts?|ACT|Code|Regulations?|Regs|Rules?|Charter|Convention|Protocol|Covenant|Constitution|Statute|Order|Ordinance|Tariff|Treaty|Agreement|By-law|Loi|R[èe]glement|R[èe]gles|Charte|Code|act|statute|regulations?|rules|code|legislation|ordinance|by-law|charter|loi|r[èe]glement)\b"
)
_ACR = re.compile(r"(?<![\w.])(?:[A-Z]{2,8}s?(?:, 2012)?|[A-Z]\.(?: ?[A-Z]\.){1,6}|C\. ?c\. ?Q\.|C\. ?p\. ?c\.|Cr\. ?C\.|C\. ?cr\.|[A-Z]{2,6}\(?[A-Z]{2,4}\)?)(?![\w])")

_BRACKET = re.compile(r"[(\[]([^()\[\]\n]{2,150}(?:\([^()\n]{1,20}\)[^()\[\]\n]{0,40})?)[)\]]")
_DEF_LEAD = re.compile(r"^(?:(?:hereinafter|hereafter|herein|also|referred to|called|as|collectively|individually|or|the|ci-apr[eè]s|la|le|les|in this decision|simply|sometimes|known|and)(?![\w'-])|l'|[\"':,\s-])+", re.I)
_INSERTED = re.compile(r"(?:^|[ \n])(?!(?:as|called|amended|hereinafter|hereafter|herein|or|and) ?$)[a-z]{2,12} ?$")
_ITS_RULES = re.compile(r"\b(?:its|the|associated|accompanying|related) (?:regulations?|rules)[ ,]*$", re.I)
_NOT_DEF = re.compile(r"^(?:(?:Ont|Alta|B\. ?C|Que|Sask|Man|N\. ?[SBZ]|Nfld|P\.E\.I|N\.W\.T|Y\.T|Eng|U\.S)\b.*|.*\b(?:C\. ?A|S\. ?C|H\. ?C|Q\. ?B|K\. ?B|Ct|Div|C\.J)\.?$|TRANSLATION|as am\b|as amended|Canada$|Ontario$|Quebec$|QL$|CA$|U\.?K\.?$|repealed|formerly|now\b|see\b|emphasis|my emphasis|supp|\d|C\.?A\.?$|F\.?C\.?|T\.?D\.?$|S\.?C\.?C?\.?$|Q\.?L\.?$|sic$|\d(?:nd|rd|th) Supp)", re.I)


def _definition_words(inside: str) -> list[str]:
    """Short names declared inside one bracket: '"IRPA" or the "Act"' -> ["IRPA", "Act"]."""
    s = inside.strip()
    quoted = re.findall(r"[\"']{1,2}([^\"']{1,60})[\"']{1,2}", s)
    parts = quoted if quoted else re.split(r"\s+or(?:\s+the)?\s+|;|,\s+(?:or|the)\s+", s)
    out = []
    for p in parts:
        p = _DEF_LEAD.sub("", p.strip()).strip(" \"',.:;")
        if not p or _NOT_DEF.match(p) or len(p.split()) > 7:
            continue
        if cites.match(p, 0):
            continue
        if re.search(r"\b(?:" + KIND_WORD + r"|Statute|Loi|R[èe]glement|R[èe]gles|Charte|Legislation|Plan)\b", p) and p[0].isupper():
            out.append(p)
        elif re.fullmatch(r"(?:[A-Z][A-Za-z]{0,3}\.? ?){1,3}[A-Z.&()a-z-]{0,8}", p) and sum(c.isupper() for c in p) >= 2:
            out.append(p)
    return out


def _initials(title: str) -> str:
    return "".join(w[0] for w in _WORD.findall(title) if w[0].isupper() or w[0].isdigit()).upper()


_TREATY_CITE = re.compile(r"(?:(?:[ ,;(]|\b(?:of|adopted|signed|dated|done|opened for signature|entered into force|\d{1,2}|(?:19|20)\d\d|(?:January|February|March|April|May|June|July|August|September|October|November|December))\b){0,12}(?:\d+ (?:U\.?N\.?T\.?S\.?|I\.?L\.?M\.?|U\.?S\.?T\.?|L\.?N\.?T\.?S\.?) \d+|(?:\[?(?:19|20)\d\d\]? )?(?:Can\. ?T\.? ?S\.?|C\.?T\.?S\.?|R\.?T\.? ?Can\.?)(?: (?:19|20)\d\d)?(?:/| No\.? ?|,? n[o\u00b0] ?)\d+)\)?)+")


class Scan:
    """Every law name of one decision."""

    def __init__(self, t: str, g: Gazetteer | None = None, date: str = "", dashes: tuple[int, ...] = ()):
        self.t = t
        self.dashes = dashes  # where the text has a long dash: clean() makes every dash a hyphen
        self.date = (date or "")[:10]
        self.g = g or gazetteer()
        self.names: list[Name] = []
        self.defs: list[Definition] = []
        self.titles: dict[str, str] = {}  # unknown title key -> law id made for this decision
        self.local: dict[str, Law] = {}
        self.named_provinces: Counter | None = None
        self.cites = cites.find_all(t)
        self._titles()
        self._settle_titles()
        self._lone_cites()
        self._definitions()
        self._short_and_generic()

    def law(self, law_id: str) -> Law | None:
        return self.local.get(law_id) or self.g.laws.get(law_id)

    # ---- titles
    def _titles(self) -> None:
        t, g = self.t, self.g
        found: list[Name] = []
        end = 0
        first = g.trie
        for m in _CAP.finditer(t):
            if m.start() < end or text.fold(m.group(0)) not in first:
                continue
            got = _walk(g, t, m.start())
            if not got or not _ok_case(t[m.start():got[0]]) and not (_COURT_RULES.fullmatch(t[m.start():got[0]]) and _RULE_OF_THE.search(t[max(0, m.start() - 60):m.start()])):
                continue
            e, k = got
            if t[e:e + 1] == "." and k.endswith(("c", "q")):
                e += 1
            ids = g.names[k]
            found.append(Name(m.start(), e, ids[0], "title", t[m.start():e], kind_of(k), tuple(ids)))
            end = e
        spans = found
        cs = [c.start for c in self.cites]
        out: list[Name] = []
        j = 0
        for m in _KIND.finditer(t):
            while j < len(spans) and spans[j].end < m.end():
                out.append(spans[j])
                j += 1
            cover = spans[j] if j < len(spans) and spans[j].start <= m.start() and spans[j].end >= m.end() else None
            if cover is not None and cover.end > m.end():
                continue
            s = _generic_left(t, m, self.dashes)
            if cover is None and s is not None and any(c.start <= s and c.end > m.end() for c in self.cites[max(0, bisect.bisect_right(cs, s) - 1):bisect.bisect_right(cs, s)]):
                continue  # "Ontario Regulation 595/72": the whole of it is a citation
            if cover is not None:
                if s is not None and s < cover.start:
                    self._widen(cover, s)
                continue
            if s is None:
                continue
            words = t[s:m.end()]
            if out and out[-1].end > s:
                s = out[-1].end
                s2 = re.match(r"[\s,]*(?:and|of|the|to|or|by|in)?\s*", t[s:]).end() + s
                words = t[s2:m.end()]
                if s2 >= m.start() or t[s2:s2 + 9] == "Amendment":
                    continue
                s = s2
            if len(words.split()) < 2 or re.fullmatch(r"(?:C\.? ?C|[A-Z]{1,2}\.) \w+", words):
                continue
            out.append(Name(s, m.end(), None, "unknown", words, kind_of(words)))
        out.extend(spans[j:])
        out = self._long_titles(sorted(out, key=lambda n: n.start))
        self.names = out
        for n in out:
            self._after(n)

    def _long_titles(self, known: list[Name]) -> list[Name]:
        """"An Act to amend the Indian Act, S.C. 1985, c. 27", "Loi sur les secrets officiels", "Convention on the Rights of Persons with Disabilities"."""
        t, add = self.t, []
        starts = [n.start for n in known]
        cs = [c.start for c in self.cites]

        def cite_after(s: int, reach: int) -> int | None:
            """End of the title when a citation follows it inside the same sentence."""
            k = bisect.bisect_left(cs, s)
            if k == len(cs) or cs[k] - s > reach:
                return None
            words = t[s:cs[k]]
            m = re.search(r"[\"')]{0,2}[ ,]{0,3}[\"'(\[]{0,2}$", words)
            title = words[:m.start()]
            title += ")" if words[m.start():m.start() + 1] == ")" and title.count("(") > title.count(")") else ""
            return s + len(title) if re.fullmatch(_NOT_IN_TITLE + "+", title) and not re.search(r"[a-z)]\. [A-Z]|\b(?:ss?\.|section|article) ?\d", title) else None

        def inside(s: int) -> Name | None:
            k = bisect.bisect_right(starts, s) - 1
            return known[k] if k >= 0 and known[k].end > s else None

        for m in _AN_ACT.finditer(t):
            if inside(m.start()):
                continue
            e = cite_after(m.start(), 330)
            if e is None and _AMENDS.search(t[m.start():m.end() + 12]):  # "An Act to amend the Citizenship Act and the Immigration Act"
                k = bisect.bisect_left(starts, m.start())
                while k < len(known) and known[k].start - (e or m.end() + 6) <= (8 if e else 6) and re.fullmatch(r"(?: |,|and|the|to|amend|Amend)*", t[(e or m.end()):known[k].start]):
                    e, k = known[k].end, k + 1
            if e:
                add.append(Name(m.start(), e, None, "unknown", t[m.start():e], "act"))
        for m in _REG_ABOUT.finditer(t):  # "Regulation respecting dairy products substitutes, R.R.Q. 1981, c. P-30, r. 15"
            e = None if inside(m.start()) else cite_after(m.start(), 200)
            k = bisect.bisect_left(cs, m.start())
            if e and len(t[m.start():e].split()) >= 4 and self.cites[k].kind == "reg":
                add.append(Name(m.start(), e, None, "unknown", t[m.start():e], "reg"))
        for m in _FR_TITLE.finditer(t):
            got = inside(m.start())
            if got:
                continue
            e = cite_after(m.start(), 260)
            if e is None:
                x = re.compile(r"[^\n;,.()\[\]\"\u2026:]{4,90}").match(t, m.end())
                k = bisect.bisect_left(starts, m.end())
                if not x or m.group(0).endswith("modifiant") and k < len(known) and known[k].start - m.end() < 8:
                    e = known[k].end if x else None
                else:
                    y = re.search(r" (?:ne|n'\w+|est|sont|a|ont|pr\u00e9voit|pr\u00e9voient|qui|que|dispose|stipule|permet|exige|pour|afin|lorsque|lequel|laquelle|doit|peut|et (?:de |du |des )?(?:la |le |les |l')?(?:Loi|R[\u00e8e]glement|article|paragraphe)|c\.?|au|aux|dans|par|contre|s'\w+|constitue|se|ou|comme|en vigueur|telle?|avant|depuis|sans|immédiatement)(?= |$)", x.group(0))
                    e = (x.start() + y.start() if y else x.end())
                    while t[e - 1] in " '-":
                        e -= 1
            if e and len(t[m.start():e].split()) >= 4:
                add.append(Name(m.start(), e, None, "unknown", t[m.start():e], kind_of(t[m.start():m.end()])))
        for m in _KIND_FIRST.finditer(t):
            words = m.group(0)
            cut = _MONTHS.search(words)
            if cut:
                words = words[:cut.start()].rstrip(" ,")
                if not re.search(r" [A-Z][\w'-]*$", words) or len(words.split()) < 4:
                    continue
            k = bisect.bisect_left(starts, m.start())
            if inside(m.start()) and inside(m.start()).end >= m.start() + len(words):
                continue
            if any(n.how == "title" for n in known[k:k + 3] if n.start < m.start() + len(words)):
                continue
            words = re.sub(r"(?:,? (?:Article|Articles|Section|The|This|In|It|Can|Canada|CTS))+$", "", words)
            add.append(Name(m.start(), m.start() + len(words), None, "unknown", words, "treaty"))
        for m in _OWN_CHARTER.finditer(t):
            add.append(Name(m.start(), m.end(), None, "unknown", m.group(0)[:1].upper() + m.group(0)[1:], "charter"))
        if not add:
            return known
        add.sort(key=lambda n: (n.start, -n.end))
        keep: list[Name] = []
        for n in add:
            if not keep or n.start >= keep[-1].end:
                keep.append(n)
        ks = [n.start for n in keep]

        def covered(n: Name) -> bool:
            k = bisect.bisect_right(ks, n.start) - 1
            return k >= 0 and keep[k].end > n.start or k + 1 < len(keep) and keep[k + 1].start < n.end
        return sorted([n for n in known if not covered(n)] + keep, key=lambda n: n.start)

    def _widen(self, n: Name, s: int) -> None:
        """Words before a known title: a province or country moves it, "former/new" is kept as a note, another word makes it another law."""
        lead = self.t[s:n.start].strip()
        k = text.key(lead)
        last = lead.split()[-1] if lead.split() else ""
        joined = last in ("and", "of", "for", "against", "the") and re.fullmatch(r"(?:[A-Z][a-z]{3,},? (?:and |of |for |against )?)*[A-Z][a-z]{3,} (?:and|of|for|against(?: the)?|for the)", lead) and not _KIND.search(lead) and lead.split()[0].rstrip(",") not in _LEAD | {"Canada", "Minister", "Department", "Commissioner"} | _OWNERS
        court = re.fullmatch(r"(?:Provincial|County|Superior|Territorial|District|Family|Youth) Court|Provincial", lead)  # "the Provincial Court Judges Act", "The Provincial Lands Act"
        if joined and last in ("of", "for") and (n.law or "").startswith("acts/"):
            joined = None  # "Application of Criminal Code", "Director of Veterans' Land Act": the federal title stands alone
        if (joined or court) and re.search(r"(?:\b[Tt]he |[\"'\n(;\[:-] ?)$", self.t[max(0, s - 5):s]):
            whole = self.t[s:n.end]  # "the Lands and Forests Act" is not the Forests Act
            ids = self.g.names.get(text.key(whole), [])
            n.start, n.words, n.law, n.how, n.options = s, whole, ids[0] if ids else None, "title" if ids else "unknown", tuple(ids)
            return
        if not k or last in _CONNECT or last.endswith("'s") and last[:-2] in _OWNERS:
            return
        if k in PROVINCES and n.law == "acts/C-46":
            return  # there is one Criminal Code; "Criminal Code (Man.)" names where the case came from
        if k in PROVINCES:
            n.note = "juris:" + PROVINCES[k]
            n.start, n.words = s, self.t[s:n.end]
        elif k in FOREIGN:
            n.note = "juris:FOREIGN"
            n.start, n.words = s, self.t[s:n.end]
        elif all(w in _ADJ or w in _CONNECT for w in k.split()):
            if "former" in k or "old" in k:
                n.note = "former"
            elif {"federal", "canadian", "canada", "dominion"} & set(k.split()):
                n.note = "federal"  # "the Canadian Transportation Act", "Dominion Elections Act"
        elif re.search(r"\b(?:Act|Regulations|Code|Rules)\b", lead) or lead.isupper() or re.search(r"\b(?:v|c|Minister|Court|Section|Appeal|Tribunal|Commission|Board|Canada)\b", lead):
            return
        else:
            n.start, n.words, n.law, n.how, n.options = s, self.t[s:n.end], None, "unknown", ()

    def _after(self, n: Name) -> None:
        """Year, province in brackets and citation printed right after a title."""
        t = self.t
        e = n.end
        m = _YEAR_AFTER.match(t, e)
        if m and not (t[m.start():m.end()].startswith("(") and False):
            n.year = m.group(1)
            e = m.end()
            n.end = e if not t[e - 1] == ")" else e
        m = _SUFFIX.match(t, e)
        if m:
            k = text.key(m.group(1) or m.group(2))
            if k in PROVINCES and n.law == "acts/C-46":
                e = m.end()
            elif k in PROVINCES:
                n.note, e = "juris:" + PROVINCES[k], m.end()
            elif n.law in ("acts/CONST-1867", "acts/CONST-1982", "acts/CANADA-1982"):  # "(U.K.)": where it was passed
                e = m.end()
            elif k in FOREIGN or k in ("israel", "the united states", "united states", "the united kingdom"):
                n.note, e = "juris:FOREIGN", m.end()
            elif k in ("can", "canada"):
                e = m.end()
        n.full_end = e
        m = re.compile(r"(?: \([A-Z][^()\n\d]{3,90}\))?[\s,.:;(\[\"']{0,5}(?:(?:being |now |as amended by |C\.P\. \d+-\d+, )?)").match(t, e)
        c = cites.match(t, m.end()) if m else None
        if c is None:
            m = _TREATY_CITE.match(t, e)
            if m:
                n.full_end = m.end()
            m = re.compile(r",? ?\(?c(?:h(?:ap)?)?\.? ?(\d{1,3})(?![\d.])").match(t, e) if n.year and n.kind == "act" and n.year >= "1988" else None
            c = cites.match(f"S.C. {n.year}, c. {m.group(1)}", 0) if m else None
            if c and self.g.by_cite(c)[1].startswith("annual"):  # "Budget Implementation Act, 2021, c. 23": the statute book is left out
                c = replace(c, start=m.start(), end=m.end())
            else:
                c = None
        if c:
            n.cite = c
            n.full_end = c.end
            m2 = re.compile(r"[\s,;(]{0,3}(?:as amended(?: by)?[\s,]*)?").match(t, c.end)
            c2 = cites.match(t, m2.end())
            if c2:  # "S.M. 1985-86, c. 3, C.C.S.M. c. H60": two citations of the same law
                n.full_end = c2.end
                if self.g.by_cite(c)[0] is None and self.g.by_cite(c2)[0]:
                    n.cite = c2
            if t[n.full_end:n.full_end + 1] in ")]" and t[n.end:n.full_end].count("(") + t[n.end:n.full_end].count("[") > t[n.end:n.full_end].count(")") + t[n.end:n.full_end].count("]"):
                n.full_end += 1
        if c and c.kind == "act":  # "S.O. 1998, c. 15, Sch. B": the schedule that holds the Act belongs to its citation
            m = re.compile(r",? ?\(?(?:Sch(?:ed)?\.?|Schedule) [A-Z\d]{1,3}\)?(?=[,;.)\n]|$)").match(t, n.full_end)
            n.full_end = m.end() if m else n.full_end
        m = re.compile(r",? ?[(\[]reprinted (?:in|as) [^()\[\]\n]{5,60}[)\]]").match(t, n.full_end)  # "Alberta Act, S.C. 1905, c. 3 (reprinted in R.S.C. 1985, App. II, No. 20)"
        n.full_end = m.end() if m else n.full_end
        part = re.compile(r",? ?Part I,? of (?:the |Schedule B[^\n]{0,20})?Constitution Act, 1982(?:,? ?(?:being )?(?:\[?being )?Schedule B,? (?:to|of) the Canada Act,? 1982(?:,? ?\(U\.?K\.?\))?(?:,? 1982)?(?:,? c\.? ?11)?(?:,? ?\(U\.?K\.?\))?)?", re.I)
        for rx in (part, re.compile(r",? ?(?:\[|\()?(?:being )?(?:Schedule B|enacted as Schedule B),? (?:to|of) the Canada Act,? 1982(?:,? ?\(U\.?K\.?\))?(?:,? 1982)?(?:,? c\.? ?11)?(?:,? ?\(U\.?K\.?\))?(?:\]|\))?", re.I)):
            pm = rx.match(t, n.full_end)
            if pm and pm.end() > pm.start():
                n.full_end = pm.end()
                break

    def _settle_titles(self) -> None:
        """Give each title its law: the citation after it, else the citation another mention of the same title carries, else the title itself."""
        g, by_title = self.g, {}
        self.owned: set[int] = set()
        for n in self.names:
            self._disown(n)
            if n.cite is None and not n.note.startswith("juris"):
                continue
            if n.law is None and n.words in self.g.short:  # "ss. 750 and 751, Cr. Code"
                n.law, n.how = self.g.short[n.words], "short"
                continue
            if n.words == "Canada Act" and re.match(r",? ?\(U\.? ?K\.?\),? 1982", self.t[n.end:n.end + 16]):
                n.law, n.how = "acts/CANADA-1982", "title"
                continue
            year, law = _FOUNDING.get(self._tkey(n), ("", ""))
            if year and n.cite is not None and (n.cite.year == year or n.cite.juris == "REGNAL" and re.match({"1870": "3[23]", "1905": "[45]", "1774": "14"}[year], n.cite.number)):
                n.law, n.how = law, "cite"  # "Manitoba Act, 33 Vict., c. 3"
                by_title.setdefault(self._tkey(n), law)
                continue
            if n.law is None and n.cite is not None and self._names_no_title(n):  # "Dominion Act 37 Vic., ch. 16": only the citation says which
                n.law, n.how = self.g.by_cite(n.cite)[0] or self._cited(n.cite), "cite"
                continue
            own = n.law
            law = self._from_evidence(n)
            if law and own and own.startswith("acts/") and law.startswith("foreign/"):
                n.law, n.how = law, "cite"  # "Trade Marks Act 1938 (U.K.)" says nothing about "the Trade-marks Act" elsewhere in the decision
                continue
            if law:
                n.law, n.how = law, "cite"
                if (n.start not in self.owned or law in g.laws) and not self._is_case_name(n):
                    by_title.setdefault(self._tkey(n), law)  # not from "Ontario's Dog Act", held nowhere, nor from the case "Reference re Young Offenders Act (P.E.I.)"
        self.by_title = by_title
        taken = {(n.start) for n in self.names}
        prev_end = -1
        for n in self.names:
            k = text.key(n.words)
            if n.how != "cite" and (n.law and k == "constitution act" or k == "constitutional act"):  # printed without its year: 1867 or 1982
                law = {"1982": "acts/CONST-1982", "1867": "acts/CONST-1867", "1791": "unknown/constitutional-act-1791"}.get(n.year or "")
                if law:
                    n.law, n.how = law, "title"
                else:
                    n.how, n.law, n.options, n.kind, n.note = "generic", None, (), "constitution", "the"
                continue
            if n.law == "acts/CONST-1867" and n.year and n.year > "1867" and re.search(r"Act$", n.words.split(",")[0]) and not re.search(r"1867", n.words):
                n.law, n.how = self._new(f"unknown/british-north-america-act-{n.year}", f"British North America Act, {n.year}", "UK", "act"), "title"  # "British North America Act, 1930": a later one
                continue
            if n.law == "int/hague-child-abduction" and k == "hague convention":
                n.law = self._hague(n)
                continue
            if n.how != "cite":
                k = self._tkey(n)
                fed = re.search(r"\b(?:[Ff]ederal|fédérale?) $", self.t[max(0, n.start - 12):n.start]) and n.law and k in by_title and self.law(by_title[k]).juris != "CA"
                if k in by_title and not fed and not (by_title[k] == "old/federal-court-rules" and self.date >= "2003"):  # one mention of the rules of before 1998 does not move the others
                    n.law, n.how = by_title[k], "cite_elsewhere"
                elif n.law is not None:
                    n.law = self._pick_option(n) if n.options else n.law  # a short name ("Cr. Code") has one law and no options
                    if self._other_country(n):
                        n.law, n.how, n.options = self._new("foreign/" + text.key(n.words).replace(" ", "-"), n.words, "FOREIGN", n.kind), "unknown", ()
                else:
                    n.law = self._unknown(n)
        printed = {self.g.by_cite(c)[0] for c in self.cites}
        for n in self.names:  # "the Limitation Act" of a British Columbia case of 1985 is not the Act of 2012: same title and province, no number
            if n.law and n.law.startswith("prov/") and self.date and _made_in(n.law) > self.date[:4] and n.law not in printed:
                law, juris = self.law(n.law), n.law.split("/")[1]
                title = re.sub(r",? (?:19|20)\d\d$", "", law.title)
                n.law, n.options = self._new(f"prov/{juris}/{text.key(title).replace(' ', '-')}", title, juris, n.kind), ()
            if n.law and self._is_case_name(n):
                n.law, n.how, n.options = "doc/case-name", "document", ()
        # titles inside the citation tail of an earlier one are the same mention
        out = []
        for n in self.names:
            if n.start < prev_end or n.how == "skip":
                continue
            out.append(n)
            prev_end = max(prev_end, n.full_end)
        self.names = out

    def _is_case_name(self, n: Name) -> bool:
        lead = self.t[max(0, n.start - 110):n.start]
        if n.how == "generic" or n.law.startswith("int/") or n.how == "cite" and n.cite is not None and n.cite.start == n.start:
            return False
        if _CASE_RE.search(lead):
            return True
        if n.cite is not None:
            return False
        if _CASE_SHORT_RE.search(lead) or _CASE_CITED.match(self.t, n.end) or n.year and n.words.endswith(n.year) and _CASE_CITED_YEAR.match(self.t, n.end):
            return True
        return bool(_REPORTED.match(self.t, n.end) and _REFERENCE.search(lead))

    def _disown(self, n: Name) -> None:
        """"Ontario's Limitations Act" is Ontario's law of that title; "the Applicants' Access to Information Act request" names the federal Act."""
        m = _OWNED.fullmatch(n.words) if n.law is None and n.how in ("unknown", "title") else None
        if not m or _BOOK.fullmatch(n.words) or not self.t.startswith(m.group(2), n.end - len(m.group(2))):
            return
        owner, rest = text.key(m.group(1)), m.group(2)
        ids = tuple(self.g.names.get(text.key(re.sub(r",? ?\(?(?:1[789]|20)\d\d\)?$", "", rest))) or ())
        if owner in PROVINCES:
            n.note = "juris:" + PROVINCES[owner]
            self.owned.add(n.end - len(rest))
            ids = tuple(self.g.names.get(owner + " " + text.key(rest)) or [x for x in ids if self.g.laws[x].juris == PROVINCES[owner]] or self.g.dated(PROVINCES[owner], text.key(rest)) or ids)  # "Quebec's Civil Code" is "the Quebec Civil Code"
        elif not any(self.g.laws[x].juris == "CA" for x in ids) or len(rest.split()) < 3 and rest != "Bank Act" or re.search(r"\b(?:practitioner|annotated)$", owner) or owner in FOREIGN:
            return
        else:
            n.law, n.how = ids[0], "title"
        n.start, n.words, n.options = n.end - len(rest), rest, ids

    def _names_no_title(self, n: Name) -> bool:
        k = text.key(re.sub(r",? ?\(?(?:1[789]|20)\d\d\)?$", "", n.words)).split()
        return len(k) > 1 and k[-1] in ("act", "acts", "statute") and (" ".join(k[:-1]) in PROVINCES or " ".join(k[:-1]) in FOREIGN or all(x in _ADJ or x in _ROLE for x in k[:-1]))

    def _hague(self, n: Name) -> str:
        """The Hague conference made many conventions: the words after the name, else what the decision is about, say which."""
        m = _HAGUE_ON.match(self.t, n.end)
        about = m.group(0).lower() if m else ""
        if m and "abduct" not in about and "civil aspects" not in about:
            if "adopt" in about or "protection of children" in about:
                law = "int/hague-adoption"
            elif "service" in about and "abroad" in about:
                law = "int/hague-service"
            else:
                words = re.sub(r"[ ,]+(?:[a-z]+|\d+)?$", "", re.split(r" (?:has|have|had|was|were|is|are|which|that|does|did|to which|as|provides?)\b|, (?:[a-z]|\d)", self.t[n.start:m.end()])[0])
                return self._new("int/" + text.key(words)[:90].replace(" ", "-"), words, "INT", "treaty")
            n.end = n.full_end = m.start() + len(re.split(r" (?:has|have|had|was|were|is|are|which|that|does|did|as|provides?|do|and (?:the|its))\b|, (?!in\b)", m.group(0))[0])
            n.words = self.t[n.start:n.end]
            return law
        if re.search(r"(?i)abduct|civil aspects", self.t):
            return n.law
        return "int/hague-adoption" if re.search(r"(?i)\b(?:international|inter-?country|legal|simple|full|foreign) adoptions?\b|\badopt(?:ed|ing|ion of)? (?:a |the |his |her |their |an? \w+ )?(?:child|son|daughter|parent|niece|nephew)|\badoptive\b|\badoption (?:order|agency)", self.t) else self._new("int/hague-convention", "Hague Convention", "INT", "treaty")

    def _cited(self, c: cites.Cite) -> str:
        """The law a citation names when no list has it: one id however it is printed."""
        words = self.t[c.start:c.end]
        if c.juris == "REGNAL":
            if re.fullmatch(r"30 (?:and )?31 vic(?:t|toria)? c(?:h|hap)? 3", text.key(words)):
                return "acts/CONST-1867"
            if re.fullmatch(r"(?:46 )?47 (?:and )?48 eliz(?:abeth)? ii c(?:h|hap)? 33", text.key(words)):
                return "acts/C-15.31"  # printed on the title page of the Canadian Environmental Protection Act, 1999
            return self._new("old/regnal-" + text.key(words).replace(" ", "-"), words, "UK", "act")
        juris = c.juris
        if juris == "?":  # "Regulation 175/83": of the province whose law is named just before, else the one the decision talks about
            before = [n for n in self.names if n.start < c.start and n.law and n.law.startswith("prov/") and c.start - n.end < 400]
            top = self._provinces().most_common(2)
            juris = before[-1].law.split("/")[1] if before else top[0][0] if top and (len(top) == 1 or top[0][1] >= 2 * top[1][1]) else "?"
            known = self.g.prov_regs.get(cites.reg_key(juris, c.number))
            if known:
                return known
        pre = "old" if juris == "CA" else "unknown" if juris == "?" else f"prov/{juris}"
        slug = text.key(words)
        if c.kind == "act" and c.year:
            slug = f"{'rs' if c.revision else 's'} {c.year} c {text.key(c.number)}" + (f" {text.key(c.supplement)}" if c.supplement else "")
        return self._new(f"{pre}/{slug.replace(' ', '-')}", words, juris, c.kind)

    def _lone_cites(self) -> None:
        """A citation printed without a title ("R.S.O. 1937, c. 118, s. 23") names its law too."""
        spans = sorted((n.start, max(n.full_end, n.cite.end if n.cite else 0)) for n in self.names)
        add, i = [], 0
        for c in self.cites:
            while i < len(spans) and spans[i][1] <= c.start:
                i += 1
            if i < len(spans) and spans[i][0] < c.end:
                continue
            if i and c.start - spans[i - 1][1] < 60 and re.search(r"[\[(](?:previously|formerly|now|later|am(?:ended|\.)?(?: by)?|ad\.|rep\.|r\.|en\.)[ ,]*$", self.t[spans[i - 1][1]:c.start]):
                continue  # "Income War Tax Act, R.S.C. 1927, c. 97 [previously S.C. 1917, c. 28]": the same Act's other volume
            if i and c.kind == "reg" and c.start - spans[i - 1][1] < 60 and re.fullmatch(r"[\s,;]*(?:as )?am(?:ended|\.)[^.\n]*|[;,] ?", self.t[spans[i - 1][1]:c.start]) and re.search(r"SOR/[\d-]+\W*$", self.t[spans[i - 1][0]:spans[i - 1][1]]):
                continue  # "SOR/93-133, as amended SOR/98-166; SOR/99-379": the instruments that amended the regulation just named
            law, _why = self.g.by_cite(c)
            add.append(Name(c.start, c.end, law or self._cited(c), "cite", self.t[c.start:c.end], c.kind, cite=c, full_end=c.end))
        if add:
            self.names = sorted(self.names + add, key=lambda n: n.start)

    def _tkey(self, n: Name) -> str:
        k = text.key(re.sub(r",? ?\(?(?:1[789]|20)\d\d(?:-\d\d)*\)?$", "", n.words)) if n.year else text.key(n.words)
        return k

    def _new(self, law_id: str, title: str, juris: str, kind: str) -> str:
        if kind == "act" and _AMENDING.match(title):
            kind = "amending"
        if law_id not in self.g.laws:
            self.local.setdefault(law_id, Law(law_id, title, juris, kind))
        return law_id

    def _from_evidence(self, n: Name) -> str | None:
        g, c = self.g, n.cite
        if c is not None:
            law, why = g.by_cite(c)
            if law and c.kind == "act" and why in ("annual", "provincial") and not g.titled(n.words, law, n.kind == "treaty"):
                law = None  # another Act of the same chapter: the printed title names it
                if n.law and n.law.startswith("acts/") and len(n.options) == 1:
                    return n.law  # a misprinted chapter after a federal title
            if law and c.kind == "reg" and why == "provincial" and n.kind != "act" and not re.search(r"\(", g.laws[law].title) and not g.titled(n.words, law):
                law = None
            if why == "number" and c.number in curated.OLD_NUMBERS and g.titled(n.words, law):
                return law
            if law and why == "number" and n.law and n.law.startswith("old/") and not g.titled(n.words, law):
                return n.law
            if c.juris == "REGNAL":
                between = self.t[n.end:c.start]
                if n.law in g.laws and g.laws[n.law].juris == "CA" and not n.law.startswith("acts/CONST"):
                    if re.search(r"\((?:U\.? ?K|Imp|Eng|G\. ?B)\w*\.?\)", between) or re.search(r"\b(?:British|English|Imperial) $", self.t[max(0, n.start - 9):n.start]):
                        return self._new("foreign/uk-" + self._tkey(n).replace(" ", "-"), n.words + " (U.K.)", "UK", n.kind)
                    if _OLD_REIGN.search(self.t[c.start:c.end]):  # "Marine Insurance Act, 19 Geo. 2, c. 37": older than Canada
                        return self._new("unknown/" + text.key(f"{n.words} {self.t[c.start:c.end]}").replace(" ", "-"), f"{n.words}, {self.t[c.start:c.end]}", "?", n.kind)
                if n.law and n.law.startswith("prov/") and n.options and _OLD_REIGN.search(self.t[c.start:c.end]):
                    return self._of_province(n)  # "Public Schools Act, 47 Geo. 3, c. 6": the chapter does not say which province
                return n.law or self._new("old/" + text.key(n.words).replace(" ", "-"), n.words, "CA", n.kind)
            if c.juris == "CA":
                if n.law and n.law.startswith(("acts/", "regulations/")) and not n.options[1:]:
                    # title and chapter are both federal: an amending chapter ("Canada Evidence Act, S.C. 2005, c. 32") does not move the title
                    return n.law
                if law:
                    if n.options and law in n.options:
                        return law
                    if n.law is None or n.law.startswith(("prov/", "old/")) or g.laws[n.law].juris != "CA":
                        if n.law and n.law.startswith("old/") and why in ("annual", "chapter"):
                            return n.law if g.laws[n.law].title.split(" (")[0] != g.laws[law].title else law
                        return law
                    return n.law
                fed = [x for x in n.options if g.laws[x].juris == "CA"]
                if fed:
                    return self._pick_option(n)
                if n.kind == "treaty" and not re.search(r"\b(?:Act|Loi)\b", n.words):  # "Canada-Austria Income Tax Convention, 1980, S.C. 1980-81-82-83, c. 44": the treaty, not the Act that enacts it
                    return n.law or self._new("int/" + self._tkey(n).replace(" ", "-"), n.words, "INT", "treaty")
                return self._new("old/" + text.key(n.words).replace(" ", "-"), n.words, "CA", n.kind)
            if law:
                return law
            opt = [x for x in n.options if g.laws[x].juris == c.juris]
            if opt:
                return opt[0]
            slip = g.by_cite(replace(c, juris="CA"))[0] if c.juris in PROVINCE_NAMES and c.kind == "act" else None
            if slip and slip in n.options:  # "Canadian Human Rights Act, RSQ 1985, c H-6": the federal title and chapter, one letter off
                return slip
            return self._new(f"prov/{c.juris}/" + text.key(n.words).replace(" ", "-"), n.words, c.juris, n.kind)
        juris = n.note[6:]
        opt = [x for x in n.options if g.laws[x].juris == juris or juris == "FOREIGN" and x.startswith("foreign/")]
        if opt:
            return opt[0]
        pre = "foreign" if juris == "FOREIGN" else f"prov/{juris}"
        return self._new(f"{pre}/" + text.key(n.words).replace(" ", "-"), n.words, juris, n.kind)

    def _other_country(self, n: Name) -> bool:
        """"India ... the Citizenship Act, 1955": a year no Canadian law of that title carries, next to another country's name."""
        near = self.t[max(0, n.start - 200):n.start] + self.t[n.end:n.end + 60]
        return bool(n.year) and n.law is not None and n.law.startswith("acts/") and n.year not in self.g.laws[n.law].title and n.year < "1985" and bool(_COUNTRY.search(near))

    def _pick_option(self, n: Name) -> str:
        """Several laws share the title: a federal one first (one with the printed year), then the only province."""
        g = self.g
        fed = [x for x in n.options if g.laws[x].juris == "CA"]
        lead = self.t[max(0, n.start - 12):n.start]
        if fed and re.search(r"\b(?:[Ff]ederal|fédérale?) $", lead):
            return fed[-1] if len(fed) == 1 else max(fed, key=lambda x: (g.laws[x].since if g.laws[x].since <= (self.date or "9") else "", x))
        if n.year:
            for x in n.options:
                if n.year in g.laws[x].title:
                    return x
        if n.options[0] == "old/federal-court-rules" and self.date >= "1998-06":
            return "regulations/SOR-98-106"  # the old title was kept in use for the new rules
        if len(fed) > 1 and self.date:  # an old law and its replacement share the title: the one in force on the decision's date
            known = [x for x in fed if g.laws[x].since <= self.date]
            if known:
                return max(known, key=lambda x: (g.laws[x].since, x.startswith("acts/")))
        return fed[0] if fed else self._of_province(n)

    def _of_province(self, n: Name) -> str:
        """No federal law has the printed title: the province the decision talks about, never just the first one that has such an Act."""
        g = self.g
        if g.laws[n.options[0]].juris not in PROVINCE_NAMES or n.options[0].startswith(("prov/QC/cc", "prov/QC/charter-french")) or re.search("|".join(PROVINCE_NAMES.values()), g.laws[n.options[0]].title):
            return n.options[0]
        if _ELECTIONS.fullmatch(n.words) and len(_NATION.findall(self.t)) > 2:  # a First Nation's own election law, not the province's
            n.how = "unknown"
            return self._new("unknown/first-nation-" + text.key(n.words).replace(" ", "-"), n.words, "?", n.kind)
        named = self._provinces()
        best = max(n.options, key=lambda x: named[g.laws[x].juris])
        top = max(named.values(), default=0)
        if n.note != "federal" and named[g.laws[best].juris] and named[g.laws[best].juris] * 4 >= top:
            return best
        k = text.key(n.words)
        same = {x.law for x in self.names if x.note.startswith("juris:") and x.law and text.key(x.words).endswith(" " + k)}
        if len(same) == 1:  # "the Judicature Act" where the decision also says "the Ontario Judicature Act"
            return next(iter(same))
        near = g.loose.get(loose_key(k), set())
        if len(near) == 1 and (n.note == "federal" or not top):  # "National Parks Act", "Dominion Elections Act"
            return next(iter(near))
        n.how = "unknown"
        return self._new("unknown/" + k.replace(" ", "-"), n.words, "?", n.kind)

    def _provinces(self) -> Counter:
        """How often the decision names each province."""
        if self.named_provinces is None:
            self.named_provinces = Counter(PROVINCES[text.key(m.group(0))] for m in _PROVINCE_WORD.finditer(self.t))
        return self.named_provinces

    def _unknown(self, n: Name) -> str | None:
        w = n.words.strip()
        if n.kind == "treaty" and re.search(r"(?:Convention|Covenant|Protocol|Treaty) \w", w):
            if re.match(r"(?:\w+ )?Protocol ", w) and not _TREATY_WORDS.search(w) or re.match(r"Treaty (?:to|for|(?:Land )?(?:Entitlement|Settlement)|Agreement)\b", w):
                n.how = "document"  # "Protocol on Email Communications with Clients", "Treaty Land Entitlement Agreement"
                return "doc/" + text.key(w)[:80].replace(" ", "-")
            k = text.key(re.sub(r"^(?:(?:19|18|20)\d\d )?(?:(?:United Nations|UN|International) )?", "", w))
            ids = self.g.names.get(k)
            return ids[0] if ids else self._new("int/" + k.replace(" ", "-"), w, "INT", "treaty")
        if w.startswith("An Act") or _AMENDING.match(w):
            return self._new("unknown/" + text.key(w)[:80].replace(" ", "-"), w, "CA", "act")
        if _DOC_CODE.fullmatch(w) or _BOOK.fullmatch(w):  # "Tremeear's Criminal Code": a book about the law
            n.how = "document"
            return "doc/" + text.key(w).replace(" ", "-")
        two = re.match(r"(Act|Code|Regulations?|Rules|Charter)\. [A-Z]", w)
        if two:  # "under subsection 20(1) of the Act. Orders issue": two sentences
            n.end = n.full_end = n.start + len(two.group(1))
            n.how, n.words, n.options, n.note, n.kind = "generic", two.group(1), (), "the", kind_of(two.group(1))
            return None
        if _DOC_TITLE.search(w) and not re.search(r"Remission|Regulation|Convention|Treaty|International|United Nations|UN ", w):
            n.how = "document"  # "Settlement Agreement", "Deportation Order": a document, not a law
            return "doc/" + text.key(w).replace(" ", "-")
        m = re.fullmatch(r"(?:[A-Z][\w.&-]* ){0,3}[A-Z][\w.&-]*(?:'s|s') (\w+)", w)
        if m and not re.match(r"(?:Queen|King|Commissioner)'s", w):  # "Applicant's Charter", "Canada's Constitution"
            n.how, n.words, n.start = "generic", m.group(1), n.end - len(m.group(1)) if self.t[n.end - len(m.group(1)):n.end] == m.group(1) else n.start
            return None
        if re.search(r"\b(?:Rule|RULE|règle)$", w):
            n.how = "skip"  # "ONTARIO PURSUANT TO RULE 369": a label, not a title
            return None
        two = _TWO_SHORT.fullmatch(w)
        if two and two.group(1) in self.g.short and two.group(2) in self.g.short and self.t.endswith(two.group(2), 0, n.end):
            n.start, n.words, n.how = n.end - len(two.group(2)), two.group(2), "short"  # "IRPA and IRP Regulations" are two laws
            return self.g.short[n.words]
        k = text.key(w).split()
        if k[-1] in _ROLE_KIND and all(x in _ADJ or x in _ROLE for x in k[:-1]) and any(x in _ROLE for x in k[:-1]) and w not in self.g.short:
            n.how = "vague"
            return None
        if all(x in _ADJ for x in k[:-1]):
            n.how = "generic"  # "Old Act", "Former Act"
            n.note = " ".join(k[:-1])
            return None
        if w == "RPD Rules":  # the Refugee Protection Division's rules of 2002, replaced in December 2012
            n.how = "short"
            new = "2012-256" in self.t or self.date >= "2012-12-15" and "2002-228" not in self.t
            return "regulations/SOR-2012-256" if new else "regulations/SOR-2002-228"
        if w == "General Rules" and "Harmonized System" in self.t:
            n.how = "short"
            return "int/harmonized-system-rules"
        if w == "United Nations Convention" and "refugee" in self.t and not re.match(r"\s(?:[Aa]gainst|[Oo]n|[Ff]or|[Tt]o|[Rr]elat)", self.t[n.end:n.end + 8]):
            n.how = "short"
            return "int/refugee-convention"
        if w == "Immigration Rules" and (_NOT_OUR_COURT.search(self.t) or not re.search(r"(?:\b[Tt]he |[\"'(\[\n])$", self.t[max(0, n.start - 5):n.start])):
            return self._new("unknown/immigration-rules", w, "?", n.kind)  # another country's rules, or no rules in particular
        if w in self.g.short:  # "the CSIS Act", "FC Rules"
            n.how = "short"
            return self.g.short[w]
        m = re.fullmatch(r"([A-Z&]{2,6}) (Acts?|Regulations?|Regs|Code|Rules)", w)
        if m:  # "EI Act" next to the Employment Insurance Act
            ini = m.group(1).replace("&", "") + m.group(2)[0]
            got = {x.law for x in self.names if x.how in ("title", "cite", "cite_elsewhere") and x.law and self.law(x.law) and _initials(self.law(x.law).title)[: len(ini)] == ini}
            if len(got) == 1:
                n.how = "short"
                return next(iter(got))
        if w == "Patents Act":  # the United Kingdom's; without its year next to our Patent Act, a misprint of that
            if not n.year and "Patent Act" in self.t:
                n.how = "title"
                return "acts/P-4"
            return self._new("foreign/uk-patents-act", "Patents Act (U.K.)", "UK", "act")
        near = self.g.loose.get(loose_key(" ".join(k))) if len(k) >= 3 else None
        if near and len(near) == 1:
            n.how = "title"
            return next(iter(near))
        for i in (3, 2, 1):  # "Ontario Act", "English Act": a law of that place without its title
            head = " ".join(k[:i])
            if len(k) > i and (head in PROVINCES or head in FOREIGN):
                juris = PROVINCES.get(head, "FOREIGN")
                if len(k) == i + 1 and k[-1] in ("act", "acts", "statute", "statutes"):
                    year, law = _FOUNDING.get(" ".join(k), ("", ""))
                    if year and (n.year == year or re.search(rf"\b{year}\b|\b33 Vict?\b", self.t)):
                        return law
                    n.how = "place"
                return self._new(("foreign/" if juris == "FOREIGN" else f"prov/{juris}/") + "-".join(k), w, juris, n.kind)
        return self._new("unknown/" + text.key(w).replace(" ", "-"), w, "?", n.kind)

    # ---- definitions
    def _definitions(self) -> None:
        t = self.t
        for i, n in enumerate(self.names):
            nxt = self.names[i + 1].start if i + 1 < len(self.names) else len(t)
            pos, stop = n.full_end, min(n.full_end + 170, len(t))
            nl = t.find("\n", pos, stop)
            stop = nl if nl >= 0 else stop
            if t[n.start - 1:n.start] in "([" and t[n.end:n.end + 1] in ")]":
                continue
            while True:
                m = _BRACKET.search(t, pos, stop)
                if not m or m.start() > nxt and m.start() > n.full_end + 3:
                    break
                gap = t[n.full_end:m.start()]
                if re.search(r"[.;] [A-Z]", gap.replace("s. ", "").replace("c. ", "")):
                    break
                got = False
                inserted = m.group(0)[0] == "[" and bool(_INSERTED.search(gap))  # "the former Immigration Act, R.S.C. 1985, c. I-2 and the [IRPA]": words put into a quotation declare nothing
                for w in () if inserted else _definition_words(m.group(1)):
                    law = self.law(n.law)
                    acr = re.sub(r"[^A-Z]", "", w)
                    generic = text.key(w) in ("act", "regulations", "regulation", "rules", "code", "charter", "convention", "loi", "reglement", "regles", "statute", "legislation", "order", "constitution", "regs", "tariff", "agreement", "protocol", "treaty")
                    ini = _initials(law.title if law else n.words) + _initials(n.words)
                    good = len(gap) <= 12 or generic or (len(acr) >= 2 and acr[:3] in ini) or (len(gap) <= 90 and re.search(KIND_WORD, w))
                    if generic and kind_of(w) != kind_of(n.words) and text.key(w) in ("regulations", "rules", "code", "charter", "convention", "regulation") and kind_of(n.words) != "treaty":
                        good = False
                    says = text.key(w).split()
                    if law and ("federal" in says and law.juris != "CA" or "provincial" in says and law.juris not in PROVINCE_NAMES):
                        good = False  # "s. 45 of the provincial Act (Corporations Tax Act ...)", "the federal Act": never the other one's law
                    if generic and (n.law or "").startswith("doc/") and kind_of(w) in ("act", "code", "reg", "rules", "charter", "constitution") and kind_of(w) != kind_of(n.words):
                        good = False  # "the Emergency Order made under the Species at Risk Act (the Act)"
                    if good:
                        whose = n
                        before = self.names[i - 1] if i else None
                        if generic and before is not None and before.law and (_AMENDING.match(n.words) or law and law.kind == "amending") and re.fullmatch(r"[\s,]*(?:as )?(?:last )?am(?:ended|\.)? (?:by|in)(?: the| an)? ?", t[before.full_end:n.start]):
                            whose = before  # "the Canada Shipping Act, R.S.C. 1985, c. S-9, as amended by an Act to Amend ..., S.C. 1998, c. 6 (the "Act")"
                        k = i
                        while k and self.names[k].how == "cite" and self.names[k].cite is not None and self.names[k].cite.kind == "reg" and self.names[k].start == self.names[k].cite.start and self.names[k - 1].cite is not None and self.names[k - 1].cite.kind == "reg" and re.fullmatch(r"(?:[\s,;()]|as amended|am\.|amended|by|and|SOR/[\d-]+)*", t[self.names[k - 1].full_end:self.names[k].start]):
                            k -= 1
                        whose = self.names[k] if k != i else whose  # "NOC Regulations, SOR/93-133, as amended SOR/98-166 and SOR/2008-211 (PM (NOC) Regulations)"
                        if _ITS_RULES.search(gap) and kind_of(n.words) == "act":
                            if not self.g.short.get(w):
                                continue
                            self.defs.append(Definition(n.start, w, self.g.short[w], generic, m.start(), m.end()))
                            continue  # "the Immigration and Refugee Protection Act ("IRPA") and its regulations ("IRPR")"
                        if not generic and i and k == i and n.start - self.names[i - 1].full_end < 120 and self.names[i - 1].law and not self._stands_for(w, n) and self._stands_for(w, self.names[i - 1]):
                            whose = self.names[i - 1]  # "Commissioner's Standing Orders (Grievances and Appeals), found in the RCMP Regulations, 2014 [CSO Appeals]"
                        means = "acts/CONST-1982" if whose.law == "acts/CANADA-1982" and re.search(r"Constitution|Charter", w) else whose.law  # "(... Schedule B to the Canada Act 1982 [Constitution Act, 1982])"
                        self.defs.append(Definition(n.start, w, means, generic, m.start(), m.end()))
                        got = True
                pos = m.end()
                if got:
                    n.full_end = m.end() if m.start() - n.full_end <= 3 else n.full_end
        self.by_def: dict[str, list[Definition]] = {}
        for d in self.defs:
            self.by_def.setdefault(text.key(d.words), []).append(d)

    def _stands_for(self, short: str, n: Name) -> bool:
        """Does a declared short name fit this law's title: its initials, or a telling word of it?"""
        law = self.law(n.law)
        titles = (n.words, law.title if law else n.words)
        caps = re.sub(r"[^A-Z]", "", short)
        return any(len(caps) >= 2 and caps[:3] in _initials(x) or _content(text.key(short)) & _content(text.key(x)) for x in titles)

    def defined(self, words: str, pos: int) -> str | None:
        """The law a short name was declared to mean: the last declaration before pos, else the first one after."""
        ds = self.by_def.get(text.key(words))
        if not ds:
            return None
        before = [d for d in ds if d.pos <= pos]
        return (before[-1] if before else ds[0]).law

    # ---- short names and generic words
    def _bare_generic(self) -> list[Name]:
        """"(Code, s. 2)", "Act s. 34": the bare word right before a section."""
        out = []
        for m in re.finditer(r"(?<![\w'-] )(?<![A-Z][a-z])(?:(?<=[(\[;,] )|(?<=[(\[\n]))(Act|Code|Regulations?|Rules|Charter|Constitution),? (?=(?:ss?\.?|section|art\.?|r\.) ?\d)", self.t):
            out.append(Name(m.start(1), m.end(1), None, "generic", m.group(1), kind_of(m.group(1)), full_end=m.end(1), note="the"))
        for m in re.finditer(r"(?:[Ss]ections?|(?<![\w'])[Ss]s?\.?) ?\d{1,2}(?:\.1)?(?:\([\da-z]\))*(?:,? (?:and|or|to) \d{1,2}(?:\([\da-z]\))*|, \d{1,2}(?:\([\da-z]\))*)* (Charter)(?![\w'-])(?! of\b| [Pp]arty| [Hh]ire)", self.t):
            out.append(Name(m.start(1), m.end(1), None, "generic", "Charter", "charter", full_end=m.end(1), note="the"))  # "a section 7 Charter application"
        for m in re.finditer(r"(?:\bAct|(?<![\w.])[A-Z]{3,6}) (?:and|or) (Regulations)(?![\w'-])(?! (?:[A-Z(]|respecting|concerning|for|to)\b)", self.t):
            out.append(Name(m.start(1), m.end(1), None, "generic", "Regulations", "reg", full_end=m.end(1), note="the"))  # "the Income Tax Act and Regulations"
        return out

    def _short_and_generic(self) -> None:
        t = self.t
        busy = [(n.start, max(n.end, n.full_end)) for n in self.names]
        busy.sort()
        starts = [b[0] for b in busy]

        def free(s: int, e: int) -> bool:
            i = bisect.bisect_right(starts, s) - 1
            if i >= 0 and busy[i][1] > s:
                return False
            return i + 1 >= len(busy) or busy[i + 1][0] >= e

        extra: list[Name] = []
        long_dash = set(self.dashes)
        # declared names that are words ("the Haiti Regulations", "NOC Regulations", "the Plan")
        multi = [k for k, ds in self.by_def.items() if not ds[0].generic and (" " in ds[0].words.strip() or not re.fullmatch(r"[A-Z.&()]+s?", ds[0].words))]
        for k in multi:
            w = self.by_def[k][0].words
            inner = [n for n in self.names if n.how in ("unknown", "place", "vague") and len(n.words) < len(w) and n.words in w]
            for n in inner:  # "WTO Agreement Implementation Act" is one declared name, not "Implementation Act"
                at = t.find(w, max(0, n.start - len(w)), n.end + len(w))
                if 0 <= at <= n.start and n.end <= at + len(w):
                    self.names = [y for y in self.names if not (at <= y.start and y.end <= at + len(w))]
                    self.names.append(Name(at, at + len(w), self.defined(w, at), "defined", w, kind_of(w), full_end=at + len(w)))
            if inner:
                self.names.sort(key=lambda n: n.start)
                busy[:] = sorted((n.start, max(n.end, n.full_end)) for n in self.names)
                starts[:] = [b[0] for b in busy]
            for m in re.finditer((r"(?<!\w)" if " " in w else r"(?<=[Tt]he )") + re.escape(w) + r"(?!\w)", t):
                if free(m.start(), m.end()):
                    extra.append(Name(m.start(), m.end(), self.defined(w, m.start()), "defined", w, kind_of(w), full_end=m.end()))
        for n in self.names:  # an unknown title that the decision declared as a short name
            if n.how in ("unknown", "title", "place", "vague"):
                d = self.defined(n.words, n.start)
                if d is None and n.how == "unknown":  # "the Environmental Protection Act" in a decision on the Canadian Environmental Protection Act, 1999
                    whole = {y.law for y in self.names if y.how in ("cite", "title", "cite_elsewhere") and (y.law or "").startswith("acts/") and re.match(r"(?:Canada|Canadian) " + re.escape(n.words) + r"\b", y.words)}
                    if len(whole) == 1 and "juris" not in n.note:
                        n.law, n.how = whole.pop(), "defined"
                if d and d != n.law and not (n.how == "title" and n.law and (n.law.startswith("acts/") and d.startswith(("unknown/", "acts/CANADA")) or n.law.startswith("int/") and d.startswith("int/"))):
                    n.law, n.how = d, "defined"
        for m in _ACR.finditer(t):
            w = m.group(0)
            law = self.defined(w, m.start())
            how = "defined"
            if law and law.startswith("unknown/") and w in self.g.short:
                law = self.g.short[w]
            if law is None:
                law, how = self.g.short.get(w) or self.g.short.get(w.replace(" ", "")), "short"
            if law and free(m.start(), m.end()):
                extra.append(Name(m.start(), m.end(), law, how, w, self.law(law).kind if self.law(law) else "act", full_end=m.end()))
        for m in re.finditer(r"\bB\. ?N\. ?A\. ?Act\b", t):  # printed with spaces in the old reports
            if free(m.start(), m.end()):
                extra.append(Name(m.start(), m.end(), "acts/CONST-1867", "short", m.group(0), "act", full_end=m.end()))
        for m in _SMALL_TITLES.finditer(t):  # "motion in writing pursuant to rule 369 of the federal courts rules"
            if free(m.start(1), m.end(1)):
                law = self.g.names[text.key(m.group(1))][0]
                extra.append(Name(m.start(1), m.end(1), law, "short", m.group(1), kind_of(m.group(1)), full_end=m.end(1)))
        if re.search(r"Bill of Rights", t) and "bill" not in self.by_def:
            for m in re.finditer(r"\b(?:[Ss]ections?|[Pp]ara(?:graph|\.)|ss?\.|cl\.) ?\d[\d().a-z]*(?: ?\([a-z]\))? of the (Bill)\b(?! (?:of|[A-Z\d]))", t):
                if free(m.start(1), m.end(1)):
                    extra.append(Name(m.start(1), m.end(1), "acts/C-12.3", "short", "Bill", "act", full_end=m.end(1)))
        if "Canada Pension Plan" in t and "plan" not in self.by_def:
            for m in _OF_THE_PLAN.finditer(t):  # "section 42 of the Plan"
                if free(m.start(1), m.end(1)):
                    extra.append(Name(m.start(1), m.end(1), "acts/C-8", "short", "Plan", "act", full_end=m.end(1)))
        for m in _GENERIC.finditer(t):
            if t[m.end():m.end() + 1] == "-" and not {m.end(), m.end() + 1} & long_dash:
                continue  # "the Act-based rule"; but "of the Act—when ..." ends there
            if not free(m.start(), m.end()) or not free(m.start("noun"), m.end()):
                continue
            extra.append(Name(m.start(), m.end(), None, "generic", m.group("noun"), kind_of(m.group("noun")), full_end=m.end(), note=text.fold((m.group("det") or "") + " " + (m.group("adj") or "")).strip()))
        extra += [n for n in self._bare_generic() if free(n.start, n.end)]
        self.names = sorted(self.names + extra, key=lambda n: (n.start, -n.end))
        out: list[Name] = []
        for n in self.names:
            if out and n.start < out[-1].end:
                continue
            out.append(n)
        self.names = out
