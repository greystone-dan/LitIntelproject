"""Law references, resolve step (statute wave R1): names. Which law do the row's own Act words name?
Pure functions on the rows and the decision text: no database, no network, no model. Reads the pinned Justice Laws index.

The extract waves (E1 to E5) give every law reference a row with its Act words as printed. This wave decides, from the
words alone, which law they name. Each row gets one plain `result` (and the rule that gave it in `result_rule`):
  * `named`: the words are a title of one law in the Justice Laws list (5,874 laws, English and French titles), or of a
    repealed federal Act ("Immigration Act", or any title printed with a federal statute citation that is not in today's
    list). Repealed ones carry no id and the note "repealed_not_in_current_list".
  * `defined`: the words are a short name the decision itself defines right after a title: "Canada Transportation Act,
    S.C. 1996, c. 10 [CTA]", "(the Access Act)", "(“PSEA”)", "[FC CIRP Rules]", "(the Act)".
  * `not_federal`: a provincial or foreign law. Decided from a printed citation right after the title ("R.S.O. 1990",
    "R.S.Y. 1986", "CQLR", "U.S.C."), from the decision printing the same title with such a citation, or from a title
    that is not in the Justice list and carries a province's name ("Civil Code of Québec"). Name kept, no id.
  * `unresolved`: a title that two laws share (the two Public Service Employment Acts), listed in `law_candidates`; or a
    title the decision prints both as a federal and as a provincial law.
Rows these rules do not settle keep the answer they had before (wave R2 handles "the Act" and bare numbers).

Safety rules (plan, wave R1): the definition must sit right after the title and its citation (110 characters at most);
a short name defined for two different laws in one decision is not used; no global list of acronyms is added.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from backend.ingest_v2.statute_check import _NOT_IN_INDEX, _norm, load_index

REPEALED_NOTE = "federal_not_in_current_list"  # a repealed Act, or a spent amending Act: federal, but not in today's list

# ---------------------------------------------------------------------------------------------------- printed citations
# A federal statute citation: "S.C. 1996, c. 10", "R.S.C. 1985, c. I-2", "SC 2001, c 27", "SOR/2002-227", "C.R.C., c. 1049",
# French "L.C. 2001, ch. 27", "L.R.C. (1985), ch. I-2", "DORS/93-22". Not "S.C.R." (a law report).
_FED_CITE = (
    r"(?:(?:R\.?\s?S\.?\s?C\.?|S\.?\s?C\.?(?!\s?R)|L\.?\s?R\.?\s?C\.?|L\.?\s?C\.?)\s*\(?(?:1[89]|20)\d\d\)?(?:\s*\((?:\d+(?:st|nd|rd|th)|[1-5]e)\s+[Ss]upp\.?\))?"
    r"\s*,?\s*(?:c\.?|ch\.?|chap\.?)\s*[A-Z0-9][\w.\-‑–]*"
    r"|(?:SOR|DORS)\s*/\s*\d{2,4}\s*[-‑–]\s*\d+|C\.?\s?R\.?\s?C\.?\s*,?\s*(?:c\.?|ch\.?)\s*\d+)"
)
# A provincial or territorial citation: "R.S.O. 1990, c. C.43", "S.A. 2000", "R.S.B.C. 1996", "S.Q. 2001", "CQLR c. C-25.01",
# "R.S.Y. 1986", "C.C.S.M. c. H190", "O. Reg. 194", "R.R.O. 1990". A foreign one: "U.S.C.", "(U.K.)".
_PROV = r"(?:O|A|B\.?\s?C|Q|M|S|N\.?\s?S|N\.?\s?B|P\.?\s?E\.?\s?I|N\.?\s?L|Nfld|N|Y|N\.?\s?W\.?\s?T|Nu)"
_PROV_CITE = (
    r"(?:(?:R\.?\s?S\.?\s?|S\.?\s?)" + _PROV + r"\.?\s*\(?(?:1[89]|20)\d\d"
    r"|C\.?\s?Q\.?\s?L\.?\s?R\.?|R\.?\s?L\.?\s?R\.?\s?Q\.?|RLRQ|R\.?\s?S\.?\s?Q\.?(?=\s*,?\s*c)|L\.?\s?R\.?\s?Q\.?(?=\s*,?\s*c)|C\.?\s?C\.?\s?S\.?\s?M\.?"
    r"|(?:O|Alta|B\.?\s?C|Man|Sask|N\.?\s?S|N\.?\s?B)\.?\s?Reg\.?\s*\d|R\.?\s?R\.?\s?O\.?\s*(?:19|20)\d\d"
    r"|\d+\s+U\.?\s?S\.?\s?C\.?)"
)
_PROV_FORMAL_RE = re.compile(_PROV_CITE)
_PROV_CITE = (
    _PROV_CITE[:-1] + r"|\((?:U\.?\s?K\.?|Eng\.?|Ont\.?|Que\.?|Qc|Alta\.?|B\.?\s?C\.?|Man\.?|Sask\.?|N\.?\s?S\.?|N\.?\s?B\.?|Nfld\.?|P\.?\s?E\.?\s?I\.?|Yukon|Ontario|Quebec|Québec|Alberta|Manitoba|Saskatchewan)\))"
)
_CITE_AFTER_RE = re.compile(r"^\s*,?\s*(?:\(\s*)?(?P<cite>(?P<prov>" + _PROV_CITE + ")|(?P<fed>" + _FED_CITE + "))")
_CITE_IN_RE = re.compile(r"\s*,?\s*\(?\s*(?:(?P<prov>" + _PROV_CITE + ")|(?P<fed>" + _FED_CITE + "))")
_PROV_RE = re.compile(_PROV_CITE)
_CASE_REPORT_RE = re.compile(r"\s*,?\s*[\[(](?:18|19|20)\d\d[\])]")
_FED_RE = re.compile(_FED_CITE)

_PROVINCE_WORDS_RE = re.compile(
    r"\b(?:Ontario|Qu[ée]bec|British\s+Columbia|Alberta|Saskatchewan|Manitoba|Nova\s+Scotia|New\s+Brunswick|Newfoundland|"
    r"Prince\s+Edward\s+Island|Yukon|Northwest\s+Territories|Nunavut)\b"
)

# ------------------------------------------------------------------------------------------------------- the Act words
_LABEL = r"(?:sub-?sections?|sections?|sub-?paragraphs?|paragraphs?|articles?|arts?\.|rules?|règles?|alinéas?|paragraphes?|sous-alinéas?|subss?\.|ss?\.|ss|s|rr?\.|r)"
_PROV_TOKEN = r"[\d][\w.()\-–]*"
_LEAD_RE = re.compile(
    rf"^\s*{_LABEL}\s*{_PROV_TOKEN}(?:\s*(?:,|and|or|to|et|ou|à|through|-|–)\s*(?:{_LABEL}\s*)?(?:{_PROV_TOKEN}|\([\w.]+\)))*"
    r"(?:\s*,?\s*(?:respectively|respectivement))?\s*,?\s*(?:of|under|in|pursuant\s+to|within\s+the\s+meaning\s+of|de\s+la|de\s+l['’]|du|des|de)?\s*",
    re.IGNORECASE,
)
_TRAIL_RE = re.compile(rf"\s*,?\s*(?:{_LABEL})\s*{_PROV_TOKEN}.*$", re.IGNORECASE | re.DOTALL)
_ARTICLE_RE = re.compile(r"^(?:(?:the|this|that|said|la|le|les)\s+|l['’]\s*)", re.IGNORECASE)
# "Part III of the Canada Labour Code", "Division 2 of the", "Partie II de la": a part of the law, not part of its title
_PART_OF_RE = re.compile(
    r"^(?:Parts?|Divisions?|Schedules?|Sections?|Partie|Section|Annexe)\s+[IVXLC\d]+[A-Z]?(?:\.\d+)?(?:\s*(?:,|and|to|et|à|-|–)\s*[IVXLC\d]+[A-Z]?)*"
    r"\s+(?:of|de|du)\s+(?:(?:the|la|le)\s+|l['’]\s*)?",
    re.IGNORECASE,
)
_PART_BEFORE_RE = re.compile(
    r"\b(?:Parts?|Divisions?|Schedules?|Sections?|Partie|Annexe)\s+[IVXLC\d]+[A-Z]?(?:\.\d+)?\s+(?:of|de|du)(?:\s+(?:the|la|le|l['’]))?\s*$",
    re.IGNORECASE,
)
# "(b) of the CBCA" left after "s. 3(1) (b)": letters of the provision, not Act words
_PROV_LEFTOVER_RE = re.compile(r"^(?:\([\w.]{1,6}\)\s*)+(?:,|and|or|to|et|ou)?\s*(?:(?:of|under|in|de\s+la|du|de)\s+)?", re.IGNORECASE)
_WORD_RE = re.compile(r"[A-Za-zÀ-ÿ]{2,}")
_NOT_ACT_WORDS = {"of", "and", "or", "to", "the", "under", "in", "et", "ou", "de", "la", "du", "respectively", "respectivement", "through"}


def act_words(row_text: str) -> str:
    """The Act words of a row, as printed: "section 172 of the CTA" -> "CTA", "CTA, s. 172" -> "CTA",
    "s. 30(3) of the Act" -> "Act", "Canada Transportation Act, S.C. 1996, c. 10, s. 172" -> the title and its citation."""
    t = " ".join((row_text or "").split())
    m = _LEAD_RE.match(t)
    if m and m.end() < len(t):
        t = t[m.end() :]
    elif m:
        return ""
    t = _TRAIL_RE.sub("", t)
    t = _PROV_LEFTOVER_RE.sub("", t.strip(" ,;:"))
    if not re.search(r"\b[A-Z]\.\s?(?:[A-Z]\.\s?)+", t) and not any(_is_act_word(m, t) for m in _WORD_RE.finditer(t)):
        return ""  # only numbers, letters of the provision and joiners: a bare number
    t = _ARTICLE_RE.sub("", t.strip(" ,;:"))
    t = _PART_OF_RE.sub("", t)
    return t.strip(" ,;:")


def _is_act_word(m, t: str) -> bool:
    """A word that names a law: not a joiner, and not a provision label followed by its number ("Rules 54" is a label,
    "of the Rules" is the law)."""
    w = m.group(0)
    if w.lower() in _NOT_ACT_WORDS:
        return False
    return not (_LABEL_WORD_RE.fullmatch(w) and re.match(r"\.?\s*[\d(]", t[m.end() :]))


_LABEL_WORD_RE = re.compile(_LABEL.replace(r"arts?\.", "arts?").replace(r"subss?\.", "subss?").replace(r"ss?\.", "ss?").replace(r"rr?\.", "rr?"), re.IGNORECASE)


def _strip_cite(words: str) -> tuple[str, str | None]:
    """(title, the citation kind printed after it: "prov", "fed" or None)."""
    m = _CITE_IN_RE.search(words)
    if not m or m.start() == 0:
        return words.strip(" ,"), None
    return words[: m.start()].strip(" ,"), _kind(m)


def _kind(m) -> str:
    return "prov" if m.group("prov") else "fed"


_RSC85_NO_RE = re.compile(r"R\.?\s?S\.?\s?C\.?\s*\(?1985\)?(?:\s*\(\d+(?:st|nd|rd|th)\s+Supp\.?\))?\s*,?\s*c\.?\s*([A-Z]{1,2}[-‑–][\d.]*\d)")
_SOR_NO_RE = re.compile(r"\b(SOR|DORS|SI|TR)\s*/\s*(\d{2,4})\s*[-‑–]\s*(\d+)")


def law_from_citation(words: str, index) -> str | None:
    """The law a printed federal citation numbers: "R.S.C. 1985, c. F-7" -> acts/F-7, "SOR/93-133" -> its regulations.
    Annual chapters ("S.C. 2001, c. 27") are not numbered in the list, so they give nothing."""
    m = _RSC85_NO_RE.search(words)
    if m:
        return index.numbers.get(re.sub(r"[‑–]", "-", m.group(1)))
    m = _SOR_NO_RE.search(words)
    if m:
        kind = {"DORS": "SOR", "TR": "SI"}.get(m.group(1), m.group(1))
        return index.numbers.get(f"{kind}/{m.group(2)}-{m.group(3)}")
    return None


_STOP = {"of", "and", "the", "to", "for", "on", "in", "respecting", "de", "la", "le", "les", "des", "du", "sur", "et", "l", "d"}
_TOKEN_SETS: list[tuple[frozenset, str]] = []


def _toks(s: str) -> frozenset:
    """Title words without joiners, cut to five letters ("Patent Medicine" ~ "Patented Medicines")."""
    return frozenset(w[:5] for w in _norm(s).split() if w not in _STOP)


_KIND_TOKS = {"act", "acts", "regul", "rules", "code", "order", "chart", "ordin"}


def _near(a: str, b: str) -> bool:
    ta, tb = _toks(a), _toks(b)
    if {t for t in ta if t in _KIND_TOKS or t.isdigit()} != {t for t in tb if t in _KIND_TOKS or t.isdigit()}:
        return False  # an Act is not its Regulations; "Canada Shipping Act" is not the "Canada Shipping Act, 2001"
    if min(len(ta), len(tb)) < 3:
        return ta == tb
    return len(ta ^ tb) <= 1 or len(ta & tb) / len(ta | tb) >= 0.75


def _number_fits_title(law_id: str | None, title: str, index) -> str | None:
    """The numbered law, only when the printed title is (nearly) its title: "Immigration Act, R.S.C. 1985, c. I-7" is a
    misprint, not the Indian Oil and Gas Act."""
    if not law_id:
        return None
    law = index.laws.get(law_id) or {}
    return law_id if (_near(title, law.get("t") or "") or _near(title, law.get("tf") or "")) else None


def _near_a_listed_title(title: str, index) -> bool:
    """A title one word away from a title in the list ("Immigration Refugee Protection Act", "Patent Medicines (Notice of
    Compliance) Regulations") is a misprint of a current law, not a repealed one. So is a title that holds a listed title
    ("Part III of the Canada Labour Code")."""
    if any(index.law_for_name(name) for _s, _e, name in index.find_all(title)):
        return True
    if not _TOKEN_SETS:
        for name in index.by_title:
            _TOKEN_SETS.append((_toks(name), name))
    mine = _toks(title)
    if not mine:
        return False
    for _toks_, name in _TOKEN_SETS:
        if _near(title, name):
            return True
    return False


# --------------------------------------------------------------------------------------------- learned short names
@dataclass(frozen=True)
class ShortName:
    term: str            # as printed, without "the" and quotes: "CTA", "Access Act", "Act"
    title: str           # the title it is defined for, as printed
    law_id: str | None   # Justice Laws id, None for a provincial, foreign or repealed law
    kind: str            # "federal" | "repealed" | "not_federal"
    offset: int          # where the definition sits


_TERM = r"[A-ZÀ-Ý][\w’'.\-]*(?:\s+(?:[A-ZÀ-Ý0-9][\w’'.\-]*|of|and|on|for|the|de|la|des|du|sur|et))*?(?:,?\s*(?:19|20)\d\d)?"
_BRACKET_RE = re.compile(
    r"[\[(]\s*(?:hereinafter\s+(?:referred\s+to\s+as\s+|called\s+|cited\s+as\s+)?|ci-après\s+(?:appelée?\s+)?|referred\s+to\s+as\s+)?"
    r"(?:the\s+|la\s+|le\s+|les\s+|l['’]\s*)?[\"“”'‘’«]?\s*(?P<t1>" + _TERM + r")\s*[\"“”'‘’»]?"
    r"(?:\s*(?:,|or|and|ou|et)\s*(?:the\s+|la\s+|le\s+|l['’]\s*)?[\"“”'‘’«]?\s*(?P<t2>" + _TERM + r")\s*[\"“”'‘’»]?)?"
    r"\s*[\])]"
)
# A short name ends like a law or is written in capitals: "CTA", "FC CIRP Rules", "Access Act", "Act", "CEAA, 2012", "LIPR"
_TERM_OK_RE = re.compile(
    r"^(?:[A-ZÀ-Ý0-9.\-]{2,12}(?:,?\s*(?:19|20)\d\d)?|(?:[\w’'.\-]+\s+){0,5}(?:Act|Acts|Code|Regulations?|Rules|Charter|Convention|Loi|Code|Règlement|Règles|Charte)(?:,?\s*(?:19|20)\d\d)?)$"
)
_NOT_TERMS = {"QL", "CANLII", "FC", "FCA", "SCC", "EN", "FR", "ENG", "FRA", "CA", "TD", "CF", "CAF", "CSC", "PDF", "SOR", "DORS"}
# A title ends right where the bracket's lead-in starts; between them only the title's own citation, "as amended" and commas
_LEAD_IN_RE = re.compile(
    r"(?:\s*,?\s*\(?\s*(?:" + _FED_CITE + "|" + _PROV_CITE + r")\s*\)?(?:\s*,?\s*(?:\((?:\d+(?:st|nd|rd|th))\s+Supp\.?\)))?)?"
    r"(?:\s*,?\s*\(?(?:as\s+amended|tel(?:le)?\s+que\s+modifiée?)\)?)?\s*,?\s*$",
    re.IGNORECASE,
)
_TITLE_TAIL_RE = re.compile(
    r"(?:(?:19|20)\d\d\s+)?[A-ZÀ-Ý][\w’'\-]*(?:\s+(?:(?:of|and|to|for|the|on|in|respecting|et|de|la|des|du|sur|d['’]|l['’])\s+)*(?:[A-ZÀ-Ý][\w’'\-]*|\([^()]{2,40}\))){0,12}"
    r"\s+(?:Act|Code|Regulations?|Rules|Charter|Convention)(?:,\s*(?:19|20)\d\d)?$"
    r"|(?:Loi|Code|Règlement|Règles|Charte)\s+(?:[^\n,;()\[\]]{2,110})$"
)


def _title_before(text: str, at: int, index):
    """(title as printed, law_id or None, kind, title start) for a title that ends right before the lead-in at `at`.
    None when no title sits there."""
    window = text[max(0, at - 260) : at]
    lead = _LEAD_IN_RE.search(window)
    head = window[: lead.start()] if lead else window
    cite_text = window[lead.start() :] if lead else ""
    if len(cite_text) > 110:
        return None
    flat = head.replace("\n", " ")
    cite = _CITE_AFTER_RE.match(cite_text.replace("\n", " "))
    kind_cite = _kind(cite) if cite else None
    by_number = law_from_citation(cite_text.replace("\n", " "), index) if kind_cite == "fed" else None
    # a title in the Justice list ending exactly here
    hits = index.find_all(flat)
    if hits:
        s_n, e_n, name = hits[-1]
        if e_n == len(_norm(flat)):
            law_id = index.law_for_name(name)
            title = _printed_tail(flat, name)
            if kind_cite == "prov" and not (law_id and _number_matches(cite_text, law_id, index)):
                return title, None, "not_federal", at - len(cite_text) - len(title)
            if law_id and _old_version(flat[: len(flat.rstrip()) - len(title)], cite_text) and not _number_matches(cite_text, law_id, index):
                return title, None, "repealed", at - len(cite_text) - len(title)  # "Pre-1985 Indian Act", "Indian Act, R.S.C. 1970"
            if law_id and not _longer_title_before(flat, title):
                return title, law_id, "federal", at - len(cite_text) - len(title)
            if name in _NOT_IN_INDEX:
                return title, None, "repealed", at - len(cite_text) - len(title)
    m = _TITLE_TAIL_RE.search(flat[-200:])
    if m is None:
        return None
    title = _PART_OF_RE.sub("", m.group(0).strip())
    if kind_cite == "prov":
        return title, None, "not_federal", at - len(cite_text) - len(title)
    if by_number and _number_fits_title(by_number, title, index):
        return title, by_number, "federal", at - len(cite_text) - len(title)
    if kind_cite == "fed" and _norm(title) not in index.by_title and _norm(title) not in index.act_versions and not _near_a_listed_title(title, index):
        return title, None, "repealed", at - len(cite_text) - len(title)
    if _PROVINCE_WORDS_RE.search(title) and _norm(title) not in index.by_title and not _CONSTITUTION_RE.match(" ".join(title.split())):
        return title, None, "not_federal", at - len(cite_text) - len(title)
    return None


_OLD_WORD_BEFORE_RE = re.compile(r"\b(?:pre-?\s?\d{4}|former|old|previous|repealed|prior)\s+(?:the\s+)?$", re.IGNORECASE)
_OLD_REVISION_RE = re.compile(r"^\s*,?\s*\(?\s*R\.?\s?S\.?\s?(?:C\.?\s*)?,?\s*(?:1906|1927|1952|1970)\b")


def _old_version(before: str, cite_text: str = "") -> bool:
    """The decision means an earlier version of a listed law: "Pre-1985 Indian Act", "the former Act", or a citation to an
    older revision ("Indian Act, R.S.C. 1970, c. I-6")."""
    return bool(_OLD_WORD_BEFORE_RE.search(before.replace("\n", " ")) or _OLD_REVISION_RE.match(cite_text.replace("\n", " ")))


def _version_by_year(words: str, candidates, index) -> str | None:
    """"Public Service Employment Act, S.C. 2003, c. 22": of two laws with one title, the one assented to that year."""
    m = re.search(r"\b(?:S\.?\s?C\.?|L\.?\s?C\.?)\s*((?:19|20)\d\d)\s*,?\s*(?:c|ch)\b", words)
    if not m:
        return None
    hits = [c for c in candidates if (index.laws[c].get("a") or "")[:4] == m.group(1)]
    return hits[0] if len(hits) == 1 else None


def _number_matches(cite_text: str, law_id: str, index) -> bool:
    """A provincial-looking citation whose chapter is the federal law's own number ("Federal Courts Act, R.S.Q. 1985,
    c. F-7" is a misprint of R.S.C.)."""
    ch = re.search(r"\bc\.?\s*([A-Z]{1,2}[-‑–][\d.]*\d)", cite_text)
    return bool(ch) and index.numbers.get(re.sub(r"[‑–]", "-", ch.group(1))) == law_id


def _printed_tail(flat: str, name: str) -> str:
    """The printed words at the end of `flat` that normalize to `name`."""
    words = flat.rstrip().split(" ")
    for k in range(1, min(len(words), 30) + 1):
        tail = " ".join(words[-k:])
        if _norm(tail) == name:
            return tail
        if len(_norm(tail)) > len(name) + 2:
            break
    return name


def _longer_title_before(flat: str, title: str) -> bool:
    """Capitalised words right before the title mean the printed title is longer ("Ontario Interpretation Act")."""
    before = flat[: len(flat.rstrip()) - len(title)].rstrip()
    prev = re.search(r"([A-ZÀ-Ý][\w’'\-]*)(?:\s+(?:and|of|&|on|for|the|de|des|du|et))*$", before)
    skip = {"The", "La", "Le", "Les", "Under", "See", "In", "Pursuant", "Section", "Subsection", "Part", "Article", "Federal"}
    if _PART_BEFORE_RE.search(before):
        return False  # "Part III of the Canada Labour Code": the Code is named in full
    return bool(prev) and prev.group(1) not in skip and not re.search(r"[,;:.]$", before)


def learn_short_names(text: str) -> dict[str, ShortName]:
    """The decision's own short names, keyed by the term as printed (case kept; "Act" for "(the Act)"). A term defined for
    two different laws in the decision is left out."""
    index = load_index()
    found: dict[str, list[ShortName]] = {}
    for m in _BRACKET_RE.finditer(text):
        terms = [t for t in (m.group("t1"), m.group("t2")) if t]
        terms = [" ".join(t.split()).strip(" .") for t in terms]
        terms = [t for t in terms if _TERM_OK_RE.match(t) and t.upper() not in _NOT_TERMS and not re.fullmatch(r"(?:19|20)\d\d", t)]
        if not terms:
            continue
        got = _title_before(text, m.start(), index)
        if got is None:
            continue
        title, law_id, kind, start = got
        for t in terms:
            if _norm(t) == _norm(title):
                continue  # "(the Act)" right after "Act" adds nothing; "Privacy Act (Privacy Act)" is not a short name
            found.setdefault(t, []).append(ShortName(t, title, law_id, kind, m.start()))
    out: dict[str, ShortName] = {}
    for t, defs in found.items():
        targets = {(d.law_id, d.kind if d.law_id is None else "federal", _norm(d.title) if d.law_id is None else "") for d in defs}
        if len(targets) == 1:
            out[t] = defs[0]
    return out


def titles_with_provincial_cite(text: str) -> set[str]:
    """Normalized titles the decision prints with a provincial or foreign citation right after them."""
    out: set[str] = set()
    for m in _PROV_FORMAL_RE.finditer(text):  # a formal citation; "Criminal Code (Man.)" in a case name does not count
        head = text[max(0, m.start() - 200) : m.start()].replace("\n", " ")
        head = re.sub(r"[\s,(]+$", "", head)
        t = _TITLE_TAIL_RE.search(head)
        if t:
            law_id = load_index().law_for_name(_norm(t.group(0)))
            if law_id and _number_matches(text[m.start() : m.start() + 40], law_id, load_index()):
                continue  # "Federal Courts Act, R.S.Q. 1985, c. F-7": a misprint of R.S.C.
            out.add(_norm(t.group(0)))
    return out


# ------------------------------------------------------------------------------------------------------------- resolve
_GENERIC_TERMS = {"act", "acts", "regulations", "regulation", "rules", "code", "charter", "convention", "loi", "règlement", "règles", "charte"}
# The Constitution Acts and the other constitutional statutes (Schedule to the Constitution Act, 1982; R.S.C. 1985,
# App. II): federal-level law that is not in the Justice list. Several carry a province's name ("Manitoba Act, 1870"),
# so this check comes before the province check.
_CONSTITUTION_RE = re.compile(
    r"^(?:Constitution\s+Acts?,?\s*(?:18|19)\d\d(?:\s+(?:to|-|–)\s+(?:18|19)\d\d)?|British\s+North\s+America\s+Act(?:,?\s*(?:18|19)\d\d)?"
    r"|Manitoba\s+Act(?:,?\s*1870)?|Alberta\s+Act(?:,?\s*1905)?|Saskatchewan\s+Act(?:,?\s*1905)?|Newfoundland\s+Act(?:,?\s*1949)?"
    r"|(?:British\s+Columbia|Prince\s+Edward\s+Island)\s+Terms\s+of\s+Union|Statute\s+of\s+Westminster(?:,?\s*1931)?|Canada\s+Act(?:,?\s*1982)?)$"
)
_HELD_FOR_SHAPE = ("two_instruments_in_span", "span_cut_inside_word", "instrument_in_title", "inside_case_name", "instrument_old_year")


_TITLE_SHAPE_RE = re.compile(
    r"(?:(?:19|20)\d\d\s+)?[A-ZÀ-Ý][\w’'\-]*(?:\s+(?:(?:of|and|to|for|the|on|in|respecting|et|de|la|des|du|sur|d['’]|l['’])\s+)*[A-ZÀ-Ý][\w’'\-]*){1,12}(?:,\s*(?:19|20)\d\d)?"
)


def _title_shaped(title: str) -> bool:
    """Capitalised words (and joiners) that hold a law word: "Courts of Justice Act", "Civil Code of Québec"."""
    t = " ".join(title.split())
    return bool(_TITLE_SHAPE_RE.fullmatch(t)) and re.search(r"\b(?:Act|Code|Regulations?|Rules|Charter|Ordinance|Statute)\b", t) is not None


def _set(row, result: str, rule: str, law_id: str | None, note: str | None = None, candidates: tuple[str, ...] = ()) -> None:
    row.result, row.result_rule, row.law_id = result, rule, law_id
    row.law_note = note
    row.law_candidates = candidates


# R3: a short fixed list of abbreviations that name one law only (Quebec's codes; "Cr. C." for the Criminal Code)
_KNOWN_ABBR_RE = re.compile(
    r"(?:^|\s|^(?:para\.?|al\.?|par\.?)\s*\d+\s+)(?:(?P<qc>C\.\s?C\.\s?Q\.?|C\.\s?c\.\s?Q\.?|CCQ|C\.\s?C\.\s?P\.?|C\.\s?p\.\s?c\.?|C\.\s?C\.\s?L\.\s?C\.?)"
    r"|(?P<cc>Cr\.\s?C\.?|Cr\.\s?Code|C\.\s?cr\.?))$"
)


def sn_absent(names, title: str) -> bool:
    """The decision does not define this abbreviation itself (its own definition wins)."""
    return title.strip("\"“”'‘’«» .") not in names and title.strip("\"“”'‘’«» ") not in names


def resolve_names(rows, text: str) -> None:
    """Wave R1. Set `result`, `result_rule` and `law_id` on the statute rows that the Act words settle (see the module
    docstring). Rows these rules do not settle are left alone (result None) for the older labeller."""
    index = load_index()
    names = learn_short_names(text)
    prov_titles = titles_with_provincial_cite(text)
    tail_rows = []
    for r in rows:
        if r.kind != "statute":
            continue
        words = act_words(r.text)
        rid = r.law_id
        from_tail = False
        if not words and r.provision:
            words = words_after(text, r.end)  # wave R2: "section 242(2)" + " of the Code": the row stopped before its Act words
            if not words:
                continue
            from_tail = True
            tail_rows.append(r)
            from backend.ingest_v2.citations import _words_name_laws

            ids, further = _words_name_laws(words)
            rid = ids[0] if len(ids) == 1 and not further else None
        if not words:
            continue
        title, kind_here = _strip_cite(words)
        held = [f for f in r.flags if f in _HELD_FOR_SHAPE]
        if held == ["two_instruments_in_span"] and _title_shaped(title) and not re.search(r",|\b(?:and|et|or|ou)\b", title):
            held = []  # "Forest Practices Code of British Columbia Act": one title that holds two law words
        if held:
            continue
        if kind_here is None:
            after = text[r.end : r.end + 80].replace("\n", " ")
            m = _CITE_AFTER_RE.match(after)
            if m is None and re.match(r"\s*,?\s*(?:18|19|20)\d\d\s*\((?:U\.K\.|U\.S\.|Ont\.|Que\.|B\.C\.|Alta\.|Man\.|Sask\.|N\.S\.|N\.B\.)\)", after):
                m = _CITE_AFTER_RE.match(re.sub(r"^\s*,?\s*(?:18|19|20)\d\d", "", after))  # "State Immunity Act 1978 (U.K.)"
            kind_here = _kind(m) if m else None
            if m and m.group("prov") and m.group("prov").startswith("(") and _CASE_REPORT_RE.match(text[r.end + m.end() : r.end + m.end() + 30]):
                kind_here = None  # "Reference re ss. 193 and 195.1(1)(c) of the Criminal Code (Man.), [1990] 1 S.C.R. 1123": a case name
        known = _KNOWN_ABBR_RE.search(" ".join(title.split()))
        if known and sn_absent(names, title):
            if known.group("qc"):
                _set(r, "not_federal", "R3_quebec_code", None)  # "art. 1457 C.C.Q.", "art. 20 C.C.P.": Quebec's codes
            else:
                _set(r, "named", "R3_known_abbreviation", "acts/C-46")  # "s. 525(1)(b) Cr. C."
            continue
        term = title.strip("\"“”'‘’«» ")
        sn = names.get(term)
        if sn is not None and term.lower() in _GENERIC_TERMS and sn.offset > r.start:
            sn = None  # "the Act" used before the decision says which Act it means
        norm = _norm(title)
        if sn is not None and sn.law_id and term.lower() in _GENERIC_TERMS and r.provision and index.laws.get(sn.law_id):
            from backend.ingest_v2.statute_check import _section_exists

            if _section_exists(index.laws[sn.law_id], "s. " + r.provision) is False:
                sn = None  # "(the Act)" names the Federal Courts Act but "52(5) of the Act" is not one of its sections
        if sn is not None and kind_here is None:
            if sn.kind == "federal":
                _set(r, "defined", "R1_defined_short_name", sn.law_id)
            elif sn.kind == "repealed":
                _set(r, "defined", "R1_defined_short_name", None, REPEALED_NOTE)
            else:
                _set(r, "not_federal", "R1_defined_short_name", None)
            continue
        here = words + " " + text[r.end : r.end + 80].replace("\n", " ")
        if kind_here == "prov" and not (rid and _number_matches(here, rid, index)):
            _set(r, "not_federal", "R1_provincial_citation", None)
            continue
        if kind_here == "fed" and not rid and _title_shaped(title):
            by_number = _number_fits_title(law_from_citation(here[: len(words) + 60], index), title, index)
            if by_number:
                _set(r, "named", "R1_citation_number", by_number)
                continue
        if rid and not _number_matches(words + " " + text[r.end : r.end + 40], rid, index) and _old_version(text[max(0, r.start - 30) : r.start] if " ".join(r.text.split()).startswith(" ".join(title.split())) else (r.text[: r.text.find(title)] if title in r.text else ""), text[r.end : r.end + 40] if words.strip() == title.strip() else words[len(title):]):
            _set(r, "named", "R1_old_version", None, REPEALED_NOTE)  # "Pre-1985 Indian Act, s. 12(1)(b)"
            continue
        if rid:
            if norm in prov_titles and kind_here is None:
                _set(r, "unresolved", "R1_title_also_provincial", None, None, (rid,))
            else:
                _set(r, "named", "R1_justice_title", rid)
            continue
        if norm in index.act_versions:
            by_number = law_from_citation(here[: len(words) + 60], index) or _version_by_year(here[: len(words) + 60], index.act_versions[norm], index)
            if by_number in index.act_versions[norm]:
                _set(r, "named", "R1_citation_number", by_number)  # "Public Service Employment Act, R.S.C. 1985, c. P-33"
            else:
                _set(r, "unresolved", "R1_title_two_laws", None, None, tuple(index.act_versions[norm]))
            continue
        if _CONSTITUTION_RE.match(" ".join(title.split())):
            _set(r, "named", "R1_constitution", None, "constitution_not_in_list")
            continue
        title_shaped = _title_shaped(title)
        starts_with_title = " ".join(r.text.split()).startswith(" ".join(title.split()))
        cap_before = starts_with_title and _longer_title_before(text[max(0, r.start - 60) : r.start] + title, title)
        if norm in _NOT_IN_INDEX and not cap_before and not re.match(r"\s*,?\s*(?:18|19[0-6])\d\d\b", text[r.end : r.end + 12]):
            _set(r, "named", "R1_repealed_federal", None, REPEALED_NOTE)
            continue
        if title_shaped and kind_here == "fed" and norm not in index.by_title and not _near_a_listed_title(title, index):
            _set(r, "named", "R1_repealed_federal", None, REPEALED_NOTE)
            continue
        if title_shaped and norm in prov_titles:
            _set(r, "not_federal", "R1_title_printed_provincial", None)
            continue
        if title_shaped and _PROVINCE_WORDS_RE.search(title):
            _set(r, "not_federal", "R1_province_in_title", None)
            continue
    for r in tail_rows:
        if (r.result_rule or "").startswith("R1_"):
            r.result_rule = "R2_words_after:" + r.result_rule[3:]
    _sections_after_a_title(rows, text)


def wave_rule(rule: str | None) -> bool:
    """The row's answer was set by a resolve wave (R1, R2), not by the older labeller."""
    return (rule or "").startswith(("R1_", "R2_", "R3_", "context:"))


_WORDS_AFTER_RE = re.compile(
    r"^[ \t]*,?[ \t]*(?:of|under|in|de[ \t]+la|du|de[ \t]+l['’]|des)[ \t]+(?:(?:the|la|le|les)[ \t]+|l['’][ \t]*)?"
    r"((?:[A-ZÀ-Ý][\w’'\-.]*|\((?:[A-Z][\w.]*)\))(?:[ \t]+(?:(?:of|and|to|for|the|on|in|respecting|et|de|la|des|du|sur|d['’]|l['’])[ \t]+)*(?:[A-ZÀ-Ý][\w’'\-]*|\([^()\n]{2,40}\))){0,12}"
    r"(?:,[ \t]*(?:19|20)\d\d)?)"
)


def words_after(text: str, end: int) -> str:
    """The Act words printed right after a bare section row that stops before them: "section 242(2)" + " of the Code"
    -> "Code", "subsection 83(12)" + " of the Plan" -> "Plan". Empty when no name follows."""
    k = re.match(r"^[ \t]*,?[ \t]*(C\.\s?C\.\s?Q\.|C\.\s?c\.\s?Q\.|C\.\s?C\.\s?P\.|C\.\s?p\.\s?c\.|C\.\s?C\.\s?L\.\s?C\.|Cr\.\s?C\.|Cr\.\s?Code)(?![\w.])", text[end : end + 30])
    if k:
        return k.group(1)  # R3: "s. 525(1)(b) Cr. C.", "art. 1457 C.C.Q." printed right after the number
    m = _WORDS_AFTER_RE.match(text[end : end + 160])
    if not m:
        b = re.match(r"^[ \t]*,?[ \t]*(?:of|under|in)[ \t]+(?:the[ \t]+)?\[([A-Z][\w’'\-. ]{1,40})\]", text[end : end + 60])
        return b.group(1).strip() if b else ""  # "Section 39 of [VRABA]": an editor's name for the law
    w = m.group(1).rstrip(" .,")
    w = re.sub(r"\.$", "", w)
    return w if re.search(r"[A-Za-zÀ-ÿ]{2,}", w) else ""


# ", s. 10" right after "Interpretation Act, R.S.Y. 1986, c. 93": the section belongs to the title printed before it
_JOIN_AFTER_TITLE_RE = re.compile(
    r"^\s*,?\s*(?:\(?\s*(?:" + _PROV_CITE + "|" + _FED_CITE + r")(?:\s*,?\s*(?:c\.?|ch\.?|chap\.?)\s*[A-Z0-9][\w.\-‑–]*)?\s*\)?\s*,?\s*)?(?:\(\s*)?$"
)


def _sections_after_a_title(rows, text: str) -> None:
    """A bare section row printed right after a name row the names settled (only its citation and a comma between)
    takes that row's answer. A list after it ("ss. 10, 11") follows the first member."""
    prev = None
    for r in sorted((x for x in rows if x.kind == "statute"), key=lambda x: (x.start, x.end, x.group_index or 0)):
        bare = bool(r.provision) and not act_words(r.text) and not wave_rule(r.result_rule)
        if (
            bare
            and prev is not None
            and prev.result in ("named", "defined", "not_federal")
            and (prev.start == r.start or (prev.end <= r.start and _JOIN_AFTER_TITLE_RE.match(text[prev.end : r.start].replace("\n", " "))))
        ):
            _set(r, prev.result, "R1_section_after_title", prev.law_id, prev.law_note)
            prev = r
            continue
        settled = wave_rule(r.result_rule) and not (r.result_rule or "").startswith("context:") and not r.provision
        prev = r if settled else None
