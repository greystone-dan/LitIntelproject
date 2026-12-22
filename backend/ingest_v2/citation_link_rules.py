"""Evidence rules of the citation resolver (0.12.0): what the decision itself prints decides which library decision a citation means.

Pure helpers used by citation_resolve.resolve_decision; no database, no network, no model.

  numbers   the same decision is printed under several numbers (neutral, SCR, FCJ, FTR, DLR ...). A learned list
            (citation_forms_v2.csv) says which library decision a number belongs to; a Quicklaw or CanLII number of the three
            courts is a second number for a decision, not another court's citation
  name      when the printed numbers point at two decisions, or at none because one digit is off, the printed name picks one
  alias     a short name the decision defines itself ("... 2008 SCC 27 [Yan]") means the citation it was defined on
  party     a bare name that is a party of the decision being read is that party, not an earlier case of the same name
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from backend.ingest_v2.title_check import _tokens, compare_name

FORMS_FILE = Path(__file__).with_name("citation_forms_v2.csv")

# ---------------------------------------------------------------------------------------------- numbers
# Quicklaw and CanLII numbers of the Federal Courts and the Supreme Court: a second number for a decision, not another court.
_SECOND_NUMBER = re.compile(r"^\d{4} (?:FCJ|ACF|SCJ|ACS|FCTD|CANLII|CARSWELLNAT) \d+$")
_SERIES = r"(?:FTR|NR|ACWS\w*|DLR(?:2D|3D|3RD|4TH|4E)|CPR(?:2D|3D|4TH)|IMMLR\w*|ADMINLR\w*|CCC(?:2D|3D)|CRR\w*|CCEL\w*|CR(?:3D|4TH|5TH|6TH|7TH)|WCB\w*|OR3D)"
# Numbers safe to learn: one per decision, or a series whose volumes never restart, or any reporter with its year. A volume that
# restarts every year printed without the year ("2 FC 451") names a different decision each year and is never used.
FORM_ID = re.compile(rf"^(?:\d{{4}} (?:FCJ|ACF|SCJ|ACS|FCTD|CANLII|CARSWELLNAT) \d+|\d+ {_SERIES} \d+|(?:19|20)\d{{2}} \d+ [A-Z]+\w* \d+)$")
_YEAR_VOLUME = re.compile(r"^\d{4} (\d+ (?:SCR|FC|FCR|DLR|WWR|AC|CNLR) \d+)$")
_YEARLESS_VOLUME = re.compile(r"^\d{1,2} (?:SCR|FC|FCR|DLR|WWR|AC|CNLR) \d+$")
_SCR_KEY = re.compile(r"^(\d{4}) (\d+ SCR \d+)$")
MIN_SUPPORT_NAMELESS = 2        # a row that prints no name needs the number seen in two or more citing decisions


def load_forms(path: Path | str | None = None) -> dict[str, tuple[int, int]]:
    """{number: (library decision, citing decisions it was learned from)}; built by scripts/research/build_citation_forms_v2.py."""
    f = Path(path) if path else FORMS_FILE
    if not f.exists():
        return {}
    with open(f, newline="", encoding="utf-8") as fh:
        return {r["id"]: (int(r["target"]), int(r["decisions"])) for r in csv.DictReader(fh)}


def without_shared_volume_keys(ids: list[str]) -> list[str]:
    """Drop "3 SCR 110" when the row prints "1994 3 SCR 110": the volume restarts every year, so the short key also names the
    decisions at that page of every other year ([1991] 3 SCR 110)."""
    if not any(_YEAR_VOLUME.match(i) for i in ids):
        return list(ids)
    return [i for i in ids if not _YEARLESS_VOLUME.match(i)]


def is_second_number(key: str) -> bool:
    return bool(_SECOND_NUMBER.match(key))


def form_target(ids: list[str], forms: dict) -> tuple[int, str, int] | None:
    """The one library decision the learned list gives for the row's numbers: (decision, number, support), else None."""
    hits = {}
    for i in ids:
        if i in forms:
            v = forms[i]
            target, support = v if isinstance(v, tuple) else (v, MIN_SUPPORT_NAMELESS)
            if target not in hits or hits[target][1] < support:
                hits[target] = (i, support)
    if len(hits) != 1:
        return None
    target, (key, support) = next(iter(hits.items()))
    return target, key, support


# ---------------------------------------------------------------------------------------------- name
_COURT_NOTE = re.compile(r"\(\s*(F\.?\s?C\.?\s?A\.?|C\.?\s?A\.?\s?F\.?|Fed\.?\s?C\.?\s?A\.?|C\.?\s?A\.?|F\.?\s?C\.?\s?T\.?\s?D\.?|T\.?\s?D\.?|F\.?\s?C\.?|C\.?\s?F\.?|S\.?\s?C\.?\s?C\.?|C\.?\s?S\.?\s?C\.?)\s*\)")
_NOTE_COURT = {"FCA": "FCA", "CAF": "FCA", "FEDCA": "FCA", "CA": "FCA", "FCTD": "FC", "TD": "FC", "FC": "FC", "CF": "FC", "SCC": "SCC", "CSC": "SCC"}
_FEDERAL_NUMBER = re.compile(r"\b(?:FCJ|ACF|FCTD|FTR|FCR|FC) \d+$")
_CRIMINAL_NUMBER = re.compile(r"\b(?:CCC\w*|CR\w*|WCB\w*|OAC|BCAC|OR\w*|WWR) \d+$")
_FC_REPORT = re.compile(r"^\d{4} \d+ (?:FC|FCR) \d+$")


def printed_court(text: str | None) -> str | None:
    """The court a citation names in brackets after its numbers ("(F.C.A.)", "(T.D.)"), when it names exactly one."""
    found = {_NOTE_COURT.get(re.sub(r"[^A-Za-z]", "", m).upper()) for m in _COURT_NOTE.findall(text or "")} - {None}
    return next(iter(found)) if len(found) == 1 else None


def court_contradicts(text: str | None, ids: Iterable[str], court: str | None) -> bool:
    """The printed court note, or the reporter, says another court than the library decision's."""
    note = printed_court(text)
    if note and court and note != court:
        return True
    ids = list(ids)
    if court == "SCC" and any(_FEDERAL_NUMBER.search(i) for i in ids):
        return True
    return court in ("SCC", "FC", "FCA") and not note and bool(ids) and all(_CRIMINAL_NUMBER.search(i) for i in ids)


def build_name_years(info: dict) -> dict[tuple[str, int], set[int]]:
    """{(a distinctive title word, year of decision): library decisions}: finds every decision of a year a printed name could mean."""
    out: dict[tuple[str, int], set[int]] = defaultdict(set)
    for i, v in info.items():
        d = v.get("date")
        if d and str(d)[:4].isdigit():
            for w in _tokens(v.get("title") or ""):
                out[w, int(str(d)[:4])].add(i)
    return out


def same_name_same_year(name: str, year: int, name_years: dict, info: dict) -> set[int]:
    """Library decisions of that year whose title holds every distinctive word of the printed name, or the other way round."""
    words = _tokens(name or "")
    found = set().union(*(name_years.get((w, year), set()) for w in words)) if words else set()
    return {i for i in found if words <= (t := _tokens(info[i].get("title") or "")) or t <= words}


def name_year_is_safe(row: dict, target: int, ids: list[str], name_years: dict, info: dict) -> bool:
    """A link made by name and year alone stands only when no other library decision of that year could be meant, and the printed
    court or reporter does not say otherwise. The year of a Federal Court report ("[2011] 2 FCR 448") is the year of the volume,
    often the year after the decision, so the year before must hold no decision of that name either."""
    t = info[target]
    if any(_NEUTRAL.match(i) for i in ids):
        return False                    # a neutral citation is printed and it is not this decision's (number_slip handles misprints)
    if court_contradicts(row.get("citation_text"), ids, t.get("court")):
        return False
    year = int(str(t["date"])[:4]) if t.get("date") else None
    if year is None:
        return False
    name = row.get("case_name") or ""
    years = [year, year - 1] if any(_FC_REPORT.match(i) for i in ids) else [year]
    note = printed_court(row.get("citation_text"))
    others = set().union(*(same_name_same_year(name, y, name_years, info) for y in years)) - {target}
    if note:
        others = {o for o in others if info[o].get("court") == note}
    return not others


_NEUTRAL = re.compile(r"^(\d{4}) (FC|FCT|FCA|SCC) (\d+)$")


def _one_slip(a: str, b: str) -> bool:
    """One digit added, dropped or changed, or two neighbouring digits swapped."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long = sorted((a, b), key=len)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))


def number_slip(name: str | None, key: str, lib: dict, rare_max: int, fits) -> int | None:
    """The one decision of the printed court and name whose neutral citation is one slip away from the printed one: the same year and
    a number one digit off, or the same number and a year one digit off. Only for an uncommon name: two Singh decisions a digit apart are ordinary."""
    m = _NEUTRAL.match(key)
    words = _tokens(name or "")
    if not m or not words or min(lib["word_freq"].get(w, 0) for w in words) > rare_max:
        return None
    year, court, number = int(m.group(1)), "FC" if m.group(2) == "FCT" else m.group(2), m.group(3)
    found = set()
    for y in range(year - 10, year + 11):
        if y != year and not _one_slip(str(y), str(year)):
            continue
        for i in same_name_same_year(name, y, lib["name_years"], lib["info"]):
            for k in (lib["info"][i].get("citation"), lib["info"][i].get("secondary_citation")):
                n = _NEUTRAL.match(k or "")
                if n and lib["info"][i].get("court") == court and (n.group(3) == number if y != year else _one_slip(n.group(3), number)):
                    found.add(i)
    picked = named_fits(name, found, lib["info"], fits)
    return picked[0] if len(picked) == 1 else None


def build_volume_pages(info: dict, keys_of) -> dict[str, set[int]]:
    """{"2 SCR 817": decisions at that page of any year}: finds a Supreme Court report printed with one wrong year."""
    out: dict[str, set[int]] = defaultdict(set)
    for i, v in info.items():
        for k in keys_of(f"{v.get('citation') or ''}; {v.get('secondary_citation') or ''}"):
            m = _SCR_KEY.match(k)
            if m:
                out[m.group(2)].add(i)
    return out


_FIRST_NUMBER = re.compile(r",?\s*(?:\(?\[?(?:1[89]|20)\d\d\b|\b\d+ [A-Z])")
_NAME_SHAPE = re.compile(r"\s(?:v\.?|c\.)\s|\(Re\)|^Re\s")


def name_in_normalized(normalized: str | None) -> str | None:
    """The case name at the start of a stored citation ("Lim v. Canada (M.C.I.), 2002 FCT 966"), for a row stored without one."""
    text = normalized or ""
    m = _FIRST_NUMBER.search(text)
    name = text[:m.start()] if m else text
    return name.strip(" ,") if _NAME_SHAPE.search(name) else None


def named_fits(name: str | None, candidates: Iterable[int], info: dict, fits) -> list[int]:
    """The candidates whose library title fits the printed name (fits = the resolver's own first-party check)."""
    if not name or not _tokens(name):
        return []
    return [i for i in sorted(set(candidates)) if _tokens(info[i].get("title") or "")
            and compare_name(name, info[i]["title"]) in ("match", "shorter") and fits(name, info[i]["title"])]


# ---------------------------------------------------------------------------------------------- alias
_ALIAS = re.compile(
    r"[\[(]\s*(?:hereinafter|hereafter|referred to as|ci-apr[eè]s)?[\s,:]*(?:the\s+)?[\"“”«]?\s*(?P<a>[A-ZÀ-Þ0-9][^\]\[()\"“”«»]{1,60}?)\s*[\"“”»]?\s*[\])]")
# Bracketed words after a citation that are not a short name: courts, databases, years, history, departments of the respondent.
_NOT_ALIAS = re.compile(
    r"^(?:S\.?C\.?C|F\.?C\.?A|F\.?C|T\.?D|C\.?A|QL|Q\.L|F\.?C\.?T|C\.?S\.?C|C\.?A\.?F|CanLII|WL|Lexis|\d+(?:st|nd|rd|th|d|e)?\.?$|\d{4}|Re\b|Minister|Attorney|Citizenship|"
    r"Ont|Commissioner|Solicitor|Public|M\.?C\.?I|City|Town|Province|Department|National|Canada|Health|Human|Federal Court|Court|Supreme|Emphasis|Citations?|sub nom)", re.I)
_CITE_START = re.compile(r"\b\d{4} [A-Z]{2,8} \d+|\[\d{4}\]|\(\d{4}\)|\b\d+ [A-Z][A-Za-z.]*\.? (?:\(\d\w+\) )?\d+")


def norm_name(text: str | None) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", (text or "").lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def declared_aliases(citation_text: str | None) -> list[str]:
    """The short names a full citation defines after its numbers: "Yan v. Canada, 2008 FC 1 [Yan]" -> ["yan"]."""
    text = citation_text or ""
    start = _CITE_START.search(text)
    if start is None:
        return []
    return [norm_name(m.group("a")) for m in _ALIAS.finditer(text, start.end()) if not _NOT_ALIAS.match(m.group("a"))]


_REPORT_PAGE = re.compile(r"^(?:\d{4} )?\d+ [A-Z]\w* (\d+)$")
_PAGE_PIN = re.compile(r"\bat\s+(?:pp?\.?|pages?)?\s*(\d{2,4})\b(?!\s*(?:FC|SCC))", re.I)
_PARA_PIN = re.compile(r"\bpara", re.I)


def page_is_impossible(text: str | None, ids: Iterable[str]) -> bool:
    """A page number the cited report cannot have ("Gould, supra at 1140" for a report starting at page 571): before its first page
    or more than 400 pages after it, in every report printed. Paragraph pins and rows with no report page say nothing."""
    if _PARA_PIN.search(text or ""):
        return False
    pages = [int(p) for p in _PAGE_PIN.findall(text or "")]
    starts = [int(m.group(1)) for m in (_REPORT_PAGE.match(i) for i in ids) if m]
    return bool(pages and starts) and all(min(pages) < s or max(pages) > s + 400 for s in starts)


# ---------------------------------------------------------------------------------------------- words around a short form
_USED_AS_CASE_BEFORE = re.compile(r"\b(?:in|dans|see|see also|voir|cf\.?|following|applying|applied|citing|quoting|distinguishing|unlike)\s+[\"“‘\[]?$", re.I)
_USED_AS_CASE_AFTER = re.compile(
    r"^[\"”’\]]?\s*,?\s*(?:\(?(?:supra|above|ibid|pr[ée]cit[ée]e?|ci-dessus|cited\s+above|at\s+(?:para|pp?\.|page|\d)|au\s+para|paras?\b)|\(\s*(?:19|20)\d\d\s*\)|\[(?:19|20)\d\d\]|"
    r"(?:decision|case|judgment|framework|test|principles?|analysis|factors|affaire|arr[êe]t)\b|,\s*\d{4}\s+(?:FC|SCC))", re.I)
_JOINED_BEFORE = re.compile(r"(?:/\s?|\b[A-ZÀ-Þ][\w'’.&-]*\s|\bof\s|&\s?|-)$")
_JOINED_AFTER = re.compile(r"^(?:\s\(?(?:19|20)\d\d\b|\s(?:I{1,3}|IV|No\.?\s?\d)\b|\s?/|\s?&|-[A-Za-z]|['’]?\s?[A-ZÀ-Þ][a-zà-ÿ]+|\s+v\.?\s|\s+c\.\s|\s+of\s+[A-Z])")
_LEAD_IN = re.compile(r"\b(?:In|See|Also|The|And|But|Under|Following|Applying|Unlike|Both|Dans|Voir|As|While|Although|Since|When|Like|From|To|Per|If|Moreover|However|Finally|Cf|Paragraph|Paragraphs)\s$")


def _around(row: dict) -> tuple[str, str] | None:
    """The text before and after a short form in its stored window; None when the window does not hold it."""
    ctx, pos, text = row.get("context"), row.get("context_pos"), row.get("citation_text") or ""
    if not ctx or pos is None or pos < 0 or ctx[pos:pos + len(text)] != text:
        return None
    return ctx[:pos], ctx[pos + len(text):]


def used_as_case(row: dict) -> bool:
    """The words around an unmarked short form treat it as a decision ("in Renova", "[Murray]", "the Philipos decision")."""
    text = row.get("citation_text") or ""
    if text[:1] in "[" and text[-1:] in "]":
        return True
    around = _around(row)
    if around is None:
        return False
    before, after = around
    if before.rstrip().endswith("[") and after[:1] == "]":
        return True
    return bool(_USED_AS_CASE_BEFORE.search(before) or _USED_AS_CASE_AFTER.match(after))


_DISCUSSED_BEFORE = re.compile(
    r"\b(?:discuss\w*|consider(?:ed|ing|s)?|appl(?:y|ies)|follow(?:ed|s)?|cit(?:ed?|es)|quot(?:ed?|es)|rel(?:y|ies|ied|ying)\s+(?:up)?on|distinguish(?:ed|able|es)?(?:\s+from)?|overr[ua]l\w+|"
    r"decision\s+of|consistent\s+with|contrary\s+to|according\s+to|principles?\s+(?:from|of)|pursuant\s+to|established\s+by|outlined\s+by|since|post-?|pre-?)\s+(?:both\s+)?[\"\u201c\u2018\[]?$", re.I)
_DISCUSSED_AFTER = re.compile(
    r"^[\"\u201d\u2019\]]?\s+(?:held\s+that|stands\s+for|sets?\s+out|(?:is|was)\s+(?:also\s+)?(?:distinguish\w+|instructive|binding|authority|relevant|not\s+applicable|of\s+no\s+assistance|decided|rendered)|"
    r"concerned|dealt\s+with|imposes|confirm(?:s|ed)\s+that|line\s+of|authorit\w+|ruling|jurisprudence|criteria|remedy|approach|exception|requirements?)\b", re.I)


def discussed_as_case(row: dict) -> bool:
    """Wider than used_as_case, for a word the decision has itself defined as a short name of a case ("discussing Corbiere", "Durve held that")."""
    around = _around(row)
    return around is not None and bool(_DISCUSSED_BEFORE.search(around[0]) or _DISCUSSED_AFTER.match(around[1]))


def joined_to_other_words(row: dict) -> bool:
    """An unmarked short form that is part of a longer name in the text ("Sanofi/Apotex", "Constitutional Law of Canada")."""
    around = _around(row)
    if around is None:
        return False
    before, after = around
    return bool((_JOINED_BEFORE.search(before) and not _LEAD_IN.search(before)) or _JOINED_AFTER.match(after))


# ---------------------------------------------------------------------------------------------- spelling of a short form
_INITIALS = re.compile(r"\b(?:[A-Z]\.\s?){2,}")


def joined_initials(name: str | None) -> str:
    """"C.B. Powell" -> "CB Powell", so that a short form printed without the dots fits the library title."""
    return _INITIALS.sub(lambda m: re.sub(r"[.\s]", "", m.group(0)) + " ", name or "")
