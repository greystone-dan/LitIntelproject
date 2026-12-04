"""Link-gap worker C (short forms and bare numbers from decision-wide evidence), ported from the 2026-12-04
overnight run (C/lib.py, rules.py, rules2b.py, rules3.py, a1.py, k1.py; logic unchanged). Offline: reads nothing, writes
nothing.

The run's scripts each loaded pickles and wrote an assign*.pkl. Here each script is a function over a ``Ctx``
(refs, texts, lawidx, defs, mentions, titles, ...) and returns its {(decision_id, row_no): (rule, law id)} map;
``merge_assignments`` joins them in the order of the run's final.py (short-form rules win over bare-number rules).

PORT changes, each marked "PORT:": tables the run loaded from pickles are passed in (``set_tables``); the script bodies
are wrapped in functions with print() calls removed; ``lib.`` prefixes dropped. Rule logic is unchanged.
"""
from __future__ import annotations

import collections
import re
import unicodedata  # noqa: F401  (used by the run's lib)
from types import SimpleNamespace

from backend.ingest_v2 import law_thread
from backend.ingest_v2 import laws as _laws

UNKNOWN = "?"  # a law-shaped title that is not in the table (provincial, foreign, old): blocks, never links


def norm(s):
    s = s.replace("\u2019", "'").replace("\u2011", "-").replace("\u2010", "-").replace("\u00a0", " ")
    s = re.sub(r"[\"\u201c\u201d\u00ab\u00bb*_]", "", s)
    s = re.sub(r"\s+", " ", s).strip(" ,.;:").lower()
    return s


# ---------------------------------------------------------------- label fit
class Fit:
    def __init__(self, lawidx):
        self.idx = lawidx
        self._low = {}

    def stored(self, law):
        return law in self.idx and bool(self.idx[law]["labels"])

    def low(self, law):
        if law not in self._low:
            L = self.idx[law]["labels"]
            self._low[law] = (set(L), {_laws._lower_brackets(_laws._squeeze_outside_quotes(a)) for a in L})
        return self._low[law]

    def fit(self, law, provision):
        """exact | parent | absent | nolaw | noprov"""
        if not law or law not in self.idx or not self.idx[law]["labels"]:
            return "nolaw"
        addr = _laws.normalize_address(provision)
        if not addr:
            return "noprov"
        s, lo = self.low(law)
        if addr in s or _laws._lower_brackets(addr) in lo:
            return "exact"
        cur = addr
        while True:
            cur = _laws._parent_address(cur) if cur else None
            if not cur:
                break
            if cur in s or _laws._lower_brackets(cur) in lo:
                return "parent"
        return "absent"


# ---------------------------------------------------------------- name part of a reference
_NAME_IN = re.compile(r"\b(?:of|under|in|de|du|des|sous)\s+(?:the\s+|la\s+|le\s+|les\s+|l['\u2019]\s*|said\s+|ladite\s+)?(?=[A-Z\u00c9\"\u201c\u00ab])(.+)$", re.S)
_CITE_TAIL = re.compile(r",?\s*\(?(?:R\.?\s?S\.?\s?C|S\.?\s?C\.|L\.?\s?R\.?\s?C|L\.?\s?C\.|C\.?R\.?C|SOR|DORS|R\.?S\.?[A-Z]\b|S\.?[A-Z]\.? \d{4}|\d{4},? c(?:h(?:ap)?)?\.).*$", re.S)


def name_part(text):
    """The law-name words inside a reference's own text ("s. 5 of the Act" -> "act"), or None."""
    t = text.replace("\n", " ")
    m = _NAME_IN.search(t)
    if not m:
        return None
    nm = _CITE_TAIL.sub("", m.group(1))
    nm = norm(nm)
    return nm or None


_TAIL = re.compile(r"^\s*(?:\([0-9a-zA-Z.]{1,5}\)\s*)*,?\s*(?:of|under|de|du)\s+(?:the\s+|la\s+|le\s+|l['\u2019]\s*)?([A-Z\u00c9][\w'\u2019&\-]*(?:,? (?:[A-Z\u00c9][\w'\u2019&\-]*|of|and|the|sur|de|la|les|des|et|d'|\d{4}))*)")


def tail_name(text, end):
    """A name right after the reference ("section 5 <of the Act>")."""
    m = _TAIL.match(text[end:end + 90].replace("\n", " "))
    if not m:
        return None
    return norm(_CITE_TAIL.sub("", m.group(1))) or None


# ---------------------------------------------------------------- title table
def build_titles(refs, lawidx, min_uses=4, min_share=0.95):
    """normalized title -> law key (Justice id, or "K:<instrument_key>", or "NF" for not-federal names)."""
    cnt = collections.defaultdict(collections.Counter)
    for rows in refs.values():
        for r in rows:
            if r["result"] not in ("named", "not_federal"):
                continue
            if r["rule"] and not r["rule"].startswith("R1"):
                continue
            nm = name_part(r["text"])
            if not nm or len(nm) < 6:
                continue
            key = r["law_id"] or ("K:" + r["instrument_key"] if r.get("instrument_key") else ("NF" if r["result"] == "not_federal" else None))
            if key:
                cnt[nm][key] += 1
    k2i = collections.defaultdict(collections.Counter)
    for rows in refs.values():
        for r in rows:
            if r.get("instrument_key") and r["law_id"]:
                k2i[r["instrument_key"]][r["law_id"]] += 1
    key_to_id = {}
    for k, c in k2i.items():
        i, n = c.most_common(1)[0]
        if n >= 20 and n / sum(c.values()) >= 0.95:
            key_to_id[k] = i
    for nm in list(cnt):
        c2 = collections.Counter()
        for k, n in cnt[nm].items():
            c2[key_to_id.get(k[2:], k) if k.startswith("K:") else k] += n
        cnt[nm] = c2
    table = {}
    for nm, c in cnt.items():
        tot = sum(c.values())
        k, n = c.most_common(1)[0]
        if tot >= min_uses and n / tot >= min_share and " " in nm:
            table[re.sub(r",? (\d{4})$", r", \1", nm)] = k
    for lid, L in lawidx.items():
        for t in (L["title"], L["short"]):
            if t:
                n = re.sub(r",? (\d{4})$", r", \1", norm(t))
                if len(n) >= 6 and " " in n:
                    table.setdefault(n, lid)
    return table


# ---------------------------------------------------------------- definitions in a decision
_DEF = re.compile(r"[(\[]\s*([^()\[\]\n]{2,90}?)\s*[)\]]")
_LEAD = re.compile(r"^(?:(?:hereinafter|hereafter|herein|ci-apr\u00e8s|ci-dessous|collectively|together|also|referred to as|called|known as|appel\u00e9e?s?|d\u00e9sign\u00e9e?s?|nomm\u00e9e?s?|cit\u00e9e?s?|abr\u00e9g\u00e9e?s?|or|ou|and|et|,|:|\u00ab|the|la|le|les|l['\u2019])\s*)+", re.I)
_TERM = re.compile(r"^[A-Z\u00c9][\w'\u2019&.\-]*(?: (?:[A-Z\u00c9\d][\w'\u2019&.\-]*|of|and|the|sur|de|la|les|des|et|du)){0,5}$")
_CITE_TOK = re.compile(r"^(?:R\.?S\.?C?\.?|S\.?C\.?|L\.?R\.?C?\.?|L\.?C\.?|C\.?R\.?C\.?|SOR|DORS|TR|SI|R\.?S\.?[A-Z]{1,2}\.?|S\.?[A-Z]{1,2}\.?|L\.?R\.?Q\.?|R\.?S\.?Q\.?|c\.?|ch\.?|chap\.?|as|amended|am\.?|modifi\u00e9e?|et|ses|modifications|\(?\d{4}\)?|\(?[A-Z]{1,2}-?\d+(?:\.\d+)?\)?|[\d/\-.]+|\(?\d(?:st|nd|rd|th|e|er)?|Supp\.?\)?|suppl\.?\)?|No\.?|n[o\u00b0]\.?|\(?Canada\)?|s\.?|ss\.?|section|sections|art\.?|article|\(?the)$")
_LAWISH_END = re.compile(r"(?:\bAct|\bRegulations?|\bRules|\bCode|\bCharter|\bConvention|\bTariff|\bOrder|\bAgreement|\bBill|\bProtocol|\bStatute|\bOrdinance|\bBy-?law|\bGuidelines?|\bPolicy|\bManual|\bPlan|\bTreaty|\bDirective|\bCovenant|\bDeclaration)(?:,? \d{4})?\s*$")
_LAWISH_FR = re.compile(r"\b(?:Loi|R\u00e8glement|R\u00e8gles|Code|Charte|Convention|Tarif|D\u00e9cret|Accord|Ordonnance|Protocole|Directives?|Lignes directrices|Pacte|Statut)\b[^.;:()\n]{0,110}$")


def _terms(content):
    c = content.replace("\u00a0", " ")
    if re.search(r"\b(?:see|voir|para|paras|at p|emphasis|soulign|supra|infra|ibid|i\.e\.|e\.g\.)\b", c, re.I):
        return []
    out = []
    for piece in re.split(r"\s*(?:,|;|\bor\b|\bou\b|\band\b(?= (?:the|\"|\u201c))|/)\s*", c):
        p = re.sub(r"[\"\u201c\u201d\u00ab\u00bb\u2018*]+|(?<![A-Za-z])['\u2019]|['\u2019](?![A-Za-z])", "", piece).strip()
        p = _LEAD.sub("", p).strip()
        p = re.sub(r"^((?:[A-Z\u00c9][\w&.\-]*\s?){1,4}?)\s+(?:by|in|which|that|to|for|is|was|as|pour|qui)\b.*$", r"\1", p).strip()
        p = re.sub(r"\s+", " ", p)
        if not p or len(p) > 45 or not _TERM.match(p):
            continue
        if re.match(r"^(?:R\.?S\.?C|S\.?C\.|L\.?R\.?C|L\.?C\.|SOR|DORS|C\.?R\.?C)", p):
            continue
        out.append(norm(p))
    return out


LIST_MODE = [False]  # True while looking for "Title, citation, ss. 5, 7(1) and <ref>"
_LIST_TOK = re.compile(r"^(?:\d+(?:\.\d+)*(?:\([\w.]+\))*|and|to|et|à|art\.?|arts\.?|al\.?|par\.?|paras?\.?|subs?\.?|sch\.?|Part|[IVX]+|\[?(?:rep|ad|am|en)\.?|\&|ss)$")


def _gap_ok(gap):
    g = gap.strip()
    if not g:
        return True
    if len(g) > (170 if LIST_MODE[0] else 85):
        return False
    toks = [x for x in re.split(r"[\s,;]+", g) if x]
    if LIST_MODE[0]:
        return all(_CITE_TOK.match(x) or _LIST_TOK.match(x) for x in toks)
    return all(_CITE_TOK.match(x) for x in toks)


_RSC85 = re.compile(r"(?:R\.?\s?S\.?\s?C\.?|L\.?\s?R\.?\s?C\.?),?\s*\(?1985\)?,?\s*(?:c\.?|ch\.?|chap\.?)\s*([A-Z]-\s?\d+(?:\.\d+)?)")
_SOR = re.compile(r"\b(SOR|DORS|SI|TR)\s?/\s?(\d{2,4})-(\d+)")
_CRC = re.compile(r"C\.?\s?R\.?\s?C\.?,?\s*(?:\(?1978\)?,?\s*)?(?:c\.?|ch\.?)\s*(\d+)")
_SC = re.compile(r"(?<![A-Za-z.])(?:S\.?\s?C\.?|L\.?\s?C\.?),?\s*(\d{4}(?:-\d{2,4})?),?\s*(?:c\.?|ch\.?|chap\.?)\s*(\d+)")
LAWIDX = None   # set by the caller
YEAR_TITLES = set()  # table titles that end with a year
ANNUAL_OF = {}  # law id -> its usual annual citation key
RSC_DOM = set() # laws usually cited by their R.S.C. 1985 chapter
_RSC_OLD = re.compile(r"(?:R\.?\s?S\.?\s?C?\.?|S\.?\s?R\.?\s?C?\.?|L\.?\s?R\.?\s?C?\.?),?\s*\(?(?:1970|1952|1927|1906)\)?")
ANNUAL = {}     # ("2001","27") -> law id, learned (learn_annual)
TWINS = {}      # law id -> frozenset of ids with the same short title


def cite_key(gap):
    """(law id | UNKNOWN | None, annual key | None) from a citation such as "R.S.C. 1985, c. P-4" or "SOR/2002-227"."""
    if _RSC_OLD.search(gap):
        return UNKNOWN, None  # an older revision (R.S.C. 1970, 1952 ...)
    m = _RSC85.search(gap)
    if m:
        k = "acts/" + m.group(1).replace(" ", "")
        return (k if k in LAWIDX else UNKNOWN), None
    m = _SOR.search(gap)
    if m:
        k = "regulations/" + {"DORS": "SOR", "TR": "SI"}.get(m.group(1), m.group(1)) + "-" + m.group(2) + "-" + m.group(3)
        return (k if k in LAWIDX else UNKNOWN), None
    m = _CRC.search(gap)
    if m:
        k = "regulations/C.R.C.,_c._" + m.group(1)
        return (k if k in LAWIDX else UNKNOWN), None
    m = _SC.search(gap)
    if m:
        ak = (m.group(1), m.group(2))
        return ANNUAL.get(ak), ak
    return None, None


def _title_like(law, before):
    L = LAWIDX[law]
    toks = [w for w in re.findall(r"[a-z\u00e0-\u00ff]{4,}", ((L["short"] or L["title"]) or "").lower()) if w not in ("respecting", "regulations")]
    if not toks:
        return False
    b = before.lower()
    hit = sum(1 for w in toks if w[:5] in b)
    return hit / len(toks) >= 0.6


def set_year_titles(titles):
    YEAR_TITLES.update(k for k in titles if re.search(r", \d{4}$", k))


def set_twins(lawidx):
    g = collections.defaultdict(set)
    for k, L in lawidx.items():
        t = norm(L["short"] or L["title"] or "")
        if t:
            g[t].add(k)
    for ks in g.values():
        if len(ks) > 1:
            for k in ks:
                TWINS[k] = frozenset(ks)


def title_then_sections(text, p, titles):
    """The law whose title (and citation) is printed just before a list of section numbers ending at p, or None/UNKNOWN."""
    LIST_MODE[0] = True
    try:
        key, at = title_before(text, p, titles, maxlen=330)
    finally:
        LIST_MODE[0] = False
    return key, at


def title_before(text, p, titles, maxlen=230, want_annual=False):
    """(law key | UNKNOWN | None, start offset) for the law title that ends just before position p (a citation may sit between)."""
    w0 = max(0, p - maxlen)
    win = text[w0:p]
    words = [(m.start(), m.end()) for m in re.finditer(r"[^\s,;()\[\]]+", win)]
    best = None
    gap = ""
    k_end = len(win)
    for j in range(len(words) - 1, -1, -1):  # candidate title end, last first
        endpos = words[j][1]
        if not _gap_ok(win[endpos:]):
            break
        k_end = endpos
        gap = win[endpos:]
        for i in range(j, max(-1, j - 14), -1):
            cand = norm(win[words[i][0]:endpos])
            if cand in titles:
                best = (titles[cand], w0 + words[i][0])  # keep extending left: longest wins
        if best:
            ym = re.match(r"^[\s,]*\(?(\d{4})\)?(?![\d-])", gap)
            if ym:  # "Canada Shipping Act 2001": the year belongs to the title
                c2 = norm(win[best[1] - w0:endpos]) + ", " + ym.group(1)
                if c2 in titles:
                    best = (titles[c2], best[1])
                elif any(k.startswith(c2[:-4]) for k in YEAR_TITLES):
                    best = (UNKNOWN, best[1])
                if best[0] == UNKNOWN and not want_annual:
                    return best
            break
    law_c, ak = cite_key(win[k_end:]) if win[k_end:].strip() else (None, None)
    if want_annual:
        return (best[0] if best else None), ak
    if best and ak and law_c is None and best[0] in LAWIDX and (best[0] in RSC_DOM or ANNUAL_OF.get(best[0], ak) != ak):
        return (UNKNOWN, best[1])  # same title, not its usual citation: an older or other Act of that name
    if best:
        pre = win[:best[1] - w0].rstrip()
        pm = re.search(r"([^\s,;()\[\]]+)$", pre)
        if pm and re.match(r"^[A-ZÉ][a-zà-ÿ]", pm.group(1)) and not re.search(r"[.:;]\s*$|^\s*$", pre[:pm.start()])                 and pm.group(1) not in ("The", "Under", "In", "See", "La", "Le", "Les", "Du", "De", "Canada's", "Voir", "Selon", "Parliament's", "Both", "Section", "Subsection", "Paragraph", "Sections", "Part", "And", "Federal", "Canada’s"):
            return (UNKNOWN, best[1])  # "Strengthening Canadian <Citizenship Act>", "Ontario <Human Rights Code>"
        law_t = best[0]
        if law_c and law_c != law_t:
            if law_c != UNKNOWN and law_c in TWINS.get(law_t, ()):
                return (law_c, best[1])
            if law_c == UNKNOWN and law_t in LAWIDX and ak is None and _RSC85.search(win[k_end:]):
                return (UNKNOWN, best[1])  # same title, a chapter that is not stored (an older Act of the same name)
            if law_c != UNKNOWN:
                return (UNKNOWN, best[1])  # title and citation disagree
        return best
    if law_c and law_c != UNKNOWN:
        return (law_c if _title_like(law_c, win[max(0, k_end - 150):k_end]) else UNKNOWN, w0 + k_end)
    if law_c == UNKNOWN:
        return (UNKNOWN, w0 + k_end)
    # no table title next to the bracket: is it law-shaped at all?
    if _LAWISH_END.search(win[:k_end]):
        return (UNKNOWN, w0 + k_end)
    seg = re.split(r"[.;:]\s", win)[-1]
    if _LAWISH_FR.search(seg) and re.search(r"\b(?:Loi|R\u00e8glement|R\u00e8gles|Code|Charte) (?:sur|de|des|du|d['\u2019]|concernant|constitutionnelle|canadienne|criminel|civil)", seg):
        return (UNKNOWN, p)
    return (None, p)


def learn_annual(texts, titles, ids):
    cnt = collections.defaultdict(collections.Counter)
    for d in ids:
        t = texts[d][4]
        for m in _SC.finditer(t):
            key, ak = title_before(t, m.end(), titles, want_annual=True)
            if key and ak and key in LAWIDX:
                cnt[ak][key] += 1
    rsc = collections.Counter()
    for d in ids:
        for m in _RSC85.finditer(texts[d][4]):
            rsc["acts/" + m.group(1).replace(" ", "")] += 1
    per_law = collections.Counter()
    for ak, c in cnt.items():
        for k, n in c.items():
            per_law[k] += n
    for ak, c in cnt.items():
        k, n = c.most_common(1)[0]
        # the citation must be this law's usual one: "Criminal Code, S.C. 1953-54, c. 51" is an older Act of the same name
        if n >= 3 and n / sum(c.values()) >= 0.95 and n >= 0.5 * per_law[k] and n > rsc[k]:
            ANNUAL[ak] = k
            ANNUAL_OF[k] = ak
    for k, n in rsc.items():
        if n >= 5 and n > per_law[k]:
            RSC_DOM.add(k)


_HEREIN = re.compile(r"\b(?:hereinafter|hereafter|ci-après)\s*,?\s*(?:referred to as\s*|called\s*)?([^()\[\]\n.;]{2,60})")


def find_defs(text, titles):
    """list of (position, term, law key) for every bracketed short-form definition that follows a law title."""
    out = []
    seen = set()
    for m in _DEF.finditer(text):
        terms = _terms(m.group(1))
        if not terms:
            continue
        key, _ = title_before(text, m.start(), titles)
        if key is None:
            continue
        for t in terms:
            out.append((m.start(), t, key))
            seen.add((m.start(), t, key))
    for m in _HEREIN.finditer(text):
        b = text.rfind("(", max(0, m.start() - 3), m.start() + 1)
        b2 = text.rfind("[", max(0, m.start() - 3), m.start() + 1)
        p0 = max(b, b2) if max(b, b2) >= 0 else m.start()
        key, _ = title_before(text, p0, titles)
        if key is None:
            continue
        for t in _terms(m.group(1)):
            if (p0, t, key) not in seen:
                out.append((p0, t, key))
    return out


def dev(d):
    return d % 10 < 6


# ---------------------------------------------------------------- every law title mentioned in a decision
def tokjoin(s):
    return " ".join(re.findall(r"[a-z0-9\u00e0-\u00ff][a-z0-9\u00e0-\u00ff'\-]*", s.lower().replace("\u2019", "'").replace("\u2011", "-")))


def tok_titles(titles):
    return {tokjoin(k): v for k, v in titles.items()}


GENERIC = {"act": "act", "loi": "act", "regulations": "regulations", "regulation": "regulations", "r\u00e8glement": "regulations",
           "rules": "rules", "r\u00e8gles": "rules", "code": "code"}
_KW_EN = re.compile(r"\b(Act|Code|Regulations|Rules)\b(?:,? (\d{4})\b)?")
_KW_FR = re.compile(r"\b(Loi|R\u00e8glement|R\u00e8gles|Code)\s+(?=(?:sur|de|des|du|d['\u2019]|concernant|relative|canadien|criminel|constitutionnelle|\u00e9lectorale|antiterroriste|maritime))")
_WORD = re.compile(r"[^\s()\[\]]+")
_NOT_TITLE = {"the", "this", "that", "said", "same", "new", "old", "former", "current", "amended", "federal", "provincial", "an", "any", "each", "such", "of", "under", "in", "see", "both", "these", "those", "its", "their", "which", "whole", "entire", "present", "impugned", "above", "relevant", "applicable"}


def kind_of_law(law, lawidx):
    L = lawidx.get(law)
    if not L:
        return None
    t = (L["short"] or L["title"] or "")
    if re.search(r"\bRules\b|\bR\u00e8gles\b", t):
        return "rules"
    if law.startswith("regulations/"):
        return "regulations"
    if re.search(r"\bCode\b", t):
        return "code"
    return "act"


_SOFT_NL = re.compile("(?<![.:;!?\\])”\"\n])\n(?=[A-Za-zÀ-ÿ(])")


def scan_mentions(text, ttitles):
    """[(start, end, key, kind)] for each law title printed in the text; key UNKNOWN for a title-shaped name not in the table."""
    out = []
    orig = text
    text = _SOFT_NL.sub(" ", text)  # a line break inside a sentence (same length, offsets unchanged)
    for m in _KW_EN.finditer(text):
        kind = {"Act": "act", "Code": "code", "Regulations": "regulations", "Rules": "rules"}[m.group(1)]
        w0 = max(0, m.start() - 160)
        pre = text[w0:m.start()]
        seg = re.split(r"[.;:\[\]\"\u201c\u201d]\s|\n", pre)[-1]
        words = [(x.start(), x.group(0)) for x in _WORD.finditer(seg)][-13:]
        base = len(pre) - len(seg) + w0
        found = None
        no2 = re.match(r",? No\.? ?(\d)", text[m.end(1):m.end(1) + 9])
        for i in range(len(words)):
            phrase = tokjoin(seg[words[i][0]:] + " " + m.group(1))
            if no2:
                phrase += " no " + no2.group(1)
            if m.group(2) and (phrase + " " + m.group(2)) in ttitles:
                found = (base + words[i][0], m.end(), ttitles[phrase + " " + m.group(2)])
            elif phrase in ttitles:
                found = (base + words[i][0], m.end(1), ttitles[phrase])
            if found:
                if i > 0:
                    prev = words[i - 1][1].strip(",")
                    if prev[:1].isupper() and prev.lower() not in _NOT_TITLE and not re.search(r"[.:;]$", prev) and i > 1 and chr(10) not in orig[base + words[i - 1][0]:base + words[i][0]] and not prev.isupper():
                        found = (found[0], found[1], UNKNOWN)  # a longer title than the one in the table
                break
        if not found and no2:
            found = (base + words[-1][0] if words else m.start(), m.end(1), UNKNOWN)
        if found:
            out.append((found[0], found[1], found[2], kind))
        elif words:
            last = words[-1][1].strip(",")
            br = max(seg.rfind("["), seg.rfind("("))
            if br >= 0 and br > max(seg.rfind("]"), seg.rfind(")")) and len(seg) - br <= 45:
                continue  # "[Federal Courts Act]" / "(the Regulations)": a short form being defined, not a title
            if last[:1].isupper() and last.lower() not in _NOT_TITLE and not re.match(r"^\d", last):
                out.append((base + words[-1][0], m.end(1), UNKNOWN, kind))
    for m in _KW_FR.finditer(text):
        kind = {"Loi": "act", "Code": "code", "R\u00e8glement": "regulations", "R\u00e8gles": "rules"}[m.group(1)]
        seg = re.split(r"[.;:()\[\]\"\u201c\u201d]\s|\n|,\s(?:L\.|S\.|R\.|D|c\b|ch\b)", text[m.start():m.start() + 220])[0]
        words = [(x.end()) for x in _WORD.finditer(seg)][:18]
        found = None
        for e in reversed(words):
            ph = tokjoin(seg[:e])
            if ph in ttitles:
                found = (m.start(), m.start() + e, ttitles[ph])
                break
        out.append((m.start(), found[1] if found else m.end(), found[2] if found else UNKNOWN + "fr", kind))
    out.sort()
    return out


_OTHER_DOC = re.compile(r"\b(Charter|Charte|Convention|Constitution|Bill of Rights|D\u00e9claration canadienne|Tariff|Tarif|Guidelines?|Lignes directrices|Manual|Treaty|Trait\u00e9|Covenant|Pacte|Protocol|Statute of|Agreement|Accord|Code civil|Civil Code|By-?law|Ordinance|Directive|Policy|Bill C-\d+|Bill S-\d+|Projet de loi)\b")


def other_docs(text):
    """Positions of instruments that are not Acts/Regulations/Rules by name (Charter, conventions, guidelines, bills)."""
    return [(m.start(), m.group(1)) for m in _OTHER_DOC.finditer(text)]


_TL_TOK = re.compile(r"\s*(?:,|;|and\b|or\b|et\b|ou\b|to\b|à|(?:sub)?sections?\b|ss?\.|subss?\.|paragraphs?\b|paras?\.|subparagraphs?\b|subparas?\.|clauses?\b|articles?\b|arts?\.|alinéas?\b|paragraphes?\b|sous-alinéas?\b|rules?\b|règles?\b|\d+(?:\.\d+)*|\([\w.]{1,6}\))", re.I)
_TL_END = re.compile(r"\s*,?\s*(?:of|de|du)\s+(?:the\s+|la\s+|le\s+|l['’]\s*)?([A-ZÉ][\w'’&\-]*(?:,? (?:[A-ZÉ][\w'’&\-]*|of|and|the|sur|de|la|les|des|et|d'|\d{4}))*)")


def tail_list_name(text, end):
    """The name that closes a list this reference is part of: "paragraphs 8(1)(h) <and 8(1)(h.1) and subsection 8(13) of the Act>"."""
    seg = text[end:end + 170].replace(chr(10), " ")
    pos = 0
    steps = 0
    while steps < 40:
        m = _TL_END.match(seg, pos)
        if m:
            if pos < 4:
                return None
            return norm(_CITE_TAIL.sub("", m.group(1))) or None
        m = _TL_TOK.match(seg, pos)
        if not m or m.end() == pos:
            return None
        pos = m.end()
        steps += 1
    return None



def run_short_forms(ctx):
    """D1, D1L, G1-G4, G1L, P1 (the run's rules.py): decision-defined and generic short forms, title then section list"""
    refs = ctx.refs; texts = ctx.texts; lawidx = ctx.lawidx; defs = ctx.defs; mentions = ctx.mentions; titles = ctx.titles
    C = collections.Counter
    F = Fit(lawidx)

    KIND = {k: kind_of_law(k, lawidx) for k in lawidx}


    def is_law(k):
        return k in lawidx


    # first year each law is named anywhere in the library (a decision older than that cannot mean it)
    first = collections.defaultdict(list)
    for d, rows in refs.items():
        y = int((rows[0].get('date') or '0000')[:4] or 0)
        for r in rows:
            if r['law_id'] and r['result'] == 'named':
                first[r['law_id']].append(y)
    FIRST = {}
    for k, ys in first.items():
        ys.sort()
        FIRST[k] = ys[min(len(ys) - 1, len(ys) // 50)] if len(ys) >= 20 else 0

    # Act -> its Regulations, learned from decisions that define both "the Act" and "the Regulations"
    pair = collections.defaultdict(C)
    for d, dl in defs.items():
        a = {k for _, t, k in dl if GENERIC.get(t) == 'act'}
        g = {k for _, t, k in dl if GENERIC.get(t) == 'regulations'}
        if len(a) == 1 and len(g) == 1:
            a, g = a.pop(), g.pop()
            if is_law(a) and is_law(g):
                pair[a][g] += 1
    TWIN = {}
    for a, c in pair.items():
        g, n = c.most_common(1)[0]
        if n >= 3 and n / sum(c.values()) >= 0.9:
            TWIN[a] = g


    # PORT: FIRST (first year each law is named anywhere in the library) and TWIN (Act -> its Regulations) are computed
    # from ALL decisions' rows and definitions. A run over a part of the library passes the full-library values in.
    if getattr(ctx, "first", None) is not None:
        FIRST = ctx.first
    if getattr(ctx, "twin", None) is not None:
        TWIN = ctx.twin
    ctx.computed_first, ctx.computed_twin = FIRST, TWIN

    def generic_preds(g, pos, M, prov, year):
        """rule -> law for a generic short form of kind g at position pos, from the title mentions of that kind."""
        ms = [(s, k) for s, e, k, kind in M if kind == g]
        if not ms:
            return {}
        keys = C(k for _, k in ms)
        out = {}
        dom, n = keys.most_common(1)[0]
        share = n / len(ms)
        before = [k for s, k in ms if s < pos]
        near = before[-1] if before else None
        fits = {k for k in keys if is_law(k) and F.fit(k, prov) == 'exact'}

        def ok(k):
            return is_law(k) and k in fits and year >= FIRST.get(k, 0)
        known = all(is_law(k) for k in keys)
        if len(keys) == 1 and ok(dom):
            out['G1_sole'] = dom
        elif ok(dom) and share >= 0.7 and near == dom and fits == {dom}:
            out['G2_dominant_and_nearest' + ('' if known else '_unk')] = dom
        elif ok(dom) and fits == {dom} and share >= 0.7:
            out['G4_dominant_only_fit' + ('' if known else '_unk')] = dom
        elif near and ok(near) and fits == {near}:
            out['G3_nearest_only_fit' + ('' if known else '_unk')] = near
        return out


    assign = {}
    score = C()
    gain = C()
    wrong = []
    for d, rows in refs.items():
        if d not in texts:
            continue
        t = texts[d][4]
        split = 'DEV' if dev(d) else 'HOLD'
        year = int((rows[0].get('date') or '0')[:4] or 0)
        dl = defs.get(d, [])
        dmap = collections.defaultdict(set)
        for p, term, k in dl:
            dmap[term].add(k)
        M = mentions.get(d, [])
        actdef = {k for term, ks in dmap.items() if GENERIC.get(term) == 'act' for k in ks}
        for i, r in enumerate(rows):
            truth = r['law_id'] if (r['law_id'] and r['result'] in ('defined', 'named')) else None
            unresolved = r['result'] == 'unresolved'
            if not (truth or unresolved):
                continue
            nm = name_part(r['text']) or (tail_name(t, r['end']) if unresolved else None)
            via_list = False
            if not nm and unresolved:
                nm = tail_list_name(t, r['end'])
                via_list = bool(nm)
            if not nm:
                if unresolved and r['provision']:
                    # P1: "Title, citation, ss. 5, 7(1) and 9": the numbers belong to the title printed just before them
                    k, at = title_then_sections(t, r['start'], titles)
                    if k and is_law(k) and at < r['start'] and F.fit(k, r['provision']) == 'exact' and year >= FIRST.get(k, 0):
                        tw = TWINS.get(k)
                        between = t[at:r['start']]
                        _, ak = cite_key(between)
                        plural = bool(re.match(r"\s*(?:ss|sections|arts|articles|paragraphs|subsections|paras|rr|rules)\b", r['text'], re.I)) or (r.get('group_size') or 0) >= 2
                        if ak:
                            okc = ANNUAL.get(ak) == k and plural  # "SC 2020, c 12, s 2" is the enacting section, not s. 2 of the Act
                        else:
                            yrs = set(re.findall(r"\b(1[89]\d\d|20\d\d)\b", re.sub(r"(?:SOR|DORS|SI|TR)\s?/\s?\d{2,4}-\d+", "", between)))
                            okc = yrs <= {'1985'}
                        after = t[r['end']:r['end'] + 40]
                        has_cite = bool(ak) or bool(re.search(r"\b(?:R\.?\s?S\.?|L\.?\s?R\.?|SOR|DORS|c\.|ch\.)", between[-70:]))
                        if re.search(r"\b(?:and|et|or|ou|to|with|under)\s*$", between) or re.search(r"(?:Amending|modifiant|amend)\b[^.]{0,40}$", t[max(0, at - 45):at]) \
                                or re.match(r"^\s*\.?\s*(?:\([0-9a-zA-Z.]{1,5}\)\s*)*,?\s*(?:of|de|du|des)\s", after):
                            okc = False  # "the Act and sections 7 and 15 of the Charter"; amending instruments; "26(1) of those Regulations"
                        if has_cite and r['provision'] in ('1', '2') and not plural:
                            okc = False  # "R.S., c. F-7, s. 1" is a source note
                        if not has_cite and re.search(r",\s*$", between) and not re.match(r"^\s*(?:\([0-9a-zA-Z.]{1,5}\)\s*)*[).;\]]", after):
                            okc = False  # "of the Patent Act, s. 8 imposes ...": the sentence moved on to another law
                        pm_ = re.search(r"([^\s.,;]+)\s*\.[\"”]?\s*$", between)
                        if pm_ and pm_.group(1).lower() not in ('c', 'ch', 'chap', 's', 'ss', 'art', 'supp', 'suppl', 'am', 'no', 'r', 'rr', 'para', 'paras', 'al', 'par'):
                            okc = False  # "... under the Act. Section 34 provides": too often the next law's section
                        if not tw and okc:
                            assign[(d, i)] = ('P1_title_then_sections', k)
                            gain[(split, 'P1_title_then_sections')] += 1
                continue
            prov = r['provision']
            g = GENERIC.get(nm)
            ks = dmap.get(nm, set())
            if g and unresolved and re.match(r"\s+(?:respecting|to amend|concerning|of \d{4}\b|sur\b|concernant|modifiant|constitutionnelle|d['’]interpr)", t[r['end']:r['end'] + 30]):
                continue  # "of the Act respecting the Quebec Pension Plan": a title, not the short form
            # D1: the decision defines this short form once (all its definitions agree)
            if unresolved and len(ks) == 1:
                k = next(iter(ks))
                if is_law(k) and F.fit(k, prov) == 'exact' and year >= FIRST.get(k, 0):
                    kk = KIND.get(k)
                    prevm = [k2 for s2, e2, k2, kind2 in M if s2 < r['start'] and kind2 == kk]
                    # another law of the same kind was named more recently than this one (often a quoted passage about that law)
                    far = '_generic_other_law_named_since' if (g and prevm and prevm[-1] != k) else ''
                    name = ('D1L_defined_list_tail' if via_list else 'D1_defined') + far
                    assign[(d, i)] = (name, k)
                    gain[(split, name)] += 1
                continue
            if not g:
                continue
            preds = generic_preds(g, r['start'], M, prov, year)
            # R1: "the Regulations" with no regulations named: the twin of the one Act the decision defines
            if g == 'regulations' and not preds and len(actdef) == 1:
                a = next(iter(actdef))
                tw = TWIN.get(a)
                if tw and F.fit(tw, prov) == 'exact' and not any(kind == 'regulations' for _, _, _, kind in M):
                    preds['R1_twin_of_defined_act'] = tw
            for rule, k in preds.items():
                if truth:
                    good = (k == truth)
                    score[(split, rule, good)] += 1
                    if not good and split == 'DEV':
                        wrong.append((d, r, k, rule))
                elif unresolved and not ks:
                    if via_list:
                        rule = rule.replace('G1_sole', 'G1L_sole_list_tail')
                    assign[(d, i)] = (rule, k)
                    gain[(split, rule)] += 1
    return assign



def run_bare_numbers(ctx):
    """T1 and B1 bare-number rules (rules2b.py). ctx.assign = the output of run_short_forms"""
    refs = ctx.refs; texts = ctx.texts; lawidx = ctx.lawidx; defs = ctx.defs; mentions = ctx.mentions; titles = ctx.titles
    C = collections.Counter
    F = Fit(lawidx)
    assign = ctx.assign

    KEEP = ('D1_defined', 'G1_sole')
    F = Fit(lawidx)
    _fc = {}


    def fit(law, prov):
        k = (law, prov)
        if k not in _fc:
            f = F.fit(law, prov)
            _fc[k] = {'nolaw': 'unstored', 'noprov': 'absent'}.get(f, f)
        return _fc[k]


    KINDL = {k: kind_of_law(k, lawidx) for k in lawidx}
    SRCNOTE = re.compile(r"\b(?:c|ch|chap)\.? ?[A-Z]?-?\d+(?:\.\d+)?,? *$|(?:SOR|DORS|SI|TR)\s?/\s?\d{2,4}-\d+,? *$")
    ELSE = re.compile(r"^\s*(?:\([0-9a-zA-Z.]{1,5}\)\s*)*,?\s*(?:of|de|du|des|d['\u2019]|to the|in the|under the)\s", re.I)
    score = C(); gain = C(); out = {}; wrong = []
    for d, rows in refs.items():
        if d not in texts:
            continue
        t = texts[d][4]
        split = 'DEV' if dev(d) else 'HOLD'
        views = []
        for i, r in enumerate(rows):
            v = {"text": r["text"], "provision": r["provision"], "result": r["result"], "law_id": r["law_id"], "instrument_key": r.get("instrument_key"), "normalized": r.get("normalized")}
            a = assign.get((d, i))
            if a and a[0].startswith(('D1', 'G1_', 'G1L', 'P1')):
                v["result"] = "defined"; v["law_id"] = a[1]; v["_new"] = True
            views.append(v)
        old_views = [dict(v, result=rows[i]["result"], law_id=rows[i]["law_id"]) for i, v in enumerate(views)]
        if not any(v.get("_new") for v in views):
            has_new = False
        else:
            has_new = True
        M = mentions.get(d, [])
        mlaws = {k for _, _, k, _ in M}
        dlaws = {k for _, _, k in defs.get(d, [])}
        known = {k for k in (mlaws | dlaws) if k in lawidx}
        english = t.count(' the ') > 3 * (t.count(' le ') + t.count(' la '))
        blockers = len([1 for _, _, k, _ in M if k not in lawidx and not (k == '?fr' and english)])
        od = C(w for _, w in other_docs(t))
        charter = od.get('Charter', 0) + od.get('Charte', 0)
        blockers += sum(od.values())
        hard = len([1 for _, _, k, _ in M if k == 'NF' or k.startswith('K:')]) + sum(od.values())
        soft = len([1 for _, _, k, _ in M if k == '?'])
        nknown = len([1 for _, _, k, _ in M if k in lawidx])
        rk = [(i, law_thread.law_key(v)) for i, v in enumerate(old_views)]
        import bisect
        events = sorted([(s_, k_) for s_, e_, k_, kd_ in M] + [(p_, 'OD') for p_, w_ in other_docs(t)] + [(rows[j]['start'], k_) for j, k_ in rk if k_])
        epos = [e[0] for e in events]
        for i, r in enumerate(rows):
            truth = r['law_id'] if (r['law_id'] and r['result'] in ('defined', 'named')) else None
            unresolved = r['result'] == 'unresolved'
            if not (truth or unresolved) or not r['provision']:
                continue
            if unresolved and ((d, i) in assign or name_part(r['text']) or ELSE.match(t[r['end']:r['end'] + 60])):
                continue
            prov = r['provision']
            # T1 thread with new ties
            if has_new:
                v = views[i]
                if truth:
                    v = dict(v, result='unresolved', law_id=None)
                    vs = [x for j, x in enumerate(views) if j != i]
                    ovs = [x for j, x in enumerate(old_views) if j != i]
                else:
                    vs, ovs = views, old_views
                got = law_thread.thread_law(v, vs, fit)
                if got.grade == 'tight' and got.law in lawidx:
                    before = law_thread.thread_law(v, ovs, fit)
                    if before.grade != 'tight':
                        rule = 'T1_thread_new_ties' + ('_was_' + before.grade)
                        if truth:
                            score[(split, rule, got.law == truth)] += 1
                            if got.law != truth and split == 'DEV':
                                wrong.append((d, r, got.law, rule))
                        else:
                            out[(d, i)] = (rule, got.law); gain[(split, rule)] += 1
                            continue
            # B1 only law in the whole decision text that holds the exact label
            rother = {k for j, k in rk if k and j != i}
            kn = known | {k for k in rother if k in lawidx}
            blk = blockers + len([k for k in rother if k not in lawidx])
            fits = [k for k in kn if fit(k, prov) == 'exact']
            if len(fits) == 1:
                depth = prov.count('(')
                k0 = fits[0]
                if law_thread.is_rule_label(r['text']) != (KINDL.get(k0) == 'rules') and (law_thread.is_rule_label(r['text']) or KINDL.get(k0) == 'rules'):
                    continue  # "Rule 5" never an Act; a bare "section 5" not the Rules
                if SRCNOTE.search(t[max(0, r['start'] - 25):r['start']]):
                    continue  # "1996, c. 23, s. 38" is a source note
                if depth == 0 and re.match(r"\s*(?:paragraphs?|paras?\.?|paragraphes?)\b", r['text'], re.I):
                    continue  # "paragraphs 4, 7 and 8" of a pleading or of the reasons
                j_ = bisect.bisect_left(epos, r['start']) - 1
                while j_ >= 0 and truth and events[j_][0] == r['start']:
                    j_ -= 1
                near = j_ >= 0 and events[j_][1] == fits[0] and r['start'] - events[j_][0] <= 3000
                near2 = near and j_ >= 1 and events[j_ - 1][1] == fits[0]
                rule = 'B1_only_fit' + ('_near2' if near2 else ('_near1' if near else '_far')) + ('_clean' if blk == 0 else ('_softunk' if (hard == 0 and blk == soft and soft <= 2 and nknown >= 2 * soft) else ('_unkNoCharter' if charter == 0 else '_unk'))) + ('_deep' if depth >= 1 else '_top') + ('_1law' if len(kn) == 1 else '_nlaws')
                k = fits[0]
                if truth:
                    score[(split, rule, k == truth)] += 1
                    if k != truth and split == 'DEV':
                        wrong.append((d, r, k, rule))
                else:
                    out[(d, i)] = (rule, k); gain[(split, rule)] += 1
    return out



def run_library_short_names(ctx):
    """D2 (rules3.py)"""
    refs = ctx.refs; texts = ctx.texts; lawidx = ctx.lawidx; defs = ctx.defs; mentions = ctx.mentions; titles = ctx.titles
    C = collections.Counter
    F = Fit(lawidx)
    MIN_DEC = ctx.min_dec; SHARE = ctx.share

    # term -> law, counted once per decision, learned on every decision EXCEPT the one being scored (leave-one-out below)
    per = collections.defaultdict(C)
    bydec = {}
    for d, dl in defs.items():
        m = collections.defaultdict(set)
        for _, term, k in dl:
            m[term].add(k)
        bydec[d] = m
        for term, ks in m.items():
            if term in GENERIC:
                continue
            for k in ks:
                per[term][k] += 1


    def habit(term, d):
        c = per.get(term)
        if not c:
            return None
        c = C(c)
        for k in bydec.get(d, {}).get(term, ()):
            c[k] -= 1
        tot = sum(c.values())
        if tot < MIN_DEC:
            return None
        k, n = c.most_common(1)[0]
        return k if n / tot >= SHARE and k in lawidx else None


    first = collections.defaultdict(list)
    for d, rows in refs.items():
        y = int((rows[0].get('date') or '0000')[:4] or 0)
        for r in rows:
            if r['law_id'] and r['result'] == 'named':
                first[r['law_id']].append(y)
    FIRST = {k: (sorted(ys)[len(ys) // 50] if len(ys) >= 20 else 0) for k, ys in first.items()}
    out = {}; score = C(); gain = C(); wrong = []; terms = C()
    for d, rows in refs.items():
        if d not in texts:
            continue
        t = texts[d][4]
        split = 'DEV' if dev(d) else 'HOLD'
        year = int((rows[0].get('date') or '0')[:4] or 0)
        dm = bydec.get(d, {})
        mk = {k for _, _, k, _ in mentions.get(d, [])}
        for i, r in enumerate(rows):
            truth = r['law_id'] if (r['law_id'] and r['result'] in ('defined', 'named')) else None
            unresolved = r['result'] == 'unresolved'
            if not (truth or unresolved):
                continue
            nm = name_part(r['text']) or ((tail_name(t, r['end']) or tail_list_name(t, r['end'])) if unresolved else None)
            if not nm or nm in GENERIC:
                continue
            k = habit(nm, d)
            if not k or F.fit(k, r['provision']) != 'exact' or year < FIRST.get(k, 0):
                continue
            if truth:
                # hide-and-guess: the row's own decision is left out of the table
                score[(split, k == truth)] += 1
                if k != truth and split == 'DEV':
                    wrong.append((d, r, k, 'D2'))
            elif nm not in dm:
                rule = 'D2_library_short_name' + ('_law_named_in_decision' if k in mk else '')
                out[(d, i)] = (rule, k); gain[(split, rule)] += 1; terms[nm] += 1
    return out



def run_annex_heading(ctx):
    """A1 (a1.py). ctx.assign = output of run_short_forms"""
    refs = ctx.refs; texts = ctx.texts; lawidx = ctx.lawidx; defs = ctx.defs; mentions = ctx.mentions; titles = ctx.titles
    C = collections.Counter
    F = Fit(lawidx)
    A0 = dict(ctx.assign)

    ANNEX = re.compile(r"\n\s*(?:ANNEX|Annex|APPENDIX|Appendix|ANNEXE|Annexe|SCHEDULE|Schedule)\b[^\n]{0,40}\n")
    out = {}; gain = C(); score = C(); n_out = C()
    for d, rows in refs.items():
        if d not in texts: continue
        t = texts[d][4]
        split = 'DEV' if dev(d) else 'HOLD'
        last_par = max((r['end'] for r in rows if 'outside_paragraphs' not in r['flags']), default=0)
        am = [m.start() for m in ANNEX.finditer(t) if m.start() > len(t) * 0.5]
        if not am: continue
        a0 = am[0]
        # heading mentions: a title that starts its own line
        heads = [(s, k) for s, e, k, kind in mentions.get(d, []) if s >= a0 and (s == 0 or t[s - 1] == '\n' or t[max(0, s - 4):s].strip() == '') and len(t[e:t.find('\n', e) if t.find('\n', e) >= 0 else e]) < 60]
        if not heads: continue
        for i, r in enumerate(rows):
            if r['start'] < a0 or not r['provision']: continue
            truth = r['law_id'] if (r['law_id'] and r['result'] in ('defined', 'named', 'context')) else None
            if not (truth or r['result'] == 'unresolved'): continue
            if r['result'] == 'unresolved' and ((d, i) in A0 or name_part(r['text']) or tail_name(t, r['end'])): continue
            before = [k for s, k in heads if s < r['start']]
            if not before: continue
            k = before[-1]
            hs = [s for s, k2 in heads if s < r['start']][-1]
            # nothing else may be named between the heading and the reference (a French twin title right under the heading is fine)
            if any(k3 != k and not (k3 == '?fr' and s3 - hs < 200) for s3, e3, k3, kd in mentions.get(d, []) if hs < s3 < r['start']): continue
            if other_docs(t[hs:r['start']]): continue
            mid = t[hs + 5:r['start']]
            if kind_of_law(k, lawidx) in ('act', 'code') and re.search(r"Regulations|R[eè]glement|Rules|Règles|Orders|Order\b|Décret", mid): continue
            if re.search(r"(?:c|ch|chap)\.? ?[A-Z]?-?\d+(?:\.\d+)?,?\s*$|(?:SOR|DORS|SI|TR)\s?/\s?\d{2,4}-\d+,?\s*$", t[max(0, r['start'] - 25):r['start']]): continue
            if k not in lawidx or F.fit(k, r['provision']) != 'exact': continue
            if truth:
                if not name_part(r['text']):
                    score[(split, k == truth)] += 1
            else:
                out[(d, i)] = ('A1_annex_heading', k); gain[split] += 1
    return out



def run_id_from_citation(ctx):
    """K1 (k1.py): ctx.k1_results e.g. ("named", "context")"""
    refs = ctx.refs; texts = ctx.texts; lawidx = ctx.lawidx; defs = ctx.defs; mentions = ctx.mentions; titles = ctx.titles
    C = collections.Counter
    F = Fit(lawidx)
    RES = tuple(ctx.k1_results)
    KIND = {k: kind_of_law(k, lawidx) for k in lawidx}

    # hide-and-guess: rows that DO have a law id and a normalized citation: does the citation give the same id?
    score = C(); out = {}; gain = C(); why = C(); wrong = C()
    for d, rows in refs.items():
        split = 'DEV' if dev(d) else 'HOLD'
        for i, r in enumerate(rows):
            nz = r.get('normalized') or ''
            if r['result'] not in RES or not nz:
                continue
            k, ak = cite_key(nz)
            if not k or k == UNKNOWN:
                if not r['law_id'] and r.get('instrument_key'): why['no id from citation'] += 1
                continue
            head = re.split(r",? (?:R\.S|S\.C|SOR|L\.R|L\.C|C\.R\.C|DORS)", nz)[0]
            regword = bool(re.search(r"Regulations?|Rules|Règlement|Règles|Order|Tariff", head))
            if regword != (KIND[k] in ('regulations', 'rules')) or TWINS.get(k):
                if not r['law_id'] and r.get('instrument_key'): why['kind mismatch or same-title laws'] += 1
                continue
            if not _title_like(k, head):
                if not r['law_id'] and r.get('instrument_key'): why['citation and title disagree'] += 1
                continue
            if r['law_id']:
                score[(split, k == r['law_id'])] += 1
                if k != r['law_id'] and split == 'DEV': wrong[(r['law_id'], k)] += 1
            elif r.get('instrument_key'):
                f = F.fit(k, r['provision'])
                why[f] += 1
                if f == 'exact':
                    out[(d, i)] = ('K1_id_from_own_citation_' + r['result'], k); gain[split] += 1
    return out


# PORT: what the run's scripts did at import (LAWIDX, twins, year titles, learned annual citations) is done here.
def set_tables(lawidx, titles, annual=None, annual2=None):
    """lawidx: C/lawidx.pkl. titles: C/titles.pkl. annual: C/annual.pkl. annual2: C/annual2.pkl (ANNUAL_OF, RSC_DOM)."""
    global LAWIDX
    LAWIDX = lawidx
    TWINS.clear()
    YEAR_TITLES.clear()
    ANNUAL.clear()
    ANNUAL_OF.clear()
    RSC_DOM.clear()
    set_twins(lawidx)
    set_year_titles(titles)
    ANNUAL.update(annual or {})
    if annual2:
        ANNUAL_OF.update(annual2[0])
        RSC_DOM.update(annual2[1])


def make_ctx(refs, texts, lawidx, defs, mentions, titles, assign=None, min_dec=10, share=0.98, k1_results=("named", "context"), first=None, twin=None):
    """refs: decision -> reader rows; texts: decision -> (court, citation, date, lang, full text)."""
    return SimpleNamespace(refs=refs, texts=texts, lawidx=lawidx, defs=defs, mentions=mentions, titles=titles,
                           assign=assign or {}, min_dec=min_dec, share=share, k1_results=k1_results, first=first, twin=twin)


def _rn(rule):
    """Names for the bare-number rules of rules2b.py (near/far split), as in the run's final.py."""
    if not rule.startswith('B1_only_fit_'):
        return rule
    near, tier, depth, nl = rule[len('B1_only_fit_'):].split('_')
    if tier == 'clean' and nl == '1law':
        return 'B1_only_fit_clean_' + depth + '_1law'
    if near == 'near2' and depth == 'deep':
        return 'B2_named_twice_just_before_deep_' + ('one_stored_law' if nl == '1law' else 'several_stored_laws') + ('_charter_in_decision' if tier == 'unk' else '')
    if near == 'near2' and depth == 'top':
        return 'B2t_named_twice_just_before_top_' + ('one_stored_law' if nl == '1law' else 'several_stored_laws')
    return 'B1x_' + rule[len('B1_only_fit_'):]


def run_all(ctx):
    """Run the five scripts in the run's order and merge as final.py did. Returns (assign, parts) where assign is
    {(decision, row): (rule, law)} (short-form rules win over bare-number rules) and parts holds each script's map."""
    a1 = run_short_forms(ctx)
    ctx.assign = a1
    a2b = run_bare_numbers(ctx)
    a3 = run_library_short_names(ctx)
    a4 = run_annex_heading(ctx)
    a5 = run_id_from_citation(ctx)
    merged = dict(a4)
    merged.update(a5)
    merged.update({k: (_rn(v[0]), v[1]) for k, v in a2b.items()})
    merged.update(a3)
    merged.update(a1)
    return merged, {"assign": a1, "assign2b": a2b, "assign3": a3, "assign4": a4, "assign5": a5}
