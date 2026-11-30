"""Outcome reader 3.1.1 (the second reading and the cross-check; the first reading is outcome.py, 2.9.2): how the case ended (granted / dismissed / granted in part) with a true/false doubt flag.

Two independent readings are cross-checked. Reading 1 is reader 2.9.2 (read_outcome + best_answer). Reading 2
(this file) reads only the ending: the final order block (FC), the concluding paragraphs (FCA), the court's own
result line (SCC), the conclusion and keyword line (RPD), the opening determination and conclusion (RAD).
When both agree and reading 2 has no doubt, the answer carries no flag. When they differ, or either has a doubt
the other cannot clear, the answer is flagged. Every case gets an answer. Pure functions: no database, no network, no model.

3.1.1 = 3.1.0 with one fix in read_scc: when a Supreme Court result has several different rulings and none names
its subject, 3.1.0 took one out of an unordered set, so the answer could differ between runs of the same text
(found on the P5: decision 50763). 3.1.1 always answers granted in part, in doubt. Nothing else changed.
"""
from __future__ import annotations
import re

TRAILER = re.compile(r"(?im)^[ \t]*(?:(?:NAMES\s+OF\s+COUNSEL\s+AND\s+)?SOLICITORS\s+OF\s+RECORD|AVOCATS\s+INSCRITS(?:\s+AU\s+DOSSIER)?|NAMES\s+OF\s+COUNSEL|COUNSEL\s+OF\s+RECORD|NOMS\s+DES\s+AVOCATS)\b")
MARK = re.compile(
    r"(?m)^[ \t]*(?:"
    r"THIS\s+COURT(?:['’]S)?\s+(?:ORDERS|JUDGMENT|ORDER|ADJUDGES|DECLARES)|THE\s+COURT\s+(?:ORDERS|ADJUDGES|HEREBY)|"
    r"THE\s+JUDGMENT\s+OF\s+(?:THIS|THE)\s+COURT|IT\s+IS\s+(?:HEREBY\s+)?(?:ORDERED|ADJUDGED)|"
    r"(?:AMENDED\s+)?(?:JUDGMENT|ORDER|O\s+R\s+D\s+E\s+R|J\s+U\s+D\s+G\s+M\s+E\s+N\s+T)(?:\s+(?:IN|in|dans)\b[^\n]{0,80})?[ \t]*:?[ \t]*$|"
    r"LA\s+COUR\s+(?:STATUE|ORDONNE|REND)|(?:JUGEMENT|ORDONNANCE)(?:\s+(?:dans|DANS|au|AU)\b[^\n]{0,80})?[ \t]*:?[ \t]*$|"
    r"FOR\s+(?:THESE|THE\s+FOREGOING)\s+REASONS,?\s+THE\s+COURT"
    r")"
)
IN_PART = re.compile(r"(?i)\b(?:granted|allowed|succeeds?|accueillie?s?|accord[ée]e?s?)\s*,?\s+(?:only\s+)?(?:in\s+part|partly|partially|en\s+partie)\b|\b(?:in\s+part|partly|partially)\s+(?:granted|allowed)\b|\ben\s+partie\b")
POS = re.compile(r"(?i)\b(?:granted|grants?|quash|allowed|allows?|set\s+aside|sets?\s+aside|quashed|quashes|remitted|remits?|referred\s+back|refers?\s+(?:the\s+matter\s+)?back|sent\s+back|returned\s+(?:to|for)|overturned|vacated|succeeds|accueillie?s?|accueille|accord[ée]e?s?|accorde|annul[ée]e?s?|annule|renvoy[ée]e?s?|infirm[ée]e?s?|cass[ée]e?s?|fait\s+droit)\b")
NEG = re.compile(r"(?i)\b(?:dismissed|dismisses|dismiss|denied|denies|deny|refused|refuses|rejected|rejects|struck(?:\s+out)?|quashing\s+the\s+appeal|fails|rejet[ée]e?s?|rejette|refus[ée]e?s?|radi[ée]e?s?)\b")
NEGATED = re.compile(r"(?i)\b(?:not|no|ne|n['’]est\s+pas|pas)\s+(?:be\s+|hereby\s+)?$")
SUBJ_APPEAL = re.compile(r"(?i)(?<!cross-)(?<!cross\u2011)(?<!cross\s)(?<!of\s)\bappeals?\b(?!\s+(?:division|decision|board|tribunal|panel|officer))|\bappels?\b(?!\s+incident)|\bpourvois?\b(?!\s+incident)")
SUBJ_CROSS = re.compile(r"(?i)\bcross[-\u2011\s]appeals?\b|\b(?:appels?|pourvois?)\s+incidents?\b")
SUBJ_MAIN = re.compile(r"(?i)\bapplications?\b|\bstatement\s+of\s+claim\b|\bjudicial\s+review\b|\bactions?\b|\bclaims?\b|\bproceedings?\b|\bdemandes?\b|\bcontr[ôo]le\s+judiciaire\b|\bdecision\b|\bd[ée]cision\b|\bmatter\b|\baffaire\b|\bpetition\b|\breference\b")
SUBJ_MOTION = re.compile(r"(?i)\bmotions?\b|\brequests?\b|\brelief\b|\brequ[êe]tes?\b|\bstay\b|\binjunction\b|\bsursis\b|\bsummary\s+(?:judgment|trial)\b")
SUBJ_SIDE = re.compile(r"(?i)\bextension\s+of\s+time\b|\bprorogation\b|\bleave\s+to\s+(?:amend|file|intervene|appeal)\b|\bstyle\s+of\s+cause\b|\bintitul[ée]\b|\bconfidential\w*\b|\bquestions?\b|\bcertif\w+\b|\banonym\w+\b|\bconsolidat\w+\b|\bamicus\b|\bintervener?s?\b")
COSTS = re.compile(r"(?i)\bcosts?\b|\bd[ée]pens\b")
COSTS_SUBJECT = re.compile(r"(?i)^\W*(?:\d+[.)]\s*)?(?:(?:no|the|there|with|without|aucuns?|les|sans)\b[^.]{0,40})?\b(?:costs?|d[ée]pens)\b")
SIG = re.compile(r"(?i)^\W*(?:judge|juge|prothonotary|protonotaire|blank|certified\s+true\s+translation|traduction\s+certifi[ée]e).*$")


SIGLINE = re.compile(r"(?im)^[ \t]*(?:[\"\u201c\u00ab][^\n]{3,45}[\"\u201d\u00bb]|(?:deputy\s+|chief\s+|associate\s+)*(?:judge|juge|justice|prothonotary|protonotaire|assessment\s+officer|officier\s+taxateur|J\.\s?F\.\s?C\.(?:\s?C\.)?|J\.\s?A\.|J\.\s?C\.\s?F\.)(?:\s+en\s+chef)?)[ \t]*$")


def body_end(text: str) -> int:
    for m in TRAILER.finditer(text, int(len(text) * 0.45)):
        return m.start()
    return len(text)


def clauses(block: str) -> list[str]:
    out = []
    for line in re.split(r"\n+|;\s+|(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bDr)(?<!\bNo)(?<!\bpara)(?<!\bparas)(?<=[a-z\)\]0-9])\.\s+(?=[A-Z\[])", block):
        line = line.strip()
        if len(line) > 3:
            out.append(line)
    return out


VERB = re.compile(IN_PART.pattern + "|" + POS.pattern[4:] + "|" + NEG.pattern[4:], re.I)
SKIP_BEFORE = re.compile(r"(?i)(?:\b(?:to|which|that|who|qui|had|has|have|having|if|whether|could|may|might|not|no|ne|pas|never|être|be\s+not)\s+(?:be\s+|hereby\s+|also\s+)?|n['\u2019])$")
CONDITIONAL = re.compile(r"(?i)^\W*(?:\d+[.)]\s*)?(?:if|should|in\s+the\s+event|whether|unless)\b")
LEAVE = re.compile(r"(?i)\bleave\b|\bautorisation\b")


PARTIAL_Q = re.compile(r"(?i)\b(?:in\s+part|en\s+partie|partly|partially|except\s+(?:for|that|as|to|in|with)|save\s+(?:for|that|and\s+except|as)|only\s+(?:in\s+respect|to\s+the\s+extent|insofar|in\s+so\s+far|with\s+respect|as\s+(?:to|regards))|in\s+respect\s+of\s+costs\s+only|(?:on|as\s+to|with\s+respect\s+to)\s+costs\s+only|to\s+(?:a|the|that)\s+limited\s+extent|sauf\s+(?:en|pour|quant)|other\s+respects|otherwise\s+(?:dismiss|allow)\w*)\b")
ARGUED = re.compile(r"(?i)\b(?:argu(?:es?|ed|ing)|submits?|submitted|contends?|contended|on\s+the\s+grounds?|seeks?|sought|asks?|asked|requests?|requested|claims?\s+that|appellants?\s+(?:say|says))\b")
MOTION_END = re.compile(r"(?i)\bmotions?\b[^.;]{0,120}?\b(?:to|for)\s+(?:an\s+order\s+)?(?:(?:summarily\s+)?dismiss(?:ing)?|quash(?:ing)?|strik(?:e|ing)(?:\s+out)?)\s+(?:the|this|these)\s+(?:notice\s+of\s+)?(appeals?|applications?|actions?|proceedings?|statement\s+of\s+claim|claim)")
ACTIVE = re.compile(r"(?i)grants?|allows?|dismiss|dismisses|quash|quashes|remits?|sets?\s+aside|accueille|rejette|accorde|annule|denies|deny|refuses|rejects")


def _tier(seg: str):
    best = None
    for rx, t in ((COSTS, "costs"), (SUBJ_CROSS, 2), (SUBJ_SIDE, 0), (LEAVE, 0), (SUBJ_MOTION, 1), (SUBJ_APPEAL, 3), (SUBJ_MAIN, 2)):
        m = rx.search(seg)
        if m and t == "costs":
            m = next((q for q in rx.finditer(seg) if not re.search(r"(?i)\b(?:with|without|avec|sans)\s+(?:the\s+|les\s+)?$", seg[:q.start()])), None)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), t)
    if best and best[1] in (1, 2) and SUBJ_SIDE.search(seg) and not re.search(r"(?i)judicial\s+review|contr[ôo]le", seg):
        return 0
    return best[1] if best else None


def clause_ruling(c: str):
    """List of (tier, polarity, clause). tier: 3 appeal, 2 main, 1 motion, 0 side, -1 unknown."""
    if SIG.match(c) or CONDITIONAL.match(c):
        return []
    if ARGUED.search(c) and not re.search(r"(?i)\bI\s+(?:would|propose|will|shall)\b|\bfor\s+(?:these|the\s+above|the\s+foregoing|all\s+(?:of\s+)?these)\s+reasons\b|\bORDERS?\b|\bJUDGMENT\b", c):
        return []
    c = re.split(r"(?i)\bwith\s+(?:a\s+|the\s+)?directions?\b|\bon\s+the\s+basis\s+that\b|\bdeclar(?:e|es|ing)\s+that\b", c)[0]
    out = []
    prev_end = 0
    prev_tier = None
    verbs = list(VERB.finditer(c))
    for k, m in enumerate(verbs):
        w = m.group(0)
        before = c[prev_end:m.start()]
        if re.search(r"(?i)\bwhether\b|\bif\b|\bconvinc\w+|\bpersuad\w+|\bunless\b|\binsufficient\b|\bnot\s+(?:satisfied|persuaded|convinced)\b", before):
            continue
        if re.search(r"(?i)\b(?:propose|proposes|ought|inclined|decided|agree)\s+to\s+$", c[max(0, m.start() - 20):m.start()]):
            pass
        elif SKIP_BEFORE.search(c[max(0, m.start() - 30):m.start()]) and not re.search(r"(?i)\bthat\s+$", c[max(0, m.start() - 6):m.start()]):
            continue
        pol = "M" if IN_PART.fullmatch(w) else "A" if POS.fullmatch(w) else "D"
        if pol != "M" and re.match(r"(?i)\s*,?\s*(?:only\s+)?(?:in\s+part|partly|partially|en\s+partie)\b", c[m.end():m.end() + 25]):
            pol = "M"
        if ACTIVE.fullmatch(w) and not re.fullmatch(r"(?i)set\s+aside", w) and not re.search(r"(?i)(?:\b(?:I|we|court|cour|would|will|shall|hereby|orders?|ordonne|statue|that|and|je|nous|panel|division|RAD|RPD|majority|JJ?\.|J\.A\.)\b[^.;]{0,45}$)|^\W*(?:\d+[.)]\s*)?$", c[:m.start()]):
            continue
        nxt = verbs[k + 1].start() if k + 1 < len(verbs) else len(c)
        after = c[m.end():min(nxt, m.end() + 90)]
        if pol != "M" and re.search(r"(?i)\b(?:in\s+part|en\s+partie|partly|partially)\b", after.split(",")[0]):
            pol = "M"
        if ACTIVE.fullmatch(w) and _tier(after) is not None:
            t = _tier(after)
        else:
            t = _tier(before)
            if t is None:
                t = _tier(after[:60])
        if t is None:
            t = prev_tier if prev_tier is not None else -1
        if t == 3 and re.match(r"(?i)quash", w) and re.search(r"(?i)\bappeals?\s+(?:(?:is|are|be|will\s+be|should\s+be|must\s+be)\s+)?(?:hereby\s+)?quashed|\bquash(?:es)?\s+(?:the|this|these)\s+appeals?", c):
            pol = "D"
        prev_end = m.end()
        if t == "costs":
            continue
        prev_tier = t
        if out and out[-1][0] == t and out[-1][1] == pol:
            continue
        out.append((t, pol, c))
    me = MOTION_END.search(c)
    if me and any(t == 1 and p == "A" for t, p, _ in out) and not any(t >= 2 for t, _, _ in out):
        out.append((3 if re.match(r"(?i)appeal", me.group(1)) else 2, "D", c))
    if out and PARTIAL_Q.search(c):
        tq = max(t for t, _, _ in out)
        out = [(t, "M" if t == tq else p, cc) for t, p, cc in out]
    if any(p == "D" for _, p, _ in out) and re.search(r"(?i)\botherwise\s+(?:dismissed|denied)|\b(?:dismissed|denied)\s+(?:in\s+all\s+other|otherwise)", c):
        out.append((max(t for t, _, _ in out), "M", c))
    return out


OPERATIVE = re.compile(r"(?i)\b(?:I|we|je|nous)\s+(?:would|propose|will|shall|therefore|hereby|am\s+of\s+the\s+view|accordingly|deny|dismiss|allow|grant|conclude|suis\s+d|propose|rejetterais|accueillerais)\b|\b(?:should|will|shall|must|ought\s+to|is\s+to)\s+(?:therefore\s+|accordingly\s+|also\s+)?be\b|\b(?:is|are)\s+(?:therefore\s+|accordingly\s+|hereby\s+)?(?:allowed|dismissed|granted|denied|quashed|struck)\b|\b(?:succeeds|fails)\b|\bthe\s+court\s+(?:will|would|shall)\b|\bsera(?:it)?\s+(?:donc\s+)?(?:rejet|accueilli)|\best\s+(?:donc\s+)?(?:rejet|accueilli)")


def read_ending(text: str, court: str = "FC"):
    """Returns dict: answer (A/D/M or None), sure (bool), block_found, rulings."""
    text = text or ""
    e = body_end(text)
    majority_cut = None
    trailer = text[e:e + 3000]
    if court == "FCA" and re.search(r"(?i)\bDISSENTING\b|\bMOTIFS\s+DISSIDENTS\b", trailer):
        mj = re.search(r"(?i)REASONS\s+FOR\s+JUDGMENT(?:\s+OF\s+THE\s+COURT)?\s+BY\s*:?\s*(?:THE\s+HONOURABLE\s+)?(?:MR\.?\s+|MADAM\s+)?(?:JUSTICE\s+)?([A-Z\u00c0-\u00dc][\w\u00c0-\u00ff'\u2019-]+)", trailer)
        if mj:
            name = mj.group(1).lower()
            for sg in SIGLINE.finditer(text, int(e * 0.2), e):
                if name in sg.group(0).lower():
                    majority_cut = sg.end()
        if majority_cut:
            e = majority_cut
    body = text[:e]
    lo = int(e * 0.3)
    marks = [m for m in MARK.finditer(body, lo)]
    res = {"answer": None, "sure": False, "block": False, "rulings": [], "why": "", "doubt": [], "kind": "", "majority": bool(majority_cut)}
    if re.search(r"(?i)\bassessment\s+officer\b|\bofficier\s+taxateur\b|\btaxing\s+officer\b", text[int(len(text) * 0.6):]) and re.search(r"(?i)\bbills?\s+of\s+costs\b|\bassessment\s+of\s+costs\b|\btaxation\b|\bm[ée]moire\s+de\s+frais\b", text):
        res["kind"] = "costs_assessment"
        return res
    block = None
    for m in reversed(marks[-4:]):
        cand = body[m.start():]
        sg = SIGLINE.search(cand, 20)
        if sg:
            cand = cand[:sg.start()]
        rl = [r for c in clauses(cand) for r in clause_ruling(c)]
        if rl:
            block, rulings = cand, rl
            res["block"] = True
            break
    if block is None:
        sgs = [x for x in SIGLINE.finditer(body, int(e * 0.3))]
        if sgs:
            k = len(sgs) - 1
            while k > 0 and sgs[k].start() - sgs[k - 1].end() < 250:
                k -= 1
            e2 = sgs[k].start()
        else:
            e2 = e
        cand = body[max(0, e2 - 1500):e2]
        paras = re.split(r"\n(?=\s*\[?\d{1,3}\]?[\s.])", cand)
        rulings, got = [], False
        for p in reversed(paras[1:] if len(paras) > 1 else paras):
            rl = [r for c in clauses(p) for r in clause_ruling(c) if r[0] >= 0 and OPERATIVE.search(r[2])]
            rulings = rl + rulings
            if any(r[0] >= 1 for r in rl):
                got = True
            elif got:
                break
            if got and court != "FCA":
                break
        res["concl"] = bool(rulings) and bool(sgs)
        if not rulings:
            res["why"] = "no-ruling-words-at-end"
            return res
    res["rulings"] = [(t, p, c[:140]) for t, p, c in rulings]
    top = max(t for t, _, _ in rulings)
    if top == 3 and court == "FC" and any(t == 2 for t, _, _ in rulings):
        rulings = [(2 if t == 3 else t, p, c) for t, p, c in rulings]
        top = 2
    if top < 0:
        res["why"] = "ruling-without-subject"
        top_r = [p for t, p, _ in rulings]
    else:
        top_r = [p for t, p, _ in rulings if t == top]
    s = set(top_r)
    if "M" in s or {"A", "D"} <= s:
        ans = "M"
    else:
        ans = top_r[0]
    struck = court == "FC" and any(p == "D" and t >= 2 and re.search(r"(?i)\bstruck\b|\bradi[ée]", c) for t, p, c in rulings)
    if struck and ans != "D" and all(re.search(r"(?i)\bstruck\b|\bradi[ée]|\bmotion\b|\brequ[êe]te\b", c) for t, p, c in rulings if p != "D" and t >= 2):
        ans = "D"
        res["struck"] = True
    res["answer"] = ans
    lower = {p for t, p, c in rulings if 0 < t < top and not (top == 3 and court in ("FCA", "SCC") and t == 2)}
    doubt = []
    if not res["block"] and not res.get("concl"):
        doubt.append("no-order-block")
    if court in ("FCA", "SCC") and all(SUBJ_CROSS.search(c) for t, p, c in rulings if t == top) and top == 2:
        doubt.append("cross-appeal-only")
    if top == 3 and any(t == 2 and p != ans and SUBJ_CROSS.search(c) for t, p, c in rulings):
        doubt.append("cross-appeal-differs")
    if top <= 0:
        doubt.append("only-side-or-unknown-subject")
    if res.get("struck"):
        doubt.append("case-struck-on-motion")
    if ans == "M" and not any(p == "M" and t == top and IN_PART.search(c) for t, p, c in rulings):
        doubt.append("mixed")
    if lower and (lower - {ans}):
        doubt.append("lower-tier-differs")
    if top == 1:
        doubt.append("motion")
    res["doubt"] = doubt
    res["sure"] = not doubt
    res["top"] = top
    return res


# ---------- Supreme Court: the court's own result line ----------
SCC_LINE = re.compile(r"(?im)^[ \t]*((?:appeals?|cross-appeals?|applications?|motions?|pourvois?|appels?|requ[êe]tes?|demandes?)\b[^\n]{0,400}\b(?:allowed|dismissed|granted|quashed|denied|refused|accueillis?|rejet[ée]e?s?|accord[ée]e?s?|answered)\b[^\n]{0,300})$")
SCC_SOL = re.compile(r"(?im)^[ \t]*(?:Solicitors?\s+for|Procureurs?\s+d[eu]|Counsel\s+for)\b")
SCC_ACC = re.compile(r"(?im)^[ \t]*(?:Judgment|Order|Jugement|Ordonnance)\s+(?:accordingly|en\s+cons[ée]quence)\.?[ \t]*$")


def read_scc(text: str):
    res = {"answer": None, "sure": False, "block": False, "rulings": [], "why": "", "doubt": [], "kind": "", "top": -1}
    sol = SCC_SOL.search(text, int(len(text) * 0.5))
    e = sol.start() if sol else len(text)
    zone = text[max(0, e - 1500):e]
    lines = [m for m in SCC_LINE.finditer(zone) if len(m.group(1)) < 600 and not re.match(r"\s*\[?\d+\]?\s", m.group(1))]
    line = None
    if lines and zone.rstrip().endswith(lines[-1].group(1).rstrip()):
        keep = [lines[-1]]
        for m in reversed(lines[:-1]):
            if keep[0].start() - m.end() < 5:
                keep.insert(0, m)
            else:
                break
        line = " ".join(m.group(1).strip() for m in keep)
        res["block"] = True
    elif SCC_ACC.search(zone[-200:]):
        best = None
        for c in clauses(zone)[-7:]:
            if re.search(r"(?i)\bwould\s+have\b", c):
                continue
            if re.search(r"(?i)\bmajority\b", c):
                c2 = c[re.search(r"(?i)\bmajority\b", c).start():]
                c2 = re.split(r"(?i)\bdissent|;|\.\s", c2)[0]
                pri = 2
            elif re.search(r"(?i)\bdissent", c) and not re.search(r"(?i)\bThe\s+Court\b", c):
                c2 = re.split(r"(?i),[^,]*\bdissent", c)[0]
                if re.search(r"(?i)\bdissent", c2):
                    continue
                pri = 4
            elif re.match(r"(?i)^\W*(?:\[?\d+\]?\s*)?(?:(?:therefore|accordingly|consequently|in\s+the\s+result|for\s+(?:these|those)\s+reasons),?\s+)?(?:the|this)\s+appeals?\s+(?:is|are)\s+(?:therefore\s+|accordingly\s+)?(?:allowed|dismissed|quashed)", c):
                c2, pri = c, 1
            elif re.search(r"(?i)\b(?:we|the\s+court)\b[^.]{0,80}\b(?:would|unanimously|all|allows?|dismiss(?:es)?)\b", c) and not re.search(r"(?i)\bJustices?\s+[A-Z]|\bJJ?\.", c):
                c2, pri = c, 3
            else:
                c2, pri = c, 5
            rl = [r for r in clause_ruling(c2) if r[0] == 3] or ([r for r in clause_ruling(c2) if r[0] >= 1] if pri == 5 else [])
            if rl and (best is None or pri <= best[0]):
                best = (pri, c2)
        if best:
            line = best[1]
            res["block"] = True
            if best[0] > 3:
                res["doubt"].append("judgment-accordingly")
    if line is None:
        res["why"] = "no-result-line"
        return res
    rl = [r for c in re.split(r"(?<=\.)\s+", line) for r in clause_ruling(c)]
    rl = [r for r in rl if r[0] != 0] or rl
    res["rulings"] = [(t, p, c[:160]) for t, p, c in rl]
    if not rl:
        res["why"] = "result-line-unread"
        return res
    top = max(t for t, _, _ in rl)
    pols = {p for t, p, _ in rl if t == top}
    allp = {p for t, p, c in rl if t >= 1 and (top != 3 or t == 3 or SUBJ_CROSS.search(c))}
    if len(allp) > 1 or "M" in allp:
        ans = "M" if (len(pols) > 1 or "M" in pols) else next(iter(pols))
        if len(pols) > 1 or len(allp) > 1:
            res["doubt"].append("several-results")
        ans = "M" if len(allp) > 1 else ans
    elif len(pols) > 1:
        # 3.1.1: several different results and none names its subject (for example one clause dismissing and
        # one allowing in part). 3.1.0 took whichever came first out of an unordered set, so the answer could
        # change from run to run. Now always: granted in part, in doubt.
        ans = "M"
        res["doubt"].append("several-results")
    else:
        ans = next(iter(pols))
    if re.search(r"(?i)\bquashed\b|\bcass[ée]", line) and re.search(r"(?i)^\W*(?:appeals?|pourvois?)\b[^.]{0,60}\b(?:quashed|cass)", line):
        ans = "D"
        res["doubt"].append("appeal-quashed")
    if top == 1 and ans == "A" and re.search(r"(?i)\bmotions?\s+to\s+quash\b", text[:6000]):
        ans = "D"
        res["doubt"].append("motion-to-quash")
    res["answer"], res["top"] = ans, top
    if "several-results" in res["doubt"] and top == 3 and pols == {"A"} and all(p == "D" and SUBJ_CROSS.search(c) for t, p, c in rl if t < 3 and t >= 1):
        res["answer"] = "A"
        res["doubt"].remove("several-results")
    res["sure"] = not res["doubt"]
    return res


# ---------- Refugee divisions ----------
RPD_KEY = re.compile(r"(?i)(?:KEYWORDS?\b|REFUGEE\s+PROTECTION\s+DIVISION\s*/)[^\n]{0,600}?[/\-]\s*(POSITIVE|NEGATIVE)\b")
T_NEG = re.compile(r"(?i)\b(?:claims?\s+(?:is|are|must\s+be|be)\s+(?:therefore\s+|hereby\s+|accordingly\s+)?(?:rejected|refused|denied|dismissed)|(?:rejects?|denies|refuses)\s+(?:the|his|her|their|this|your|these|both)\s+(?:refugee\s+protection\s+)?claims?|(?:is|are)\s+not\s+(?:a\s+)?convention\s+refugees?|(?:is|are)\s+neither\s+(?:a\s+)?convention\s+refugees?|appeals?\s+(?:is|are)\s+(?:therefore\s+|hereby\s+|accordingly\s+)?(?:dismissed|rejected|denied)|dismiss(?:es)?\s+(?:the|this|his|her|their)\s+appeals?|confirms?\s+the\s+(?:decision|determination)|no\s+credible\s+basis)")
T_POS = re.compile(r"(?i)\b(?:claims?\s+(?:is|are)\s+(?:therefore\s+|hereby\s+|accordingly\s+)?(?:accepted|allowed|granted)|accepts?\s+(?:the|his|her|their|this|your|these|both)\s+(?:refugee\s+protection\s+)?claims?|(?<!not\s)(?<!not\sa\s)(?:is|are)\s+(?:a\s+)?convention\s+refugees?|(?:is|are)\s+(?:a\s+)?persons?\s+in\s+need\s+of\s+protection|appeals?\s+(?:is|are)\s+(?:therefore\s+|hereby\s+|accordingly\s+)?allowed|allows?\s+(?:the|this|his|her|their)\s+appeals?|sets?\s+aside\s+the\s+(?:decision|determination)|(?:decision|determination)\s+of\s+the\s+RPD\s+is\s+set\s+aside|refers?\s+the\s+matter\s+back)")
T_END = re.compile(r"(?im)^[ \t]*(?:\(signed\)|-{5,}\s*REASONS\s+CONCLUDED|1\s+[A-Z][^\n]{5,}\n2\s+[A-Z]|KEYWORDS?\b)")


RAD_NEG = re.compile(r"(?i)\bappeals?\s+(?:is|are)\s+(?:therefore\s+|hereby\s+|accordingly\s+)?(?:dismissed|rejected|denied)|\bdismiss(?:es|ing)?\s+(?:the|this|his|her|their)\s+appeals?|\bconfirms?\s+the\s+(?:RPD['\u2019]s\s+)?(?:decision|determination)")
RAD_POS = re.compile(r"(?i)\bappeals?\s+(?:is|are)\s+(?:therefore\s+|hereby\s+|accordingly\s+)?allowed|\ballow(?:s|ing)?\s+(?:the|this|his|her|their)\s+appeals?|\bupholds?\s+the\s+appeal|\bsets?\s+(?:the\s+RPD\s+decision\s+aside|aside\s+the\s+RPD)|\bsets?\s+aside\s+the\s+(?:RPD['\u2019]s\s+)?(?:decision|determination)|\b(?:decision|determination)\s+of\s+the\s+RPD\s+is\s+set\s+aside|\brefers?\s+(?:the|this)\s+matter\b|\bsubstitutes?\b")
RAD_OPEN_POS = re.compile(r"(?i)\b(?:RAD|panel)\s+(?:therefore\s+|hereby\s+)?(?:refers\s+(?:the|this|to)\s+matter|upholds\s+the\s+appeal)|\bappeals?\s+(?:is|are)\s+(?:therefore\s+|hereby\s+|accordingly\s+)?allowed|\b(?:I|RAD|\(RAD\))\s+(?:therefore\s+|hereby\s+)?allows?\s+(?:the|this|his|her|their)\s+appeals?")
RAD_OPEN_NEG = re.compile(r"(?i)\bappeals?\s+(?:is|are)\s+(?:therefore\s+|hereby\s+|accordingly\s+)?(?:dismissed|rejected|denied)|\b(?:I|RAD|\(RAD\))\s+(?:therefore\s+|hereby\s+)?(?:dismiss(?:es)?\s+(?:the|this|his|her|their)\s+appeals?|confirms?\s+the\s+(?:RPD['\u2019]s\s+)?(?:decision|determination))")
RPD_NEG = re.compile(r"(?i)\bclaims?\s+(?:is|are|must\s+be)\s+(?:therefore\s+|hereby\s+|accordingly\s+)?(?:rejected|refused|denied|dismissed)|\b(?:rejects?|denies|refuses)\s+(?:the|his|her|their|this|your|these|both)\s+(?:refugee\s+protection\s+)?claims?|\b(?:is|are)\s+(?:not|neither)\s+(?:a\s+)?convention\s+refugees?")
RPD_POS = re.compile(r"(?i)\bclaims?\s+(?:is|are)\s+(?:therefore\s+|hereby\s+|accordingly\s+)?(?:accepted|allowed|granted)|\baccepts?\s+(?:the|his|her|their|this|your|these|both)\s+(?:refugee\s+protection\s+)?claims?|(?<!not\s)(?<!not\sa\s)(?<!neither\s)(?<!neither\sa\s)\b(?:is|are)\s+(?:a\s+)?convention\s+refugees?")
_HEDGE = re.compile(r"(?i)\b(?:whether|if|asks?|asking|request\w*|seeks?|submits?|event|would|could|may|might|must\s+(?:show|establish)|to\s+determine)\b[^.]{0,70}$|\bRPD\s+(?:found|determined|concluded|held|rejected|decided)[^.]{0,90}$|\bdetermin\w+\s+that[^.]{0,60}$")


def _pols(zone, pos_rx, neg_rx):
    out = set()
    for rx, p in ((pos_rx, "A"), (neg_rx, "D")):
        for m in rx.finditer(zone):
            if not _HEDGE.search(zone[max(0, m.start() - 100):m.start()]):
                out.add(p)
                break
    return out


def read_tribunal(text: str, court: str):
    res = {"answer": None, "sure": False, "block": False, "rulings": [], "why": "", "doubt": [], "kind": "", "top": 2}
    ends = [m.start() for m in T_END.finditer(text, int(len(text) * 0.5))]
    e = ends[0] if ends else len(text)
    close = text[max(0, e - 1500):e]
    if court == "RAD":
        op, cl = _pols(text[:3000], RAD_OPEN_POS, RAD_OPEN_NEG), _pols(close, RAD_POS, RAD_NEG)
        res["rulings"] = [("open", sorted(op)), ("close", sorted(cl))]
        if not op and not cl:
            res["why"] = "no-conclusion-words"
            return res
        res["block"] = True
        if len(op) > 1 or len(cl) > 1:
            res["answer"] = "M"
            res["doubt"].append("mixed")
        else:
            res["answer"] = next(iter(cl or op))
            if op and cl and op != cl:
                res["doubt"].append("opening-and-closing-differ")
        res["sure"] = not res["doubt"]
        return res
    k = RPD_KEY.search(text, int(len(text) * 0.5))
    key = {"POSITIVE": "A", "NEGATIVE": "D"}[k.group(1).upper()] if k else None
    cl = _pols(close, RPD_POS, RPD_NEG)
    res["rulings"] = [("close", sorted(cl)), ("key", key)]
    if not cl and key is None:
        res["why"] = "no-conclusion-words"
        return res
    res["block"] = True
    if len(cl) > 1:
        res["answer"] = "M"
        res["doubt"].append("mixed")
    elif cl and key and next(iter(cl)) != key:
        res["answer"] = next(iter(cl))
        res["doubt"].append("keyword-differs")
    else:
        res["answer"] = next(iter(cl)) if cl else key
    res["sure"] = not res["doubt"]
    return res


def read_any(text: str, court: str):
    if court == "SCC":
        x = read_scc(text or "")
        if x["answer"] is not None:
            return x
    if court in ("RPD", "RAD"):
        return read_tribunal(text or "", court)
    return read_ending(text, court)

OUTCOME_VERSION = "3.1.1"
_L = {"granted": "A", "dismissed": "D", "granted_in_part": "M", "not_stated": "D"}
_W = {"A": "granted", "D": "dismissed", "M": "granted_in_part"}

def combine(base_ans, base_flag, x, court='FC', base_flags=()):
    """base_ans A/D/M, x = ending.read_ending(...). Returns (answer, flag, why)."""
    n = x['answer']
    if court == 'FCA' and x.get('majority') and n is not None and not x['doubt']:
        return n, False, 'majority-reasons'
    if x.get('kind') == 'costs_assessment':
        return base_ans, True, 'costs-assessment'
    if n is None:
        return base_ans, base_flag, 'base-only'
    d = set(x['doubt'])
    if n == base_ans:
        if not d:
            if court == 'FCA' and any('dissent' in f for f in base_flags) and not x.get('majority'): return n, True, 'agree-dissent'
            return n, False, 'agree-sure'
        if (x['block'] or x.get('concl')) and d <= {'motion'} and x.get('top', -1) >= 1:
            return n, False, 'agree-motion'
        return n, base_flag, 'agree-doubt'
    if court == 'RAD' and not d:
        return n, True, 'differ-new'
    if court in ('RPD', 'RAD') and not base_flag and 'mixed' not in d:
        return base_ans, True, 'differ-base'
    if x['block'] or base_flag:
        return n, True, 'differ-new'
    return base_ans, True, 'differ-base'


def final_answer(text: str, court: str, base=None):
    """(answer, flag, why): "granted" | "dismissed" | "granted_in_part", True when in doubt, and the reason code.

    base is the first reader's module (read_outcome, best_answer); by default backend.ingest_v2.outcome (2.9.2).
    """
    if base is None:
        from backend.ingest_v2 import outcome as base
    r = base.read_outcome(text, court)
    a, chk = base.best_answer(r, text)
    ans, flag, why = combine(_L[a], chk, read_any(text, court), court, r.flags)
    return _W[ans], flag, why
