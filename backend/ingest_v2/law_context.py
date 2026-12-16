"""Wave R2 (resolve): "the Act" and bare numbers, by a short ladder instead of a guess.

Runs after wave R1 (law_resolve.resolve_names). Only two kinds of statute rows are touched, and only when R1 left them
unsettled:

- a generic term ("section 5 of the Act", "the Regulations", "the Rules", "the Code", "la Loi"), with no definition before
  it: `context` (rule `context:act`) when exactly one substantive law of that kind is named in the decision before this
  point, otherwise `unresolved` (`R2_no_single_law`);
- a bare number ("section 25", "ss. 38(2), 43"), first rule that applies:
    context:1  the same sentence names one law;
    context:2  the number is inside a quoted provision whose lead-in names one law ("Subsection 227(4) of the Income Tax
               Act reads:");
    context:3  the previous law reference in the same paragraph is resolved and no other law is named between;
    context:4  the decision names one substantive law;
    context:5  of the laws named earlier in the decision, only one has this section today (and every one of them can be
               checked: a provincial or unknown law named earlier stops it);
    otherwise  `unresolved` (`R2_no_rule`).
  A generic term with several laws of its kind named earlier takes the only one that has the section (`context:act_fit`).

"Substantive" leaves out the Federal Courts Act and both sets of Federal Courts rules, the Interpretation Act, the Canada
Evidence Act and the Charter. A rule never gives a law whose kind does not fit the label ("rule 5" only goes to rules, a
"section" never to rules) and never a law that, in today's text, has no such section: that row is `unresolved`
(`R2_section_not_in_law`) with the law as its candidate. The live site's first pass is not changed; this module only
overrides the v2 reader's old "nearest Act" and "IRPA anywhere" labels.
"""
from __future__ import annotations

import bisect
import re

from .law_resolve import _GENERIC_TERMS, _HELD_FOR_SHAPE, act_words, words_after
from .statute_check import _FIXED_RANGES, _norm, _section_exists, load_index

PROCEDURAL = {
    "acts/F-7",  # Federal Courts Act
    "regulations/SOR-98-106",  # Federal Courts Rules
    "regulations/SOR-93-22",  # Federal Courts Citizenship, Immigration and Refugee Protection Rules
    "acts/I-21",  # Interpretation Act
    "acts/C-5",  # Canada Evidence Act
    "canada.charter",
}
CHARTER = "canada.charter"
_ACCEPTED = ("named", "defined", "not_federal")
# Rows the extraction marked as a cut or misread reference stay unresolved: no rule may give them a law.
_HELD = ("cut_from_statute_citation", "provision_of_other_act", "number_cut", "inside_case_name", "span_cut_inside_word", "instrument_in_title")

_INSTRUMENT_WORD_RE = re.compile(
    r"\b(?:Acts?|Codes?|Regulations?|Rules|Charter|Conventions?|Covenant|Treaty|Ordinance|Loi|Règlements?|Règles|Charte)\b"
)
_LEAD_IN_VERB_RE = re.compile(
    r"\b(?:reads?|read|provides?|provided|states?|stated|stipulates?|says|set\s+out|sets\s+out|reproduced|follows|prévoit|prévoient|"
    r"dispose|disposent|énonce|énoncent|libellé|suit|suivant)\b",
    re.IGNORECASE,
)
_NUMBERED_PARA_RE = re.compile(r"\n\s*\[\d+\]")
_ABBR = {
    "s", "ss", "c", "ch", "r", "rr", "no", "nos", "v", "vs", "p", "pp", "para", "paras", "art", "arts", "al", "can", "inc",
    "ltd", "co", "corp", "supp", "reg", "regs", "stat", "st", "mr", "ms", "mrs", "dr", "jr", "sr", "j", "jj", "ja", "jja", "cj",
    "ed", "eds", "vol", "cf", "e.g", "i.e", "sch", "subs", "subss", "cl", "div", "pt", "fig", "ibid", "id", "supra", "infra",
}


# --------------------------------------------------------------------------------------------------------- sentences
def _sentence_starts(text: str) -> list[int]:
    starts = [0]
    for m in re.finditer(r"[.?!]['’”\"]?\s+(?=[A-Z\[“\"(À-Ý])|\n|\s(?=\[\d+\]\s)", text):
        if m.group(0) != "\n" and m.group(0).strip():
            word = re.search(r"(\S+)[.?!]['’”\"]?$", text[max(0, m.start() - 20) : m.start() + len(m.group(0).rstrip())].rstrip())
            w = (word.group(1) if word else "").strip("([“\"'").lower()
            if w in _ABBR or (len(w) <= 1 and not w.isdigit()) or "." in w:
                continue  # "s. 5", "R.S.C. 1985", "para. 14", "No. 6"
        starts.append(m.end())
    return starts


def _sentence(starts: list[int], text_len: int, pos: int) -> tuple[int, int]:
    k = bisect.bisect_right(starts, pos) - 1
    return starts[k], (starts[k + 1] if k + 1 < len(starts) else text_len)


# ---------------------------------------------------------------------------------------------------------- the rows
def _label_kind(r) -> str:
    t = (r.text or "").lstrip().lower()
    if re.match(r"(?:rules?|règles?|rr?\.)\s*\d|r\s+\d", t):
        return "rule"
    if re.match(r"(?:articles?|arts?\.)", t):
        return "article"
    return "section"


def _law_kind(ix, key: str, title: str) -> str:
    """act | reg | rules | code | other, from the Justice list or from the printed title."""
    t = (ix.laws[key]["t"] if key in ix.laws else title) or ""
    if re.search(r"\bRules\b|\bRègles\b", t):
        return "rules"
    if re.search(r"\bCode\b", t):
        return "code"
    if key in ix.laws:
        return "act" if ix.laws[key]["k"] == "act" else "reg"
    if key == CHARTER:
        return "charter"
    if re.search(r"\bRegulations?\b|\bRèglements?\b|\bOrder\b", t):
        return "reg"
    if re.search(r"\bAct\b|\bLoi\b|\bStatute\b|\bOrdinance\b", t):
        return "act"
    return "other"


def _term_kind(term: str) -> str | None:
    t = term.lower()
    if t in ("act", "acts", "loi"):
        return "act"
    if t in ("regulations", "regulation", "règlement", "règlements"):
        return "reg"
    if t in ("rules", "règles"):
        return "rules"
    if t == "code":
        return "code"
    return None


class _Law:
    """What a settled row answers: the law it names, as a key, and the fields to copy onto a row the ladder settles."""

    __slots__ = ("key", "law_id", "note", "instrument_key", "kind", "title")

    def __init__(self, key, law_id, note, instrument_key, kind, title):
        self.key, self.law_id, self.note, self.instrument_key, self.kind, self.title = key, law_id, note, instrument_key, kind, title


def _law_of(ix, r, words: str, settled: dict | None = None) -> _Law | None:
    """The law a settled row answers, or None when the row is not settled."""
    from .citations import _law_id_from_normalized

    if settled is not None and id(r) in settled:
        return settled[id(r)]  # settled by this ladder: the law it was given
    if r.result not in _ACCEPTED and not (r.result == "context" and (r.result_rule or "").startswith("context:")):
        return None
    title = re.split(r",\s*(?:S\.?C\.?|R\.?S\.?|SOR|C\.R\.C|L\.R\.|L\.C\.|C\.Q\.L\.R|CQLR|RLRQ)", words or "")[0].strip(" ,")
    law_id = r.law_id
    ikey = r.instrument_key if (r.result_rule or "").startswith("legacy") else None
    if not law_id and (r.result_rule or "").startswith("legacy"):
        law_id = _law_id_from_normalized(r.normalized or "")
    if ikey == CHARTER or _norm(title) in ("charter", "canadian charter of rights and freedoms"):
        key = CHARTER
    elif law_id:
        key = law_id
    elif ikey:
        key = ikey
    elif not _norm(title):
        key = f"row:{r.start}"  # a bare number settled without an id ("s. 10" after a provincial title): its own answer
    elif r.result == "not_federal":
        key = "nf:" + _norm(title)
    else:
        key = "t:" + _norm(title)
    note = r.law_note
    if r.result == "not_federal" and not note:
        note = "not_federal"
    return _Law(key, law_id, note, r.instrument_key if key in (CHARTER,) or ikey else None, _law_kind(ix, key, title), title)


def _label_ok(law: _Law | None, r) -> bool:
    """"rule 5" only goes to rules; a "section" never does."""
    if law is None:
        return False
    label = _label_kind(r)
    return not ((label == "rule" and law.kind not in ("rules", "other")) or (label == "section" and law.kind == "rules"))


def _fits(ix, law: _Law, r) -> bool | None:
    """True / False / None (cannot tell): does the label fit the law and does the law have the section today."""
    if not _label_ok(law, r):
        return False
    if not r.provision:
        return True
    if law.key == CHARTER:
        m = re.match(r"(\d+)", r.provision)
        return None if not m else 1 <= int(m.group(1)) <= _FIXED_RANGES["charter"][1]
    if law.law_id and law.law_id in ix.laws:
        return _section_exists(ix.laws[law.law_id], "s. " + r.provision)
    return None


def _apply(r, law: _Law, rule: str) -> None:
    r.result, r.result_rule, r.law_id = "context", rule, law.law_id
    r.law_note = law.note
    r.law_candidates = ()
    r.instrument_key = law.instrument_key
    r.normalized = f"{law.title} s. {r.provision}" if r.provision and law.title else r.normalized


def _unresolved(r, rule: str, candidates: tuple[str, ...] = ()) -> None:
    r.result, r.result_rule, r.law_id = "unresolved", rule, None
    r.law_note = None
    r.law_candidates = candidates
    r.instrument_key = None


_CHARTER_SHAPE_RE = re.compile(
    r"^\s*(?:rights?|breach(?:es|ed)?|violations?|infringements?|guarantees?|claims?|analysis|protections?|interests?|values|"
    r"challenges?|jurisprudence|scrutiny|argument|arguments|liberty|principles?\s+of\s+fundamental\s+justice)\b",
    re.IGNORECASE,
)
_PINPOINT_BEFORE_RE = re.compile(r"\bat\s*$|\bat\s+(?:pp?\.|pages?)\s*[\d\-–, ]*$", re.IGNORECASE)
_AMENDING_BEFORE_RE = re.compile(r"\bc\.\s*[\w‑\-–.]+\s*(?:\(\s*\d+(?:st|nd|rd|th)\s+Supp\.?\s*\))?\s*,\s*$")


def _charter_shape(r, text: str) -> bool:
    """"s. 7 rights", "a s. 15 claim", "the s. 8 breach": a Charter section by its shape (sections 1 to 34)."""
    m = re.match(r"(\d+)", r.provision or "")
    if (r.provision or "") == "1" and re.search(r"\b(?:justif\w*|saved|demonstrably)\b[^.]{0,30}$", text[max(0, r.start - 60) : r.start], re.IGNORECASE):
        return True  # "not justified under s. 1", "saved by section 1"
    if bool(m) and 1 <= int(m.group(1)) <= 34 and bool(_CHARTER_SHAPE_RE.match(text[r.end : r.end + 40])):
        return True
    # "cruel and unusual punishment ... s. 12", "section 7 was not engaged": Charter wording around the number
    return (r.provision or "").split("(")[0] in ("7", "12") and bool(
        re.search(r"cruel\s+and\s+unusual|fundamental\s+justice|security\s+of\s+the\s+person", text[max(0, r.start - 150) : r.end + 150], re.IGNORECASE)
        or re.match(r"\s*(?:is|was|were|are)\s+(?:not\s+)?engaged", text[r.end : r.end + 30], re.IGNORECASE)
    )


def _not_a_section(r, text: str) -> bool:
    """"at paragraph 60" (a case pinpoint) or "R.S., 1985, c. 19 (2nd Supp.), s. 36" (a section of an amending Act)."""
    before = text[max(0, r.start - 60) : r.start]
    if re.match(r"(?:para(?:graph)?s?\.?)\s", r.text or "", re.IGNORECASE) and _PINPOINT_BEFORE_RE.search(before):
        return True
    if re.search(r"\[\s*$", before) and re.search(r"\b(?:vol|Supp|ed|eds|loose-?leaf|at)\b\.?[^\n]{0,60}\[\s*$", before, re.IGNORECASE):
        return True  # "Ontario Civil Procedure, vol. 3 Supp., at 21 [s. 17]": a book's own section
    if _AMENDING_BEFORE_RE.search(before) or _REG_NUMBER_BEFORE_RE.search(before):
        return True  # "[Repealed, SOR/2004-167, s. 56]", "R.S., 1985, c. 19 (2nd Supp.), s. 36": a section of an amending law
    after = text[r.end : r.end + 60]
    if re.match(r"[-‑–]\d", after):
        return True  # "Section 10-48-17 W3M": a land description
    if re.match(r"\s*of\s+(?:the|this|that|its|his|her|their|a|an)\s+(?:[a-z][\w\-]*\s+){0,2}?(?:manual|regulation|guidelines?|policy|agreement|contract|report|handbook|book|form|directive|plan|program(?:me)?|treaty|instructions?|bulletin|collective)\b", after, re.IGNORECASE):
        return True  # "section 9.5 of the manual"
    prev = re.search(r"([A-Za-zÀ-ÿ\-]+)[ \t]+$", before)
    if (r.text or "")[:1].isupper() and prev and prev.group(1)[:1].isupper() and prev.group(1).lower() not in _CAP_BEFORE_OK and not re.search(r"[.!?:;\]]\s*\S+[ \t]+$", before):
        return True  # "Toxicology Re-evaluation Section 2": the name of a unit, not a section
    return False


_REG_NUMBER_BEFORE_RE = re.compile(r"(?:SOR|DORS|SI|TR)\s*/\s*\d{2,4}\s*[-‑–]\s*\d+\s*,\s*$")
_CAP_BEFORE_OK = {
    "see", "in", "and", "also", "the", "pursuant", "per", "while", "thus", "since", "by", "of", "to", "that", "whether",
    "if", "as", "at", "with", "from", "for", "on", "or", "but", "nor", "both", "only", "under", "par", "selon", "voir", "et", "le",
    "la", "l", "cf", "contra", "compare", "act", "code", "regulations", "rules", "charter",
}
_OLD_RULE_BEFORE_RE = re.compile(r"\b(?:previously|formerly|former|old|then|what\s+was|what\s+is\s+now|was\s+then|ancien(?:ne)?)\s+(?:the\s+)?$", re.IGNORECASE)
_OLD_RULE_AFTER_RE = re.compile(r"^\s*[,(]?\s*(?:now|currently|which\s+is\s+now|since\s+replaced|replaced\s+by|devenue?)\b", re.IGNORECASE)
_STATUTE_LINE_RE = re.compile(r"^[ \t]*(?:\d+(?:\.\d+)*[ \t]*(?:\([\w.]+\))?[ \t]+[A-ZÀ-Ý]|\([\w.]{1,5}\)[ \t]+\S|[a-z]\)[ \t]+\S)")
_PROVISION_LINE_RE = re.compile(r"^[ \t]*(\d+(?:\.\d+)*)[ \t]*\.?[ \t]*(?:\([\w.]+\)[ \t]*)?[A-ZÀ-Ý«“\"]")
_FRENCH_LABEL_RE = re.compile(r"^\s*(?:l['’]\s*)?(?:articles?|paragraphes?|alinéas?|sous-alinéas?|art\.)\b", re.IGNORECASE)


def _law_year(ix, law) -> int | None:
    """The year the law was made: an Act's assent year, or the year in a regulation's number (SOR/98-106 -> 1998)."""
    if not law or not law.law_id or law.law_id not in ix.laws:
        return None
    a = ix.laws[law.law_id].get("a")
    if a:
        return int(a[:4])
    m = re.search(r"(?:SOR|SI)-(\d{2,4})-", law.law_id)
    if not m:
        return None
    y = int(m.group(1))
    return y if y > 1000 else (1900 + y if y > 30 else 2000 + y)


# ------------------------------------------------------------------------------------------------------------ ladder
def resolve_context(rows, text: str, decision_year: int | None = None, find=None) -> None:
    """Wave R2. Settle the generic-term and bare-number rows R1 left open, in text order (a row settled here can be the
    previous reference for the next one)."""
    ix = load_index()
    statute = sorted((r for r in rows if r.kind == "statute"), key=lambda x: (x.start, x.end, x.group_index or 0))
    spans = sorted((r.start, r.end) for r in rows)
    starts = _sentence_starts(text)
    settled: dict[int, _Law] = {}
    french = len(re.findall(r"\b(?:la|le|les|des|du)\b", text[:20000])) > len(re.findall(r"\bthe\b", text[:20000]))

    def in_quote(r) -> bool:
        """The row sits inside quoted law text: after a lead-in that ends with a colon (no numbered paragraph between), on a line
        that reads like a provision ("19 Subject to sections 21, 32 and 67"), or a French label in an English decision."""
        line0 = text.rfind("\n", 0, r.start) + 1
        m = _STATUTE_LINE_RE.match(text[line0 : r.start + 1])
        if m and not (r.paragraph_number is not None and re.match(rf"[ \t]*{r.paragraph_number}\b", text[line0 : line0 + 12])):
            return True  # (a line that starts with the paragraph's own number is the paragraph, not a quote)
        if not french and _FRENCH_LABEL_RE.match(r.text or ""):
            return True
        colon = text.rfind(":", max(0, r.start - 6000), r.start)
        if colon < 0 or not re.match(r":\s*\n", text[colon : colon + 4]) or _NUMBERED_PARA_RE.search(text[colon : r.start]):
            return False
        if find is not None:  # R3: the lead-in and the row must sit in the same paragraph ("100 The insurer ..." starts a new one)
            a, b = find(colon)[0], find(r.start)[0]
            if a is not None and b is not None and a != b:
                return False
        return True

    def quote_anchor(r) -> _Law | None:
        """R4: a bare number inside quoted law text. In an enactment a bare "section N" is a section of that enactment, so the
        number takes the law being quoted, found one of two ways, walking up the quoted block from the row:
        - a heading line that names one law ("- Patent Act", "Règlement sur la santé des animaux") above the provisions;
        - else a law reference just before the block whose section is one of the block's provision lines ("paragraph
          172(3)(a.1) of the Income Tax Act" before "172. (3) Where the Minister ...").
        The walk stops at the decision's own numbered paragraph, at a lead-in line ending with a colon, or at the top."""
        secs: set[str] = set()
        pos, start = r.start, None
        for _ in range(400):
            line0 = text.rfind("\n", 0, pos) + 1
            e = text.find("\n", line0)
            line = text[line0 : (len(text) if e < 0 else e)]
            if line0 < r.start - 40000 or _NUMBERED_PARA_RE.search("\n" + line):
                start = e + 1 if e >= 0 else line0
                break
            if line0 < r.start and re.search(r":\s*$", line) and not _PROVISION_LINE_RE.match(line):
                start = e + 1
                break  # the lead-in ("... reads as follows:")
            heads = [x for x in statute if x.start >= line0 and x.end <= line0 + len(line) and x.start < r.start and not x.provision]
            if heads and len(line.strip(" \t-–•*:.")) <= len(heads[0].text) + 15:
                m = mention(heads[0])
                law = m[1] if m is not None else None
                if law is None or not law.law_id or not _label_ok(law, r) or _fits(ix, law, r) is not True or act_after(law, r):
                    return None
                return law  # the heading over the quoted provisions names the law
            m = _PROVISION_LINE_RE.match(line)
            if m and line0 < r.end:
                if _paragraph_start(line0, m.group(1)) or (find is None and r.paragraph_number is not None and m.group(1) == str(r.paragraph_number)):
                    start = line0
                    break  # "21 The authority ...": the decision's own paragraph number, not a provision
                secs.add(m.group(1))
            if line0 == 0:
                start = 0
                break
            pos = line0 - 1
        if not secs or start is None:
            return None
        found: dict[str, _Law] = {}
        for x in statute:
            if x.start >= start:
                break
            if x.start < start - 3000 or not x.provision:
                continue
            xm = re.match(r"\d+(?:\.\d+)*", x.provision)
            if not xm or xm.group(0) not in secs or in_quote(x):
                continue
            mm = mention(x)
            if mm is None or mm[1] is None or mm[0] == "ref":
                continue  # only a reference that names its law: a bare number resolved by context may be wrong
            found[mm[1].law_id or mm[0]] = mm[1]
        if len(found) != 1:
            return None
        law = next(iter(found.values()))
        return law if law.law_id and _label_ok(law, r) and _fits(ix, law, r) is True and not act_after(law, r) else None

    def act_after(law: _Law, r) -> bool:
        """"section 19 or subsection 21(3) or 22(5) of the Act" quoted from regulations: the number is the Act's, not the quote's."""
        tail = re.split(r"[.;:\n]", text[r.end : r.end + 120], maxsplit=1)[0]
        return law.kind == "reg" and bool(re.search(r"\b(?:of|under)\s+(?:the|that|this)\s+Act\b|\bde\s+la\s+Loi\b", tail))

    def _paragraph_start(line0: int, number: str) -> bool:
        if find is None:
            return False
        _idx, num, ps, _pe = find(line0)
        return num is not None and str(num) == number and ps is not None and abs(ps - line0) < 8

    # what each row is: a law name (settled or not), a generic term, or a bare number
    info = {}
    info_tail: dict[int, bool] = {}
    for r in statute:
        words = act_words(r.text)
        if not words and r.provision:
            words = words_after(text, r.end)
            info_tail[id(r)] = bool(words)
        if "inside_case_name" in r.flags:
            info[id(r)] = ("skip", words)
        elif not words:
            info[id(r)] = ("bare", "")
        elif words.strip("\"“”'‘’«» ").lower() in _GENERIC_TERMS and _term_kind(words.strip("\"“”'‘’«» ")) is not None:
            info[id(r)] = ("generic", words.strip("\"“”'‘’«» "))
        else:
            info[id(r)] = ("name", words)

    def mention(r) -> tuple[str, _Law | None] | None:
        """(key, law) for a row that names a law; generic terms count once settled, and as unknown before that."""
        what, words = info[id(r)]
        if what == "skip" or what == "bare":
            law = _law_of(ix, r, words, settled) if what == "bare" else None
            return None if law is None else ("ref", law)
        law = _law_of(ix, r, words, settled)
        if law is not None and not any(f in r.flags for f in _HELD_FOR_SHAPE if f != "two_instruments_in_span"):
            return (law.key, law)
        return ("u:" + _norm(words), None)

    def outside_rows(a: int, b: int) -> str:
        """The text between a and b with every row's own words taken out."""
        out, pos = [], a
        k = bisect.bisect_left(spans, (a, -1))
        while k > 0 and spans[k - 1][1] > a:
            k -= 1
        for s, e in spans[k:]:
            if s >= b:
                break
            if e <= pos:
                continue
            if s > pos:
                out.append(text[pos:s])
            pos = max(pos, e)
        if pos < b:
            out.append(text[pos:b])
        return " ".join(out)

    def names_between(a: int, b: int, exclude=None) -> list[tuple[str, _Law | None]]:
        got = []
        for x in statute:
            if x is exclude or x.end <= a or x.start >= b:
                continue
            m = mention(x)
            if m is not None and m[0] != "ref":
                got.append(m)
        return got

    def one_law(found) -> _Law | None:
        keys = {k for k, _ in found}
        if len(keys) != 1:
            return None
        law = found[0][1]
        return law  # None when the one name is not settled

    def only_fit(r, kind: str | None) -> _Law | None:
        """Of the laws named before this row (of `kind`, when given), the only one that has the section in today's text.
        None when two fit, none fits, or a law named earlier cannot be checked (a provincial or unknown law could be it)."""
        if not r.provision:
            return None
        laws: dict[str, _Law | None] = {}
        for x in statute:
            if x.start >= r.start:
                break
            m = mention(x)
            if m is None or m[0] == "ref" or (m[0].startswith("u:") and info[id(x)][0] == "generic"):
                continue
            if kind is not None and m[1] is not None and m[1].kind not in (kind, "other"):
                continue
            laws.setdefault(m[0], m[1])
        fit = []
        for key, law in laws.items():
            if law is None:
                return None
            if not _label_ok(law, r):
                continue
            ok = _fits(ix, law, r)
            if ok is None:
                return None
            if ok:
                fit.append(law)
        return fit[0] if len(fit) == 1 else None

    def anchored(r, kind: str | None) -> _Law | None:
        """R3, Daniel's steer (laws named earlier, like anchored short forms): of the laws named in this paragraph and the two
        before it (of `kind`, when given), the only one that has the section. A law there that cannot be checked (provincial,
        unknown) stops it, and so does a second law that has the section."""
        if not r.provision or r.paragraph_index is None:
            return None
        laws: dict[str, _Law | None] = {}
        for x in statute:
            if x.start >= r.start:
                break
            if x.paragraph_index is None or x.paragraph_index < r.paragraph_index - 2:
                continue
            m = mention(x)
            if m is None or m[0] == "ref" or (m[0].startswith("u:") and info[id(x)][0] == "generic"):
                continue
            laws.setdefault(m[0], m[1])
        fit = []
        for law in laws.values():
            if law is None:
                return None
            if kind is not None and law.kind not in (kind, "other"):
                continue
            if not _label_ok(law, r):
                continue
            ok = _fits(ix, law, r)
            if ok is None:
                return None
            if ok:
                fit.append(law)
        return fit[0] if len(fit) == 1 else None

    regs_named = {}
    for x in statute:
        m = mention(x)
        if m is not None and m[1] is not None and m[1].kind == "reg" and m[1].law_id:
            regs_named[m[0]] = m[1]
    regs_word = bool(re.search(r"\bRegulations\b|\bIRPR\b|\bRèglement\b", text))

    def regulations_clash(law: _Law, r) -> bool:
        """An Act chosen for a bare number while a regulation the decision names (or IRPR, when IRPA is chosen and the decision
        speaks of the Regulations) has that section too."""
        if law.kind != "act":
            return False
        regs = dict(regs_named)
        if law.law_id == "acts/I-2.5" and regs_word:
            regs["regulations/SOR-2002-227"] = _Law("regulations/SOR-2002-227", "regulations/SOR-2002-227", None, None, "reg", "Immigration and Refugee Protection Regulations")
        sec = re.match(r"\d+(?:\.\d+)*", r.provision or "")
        # the section number alone: a subsection the regulation had then may be gone from today's text (IRPR 78(4))
        return bool(sec) and any(g.law_id in ix.laws and sec.group(0) in ix.laws[g.law_id]["s"] for g in regs.values())

    for i, r in enumerate(statute):
        what, words = info[id(r)]
        if what == "name" and info_tail.get(id(r)) and not (r.result_rule or "").startswith(("R1_", "R2_", "R3_")):
            _unresolved(r, "R2_name_not_resolved")  # "Section 39 of [VRABA]": the words after name a law the lists do not hold
            continue
        if what not in ("bare", "generic"):
            continue
        if (r.result_rule or "").startswith(("R1_", "R2_", "R3_")):
            continue  # R1 settled it (a definition, a section right after a title, words after the number)
        if any(f in r.flags for f in _HELD) or (what == "bare" and _not_a_section(r, text)):
            _unresolved(r, "R2_held")
            continue
        if _OLD_RULE_BEFORE_RE.search(text[max(0, r.start - 30) : r.start]) or _OLD_RULE_AFTER_RE.match(text[r.end : r.end + 40]):
            _unresolved(r, "R2_earlier_version")  # "what was Rule 419", "previously Rule 332", "Rule 5 (now Rule 4)"
            continue
        quoted = in_quote(r)

        if what == "generic":
            kind = _term_kind(words)
            before = []
            for x in statute:
                if x.start >= r.start:
                    break
                m = mention(x)
                if m is None or m[0] == "ref" or m[0].startswith("u:") and info[id(x)][0] == "generic":
                    continue
                if m[0] in PROCEDURAL and kind != "rules":
                    continue
                if m[1] is None or m[1].kind in (kind, "other"):
                    before.append(m)
            law = one_law(before)
            if law is None:
                law = only_fit(r, kind)  # several laws of that kind named earlier: the one that has this section
                rule_g = "context:act_fit"
                if law is None or (kind == "rules" and not law.law_id):
                    _unresolved(r, "R2_no_single_law")
                    continue
                _apply(r, law, rule_g)
                settled[id(r)] = law
                continue
            ok = _fits(ix, law, r)
            if ok is False:
                _unresolved(r, "R2_section_not_in_law", (law.law_id,) if law.law_id else ())
            elif kind == "rules" and not law.law_id:
                _unresolved(r, "R2_rules_not_checkable")  # "Rule 215 of the Rules" after a provincial rules name: the Federal Courts Rules are never named
            else:
                _apply(r, law, "context:act")
                settled[id(r)] = law
            continue

        # bare number: the ladder
        chosen, rule = None, None
        s0, s1 = _sentence(starts, len(text), r.start)
        # 1. the same sentence names one law (and no other law word sits in it outside the rows)
        found = names_between(s0, r.start, exclude=r)
        later = names_between(r.end, s1, exclude=r)
        if quoted:
            found = []  # quoted law text: only the lead-in (rule 2) can say which law it is
        elif later and {k for k, _ in later} - {k for k, _ in found}:
            _unresolved(r, "R2_law_named_after")  # "section 46 ... section 11 of the Interpretation Act": the later name is another reference
            continue
        if found and not _INSTRUMENT_WORD_RE.search(outside_rows(s0, s1)):
            chosen, rule = one_law(found), "context:1"
            if chosen is not None and not _label_ok(chosen, r):
                _unresolved(r, "R2_no_rule")  # "rule 5" in a sentence that names an Act: some other instrument
                continue
            if chosen is None:
                _unresolved(r, "R2_sentence_names_other_laws" if len({k for k, _ in found}) > 1 else "R2_no_rule")
                continue
        elif not quoted and _INSTRUMENT_WORD_RE.search(outside_rows(s0, s1)):
            _unresolved(r, "R2_sentence_names_other_laws")  # "Section 7 matters under the Charter": a law named without a row
            continue
        # 2. inside a quoted provision whose lead-in names one law
        if chosen is None:
            colon = text.rfind(":", max(0, r.start - 6000), s0 + 1)
            if colon >= 0 and re.match(r":\s*\n", text[colon : colon + 4]) and not _NUMBERED_PARA_RE.search(text[colon : r.start]):
                l0, _l1 = _sentence(starts, len(text), colon)
                lead = text[l0 : colon + 1]
                if _LEAD_IN_VERB_RE.search(lead) and not _INSTRUMENT_WORD_RE.search(outside_rows(colon, r.start)):
                    lead_found = names_between(l0, colon + 1)
                    inside = names_between(colon, r.start)
                    law = one_law(lead_found) if lead_found and not inside else None
                    if _label_ok(law, r):
                        chosen, rule = law, "context:2"
        # 3. the previous law reference in the same paragraph is resolved, nothing named between
        if chosen is None and quoted:
            law = quote_anchor(r)
            if law is not None:
                chosen, rule = law, "context:quote"
        if chosen is None and quoted:
            _unresolved(r, "R2_inside_quoted_text")  # a quote whose lead-in does not name one law
            continue
        if chosen is None and r.paragraph_index is not None:
            prev = None
            for x in reversed(statute[:i]):
                if x.end > r.start and x.start != r.start:
                    continue
                if info[id(x)][0] == "skip":
                    continue
                prev = x
                break
            if prev is not None and prev.paragraph_index == r.paragraph_index:
                law = _law_of(ix, prev, info[id(prev)][1], settled)
                gap = outside_rows(prev.end, r.start) if prev.end <= r.start else ""
                if _label_ok(law, r) and not _INSTRUMENT_WORD_RE.search(gap) and not re.search(r":\s*\n", gap):
                    chosen, rule = law, "context:3"
        # 4. the decision names one substantive law
        if chosen is None:
            every = [m for x in statute if (m := mention(x)) is not None and m[0] != "ref" and not (m[0].startswith("u:") and info[id(x)][0] == "generic")]
            if _label_kind(r) == "rule":  # "rule 81": the one set of rules the decision names, procedural ones included
                subst = [m for m in every if m[1] is None or m[1].kind == "rules"]
            else:
                subst = [m for m in every if m[0] not in PROCEDURAL]
            law = one_law(subst)
            if _label_ok(law, r):
                clash = False
                for k in {m[0] for m in every if m[0] in PROCEDURAL} - {law.key}:
                    other = next(m[1] for m in every if m[0] == k)
                    if other is not None and _fits(ix, other, r) is True:
                        clash = True  # "section 7" in a decision that also names the Charter
                if not clash:
                    chosen, rule = law, "context:4"
        # 5. of the laws named earlier in the decision, only one has this section (and none could have it unseen)
        if chosen is None:
            law = only_fit(r, None)
            if law is not None:
                chosen, rule = law, "context:5"
        # (R3) "s. 7 rights", "not justified under s. 1": the Charter's shape, when the decision names the Charter
        if (chosen is None or chosen.key != CHARTER) and _charter_shape(r, text):
            ch = next((m[1] for x in statute if (m := mention(x)) is not None and m[0] == CHARTER and m[1] is not None), None)
            if ch is not None:
                chosen, rule = ch, "context:charter"
        # 6. (R3) of the laws named in this paragraph and the two before, the only one that has the section
        if chosen is None:
            law = anchored(r, None)
            if law is not None and law.key == CHARTER:
                law = None  # the Charter only by its shape (context:charter): a Charter mention nearby is not enough (TEST_13 n=30)
            if law is not None and law.kind == "reg" and any(
                m[1] is not None and m[1].kind == "act" and _fits(ix, m[1], r) is True
                for x in statute
                if (m := mention(x)) is not None and m[0] != "ref"
            ):
                law = None  # a regulation named nearby while an Act the decision names has the section (IRPR pinpoint near IRPA s. 97)
            if law is not None:
                chosen, rule = law, "context:6"
        if chosen is None:
            _unresolved(r, "R2_no_rule")
            continue
        if not french and _label_kind(r) == "article" and chosen.kind in ("act", "reg", "rules") and rule != "context:2":
            _unresolved(r, "R2_article_not_a_section")  # "Article 1 C(5)": a treaty's or a code's article, not an Act's section
            continue
        ly = _law_year(ix, chosen)
        if decision_year and ly and ly > decision_year:
            _unresolved(r, "R2_earlier_version")  # the law was made after the decision: the decision means an earlier one
            continue
        ok = _fits(ix, chosen, r)
        if ok is False:
            _unresolved(r, "R2_section_not_in_law", (chosen.law_id,) if chosen.law_id else ())
        elif _label_kind(r) == "rule" and not chosen.law_id:
            _unresolved(r, "R2_rules_not_checkable")
        elif rule != "context:1" and regulations_clash(chosen, r):
            _unresolved(r, "R2_act_or_regulations")  # "s. 78(4)" in a points decision: IRPA and IRPR both have it
        elif chosen.key != CHARTER and _charter_shape(r, text):
            _unresolved(r, "R2_charter_shape")  # "the s. 7 rights of staff": the Charter's section, whatever law the sentence names
        else:
            _apply(r, chosen, rule)
            settled[id(r)] = chosen


# ---- section thread and library habit (0.14.0): a last pass over the rows the ladder left unresolved -------------------

# Left alone on purpose: the row's own words already say it belongs elsewhere or is not a plain section of a current law.
_THREAD_SKIP = ("R2_charter_shape", "R2_earlier_version", "R2_article_not_a_section", "R2_held")
# A Charter-shaped row ("ss 24(1) analysis") is left to the thread only when the decision never names the Charter
# anywhere: then the Charter reading has nothing to stand on and the decision's own tie ("s. 24 of the IRPA") decides
# (case 75780, paragraph 13). The habit never takes such a row.
_CHARTER_WORD_RE = re.compile(r"Charter|Charte\b", re.IGNORECASE)
# Words beside the number that point to another instrument (blind reads W1 and W2): never overridden by the thread.
_ELSEWHERE_AFTER_RE = re.compile(
    r"^\s*(?:\([\w.]+\)\s*)*(?:,?\s*(?:and|or|et|ou)\s+[\w.()]+\s*)*,?\s*(?:of|de|du)\s+(?:the\s+|la\s+|l['’]\s*)?"
    r"(?:Canadian\s+)?(?:Charter|Charte|Convention|Protocol|former|ancien|old|previous|said\s+Act|same\s+Act|that\s+Act|m[eê]me\s+loi|"
    r"dite\s+loi|ladite\s+loi|cette\s+loi|Part\b|partie\b|Division\b)",
    re.IGNORECASE,
)
_ELSEWHERE_BEFORE_RE = re.compile(
    r"(?:\b(?:former|formerly|ancien(?:ne)?|old|previous)\s+(?:the\s+)?|(?:19|20)\d\d,\s*(?:ch?\.|chap\.?)\s*[\w.\-‑]+,\s*|\b(?:de\s+)?la\s+)$",
    re.IGNORECASE,
)


# A number that belongs to a document that is not a law, or to a treaty named right after it: "paragraphs 12a, 14a of the
# Allen Report" (glued-letter read, item 47), "Section 8.5 of the Immigration Manual" (former-Act read, item 21),
# "articles 6 et 7 du Statut de Rome" (blind read W3, item 108). Up to four words may sit between "of the" and the
# document word, capitalised and not a law word. A reference that names the Federal Child Support Guidelines is resolved by the ladder
# by name and never reaches an inferring rule; a bare number "of the Guidelines" is left without a law on purpose; the two Acts with "Statute" in the title are spared.
_OTHER_DOCUMENT_AFTER_RE = re.compile(
    # more numbers of the same list: ", 14a, 21a", " et 7", " et du paragraphe 2 de l'article 8"
    r"^\s*(?:\([\w.]+\)\s*)*"
    r"(?:,?\s*(?:(?:and|or|et|ou|to|à|au|aux|of|de|du|des)\s+){0,2}(?:l['’]\s*)?(?:(?:paragraphe?s?|articles?|sections?|alinéas?)\s+)?\(?\d[\w.()]*\s*){0,6}"
    r",?\s*(?:of|in|from|de|du|des|dans)\s+(?:the\s+|la\s+|le\s+|les\s+|l['’]\s*)?"
    # up to three capitalised name words ("Allen", "Immigration", "Rome"), never a word that names a law
    r"(?-i:(?:(?!Act\b|Loi\b|Regulations?\b|Règlement\b|Rules?\b|Règles\b|Code\b|Charter\b|Charte\b)[A-ZÀ-Ý][\w'’.\-]*\s+){0,3})"
    r"(?:Reports?|Rapports?|Manuals?|Manuels?|Guidelines?|Guides?|Lignes\s+directrices|Directives?|Handbook|Bulletins?|"
    r"(?-i:Statute(?!\s+(?:Revision|Law))|Statut\b))\b",  # capital S only: "the statute" is the Act itself
    re.IGNORECASE,
)


def other_document_after(after: str) -> bool:
    """True when the words right after a section number say it belongs to a report, manual, guideline or a named
    Statute (Rome Statute), not to a law the context could supply. Shared by every rule that infers a law for a bare
    number (section thread, library habit, quoted wording; the link step may call it too). It only ever stops an
    inferred link: a row the ladder resolved by name is never passed here."""
    return bool(_OTHER_DOCUMENT_AFTER_RE.match(after[:110]))


# ---- the words after the number name a different law (blind read T4, 2026-12-03: 10 of its 14 wrong laws) ----------
_NAME_WORD = r"(?:[A-ZÀ-Ý0-9][\w'’.\-]*|of|and|for|the|on|to|de|des|du|la|le|les|sur|et|l['’]\w+|d['’]\w+)"
_OTHER_NAME_AFTER_RE = re.compile(
    r"^\s*(?:\([\w.]+\)\s*)*"
    r"(?:,?\s*(?:(?:and|or|et|ou|to|à|au|aux)\s+)?(?:(?:paragraphe?s?|articles?|sections?|subsections?|alinéas?|ss?\.|para\.)\s*)?\(?\d[\w.()]*\s*){0,6}"
    r",?\s*(?:of|under|de|du|des)\s+(?:the\s+|la\s+|le\s+|les\s+|l['’]\s*)?"
    r"(?P<name>(?:[A-ZÀ-Ý0-9][\w'’.\-]*)(?:,?\s+" + _NAME_WORD + r"){0,9})"
)
_NAME_KIND_RE = re.compile(r"\b(Regulations?|R[èe]glements?|Rules|R[èe]gles|Act|Loi|Code|Convention|Protocol|Ordinance|Tariff)\b")
_NAME_SMALL = {"of", "and", "for", "the", "in", "on", "to", "de", "des", "du", "la", "le", "les", "sur", "et", "an", "a", "respecting"}
_NAME_GENERIC = {"act", "loi", "regulations", "regulation", "règlement", "reglement", "rules", "règles", "regles", "code"}
_LABEL_HEAD_RE = re.compile(r"\s*(?:[A-Za-zéèàç.]+\s+)?\(?\d[\w.()]*")


def _name_words(s: str) -> list[str]:
    return [w for w in re.findall(r"[A-Za-zÀ-ÿ]+|\d{4}", s) if w.lower() not in _NAME_SMALL]


def names_other_instrument(tail: str, law_id: str | None, titles) -> str | None:
    """Why the words after a section number name an instrument that is not the law about to be inferred, or None.

    ``tail`` is what follows the number: the rest of the reference's own words, then the text after it ("of the
    Regulations", "of the PLTA", "of the 1947 Act", "of the National Transportation Act, 1987"). ``titles`` are the
    inferred law's titles (English, French). It answers a reason when: the words say Regulations or Rules and the
    inferred law is an Act; they say "the Act" and it is a regulation; they give a year or name words the titles do not
    hold; they give initials that are not the titles' initials; they say Code, Convention, Protocol, Ordinance or
    Tariff and no title holds that word. It only ever stops an inferred link, and it is conservative: a misspelt name
    of the right law ("IPRA", "Canadian Criminal Code") also stops it."""
    m = _OTHER_NAME_AFTER_RE.match((tail or "")[:170])
    if not m:
        return None
    name = m.group("name")
    k = _NAME_KIND_RE.search(name)
    if k:
        year = re.match(r",?\s*(?:19|20)\d\d\b", name[k.end() :])
        name = name[: k.end()] + (year.group(0) if year else "")
    else:
        first = name.split()[0].strip(".,")
        if not re.fullmatch(r"[A-Z]{3,8}", first):
            return None
        name = first
    titles = [t for t in (titles or ()) if t]
    if not k:
        for t in titles:
            if name == "".join(w[0] for w in _name_words(t) if w[0].isupper()):
                return None
        return "initials:" + name
    kind = k.group(1).lower()
    is_regulation = (law_id or "").startswith("regulations/")
    if kind.startswith(("regul", "règl", "regl", "rule", "règle", "regle")) and (law_id or "").startswith("acts/"):
        return "regulations_not_act:" + name
    if kind in ("act", "loi") and is_regulation:
        return "act_not_regulations:" + name
    joined = " | ".join(titles).lower()
    if kind in ("code", "convention", "protocol", "ordinance", "tariff") and kind not in joined:
        return "other_kind:" + name
    have = {w.lower() for w in _name_words(joined)}
    if titles and any(w.lower() not in have for w in _name_words(name) if w.lower() not in _NAME_GENERIC):
        return "other_name:" + name
    return None


def _tail_of(r, text: str) -> str:
    own = r.text or ""
    m = _LABEL_HEAD_RE.match(own)
    return (own[m.end() :] if m else "") + text[r.end : r.end + 170]


def _points_elsewhere(r, text: str) -> bool:
    before, after = text[max(0, r.start - 40) : r.start], text[r.end : r.end + 90]
    if _ELSEWHERE_AFTER_RE.match(after) or other_document_after(after):
        return True
    m = _ELSEWHERE_BEFORE_RE.search(before)
    if not m:
        return False
    if re.search(r"la\s+$", m.group(0), re.IGNORECASE):  # French "la section 2 de la partie 9" is a Division
        return bool(re.match(r"\s*section\b", r.text or "", re.IGNORECASE))
    return True


def resolve_thread(rows, text: str, court: str | None = None) -> None:
    """Section thread, then library habit (law_thread.py), for statute rows still unresolved after the ladder. A row
    takes a law only at the thread's tight grades or when the habit agrees with the only fitting named law; the row's
    fields are copied from a row of the same decision that names that law. Never reads beyond the rows and the words
    beside the number, never changes a settled row."""
    from . import law_thread

    ix = load_index()
    fit = law_thread.index_fit(ix)
    habit = law_thread.load_habit()
    statute = [r for r in rows if r.kind == "statute"]
    views = [
        {"text": r.text, "provision": r.provision, "result": r.result, "law_id": r.law_id, "instrument_key": r.instrument_key, "normalized": r.normalized}
        for r in statute
    ]
    from .constitution import _OTHER_CHARTER

    for r, v in zip(statute, views):
        # a row keyed to the federal Charter whose own words name the Quebec Charter or a provincial rights code
        # (blind read C1, item 61) carries the wrong key: it ties nothing and gives its key to nothing
        if r.instrument_key != CHARTER:
            continue
        own = r.text or ""
        after = "" if re.search(r"Canadian\s+Charter|Charte\s+canadienne", own, re.IGNORECASE) else text[r.end : r.end + 45]
        if "province_in_title" in (r.result_rule or "") or _OTHER_CHARTER.search(own) or _OTHER_CHARTER.search(after):
            v["result"] = "unresolved"
    donor: dict[str, object] = {}
    for r, v in zip(statute, views):
        key = law_thread.law_key(v)
        if key and key not in donor:
            donor[key] = r
    no_charter = not _CHARTER_WORD_RE.search(text) and not any(r.instrument_key == CHARTER for r in statute)
    todo = [
        (r, v)
        for r, v in zip(statute, views)
        if r.result == "unresolved"
        and r.provision
        and (r.result_rule not in _THREAD_SKIP or (r.result_rule == "R2_charter_shape" and no_charter))
        and not _points_elsewhere(r, text)
    ]
    for r, v in todo:  # decided against the rows as the ladder left them: one thread row never ties another
        got = law_thread.thread_law(v, views, fit)
        law_key, rule = (got.law, "context:thread") if got.assign else (None, None)
        if law_key is None and got.grade == "none" and r.result_rule != "R2_charter_shape":
            law_key, rule = law_thread.habit_law(v, views, fit, habit, court), "context:habit"
        src = donor.get(law_key) if law_key else None
        if src is None:
            continue
        law = _law_of(ix, src, src.text or "")
        if law is None or not _label_ok(law, r):
            continue
        entry = ix.laws.get(law.law_id or "") or {}
        if names_other_instrument(_tail_of(r, text), law.law_id, (entry.get("t"), entry.get("tf")) if entry else (law.title,)):
            continue  # "87(3) of the Regulations" is not the Act, "of the PLTA" is not these Regulations (blind read T4)
        title = law_thread._TRAILING_PROVISION.sub("", src.normalized or "").strip()
        if title:
            law.title = title  # the law as the naming row normalised it, not that row's own words
        _apply(r, law, rule)
        r.instrument_key = src.instrument_key  # keep the key of laws that have no Justice id (Charter, repealed Acts)
