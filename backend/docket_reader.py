"""Read Federal Court docket entries: what happened, who did it, when, what it answers and what was decided.

Pure functions, no database and no model calls. ``read_entry`` reads one entry in either of the Registry's wordings
(before and after 2025) and in both languages. ``backend/docket_story.py`` joins the entries of one file into its story.

A field is left out when the entry does not say. Nothing is guessed from the names of people.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

READER_VERSION = "docket_reader_1.0.0"
_I = re.IGNORECASE

# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

_MONTHS = {
    "jan": 1, "january": 1, "janvier": 1, "janv": 1, "feb": 2, "february": 2, "fev": 2, "fév": 2, "février": 2, "fevrier": 2, "févr": 2,
    "mar": 3, "march": 3, "mars": 3, "apr": 4, "april": 4, "avr": 4, "avril": 4, "may": 5, "mai": 5, "jun": 6, "june": 6, "juin": 6,
    "jul": 7, "july": 7, "juillet": 7, "juil": 7, "jui": 7, "aug": 8, "august": 8, "aou": 8, "aoû": 8, "août": 8, "aout": 8,
    "sep": 9, "sept": 9, "september": 9, "septembre": 9, "oct": 10, "october": 10, "octobre": 10, "nov": 11, "november": 11,
    "novembre": 11, "dec": 12, "déc": 12, "december": 12, "décembre": 12, "decembre": 12,
}
_MONTH_WORD = r"(?:" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?"
_YEAR = r"(?:(?:19|20)\d{2}|\d{2}(?!\d|:))"
DATE = (
    r"(?:(?:19|20)\d{2}-\d{2}-\d{2}"
    rf"|\d{{1,2}}(?:st|nd|rd|th|er)?[\s-]*(?:of\s+)?{_MONTH_WORD}[\s,/-]*{_YEAR}"
    rf"|{_MONTH_WORD}[\s-]*\d{{1,2}}(?:st|nd|rd|th)?[\s,/-]+{_YEAR})"
)
_DATE_PARTS = re.compile(
    r"(?P<iy>(?:19|20)\d{2})-(?P<im>\d{2})-(?P<id>\d{2})"
    rf"|(?P<d1>\d{{1,2}})(?:st|nd|rd|th|er)?[\s-]*(?:of\s+)?(?P<m1>{_MONTH_WORD})[\s,/-]*(?P<y1>{_YEAR})"
    rf"|(?P<m2>{_MONTH_WORD})[\s-]*(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?[\s,/-]+(?P<y2>{_YEAR})",
    _I,
)


def parse_date(value: str | None) -> str | None:
    """The first date in ``value`` as YYYY-MM-DD, or None. A date that does not exist (31 June) is None."""
    match = _DATE_PARTS.search(value or "")
    if not match:
        return None
    if match["iy"]:
        year, month, day = int(match["iy"]), int(match["im"]), int(match["id"])
    else:
        year = int(match["y1"] or match["y2"])
        month = _MONTHS[(match["m1"] or match["m2"]).rstrip(".").casefold()]
        day = int(match["d1"] or match["d2"])
        if year < 100:
            year += 1900 if year >= 70 else 2000
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _date_after(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?:{pattern})\s*,?\s*(?:on|le|on the|the|:)?\s*({DATE})", _I)


_FILED = _date_after(r"\bfiled|dépos[ée]+(?:\(e\))?(?:\s*\(s\))?|déposé\(es\)")
_RECEIVED = _date_after(r"\breceived|reçue?s?(?:\(e\))?(?:\s*\(s\))?")
_SERVED = _date_after(r"\bserved|proof of service (?:up)?on (?:the )?[^\d]{0,60}?|preuve de signification à (?:la |l')?[^\d]{0,60}?|signifi[ée]+(?:\(e\))?(?:\(s\))?")
_MADE = _date_after(r"\bdated|en date (?:du|de)|dat[ée]+(?:\(e\))?(?:\(s\))?|\bsworn|assermentée?|\bdelivered|prononcés?|rendue?s?(?:\(e\))?(?:\(s\))?(?:[^\d]{0,80}?)|rendered (?:by|at)[^\d]{0,120}?\bon")
_PLACED = _date_after(r"placed on file|placée?s?(?:\(e\))? au dossier")

# ---------------------------------------------------------------------------
# Who
# ---------------------------------------------------------------------------

_APPLICANT = r"applicants?|appl?ica?nts?|plaintiffs?|appellants?|parties? (?:requérantes?|demanderesses?)|requérant(?:e|s|es)?|demanderesses?|demandeurs?|\bA['’¿]s|the A\b"
_RESPONDENT = (
    r"respondents?|respodnents?|defendants?|parties? (?:intimées?|défenderesses?)|intimé(?:e|s|es)?|défenderesses?|défendeurs?|\bR['’¿]s|the R\b"
    r"|dep(?:artmen)?t\.? of justice|ministère de la justice|\bDOJ\b|\bMCI\b|\bMPSEP\b|ministers?\b|ministres?\b|attorney general|procureur général"
)
_TRIBUNAL = (
    r"\bIRB\b|\bI\.?R\.?B\b\.?|\bC\.?I\.?S\.?R\b\.?|\bRPD\b|\bRAD\b|\bIAD\b|\bSPR\b|\bSAR\b|\bCRDD\b|immigration and refugee board|commission de l['’]immigration|tribunal"
    r"|embass(?:y|ies)|ambassade|consulate?|consulat|high comm?issions?|haut[- ]commissariat|visa (?:office|section)|\bCIC\b|\bIRCC\b|\bCBSA\b|\bASFC\b|\bCPC\b|\bGTEC\b|case processing"
    r"|litigation management|citizenship and immigration|citoyenneté et immigration|canada border|commissaire|\bPRRA\b|\bERAR\b"
)
_REGISTRY = r"registry|greffe|\bSRO\b|registry officer|agent du greffe"
_PARTY = re.compile(rf"(?P<applicant>{_APPLICANT})|(?P<respondent>{_RESPONDENT})|(?P<registry>{_REGISTRY})|(?P<tribunal>{_TRIBUNAL})|(?P<all>\b(?:all |both )?(?:the )?parties\b|toutes les parties|les parties)", _I)
_LETTER_TO = re.compile(r"^\W*(?:letters?|lettres?)\s+(?:to|à|au|aux)\b(?![^\n]{0,30}\b(?:court|cour|registry|greffe)\b)|sent to (?:the )?(?:applicant|respondent|parties|tribunal|counsel)\W*$|envoyée? (?:à|au|aux) [^\n]{0,40}$", _I)
_ON_BEHALF = re.compile(r"(?:on behalf of|de la part d(?:e|u|es)|au nom d(?:e|u|es)|for the|pour (?:la|le|les))\s*:?\s*(?:the |la |le |les |l['’])?(.{0,60})", _I)
_LETTER_FROM = re.compile(r"^\W*(?:covering |urgent |joint |fax(?:ed)? )*(?:letter|lettre|e-?mail|courriel|fax|correspondence|correspondance|lettre couverture|lettre réponse)\b[^.]{0,30}?\b(?:from|of|by|sent by|on behalf of|de la part de|de|du|d['’])\s*:?\s*(.{0,140}?)(?=\bdated\b|\ben date\b|\breceived\b|\breçue?\b|\bto (?:the )?(?:court|federal|registry)|\badvis|\bindicat|\brequest|\bre:|\bfurther to\b|\bin (?:response|reply)\b|\bregarding\b|\bconcern|\bsuite à\b|$)", _I)


def _side(text: str | None) -> str | None:
    """applicant, respondent, tribunal, registry or all: the first one named in ``text``."""
    match = _PARTY.search(text or "")
    return match.lastgroup if match else None


# ---------------------------------------------------------------------------
# What kind of entry
# ---------------------------------------------------------------------------

_LEAVE_APPLICATION = r"(?:application|demande|notice of application)s?[^\n]{0,30}?(?:leave|autorisation|autoriation)[^\n]{0,30}?(?:judicial|judiciai?re)|ALJR"
_ORDINAL = r"(?:first|second|third|fourth|fifth|1st|2nd|3rd|premi[eè]re|deuxi[eè]me|seconde|troisi[eè]me|quatri[eè]me|1[eè]re|2i?[eè]me)"

# Order matters: the first pattern that matches the start of the entry decides. (kind, group, pattern)
_KINDS: tuple[tuple[str, str, str], ...] = (
    # The Court
    ("hearing", "court", r"[^\n]{0,60}?" + DATE + r"\s+(?:before|devant|en présence d)\b|[^\n]{0,400}?(?:result of hearing|résultat de l['’]audition)\s*:"),
    ("correction", "court", r"(?:corrections?|modifications?)\s+(?:to|à|au|aux|of|de)[^\n]{0,60}?(?:page|reasons|judgment|order|motifs|jugement|ordonnance)|(?:corrected|modified|replacement) pages?|erratum|corrigendum|addendum"),
    ("translation", "registry", r"(?:certified |unofficial |official |uncertified )*(?:french|english)(?: language)? (?:version|translation)|(?:certified |official )*translation|traduction|version (?:française|anglaise)|certificate of translation|copy of (?:certified )?(?:french|english) translation"),
    ("order_time_place", "court", r"(?:order|ordonnance)\s*\((?:time and place|temps et lieu)\)|(?:order|ordonnance)[^\n]{0,200}?(?:rescheduling|fixant à nouveau)"),
    ("judgment", "court", r"(?:reasons?|motifs)[ -]*(?:for|de|du|d['’])?\s*(?:judgment|judgement|jugement)|(?:judgment|judgement|jugement)\b|motifs jugement|public (?:reasons|judgment)|amended (?:reasons for )?judgment|corrected (?:reasons|judgment)"),
    ("reasons", "court", r"(?:supplementary |amended |public |confidential |corrected )*reasons?\b(?! (?:not )?(?:sent|received))|motifs (?:de|des) l['’]?ordonnance|motifs\b(?! (?:non )?(?:re[çc]us|envoy))"),
    ("order", "court", r"certificate of (?:the )?(?:order|judg(?:e)?ment) rendered by[^\n]{0,400}?\bresult|endorsement and order"),
    ("directions", "court", r"(?:oral |written |verbal |amended |further |oral and written )*directions?\b|directives?|instructions? (?:de|of|from) (?:la|the) cour|direction (?:du|de la) (?:juge|cour)|endorsement"),
    ("judgment", "court", r"consent judg(?:e)?ment"),
    ("order", "court", r"d[ée]cision (?:rendue?|rendered|dated)(?:\(e\))?[^\n]{0,60}?(?:\bjuge\b|justice|prothonotary|protonotaire)"),
    ("order", "court", r"(?:final |amended |interim |consent |interlocutory |corrected |anonymity |confidentiality |stay |scheduling |production |show cause )*(?:order|ordonnance)\b(?! notice)|(?:the )?(?:court|cour) (?:orders|ordonne)|decision (?:rendered|dated)|décision (?:rendue|en date)"),
    ("receipt", "registry", r"communication result report|fac?si?mi?le transmission|fax transmission|(?:delivery notification|notification de (?:livraison|remise))"),
    # The Registry's fixed titles since 2025
    ("reasons_request", "registry", r"(?:first |second |third )?rule \d+ request to the tribunal"),
    ("reasons_sent", "tribunal", r"rule \d+ response sent by"),
    ("tribunal_record", "tribunal", r"original material ?/ ?certified copy received|certified cop(?:y|ies) of the original material"),
    ("proof_of_service", "registry", r"rule 133 service"),
    ("proof_of_service", "party", r"copy of rule \d+ service"),
    ("order", "court", r"decision placed on file|décision placée?(?:\(e\))?(?:\(s\))? au dossier"),
    ("hearing", "court", r"this matter (?:comes|came) on for hearing"),
    ("proof_of_service", "registry", r"certified cop(?:y|ies) of doc[^\n]{0,60}?sent[^\n]{0,60}?r(?:ule|\.)? ?133"),
    ("reasons_request", "registry", r"(?:first |second )?letter pursuant to rule 9 sent"),
    ("question_proposed", "party", r"notice of (?:a )?question of general importance|(?:applicants?['’]?s?['’]? |respondent['’]?s? )?(?:proposed )?(?:certified questions?|questions? (?:proposed[^\n]{0,40}? )?for certification)"),
    ("other", "registry", r"invoice\b|facture\b|writ of|bref de"),
    ("motion", "party", r"application on behalf of[^\n]{0,160}?(?:rule|r\.) ?(?:324|369)"),
    ("application_record", "party", r"dossier[ ,]*(?:\(mémoire\)|(?:de la part|comprenant)[^\n]{0,80}?(?:requérante|demanderesse)|au nom de\s*:?\s*(?:la partie |le |la )?(?:demande|requérant))|(?:applicant['’]s )?file (?:on behalf of|number of copies)"),
    ("authorities", "party", r"case ?book|loose authorit"),
    ("consent", "party", r"(?:applicant|respondent|A|R)['’]s consent"),
    ("memorandum", "party", r"written memorandum"),
    ("letter", "party", r"transfer of documents letter"),
    # Starting the file
    ("application", "party", r"(?:amended |proposed |copy of the original )*(?:" + _LEAVE_APPLICATION + r")(?!\s*[-–]\s*(?:final|disposition))(?=[^\n]{0,400}?(?:filed|déposée?|against|contre|tariff|tarif|received|reçue))|notice of application|avis de demande|originating (?:notice|application|motion)|(?:amended )?(?:statement of claim|déclaration)\b|application (?:for|to) (?:judicial review|leave)|demande de contrôle judiciaire"),
    # Motions
    ("motion", "party", r"(?:amended |oral |joint |informal |fresh |urgent |cross[- ]?|ex parte )*(?:notice of |notices of )?(?:cross[- ]?)?motions?\b(?! (?:record|doc))|(?:letter|lettre)\s*[-–]\s*(?:informal motion|requête informelle)|avis de (?:contre-)?requête|requête (?:informelle|orale|par|verbale|en|de|pour)|informal (?:request|motion)|demande informelle|request for (?:an )?(?:extension|informal)"),
    ("motion_record_response", "party", r"(?:amended |responding |supplementary )*(?:motion )?record in response|responding motion record|(?:respondent|applicant)['’]?s? (?:responding |reply )?motion record|dossier \(requête\) en réponse|dossier de réponse|dossier de requête en réponse|dossier de (?:la partie )?(?:défenderesse|intimée?) (?:en réponse )?(?:à|sur) (?:la |une )?requête"),
    ("motion_record", "party", r"(?:amended |supplementary |supplemental |reply |joint )*motion record|dossier \(?(?:de (?:la )?)?requête\)?|dossier de la requête"),
    # Leave stage
    ("application_record", "party", r"(?:amended |supplementary |supplemental |further |corrected |revised |joint |public |confidential )*(?:applicants?['’]?s?['’]?|application)\s*(?:supplementary |further |amended )*(?:application )?records?\b|(?:amended |supplementary )*record (?:number|on behalf|of the applicant)|dossier (?:nombre|\(demande\)|de la (?:partie )?(?:demande|requérante|demanderesse)|de la part|du demandeur|du requérant|supplémentaire|de demande|modifié|des demandeurs|d['’]application|conjoint)"),
    ("respondent_record", "party", r"(?:amended |supplementary |further )*respondent['’]?s?['’]? (?:further |supplementary |application )*record|dossier (?:du défendeur|de la partie (?:défenderesse|intimée)|de l['’]intimée?|de réponse)"),
    ("appearance", "party", r"(?:amended )?notices? of (?:appearance|intention to respond|intent to respond)|avis (?:de comparution|d['’]intention de répondre)|avis de comparition"),
    ("further_memorandum", "party", r"(?:applicants?['’]?s?['’]? |respondent['’]?s? )?(?:further|supplementary|supplemental|additional|post[- ]hearing) (?:written )?(?:memorandum|memoranda|memo|argument|submissions?|representations|mémoire)|mémoire (?:supplémentaire|additionnel|complémentaire|ampliatif)|document supplémentaire|(?:représentations|observations|prétentions) (?:écrites )?(?:supplémentaires|additionnelles)"),
    ("reply", "party", r"(?:applicants?['’]?s?['’]? |respondent['’]?s? |amended )*(?:reply|replique|réplique)\b|mémoire (?:en|de) réplique|réponse\b|memorandum[^\n]{0,30}? in reply|(?:memorandum of argument|written representations) in reply|response\b"),
    ("memorandum", "party", r"(?:amended |joint |respondent['’]?s? |applicants?['’]?s?['’]? |intervener['’]?s? |corrected )*(?:memorandum|memoranda|memo)s?\b(?! (?:to file|to the file|for file|to court))|mémoires?\b|exposé des arguments|exposé au nom de"),
    # Evidence, service and other papers
    ("proof_of_service", "party", r"(?:solicitor['’]?s? |sheriff['’]?s? |bailiff['’]?s? )?(?:certificates?|affidavits?|proofs?|confirmations?|acknowledge?ments?|admission|acceptance|declaration) of (?:the )?(?:electronic )?service|solicitor['’]?s? certificate|affidavits?[^\n]{0,260}?(?:confirming|attestant) (?:the |la |de la )?(?:service|signification)|attestation (?:de signification|de l['’]avocat)|certificat de (?:signification|l['’]avocat)|(?:service )?cop(?:y|ies|ie)\s*(?:conforme\s*)?(?:of |du |de |d['’])?\s*(?:the )?(?:doc|id\b|#|n[o°]|\d)[^\n]{0,120}?(?:proof|preuve|service|signifi|served|sent|rule 133|r\.? ?133)|serv(?:ed|ice)\b[^\n]{0,40}?(?:pursuant|rule|r\.? ?133|initiated|effected)|pursuant to the practice direction|preuves? de signification|service cop(?:y|ies)|accept(?:ance|ation) (?:of|de) (?:service|signification)|affidavits? de signification|copie d['’]un document avec preuve|copie de signification|(?:cop(?:y|ies) of|copie d(?:e|u))[^\n]{0,160}?(?:with proof of service|avec preuve de signification)|procès-verbal de signification|accusé de signification|service of|registered mail|courier receipt|bordereau"),
    ("affidavit", "party", r"(?:further |supplementary |supplemental |additional |amended |second |third |joint |unsworn |sworn |translator['’]?s? )*(?:affidavits?|statutory declaration|déclaration solennelle)\b|exhibits?|pièces?\b|expert report"),
    ("transcript", "tribunal", r"(?:certified |true )*cop(?:y|ies) of (?:the )?(?:\w+ )?transcripts?\b[^\n]{0,80}?\bsent by"),
    ("transcript", "party", r"transcripts?|transcription|notes sténographiques"),
    ("written_representations", "party", r"written joint submissions?|joint written submissions?|(?:amended |further |joint |respondent['’]?s? |applicants?['’]?s?['’]? )*(?:written (?:representations?|submissions?|arguments?)|submissions?|representations?)\b|(?:représentations|prétentions|observations|soumissions) (?:écrites|sur|de|du|concernant|\()|argumentation|factum|exposé (?:des faits|du droit)|plaidoirie"),
    ("consent", "party", r"(?:notice of |written |joint |amended )*consents?\b|consentement|avis de consentement"),
    ("authorities", "party", r"(?:joint |applicants?['’]?s?['’]? |respondent['’]?s? |supplementary |supplemental |amended |common |condensed )*(?:books? of authorit(?:y|ies)|brief of authorities|authorit(?:y|ies)|compendium|list of authorities|casebook|case law|jurisprudence|condensed book)|cahiers? (?:conjoint )?(?:d['’]autorités|de jurisprudence|de lois|de doctrine|des autorités)|recueil|autorités"),
    ("sealed_envelope", "party", r"(?:sealed )?envelope|enveloppe"),
    ("discontinuance", "party", r"(?:amended )?(?:notices? of )?(?:partial )?discontinuance|avis de d[ée]sistement|d[ée]sistement"),
    ("withdrawal", "party", r"notice of (?:withdrawal|abandonment)|withdrawal of|avis de retrait|retrait"),
    ("no_settlement", "party", r"notices? of non[- ]?settlement|non[- ]?settlement|avis de (?:non[- ]règlement|absence de règlement)"),
    ("settlement", "party", r"(?:notice of |offer of |minutes of )?settlement|avis de règlement|règlement (?:hors|à l)|r[èe]glement\b"),
    ("change_of_counsel", "party", r"notices? of (?:change|appointment|removal|withdrawal|intention to act|ceasing|cessation)[^\n]{0,20}?(?:solicitors?|counsel|representative|to act|in person)|avis (?:de (?:changement|constitution|nomination|révocation|cessation)|d['’]intention)[^\n]{0,30}?(?:procureur|avocat|représentant|agir)|notice of (?:acting|intention to act) in person|notice of solicitor"),
    ("change_of_address", "party", r"notices? of (?:a )?(?:change|new)[^\n]{0,20}?(?:address|contact|firm|name)|change of address|(?:avis de )?changement d['’](?:adresse|étude)|avis de nouvelle adresse"),
    ("hearing_request", "party", r"requisition for (?:a )?hearing|demande d['’]audi(?:tion|ence)|request for (?:a )?(?:hearing|special sitting|urgent)|requête pour audition|certificate of readiness|joint letter"),
    ("draft_order", "party", r"(?:amended |copy of |consent )*(?:draft|proposed)\s+(?:amended |consent |judgment|order|direction)[^\n]*|projets? d(?:e|['’])\s*(?:ordonnance|jugement)|projet de décision"),
    ("notice_constitutional", "party", r"notice of (?:a )?constitutional question|avis (?:de |d['’]une )?question constitutionnelle"),
    ("notice_of_appeal", "party", r"notices? of (?:cross[- ])?appeal|avis d['’]appel|certified copy of (?:the )?notice of appeal|copy of (?:the )?notice of appeal"),
    ("anonymity_request", "party", r"anonymity (?:order )?(?:notice|request|motion)|(?:avis|demande|requête)[^\n]{0,30}?(?:anonymat|anonym)|request for (?:an )?anonymity|notice of request for (?:an )?anonymity"),
    ("costs", "party", r"bills? of costs|mémoires? de (?:frais|dépens)|certificate of (?:assessment|taxation)|assessment of costs|costs submissions|taxation|certificat de taxation|certificate of costs"),
    ("fee", "registry", r"(?:tariff|tarif|filing) fee|fee\b|payment|receipt no|paiement|droit de greffe"),
    # The decision maker
    ("reasons_request", "registry", r"(?:" + _ORDINAL + r" )?(?:letter|lettre)[^\n]{0,20}?(?:requesting|demandant)[^\n]{0,30}? pursuant to rule|(?:" + _ORDINAL + r"\s+)?(?:rule 9 |r\.? ?9 )?request(?:s)? (?:to|for|sent)[^\n]{0,200}?(?:rule|r\.?) ?#? ?9|" + _ORDINAL + r" (?:rule|r\.?) ?#? ?9|" + _ORDINAL + r" (?:request|demande)|rule 9 (?:request|letter)|(?:demande|request)[^\n]{0,60}?(?:règle|rule) ?9\b|request (?:to|for)[^\n]{0,60}?(?:reasons|tribunal|decision)|lettre (?:règle|r\.) 9"),
    ("no_reasons", "tribunal", r"(?:letter|lettre|notice|e-?mail)?[^\n]{0,60}?(?:(?:advising|stating|indicating|informing|confirming|that|of|disant|indiquant)[^\n]{0,60}?)?(?:no (?:written )?(?:reasons|decision)[^\n]{0,60}?(?:exist|made|given|provided|available|rendered|yet|sent|on application)|aucune? (?:motif|décision))"),
    ("tribunal_record", "tribunal", r"(?:supplementary |amended |electronic |corrected |further )*(?:certified |electronic )*(?:true )?(?:cop(?:y|ies) of (?:the )?)?(?:certified |complete |supplementary |amended |electronic |prepared |original )*(?:\([^)]*\) ?)?(?:of the )?(?:tribunal['’]?s? )?(?:records?|CTR)\b|certified cop(?:y|ies)\s*\([^)]*\)[^\n]{0,20}?record|(?:copie certifiée |copies certifiées )?(?:conforme )?(?:du|de la|le) (?:dossier|transcription)|copie certifiée du dossier|dossier (?:certifié|du tribunal)|tribunal['’]?s? records?|transcript (?:of|from) (?:the )?(?:tribunal|irb|hearing)|certified (?:tribunal|copy of (?:the )?tribunal)"),
    ("reasons_sent", "tribunal", r"(?:rule|règle|r\.?) ?#? ?(?:317|318|1613|17)[^\n]{0,20}? (?:material|documents?|response|record)|certified cop(?:y|ies) (?:of )?(?:certain |the original |original )?(?:documents|material)|matériel|(?:amended |supplementary )*(?:certified )?(?:true )?(?:cop(?:y|ies) of )?(?:the )?(?:certified |written )*(?:notice of )?(?:decisions?|reasons|notes)[^\n]{0,60}?(?:sent|received|by)|(?:rule|règle|r\.?) ?#? ?9 (?:response|material|decision|reasons|documents|réponse|letter from)|copies? (?:certifiées? )?(?:conforme )?(?:de la|des|du) (?:décision|motifs|raisons)|réponse (?:du tribunal|à la règle)|response (?:to|under) rule 9|tribunal['’]?s? (?:response|decision|reasons)|written reasons|motifs (?:écrits )?(?:re[çc]us|envoy)|notes (?:de l['’]agent|of officer)|(?:letter|lettre)(?![^\n]{0,60}?(?:applicant|requérant|demande[ur]))[^\n]{0,80}?(?:pursuant to|under|selon la|conformément à la) (?:rule|règle) ?9"),
    # The Registry
    ("to_judge", "registry", r"communications? (?:to|from|du|with|de)|green memo|(?:file |sent |referred )+(?:sent |to )+(?:the )?(?:court|judge|chambers)|bring forward|note (?:to|for) (?:the )?(?:court|judge)|memorandum to (?:the )?(?:court|judge)|note à la cour"),
    ("memo_to_file", "registry", r"(?:confidential )?(?:memorand(?:um|a)|memo|note|notes?) (?:to|for|au|to the|de) (?:the )?(?:file|dossier|service)|notes? (?:à|to) (?-i:[A-Z])|note au dossier|mémo(?:randum)? au dossier|note de service|telephone|appel téléphonique|phone call|voice ?mail"),
    ("hearing_schedule", "registry", r"(?:correction|modification) (?:to|à|au|de)[^\n]{0,40}?(?:sitting|séance|hearing)|adjournment (?:telephone|letter|call|request)|(?:hearing|audition)[^\n]{0,40}?(?:added|removed|ajoutée?|retirée?|rescheduled|adjourned|reportée?|scheduled|cancelled)|notice of (?:the )?hearing|avis d['’]audi(?:tion|ence)|(?:motion|requête) (?:doc|n)[^\n]{0,60}?(?:added|removed|ajoutée|retirée)|(?:abstract|minutes) of hearing|procès-verbal d['’]audi|(?:conference|video) call|téléconférence|zoom"),
    ("receipt", "registry", r"confirmations?\b[^\n]{0,40}?(?:received|e-?mail|fax|deliver|transmi)|(?:proof|preuve) (?:of|de) (?:receipt|réception|delivery|transmission)|successful[^\n]{0,30}?(?:transmission|delivery|fax|e-?mail)|broadcast report|transmission report|(?:cartes? |lettres? )?d?['’]?(?:acknowledge?ments?|accusés?|avis|a/?r\b)(?: (?:of|de|receipt) ?(?:receipt|réception)?)|confirmations? of (?:receipt|delivery|transmission)|(?:fax|e-?mail|facsimile|transmission|télécopie)[^\n]{0,30}?(?:confirmation|report|receipt|transmission|cover)|confirmation (?:de|d['’])|delivery (?:receipt|confirmation|notice)|notice of electronic filing|a/r\b"),
    ("returned_mail", "registry", r"(?:returned|undelivered|undeliverable|unclaimed)[^\n]{0,40}?(?:mail|letter|envelope|copy)?|(?:registered )?(?:mail|envelope|letter)[^\n]{0,30}?returned|courrier (?:retourné|non réclamé)|enveloppe retournée"),
    ("certificate", "registry", r"certificates? of (?:the )?(?:reasons?|judgment|judgement|order)|certificat (?:du|de|d['’])|certified copy of (?:the )?(?:order|judgment)|copie certifiée (?:de l['’]ordonnance|du jugement)"),
    ("notice_status", "court", r"notice of status review|avis d['’]examen|status review|show cause|notice (?:to|from) (?:the )?(?:parties|court|registry|profession)|avis (?:aux|du) (?:parties|greffe|la cour)|practice direction"),
    # Letters
    ("covering_letter", "party", r"(?:covering|cover|transmittal) (?:letter|memo|page|e-?mail)s?|letters? (?:of transmittal|enclosing)|lettres? (?:couverture|d['’]accompagnement|de couverture|explicative)"),
    ("letter", "party", r"(?:further |second |urgent |joint |faxed |confidential |follow[- ]?up |supplementary |amended |reply )*(?:letters?|lettres?|correspondence|correspondance|e-?mails?|courriels?|fax(?:es)?\b|facsimile|télécopie|objections?|requests?|demandes?|opposition|communiqué|undertaking|note from|message)\b"),
    ("other", "registry", r"(?:other|autre|document|miscellaneous|divers|documents?|attachment|annexe|appendix|schedule)\b"),
)
_KIND_PATTERNS = tuple((kind, group, re.compile(r"^\W*(?:" + pattern + r")", _I)) for kind, group, pattern in _KINDS)

_CANCELLED = re.compile(r"^\W*(?:cancelled|annulée?|cancellé|removed|retirée?)\b(?=\W{2})|\*{3,}\s*(?:cancelled|annulée?|removed|retirée?)|^\W*recorded entry cancelled|^\W*inscription enregistrée annulée", _I)
_FINAL_PREFIX = re.compile(r"^\W*\((?:final decision|d[ée]cision finale)\)\s*", _I)
_NUMBER_PREFIX = re.compile(r"^\W*(?:\d|one|two|three|deux|trois)\s+(?=certified|copies|copy|cc\b|c\.c)", _I)
_AMENDED_PREFIX = re.compile(r"^\W*(?:(?:document amendé|amended document)\)?\s+(?=[a-zà-ÿ])|(?:redacted|public|confidential|secret|classified|unredacted) (?:version (?:of )?(?:the )?|(?=affidavit|memorandum|motion|written)))", _I)
_COPY_PREFIX = re.compile(r"^\W*(?:(?:\d+|one|two|three|deux|trois) )?(?:(?:service |certified |true |duplicate |electronic |unofficial )*cop(?:y|ies)\s*(?:of|\(cop(?:y|ies) of\))\s*(?:\(cop(?:y|ies) of\)\s*)?(?:the\s+|an?\s+)?|copies? (?:certifiées? )?(?:conformes? )?(?:de la|de l['’]|du|des|d['’]une?|de|d['’])\s*)+", _I)
_RELATED_ORIGINAL = re.compile(r"original(?:e)?s?\b[^\n]{0,60}?(?:on|dans|au|sur|in)\b[^\n]{0,30}?(?:court )?(?:file|dossier)|original on IMM", _I)
_COPIED_KINDS = {"order", "judgment", "reasons", "directions", "letter", "memo_to_file", "receipt", "notice_of_appeal", "order_time_place", "hearing", "covering_letter", "draft_order", "to_judge", "translation", "certificate", "notice_status", "affidavit", "motion", "consent", "correction", "discontinuance", "memorandum", "written_representations"}
# Papers of a group sit in the lead file; the others get "Copy of the Applicant's Record ... Original filed on Court File No. ...".
_COPIED_WHEN_RELATED = {"application_record", "respondent_record", "further_memorandum", "reply"}
_PROOF = re.compile(r"proof of service|preuve de signification", _I)
_FRENCH = re.compile(r"\b(?:de la|du|le|partie|déposée?|reçue?|concernant|avec|requête|demande|ordonnance|jugement|dossier|avis)\b", _I)
_ENGLISH = re.compile(r"\b(?:the|of|on|filed|received|with|order|respondent|applicant|dated)\b", _I)


_SENT = re.compile(rf"(?:\bsent\b|envoyée?(?:\(e\))?s?)(?:(?!pursuant|conform|received|reçue?)[^\n]){{0,160}}?\b(?:on|le)\s+({DATE})", _I)


def _kind(text: str) -> tuple[str, str, str | None]:
    """(kind, group, copy): copy says whether the entry is a copy placed on the file ("copy", "related_file")."""
    copy = None
    body = _NUMBER_PREFIX.sub("", _AMENDED_PREFIX.sub("", _FINAL_PREFIX.sub("", text)))
    prefix = _COPY_PREFIX.match(body)
    if prefix:
        rest = body[prefix.end():]
        related = bool(_RELATED_ORIGINAL.search(body))
        for kind, group, pattern in _KIND_PATTERNS:
            if (kind in _COPIED_KINDS or (related and kind in _COPIED_WHEN_RELATED)) and pattern.search(rest):
                if kind in {"application", "motion", "affidavit", "consent", "memorandum", "written_representations", "discontinuance"} and _PROOF.search(rest):
                    return "proof_of_service", "party", None
                return kind, group, "related_file" if related else "copy"
    for kind, group, pattern in _KIND_PATTERNS:
        if pattern.search(body):
            return kind, group, copy
    return "unread", "unknown", copy


# ---------------------------------------------------------------------------
# What the Court decided
# ---------------------------------------------------------------------------

_RESULT_WORDS: tuple[tuple[str, str], ...] = (
    ("reserved", r"reserved|délibéré|under advisement|to follow"),
    ("adjourned", r"adjourn|adjourd|ajourn|sine die|remise?\b|postponed|reportée?"),
    ("granted_in_part", r"in part\b|partially|en partie|partiellement"),
    ("moot", r"\bmoot\b|théorique|sans objet"),
    ("withdrawn", r"withdrawn|abandon|retirée?|désist"),
    ("removed_from_list", r"(?:removed|struck|taken|withdrawn) (?:from|off) (?:the )?(?:hearing )?(?:list|roll|docket)|radiée? du rôle|retirée? du rôle"),
    ("not_heard", r"not be heard|declin\w+ to hear|not heard|refus\w+ to hear|ne sera pas entendue"),
    ("dismissed", r"dismiss|refus|denie|deny|reject|rejet|struck|quash(?:ing)? the (?:application|appeal)|radiée?"),
    ("granted", r"grant|allow|accord|accueil|approv|order to go|set aside|remitted|referred back|quash|cass[ée]|annul|renvoy|\bstayed\b|agreed|permitted|extended|proroge"),
)
_RESULT_PATTERNS = tuple((name, re.compile(pattern, _I)) for name, pattern in _RESULT_WORDS)


def result_of(words: str) -> str | None:
    """The first result word decides ("granted ... no costs" is granted); None when there is none."""
    found = [(match.start(), order, name) for order, (name, pattern) in enumerate(_RESULT_PATTERNS) for match in [pattern.search(words)] if match]
    if not found:
        return None
    first = min(found)
    if first[2] in {"granted", "dismissed"} and any(name == "granted_in_part" and start - first[0] <= 25 for start, _, name in found):
        return "granted_in_part"
    return first[2]


_SUBJECTS: tuple[tuple[str, str], ...] = (
    ("extension_and_leave", r"extension of time and (?:the )?(?:application for )?leave|prorogation[^\n]{0,30}? et (?:la demande )?d['’]autorisation"),
    ("stay_of_release", r"stay\w*\b[^\n]{0,60}?(?:release|libération)|sursis[^\n]{0,40}?(?:mise en liberté|libération)"),
    ("stay_of_removal", r"\bstay(?:ing)?\b(?! of (?:the )?proceeding)|sursis|removal order|mesure de renvoi|deportation"),
    ("leave", r"(?:application|demande)s?[^\n]{0,20}?(?:for|d['’])\s*(?:leave|autorisation)|^\W*(?:leave|autorisation)\b|\bleave application"),
    ("extension_of_time", r"extension|extend|prorog|délai|time (?:to|for) (?:serv|fil|perfect)|additional time"),
    ("reconsideration", r"reconsider|(?:rule|règle|r\.?) ?39[79]|vary|set(?:ting)? aside the order|nouvel examen|modifier l['’]ordonnance"),
    ("adjournment", r"adjourn|ajourn|remise|reschedul|postpon"),
    ("confidentiality", r"confidential|anonym|seal|huis clos"),
    ("amendment", r"amend|style of cause|intitulé|modifi|add(?:ing)? (?:the )?(?:minister|applicant|respondent|party)"),
    ("discontinuance", r"\b(?:for|of|to) discontinu|désistement"),
    ("strike_or_dismiss", r"\bstrik|\bradi(?:er|ation)|to dismiss|\ben rejet|dismissing (?:the |this )?(?:applicants?['’]?s?['’]? )?(?:application|app\b|proceeding|action)|dismiss(?:al)? (?:the )?application"),
    ("abeyance", r"abeyance|en suspens|stay of (?:the )?proceeding|suspen"),
    ("consolidation", r"consolidat|\bjoind|\bjoin(?:t|ed|ing)? |réunion|heard together"),
    ("counsel", r"solicitor|counsel of record|avocat|procureur|cease to act|cesser d['’]occuper"),
    ("further_evidence", r"further (?:affidavit|evidence|memo)|additional (?:affidavit|evidence)|new evidence|supplementary (?:record|affidavit)|preuve"),
    ("record", r"tribunal record|certified record|production|rule 17|rule 14|transcript"),
    ("intervention", r"interven"),
    ("costs", r"\bcosts\b|dépens"),
    ("judicial_review", r"judicial review|contr[ôo]le judiciaire|\bJR\b|the application\b(?! for (?:permanent|humanitarian|a (?:visa|permit)|refugee|landing|protection))|la demande\b(?! (?:d['’]asile|de (?:résidence|statut|visa|parrainage|protection)|d['’]exemption|CH\b|ERAR\b))"),
)
_SUBJECT_PATTERNS = tuple((name, re.compile(pattern, _I)) for name, pattern in _SUBJECTS)
# "granting the application for judicial review ..." is a ruling on the application, whatever follows.
_STARTS_WITH_EXTENSION = re.compile(
    r"^\W*(?:in part )?(?:the |an? |la |l['’]|une )?(?:(?:motion|application|request|requ[êe]te|demande) (?:for |de |pour )?(?:an? |une )?)?(?:extension of (?:the )?time|prorogation)\b", _I)
_OF_ANOTHER_PAPER = re.compile(r"\b(?:to|of|in|from|for|file|serve|commence|bring|with)\s+(?:the|an?|this|his|her|their)\s*$", _I)
_MAIN_APPLICATION = re.compile(
    r"^\W*(?:the |this |an? |la |cette |l['’])?(?:(?:applicants?['’]?s?['’]? )?(?:application|demande)s?\s+(?:for |d['’]|de |en )(?:(?P<leave>leave|autorisation)(?! to (?:appeal|file|amend|intervene))|(?:judicial review|contr[ôo]le judiciaire))|judicial review\b|contr[ôo]le judiciaire\b)",
    _I,
)
_STARTS_WITH_MOTION = re.compile(r"^\W*(?:in part )?(?:the |this |la |cette |l['’]|an? )?(?:\S+ ){0,2}?(?:motion|requ[êe]te|informal request|letter request|demande (?:informelle|pour permission|de permission|de prorogation)|permission|leave to (?:file|amend|serve|intervene))", _I)
_CONSENT_JUDGMENT = re.compile(
    r"judg(?:e)?ment (?:up)?on consent|consent judg|consent to (?:the )?judg|jugement (?:sur|de|par|selon) consent|consentement à jugement|to allow the (?:JR|judicial review)|pour une? jugement\b|for judg(?:e)?ment\b|(?:allowing|granting|accordant) (?:the |this |la )?(?:application|judicial review|demande)"
    r"|(?:sending|referring|remitting|return\w*) (?:back )?(?:the )?(?:decision|matter|application|file)|for re-?determination|nouvelle (?:détermination|décision)|granting (?:the )?leave and (?:for )?(?:the )?judicial review|set(?:ting)? aside (?:the |of the )?decision",
    _I,
)
_MOTION_WORD = re.compile(r"\bmotion|requ[êe]te|informal|informel|letter|lettre|request\b", _I)
_ON_RESULT = re.compile(
    r"(?:with (?:regard|respect) to|regarding|concerning|concernant)\s*(?:\(le/la/l['’]\)\s*)?(?P<on>(?:(?!\bresult\b|\br[ée]sultat\b)[^\n]){0,400}?)[\s,;:.-]*\b(?:result|r[ée]sultat)\s*[:-]\s*(?P<result>[^\n]{0,400})",
    _I,
)
_BARE_RESULT = re.compile(r"\b(?:result|r[ée]sultat)\s*(?!of hearing|de l['’]audition)[:-]\s*(?P<result>[^\n]{0,400})", _I)
_CLAUSE_END = (
    r"(?=\s+(?:and\s+|et\s+)?(?:granting|dismissing|accordant|rejetant|fixing|fixant|specifying|spécifiant|decision (?:filed|endorsed)|décision|considered by|pris en)\b"
    r"|;|(?<!doc)(?<!no)(?<!n°)\.\s|$|\bfiled on\b)"
)
_VERB = re.compile(
    r"\b(?<!order )(?<!order for )(?:and |et )?(?P<verb>granting|dismissing|allowing|refusing|denying|adjourning|accordant|rejetant|accueillant|refusant|ajournant|striking|quashing|extending|prorogeant)\b"
    rf"(?P<on>[^\n]{{0,160}}?{_CLAUSE_END}|[^\n]{{0,160}})",
    _I,
)
# The words of a judgment that grants the review without saying so.
_SENT_BACK = re.compile(
    r"(?:setting aside|quashing) the (?:[^\n]{0,40}? )?decision|\b(?:decision|(?:exclusion|deportation|removal|departure) order)\b[^\n]{0,200}?(?:is|be|are) (?:hereby )?(?:set aside|quashed)"
    r"|(?:matter|application|claim)[^\n.]{0,40}?(?:is|be|are)? ?(?:hereby )?(?:referred|remitted|sent|returned) (?:back )?[^\n.]{0,60}?(?:re-?determin|re-?consider|re-?hear|different|another|new (?:officer|panel))"
    r"|(?:décision)[^\n]{0,200}?(?:est|soit) (?:annulée|cassée|infirmée)|affaire[^\n.]{0,20}?(?:est|soit) (?:renvoyée|retournée)",
    _I,
)
_PASSIVE = re.compile(
    r"\b(?P<on>(?:motion|application|request|stay|leave|judicial review|requ[êe]te|demande|appeal|extension|adjournment)\b[^\n.;]{0,90}?)(?:\s*:\s*|\s*\((?=\w+\))|\s+(?:is|are|was|(?<!can )(?<!may )(?<!should )(?<!to )be|shall be|est|sont|soit)\s+(?:hereby\s+|therefore\s+|declared\s+|par la présente\s+)?)"
    r"(?P<verb>granted|dismissed|allowed|refused|denied|adjourned|withdrawn|abandoned|accordée?s?|rejetée?s?|accueillie?s?|ajournée?s?|moot)\b",
    _I,
)
_VERBLESS = re.compile(r"(?<!opposing )(?<!opposing the )\b(?:leave|application for leave(?: and (?:for )?judicial review)?) (?P<verb>dismissed|denied|refused)\b", _I)
_INTERIM = re.compile(r"\binterim|provisoire|until (?:the )?(?:hearing|disposition|determination) of (?:the|this) (?:stay |present )?motion", _I)
_SHORT_REVIEW = re.compile(r"(?<!leave and )(?<!leave and for )\b(?:JR|judicial review)\s+(?:is\s+|be\s+)?(?P<verb>dismissed|allowed|granted|denied)\b", _I)
_SHORT_DISMISSAL = re.compile(r"application for (?P<leave>leave)?[^\n.;]{0,30}?(?:judicial review)?,? (?:is |be )?dismissed", _I)
_LEAVE_AND_REVIEW = re.compile(r"(?:leave|autorisation)[^\n.;]{0,25}?(?:and|&|et)[^\n.;]{0,10}?(?:judicial review|contr[ôo]le judiciaire)", _I)
_FIXES_HEARING = re.compile(
    rf"(?:fixing|fixant|scheduling|setting|fixing down)[^\n]{{0,30}}?(?:the hearing|l['’]audition|hearing|contrôle|judicial review)[^\n]{{0,160}}?(?:at|à|in|on|le)\s+(?P<place>(?-i:[A-ZÀ-Ý])[\w.'’é-]+(?:[ -](?-i:[A-ZÀ-Ý])[\w.'’-]+)*)?\s*(?:on|le|for|,)?\s*(?P<date>{DATE})(?:[^\n]{{0,30}}?(?P<time>\d{{1,2}}[:h]\d{{2}}))?",
    _I,
)
_NOW_HEARD = re.compile(rf"(?:now to be heard|maintenant qui aura\S*|adjourning the hearing|ajournant l['’]audition)[^\n]{{0,80}}?(?:in|à|at)\s+(?P<place>(?-i:[A-ZÀ-Ý])[\w.'’é-]+(?:[ -](?-i:[A-ZÀ-Ý])[\w.'’-]+)*)\s*(?:on|le)?\s*(?P<date>{DATE})(?:[^\n]{{0,30}}?(?P<time>\d{{1,2}}[:h]\d{{2}}))?", _I)
_MOTION_HEARING = re.compile(rf"(?:\bheard|entendue?|entendra|returnable|hearing[^\n]{{0,60}}?(?:set|scheduled|fixed)|set (?:down )?for)\b(?:(?!respond|due|filed|serve|dated|decision)[^\n]){{0,110}}?({DATE})", _I)
_PAPER = re.compile(r"without (?:a )?personal appearance|sans comparution|on the basis of the written|in writing without", _I)
_HEARD = re.compile(r"(?<!without )(?:with )?personal appearance|avec comparution", _I)
_PRODUCE = re.compile(r"specifying documents to be produced|spécifiant les documents|(?=\bthe tribunal shall (?:send|provide|deliver|transmit)[^\n]{0,60}?(?:record|copy))|(?=\ble tribunal (?:doit|devra|fera|enverra|transmettra)[^\n]{0,60}?(?:dossier|copie))", _I)


_ORDERED: tuple[tuple[str, str, str], ...] = (
    ("extension_of_time", "granted", r"(?:time|délai)s?\b[^\n]{0,160}?(?:\bextended|prorogée?s?)|(?:is|are|be) granted (?:an? )?(?:\w+ )?extension|granted (?:an? )?(?:\w+[- ]\w+ )?extension|extension of time (?:is )?(?:to|until|of)\b|prorogation (?:de délai )?(?:est )?accordée"),
    ("adjournment", "granted", r"adjour\w*ing (?:the )?(?:judicial review )?hearing|(?:hearing|matter|application|judicial review|audition|affaire|motion)[^\n]{0,120}?(?:adjourned|ajournée?|reportée?|postponed)"),
    ("abeyance", "granted", r"abeyance|en suspens"),
    ("case_management", "granted", r"assign\w*[^\n]{0,80}?case management|case management judge|(?:continue|proceed)\w* as (?:a )?specially managed|responsable de la gestion|gestion de l['’]instance"),
    ("amendment", "granted", r"(?:style of cause|intitulé|title of the proceeding)[^\n]{0,80}?(?:amend|chang|modif|add)|(?:amend|modif|add|ajout)\w*[^\n]{0,60}?(?:style of cause|intitulé|title of the proceeding)|granted[^\n]{0,40}?to file an amended"),
    ("confidentiality", "granted", r"(?:shall be|be|is) (?:anonym|identified as|sealed|treated as confidential)|anonymity order"),
    ("consolidation", "granted", r"(?:be|are|is) (?:consolidated|joined|heard together)|soient? réuni"),
    ("counsel", "granted", r"remov\w+ (?:as|from)[^\n]{0,40}?(?:solicitor|counsel|record)|cesse\w* d['’]occuper"),
    ("earlier_order", "set_aside", r"(?:set(?:ting)? aside|vacat\w+|rescind\w*|annul\w*)[^\n]{0,40}?\b(?:order|ordonnance|judgment)\b|(?:order|ordonnance)[^\n]{0,60}?(?:is|be|est|soit) (?:hereby )?(?:set aside|vacated|rescinded|annulée)"),
    ("not_heard", "not_heard", r"(?:declin\w+ to|will not|refus\w+ to) (?:hear|entertain)|n['’]entendra pas"),
)
_ORDERED_PATTERNS = tuple((on, result, re.compile(pattern, _I)) for on, result, pattern in _ORDERED)


def _subject(words: str, kind: str) -> str:
    """What a ruling is on. "Motion" with a named relief gives the relief; a bare motion stays "motion"."""
    head = words[:200]
    if _STARTS_WITH_EXTENSION.search(head):
        return "extension_of_time"
    main = _MAIN_APPLICATION.search(head)
    if main:
        return "leave" if main["leave"] else "judicial_review"
    if kind == "motion" or _STARTS_WITH_MOTION.search(head):
        if _CONSENT_JUDGMENT.search(head) and not re.match(r"\W*(?:an? |the )?(?:adjourn|extension|ajourn|prorog)", head, _I):
            return "consent_judgment"
        # A motion often names the paper it is about; what it asks for comes first.
        named = [(match.start(), order, name) for order, (name, pattern) in enumerate(_SUBJECT_PATTERNS) if name not in {"leave", "judicial_review"} for match in [pattern.search(head)] if match]
        if named:
            return min(named)[2]
        if kind != "motion":
            return "motion"
    for name, pattern in _SUBJECT_PATTERNS:
        match = pattern.search(head)
        if not match:
            continue
        if name == "judicial_review" and _MOTION_WORD.search(head[:match.end() + 14]):
            break
        if name in {"counsel", "record", "costs", "amendment"} and re.search(r"judicial review|contr[ôo]le judiciaire", head, _I) and not _MOTION_WORD.search(head):
            continue
        return name
    if _MOTION_WORD.search(head):
        return "motion"
    return "judicial_review" if kind == "judgment" else "unnamed"


_NUMBERS = r"\s*[(#:]*\s*(\d{1,3}\b(?!-\d|-[A-Za-z]{3})(?:\s*(?:,|&|and|et|-|to)\s*#?\d{1,3}\b(?![/\d]|-[A-Za-z\d]))*)"
_DOC_NUMBER = re.compile(r"\bdoc(?:uments?|s)?\.?\s*\.?\s*(?:n[°ouoº]*s?\.?|nos?\.?|numbers?|numéros?|#+)?" + _NUMBERS, _I)
_ENTRY_NUMBER = re.compile(r"(?<!client )(?<!client's )\bID\b\.?\)?\s*(?:nos?\.?|numbers?|#+)?" + _NUMBERS, _I)
_NUMBER_DASH = re.compile(r"\b(?:regarding|concerning|service of|signification de|concernant|with respect to|on)\s+(?:le\s+)?#?\s*(\d{1,3})\s*-\s*(?=[A-ZÀ-Ý])(?![A-Za-zÀ-ÿ]{3,5}\.?-\s?\d)")
_MOTION_NUMBER = re.compile(r"\b(?:motions?(?:\(s\))?|requ[êe]tes?(?:\(s\))?)\s+(\d{1,3}(?:\s*(?:,|&|and|et)\s*\d{1,3})*)\b(?!\s*[-/:]|\.\s|\s*(?:days?|jours?))", _I)
_NUMBER_LIST = re.compile(r"(?:\bdoc\.? ?nos?\.?|document\(s\)[^\d\n]{0,40}?:|suivant\(s\)\s*:)\s*(\d{1,3}(?:\s+\d{1,3}\b(?!\s*[-/]))+)", _I)
_HASH_NUMBER = re.compile(r"(?<!id)(?<!id )#\s*(\d{1,3})\b(?!\s*(?:st|ave|road|rue|copies|-\d))", _I)
_COURT_FILE = re.compile(r"\b(IMM|A|T|DES)-(\d{1,5})-(\d{2})\b")


def _documents(text: str, patterns: tuple[re.Pattern[str], ...] = (_DOC_NUMBER, _NUMBER_DASH, _HASH_NUMBER, _MOTION_NUMBER, _NUMBER_LIST)) -> list[int]:
    """The document numbers an entry points to. Informal requests have none: the Registry cites their entry number ("ID 7")."""
    numbers: list[int] = []
    for pattern in patterns:
        for match in pattern.finditer(text):
            for part in re.findall(r"\d{1,3}", match.group(1)):
                if int(part) not in numbers and int(part) > 0:
                    numbers.append(int(part))
    return numbers


def _rulings(text: str, kind: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    mixed = False
    entries = _documents(text, (_ENTRY_NUMBER,))

    def add(on: str, result: str | None, docs: list[int]) -> None:
        if not result:
            return
        if any(item["on"] == on and item.get("docs") == (docs or None) for item in found):
            return
        item: dict[str, Any] = {"on": on, "result": result}
        if docs:
            item["docs"] = docs
        elif entries:
            item["entries"] = entries
        found.append(item)

    if kind == "hearing":
        for match in re.finditer(r"(?:before the court|mati[èe]re en litige)\s*:\s*(?P<on>[^\n]{0,500}?)\s*(?:result of hearing|résultat de l['’]audition)\s*:\s*(?P<result>[^\n]{0,300}?)(?=\s+held\b|\s+l['’]audition a|\s+senior usher|\s+duration per|\s+durée de|\s+before the court|\s+mati[èe]re en litige|$)", text, _I):
            add(_subject(match["on"], "hearing"), result_of(match["result"]), _documents(match["on"]))
        return found

    structured = _ON_RESULT.search(text) if kind in {"order", "judgment", "reasons", "order_time_place"} else None
    if structured:
        on = structured["on"]
        # "Result - ... Issued to: ... Filed on ..." and "Result: granted Filed on ...": only the words before the filing details.
        words = re.split(r"\b(?:issued to|délivrée?|filed on|déposée?|copies? sent|certified cop)", structured["result"], maxsplit=1, flags=_I)[0]
        result = result_of(words)
        subject = _subject(on, kind)
        if subject == "leave" and (kind in {"judgment", "reasons"} or (_HEARD.search(text) and not _PAPER.search(text))):
            subject = "judicial_review"
        if result is None and words.strip():
            result = "terms_given" if len(words.strip()) > 12 else None
        short_review = _SHORT_REVIEW.search(words) if subject in {"leave", "judicial_review"} else None
        if short_review:
            subject, result = "judicial_review", result_of(short_review["verb"])  # "Result: leave granted. JR dismissed."
        add(subject, result, _documents(on))
        if result == "granted" and subject not in {"leave", "judicial_review", "consent_judgment"} and _SENT_BACK.search(words):
            add("judicial_review", "granted", [])
        if subject not in {"leave", "judicial_review"} and re.match(r"\W*(?:application for )?leave\b", words, _I):
            add("leave", result, [])  # one order on a motion and on leave: "Result: Leave dismissed, stay is moot"
        elif subject not in {"leave", "judicial_review"}:
            for match in _PASSIVE.finditer(words):
                if _MAIN_APPLICATION.search(match["on"]):
                    add(_subject(match["on"], kind), result_of(match["verb"]), [])
            short = _SHORT_DISMISSAL.search(words) if len(found) < 2 else None
            if short:
                add("judicial_review" if not short["leave"] else "leave", "dismissed", [])
            for match in _VERB.finditer(words) if len(found) < 2 else ():
                if _MAIN_APPLICATION.search(match["on"]):  # "Result: granted. Order to go dismissing the application for leave"
                    add(_subject(match["on"], kind), result_of(match["verb"]), [])
        return found
    if kind in {"order", "judgment", "reasons"}:
        bare = _BARE_RESULT.search(text)
        if bare:
            words = re.split(r"\b(?:issued to|délivrée?|filed on|déposée?|copies? sent)", bare["result"], maxsplit=1, flags=_I)[0]
            result = result_of(words)
            on = _subject(words, kind)
            if on in {"unnamed", "motion"} and kind == "judgment":
                on = "judicial_review"
            add(on, result, [])
            if found:
                return found
    if kind in {"order", "judgment"}:
        # "The application for judicial review is granted": the plain sentence on the application itself comes first.
        for match in _PASSIVE.finditer(text):
            on = re.split(r"\s+-\s+", match["on"])[-1]  # "granting the application - this application for judicial review is dismissed"
            if _MAIN_APPLICATION.search(on) and not _OF_ANOTHER_PAPER.search(text[: match.start()]):
                add(_subject(on, kind), result_of(match["verb"]), [])
                if _subject(on, kind) == "judicial_review" and result_of(match["verb"]) != next(item["result"] for item in found if item["on"] == "judicial_review"):
                    mixed = True  # one order for several files, with a different result for each
        if not found:
            short = _VERBLESS.search(text)  # "Leave denied." and "application for leave dismissed for failure to file"
            if short:
                add("leave", result_of(short["verb"]), [])
        if len(found) > 1 and found[0]["result"] == "granted":
            found.sort(key=lambda item: item["on"] != "judicial_review")  # leave granted, then the review itself
        found = found[:1]
    for match in _VERB.finditer(text) if not found else ():
        add(_subject(match["on"], kind), result_of(match["verb"]) or "granted", _documents(re.split(r"\band setting\b", match["on"], flags=_I)[0]))
    if not found:
        for match in _PASSIVE.finditer(text):
            add(_subject(match["on"], kind), result_of(match["verb"]), _documents(match["on"]))
    if kind in {"order", "judgment"} and not any(item["on"] in {"leave", "judicial_review", "extension_and_leave", "consent_judgment"} for item in found) and _SENT_BACK.search(text):
        found.insert(0, {"on": "judicial_review", "result": "granted"})
    if len(found) > 1:
        found = [item for item in found if item["on"] != "unnamed"] or found[:1]
    about = re.findall(r"motion doc(?:ument)?\.? ?(?:no\.? ?)?#? ?(\d{1,3})\b", text, _I)
    for item in found:
        if about and "docs" not in item and item["on"] not in {"leave", "judicial_review"}:
            item["docs"] = [int(number) for number in dict.fromkeys(about)]
            item.pop("entries", None)
    plain = found[0] if len(found) == 1 and found[0]["on"] == "unnamed" and found[0]["result"] == "granted" and not found[0].get("docs") else None
    if plain and kind in {"order", "directions"} and re.search(r"extension of time", text, _I):
        plain["on"] = "extension_of_time"  # "granting 1. the applicant an extension of time ..."
    if not found and kind != "reasons":
        for on, result, pattern in _ORDERED_PATTERNS:
            if pattern.search(_BOILERPLATE.sub(" ", text)):
                add(on, result, [])
    if kind == "directions" and re.search(r"granted leave to be (?:added|heard|placed|set)", text, _I):
        found = []  # a motion put on a list, not a motion granted
    if kind in {"order", "order_time_place", "directions"}:
        for item in found:
            if item["result"] == "adjourned" and item["on"] in {"judicial_review", "unnamed"} and "docs" not in item:
                item.update(on="adjournment", result="granted")  # the hearing of the review was moved
    if kind in {"order", "judgment"}:
        for item in found:
            if mixed and item["on"] == "judicial_review":
                item["mixed"] = True
            if item["on"] == "stay_of_removal" and item["result"] == "granted" and _INTERIM.search(text):
                item["interim"] = True
            if item["on"] == "leave" and item["result"] == "granted" and (_LEAVE_AND_REVIEW.search(text) or _SENT_BACK.search(text)):
                item["with_review"] = True
            if item["on"] == "consent_judgment" and re.search(r"consent\w* (?:à|to) (?:a |the )?ju\w+ (?:qui rejette|dismissing)", text, _I):
                item.update(on="judicial_review", result="dismissed")
    return found


# ---------------------------------------------------------------------------
# What the Court ordered people to do, and by when
# ---------------------------------------------------------------------------

_WHO = (
    ("tribunal", r"tribunal|\bCTR\b|certified cop(?:y|ies)|dossier certifié|\bIRB\b"),
    ("applicant", _APPLICANT + r"|\bdem\b|\bappl?\b"),
    ("respondent", _RESPONDENT + r"|\bdéf\b|\bresp\b|\bdéfenseurs?\b"),
)
_WHAT = (
    ("transcript", r"tran?scr?i?pt?\w*|\btrans\.? of"),
    ("cross_examination", r"cross\s?-?\s?ex\w*|\bx-?exam\w*|contres?\s?-?\s?int\w*"),
    ("tribunal_record", r"tribunal(?:['’¿]s)?[^\n]{0,20}? ?(?:record|material)|certified (?:tribunal )?(?:record|cop(?:y|ies))|\bCTR\b|its record|(?:son|le) dossier|copies certifiées|envoyer (?:le )?dossier|tribunal\b"),
    ("reply", r"reply|réplique"),
    ("further_affidavits", r"\baff\w*"),
    ("further_memorandum", r"\bfact(?:a|um)\b|\bmem(?:o\w*)?\b|\bmém(?:o\w*)?\b|written (?:representations|submissions|argument)"),
    ("motion_record", r"motion record|dossier de (?:la )?requête|responding (?:record|material)|submissions?|materials?"),
    ("application_record", r"applic\w+(?:['’]s?)? record|dossier (?:du|de la|des) (?:dem|partie dem)|\brecord\b"),
)
_BY_DATE = re.compile(rf"(?:on or before|on or by|on or b4|\bb4|no later than|not later than|by|before|until|due|le ou avant|avant|au plus tard|d['’]ici|to|jusqu['’]au)\s*(?:le|the|on|:|the end of(?: the)? day(?: on)?|(?<!\d)\d{{1,2}}(?:[:h.]\d{{2}}\s*(?:am|pm|a\.m\.|p\.m\.)?|\s*(?:am|pm|a\.m\.|p\.m\.))(?:\s*\([^)]*\))?(?:\s*on)?)*\s*(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s*)?({DATE})", _I)
# In the list of papers a leave order sets, the date can simply follow the paper: "Tribunal's record: 28-MAR-2001".
_LISTED_DATE = re.compile(rf"(?<!dated )(?<!made )(?<!dated on )(?<!of )(?<!daté )(?<!datée )(?<!from )(?<!\w)({DATE})", _I)
_WITHIN = re.compile(r"(?:within|dans(?: un délai de| les)?|délais? de)\s*(?:a period of\s*)?(?:[\w-]+\s*\()?(\d{1,3}|\w+(?:-\w+)*)\)?\s*(?:\w+\s+){0,2}?(days?|jours?)", _I)
# "The Applicant has 20 days to file his Application Record."
_DAYS_TO_FILE = re.compile(
    rf"\b({_APPLICANT}|{_RESPONDENT}|tribunal)\s+(?:(?:shall|will|is to|to) have|has|have|is (?:granted|given)|aura|a)\s+(?:a further |an additional )?(?:[\w-]+\s*\()?(\d{{1,3}}|[a-z-]+)\)?\s*(?:days|jours)"
    r"[^.;\n]{0,80}?\b(?:to|pour|de)\s+(?:serve|file|send|signifier|déposer)\b([^.;\n]{0,90})", _I)
_NUMBER_WORDS = {
    "five": 5, "seven": 7, "ten": 10, "fourteen": 14, "fifteen": 15, "twenty": 20, "twenty-one": 21, "thirty": 30, "forty-five": 45, "sixty": 60,
    "ninety": 90, "cinq": 5, "sept": 7, "dix": 10, "quinze": 15, "vingt": 20, "vingt-et-un": 21, "trente": 30, "soixante": 60,
}


def _first(patterns: Iterable[tuple[str, str]], text: str) -> str | None:
    return next((name for name, pattern in patterns if re.search(pattern, text, _I)), None)


def _day_count(words: str) -> int | None:
    return _NUMBER_WORDS.get(words.casefold()) or (int(words) if words.isdigit() else None)


def _well_before(day: str, entry_date: str | None) -> bool:
    """True when a "by" date is more than 60 days older than the order that sets it."""
    return bool(entry_date) and (date.fromisoformat(entry_date[:10]) - date.fromisoformat(day)).days > 60


def _whose_step(clause: str) -> str | None:
    """The party named first in the clause; the letters A and R only when neither party is written out."""
    named = [(found.start(), name) for name, pattern in _WHO[1:] if (found := re.search(pattern, clause, _I))]
    if not named:
        letter = re.search(r"\b([AR])\b", clause)
        return {"A": "applicant", "R": "respondent"}[letter.group(1)] if letter else None
    return min(named)[1]


def _deadlines(text: str, entry_date: str | None = None) -> list[dict[str, Any]]:
    """The steps an order or direction sets: who has to do what, by which date (or within how many days)."""
    start = _PRODUCE.search(text)
    body = text[start.end():] if start else text
    body = re.sub(r"(?<=[A-Za-z]{3})_(?=\d{4}\b)", "-", body)  # "03-OCT_2011"
    body = re.split(r"\b(?:decision (?:filed|endorsed)|décision (?:déposée|inscrite)|considered by the court|pris en considération)\b", body, maxsplit=1, flags=_I)[0]
    steps: list[dict[str, Any]] = []
    previous = 0
    dated = list(_BY_DATE.finditer(body))
    if start:
        dated += [match for match in _LISTED_DATE.finditer(body) if not any(known.start() <= match.start() < known.end() for known in dated)]
    for match in sorted([*dated, *_WITHIN.finditer(body)], key=lambda item: item.start()):
        clause = body[previous:match.start()][-260:]
        previous = match.end()
        clause = re.split(r"\s\d{1,2}\s*[).]\s*|;", clause)[-1] or clause
        # The nearest sentence that names a paper. In "CROSS-EXAMS. ON AFFS. COMPLETED" the full stops only mark short forms.
        clause = re.sub(r"\b(ex\w*|int\w*|affs?|mem\w{0,2}|args?)\.(?=\s)", r"\1", clause, flags=_I)
        sentences = re.split(r"\.\s+(?=[A-ZÀ-Ý])", clause)
        clause = next((". ".join(sentences[at:]) for at in range(len(sentences) - 1, -1, -1) if _first(_WHAT, sentences[at])), clause)
        what = _first(_WHAT, clause)
        if what is None:
            continue
        who = "tribunal" if what == "tribunal_record" else "both" if what in {"cross_examination", "transcript"} else _whose_step(clause)
        step: dict[str, Any] = {"what": what}
        if who:
            step["who"] = who
        if match.re is not _WITHIN:
            step["by"] = parse_date(match.group(1))
            if step["by"] is None or _well_before(step["by"], entry_date):
                continue  # a wrong year on the docket, or the date of something else
        else:
            days = _day_count(match.group(1))
            if not days:
                continue
            step["within_days"] = days
        if step not in steps:
            steps.append(step)
    for match in _DAYS_TO_FILE.finditer(body):
        days, paper = _day_count(match.group(2)), _first(_WHAT, match.group(3))
        who = _first(_WHO, match.group(1))
        if days and paper and who and not any(step["what"] == paper and step.get("who") == who for step in steps):
            steps.append({"what": paper, "who": who, "within_days": days})
    return steps


# ---------------------------------------------------------------------------
# What a letter, direction, memo or comment says
# ---------------------------------------------------------------------------

_NOT = r"(?:not|n['’¿]t|cannot|never|no longer)"
_NOT_OPPOSE = (
    rf"(?:do(?:es)?|did|will|would|shall|has|have|is|are)\s*{_NOT}\s+(?:\w+\s+){{0,2}}?(?:oppos|object|contest)|not oppos|no (?:objections?|opposition)|unopposed|does not take issue"
    r"|ne s['’](?:y )?(?:oppos|object)\w* (?:pas|aucunement)|aucune objection|sans (?:opposition|objection)|ne conteste\w* pas"
)
_NO_POSITION = (
    r"takes? no position|no position (?:on|with|re)|not (?:be )?(?:taking|take) (?:a |any )?position|leav(?:es|ing) (?:it|the matter)[^\n]{0,30}?discretion"
    r"|(?:will|does|shall|would) not (?:be )?(?:intend(?:ing)? to )?(?:fil|submit|mak)(?:e|ing)?\w* (?:any |a |further )?(?:written )?(?:representation|submission|material|respon|record|memorandum|argument)"
    r"|ne (?:déposera|soumettra|présentera|produira)\w* (?:pas|aucune?)|s['’]en remet"
)
_OPPOSE = rf"(?<!not )(?<!n't )(?<!no )\b(?:oppos(?:es?|ing|ed)|objects?|objecting|objected|contests?)\b|\bs['’](?:y )?(?:oppose|objecte)(?!\w* pas)|\bconteste(?! pas)"
_CONSENT = r"(?<!not )(?<!non-)\bconsents?\b(?! to electronic| to e-?service)|\bconsenting\b|\bconsentement|\bconsent(?:ed|s)?\b(?! to electronic| to e-?service)"

# (code, kinds it is read from, pattern). A code is only read from the kinds where its words mean that.
_LETTERS = {"letter", "covering_letter"}
_COURT = {"order", "judgment", "reasons"}
_NOTES = {"memo_to_file", "returned_mail", "receipt"}
_SAYS: tuple[tuple[str, set[str], str], ...] = (
    ("asks_extension", _LETTERS, r"(?:request|seek|ask|demand|requ[êe]t|need|requir)\w*[^\n]{0,70}?(?:extension|extend|prorog|additional time|more time|délai)|extension of time (?:request|to (?:file|serve|perfect))|informal request[^\n]{0,60}?(?:time|extension|late)"),
    ("asks_adjournment", _LETTERS | {"hearing_schedule"}, r"(?:request|seek|ask|consider)\w*[^\n]{0,60}?(?:adjourn|postpon|reschedul|new (?:hearing )?date|change (?:of|the) (?:hearing )?date)|(?:demand|requ[êe]t|sollicit)\w*[^\n]{0,40}?(?:remise|ajourn|report de l)|^\W*adjournment"),
    ("schedule_changed", _LETTERS | _NOTES | {"order", "directions", "other", "consent", "unread"}, r"(?:amended|revised|new|altern\w+|modified|changed?|updated)\s+(?:joint |consent )?(?:schedule|timelines?|time[- ]?lines?|timetable|time ?frames?|deadlines?)(?! may)|(?:chang|amend|extend|var(?:y|ie)|modif)\w*[^\n.]{0,40}?(?:schedule|timelines?|time[- ]lines?|timetable|time ?frames?|deadlines?)|(?:schedule|timelines?|timetable|time ?frames?|deadlines?)[^\n.]{0,60}?(?:be|is|are|been) (?:varied|amended|extended|changed|modified|vacated)|échéancier (?:modifié|amendé|révisé)|late filing"),
    ("asks_direction", _LETTERS | {"to_judge"}, r"(?:request|seek|ask|demand)\w*[^\n]{0,40}?(?:directions?\b|directives?\b|guidance)|for directions?\b"),
    ("asks_case_conference", _LETTERS, r"(?:request|seek|ask|demand|suggest|discuss)\w*[^\n]{0,60}?(?:case management|management conference|gestion (?:de l['’])?instance|specially managed)"),
    ("asks_urgent_hearing", _LETTERS | {"hearing_request"}, r"\burgen(?:t|cy|ce)|(?:request|ask|demand)\w*[^\n]{0,50}?(?:special sitting|early hearing|séance spéciale|expedit|short notice)"),
    ("asks_dismissal", _LETTERS, r"(?:request|ask|submit)\w*[^\n]{0,50}?(?:(?<!not )be (?:summarily )?dismissed|(?:to|court) dismiss\b|soit rejetée)|(?:has|have|was|is) not (?:been )?(?:perfected|filed (?:an? |the |his |her |their )?(?:application |applicant\S* )?record)|n['’]a pas (?:été )?mise? en état"),
    ("asks_for_reasons", _LETTERS, r"(?:has|have) not (?:yet )?received (?:the |his |her |any )?(?:written )?(?:reasons|decision)|request\w*[^\n]{0,40}?(?:written )?reasons[^\n]{0,30}?(?:from|of the) (?:the )?(?:tribunal|irb|visa|officer)"),
    ("settled", _LETTERS | _NOTES | {"directions", "settlement", "discontinuance"}, r"(?:have|has|had|been|parties) (?:now |been )?settled\b|(?:reached|come to|agreed (?:to|upon|on)|accepted|pursuant to|in accordance with|based on)[^\n.]{0,40}?\bsettlement|settlement (?:agreement|has been reached|was reached)|matter (?:is|has been|was) (?:settled|resolved)|agreed to settle|(?:entente|règlement) (?:est |a été )?(?:intervenue?|conclue?)"),
    ("settlement", _LETTERS | _NOTES | {"directions", "hearing", "order", "settlement", "discontinuance"}, r"(?<!non-)(?<!non )\bsettle(?:d|ment)\b|offer to (?:settle|re-?determine|re-?open|reconsider)|règlement (?:à l['’]amiable|hors cour)|offre de règlement"),
    ("no_settlement", _LETTERS | _NOTES | {"no_settlement"}, r"non[- ]?settlement|not (?:completed settlement|settled?\b|agreed to settle|received any offer to settle|reached (?:a |any )?settlement)|(?:refus|reject|declin)\w* (?:the |an? )?(?:offer|settlement)|pas (?:parvenue?s? à|de) (?:une? )?règlement"),
    ("settlement_talks_continue", {"no_settlement", "letter", "directions"}, r"(?:have )?not (?:yet )?(?:completed|concluded|finali[sz]ed) (?:their )?settlement|further notice (?:of|within)|settlement discussions (?:are )?(?:ongoing|continu)|will (?:submit|provide|file) (?:an? )?(?:further|update)"),
    ("decision_made", _LETTERS | _NOTES, r"(?<!no )(?<!the affidavit of the )\b(?:decision|visa|permit|claim|pr card)\b[^\n.]{0,50}?(?:has (?:now |since |just )?been (?:made|rendered|issued|granted|approved|finali[sz]ed|processed)|was (?:issued|approved)|have (?:now )?been (?:issued|approved))|(?:has|have) (?:now |just )?received (?:the|a|an|his|her|their) (?:officer\S* )?(?:decision|visa|permanent|passport|approval)|(?:permanent residen\w+|visa) (?:was |has been )?(?:granted|issued|approved)|(?:iad|appeal) allowed"),
    ("moot", _LETTERS | _NOTES | _COURT | {"directions", "hearing"}, r"\bmoot(?:ness)?\b|théorique|sans objet"),
    ("will_discontinue", _LETTERS | _NOTES, r"(?:will|intend|wish|going to|agree|instruct|décid|souhait|entend|would like)\w*[^\n.]{0,60}?(?:discontinu|withdraw (?:the|this|his|her|their) (?:application|matter|file|judicial)|se désister)|discontinu(?:ing|es) (?:this|the|his|her|their) (?:application|matter|file|judicial|leave)"),
    ("removal_cancelled", _LETTERS | _NOTES | {"directions", "hearing", "hearing_schedule", "order"}, r"(?:removal|deportation|renvoi)\b[^\n.]{0,60}?(?:(?:is|was|been|has|now|will|be|est|été) (?:now |administratively )?(?:cancel|postponed|suspend|annul|reporté)|(?:is|was|been|now) (?:now |administratively )?deferred|no longer|not (?:be )?proceed)|(?:cancel\w*|deferr?al|deferred) (?:of )?(?:the |his |her |their )?(?:applicant\S* )?removal|defer(?:ral|red)?\b[^\n.]{0,30}?(?:removal|renvoi)[^\n.]{0,30}?(?:granted|approved|until)|(?:has|have) (?:been )?(?:granted (?:an? )?)(?:administrative )?deferral"),
    ("removed_from_canada", _LETTERS | _NOTES | {"directions", "order", "hearing"}, r"(?:applicants?|he|she|they|client|demandeurs?|demanderesse)\s+(?:who )?(?:was|were|has been|have been|had been|a été|ont été|a déjà été|has already been) (?:already )?(?:removed(?! as| from the record)|deported|renvoyée?s?|expulsée?s?)|(?:applicants?|he|she|they) (?:has |have )?(?:left|departed) (?:from )?canada"),
    ("no_show_for_removal", _LETTERS | _NOTES | {"directions", "hearing"}, r"(?:did not|failed to|fail to) (?:appear|show|report|attend) for (?:his |her |their )?(?:removal|deportation|pre-removal|interview)|immigration warrant|warrant (?:for|has been) (?:arrest|issued)|ne s['’]est pas présentée? (?:à|pour) (?:son|le|l['’]entrevue)[^\n]{0,20}?(?:renvoi|départ|entrevue)"),
    ("detention", _LETTERS | _NOTES | {"directions", "motion", "order", "hearing"}, r"\bdetain(?:ed|ee)\b|\bin detention\b|release (?:order|from detention)|detention review|en détention|détenue?\b|immigration holding|ordonnance de (?:mise en )?liberté"),
    ("certified_question_proposed", _LETTERS | {"hearing", "directions", "written_representations", "further_memorandum", "other", "unread"}, r"(?:propos|submit|suggest|soumet|raise)\w*[^\n.]{0,50}?questions?[^\n.]{0,60}?(?:certif|general importance|portée générale)|questions?[^\n.]{0,30}?(?:propos|submit)\w*[^\n.]{0,30}?(?:certif|general importance)|questions? of certification|certifiable questions?|submit(?:ted)? (?:a )?certified question"),
    ("no_certified_question", _LETTERS | _COURT | {"hearing", "directions"}, r"\b(?:no|not|neither|nor|without|aucune?s?|pas de|n['’]\w*)\b[^\n]{0,70}?questions?[^\n]{0,60}?(?:certif|general importance|portée générale)|no certif\w+ questions?|(?:not|no)\b[^\n.]{0,40}?certif\w+[^\n.]{0,20}?question|refused to certify|questions? (?:is|are|was|were) not certif"),
    ("certified_question", _COURT | {"hearing"}, r"questions?[^\n.]{0,70}?(?:is|are|has been|have been|will be|est|sont|sera) (?:hereby )?(?:certified|certifiée?s?)\b|(?:court|judge|j\.?) (?:to |will |hereby )?certif(?:ies|y)|certif(?:ies|y|ying) (?:the )?following|following (?:serious )?questions?[^\n]{0,60}?certif"),
    ("redetermination", _COURT | {"hearing"}, r"re-?determin|refer(?:red|ring)? back|re-?hear|sen[dt](?:ing)? back|remit(?:ted|ter)?|returned (?:to|for)[^\n]{0,60}?(?:officer|panel|board|decision|consider)|(?:new|differently constituted|different|another|autre|nouvel(?:le)?)[^\n]{0,20}?(?:officer|member|panel|visa|agent|membre|tribunal|commissaire|board)|renvoyée? (?:à|pour|devant)|retournée? (?:à|pour|devant)|autrement constitué"),
    ("costs_ordered", _COURT | {"directions", "hearing"}, r"(?:pay|award|fixed)\w*[^\n.]{0,60}?(?:\bcosts\b|\$ ?\d)|(?<!no )(?<!any )costs (?:are |is |be )?(?:awarded|fixed|payable|in the amount|of \$|thrown away|to the (?:applicant|respondent))|avec (?:dépens|frais)|(?<!or )with costs|dépens (?:de|fixés|au montant)"),
    ("no_costs", _COURT | {"hearing"}, r"\b(?:no|without|sans|aucun)\b(?: (?:order|award|ordonnance))?(?: (?:is|are) made)?(?: (?:as|for|of|quant))?(?: (?:to|aux))? ?(?:costs|dépens|frais)|costs (?:are |is )?not (?:awarded|payable)|no order (?:is made )?(?:as to|for|with respect to) costs|each party[^\n]{0,30}?own costs"),
    ("anonymity", _COURT | {"directions", "letter", "hearing"}, r"anonym|confidentiality order|identified (?:only )?(?:as|by) (?:his |her |their )?initial|noms? des? demandeurs? confidentiel"),
    ("style_of_cause_changed", _COURT | {"directions", "hearing"}, r"(?:style of cause|title of (?:the )?proceeding|intitulé)[^\n]{0,60}?(?:amend|chang|modifi|correct|remplac)|(?:amend|chang|modif|correct)\w*[^\n]{0,60}?(?:style of cause|title of (?:the )?proceeding|intitulé)"),
    ("abeyance_ended", _COURT | {"directions"}, r"no longer (?:be )?(?:held )?in abeyance|(?:lift|remov)\w*[^\n]{0,30}?abeyance|abeyance[^\n]{0,20}?(?:lifted|ended)"),
    ("held_in_abeyance", _COURT | {"directions", "hearing"}, r"(?<!no longer )(?<!no longer held )(?:in|into) abeyance|en suspens"),
    ("asks_abeyance", _LETTERS, r"abeyance|en suspens"),
    ("case_management", _COURT | {"directions", "hearing", "order_time_place", "notice_status"}, r"case management|case managed|gestion (?:de l['’])?instance|specially managed"),
    ("consolidated", _COURT | {"directions", "hearing", "hearing_schedule"}, r"consolidat|heard (?:together|consecutively|one after|immediately)|joined with|lead (?:file|case)|test case|réunis\b|entendus? (?:ensemble|consécutivement)"),
    ("counsel_not_acting", _LETTERS | _NOTES | {"directions"}, r"no longer (?:represent|act|on record|counsel|retained|the solicitor)|\bnot (?:on record|representing|(?:the )?solicitors? of record|retained)|ceas\w+ (?:to (?:act|represent)|representing)|n['’](?:occupe|représente) plus|(?<!pour )cess\w* d['’](?:occuper|agir)"),
    ("new_counsel", _LETTERS | _NOTES, r"(?:carriage|conduct) of (?:this|the)|(?:retained|assigned|reassigned)[^\n.]{0,40}?(?:carriage|conduct|file|matter|represent|act)|new counsel|représentera (?:dorénavant|désormais|le|la)|(?:will|now) (?:be )?(?:represent(?:ing)?|act(?:ing)?) (?:for |on behalf of )?(?:the )?(?:applicant|respondent)"),
    ("self_represented", _LETTERS | _NOTES | {"hearing", "directions", "order", "change_of_counsel"}, r"self[- ]?represent|unrepresented|(?:acting|appearing|représent\w+) (?:on|for)? ?(?:his|her|their|sur)? ?own behalf|(?:on|for) (?:his|her) own behalf|se représente|non représentée?\b|act in person|in person \(?applicant"),
    ("cannot_reach", _NOTES, r"unclaimed|undeliver|returned (?:to sender|marked|as|by canada post|\"?moved)|(?:mail|letter|envelope|order|certificate|priority post)[^\n]{0,60}?returned|moved.{0,20}address|no forwarding|non réclamée?|retournée? (?:par|à l['’]expéditeur)|n(?:o|ot) (?:longer )?in service|unable to (?:reach|contact|locate|serve)"),
    ("late_or_defective", _LETTERS | _NOTES | {"directions", "order"}, r"out of time|\b(?:days?|filed|served|was|is) late\b|late (?:filing|service|submission|day)|after the (?:deadline|time)|beyond the (?:prescribed|time)|(?:deadline|time)[^\n]{0,20}? (?:has )?expired|hors délai|en retard|deficien|defective|irregular|(?:refused|rejected|not (?:be )?accepted) for filing|cannot be (?:accepted|filed)|not in compliance"),
    ("accepted_for_filing", {"directions", "order"}, r"(?:be|is|are) (?:hereby )?accepted\b|accept (?:the|this|these)[^\n]{0,60}?(?:filing|record|document|affidavit|memorandum)|may be (?:accepted|filed)|deemed (?:to be |to have been )?(?:filed|served|valid)|filed (?:as of|nunc pro tunc)|peu(?:t|vent) être (?:acceptée?s?|déposée?s?)|soi(?:t|ent) acceptée?s?"),
    ("refused_for_filing", {"directions", "order"}, r"(?:not (?:to )?be|refused?|rejected?|cannot be) (?:accepted |refused |rejected )?for filing|(?<!need )not (?:to )?be (?:accepted|filed)|return(?:ed)? (?:the )?(?:document|record|motion)s? to|ne (?:peut|sera|doit) pas être (?:acceptée?|déposée?)"),
    ("motion_will_be_heard", {"directions", "order", "memo_to_file", "hearing_schedule"}, r"entendra (?:la|cette|sa) requ|(?:motion|stay|requête|sursis|matter|application)\b[^\n.]{0,120}?(?:will|shall|sera|to|is|has been|be)\b (?:now )?(?:be )?(?:heard|proceed|entendue?|set down|scheduled|take place|fixée)(?! by the judge)"),
    ("reopened", {"directions", "order"}, r"(?:matter|file|application|case|dossier) (?:is|be|shall be|est|soit) (?:hereby )?(?:re-?opened|rouvert)"),
    ("premature", {"directions", "order", "letter"}, r"\bpremature\b|prématurée?"),
    ("motion_withdrawn", _LETTERS | _NOTES | {"withdrawal", "hearing_schedule", "hearing", "discontinuance"}, r"(?<!if )(?<!if the )\bmotions?\b[^\n.]{0,90}?(?:(?:is|was|be|been|now|hereby) (?:now |hereby )?withdrawn|abandoned)|abandonment of (?:the )?motion|withdraw(?:s|n|al|ing)?(?: of)? (?:the |his |her |their |its |this |applicant\S* |respondent\S* )?(?:\w+ )?motion|(?:retir|désist)\w*[^\n.]{0,20}? (?:la |sa |cette |leur )requête|discontinuance of (?:the )?(?:\w+ )?motion"),
    ("not_available", _LETTERS | _NOTES, r"(?:not|un)[ -]?(?:be )?availab|unavailab|out of (?:the )?(?:office|country)|on (?:vacation|maternity|sick leave|holiday)|pas disponible|non[- ]disponib|en vacances"),
    ("gives_available_dates", _LETTERS, r"(?<!un)(?<!not )(?<!not be )\bavailab(?:le|ility)[^\n.]{0,60}?(?:\d|date|monday|tuesday|wednesday|thursday|friday)|(?:dates|disponibilit)[^\n.]{0,30}?(?:availab|disponib)"),
    ("medical_reason", _LETTERS | {"directions"}, r"\b(?:is|am|was|fallen|being) ill\b|illness|medical (?:reason|emerg|certificate|condition|issue|note|appointment)|hospitali|surgery|\bmaladie\b|raisons? (?:médicale|de santé)|certificat médical"),
    ("sends_document", _LETTERS, r"\b(?:attach|enclos|annex|joign|ci-joint|accompan)\w*|providing|submitting|forwarding|submission of"),
    ("no_applicant_record", {"to_judge", "memo_to_file", "letter"}, r"no a(?:['’¿`]?s|pplicant['’`]?s?)? ?record|no applica\w+ (?:['’]s )?record|record (?:was |has )?not (?:been )?(?:filed|received)|(?:aucun|pas de) dossier (?:du|de la|d) ?(?:dem|partie dem|req)"),
    ("no_reasons_exist", {"no_reasons", "letter", "reasons_sent"}, r"no (?:written |formal )?(?:reasons|decision)[^\n]{0,50}?(?:exist|made|given|provided|available|yet|rendered|prepared|sent)|decision (?:has )?not (?:yet )?(?:been )?(?:made|rendered)|aucun motif|aucune décision"),
    ("no_decision_yet", {"no_reasons", "letter"}, r"no (?:final )?decision (?:has |have )?(?:yet |as yet )?(?:been )?(?:made|rendered|taken)|decision (?:has )?not (?:yet )?(?:been )?(?:made|rendered)|not yet (?:been )?(?:made|rendered) a decision|still (?:being processed|in process|pending)|aucune décision"),
    ("reasons_coming", _LETTERS | {"no_reasons", "hearing", "order"}, r"(?:reasons|motifs)\b[^\n.]{0,40}?(?:will be (?:sent|forwarded|provided)|as soon as|to follow|suivront|à suivre|seront (?:envoy|transmis))"),
)
_SAY_PATTERNS = tuple((name, kinds, re.compile(pattern, _I)) for name, kinds, pattern in _SAYS)
_BOILERPLATE = re.compile(
    r"entered in j\. ?& ?o\. ?book.*$|inscrite?\(?e?\)? dans le livre.*$|transmittal letters placed on file|lettres placées au dossier|"
    r"(?:certified |certificate of (?:the )?)?cop(?:y|ies) (?:of (?:the )?(?:order|reasons) )?sent to[^\n]{0,60}|minutes of hearing entered.*$",
    _I,
)


def _says(text: str, kind: str) -> list[str]:
    body = _BOILERPLATE.sub(" ", text)
    codes = [name for name, kinds, pattern in _SAY_PATTERNS if kind in kinds and pattern.search(body)]
    drop: set[str] = set()
    if "no_certified_question" in codes:
        drop |= {"certified_question", "certified_question_proposed"}
    if "no_costs" in codes:
        drop.add("costs_ordered")
    if "no_settlement" in codes:
        drop |= {"settlement", "settled"}
    if "settled" in codes:
        drop.add("settlement")
    if "refused_for_filing" in codes:
        drop.add("accepted_for_filing")
    return [code for code in codes if code not in drop]


_STANCES: tuple[tuple[str, str], ...] = (("does_not_oppose", _NOT_OPPOSE), ("takes_no_position", _NO_POSITION), ("opposes", _OPPOSE), ("consents", _CONSENT))
_STANCE_PATTERNS = tuple((name, re.compile(pattern, _I)) for name, pattern in _STANCES)
_CONSENT_OF = re.compile(r"(?:consent(?:s|ement)?|consentment) (?:of|from|by|de|du|des) (?:the |la |le |l['’])?(?:counsel (?:for|to) (?:the )?)?(.{0,40})", _I)
_NO_CONSENT = re.compile(r"(?:not|refus\w+ to|declin\w+ to|does not|ne) consent|without (?:the )?consent|no consent|sans (?:le )?consentement", _I)


def _positions(text: str, kind: str, by: str | None) -> list[dict[str, str]]:
    """Who agrees with, does not oppose, takes no position on or opposes a request, read from letters, consents and answers."""
    if kind == "written_representations" or kind == "motion_record_response":
        if by and (kind == "motion_record_response" or re.search(r"in opposition|à l['’]encontre|en opposition|en réponse", text, _I)):
            return [{"who": by, "position": "opposes"}]
        return []
    if kind == "consent":
        both = re.search(r"\b(?:both|all) parties|applicants? (?:and|et|the) (?:the )?respondent|toutes les parties", text, _I)
        return [{"who": "both" if both else by or "unnamed", "position": "consents"}]
    if kind not in {"letter", "covering_letter", "no_settlement", "discontinuance", "memo_to_file"}:
        return []
    found: list[dict[str, str]] = []
    for name, pattern in _STANCE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        if name == "opposes" and any(item["position"] in {"does_not_oppose", "takes_no_position"} for item in found):
            continue
        if name == "consents":
            if any(item["position"] == "does_not_oppose" for item in found) or _NO_CONSENT.search(text):
                continue
            named = _CONSENT_OF.search(text)
            if named and _side(named.group(1)):
                who = _side(named.group(1))
            elif re.search(r"on consent|by consent|both parties|parties (?:have )?consent|de consentement|sur consentement|projet[^\n]{0,20}consent", text, _I):
                who = "both"
            else:
                who = _side_before(text, match.start()) or by
        else:
            who = _side_before(text, match.start()) or by
        if who in {"registry", "tribunal", "all"}:
            who = "both" if who == "all" else None
        if who:
            found.append({"who": who, "position": name})
    return found


def _side_before(text: str, end: int) -> str | None:
    """The party named last before a verb ("the Respondent does not oppose"), within the same clause."""
    clause = re.split(r"[.;:\"“]\s", text[max(0, end - 90):end])[-1]
    found = [match.lastgroup for match in _PARTY.finditer(clause)]
    return found[-1] if found else None


# ---------------------------------------------------------------------------
# Hearings, removals, judges, amounts
# ---------------------------------------------------------------------------

_HEARING_HEAD = re.compile(rf"^\W*(?P<place>[^\d\n]{{2,40}}?)\s*(?P<date>{DATE})", _I)
_DURATION = re.compile(r"(?:total duration|durée totale)\s*:\s*(?:(\d+)\s*(?:d|j)\w*\s*)?(?:(\d+)\s*h(?:ours?|eures?|rs?)?(?![a-z])\.?\s*,?\s*(?:and |et )?)?(?:(\d+)\s*(?:m\w*)?)?", _I)
_SPAN = re.compile(r"(?:from|de)\s+(\d{1,2})[:h](\d{2})\s+(?:to|à)\s+(\d{1,2})[:h](\d{2})", _I)
_VIDEO = re.compile(r"zoom|video|vidéo|\bteams\b|webex", _I)
_PHONE = re.compile(r"tele-?conf|téléconf|telephone|téléphon|conference call|appel conférence", _I)
_IN_COURT = re.compile(r"held in court|a eu lieu en cour|in person|en personne", _I)
_JUDGE = re.compile(
    r"(?:(?:the )?hon(?:ou?rable|\.)?\s*,?\s*)?(?:mr\.?|madam|mrs\.?|madame|monsieur|mme|m\.)?\s*(?:le |la |l['’])?(?:associate |assistant |acting |deputy )*(?:chief )?(?:justice|juge(?: en chef)?(?: adjointe?)?|associate judge|juge adjointe?)\s+(?P<name>(?:de |de la |d['’]|du |le |la |st\.? |von |van |mac|mc)?[A-ZÀ-Ý][\w'’À-ÿ.-]*(?:[ -](?!at\b|on\b|dated\b)(?-i:[A-ZÀ-Ý])[\w'’À-ÿ.-]*){0,3})",
    _I,
)
_PROTHONOTARY = re.compile(r"(?P<name>(?-i:[A-ZÀ-Ý])[\w'’À-ÿ.-]+(?:\s+(?-i:[A-ZÀ-Ý])[\w'’À-ÿ.-]*){0,3}?)\s*,?\s*(?:esq\.?,?\s*)?(?:(?:associate|assistant)\s+(?:senior\s+)?)?(?:prothonotary|protonotaire|associate judge|juge adjointe?)", _I)
_ASSOCIATE_JUDGE = re.compile(r"associate judge|juge adjointe?(?! en chef)|prothonotary|protonotaire", _I)
_JUDGE_TAIL = re.compile(r"\s+(?:at|on|dated|matter|affaire|à|le|en|sans|avec|without|with|language|langue|before|directing|and|et|result|résultat|regarding|concernant|A\.?C\.?J\.?|J\.?A?\.?|C\.?J\.?|acting|for|the|granting|dismissing|filed|the|decision|order)\b.*$", _I)
_REMOVAL_DATE = re.compile(rf"(?:remov|deport|renvoi|expuls)(?:(?!hear|returnable|heard|audition|dated|order of (?:the )?(?:hon|mr|madam|justice|court)|motion (?:is|be|will))[^\n]){{0,110}}?({DATE})|(?:stay|sursis)[^\n]{{0,60}}?(?:scheduled|set for|prévue?)(?:(?!hear)[^\n]){{0,30}}?({DATE})", _I)
_COUNTRIES = (
    "Afghanistan|Albania|Algeria|Angola|Antigua|Argentina|Armenia|Australia|Azerbaijan|Bahamas|Bangladesh|Barbados|Belarus|Belgium|Belize|Benin|Bolivia|Bosnia|Botswana|Brazil|Bulgaria|Burkina Faso|Burundi|"
    "Cambodia|Cameroon|Chad|Chile|China|Colombia|Congo|Costa Rica|Croatia|Cuba|Cyprus|Czech Republic|Czechoslovakia|Djibouti|Dominica|Dominican Republic|DRC|Ecuador|Egypt|El Salvador|Eritrea|Estonia|Ethiopia|"
    "Fiji|France|Gabon|Gambia|Georgia|Germany|Ghana|Greece|Grenada|Guatemala|Guinea|Guyana|Haiti|Honduras|Hong Kong|Hungary|India|Indonesia|Iran|Iraq|Ireland|Israel|Italy|Ivory Coast|Jamaica|Japan|Jordan|"
    "Kazakhstan|Kenya|Kosovo|Kuwait|Kyrgyzstan|Laos|Latvia|Lebanon|Lesotho|Liberia|Libya|Lithuania|Macedonia|Malawi|Malaysia|Mali|Mauritania|Mauritius|Mexico|Moldova|Mongolia|Montenegro|Morocco|Mozambique|Myanmar|"
    "Namibia|Nepal|Netherlands|New Zealand|Nicaragua|Nigeria|Niger|Norway|Pakistan|Palestine|Panama|Paraguay|Peru|Philippines|Poland|Portugal|Romania|Russia|Rwanda|Saudi Arabia|Senegal|Serbia|Sierra Leone|"
    "Singapore|Slovakia|Slovenia|Somalia|South Africa|South Korea|South Sudan|Spain|Sri Lanka|St\\.? Lucia|St\\.? Vincent|Sudan|Swaziland|Sweden|Switzerland|Syria|Taiwan|Tajikistan|Tanzania|Thailand|Togo|Trinidad|"
    "Tunisia|Turkey|Turkmenistan|Uganda|Ukraine|United Arab Emirates|United Kingdom|United States|Uruguay|Uzbekistan|Venezuela|Vietnam|Yemen|Yugoslavia|Zambia|Zimbabwe|Korea|England|U\\.?S\\.?A\\.?|U\\.?K\\.?"
)
_COUNTRY = re.compile(rf"\b({_COUNTRIES})\b", _I)
_COUNTRIES_FR = {
    "algérie": "Algeria", "algerie": "Algeria", "arménie": "Armenia", "brésil": "Brazil", "cameroun": "Cameroon", "chili": "Chile", "chine": "China", "colombie": "Colombia", "égypte": "Egypt", "équateur": "Ecuador",
    "espagne": "Spain", "états-unis": "United States", "etats-unis": "United States", "éthiopie": "Ethiopia", "guinée": "Guinea", "haïti": "Haiti", "hongrie": "Hungary", "inde": "India", "israël": "Israel", "italie": "Italy",
    "jamaïque": "Jamaica", "liban": "Lebanon", "maroc": "Morocco", "mexique": "Mexico", "pérou": "Peru", "perou": "Peru", "philippines": "Philippines", "pologne": "Poland", "rdc": "DRC", "république dominicaine": "Dominican Republic",
    "roumanie": "Romania", "russie": "Russia", "sénégal": "Senegal", "senegal": "Senegal", "tchad": "Chad", "tunisie": "Tunisia", "turquie": "Turkey", "ukraine": "Ukraine", "grenade": "Grenada", "guinée-conakry": "Guinea",
    "bangladesh": "Bangladesh", "côte d'ivoire": "Ivory Coast", "cote d'ivoire": "Ivory Coast", "mauritanie": "Mauritania", "jordanie": "Jordan", "moldavie": "Moldova", "bélarus": "Belarus", "barbade": "Barbados",
}
_COUNTRY_FR = re.compile(r"(?<!\w)(" + "|".join(sorted((re.escape(name) for name in _COUNTRIES_FR), key=len, reverse=True)) + r")(?!\w)", _I)
_TARIFF = re.compile(r"\$\s?(\d{1,3}(?:[.,]\d{2})?)")
_REASONS_FLAG = re.compile(r"(?:written reasons|motifs écrits)\s+(?P<no>not |non )?(?:received|re[çc]us)", _I)


def _judge(text: str) -> dict[str, str] | None:
    head = text[:420]
    match = _PROTHONOTARY.search(head) if re.search(r"prothonotary|protonotaire", head, _I) else None
    match = match or _JUDGE.search(head)
    if not match:
        return None
    name = _JUDGE_TAIL.sub("", match["name"]).strip(" .,;:-")
    name = re.sub(r"^(?:by|of the court|the court|la cour|par|before|judge|juge)\s+", "", name, flags=_I)
    if len(name) < 3 or re.fullmatch(r"(?:court|cour|the|judge|juge|and|en chef|adjointe?)", name, _I):
        return None
    if name[0].islower():
        return None  # "the presiding judge", "le juge qui préside"
    if name.isupper():
        name = name.title()
    return {"name": name, "office": "associate_judge" if _ASSOCIATE_JUDGE.search(head) else "judge"}


def _hearing(text: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    head = _HEARING_HEAD.search(text)
    if head:
        result["place"] = head["place"].strip(" ,;:-")
        result["date"] = parse_date(head["date"])
    language = re.search(r"\b(?:language|langue)\s*:\s*([EFB])\b", text, _I)
    if language:
        result["language"] = {"E": "english", "F": "french", "B": "both"}[language.group(1).upper()]
    result["mode"] = "video" if _VIDEO.search(text) else "telephone" if _PHONE.search(text) else "in_court" if _IN_COURT.search(text) else None
    # "1.5h" is an hour and a half; "1.13h" can be read two ways, so it is left out.
    decimal = re.search(r"(?:total duration|durée totale)\s*:\s*(\d+)\.(\d{1,2})\s*h", text, _I)
    if decimal and decimal[2] in {"0", "5", "25", "50", "75"}:
        result["minutes"] = int(float(f"{decimal[1]}.{decimal[2]}") * 60)
    total = None if decimal else _DURATION.search(text)
    minutes = 0
    if total and any(total.groups()):
        minutes = int(total.group(1) or 0) * 1440 + int(total.group(2) or 0) * 60 + int(total.group(3) or 0)
    if not minutes:
        spans = _SPAN.findall(text)
        for start_h, start_m, end_h, end_m in spans[:1]:
            start, end = int(start_h) * 60 + int(start_m), int(end_h) * 60 + int(end_m)
            minutes = end - start if end >= start else end + 720 - start  # afternoon times are often on a 12-hour clock
    if 0 < minutes <= 60 * 60:
        result["minutes"] = minutes
    return {key: value for key, value in result.items() if value is not None}


def _removal(text: str) -> dict[str, str] | None:
    text = re.sub(rf"^(.{{0,80}}?)\\bdated {DATE}", r"\1", text, count=1, flags=_I)  # the letter's own date
    stay = re.search(r"\bstay\b|sursis|\bremoval|\bremove(?:d)? (?:the applicant|him|her|them|from canada|to )|deport|expuls|(?:mesure|date|ordre) de renvoi", text, _I)
    if not stay:
        return None
    body = re.split(r"\b(?:filed on|déposée?(?:\(e\))? le|received on|reçue? le|placed on file|placée? au dossier|with proof of service|avec preuve de signification)\b", text, maxsplit=1, flags=_I)[0]
    body = body[max(0, stay.start() - 5):]
    result: dict[str, str] = {}
    when = _REMOVAL_DATE.search(body)
    if when and not re.search(r"(?:order|decision|mesure)[^\n]{0,25}?(?:dated|of|rendered|made|issued|du|en date)\s*$", body[when.start():when.end()].replace(when.group(1) or when.group(2), "")[-40:], _I):
        parsed = parse_date(when.group(1) or when.group(2))
        if parsed:
            result["date"] = parsed
    country = _COUNTRY.search(body)
    if country:
        name = country.group(1)
        short = name.replace(".", "").upper()
        result["to"] = {"USA": "United States", "US": "United States", "UK": "United Kingdom", "DRC": "DRC"}.get(short, name.title() if name.islower() or name.isupper() else name)
    else:
        french = _COUNTRY_FR.search(body)
        if french:
            result["to"] = _COUNTRIES_FR[french.group(1).casefold()]
    return result or None


# ---------------------------------------------------------------------------
# One entry
# ---------------------------------------------------------------------------

_COURT_KINDS = {"order", "judgment", "reasons", "directions", "hearing", "order_time_place"}
_OTHER_SIDE = {"applicant": "respondent", "respondent": "applicant"}
_SERVED_ON = re.compile(r"(?:proof|indication|confirmation|acceptance) of service (?:up)?on\s+(.{0,40})|(?:preuve|indication) de signification à\s+(.{0,40})|service (?:up)?on\s+(.{0,40})|confirming service[^\n]{0,160}?\s(?:up)?on (?:the )?(.{0,40})|attestant la signification[^\n]{0,160}?\s(?:à|au) (.{0,40})", _I)
_IN_MOTION = re.compile(r"contained within a motion|in support of (?:the )?(?:notice of |stay |informal )*motion|(?:in opposition|in response|in reply) to (?:the )?(?:\w+ )?(?:\S+ )?motion|contenue?s? dans un dossier de requête|(?:à l['’]appui|à l['’]encontre|en réponse) (?:de|à) (?:la |l['’]avis de )?requête", _I)
_DEFAULT_BY = {"appearance": "respondent", "application": "applicant", "application_record": "applicant", "respondent_record": "respondent"}


def read_entry(text: str, entry_date: str | date | None = None) -> dict[str, Any]:
    """Read one docket entry. ``entry_date`` is the Registry's own date for it, used when the text gives none."""
    text = " ".join((text or "").split())
    recorded = entry_date.isoformat() if isinstance(entry_date, date) else entry_date
    if _CANCELLED.search(text):
        return {"kind": "cancelled", "group": "registry", "date": recorded}
    kind, group, copy = _kind(text)
    entry: dict[str, Any] = {"kind": kind, "group": group}
    if _FINAL_PREFIX.match(text):
        entry["final"] = True  # the Registry's own mark for the decision that ends the file
    if copy:
        entry["copy"] = copy
    if len(_FRENCH.findall(text[:300])) > len(_ENGLISH.findall(text[:300])):
        entry["language"] = "french"

    dates: dict[str, str] = {}
    for name, pattern in (("made", _MADE), ("filed", _FILED), ("received", _RECEIVED), ("served", _SERVED), ("placed", _PLACED), *((("sent", _SENT),) if kind == "tribunal_record" else ())):
        matches = list(pattern.finditer(text))
        if not matches:
            continue
        # "Letter ... on the application filed on (date) received on (date)": the Registry's own dates close the entry.
        value = parse_date(matches[0 if name == "made" else -1].group(1))
        if value:
            dates[name] = value
    hearing = _hearing(text) if kind == "hearing" else None
    if hearing and hearing.get("date"):
        dates["made"] = hearing["date"]
    if dates:
        entry["dates"] = dates
    order = ("made", "filed", "received", "placed") if group == "court" else ("filed", "received", "placed", "made")
    entry["date"] = next((dates[name] for name in order if name in dates), None) or recorded

    if group == "court":
        entry["by"] = "court"
        judge = _judge(text)
        if judge:
            entry["judge"] = judge
    elif group == "tribunal":
        entry["by"] = "tribunal"
    else:
        behalf = _ON_BEHALF.search(text) if group == "party" or kind == "other" else None
        sender = _LETTER_FROM.search(text) if kind in {"letter", "covering_letter"} else None
        by = _side(sender.group(1)) if sender else None
        if kind == "letter" and not sender and _LETTER_TO.search(text):
            by, entry["group"], group = "registry", "registry", "registry"
        by = by or (_side(behalf.group(1)) if behalf else None)
        if by is None and group == "party":
            by = _side(text[:70]) if kind not in {"proof_of_service", "motion", "application", "appearance"} else None
        if by is None and group == "party" and kind != "appearance":
            served = _SERVED_ON.search(text)
            by = _OTHER_SIDE.get(_side(next((part for part in served.groups() if part), "")) or "") if served else None
            if by and kind == "proof_of_service" and re.search(r"registry|r(?:ule|\.)? ?133|greffe", text, _I):
                by = "registry"
        by = by or _DEFAULT_BY.get(kind) or ("registry" if group == "registry" else None)
        if by:
            entry["by"] = by

    documents = _documents(text)
    if documents:
        entry["docs"] = documents
    cited = _documents(text, (_ENTRY_NUMBER,))
    if cited:
        entry["cites_entries"] = cited
    files = sorted({match.group(0) for match in _COURT_FILE.finditer(text)})
    if files:
        entry["files"] = files

    if kind in _COURT_KINDS:
        rulings = _rulings(text, kind)
        if kind == "order" and not entry.get("final") and (_PRODUCE.search(text) or _FIXES_HEARING.search(text)):
            for item in rulings:
                if item["on"] == "judicial_review" and item["result"] == "granted":
                    item["on"] = "leave"  # "granting judicial review" with a hearing date to come is the leave order
        if kind == "directions":
            for item in rulings:
                if item["on"] == "leave":
                    item["on"] = "unnamed"  # leave to file a paper: the leave decision itself is always an order
        if rulings:
            entry["rulings"] = rulings
        if kind == "order" and not entry.get("final") and _PRODUCE.search(text) and not any(item["on"] in {"leave", "extension_and_leave"} for item in rulings):
            # Since 2018 the Court often orders the tribunal's record before it decides on leave: a step of its own.
            entry["orders_record"] = True
        if kind in {"order", "judgment"} and re.search(r"\bon consent|by consent|consent motion|consent of (?:the |both |all )?part|consent judg|parties (?:have )?consent|de consentement|(?:du|avec le|sur) consentement", text, _I):
            entry["on_consent"] = True
        fixed = _NOW_HEARD.search(text) or _FIXES_HEARING.search(text)
        if fixed and kind != "hearing":
            sitting = {"date": parse_date(fixed["date"]), "place": fixed["place"], "time": (fixed["time"] or "").replace("h", ":") or None}
            entry["sets_hearing"] = {key: value for key, value in sitting.items() if value}
        if kind == "directions" and "sets_hearing" not in entry:
            sitting_on = _MOTION_HEARING.search(text)
            when = parse_date(sitting_on.group(1)) if sitting_on else None
            if when and when >= (entry.get("date") or when):
                entry["sets_hearing"] = {"date": when}
        if kind != "hearing":
            deadlines = _deadlines(text, entry.get("date"))
            if deadlines:
                entry["deadlines"] = deadlines
            if _PAPER.search(text):
                entry["on_paper"] = True
            elif _HEARD.search(text):
                entry["on_paper"] = False
    if hearing:
        entry["hearing"] = hearing
    if kind in {"motion", "order", "letter", "hearing", "directions", "memo_to_file"}:
        removal = _removal(text)
        if removal:
            entry["removal"] = removal
    if group == "party" and kind not in {"motion", "motion_record", "motion_record_response"} and _IN_MOTION.search(text):
        entry["in_motion"] = True
    if kind == "consent" and re.search(r"judg(?:e)?ment|judicial review|jugement|contr[ôo]le judiciaire", text, _I):
        entry["consent_to"] = "judgment"
    if kind in {"order", "judgment", "reasons"} and re.match(r"\W*(?:\([^)]*\)\s*)?(?:amended|corrected|modifiée?)\b|\W*(?:ordonnance|jugement) (?:modifiée?|corrigée?)", text, _I):
        entry["amended"] = True
    if kind == "discontinuance" and re.search(r"partial|partiel|\bmotion\b|requ[êe]te\b|as (?:to|against)|only", text, _I) and not re.search(r"wholly|en totalité|entièrement", text, _I):
        entry["partial"] = True
    if kind == "motion":
        relief = re.search(r"\b(?:for|pour|seeking|visant|requesting)\s+(?:an? order (?:for|to|that)?\s*)?(.{3,300})", text, _I)
        entry["asks"] = _subject(relief.group(1) if relief else text, "motion")
        if entry["asks"] == "motion" and re.search(r"\bcorrig|\bcorrect", text, _I):
            entry["asks"] = "amendment"
        if re.search(r"\bin writing\b|par écrit", text, _I):
            entry["in_writing"] = True
    if kind == "application":
        opening = text[:200]
        if re.search(r"\bleave\b|autorisation", opening, _I):
            entry["track"] = "leave"
        elif re.search(r"statement of claim|déclaration", opening, _I):
            entry["track"] = "action"
        elif re.search(r"notice of application|avis de demande|originating|judicial review|contr[ôo]le judiciaire", opening, _I):
            entry["track"] = "review_without_leave"  # visa officers' decisions, before 28 June 2002
        flag = _REASONS_FLAG.search(text)
        if flag:
            entry["reasons_received"] = not flag["no"]
        fee = _TARIFF.search(text)
        if fee:
            entry["fee"] = fee.group(1)
        if re.search(r"extension of time|prorogation", text, _I):
            entry["asks"] = "extension_of_time"
    says = _says(text, kind)
    if says:
        entry["says"] = says
    positions = _positions(text, kind, entry.get("by"))
    if kind == "consent" and re.search(r"electronic|e-?service|e-?mail service|signification électronique|par voie électronique", text, _I):
        entry["consent_to"] = "electronic_service"
        positions = []
    if positions:
        entry["positions"] = positions
    if kind == "to_judge":
        # What the Registry sent to a judge: the leave application, a motion or a question.
        entry["sent_for"] = (
            "leave" if re.search(r"application for leave|demande d['’]autorisation|leave (?:disposition|application)|disposition of leave|no a['’`]?s|reply filed|final disposition|disposition finale", text, _I)
            else "motion" if re.search(r"motion|requ[êe]te|369|stay|sursis|informal", text, _I)
            else "direction" if re.search(r"direction|directive", text, _I)
            else "disposition" if re.search(r"disposition|décision", text, _I)
            else "unnamed"
        )
    return entry
