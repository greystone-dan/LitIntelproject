"""Find every case-citation number in a decision (pure Python, no database).

A "number" is the part of a citation that identifies a decision: a neutral citation (2019 SCC 65), a law report ([1999] 2 S.C.R. 817,
174 D.L.R. (4th) 193, L.R. 3 H.L. 330), a database number ([2003] F.C.J. No. 123, 1999 CanLII 699) or a court file (IMM-1234-99).

One grammar reads all law reports: (year) volume ABBREVIATION (series) page. The tables below say which abbreviations are law reports,
which are law journals or statutes (never cases) and, for the reports that have more than one spelling, which key they share. A report
that is in neither table is kept as "weak": it counts only when a case name stands right before it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# --------------------------------------------------------------------------------------------------------------- courts
# Neutral-citation codes: code -> (plain name, group). Groups: "scope" = the three courts of the library, "irb" = refugee tribunals,
# "fed" = other federal courts and tribunals, "prov" = provincial, "abroad" = other countries.
COURTS: dict[str, tuple[str, str]] = {
    "SCC": ("Supreme Court of Canada", "scope"), "FCA": ("Federal Court of Appeal", "scope"), "FC": ("Federal Court", "scope"), "FCT": ("Federal Court", "scope"),
    "RPD": ("Refugee Protection Division", "irb"), "RAD": ("Refugee Appeal Division", "irb"), "IAD": ("Immigration Appeal Division", "irb"),
    "ID": ("Immigration Division", "irb"), "IRB": ("Immigration and Refugee Board", "irb"),
    "TCC": ("Tax Court of Canada", "fed"), "CMAC": ("Court Martial Appeal Court", "fed"), "CM": ("court martial", "fed"), "CHRT": ("Canadian Human Rights Tribunal", "fed"),
    "TCDP": ("Canadian Human Rights Tribunal", "fed"), "CIRB": ("Canada Industrial Relations Board", "fed"), "CCRI": ("Canada Industrial Relations Board", "fed"),
    "PSLRB": ("Public Service Labour Relations Board", "fed"), "PSLREB": ("federal public sector labour board", "fed"), "FPSLREB": ("federal public sector labour board", "fed"),
    "PSSRB": ("Public Service Staff Relations Board", "fed"), "CRTFP": ("Public Service Labour Relations Board", "fed"), "CRTESPF": ("federal public sector labour board", "fed"),
    "PSST": ("Public Service Staffing Tribunal", "fed"), "TDFP": ("Public Service Staffing Tribunal", "fed"), "PSDPT": ("Public Servants Disclosure Protection Tribunal", "fed"),
    "TMOB": ("Trade-marks Opposition Board", "fed"), "COMC": ("Trade-marks Opposition Board", "fed"), "SST": ("Social Security Tribunal", "fed"), "TSS": ("Social Security Tribunal", "fed"),
    "SSTGDEI": ("Social Security Tribunal", "fed"), "SSTADEI": ("Social Security Tribunal", "fed"), "SSTGDIS": ("Social Security Tribunal", "fed"), "SSTAD": ("Social Security Tribunal", "fed"),
    "CACT": ("Competition Tribunal", "fed"), "COMPTRIB": ("Competition Tribunal", "fed"), "CT": ("Competition Tribunal", "fed"), "SCTC": ("Specific Claims Tribunal", "fed"), "TRPC": ("Specific Claims Tribunal", "fed"),
    "OHSTC": ("Occupational Health and Safety Tribunal", "fed"), "TSSTC": ("Occupational Health and Safety Tribunal", "fed"), "CART": ("Canada Agricultural Review Tribunal", "fed"), "CRAC": ("Canada Agricultural Review Tribunal", "fed"),
    "CITT": ("Canadian International Trade Tribunal", "fed"), "TCCE": ("Canadian International Trade Tribunal", "fed"), "CICC": ("Canadian copyright or trade tribunal", "fed"), "CB": ("Copyright Board", "fed"), "CDA": ("Copyright Board", "fed"),
    "TATC": ("Transportation Appeal Tribunal", "fed"), "VRAB": ("Veterans Review and Appeal Board", "fed"), "RCMPERC": ("RCMP external review", "fed"), "CPAB": ("Patent Appeal Board", "fed"), "FPSLRB": ("federal public sector labour board", "fed"),
    "EPTC": ("Environmental Protection Tribunal of Canada", "fed"), "CERC": ("federal review commission", "fed"), "CIC": ("Information Commissioner", "fed"), "CONC": ("Competition Tribunal", "fed"), "DTC": ("Competition Tribunal", "fed"),
}
_PROVINCES = {
    "BC": "British Columbia", "AB": "Alberta", "SK": "Saskatchewan", "MB": "Manitoba", "ON": "Ontario", "QC": "Quebec", "NB": "New Brunswick", "NS": "Nova Scotia",
    "PE": "Prince Edward Island", "PES": "Prince Edward Island", "NL": "Newfoundland and Labrador", "NF": "Newfoundland", "NLS": "Newfoundland and Labrador", "YK": "Yukon", "NWT": "Northwest Territories",
    "NT": "Northwest Territories", "NU": "Nunavut",
}
_PROV_COURTS = {
    "CA": "Court of Appeal", "CAD": "Court of Appeal", "SC": "Supreme or Superior Court", "SCAD": "Court of Appeal", "SCTD": "trial court", "QB": "Court of Queen's Bench", "KB": "Court of King's Bench", "CS": "Superior Court",
    "CQ": "Court of Quebec", "PC": "Provincial Court", "CJ": "Court of Justice", "SCDC": "Divisional Court", "SCSM": "Small Claims Court", "HRT": "Human Rights Tribunal", "HRTO": "Human Rights Tribunal",
    "TC": "Territorial Court", "GSB": "Grievance Settlement Board", "LRB": "Labour Relations Board", "WSIAT": "workplace safety tribunal", "LSTH": "law society tribunal", "LSHP": "law society tribunal", "LSAP": "law society tribunal",
    "LA": "labour arbitrator", "SEC": "securities commission", "SMC": "small claims court", "CM": "municipal court", "CTQ": "tribunal", "TAQ": "administrative tribunal", "TAT": "labour tribunal", "TDP": "human rights tribunal", "CP": "Court of Quebec",
    "CLP": "labour tribunal", "CRT": "labour tribunal", "CMQ": "municipal commission", "UPC": "Unified Family Court", "FC": "Family Court", "PR": "probate court", "SM": "small claims court", "SF": "family court", "IPC": "privacy commissioner", "AE": "Alberta tribunal",
    "TT": "labour court", "CDP": "professional discipline council", "OCRCVM": "securities tribunal", "HRC": "human rights commission", "EST": "Employment Standards Tribunal", "J": "court", "CJD": "court", "U": "utilities board", "WCAT": "workers' compensation tribunal",
}
for _p, _pn in _PROVINCES.items():
    for _c, _cn in _PROV_COURTS.items():
        COURTS.setdefault(_p + _c, (f"{_pn} {_cn}", "prov"))
COURTS.update({
    "HRTO": ("Ontario Human Rights Tribunal", "prov"), "BCHRT": ("British Columbia Human Rights Tribunal", "prov"), "OHRT": ("Ontario Human Rights Tribunal", "prov"), "NFCA": ("Newfoundland Court of Appeal", "prov"),
    "ALRB": ("Alberta Labour Relations Board", "prov"), "OLRB": ("Ontario Labour Relations Board", "prov"), "PESCAD": ("Prince Edward Island Court of Appeal", "prov"), "PESCTD": ("Prince Edward Island trial court", "prov"),
    "UKHL": ("House of Lords (United Kingdom)", "abroad"), "UKSC": ("United Kingdom Supreme Court", "abroad"), "UKPC": ("Privy Council", "abroad"), "EWCA": ("England Court of Appeal", "abroad"), "EWHC": ("England High Court", "abroad"),
    "UKAIT": ("United Kingdom immigration tribunal", "abroad"), "UKIAT": ("United Kingdom immigration tribunal", "abroad"), "UKUT": ("United Kingdom Upper Tribunal", "abroad"), "UKFTT": ("United Kingdom tribunal", "abroad"), "UKEAT": ("United Kingdom employment tribunal", "abroad"),
    "CSIH": ("Scotland Court of Session", "abroad"), "CSOH": ("Scotland Court of Session", "abroad"), "NICA": ("Northern Ireland Court of Appeal", "abroad"), "IESC": ("Supreme Court of Ireland", "abroad"), "IEHC": ("High Court of Ireland", "abroad"), "IECA": ("Irish Court of Appeal", "abroad"),
    "HCA": ("High Court of Australia", "abroad"), "FCAFC": ("Federal Court of Australia", "abroad"), "FMCA": ("Australian court", "abroad"), "FCCA": ("Australian court", "abroad"), "NSWCA": ("New South Wales Court of Appeal", "abroad"), "NSWSC": ("New South Wales Supreme Court", "abroad"),
    "VSCA": ("Victoria Court of Appeal (Australia)", "abroad"), "VSC": ("Victoria Supreme Court (Australia)", "abroad"), "QCA": ("Queensland Court of Appeal", "abroad"), "WASCA": ("Western Australia Court of Appeal", "abroad"), "SASC": ("South Australia Supreme Court", "abroad"),
    "AATA": ("Australian tribunal", "abroad"), "RRTA": ("Australian refugee tribunal", "abroad"), "NZCA": ("New Zealand Court of Appeal", "abroad"), "NZSC": ("New Zealand Supreme Court", "abroad"), "NZHC": ("New Zealand High Court", "abroad"), "NZIPT": ("New Zealand immigration tribunal", "abroad"), "NZAR": ("New Zealand", "abroad"),
    "ZACC": ("South African Constitutional Court", "abroad"), "ZASCA": ("South African Supreme Court of Appeal", "abroad"), "HKCFA": ("Hong Kong Court of Final Appeal", "abroad"), "HKCA": ("Hong Kong Court of Appeal", "abroad"), "HKCFI": ("Hong Kong court", "abroad"),
    "SGCA": ("Singapore Court of Appeal", "abroad"), "SGHC": ("Singapore High Court", "abroad"), "ECHR": ("European Court of Human Rights", "abroad"), "CJEU": ("Court of Justice of the European Union", "abroad"), "EUECJ": ("Court of Justice of the European Union", "abroad"),
})
FRENCH_COURTS = {"CSC": "SCC", "CAF": "FCA", "CF": "FC", "CFPI": "FCT", "CCI": "TCC", "CACM": "CMAC", "SPR": "RPD", "SAR": "RAD", "SAI": "IAD", "CISR": "IRB"}
# Codes that are also a yearly law report ("2004 DTC 6071"): read by the report grammar.
_NOT_NEUTRAL = {"DTC", "CLLC", "CTC", "GTC", "BTC", "CEB", "CB"}
_FIRST_YEAR = {"SCC": 2000, "FCA": 2001, "FC": 2001, "FCT": 2001}
_LAST_NUMBER = {"SCC": 140, "FCA": 700, "FCT": 1500, "FC": 2400}

# --------------------------------------------------------------------------------------------------------------- law reports
# key -> group. "scr"/"fed" can hold a decision of the library; the rest say where the case was decided. The key is the abbreviation's letters.
_REPORT_GROUPS = {
    "scr": "SCR",
    "fed": "FC FCR FTR NR EXCR EXC EXCHCR",
    "prov": (
        "OR OWN OLR OWR OAC OAR OTC OPR OTCUNED ONTLR DLR WWR WLR CPC CPR CCC CR CRNS CRR CRRTS CCEL CHRR CTC DTC NSR NBR APR NFLDPEIR NFPEIR NPEIR PEIR HAVPEI BCLR BCAC BCR BCWLD ALTALR ALTASC AR ARCLT ARUNED AWLD ALR SASKR SASKLR MANR MANLR MANRR TERRLR WAC WACAC "
        "RJQ RJT RJF RJDT RDJ RDF RFL RFP RPC RPR RRA RRAR RL RLNS RP RDI RDT DTE TAQ TT CA CS CSP CQ CP BR QB KB QAC QR QLR JE JQ JCPQ REJB AZ LCJ LCJUR LN DDCP SA CLP CALP TA RPQR RPQ RPS CSQ CBR CBRNS CANCC CANCRIMCAS CARSWELLNAT "
        "ALTALRBR BCLRBR SASKLRBR OMBREP CIRBR ACWS WCB MVR MPLR MPR OMBR OMB LCR LRBR CLRBR CANLRBR OLRBREP OLRB LAC UMAC CLLC CCLI CCLT CCLS CCPB CCLP CCEB CBLR BLR PPSAC PLR ESTR ETR ELR CELR CELRNS ADMINLR ADMINLRR IMMLR IMMLRR IMMAR IAC INR CER TTR TBR TCT STR GTC GSTC DLQ ILR CILR CNLR CLR CANTC CANABR ABD CASWELL "
        "CANRYCAS CRC CRTC CTR CRAC WCR WCATR WCAT WLTR EXCRR GR UCQB UCQBOS UCCP UCR UCKB UCCH UCEA OA OAPP PR CHCH NBEQ NBLR NSD NSDEC RGNS RC THOM KERR ALL ALLEN PUG HANNAY STEV JAMES TRU HAN OSLR EASTLR ELRR SCCAS COUTSC COUT CASSDIG CASDIG CASS SCCA SCCABULL CAR CAREY HODG HODGINS QPR QOR QUESC QUEKB QUEQB QUECA QLDR LPJ GRANT CHAMR TAY DRA DRAPER OS HET "
        "SCB SCJN RAC RCS CHY CLRNS CIPR CANSC CANSPR FOXPATC FOXPC FOX FPC CHRD CHRRD CFLQ NLR ALRB SLR SASK SASKLRBR MB OHRBID ARBSERV CPER OSCB ASCS CANLII CRNSS LRBC QCTA CCRR CARPC CANCS CLAS LRB BIOR WDCP WDFL WDCPD ALTAD FCRR NSRR CRT AWCBD"
    ),
    "uk": (
        "AC APPCAS CH CHD CHAPP CHDIV QBD QBDIV KBD CPD CPDIV PD PDIV P EXD EXDIV EQ HL HLC HLCAS HLSC PC PCC CP EX EXCH QBR ALLER ALLERREP ER ERREP WLRR TLR LT LTNS LTR LTJO LTOS LJ LJQB LJKB LJCH LJPC LJCP LJEX LJP LJMC LJPMA LJADM LJBCY LJNC WR SOLJ SJ SOLJO SOL JP JPJO JPN CRAPPR CRIMAPPR CRIMAPPREP CAR COXCC COX LGR LGRA ICR IRLR IMMAR IMMARR INLR "
        "RPC FSR EMLR EHRR ECR CMLR BCLC BCC LLREP LLLREP LLOYDSREP LLOYDREP LLLR LLLRR COMCAS ASPMC ASPMLC ASPMARCAS BWCC WCC ATC TC STC STR TAXCAS SC SCHL SLT SCLR SCLT SCOTLR SCOTLT SESSCAS SCOTLR D DUNL R RETTIE M MACPH F FRASER MACQ MACQHL MACR PATON SHMACL IR IRR ILTR ILT LRIR IRLR IRCL IRCH IRCHR IREQR NI NILR FLR FAMLAW HLR PCR PCRR CRIMLR CRLR UKHRR ACD ADMINLRUK COD "
        "TR EAST BAD BC BALD BA BALDNS BS BB BC BCALD BLI BING BINGNC BLNS BLINS BOSP BOSPUL BROCC BROPC BROWNPC BURR B BEAV CB CBNS CBOS CPNP CAMP CANDP CK CKANDP CARP CARM CARK COWP COREP COKE CROELIZ CROJAC CROCAR CRM CMR CMANDR CROMPM CARTH CLF CLFIN CLANDF COLL CR CURT DEGMG DEGMANDG DEGFJ DEGJ DEGJS DEGSM DEARS DEARSB DEARSCC DOUG DOUGL DOWL DOWLNS DOWLR DREW DRSM DRANDWAR EB EBE EDEN EANDB EE ELBL ELBLEL ESP EXCHR FF FOST FOSTF FANDF GEB GALL HARE HAGG HAGGADM HAGGCR HAGGECC HBL HN HANDN HW HOB HOBART HOWSTTR JAC JURNS JUR JW JOHNS KJ KANDJ KEEN KEN KNAPP LDRAYM LDRAY LEACH LEACHCC LECA LEW LEWCC LEWIN LOFFT LUSH MER MACG MACNG MADD MAD MSEL MS MW MANDW MG MANG MODR MOD MOO MOOPC MOOPCC MOOPCNS MOOIA MOOINDAPP MOOCC MOODCC MOODM MOORE MYCR MYK MK NEVM NR OWEN PWMS PEAKE PHILL PHIL PH PRICE PLOWD RUSS RUSSM RUSSRY RANDR ROBECC SALK SAUND WMSSAUND SCOTT SCOTTNR SHOW SHOWER SIM SIMS SIMST SMG SW SWTR SWAB SWANS STR STRA STARK STARKIE TAUNT TERMREP TYR VAUGH VENTR VERN VES VESSEN VESJR VESJUN VESSR VESB VB WILLES WILS WILSKB WMBL WBL WMROB WROB YB YJ YCCC YCEX YOUNGE Y JOHNSCH JH JLAT KAYJ "
        "ECC FAM CHPD PROB WN WNN WEB WEBPC WPC CUTLPCAS CARPPC GRIFFPC GOOD GOODPC HPC MACRPC DAVPC PATCAS LRQB LRHL LRPC LREQ LRCH LRCP LREX LRCHAPP LRPD LRPANDD LRHLSC LRIA LRINDAPP IA INDAPP CLR CC CCCAS CAPE"
    ),
    "us": (
        "SOUTHERN US SCT LED F FD F2D F3D FSUPP FED FEDR FEDCAS FEDREP FEDAPPX FRD FCAS ATL A PAC P SW SE SO NE NW NYS NY NYR CALRPTR CAL CALAPP MASS PA ILL OHIO OHIOST MICH CONN IOWA WASH WASHAPP WNAPP WIS MINN MD NJ NJL NJEQ GA TEX KAN KY LA LAANN ALA MISS MO MOAPP NEB NC SC SD ND VT VA WVA WYO ARIZ COLO DEL FLA IDAHO IND ME MAINE MONT NEV NH NM OKL OKLA OR ORE RI TENN UTAH "
        "USPQ HOW WALL WALLACE CRANCH WHEAT PET PETERS DALL BLACK OTTO GRAY CUSH PICK METC METCALF ALLENMASS WEND JOHNSON DENIO BARB HUN COWEN PAIGE SANDF MCLEAN SUMN GALLUS GALL STORY MASON WOODS BLATCHF AMREP AMDEC AMSTREP AMST LRA RCL ALR ALRFED COMP USDISTLEXIS USLEXIS LEXIS WL TC BTA CCPA FEDCL"
    ),
    "abroad": "ALR ALJR ALJ FCRA CLR VLR VR NSWLR NSWR NSWSR SRNSW QDR STRQD QLDLR SASR WAR WALR WALAWR TASSR TASLR ACTR ALD ACSR AIPC IPR FAMLR AAR ACRIMR ACLC LGERA LGRA LOCGTR NZLR NZAR NZFLR HRNZ GLR NZLRCA SALR SA BCLRSA AIR SCRIND ILRIND ILRALL ILRCAL ILRBOM ILRMAD MLJ HKLR HKLRD HKCFAR SLR EAR WIR LRC ILTR ILM ICJREP ICJR ICJ PCIJ ECHR ECHRR CDE UNTS CMR INTLR INTLLR ILRR NIGLR CEYLON",
}
REPORTS: dict[str, str] = {}
for _g, _keys in _REPORT_GROUPS.items():
    for _k in _keys.split():
        REPORTS.setdefault(_k, _g)
# Older and rarer series, found by counting the abbreviations of the whole library that had no group (2026-12-22). They say which court a
# number belongs to, and still need a case name right before them ("12 H.C. 5" alone can be anything).
_RARE_GROUPS = {
    "prov": (
        "BCREP NSREP ONTPR QUEPR REVLEG DORQB DOROB WESTWR QUEAC WESTLR WESTREP NWTR OLRD OLRBD OLAA AGAA BCCAAA SLAA MGAD NSLAA NBLAA CLAD AQ ONTAPPREP RDFQ LCLJ UCLJ UCLJNS UCPR CLP CIPR LN CANCRC CANCRIMC LAWAPP MANLJ"
        " BCREPS ALTALREP NBEQREP NFLDR NFLDLR YR OPRD QUERSC QUERKB QUERQB QUEKBR QUESCR MLRQB MLRSC MLRKB"
    ),
    "fed": "FCA FCANO FTRNO CANFC",
    "scr": "CANSCE",
    "uk": (
        "LR AE HC ADE ADEL MOOREPC MOOREPCC CUTPC BP CRAR STTR EWJ EWCACIV EWCACRIM EWHC SCHLEF LRCCR LRAE LRSCAPP LRSCDIV MACQHLCAS PWM DRWAR DEGS OH OHD CHCA CHCAS PB RUSSGELD HM HANDC AANDE BANDP SIMSTU TAXC CIF CLFINN"
        " BLH BROWNEL BULST DYER GODB KEB LEV LDRAYMOND STYLE VENT YELV MODREP COLLAS CARKIR CARP CARM DEGFANDJ DEGMACG JURNSS NSCP MOORECP MOOREKB BINGNS SCOTTNS PCAPP KNAPPPC AMBL ATK DICKENS PRECCH SWANST TURNR YOUCOLL"
    ),
    "us": "USR USREP PACREP NYREP ILLAPP USAPPLEXIS LAAN ATLREP NEREP NWREP SEREP SOREP SWREP MASSREP ILLREP MICHREP OHIOREP PAST PAREP NYSUPP MARYLANDREP CALREP WISREP FEDCIR FAPPX",
    "abroad": "SERIESA SERA ATD NIGSC EHRLR UNRIAA NZLRSC NZLJ",
    "tribunal": "CPSSRB CPSLRB CITTNO CITTD TMOBNO CLCAOD CATD CMAR CTABD CIRBD CARTD PSSRBD PSLRBD",
    "irb": "IABD IADD CRDD RPDD RADD IDD",
}
RARE_REPORTS: dict[str, str] = {}
for _g, _keys in _RARE_GROUPS.items():
    for _k in _keys.split():
        if _k not in REPORTS:
            RARE_REPORTS.setdefault(_k, _g)
# Other spellings of the same report. The value is the key that is stored (the one the library's own report numbers use).
SAME_REPORT = {
    "RCS": "SCR", "CANSCR": "SCR", "CANSC": "SCR", "SUPCTR": "SCR", "CANSUPCR": "SCR", "CANSUPCTR": "SCR", "SUPCR": "SCR", "CF": "FC", "RCF": "FCR", "FEDCR": "FCR",
    "EXCR": "EXCR", "EXCCR": "EXCR", "CANEXCR": "EXCR", "EXCHCR": "EXCR", "CANEXR": "EXCR", "RCDEE": "EXCR", "CDELE": "EXCR", "EXCHR": "EXCR", "EXR": "EXR", "CANEXCHCR": "EXCR",
    "ALLENGR": "ALLER", "AER": "ALLER", "AIIER": "ALLER", "ALLENGLANDREPORTS": "ALLER", "ALLERR": "ALLER", "ONTR": "OR", "ONTREP": "OR", "OREP": "OR", "ONTLR": "OLR", "ONTWN": "OWN", "ONTWR": "OWR", "ONTAR": "OAR", "ONTAPPR": "OAR", "ONTAPP": "OAR",
    "MANREP": "MANR", "ALTAR": "AR", "ALTAREP": "AR", "SASKREP": "SASKR", "CANCRIMCASES": "CCC", "CANCRIMCAS": "CCC", "CANCRCAS": "CCC", "CANCC": "CCC", "CCCAN": "CCC", "CANABR": "CANABR", "CHYD": "CHD", "CHDIV": "CHD", "CHANCERYDIVISION": "CHD", "CHYDIV": "CHD", "CHYAPP": "CHAPP",
    "QBDIV": "QBD", "PDIV": "PD", "PROBDIV": "PD", "PROB": "P", "EXDIV": "EXD", "CPDIV": "CPD", "APPC": "APPCAS", "APPEALCASES": "APPCAS", "APPCASES": "APPCAS", "ACAS": "APPCAS", "CRIMAPPR": "CRAPPR", "CRIMAPPREP": "CRAPPR", "CRAPPREP": "CRAPPR",
    "LLREP": "LLOYDSREP", "LLOYDREP": "LLOYDSREP", "LLOYDSR": "LLOYDSREP", "LLOYDSLR": "LLOYDSREP", "LIREP": "LLOYDSREP", "NFLDPEIR": "NFLDPEIR", "NFPEIR": "NFLDPEIR", "NFLDANDPEIR": "NFLDPEIR", "NPEIR": "NFLDPEIR", "NBREP": "NBR", "NEWBRUNSR": "NBR",
    "TIMESLR": "TLR", "THETIMESLR": "TLR", "TIMESLAWREPORTS": "TLR", "FED": "F", "FEDR": "F", "FEDREP": "F", "FSUP": "FSUPP", "IMMLREP": "IMMLR", "ILMMLR": "IMMLR", "IMMLRR": "IMMLR", "IMMLTR": "IMMLR", "IMMNR": "IMMLR", "IMRLR": "IMMLR", "ADMLR": "ADMINLR", "ADMINR": "ADMINLR", "ADMINCR": "ADMINLR",
    "RJQC": "RJQ", "QUESC": "CS", "RAC": "CA", "LCANJUR": "LCJ", "LCJUR": "LCJ", "LCJAR": "LCJ", "MOOPCC": "MOOPC", "CRIMR": "CR",
}
JOURNALS = {
    "ALJ", "LQR", "MLR", "CLJ", "OHLJ", "OJLS", "ICLQ", "CLQ", "CRIMLQ", "CRLQ", "CBR", "CANBR", "CANBARREV", "CANBR", "CBARREV", "CANBARR", "MCGILLLJ", "MCGLJ", "UTLJ", "UTLR", "UBCLR", "UBCLREV", "OTTAWALREV", "OTTAWALR", "SCLR", "SUPCTLREV", "SUPCTLR", "SUPREMECOURTLR",
    "RDUS", "RGD", "CDED", "CDED", "RDMCGILL", "THEMIS", "RJT", "RDUL", "RNOT", "RNOTTE", "CAPUBADMIN", "NATLJCONSTL", "NJCL", "JLPOL", "ADVOCATE", "ADVQ", "ADVOCATESQ", "GAZETTE", "CGAZII", "CGAZI", "CANGAZI", "CANGAZII", "GOII", "GOI", "CANTS", "UNTS", "CTS", "CANLIIDOCS", "ARIZLREV", "YALELJ", "HARVLR", "QUEENSLJ", "QLJ", "DALLJ",
    "CJLJ", "CJALP", "IPJ", "RCLF", "RFDL", "CANJFAML", "CANJWOMENL", "LEGN", "JURISTAT", "MAN", "HOFSTRALREV", "CANJLJUR", "WINDSORYBACCESSJUST", "RCDI", "RDIMM", "CANYBINTL",
}
_JOURNAL_END = re.compile(r"(?:LREV|LQREV|BARREV|LAWREVIEW|LAWREV|YB\w*|LJOURNAL|LAWJOURNAL|REVIEW|JOURNAL|QUARTERLY|LFORUM|FORUM|LQ|REVUEDUBARREAU|RDUB|RDUN|CANBR|JINTL\w*|JLEGST\w*|JLEGSTUD|REV)$")
STATUTES = {
    "RSC", "SC", "SO", "RSO", "RSBC", "SBC", "SA", "RSA", "RSM", "SM", "CCSM", "RSQ", "SQ", "LRQ", "LRC", "LC", "LQ", "RSNS", "SNS", "SS", "RSS", "RSNB", "SNB", "RSN", "RSNL", "SNL", "SN", "RSPEI", "SPEI", "RSNWT", "SNWT", "SNWT", "RSY", "SY", "SOR", "DORS", "CRC", "OREG", "RRO", "RRQ", "OIC", "PC", "TR", "USC", "CFR", "STAT", "USCA", "FEDREG",
    "SI", "TS", "VICT", "VIC", "GEO", "EDW", "ELIZ", "WM", "WILL", "HEN", "GEORGE", "EDWARD", "VICTORIA", "ELIZABETH", "CAR", "CARII", "ANNE", "JAC", "GEOV", "GEOVI", "ELIZII", "EDWVII", "CPR", "CC", "CCQ", "CCP", "CCLC", "CPC", "BNA", "ART", "ARTS", "REG", "REGS", "CHAP", "CH", "CL",
}
_NOT_REPORTS = {
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER", "JAN", "FEB", "MAR", "APR", "JUN", "JUL", "AUG", "SEP", "SEPT", "OCT", "NOV", "DEC", "JANVIER", "MARS", "MAI", "JUIN",
    "NO", "NOS", "VOL", "VOLNO", "VOLNOS", "TAB", "EXHIBIT", "PAGE", "PAGES", "PARA", "PARAS", "RULE", "RULES", "SECTION", "SECTIONS", "SUBSECTION", "ARTICLE", "PARAGRAPH", "PARAGRAPHS", "ACT", "PATENT", "CLAIM", "CLAIMS", "ITEM", "LINE", "LOT", "UNIT", "SCHEDULE", "PART", "VOLUME", "QUESTION", "QUESTIONS", "IN", "THE", "ON", "OF", "BY", "AT", "AND", "OR", "TO",
    "DAYS", "HOURS", "CANADA", "ONTARIO", "QUEBEC", "TORONTO", "AM", "PM", "GST", "KM", "KG", "MG", "ML", "CM", "MM", "ID", "TREATY", "FILE", "DOCKET", "NOTE", "IBID", "SUPRA", "ORDER", "BILL", "FORM", "TABLE", "FIGURE", "APPENDIX", "ANNEX", "PATENTNO", "S", "SS", "C", "T", "E", "I", "II", "III", "IV", "N", "O", "V", "VI", "VII", "X", "L", "K", "G", "H", "J", "W", "PG", "PP", "AU", "BOX", "UTC", "EST", "MR", "MS", "MRS", "DR",
}

_YEAR = r"(?:1[6-9]|20)\d\d"
_WORD = r"(?:[A-Z][a-z]{0,10}(?:['’]?s\b)?\.?|&(?:amp;)?)"
_ABB = rf"{_WORD}(?:[ \u00a0]?{_WORD}){{0,8}}"
_SER = r"(?:[ \u00a0]?(?P<ser1>[23456]\s?(?:d|nd|rd|th|e|i[eè]me))\b\.?|\s?\(\s?(?P<ser>\d{1,2})\s?(?P<serx>d|nd|rd|th|st|e|er|re|[eè]me|i[eè]me)\s?\)\.?)"
_COURT_IN = r"(?:\s?\((?:H\.?\s?L\.?|P\.?\s?C\.?|N\.?\s?S\.?|O\.?\s?S\.?|Q\.?\s?B\.?|C\.?\s?A\.?|J\.?|Can\.?|Eng\.?|Pt\.?\s?\d|Sc\.?|Ir\.?|T\.?S\.?|K\.?\s?B\.?|Ch\.?|Civ\.?|Crim\.?|S\.?\s?C\.?|1|2|3|\d{1,2}\s?(?:Wheat|Cranch|Wall|How|Pet|Dall|Black)\.?)\s?\))"
# "[1919]", "(1888),", "[19161" (a scanned bracket), "[1988-89]"
_YB = rf"(?:(?P<sq>\[)\s?(?P<y1>{_YEAR})(?:\s?[-–/]\s?\d\d(?:\d\d)?)?\s?(?:\]|\)|\[|(?<=\d)[1lIJ](?=\s)|\}})|\(\s?(?P<y2>{_YEAR})(?:\s?[-–/]\s?\d\d(?:\d\d)?)?\s?[\)\]])"
REPORT_RE = re.compile(
    rf"(?:{_YB}\s*,?\s*(?P<v1>(?:\d{{1,3}}|1[1-3]\d\d)(?:\.?\s+|(?=F\.?C\.?[RA]?\.?\s|S\.?C\.?R\.?\s)))?|(?<![\w/.,$\-–])(?:(?P<y3>{_YEAR})(?:\]|\s*,)?\s+)?(?P<v2>\d{{1,4}})\s+)"
    rf"(?P<abb>{_ABB}){_SER}?{_COURT_IN}?\s*,?\s*(?:p\.\s?)?(?:D/)?(?P<page>\d{{1,5}})(?P<pl>[A-Za-z]?)(?!(?!at\s)[\w%$]|[.,]\d|-\d\d\b-?)"
)
# "2004 DTC 6071", "99 D.T.C. 5043" have no volume: the year or two digits stand in for it and REPORT_RE reads them as the volume.
_NO = r"(?:No|NO|no|N[°ºo]|n[°ºo]|#|Nos?|nos?|n\s?o)\s?\.?\s?"
DB_RE = re.compile(
    rf"(?:(?<![^\W_])[\[(_]?\s?(?P<year>{_YEAR})\s?[\])_]?\s*[,.]?\s*)(?P<abb>(?:[A-Z][a-z]{{0,6}}\.?\s?){{2,8}}),?\s*(?:{_NO})(?P<n>\d{{1,6}})(?!\w)"
)
_DB_LETTERS = {"FCJ", "ACF", "SCJ", "ACS", "OJ", "BCJ", "AJ", "QJ", "JQ", "SJ", "MJ", "NSJ", "NBJ", "NJ", "PEIJ", "YJ", "NWTJ", "TCJ", "ACI", "CTTTD", "CTTT", "FCAJ", "FCTJ", "FCTD", "RPDD", "RADD", "IADD", "IDD", "CRDD", "DSSR", "DSAI", "SCCA", "CSCR"}
DB_NO_NUMBER_WORD_RE = re.compile(
    rf"(?<!\w)[\[(]\s?(?P<year>{_YEAR})\s?[\])]\s*,?\s*(?P<abb>F\.?\s?C\.?\s?J\.?|A\.?\s?C\.?\s?F\.?|S\.?\s?C\.?\s?J\.?|A\.?\s?C\.?\s?S\.?|O\.?\s?J\.?|B\.?\s?C\.?\s?J\.?|T\.?\s?C\.?\s?J\.?|R\.?\s?P\.?\s?D\.?\s?D\.?|I\.?\s?A\.?\s?D\.?\s?D\.?|C\.?\s?R\.?\s?D\.?\s?D\.?)\s*(?P<n>\d{{1,6}})(?!\w)"
)
DB_YEAR_AFTER_RE = re.compile(rf"(?<!\w)(?<!\d[\])])(?<!\d[\])] )(?P<abb>(?:[A-Z]\.?\s?){{2,5}})\s*{_NO}(?P<n>\d{{1,6}}),?\s*[\[(](?P<year>{_YEAR})[\])]")
NEUTRAL_RE = re.compile(
    rf"(?<![\w/$.])(?:[\[(]\s?)?(?P<year>(?:19|20)\d\d)\s?[\])]?\s*,?\s*(?P<court>[A-Z]{{2,8}}|Comp\.?\s?Trib\.?|F\.\s?C\.\s?A\.?|F\.\s?C\.\s?T\.?(?:\s?D\.?)?|F\.\s?C\.?|S\.\s?C\.\s?C\.?|C\.\s?A\.\s?F\.?|FC\.|FCA\.|SCC\.)\s*(?P<sub>Civ|Crim|\(Admin\)|\(Civ\)|\(Crim\)|\([GT]\)(?=\s\d))?\s*(?:{_NO})?(?P<n>\d{{1,6}})(?![\w])"
)
CANLII_RE = re.compile(rf"(?<![\w/])[\[(]?(?P<year>{_YEAR})[\])]?\s*,?\s*Can\s?L[Il1][Il1]\s*(?:{_NO})?(?P<n>\d{{1,9}})(?!\w)", re.I)
VENDOR_RE = re.compile(
    rf"(?<![\w/])[\[(]?(?P<year>{_YEAR})[\])]?\s*,?\s*(?P<db>Carswell\s?(?:Nat|Ont|BC|Alta|Que|Man|Sask|NS|NB|Nfld|PEI|Yukon|Nun|NWT)|LN[A-Z]{{4,8}}|WL|(?:U\.?S\.?\s)?(?:(?:App|Dist)\.?\s)?LEXIS|(?:SOQUIJ\s)?AZ\s?[-‑–]?)\s*(?:{_NO})?(?P<n>\d{{1,9}})(?![\w-])"
)
DOCKET_RE = re.compile(r"(?<![\w-])(?P<t>IMM|DES|ITA|GST|CONF|A|T|I)\s?[-–‑]\s?(?P<n>\d{1,6})\s?[-–‑]\s?(?P<y>\d{4}|\d{2})(?![\w-])")
# Quebec digests number by year: "J.E. 81-866", "D.T.E. 92T-90", "REJB 1999-12345"
QUEBEC_RE = re.compile(r"(?<![\w.])(?P<abb>J\.\s?E\.|JE|D\.\s?T\.\s?E\.|DTE|REJB|R\.E\.J\.B\.|EYB|B\.E\.|J\.\s?T\.)\s*(?P<y>(?:19|20)?\d\d)(?P<t>T|BE)?\s?[-–‑]\s?(?P<n>\d{1,6})(?!\w)")
UNREPORTED_RE = re.compile(r"(?:\(?unreported\)?|non publi[ée]e?|inédite?)", re.I)


# How many Federal Court and Federal Court of Appeal judgments the F.C.J. database numbered each year. It numbers them in the order they come
# out: "[2001] F.C.J. No. 1049" is a judgment of early July. Measured on 3,300 numbers printed beside a decision's own (98% within 0.1 of a year).
FCJ_YEAR = {2001: 2016, 2002: 1871, 2003: 2057, 2004: 2237, 2005: 2199, 2006: 2030, 2007: 1831, 2008: 2043, 2009: 1650, 2010: 1662, 2011: 1928, 2012: 1685, 2013: 1489, 2014: 1346, 2015: 1588, 2016: 1424, 2017: 1346}


@dataclass
class Number:
    start: int
    end: int
    kind: str                 # neutral | canlii | db | report | docket
    text: str                 # printed plainly: "2019 SCC 65", "[1999] 2 SCR 817"
    keys: tuple[str, ...]     # lookup keys, the same shape as citation_refine.identifier_keys
    year: int | None
    group: str                # scope | irb | fed | prov | uk | us | abroad | scr | db | other
    court: str | None = None  # neutral code in English
    report: str | None = None
    weak: bool = False        # an abbreviation this module does not know: needs a case name right before it
    volume: int | None = None
    page: int | None = None
    extra: dict = field(default_factory=dict)


def letters(abb: str) -> str:
    return re.sub(r"[^A-Z]", "", abb.replace("&amp;", "&").upper())


def court_name(code: str) -> tuple[str, str] | None:
    return COURTS.get(FRENCH_COURTS.get(code, code))


def neutral_keys(year: int, court: str, n: int) -> tuple[str, ...]:
    keys = [f"{year} {court} {n}"]
    if court == "FC":
        keys.append(f"{year} FCT {n}")
    elif court == "FCT":
        keys.append(f"{year} FC {n}")
    return tuple(keys)


def _neutral(m) -> Number | None:
    raw = letters(m.group("court"))
    dotted = "." in m.group("court")
    court = FRENCH_COURTS.get(raw, raw)
    if court == "FCTD":
        court = "FCT"
    if raw in _NOT_NEUTRAL or raw in _NOT_REPORTS and raw not in COURTS or raw in STATUTES and raw not in ("CF",):
        return None
    year, n = int(m.group("year")), int(m.group("n"))
    first = _FIRST_YEAR.get(court)
    if first and (year < first or n > _LAST_NUMBER[court] or n == 0) or dotted and not first or year > 2035:
        return None
    known = COURTS.get(court)
    if known is None and (len(raw) < 3 or year < 1997 or n > 99999 or raw in REPORTS or raw in SAME_REPORT or raw in _DB_LETTERS or raw in JOURNALS):
        return None
    if year < 1997 and court not in ("UKPC", "UKHL", "HCA", "ZASCA", "EWCA", "EWHC", "ECHR", "CHRT", "CIRB", "TCC"):
        return None
    sub = re.sub(r"[()]", "", m.group("sub") or "")
    keys = neutral_keys(year, court, n) if not sub else (f"{year} {court}{sub.upper()} {n}",)
    return Number(m.start(), m.end(), "neutral", f"{year} {court}{' ' + sub if sub else ''} {n}", keys, year, known[1] if known else "other", court=court, weak=known is None)


_GAZETTE_BEFORE = re.compile(r"(?:\bc(?:h(?:ap)?)?\.|\bs(?:ect?|s)?\.|\bart(?:s|icles?)?\.?|\bsections?|\brules?|\bpara(?:s|graphs?)?\.?|\bNo\.?|\bpp?\.|\bpages?|,\s?ch|§)\s*$", re.I)


def _report(m, text: str) -> Number | None:
    abb = m.group("abb").strip()
    raw = letters(abb)
    ser1 = m.group("ser1")
    year = m.group("y1") or m.group("y2") or m.group("y3")
    square = bool(m.group("sq"))
    vol = m.group("v1") or m.group("v2")
    volume = int(vol.strip(" .\n\u00a0")) if vol else None
    page = int(m.group("page"))
    start = m.start()
    if volume and (raw in ("SO", "S") and (m.group("ser1") or "")[:1] == "2" or raw == "SO" and "So." in abb):      # "552 So.2d 1117": the Southern Reporter
        raw = "SOUTHERN"
    if raw in _NOT_REPORTS and not (raw in ("P", "F", "R", "D", "M", "B", "Y") and (square or vol)) and not (raw == "OR" and abb.count(".") + (abb == "OR")) and not (raw == "APR" and volume and abb.count(".") > 1) or not raw:
        return None
    if raw in ("P", "F", "R", "D", "M", "B", "Y", "A") and "." not in abb and not (raw == "R" and volume and m.group("y2")):      # "Browne v Dunn (1893), 6 R 67"
        return None
    key = "OLRBREP" if raw.startswith("OLRBREP") else SAME_REPORT.get(raw, raw)
    statute = raw in STATUTES
    if statute and not (raw == "PC" and volume and re.search(r"\bL\.?\s?R\.?,?\s*$", text[max(0, start - 8) : start]) or raw in ("SC", "CH", "CPR", "CPC", "PC", "TR", "SA", "CC", "CAR", "JAC") and (square and raw != "PC" or volume is not None and (year or m.group("ser") or raw in ("CPR", "CPC", "TR")))):
        return None
    if raw == "SC" and not square:
        return None
    if raw == "TR" and not (volume and volume <= 8 and "." in abb):
        return None
    if raw == "CC" and not square:
        return None
    journal = raw in JOURNALS or key not in REPORTS and _JOURNAL_END.search(raw)
    if journal and not (raw == "CBR" and volume and "." in abb and not re.search(r"Rev|Bar", abb)):
        return Number(start, m.end(), "journal", m.group(0), (), int(year) if year else None, "journal")
    if not vol and not square and not (m.group("y2") and "." in abb and key in ("WN", "AC", "CH", "KB", "QB", "SCR")):      # "(1919) W.N. 317"
        return None
    if not vol and not year:
        return None
    if vol and not year and _GAZETTE_BEFORE.search(text[max(0, start - 12) : start]):
        return None
    group = REPORTS.get(key)
    weak = group is None
    group = group or RARE_REPORTS.get(key)
    if weak:
        dots = abb.count(".")
        if len(raw) < 2 or dots < 2 and not (raw == abb and len(raw) >= 3):
            if not (dots and year):
                return None
    series = (m.group("ser") + ("D" if m.group("serx") in ("d", "nd", "rd") else "TH" if m.group("serx") in ("th", "e", "er", "re", "ème", "eme", "ième", "ieme", "st") else "")) if m.group("ser") else ""
    if ser1:
        series = re.sub(r"\s", "", ser1).upper().replace("ND", "D").replace("RD", "D")
    if volume is not None and volume > 1900 and not year:   # "2004 DTC 6071"
        year = str(volume)
        keys = [f"{year} {key}{series} {page}"]
        shown = f"{year} {abb}{' (' + series.lower() + ')' if series else ''} {page}"
        volume = None
    else:
        # The year of a bound volume is not part of its number: "(1999), 174 D.L.R. (4th) 193" and "174 D.L.R. (4th) 193" are one case.
        # "[1999] 2 S.C.R. 817" needs its year: volume 2 exists in every year.
        yearless = [f"{volume} {key}{series} {page}"] if volume is not None and (not square or volume > 12) and not (key == "SCR" and volume <= 4 and year and int(year) >= 1923) else []
        keys = ([f"{year} {volume} {key}{series} {page}" if volume is not None else f"{year} {key}{series} {page}"] if year else []) + yearless
        shown = (f"[{year}] " if square else f"({year}), " if year else "") + (f"{volume} " if volume is not None else "") + abb + (f" ({series.lower()})" if series else "") + f" {page}"
    if page == 0:      # "[1990] 2 S.C.R. 000": the page was not known yet
        keys = []
    if key in ("FC", "FCR") and year and page and (volume is not None or key == "FC" or int(year) < 2001):     # "[2012] FCR 473" lost its volume; it is not the decision 2012 FC 473
        other = "FCR" if key == "FC" else "FC"
        keys.append(f"{year} {volume} {other} {page}" if volume is not None else f"{year} {other} {page}")
    out = Number(start, m.end(), "report", shown, tuple(dict.fromkeys(keys)), int(year) if year else None, group or "other", report=key, weak=weak, volume=volume, page=page)
    out.extra["square"] = square
    if m.group("pl"):
        out.extra["letter"] = m.group("pl").lower()
    return out


_LR_BEFORE = re.compile(r"(?:\bL\.?\s?R\.?,?|\bLaw\s+Rep(?:orts|\.)?,?|\bQ\.?\s?R\.?,?|\bQ\.?\s?O\.?\s?R\.?,?|\bR\.?\s?J\.?\s?Q\.?,?)\s*$")


def find_numbers(text: str) -> list[Number]:
    """Every number in reading order; overlaps settled in favour of the longer, better known reading."""
    found: list[Number] = []
    for m in CANLII_RE.finditer(text):
        y, n = int(m.group("year")), int(m.group("n"))
        found.append(Number(m.start(), m.end(), "canlii", f"{y} CanLII {n}", (f"{y} CANLII {n}",), y, "db"))
    for m in VENDOR_RE.finditer(text):
        db = re.sub(r"[^A-Za-z]", "", m.group("db"))
        found.append(Number(m.start(), m.end(), "db", f"{m.group('year')} {db} {m.group('n')}", (f"{m.group('year')} {db.upper()} {int(m.group('n'))}",), int(m.group("year")), "db", report=db.upper()))
    for rx in (DB_RE, DB_NO_NUMBER_WORD_RE, DB_YEAR_AFTER_RE):
        for m in rx.finditer(text):
            raw = letters(m.group("abb"))
            if raw in STATUTES or raw in _NOT_REPORTS or len(raw) < 2 or raw in COURTS and raw not in _DB_LETTERS:
                continue
            if rx is DB_YEAR_AFTER_RE and raw not in _DB_LETTERS or raw.startswith(("SOR", "DORS", "SECTION", "PATENT")):
                continue
            y, n = int(m.group("year")), int(m.group("n"))
            found.append(Number(m.start(), m.end(), "db", f"[{y}] {raw} No {n}", (f"{y} {raw} {n}",), y, "db", report=raw, weak=raw not in _DB_LETTERS and not raw.endswith(("J", "D", "A"))))
    for m in QUEBEC_RE.finditer(text):
        raw, y = letters(m.group("abb")), m.group("y")
        found.append(Number(m.start(), m.end(), "db", " ".join(m.group(0).split()), (f"{raw} {y}{m.group('t') or ''}-{int(m.group('n'))}",), int(y) if len(y) == 4 else (1900 if int(y) > 40 else 2000) + int(y), "prov", report=raw))
    for m in NEUTRAL_RE.finditer(text):
        num = _neutral(m)
        if num:
            found.append(num)
    pos = 0
    while True:
        m = REPORT_RE.search(text, pos)
        if m is None:
            break
        num = _report(m, text)
        if num is None:
            pos = m.start() + 1
            # "c. 11, 2 F.C. 5": try again from the next digit or bracket, not from inside the same number
            while pos < len(text) and text[pos].isdigit():
                pos += 1
            continue
        found.append(num)
        pos = m.end()
    for num in found:
        if num.kind == "report":
            before = _LR_BEFORE.search(text, max(0, num.start - 14), num.start)
            if before:
                tag = letters(before.group(0))
                if tag in ("LR", "LAWREP", "LAWREPORTS"):
                    num.extra["lr"] = True
                    num.keys = tuple(re.sub(r"(\d+) ", r"\1 LR", k, count=1) if num.year is None else k for k in num.keys)
                    num.group, num.weak = "uk", False
                else:
                    num.group, num.weak = "prov", False
                num.start = before.start() + (len(before.group(0)) - len(before.group(0).lstrip()))
    for m in DOCKET_RE.finditer(text):
        y = m.group("y")
        y = y if len(y) == 4 else ("19" if int(y) > 40 else "20") + y
        found.append(Number(m.start(), m.end(), "docket", f"{m.group('t')}-{int(m.group('n'))}-{y[2:]}", (f"{m.group('t')}-{int(m.group('n'))}-{y[2:]}",), int(y), "docket"))
    rank = {"canlii": 0, "neutral": 1, "db": 2, "report": 3, "journal": 4, "docket": 5}
    found.sort(key=lambda n: (n.weak, rank[n.kind], n.start - n.end))
    taken: list[Number] = []
    spans: list[tuple[int, int]] = []
    import bisect

    for num in found:
        i = bisect.bisect_left(spans, (num.start, num.end))
        if i < len(spans) and spans[i][0] < num.end or i and spans[i - 1][1] > num.start:
            continue
        spans.insert(i, (num.start, num.end))
        taken.append(num)
    taken.sort(key=lambda n: n.start)
    return taken
