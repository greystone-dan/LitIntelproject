"""Link-gap guards and tiers (T1/T2): the second stage of the 2026-12-04 overnight run, ported from research scripts.

Offline only; reads nothing, writes nothing. A candidate pick is (worker, rule, law, fit) for a reference key
(decision_id, start, end, provision, group_index). The workers' rules (A, B, C) produce the picks; this module
applies the text guards 1-26 to each pick, then assigns the tier (T1, T2, T3 or conflict).

Ported verbatim from N/guards.py of the run (logic unchanged), with these deliberate changes, each marked "PORT:":
  - tables (titles, acronyms) and decision text are passed in, not read from D:/ pickles;
  - reviewer finding 1 (guards 27, 28): the "words after the number name another instrument" check now applies to
    EVERY pick, topic-word picks included, and list members of one reference must agree;
  - reviewer finding 3: seven of the 25 hand-listed enactment years (YEAR) are changed (YEAR_FIXES). ALL 25 years are
    from memory and NOT yet checked against the law XML; no test reads any XML. Do not trust the output until the PC
    thread's table (law id, first S.C. citation year in the XML, year in the list) has been posted and read.
Set ``apply_findings=False`` in ``run_guards`` to reproduce the run exactly.
"""
from __future__ import annotations

import collections
import re

CAN = {"canada.constitution_act_1867": "acts/CONST-1867", "canada.constitution_act_1982": "acts/CONST-1982"}


def _norm(law):
    return CAN.get(law, law)


def _same(a, b):
    a, b = _norm(a), _norm(b)
    return a == b or {a, b} == {"canada.charter", "acts/CONST-1982"}


def grade(law, t):
    """right / wrong / unk of a pick against an answer-sheet label (as the run graded it)"""
    if not t or t.upper().startswith("CANNOT TELL"):
        return "unk"
    if t.startswith("OTHER") and "Charter of Rights and Freedoms" in t and "Quebec" not in t and "Québec" not in t:
        t = "canada.charter"
    if t.startswith(("NF:", "OTHER", "NOT A LAW")):
        return "wrong"
    return "right" if same(law, t) else "wrong"


def nid(x):
    return x[2:] if x and x.startswith("K:") else x


def same(a, b):
    return bool(a) and bool(b) and _same(nid(a), nid(b))


# PORT: tables are module state set once by set_tables(); the run loaded them from pickles at import.
TITLES: dict = {}
ACR: dict = {}
ID2T: dict = collections.defaultdict(set)
_CHARTER_TITLES = ("canadian charter of rights and freedoms", "canadian charter", "charter of rights and freedoms",
                   "charter of rights", "charte canadienne des droits et libertés", "charte canadienne",
                   "charte des droits et libertés")


def set_tables(titles, acronyms):
    """titles: lower-case law title -> law id (C/titles.pkl); acronyms: IRPA -> law id (A/acr.pkl)"""
    TITLES.clear()
    TITLES.update(titles)
    for t in _CHARTER_TITLES:
        TITLES.setdefault(t, "canada.charter")
    ACR.clear()
    ACR.update(acronyms)
    ID2T.clear()
    for t, i in TITLES.items():
        ID2T[nid(i)].add(t)

GENERIC={"act","loi","regulations","regulation","règlement","reglement","rules","règles","regles","code","statute"}
LAWWORD=re.compile(r"\b(?:Act|Code|Regulations?|Rules|Convention|Charter|Charte|Loi|R[èe]glement|R[èe]gles|Orders?|Covenant|Treaty|Agreement|Protocol|Declaration|Tariff|Guidelines?|Manual|Bill|By-law|Constitution|Policy|Directive)\b")
CITE_CUT=re.compile(r",?\s*\(?\b(?:R\.?\s?S\.?\s?C\.?|S\.?\s?C\.?|L\.?\s?R\.?\s?C\.?|L\.?\s?C\.?|S\.?\s?R\.?\s?C\.?|SOR|DORS|C\.R\.C\.?|R\.S\.[A-Z]\.?|S\.[A-Z]\.|c\.|ch\.)\s*[\d(,/]")
def lookup(name):
    x=re.sub(r"\s+"," ",name.lower().strip(" :,.;\"“”«»"))
    for c in (x, x[4:] if x.startswith("the ") else None, re.sub(r"\s*\([^)]*\)\s*$","",x)):
        if c and c in TITLES: return TITLES[c]
    return None
# ---------- decision-level tables
BR=re.compile(r"\(\s*(?:hereinafter,?\s+|hereafter,?\s+|ci-après,?\s+|collectively,?\s+)?(?:(?:referred to as|called)\s+)?(?:the\s+|l[ae]\s+|les\s+|l['’]\s*)?(?:[“\"«]\s*(?:the\s+|l[ae]\s+|l['’]\s*)?(?P<a>[^”\"»()]{2,45}?)\s*[”\"»]|(?P<b>[A-ZÀ-Ý][\w’'\-]*(?:\s+[A-ZÀ-Ý][\w’'\-]*){0,3}))\s*\)")
CAPW=re.compile(r"(?<![\w’'])[A-ZÀ-Ý]")
def title_before(seg):
    """law title that ends immediately before the bracket (only citation text may sit between). returns law id, 'UNK' (looks like a law we cannot place), or None"""
    seg=seg.rstrip()
    m=re.search(r",?\s*\(?as\s+(?:rep|am|amended|repealed)\.?\s+by|,?\s*\(?(?:mod|modifiée?|abrogée?|abr)\.?\s+par",seg)
    if m:                                   # guard 23: 'X, as am. by Y (ACR)' binds ACR to X; 'as rep.' -> abstain
        if re.search(r"rep|abr",m.group(0)): return "REP"
        seg=seg[:m.start()]
    # use the LAST title: cut citation that follows the last title-ish word
    ends=[len(seg)]+[x.start() for x in CITE_CUT.finditer(seg)]+[i for i,ch in enumerate(seg) if ch==","]
    best=None
    for e in sorted(set(ends),reverse=True):
        gap=seg[e:]
        if len(gap)>75 or re.search(r"\b(?:and|or|et|ou)\b|;|\bAct\b|\bLoi\b|Regulations|R[èe]glement|\bCode\b|\bRules\b",gap): continue
        body=seg[:e]
        for s in [x.start() for x in CAPW.finditer(body[-160:])]:
            cand=body[-160:][s:]
            if len(cand)<5: break
            l=lookup(cand)
            if l: return l
        if best is None and re.search(r"(?:\b(?:Act|Code|Regulations?|Rules|Convention|Charter|Covenant|Protocol|Order)(?:,\s*(?:1[89]|20)\d\d)?|\b(?:Loi|R[èe]glement|R[èe]gles|Convention|Charte)\s[^.;()\n]{3,80})$",body.rstrip(" ,")): best="UNK"
    return best
class Dec:
    def __init__(s,text):  # PORT: the decision text is passed in
        s.t=t=text or ""
        s.charter=bool(re.search(r"\bChart(?:er|e)\b",t))
        s.nprop=len(re.findall(r"\bPropos(?:ed|al for an)\s+(?:Act|legislation)\b|\bproposed\s+bill\b|\bprojet\s+de\s+loi\b",t,re.I))
        dm=collections.defaultdict(list)
        for m in BR.finditer(t):
            term=(m.group("a") or m.group("b")).strip()
            if m.group("b") and not (term.isupper() or term.split()[-1].lower() in GENERIC or LAWWORD.search(term)): continue
            law=title_before(t[max(0,m.start()-240):m.start()])
            if law: dm[term.lower()].append((m.start(),law,t[max(0,m.start()-110):m.start()]))
        s.dm=dm
    def defn(s,term,pos):
        L=s.dm.get(term.lower())
        if not L: return None
        prev=[x for x in L if x[0]<pos]
        return (prev[-1] if prev else L[0])[1]
    def defseg(s,term,pos):
        L=s.dm.get((term or '').lower())
        if not L: return None
        prev=[x for x in L if x[0]<pos]
        return (prev[-1] if prev else L[0])[2]
# ---------- row-level helpers
NAME=r"(?P<pre>(?:former|new|old|previous|earlier|ancienne|nouvelle)\s+)?(?P<name>[A-ZÀ-Ý][\w'’\-]*(?:(?:\s+(?:of|and|on|for|the|respecting|sur|de|des|du|la|le|les|et|d['’]|l['’]))*\s+[A-ZÀ-Ý][\w'’\-]*){0,8})"
OWN=re.compile(r"\b(?:of|under|de|du|des)\s+(?:the\s+|la\s+|le\s+|les\s+|l['’]\s*|that\s+|said\s+|same\s+)?(?:[\"“«]\s*)?"+NAME)
TAIL=re.compile(r"^\s*(?:\([\w.]+\)\s*)*(?:,?\s*(?:(?:and|or|et|ou|to|à)\s+)?(?:(?:sub)?sections?\s+|paragraphe?s?\s+|articles?\s+|alinéas?\s+|ss?\.\s*|paras?\.?\s*)?\(?\d[\w.()]*\s*){0,6},?\s*(?:of|under|de|du|des)\s+(?:the\s+|la\s+|le\s+|les\s+|l['’]\s*|that\s+|said\s+|same\s+)?(?:[\"“«]\s*)?"+NAME)
PREP=re.compile(r"(?:\b(?P<p>[A-Z][A-Za-z]{1,12})['’]s|\b(?P<q>[A-Z]{3,8}),?)\s+$")
STOP={"THE","AND","SECTION","SECTIONS","ARTICLE","ARTICLES","RULE","RULES","PART","SEE","ACT","LOI","PARTIE","SUBSECTION","PARAGRAPH","ANNEX","ANNEXE","APPENDIX","SCHEDULE","NOTE","CANADA","COURT","WHEREAS","ORDER","JUDGMENT"}
def resolve(D,s,e,name,former,rest):
    t=D.t; words=name.split()
    ym=re.match(r",\s*(1[89]\d\d|20\d\d)\b",rest)
    for n in range(len(words),0,-1):
        c=" ".join(words[:n])
        if n==len(words) and ym:
            l=lookup(c+", "+ym.group(1))
            if l: return "law",l,c+", "+ym.group(1),former
        d=D.defn(c,s)
        if d: return ("unk" if d in ("UNK","REP") else "law"),(None if d in ("UNK","REP") else d),c,former
        if c.lower() in ("charter","charte"):
            if re.search(r"Qu[ée]bec|qu[ée]b[ée]coise|de la personne|Human Rights",t[max(0,s-200):e+200]) : return "unk",None,c,former
            return "law","canada.charter",c,former
        l=lookup(c)
        if l: return "law",l,c,former
        if c in ACR: return "law",ACR[c],c,former
        if n==1 and c.lower() in GENERIC: return "gen",None,c,former
    if LAWWORD.search(name) or (words[0].isupper() and 2<=len(words[0])<=8 and words[0] not in STOP): return "unk",None,name,former
    return None,None,name,former
def row_name(D,k):
    """-> (kind, law, name, former, src). kind: 'law' resolved id, 'unk' a law we cannot place, 'gen' generic term, None"""
    t=D.t; s,e=k[1],k[2]; own=t[s:e]; tail=t[e:e+140]
    m=OWN.search(own); src="own"
    if not m: m=TAIL.match(tail); src="tail"
    if m:
        rest=(own[m.end():] if src=="own" else "")+(tail if src=="own" else tail[m.end():])
        return resolve(D,s,e,m.group("name"),bool(m.group("pre")),rest)+(src,)
    m=PREP.search(t[max(0,s-40):s])
    if m:
        c=m.group("p") or m.group("q")
        if c in STOP: return None,None,None,False,None
        d=D.defn(c,s)
        if d: return ("unk" if d in ("UNK","REP") else "law"),(None if d in ("UNK","REP") else d),c,False,"pre"
        if c in ACR: return "law",ACR[c],c,False,"pre"
        l=lookup(c)
        if l: return "law",l,c,False,"pre"
        if c.isupper(): return "unk",None,c,False,"pre"
    return None,None,None,False,None
FWD=re.compile(r"\b(?:of|under|de|du|des|en vertu de)\s+(?:the\s+|la\s+|le\s+|les\s+|l['’]\s*)?(?:[\"“«]\s*)?"+NAME)
FACR=re.compile(r"^[\s,]{0,3}\(?(?:of\s+(?:the\s+)?)?(?P<name>[A-Z]{3,8})\b")
def fwd_name(D,k):
    """guard 10: a law named within ~60 chars after the reference or list (same sentence)"""
    t=D.t; s,e=k[1],k[2]; tail=t[e:e+150]
    if not k[3]: return None,None,None,False        # a title row names itself
    cut=re.search(r"[.;]\s|\n|[()]|\bwhich\b|\bqui\b",tail); lim=min(60,cut.start() if cut else 60)
    m=FACR.match(tail)
    if m and m.group("name") not in STOP: return resolve(D,s,e,m.group("name"),False,tail[m.end():])
    m=FWD.search(tail)
    if m and m.start()<=lim and not re.search(r"\d|\b(?:sections?|articles?|paragraphs?|ss?\.|paras?\.)",tail[:m.start()]): return resolve(D,s,e,m.group("name"),bool(m.group("pre")),tail[m.end():])
    return None,None,None,False
PROV=re.compile(r"\bN\.?L\.?\b(?!\s*R\b)|\bNewfoundland\b|\bof (?:New Brunswick|Ontario|Alberta|Manitoba|Saskatchewan|British Columbia|Nova Scotia|Quebec|Québec|Prince Edward Island)\b|\b(?:R\.?S\.?|S\.?)(?:N\.?B|O|B\.?C|A|Q|N\.?S|M|S|P\.?E\.?I|N\.?L|Y|N\.?W\.?T)\.?,?\s*\(?(?:1[89]|20)\d\d|\bL\.?R\.?Q\.?\b|\bRLRQ\b|\bCQLR\b|\bC\.?C\.?S\.?M\.?\b|\((?:Ont|Alta|Que|Qc|Man|Sask|B\.C|N\.S|N\.B|P\.E\.I|N\.L|Nfld)\.?\)")
AMEND=re.compile(r"(?:\b(?:R\.?\s?S\.?|L\.?\s?R\.?)(?:\s?C\.?)?,?\s*\(?1985\)?|\b(?:1[89]|20)\d\d(?:[-‑]\d+)*),\s*(?:c|ch|chap)\.\s*[\w.\-‑]+(?:\s*\([^)]*\))?,\s*(?:(?:ss?|arts?)\.?\s*)?$")
ENACT=re.compile(r"\b(?:S\.?\s?C\.?|L\.?\s?C\.?|R\.?\s?S\.?\s?C\.?|L\.?\s?R\.?\s?C\.?|S\.?\s?R\.?\s?C\.?)\s*,?\s*\(?(?:1[89]|20)\d\d\)?(?:[-‑]\d+)*,\s*(?:c|ch|chap)\.?\s*[\w.\-‑]+(?:\s*\([^)]*\))?,\s*(?:(?:ss?|arts?)\.?\s*)?$")
DOCW=re.compile(r"\b(?:pages?|lines?|lignes?|lease|bail|affidavit|transcript|transcription|documents?|exhibit|pi[èe]ce)\b",re.I)
NOLAWACR={"RPD","RAD","IAD","PRRA","CBSA","RCMP","CRA","CIC","IRCC","IRB","CRDD","SPR","SAR","ERAR","GRC","ARC","CISR","USA","FCA","SCC","SCR","FCR","DLR","CAF","CSC","CEO","PRA","TFWP","LMIA","CAIPS","FOSS","GCMS","NOC","PSLRB","PSC","CHRC","CHRT","CRTC","MNR","TCC","HRSDC","CPP","EI","NOA","NOC","ANDA","NOAs","WIPO","UNHCR","IFA","PRAA","MPSEP","MCI"}
def cite_disagrees(raw,pick):
    code=(nid(pick) or "").split("/")[-1]
    chs=re.findall(r"\b[A-Z]-\d+(?:\.\d+)?\b",raw)
    sors=[a+"-"+b for a,b in re.findall(r"(?:SOR|DORS)\s*[/‑\- ]\s*(\d{2,4})\s*[‑\-]\s*(\d+)",raw)]
    if (nid(pick) or "").startswith("acts/"):
        return bool(sors) or (bool(chs) and code not in chs)
    if code.startswith(("SOR-","SI-")):
        if sors: return ("SOR-"+sors[0])!=code and not code.endswith(sors[0][-len(sors[0])+2:] if len(sors[0].split("-")[0])==4 else sors[0])
        return bool(chs)
    return False
def row_flags(D,k,rn,fw):
    """pick-independent guards 11-14,18"""
    t=D.t; s,e=k[1],k[2]; own=t[s:e]; f=set()
    ps=max(t.rfind("\n",max(0,s-300),s),s-300,0); w=t[ps:e+150]
    if PROV.search(w): f.add(11)
    if rn[0]!="law" and k[3]:
        pieces=re.split(r"(?<=[.;])\s+(?=[A-ZÀ-Ý\[“\"])|\n",t[max(0,s-400):s]); win=" ".join(pieces[-2:])+own+t[e:e+60].split(". ")[0]
        for m in re.finditer(r"\b([A-Z]{3,8})\b(\s+(?:Rules?|Regulations|Act)\b)?",win):
            a=m.group(1)
            if a in STOP or a in NOLAWACR: continue
            d=D.defn(a,s)
            if (d in ("UNK","REP") and a not in ACR and not lookup(a)) or (m.group(2) and not d and a not in ACR and not lookup(a)): f.add(12); break
    pre=t[max(0,s-70):s]; lab=re.match(r"\s*(?:ss?|arts?|sections?|articles?)\b\.?",own,re.I)
    m=AMEND.search(pre)
    if m and (lab or re.search(r"(?:ss?|arts?)\.?\s*$",pre)): f.add(13)
    if (ENACT.search(pre) and (lab or re.search(r"(?:ss?|arts?)\.?\s*$",pre))) or (t[max(0,s-1):s]=="[" and t[e:e+1]=="]") or re.match(r"^\[\d{1,4}\]$",own.strip()): f.add(18)
    if re.match(r"\s*(?:paragraphs?|paras?\b\.?|paragraphes?)",own,re.I) and k[3] and rn[0] is None and fw[0] is None and DOCW.search(t[max(0,s-150):e+150]): f.add(14)
    if re.match(r"\s*(?:(?:of|in|de|du|dans)\s+)?(?:(?:the|its|his|her|their|la|le|les|sa|son|ses)\s+)?(?:[A-Z][\w’'\-]*\s+){0,3}(?:decision|reasons|report|d[ée]cision|motifs|rapport)",t[e:e+70],re.I) and rn[0] is None: f.add(22)
    tp=top(k[3])
    if tp and not re.search(r"(?<!\d)(?<!\d\.)"+re.escape(tp)+r"(?!\d)",own): f.add(26)
    return f
TL_EN=re.compile(r"^(?:the\s+)?[A-ZÀ-Ý][^\n.;?!]{2,110}?\b(?:Act|Code|Regulations?|Rules|Orders?|Charter|Tariff|By-law|Convention)(?:,?\s+(?:1[89]|20)\d\d)?(?:\s*\([^)]*\))?$")
TL_FR=re.compile(r"^(?:Loi|R[èe]glement|R[èe]gles|Code|D[ée]cret|Ordonnance|Charte|Arr[êe]t[ée]|Tarif|Convention)\b[^\n.;?!]{3,110}$")
def is_title_line(line):
    x=line.strip().strip("*_ \t")
    if not 5<=len(x)<=160: return None
    x=x.rstrip(":").strip(); m=CITE_CUT.search(x)
    if m: x=x[:m.start()].strip()
    if not 5<=len(x)<=120: return None
    if TL_EN.match(x):
        w=[y for y in re.findall(r"[A-Za-zÀ-ÿ’'\-]+",x) if len(y)>3]
        if w and sum(1 for y in w if y[0].isupper())*2>=len(w): return x
    if TL_FR.match(x) and len(x.split())<=16: return x
    return None
def nearest_title(D,s,back=8000):
    t=D.t; lo=max(0,s-back); seg=t[lo:s]; lines=seg.split("\n"); pos=len(seg)
    for i in range(len(lines)-1,0,-1):
        ln=lines[i]; pos-=len(ln)
        if i==len(lines)-1:
            cand=is_title_line(ln) if ln.rstrip().endswith(":") else None
        else: cand=is_title_line(ln)
        if cand: return cand,lookup(cand),seg[pos+len(ln):],ln,i!=len(lines)-1
        pos-=1
    return None
def title_agrees(title,law_of_title,pick):
    if law_of_title: return same(law_of_title,pick)
    tl=title.lower()
    return any(len(x)>=8 and (x in tl or tl in x) for x in ID2T.get(nid(pick),()))
YEAR_RUN={"acts/I-2.5":2001,"acts/F-7":1970,"acts/I-3.3":1970,"acts/C-46":1953,"acts/T-13":1952,"acts/C-29":1976,"acts/H-6":1976,"acts/P-21":1982,"acts/A-1":1982,"acts/E-5.6":1996,"acts/E-15":1970,"acts/C-42":1921,"acts/P-4":1935,"acts/L-2":1966,"canada.charter":1982,"acts/CONST-1982":1982,"acts/C-8":1965,"acts/O-9":1951,"acts/U-1":1971,"acts/P-33.01":2003,"acts/P-35":1967,"acts/C-50":1953,"acts/N-5":1950,"acts/C-44.6":1992,"acts/Y-1.5":2002}
# PORT: reviewer finding 3. The run's hand list gave, for several Acts, the year of the Act's own number or the year
# of assent instead of the first year printed in its S.C. citation ("S.C. 1974-75-76, c. 108" is the Citizenship Act
# of 1976). SCITE reads the FIRST year of a citation, so a correct citation of the current Act was called "older".
# Seven corrected below; each is from memory of the enacting citation and MUST be checked against the law XML
# (open item: the PC thread prints the enactment citation year for all 25 keys).
YEAR_FIXES={"acts/C-29":1974,"acts/P-21":1980,"acts/A-1":1980,"acts/C-8":1964,"acts/U-1":1970,"acts/P-35":1966,"acts/C-50":1952}
YEAR=dict(YEAR_RUN)
def use_year_fixes(on=True):
    YEAR.clear()
    YEAR.update(YEAR_RUN)
    if on:
        YEAR.update(YEAR_FIXES)


def enact(law):
    law=nid(law); m=re.match(r"regulations/(?:SOR|SI)-(\d{4}|\d{2})-",law or "")
    if m: y=int(m.group(1)); return y if y>1900 else 1900+y
    return YEAR.get(law)
FORMER=re.compile(r"1[89]\d\d\s+(?:[A-Z][\w’'\-]*\s+){1,4}Act|\b(?:former|old|previous|earlier|repealed|predecessor)\s+(?:[A-Z][\w’'\-]*\s+){0,4}(?:Act|Regulations|Rules|Code|section|subsection|provision|legislation)\b|\bancien(?:ne)?s?\s+(?:Loi|loi|R[èe]glement|r[èe]glement|R[èe]gles|article|paragraphe|texte)\b|\bas it (?:then )?(?:read|stood)\b|\bthen (?:sub)?section\b|\bnow (?:sub)?section\b|\b(?:was|were|since) repealed\b|\b(?:1[89]\d\d|20\d\d) Act\b|\bLoi de (?:1[89]\d\d|20\d\d)\b")
SCITE=re.compile(r"\b(?:R\.?\s?S\.?\s?C\.?|S\.?\s?R\.?\s?C\.?|S\.?\s?C\.?|L\.?\s?R\.?\s?C\.?|L\.?\s?C\.?|Act,|Act of)\s*,?\s*\(?(1[89]\d\d|20\d\d)\b")
CASEY=re.compile(r"\[(1[89]\d\d|20\d\d)\]\s*\d*\s*[A-Z]|\((1[89]\d\d|20\d\d)\),\s*\d+\s+[A-Z]|\b(1[89]\d\d|20\d\d)\s+(?:SCC|FCA|FC|CAF|CF|CSC|FCT)\s+\d")
BILL=re.compile(r"\b(?:proposed|draft)\s+(?:[A-Z]\w+\s+){0,3}(?:Act|legislation|bill|regulations?|amendments?|section|subsection|provision)\b|\bBill\s+[CS]-?\s?\d|\bprojet\s+de\s+(?:loi|r[èe]glement)\b|\bProposal\s+for\s+an\s+Act\b|\bProposed\s+Act\b|\bloi\s+propos[ée]e\b|\bclause\s+\d+\s+of\s+the\s+Bill\b",re.I)
def former_cue(D,k,law):
    t=D.t; s,e=k[1],k[2]; ps=t.rfind("\n",max(0,s-400),s); ps=max(ps,s-400,0)
    w=t[ps:e+110]
    if FORMER.search(w): return "former-words"
    y=enact(law)
    for m in SCITE.finditer(w):
        yy=int(m.group(1))
        if (y and yy<y) or (not y and yy<1985 and re.match(r"R|S\.?\s?R|L\.?\s?R",m.group(0))): return "older-year"
    if y:
        back=t[max(0,s-2500):s]
        cs=list(CASEY.finditer(back))
        if cs:
            m=cs[-1]; yy=int(next(g for g in m.groups() if g)); btw=back[m.end():]
            opn=btw.count("“")+btw.count("«"); cl=btw.count("”")+btw.count("»")
            if yy<y and (opn>cl or not re.search(r"\n\s*\[\d{1,4}\]",btw)) and len(btw)<1800: return "older-case"
    return None
def bill_cue(D,k,kind):
    t=D.t; s,e=k[1],k[2]
    if BILL.search(t[max(0,s-600):e+150]): return True
    return D.nprop>=5 and kind is None
CHSEC={"1","2","7","8","9","10","11","12","13","14","15","24"}
def top(p):
    m=re.match(r"\s*(\d+(?:\.\d+)?)",p or ""); return m.group(1) if m else None
SHORTFAM=("A:S1","A:G1","A:G3","C:D1","C:D2","B:B2","B:B3","B:B7","B:B1_title","B:B4","B:B8")
A_THREAD=("A:B2","A:B3","A:B4","A:B5","A:B6","A:TP","A:U2","A:X1","A:CH1","A:CO1","A:G4","A:B1")
def fam(rule): return rule.split("_")[0]
def guard(D,k,x,rn,fw,fl):
    """first guard (1..9) that removes pick x on row k, or 0"""
    w,rule,law,_=x; kind,nlaw,name,former,src=rn; t=D.t
    if rule.startswith("C:B2t") and D.charter and top(k[3]) in CHSEC and not same(law,"canada.charter"): return 1
    if rule.startswith("A:H1"):
        nt=nearest_title(D,k[1])
        if not nt or not title_agrees(nt[0],nt[1],law): return 2
    if rule.startswith(A_THREAD):
        nt=nearest_title(D,k[1],6000)
        if nt and not re.search(r"\n\s*\[\d{1,4}\]",nt[2]) and not title_agrees(nt[0],nt[1],law): return 3
    if kind in ("law","unk") and not (kind=="law" and same(nlaw,law)):
        if rule.startswith(SHORTFAM):
            if kind=="law": return 5          # longest known short form / bound definition says another law
        else: return 4
    if kind=="gen":
        d=D.defn(name,k[1])
        if d and d!="UNK" and not same(d,law): return 6
        s,e=k[1],k[2]; a=max(t.rfind(". ",max(0,s-220),s),t.rfind("\n",max(0,s-220),s),s-220,0); w=t[a:e+200]
        m2=re.search(r"\.\s+[A-Z]|\n",w[e-a:]); w=w[:e-a+(m2.start() if m2 else 200)]
        for tt in ID2T.get(nid(law),()):
            if len(tt)>=8:
                i=w.lower().find(tt)
                if i>=0 and not re.match(r"[^.;]{0,80}\((?:the\s+|l[ae]\s+)?[“\"«]?\s*"+re.escape(name),w[i+len(tt):],re.I) and not (a+i<=s<a+i+len(tt)):
                    return 6
        if rule.startswith("C:K1"): return 7
    if former or former_cue(D,k,law): return 8
    if bill_cue(D,k,kind): return 9
    if kind is None and fw[0] in ("law","unk") and not (fw[0]=="law" and same(fw[1],law)): return 10
    for g in (11,12,13,14):
        if g in fl: return g
    if rule.startswith(("C:A1","A:H1")):
        nt=nearest_title(D,k[1])
        if not nt or not nt[4] or not nt[1] or not same(nt[1],law) or cite_disagrees(nt[3],law) or re.search(r"\bof the Act\b|\bde la Loi\b",nt[2]): return 15
    if rule.startswith("C:K1") and src!="own": return 16
    nm=name or fw[2]
    if nm:
        if nm.split()[-1].lower() in ("regulations","regulation","rules","order","orders","règlement","reglement","règles","décret","tariff") and (nid(law).startswith("acts/") or nid(law) in ("canada.charter","canada.constitution_act_1867","canada.constitution_act_1982")): return 17
        sg=D.defseg(nm,k[1])
        if sg and cite_disagrees(sg[-90:],law): return 17
    if 18 in fl: return 18
    if rule.startswith("A:CH1") and re.search(r"s(?:ection|\.)?\s*9\.1|art(?:icle|\.)?\s*9\.1|Qu[ée]bec Charter|Charte qu[ée]b[ée]coise|droits et libert[ée]s de la personne",t[max(0,k[1]-300):k[2]+150]): return 19
    if nm and nm.split()[-1].lower() in ("guidelines","guideline","directive","directives","directrices","manual","policy","guide"): return 20
    if 22 in fl: return 22
    if kind=="unk" and rule.startswith(SHORTFAM) and D.defn(name or "",k[1])=="REP": return 23
    if 26 in fl: return 26
    return 0


# ---------------------------------------------------------------- run the guards over candidate picks
def _row_ctx(D, k):
    rn = row_name(D, k)
    fw = fwd_name(D, k)
    return rn, fw, row_flags(D, k, rn, fw)


def run_guards(texts, picks, apply_findings=True):
    """texts: decision_id -> full text. picks: key -> [(worker, rule, law, fit)].
    Returns (after, why): picks kept per key, and key -> ([guards that removed a pick], row name kind, row name)."""
    use_year_fixes(apply_findings)
    keys = sorted(picks, key=lambda k: (k[0], k[1], k[2], str(k[3]), k[4] if k[4] is not None else -1))
    after, why = {}, {}
    cur, D, rcache = None, None, {}
    for k in keys:
        if k[0] != cur:
            cur, D, rcache = k[0], Dec(texts.get(k[0]) or ""), {}
        if k[:4] not in rcache:
            rcache[k[:4]] = _row_ctx(D, k)
        rn, fw, fl = rcache[k[:4]]
        keep, gs = [], []
        for x in picks[k]:
            g = guard(D, k, x, rn, fw, fl) if D.t else 0
            if not g and apply_findings and D.t:
                g = finding_guard(D, k, x, rn)
            if g:
                gs.append(g)
            else:
                keep.append(x)
        if gs:
            why[k] = (sorted(set(gs)), rn[0], rn[2])
        if keep:
            after[k] = keep
    if apply_findings:
        _list_members_agree(after, why)
    return after, why


# ---------------------------------------------------------------- reviewer finding 1 (PORT: guards 27, 28)
_AFTER_LIST_CHARTER = re.compile(r"^\s*(?:Charter|Charte)\b")


def finding_guard(D, k, x, rn):
    """Guards 27 and 28, new in the port (reviewer finding 1, 2026-12-04). Run on every pick of every rule.
    27: the words after the number name another instrument (law_context.names_other_instrument, PR 810), whatever
        rule made the pick, when the row itself named no law: a Regulations/Rules/year/other-name the pick's law does
        not carry (initials are left to guards 4, 5, 10, 12).
    28: the number list is followed directly by 'Charter' ('sections 7, 8, 9, 10 and 12 Charter rights') and the
        pick is not the Charter."""
    from backend.ingest_v2 import law_context

    t = D.t
    s, e = k[1], k[2]
    law = nid(x[2])
    own = t[s:e]
    m = law_context._LABEL_HEAD_RE.match(own)
    tail = (own[m.end():] if m else "") + t[e:e + 170]
    titles = [tl for tl in ID2T.get(law, ()) if tl]
    why = law_context.names_other_instrument(tail, law, titles)
    # initials are left to guards 4, 5, 10 and 12: the short-form rules pick BECAUSE of an acronym, and the run's
    # acronym tables know which acronym is which law; this check only knows a law's own title initials.
    # A name the row itself already resolved (a defined short form, an acronym table hit, 'the VRAB Act') was judged by
    # guards 4-5 and 10; only a tail the row could not name (kind None or a bare 'Act'/'Regulations') is checked here.
    if why and not why.startswith("initials:") and rn[0] in (None, "gen"):
        return 27
    if _AFTER_LIST_CHARTER.match(t[e:e + 40]) and law not in ("canada.charter", "acts/CONST-1982"):
        return 28
    return 0


def _list_members_agree(after, why):
    """Guard 29 (PORT): members of one reference (same decision, start, end) given different laws. The members that
    disagree with a strict majority are dropped; with no strict majority every member is dropped. (Decision 45226,
    'sections 38, 39, 43, 45, 46 or 46.1' of the Employment Insurance Act: 39 had been given the Immigration Act.)"""
    by = collections.defaultdict(list)
    for k in after:
        by[k[:3]].append(k)
    charter = {"canada.charter", "acts/CONST-1982"}
    for ks in by.values():
        if len(ks) < 2:
            continue
        laws = {k: _norm(nid(after[k][0][2])) for k in ks}
        if len(set(laws.values())) < 2 or set(laws.values()) <= charter:
            continue
        top, n = collections.Counter(laws.values()).most_common(1)[0]
        for k in ks:
            if n * 2 <= len(ks) or laws[k] != top:
                why[k] = (sorted(set(why.get(k, ([],))[0]) | {29}), None, None)
                del after[k]


# ---------------------------------------------------------------- how many rows depend on each hand-listed year
def year_sweep(texts, picks, try_years=None):
    """For each law in the hand list of enactment years: how many picks of that law are kept or removed by the guards
    when that ONE law's year is (a) the run's value, (b) the fixed value (where one exists), (c) absent (the guards'
    no-year branch). Returns {law: {"picks": n, "removed_run": n, "removed_fixed": n|None, "removed_noyear": n,
    "changed_run_vs_fixed": n|None, "changed_run_vs_noyear": n}}. Counts are picks removed by ANY guard under that
    setting, so a pick removed for another reason in every setting does not count as a change.
    try_years={law: [year, ...]} adds one setting per year (result key "try": {year: {"removed": n, "changed_run_vs_try": n}})."""
    try_years = try_years or {}
    saved = dict(YEAR)
    out = {}
    try:
        cache, D, cur = {}, None, None
        rows = []
        for k in sorted(picks, key=lambda k: (k[0], k[1], k[2], str(k[3]), k[4] if k[4] is not None else -1)):
            if k[0] != cur:
                cur, D, cache = k[0], Dec(texts.get(k[0]) or ""), {}
            if not D.t:
                continue
            for x in picks[k]:
                law = nid(x[2])
                if law not in YEAR_RUN:
                    continue
                if k[:4] not in cache:
                    cache[k[:4]] = _row_ctx(D, k)
                rn, fw, fl = cache[k[:4]]
                res = {}
                settings = [("run", YEAR_RUN[law]), ("fixed", YEAR_FIXES.get(law)), ("noyear", None)]
                settings += [(f"try{y}", y) for y in try_years.get(law, ())]
                for name, val in settings:
                    if name == "fixed" and law not in YEAR_FIXES:
                        continue
                    YEAR.clear()
                    YEAR.update(YEAR_RUN)
                    if val is None:
                        YEAR.pop(law, None)
                    else:
                        YEAR[law] = val
                    res[name] = bool(guard(D, k, x, rn, fw, fl))
                rows.append((law, k, x, res))
    finally:
        YEAR.clear()
        YEAR.update(saved)
    for law, k, x, res in rows:
        o = out.setdefault(law, {"picks": 0, "removed_run": 0, "removed_fixed": None if law not in YEAR_FIXES else 0,
                                 "removed_noyear": 0, "changed_run_vs_fixed": None if law not in YEAR_FIXES else 0,
                                 "changed_run_vs_noyear": 0, "examples": [], "try": {}})
        o["picks"] += 1
        o["removed_run"] += res["run"]
        o["removed_noyear"] += res["noyear"]
        o["changed_run_vs_noyear"] += res["run"] != res["noyear"]
        for y in try_years.get(law, ()):
            t = o["try"].setdefault(y, {"removed": 0, "changed_run_vs_try": 0})
            t["removed"] += res[f"try{y}"]
            t["changed_run_vs_try"] += res["run"] != res[f"try{y}"]
        if "fixed" in res:
            o["removed_fixed"] += res["fixed"]
            o["changed_run_vs_fixed"] += res["run"] != res["fixed"]
        if (res["run"] != res["noyear"] or res.get("fixed", res["run"]) != res["run"]) and len(o["examples"]) < 5:
            o["examples"].append((k, x[1], res))
    return out


# ---------------------------------------------------------------- tiers
# Coordinator's blind reads of 40 HOLDOUT rows per rule, taken BEFORE guards 19-26 (right, wrong). Frozen from the run.
BLIND = {'A:CH1': (39, 1), 'A:B2': (39, 1), 'A:B3': (37, 3), 'A:S1a': (38, 2), 'A:TP2': (40, 0), 'A:B1': (40, 0),
         'A:TP3': (40, 0), 'A:H1': (40, 0), 'A:TP1': (40, 0), 'A:G1': (40, 0), 'A:G5': (38, 2), 'A:G2': (37, 3),
         'A:B4a': (39, 1)}
BLIND_BAD = {'C:B2t', 'C:A1', 'B:B3'}
# PORT: the run computed the T2 families from the DEV answer sheet (0 wrong, >=10 labels) at run time. Frozen here
# to the families that appear in the run's T2 rows, so the tier does not depend on label files at run time.
T2_FAMILIES = frozenset({'A:B1', 'A:B2', 'A:B4a', 'A:CH1', 'A:G1', 'A:TP1', 'A:TP2', 'A:TP3', 'C:B1', 'C:B2'})


def fam(rule):
    return rule.split("_")[0]


def tier_of(v, tight_law, families=T2_FAMILIES):
    """v: kept picks of one reference. -> 'conflict' | 'T1' | 'T2' | 'T3'"""
    laws = []
    for x in v:
        if not any(same(x[2], y) for y in laws):
            laws.append(x[2])
    if len(laws) > 1:
        return "conflict"
    if all(x[1].startswith('C:B2t') for x in v):
        return 'T3'     # blind read 31/7/2 of 40: never above T3 on its own
    if len({x[0] for x in v}) > 1 or (tight_law and same(tight_law, laws[0])):
        return "T1"
    if all(fam(x[1]) in families for x in v):
        return "T2"
    return "T3"
