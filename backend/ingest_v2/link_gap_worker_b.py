"""Worker B of the link-gap run (port of B/rb.py and B/rules_b.py): rows that carry a printed title, short form or label but no stored law.

resolve_title() maps a printed title to a law id; classify_decision() applies rules B1-B9 to one decision's rows and sets
_rule/_law/_fit/_reclass/_why on each row. Offline: nothing here reads a database or the network.

Everything the run read from its PC is passed in through set_tables(): the statute index laws (titles), the long titles of regulations,
a fit function (does the label exist in the stored law?), the library alias counts and per-decision named laws (lib.pkl), the key->law counts
(key2id.json) and the titles of not-federal rows.  The module state is set once (not thread-safe, fine offline).
"""
import re, unicodedata, collections
from backend.ingest_v2 import law_resolve as LR, constitution

BY = collections.defaultdict(set)
LONGBY = collections.defaultdict(set)
FR = {}
TWIN = set()
SQ = None
FIT_FN = None
K2ID = {}
LIBALIAS = {}
DEC = {}
NOT_FEDERAL = set()
_INDEX_LAW_IDS = set()

def fold(s):
    s=unicodedata.normalize("NFKD",(s or "").replace("’","'").replace("‑","-").replace("–","-").replace("—","-"))
    s="".join(c for c in s if not unicodedata.combining(c)).lower()
    s=re.sub(r"[-'/]"," ",s)
    s=re.sub(r"[^a-z0-9 ]","",s)
    s=re.sub(r"\s+"," ",s).strip()
    s=re.sub(r"^(the|la|le|les|l) ","",s)
    return s
# M_old: the same law under an earlier title (renamed, numbering continuous). (id, first decision date it is valid from or None, last or None)
OLD={
 "public service labour relations act":("acts/P-33.3",None,None),
 "trade marks act":("acts/T-13",None,None),
 "canadian forces members and veterans re establishment and compensation act":("acts/C-16.8",None,None),
 "tobacco act":("acts/T-11.5",None,None),
 "lobbyists registration act":("acts/L-12.4",None,None),
 "navigable waters protection act":("acts/N-22",None,None),
 "navigation protection act":("acts/N-22",None,None),
 "security of information act":("acts/O-5",None,None),
 "official secrets act":("acts/O-5",None,None),
 "canada newfoundland atlantic accord implementation act":("acts/C-7.5",None,None),
 "canada newfoundland and labrador atlantic accord implementation act":("acts/C-7.5",None,None),
 "newfoundland atlantic accord implementation act":("acts/C-7.5",None,None),
 "bankruptcy act":("acts/B-3",None,None),
 "federal court act":("acts/F-7",None,None),
 "federal court rules 1998":("regulations/SOR-98-106",None,None),
 "federal court rules":("regulations/SOR-98-106","1998-04-25",None),
 "federal court immigration and refugee protection rules":("regulations/SOR-93-22",None,None),
 "federal courts immigration and refugee protection rules":("regulations/SOR-93-22",None,None),
 "immigration and refugee protection rules":("regulations/SOR-93-22",None,None),
 "federal court immigration rules":("regulations/SOR-93-22",None,None),
 "federal court immigration rules 1993":("regulations/SOR-93-22",None,None),
 "canadian environmental protection act":("acts/C-15.31","2000-03-31",None),
 "migratory birds convention act":("acts/M-7.01","1994-06-23",None),
 "canada industrial relations board regulations 2001":("regulations/SOR-2001-520",None,None),
 "canada industrial relations board regulations":("regulations/SOR-2001-520",None,None),
 "notice of compliance regulations":("regulations/SOR-93-133",None,None),
 "patented medicines notice of compliance regulations":("regulations/SOR-93-133",None,None),
 "pm noc regulations":("regulations/SOR-93-133",None,None),
 "canada pension plan act":("acts/C-8",None,None),
 "criminal code of canada":("acts/C-46",None,None),
 "public service staff relations act":(None,None,None),
 "canadian citizenship act":(None,None,None),   # the pre-1977 Act, not today's Citizenship Act
}
# M_fr: French titles of regulations (the index has French titles for Acts only)
_FR_ALL={
 "reglement sur l immigration et la protection des refugies":"regulations/SOR-2002-227",
 "regles des cours federales":"regulations/SOR-98-106",
 "regles de la cour federale 1998":"regulations/SOR-98-106",
 "regles de la cour federale":"regulations/SOR-98-106",
 "reglement sur l assurance emploi":"regulations/SOR-96-332",
 "regles des cours federales en matiere de citoyennete d immigration et de protection des refugies":"regulations/SOR-93-22",
 "regles des cours federales en matiere d immigration et de protection des refugies":"regulations/SOR-93-22",
 "regles de la section de la protection des refugies":"regulations/SOR-2012-256",
 "regles de la section d appel des refugies":"regulations/SOR-2012-257",
 "reglement sur les medicaments brevetes avis de conformite":"regulations/SOR-93-133",
 "reglement sur le systeme correctionnel et la mise en liberte sous condition":"regulations/SOR-92-620",
 "reglement sur les aliments et drogues":"regulations/C.R.C.,_c._870",
 "regles sur les brevets":"regulations/SOR-2019-251",
 "reglement de l impot sur le revenu":"regulations/C.R.C.,_c._945",
}
def _exact(f, date=None):
    if f in TWIN and f not in OLD: return None,"version_twin"   # "Canada Shipping Act" vs "Canada Shipping Act, 2001": hide-and-guess wrong rows were all of this kind
    ids=BY.get(f)
    if ids and len(ids)==1: return next(iter(ids)),"exact"
    ids=LONGBY.get(f)
    if ids and len(ids)==1: return next(iter(ids)),"longtitle"
    if f in FR: return FR[f],"fr_reg"
    if f in OLD:
        lid,lo,hi=OLD[f]
        if lid and (not lo or (date and date>=lo)) and (not hi or (date and date<=hi)): return lid,"old_title"
        return None,"old_title_out_of_dates"
    return None,None
def _variants(f):
    out=[]
    if f.startswith("canadian ") : out.append(f[9:])
    if f.startswith("canada s "): out.append(f[9:])
    if f.startswith("canada ") and not f.startswith("canada s "): out.append(f[7:])
    if f.endswith(" tariff act"): out.append(f[:-4])
    if f.startswith("federal "): out.append(f[8:])
    out.append(re.sub(r" (19|20)\d\d$","",f))
    out.append(re.sub(r"\bdrugs\b","drug",f)); out.append(re.sub(r"\bdrug\b","drugs",f))
    out.append(re.sub(r"\bregulation$","regulations",f)); out.append(re.sub(r"\brule$","rules",f))
    out.append(re.sub(r" act$","",f)) if f.endswith(" plan act") else None
    return [v for v in dict.fromkeys(out) if v and v!=f]
SQ=None
def _sq(f): return "".join(re.sub(r"s$","",w) for w in f.split())
def _fuzzy(f):
    """Only spacing, hyphen and plural-s differences ("CanadaEvidence Act", "Public Services Labour Relations Act"). difflib was tried first: it gave "Unemployment Insurance Act" -> Employment Insurance Act (wrong), so it was dropped."""
    global SQ
    if SQ is None:
        SQ=collections.defaultdict(set)
        for k,v in list(BY.items())+list(LONGBY.items()):
            if len(v)==1: SQ[_sq(k)].add(k)
        for k in list(OLD)+list(FR): SQ[_sq(k)].add(k)
    if len(f)<10: return None
    c=SQ.get(_sq(f),())
    return next(iter(c)) if len(c)==1 else None
_CAPW=re.compile(r"^\(?(?:[A-ZÀ-Ý][\w’'\-]*|of|and|for|the|on|in|at|to|de|des|du|la|le|les|et|sur|en|d’|l’)\)?,?$")
_ART=re.compile(r"^(?:the|la|le|les|The|La|Le|Les)$")
def left_extend(before, title, date=None):
    """The printed title is longer than the row: walk left over capitalised words and try each longer title."""
    flat=" ".join(before.replace("\n"," ").split())
    words=flat.split(" ")
    best=None; k=0; cur=title
    while k<12 and words:
        w=words.pop(); k+=1
        if not _CAPW.match(w): break
        cur=w+" "+cur
        if _ART.match(w): continue
        lid,how=_exact(fold(cur),date)
        if lid: best=(lid,how,cur)
    return best
_SKIP={"The","La","Le","Les","Under","See","In","Pursuant","Section","Subsection","Part","Article","Sections","Paragraph","Subparagraph","Rule","Rules","Cf","Per","Both","Also","Canada’s","Canada's","Canadian","Federal","Division","Schedule","Loi","Parliament","Since","While","When","Although","Because","If","As","And","But","Of","By","To","For","That","This","Neither","Nor","Whereas"}
def longer_before(before):
    """Capitalised word right before the title (no punctuation between): the printed title is longer than what we matched ("Ontario Interpretation Act")."""
    b=" ".join(before.replace("\n"," ").split())
    m=re.search(r"([A-ZÀ-Ý][\w’'\-]*)(?:\s+(?:and|of|&|on|for|the|de|des|du|et))*$",b)
    return bool(m) and m.group(1) not in _SKIP and not m.group(1).isupper()
def resolve_title(title, date=None, before="", fuzzy=True):
    """(law_id, method, matched_title). before = decision text right before the printed title (for left extension)."""
    title=" ".join((title or "").split()).strip(" ,.;:\"“”'‘’«»")
    f=fold(title)
    if not f: return None,"empty",None
    ext=left_extend(before,title,date) if before else None
    if ext: return ext[0],"left_extend+"+ext[1],ext[2]
    if before and longer_before(before): return None,"longer_title_unknown",None   # a longer printed title always wins ("Species at Risk Act", "Ontario Interpretation Act" has no match and stops nothing)
    lid,how=_exact(f,date)
    if lid or how: return lid,how,title
    for v in _variants(f):
        lid,how=_exact(v,date)
        if lid: return lid,"variant+"+how,v
    if fuzzy:
        c=_fuzzy(f)
        if c:
            lid,how=_exact(c,date)
            if lid: return lid,"fuzzy+"+how,c
    return None,"no_match",None

def set_tables(index_laws, longtitles, fit_fn, lib, key2, not_federal_titles=None):
    """index_laws: {law_id: {"t": title, "tf": French title}} (statute index); longtitles: {law_id: LongTitle} for laws with no index title;
    fit_fn(law_id, provision) -> exact|parent|absent|whole|nolaw; lib: {"alias": {name: {law_id: n}}, "dec_laws": {decision_id: {law_id: n}}};
    key2: {instrument_key: {law_id: n}}; not_federal_titles: folded titles of rows the reader marked not federal (None = derive nothing)."""
    global BY, LONGBY, FR, TWIN, SQ, FIT_FN, K2ID, LIBALIAS, DEC, NOT_FEDERAL, _INDEX_LAW_IDS
    SQ = None
    FIT_FN = fit_fn
    BY = collections.defaultdict(set)
    for lid, law in index_laws.items():
        for t in (law.get("t"), law.get("tf")):
            if t:
                BY[fold(t)].add(lid)
    LONGBY = collections.defaultdict(set)
    for lid, t in longtitles.items():
        LONGBY[fold(t)].add(lid)
    _INDEX_LAW_IDS = set(index_laws)
    FR = {k: v for k, v in _FR_ALL.items() if v in _INDEX_LAW_IDS}
    TWIN = {f for f in list(BY) if any((f + " " + str(y)) in BY for y in range(1985, 2027))}
    DEC = lib["dec_laws"]
    NOT_FEDERAL = set(not_federal_titles or ())
    K2ID = {}
    for k, c in key2.items():
        tot = sum(c.values()); lid, n = max(c.items(), key=lambda x: x[1])
        if tot >= 50 and n / tot >= 0.95:
            K2ID[k] = lid
    K2ID.update(_K2_FIXED)
    LIBALIAS = {}
    for a, c in lib["alias"].items():
        tot = sum(c.values()); lid, n = max(c.items(), key=lambda x: x[1])
        fa = fold(a)
        if tot >= 50 and n == tot and fa not in GENERIC and fa not in NOT_FEDERAL and not re.match(r"(old|former|new|previous|prior|current|repealed|amended)\b", fa) and len(fa) >= 3:
            LIBALIAS[a] = lid


def not_federal_titles(rows):
    """The folded titles of the rows the reader marked not federal (the run took them from all its rows)."""
    out = set()
    for r in rows:
        if r["result"] == "not_federal" or r.get("law_note") == "not_federal":
            w = LR.act_words(r["text"])
            if w:
                out.add(fold(clean_title(LR._strip_cite(w)[0])))
    return out


def fit(law_id, provision):
    """exact | parent | absent | whole | nolaw: does the label exist in the stored body of the law?"""
    return FIT_FN(law_id, provision)

VERSIONS={"canada.rpd_rules":("regulations/SOR-2002-228","2012-12-15","regulations/SOR-2012-256"),
          "canada.patent_rules":("regulations/SOR-96-423","2019-10-30","regulations/SOR-2019-251"),
          "canada.public_service_employment_act":("acts/P-33","2005-12-31","acts/P-33.01"),
          "canada.iad_rules":("regulations/SOR-2002-230","2023-01-14","regulations/SOR-2022-277"),
          "canada.quarantine_act":("acts/Q-1","2006-12-12","acts/Q-1.1")}
VER_TITLES={"refugee protection division rules":"canada.rpd_rules","rpd rules":"canada.rpd_rules","patent rules":"canada.patent_rules","public service employment act":"canada.public_service_employment_act",
            "immigration appeal division rules":"canada.iad_rules","iad rules":"canada.iad_rules","regles de la section de la protection des refugies":"canada.rpd_rules","psea":"canada.public_service_employment_act","quarantine act":"canada.quarantine_act"}
_K2_FIXED={"canada.fpslra":"acts/P-33.3","canada.security_of_information_act":"acts/O-5","canada.statutory_instruments_act":"acts/S-22","canada.crown_liability_proceedings_act":"acts/C-50","canada.fisheries_act":"acts/F-14"}
ABBR={"CSIS Act":"acts/C-23","RCMP Act":"acts/R-10","CCRA":"acts/C-44.6","VRAB Act":"acts/V-1.6","PIPEDA":"acts/P-8.6","SIMA":"acts/S-15","CITT Act":"acts/C-18.3","LIPR":"acts/I-2.5","RAD Rules":"regulations/SOR-2012-257",
      "CCRR":"regulations/SOR-92-620","PCMLTFA":"acts/P-24.501","IRPA":"acts/I-2.5","CBCA":"acts/C-44","YCJA":"acts/Y-1.5","CBSA Act":"acts/C-1.4","RIPR":"regulations/SOR-2002-227","CDSA":"acts/C-38.8","IRPR":"regulations/SOR-2002-227",
      "PSLRA":"acts/P-33.3","FPSLRA":"acts/P-33.3","SARA":"acts/S-15.3","CEPA":"acts/C-15.31","ATIA":"acts/A-1","CHRA":"acts/H-6","ITA":"acts/I-3.3","ETA":"acts/E-15","EIA":"acts/E-5.6","PSEA":None,"RPD Rules":None,"IAD Rules":None,"CPP":"acts/C-8","CPP Act":"acts/C-8"}
GENERIC={"act","acts","regulations","regulation","rules","code","loi","règlement","règles","reglement","regles","lois","plan"}
_HEAD=re.compile(r"^(?:Statutes and Regulations Cited|Statutes Cited|Legislation|Lois et règlements cités|APPENDIX|ANNEX|Appendix|Annexe?|Translator APPENDIX|Relevant Statutory Provisions|RELEVANT STATUTORY PROVISIONS)\s+",re.I)
_CONN=re.compile(r"^(?:.*?[\d)]\s*,?\s*)?(?:and|or|et|ou|to|à)?\s*[\w.() ,]*?\b(?:of the|of|de la|de l['’]|du|des)\s+(?=[A-ZÀ-Ý])")
_FOREIGN=re.compile(r"^(?:Turkish|Czech|Indian|India[’']s|Italian|Hungarian|Nigerian|Cuba[’']s|Cuban|Hong Kong|British|Djibouti|Chinese|Iranian|German|French|Mexican|Colombian|Pakistani?|Sri Lankan|Russian|Ukrainian|Polish|Israeli|Lebanese|Egyptian|Kenyan|Ethiopian|Haitian|Brazilian|Peruvian|Albanian|Romanian|Bulgarian|Croatian|Serbian|Slovak|Japanese|Korean|Philippine|Vietnamese|Bangladeshi?|Nepal\w*|Ghana\w*|Jamaican?|U\.?S\.?|American|Australian|New Zealand|English|U\.?K\.?|Ontario|Quebec|Québec|Alberta|Manitoba|Saskatchewan|Nova Scotia|New Brunswick|Newfoundland|B\.?C\.?|Yukon|Nunavut|(?!Canada)\w+[’']s|(?!Canadian)\w+(?:ian|ese|ish))\s+(?!Charter)")
_BOOK=re.compile(r"\b(?:Annotated|Annual|Martin[’']s|Crankshaw[’']s|Genesis of|Report of|Review of|Tremeear)\b|^(?:In )?Re\s")
_AMEND=re.compile(r"\b(?:Amending|Amendment|Strengthening|Modifying|modifiant)\b",re.I)
_OLDCITE=re.compile(r"\s*,?\s*\(?\s*(?:R\.?\s?S\.?\s?C\.?,?\s*(?:1906|1927|1952|1970)|S\.?\s?C\.?,?\s*(?:18\d\d|19[0-7]\d|198[0-4])\b|S\.?R\.?C\.?,?\s*(?:1906|1927|1952|1970))")
_PROVCITE=re.compile(r"\s*,?\s*\(?\s*(?:R\.?S\.?[OABMNQSY]\b|S\.?[OABMNQSY]\.|RS[OABMNQSY]\b|S[OABMNQS]\s(?:19|20)|C\.?C\.?S\.?M|CQLR|R\.?L\.?R\.?Q|L\.?R\.?Q|RSBC|RSNL|SNL|RSNWT|RSY|SNu|,?\s*(?:1[89]|20)\d\d\s*\((?:Cth|U\.K|N\.Z|A\.C\.T|Imp|UK)\.?\)|\(?(?:Ont|Que|Qué|Alta|Man|Sask|N\.S|N\.B|B\.C|Nfld|P\.E\.I|U\.K|U\.S|R\.-U|É\.-U|Cth|N\.Z|Imp|UK|Aust)\.?\))")
VERFL={"instrument_version_conflict","instrument_old_year"}
def clean_title(words):
    t=" ".join((words or "").split()).strip("\"“”'‘’«» ,.;:")
    t=_HEAD.sub("",t)
    if t and (t[0].islower() or t[0] in "(0123456789" ):
        m=_CONN.match(t)
        t=t[m.end():] if m else t
    return t
def year_of(date): return int(date[:4])
_IMM=re.compile(r"^(?:the\s+)?(?:former\s+|old\s+)?immigration (?:act|regulations)\b(?! fees)",re.I)
def nname_of(r): return re.sub(r"\s*(,|\b(s|ss|art|arts|para|paras|r|rr)\.\s).*$","",r.get("normalized") or "").strip()

def classify_decision(rs, text):
    """Apply the B rules to the rows rs of one decision (text = its full text); rows are changed in place and returned (rows with no outcome are kept)."""
    names = None
    out = []
    d = rs[0]["decision_id"] if rs else None
    for r in rs:
        k=r.get("instrument_key") or ""; fl=set(r.get("flags") or []); note=r.get("law_note"); rule=r["rule"]; res=r["result"]
        r["_rule"]=None; r["_law"]=None; r["_fit"]=None; r["_reclass"]=None; r["_why"]=None
        if r["_grp"]=="source_na": continue
        if constitution.law_for_key(k or None, r.get("provision"), r.get("text")): r["_grp"]="linked_const"; continue
        after=text[r["end"]:r["end"]+70].replace("\n"," ")
        words=LR.act_words(r["text"]) or (LR.words_after(text,r["end"]) if r.get("provision") else "")
        from_tail=not LR.act_words(r["text"])
        raw,_k=LR._strip_cite(words) if words else ("",None)
        title=clean_title(raw)
        r["_title"]=title; r["_after"]=after[:50]
        inferred=("instrument_inferred" in fl) or rule.startswith("context:") or rule.startswith("legacy_nearest")
        oldcite=bool(_OLDCITE.match(after)) or rule=="R1_old_version" or bool(_OLDCITE.search(r["text"]))
        if "section_after_title" in rule and _OLDCITE.search(text[max(0,r["start"]-60):r["start"]]): oldcite=True
        if re.search(r"\b(?:old|former|previous|repealed|pre-\d{4}|ancienne)\s+(?:\w+\s+){0,2}$",text[max(0,r["start"]-40):r["start"]]+" ") or re.search(r"\b(?:old|former|previous|ancienne)\b",r["text"],re.I): oldcite=True
        provcite=bool(_PROVCITE.match(after)) or bool(re.search(r"R\.?S\.?[OABMNQ]\.|RSBC|RSO|CQLR|C\.C\.S\.M",r["text"]))
        # ---------- constitution
        if note=="constitution_not_in_list" or k in ("canada.constitution_act_1867","canada.constitution_act_1982"):
            blob=(r["text"]+" "+after[:12]) if not inferred else (r.get("normalized") or "")
            m=re.search(r"(?:Constitution Act|Loi constitutionnelle)(?:,| de| of)?\s*(1867|1982)",blob)
            lid=None
            if m: lid="acts/CONST-"+m.group(1)
            elif re.search(r"British North America Act(?:,?\s*1867)?(?!,?\s*1[89]\d\d)",blob) and not re.search(r"British North America Act,?\s*(18[7-9]\d|19\d\d|1868|1869)",blob): lid="acts/CONST-1867"; r["_why"]="bna"
            if lid:
                r["_law"]=lid; r["_fit"]=fit(lid,r.get("provision")); r["_rule"]="B5_const_inferred" if inferred else ("B5_const_bna" if r["_why"]=="bna" else "B5_const_year")
                if r["_rule"]=="B5_const_inferred":
                    top=(r.get("provision") or "").split("(")[0].upper()
                    strict=(lid.endswith("1867") and top in ("91","92","92A","93","94","94A","95","96","101","121","125","132","133","146")) or (lid.endswith("1982") and top in ("35","52"))
                    if not strict: r["_rule"]="B5_const_inferred_loose"
                if r["_fit"] not in ("exact","whole"): r["_rule"]+="_x"+("parent" if r["_fit"]=="parent" else "absent")
            else: r["_why"]="const_other:"+title[:30]
            out.append(r); continue
        # ---------- quebec / other charters keyed as the Canadian Charter
        if k=="canada.charter":
            if re.search(r"Qu[eé]bec|québécoise|French Language|langue française|human rights and freedoms|droits et libertés de la personne",r["text"]+" "+(r.get("normalized") or "")) or "province_in_title" in rule:
                r["_reclass"]="quebec_charter_keyed_as_canadian"
            elif (r.get("provision") or "").split("(")[0] in ("35","52") and re.search(r"Charter|Charte",r["text"]) and not rule.startswith("context") and fit("acts/CONST-1982",r.get("provision"))=="exact" and not re.search(r"Quebec Charter|Charter of human rights and freedoms|Charter of the French language|Charte des droits et libertés de la personne|Charte de la langue française|Charte québécoise|Vancouver Charter|City of \w+ Charter",text,re.I):
                r["_rule"]="B9_charter_35_52"; r["_law"]="acts/CONST-1982"; r["_fit"]="exact"
            else:
                n=len(re.findall(r"Quebec Charter|Charter of human rights and freedoms|Charter of the French language|Charte des droits et libertés de la personne|Charte de la langue française|Charte québécoise",text,re.I))
                r["_reclass"]="charter_label_not_in_charter(qc mentions %s)"%("yes" if n else "no")
            out.append(r); continue
        if k.startswith("international."): r["_why"]="treaty:"+k; out.append(r); continue
        if res=="not_federal" or note=="not_federal":
            r["_why"]="not_federal"; out.append(r); continue
        if k=="canada.immigration_act" or re.match(r"(?:the |former )?immigration (act|regulations)",title,re.I):
            r["_why"]="former_immigration"; out.append(r); continue
        # ---------- named / defined / keyed
        cand=None; how=None
        nname=nname_of(r) if (inferred or rule.startswith("context")) else ""
        if not title and nname: title=nname; r["_title"]=title
        low=title.lower()
        if not title:
            how="no_name"
        elif low in GENERIC or rule in ("R1_defined_short_name","R2_words_after:defined_short_name") or (inferred and r["_grp"]=="outside_justice"):
            # short form: use the decision's own definition
            if names is None: names=LR.learn_short_names(text)
            term=title if title in names else re.sub(r"\s*(,|\b(s|ss|art|arts|para|paras|r|rr)\.\s).*$","",r.get("normalized") or "") if inferred and r["_grp"]=="outside_justice" else title
            sn=names.get(term)
            if sn is None:
                how="short_undefined"
                if nname and nname.lower() not in GENERIC and nname!=term or (nname and nname.lower() not in GENERIC and term.lower() not in GENERIC):
                    if _IMM.match(nname): r["_reclass"]="former_immigration_reader_context"
                    else:
                        cand,h,mt=resolve_title(clean_title(nname),r["date"]); how="normname:"+h
                        if cand is None and nname in ABBR and ABBR[nname]: cand=ABBR[nname]; how="normname:abbr"
                elif k in K2ID and term.lower() in GENERIC:
                    cand=K2ID[k]; dl=DEC.get(d,{}); kind=cand.split("/")[0]
                    same=sum(v for l,v in dl.items() if l.split("/")[0]==kind); mine=dl.get(cand,0)
                    how="keygeneric:"+("dominant" if mine>=3 and mine>=0.8*same else "named_in_decision" if mine else "not_named")
            elif sn.offset>r["start"]: how="short_defined_later"
            else:
                head=text[max(0,sn.offset-400):sn.offset]; i=head.rfind(sn.title)
                dafter=text[sn.offset:sn.offset+120]
                dtail=head[i+len(sn.title):] if i>=0 else ""
                cand,h,mt=resolve_title(clean_title(sn.title),r["date"],head[:i] if i>=0 else "")
                if cand is None and sn.law_id: cand,h=sn.law_id,"reader_id"
                r["_deftitle"]=sn.title; r["_term"]=term
                if _IMM.match(clean_title(sn.title)) and cand is None: r["_reclass"]="former_immigration_defined_short_form"
                if _OLDCITE.match(dtail) or _OLDCITE.match(dafter): oldcite=True
                if _PROVCITE.match(dtail): provcite=True
                kk=VER_TITLES.get(fold(clean_title(sn.title)))
                if kk: k=kk
                how=("short_generic:" if term.lower() in GENERIC else "short_form:")+h
        elif title in ABBR or re.sub(r"\s+Act$","",title) in ABBR:
            a=title if title in ABBR else re.sub(r"\s+Act$","",title)
            cand=ABBR[a] or K2ID.get(k)
            if names is None: names=LR.learn_short_names(text)
            sn=names.get(a) or names.get(title)
            support=bool(sn and (sn.law_id==cand or resolve_title(clean_title(sn.title),r["date"])[0]==cand)) or (cand in DEC.get(d,{}))
            contra=bool(sn and sn.law_id and sn.law_id!=cand)
            how="abbr:"+("contradicted" if contra else "supported" if support else "unsupported")
            if contra: cand=None
            NEED={"CCRA","ITA","ETA","EIA","CEPA","ATIA","CHRA","SARA","CBCA","CDSA","PSLRA"}
            if "unsupported" in how and a in NEED: cand=None; how+="|needs_support"
        else:
            i=r["text"].find(title[:12]) if not from_tail else -1
            before=(text[max(0,r["start"]-200):r["start"]] if i<=0 and not from_tail else "")
            if _FOREIGN.match(title) and not _exact(fold(title),r["date"])[0]: how="foreign_or_provincial_name"; r["_reclass"]="foreign_or_provincial_law_name"
            elif _BOOK.search(title): how="book_or_case_name"; r["_reclass"]="book_or_case_name"
            elif _AMEND.search(title): how="amending_act"; r["_reclass"]="amending_act_not_stored"
            else:
                cand,h,mt=resolve_title(title,r["date"],before)
                how="title:"+h
        if cand is None and not r["_reclass"] and how in ("title:no_match","short_undefined","short_form:no_match","short_generic:no_match"):
            t2=(r.get("_deftitle") and clean_title(r["_deftitle"])) or title
            if t2 in LIBALIAS: cand=LIBALIAS[t2]; how="libalias:"+how
        if k in VERSIONS and (cand in VERSIONS[k] or cand is None) and how and not r["_reclass"] and how not in ("no_name","short_undefined","short_defined_later"):
            old,cut,new=VERSIONS[k]
            cite=(r["text"]+after)
            if re.search(r"2012[-/‑]256|2019[-/‑]251|2003,? c\.? ?22|2022[-/‑]277",cite): cand=new; how+="|ver_cite"
            elif re.search(r"2002[-/‑]228|96[-/‑]423|P-33\b|2002[-/‑]230",cite): cand=old; how+="|ver_cite"
            else:
                y=r["date"]; cy=str(int(cut[:4])+3)+cut[4:]
                if y<cut: cand=old; how+="|ver_date_old"
                elif y>=cy: cand=new; how+="|ver_date_new"
                else: cand=None; how+="|ver_transition"
        if cand and rule.startswith("R1_title_also_provincial"):
            f=fit(cand,r.get("provision"))
            if r["court"] in ("FC","FCA") and f in ("exact","whole") and not provcite and not oldcite:
                r["_rule"]="B8_twin_title_fc_fca"; r["_law"]=cand; r["_fit"]=f; r["_why"]=how; out.append(r); continue
            r["_reclass"]="title_also_provincial_held"; r["_why"]=how; out.append(r); continue
        if oldcite and cand: r["_reclass"]="earlier_version_cited"; r["_why"]=how; r["_law"]=cand; out.append(r); continue
        if provcite and cand: r["_reclass"]="provincial_citation_after_federal_title"; r["_why"]=how; out.append(r); continue
        r["_why"]=how
        if r["_reclass"]: out.append(r); continue
        if cand:
            prov=r.get("provision")
            if prov in ("2","12","13") and re.search(r"2003,?\s*(?:c|ch)\.?\s*22,\s*(?:ss?|art)\.?\s*(?:2|12)\b",r["text"]+" "+after):
                r["_provfix"]="citation_part_read_as_provision"; prov=None
            r["_law"]=cand; r["_fit"]=fit(cand,prov)
            base=how.split(":")[0]
            r["_rule"]={"title":"B1_title","abbr":"B2_abbr","short_form":"B3_short_form","short_generic":"B3g_short_generic","normname":"B6_reader_context","keygeneric":"B4_key_generic","libalias":"B7_library_alias"}[base]+("_inferred" if inferred else "")
            if base=="keygeneric" and "dominant" in how: r["_rule"]="B4s_key_generic_dominant"
            if base=="abbr" and "unsupported" in how: r["_rule"]="B2u_abbr_unsupported"+("_inferred" if inferred else "")
            if "two_instruments_in_span" in fl and not _HEAD.match(" ".join(raw.split())) and "longtitle" not in how: r["_rule"]+="_two"
            if r["_fit"] not in ("exact","whole"): r["_rule"]+="_x"+("parent" if r["_fit"]=="parent" else "absent")
        out.append(r)
    return out
