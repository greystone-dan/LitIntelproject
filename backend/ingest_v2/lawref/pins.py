"""Find every cited section, rule, article or paragraph: "ss. 34, 35(1)(a) to (c) and 37 of", "Rule 369", "97(1)(b)(ii) of the IRPA".

One Group is one label with everything it lists; every member of a list becomes its own Pin with a full address ("(b)" after "36(1)(a)"
becomes 36(1)(b)). Offline, no law knowledge here: reader.py decides which law a group belongs to.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_L = r"(?:(?<![\w./-])|(?<=[A-Za-z\d)]\.)(?=(?:Subs|S)ections? \d|Rules? \d)|(?<=\bpost-)|(?<=\bpre-)|(?<=\n-))(?<!& )"  # "of the FAA.Subsection 295(3)": a lost space
LABELS = {
    "section": r"(?:[Ss]ub-?[ ]?[Ss]ections?|(?<![\w-])[Ss]-ss?\.|SUB-?SECTIONS?|[Ss]ections?|SECTIONS?|[Ss]ubsecs?\.?|[Ss]ub-?ss?\.|[Ss]ub-?ss|[Ss]ecs?\.|[Ss]ec|(?<!')ss?\.|(?<!')ss?(?=[ \n]?\d)|S\.(?=[ ]?\d+(?:\.\d+)?[ ]?(?:[(,]|(?:is|of|was|provides?|reads|does|and|has|which|states|deals|applies|also|must|now|says|enacts|to|Charter)\b))|S[Ss]\.|§§?)",
    "paragraph": r"(?:[Ss]ub-?[ ]?[Pp]aragraphs?|[Pp]aragraphe?s?|PARAGRAPHE?S?|[Ss]ub-?[Pp]aras?\.?|[Pp]aras?\.?|[Ss]ub-?[Cc]lauses?|[Cc]lauses?|[Pp]ars?\.|sous-paragraphes?)",
    "alinea": r"(?:(?:sous-)?[Aa]lin[ée]as?|al\.)",
    "rule": r"(?:[Rr]ules?|RULES?|(?<!L\. )(?<!L\.)(?<!\w\. )(?<!\d )(?<!S\. C )[Rr]r?\.|r(?=[ ]\d)|[Rr][èe]gles?)",
    "article": r"(?:[Aa]rticles?|ARTICLES?|[Aa]rts?\.|[Aa]rts?(?=[ ]\d))",
    "regulation": r"(?:[Rr]egulations?|[Rr]egs?\.?)",
}
_SUBW = r"(?:\d{1,3}(?:\.\d{1,3})?|[a-z]{1,2}(?:\.\d{1,3})?|[A-Z]{1,2}(?:\.\d{1,3})?|[ivx]{1,6}(?:\.\d{1,2})?|[IVX]{1,5}(?:\.\d{1,2})?|[a-z]{3})"
SUB = r"\([ ]?" + _SUBW + r"[ ]?\)"
_TIGHT = r"(?:" + SUB + r")"
_LOOSE = r"(?:[ ]\([ ]?(?:\d{1,3}(?:\.\d{1,2})?|[a-z](?:\.\d{1,2})?|[A-Z]|[ivx]{1,5}|([a-z])\1?)[ ]?\))"
_FR = r"(?:(?<=[\d)])[ ]?[a-z]{1,2}(?:\.\d{1,2})?\)(?!\w))"
SUBS = r"(?:" + _TIGHT + r"|" + _FR + r"|[ ]\([ ]?(?:\d{1,3}(?:\.\d{1,2})?|[a-hj-z](?:\.\d{1,2})?|[A-Z]|[ivx]{1,5}|aa|bb|cc|dd|ee)[ ]?\))"
NUM = r"\d{1,4}(?:\.\d{1,5}){0,3}(?:[A-Z]{1,2}(?![A-Za-z])|[a-z](?![A-Za-z0-9)]))?"
ROMAN = r"[IVXL]{1,6}(?:\.\d+)?(?![A-Za-z])"
PIN = NUM + SUBS + r"*"

_PIN = re.compile(r"(" + NUM + r")(?:\.(?=\([a-z\d]{1,3}\)))?((?:" + SUBS + r")*)")
_HYPH = re.compile(r"(\d{1,4}-\d{1,3}(?:\.\d{1,3})?)((?:" + SUBS + r")*)(?![\d-])")
_ROMAN = re.compile(r"(" + ROMAN + r")((?:" + SUBS + r")*)")
_SUBS = re.compile(r"((?:" + SUBS + r")+)")
_FR_MEMBER = re.compile(r"([a-z]{1,2}(?:\.\d{1,2})?)\)(?!\w)")
_ONE_SUB = re.compile(r"\(?[ ]?([^() ]+)[ ]?\)")
_LABEL = re.compile("|".join(f"(?P<{k}>{_L}{v})" for k, v in LABELS.items()) + r"(?![A-Za-zéè])")
_ANY_LABEL = r"(?:" + "|".join(LABELS.values()) + r")"
_AFTER_LABEL = re.compile(r"(?:[ ]{0,2}\n?|[ ]?(?:nos?\.?|numbers?)[ ])(?:[RA](?=\d{1,3}(?:\.\d+)?\())?(?=[\d(IVXL])")  # "paragraph R216(1)(b) of the IRPR"
_SEP = re.compile(
    r"(?:[ ]\"[^\"\n]{1,60}\"(?:, \"[^\"\n]{1,60}\")*)?(?:[,;] (?:Parts?|Divisions?) [IVXLC\d.]+(?=[,;] ))*[ ]?(?:(?P<range>(?:to|through|à|au|until|up to|down to|-)(?=[ (\d])|-(?=\d))|(?P<list>,[ ]?and(?:/or)?|,[ ]?or|,[ ]?et|,[ ]?ou|and/or|and also|and|or|nor|as well as|&|et|ou|,|;|/|\+|plus))[ \n]?"
    r"(?:(?:the |to |aux? |à l'|de l'|du |des |l'|also |even |then |possibly |in particular |both |alternatively )?(?P<again>" + _ANY_LABEL + r")[ ]?)?(?=[(\d]|[a-z]{1,2}\)(?!\w))"
)
_NOT_SECTION = re.compile(
    r"[ ]?(?:-(?=\w)|(?:st|nd|rd|th|er|e|ième)\b|%|(?:per ?cent|percent|pour cent|million|billion|thousand|hundred|dozen|dollars?|cents?|times|days?|weeks?|months?|years?|hours?|minutes?|jours?|mois|ans|années?|heures?|persons?|people|children|"
    r"witnesses|members|employees|applicants?|respondents?|appellants?|others?|more|pages?|cases|of (?:them|these|those|which|whom|\d{4})|a\.m|p\.m|km|kg|metres|feet|inches|acres|miles|months'|days'|years'|"
    r"Henry|Hen\.|Geo|Vic|V\.,? ?(?:c|ch)\b|& \d{1,2} (?:V\b|Vic|Geo|Edw|Eliz|Will|Wm)|Edw|Eliz|Will\.|Wm\.|Car\.|Anne|Jac\.|Ric|January|February|March|April|May \d|June|July|August|September|October|November|December|janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre|"
    r"F\.? ?C\.?|FCA|FCT|SCC|SCR|S\. ?C\. ?R|FC\b|CanLII|C\.C\.C|D\.L\.R|N\.R|F\.T\.R|O\.R|W\.W\.R|Imm\. ?L|A\.C\.W\.S|O\.J|ONCA|BCCA|ABCA|QCCA|QCCS|QCTDP|TCC|CHRT|NSCA|MBCA|SKCA|A\.C\.|U\. ?S\.)\b|,\d{3}\b|\d|/\d{4}|\$)"
)


@dataclass
class Pin:
    address: str  # "36(1)(a)"; "" is never used
    start: int
    end: int
    to: str | None = None  # last address of a range that starts here
    part_of_range: bool = False


@dataclass
class Group:
    start: int
    end: int
    label: str  # section, paragraph, alinea, rule, article, regulation, bare
    plural: bool
    pins: list[Pin] = field(default_factory=list)
    weak: bool = False  # needs a law beside it to count as a law reference ("paragraph 34", "97(1)")
    subs_only: bool = False  # "paragraph (b)": its section is named elsewhere
    label_text: str = ""


def _norm_num(n: str) -> str:
    return n


def _short_range(a: str, b: str) -> bool:
    """"sections 496-7" is 496 to 497."""
    return a.isdigit() and b.isdigit() and len(b) < len(a) and int(b) > int(a[-len(b):])


def _hyphenated(h: re.Match, singular: bool) -> bool:
    """"3-1(1)(hh)" and "1112-1" are one number; "34-37" is a range."""
    a, b = h.group(1).split("-")
    if not h.group(2) and _short_range(a, b):
        return False
    return float(b) < float(a) or singular and bool(h.group(2)) and int(a) < 30


def subs_of(s: str) -> list[str]:
    return [m.group(1) for m in _ONE_SUB.finditer(s)]


def address(num: str, subs: list[str]) -> str:
    return num + "".join(f"({x})" for x in subs)


def _type(x: str) -> str:
    b = x.split(".")[0]
    if b.isdigit():
        return "d"
    if re.fullmatch(r"[ivx]+", b):
        return "r" if len(b) > 1 else "rl"  # i, v, x are both a letter and a roman number
    if re.fullmatch(r"[IVX]+", b):
        return "R" if len(b) > 1 else "RU"
    return "l" if b.islower() else "u"


def _same_level(prev: str, new: str, before: str | None) -> bool:
    a, b = _type(prev), _type(new)
    if a == b:
        return True
    fam = {"d": "d", "l": "l", "u": "u"}
    if b == "rl":  # (i) after (ii)/(h)
        return a == "r" or (a == "l" and prev[:1] in ("h", "u", "w", "j", "k")) or a == "rl"
    if b == "r":
        return a in ("rl", "r")
    if b == "l":
        return a == "rl" and before is not None and False or (a == "rl" and before in (None, "d"))
    if b in ("RU", "R", "u"):
        return a in ("RU", "R", "u")
    return fam.get(a) == fam.get(b, "?")


def inherit(num: str, prev: list[str], new: list[str]) -> list[str]:
    """Address parts of a list member printed as "(b)" or "(2)(a)" after num + prev."""
    if not prev:
        return new
    for i in range(len(prev) - 1, -1, -1):
        if _same_level(prev[i], new[0], _type(prev[i - 1]) if i else None):
            return prev[:i] + new
    if _type(new[0]) == "d":
        return new
    return prev + new


_VERB_OK = re.compile(r"[ ]?(?:of|to|and|or|,|;|\.|\)|:|\]|\n|$|-|under|in|is|are|was|were|which|that|as|does|do|did|has|have|apply|applies|because|for|with|by|on|from|above|below|supra|when|where|if|but|du|de|des|et|ou|à|[A-Z(\"'])")


def _member(t: str, p: int, prev_num: str, prev_subs: list[str], rule_like: bool, plural: bool, sep: str, prev_end: int = 0) -> tuple[str, list[str], int] | None:
    m = _SUBS.match(t, p)
    if m:
        if sep.strip() in (",", ";") and not _VERB_OK.match(t, m.end()):
            return None
        if re.match(r"[ ]?(?:the|a|an|whether|he|she|it)\b", t[m.end():m.end() + 9]):
            return None
        return prev_num, inherit(prev_num, prev_subs, subs_of(m.group(1))), m.end()
    f = _FR_MEMBER.match(t, p)
    if f:  # "alinéas 3a) et b)"
        if prev_subs and re.search(r"[\d)][ ]?[a-z]{1,2}(?:\.\d{1,2})?\)$", t[max(0, prev_end - 8):prev_end]):
            return prev_num, inherit(prev_num, prev_subs, [f.group(1)]), f.end()
        return None
    if rule_like:
        h = _HYPH.match(t, p)
        if h and ("-" in prev_num or _hyphenated(h, False) and not re.match(r"(?:1[89]|20)\d\d-", h.group(1))):
            return h.group(1), subs_of(h.group(2)), h.end()
    m = _PIN.match(t, p)
    if not m:
        return None
    num, subs, e = m.group(1), subs_of(m.group(2)), m.end()
    if not subs:
        if _NOT_SECTION.match(t, e):
            return None
        v = num.split(".")[0]
        if v.isdigit() and 1800 <= int(v) <= 2099 and "." not in num and not (plural and prev_num[:4].isdigit() and int(prev_num[:4]) > 1000):
            return None
        if not plural and sep.strip() == "," and not re.match(r"[ ]?(?:,|;|and|or|et|ou|to|\)|\.|\n|of|$)", t[e:e + 6]):
            return None
    elif re.match(r"[ ]?(?:F\.C|S\.C\.R)", t[e:e + 6]):
        return None
    return num, subs, e


def _family(word: str) -> str:
    w = word.lower()
    return "rule" if w.startswith("r") and not w.startswith("reg") else "reg" if w.startswith("reg") else "section"


def _read_group(t: str, g: Group, p: int, first: tuple[str, list[str], int]) -> None:
    num, subs, e = first
    g.pins.append(Pin(address(num, subs) if num else "".join(f"({x})" for x in subs), p, e))
    g.end = e
    rule_like = g.label in ("rule", "article", "section")
    while True:
        s = _SEP.match(t, g.end)
        if not s or (s.group("again") and _family(s.group("again")) != _family(g.label_text)):  # "section 72 and Rule 5" are two references
            break
        if s.group("again") and g.label == "paragraph" and "(" not in g.pins[-1].address and s.group("again").lower().startswith(("s.", "ss", "sec")):
            break  # "preamble, para. 16, and ss. 166 and 189"
        if s.group("again") and (s.group("again")[:3].lower() == "art") != (g.label_text[:3].lower() == "art"):
            break  # "Article 1E and section 98", "art. VII, ss. 1, 3": a treaty has articles, an Act has sections
        if "\n" in s.group(0) and t[s.end():s.end() + 1] == "(":  # "section 5 or\n(b) ...": the next item of a list, not section 5(b)
            break
        if "\n" in s.group(0) and re.match(r"\d{1,3}\. ", t[s.end():s.end() + 5]):  # "paragraph 2(e);\n2. the arbitration process ...": the next item
            break
        got = _member(t, s.end(), num, subs, rule_like, g.plural, s.group("list") or "to", g.end)
        if not got:
            break
        n2, sub2, e2 = got
        if s.group("range") == "-" and not subs and not sub2 and _short_range(num, n2):
            n2 = num[: len(num) - len(n2)] + n2
        if not num and n2:  # "subsection (1), section 58": the second one stands on its own
            break
        rng = s.group("range") is not None
        if rng and n2 == num and not subs and not sub2:
            break
        a2 = address(n2, sub2)
        if rng and n2 != num:
            try:
                if float(n2.rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz").split("-")[0] or 0) < float(re.match(r"\d+(?:\.\d+)?", num).group(0)):
                    break
            except (ValueError, AttributeError):
                pass
        if rng:
            g.pins[-1].to = a2
        g.pins.append(Pin(a2, s.end(), e2, part_of_range=rng))
        num, subs, g.end = n2, sub2, e2


def find(t: str, busy: list[tuple[int, int]] = ()) -> list[Group]:
    """Every labelled group. ``busy``: spans that are not free text (law citations), skipped."""
    out: list[Group] = []
    end, bi = 0, 0
    busy = sorted(busy)
    for m in _LABEL.finditer(t):
        if m.start() < end:
            continue
        while bi < len(busy) and busy[bi][1] <= m.start():
            bi += 1
        if bi < len(busy) and busy[bi][0] <= m.start():
            continue
        a = _AFTER_LABEL.match(t, m.end())
        if not a:
            continue
        label = m.lastgroup
        if label == "rule" and "\n" in t[m.end():a.end()] and (t[m.start() - 1:m.start()] in ("\n", "") or re.match(r"\d+(?:\.\d+)*\.? (?:\(1\) )?[A-Z\u00c0-\u00dd]", t[a.end():a.end() + 16])):
            continue  # "Règles\n36. (1) ...": a marginal note above a section of a quoted Act
        if m.group(0) in ("r.", "s.") and t[m.start() - 1:m.start()] in ("\n", "") and re.match(r"\d{1,2}(?:\.\d)?\) ", t[a.end():a.end() + 7]):
            continue  # "r.4) the service ...": the letter of a list item, not "rule 4"
        word = m.group(0)
        p = a.end()
        if label == "paragraph" and word.lower().startswith("para") and re.search(r"\b(?:at|aux?)[ \n]$", t[max(0, m.start() - 4):m.start()]) and re.match(r"\d{1,3}(?![\d(.])(?! (?:of|du|de) )", t[p:p + 8]):
            continue  # "Babcock at para. 22, section 39": a paragraph of a decision
        plural = bool(re.search(r"(?:ions|IONS|phs|es|ss\.?|ules|ULES|rts\.?|rr\.|cs\.|éas|eas|gs\.?|ras?s\.?|auses)$", word)) or word.lower() in ("ss", "ss.", "rr.", "arts.", "paras.", "paras", "§§")
        g = Group(m.start(), p, label, plural, label_text=word)
        first = None
        if t[p] == "(":
            s = _SUBS.match(t, p)
            if not s:
                continue
            g.subs_only = True
            first = ("", subs_of(s.group(1)), s.end())
        elif t[p].isdigit():
            if label in ("rule", "section", "article"):
                h = _HYPH.match(t, p)
                if h and (label == "rule" and not plural and re.match(r"\d{1,2}-\d+$", h.group(1)) or _hyphenated(h, not plural)):
                    first = (h.group(1), subs_of(h.group(2)), h.end())
            if first is None:
                x = _PIN.match(t, p)
                if not x:
                    continue
                n, subs, e = x.group(1), subs_of(x.group(2)), x.end()
                if not subs:
                    if re.match(r"(?:,\d{3}\b|\d|/\d{4}|%| ?(?:per cent|days?\b|years?\b|months?\b|hours?\b|(?:January|February|March|April|June|July|August|September|October|November|December)\b))", t[e:e + 14]):
                        continue
                    if n.isdigit() and int(n) > 1700 and int(n) < 2100 and label in ("regulation", "paragraph"):
                        continue
                first = (n, subs, e)
        else:
            x = _ROMAN.match(t, p)
            if not x or label != "article":
                continue
            first = (x.group(1), subs_of(x.group(2)), x.end())
        _read_group(t, g, p, first)
        plain = all("(" not in q.address for q in g.pins)
        g.weak = (label in ("paragraph", "alinea") and (plain or g.subs_only or "(" not in g.pins[0].address and word.lower().startswith("para") and len(word) < 7)) or label == "regulation" or g.subs_only
        if re.fullmatch(r"(?i)paragraphs?", word) and any("(" not in q.address for q in g.pins) and not re.search(r"(?i)section", t[g.start:g.end]):
            g.weak = True  # "having struck paragraphs 1(b), 1(c), 9, 10, 17 and 19 to 22": paragraphs of a pleading
        out.append(g)
        end = g.end
    return out


_BARE = re.compile(r"(?<![\w.,/$#-])(?<!\] )(?<!No\. )(?<!no\. )(" + NUM + r")((?:" + SUB + r")+)(?![\w])")
_SHORTHAND = re.compile(r"(?<![\w.-])([AR])[ ]?(\d{1,3}(?:\.\d{1,2})?)((?:" + SUB + r")*)(?![\w-])")
_BARE_OF = re.compile(r"(?<=[ (])(\d{1,3}(?:\.\d{1,3})?)(?= (?:of|du|de la) (?:the )?[A-Z])")

# "Part 2 of the Act", "Parts 1 and 2 of the Act", "Schedule 1 of the FAA": a number of something that is not a section
_OTHER_UNIT = re.compile(
    r"\b(?:parts?|parties?|divisions?|chapters?|chapitres?|schedules?|annexes?|appendix|appendices|titles?|titres?|periods?|columns?|colonnes?|items?|heads?|tariffs?|tarifs?|forms?|formules?|class(?:es)?|categor(?:y|ies)|phases?|volumes?|tables?|tableaux?|books?|livres?|principles?|criteri(?:on|a)|steps?|grounds?|issues?|notes?|nos?\.?)"
    r"[ \n](?:[\dIVXLA-D.]{1,6}(?:,? (?:and|or|to|et|ou|à) |, |-))*$", re.I)


def find_bare(t: str, taken: list[tuple[int, int]]) -> list[Group]:
    """Numbers with brackets and no label ("36(1)(a)"): kept only when reader.py ties them to a law."""
    out: list[Group] = []
    taken = sorted(taken)
    ti, end = 0, 0
    for m in sorted(list(_BARE.finditer(t)) + list(_BARE_OF.finditer(t)), key=lambda x: x.start()):
        if m.start() < end:
            continue
        while ti < len(taken) and taken[ti][1] <= m.start():
            ti += 1
        if ti < len(taken) and taken[ti][0] < m.end():
            continue
        subs = subs_of(m.group(2)) if m.re is _BARE else []
        if m.re is _BARE_OF and (_NOT_SECTION.match(t, m.end()) or _OTHER_UNIT.search(t[max(0, m.start() - 60):m.start()])):
            continue
        g = Group(m.start(), m.end(), "bare", False, weak=True)
        _read_group(t, g, m.start(), (m.group(1), subs, m.end()))
        out.append(g)
        end = g.end
    return out
