"""Law references, extract step (statute wave E2): a row for every law reference, none for things that are not laws.
Pure functions on the rows the finder returns plus the decision text: no database, no network, no model.

Wave E1 fixed how a row is READ. This wave decides WHETHER a row exists. The first pass makes a row only when the Act
is on a fixed list (142 laws and short names); every other "section 172 of the CTA" and every bare "s. 7" got no row
(55% of section mentions in the 2026-11-30 audit). Here:
  * "section N of the X" (and "section N X") becomes a row for any X that looks like a law name or a short name: a title
    ending in Act, Code, Regulations, Rules, Charter, Convention (or the French Loi, Code, Règlement), the words "the Act",
    or a capitalised short name the decision defines or the Justice Laws list knows. X is stored as the Act words.
  * a bare "section N" / "s. N" / "subsection N(1)" becomes a row with no Act words (which law it is = resolve waves).
  * not laws, so no row, each kept in a `not_laws` list with the reason: sections of a document (reasons, order, affidavit,
    agreement, contract, policy, by-law ...), orders (a phrase ending in "Order" is a law only when its title is in the
    Justice Laws list or it carries a SOR number), "Special Act", "Yukon Order of Pioneers", codes of conduct, Treasury
    Board directives and guidelines, and case names that contain an Act ("Reference re Firearms Act").
Not made into rows: "para." / "paras." (a pointer into a decision), a bare "paragraph N" with no bracket (the same).
"""

from __future__ import annotations

import re
from dataclasses import replace

from backend.citation_refine.instruments import identify_instrument
from backend.citation_refine.laws import (
    RANGE_JOIN,
    _PROVISION,
    _SEPARATOR,
    _SIBLING,
    _build_row,
    split_provision_list,
)
from backend.citation_refine.models import ACTION_ADDED, ACTION_CORRECTED, RefinedStatuteReference
from backend.ingest_v2.law_extract import _drop_reason, _extend_name_end

# --------------------------------------------------------------------------- the pattern
_CAP = r"[A-ZÉÈÀ][\w’'\-]*"
_JOIN = r"(?:of|and|to|for|the|on|in|et|de|la|des|du|d['’]|l['’])"
_ACT_END = r"(?:Act|Code|Regulations?|Rules|Charter|Convention|Statute|Statutes|Ordinance)"
_TITLE_EN = rf"(?:(?:19|20)\d\d\s+)?{_CAP}(?:\s+(?:{_JOIN}\s+)*(?:{_CAP}|\([^()]{{2,40}}\))){{0,9}}\s+{_ACT_END}"
_GENERIC_EN = r"(?:the\s+)?(?-i:Act|Regulations?|Rules|Code|Convention|Charter)"
_TAIL = (
    r"(?:,\s*(?:19|20)\d\d(?!\d)(?:,?\s*c\.?\s*[A-Z0-9][A-Z0-9.\-]*(?<![.\-]))?"
    r"|,?\s*(?:[A-Z]\.?){1,4}\s*(?:19|20)\d{2},?\s*c\.?\s*[A-Z0-9][A-Z0-9.\-]*(?<![.\-])"
    r"|,?\s*(?:SOR|DORS)/\d{2,4}-\d+)?"
)
_ACRONYM = r"(?:[A-Z]{2,8}|C\.C\.Q\.|C\.c\.Q\.|C\.C\.L\.C\.|C\.C\.P\.|C\.P\.C\.|C\.c\.|C\.p\.c\.|L\.C\.|L\.R\.Q\.)"
_FR_HEAD_RE = re.compile(r"(?:(?:la|le|l['’]|les)\s*)?(?-i:Loi|Code|Règlement|Règlements|Charte|Règles)\b")
_FR_TITLE_TAIL_RE = re.compile(
    r"\s+(?:sur|concernant|relative?s?|visant|de\s+l['’]|des|d['’]|canadienne?|fédérale?)\s*[^,;.()\[\]\n]{2,90}?"
    r"(?=$|[,;.()\[\]\n]|\s+(?:pour|qui|dans|est|ne|ont|afin|lorsque|alors|ou|a|ainsi|que|et\s+que|mais|donc)\b|"
    r"\s+(?:de|d['’]|à)\s+\w+(?:er|ir|re)\b|\s+(?:et|ou)\s+(?:de\s+l['’]|du|de\s+la|des)\s*(?:article|paragraphe|alinéa|règle)s?\b|"
    r"\s+(?:prévo|dispos|énonc|stipul|exig|permet|port|vis|s['’]appliq|précis|indiqu|défin|autoris|impos|confèr|prescri|établi|exprim|demand|requi|exclu|inclu|garanti|protèg|interdi|se\s+lit|peut)\w*)"
)

_LABEL = (
    r"(?:(?-i:sub-?sections?|subss?\.|subs\.|sub-?paragraphs?|sections?|Sections?|Subsections?|Sub-sections?|"
    r"Paragraphs?|paragraphs?|articles?|Articles?|arts?\.|Arts?\.|rules?|Rules?|règles?|Règles?|alinéas?|paragraphes?|sous-alinéas?)"
    r"|(?-i:ss\.?|s\.|s|rr\.|r\.|r)(?=\s*\d))"
)
# like laws._PROVISION_LIST, but the first number may have four digits (Civil Code of Québec "article 2925")
_PROVISION_4 = _PROVISION.replace(r"\d{1,3}(?:\.\d{1,3})?", r"\d{1,4}(?:\.\d{1,3})?", 1)
_PROVISION_LIST_4 = rf"{_PROVISION_4}(?:{_SEPARATOR}(?:{_PROVISION_4}|{_SIBLING}))*+"
_MENTION_RE = re.compile(rf"(?:(?<![\w.\-’'])|(?<=\b[lLdD]’)|(?<=\b[lLdD]'))(?P<label>{_LABEL})\s*(?P<prov>{_PROVISION_LIST_4})(?![\w]|\.\d)", re.IGNORECASE)

_OF_RE = re.compile(r"\s*,?\s*(?:(?:respectively|respectivement)\s*,?\s*)?(?:of|under|in|pursuant\s+to|within\s+the\s+meaning\s+of|de\s+la|de\s+l['’]|du|des|de)\s+", re.IGNORECASE)
_THE_RE = re.compile(r"(?:the|this|that|said|la|le|cette|ce)\s+", re.IGNORECASE)
_NAME_EN_RE = re.compile(rf"(?:{_TITLE_EN}|{_GENERIC_EN}){_TAIL}(?![\w’'])")
_ACRONYM_RE = re.compile(rf"{_ACRONYM}(?![\w’'])")

# a short name that is not a law: bodies, tribunals, places, courts, statuses, general words in capitals
_NOT_ACRONYMS = {
    "FC", "FCA", "SCC", "CA", "CAF", "CF", "ON", "BC", "QC", "AB", "NS", "NB", "PE", "MB", "SK", "NL", "YK", "NT", "NU", "PIN", "UK", "USA", "US", "DNA",
    "RPD", "RAD", "IAD", "ID", "IRB", "CBSA", "CRA", "RCMP", "CIC", "IRCC", "PRRA", "HC", "ETA", "UN", "UNHCR", "EU", "MP", "LLP", "CBA", "PR", "TRP",
    "TRV", "GCMS", "CAIPS", "FOSS", "ATIP", "OIC", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII", "OPC", "CSIS", "CSE", "FINTRAC", "ESDC", "HRSDC",
    "CPP", "OAS", "CCAA", "CRTC", "NAFTA", "CUSMA", "WTO", "ICC", "ICJ", "SIU", "OLA", "MOU", "MPP", "CPC", "RCAF", "DND", "PSAC", "TB", "ADM", "DG", "CEO",
    "ESL", "IELTS", "LMIA", "TFWP", "IMP", "FC", "AG", "MCI", "MPSEP", "MCI", "ICCRC", "RCIC", "GAC", "OSC", "BCSC", "ASC", "NHL", "CBC", "TD", "RBC", "BMO",
    "ITC", "CITT", "CIRB", "PSLRB", "FPSLREB", "WSIB", "WCB", "CPIC", "FPT", "SOR", "SI", "RSC", "SC", "RSO", "SO", "RSA", "SA", "SBC", "RSBC", "SS", "RSS",
    "RSQ", "SQ", "CQLR", "CCSM", "SNB", "RSNB", "RSNS", "SNS", "SPEI", "RSPEI", "SNL", "RSNL", "SY", "RSY", "SNWT", "RSNWT", "SNu", "RSNu", "AC", "WLR", "ALL",
    "ER", "ALR", "BCLR", "CCC", "CR", "DLR", "NR", "OR", "OAC", "OJ", "QB", "KB", "CJ", "JJ", "JA", "SCR", "FCR", "ACWS", "NSR", "NBR", "OTC", "TCC",
}

# a section of a document, not a law
_DOC_WORDS = (
    r"reasons?|decisions?|judg(?:e)?ments?|affidavits?|memorand\w+|factums?|motions?|applications?|notices?|transcripts?|"
    r"agreements?|contracts?|leases?|polic(?:y|ies)|guidelines?|manuals?|directives?|by-?laws?|code\s+of\s+conduct|letters?\s+patent|"
    r"settlement|declarations?|handbook|bulletin|report|record|submissions?|pleadings?|statement\s+of\s+claim|claim|"
    r"tribunal\s+record|CTR|certified\s+tribunal\s+record|appeal\s+book|order|orders|opinion|response|protocol|constitution|"
    r"collective\s+agreement|MOU|memorandum|bylaws?|lease|licen[cs]e|indenture|will|trust|deed|prospectus|"
    r"representations?|arguments?|materials?|brief|grounds|statement|exhibit|rapport|jugement|décision|contrat|convention\s+collective|entente|accord|règlement\s+intérieur"
)
_POSSESSIVE = r"(?:[A-Z][\w’'\-]*[’']s|his|her|their|its|my|our|your|son|sa|ses|leur|leurs)"
_DOC_AFTER_RE = re.compile(
    rf"\s*,?\s*(?:of|de|du|des)\s+(?:the\s+|that\s+|this\s+|said\s+|la\s+|le\s+|l['’]\s*|les\s+)?(?:{_POSSESSIVE}\s+)?"
    rf"(?:[A-Za-z’'\-]+\s+){{0,3}}?(?:{_DOC_WORDS})\b(?!\s+in\s+council)"
    rf"|\s*,?\s*(?:in|from)\s+(?:this|that|the|his|her|its|their)\s+(?:reasons?|decision|judg(?:e)?ment|affidavit|agreement|contract|memorandum|order)\b",
    re.IGNORECASE,
)
_DOC_AFTER_REASON = "section_of_a_document"

# a name whose last words make it a document, an order, a policy
_NOT_A_LAW_NAME_RE = re.compile(
    r"(?:\bOrders?$|\bOrder\s+of\s+Pioneers\b|^(?:A|An|The)?\s*Special\s+Act\b|\bCode\s+of\s+(?:Conduct|Ethics)\b|"
    r"\bTreasury\s+Board\b.*\b(?:Directive|Policy|Guidelines?|Standard|Manual)\b|\b(?:Directive|Policy|Guidelines?|Manual|Handbook)$|"
    r"\bConflict\s+of\s+Interest\s+Code\b|\bElection\s+Code\b(?!.*Act))"
)
_CASE_NAME_BEFORE_RE = re.compile(r"(?:\b(?:in\s+re|re|reference\s+re|renvoi)\s*:?\s*|\bv\.?\s+)$", re.IGNORECASE)
# same line only: "under the Judges Act,\nv. a military judge" is a list item "v.", not a case name (wave R1, E5 carry-over)
_CASE_NAME_AFTER_RE = re.compile(r"^[ \t,]*(?:and[ \t]+)?(?:in\s+re\b|re\b|v\.?[ \t])", re.IGNORECASE)
_CASE_NAME_ACT_RE = re.compile(r"(?:\bRe\b|\bReference\s+re\b|\bIn\s+re\b|\bRenvoi\b)[:\s]+$|\b(?:v\.?|c\.)\s+$", re.IGNORECASE)


_LAW_TITLE_BEFORE_RE = re.compile(
    r"(?:\b(?:Act|Code|Regulations?|Rules|Charter|Convention|Statutes?|Plan|Loi|Règlements?|Règles|Charte)"
    r"|\bc\.?\s?[A-Z0-9][\w.\-]*(?:\s*\([^()]{0,15}\))?"
    r"|\b(?:SOR|DORS)/\d{2,4}-\d+)"
    r"(?:[,\s][^()\[\]]{0,70}?(?:\([^()]{0,15}\)[^()\[\]]{0,20})?)?[,\s]*$"
)


def _is_defined_short_name(text: str, name: str) -> bool:
    """The decision itself gives `name` as a short name for a law: "Bankruptcy and Insolvency Act, R.S.C. 1985, c. B-3 (the BIA)",
    "[ETA]", (“CPP”). The bracket must follow a law title or a statute citation: "(RAD)" after a tribunal does not count."""
    pat = re.compile(r"[(\[]\s*(?:the\s+|“|\"|«\s*)?[“\"]?\s*" + re.escape(name) + r"\s*[”\"»]?\s*[)\]]|[“\"]\s*" + re.escape(name) + r"\s*[”\"]")
    for m in pat.finditer(text):
        if _LAW_TITLE_BEFORE_RE.search(text[max(0, m.start() - 160) : m.start()]):
            return True
    return False


def _known_acronym(name: str, text: str, index) -> bool:
    if _is_defined_short_name(text, name):
        return True  # the decision itself gives the name to a law: "(the CPP)", "[ETA]"
    if name in _NOT_ACRONYMS:
        return False
    if identify_instrument(name) is not None or name.lower() in index.by_title:
        return True
    return bool(re.fullmatch(r"C\.?[Cc]\.?(?:Q|L\.C|P)?\.?|C\.?[Pp]\.?[Cc]\.?|L\.R\.Q\.|L\.C\.", name))


def _name_after(text: str, pos: int, index):
    """After "section N" read "of the X" / "X" and return (end, words_kind) or None. X is a law name or a short name."""
    m = _OF_RE.match(text, pos)
    if m is None:
        return None
    p = m.end()
    t = _THE_RE.match(text, p)
    p2 = t.end() if t else p
    fr = bool(re.match(r"(?:de\s+la|de\s+l['’]|du|des|de)\b", m.group(0).strip(" ,"), re.IGNORECASE))
    mh = _FR_HEAD_RE.match(text, p) if fr else None
    if mh is not None:
        tail = _FR_TITLE_TAIL_RE.match(text, mh.end())
        end = tail.end() if tail else mh.end()
        while text[end - 1 : end].isspace():
            end -= 1
        return end, "fr_title"
    for rx, kind in ((_NAME_EN_RE, "title"),):
        mn = rx.match(text, p2)
        if mn is not None:
            return mn.end(), kind
    ma = _ACRONYM_RE.match(text, p2)
    if ma is not None and _known_acronym(ma.group(0), text, index):
        return ma.end(), "acronym"
    return None


def _acronym_directly_after(text: str, pos: int, index):
    """"art. 1526 C.C.Q.", "s. 172 CTA": the short name follows the number with no "of"."""
    m = re.compile(r"\s*,?\s*").match(text, pos)
    p = m.end()
    ma = _ACRONYM_RE.match(text, p)
    if ma is not None and _known_acronym(ma.group(0), text, index):
        return ma.end()
    return None


def _label_kind(label: str) -> str:
    return label.lower().rstrip(".")


def _language(label: str, words: str) -> str:
    return "fr" if re.match(r"(?:alinéa|paragraphe|sous-alinéa)", label, re.IGNORECASE) or re.search(r"\b(?:de\s+la|du|des|de\s+l['’])\s", words, re.IGNORECASE) else "en"


def sweep_missing_mentions(
    rows: list[RefinedStatuteReference], text: str, not_laws: list[tuple[int, int, str, str]]
) -> tuple[list[RefinedStatuteReference], list[tuple[int, int, str, str]]]:
    """Add a row for each law-shaped mention no row covers; list the ones that are not laws. Returns (rows, not_laws)."""
    from backend.ingest_v2.statute_check import load_index, looks_like_decision_pinpoint

    index = load_index()
    covered = [(r.offset_start, r.offset_end) for r in rows] + [(a, b) for a, b, _w, _why in not_laws]
    taken_by_row = [(r.offset_start, r.offset_end, bool(r.provision)) for r in rows]
    row_objs = list(rows)
    new_rows: list[RefinedStatuteReference] = []
    drops: list[tuple[int, int, str, str]] = []
    remove: set[tuple[int, int, str | None]] = set()
    last_end = -1
    for m in _MENTION_RE.finditer(text):
        s, e = m.start(), m.end()
        if s < last_end:
            continue
        label_raw, prov_raw = m.group("label"), m.group("prov")
        kind = _label_kind(label_raw)
        before = text[max(0, s - 100) : s]
        number = prov_raw.strip()
        plain = not re.search(r"[(A-Za-z]", re.sub(r"\b(?:and|or|to|through|et|ou|à)\b", "", number))  # numbers only: "36", "39 to 86", "20 and 21"
        # a pointer into a decision, a year, a US Reports page
        if re.fullmatch(r"(?:19|20)\d\d", number):
            continue
        if looks_like_decision_pinpoint(before, kind, number, text[e : e + 40]):
            continue
        if re.search(r"\b\d+\s+U\.?S\.?\s*$", before):
            continue
        name = _name_after(text, e, index)
        end = e
        step = "E2_bare"
        if name is not None:
            end, nk = name
            step = f"E2_named_{nk}"
        else:
            adj = _acronym_directly_after(text, e, index)
            if adj is not None:
                end, step = adj, "E2_named_acronym"
        if step == "E2_bare" and kind.startswith(("art", "alin")):
            mp = _ART_PARA_CODE_RE.match(text, e)  # wave E5: "art. 1526 para. 1 C.C.Q."
            if mp is not None:
                end, step = mp.end(), "E5_named_acronym"
        if step == "E2_bare":
            if kind in ("paragraph", "paragraphs", "paragraphe", "paragraphes") and plain:
                continue
            lead = re.match(r"\d+", number).group(0)
            if len(lead) == 4 and not kind.startswith("art") and (re.fullmatch(r"(?:1[89]|20)\d\d", lead) and "(" not in number):
                continue  # wave E5: "section 8503", "paragraph 8517(4)(a)" (Income Tax Regulations) are real; a year is not
            # a bare "Article 502" in an English decision is nearly always a treaty or trade agreement, not a law
            if kind.startswith(("art", "alin")) and not (_looks_french(text, s) or _FR_PREP_BEFORE_RE.search(before)):
                continue
            doc = _DOC_AFTER_RE.match(text, e)
            if doc is not None:
                drops.append((s, doc.end(), text[s : doc.end()], _DOC_AFTER_REASON))
                last_end = doc.end()
                continue
        else:
            # "section 5 of the Agreement" never reaches here (a name must end in Act, Code, Regulations ...)
            words_name = text[e:end]
            if _NOT_A_LAW_NAME_RE.search(words_name.strip()) or _CASE_NAME_ACT_RE.search(before[-25:]):
                drops.append((s, end, text[s:end], "name_is_not_a_law"))
                last_end = end
                continue
        if len(re.match(r"\d+", number).group(0)) > 4:
            continue
        language = _language(label_raw, text[e:end])
        provisions = _split_provisions(prov_raw)
        if not provisions:
            continue
        name_words = text[e:end].strip()
        found = identify_instrument(text[e:end]) if end > e else None
        instrument = found[0] if found else None
        fallback = None
        if end > e:
            fallback = re.sub(r"^\s*(?:,\s*)?(?:of|under|in|pursuant\s+to|within\s+the\s+meaning\s+of|de\s+la|de\s+l['’]|du|des|de)\s+(?:the\s+|la\s+|le\s+|l['’]\s*)?", "", text[e:end], flags=re.IGNORECASE).strip()
        built = _build_row(
            text=text,
            start=s,
            end=end,
            instrument=instrument,
            fallback_name=fallback,
            raw_label=label_raw,
            provisions=provisions,
            step=step,
            action=ACTION_ADDED,
            confidence=0.9 if instrument is not None else 0.6 if end > e else 0.5,
            language=language,
            notes=("e2_added",),
        )
        built = [_fix_section(_extend_name_end(b, text)) for b in built]
        end = built[0].offset_end  # a name that was cut short ("Civil Code" for "Civil Code of Québec") is now whole
        if any(not (end <= a or b <= s) for a, b in covered):
            # a name-only row inside the new span is replaced; anything else already covers the mention
            inside = [r for r in row_objs if not (end <= r.offset_start or r.offset_end <= s)]
            new_provs = {p.split(RANGE_JOIN)[0] for p in provisions}
            ok = bool(inside) and all(
                r.offset_start >= s
                and (r.offset_end <= end or not text[end : r.offset_end].strip(" .,;"))  # a row reaching past the new span is kept
                and (r.offset_start, r.offset_end) != (s, end)  # same span: nothing to add
                and (not r.provision or (not r.instrument_key and end > e and r.provision in new_provs))
                for r in inside
            )
            if not ok:
                continue
        # amendment notes, "R.S. 1985", "c. S.1": not a section
        reason = _drop_reason(built[0], text)
        if reason:
            drops.append((s, end, text[s:end], reason))
            last_end = end
            continue
        for r_old in row_objs:
            if not (end <= r_old.offset_start or r_old.offset_end <= s):
                remove.add((r_old.offset_start, r_old.offset_end, r_old.provision))
        new_rows.extend(built)
        covered.append((s, end))
        last_end = end
    kept = [r for r in rows if (r.offset_start, r.offset_end, r.provision) not in remove]
    return kept + new_rows, drops


def _split_provisions(prov_raw: str) -> list[str]:
    """The shared splitter reads numbers of up to three digits; a Civil Code article ("arts. 1607 and 1611") has four."""
    if not re.search(r"(?<![\d.])\d{4}(?!\d)", prov_raw):
        return split_provision_list(prov_raw, expand=True, keep_ranges=True)
    from backend.citation_refine.laws import RANGE_JOIN, _normalize_provision

    items: list[str] = []
    pending = False
    for token in re.split(rf"({_SEPARATOR})", " ".join(prov_raw.split()), flags=re.IGNORECASE):
        if not token or not token.strip():
            continue
        if re.fullmatch(_SEPARATOR, token, flags=re.IGNORECASE):
            pending = bool(re.search(r"\b(?:to|through|à)\b|[-–]", token, flags=re.IGNORECASE))
            continue
        norm = _normalize_provision(token)
        if not re.match(r"\d", norm):
            continue
        if pending and items:
            items[-1] = f"{items[-1]}{RANGE_JOIN}{norm}"
        else:
            items.append(norm)
        pending = False
    return items


def _fix_section(row: RefinedStatuteReference) -> RefinedStatuteReference:
    """A four-digit section ("article 2925") has no parsed parts in the shared splitter: set them here."""
    if row.provision and row.section is None:
        m = re.match(r"(\d{1,4}(?:\.\d{1,3})?[a-z]?)((?:\([^()]+\))*)$", row.provision)
        if m:
            subs = re.findall(r"\(([^()]+)\)", m.group(2))
            return replace(row, section=m.group(1), subsection=subs[0] if subs else None, paragraph=subs[1] if len(subs) > 1 else None,
                           subparagraph=subs[2] if len(subs) > 2 else None, nested_depth=len(subs))
    return row


_FR_WORDS_RE = re.compile(r"\b(?:de|la|le|les|des|du|et|que|dans|pour|une?|est|sont|au|aux)\b")


_ART_PARA_CODE_RE = re.compile(r"\s*,?\s*(?:paras?\.?|al\.|par\.)\s*\d+(?:\s*(?:and|et|to|à|-)\s*\d+)?\s*,?\s*(?:C\.?C\.?Q\.?|C\.?C\.?P\.?|C\.?p\.?c\.?|C\.?c\.?Q\.?)(?![\w’'])")
_FR_PREP_BEFORE_RE = re.compile(r"(?:\bl['’]|\b(?:aux?|des|du|aux|selon|vertu\s+de\s+l['’]?|prévu\s+à\s+l['’]?))\s*$", re.IGNORECASE)


def _looks_french(text: str, pos: int) -> bool:
    window = text[max(0, pos - 300) : pos + 300]
    fr, en = len(_FR_WORDS_RE.findall(window)), len(re.findall(r"\b(?:the|of|and|to|is|that|was|which|with)\b", window))
    return fr >= 6 and fr > 2 * en


def drop_names_that_are_not_laws(rows: list[RefinedStatuteReference], text: str) -> tuple[list[RefinedStatuteReference], list[tuple[int, int, str, str]]]:
    """Name-only rows that are not laws: "Compliance Order", "Anton Piller Order", "Special Act", "Yukon Order of Pioneers",
    codes of conduct, Treasury Board directives. An "Order" is a law only when the Justice Laws list has its title or a SOR
    number follows."""
    from backend.ingest_v2.statute_check import _norm, load_index

    index = load_index()
    kept: list[RefinedStatuteReference] = []
    drops: list[tuple[int, int, str, str]] = []
    for r in rows:
        words = " ".join(text[r.offset_start : r.offset_end].split())
        if not r.provision and (_CASE_NAME_BEFORE_RE.search(text[max(0, r.offset_start - 25) : r.offset_start]) or _CASE_NAME_AFTER_RE.match(text[r.offset_end : r.offset_end + 40])):
            drops.append((r.offset_start, r.offset_end, text[r.offset_start : r.offset_end], "case_name_contains_an_act"))
            continue
        if r.provision or not _NOT_A_LAW_NAME_RE.search(words):
            kept.append(r)
            continue
        after = text[r.offset_end : r.offset_end + 40]
        if _norm(words) in index.by_title or re.match(r"[\s,]*(?:SOR|DORS|SI|TR)/\d", after) or re.search(r"(?:SOR|DORS|SI|TR)/\d", words):
            kept.append(r)
            continue
        drops.append((r.offset_start, r.offset_end, text[r.offset_start : r.offset_end], "order_or_policy_not_a_law"))
    return kept, drops
