"""Link-gap worker A (bare section numbers with no law named), ported from the 2026-12-04 overnight run (A/lib.py and
A/rules.py, logic unchanged). Offline: it reads nothing and writes nothing.

A decision is a dict ``d`` built by ``build_decision`` from the reader's rows and the decision text. ``decide`` returns
(rule, law id, info) for a row or None; ``worker_a_picks`` runs it over decisions the way the run's final.py did.

PORT changes, each marked "PORT:": the tables the run loaded from pickles and from the PC (fit table, law titles,
library habit, topic words, Charter provision labels, loose habit LH, acronym table ACR) are set by ``set_tables``;
``build_decision`` is the per-decision part of the run's build.py.
"""
from __future__ import annotations

import bisect
import collections
import re
from types import SimpleNamespace as NS

from backend.ingest_v2 import law_context, law_thread

top_section = law_thread.top_section
is_rule = law_thread.is_rule_label
FIT: dict = {}        # law id -> set of stored provision labels (A/fits.pkl "fit")
TITLES: dict = {}     # law id -> (English title, French title) (A/fits.pkl "titles")
HABIT: dict = {}      # label key -> law (law_thread.load_habit())


def set_tables(fit, titles, habit=None, ptext=None, b9=None, acr=None, lh=None):
    """Set every table the rules read. ptext: {"words": {law: {label: set(words)}}, "idf": {word: idf}}.
    b9: {law id: set of provision labels} for the Charter and the two Constitution Acts (the batch 9 law text).
    acr: library acronym table (build_acr output). lh: loose library habit (build_lh output)."""
    FIT.clear(); FIT.update(fit)
    TITLES.clear(); TITLES.update(titles)
    HABIT.clear(); HABIT.update(habit if habit is not None else law_thread.load_habit())
    _PT.clear(); _PT.update(ptext or {"words": {}, "idf": {}})
    B9.clear(); B9.update(b9 or {})
    ACR.clear(); ACR.update(acr or {})
    LH.clear(); LH.update(lh or {})
    t2 = collections.defaultdict(set)
    for k, (t, tf) in TITLES.items():
        for x in (t, tf):
            if x:
                t2[x.lower().strip()].add(k)
    TITLE2ID.clear()
    TITLE2ID.update({t: next(iter(s)) for t, s in t2.items() if len(s) == 1})


DEFRE = re.compile(r"""[(\[]\s*(?:(?:hereinafter|hereafter|ci-après|collectively|together|referred to as|or|ou|the|la|le|les|l['’]|«|"|“|'|,)\s*)*(?P<s>(?:former |new |old |ancienne |nouvelle )?[A-ZÀ-Ý][\w'’\-]{1,30}(?: [A-ZÀ-Ý][\w'’\-]{1,30}){0,3})\s*(?:»|"|”|')?\s*[)\]]""")


def build_decision(rows, text, court, did, reasons=None):
    """PORT of the per-decision part of the run's build.py. rows: the reader's rows for the decision (typed: start,
    end int; paragraph int or None; flags list). reasons: {(start, end, provision): reason} for each row (None when the
    reference is linked); the run computed it with statute_rows._gap_with_inferred."""
    rows = sorted(rows, key=lambda r: (r["start"], r["end"]))
    for r in rows:
        s, e = r["start"], r["end"]
        r["decision_id"] = did
        r["reason"] = (reasons or {}).get((s, e, r.get("provision") or None)) if reasons is not None else r.get("reason")
        r["ok"] = text[s:e] == (r.get("text") or "")
        r["b"] = text[max(0, s - 300):s]
        r["a"] = text[e:e + 200]
        ls = text.rfind("\n", 0, s) + 1
        le = text.find("\n", e)
        le = len(text) if le < 0 else le
        r["line"] = (s - ls, le - e)
        if r["result"] == "unresolved" and r.get("provision"):
            o = NS(text=r.get("text"), start=s, end=e)
            r["pe"] = law_context._points_elsewhere(o, text)
            r["tail"] = law_context._tail_of(o, text)
    defs = [(m.start(), m.group("s"), text[max(0, m.start() - 160):m.start()]) for m in DEFRE.finditer(text)]
    return {"court": court, "n": len(text), "rows": rows, "defs": defs}


SKIP=("R2_charter_shape","R2_earlier_version","R2_article_not_a_section","R2_held")
def fit(law, prov):
    b=FIT.get(law)
    if not b: return "unstored"
    if prov in b: return "exact"
    return "parent" if top_section(prov) in b else "absent"
def kind_of(law):
    if not law: return "other"
    t=(TITLES.get(law) or ("",""))[0] or law
    if law.startswith("regulations/"):
        return "rules" if re.search(r"\bRules\b",t) else "reg"
    if law.startswith("acts/"):
        return "code" if re.search(r"\bCode\b",t) else "act"
    if "charter" in law or "constitution" in law: return "const"
    if re.search(r"Regulation|R[èe]glement",law): return "reg"
    if re.search(r"Rules|R[èe]gles",law): return "rules"
    if re.search(r"Code",law): return "code"
    return "act" if re.search(r"Act|Loi",law) else "other"
GEN=re.compile(r"^\s*(?:\([\w.]+\)\s*)*(?>(?:,?\s*(?:(?:and|or|et|ou|to|à|au|aux)\s+)?(?:(?:sub)?sections?\s+|paragraphe?s?\s+|articles?\s+|alinéas?\s+|ss?\.\s*|para\.\s*)?\(?\d[\w.()]*\s*)*),?\s*(?:of|under|in|de|du|des)\s+(?:the\s+|la\s+|le\s+|les\s+|l['’]\s*)?(?-i:(Act|Loi|Regulations|R[èe]glement|Rules|R[èe]gles|Code|Charter|Charte))\b(?!\s+(?:respecting|sur|concernant|relative|relatif|de\s|des\s|du\s|criminel|civil|canadien|(?-i:[A-Z])|of\s|to\s|for\s))", re.I)
GK={"act":"act","loi":"act","regulations":"reg","règlement":"reg","reglement":"reg","rules":"rules","règles":"rules","regles":"rules","code":"code","charter":"const","charte":"const"}
def generic(r):
    """kind word said right after the number ('of the Act'), from own words + after text"""
    own=r.get("text") or ""
    m=law_context._LABEL_HEAD_RE.match(own)
    tail=(own[m.end():] if m else "")+(r.get("a") or "")[:120]
    g=GEN.match(tail)
    return GK[g.group(1).lower()] if g else None
def prep(d):
    """per-decision evidence tables"""
    rows=d["rows"]
    for r in rows:
        r["key"]=law_thread.law_key(r)
        r["top"]=top_section(r.get("provision"))
        r["rl"]=is_rule(r.get("text"))
        r["ck"]=(r.get("law_id") if r.get("result")=="context" else None)
    d["E"]=[r for r in rows if r["key"]]
    d["dom"]=collections.Counter(r["key"] for r in d["E"])
    bytop=collections.defaultdict(list)
    for r in d["E"]:
        if r["top"]: bytop[(r["top"],r["rl"])].append(r)
    d["bytop"]=bytop
    return d
def is_target(r):
    return r["reason"]=="no_law" and r.get("provision") and r["rule"] not in SKIP and not r.get("pe") and r.get("ok")
def is_truth(r):
    return r.get("result") in ("named","defined") and r.get("law_id") and r.get("provision") and r.get("ok")
def other_name(r, law):
    if r.get("result")!="unresolved": return None
    return law_context.names_other_instrument(r.get("tail") or "", law, TITLES.get(law) or (law,))
def thread(d, r, exact=False):
    c=collections.Counter()
    for x in d["bytop"].get((r["top"],r["rl"]),()):
        if x["start"]==r["start"] and x["end"]==r["end"]: continue
        if exact and x.get("provision")!=r.get("provision"): continue
        c[x["key"]]+=1
    return c
def rivals(d, r, law):
    return [k for k in d["dom"] if k!=law and fit(k,r["provision"])=="exact" and not (len(d["dom"])>0 and _only_self(d,k,r))]
def _only_self(d,k,r):
    # a law named only by the hidden row itself does not count as named
    return all(x["start"]==r["start"] and x["end"]==r["end"] for x in d["E"] if x["key"]==k)
def named_excl(d, r):
    return {x["key"] for x in d["E"] if not (x["start"]==r["start"] and x["end"]==r["end"])}
def near(d, r, back=2, fwd=0):
    """laws named (own words) in paragraphs [p-back, p+fwd], excluding the same span"""
    p=r.get("paragraph")
    out=collections.Counter()
    if p is None: return out
    for x in d["E"]:
        q=x.get("paragraph")
        if q is None or (x["start"]==r["start"] and x["end"]==r["end"]): continue
        if p-back<=q<=p+fwd: out[x["key"]]+=1
    return out
def prev_named(d, r):
    best=None
    for x in d["E"]:
        if x["end"]<=r["start"]: best=x
        elif x["start"]>=r["end"]: break
    return best

def signals(d, r):
    prov=r["provision"]; s={}
    span=(r["start"],r["end"])
    th=thread(d,r)
    if len(th)==1: s["thr"]=next(iter(th))
    elif len(th)>1: s["thr_conf"]=True
    thx=thread(d,r,True)
    if len(thx)==1:
        s["thx"]=next(iter(thx))
        if thx[s["thx"]]>=2: s["thx2"]=s["thx"]
    nr=near(d,r,2,0)
    if len(nr)==1: s["near"]=next(iter(nr))
    s["_near"]=set(nr)
    pv=prev_named(d,r)
    if pv is not None and pv.get("paragraph")==r.get("paragraph"): s["prev"]=pv["key"]
    named=collections.Counter(x["key"] for x in d["E"] if (x["start"],x["end"])!=span)
    tot=sum(named.values())
    if tot:
        k,n=named.most_common(1)[0]
        if n/tot>=0.7 and n>=3: s["dom"]=k
    fits=[k for k in named if fit(k,prov)=="exact"]
    s["_fits"]=fits
    if len(fits)==1: s["ufit"]=fits[0]
    h=HABIT.get(law_thread.habit_key(d["court"], r["rl"], prov))
    if h: s["habit"]=h
    c=collections.Counter(x["ck"] for x in d["rows"] if x.get("ck") and x["top"]==r["top"] and x["rl"]==r["rl"] and (x["start"],x["end"])!=span)
    if len(c)==1: s["cthr"]=next(iter(c))
    s["_named"]=named
    return s
SIG=("thr","thx","thx2","near","prev","dom","ufit","habit","cthr")

# ---- short forms -------------------------------------------------------------------------------------------------
GENERIC_TERMS={"act":"act","loi":"act","regulations":"reg","règlement":"reg","reglement":"reg","rules":"rules","règles":"rules","regles":"rules","code":"code"}
def defmap(d):
    """term (as written in a definition bracket) -> Counter of laws, from the named row that ends just before the bracket"""
    if "dm" in d: return d["dm"]
    E=d["E"]; ends=[x["end"] for x in E]
    dm=collections.defaultdict(collections.Counter); dpos=collections.defaultdict(list)
    for pos,term,before in d.get("defs",()):
        i=bisect.bisect_right(ends,pos+1)-1
        # the row may end after the bracket when the reader swallowed it; take the nearest row ending within 90 before or containing pos
        best=None
        for j in (i,i+1):
            if 0<=j<len(E):
                x=E[j]
                if x["end"]<=pos+1 and pos-x["end"]<=90: best=x
                elif x["start"]<=pos<=x["end"]+1: best=x
        if best is None: continue
        gap=before[len(before)-(pos-best["end"]):] if pos>best["end"] else ""
        if "\n" in gap or ";" in gap or re.search(r"\.\s+[A-Z]",gap) or re.search(r"\b(?:and|or|et|ou|of|under|de)\s+(?:the\s+)?$",gap): continue
        t=term.strip()
        dm[t][best["key"]]+=1; dpos[t].append((pos,best["key"]))
    d["dm"]=dm; d["dpos"]=dpos
    return dm
SHORT_AFTER=re.compile(r"^\s*(?:\([\w.]+\)\s*)*(?>(?:,?\s*(?:(?:and|or|et|ou|to|à|au|aux)\s+)?(?:(?:sub)?sections?\s+|paragraphe?s?\s+|articles?\s+|alinéas?\s+|ss?\.\s*|para\.\s*)?\(?\d[\w.()]*\s*)*),?\s*(?:of|under|in|de|du|des)\s+(?:the\s+|la\s+|le\s+|les\s+|l['’]\s*)?(?P<q>[\"“«]\s*)?(?P<name>(?:former |new |old )?[A-ZÀ-Ý][\w'’\-]*(?: [A-ZÀ-Ý][\w'’\-]*){0,3})")
def short_after(r):
    own=r.get("text") or ""
    m=law_context._LABEL_HEAD_RE.match(own)
    tail=(own[m.end():] if m else "")+(r.get("a") or "")[:140]
    g=SHORT_AFTER.match(tail)
    if not g: return None
    return g.group("name"), tail[g.end():g.end()+30]
def short_law(d, r):
    """(term, law, how) when the words after the number are a short form this decision defines for exactly one law"""
    sa=short_after(r)
    if not sa: return None
    name,rest=sa
    dm=defmap(d)
    # longest prefix of the name words that is a defined term
    words=name.split(" ")
    for n in range(len(words),0,-1):
        t=" ".join(words[:n])
        if t in dm:
            c=dm[t]
            after=(" ".join(words[n:])+" "+rest).strip()
            return t, (next(iter(c)) if len(c)==1 else None), c, after
    return name, None, None, rest

# ---- the first pass's own guess (kept in `normalized` of unresolved rows) -------------------------------------------
TITLE2ID = {}
_CUT=re.compile(r",\s*(?:R\.?S\.?C|S\.?C\.?|SOR|C\.R\.C|L\.R\.C|L\.C|DORS)\b|\s+(?:s|ss|para|paras|art|arts|r|rr|subs|subpara)\.\s")
def pass1_law(r):
    n=r.get("normalized") or ""
    m=_CUT.search(n)
    t=(n[:m.start()] if m else n).lower().strip()
    return TITLE2ID.get(t)
def tight_law(d, r, s=None):
    th=thread(d,r)
    if len(th)!=1: return None
    law=next(iter(th)); n=th[law]
    named=named_excl(d,r)
    riv=[k for k in named if k!=law and fit(k,r["provision"])=="exact"]
    if fit(law,r["provision"])=="exact" and (not riv or (len(riv)==1 and n>=3)): return law
    return None
EQ={"Act":("Loi",),"Loi":("Act",),"Regulations":("Règlement","Regulation"),"Règlement":("Regulations",),"Rules":("Règles",),"Règles":("Rules",),"Code":()}
def generic_law(d, r, whole=True):
    """S2: 'of the Act' with no usable definition: the only law of that kind named in the decision that holds the label, when it is also the most-named law of its kind"""
    g=generic(r)
    if not g or g=="const": return None
    span=(r["start"],r["end"])
    c=collections.Counter(x["key"] for x in d["E"] if (x["start"],x["end"])!=span and kind_of(x["key"])==g)
    if not c: return None
    fits=[k for k in c if fit(k,r["provision"])=="exact"]
    if len(fits)!=1: return None
    law=fits[0]
    if c.most_common(1)[0][0]!=law: return None
    return law, c[law], sum(c.values()), len(c)

RULE_WORD=re.compile(r"\b(?:rules?|r[èe]gles?)\b|\brr?\.",re.I); ART_WORD=re.compile(r"\barticles?\b|\barts?\.",re.I)
_LIST_HEAD=re.compile(r"^\s*(?:\([\w.]+\)\s*)*(?P<cont>(?:,?\s*(?:(?:and|or|et|ou|to|à|au|aux)\s+)?(?:(?:paragraphe?s?|articles?|sections?|subsections?|alinéas?|ss?\.|para\.|rules?|r[èe]gles?)\s*)?\(?\d[\w.()]*\s*){0,6}),?\s*(?:of|under|in|de|du|des)\s")
def label_mix(r):
    """the name sits after other list members whose label word is of another family (Rule 317 and section 41 of the ATIA)"""
    own=r.get("text") or ""
    m=law_context._LABEL_HEAD_RE.match(own)
    head=own[:m.end()] if m else own
    tail=(own[m.end():] if m else "")+(r.get("a") or "")[:140]
    g=_LIST_HEAD.match(tail); cont=g.group("cont") if g else ""
    # also catch label words the list regex does not know
    pre=tail[:tail.find(" of ")] if " of " in tail[:120] else cont
    for W in (RULE_WORD,ART_WORD):
        if bool(W.search(head))!=bool(W.search(pre)) and re.search(r"[A-Za-zé]{3,}",pre.replace("and","").replace("or","")): return True
    return False

TITLE_WORD={"act":re.compile(r"[A-ZÀ-Ý][\w'’\-]*\s+Act\b|\bLoi\s+(?:sur|concernant|de|d['’]|relative|canadienne|constitutionnelle|électorale)",re.U),
            "reg":re.compile(r"[A-ZÀ-Ý][\w'’\-]*\s+Regulations\b|\bR[èe]glement\s+(?:sur|concernant|de|d['’]|relatif)"),
            "rules":re.compile(r"[A-ZÀ-Ý][\w'’\-]*\s+Rules\b|\bR[èe]gles\s+(?:des|de|sur)"),
            "code":re.compile(r"[A-ZÀ-Ý][\w'’\-]*\s+Code\b|\bCode\s+(?:criminel|civil|canadien|of|de)")}
def last_mention(d, r, g):
    """law key (or '?' when the reader could not place it) of the last row before r whose own words carry a title of kind g"""
    best=None
    for x in d["rows"]:
        if x["end"]>r["start"]: break
        if x["start"]==r["start"]: continue
        if x.get("key"):
            if kind_of(x["key"])==g: best=x["key"]
        elif x.get("result")!="context" and TITLE_WORD[g].search(x.get("text") or "") and not GEN.match(" "+(x.get("text") or "")[len((law_context._LABEL_HEAD_RE.match(x.get("text") or "") or re.match("","")).group(0)):]):
            best="?"
    return best
def reg_near(d, r, law, g):
    """'of the Act' beside a named regulation that is not this Act's own (quoted regulation text means its enabling Act)"""
    if g!="act": return False
    t=((TITLES.get(law) or ("",))[0] or "").split()
    stem=" ".join(t[:2]).lower()
    for k in near(d,r,2,1):
        if kind_of(k) in ("reg","rules"):
            kt=((TITLES.get(k) or (k,))[0] or "").lower()
            if not stem or stem not in kt: return True
    return False
def list_end_law(d, r, i):
    """L1: the row is a member of a list whose last member names the law ('section 2 and paragraph 3(a) of the Privacy Act')"""
    rows=d["rows"]; cur=r; hops=0
    if re.search(r"\b(?:of|de|du|des|under|in)\b",r.get("text") or ""): return None
    for x in rows[i+1:i+12]:
        if x["start"]<cur["end"]: continue
        gap_len=x["start"]-cur["end"]
        if gap_len>14: return None
        gap=(r["a"][cur["end"]-r["end"]:x["start"]-r["end"]]) if x["start"]-r["end"]<=200 else None
        if gap is None or not re.fullmatch(r"\s*,?\s*(?:and|or|et|ou|as well as|ainsi que)?\s*",gap,re.I): return None
        if x.get("key"):
            if x.get("result") not in ("named","defined") or not x.get("provision"): return None
            if not re.match(r"\s*(?:sub)?(?:sections?|paragraphs?|ss?\.|paras?\.?|s\b|articles?|alinéas?|paragraphes?|rules?|r[èe]gles?|\(?\d)",x.get("text") or "",re.I): return None
            if is_rule(x.get("text"))!=r["rl"] or bool(ART_WORD.search(x.get("text") or ""))!=bool(ART_WORD.search(r.get("text") or "")): return None
            return x["key"]
        if x.get("result")!="unresolved" or not x.get("provision"): return None
        cur=x; hops+=1
        if hops>4: return None
    return None
def head_law(d, r):
    """H1: the last own-line law title before the row (a heading of quoted legislation), when every law named between is that law"""
    best=None; between=set()
    for x in d["E"]:
        if x["end"]>r["start"]: break
        if not x.get("provision") and x["line"][0]<=3 and x["line"][1]<=45:
            best=x; between=set()
        elif best is not None: between.add(x["key"])
    if best is None or r["start"]-best["end"]>8000: return None
    if between-{best["key"]}: return None
    return best["key"]

from backend.ingest_v2 import constitution as _const
B9 = {}   # PORT: law id -> set of stored provision labels (the run read them from the batch 9 law XML)
CHARTER="canada.charter"
CH_SECS={"1","2","3","6","7","8","9","10","11","12","13","14","15","16","23","24","25","28","32","33"}
CONST_KEYS=("canada.constitution_act_1867","canada.constitution_act_1982")
def charter_fit(prov, text, key=CHARTER):
    lid=_const.law_for_key(key, prov, text)
    if not lid or lid not in B9: return None
    return lid if prov in B9[lid] else None
LH={}   # loose library habit: (rule label?, provision) -> {law: set(decisions)}; built on DEV only
def build_lh(D):
    t=collections.defaultdict(lambda: collections.defaultdict(set))
    for did,d in D.items():
        for r in d["rows"]:
            if is_truth(r): t[(r["rl"],r["provision"])][r["law_id"]].add(did)
    LH.clear(); LH.update({k:dict(v) for k,v in t.items()}); return LH
def loose_habit(r, minn=5, share=0.95):
    c=LH.get((r["rl"],r["provision"]))
    if not c: return None
    did=r["decision_id"]
    n={l:len(v)-(1 if did in v else 0) for l,v in c.items()}
    l=max(n,key=n.get); tot=sum(n.values())
    return l if tot>=minn and n[l]/tot>=share else None

# ---- "of that Act": the Act named just before ---------------------------------------------------------------------
THAT=re.compile(r"^\s*(?:\([\w.]+\)\s*)*(?>(?:,?\s*(?:(?:and|or|et|ou|to|à)\s+)?(?:(?:sub)?sections?\s+|paragraphe?s?\s+|articles?\s+|ss?\.\s*)?\(?\d[\w.()]*\s*)*),?\s*(?:of|under|in|de)\s+(?:that|the\s+said|the\s+same|cette|la\s+m[eê]me|ladite|ce|du\s+m[eê]me)\s+(?-i:(Act|Loi|Code|Regulations|R[èe]glement|Rules))\b", re.I)
def that_tail(r):
    own=r.get("text") or ""
    m=law_context._LABEL_HEAD_RE.match(own)
    return THAT.match((own[m.end():] if m else "")+(r.get("a") or "")[:120])
def that_law(d, r, g):
    best=None
    for x in d["rows"]:
        if x["end"]>r["start"]: break
        if x["start"]==r["start"]: continue
        if x.get("key"):
            if kind_of(x["key"])==g: best=x
        elif x.get("result")!="context" and TITLE_WORD[g].search(x.get("text") or "") and not that_tail(x) and not generic(x): best=None
    if best is None or r["start"]-best["end"]>500 or best.get("paragraph")!=r.get("paragraph"): return None
    return best["key"]
# ---- topic words: the words around the number against the stored wording of that label ----------------------------
_PT={"words":{},"idf":{}}
_W4=re.compile(r"[a-zà-ÿ]{4,}")
def topic(r, laws, min_idf=4.5):
    PW,IDF=_PT["words"],_PT["idf"]   # PORT: _PT is set by set_tables()
    ctx=set(_W4.findall(((r["b"] or "")[-300:]+" "+(r["a"] or "")[:250]).lower()))-set(_W4.findall((r.get("text") or "").lower()))
    out={}
    for l in laws:
        ws=PW.get(l,{}).get(r["provision"])
        sh=[w for w in ctx&ws if IDF.get(w,0)>=min_idf] if ws else []
        out[l]=(len(sh),sum(IDF[w] for w in sh))
    return out
def topic_pick(r, fits, kmin, ratio):
    if not fits: return None
    tp=topic(r,fits); ranked=sorted(fits,key=lambda l:-tp[l][1]); best=ranked[0]
    k,sc=tp[best]; sc2=tp[ranked[1]][1] if len(ranked)>1 else 0.0
    return best if (k>=kmin and sc>=ratio*sc2) else None

# ---- stop: a law the store does not hold is in play in this paragraph or the one before ----------------------------
def unknown_paras(d):
    if "unk" in d: return d["unk"]
    out=set(); dm=defmap(d)
    for x in d["rows"]:
        p=x.get("paragraph")
        if p is None: continue
        k=x.get("key")
        if k:
            if k.startswith("NF:") or (not k.startswith("canada.c") and not FIT.get(k)): out.add(p)
        elif x.get("result")=="unresolved":
            sa=short_after(x)
            if sa and sa[0].split(" ")[0].lower() not in GENERIC_TERMS and sa[0] not in dm and sa[0] not in ACR and sa[0].split(" ")[0] not in dm: out.add(p)
            elif not x.get("provision") and x.get("reason")=="no_law" and re.search(r"\b(?:Act|Code|Loi|Regulations|Ordinance|By-law|Statute)\b",x.get("text") or ""): out.add(p)
    d["unk"]=out
    return out
def unknown_near(d, r):
    p=r.get("paragraph")
    if p is None: return False
    u=unknown_paras(d)
    return p in u or (p-1) in u
ACR={}  # library acronym table, filled by build_acr()
def build_acr(D, min_dec=8, share=0.97):
    c=collections.defaultdict(collections.Counter)
    for d in D.values():
        for t,laws in defmap(d).items():
            if t.lower() in GENERIC_TERMS or " " in t and t.split()[0].lower() in ("former","new","old"): continue
            for l in laws: c[t][l]+=1
    out={}
    for t,cc in c.items():
        l,n=cc.most_common(1)[0]; tot=sum(cc.values())
        if tot>=min_dec and n/tot>=share and re.fullmatch(r"[A-Z][A-Za-z]*[A-Z][A-Za-z]*(?: Act| Regulations| Rules)?",t): out[t]=l
    ACR.clear(); ACR.update(out); return out
POSSESSIVE=re.compile(r"[A-Z][\w.\-]*['’]s\s*$")
QUOTED=("R2_inside_quoted_text",)
def _decide(d, r, hidden=False, i=None):
    """-> (rule, law, info) or None"""
    prov=r["provision"]
    if not hidden and POSSESSIVE.search(r.get("b") or ""): return None     # "IRPA's section 65 and paragraph 130(1)(b) of the Regulations"
    if not hidden:
        tm=that_tail(r)
        if tm:
            g=GK.get(tm.group(1).lower()); tlaw=that_law(d,r,g) if g else None
            if tlaw and tlaw.startswith(("acts/","regulations/")) and fit(tlaw,prov)=="exact" and not label_mix(r): return ("A1_of_that_Act_last_named",tlaw,g)
            return None        # "of that Act" never falls through to a bare-number rule
    sl=None if hidden else short_law(d,r)
    th0=thread(d,r); tl=next(iter(th0)) if len(th0)==1 else None        # the decision's own tie for this section number
    s=None
    if sl:
        term,law,cc,after=sl
        gen=term.lower() in GENERIC_TERMS or term in ("Regulation",)
        if not gen:
            if cc is None and term in ACR and not label_mix(r): return ("S1b_acronym_library",ACR[term],term)
            if law and not label_mix(r) and law.startswith(("acts/","regulations/")): return ("S1a_acronym_defined",law,term)
            return None   # the words name something else: never infer
    g=None if hidden else generic(r)
    if g and g!="const":
        span=(r["start"],r["end"])
        c=collections.Counter(x["key"] for x in d["E"] if (x["start"],x["end"])!=span and kind_of(x["key"])==g)
        fits=[k for k in c if fit(k,prov)=="exact"]
        defmap(d); dlaw=None   # called for its side effect: it fills d["dpos"], read just below
        if sl and sl[2]:
            before=[l for p,l in d["dpos"][sl[0]] if p<r["start"]]
            if before and len(set(before))==1 and len(sl[2])==1: dlaw=before[0]
        if label_mix(r): return None
        if len(fits)==1:
            law=fits[0]
            if tl not in (None,law): return None
            if dlaw==law: return ("G1_generic_defined_onlyfit",law,g)
            if dlaw is None and c.most_common(1)[0][0]==law and c[law]>=3 and c[law]/sum(c.values())>=0.6:
                lm=last_mention(d,r,g)
                if lm==law and not reg_near(d,r,law,g): return ("G2_generic_top_onlyfit_lastmention",law,g)
        elif len(fits)>1 and dlaw in fits:
            th=thread(d,r)
            if len(th)==1 and dlaw in th: return ("G3_generic_defined_thread",dlaw,g)
        if tl and kind_of(tl)==g and fit(tl,prov)=="exact":
            s4=signals(d,r)
            if s4.get("cthr")==tl and not other_name(r,tl): return ("G4_generic_thread+contextthread",tl,g)
        if fits and r["top"] not in ("1","2") and not r["rl"] and not unknown_near(d,r):
            b5=topic_pick(r,fits,3,2.0)
            if b5 and tl in (None,b5) and (dlaw in (None,b5)) and not other_name(r,b5) and not reg_near(d,r,b5,g): return ("G5_generic+topic_words",b5,g)
        return None       # 'of the Act' that the rules above cannot place: do not treat as a bare number
    if not hidden and i is not None:
        ll=list_end_law(d,r,i)
        if ll and fit(ll,prov)=="exact" and tl in (None,ll): return ("L1_list_law_named_at_end",ll,None)
    if not hidden and short_after(r): return None   # some other capitalised name follows: leave
    quoted = r["rule"] in QUOTED or "outside_paragraphs" in (r.get("flags") or ())
    if tl==CHARTER and not r["rl"] and r["top"] in CH_SECS and th0[CHARTER]>=3:
        if thread(d,r,True).get(CHARTER,0)>=2 and not (set(near(d,r,2,0))-{CHARTER}) and charter_fit(prov,r.get("text")):
            return ("CH1_charter_thread3_exact2_no_other_law_near",CHARTER,None)
        return None
    if tl in CONST_KEYS and not r["rl"] and th0[tl]>=3:
        if thread(d,r,True).get(tl,0)>=2 and not (set(near(d,r,2,0))-{tl,CHARTER}) and charter_fit(prov,r.get("text"),tl) and not [k for k in named_excl(d,r) if k!=tl and fit(k,prov)=="exact"]:
            return ("CO1_constitution_act_thread3_exact2",tl,None)
        return None
    s=signals(d,r)
    thr,cthr,ufit,hab=s.get("thr"),s.get("cthr"),s.get("ufit"),s.get("habit")
    if s.get("thr_conf"):
        x=s.get("thx2")
        if x and s.get("near")==x and fit(x,prov)=="exact" and x.startswith(("acts/","regulations/")) and r["rule"] not in QUOTED and (hidden or not other_name(r,x)): return ("X1_conflict_exacttie2+only_law_near",x,None)
        return None
    old_imm = "canada.immigration_act" in d["dom"]
    def ok(l):
        if old_imm and l in ("acts/I-2.5","regulations/SOR-2002-227") and not hidden and (r["rule"] in QUOTED or "outside_paragraphs" in (r.get("flags") or ())): return False
        return fit(l,prov)=="exact" and (hidden or not other_name(r,l))
    p1=None if hidden else pass1_law(r)
    unk=(not hidden) and unknown_near(d,r)
    if thr and thr==cthr and ok(thr) and (not unk or s.get("thx2")==thr): return ("B2_thread+contextthread",thr,None)
    if unk: return None
    if thr and p1==thr and ok(thr) and not quoted: return ("B4a_thread+pass1",thr,None)
    if hab and hab in s["_named"] and not quoted and ok(hab) and thr in (None,hab) and cthr in (None,hab): return ("B1_habit_named",hab,None)
    if ufit and ufit==cthr and thr is None and ok(ufit): return ("B3_onlyfit+contextthread",ufit,None)
    if thr and s.get("thx2")==thr and s.get("dom")==thr and ok(thr) and not quoted and s.get("prev") in (None,thr) and cthr in (None,thr): return ("B6_exacttie2+dominant",thr,None)
    if ufit and thr is None and ok(ufit) and not quoted and cthr in (None,ufit) and loose_habit(r)==ufit: return ("U2_onlyfit+loose_library_habit",ufit,None)
    if thr and s.get("thx2")==thr and s.get("near")==thr and ok(thr) and not quoted: return ("B5_exacttie2+only_law_nearby",thr,None)
    if not r["rl"] and r["top"] not in ("1","2"):
        fits=[k for k in s["_fits"] if k.startswith(("acts/","regulations/"))]
        if thr and thr in fits and cthr in (None,thr) and ok(thr) and topic_pick(r,fits,2,2.0)==thr: return ("TP1_thread+topic_words",thr,None)
        if not thr and fits:
            if len(fits)==1 and cthr in (None,fits[0]) and ok(fits[0]) and topic_pick(r,fits,3,2.0)==fits[0]: return ("TP2_onlyfit+topic_words",fits[0],None)
            if len(fits)>1:
                b=topic_pick(r,fits,4,3.0)
                if b and cthr in (None,b) and ok(b) and not quoted: return ("TP3_severalfit+topic_words",b,None)
    if not hidden and quoted:
        h=head_law(d,r)
        if h and ok(h) and thr in (None,h) and cthr in (None,h): return ("H1_heading_scope",h,None)
    return None


SOURCE_NOTE=re.compile(r"\b(?:ch?|chap)\.\s*[\w.\-‑]+\s*,\s*$",re.I)
_ANY_TITLE=re.compile(r"[A-ZÀ-Ý][\w'’\-]*,?\s+(?:Act|Code|Regulations|Rules|Order)\b|\b(?:Loi|R[èe]glement|R[èe]gles|Code)\s+(?:sur|concernant|de|des|du|d['’]|relati|canadien|criminel|civil)")
def title_on_line(d, r):
    """a law title sits on the same line before the number and the reader has no named row for it there"""
    n=min(r["line"][0],300)
    if n<=0: return False
    pre=(r.get("b") or "")[-n:]
    if not _ANY_TITLE.search(pre): return False
    lo=r["start"]-n
    return not any(x.get("key") and lo<=x["start"]<r["start"] for x in d["E"])
PROPOSED=re.compile(r"\b(?:proposed|draft)\s+(?:Act|legislation|bill|regulations?)\b|\bBill\s+[CS]-?\d",re.I)
def decide(d, r, hidden=False, i=None):
    got=_decide(d,r,hidden,i)
    if not got: return None
    k,law,info=got
    if not hidden and SOURCE_NOTE.search(r.get("b") or ""): return None      # "1980-81-82-83, ch. 143, art. 3": an amendment note
    if not hidden and not k.startswith(("S1","G","A1","L1")) and title_on_line(d,r): return None
    if not k.startswith("S1"):
        # a "Rule 29" is never an Act's section; an inferred law for a rule label must be a set of rules
        if r["rl"] and kind_of(law)!="rules": return None
        if not hidden:
            t=r.get("text") or ""
            if t[:8].isupper() and r["line"][0]<=2: return None          # "SECTION 1" as a French Division heading line
            if k.startswith(("CH1","CO1")) and PROPOSED.search((r.get("b") or "")[-300:]): return None
    return got


# ---------------------------------------------------------------- the run's final.py loop (picks for one decision)
def worker_a_picks(D, tight_law_fn=None):
    """PORT of final.py: D = {decision_id: prepared decision}. Returns the pick dicts of the run's picks_all.jsonl.gz
    (rows the merged tight thread already answers with the same law are left out, as in the run)."""
    out = []
    for did, d in D.items():
        prep(d)
        for i, r in enumerate(d["rows"]):
            if not is_target(r):
                continue
            got = decide(d, r, False, i)
            if not got:
                continue
            t = tight_law(d, r)
            k, law, info = got
            f = "const" if law.startswith("canada.c") else fit(law, r["provision"])
            if t == law:
                continue
            out.append({"decision_id": did, "court": d["court"], "start": r["start"], "end": r["end"], "text": r["text"],
                        "provision": r["provision"], "extract_rule": r["rule"], "rule": k, "law": law, "fit": f,
                        "quoted": r["rule"] in QUOTED or "outside_paragraphs" in (r.get("flags") or ())})
    return out
