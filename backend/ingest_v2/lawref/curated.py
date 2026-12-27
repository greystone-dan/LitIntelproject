"""Hand-kept law names that no list gives: the Constitution, treaties, laws that were repealed or renamed, provincial codes, short names.

Each entry: law id -> (title, whose law, kind, names as decisions print them). Ids that start with "acts/" or "regulations/" are stored
Justice laws; the others name a law whose text iLit does not hold, so a reference to it is explained, not linked:
  old/...      a federal law that is no longer in force        int/...  a treaty or other international instrument
  prov/XX/...  a law of a province or territory                foreign/... another country's law
"""

CHARTER = "acts/CONST-1982"
CA1982 = "acts/CONST-1982"
CA1867 = "acts/CONST-1867"

LAWS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    # ---- Constitution
    "acts/CONST-1982#charter": ("Canadian Charter of Rights and Freedoms", "CA", "charter", (
        "Canadian Charter of Rights and Freedoms", "Charter of Rights and Freedoms", "Canadian Charter of Rights", "Canadian Charter", "Charter of Rights",
        "Charte canadienne des droits et libertés", "Charte canadienne")),
    "acts/CONST-1982": ("Constitution Act, 1982", "CA", "act", ("Constitution Act, 1982", "Constitution Act 1982", "Loi constitutionnelle de 1982")),
    "acts/CONST-1867": ("Constitution Act, 1867", "CA", "act", (
        "Constitution Act, 1867", "Constitutional Act, 1867", "Constitution Act 1867", "British North America Act, 1867", "British North America Act", "British North America Acts", "British North American Act", "B.N.A. Act, 1867", "B.N.A. Act",
        "BNA Act, 1867", "BNA Act", "B. N. A. Act", "Confederation Act", "Confederation Act, 1867", "Loi constitutionnelle de 1867", "Acte de l'Amérique du Nord britannique")),
    "acts/CANADA-1982": ("Canada Act 1982", "CA", "act", ("Canada Act 1982", "Canada Act, 1982", "Loi de 1982 sur le Canada")),
    # ---- stored federal laws under another name
    "acts/F-7": ("Federal Courts Act", "CA", "act", ("Federal Court Act", "Federal Courts Act", "Loi sur la Cour fédérale", "Loi sur les Cours fédérales")),
    "regulations/SOR-98-106": ("Federal Courts Rules", "CA", "reg", ("Federal Courts Rules", "Federal Court Rules, 1998", "Federal Courts Rules, 1998", "Règles des Cours fédérales", "Règles de la Cour fédérale (1998)")),
    "regulations/SOR-93-22": ("Federal Courts Citizenship, Immigration and Refugee Protection Rules", "CA", "reg", (
        "Federal Courts Citizenship, Immigration and Refugee Protection Rules", "Federal Courts Immigration and Refugee Protection Rules", "Federal Court Immigration and Refugee Protection Rules",
        "Federal Court Immigration Rules", "Federal Court Immigration Rules, 1993", "Federal Courts Immigration Rules", "Citizenship, Immigration and Refugee Protection Rules",
        "Règles des cours fédérales en matière d'immigration et de protection des réfugiés", "Règles des cours fédérales en matière de citoyenneté, d'immigration et de protection des réfugiés")),
    "acts/I-2.5": ("Immigration and Refugee Protection Act", "CA", "act", (
        "Immigration and Refugee Protection Act", "Immigration and Refugee Act", "Immigration Refugee Protection Act", "Immigration and Refugees Protection Act", "Immigration and Protection of Refugees Act",
        "Immigration & Refugee Protection Act", "Loi sur l'immigration et la protection des réfugiés")),
    "regulations/SOR-2002-227": ("Immigration and Refugee Protection Regulations", "CA", "reg", (
        "Immigration and Refugee Protection Regulations", "Immigration and Refugee Protection Regulation", "Immigration and Refugee Regulations", "Immigration and Refugee Protection Act Regulations",
        "Immigration Refugee Protection Regulations", "Règlement sur l'immigration et la protection des réfugiés")),
    "acts/M-7.01": ("Migratory Birds Convention Act, 1994", "CA", "act", ("Migratory Birds Convention Act, 1994", "Migratory Birds Convention Act")),
    "acts/Y-1": ("Young Offenders Act", "CA", "act", ("Young Offenders Act", "Young Offender's Act", "Young Offender Act", "Loi sur les jeunes contrevenants")),
    "acts/O-3.01": ("Official Languages Act", "CA", "act", ("Official Language Act",)),
    "acts/C-18.3": ("Canadian International Trade Tribunal Act", "CA", "act", ("Canadian International Trade Act",)),
    "regulations/SOR-78-587": ("Federal-Provincial Fiscal Arrangements and Established Programs Financing Regulations, 1977", "CA", "reg", ("Fiscal Arrangements Regulations, 1977",)),
    "acts/C-1.8": ("Canada Corporations Act", "CA", "act", ("Canada Corporations Act",)),
    "acts/C-16.8": ("Veterans Well-being Act", "CA", "act", ("Canadian Forces Members and Veterans Re-establishment and Compensation Act", "Veterans Well-being Act", "Veteran's Well-being Act")),
    "acts/W-11": ("Winding-up and Restructuring Act", "CA", "act", ("Winding-up Act", "Dominion Winding-up Act")),
    "acts/L-12.4": ("Lobbying Act", "CA", "act", ("Lobbyists Registration Act",)),
    "acts/S-6.6": ("shíshálh Nation Self-Government Act", "CA", "act", ("Sechelt Indian Band Self-Government Act",)),
    "acts/C-15.21": ("Canadian Environmental Assessment Act, 2012", "CA", "act", ("CEAA, 2012", "CEAA 2012")),
    "regulations/SOR-93-45": ("Convention Refugee Determination Division Rules", "CA", "reg", ("CRDD Rules",)),
    "acts/B-3": ("Bankruptcy and Insolvency Act", "CA", "act", ("Bankruptcy Act", "Loi sur la faillite")),
    "acts/T-13": ("Trademarks Act", "CA", "act", ("Trade-marks Act", "Trade Marks Act", "Trade Mark Act", "Trademark Act", "Loi sur les marques de commerce")),
    "acts/P-33.3": ("Federal Public Sector Labour Relations Act", "CA", "act", ("Public Service Labour Relations Act", "Federal Public Service Labour Relations Act")),
    "acts/P-33.35": ("Federal Public Sector Labour Relations and Employment Board Act", "CA", "act", ("Public Service Labour Relations and Employment Board Act",)),
    "acts/C-12.3": ("Canadian Bill of Rights", "CA", "act", ("Canadian Bill of Rights", "Bill of Rights", "Déclaration canadienne des droits")),
    "acts/C-8": ("Canada Pension Plan", "CA", "act", ("Canada Pension Plan", "Régime de pensions du Canada", "Canada Pension Plan Act")),
    "acts/C-54.011": ("Customs Tariff", "CA", "act", ("Customs Tariff", "Customs Tariff Act", "Tarif des douanes")),
    "acts/H-6": ("Canadian Human Rights Act", "CA", "act", ("Canada Human Rights Act",)),
    "acts/A-1": ("Access to Information Act", "CA", "act", ("Access To Information Act", "Access Act")),
    "regulations/SOR-93-133": ("Patented Medicines (Notice of Compliance) Regulations", "CA", "reg", (
        "Patented Medicines Notice of Compliance Regulations", "Patented Medicines NOC Regulations", "PM(NOC) Regulations", "PMNOC Regulations", "PM (NOC) Regulations", "PM NOC Regulations", "NOC Regulations",
        "Notice of Compliance Regulations", "Règlement sur les médicaments brevetés (avis de conformité)")),
    # ---- federal laws no longer in force (no text stored)
    "old/immigration-act": ("Immigration Act (former)", "CA", "act", ("Immigration Act", "Immigration Act, 1976", "Immigration Act 1976", "Loi sur l'immigration", "Loi sur l'immigration de 1976", "former Immigration Act")),
    "old/immigration-regulations-1978": ("Immigration Regulations, 1978", "CA", "reg", ("Immigration Regulations, 1978", "Immigration Regulations 1978", "Immigration Regulations", "Immigration Regulation", "Règlement sur l'immigration de 1978")),
    "old/federal-court-rules": ("Federal Court Rules (C.R.C., c. 663)", "CA", "reg", ("Federal Court Rules", "Rules of the Federal Court", "Rules of the Federal Court of Canada", "Federal Court of Canada Rules", "Règles de la Cour fédérale")),
    "old/exchequer-court-rules": ("General Rules and Orders of the Exchequer Court of Canada", "CA", "reg", ("Exchequer Court Rules", "Rules of the Exchequer Court", "Rules of the Exchequer Court of Canada", "Exchequer Court of Canada Rules",
        "Rules and Orders of the Exchequer Court", "Rules and Orders of the Exchequer Court of Canada", "General Rules and Orders of the Exchequer Court", "General Rules and Orders of the Exchequer Court of Canada")),
    "old/unemployment-insurance-act": ("Unemployment Insurance Act", "CA", "act", ("Unemployment Insurance Act", "Unemployment Insurance Act, 1971", "Loi sur l'assurance-chômage", "Loi de 1971 sur l'assurance-chômage")),
    "old/unemployment-insurance-regulations": ("Unemployment Insurance Regulations", "CA", "reg", ("Unemployment Insurance Regulations",)),
    "old/narcotic-control-act": ("Narcotic Control Act", "CA", "act", ("Narcotic Control Act", "Narcotics Control Act", "Loi sur les stupéfiants")),
    "old/opium-and-narcotic-drug-act": ("Opium and Narcotic Drug Act", "CA", "act", ("Opium and Narcotic Drug Act", "Opium and Narcotic Drug Act, 1929")),
    "old/dominion-companies-act": ("Dominion Companies Act", "CA", "act", ("Dominion Companies Act",)),
    "old/combines-investigation-act": ("Combines Investigation Act", "CA", "act", ("Combines Investigation Act", "Loi relative aux enquêtes sur les coalitions")),
    "old/juvenile-delinquents-act": ("Juvenile Delinquents Act", "CA", "act", ("Juvenile Delinquents Act",)),
    "old/tobacco-products-control-act": ("Tobacco Products Control Act", "CA", "act", ("Tobacco Products Control Act",)),
    "old/war-measures-act": ("War Measures Act", "CA", "act", ("War Measures Act",)),
    "old/income-war-tax-act": ("Income War Tax Act", "CA", "act", ("Income War Tax Act",)),
    "old/excess-profits-tax-act": ("Excess Profits Tax Act", "CA", "act", ("Excess Profits Tax Act", "Excess Profits Tax Act, 1940")),
    "old/railway-act": ("Railway Act", "CA", "act", ("Railway Act", "Dominion Railway Act")),
    "old/government-railways-act": ("Government Railways Act", "CA", "act", ("Government Railways Act",)),
    "old/dominion-lands-act": ("Dominion Lands Act", "CA", "act", ("Dominion Lands Act",)),
    "old/dominion-elections-act": ("Dominion Elections Act", "CA", "act", ("Dominion Elections Act",)),
    "old/dominion-controverted-elections-act": ("Dominion Controverted Elections Act", "CA", "act", ("Dominion Controverted Elections Act", "Controverted Elections Act")),
    "old/national-transportation-act": ("National Transportation Act", "CA", "act", ("National Transportation Act", "National Transportation Act, 1987")),
    "old/penitentiary-act": ("Penitentiary Act", "CA", "act", ("Penitentiary Act",)),
    "old/penitentiary-service-regulations": ("Penitentiary Service Regulations", "CA", "reg", ("Penitentiary Service Regulations",)),
    "old/parole-act": ("Parole Act", "CA", "act", ("Parole Act",)),
    "old/insolvent-act": ("Insolvent Act (1864 to 1880)", "CA", "act", ("Insolvent Act", "Insolvent Acts", "Insolvent Act of 1864", "Insolvent Act of 1865", "Insolvent Act of 1869", "Insolvent Act of 1875")),
    "old/transport-act": ("Transport Act, 1938", "CA", "act", ("Transport Act", "Transport Act, 1938")),
    "old/air-regulations": ("Air Regulations", "CA", "reg", ("Air Regulations",)),
    # ---- constitutional Acts iLit does not hold (not repealed)
    "unknown/manitoba-act-1870": ("Manitoba Act, 1870", "CA", "act", ("Manitoba Act, 1870", "Manitoba Act 1870")),
    "unknown/alberta-act-1905": ("Alberta Act, 1905", "CA", "act", ("Alberta Act, 1905",)),
    "unknown/saskatchewan-act-1905": ("Saskatchewan Act, 1905", "CA", "act", ("Saskatchewan Act, 1905",)),
    "unknown/quebec-act-1774": ("Quebec Act, 1774", "UK", "act", ("Quebec Act, 1774", "Quebec Act of 1774")),
    "unknown/constitutional-act-1791": ("Constitutional Act, 1791", "UK", "act", ("Constitutional Act, 1791", "Constitutional Act of 1791")),
    # ---- treaties and other international instruments
    "int/refugee-convention": ("Convention Relating to the Status of Refugees", "INT", "treaty", (
        "Convention Relating to the Status of Refugees", "United Nations Convention Relating to the Status of Refugees", "Convention Relating to the Status of the Refugees", "United Nations Convention Relating to the Status of the Refugees", "United Nations Convention Relating to the Status of Refugee", "UN Convention Relating to the Status of Refugees", "United Nations Convention on the Status of Refugees",
        "Convention on the Status of Refugees", "Refugee Convention", "1951 Refugee Convention", "Geneva Convention Relating to the Status of Refugees", "Geneva Convention", "1951 Convention Relating to the Status of Refugees", "1951 Convention",
        "United Nations Convention on Refugees", "UN Refugee Convention", "Refugees Convention", "Convention relative au statut des réfugiés", "1951 Geneva Convention", "Convention des Nations Unies relative au statut des réfugiés")),
    "int/refugee-protocol": ("Protocol Relating to the Status of Refugees", "INT", "treaty", ("Protocol Relating to the Status of Refugees", "1967 Protocol")),
    "int/cat": ("Convention Against Torture", "INT", "treaty", (
        "Convention Against Torture and Other Cruel, Inhuman or Degrading Treatment or Punishment", "Convention Against Torture", "United Nations Convention Against Torture", "UN Convention Against Torture",
        "Convention contre la torture", "Convention against Torture and Other Cruel, Inhuman and Degrading Treatment or Punishment")),
    "int/iccpr": ("International Covenant on Civil and Political Rights", "INT", "treaty", ("International Covenant on Civil and Political Rights", "Covenant on Civil and Political Rights", "Pacte international relatif aux droits civils et politiques")),
    "int/icescr": ("International Covenant on Economic, Social and Cultural Rights", "INT", "treaty", ("International Covenant on Economic, Social and Cultural Rights",)),
    "int/crc": ("Convention on the Rights of the Child", "INT", "treaty", ("Convention on the Rights of the Child", "United Nations Convention on the Rights of the Child", "UN Convention on the Rights of the Child", "Convention relative aux droits de l'enfant")),
    "int/hague-child-abduction": ("Hague Convention on the Civil Aspects of International Child Abduction", "INT", "treaty", ("Hague Convention on the Civil Aspects of International Child Abduction", "Convention on the Civil Aspects of International Child Abduction", "Hague Convention")),
    "int/hague-adoption": ("Convention on Protection of Children and Co-operation in Respect of Intercountry Adoption", "INT", "treaty", (
        "Convention on Protection of Children and Co-operation in Respect of Intercountry Adoption", "Convention on Protection of Children and Cooperation in Respect of Intercountry Adoption",
        "Convention on the Protection of Children and Co-operation in Respect of Intercountry Adoption", "Hague Adoption Convention", "Hague Intercountry Adoption Convention", "Convention on Intercountry Adoption")),
    "int/hague-service": ("Hague Service Convention", "INT", "treaty", ("Hague Service Convention", "Convention on the Service Abroad of Judicial and Extrajudicial Documents in Civil or Commercial Matters")),
    "int/udhr": ("Universal Declaration of Human Rights", "INT", "treaty", ("Universal Declaration of Human Rights", "Déclaration universelle des droits de l'homme")),
    "int/echr": ("European Convention on Human Rights", "INT", "treaty", ("European Convention on Human Rights", "European Convention for the Protection of Human Rights and Fundamental Freedoms", "Convention for the Protection of Human Rights and Fundamental Freedoms")),
    "int/vclt": ("Vienna Convention on the Law of Treaties", "INT", "treaty", ("Vienna Convention on the Law of Treaties",)),
    "int/vienna-consular": ("Vienna Convention on Consular Relations", "INT", "treaty", ("Vienna Convention on Consular Relations",)),
    "int/vienna-diplomatic": ("Vienna Convention on Diplomatic Relations", "INT", "treaty", ("Vienna Convention on Diplomatic Relations",)),
    "int/rome-statute": ("Rome Statute of the International Criminal Court", "INT", "treaty", ("Rome Statute of the International Criminal Court", "Rome Statute", "Statute of the International Criminal Court", "ICC Statute")),
    "int/geneva-conventions": ("Geneva Conventions", "INT", "treaty", ("Geneva Conventions", "Geneva Conventions of 1949", "Fourth Geneva Convention", "First Geneva Convention", "Second Geneva Convention", "Third Geneva Convention")),
    "int/paris-convention": ("Paris Convention for the Protection of Industrial Property", "INT", "treaty", ("Paris Convention for the Protection of Industrial Property", "Paris Convention")),
    "int/berne-convention": ("Berne Convention", "INT", "treaty", ("Berne Convention for the Protection of Literary and Artistic Works", "Berne Convention")),
    "int/pct": ("Patent Cooperation Treaty", "INT", "treaty", ("Patent Cooperation Treaty", "Patent Co-operation Treaty")),
    "int/trips": ("Agreement on Trade-Related Aspects of Intellectual Property Rights", "INT", "treaty", ("Agreement on Trade-Related Aspects of Intellectual Property Rights", "TRIPS Agreement", "TRIPS")),
    "int/nafta": ("North American Free Trade Agreement", "INT", "treaty", ("North American Free Trade Agreement", "NAFTA")),
    "int/gatt": ("General Agreement on Tariffs and Trade", "INT", "treaty", ("General Agreement on Tariffs and Trade", "GATT 1994", "GATT")),
    "int/wto": ("WTO Agreement", "INT", "treaty", ("WTO Agreement",)),
    "int/wto-scm": ("Agreement on Subsidies and Countervailing Measures", "INT", "treaty", ("Agreement on Subsidies and Countervailing Measures",)),
    "int/wto-trims": ("Agreement on Trade-Related Investment Measures", "INT", "treaty", ("Agreement on Trade-Related Investment Measures",)),
    "int/wto-agp": ("Agreement on Government Procurement", "INT", "treaty", ("Agreement on Government Procurement",)),
    "int/ait": ("Agreement on Internal Trade", "CA", "agreement", ("Agreement on Internal Trade",)),
    "int/cfta": ("Canadian Free Trade Agreement", "CA", "agreement", ("Canadian Free Trade Agreement",)),
    "int/unclos": ("United Nations Convention on the Law of the Sea", "INT", "treaty", ("United Nations Convention on the Law of the Sea",)),
    "int/undrip": ("United Nations Declaration on the Rights of Indigenous Peoples", "INT", "treaty", ("United Nations Declaration on the Rights of Indigenous Peoples", "UN Declaration on the Rights of Indigenous Peoples")),
    "int/hague-visby": ("Hague-Visby Rules", "INT", "treaty", ("Hague-Visby Rules", "Hague Visby Rules")),
    "int/hague-rules": ("Hague Rules", "INT", "treaty", ("Hague Rules",)),
    "int/hamburg-rules": ("Hamburg Rules", "INT", "treaty", ("Hamburg Rules",)),
    "int/harmonized-system-rules": ("General Rules for the Interpretation of the Harmonized System", "INT", "treaty", ("General Rules for the Interpretation of the Harmonized System",)),
    "int/colregs": ("Collision Regulations (International)", "INT", "treaty", ("International Regulations for Preventing Collisions at Sea",)),
    "int/warsaw-convention": ("Warsaw Convention", "INT", "treaty", ("Warsaw Convention", "Convention for the Unification of Certain Rules Relating to International Carriage by Air")),
    "int/montreal-convention": ("Montreal Convention", "INT", "treaty", ("Montreal Convention", "Convention for the Unification of Certain Rules for International Carriage by Air")),
    "int/safe-third-country": ("Safe Third Country Agreement", "INT", "treaty", ("Safe Third Country Agreement",)),
    "int/uncitral-model-law": ("UNCITRAL Model Law on International Commercial Arbitration", "INT", "treaty", ("UNCITRAL Model Law on International Commercial Arbitration", "UNCITRAL Model Law", "Model Law on International Commercial Arbitration")),
    "int/new-york-convention": ("New York Convention", "INT", "treaty", ("Convention on the Recognition and Enforcement of Foreign Arbitral Awards", "New York Convention")),
    "int/cedaw": ("Convention on the Elimination of All Forms of Discrimination Against Women", "INT", "treaty", ("Convention on the Elimination of All Forms of Discrimination Against Women",)),
    "int/oecd-model": ("OECD Model Tax Convention", "INT", "treaty", ("OECD Model Tax Convention", "OECD Model Convention", "Model Convention")),
    # ---- provincial codes and rules of court that the provincial lists do not hold under these names
    "prov/QC/ccq": ("Civil Code of Québec", "QC", "code", ("Civil Code of Québec", "Civil Code of Quebec", "Quebec Civil Code", "Code civil du Québec")),
    "prov/QC/cclc": ("Civil Code of Lower Canada", "QC", "code", ("Civil Code of Lower Canada", "Code civil du Bas-Canada", "Code civil du Bas Canada", "Civil Code", "Code civil")),
    "prov/QC/ccp": ("Code of Civil Procedure", "QC", "code", ("Code of Civil Procedure", "Code of Civil Procedure of Québec", "Quebec Code of Civil Procedure", "Code de procédure civile")),
    "prov/QC/charter": ("Charter of human rights and freedoms (Quebec)", "QC", "act", ("Charter of Human Rights and Freedoms", "Quebec Charter of Human Rights and Freedoms", "Quebec Charter", "Québec Charter", "Charte des droits et libertés de la personne", "Charte québécoise")),
    "prov/QC/charter-french-language": ("Charter of the French Language", "QC", "act", ("Charter of the French Language", "Charte de la langue française")),
    "prov/QC/municipal-code": ("Municipal Code of Québec", "QC", "code", ("Municipal Code", "Municipal Code of Québec", "Code municipal", "Code municipal du Québec")),
    "prov/ON/rules-of-civil-procedure": ("Rules of Civil Procedure (Ontario)", "ON", "reg", ("Rules of Civil Procedure", "Ontario Rules of Civil Procedure", "Ontario Rules of Court")),
    "prov/BC/supreme-court-rules": ("Supreme Court Civil Rules (British Columbia)", "BC", "reg", ("Supreme Court Civil Rules", "B.C. Rules of Court", "British Columbia Rules of Court", "British Columbia Supreme Court Rules")),
    "prov/AB/rules-of-court": ("Alberta Rules of Court", "AB", "reg", ("Alberta Rules of Court",)),
    "prov/MB/queens-bench-rules": ("Court of Queen's Bench Rules (Manitoba)", "MB", "reg", ("Court of Queen's Bench Rules", "Queen's Bench Rules")),
    # ---- other countries
    "foreign/us-constitution": ("United States Constitution", "US", "act", ("United States Constitution", "U.S. Constitution", "US Constitution", "American Constitution", "Constitution of the United States")),
    "foreign/us-code": ("United States Code", "US", "code", ("United States Code", "U.S. Code", "US Code", "U.S.C.")),
    "foreign/uk-theft-act": ("Theft Act (U.K.)", "UK", "act", ("Theft Act 1968", "Theft Act, 1968")),
    "foreign/fr-code-napoleon": ("Code Napoléon", "FR", "code", ("Code Napoléon", "Code Napoleon", "French Civil Code", "Civil Code of France", "French Code civil", "Code civil français")),
    "foreign/uk-statute-of-frauds": ("Statute of Frauds", "UK", "act", ("Statute of Frauds",)),
    "foreign/uk-statute-of-monopolies": ("Statute of Monopolies", "UK", "act", ("Statute of Monopolies",)),
    "foreign/uk-statute-of-westminster": ("Statute of Westminster, 1931", "UK", "act", ("Statute of Westminster", "Statute of Westminster, 1931")),
    "foreign/uk-statute-of-elizabeth": ("Statute of Elizabeth", "UK", "act", ("Statute of Elizabeth",)),
    "foreign/uk-merchant-shipping": ("Merchant Shipping Act", "UK", "act", ("Merchant Shipping Act", "Merchant Shipping Act, 1894", "Imperial Merchant Shipping Act")),
}
LAWS = {k: v for k, v in LAWS.items() if v[0]}

# Former regulations and the Act each was made under ("the Act" inside them is that Act).
MADE_UNDER = {
    "old/immigration-regulations-1978": "old/immigration-act", "old/unemployment-insurance-regulations": "old/unemployment-insurance-act", "old/federal-court-rules": "acts/F-7",
    "regulations/SOR-93-45": "old/immigration-act",
}

# Numbers of former regulations: the number settles it, whatever title is printed ("Federal Court Rules, C.R.C., c. 663" after 1998).
OLD_NUMBERS = {"C.R.C.,_c._663": "old/federal-court-rules", "SOR-78-172": "old/immigration-regulations-1978", "C.R.C.,_c._1576": "old/unemployment-insurance-regulations"}

# Short names that mean one law everywhere in these three courts' decisions (a decision's own definition always wins over this list).
SHORT: dict[str, str] = {
    "Cr. Code": "acts/C-46", "Crim. Code": "acts/C-46", "Cr. C. Code": "acts/C-46",
    "FC Rules": "regulations/SOR-98-106", "FC Act": "acts/F-7",
    "C.C.Q.": "prov/QC/ccq", "CCQ": "prov/QC/ccq", "C.c.Q.": "prov/QC/ccq", "CcQ": "prov/QC/ccq", "C.C.Q": "prov/QC/ccq", "C.C.L.C.": "prov/QC/cclc", "C.C.P.": "prov/QC/ccp", "C.p.c.": "prov/QC/ccp", "C.P.C.": "prov/QC/ccp", "C.C.": "prov/QC/cclc",
    "FCR": "regulations/SOR-98-106", "LAI": "acts/A-1", "LPRP": "acts/P-21", "LIR": "acts/I-3.3", "LTA": "acts/E-15", "LRTFP": "acts/P-33.3", "LEFP": "acts/P-33.01", "LSCMLC": "acts/C-44.6",
    "IRPA": "acts/I-2.5", "LIPR": "acts/I-2.5", "IRPR": "regulations/SOR-2002-227", "RIPR": "regulations/SOR-2002-227", "IRP Regulations": "regulations/SOR-2002-227", "IRPA Regulations": "regulations/SOR-2002-227",
    "IRP Act": "acts/I-2.5", "ITA": "acts/I-3.3", "ETA": "acts/E-15", "CHRA": "acts/H-6", "LCDP": "acts/H-6", "ATIA": "acts/A-1", "PIPEDA": "acts/P-8.6", "CCRA": "acts/C-44.6",
    "CDSA": "acts/C-38.8", "EI Act": "acts/E-5.6", "EI Regulations": "regulations/SOR-96-332", "UI Act": "old/unemployment-insurance-act", "PSLRA": "acts/P-33.3", "FPSLRA": "acts/P-33.3", "PSEA": "acts/P-33.01", "PSSRA": "acts/P-35", "FAA": "acts/F-11", "CEAA": "acts/C-15.2",
    "CEAA, 2012": "acts/C-15.21", "CEAA 2012": "acts/C-15.21", "CEPA": "acts/C-15.31", "CTA": "acts/C-10.4", "SIMA": "acts/S-15", "CBCA": "acts/C-44", "YCJA": "acts/Y-1.5",
    "YOA": "acts/Y-1", "SARA": "acts/S-15.3", "BIA": "acts/B-3", "CCAA": "acts/C-36", "PCMLTFA": "acts/P-24.501", "UIA": "old/unemployment-insurance-act", "NEB Act": "acts/N-7",
    "OLA": "acts/O-3.01", "SCISA": "acts/S-6.9", "CSIS Act": "acts/C-23", "RCMP Act": "acts/R-10", "NDA": "acts/N-5", "DESDA": "acts/H-5.7", "Cr. C.": "acts/C-46", "Cr.C.": "acts/C-46", "C.cr.": "acts/C-46",
    "ICCPR": "int/iccpr", "UDHR": "int/udhr", "UNCLOS": "int/unclos", "UNDRIP": "int/undrip", "ECHR": "int/echr", "FCCIRPR": "regulations/SOR-93-22", "FCIRPR": "regulations/SOR-93-22",
}
