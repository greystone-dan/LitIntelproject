"""Known-answer tests for the metadata reader v2 (backend/ingest_v2/metadata.py). Each text is a short excerpt
shaped like a real decision of that court and period; names are invented."""

import pytest

from backend.ingest_v2 import chunk_decision
import re
from pathlib import Path

import backend.ingest_v2.metadata as metadata_module
from backend.ingest_v2.metadata import (
    check_metadata,
    doubtful_fields,
    find_dates,
    judge_name,
    read_metadata,
    split_judges,
    surname_key,
)

FC_EN = (
    "Smith v. Canada (Citizenship and Immigration)\nCourt (s) Database\nFederal Court Decisions\nDate\n2022-03-04\n"
    "Neutral citation\n2022 FC 301\nFile numbers\nIMM-1234-21\nDecision Content\n"
    "Date: 20220304\nDocket: IMM-1234-21\nCitation: 2022 FC 301\nOttawa, Ontario, March 4, 2022\n"
    "PRESENT: The Honourable Madam Justice Example\nBETWEEN:\nJOHN SMITH\nApplicant\nand\n"
    "THE MINISTER OF CITIZENSHIP AND IMMIGRATION\nRespondent\nJUDGMENT AND REASONS\n"
    "[1] This is an application for judicial review. A decision dated January 5, 2020 is under review.\n"
    "[2] The application is dismissed.\n"
    "JUDGMENT in IMM-1234-21\nTHIS COURT’S JUDGMENT is that:\n1. The application is dismissed.\n"
    "2. No question of general importance is certified.\n“Anne B. Example”\nJudge\n"
    "FEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET:\nIMM-1234-21\nSTYLE OF CAUSE:\n"
    "JOHN SMITH v THE MINISTER OF CITIZENSHIP AND IMMIGRATION\nPLACE OF HEARING:\nHELD BY VIDEOCONFERENCE\n"
    "DATE OF HEARING:\nFebruary 15, 2022\nJUDGMENT AND REASONS:\nEXAMPLE J.\nDATED:\nMarch 4, 2022\n"
    "APPEARANCES:\nJane Counsel\nFor The Applicant\nPaul Crown\nFor The Respondent\n"
    "SOLICITORS OF RECORD:\nCounsel Law Office\nToronto, Ontario\nFor The Applicant\n"
    "Attorney General of Canada\nToronto, Ontario\nFor The Respondent\n"
)

FC_FR = (
    "Tremblay c. Canada (Citoyenneté et Immigration)\nDecision Content\n"
    "Date : 20230612\nDossier : IMM-4321-22\nRéférence : 2023 CF 820\nOttawa (Ontario), le 12 juin 2023\n"
    "En présence de monsieur le juge Exemple\nENTRE :\nMARIE TREMBLAY\ndemanderesse\net\n"
    "LE MINISTRE DE LA CITOYENNETÉ ET DE L’IMMIGRATION\ndéfendeur\nJUGEMENT ET MOTIFS\n"
    "[1] La demanderesse sollicite le contrôle judiciaire.\n[2] La demande est rejetée.\n"
    "JUGEMENT dans le dossier IMM-4321-22\nLA COUR STATUE que :\nLa demande est rejetée.\n"
    "Aucune question n’est certifiée.\n« Luc Exemple »\nJuge\n"
    "COUR FÉDÉRALE\nAVOCATS INSCRITS AU DOSSIER\nDOSSIER :\nIMM-4321-22\nINTITULÉ :\n"
    "MARIE TREMBLAY c LE MINISTRE DE LA CITOYENNETÉ ET DE L’IMMIGRATION\nLIEU DE L’AUDIENCE :\n"
    "MONTRÉAL (QUÉBEC)\nDATE DE L’AUDIENCE :\nLE 30 MAI 2023\nJUGEMENT ET MOTIFS :\nLE JUGE EXEMPLE\n"
    "DATE DES MOTIFS :\nLE 12 JUIN 2023\nCOMPARUTIONS :\nMe Jean Avocat\nPour la demanderesse\n"
    "Me Anne Procureur\nPour le défendeur\n"
)

FCA_EN = (
    "Canada (Citizenship and Immigration) v. Jones\nDecision Content\n"
    "Date: 20190510\nDocket: A-200-18\nCitation: 2019 FCA 140\n"
    "CORAM:\nFIRST J.A.\nSECOND J.A.\nTHIRD J.A.\nBETWEEN:\n"
    "THE MINISTER OF CITIZENSHIP AND IMMIGRATION\nAppellant\nand\nMARY JONES\nRespondent\n"
    "Heard at Toronto, Ontario, on May 7, 2019.\nJudgment delivered at Ottawa, Ontario, on May 10, 2019.\n"
    "REASONS FOR JUDGMENT BY:\nSECOND J.A.\nCONCURRED IN BY:\nFIRST J.A.\nTHIRD J.A.\n"
    "Date: 20190510\nDocket: A-200-18\nCitation: 2019 FCA 140\nCORAM:\nFIRST J.A.\nSECOND J.A.\nTHIRD J.A.\n"
    "BETWEEN:\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\nAppellant\nand\nMARY JONES\nRespondent\n"
    "REASONS FOR JUDGMENT\nSECOND J.A.\n[1] This is an appeal.\n[2] I would allow the appeal.\n"
    "“B. Second”\nJ.A.\n“I agree.\nA. First J.A.”\n“I agree.\nC. Third J.A.”\n"
    "FEDERAL COURT OF APPEAL\nNAMES OF COUNSEL AND SOLICITORS OF RECORD\nDOCKET:\nA-200-18\n"
    "STYLE OF CAUSE:\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION v. MARY JONES\nPLACE OF HEARING:\n"
    "Toronto, Ontario\nDATE OF HEARING:\nMay 7, 2019\nREASONS FOR JUDGMENT BY:\nSECOND J.A.\n"
    "CONCURRED IN BY:\nFIRST J.A.\nTHIRD J.A.\nDATED:\nMay 10, 2019\n"
)

SCC_MODERN = (
    "Doe v. Canada (Citizenship and Immigration)\nCollection\nSupreme Court Judgments\nDate\n2015-11-27\n"
    "Neutral citation\n2015 SCC 99\nCase number\n35999\nJudges\nAlpha, Beta; Gamma, Delta\n"
    "On appeal from\nFederal Court of Appeal\nDecision Content\n"
    "SUPREME COURT OF CANADA\nCitation: Doe v. Canada (Citizenship and Immigration), 2015 SCC 99, [2015] 3 S.C.R. 900\n"
    "Appeal heard: April 16, 2015\nJudgment rendered: November 27, 2015\nDocket: 35999\n"
    "Between:\nJane Doe\nAppellant\nand\nMinister of Citizenship and Immigration\nRespondent\n"
    "Coram: Alpha C.J. and Beta, Gamma and Delta JJ.\n"
    "Reasons for Judgment:\n(paras. 1 to 60)\nReasons Concurring in the Result:\n(paras. 61 to 80)\n"
    "Beta J. (Alpha C.J. and Gamma J. concurring)\nDelta J.\n"
    "[1] Beta J. — The appeal concerns removal.\n[2] I would allow the appeal.\n"
)


RPD_FORM = (
    "RPD File No. / N° de dossier de la SPR : TB1-01234\nTB1-01235\nPrivate Proceeding / Huis clos\n"
    "Reasons and Decision ? Motifs et décision\nClaimant(s)\nXXXX XXXX\nXXXX XXXX XXXX\nDemandeur(e)(s) d'asile\n"
    "Date(s) of Hearing\nMay 1, 2012\nJune 5, 2012\nDate(s) de l'audience\nPlace of Hearing\nToronto, Ontario\n"
    "Lieu de l'audience\nDate of Decision\nJuly 20, 2012\nDate de la décision\nPanel\nA. B. Panelist\nTribunal\n"
    "Counsel for the Claimant(s)\nJane Counsel\nBarrister and Solicitor\n"
    "Conseil(s) du / de la / des demandeur(e)(s) d'asile\nTribunal Officer\nN/A\nAgent(e) de tribunal\n"
    "Designated Representative(s)\nXXXX XXXX\nReprésentant(e)(s) désigné(e)(s)\nCounsel for the Minister\nN/A\n"
    "Conseil du ministre\nREASONS FOR DECISION\n"
    "[1] XXXX XXXX, a citizen of Sri Lanka, claims refugee protection with her minor son.\n"
    "DETERMINATION\n[1.1] The panel determines that the claimants are not Convention refugees.\n[1.2] "
    + "The claimant described the events in her narrative and at the hearing. The panel reviewed the documents filed, the country conditions evidence and the submissions of counsel. " * 3
    + "\n[2] The panel quotes a case: the appellant there was a Convention refugee.\n"
    "CONCLUSION\n[3] The panel finds that the claimants are not Convention refugees. The claims are rejected.\n"
    "(signed)\n\"A. B. Panelist\"\nJuly 20, 2012\nDate\n"
)

RAD_FORM = (
    "RAD File / Dossier de la SAR : TC1-00456\nPrivate Proceeding / Huis clos\n"
    "Reasons and decision ? Motifs et décision\nPerson who is the subject of the appeal\nXXXX XXXX\n"
    "Personne en cause\nAppeal considered / heard at\nMontreal, QC\nAppel instruit / entendu à\n"
    "Date of decision\nMarch 29, 2021\nDate de la décision\nPanel\nMary Panelist\nTribunal\n"
    "Counsel for the person who is the subject of the appeal\nPaul Lawyer\nConseil de la personne en cause\n"
    "Designated representative\nN/A\nReprésentant(e) désigné(e)\nCounsel for the Minister\nAnne Crown\n"
    "Conseil du ministre\nREASONS FOR DECISION\nOVERVIEW\n"
    "[1] XXXX XXXX is a citizen of Georgia. The Refugee Protection Division rejected his claim.\n"
    "[1.1] For the reasons below, the appeal is allowed.\n[1.2] "
    + "The claimant described the events in her narrative and at the hearing. The panel reviewed the documents filed, the country conditions evidence and the submissions of counsel. " * 3
    + "\n[2] The appeal is allowed. I set aside the determination of the RPD and substitute my own determination "
    "that the Appellant is a Convention refugee.\n(signed)\nMary Panelist\n"
)


def test_rpd_cover_form_country_and_result():
    r = read_metadata(RPD_FORM, "RPD")
    assert r.values("docket") == ["TB1-01234", "TB1-01235"]
    assert r.values("hearing_date") == ["2012-05-01", "2012-06-05"]
    assert r.value("decision_date") == "2012-07-20"
    assert r.value("hearing_place") == "Toronto, Ontario"
    assert r.values("panel_member") == ["A. B. Panelist"]
    assert [(f.value, f.attrs["side"]) for f in r.all("counsel")] == [("Jane Counsel", "claimant")]
    assert r.value("minister_participated") == "no"
    assert r.value("designated_representative") == "yes"
    assert r.value("claimant_count") == "2"
    assert r.value("claimant_country") == "Sri Lanka"
    assert r.value("outcome") == "negative"  # the last result sentence, not the quoted case
    assert r.value("proceeding_type") == "refugee claim"
    assert r.value("days_hearing_to_decision") == "45"
    assert check_metadata(RPD_FORM, r, citation="TB1-01234", dataset_date="2012-07-20") == ("passed", [])


def test_rad_cover_form_and_result():
    r = read_metadata(RAD_FORM, "RAD")
    assert r.values("docket") == ["TC1-00456"]
    assert r.value("decision_date") == "2021-03-29"
    assert r.values("panel_member") == ["Mary Panelist"]
    assert r.value("hearing_place") == "Montreal, QC"
    sides = {(f.value, f.attrs["side"]) for f in r.all("counsel")}
    assert sides == {("Paul Lawyer", "claimant"), ("Anne Crown", "minister")}
    assert r.value("minister_participated") == "yes"
    assert r.value("claimant_country") == "Georgia"
    assert r.value("outcome") == "allowed"
    assert check_metadata(RAD_FORM, r, citation="TC1-00456", dataset_date="2021-03-29")[0] == "passed"


def _read(text, court):
    chunks = chunk_decision(text, court=court)
    parts = [(p.kind, p.start, p.end, p.title) for p in chunks.parts]
    return read_metadata(text, court, None, parts)


def test_dates_in_both_languages():
    assert [d[0] for d in find_dates("Ottawa, Ontario, March 4, 2022")] == ["2022-03-04"]
    assert [d[0] for d in find_dates("le 1er février 2019")] == ["2019-02-01"]
    assert [d[0] for d in find_dates("Date: 20220304")] == ["2022-03-04"]


def test_judge_names_and_keys():
    assert judge_name("The Honourable Madam Justice Example") == "Example"
    assert surname_key(judge_name("L’HEUREUX-DUBÉ J.")) == surname_key("L'Heureux‑Dubé")
    assert len(split_judges("Alpha C.J. and Beta, Gamma and Delta JJ.")) == 4


def test_fc_english_cover_signature_and_back_sheet():
    r = _read(FC_EN, "FC")
    assert r.value("neutral_citation") == "2022 FC 301"
    assert r.values("docket") == ["IMM-1234-21"]
    assert r.value("decision_date") == "2022-03-04"  # not the date quoted in paragraph 1
    assert r.value("author") == "Anne B. Example"  # back sheet "EXAMPLE J." and the signature agree: full name
    assert r.value("document_kind") == "judgment and reasons"
    assert [(f.value, f.attrs["role"]) for f in r.all("party")][0] == ("JOHN SMITH", "applicant")
    assert r.value("government_side") == "respondent"
    assert r.value("hearing_date") == "2022-02-15"
    assert r.value("hearing_mode") == "remote"
    assert r.value("days_hearing_to_decision") == "17"
    assert r.value("certified_question") == "none"
    assert r.value("file_class") == "IMM"
    sides = {(f.value, f.attrs.get("side")) for f in r.all("counsel")}
    assert ("Jane Counsel", "applicant") in sides and ("Paul Crown", "respondent") in sides
    assert check_metadata(FC_EN, r, citation="2022 FC 301", dataset_date="2022-03-04") == ("passed", [])


def test_every_located_fact_points_at_its_words():
    for text, court in ((FC_EN, "FC"), (FC_FR, "FC"), (FCA_EN, "FCA"), (SCC_MODERN, "SCC")):
        for f in _read(text, court).facts:
            if f.start is not None:
                assert 0 <= f.start < f.end <= len(text), f.name
    r = _read(FC_EN, "FC")
    docket = r.first("docket")
    assert FC_EN[docket.start : docket.end] == "IMM-1234-21"


def test_docket_printed_with_soft_hyphens():
    # 2018 FC 286 prints "Docket: T-222-17" with soft hyphens (U+00AD) in place of the hyphens.
    text = FC_EN.replace("IMM-1234-21", "T\u00ad222\u00ad17")
    r = _read(text, "FC")
    assert r.values("docket") == ["T-222-17"]
    assert r.values("back_docket") == ["T-222-17"]


def test_fc_french():
    r = _read(FC_FR, "FC")
    assert r.value("neutral_citation") == "2023 CF 820"  # as printed
    assert r.first("neutral_citation").attrs["court"] == "FC"
    assert r.value("decision_date") == "2023-06-12"
    assert r.value("author") == "Luc Exemple"
    assert r.value("hearing_date") == "2023-05-30"
    assert r.value("text_language") == "fr"
    assert r.value("certified_question") == "none"
    assert [f.attrs["role"] for f in r.all("party")] == ["applicant", "respondent"]


def test_fca_author_is_the_writer_not_the_first_panel_member():
    r = _read(FCA_EN, "FCA")
    assert r.values("panel_judge") == ["First", "Second", "Third"]
    assert r.value("author") == "Second"
    assert sorted(r.values("concurring_judge")) == ["First", "Third"]
    assert r.value("hearing_date") == "2019-05-07"
    assert r.value("decision_date") == "2019-05-10"
    assert r.values("docket") == ["A-200-18"]
    assert r.value("government_side") == "appellant"
    assert check_metadata(FCA_EN, r, citation="2019 FCA 140", dataset_date="2019-05-10")[0] == "passed"


def test_scc_modern_cover():
    r = _read(SCC_MODERN, "SCC")
    assert r.value("neutral_citation") == "2015 SCC 99"
    assert r.value("decision_date") == "2015-11-27"
    assert r.value("hearing_date") == "2015-04-16"
    assert r.values("docket") == ["35999"]
    assert r.values("panel_judge") == ["Alpha", "Beta", "Gamma", "Delta"]
    authors = {(f.value, f.attrs.get("type")) for f in r.all("author")}
    assert ("Beta", "majority") in authors and ("Delta", "concurring") in authors


def test_checks_flag_disagreements():
    r = _read(FC_EN, "FC")
    status, flags = check_metadata(FC_EN, r, citation="2022 FC 302", dataset_date="2022-03-05")
    assert status == "flagged"
    assert "citation:differs-from-dataset" in flags and "decision-date:differs-from-dataset" in flags


def test_other_courts_are_refused():
    with pytest.raises(ValueError):
        read_metadata("text", "IAD")


# --- version 1.1.0: fixes from the 2026-11-22 hand check ----------------------------------------------------------


def test_panel_lists_with_honorifics_footnotes_and_small_particles():
    def names(raw):
        return [judge_name(p if "J" in p else p + " J.") for p in split_judges(raw)]

    assert names("Sir W. J. Sample, Knt., C.J., and Strong, Fournier and Gwynne, JJ.") == ["W. J. Sample", "Strong", "Fournier", "Gwynne"]
    assert names("Sample C.J.* and Wilson,* La Forest and de Grandpré JJ.") == ["Sample", "Wilson", "La Forest", "de Grandpré"]
    assert names("Sample C.J.[1] And Martland And Hall JJ.") == ["Sample", "Martland", "Hall"]
    assert names("Davies and Brodeur JJ. and Sample C.J. ad hoc.") == ["Davies", "Brodeur", "Sample"]


SCC_REPORT = (
    "Decision Content\nSample v. Example Police, [1987] 2 S.C.R. 582\n"
    "Jerry Sample Appellant (Applicant)\nand\nThe Chief of Police for Example Respondent (Respondent)\nand\n"
    "The Attorney General of Canada Intervener\nindexed as: sample v. example police\nFile No.: 20090.\n"
    "1987: March 4; 1987: November 19.\nPresent: Dickson C.J. and Beetz, Estey, McIntyre and de Grandpré JJ.\n"
    "on appeal from the court of appeal for ontario\n"
)


def _scc_with(body: str):
    text = SCC_REPORT + body
    start = len(SCC_REPORT)
    return text, read_metadata(text, "SCC", parts=[("front_matter", 0, start, None), ("reasons", start, len(text), None)])


def test_scc_author_after_a_paragraph_number_and_parties_with_a_bracket_after_the_role():
    text, r = _scc_with("The judgment of the Court was delivered by\n1. Estey J.‑‑The appellant is a member of the force.\n")
    assert [(f.value, f.attrs["type"]) for f in r.all("author")] == [("Estey", "majority")]
    assert [(f.value, f.attrs["role"]) for f in r.all("party")] == [
        ("Jerry Sample", "appellant"), ("The Chief of Police for Example", "respondent"), ("The Attorney General of Canada", "intervener")]
    assert r.values("panel_judge")[-1] == "de Grandpré"
    assert check_metadata(text, r, dataset_date="1987-11-19")[0] == "passed"


def test_scc_the_chief_justice_and_a_stated_dissent():
    text, r = _scc_with(
        "The judgment of Dickson C.J. and Beetz and Estey JJ. was delivered by\nTHE CHIEF JUSTICE—The appeal fails.\n"
    )
    assert [(f.value, f.attrs["type"]) for f in r.all("author")] == [("Dickson", "majority")]
    _text, r = _scc_with("The judgment of McIntyre and de Grandpré JJ. (dissenting) was delivered by\nDE GRANDPRÉ J.—I would allow.\n")
    assert [(f.value, f.attrs["type"]) for f in r.all("author")] == [("de Grandpré", "dissenting")]


def test_scc_without_author_or_parties_is_flagged():
    text, r = _scc_with("Appeal dismissed with costs.\n")
    assert "missing:author" in check_metadata(text, r)[1]


def _back_sheet(appearances: str):
    text = FC_EN.split("APPEARANCES:")[0] + "APPEARANCES:\n" + appearances + "SOLICITORS OF RECORD:\nCounsel Law Office\nFor The Applicant\n"
    return text, read_metadata(text, "FC")


def test_counsel_side_printed_on_the_last_name_of_each_group():
    _text, r = _back_sheet("Mr. Adam One\nMr. Bert Two For the Applicant\nMs. Cara Three\nMs. Dora Four For the Respondent\n")
    assert [(f.value, f.attrs["side"]) for f in r.all("counsel")] == [
        ("Mr. Adam One", "applicant"), ("Mr. Bert Two", "applicant"), ("Ms. Cara Three", "respondent"), ("Ms. Dora Four", "respondent")]


def test_counsel_side_unclear_is_left_empty_and_flagged():
    text, r = _back_sheet("Mr. Adam One FOR THE APPLICANT\nMr. Bert Two\nMs. Cara Three FOR THE RESPONDENT\n")
    sides = {f.value: f.attrs["side"] for f in r.all("counsel")}
    assert sides == {"Mr. Adam One": "applicant", "Mr. Bert Two": "", "Ms. Cara Three": "respondent"}
    flags = check_metadata(text, r)[1]
    assert "counsel:side-uncertain" in flags and "counsel" in doubtful_fields(flags)


def test_counsel_lines_that_are_not_people_are_dropped():
    _text, r = _back_sheet("Ms. Wendy Anderson\n(416) 555-0100\nToronto, Ontario\nFor The Applicant\nN/A\nFor The Respondent\n")
    assert [(f.value, f.attrs["side"]) for f in r.all("counsel")] == [("Ms. Wendy Anderson", "applicant")]


RAD_FORM_FAMILY = (
    "Immigration and\nRefugee Board of Canada\nRefugee Appeal Division\n"
    "RAD File No. / No de dossier de la SAR : TB7- 04203/04/05\nPrivate Proceeding / Huis clos\n"
    "Reasons and decision ? Motifs et décision\nPerson(s) who is(are) the subject of the appeal\nXXXX XXXX XXXX XXXX XXXX XXXX\n"
    "Personne(s) en cause\nAppeal considered / heard at\nToronto, Ontario\nAppel instruit / entendu à\n"
    "Date of decision\nJuly 29. 2020\nDate de la décision\nPanel\nPat Sample\nTribunal\n"
    "REASONS FOR DECISION\n[1] XXXX and her children are citizens of Hungary. They appeal a decision of the Refugee Protection Division.\n"
    "[2] The appeal is dismissed.\n"
)


def test_tribunal_file_numbers_with_a_space_and_short_forms_give_the_claimant_count():
    r = read_metadata(RAD_FORM_FAMILY, "RAD")
    assert r.values("docket") == ["TB7-04203", "TB7-04204", "TB7-04205"]
    assert r.value("claimant_count") == "3"
    assert r.value("decision_date") == "2020-07-29"
    assert r.value("panel_member") == "Pat Sample"


def test_doubtful_fields_maps_flags_to_fields():
    assert doubtful_fields(["missing:party"]) == set()
    assert doubtful_fields(["claimant-count:more-name-lines-than-file-numbers", "decision-date:differs-from-dataset"]) == {
        "claimant_count", "decision_date", "days_hearing_to_decision"}


def test_counsel_joined_names_wrapped_labels_and_stray_words():
    text, r = _back_sheet(
        "Ms. Amy One and Bert Two\nFor The Applicant\n"
        "Mr. Carl Three For the Respondents, Bank of\nNova Scotia and Scotia Capital Inc.\nCO-COUNSEL\nCanada\nMr. H.B. Four, and\nFor The Respondent\n"
    )
    assert [(f.value, f.attrs["side"]) for f in r.all("counsel")] == [
        ("Ms. Amy One", "applicant"), ("Bert Two", "applicant"), ("Mr. Carl Three", "respondent"), ("Mr. H.B. Four", "respondent")]
    assert "counsel:unreadable-line" in check_metadata(text, r)[1]


def test_counsel_applicant_in_own_right_is_a_side_label():
    _text, r = _back_sheet("Mr. Adam One\nApplicant in own right\nMs. Cara Three\nRespondent\n")
    assert [(f.value, f.attrs["side"], f.attrs.get("self_represented") or "") for f in r.all("counsel")] == [
        ("Mr. Adam One", "applicant", "yes"), ("Ms. Cara Three", "respondent", "")]


def test_solicitors_on_the_record_ends_the_appearances():
    text = FC_EN.split("APPEARANCES:")[0] + "WRITTEN REPRESENTATIONS BY:\nAmy One FOR APPLICANT\nBert Two FOR RESPONDENT\nSOLICITORS ON THE RECORD:\nOne Law LLP FOR APPLICANT\nEdmonton, Alberta\n"
    r = read_metadata(text, "FC")
    assert [(f.value, f.attrs["side"]) for f in r.all("counsel")] == [("Amy One", "applicant"), ("Bert Two", "respondent")]
    assert "One Law LLP" in [f.value for f in r.all("solicitor")]


def test_tribunal_label_halves_are_not_counsel_and_country_is_trimmed():
    text = RAD_FORM.replace("Paul Lawyer\nConseil de la personne en cause", "Paul Lawyer\nConseil de la\npersonne en cause").replace(
        "is a citizen of Georgia. The", "is a citizen of Colombia and the claim of his wife is joined. The")
    r = read_metadata(text, "RAD")
    assert [f.value for f in r.all("counsel")] == ["Paul Lawyer", "Anne Crown"]
    assert r.value("claimant_country") == "Colombia"


def test_country_must_be_a_known_country():
    known = metadata_module.known_country
    assert known("the People's Republic of China") == "the People's Republic of China"
    assert known("Sri Lanka of Tamil") == "Sri Lanka"
    assert known("Brazil and the United States") == "Brazil and the United States"
    assert known("Trinidad and Tobago") == "Trinidad and Tobago"
    assert known("the Democratic Republic of the Congo") == "the Democratic Republic of the Congo"
    assert known("Guinea-Bissau") == "Guinea-Bissau"
    assert known("Tibet") is None and known("Hutu") is None
    text = RAD_FORM.replace("is a citizen of Georgia. The", "is a citizen of Tibet. The")
    r = read_metadata(text, "RAD")
    flags = check_metadata(text, r)[1]
    assert r.value("claimant_country") is None
    assert "country:not-a-known-country" in flags and "claimant_country" in doubtful_fields(flags)


def test_tribunal_heading_is_not_counsel():
    text = RAD_FORM.replace("Anne Crown\nConseil du ministre\n", "N/A\nConseil du ministre\nORAL REASONS FOR DECISION\n")
    assert [f.value for f in read_metadata(text, "RAD").all("counsel")] == ["Paul Lawyer"]


def test_back_sheet_is_found_when_the_cover_is_printed_again_after_it():
    cover = FC_EN.split("APPEARANCES:")[0]
    sheet = "APPEARANCES:\nAmy One\nFOR THE APPLICANT\nBert Two\nFOR THE RESPONDENT\nSOLICITORS OF RECORD:\nOne Law LLP\nFOR THE APPLICANT\n"
    text = cover + sheet + "Date: 20200102\nDocket: T-1-20\nBETWEEN:\nJOHN DOE\nApplicant\n"
    r = read_metadata(text, "FC")
    assert [(f.value, f.attrs["side"]) for f in r.all("counsel")] == [("Amy One", "applicant"), ("Bert Two", "respondent")]


def test_counsel_checks_for_joined_sheets_and_empty_headings():
    text, r = _back_sheet("Amy One\nFor The Applicant\nBert Two\nFor The Respondent\n")
    assert not [f for f in check_metadata(text, r)[1] if f.startswith("counsel:")]
    twice = text + "APPEARANCES:\nCara Three\nFor The Applicant\n"
    assert "counsel:more-than-one-back-sheet" in check_metadata(twice, read_metadata(twice, "FC"))[1]
    empty_text, empty = _back_sheet("N/A\nFor The Applicant\nN/A\nFor The Respondent\n")
    assert not empty.all("counsel") and "counsel:heading-without-names" in check_metadata(empty_text, empty)[1]


def test_counsel_between_two_side_labels_keeps_no_side():
    text, r = _back_sheet("Mr. Adam One FOR THE APPLICANT\nMr. Bert Two\nMs. Cara Three FOR THE RESPONDENTS\nMr. Dan Four\n")
    sides = {f.value: f.attrs["side"] for f in r.all("counsel")}
    assert sides["Mr. Adam One"] == "applicant" and sides["Mr. Bert Two"] == "" and sides["Ms. Cara Three"] == "respondent"
    assert "counsel:side-uncertain" in check_metadata(text, r)[1]


def test_party_names_drop_counterclaim_role_lines_and_rules():
    text = FC_EN.replace("BETWEEN:\n", "BETWEEN:\n_______________\n", 1)
    assert [f.value for f in read_metadata(text, "FC").all("party")] == [f.value for f in read_metadata(FC_EN, "FC").all("party")]
    first_role = re.search(r"\n(Applicants?|Plaintiffs?)\n", FC_EN)
    assert first_role
    with_counterclaim = FC_EN.replace(first_role.group(0), first_role.group(0) + "Defendants by Counterclaim\n", 1)
    assert [f.value for f in read_metadata(with_counterclaim, "FC").all("party")] == [f.value for f in read_metadata(FC_EN, "FC").all("party")]


def test_every_flag_the_reader_can_raise_names_its_field_or_is_listed_as_none():
    source = Path(metadata_module.__file__).read_text(encoding="utf-8")
    raised = set(re.findall(r"flags\.append\(f?\"([a-z_-]+:[a-z{}_.\-]*)", source))
    assert len(raised) > 20
    raised = {flag.replace("{f.name}", name) for flag in raised for name in ("author", "concurring_judge")}
    for flag in raised:
        covered = doubtful_fields([flag]) or flag.startswith(metadata_module._NO_FIELD_FLAGS)
        assert covered, flag


def test_back_sheet_surname_gives_way_to_the_full_signature_name():
    # 2001 to 2004 FC shape: no "PRESENT" line; the back sheet says "REASONS ... BY: EXAMPLE J."
    text = FC_EN.replace("PRESENT: The Honourable Madam Justice Example\n", "").replace(
        "JUDGMENT AND REASONS:\nEXAMPLE J.", "REASONS FOR ORDER AND ORDER BY:\nEXAMPLE J.")
    r = _read(text, "FC")
    assert r.value("author") == "Anne B. Example"
    other = _read(text.replace("“Anne B. Example”", "“Anne B. Other”"), "FC")
    assert other.value("author") == "Example"  # a different surname: the back sheet stands


def test_second_citizenship_is_kept_or_flagged():
    known = metadata_module.known_country
    assert known("Croatia and of Serbia") == "Croatia and of Serbia"
    text = RAD_FORM.replace("is a citizen of Georgia. The", "is a citizen of Haiti and the Turks and Caicos. The")
    r = read_metadata(text, "RAD")
    flags = check_metadata(text, r)[1]
    assert "country:second-citizenship-unread" in flags and "claimant_country" in doubtful_fields(flags)


KEYWORDS = "\nREFUGEE PROTECTION DIVISION / CREDIBILITY / MALE / %s / SRI LANKA\n"


def test_not_accepting_is_not_a_positive_result():
    # found on unseen decisions: "I do not accept the claimant would forget" was read as an accepted claim
    text = RPD_FORM.replace("[2] The panel quotes a case: the appellant there was a Convention refugee.\n",
                            "[2] These are the reasons I reject the refugee claim.\n").replace(
        "[3] The panel finds that the claimants are not Convention refugees. The claims are rejected.\n",
        "[3] His claim fails. I do not accept the claimant would forget such a core event.\n")
    r = read_metadata(text, "RPD")
    assert r.value("outcome") in (None, "negative")
    text = RPD_FORM.replace("The claims are rejected.", "The claims are rejected. The panel does not accept the claims of persecution.")
    assert read_metadata(text, "RPD").value("outcome") == "negative"


def test_keyword_line_with_both_results_is_mixed_and_a_differing_line_is_flagged():
    split = RPD_FORM + KEYWORDS % "POSITIVE / NERGATIVE"
    assert read_metadata(split, "RPD").value("outcome") == "mixed"
    text = RPD_FORM + KEYWORDS % "POSITIVE"  # the reasons reject the claims, the keyword line says positive
    r = read_metadata(text, "RPD")
    flags = check_metadata(text, r)[1]
    assert "outcome:keyword-differs-from-result-sentence" in flags and "outcome" in doubtful_fields(flags)
    agree = RPD_FORM + KEYWORDS % "NEGATIVE"
    r = read_metadata(agree, "RPD")
    assert r.value("outcome") == "negative" and not [f for f in check_metadata(agree, r)[1] if f.startswith("outcome")]


def test_opening_result_that_differs_from_the_closing_is_flagged():
    text = RAD_FORM.replace("OVERVIEW\n", "OVERVIEW\n[0] I dismiss the appeal of XXXX XXXX.\n")
    r = read_metadata(text, "RAD")
    assert "outcome:opening-differs-from-closing" in check_metadata(text, r)[1]
    asked = RAD_FORM.replace("OVERVIEW\n", "OVERVIEW\n[0] The Minister asked that the RAD dismiss the appeal.\n")
    assert not [f for f in check_metadata(asked, read_metadata(asked, "RAD"))[1] if f.startswith("outcome")]


def test_keyword_line_country_fills_and_cross_checks():
    none = RPD_FORM.replace("a citizen of Sri Lanka, claims", "claims") + KEYWORDS % "NEGATIVE"
    r = read_metadata(none, "RPD")
    assert r.value("claimant_country") == "Sri Lanka" and r.first("claimant_country").rule == "tribunal:keyword-line"
    other = RPD_FORM.replace("a citizen of Sri Lanka, claims", "whose spouse is a citizen of Portugal, claims") + KEYWORDS % "NEGATIVE"
    flags = check_metadata(other, read_metadata(other, "RPD"))[1]
    assert "country:differs-from-keyword-line" in flags and "claimant_country" in doubtful_fields(flags)
    same = RPD_FORM + KEYWORDS % "NEGATIVE"
    assert not [f for f in check_metadata(same, read_metadata(same, "RPD"))[1] if f.startswith("country")]


def test_rad_counsel_label_wordings_and_label_without_name():
    for label in ("Counsel for the person who is\nthe subject of the appeal", "Counsel for the persons who is/are the subject of the appeal",
                  "Counsel for the person who is|are the subject of the appeal", "Counsel for the respondent"):
        text = RAD_FORM.replace("Counsel for the person who is the subject of the appeal", label)
        r = read_metadata(text, "RAD")
        assert ("Paul Lawyer", "claimant") in {(f.value, f.attrs.get("side")) for f in r.all("counsel")}, label
    text = RAD_FORM.replace("Paul Lawyer\n", "paul lawyer & cie\n")
    flags = check_metadata(text, read_metadata(text, "RAD"))[1]
    assert "counsel:label-without-name" in flags and "counsel" in doubtful_fields(flags)


def test_appearance_lines_that_are_not_counsel_and_names_without_a_side():
    def counsel(text):
        r = _read(text, "FC")
        return [(f.value, f.attrs.get("side")) for f in r.all("counsel")], check_metadata(text, r)[1]

    base = "APPEARANCES:\nJane Counsel\nFor The Applicant\nPaul Crown\nFor The Respondent\n"
    got, _ = counsel(FC_EN.replace(base, "APPEARANCES:\nJane Counsel\nFor The Applicant\nACME BRANDS CO.\nNot present\nFor The Respondent\n"))
    assert got == [("Jane Counsel", "applicant")]
    got, _ = counsel(FC_EN.replace(base, "APPEARANCES:\nJane Counsel\nFor The Applicant\nKaren Gainer, QC\nFor The Respondent\n"))
    assert ("Karen Gainer, QC", "respondent") in got
    got, flags = counsel(FC_EN.replace(base, "APPEARANCES:\nJohn Smith\nThe Applicant, on his own behalf\nPaul Crown\nFor The Respondent\n"))
    assert ("Paul Crown", "respondent") in got and "counsel:side-uncertain" not in flags
    got, flags = counsel(FC_EN.replace(base, base + "Peter Extra\nJUDGMENT DEBTOR OF SOME KIND\n"))
    assert "counsel:side-uncertain" in flags  # a name under a label the reader does not know


def test_heading_of_a_second_joined_file_is_not_a_party_name():
    text = FCA_EN.replace("MARY JONES\nRespondent\n", "MARY JONES\nRespondent\nBETWEEN: Docket: A-201-18\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\nAppellant\nand\nJOHN JONES\nRespondent\n", 1)
    names = [f.value for f in _read(text, "FCA").all("party")]
    assert "JOHN JONES" in names and not [n for n in names if "BETWEEN" in n.upper() or "DOCKET" in n.upper()]


def test_na_closes_a_counsel_label_and_a_heading_is_not_a_name():
    # found on unseen decisions: "Counsel for the Minister / n/a" and then "SUMMARY OF ALLEGATIONS" stored as counsel
    text = RPD_FORM.replace("N/A\nConseil du ministre\nREASONS FOR DECISION\n", "n/a\nConseil du ministre\n").replace(
        "[2] The panel quotes", "SUMMARY OF ALLEGATIONS\nJohn Later\n[2] The panel quotes")
    r = read_metadata(text, "RPD")
    assert [f.value for f in r.all("counsel")] == ["Jane Counsel"] and r.value("minister_participated") == "no"
    text = RPD_FORM.replace("N/A\nConseil du ministre\nREASONS FOR DECISION\n", "SUMMARY OF ALLEGATIONS\n")
    assert [f.value for f in read_metadata(text, "RPD").all("counsel")] == ["Jane Counsel"]


def test_member_initial_m_is_kept_and_monsieur_is_dropped():
    assert read_metadata(RPD_FORM.replace("A. B. Panelist\nTribunal", "M. Panelist\nTribunal"), "RPD").value("panel_member") == "M. Panelist"
    assert read_metadata(RPD_FORM.replace("A. B. Panelist\nTribunal", "M. Jean Panelist\nTribunal"), "RPD").value("panel_member") == "Jean Panelist"


def test_application_to_vacate_is_read_from_the_opening_paragraph():
    text = RPD_FORM.replace("[1] XXXX XXXX, a citizen of Sri Lanka, claims refugee protection with her minor son.",
                            "[1] The Minister asks the tribunal, under section 109 of the IRPA, to vacate the decision granting refugee status to XXXX, a citizen of Sri Lanka.")
    assert read_metadata(text, "RPD").value("proceeding_type") == "vacation"
    assert read_metadata(RPD_FORM, "RPD").value("proceeding_type") == "refugee claim"


def test_citizenship_that_is_not_the_country_of_the_claim_is_flagged():
    text = RPD_FORM.replace("claims refugee protection with her minor son.", "a country against which she has not made a refugee claim. She fears return to Tibet.")
    r = read_metadata(text, "RPD")
    flags = check_metadata(text, r)[1]
    assert "country:not-the-country-of-the-claim" in flags and "claimant_country" in doubtful_fields(flags)
    assert "country:not-the-country-of-the-claim" not in check_metadata(RPD_FORM, read_metadata(RPD_FORM, "RPD"))[1]


def test_counsel_qc_without_a_comma_is_a_person_and_a_town_is_not():
    _text, r = _back_sheet("Brian Casey QC\nFor The Applicant\nBaie Comeau QC\nMs. Dora Four\nFor The Respondent\n")
    assert [f.value for f in r.all("counsel")] == ["Brian Casey QC", "Ms. Dora Four"]


def test_third_party_role_line_is_not_part_of_a_party_name():
    text = FCA_EN.replace("MARY JONES\nRespondent\n", "MARY JONES\nThird Party Defendants / Respondent\n")
    assert [(f.value, f.attrs["role"]) for f in read_metadata(text, "FCA").all("party")] == [
        (f.value, f.attrs["role"]) for f in read_metadata(FCA_EN, "FCA").all("party")]


def test_scc_judgment_rendered_by():
    text, r = _scc_with("The judgment of the Court was rendered by\nEstey J.—The appellant is a member of the force.\n")
    assert [(f.value, f.attrs["type"]) for f in r.all("author")] == [("Estey", "majority")]
    assert "author:list-may-be-incomplete" not in check_metadata(text, r)[1]


def test_result_stated_in_one_place_is_in_doubt_and_neither_of_the_claimants_is_negative():
    once = RAD_FORM.replace("[1.1] For the reasons below, the appeal is allowed.\n", "")
    r = read_metadata(once, "RAD")
    flags = check_metadata(once, r)[1]
    assert r.value("outcome") == "allowed" and "outcome:stated-in-one-place" in flags and "outcome" in doubtful_fields(flags)
    assert read_metadata(RAD_FORM, "RAD").first("outcome").attrs["places"] == "2"
    # found on unseen decisions: stored positive
    text = RPD_FORM.replace("[1.1] The panel determines that the claimants are not Convention refugees.\n", "").replace(
        "[3] The panel finds that the claimants are not Convention refugees. The claims are rejected.\n",
        "[3] I conclude that neither of the claimants is a Convention refugee. Therefore I am rejecting the claims.\n")
    assert read_metadata(text, "RPD").value("outcome") == "negative"


def test_no_counsel_identified_is_not_a_name():
    text = RPD_FORM.replace("Jane Counsel\nBarrister and Solicitor\n", "No Counsel Identified\n")
    r = read_metadata(text, "RPD")
    assert not r.all("counsel") and r.value("claimant_represented") == "no"


def test_party_who_appears_for_himself_is_not_counsel_and_a_role_word_inside_a_name_is_kept():
    _text, r = _back_sheet("John Smith for the applicant\nMs. Dora Four for the respondent\n")
    assert [f.value for f in r.all("counsel")] == ["Ms. Dora Four"] and r.value("self_represented") == "applicant"
    text = FC_EN.replace("JOHN SMITH\nApplicant\n", "JOHN SMITH and all persons unknown to the Plaintiffs\nwho occupy the land\nApplicant\n", 1)
    parties = [(f.value, f.attrs["role"]) for f in read_metadata(text, "FC").all("party")]
    assert parties[0] == ("JOHN SMITH and all persons unknown to the Plaintiffs who occupy the land", "applicant")


def test_a_request_or_a_quoted_rule_is_not_the_result_and_an_opposite_statement_puts_it_in_doubt():
    # found on unseen decisions: a quoted court passage after the real result was stored as "allowed"
    dismissed = RAD_FORM.replace("[1.1] For the reasons below, the appeal is allowed.\n", "[1.1] The RAD confirms the determination of the RPD and dismisses the appeal.\n").replace(
        "[2] The appeal is allowed. I set aside the determination of the RPD and substitute my own determination that the Appellant is a Convention refugee.\n",
        "[2] The Appellant asks the RAD to set aside the determination of the RPD. Where its assessment departs from that of the RPD, "
        "the RAD must substitute its own decision.\n[3] Accordingly, the Appellant's appeal fails.\n")
    r = read_metadata(dismissed, "RAD")
    assert r.value("outcome") == "dismissed" and r.first("outcome").attrs["opposite"] == "0"
    assert not [f for f in check_metadata(dismissed, r)[1] if f.startswith("outcome")]
    # a plain statement of the other result anywhere in the reasons: kept, and in doubt
    both = RAD_FORM.replace("[1.1] For the reasons below, the appeal is allowed.\n", "[1.1] For the reasons below, the appeal is allowed.\n[1.15] With respect to the minor appellant, the appeal is dismissed.\n")
    r = read_metadata(both, "RAD")
    flags = check_metadata(both, r)[1]
    assert r.value("outcome") == "allowed" and "outcome:other-result-also-stated" in flags and "outcome" in doubtful_fields(flags)
    # an allegation is not a result
    alleged = RPD_FORM.replace("[1.1] The panel", "[1.05] She alleges that she is a Convention refugee because of her political opinion.\n[1.1] The panel")
    r = read_metadata(alleged, "RPD")
    assert r.value("outcome") == "negative" and not [f for f in check_metadata(alleged, r)[1] if f.startswith("outcome")]


def test_application_to_reopen_gives_its_own_result_and_a_partial_result_is_in_doubt():
    # found by comparing with the existing dataset: the recited earlier decision was stored as the result
    reopen = RAD_FORM.replace("[1.1] For the reasons below, the appeal is allowed.\n", "[1.1] The applicant asks that the RAD reopen his appeal, which was dismissed for lack of perfection. The RAD dismissed the appeal on January 15, 2016.\n").replace(
        "[2] The appeal is allowed. I set aside the determination of the RPD and substitute my own determination that the Appellant is a Convention refugee.\n",
        "[2] There was no breach of natural justice. The application to reopen is denied.\n[3] This application is denied.\n")
    r = read_metadata(reopen, "RAD")
    assert r.value("proceeding_type") == "reopening" and r.value("outcome") == "dismissed" and r.first("outcome").rule == "tribunal:application-result"
    allowed = reopen.replace("The application to reopen is denied.\n[3] This application is denied.", "The application to reopen is allowed.\n[3] This application is allowed.")
    assert read_metadata(allowed, "RAD").value("outcome") == "allowed"
    # "allowed in part": kept, and in doubt
    part = RAD_FORM.replace("[2] The appeal is allowed. I set", "[2] The appeal is allowed in part. I set")
    r = read_metadata(part, "RAD")
    flags = check_metadata(part, r)[1]
    assert "outcome:partial-result-wording" in flags and "outcome" in doubtful_fields(flags)
    assert not [f for f in check_metadata(RAD_FORM, read_metadata(RAD_FORM, "RAD"))[1] if f.startswith("outcome")]


def test_scc_a_dissent_named_in_the_headnote_and_a_missing_side_are_flagged():
    # found on unseen decisions: a dissent that starts in the middle of a line was left out with no flag
    head = "Held (McIntyre J. dissenting): The appeal should be dismissed.\n"
    body = "The judgment of Dickson C.J. and Beetz and Estey JJ. was delivered by\nTHE CHIEF JUSTICE—The appeal fails. I would dismiss. McINTYRE J. (dissenting):—I would allow.\n"
    text = SCC_REPORT + head + body
    front = len(SCC_REPORT + head)
    r = read_metadata(text, "SCC", parts=[("front_matter", 0, front, None), ("reasons", front, len(text), None)])
    flags = check_metadata(text, r, dataset_date="1987-11-19")[1]
    assert [f.value for f in r.all("author")] == ["Dickson"]
    assert ("author:dissent-in-headnote-not-read" in flags or "author:list-may-be-incomplete" in flags) and "author" in doubtful_fields(flags)
    # a respondent stored with no appellant
    one = SCC_REPORT.replace("Jerry Sample Appellant (Applicant)\nand\n", "Jerry Sample (Plaintiff);\nand\n")
    r = read_metadata(one, "SCC", parts=[("front_matter", 0, len(one), None)])
    if r.all("party"):
        assert "party:one-side-missing" in check_metadata(one, r, dataset_date="1987-11-19")[1]


def test_a_role_word_inside_a_stored_name_is_cleaned_or_flagged_and_three_omissions_are_read():
    # found on unseen decisions (fresh7): a bracket line under the role line read into the next party's name
    text = FC_EN.replace("JOHN SMITH\nApplicant\nand\n", "JOHN SMITH\nApplicant\n(Respondent in the Trial Division)\nand\n", 1)
    r = read_metadata(text, "FC")
    assert [f.value for f in r.all("party")] == ["JOHN SMITH", "THE MINISTER OF CITIZENSHIP AND IMMIGRATION"]
    assert not any("role-word" in f for f in check_metadata(text, r)[1])
    # a role bracket at the start or end of a name is cut; a role word left inside the name is flagged
    text = FC_EN.replace("JOHN SMITH\nApplicant\n", "(Defendant by Counterclaim)\nJOHN SMITH\nApplicant\n", 1)
    assert read_metadata(text, "FC").all("party")[0].value == "JOHN SMITH"
    text = FC_EN.replace("JOHN SMITH\nApplicant\n", "Intervener\nJOHN SMITH (Plaintiff) and JANE ROE\nApplicant\n", 1)
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    assert "party:name-holds-a-role-word" in flags and "party" in doubtful_fields(flags)
    # "Mr. Ian Brown Appellant on his own behalf": the role word is not part of the name
    _text, r = _back_sheet("Mr. Ian Brown Applicant on his own behalf\nMs. Dora Four for the respondent\n")
    assert [f.value for f in r.all("counsel")] == ["Mr. Ian Brown", "Ms. Dora Four"]
    # the party's own name under APPEARANCES, before its side label: appears in person
    _text, r = _back_sheet("John Smith\nFOR THE APPLICANT\nMs. Dora Four\nFOR THE RESPONDENT\n")
    assert [f.value for f in r.all("counsel")] == ["Ms. Dora Four"] and r.value("self_represented") == "applicant"
    # "Reasons Concurring in Part:" is a reasons label
    text = SCC_MODERN.replace("Reasons Concurring in the Result:", "Reasons Concurring in Part:")
    assert [(f.value, f.attrs["type"]) for f in read_metadata(text, "SCC").all("author")] == [("Beta", "majority"), ("Delta", "concurring")]
    # nationality given as an adjective
    text = RAD_FORM.replace("[1] XXXX XXXX is a citizen of Georgia. The", "[1] The Appellants, both Chinese nationals, are a married couple. The")
    china = read_metadata(text, "RAD").first("claimant_country")
    assert china.value == "China" and china.rule == "tribunal:nationality-adjective" and text[china.start : china.end] == "Chinese"
    # found by the Reviewer (RAD TB8-16196, TC0-00629): another citizenship or another country of the claim puts it in doubt
    syria = text.replace("both Chinese nationals, are a married couple.", "is a Syrian citizen who acquired Jordanian citizenship. The Appellants allege a fear of returning to Jordan.")
    r = read_metadata(syria, "RAD")
    flags = check_metadata(syria, r)[1]
    assert {"country:second-citizenship-unread", "country:not-the-country-of-the-claim"} <= set(flags) and "claimant_country" in doubtful_fields(flags)
    minor = text.replace("both Chinese nationals, are a married couple.", "are Nigerian citizens. They fear a chief. The Minor American Appellant is also a United States (US) citizen.")
    r = read_metadata(minor, "RAD")
    assert r.value("claimant_country") == "Nigeria" and "country:second-citizenship-unread" in check_metadata(minor, r)[1]
    assert not any(f.startswith("country:") for f in check_metadata(text, read_metadata(text, "RAD"))[1])


def test_split_results_short_file_numbers_third_party_and_heading_text_among_party_names():
    # found on unseen decisions (fresh8). RAD MC0-09242 and TB7-04588: two results for different people
    split = RAD_FORM.replace("[1.1] For the reasons below, the appeal is allowed.\n", "[1.1] The appeal of the Minor Appellants is dismissed.\n").replace(
        "[2] The appeal is allowed. I set aside the determination of the RPD and substitute my own determination that the Appellant is a Convention refugee.",
        "[2] I confirm the decision of the RPD for the Minor Appellants. The appeal of the Principal and Associate Appellants is granted.")
    r = read_metadata(split, "RAD")
    flags = check_metadata(split, r)[1]
    assert any(f.startswith("outcome:") for f in flags) and "outcome" in doubtful_fields(flags)
    minister = RAD_FORM.replace("[1.1] For the reasons below, the appeal is allowed.\n", "[1.1] The RAD dismisses the appeal of the mother.\n").replace(
        "[2] The appeal is allowed. I set aside the determination of the RPD and substitute my own determination that the Appellant is a Convention refugee.",
        "[2] The RAD confirms the decision of the RPD and dismisses the appeal of the mother, thereby allowing the appeal of the Minister.")
    r = read_metadata(minister, "RAD")
    assert "outcome" in doubtful_fields(check_metadata(minister, r)[1])
    # "VB3-01841/2/3/4/5": one-digit short forms
    family = RAD_FORM_FAMILY.replace("TB7- 04203/04/05", "VB3-01841/2/3/4/5")
    r = read_metadata(family, "RAD")
    assert r.values("docket") == ["VB3-01841", "VB3-01842", "VB3-01843", "VB3-01844", "VB3-01845"] and r.value("claimant_count") == "5"
    # SCC [1973] SCR 281: a third party on the cover
    text = SCC_REPORT.replace("The Attorney General of Canada Intervener\n", "The Assessment Commissioner of the City of Example Third Party.\n")
    assert [(f.value, f.attrs["role"]) for f in read_metadata(text, "SCC").all("party")][-1] == ("The Assessment Commissioner of the City of Example", "third party")
    # SCC [1981] 1 SCR 753: "IN THE MATTER" headings among the names put the party field in doubt
    text = SCC_REPORT.replace("Jerry Sample Appellant (Applicant)\n", "IN THE MATTER of an Act for expediting decisions\nAND IN THE MATTER of a Reference concerning the\nConstitution as set out in an Order\nJerry Sample Appellant (Applicant)\n")
    flags = check_metadata(text, read_metadata(text, "SCC"))[1]
    assert "party:in-the-matter-cover" in flags and "party" in doubtful_fields(flags)
    # FC 2014 FC 646: a bracket line that holds a role word is not the start of the next party's name
    text = FC_EN.replace("JOHN SMITH\nApplicant\nand\n", "JOHN SMITH\nApplicant\n(former employees / respondents before the referee)\nand\n", 1)
    assert [f.value for f in read_metadata(text, "FC").all("party")] == ["JOHN SMITH", "THE MINISTER OF CITIZENSHIP AND IMMIGRATION"]


def test_two_different_countries_of_citizenship_in_the_opening_put_the_country_in_doubt():
    # found by the Reviewer (RAD MC0-09242): the minors' country was stored for a family that fears another country
    one = "[1] XXXX XXXX is a citizen of Georgia. The"
    assert one in RAD_FORM
    text = RAD_FORM.replace(
        one,
        "[1] The appeal of the Minor Appellants, who are citizens of the United States, is dismissed.\n"
        "[2] The Principal and Associate Appellants are citizens of Zimbabwe. The",
    )
    r = read_metadata(text, "RAD")
    flags = check_metadata(text, r)[1]
    assert r.value("claimant_country") == "the United States"
    assert "country:two-countries-of-citizenship" in flags and "claimant_country" in doubtful_fields(flags)
    # the same country named twice is not two countries
    twice = RAD_FORM.replace(one, one[:-4] + " His spouse is also a citizen of Georgia. The")
    assert not any(f.startswith("country:") for f in check_metadata(twice, read_metadata(twice, "RAD"))[1])


def test_scc_title_line_above_the_names_bracket_role_and_one_line_opinions():
    # SCC [1986] 1 SCR 749: the title and its page number, split over two lines, are not part of the appellant's name
    text = SCC_REPORT.replace("Sample v. Example Police, [1987] 2 S.C.R. 582\n", "Sample and others v. Example Police, [1987] 2 S.C.R.\n582\n")
    r = read_metadata(text, "SCC")
    assert r.all("party")[0].value == "Jerry Sample" and not any(f.startswith("party:") for f in check_metadata(text, r)[1])
    # and a name that still holds a title or a report citation is held back
    assert metadata_module._CITATION_IN_NAME.search("Nelson and others v. C.T.C. Mortgage Corp., [1986] 1 S.C.R. 749 Robert Hannes Nelson")
    assert not metadata_module._CITATION_IN_NAME.search("The Attorney General of Canada") and not metadata_module._CITATION_IN_NAME.search("J. V. Smith and Sons Ltd.")
    # SCC [1977] 1 SCR 722: a party whose role is printed in brackets after the name
    text = SCC_REPORT.replace("The Attorney General of Canada Intervener\n", "Example Workers, Local # 3 (Respondent).\n")
    assert [(f.value, f.attrs["role"]) for f in read_metadata(text, "SCC").all("party")][-1] == ("Example Workers, Local # 3", "respondent")
    # SCC [1952] 1 SCR 508: one-sentence opinions outside the "delivered by" block
    text, r = _scc_with(
        "Cases cited: Smith v. Jones 13. The Chief Justice :—Je concours dans ses conclusions.\n"
        "The judgment of Beetz and Estey JJ. was delivered by\nEstey, J.:—Le demandeur demande la nullité.\n"
        "McIntyre, J.:—Pour les raisons données par M. le Juge Estey, je maintiendrais l'appel.\n"
    )
    assert [(f.value, f.attrs["type"]) for f in r.all("author")] == [("Estey", "other"), ("McIntyre", "other")]
    flags = check_metadata(text, r)[1]
    assert "author:list-may-be-incomplete" in flags and "author" in doubtful_fields(flags)  # the Chief Justice's line was not read
    # SCC [1988] 1 SCR 30: a running header and the page viewer's link label printed in front of the first name
    text = SCC_REPORT.replace("Jerry Sample Appellant", "[1987] 2 S.C.R.\nSAMPLE v. EXAMPLE POLICE\n582\nVersion with page numbers (details) Jerry Sample Appellant")
    assert read_metadata(text, "SCC").all("party")[0].value == "Jerry Sample"
    # "(Third Parties)" is stored under the same role word as "Third Party"
    text = SCC_REPORT.replace("The Attorney General of Canada Intervener\n", "Daniel Example and Simon Example (Third Parties).\n")
    assert [(f.value, f.attrs["role"]) for f in read_metadata(text, "SCC").all("party")][-1] == ("Daniel Example and Simon Example", "third party")


def test_paragraph_number_before_a_judge_name_party_as_own_counsel_and_us_citizens():
    # SCC [1988] 1 SCR 1206, [1995] 4 SCR 5: "II. Le Dain J.--" is Le Dain, not "II. Le Dain"
    text, r = _scc_with("The judgment of the Court was delivered by\nII. Estey J.--The appeal is allowed.\n")
    assert [f.value for f in r.all("author")] == ["Estey"]
    assert "author:name-has-a-number-in-front" not in check_metadata(text, r)[1]
    assert metadata_module._Reader._NUMBER_BEFORE_NAME.match("IV.CORY J") and not metadata_module._Reader._NUMBER_BEFORE_NAME.match("L. Heureux Dube Smith J.")
    # FC 2007 FC 280: the applicant's own name under APPEARANCES is the applicant in person, not counsel
    text = FC_EN.split("APPEARANCES:")[0] + "APPEARANCES:\nMr. John Smith\nFOR THE APPLICANT\nPaul Crown\nFOR THE RESPONDENT\nSOLICITORS OF RECORD:\nAttorney General of Canada\nFOR THE RESPONDENT\n"
    r = read_metadata(text, "FC")
    assert [(f.value, f.attrs.get("self_represented") or "") for f in r.all("counsel")] == [("Mr. John Smith", "yes"), ("Paul Crown", "")]
    assert r.value("self_represented") == "applicant"
    # the same name on the other side is not decided: counsel is put in doubt
    r = read_metadata(text.replace("Mr. John Smith\nFOR THE APPLICANT\nPaul Crown\nFOR THE RESPONDENT", "Amy One\nFOR THE APPLICANT\nMr. John Smith\nFOR THE RESPONDENT"), "FC")
    assert "counsel:same-name-as-a-party" in r.flags and "counsel" in doubtful_fields(r.flags)
    # RAD MB8-14109: "(the appellants) are minor children and US citizens"
    body = "REASONS FOR DECISION\n[1] XXXX and XXXX (the appellants) are minor children and US citizens.\n[2] They appeal a decision of the Refugee Protection Division.\n"
    text = RAD_FORM.split("REASONS FOR DECISION")[0] + body
    r = read_metadata(text, "RAD")
    assert r.value("claimant_country") == "United States" and not any(f.startswith("country:") for f in r.flags)
    # their mother's other nationality in the next lines puts the country in doubt
    r = read_metadata(text + "[3] Their mother is a Haitian citizen.\n", "RAD")
    assert "country:second-citizenship-unread" in r.flags


def test_old_back_sheet_title_label_words_before_a_judge_name_and_alleged_citizenship():
    # 2001 FCT 1224: "NAMES OF SOLICITORS AND SOLICITORS OF RECORD" is a back-sheet title; "APPEARANCES" has no colon
    cover = FC_EN.split("APPEARANCES:")[0].split("SOLICITORS OF RECORD")[0]
    sheet = (
        "FEDERAL COURT OF CANADA\nTRIAL DIVISION\nNAMES OF SOLICITORS AND SOLICITORS OF RECORD\nDOCKET: IMM-1234-21\n"
        "STYLE OF CAUSE: John Smith v. The Minister of Citizenship and Immigration\nPLACE OF HEARING: Winnipeg, Manitoba\n"
        "REASONS FOR ORDER AND ORDER\nOF THE HONOURABLE MADAM JUSTICE EXAMPLE\nDATED: March 4, 2022\n"
        "APPEARANCES\nDavid Davis for the Applicant\nAliyah Rahaman for the Respondent\n"
        "SOLICITORS OF RECORD\nDavis Law for the Applicant\nDeputy Attorney General of Canada for the Respondent\n"
    )
    text = cover + sheet
    assert metadata_module.find_zones(text).back is not None
    r = read_metadata(text, "FC")
    assert [(f.value, f.attrs.get("side")) for f in r.all("counsel")] == [("David Davis", "applicant"), ("Aliyah Rahaman", "respondent")]
    # the label words above the name are not part of it
    assert all(not re.match(r"(?i)of\b|and\b", f.value) for f in r.all("author") + r.all("back_judge"))
    assert [f.value for f in r.all("back_judge")] == ["Example"]
    # two names and two sides on one line: the counsel list is put in doubt
    r = read_metadata(text.replace("David Davis for the Applicant\nAliyah Rahaman for the Respondent\n", "David Davis for the Applicant Aliyah Rahaman for the Respondent\n"), "FC")
    assert "counsel:line-may-hold-two-names" in r.flags
    # a heading with no colon and no names read is flagged like one with a colon
    bare = cover + sheet.split("APPEARANCES\n")[0] + "APPEARANCES\n"
    assert "counsel:heading-without-names" in check_metadata(bare, read_metadata(bare, "FC"))[1]
    # a judge's name that still holds a label word is held back
    r = read_metadata(text, "FC")
    r.facts.append(metadata_module.Fact("author", "And Order Of Example", None, None, "test", attrs={"key": "example", "type": "majority"}))
    assert "author:name-holds-a-stray-word" in check_metadata(text, r)[1]
    # RAD MB6-02583, TB9-09847: citizenship that is only alleged is stored and marked
    body = "REASONS FOR DECISION\n[1] XXXX XXXX (the Appellant) alleges to be a citizen of Somalia. He appeals a decision of the Refugee Protection Division.\n"
    r = read_metadata(RAD_FORM.split("REASONS FOR DECISION")[0] + body, "RAD")
    assert r.value("claimant_country") == "Somalia" and r.first("claimant_country").attrs.get("stated_as") == "alleged"
    assert not read_metadata(RAD_FORM, "RAD").first("claimant_country").attrs.get("stated_as")


def test_scc_faults_found_in_the_unread_by_hand_check():
    # [1974] SCR 387: "and of" inside the list; [1945] SCR 134: ", dissenting," after the list
    _text, r = _scc_with("The judgment of Dickson C.J. and of Beetz and Estey JJ. was delivered by\nEstey J.—The appeal fails.\n")
    assert [f.value for f in r.all("concurring_judge")] == ["Dickson", "Beetz"] and "concurring:list-may-be-incomplete" not in r.flags
    _text, r = _scc_with("The judgment of the Chief Justice and of Beetz and Estey JJ: was delivered by:\nEstey J.—The appeal fails.\n")
    assert [(f.value, f.attrs.get("role") or "") for f in r.all("concurring_judge")] == [("Dickson", "chief justice"), ("Beetz", "")]
    _text, r = _scc_with("The judgment of McIntyre and de Grandpré JJ., dissenting, was delivered by\nDE GRANDPRÉ J.—I would allow.\n")
    assert [f.value for f in r.all("concurring_judge")] == ["McIntyre"] and "concurring:list-may-be-incomplete" not in r.flags
    # a name in the list that cannot be read puts the list in doubt
    _text, r = _scc_with("The judgment of Beetz, 4 and Estey JJ. was delivered by\nEstey J.—The appeal fails.\n")
    assert "concurring:list-may-be-incomplete" in r.flags and "concurring_judge" in doubtful_fields(r.flags)
    # [1992] 3 SCR 161: the first judge only hands the judgment to another
    text, r = _scc_with("The judgment of the Court was delivered orally by\nBeetz J. ‑‑ The Court is ready to hand down judgment. The judgment will be pronounced by Mr. Justice Estey.\nEstey J. ‑‑ This is an appeal as of right.\n")
    flags = check_metadata(text, r)[1]
    assert "author:judgment-handed-to-another-judge" in flags and "author" in doubtful_fields(flags)
    # [1989] 1 SCR 1133: "la Forest" where the panel prints "La Forest"
    text, r = _scc_with("The judgment of the Court was delivered by\nEstey J.—The appeal fails.\n")
    next(f for f in r.facts if f.name == "author").value = "ESTEY"
    assert "author:letter-case-differs-from-panel" in check_metadata(text, r)[1]
    # [1948] SCR 115: "Present: The Chief Justice and ..." names no Chief Justice
    assert metadata_module._SCC_PRESENT_UNNAMED_CHIEF.search("Present: The Chief Justice and Taschereau, Rand, Estey and Locke JJ.")
    assert not metadata_module._SCC_PRESENT_UNNAMED_CHIEF.search("Present: Kerwin C.J. and Taschereau J.")
    # 2014 SCC 38: one judge, whose opening line is already stored, is one author and not two
    text = SCC_REPORT.split("Present:")[0] + "Present: Estey J.\nmotion for directions\nThe following is the order delivered by\n"
    body = "Estey J. — The issue is whether the refusal may be reviewed.\n"
    r = read_metadata(text + body, "SCC", parts=[("front_matter", 0, len(text), None), ("reasons", len(text), len(text) + len(body), None)])
    assert [(f.value, f.attrs["type"]) for f in r.all("author")] == [("Estey", "majority")]
    # FC id 18576: "Mr. Kirk Charette APPEARING" under APPEARANCES
    text = FC_EN.split("APPEARANCES:")[0] + "APPEARANCES:\nMr. John Roe APPEARING\nFOR THE APPLICANT\nPaul Crown\nFOR THE RESPONDENT\n"
    r = read_metadata(text, "FC")
    if any("APPEARING" in f.value.upper() for f in r.all("counsel")):
        assert "counsel:name-holds-a-stray-word" in check_metadata(text, r)[1]


def test_faults_found_in_the_twelfth_round_and_the_second_scc_draw():
    # SCC [1949] SCR 89: "Present: Rinfret C.J. in Chambers." is Rinfret, one author
    assert split_judges("Rinfret C.J. in Chambers") == ["Rinfret C.J."]
    # SCC 2020 SCC 23: the same judge stored under two kinds puts the author in doubt
    text, r = _scc_with("The judgment of the Court was delivered by\nEstey J.—The appeal fails.\n")
    first = next(f for f in r.facts if f.name == "author")
    r.facts.append(metadata_module.Fact("author", first.value, first.start, first.end, first.rule, attrs={"key": first.attrs["key"], "type": "dissenting"}))
    flags = check_metadata(text, r)[1]
    assert "author:same-judge-two-kinds" in flags and "author" in doubtful_fields(flags)
    # FC 2010 FC 1170: "Micheal Crane, acting as an agent for Lisa Rosenblatt"
    text = FC_EN.split("APPEARANCES:")[0] + "APPEARANCES:\nJohn Roe, acting as an agent for Jane Doe\nFOR THE APPLICANT\nPaul Crown\nFOR THE RESPONDENT\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    assert any(f.startswith("counsel:") for f in flags) and "counsel" in doubtful_fields(flags)
    # FC 2004 FC 1303: two different side labels one under the other
    text = FC_EN.split("APPEARANCES:")[0] + "APPEARANCES:\nJohn Roe\nJane Doe\nFOR PLAINTIFFS\nFOR DEFENDANTS\nSOLICITORS OF RECORD:\nRoe and Company\nFOR PLAINTIFFS\n"
    r = read_metadata(text, "FC")
    assert "counsel:side-uncertain" in check_metadata(text, r)[1]
    # RAD MB6-01672 and TB9-14415: the Minister is the appellant
    form = RAD_FORM.replace("Person who is the subject of the appeal", "Appellant\nThe Minister of Public Safety\nRespondent", 1)
    body = "REASONS FOR DECISION\n[1] The Minister of Public Safety is appealing against the decision of the Refugee Protection Division.\n[2] The appeal is dismissed.\n"
    text = form.split("REASONS FOR DECISION")[0] + body
    r = read_metadata(text, "RAD")
    flags = check_metadata(text, r)[1]
    if r.first("outcome"):
        assert "outcome:appeal-by-the-minister" in flags and "outcome" in doubtful_fields(flags)
    # RAD VC0-02450: one appellant's "country of citizenship, Pakistan" beside citizens of another country
    body = "REASONS FOR DECISION\n[1] The appellants are citizens of India.\n[2] The associate appellant alleges he cannot return to his country of citizenship, Pakistan.\n[3] The appeal is dismissed.\n"
    r = read_metadata(RAD_FORM.split("REASONS FOR DECISION")[0] + body, "RAD")
    assert "country:two-countries-of-citizenship" in r.flags


def test_faults_found_in_the_thirteenth_round():
    # FC 2008 FC 962: the cover prints "Docket: IMM- 4430-07" with a space, then a second file number below
    text = FC_EN.replace("Docket: IMM-1234-21\n", "Docket: IMM- 1234-21\nIMM-1235-21\n", 1)
    r = read_metadata(text, "FC")
    assert r.values("docket") == ["IMM-1234-21", "IMM-1235-21"]
    # the page header or back sheet names a file number the cover list lacks: the docket is put in doubt
    r = read_metadata(FC_EN, "FC")
    first = r.first("docket")
    r.facts.append(metadata_module.Fact("back_docket", first.value, first.start, first.end, "back:docket", attrs={}))
    r.facts.append(metadata_module.Fact("back_docket", "IMM-9999-21", first.start, first.end, "back:docket", attrs={}))
    flags = check_metadata(FC_EN, r)[1]
    assert "docket:cover-list-may-be-incomplete" in flags and "docket" in doubtful_fields(flags)
    # RAD TB7-14242: "fears returning to Ukraine, his country of nationality"
    start = RAD_FORM.split("REASONS FOR DECISION")[0]
    body = "REASONS FOR DECISION\n[1] The Appellant fears returning to Ukraine, his country of nationality.\n[2] The appeal is dismissed.\n"
    r = read_metadata(start + body, "RAD")
    assert r.value("claimant_country") == "Ukraine"
    # two different countries worded this way: none is stored
    body = "REASONS FOR DECISION\n[1] He fears returning to Ukraine, his country of nationality. She fears Poland, her country of citizenship.\n[2] The appeal is dismissed.\n"
    assert read_metadata(start + body, "RAD").value("claimant_country") is None
    # RAD MB8-24895: a parent of one country and a child of another: the child's country is not stored for the file
    body = "REASONS FOR DECISION\n[1] XXXX is a Haitian citizen. Her minor child is an American citizen.\n[2] No risk was shown in the United States, his country of nationality.\n[3] The appeal is dismissed.\n"
    assert read_metadata(start + body, "RAD").value("claimant_country") is None
    # an appeal's back sheet names the file of the court below: that is not a gap in the cover list
    r = read_metadata(FCA_EN, "FCA")
    first = r.first("docket")
    r.facts.append(metadata_module.Fact("back_docket", "IMM-9999-17", first.start, first.end, "back:docket", attrs={}))
    assert "docket:cover-list-may-be-incomplete" not in check_metadata(FCA_EN, r)[1]
    # RAD VB9-08590: allowed for some appellants and denied for another is not one plain result
    body = (
        "REASONS FOR DECISION\n[1] The appellants are citizens of Zimbabwe.\n[2] I allow the appeal with respect to the Appellants and substitute a "
        "determination that they are Convention refugees. I deny the appeal with respect to the minor Appellant.\n"
    )
    text = start + body
    r = read_metadata(text, "RAD")
    flags = check_metadata(text, r)[1]
    assert r.first("outcome").attrs["partial"] == "1" and "outcome" in doubtful_fields(flags)


def test_fault_found_in_the_fourteenth_round():
    # 2014 FC 770: "PRESENT: The Honourable Mr. Justice LeBlanc" on the cover, "LEBLANC J." on the back sheet
    text = FC_EN.replace("Madam Justice Example", "Mr. Justice LeRoe").replace("EXAMPLE J.", "LEROE J.").replace("“Anne B. Example”\nJudge\n", "")
    r = read_metadata(text, "FC")
    assert r.values("author") == ["LeRoe"] and r.values("panel_judge") == ["LeRoe"]
    assert not any("letter-case" in f for f in check_metadata(text, r)[1])
    # "THE HONOURABLE JUSTICE von FINCKENSTEIN" beside a mixed-case print: the capitals never replace the mixed case
    text = FC_EN.replace("Madam Justice Example", "JUSTICE von ROEMER").replace("EXAMPLE J.", "von Roemer J.").replace("“Anne B. Example”\nJudge\n", "")
    r = read_metadata(text, "FC")
    assert "von ROEMER" not in r.values("author") + r.values("panel_judge")
    # judge names printed partly in capitals
    from backend.ingest_v2.metadata import display_name

    assert [display_name(n) for n in ("MacKAY", "McKEOWN", "von FINCKENSTEIN", "de MONTIGNY", "Martine ST-LOUIS", "A.J. STONE", "LeBlanc", "O'KEEFE")] == [
        "MacKay", "McKeown", "von Finckenstein", "de Montigny", "Martine St-Louis", "A.J. Stone", "LeBlanc", "O'Keefe",
    ]  # fmt: skip
    # 2006 FC 1080: "de Montigny BETWEEN" stored as the judge: the next cover line was read into the name
    r = read_metadata(FC_EN, "FC")
    for f in r.facts:
        if f.name in {"author", "panel_judge"}:
            f.value = "de Montigny Between"
    flags = check_metadata(FC_EN, r)[1]
    assert {"author", "panel_judge"} <= doubtful_fields(flags)


def test_faults_found_in_the_fifteenth_round():
    # 2010 FC 982: a solicitors block printed under APPEARANCES names the Deputy Attorney General
    text = FC_EN.split("APPEARANCES:")[0] + "APPEARANCES:\nJane Counsel\nToronto, Ontario\nFOR THE APPLICANT\nMyles J. Kirvan\nDeputy Attorney General of Canada\nToronto, Ontario\nFOR THE RESPONDENT\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    assert "Myles J. Kirvan" not in r.values("counsel") or "counsel" in doubtful_fields(flags)
    # 2023 FC 1433: the applicant's own name joined to another on the counsel line
    text = FC_EN.replace("Jane Counsel\nFor The Applicant", "John Smith Lihui Ma\nFor The Applicant", 1)
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    assert "counsel" in doubtful_fields(flags)
    # 2020 FC 1049: a second set of parties under "AND BETWEEN", by counterclaim
    text = FC_EN.replace("Respondent\nJUDGMENT AND REASONS", "Respondent\nAND BETWEEN:\nACME INC.\nPlaintiff by Counterclaim\nand\nJOHN SMITH AND PAUL JONES\nDefendants by Counterclaim\nJUDGMENT AND REASONS", 1)
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    stored = " ".join(r.values("party"))
    assert "PAUL JONES" in stored or "party" in doubtful_fields(flags)
    # 2005 FC 233: one judge, one author: the author is the judge who gave the reasons
    r = read_metadata(FC_EN, "FC")
    for f in r.all("author"):
        f.attrs["type"] = "other"
    flags = check_metadata(FC_EN, r)[1]
    assert "author:no-author-of-the-reasons" in flags and "author" in doubtful_fields(flags)
    # "DAWSONJ." printed with no space reads as the name "Dawsonj": held
    r = read_metadata(FC_EN, "FC")
    for f in r.facts:
        if f.name in {"author", "panel_judge"}:
            f.value = "Dawsonj"
    assert {"author", "panel_judge"} <= doubtful_fields(check_metadata(FC_EN, r)[1])
    # "Plaintiff/ / Defendant by Counterclaim" split over two lines is one set of parties: not held for that
    text = FC_EN.replace("Applicant\nand", "Plaintiff/\nDefendant by Counterclaim\nand", 1).replace("Respondent\nJUDGMENT AND REASONS", "Defendant/\nPlaintiff by Counterclaim\nJUDGMENT AND REASONS", 1)
    assert "party:counterclaim-block-not-stored" not in check_metadata(text, read_metadata(text, "FC"))[1]


def test_faults_found_in_the_sixteenth_round():
    head = FC_EN.split("APPEARANCES:")[0]
    # 2004 FC 1594: each lawyer printed with the firm and its street address; "Scotia Plaza" read as a person
    text = head + "APPEARANCES BY:\nJane Counsel\nBORDEN LADNER GERVAIS LLP\nBarristers and Solicitors\nScotia Plaza\n40 King Street West\nToronto, Ontario M5H 3Y4 FOR THE APPLICANT\nPaul Lawyer\nDEPARTMENT OF JUSTICE\n130 King Street West\nToronto, Ontario M5X 1K6 FOR THE RESPONDENT\nSOLICITORS OF RECORD:\nJane Counsel\nFOR THE APPLICANT\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    assert "counsel:appearances-block-holds-addresses" in flags and "counsel" in doubtful_fields(flags)
    # a building line stored as a person is held even where no street address is printed
    text = head + "APPEARANCES:\nJane Counsel\nScotia Plaza\nFOR THE APPLICANT\nPaul Lawyer\nFOR THE RESPONDENT\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    assert "Scotia Plaza" not in r.values("counsel") or "counsel:address-line-in-names" in flags
    # 2006 FC 1354: "FOR THE RESPONDENT, / ATTORNEY GENERAL OF CANADA" names the party, not another counsel
    text = head + "APPEARANCES:\nJane Counsel\nFOR THE APPLICANT\nMr. Kirk Lawyer, Q.C.\nFOR THE RESPONDENT,\nATTORNEY GENERAL OF CANADA\nMs. Mary Other\nFOR THE RESPONDENT, IMPERIAL\nOIL RESOURCES VENTURES LIMITED\n"
    r = read_metadata(text, "FC")
    assert "ATTORNEY GENERAL OF CANADA" not in r.values("counsel")
    assert {"Jane Counsel", "Mr. Kirk Lawyer, Q.C.", "Ms. Mary Other"} <= set(r.values("counsel"))
    # an ordinary block is not held by the new flags
    flags = check_metadata(FC_EN, read_metadata(FC_EN, "FC"))[1]
    assert not {"counsel:appearances-block-holds-addresses", "counsel:address-line-in-names"} & set(flags)
    # 2017 FC 619: "For The Applicant, / OWN HIS OWN BEHALF": the party appears alone and is not counsel
    text = head + "APPEARANCES:\nWael Badawy\nFor The APPLICANT,\nOWN HIS OWN BEHALF\nPaul Lawyer\nFor The RESPONDENT\n"
    r = read_metadata(text, "FC")
    assert all(f.attrs.get("self_represented") for f in r.all("counsel") if f.value == "Wael Badawy")
    assert "Paul Lawyer" in r.values("counsel")
    # 2019 FC 884: a mistyped side line ("fpr the defendant,") stored as a name is held
    text = head + "APPEARANCES:\nJane Counsel\nFOR THE APPLICANT\nScott Beeser\nfpr the respondent,\nTEVA CANADA LIMITED\nPaul Lawyer\nFOR THE RESPONDENT\n"
    r = read_metadata(text, "FC")
    assert "fpr the respondent" not in r.values("counsel") or "counsel" in doubtful_fields(check_metadata(text, r)[1])


def test_faults_found_in_the_seventeenth_round():
    # 2002 FCT 587: "Docket T-2291-98" printed with no colon above a second set of parties
    text = FC_EN.replace("Respondent\nJUDGMENT AND REASONS", "Respondent\nDocket T-2291-98\nACME INC.\nApplicant\nand\nTHE MINISTER OF HEALTH\nRespondent\nJUDGMENT AND REASONS", 1)
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    assert "T-2291-98" in r.values("docket") or "docket" in doubtful_fields(flags)
    # the sample itself is not held for its docket
    assert "docket" not in doubtful_fields(check_metadata(FC_EN, read_metadata(FC_EN, "FC"))[1])
    # 2018 FCA 155: "CHIEF X on his own behalf and on behalf of all members" is a party's label, not a person appearing alone
    head = FC_EN.split("APPEARANCES:")[0]
    text = head + "APPEARANCES:\nJane Counsel\nPaul Lawyer\nFOR THE APPLICANTS,\nCHIEF IAN SMITH on his own behalf and on behalf of all members of the Band\nMary Other\nFOR THE RESPONDENT\n"
    r = read_metadata(text, "FC")
    assert not any(f.attrs.get("self_represented") for f in r.all("counsel"))
    assert {"Jane Counsel", "Paul Lawyer", "Mary Other"} <= set(r.values("counsel"))


def test_faults_found_in_the_eighteenth_round():
    # 2005 FC 1485: "First Respondent", "Second Respondent": the ordinal belongs to the role, not the name
    text = (
        "Date: 20051102\nDocket: T-1-05\nCitation: 2005 FC 1485\nBETWEEN:\nJOHN SMITH\nApplicant\nand\n"
        "THE MINISTER OF TRANSPORT CANADA\nFirst Respondent\nand\nPORT HARMON AUTHORITY LIMITED Second Respondent\n"
        "REASONS FOR ORDER AND ORDER\nBLAIS J.\n[1] This is an application.\n"
    )
    r = read_metadata(text, "FC")
    assert [(f.value, f.attrs["role"]) for f in r.all("party")] == [
        ("JOHN SMITH", "applicant"),
        ("THE MINISTER OF TRANSPORT CANADA", "respondent"),
        ("PORT HARMON AUTHORITY LIMITED", "respondent"),
    ]
    assert not [f for f in check_metadata(text, r)[1] if f.startswith("party:")]
    # 2001 FCT 323: the Minister printed with no "Respondent" under it: one side only is stored, so parties are held
    text = (
        "Date: 20010412\nDocket: IMM-1596-01\nNeutral citation: 2001 FCT 323\nBETWEEN:\nISTVAN GYUKER\nApplicant\n- and -\n"
        "THE MINISTER OF\nCITIZENSHIP AND IMMIGRATION\nREASONS FOR ORDER AND ORDER\nBLANCHARD J.\n[1] The Applicant has brought a motion.\n"
    )
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    assert "party:one-side-missing" in flags and "party" in doubtful_fields(flags)
    # 2010 FC 1198: "Complainant" and "Commission" are role lines the reader does not know
    text = (
        "Date: 20101129\nDocket: T-293-07\nCitation: 2010 FC 1198\nBETWEEN:\nRICHARD WARMAN\nComplainant\nand\n"
        "CANADIAN HUMAN RIGHTS COMMISSION\nCommission\nand\nTERRY TREMAINE\nRespondent\nREASONS FOR ORDER AND ORDER\n[1] The Commission has proven.\n"
    )
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    assert "party:unknown-role-line" in flags and "party" in doubtful_fields(flags)


def test_a_block_of_several_parties_is_marked():
    # a side printed as several people, one per line, is stored as one entry: the entry says so
    text = (
        "Date: 20010412\nDocket: IMM-1-01\nNeutral citation: 2001 FCT 1\nBETWEEN:\nISTVAN GYUKER\nJULIANNA GYUKER\nApplicants\n- and -\n"
        "JOHN DOE\nRespondent\nREASONS FOR ORDER\nBLANCHARD J.\n[1] The Applicants have brought a motion.\n"
    )
    r = read_metadata(text, "FC")
    first, second = r.all("party")
    assert first.value == "ISTVAN GYUKER JULIANNA GYUKER" and first.attrs["may_hold_several_parties"] == "yes" and first.attrs["printed_lines"] == "2"
    assert "may_hold_several_parties" not in second.attrs


def test_fault_found_in_the_nineteenth_round():
    # 2017 FC 198: "For The moving party, defendants": the side is the role the cover uses, not "applicant"
    head = "Date: 20170217\nDocket: T-1613-16\nCitation: 2017 FC 198\nBETWEEN:\nCANADIAN NATIONAL RAILWAY COMPANY\nPlaintiff\nand\nHANJIN SHIPPING CO LTD\nDefendants\nORDER AND REASONS\n[1] Before me is a motion.\n"
    back = "FEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET: T-1613-16\nAPPEARANCES:\nJason Kostyniuk\nSteve Carey\n{a}\nRichard Desgagnés\n{b}\nSOLICITORS OF RECORD:\nBrisset Bishop\nMontréal, QC\n{b}\n"
    text = head + back.format(a="For The moving party, defendants", b="for the plaintiff, respondent")
    r = read_metadata(text, "FC")
    assert [(f.value, f.attrs.get("side")) for f in r.all("counsel")] == [("Jason Kostyniuk", "defendant"), ("Steve Carey", "defendant"), ("Richard Desgagnés", "plaintiff")]
    assert "counsel:label-holds-two-roles" not in check_metadata(text, r)[1]
    # the cover settles nothing (both roles, or neither, are on the cover): counsel is held
    text = head + back.format(a="For The moving party, respondent", b="for the plaintiff, defendant")
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r)[1]
    assert "counsel:label-holds-two-roles" in flags and "counsel" in doubtful_fields(flags)
