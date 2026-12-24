"""Link every case a decision refers to, once per case, and say why when there is no link (pure Python, no database).

A decision's citations are grouped by the case they mean (reader.py). A link is worked out for the case, from everything the decision
says about it: all its report numbers, its name, its year and its court. Every mention of the case then carries the same answer.

    library = Library(rows, forms=..., names=..., para_max=...)
    links = link_authorities(authorities, library, source_id, source_date)      -> one Link per case
    settle_several(...)                                                          -> short names that fit two cases

The evidence, strongest first:
  number      the number is a library decision's own number (its neutral citation or its report number)
  known number the number is one other decisions print beside a library decision's own number (citation_forms_v3.csv)
  name + year  the printed name, year and court fit one library decision and no other (a misprinted number, or a database number)
  known name   no number is printed, and the decisions that do print a number beside this name all mean one library decision
A name that contradicts the number stops the link: the case is then shown as a possible match, not linked.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import SequenceMatcher
from typing import Iterable

from .aliases import _near, _same, _words, fold, party_words, split_title
from .known import known_case_names, known_numbers, known_short_names, second_names
from .numbers import COURTS, FCJ_YEAR, find_numbers

# ---- plain reasons for a case with no link ------------------------------------------------------------------------------
OUT_IRB = "gap_irb_tribunal"                # a refugee or immigration tribunal decision
OUT_PRE2001 = "gap_pre2001_fc_fca"          # Federal Court or Federal Court of Appeal before 2001: not in the library
OUT_NOT_HELD = "gap_in_scope_not_held"      # one of the three courts, in the library's years, and not held
OUT_OTHER = "gap_other_court"               # another Canadian court or tribunal
OUT_ABROAD = "gap_other_country"            # a court of another country
OUT_DOCKET = "court_file_not_held"          # cited by its court file number alone, and no library decision has that file
NO_NUMBER = "no_number_printed"             # the decision prints a name and never a number
NO_ANCHOR = "no_full_citation"              # a short name the decision never explains
SEVERAL = "fits_several_cases"              # a short name that fits two or more cases cited here
DISAGREE = "name_and_number_disagree"       # the number is a library decision with another name
LATER = "later_than_this_decision"          # the number belongs to a decision made after this one
UNKNOWN_NUMBER = "number_not_recognised"    # a number of a series that does not say which court

_FED_REPORTS = {"FC", "FCR", "FTR", "NR", "FCJ", "ACF", "FCTD", "FCAJ"}
_NAME_DATE_SLACK = 400


def title_sides(title: str) -> tuple[str, str]:
    p = split_title(title or "")
    return (p[0], p[-1]) if len(p) > 1 else (title or "", "")


def _similar(a: str, b: str) -> bool:
    """Spelled almost alike: one or two letters apart in a long word."""
    a, b = re.sub(r"[^a-z]", "", a), re.sub(r"[^a-z]", "", b)
    if a == b or a and b and (a in b or b in a) and min(len(a), len(b)) >= 5:
        return True
    if min(len(a), len(b)) < 4 or abs(len(a) - len(b)) > 2:
        return False
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] <= (1 if min(len(a), len(b)) < 7 else 2)


_SPELL = [(re.compile(p, re.I), w) for p, w in (
    (r"\bA\.?\s?G\.?(?=\s|$)", "Attorney General"), (r"\bC\.?\s?B\.?\s?C\b\.?", "Canadian Broadcasting Corporation"), (r"\bN\.\s?S\.", "Nova Scotia"),
    (r"\bN\.\s?B\.", "New Brunswick"), (r"\bB\.\s?C\.", "British Columbia"), (r"\bP\.\s?E\.\s?I\.", "Prince Edward Island"), (r"\bTerre-Neuve(?:-et-Labrador)?\b", "Newfoundland"),
    (r"\bNfld\.?", "Newfoundland"), (r"\bColombie-Britannique\b", "British Columbia"), (r"\bNouveau-Brunswick\b", "New Brunswick"), (r"\bNouvelle-[ÉE]cosse\b", "Nova Scotia"),
    (r"\s*\((?:C\.?\s?A\.?|F\.?\s?C\.?(?:\s?A\.?|\s?T\.?\s?D\.?)?|T\.?\s?D\.?|S\.?\s?C\.?\s?C\.?|C\.?\s?A\.?\s?F\.?)\)", ""), (r"\(P\.?\s?G\.?\)", "(Attorney General)"), (r"\bDefense\b", "Defence"),
    (r"\bSociété Radio-Canada\b", "Canadian Broadcasting Corporation"), (r"\bpersonne désignée\b", "Named Person"), (r"\bCommissaire à l['’]information\b", "Information Commissioner"),
    (r"\bCommissaire de la Gendarmerie royale du Canada\b", "Commissioner of the Royal Canadian Mounted Police"), (r"\bOffice des transports\b", "Transportation Agency"),
    (r"\bTerritoires du Nord-Ouest\b", "Northwest Territories"), (r"\bCommissaire d(?:es|u)\b", "Commissioner of the"), (r"\bSociété du Barreau du\b", "Law Society of"), (r"\bT\.?\s?D\.? Bank\b", "Toronto Dominion Bank"),
    (r"\bCan\.", "Canada"), (r"\bComm\.(?=\s+for\b)", "Committee"), (r"\bOnt\.", "Ontario"), (r"\bQue\.", "Quebec"), (r"\bCanadien Pacifique\b", "Canadian Pacific"),
    (r"\bC\.?\s?P\.?\s?R\b\.?", "Canadian Pacific Railway"), (r"\bC\.?\s?N\.?\s?R\b\.?", "Canadian National Railway"),
)]
_LITTLE = {"of", "the", "and", "for", "de", "du", "des", "la", "le", "et", "in", "no"}


def _spelled_out(name: str) -> str:
    for rx, w in _SPELL:
        name = rx.sub(w, name)
    return name


def _acronym(printed: str, title: str) -> bool:
    """"PIPSC" for the Professional Institute of the Public Service of Canada; "R.D.S." for "S. (R.D.)"."""
    for one, other in ((printed, title), (title, printed)):
        for side in title_sides(one):
            short = re.sub(r"[^A-Za-z]", "", side)
            if not 3 <= len(short) <= 8 or short != short.upper():
                continue
            for full in title_sides(other):
                first = [w[0].upper() for w in re.findall(r"[^\W\d_][\w'’]*", fold(full)) if w.lower() not in _LITTLE]
                if "".join(first).startswith(short) or len(first) <= 4 and sorted(first) == sorted(short):
                    return True
    return False


def name_fits(printed: str | None, title: str) -> str:
    fit = _name_fits(printed, title)
    if fit == "differs":
        a, b = _spelled_out(printed), _spelled_out(title)
        if (a, b) != (printed, title):
            fit = _name_fits(a, b)
        if fit == "differs" and _acronym(printed, title):
            fit = "match"
    return fit


def _name_fits(printed: str | None, title: str) -> str:
    """"match" | "part" (some of it) | "differs" | "none" (nothing printed to compare)."""
    if not printed:
        return "none"
    l, r = title_sides(printed)
    tl, tr = title_sides(title)
    if r and tr and _same(l, r, tl, tr):
        return "match"
    have, want = party_words(printed), party_words(title)
    if tr and (party_words(tl) or party_words(tr)):
        want = party_words(tl) | party_words(tr)        # "Mounted Police Association of Ontario v. Canada": "Canada" says nothing, and "Mounted Police" does
    if not have:
        flat = _words(printed) - {"canada"}
        return "match" if flat and flat <= _words(title) else "none"
    if not want:
        return "differs" if len(have) else "none"
    joined = re.sub(r"[^a-z]", "", fold(title))
    hits = [w for w in have if w in want or any(_near(w, x) or _similar(w, x) for x in want) or len(w) >= 5 and w in joined]
    if not hits:
        joined_have = re.sub(r"[^a-z]", "", fold(printed))
        hits = [w for w in want if len(w) >= 5 and w in joined_have]
    if not hits:
        return "differs"
    if not (r and tr):
        return "match" if len(hits) == len(have) or len(hits) >= 2 else "part"
    return "part"


@dataclass
class Case:
    id: int
    court: str
    citation: str
    title: str
    date: str
    keys: tuple[str, ...] = ()
    dockets: set[str] = field(default_factory=set)
    parties: frozenset = frozenset()     # the words of every party on the decision's own first page

    @property
    def year(self) -> int | None:
        return int(self.date[:4]) if self.date[:4].isdigit() else None

    @property
    def cite_year(self) -> int | None:
        m = re.search(r"\d{4}", self.citation or "")
        return int(m.group(0)) if m else self.year


@dataclass
class Link:
    target: int | None
    rung: str | None = None           # neutral | reporter | name_year | name_group | docket | short_anchor (the table's own list)
    reason: str | None = None
    key: str | None = None
    name_check: str | None = None
    candidate: int | None = None
    split: dict[str, int] | None = None      # the case's numbers belong to two decisions of this name: number -> decision


_SCR_PAGE = re.compile(r"^(\d{4}(?: \d+)? SCR) (\d+)$")


class Library:
    """The decisions a citation can link to, found by number, by name and by court file."""

    def __init__(self, rows: Iterable[dict], forms: dict | None = None, names: dict | None = None, para_max: dict | None = None,
                 other_names: set | None = None) -> None:
        self.info: dict[int, Case] = {}
        self.by_key: dict[str, list[int]] = defaultdict(list)
        self.by_word: dict[str, list[int]] = defaultdict(list)
        self.by_docket: dict[str, list[int]] = defaultdict(list)
        self.forms = forms or {}      # number -> (decision, how many decisions print it so)
        self.names = names or {}      # printed name -> (decision, count)
        self.outside_names: dict[str, str] = {}     # printed name -> the number decisions print beside it, a case the library does not hold
        self.para_max = para_max or {}
        self.other_names = other_names or set()      # (printed name, decision): several decisions print this name beside the decision's own number
        for v in rows:
            if v.get("court") not in ("FC", "FCA", "SCC"):
                continue
            keys = list(v.get("keys") or [])
            if not keys:
                for value in (v.get("citation"), v.get("secondary_citation")):
                    for n in find_numbers((value or "") + " "):
                        keys.extend(n.keys)
            c = Case(int(v["id"]), v["court"], v.get("citation") or "", v.get("title") or "", str(v.get("date") or "")[:10], tuple(dict.fromkeys(keys)), set(), frozenset(v.get("parties") or ()))
            self.info[c.id] = c
            for k in c.keys:
                if c.id not in self.by_key[k]:
                    self.by_key[k].append(c.id)
            for w in party_words(c.title):
                self.by_word[w].append(c.id)
            for m in re.finditer(r"\b(IMM|DES|ITA|GST|T|A)-(\d{1,6})-(\d{2,4})\b", str(v.get("docket_number") or "")):
                file = f"{m.group(1)}-{int(m.group(2))}-{m.group(3)[-2:]}"
                c.dockets.add(file)
                self.by_docket[file].append(c.id)

        self._pages: dict[str, list[tuple[int, int]]] = defaultdict(list)      # volume of the Supreme Court Reports -> [(first page, decision)]
        for c in self.info.values():
            for k in c.keys:
                m = _SCR_PAGE.match(k)
                if m:
                    self._pages[m.group(1)].append((int(m.group(2)), c.id))
        for pages in self._pages.values():
            pages.sort()

    def report_page_holder(self, key: str) -> int | None:
        """The decision whose pages in the Supreme Court Reports hold this page, when the page is not a first page."""
        m = _SCR_PAGE.match(key)
        if not m or key in self.by_key:
            return None
        before = [i for p, i in self._pages.get(m.group(1), ()) if p < int(m.group(2))]
        return before[-1] if before else None

    def near_year(self, i: int, years: Iterable[int], slack: int = 1) -> bool:
        c = self.info[i]
        return any(abs(y - (c.cite_year or 0)) <= slack or abs(y - (c.year or 0)) <= slack for y in years)

    def same_name(self, name: str, years: Iterable[int], courts: set[str], slack: int = 1, before: str | None = None) -> list[int]:
        """Library decisions with this name, decided or cited in these years, in one of these courts."""
        l, r = title_sides(name)
        words = party_words(name)
        lists = [self.by_word[w] for w in words if w in self.by_word]
        if not lists:
            return []
        years = set(years)
        rarest = min(map(len, lists))
        pool = sorted({i for known in lists if len(known) == rarest for i in known})     # the rarest word of the name; two equally rare words both count, so the answer never depends on chance
        out = []
        for i in pool:
            c = self.info[i]
            if courts and c.court not in courts:
                continue
            if years and not self.near_year(i, years, slack):
                continue
            if before and c.date > before:
                continue
            tl, tr = title_sides(c.title)
            if r and tr and _same(l, r, tl, tr) and _both_sides(l, r, tl, tr):
                out.append(i)
        return out


def load_library(rows: Iterable[dict], para_max: dict | None = None) -> Library:
    """The library with the reference tables of this package (backend/ingest_v2/case_reader/data)."""
    lib = Library(rows, para_max=para_max)

    def one(key: str) -> int | None:
        ids = lib.by_key.get(key, ())
        return ids[0] if len(ids) == 1 else None

    lib.forms = {k: (one(v), n) for k, (v, n) in known_numbers().items() if one(v) is not None}
    lib.names = {k: (one(v), n) for k, (v, n) in known_case_names().items() if one(v) is not None}
    lib.outside_names = {k: v for k, (v, _) in known_case_names().items() if v not in lib.by_key}
    lib.other_names = {(k, one(v)) for k, v in second_names() if one(v) is not None}
    return lib


def _both_sides(l1: str, r1: str, l2: str, r2: str) -> bool:
    """A stricter reading for a match by name alone: every word that says which case it is must agree, whichever side is printed first."""
    a = party_words(l1) | party_words(r1)
    b = party_words(l2) | party_words(r2)
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    if not small:
        return False
    return all(w in big or any(_near(w, x) for x in big) for w in small)


_NEUTRAL_YEAR = re.compile(r"^(\d{4}) (?:FC|FCT|FCA|SCC) \d+$")


def _earliest(case: Case) -> str:
    """The decision's date, or the first day of its citation's year when the stored date belongs to another year (13 decisions have such a date)."""
    year = _NEUTRAL_YEAR.match(case.citation or "")
    return f"{year.group(1)}-01-01" if year and case.date and case.date[:4] != year.group(1) else case.date


def _latest(case: Case | None, stored: str | None) -> str | None:
    """The citing decision's date, or the last day of its citation's year when the stored date belongs to another year."""
    year = _NEUTRAL_YEAR.match(case.citation or "") if case else None
    return f"{year.group(1)}-12-31" if year and stored and str(stored)[:4] != year.group(1) else stored


def later(target: Case, source_date: str | None) -> bool:
    """Decided well after the citing decision. A few days' grace: dates of release and of judgment differ."""
    decided = _earliest(target)
    if not source_date or not decided:
        return False
    try:
        return date.fromisoformat(decided[:10]) > date.fromisoformat(source_date[:10]) + timedelta(days=45)
    except ValueError:
        return False


def _name_check(name: str | None, style: str, case: Case, lib: Library, names: Iterable[str] = ()) -> str:
    """How well the printed name fits the decision the number points to. The library title names one party only; the decision's own
    first page names them all ("Selliah" is Gnanaseharan's family name), and some decisions go by a second name everywhere."""
    fit = name_fits(name, case.title)
    if fit != "differs":
        return fit
    if any(name_fits(n, case.title) in ("match", "part") for n in names or ()):
        return "part"
    if (name_key(name), case.id) in lib.other_names and not lib.same_name(name or "", (case.cite_year or 0,), {case.court}) and not [i for i in lib.same_name(name or "", (), {case.court}) if _one_slip(case.keys, lib.info[i].keys)]:
        return "match"      # not a misprint several decisions copied from each other ("Elezi, 2007 FC 40" is 2007 FC 240)
    have = party_words(name)
    if have and case.parties:
        hits = [w for w in have if w in case.parties or len(w) >= 5 and any(_near(w, p) for p in case.parties)]
        if hits and (len(hits) * 2 >= len(have)):
            return "match"
    if have and case.parties and all(len(w) <= 4 for w in have):      # "A.T.V." for Angel Torres Villa
        letters = re.sub(r"[^A-Z]", "", title_sides(name)[0])
        if 2 <= len(letters) <= 4 and letters == re.sub(r"[^A-Za-z]", "", title_sides(name)[0]) and all(any(p[0].upper() == x for p in case.parties) for x in letters):
            return "part"
    want = party_words(case.title)
    if any(len(w) >= 3 and sorted(w) == sorted(x) for w in have for x in want):
        return "part"
    if _misspelt_party(name, case.title):
        return "part"
    if style == "short":      # not a case name at all ("per Justice Near"), unless a decision of that year and court is called so
        years = {(case.cite_year or 0) + d for d in (-1, 0, 1)}
        if not any(lib.info[i].court == case.court and lib.info[i].cite_year in years for w in have for i in lib.by_word.get(w, ())):
            return "none"
    return "differs"


def _misspelt_party(name: str | None, title: str) -> bool:
    """"Choudry v. Canada" for "Chowdhury v. Canada", beside the library decision's own number: one surname spelled two ways, against the same party."""
    (a, b), (c, d) = title_sides(name or ""), title_sides(title)
    if not (b and d):
        return False
    for x, y, u, w in ((a, b, c, d), (a, b, d, c)):
        one, two = sorted(party_words(x)), sorted(party_words(u))
        if len(one) == len(two) == 1 and not party_words(y) and not party_words(w) and one[0][:1] == two[0][:1] and SequenceMatcher(None, one[0], two[0]).ratio() >= 0.6:
            return True
    return False


def _rung_of(key: str) -> str:
    return "neutral" if re.match(r"^\d{4} (?:FC|FCT|FCA|SCC) \d+$", key) and not re.match(r"^19", key) else "reporter"


def link_authority(a, lib: Library, source_id: int, source_date: str | None = None, not_these: frozenset = frozenset()) -> Link:
    """The library decision this case is, or the reason there is none. ``a`` has name, keys, years, courts and numbers' groups."""
    name = a.name
    votes: dict[int, list[tuple[int, str]]] = defaultdict(list)     # decision -> [(weight, key)]
    for k in a.keys:
        for i in lib.by_key.get(k, ()):
            votes[i].append((100 if len(lib.by_key[k]) == 1 else 30, k))
        form = lib.forms.get(k)
        if form and k not in lib.by_key and form_possible(k, lib.info[form[0]]) and (not a.courts or lib.info[form[0]].court in a.courts or a.has_own_number(lib)):
            votes[form[0]].append((min(60, 10 + 10 * form[1]), k))
    votes.pop(source_id, None)
    for i in not_these:
        votes.pop(i, None)
    docket = [k for k in a.keys if re.match(r"^[A-Z]+-\d+-\d\d$", k)]
    ranked = []
    for i, vs in votes.items():
        fit = _name_check(name, a.style, lib.info[i], lib, a.names)
        if fit == "differs" and a.history_of is not None:
            fit = "none"        # "aff'd 2025 FCA 117": the name is the first judgment's, and the appeal can have another title
        learned = max((lib.forms[k][1] for _, k in vs if k in lib.forms), default=0)
        if fit != "differs" and not any(k in lib.by_key for _, k in vs) and a.years and not a.keys_are_neutral() and max(a.years) < (lib.info[i].cite_year or 0) and learned < 4:
            continue            # "(2002), 22 C.P.R. (4th) 361 (T.D.)" is not the appeal decided in 2003
        if learned == 1 and fit != "match" and not any(k in lib.by_key for _, k in vs) and a.years and all(_VOLUME.match(k) and not _VOLUME_OF_YEAR.match(k) for k in a.keys) and not a.years & {lib.info[i].year, lib.info[i].cite_year}:
            continue            # one decision alone prints "(2007), 60 C.P.R. (4th) 199" beside a judgment of 2006 with another name
        own_votes, other_votes = [w for w, k in vs if k in lib.by_key], [w for w, k in vs if k not in lib.by_key]
        ranked.append(({"match": 3, "part": 2, "none": 1, "differs": 0}[fit], sum(own_votes) + max(other_votes, default=0) / (10 if own_votes else 1), i, max(vs)[1], fit))
    ranked.sort(reverse=True)
    own = {i: fit for _, _, i, key, fit in ranked if key in lib.by_key}
    if len(own) > 1 and list(own.values()).count("match") > 1:      # "Charkaoui, 2007 SCC 9" and "Charkaoui, 2008 SCC 38" read as one case
        split = {k: lib.by_key[k][0] for k in a.keys if len(lib.by_key.get(k, ())) == 1 and own.get(lib.by_key[k][0]) == "match"}
        if len(set(split.values())) > 1:
            return Link(None, None, SEVERAL, ranked[0][3], "match", ranked[0][2], split)
    if ranked:
        rank, weight, i, key, fit = ranked[0]
        case = lib.info[i]
        if fit not in ("differs", "match") and later(case, source_date):
            other = _by_name(a, lib, source_id, source_date, not_these)
            return other or Link(None, None, LATER, key, fit, i)
        if fit != "differs" and (len(ranked) == 1 or ranked[1][0] < rank or ranked[1][1] < weight):
            if fit == "none" and weight < 30 and not a.has_own_number(lib):
                return Link(None, None, UNKNOWN_NUMBER if not outside_reason(a) else outside_reason(a), key, fit, i)
            if fit in ("part", "match") and name_fits(name, case.title) == "differs" and (name_key(name), i) not in lib.other_names:        # "Meredith, 2015 SCC 1" is 2015 SCC 2: the very name, one key away
                better = _misprinted(a, lib, source_id, source_date)
                if better:
                    return better
            if key not in lib.by_key and fit != "match" and lib.forms[key][1] < 5 or _misspelt_party(name, case.title) and fit == "part":
                better = _by_name(a, lib, source_id, source_date, not_these)       # "AstraZeneca AB v. Apotex (2007)", not another AstraZeneca case; "Hare, 2020 FC 73" for 763
                if better and better.reason == "name_and_year" and fit == "part" and case.cite_year in a.years and not _very_name(a, lib.info[better.target].title):
                    better = None       # the number was seen on a decision of that year whose name fits: "Commissioner of Official Languages v. Canada (2001), 194 F.T.R. 181"
                if better:
                    return better
            return Link(i, _rung_of(key) if key in lib.by_key else "reporter", None if key in lib.by_key else "known_number", key, fit, None)
        if fit != "differs":   # two library decisions share the number and nothing tells them apart
            return Link(None, None, SEVERAL, key, fit, i)
        other = _by_name(a, lib, source_id, source_date, not_these)
        if other:
            return other
        if weight >= 30 and key in lib.by_key:
            if a.name_from_note and len(lib.by_key[key]) == 1:
                return Link(i, _rung_of(key), None, key, "none")      # a note that prints the number alone: the name beside its mark was another case's
            return Link(None, None, DISAGREE, key, fit, i)
    if docket:
        hit = {i for k in docket for i in lib.by_docket.get(k, ()) if i != source_id}
        good = [i for i in hit if name_fits(name, lib.info[i].title) in ("match", "part") and not later(lib.info[i], source_date) and _same_day(a.dated, lib.info[i].date)]
        if len(good) == 1:
            return Link(good[0], "docket", None, docket[0], "match")
    if a.keys or a.years and a.courts:
        other = _by_name(a, lib, source_id, source_date, not_these)
        if other:
            return other
    if a.keys:
        why = outside_reason(a) or UNKNOWN_NUMBER
        if why == OUT_NOT_HELD and len(docket) == len(a.keys):
            why = OUT_DOCKET
        return Link(None, None, why, a.keys[0], "none" if not name else None, None)
    return _known_name(a, lib, source_id, source_date)


def _same_day(printed: str | None, decided: str) -> bool:
    """One court file holds several decisions: when the date is printed, it has to be this decision's (reasons can follow the order by some weeks)."""
    if not printed or len(decided) < 10:
        return True
    try:
        return abs((date.fromisoformat(printed) - date.fromisoformat(decided[:10])).days) <= 60
    except ValueError:
        return True


_CROWN_SIDE = re.compile(r"^(?:R\.?|Reg\.?|Regina|Rex|(?:Her|His|Sa|The|La|Le)?\s*(?:Majesty|Majesté)?\s*(?:the|la|le)?\s*(?:Queen|King|Reine|Roi|Crown))(?:\s.*)?$", re.I)


def name_key(name: str | None) -> str:
    """One spelling for a printed name: "R. v. Oakes", "Regina v. Oakes" -> "crown|oakes"; the order of the parties does not matter."""
    l, r = title_sides(re.sub(r"\([^)]*\)", " ", name or ""))
    sides = []
    for s in (l, r):
        w = sorted(party_words(s))
        sides.append(" ".join(w) if w else ("" if not s.strip() else "crown" if _CROWN_SIDE.match(s.strip()) else "government"))
    return "|".join(sorted(x for x in sides if x))


_DOCKET = re.compile(r"^[A-Z]+-\d+-\d\d$")


def files_of(a) -> set[str]:
    return {k for k in a.keys if _DOCKET.match(k)}


def _by_name(a, lib: Library, source_id: int, source_date: str | None, not_these: frozenset = frozenset()) -> Link | None:
    """Name, year and court fit exactly one library decision: the number is misprinted, or is a database number the library lacks."""
    if not a.name or not a.years:
        return None
    if a.style != "v":
        return _misprinted(a, lib, source_id, source_date)
    courts = {c for c in a.courts if c in ("FC", "FCA", "SCC")}
    if a.courts and not courts:
        return None
    if not courts:
        printed = {n[1] for n in map(number_info, (k for k in a.keys if not _DOCKET.match(k))) if n and n[1]}      # the court a neutral citation names itself
        if printed & {"SCC", "FC", "FCA"}:
            courts = printed & {"SCC", "FC", "FCA"}
        elif any(_is_federal_key(k) for k in a.keys):
            courts = {"FC", "FCA"}
        elif min(a.years) >= 2001 and any((number_info(k) or ("",))[0] == "any" for k in a.keys) and outside_reason(a) is None:
            courts = {"FC", "FCA", "SCC"}
        else:
            return None
    inside = {lib.report_page_holder(k) for k in a.keys} - {None, source_id}
    if len(inside) == 1:        # "[2002] 2 S.C.R. 523" for the case that starts at page 522: a page inside the decision
        i = inside.pop()
        if _name_check(a.name, a.style, lib.info[i], lib, a.names) in ("match", "part") and not later(lib.info[i], source_date):
            slip = _misprinted(a, lib, source_id, source_date) if not _very_name(a, lib.info[i].title) else None     # "Newfoundland Telephone, [1991] 1 S.C.R. 623" is [1992]
            return slip or Link(i, "name_year", "page_inside_decision", a.keys[0], "match")
    named = [i for i in lib.same_name(a.name, (), courts) if i != source_id and i not in not_these and not later(lib.info[i], source_date)]
    fits = [i for i in named if lib.near_year(i, a.years)]
    slips = [i for i in fits if _one_slip(a.keys, lib.info[i].keys)] or [i for i in named if _one_slip(a.keys, lib.info[i].keys)]
    if len(fits) > 6:        # "Singh v. Canada, 2025 FC 437": some other Singh always stands one digit away
        slips = []
    if len(slips) == 1:
        return Link(slips[0], "name_year", "number_misprinted", a.keys[0], "match")
    if not named:
        slip = _misprinted(a, lib, source_id, source_date)
        if slip:
            return slip
    files = files_of(a)
    if files:       # the court file printed is not this decision's: another decision about the same person
        fits = [i for i in fits if not lib.info[i].dockets or lib.info[i].dockets & files]
    fits = [i for i in fits if _same_day(a.dated, lib.info[i].date)]
    fits = [i for i in fits if all(_year_possible(k, lib.info[i]) and database_date_fits(k, lib.info[i]) is not False for k in a.keys)]
    exact = [i for i in fits if lib.info[i].cite_year in a.years]
    if exact and (a.courts or not any(_VOLUME_OF_YEAR.match(k) for k in a.keys)):      # "[2004] 2 F.C.R. 372" can be a decision of 2003
        fits = exact
    if any(re.match(r"^(?:\d{4} )?\d+ NR \d+$", k) for k in a.keys):
        fits = [i for i in fits if lib.info[i].court != "FC"]        # the National Reporter prints the two appeal courts
    if not exact and a.keys and all(_VOLUME.match(k) and not _VOLUME_OF_YEAR.match(k) for k in a.keys):
        fits = [i for i in fits if lib.info[i].year in a.years]      # "(2003), 238 F.T.R. 194": the year in round brackets is the decision's own
    if len(fits) != 1:
        return None
    c = lib.info[fits[0]]
    # Tried on 25,000 citations that print a decision's own number beside a report's, with the own number hidden: name, year and court found
    # the right decision 98 to 99 times in 100, and most of the others were misprints in the citing decision.
    if _has_scope_neutral(a.keys):
        return None
    told = a.courts and len(courts) == 1 or any(_is_federal_key(k) or _SCR_PAGE.match(k) for k in a.keys)
    if not (told and min(a.years) >= 2001 or courts == {"SCC"} and exact or _rare_name(a.name, lib) and _FEDERAL_PARTY.search(a.name) or any(database_date_fits(k, c) for k in a.keys)):
        return None
    return Link(c.id, "name_year", "name_and_year", a.keys[0] if a.keys else None, "match")




def database_date_fits(key: str, case: Case) -> bool | None:
    """Does the date this F.C.J. number stands for fit the decision? None when the number is of another kind or the year is not measured."""
    m = re.match(r"^(\d{4}) (?:FCJ|ACF) (\d+)$", key)
    if not m or int(m.group(1)) not in FCJ_YEAR or len(case.date) < 10:
        return None
    try:
        day = date.fromisoformat(case.date[:10])
    except ValueError:
        return None
    printed = int(m.group(1)) + int(m.group(2)) / FCJ_YEAR[int(m.group(1))]
    return abs(printed - (day.year + day.timetuple().tm_yday / 365)) <= 0.08


def form_possible(key: str, case: Case) -> bool:
    """Can this printed number belong to this library decision? The year must allow it, and so must the series: the Federal Court Reports hold no
    Supreme Court decisions, and the English reports hold none of our three courts ("[1912] A.C. 333" is the Privy Council, on appeal)."""
    group = (number_info(key) or (None,))[0]
    if group in ("uk", "us", "abroad", "irb"):
        return False
    m = re.match(r"^(?:\d{4} )?(?:\d+ )?([A-Z]+)", key)
    series = m.group(1) if m else ""
    if series in ("FC", "FCR", "FTR", "FCJ", "ACF", "FCTD", "FCAJ", "EXCR") and case.court == "SCC" or series in ("SCR", "SCJ", "ACS") and case.court != "SCC":
        return False
    return _year_possible(key, case)


def _year_possible(key: str, case: Case) -> bool:
    """A report comes out in the year of the decision or up to three years after; a database numbers the decision in its own year.
    "[2000] 3 F.C. 371" cannot be a decision of 2001: it is the judgment appealed from."""
    m = re.match(r"^(\d{4}) (?:\d+ )?([A-Z]+)", key)
    if not m or not case.cite_year:
        return True
    gap = int(m.group(1)) - min(case.cite_year, case.year or case.cite_year)
    if m.group(2) in ("FCJ", "ACF", "FCTD", "FCAJ", "SCJ", "ACS", "CANLII", "FC", "FCT", "FCA", "SCC") and re.match(r"^\d{4} [A-Z]+ \d+$", key):
        return 0 <= gap <= 1
    return 0 <= gap <= 3


_VOLUME = re.compile(r"^(?:\d{4} )?\d+ [A-Z][A-Z0-9]* \d+$")
_VOLUME_OF_YEAR = re.compile(r"^\d{4} \d+ (?:FC|FCR|SCR) \d+$")
_FEDERAL_PARTY = re.compile(r"(?i)\bCanada\s*\(|\bv\.?\s+(?:Canada|M\.?C\.?I\.?|(?:the\s+)?Minister\s+of\s+(?:Citizenship|Employment|National|Public))\b")


def _misprinted(a, lib: Library, source_id: int, source_date: str | None) -> Link | None:
    """"Rizzo & Rizzo Shoes Ltd. (Re), [1988] 1 S.C.R. 27" for [1998]: one keystroke away stands a decision of that very name."""
    if any(_has_slip_room(k) is False for k in a.keys):
        return None
    if re.match(r"(?:(?:Mr|Mrs|Ms|Madam|Madame)\.?\s+)?(?:Chief\s+|Associate\s+)*(?:Justice|Juge|Prothonotary|Judge)\b", a.name or "") and any(k in lib.by_key and _has_scope_neutral((k,)) for k in a.keys):
        return None     # "the Judgment of Justice Campbell, 2009 FC 982": the judge, not a case called Campbell
    hits = {}
    for k in a.keys:
        for other in _one_key_away(k):
            for i in lib.by_key.get(other, ()):
                if i != source_id and _very_name(a, lib.info[i].title) and len(lib.same_name(a.name, a.years, {lib.info[i].court})) <= 6 and not later(lib.info[i], source_date):
                    hits[i] = k
    if len(hits) != 1:
        return None
    i, k = next(iter(hits.items()))
    return Link(i, "name_year", "number_misprinted", k, "match")


def _very_name(a, title: str) -> bool:
    (l, r), (tl, tr) = title_sides(a.name), title_sides(title)
    if r and tr:
        return _same(l, r, tl, tr) and _both_sides(l, r, tl, tr)
    return not r and bool(party_words(a.name)) and party_words(a.name) == party_words(title)


def _has_slip_room(key: str) -> bool:
    return bool(re.match(r"^\d{4} (?:(?:\d )?SCR|FC|FCT|FCA|SCC) \d+$", key))


def _one_key_away(key: str) -> set[str]:
    """Every number that is one wrong or two swapped digits from this one."""
    out = set()
    at = [i for i, ch in enumerate(key) if ch.isdigit()]
    for i in at:
        out.update(key[:i] + d + key[i + 1 :] for d in "0123456789" if d != key[i])
        if i + 1 < len(key) and key[i + 1].isdigit():
            out.add(key[:i] + key[i + 1] + key[i] + key[i + 2 :])
    return out - {key}


def _rare_name(name: str, lib: Library) -> bool:
    return len(lib.same_name(name, (), set(), 1)) <= 3


def _has_scope_neutral(keys) -> bool:
    return any(re.match(r"^20\d\d (?:FC|FCT|FCA|SCC) \d+$", k) for k in keys)


def _is_federal_key(k: str) -> bool:
    m = re.match(r"^(?:\d{4} )?(?:\d+ )?([A-Z]+?)(?:\d\w*)? \d+$", k)
    return bool(m) and m.group(1) in _FED_REPORTS


def _one_slip(keys, target_keys) -> bool:
    """Two numbers one keystroke apart: "2008 FC 1234" and "2008 FC 1243", "2007 FCA 12" and "2008 FCA 12"."""
    for k in keys:
        for t in target_keys:
            if k == t or k.split(" ")[1:2] and re.sub(r"\d", "", k) == re.sub(r"\d", "", t) and _slip(k, t):
                return True
    return False


def _slip(a: str, b: str) -> bool:
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 1 or len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]
    s, l = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(s) and s[i] == l[i]:
        i += 1
    return s[i:] == l[i + 1 :]


def _known_name(a, lib: Library, source_id: int, source_date: str | None) -> Link:
    """A full name with no number: linked only when the decisions that do give a number beside this name all mean one library decision."""
    if a.style == "short":
        known = known_short_names().get(a.name or "")
        ids = lib.by_key.get(known[0], ()) if known else ()
        if len(ids) != 1 or ids[0] == source_id or later(lib.info[ids[0]], source_date):
            return Link(None, None, NO_ANCHOR)
        if a.name == "Vavilov":     # the one short name Daniel lets stand without a full citation (2026-12-14): always 2019 SCC 65
            return Link(ids[0], "short_anchor", "vavilov_scc", known[0], "match")
        return Link(None, None, NO_ANCHOR, None, None, ids[0])
    hit = lib.names.get(name_key(a.name))
    if hit and hit[0] != source_id and hit[0] in lib.info and not later(lib.info[hit[0]], source_date):
        if hit[1] >= 6 and name_fits(a.name, lib.info[hit[0]].title) == "match" and (not a.years or lib.info[hit[0]].cite_year in a.years):
            return Link(hit[0], "name_group", "known_name", None, "match")
        return Link(None, None, NO_NUMBER, None, None, hit[0])
    key = lib.outside_names.get(name_key(a.name))
    if key and a.style == "v":      # no number here, but other decisions print one: which court it is, is known
        info = number_info(key)
        year = info[2] if info else None
        why = outside_reason(CaseRef(0, a.name, "v", [key], {year} if year else set(), set()))
        if why:
            return Link(None, None, why, key)
    return Link(None, None, NO_NUMBER)


_DATABASE_2001 = re.compile(r"^2001 (?:FCJ|ACF|FCTD|FCAJ) ")      # a database numbers a decision in its own year; a printed report comes later


def outside_reason(a) -> str | None:
    """Which court the number belongs to, when that is why there is no link."""
    groups = set()
    pre = held = False
    for n in getattr(a, "number_info", None) or [number_info(k) for k in a.keys]:
        if n is None:
            continue
        group, court, year = n
        if group == "scope" or court in ("SCC", "FC", "FCA"):
            if court in ("FC", "FCA", "FCT") and year and year < 2001:
                pre = True
            else:
                held = True
        elif group and group != "any":
            groups.add(group)
    courts = set(a.courts)
    years = a.years
    if "fed_report" in groups and not held and years and (max(years) < 2001 or max(years) == 2001 and not any(_DATABASE_2001.match(k) for k in a.keys)):
        return OUT_PRE2001       # "[2001] 1 F.C. 30" and "199 F.T.R. 64" are decisions of 2000
    if held and not pre:
        return OUT_NOT_HELD
    if pre or (courts & {"FC", "FCA"} or "fed_report" in groups) and years and max(years) < 2001:
        return OUT_PRE2001
    if "irb" in groups or "IRB" in courts:
        return OUT_IRB
    if groups & {"abroad", "uk", "us"} and not groups & {"prov", "fed", "tribunal"}:
        return OUT_ABROAD
    if groups & {"prov", "fed", "tribunal", "uk", "us", "abroad"} or courts - {"FC", "FCA", "SCC"}:
        return OUT_OTHER
    if "fed_report" in groups or courts & {"FC", "FCA"}:
        return OUT_NOT_HELD if years and min(years) >= 2001 else OUT_PRE2001
    return None


# Private reports by subject that print Federal Court decisions beside those of the provinces: the number alone does not say which court.
_ANY_COURT = {"CPR", "IMMLR", "DTC", "CTC", "ADMINLR", "CELR", "CHRR", "CLLC", "DLR", "CRR"}


def number_info(key: str) -> tuple[str | None, str | None, int | None] | None:
    """(group, court, year) that a number key says about its decision."""
    from .numbers import RARE_REPORTS, REPORTS

    m = re.match(r"^(\d{4}) ([A-Z]{2,12}) \d+$", key)
    if m and m.group(2) in COURTS and (int(m.group(1)) >= 1997 or m.group(2) == "SCC"):
        group = COURTS[m.group(2)][1]
        return group, {"FCT": "FC"}.get(m.group(2), m.group(2)), int(m.group(1))
    if m and m.group(2) in ("FCJ", "ACF", "FCTD", "FCAJ"):
        return "fed_report", None, int(m.group(1))
    if m and m.group(2) in ("SCJ", "ACS"):
        return "scope", "SCC", int(m.group(1))
    if m and m.group(2) in ("SCCA", "CSCR", "TCJ", "ACI", "CMAJ", "CHRD", "CLRBD", "CIRBD", "CITTD", "CCTD", "PSSRB", "CPSLRB", "PSLRB"):
        return "fed", None, int(m.group(1))
    if m and m.group(2) in ("RPDD", "RADD", "IADD", "IDD", "CRDD", "SSRD"):
        return "irb", None, int(m.group(1))
    if m and m.group(2) == "CARSWELLNAT":
        return "any", None, int(m.group(1))      # Westlaw's numbers for the federal courts and tribunals
    if m and re.fullmatch(r"(?:O|A|BC|S|M|NS|NB|N|Q|J|PEI|Y|NWT|NU|ALTA)J|JQ|CARSWELL(?:ONT|BC|ALTA|QUE|MAN|SASK|NS|NB|NFLD|PEI|YUKON|NUN|NWT)|LN\w+", m.group(2)):
        return "prov", None, int(m.group(1))
    m = re.match(r"^(?:(\d{4}) )?(?:\d+ )?(?:LR)?([A-Z]+?)(?:\d{1,2}(?:D|TH|ST))? \d+$", key)
    if m:
        year = int(m.group(1)) if m.group(1) else None
        if m.group(2) in ("SCR",):
            return "scope", "SCC", year
        group = "abroad" if m.group(2) == "SCC" else REPORTS.get(m.group(2)) or RARE_REPORTS.get(m.group(2))      # "(1997) 1 SCC 272" is India's
        if group == "fed":
            return "fed_report", None, year
        if m.group(2) in _ANY_COURT:
            return "any", None, year
        return group, None, year
    if re.match(r"^(?:JE|DTE|REJB|EYB|BE|JT) ", key):
        return "prov", None, None
    if re.match(r"^(?:IMM|T|A|DES|ITA|GST)-\d+-\d\d$", key):
        y = int(key[-2:])
        return "scope", "FCA" if key.startswith("A-") else "FC", (1900 if y > 40 else 2000) + y
    return None


@dataclass
class CaseRef:
    """One case of one decision, as the linker needs it (built from the reader or from stored rows)."""

    index: int
    name: str | None
    style: str
    keys: list[str]
    years: set[int]
    courts: set[str]
    names: list[str] = field(default_factory=list)
    history_of: int | None = None
    dated: str | None = None
    name_from_note: bool = False       # the number stands alone in a note and the name was taken from the text beside the note's mark

    def keys_are_neutral(self) -> bool:
        return any(re.match(r"^\d{4} (?:FC|FCT|FCA|SCC) \d+$", k) for k in self.keys)

    def has_own_number(self, lib: Library) -> bool:
        return any(k in lib.by_key for k in self.keys)


def link_authorities(refs: list[CaseRef], lib: Library, source_id: int, source_date: str | None) -> dict[int, Link]:
    source_date = _latest(lib.info.get(source_id), source_date)
    # "Xie, [2004] 2 F.C.R. 372, aff'd 2004 FCA 250": the first number is not the appeal's
    steps: dict[int, set[int]] = defaultdict(set)
    numbers = {a.index: {i for k in a.keys if len(lib.by_key.get(k, ())) == 1 for i in lib.by_key[k]} for a in refs}
    for a in refs:
        if a.history_of is not None:
            steps[a.history_of] |= numbers[a.index]
            steps[a.index] |= numbers.get(a.history_of, set())
    links = {a.index: link_authority(a, lib, source_id, source_date, frozenset(steps[a.index] - numbers[a.index])) for a in refs}
    # Footnotes of old reports can be one off: the number printed for one case is another case named in the same decision.
    for a in refs:
        wrong = links[a.index]
        if wrong.reason != DISAGREE:
            continue
        title = lib.info[wrong.candidate].title
        owners = [b for b in refs if b.index != a.index and b.style == "v" and links[b.index].target is None and name_fits(b.name, title) == "match" and party_words(b.name)]
        if len(owners) == 1:
            links[owners[0].index] = Link(wrong.candidate, "reporter", "number_in_next_note", wrong.key, "match")
    return links


_ROLES = {"applicant", "applicants", "respondent", "respondents", "appellant", "appellants", "plaintiff", "plaintiffs", "defendant", "defendants", "intervener", "interveners", "date", "scr", "docket", "judgment"}
_CAPTION_START = re.compile(r"\bBETWEEN\s*:?|\bENTRE\s*:|\bIN THE MATTER OF\b|\bDANS L.AFFAIRE\b|\bIndexed as\b", re.I)
_CAPTION_END = re.compile(r"\n\s*(?:REASONS|JUDGMENT|ORDER|MOTIFS|JUGEMENT|ORDONNANCE|PUBLIC\b|Present\s*:|PRESENT\s*:|Coram|CORAM|Heard at|1[89]\d\d\s*:|ON APPEAL|APPEAL)")


def caption_words(head: str, style_of_cause: str = "") -> frozenset:
    """The words of every party named on a decision's first page and in its style of cause at the end."""
    m = _CAPTION_START.search(head)
    if m is None and "Supreme Court of Canada" in head:
        m = re.search(r"Supreme Court of Canada", head)
    region = ""
    if m is not None:
        e = _CAPTION_END.search(head, m.end() + 5)
        region = head[m.end() : min(e.start() if e else len(head), m.end() + 2500)]
    words: set[str] = set()
    for line in re.split(r"[\n,;]", region + "\n" + (style_of_cause or "")):
        words |= party_words(line)
    return frozenset(w for w in words if len(w) > 2 and not w.isdigit() and w not in _ROLES)


def pin_paragraph(pins: Iterable[str]) -> int | None:
    """The highest paragraph number a pinpoint prints ("at paras 43-45"), or None when it cites pages."""
    best = None
    for p in pins or ():
        if re.search(r"\bpara|\u00b6|\[\d", p, re.I):
            for n in re.findall(r"\d+", re.sub(r"(\d)[,\u00a0 ](\d{3})\b", r"\1\2", p)):
                best = max(best or 0, int(n))
    return best


def _level(ref: CaseRef) -> int:
    if "SCC" in ref.courts:
        return 3
    return 2 if "FCA" in ref.courts or any(re.match(r"^\d{4} [A-Z]*CA \d+$", k) for k in ref.keys) else 1


def leading_judgment(fits: Iterable[int], refs: dict[int, CaseRef]) -> int | None:
    """One case at two levels of court under the same name: the short name means the highest judgment when that one is also cited first.
    Checked against 495 decisions read by hand: right in all 33 places it decides. In any other order it stays open."""
    group = [refs[i] for i in fits if i in refs]
    if len(group) < 2 or any(g.style != "v" for g in group):
        return None
    first = min(group, key=lambda g: g.index)
    if any(not _both_sides(*title_sides(first.name or ""), *title_sides(g.name or "")) for g in group if g is not first):
        return None
    top = [g for g in group if _level(g) == max(_level(x) for x in group)]
    if len(top) != 1 or top[0] is not first:
        return None
    year = max(first.years, default=0)
    return first.index if year and all(0 <= year - max(g.years, default=0) <= 10 for g in group) else None


def settle_several(fits: Iterable[int], links: dict[int, Link], lib: Library, pins: Iterable[str] = (), refs: dict[int, CaseRef] | None = None) -> tuple[Link, tuple[int, ...]]:
    """A mention that fits two or more cases of the decision: linked when they are one library decision after all, or when the paragraph
    it cites exists in only one of them. Otherwise it says so, with the library decisions it could mean."""
    found = [links[i] for i in fits if i in links]
    targets = list(dict.fromkeys(x.target for x in found if x.target))
    if len(targets) > 1:
        para = pin_paragraph(pins)
        if para:
            able = [t for t in targets if not lib.para_max.get(t) or lib.para_max[t] >= para]
            sure = [t for t in targets if lib.para_max.get(t)]
            if len(able) == 1 and len(sure) == len(targets) and all(x.target for x in found):
                return Link(able[0], "short_anchor", "only_one_has_paragraph", None, "match"), ()
    if refs is not None:
        lead = leading_judgment(fits, refs)
        if lead is not None and links.get(lead):
            x = links[lead]
            para = pin_paragraph(pins)
            if not (x.target and para and lib.para_max.get(x.target) and lib.para_max[x.target] < para):
                return Link(x.target, "short_anchor" if x.target else None, "leading_judgment" if x.target else x.reason, x.key, x.name_check, x.candidate), ()
    if targets and len(targets) == 1:
        rest = [x for x in found if not x.target]
        if all(x.reason in (NO_NUMBER, NO_ANCHOR) for x in rest):
            one = next(x for x in found if x.target)
            return Link(one.target, "short_anchor", None, one.key, one.name_check), ()
        return Link(None, None, SEVERAL), tuple(targets)
    if targets:
        return Link(None, None, SEVERAL), tuple(targets)
    reasons = {x.reason for x in found}
    return Link(None, None, reasons.pop() if len(reasons) == 1 else SEVERAL), ()


_STYLE_OF_CAUSE = re.compile(r"(?:STYLE OF CAUSE|INTITUL[ÉE])\s*:?\s*(.{5,500}?)(?:PLACE OF|DATE OF|LIEU|\n\n\n)", re.S)


def style_of_cause(tail: str) -> str:
    """The style of cause printed on the solicitors' page of Federal Court and Federal Court of Appeal decisions."""
    m = _STYLE_OF_CAUSE.search(tail)
    return m.group(1) if m else ""
