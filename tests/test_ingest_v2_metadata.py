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
    # the solicitors block names no one for the respondent, but the respondent is the Minister: government counsel
    # needs no solicitors line to be confirmed (1.38.0)
    assert [f for f in check_metadata(text, r)[1] if f.startswith("counsel:")] == []
    # the applicant (not government) with no solicitors line for that side stays held as not confirmed
    lone = text.replace("SOLICITORS OF RECORD:\nCounsel Law Office\nFor The Applicant\n", "SOLICITORS OF RECORD:\nAttorney General of Canada\nFor The Respondent\n")
    assert lone != text
    assert "counsel:not-confirmed-by-solicitors-of-record" in check_metadata(lone, read_metadata(lone, "FC"))[1]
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
    # 1.41.0: stated once, but as the decision's own last numbered paragraph: the closing order, stored
    assert r.value("outcome") == "allowed" and "outcome:stated-in-one-place" not in check_metadata(once, r)[1]
    # stated once in an earlier paragraph, and the last paragraph states no result: still in doubt
    mid = once.replace("that the Appellant is a Convention refugee.\n", "that the Appellant is a Convention refugee.\n[3] The file is closed for other reasons that are set out at length in a separate note to the parties.\n")
    r = read_metadata(mid, "RAD")
    flags = check_metadata(mid, r)[1]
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


def test_faults_found_in_the_twenty_first_round():
    # 2018 FC 440: the applicant's own name, the side label, then "(ON HIS OWN BEHALF)" on the next line. The
    # cover prints a middle name the appearance line leaves out, so the name alone does not settle it.
    head = "Date: 20180424\nDocket: T-1465-17\nCitation: 2018 FC 440\nBETWEEN:\nDIEU DONNE DAMEAUX HACK-POLAY\nApplicant\nand\nTHE MINISTER OF CITIZENSHIP & IMMIGRATION\nRespondent\nJUDGMENT AND REASONS\n[1] This application is brought.\n"
    back = "FEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET: T-1465-17\nAPPEARANCES:\n{a}\nHeidi Collicutt\nFOR THE RESPONDENT\nSOLICITORS OF RECORD:\nAttorney General of Canada\nHalifax, NS\nFOR THE RESPONDENT\n"
    for note in ("(ON HIS OWN BEHALF)", "(SELF-REPRESENTED)"):
        r = read_metadata(head + back.format(a="Dieu Donne Hack-Polay\nFor The Applicant\n" + note), "FC")
        assert [(f.value, f.attrs.get("side"), f.attrs.get("self_represented")) for f in r.all("counsel")] == [("Dieu Donne Hack-Polay", "applicant", "yes"), ("Heidi Collicutt", "respondent", None)]
    # 2022 FC 1351 and 2015 FC 963: words about the party, never a lawyer's name
    for words in ("Failed to appear\nfor the applicant\n(ON HIS OWN BEHALF)", "Self-Representing for the Applicants\nFor The Applicants"):
        r = read_metadata(head + back.format(a=words), "FC")
        assert [f.value for f in r.all("counsel")] == ["Heidi Collicutt"]
    # 2004 FC 818: "&" between two parties under a role printed in brackets is a block of several parties
    text = "Date: 20040607\nDocket: T-1184-02\nCitation: 2004 FC 818\nBETWEEN:\nFOURNIER PHARMA INC & LABORATOIRES FOURNIERS S.A.\n(Applicants)\nand\nTHE MINISTER OF HEALTH & CIPHER PHARMACEUTICALS LIMITED\n(Respondents)\nREASONS FOR ORDER\n[1] This is an application.\n"
    assert [f.attrs.get("may_hold_several_parties") for f in read_metadata(text, "FC").all("party")] == ["yes", "yes"]
    # found when 1.24.0 was compared with 1.23.0 on the seen decisions: a "Self-Represented" line is not a name,
    # but the mark stays, and a name printed with it on that side is the party, not a lawyer
    r = read_metadata(head + back.format(a="SELF-REPRESENTED\nFor The Applicant"), "FC")
    assert [f.value for f in r.all("counsel")] == ["Heidi Collicutt"]
    assert [f.value for f in r.all("self_represented")] == ["applicant"]
    r = read_metadata(head + back.format(a="Self-Representing\nMs. Jane Wegener\nFor The Applicant"), "FC")
    assert [(f.value, f.attrs.get("self_represented")) for f in r.all("counsel")] == [("Ms. Jane Wegener", "yes"), ("Heidi Collicutt", None)]
    # 2016 FC 1081: one respondent has three lawyers, another is self-represented; the lawyers stay lawyers
    r = read_metadata(head + back.format(a="Jane Kennedy\nFor The Applicant\nMaxime Faille\nGraham Ragan\nFor The Respondents\nSelf Represented\nFor The Respondent"), "FC")
    assert [f.attrs.get("self_represented") for f in r.all("counsel") if f.value in ("Maxime Faille", "Graham Ragan")] == [None, None]
    r = read_metadata(head + back.format(a="No written representations from the Applicant\nFor The Applicant"), "FC")
    assert [f.value for f in r.all("counsel")] == ["Heidi Collicutt"]


def test_names_carried_over_an_and_line_on_supreme_court_covers():
    tail = "Indexed as: X v. Y\nFile No.: 29544.\nPresent: Iacobucci, Major and Binnie JJ.\non appeal from the court of appeal for quebec\nCivil procedure.\n"
    # 2004 SCC 35: an amicus curiae line is a status of its own, never one of the interveners that follow
    text = "X v. Y, [2004] 2 S.C.R. 3, 2004 SCC 35\nMireille Boisvert Appellant\nv.\nRégie de l'assurance maladie du Québec Respondent\nand\nEva Petras Amicus curiae\nand\nAttorney General of Quebec and Barreau du Québec Interveners\n" + tail
    assert [(f.value, f.attrs["role"]) for f in read_metadata(text, "SCC").all("party")][2:] == [("Attorney General of Quebec and Barreau du Québec", "intervener")]
    text = text.replace("Eva Petras Amicus curiae", "The Attorney General of Quebec Mis-en-cause")
    assert [(f.value, f.attrs["role"]) for f in read_metadata(text, "SCC").all("party")][-1] == ("Attorney General of Quebec and Barreau du Québec", "intervener")
    # [1993] 1 SCR 839: text carried over "and" is dropped before a singular role, the name's own lines are kept
    text = "Reference re X, [1993] 1 S.C.R. 839\nrelating to the Canadian Charter and ss. 79(3) thereof\nand\nThe Fédération provinciale des comités de\nparents Inc. Appellant\nv.\nThe Attorney General of Manitoba Respondent\n" + tail
    assert [(f.value, f.attrs["role"]) for f in read_metadata(text, "SCC").all("party")] == [("The Fédération provinciale des comités de parents Inc.", "appellant"), ("The Attorney General of Manitoba", "respondent")]


def test_faults_found_in_the_third_never_hand_read_draw():
    judges = "Coram: McLachlin C.J. and LeBel, Abella, Rothstein, Cromwell, Moldaver and Karakatsanis JJ.\n"
    tail = "______________________________\nIndexed as: Colucci v. Colucci\nFile No.: 38808.\nPresent: McLachlin C.J. and LeBel, Abella, Rothstein, Cromwell, Moldaver and Karakatsanis JJ.\non appeal from the court of appeal for ontario\nFamily law.\n"
    # 2021 SCC 24: the dates line and "Between: X Appellant" on one line
    text = "SUPREME COURT OF CANADA\nCitation: Colucci v. Colucci, 2021 SCC 24\nAppeal Heard: November 4, 2020 Judgment Rendered: June 4, 2021 Docket: 38808\nBetween: Felice Colucci Appellant\nand\nLina Colucci Respondent\n" + judges + "Reasons for Judgment: (paras. 1 to 143)\nLeBel J. (McLachlin C.J. and Abella, Rothstein, Cromwell, Moldaver and Karakatsanis JJ. concurring)\n" + tail
    r = read_metadata(text, "SCC")
    assert [(f.value, f.attrs.get("role")) for f in r.all("party")] == [("Felice Colucci", "appellant"), ("Lina Colucci", "respondent")]
    # 2005 SCC 53: no "Between:" line, the docket line sits above the first name
    text = "SUPREME COURT OF CANADA\nCitation: Moufarrège v. Quebec (Deputy Minister of Revenue), [2005] 2 S.C.R 598, 2005 SCC 53\nDate: 20051012\nDocket: 30382\nDeputy Minister of Revenue of Quebec\nAppellant\nv.\nRichard Moufarrège\nRespondent\n" + judges + "Reasons for judgment:\n(paras. 1 to 7)\nLeBel J. (McLachlin C.J. and Abella, Rothstein, Cromwell, Moldaver and Karakatsanis JJ. concurring)\n" + tail
    r = read_metadata(text, "SCC")
    assert [f.value for f in r.all("party")] == ["Deputy Minister of Revenue of Quebec", "Richard Moufarrège"]
    # a name that still holds cover text is held by a flag
    r.first("party").value = "Docket: 30382 Deputy Minister of Revenue of Quebec"
    flags = check_metadata(text, r)[1]
    assert "party:name-holds-cover-text" in flags and "party" in doubtful_fields(flags)
    # 2014 SCC 62: "Dissenting Reasons" with no colon
    text = "SUPREME COURT OF CANADA\nCitation: Kazemi Estate v. Islamic Republic of Iran, 2014 SCC 62\nDate: 20141010\nDocket: 35034\nBetween:\nEstate of the Late Zahra Kazemi\nAppellant\nand\nIslamic Republic of Iran\nRespondent\n" + judges + "Reasons for Judgment:\n(paras. 1 to 171)\nDissenting Reasons\n(paras. 172 to 231)\nLeBel J. (McLachlin C.J. and Rothstein, Cromwell, Moldaver and Karakatsanis JJ. concurring)\nAbella J.\n" + tail
    r = read_metadata(text, "SCC")
    assert [(f.value, f.attrs.get("type")) for f in r.all("author")] == [("LeBel", "majority"), ("Abella", "dissenting")]
    # 2006 SCC 23: a judge printed in the Coram line who took no part in the judgment is marked
    text = text.replace("Abella, Rothstein, Cromwell, Moldaver and Karakatsanis JJ.\nReasons", "Abella, Rothstein,* Cromwell, Moldaver and Karakatsanis JJ.\nReasons").replace("______________________________\n", "* Rothstein J. took no part in the judgment.\n______________________________\n")
    r = read_metadata(text, "SCC")
    assert [f.value for f in r.all("panel_judge") if f.attrs.get("took_no_part")] == ["Rothstein"]
    # the note is on the page and no judge on the panel matches it: the panel is held
    r = read_metadata(text.replace("* Rothstein J. took no part", "* Binnie J. took no part"), "SCC")
    flags = check_metadata(text, r)[1]
    assert "panel:took-no-part-not-read" in flags and "panel_judge" in doubtful_fields(flags)
    # [1975] 2 SCR 182: two interveners joined by "and" on a line of its own
    text = "Supreme Court of Canada\nJones v. A.G. of New Brunswick, [1975] 2 S.C.R. 182\nDate: 1974-04-02\nLeonard C. Jones Appellant;\nand\nThe Attorney General of New Brunswick Respondent;\nand\nThe Attorney General of Canada\nand\nThe Attorney General of Quebec Intervenants.\n1974: February 11, 12, 13; 1974: April 2.\nPresent: Laskin C.J. and Martland, Judson, Ritchie, Spence, Pigeon, Dickson, Beetz and de Grandpré JJ.\nON APPEAL FROM THE SUPREME COURT OF NEW BRUNSWICK, APPEAL DIVISION\nConstitutional Law.\n"
    r = read_metadata(text, "SCC")
    assert [(f.value, f.attrs.get("role")) for f in r.all("party")] == [("Leonard C. Jones", "appellant"), ("The Attorney General of New Brunswick", "respondent"), ("The Attorney General of Canada The Attorney General of Quebec", "intervener")]
    assert r.all("party")[-1].attrs.get("may_hold_several_parties") == "yes"
    # 2003 SCC 35: a third respondent printed under the role word is not carried into the interveners, and the
    # respondents' entry that ends in "and" is held
    text = "Ell v. Alberta, [2003] 1 S.C.R. 857, 2003 SCC 35\nHer Majesty The Queen in Right of Alberta Appellant\nv.\nDevon Gary Ell, John Michael Maguire and Respondents\nRoselynne Margaret Spencer\nand\nAttorney General of Canada and Attorney General of Ontario Interveners\nIndexed as: Ell v. Alberta\nNeutral citation: 2003 SCC 35.\nFile No.: 28261.\n2003: February 12; 2003: June 26.\nPresent: McLachlin C.J. and Gonthier, Iacobucci, Major, Bastarache, Binnie, Arbour, LeBel and Deschamps JJ.\non appeal from the court of appeal for alberta\nConstitutional law.\n"
    r = read_metadata(text, "SCC")
    assert [f.value for f in r.all("party")][1:] == ["Devon Gary Ell, John Michael Maguire and", "Attorney General of Canada and Attorney General of Ontario"]
    flags = check_metadata(text, r)[1]
    assert "party:name-ends-in-a-joining-word" in flags and "party" in doubtful_fields(flags)
    # 2008 SCC 26 and 2011 SCC 20: a label over two lines, and labels with the paragraphs before the colon
    cover = "SUPREME COURT OF CANADA\nCitation: Canada v. McLarty, 2008 SCC 26\nDate: 20080522\nDocket: 31601\nBetween:\nHer Majesty The Queen\nAppellant\nand\nAllan McLarty\nRespondent\nCoram: McLachlin C.J. and LeBel, Deschamps, Abella, Charron and Rothstein JJ.\n{block}" + tail
    r = read_metadata(cover.format(block="Reasons for Judgment:\n(paras. 1 to 76)\nJoint Reasons\nDissenting in Part:\n(paras. 77 to 92)\nRothstein J. (McLachlin C.J. and LeBel and Charron JJ. concurring)\nDeschamps and Abella JJ.\n"), "SCC")
    assert [(f.value, f.attrs.get("type")) for f in r.all("author")] == [("Rothstein", "majority"), ("Deschamps", "dissenting"), ("Abella", "dissenting")]
    r = read_metadata(cover.format(block="Reasons for judgment:\n(paras. 1 to 118):\nReasons concurring in the result (paras. 119 to 296):\nDissenting reasons\n(paras. 321 to 369):\nMcLachlin C.J. and LeBel J. (Charron J. concurring)\nRothstein J.\nAbella J.\n"), "SCC")
    assert [(f.value, f.attrs.get("type")) for f in r.all("author")] == [("McLachlin", "majority"), ("LeBel", "majority"), ("Rothstein", "concurring"), ("Abella", "dissenting")]


def test_garbled_accents_in_a_stored_name_are_flagged():
    # 2005 FC 1475 (reported by the citations work): "ÉDITH" stored as "Ã‰DITH". The reader does not guess the
    # letters back; the field is flagged so that it is held.
    text = "Date: 20051031\nDocket: IMM-1-05\nCitation: 2005 FC 1475\nBETWEEN:\nÃ‰DITH DJOTSA\nApplicant\nand\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\nRespondent\nREASONS FOR ORDER\n[1] This is an application.\n"
    r = read_metadata(text, "FC")
    status, flags = check_metadata(text, r, citation="2005 FC 1475")
    assert "party:garbled-characters" in flags and "party" in doubtful_fields(flags)
    clean = text.replace("Ã‰DITH", "ÉDITH")
    assert "party:garbled-characters" not in check_metadata(clean, read_metadata(clean, "FC"), citation="2005 FC 1475")[1]


def test_faults_found_in_the_twenty_second_round():
    head = "Date: 20051024\nDocket: T-97-05\nCitation: 2005 FC 1438\nBETWEEN:\n{p}\nApplicant\nand\nTHE ATTORNEY GENERAL OF CANADA\nRespondent\nREASONS FOR ORDER\n[1] This is an application.\n"
    back = "FEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET: T-97-05\nAPPEARANCES:\n{a}\nFOR THE APPLICANT\nRobert Drummond\nFOR THE RESPONDENT\nSOLICITORS OF RECORD:\n{s}John H. Sims, Q.C.\nDeputy Attorney General of Canada\nFOR THE RESPONDENT\n"
    # a party in person whose name is printed a little differently on the cover is marked, never stored as a lawyer
    text = head.format(p="ANTONIO LAO") + back.format(a="Mr. Lao", s="")
    r = read_metadata(text, "FC")  # a surname alone could be a lawyer of the same surname: no mark, counsel held
    flags = check_metadata(text, r, citation="2005 FC 1438")[1]
    assert [f.attrs.get("self_represented") for f in r.all("counsel")] == [None, None] and "counsel:same-name-as-a-party" in flags and "counsel" in doubtful_fields(flags)
    for party, appears in (("SHELLY ANN GRAVEL", "Shelley Ann Gravel"), ("MARC-ANTOINE GAGNÉ", "Marc Antoine Gagné"), ("ABDULHAMID A. ELEMSIMIT", "Abdulhamid Elemsimit"), ("SALEMCHAMO", "Mr. Salem Chamo")):
        text = head.format(p=party) + back.format(a=appears, s="")
        r = read_metadata(text, "FC")
        assert [(f.value, f.attrs.get("self_represented")) for f in r.all("counsel")] == [(appears, "yes"), ("Robert Drummond", None)], party
    # a lawyer whose name is not the party's: stored, but held, because nothing on the page confirms the applicant's side
    text = head.format(p="ANTONIO LAO") + back.format(a="Jane Roe", s="")
    r = read_metadata(text, "FC")
    assert [f.attrs.get("self_represented") for f in r.all("counsel")] == [None, None]
    flags = check_metadata(text, r, citation="2005 FC 1438")[1]
    assert "counsel:not-confirmed-by-solicitors-of-record" in flags and "counsel" in doubtful_fields(flags)
    # confirmed by a firm, or by a person followed by a "Barrister and Solicitor" line
    for record in ("Roe Law LLP\nToronto, Ontario\nFOR THE APPLICANT\n", "Jane Roe\nBarrister and Solicitor\nToronto, Ontario\nFOR THE APPLICANT\n"):
        text = head.format(p="ANTONIO LAO") + back.format(a="Jane Roe", s=record)
        assert "counsel:not-confirmed-by-solicitors-of-record" not in check_metadata(text, read_metadata(text, "FC"), citation="2005 FC 1438")[1], record
    # a person alone on the record confirms too (1.38.0: sole practitioners and firms printed without "LLP" were
    # held for nothing), but never a name that is the party's own
    text = head.format(p="ANTONIO LAO") + back.format(a="Jane Roe", s="Jane Roe\nToronto, Ontario\nFOR THE APPLICANT\n")
    assert "counsel:not-confirmed-by-solicitors-of-record" not in check_metadata(text, read_metadata(text, "FC"), citation="2005 FC 1438")[1]
    text = head.format(p="ANTONIO LAO") + back.format(a="Jane Roe", s="Antonio Lao\nToronto, Ontario\nFOR THE APPLICANT\n")
    assert "counsel:not-confirmed-by-solicitors-of-record" in check_metadata(text, read_metadata(text, "FC"), citation="2005 FC 1438")[1]
    # 2009 FC 1183: a bracketed note about the style of cause under a name is not part of the name
    text = "Date: 20091118\nDocket: T-1874-08\nCitation: 2009 FC 1183\nBETWEEN:\nGARY BRENT ZIELKE\nApplicant\nand\nATTORNEY GENERAL OF CANADA\n(Style of Cause was changed by oral Direction in Court)\nRespondent\nREASONS FOR JUDGMENT AND JUDGMENT\n[1] This is an application.\n"
    assert [f.value for f in read_metadata(text, "FC").all("party")] == ["GARY BRENT ZIELKE", "ATTORNEY GENERAL OF CANADA"]
    # 2020 FC 1045: a cover that opens with "AND BETWEEN:"; 2011 FC 1157: "Docket No.: IMM-1488-11" under "BETWEEN:"
    for opening in ("AND BETWEEN:", "BETWEEN:\nDocket No.: IMM-4518-19"):
        text = "Date: 20201110\nDocket: IMM-4518-19\nCitation: 2020 FC 1045\n" + opening + "\nDEMAR LYNFORD DWYER\nApplicant\nand\nMINISTER OF CITIZENSHIP AND IMMIGRATION\nRespondent\nJUDGMENT AND REASONS\n[1] On September 22, 2020, I dismissed the application.\n"
        assert [(f.value, f.attrs["role"]) for f in read_metadata(text, "FC").all("party")] == [("DEMAR LYNFORD DWYER", "applicant"), ("MINISTER OF CITIZENSHIP AND IMMIGRATION", "respondent")], opening


def test_faults_found_in_the_twenty_third_round():
    # 2001 FCT 169: a role printed over two lines ("Plaintiff/" then "Cross-Defendant") is all role, no part of a name
    text = "Date: 20010308\nDocket: T-1105-00\nNeutral Citation: 2001 FCT 169\nBETWEEN:\nCAMOPLAST INC.\nPlaintiff/\nCross-Defendant\n- and -\nSOUCY INTERNATIONAL INC.\nDefendant/\nCross-Plaintiff\nREASONS FOR ORDER\n[1] This is a motion.\n"
    r = read_metadata(text, "FC")
    assert [(f.value, f.attrs["role"]) for f in r.all("party")] == [("CAMOPLAST INC.", "plaintiff"), ("SOUCY INTERNATIONAL INC.", "defendant")]
    head = "Date: 20080918\nDocket: IMM-1543-08\nCitation: 2008 FC 1141\nBETWEEN:\nSELVIJE KASTRATI\nApplicant\nand\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\nRespondent\nREASONS FOR ORDER\n[1] This is an application.\n"
    back = "FEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET: IMM-1543-08\nSTYLE OF CAUSE: KASTRATI v. MCI\n{h}\n{a}\nFOR THE APPLICANT\n{b}Jane Doe\nFOR THE RESPONDENT\nSOLICITORS OF RECORD:\nRoe Law LLP\nToronto, Ontario\nFOR THE APPLICANT\nJohn H. Sims, Q.C.\nDeputy Attorney General of Canada\nFOR THE RESPONDENT\n"
    # 2001 FCT 817: template text left in a lawyer's name; 2008 FC 1141: a party-name line read as a lawyer: counsel held
    for a, b in (("Enter Appearances just after [Comment] code.Sandra Broudy", ""), ("Robert W. Young", "SELVIJE KASTRATI et al.\n")):
        text = head + back.format(h="APPEARANCES:", a=a, b=b)
        flags = check_metadata(text, read_metadata(text, "FC"), citation="2008 FC 1141")[1]
        assert "counsel:name-holds-a-stray-word" in flags and "counsel" in doubtful_fields(flags), a
    text = head + back.format(h="APPEARANCES:", a="Robert W. Young", b="")
    assert not [f for f in check_metadata(text, read_metadata(text, "FC"), citation="2008 FC 1141")[1] if f.startswith("counsel:")]
    # 2019 FC 801, 2009 FC 642: a heading the reader does not know leaves counsel empty: that is flagged, not silent
    text = head + back.format(h="WRITTENS REPRESENTATIONS BY:", a="Robert W. Young", b="")
    r = read_metadata(text, "FC")
    assert not r.first("counsel") and "counsel:side-lines-without-names" in check_metadata(text, r, citation="2008 FC 1141")[1]


def test_faults_found_in_the_twenty_fourth_round():
    head = "Date: 20020307\nDocket: T-2288-92\nNeutral Citation: 2002 FCT 243\nBETWEEN:\nCHARLES BENOIT\nPlaintiff\n- and -\nHER MAJESTY THE QUEEN\nDefendant\n{extra}REASONS FOR JUDGMENT\n[1] This is an action.\n"
    # 2002 FCT 243: a party with no role word, a note and the next party run together under one role word: held
    text = head.format(extra="- and -\nTHE ATTORNEY GENERAL OF THE PROVINCE OF ALBERTA\nPursuant to s.57 of the Federal Court Act\n- and -\nTHE CANADIAN TAXPAYERS FEDERATION\nIntervener\n")
    flags = check_metadata(text, read_metadata(text, "FC"), citation="2002 FCT 243")[1]
    assert "party:names-across-a-dividing-line" in flags and "party:name-holds-cover-text" in flags and "party" in doubtful_fields(flags)
    text = head.format(extra="")
    assert not [f for f in check_metadata(text, read_metadata(text, "FC"), citation="2002 FCT 243")[1] if f.startswith("party:")]
    # 2001 FCT 373, 2013 FC 1040: template text or a docket label at the start of a party's name: held
    for name in ("Enter Style of Cause just after [Comment] code - CHRISTOPHER DENNIS MCLAREN", "Dockets: T-447-11 KATHLEEN BETTS"):
        text = head.replace("CHARLES BENOIT", name).format(extra="")
        r = read_metadata(text, "FC")
        if any(f.value == name for f in r.all("party")):
            assert "party:name-holds-cover-text" in check_metadata(text, r, citation="2002 FCT 243")[1], name
    back = "FEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET: T-2288-92\nSTYLE OF CAUSE: BENOIT v. THE QUEEN\n{block}"
    # 2024 FC 1604: two lawyers printed on one line: held
    text = head.format(extra="") + back.format(block="APPEARANCES:\nDavid W. Chodikoff Justin Ng\nFor The Plaintiff\nAndrea Jackett\nFor The Defendant\nSOLICITORS OF RECORD:\nMiller Thomson LLP\nFor The Plaintiff\nAttorney General of Canada\nFor The Defendant\n")
    flags = check_metadata(text, read_metadata(text, "FC"), citation="2002 FCT 243")[1]
    assert "counsel:line-may-hold-two-names" in flags and "counsel" in doubtful_fields(flags)
    # 2023 FC 959: a back sheet with no APPEARANCES block at all, names under the solicitors-of-record heading: held
    text = head.format(extra="") + back.format(block="Charles Benoit\nON HIS OWN BEHALF\nJames Elford\nAttorney General of Canada\nFor The Defendant\n")
    r = read_metadata(text, "FC")
    assert r.first("counsel") or "counsel:side-lines-without-names" in check_metadata(text, r, citation="2002 FCT 243")[1]


def test_faults_found_in_the_twenty_fifth_round():
    head = "Date: 20150914\nDocket: T-1839-14\nCitation: 2015 FC 1073\nBETWEEN:\nCHARLES BENOIT\nPlaintiff\n- and -\nHER MAJESTY THE QUEEN\nDefendant\nREASONS FOR JUDGMENT\n[1] This is an action.\n"
    back = "FEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET: T-1839-14\nSTYLE OF CAUSE: BENOIT v. THE QUEEN\nAPPEARANCES:\n{a}\nFor The Plaintiff\nAndrea Jackett\nFor The Defendant\nSOLICITORS OF RECORD:\nMiller Thomson LLP\nFor The Plaintiff\nAttorney General of Canada\nFor The Defendant\n"
    # 2015 FC 1073, 2008 FC 553: a job word kept after a lawyer's name: held
    for line in ("Ion Stancu, Counsel", "Mr. Nikolay Chsherbinin (student-at-law)"):
        text = head + back.format(a=line)
        r = read_metadata(text, "FC")
        if any(f.value == line for f in r.all("counsel")):
            flags = check_metadata(text, r, citation="2015 FC 1073")[1]
            assert "counsel:name-holds-a-stray-word" in flags and "counsel" in doubtful_fields(flags), line
    text = head + back.format(a="Ion Stancu")
    assert not [f for f in check_metadata(text, read_metadata(text, "FC"), citation="2015 FC 1073")[1] if f.startswith(("counsel:name", "party:"))]
    # 2020 FC 816, 2005 FC 1306, 2002 FCT 1331: a file line, a footnote mark or role words kept in a party's name: held
    for name, flag in (("Court File No. T-1631-16 (T-1639-16) ELI LILLY CANADA INC.", "party:name-holds-cover-text"), ("THE SOLICITOR GENERAL OF CANADA[1]", "party:name-holds-cover-text"), ("MARY CLANCY, APPLICANT CITIZEN", "party:name-holds-a-role-word")):
        text = head.replace("CHARLES BENOIT", name)
        r = read_metadata(text, "FC")
        if any(f.value == name for f in r.all("party")):
            flags = check_metadata(text, r, citation="2015 FC 1073")[1]
            assert flag in flags and "party" in doubtful_fields(flags), name


def test_faults_found_in_the_twenty_sixth_round():
    tail = "REASONS FOR ORDER\n[1] This is an action.\n"
    # 2001 FCT 69: "to Counterclaim" / "by Counterclaim" under a role line is the rest of the role, not a name
    text = "Date: 20010214\nDocket: T-266-00\nNeutral Citation: 2001 FCT 69\nBetween:\nBELL CANADA\nPlaintiff/Defendant\nto Counterclaim\nAND\nUS WEST, INC.\nUNICAL ENTERPRISES, INC. and\nSONIGEM PRODUCTS INC.\nDefendants/Plaintiffs\nby Counterclaim\n" + tail
    r = read_metadata(text, "FC")
    assert [(f.value, f.attrs["role"]) for f in r.all("party")] == [("BELL CANADA", "plaintiff"), ("US WEST, INC. UNICAL ENTERPRISES, INC. and SONIGEM PRODUCTS INC.", "defendant")]
    # ... and a misspelled third-party label that still ends up inside a name is held
    text = text.replace(tail, "AND\nSONIGEM PRODUCTS INC.\nPlaintif in Third Party Claim\nAND\nUS WEST, INC.\nThird Party\n" + tail)
    flags = check_metadata(text, read_metadata(text, "FC"), citation="2001 FCT 69")[1]
    assert "party:name-holds-a-role-word" in flags and "party" in doubtful_fields(flags)
    # 2012 FC 811: a lone "AND" line inside one party's name is kept; between two sides it is not part of a name
    head = "Date: 20120626\nDocket: IMM-8500-11\nCitation: 2012 FC 811\nBETWEEN:\nROBEN CORPUZ LEDDA\nApplicant\nand\nTHE MINISTER OF PUBLIC SAFETY\nAND\nEMERGENCY PREPAREDNESS\nRespondent\n" + tail
    assert [f.value for f in read_metadata(head, "FC").all("party")] == ["ROBEN CORPUZ LEDDA", "THE MINISTER OF PUBLIC SAFETY AND EMERGENCY PREPAREDNESS"]
    text = "Date: 20070404\nDocket: T-2145-05\nCitation: 2007 FC 362\nBETWEEN:\nLLOYD TRIESTINO\nPlaintiff\nand\nCHRISTINA BERRY\nand\nDefendant\nPLASTIC WASTE LTD.\nThird Party\n" + tail
    assert [f.value for f in read_metadata(text, "FC").all("party")] == ["LLOYD TRIESTINO", "CHRISTINA BERRY", "PLASTIC WASTE LTD."]
    back = "FEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET: IMM-8500-11\nSTYLE OF CAUSE: LEDDA v. MPSEP\n{block}"
    # 2001 FCT 1075: a degree after a lawyer's name: held
    text = head + back.format(block="APPEARANCES:\nMr. Roger D. Rodrigues, LL.B.\nFor the Applicant\nMs. Urszula Kaczmarczyk\nFor the Respondent\nSOLICITORS OF RECORD:\nGalati and Associates\nFor the Applicant\nAttorney General of Canada\nFor the Respondent\n")
    r = read_metadata(text, "FC")
    if any(f.value.endswith("LL.B.") for f in r.all("counsel")):
        assert "counsel:name-holds-a-stray-word" in check_metadata(text, r, citation="2012 FC 811")[1]
    # 2014 FC 653: a "REPRESENTATIONS:" sheet with side lines that end in "by counterclaim": held
    text = head + back.format(block="REPRESENTATIONS:\nKristina Dragaitis\nFor The Plaintiff/Defendant by counterclaim\nRobert A. Rastorp\nFor The Defendants/plaintiffs by counterclaim\n")
    r = read_metadata(text, "FC")
    assert r.first("counsel") or "counsel:side-lines-without-names" in check_metadata(text, r, citation="2012 FC 811")[1]
    # 2001 FCT 477: the date under the signature differs from the header date: held
    text = head + '"A. Judge"\nJUDGE\nOTTAWA, Ontario\nJune 28, 2012\n'
    flags = check_metadata(text, read_metadata(text, "FC"), citation="2012 FC 811")[1]
    assert "decision-date:differs-from-signature-date" in flags and "decision_date" in doubtful_fields(flags)
    text = head + '"A. Judge"\nJUDGE\nOTTAWA, Ontario\nJune 26, 2012\n'
    assert "decision-date:differs-from-signature-date" not in check_metadata(text, read_metadata(text, "FC"), citation="2012 FC 811")[1]


def test_faults_found_in_the_twenty_seventh_round():
    tail = "JUDGMENT AND REASONS\n[1] This is an action.\n"
    # 2024 FC 1912: a "REPRESENTATIVE PROCEEDING" heading between two files of one cover is not the start of a name
    text = "Date: 20241128\nDocket: T-436-15\nCitation: 2024 FC 1912\nBETWEEN:\nJEAN POWDER\nPlaintiffs\nand\nHIS MAJESTY THE KING\nDefendants\nREPRESENTATIVE PROCEEDING\nDocket: T-809-17\nAND BETWEEN:\nCHIEF BERNADETTE DUMAIS\nPlaintiffs\nand\nFORT MCMURRAY #468 FIRST NATION\nDefendants\n" + tail
    r = read_metadata(text, "FC")
    assert [f.value for f in r.all("party")] == ["JEAN POWDER", "HIS MAJESTY THE KING", "CHIEF BERNADETTE DUMAIS", "FORT MCMURRAY #468 FIRST NATION"]
    assert "party:name-holds-cover-text" not in check_metadata(text, r, citation="2024 FC 1912")[1]
    # ... and when such a heading still ends up inside a name, the party is held
    text = "Date: 20190531\nDocket: T-1673-17\nCitation: 2019 FC 766\nBETWEEN:\nPROPOSED CLASS PROCEEDING ANNETTE MCCOMB\nPlaintiff\nand\nHER MAJESTY THE QUEEN\nDefendant\n" + tail
    flags = check_metadata(text, read_metadata(text, "FC"), citation="2019 FC 766")[1]
    assert "party:name-holds-cover-text" in flags and "party" in doubtful_fields(flags)
    # 2021 FC 217: a role line the reader does not know, read into the middle of a block of names: held
    text = "Date: 20210310\nDocket: T-2135-16\nCitation: 2021 FC 217\nBETWEEN:\nJÉRÔME BACON ST-ONGE\nApplicant\nand\nTHE CONSEIL DES INNUS DE PESSAMIT AND DIANE RIVERIN\nRespondents in the Underlying Application\nand\nRENÉ SIMON, GÉRALD HERVIEUX\nAND\nKENNETH GAUTHIER\nRespondents\nORDER AND REASONS\n[1] Text.\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2021 FC 217")[1]
    assert not any("Underlying" in f.value for f in r.all("party")) or ("party:name-holds-a-role-word" in flags and "party" in doubtful_fields(flags))
    # a role word that is part of a description in ordinary case is not held
    text = "Date: 20210310\nDocket: T-2135-16\nCitation: 2021 FC 217\nBETWEEN:\nJOHN DOE and other persons unknown to the Plaintiffs who sell the goods\nDefendants\nand\nACME INC.\nPlaintiffs\n" + tail
    assert "party:name-holds-a-role-word" not in check_metadata(text, read_metadata(text, "FC"), citation="2021 FC 217")[1]
    # 2002 FCT 883: "Barrister & Solicitor" attached to a lawyer's name: held
    text = "Date: 20020815\nDocket: IMM-1-01\nNeutral Citation: 2002 FCT 883\nBETWEEN:\nSEBASTIAN MARIO\nApplicant\nand\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\nRespondent\nREASONS FOR ORDER\n[1] Text.\nFEDERAL COURT OF CANADA\nNAMES OF COUNSEL AND SOLICITORS OF RECORD\nDOCKET: IMM-1-01\nSTYLE OF CAUSE: MARIO v. MCI\nAPPEARANCES:\nMr Roderick H. McDowell Barrister & Solicitor\nFor the Applicant\nMs. Alexis Singer\nFor the Respondent\nSOLICITORS OF RECORD:\nHagan & McDowell\nFor the Applicant\nDepartment of Justice\nFor the Respondent\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2002 FCT 883")[1]
    assert not any("Barrister" in f.value for f in r.all("counsel")) or ("counsel:name-holds-a-stray-word" in flags and "counsel" in doubtful_fields(flags))

    # 2005 FC 421 (round 28): "Added Respondent" under a name is all role, no part of it is a name
    text = "Date: 20050329\nDocket: T-1066-04\nCitation: 2005 FC 421\nBETWEEN:\nJANICE MORGAN\nApplicant\nand\nALTA FLIGHTS (CHARTERS) INC.\nRespondent\nand\nTHE PRIVACY COMMISSIONER OF CANADA\nAdded Respondent\nREASONS FOR ORDER AND ORDER\n[1] Text.\n"
    r = read_metadata(text, "FC")
    assert [(f.value, f.attrs["role"]) for f in r.all("party")] == [("JANICE MORGAN", "applicant"), ("ALTA FLIGHTS (CHARTERS) INC.", "respondent"), ("THE PRIVACY COMMISSIONER OF CANADA", "respondent")]
    # 2025 CF 1371 (round 28): a French sheet with side lines under a heading the reader does not know: held
    text = "Date : 20250805\nDossier : T-1-25\nRéférence : 2025 CF 1371\nENTRE :\nALBERT DUTERVILLE\nRequérant\net\nPROCUREUR GÉNÉRAL DU CANADA\nIntimé\nJUGEMENT ET MOTIFS\n[1] Texte.\nCOUR FÉDÉRALE\nAVOCATS INSCRITS AU DOSSIER\nDOSSIER : T-1-25\nINTITULÉ : DUTERVILLE c PGC\nOBSERVATIONS ÉCRITES SOUMISES PAR :\nNora Demnati\nPour le requérant\nCatherine Laperrière\nPour L’intimé\nAVOCATS INSCRITS AU DOSSIER :\nND Legal\nMontréal, Québec\nPour le requérant\nProcureur général du Canada\nPour l’intimé\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2025 CF 1371")[1]
    assert r.first("counsel") or ("counsel:side-lines-without-names" in flags and "counsel" in doubtful_fields(flags))

    # 2004 FC 640 (round 28): an address printed inside a party block: held
    text = "Date: 20040430\nDocket: IMM-6416-02\nCitation: 2004 FC 640\nBETWEEN:\nMANSOOR JAVADINIA, c/o Canadian Legal Services,\nP.O. Box 32422, Dubaie U.A.E.\nApplicant,\n- and -\nTHE MINISTER OF CITIZENSHIP\nAND IMMIGRATION\nRespondent\nREASONS FOR ORDER\n[1] Text.\n"
    flags = check_metadata(text, read_metadata(text, "FC"), citation="2004 FC 640")[1]
    assert "party:name-holds-cover-text" in flags and "party" in doubtful_fields(flags)


def test_faults_found_in_the_twenty_ninth_round():
    # 2003 FC 859: another file after "Cross-reference:" on the cover's docket line: the docket is held
    text = "Date: 20030710\nCitation: 2003 FC 859\nDocket: IMM-2819-02 Cross-reference: IMM-2117-03\nBETWEEN:\nGALINA BORISOVA ET AL\nApplicants\nand\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\nRespondent\nREASONS FOR ORDER\n[1] Text.\n"
    flags = check_metadata(text, read_metadata(text, "FC"), citation="2003 FC 859")[1]
    assert "docket:line-names-another-file" in flags and "docket" in doubtful_fields(flags)
    plain = text.replace(" Cross-reference: IMM-2117-03", "")
    assert "docket:line-names-another-file" not in check_metadata(plain, read_metadata(plain, "FC"), citation="2003 FC 859")[1]
    # 2007 FC 533: a sentence of a second cover (a filed transcript) stored as a party: held
    text = "Date: 20070518\nDocket: DES-2-06\nCitation: 2007 FC 533\nBETWEEN:\nTHE ATTORNEY GENERAL OF CANADA\nApplicant\nand\nMOHAMMAD MOMIN KHAWAJA\nRespondent\nLet the attached certified transcript of my Reasons for Judgment delivered orally from the Bench at Ottawa, Ontario, now edited, be filed to comply with\nsection 51 of the Federal Court Act.\n\"Richard G. Mosley\"\nCourt File Number: DES-2-06 IN THE FEDERAL COURT OF CANADA\nBETWEEN:\nThe Attorney General of Canada\nApplicant\n- and -\nMohammad Momin Khawaja\nRespondent\nREASONS\n[1] Text.\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2007 FC 533")[1]
    assert any("Let the attached" in f.value for f in r.all("party"))  # still read (no value change in 1.32.0) ...
    assert "party:name-holds-cover-text" in flags and "party" in doubtful_fields(flags)  # ... and held
    # 2009 FC 118: a name, then "N/A", then the side line: nobody appeared for that side; counsel is held
    head = "Date: 20090204\nDocket: T-1426-06\nCitation: 2009 FC 118\nBETWEEN:\nTHE ATTORNEY GENERAL OF CANADA\nApplicant\nand\nDORIAN VAL BLONDAHL\nRespondent\nREASONS FOR ORDER\n[1] Text.\nFEDERAL COURT\nNAME OF COUNSEL AND SOLICITORS OF RECORD\nDOCKET: T-1426-06\nSTYLE OF CAUSE: ATTORNEY GENERAL OF CANADA V. DORIAN VAL BLONDAHL\nAPPEARANCES:\nMs. Tania Nolet\nFOR THE APPLICANT\n"
    text = head + "HRSDC Legal Services Unit\nN/A\nFOR THE RESPONDENT\nSOLICITORS OF RECORD:\nDepartment of Justice\nFOR THE APPLICANT\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2009 FC 118")[1]
    assert any(f.value == "HRSDC Legal Services Unit" for f in r.all("counsel"))
    assert "counsel:name-above-a-none-line" in flags and "counsel" in doubtful_fields(flags)
    # "N/A" directly under a side line holds nothing
    text = head + "N/A\nFOR THE RESPONDENT\nSOLICITORS OF RECORD:\nDepartment of Justice\nFOR THE APPLICANT\n"
    assert "counsel:name-above-a-none-line" not in check_metadata(text, read_metadata(text, "FC"), citation="2009 FC 118")[1]
    # 2012 FC 185: side words the reader does not know under a heading it does not know: counsel empty and held
    text = "Date: 20120213\nDocket: T-304-05\nCitation: 2012 FC 185\nBETWEEN:\nALBERT SINCLAIR, SR.\nApplicant\nand\nSPLIT LAKE FIRST NATION\nRespondent\nREASONS FOR ORDER AND ORDER\n[1] Text.\n“Roger R. Lafrenière”\nProthonotary\nSOLICITORS OF RECORD\nDOCKET: T-304-05\nSTYLE OF CAUSE: ALBERT SINCLAIR, SR. v\nSPLIT LAKE FIRST NATION\nREPRESENTATIONS BY:\nLARRY B. NASBERG\nFOR THE COMPLAINANT\n(JUDGMENT CREDITOR)\nN/A\nFOR THE EMPLOYER\n(JUDGMENT DEBTOR)\nSOLICITORS OF RECORD:\nLARRY B. NASBERG\nLegal Counsel\nWinnipeg, Manitoba\nFOR THE COMPLAINANT\n(JUDGMENT CREDITOR)\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2012 FC 185")[1]
    assert not r.first("counsel")
    assert "counsel:side-lines-without-names" in flags and "counsel" in doubtful_fields(flags)
    # 2006 FC 27: "resident on Reserves" in a printed description is not an address
    text = "Date: 20060113\nDocket: T-989-86\nCitation: 2006 FC 27\nBETWEEN:\nEUGENE HOULE\nOn his own behalf and on behalf of the Cree Tribe of Indians resident on Reserves #125 and #125A\nPlaintiffs\n- and -\nHER MAJESTY THE QUEEN\nDefendant\nREASONS FOR ORDER\n[1] Text.\n"
    assert "party:name-holds-cover-text" not in check_metadata(text, read_metadata(text, "FC"), citation="2006 FC 27")[1]


def test_faults_found_in_the_thirtieth_round():
    tail = "ORDER AND REASONS\n[1] Text.\n"
    # 2026 FC 317: "Non-Party Respondent" role line: half of the label left in the name: parties held
    text = "Date: 20260310\nDocket: T-1-25\nCitation: 2026 FC 317\nBETWEEN:\nHELLBOY PRODUCTIONS, INC.\nPlaintiff\nand\nDOE #1 ET AL.\n(SEE SCHEDULE 1 FOR LIST OF DEFENDANTS)\nDefendants\nand\nCOGECO CONNEXION INC.\nNon-Party Respondent\n(Plaintiff’s Disclosure Motion Only)\n" + tail
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2026 FC 317")[1]
    assert any("Non-Party" in f.value for f in r.all("party"))  # still read that way (no value change in 1.33.0) ...
    assert "party:name-holds-a-role-word" in flags and "party" in doubtful_fields(flags)  # ... and held
    # 2019 FC 214: the label and the next file's plaintiff run into one value: held
    text = "Date: 20190221\nDockets: T-2177-16\nT-463-17\nCitation: 2019 FC 214\nDocket: T-2177-16\nBETWEEN:\nME2 PRODUCTIONS, INC.\nPlaintiff\nand\nDOE #1 ET AL. (SEE SCHEDULE 1 FOR LIST OF DEFENDANTS)\nDefendants\nand\nAMANAH TECH INC., BELL CANADA\nNon-Party Respondents (Disclosure Motion Only)\nDocket: T-463-17\nAND BETWEEN:\nWWE STUDIOS FINANCE CORP.\nPlaintiff\nand\nDOE #1 ET AL. (SEE SCHEDULE 1 FOR LIST OF DEFENDANTS)\nDefendants\n" + tail
    flags = check_metadata(text, read_metadata(text, "FC"), citation="2019 FC 214")[1]
    assert "party" in doubtful_fields(flags)
    # 2021 FC 102: a job title on its own line stored as a person: counsel held
    head = "Date: 20210129\nDocket: T-374-19\nCitation: 2021 FC 102\nBETWEEN:\nNOVA-BIORUBBER GREEN TECHNOLOGIES, INC.\nPlaintiff\nand\nSUSTAINABLE DEVELOPMENT TECHNOLOGY CANADA\nDefendant\nREASONS FOR ASSESSMENT\n[1] Text.\nFEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET: T-374-19\nSTYLE OF CAUSE: NOVA v. SDTC\nAPPEARANCES:\n"
    text = head + "Dr. Anvar Buranov\nPresident/CEO\nFor The PLAINTIFF\n(SELF-REPRESENTED)\nKevin O’Brien\nFor The DEFENDANT\nSOLICITORS OF RECORD:\nOsler, Hoskin Harcourt LLP\nFor The defendant\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2021 FC 102")[1]
    assert any(f.value == "President/CEO" for f in r.all("counsel"))
    assert "counsel:name-holds-a-stray-word" in flags and "counsel" in doubtful_fields(flags)
    # 2010 FC 1107: a bracketed note on how counsel appeared, in the name: held
    text = head + "Daniel Ovadia (by teleconference)\nFOR THE PLAINTIFF\nDavid A. S. Mills\nFOR THE DEFENDANT\nSOLICITORS OF RECORD:\nMILLS & MILLS LLP\nFOR THE DEFENDANT\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2021 FC 102")[1]
    assert any("teleconference" in f.value for f in r.all("counsel"))
    assert "counsel:name-holds-a-stray-word" in flags and "counsel" in doubtful_fields(flags)
    # plain names are not held by the new rules
    text = head + "Daniel Ovadia\nFOR THE PLAINTIFF\nDavid A. S. Mills\nFOR THE DEFENDANT\nSOLICITORS OF RECORD:\nMILLS & MILLS LLP\nFOR THE DEFENDANT\n"
    flags = check_metadata(text, read_metadata(text, "FC"), citation="2021 FC 102")[1]
    assert "counsel:name-holds-a-stray-word" not in flags and "party:name-holds-a-role-word" not in flags


def test_faults_found_in_the_thirty_first_round():
    # 2023 FC 103: a further party under a role line the reader does not know: not stored, so parties held
    head = "Date: 20230123\nDocket: T-1909-21\nCitation: 2023 FC 103\nBETWEEN:\nMUNICIPALITY OF CHELSEA\nApplicant\nand\nATTORNEY GENERAL OF CANADA\nRespondent\n"
    text = head + "and\nNATIONAL CAPITAL COMMISSION\nTribunal in respect of which the application is made\nJUDGMENT AND REASONS\n[1] Text.\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2023 FC 103")[1]
    assert [f.value for f in r.all("party")] == ["MUNICIPALITY OF CHELSEA", "ATTORNEY GENERAL OF CANADA"]  # no value change in 1.34.0 ...
    assert "party:block-after-last-party-not-stored" in flags and "party" in doubtful_fields(flags)  # ... and held
    # the plain cover is not held
    text = head + "JUDGMENT AND REASONS\n[1] Text.\n"
    assert "party:block-after-last-party-not-stored" not in check_metadata(text, read_metadata(text, "FC"), citation="2023 FC 103")[1]
    # 2002 FCT 152: "WRITTEN SUBMISSIONS:" sheet, side words glued to the names: counsel empty and held
    head = "Date: 20020211\nDocket: T-2096-00\nNeutral citation: 2002 FCT 152\nBETWEEN:\nPFIZER CANADA INC. and PFIZER INC.\nApplicants\n- and -\nAPOTEX INC. and THE MINISTER OF HEALTH\nRespondents\nREASONS FOR ORDER AND ORDER\n[1] Text.\n\"Edmond P. Blanchard\"\nJudge\nFEDERAL COURT OF CANADA\nTRIAL DIVISION\nNAMES OF SOLICITORS AND SOLICITORS ON THE RECORD\nCOURT FILE NO.: T-2096-00\nSTYLE OF CAUSE: Pfizer Canada Inc. v. Apotex Inc.\nDATED: February 11, 2002\n"
    text = head + "WRITTEN SUBMISSIONS:\nMr. Anthony CreberFOR APPLICANT\nMr. Andrew R. BrodkinFOR RESPONDENT (APOTEX)\nMr. W.B. Woyiwada FOR RESPONDENT (MINSTER OF HEALTH)\nSOLICITORS OF RECORD:\nGowling Lafleur Henderson LLPFOR APPLICANT\nGoodmansFOR RESPONDENT (APOTEX)\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2002 FCT 152")[1]
    assert not r.first("counsel")
    assert "counsel:side-lines-without-names" in flags and "counsel" in doubtful_fields(flags)
    # no back sheet lines: nothing held
    assert "counsel:side-lines-without-names" not in check_metadata(head, read_metadata(head, "FC"), citation="2002 FCT 152")[1]


def test_fault_found_in_the_thirty_second_round():
    # 2008 FC 939: the respondent's own name on the sheet, no counsel entry and no in-person fact for that side: counsel held
    head = "Date: 20080811\nDocket: T-2233-07\nCitation: 2008 FC 939\nBETWEEN:\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\nAppellant\nand\nXIN ZHOU\nRespondent\nREASONS FOR ORDER AND ORDER\n[1] Text.\n“Luc Martineau”\nJudge\nFEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET: T-2233-07\nSTYLE OF CAUSE: MCI v. XIN ZHOU\nAPPEARANCES:\n"
    text = head + "Banafsheh Sokhansanj\nFOR THE APPELLANT\nXin Zhou\nFOR THE RESPONDENT\nSOLICITORS OF RECORD:\nJohn H. Sims Q.C.\nDeputy Attorney General of Canada\nFOR THE APPELLANT\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2008 FC 939")[1]
    assert [f.value for f in r.all("counsel")] == ["Banafsheh Sokhansanj"] and not r.first("self_represented")  # no value change in 1.35.0 ...
    assert "counsel:party-in-person-not-recorded" in flags and "counsel" in doubtful_fields(flags)  # ... and held
    # a lawyer for each side: not held
    text = head + "Banafsheh Sokhansanj\nFOR THE APPELLANT\nDaniel McLeod\nFOR THE RESPONDENT\nSOLICITORS OF RECORD:\nJohn H. Sims Q.C.\nDeputy Attorney General of Canada\nFOR THE APPELLANT\n"
    assert "counsel:party-in-person-not-recorded" not in check_metadata(text, read_metadata(text, "FC"), citation="2008 FC 939")[1]


def test_faults_found_in_the_thirty_third_round():
    # 2016 FC 929: a schedule of an Act printed after the sheet is read into the solicitors block, and "for himself or herself ...
    # in his or her own name" gives an in-person fact although both sides have counsel: counsel and the fact are held
    head = "Date: 20160815\nDocket: T-1583-14\nCitation: 2016 FC 929\nBETWEEN:\nROYAL CONSERVATORY OF MUSIC\nApplicant\nand\nNOVUS VIA MUSIC GROUP INC.\nRespondent\nJUDGMENT AND REASONS\n[1] Text.\n\"Alan S. Diner\"\nJudge\nFEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET: T-1583-14\nSTYLE OF CAUSE: ROYAL CONSERVATORY OF MUSIC v NOVUS VIA MUSIC GROUP INC.\nAPPEARANCES:\nPeter E.J. Wells\nFor The Applicant\nHoward P. Knopf\nFor The Respondent\nSOLICITORS OF RECORD:\nMcMillan LLP\nToronto, Ontario\nFor The Applicant\nMacera, Jarzyna LLP\nOttawa, Ontario\nFor The Respondent\n"
    schedule = "SCHEDULE A\nCopyright Act, RSC, 1985, c C-42\n41.23 (1) Subject to this section, the owner of any copyright may individually for himself or herself, as a party to the proceedings in his or her own name, protect and enforce any right that he or she holds.\n[…]\n(a) the good faith or bad faith of the defendant;\n"
    text = head + schedule
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2016 FC 929")[1]
    assert [f.value for f in r.all("counsel")] == ["Peter E.J. Wells", "Howard P. Knopf"] and r.first("self_represented")  # no value change in 1.36.0 ...
    assert "counsel:in-person-fact-outside-the-sheet" in flags and {"counsel", "self_represented"} <= doubtful_fields(flags)  # ... and held
    # the sheet alone: no in-person fact, nothing held
    r = read_metadata(head, "FC")
    assert not r.first("self_represented") and check_metadata(head, r, citation="2016 FC 929")[1] == []
    # a party in person named in the solicitors block with a short side line: the fact stands, not held by this flag
    text = head.replace("Macera, Jarzyna LLP\nOttawa, Ontario\nFor The Respondent\n", "Howard P. Knopf\nOttawa, Ontario\nFor The Respondent, on his own behalf\n")
    assert "counsel:in-person-fact-outside-the-sheet" not in check_metadata(text, read_metadata(text, "FC"), citation="2016 FC 929")[1]
    # the same under the older heading "SOLICITORS ON THE RECORD:" (2002 FCT 917): not held by this flag either
    text = text.replace("SOLICITORS OF RECORD:", "SOLICITORS ON THE RECORD:")
    r = read_metadata(text, "FC")
    assert r.first("self_represented") and "counsel:in-person-fact-outside-the-sheet" not in check_metadata(text, r, citation="2016 FC 929")[1]

    # 2001 FCT 498: "Teleconference: Mr. Norm Cuddy, and": a label stored inside a name: counsel held
    head = "Date: 20010418\nDocket: T-2407-96\nNeutral citation: 2001 FCT 498\nBETWEEN:\nGEORGE WILLIAM HARRIS\nPlaintiff\n-and-\nHER MAJESTY THE QUEEN\nDefendant\nREASONS FOR ORDER AND ORDER\n[1] Text.\n\"E. Heneghan\"\nJ.F.C.C.\nFEDERAL COURT OF CANADA\nTRIAL DIVISION\nNAMES OF COUNSEL AND SOLICITORS OF RECORD\nDOCKET: T-2407-96\nSTYLE OF CAUSE: George William Harris v. Her Majesty the Queen\nDATED: April 18, 2001\nAPPEARANCES BY:\n"
    tail = "Mr. Michael Conner\nFor the Plaintiff\nMr. Peter Kremer\nFor the Defendant\nSOLICITORS OF RECORD:\nPublic Interest Law Centre\nWinnipeg, Manitoba\nFor the Plaintiff\nMorris Rosenberg\nDeputy Attorney General of Canada\nFor the Defendant\n"
    text = head + "Teleconference: Mr. Norm Cuddy, and\n" + tail
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2001 FCT 498")[1]
    assert [f.value for f in r.all("counsel")][0] == "Teleconference: Mr. Norm Cuddy"  # no value change in 1.36.0 ...
    assert "counsel:name-holds-a-label" in flags and "counsel" in doubtful_fields(flags)  # ... and held
    # the same sheet with no label: not held by this flag
    text = head + "Mr. Norm Cuddy\n" + tail
    assert "counsel:name-holds-a-label" not in check_metadata(text, read_metadata(text, "FC"), citation="2001 FCT 498")[1]

    # 2004 FC 1467: "Karen Jones / APPLICANT / FOR RESPONDENTS": two side lines of different sides under one name: counsel held
    head = "Date: 20041021\nDocket: T-1533-02\nCitation: 2004 FC 1467\nBETWEEN:\nLAWRENCE AGECOUTAY\nApplicant\nand\nHER MAJESTY THE QUEEN IN RIGHT OF CANADA\nRespondent\nREASONS FOR ORDER\n[1] Text.\n\"John A. Hargrave\"\nProthonotary\nFEDERAL COURT\nNAMES OF COUNSEL AND SOLICITORS OF RECORD\nDOCKET: T-1533-02\nSTYLE OF CAUSE: Lawrence Agecoutay v. Her Majesty the Queen in Right of Canada\nDATED: 21 October 2004\nWRITTEN REPRESENTATIONS BY:\n"
    text = head + "(No representations filed)\nKaren Jones\nAPPLICANT\nFOR RESPONDENTS\nSOLICITORS OF RECORD:\nLawrence Agecoutay\nRegina, Saskatchewan\nMorris A Rosenberg\nDeputy Attorney General of Canada\nAPPLICANT on his own behalf\nFOR RESPONDENTS\n"
    r = read_metadata(text, "FC")
    flags = check_metadata(text, r, citation="2004 FC 1467")[1]
    assert [(f.value, f.attrs.get("side")) for f in r.all("counsel")] == [("Karen Jones", "applicant")]  # no value change in 1.36.0 (the side is wrong) ...
    assert "counsel:two-side-lines-under-one-name" in flags and "counsel" in doubtful_fields(flags)  # ... and held
    # one side line under each name: not held by this flag
    text = head + "Lawrence Agecoutay\nFOR THE APPLICANT\nKaren Jones\nFOR RESPONDENTS\nSOLICITORS OF RECORD:\nMorris A Rosenberg\nDeputy Attorney General of Canada\nFOR RESPONDENTS\n"
    assert "counsel:two-side-lines-under-one-name" not in check_metadata(text, read_metadata(text, "FC"), citation="2004 FC 1467")[1]


def test_hearing_days_keeps_every_day_of_a_multi_day_hearing():
    from backend.ingest_v2.metadata import hearing_days

    assert hearing_days("June 12 and 13, 2019") == ["2019-06-12", "2019-06-13"]
    assert hearing_days("June 12, 13 and 14, 2019") == ["2019-06-12", "2019-06-13", "2019-06-14"]
    assert hearing_days("June 12-14, 2019") == ["2019-06-12", "2019-06-13", "2019-06-14"]
    assert hearing_days("les 12 et 13 juin 2019") == ["2019-06-12", "2019-06-13"]
    assert hearing_days("12 to 14 June 2019") == ["2019-06-12", "2019-06-13", "2019-06-14"]
    # one full date, or an impossible day: nothing here (find_dates reads single dates)
    assert hearing_days("January 5, 2022") == []
    assert hearing_days("June 30 and 31, 2019") == []


def test_party_names_one_per_line_only_when_nothing_joins_the_lines():
    t = FC_EN.replace("JOHN SMITH\nApplicant", "KHOSROW BIDGOLI\nSOHEILA POUZESHI\nApplicants")
    r = read_metadata(t, "FC")
    assert [f.value for f in r.all("party")][0] == "KHOSROW BIDGOLI SOHEILA POUZESHI"
    assert [f.value for f in r.all("party_name") if f.attrs.get("role") == "applicant"] == ["KHOSROW BIDGOLI", "SOHEILA POUZESHI"]
    t = FC_EN.replace("JOHN SMITH\nApplicant", "THE MINISTER OF PUBLIC SAFETY AND\nEMERGENCY PREPAREDNESS\nApplicant")
    r = read_metadata(t, "FC")
    assert [f.value for f in r.all("party_name") if f.attrs.get("role") == "applicant"] == ["THE MINISTER OF PUBLIC SAFETY AND EMERGENCY PREPAREDNESS"]


def test_a_block_repeated_in_a_second_cover_is_not_a_party_left_out():
    t = FC_EN.replace("JUDGMENT AND REASONS", "Docket: IMM-1235-21\nBETWEEN:\nJANE SMITH\nApplicant\nand\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\nRespondent\nJUDGMENT AND REASONS", 1)
    r = read_metadata(t, "FC")
    assert [f.value for f in r.all("party")] == ["JOHN SMITH", "THE MINISTER OF CITIZENSHIP AND IMMIGRATION", "JANE SMITH"]
    assert "party:block-after-last-party-not-stored" not in check_metadata(t, r)[1]


def test_solicitor_town_and_barrister_words_are_taken_off_the_name():
    text = FC_EN.split("APPEARANCES:")[0] + (
        "APPEARANCES:\nJane Roe\nFor The Applicant\nBob Two\nFor The Respondent\n[1] A footnote under the names.\n"
        "SOLICITORS OF RECORD:\nRoe Law Office, Barristers and Solicitors\nThunder Bay, Ontario\nFor The Applicant\n"
        "Attorney General of Canada Toronto, Ontario\nFor The Respondent\n"
    )
    r = read_metadata(text, "FC")
    assert [(f.value, f.attrs["kind"], f.attrs["side"]) for f in r.all("solicitor")] == [
        ("Roe Law Office", "firm", "applicant"), ("Thunder Bay, Ontario", "place", "applicant"), ("Attorney General of Canada", "government", "respondent")]
    assert [f.attrs["side"] for f in r.all("solicitor_mark")] == ["applicant"]
    assert [f.value for f in r.all("counsel")] == ["Jane Roe", "Bob Two"]
    assert not [f for f in check_metadata(text, r)[1] if f.startswith(("counsel:", "solicitor:"))]


def test_scc_headnote_counsel_and_solicitor_lines():
    scc = (
        "Supreme Court of Canada\nR. v. Example, 2010 SCC 5\nHer Majesty The Queen Appellant\nv.\nJohn Example Respondent\n"
        "Coram: McLachlin C.J. and Binnie J.\nAPPEAL from a judgment of the Court of Appeal.\n"
        "Jane Roe, Q.C., and Bob Two, for the appellant.\nCara Three, for the respondent.\n"
        "Solicitor for the appellant: Attorney General of Ontario, Toronto.\nSolicitors for the respondent: Three & Four LLP, Ottawa.\n"
        "The judgment of the Court was delivered by\nBinnie J. —\n1 This is an appeal.\n"
    )
    r = read_metadata(scc, "SCC")
    assert [(f.value, f.attrs["side"]) for f in r.all("counsel")] == [("Jane Roe", "appellant"), ("Bob Two", "appellant"), ("Cara Three", "respondent")]
    assert [(f.value, f.attrs["kind"], f.attrs["side"]) for f in r.all("solicitor")] == [
        ("Attorney General of Ontario", "government", "appellant"), ("Three & Four LLP", "firm", "respondent")]


def test_aka_line_stays_with_the_name_above():
    t = FC_EN.replace("JOHN SMITH\nApplicant", "KAI XIAN CHEN\n(a.k.a. WEN LE CHEN)\nApplicant")
    r = read_metadata(t, "FC")
    assert [f.value for f in r.all("party_name") if f.attrs.get("role") == "applicant"] == ["KAI XIAN CHEN (a.k.a. WEN LE CHEN)"]


def test_attorney_general_party_is_kept_as_its_own_solicitor():
    t = FC_EN.replace("THE MINISTER OF CITIZENSHIP AND IMMIGRATION\nRespondent", "ATTORNEY GENERAL OF CANADA\nRespondent", 1)
    text = t.split("APPEARANCES:")[0] + (
        "APPEARANCES:\nJane Roe\nFor The Applicant\nBob Two\nFor The Respondent\n"
        "SOLICITORS OF RECORD:\nRoe LLP\nToronto, Ontario\nFor The Applicant\nAttorney General of Canada\nCalgary, Alberta\nFor The Respondent\n"
    )
    r = read_metadata(text, "FC")
    assert ("Attorney General of Canada", "respondent") in [(f.value, f.attrs["side"]) for f in r.all("solicitor")]


def test_solicitor_lines_that_name_no_one_and_jumbled_sides():
    text = FC_EN.split("APPEARANCES:")[0] + (
        "APPEARANCES:\nJane Roe\nFor The Applicant\nBob Two\nFor The Respondent\n"
        "SOLICITORS OF RECORD:\nMLT Aikins LLP Calgary, Alberta\nFor The Applicant\nN/O\n(CROWN)\nAttorney General of Canada\nFor The Respondent\n"
    )
    r = read_metadata(text, "FC")
    assert [f.value for f in r.all("solicitor")] == ["MLT Aikins LLP", "Attorney General of Canada"]
    jumbled = FC_EN.split("APPEARANCES:")[0] + (
        "APPEARANCES:\nJane Roe\nFor The Applicant\nBob Two\nFor The Respondent\n"
        "SOLICITORS OF RECORD:\nRoe LLP\nJustice Canada\nFor The Applicant\nFor The Respondent\n"
    )
    flags = check_metadata(jumbled, read_metadata(jumbled, "FC"))[1]
    assert "solicitor:side-labels-in-a-row" in flags and "solicitor" in doubtful_fields(flags)


def test_scc_french_and_run_on_solicitor_lines():
    scc = (
        "Supreme Court of Canada\nRotondo v. The Queen, [1964] S.C.R. 140\nHenri Rotondo Appelant;\net\nSa Majesté La Reine Intimée.\n"
        "Coram: Les Juges Taschereau et Fauteux.\n1 Appeal text.\n"
        "Appeal dismissed. Solicitors for the appellant: Fortin, Le Bouthillier, Québec.\n"
        "Procureur de l'intimée: Michael Franklin, Montréal.\n"
    )
    r = read_metadata(scc, "SCC")
    assert [(f.value, f.attrs["side"]) for f in r.all("solicitor")] == [("Fortin, Le Bouthillier", "appellant"), ("Michael Franklin", "respondent")]


def test_counsel_name_run_into_the_attorney_general_line_is_held():
    base = FC_EN.split("APPEARANCES:")[0] + "APPEARANCES:\nJane Roe\nFor The Applicant\nAmanda Lord\nFor The Respondent\nSOLICITORS OF RECORD:\nRoe LLP\nFor The Applicant\n{line}\nFor The Respondent\n"
    run_on = base.format(line="Amanda Lord Attorney General of Canada")
    flags = check_metadata(run_on, read_metadata(run_on, "FC"))[1]
    assert "solicitor:names-run-together" in flags and "solicitor" in doubtful_fields(flags)
    for ok in ("Shalene Curtis-Micallef Deputy Attorney General of Canada", "Attorney General of Canada", "Ministry of the Attorney General"):
        text = base.format(line=ok)
        assert "solicitor:names-run-together" not in check_metadata(text, read_metadata(text, "FC"))[1], ok


def test_solicitor_lines_that_are_not_names_are_held_or_cleaned():
    head = FC_EN.split("APPEARANCES:")[0] + "APPEARANCES:\nJane Roe\nFor The Applicant\nBob Two\nFor The Respondent\nSOLICITORS OF RECORD:\n"
    for line, flag in (
        ("Waldman & Associates for Plaintiff – Kassim Mohamed", "solicitor:name-holds-a-side-label"),
        ("c) au paiement des droits afférents;", "solicitor:unreadable-line"),
        ("Stewart McKelvey Saint John NB Linden & Associates", "solicitor:names-run-together"),
        ("Viken G. Artinian for", "solicitor:name-cut-at-line-end"),
    ):
        text = head + f"Roe LLP\nFor The Applicant\n{line}\nFor The Respondent\n"
        flags = check_metadata(text, read_metadata(text, "FC"))[1]
        assert flag in flags and "solicitor" in doubtful_fields(flags), line
    text = head + "Martine Nantel, Counsel\nFor The Applicant\nMORRIS ROSENBERG\nDEPUTY ATTORNEY GENERAL\nOF CANADA\nFor The Respondent\n"
    r = read_metadata(text, "FC")
    assert [f.value for f in r.all("solicitor")] == ["Martine Nantel", "MORRIS ROSENBERG", "DEPUTY ATTORNEY GENERAL OF CANADA"]
    assert not [f for f in check_metadata(text, r)[1] if f.startswith("solicitor:")]
    text = head + "Cox & Palmer\nSt. John's, Newfoundland and Labrador\nFor The Applicant\nAttorney General of Canada\nFor The Respondent\n"
    assert "solicitor:names-run-together" not in check_metadata(text, read_metadata(text, "FC"))[1]


def test_side_label_whose_note_runs_on_holds_counsel():
    head = FC_EN.split("APPEARANCES:")[0]
    text = head + ("APPEARANCES:\nMr. Michael Swinwood\nFor the Applicant (John Susin, President of Trevor\nNicholas Construction Company Limited.\n"
                   "Mr. P. Christopher Parke\nFor the Respondent\nSOLICITORS OF RECORD:\nRoe LLP\nFor The Applicant\nAttorney General of Canada\nFor The Respondent\n")
    flags = check_metadata(text, read_metadata(text, "FC"))[1]
    assert "counsel:side-note-runs-on" in flags and "counsel" in doubtful_fields(flags)


def test_keyword_line_country_that_the_reasons_contradict_is_not_stored():
    base = RPD_FORM.replace("[1] XXXX XXXX, a citizen of Sri Lanka, claims", "[1] XXXX XXXX, born on XXXX XXXX, 1946, is a Mexican citizen. She claims")
    base = base.replace("July 20, 2012\nDate\n", "July 20, 2012\nDate\nREFUGEE PROTECTION DIVISION / CREDIBILITY / MALE / NEGATIVE / {k}\n---------------\n")
    r = read_metadata(base.format(k="NIGERIA"), "RPD")
    assert r.value("claimant_country") != "Nigeria" and "country:differs-from-keyword-line" in r.flags
    assert read_metadata(base.format(k="MEXICO"), "RPD").value("claimant_country") == "Mexico"


def test_rpd_claim_of_a_named_claimant_is_rejected_counts_as_a_result():
    text = RPD_FORM.replace("[1.1] The panel determines that the claimants are not Convention refugees.\n", "").replace(
        "[3] The panel finds that the claimants are not Convention refugees. The claims are rejected.\n",
        "[3] For these reasons, the refugee protection claim of XXXX XXXX is rejected.\n")
    assert read_metadata(text, "RPD").value("outcome") == "negative"


def test_country_in_doubt_when_born_elsewhere_stateless_or_family_of_another_nationality():
    for extra in ("She was born in Somalia and moved later.", "Her father is a Haitian citizen.", "She was stateless for some years."):
        text = RPD_FORM.replace("claims refugee protection with her minor son.\n", f"claims refugee protection with her minor son. {extra}\n")
        r = read_metadata(text, "RPD")
        flags = check_metadata(text, r)[1]
        assert "country:other-nationality-named" in flags and "claimant_country" in doubtful_fields(flags), extra
    text = RPD_FORM.replace("claims refugee protection with her minor son.\n", "claims refugee protection with her minor son. She was born in Sri Lanka.\n")
    assert "country:other-nationality-named" not in check_metadata(text, read_metadata(text, "RPD"))[1]
