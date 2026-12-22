"""Outcome reader 4: one ruling sentence at a time, then short decisions of every kind, in English and in French."""

import pytest

from backend.ingest_v2.outcome_rules import read_french, read_outcome
from backend.ingest_v2.outcome_rules.french import load, pack, unpack
from backend.ingest_v2.outcome_rules.rulings import find_rulings

# what is ruled on + A granted, D dismissed, M in part; "" = no ruling at all
SENTENCES = """
appealD | For all of these reasons, the appeal from Prothonotary Lafrenière's June 22, 2001, decision is dismissed with costs in any event of the cause.
appealA | For these reasons, the appeal from Prothonotary Hargrave's May 14, 2002 order is allowed with costs.
jrD | Accordingly, I refuse to grant public interest standing to the applicant and dismiss this application for judicial review.
jrD | The matter before the Court is moot and for the above reasons the application for judicial review will be dismissed.
jrD | The panel was bound to dismiss the claim and I in turn dismiss the application for judicial review.
jrA | I hold that the application for judicial review should be allowed.
jrA | It is for these reasons that the judicial review application by the applicant was allowed.
motionD | The prothonotary was accordingly right to homologate the award and the motion appealing his decision is dismissed with costs.
motionD | The appellant's motion to argue his proposed constitutional issues is dismissed without costs.
motionD | I am convinced that the defendants have brought this motion before the wrong division of this Court and this motion for a stay should be dismissed with costs.
motionD | The proposed question will not have any beneficial effect on the pending litigation and I shall dismiss the motion.
motionD | In the result I am going to dismiss all of the motions.
motionD | For these reasons, the motion to vacate the January 26, 2004 injunction was dismissed.
motionD | Since the applicant has not satisfied me that denying his stay application will result in irreparable harm, his application for a stay is denied.
motionA | The stay is granted until the application is heard.
appealM | THIS COURT ORDERS that the present Appeal is allowed but only to the limit stated in the reasons provided
appealM | I would therefore amend the Prothonotary's order to incorporate the foregoing changes but otherwise dismiss these appeals.
appA | For the foregoing reasons, this application is allowed for a declaration that the letter dated August 1, 2000 does not comply with the Regulations.
sideA | Paragraphs 7 and 9 of the Statement of Defence are struck.
jrM | For these reasons, I have decided to allow in part this application for judicial review.
decisionSA | The appeal from the Order of the Prothonotary is granted and that Order, dismissing the application for judicial review for delay, is quashed.
appD | The Application for Authorization and Judicial Review is stricken out.
| Had I reached that point, I would dismiss the application.
| The defendant shall file its record within 20 days, in default of which the action shall be dismissed.
| There is no basis to intervene and set aside the decision.
| The costs of this motion are granted to the plaintiff.
| The Board was not convinced that the claim should be allowed.
| The Minister asks that the application be dismissed.
| The Applicant argues that the appeal from the officer's decision was dismissed without reasons.
| The respondent argued that the motion is granted only in rare cases.
"""


@pytest.mark.parametrize("line", SENTENCES.strip().splitlines())
def test_one_sentence(line):
    expected, sentence = (part.strip() for part in line.split("|", 1))
    found = find_rulings(sentence, 0, len(sentence))
    assert (found[-1].matter + found[-1].result if found else "") == expected


HEAD = "Date: 20240105\nDocket: IMM-11-23\nCitation: 2024 FC 10\nBETWEEN:\nJOHN SMITH\nApplicant\nand\nTHE MINISTER\nRespondent\n{title}\n"
REASONS = "[1] The applicant seeks {asked}.\n" + "".join(f"[{n}] The officer looked at the evidence and wrote about it at length.\n" for n in range(2, 12))
END = "\n“Mary Jones”\nJudge\nFEDERAL COURT\nSOLICITORS OF RECORD\n"
REVIEW = "judicial review of a decision of an officer"


def decision(last_words, order, asked=REVIEW, title="JUDGMENT AND REASONS"):
    return HEAD.format(title=title) + REASONS.format(asked=asked) + f"[12] {last_words}\n{order}" + END


@pytest.mark.parametrize(
    ("text", "kind", "result", "flagged"),
    [
        (decision("The application is dismissed.", "JUDGMENT\nTHIS COURT’S JUDGMENT is that the application for judicial review is dismissed."), "case", "dismissed", False),
        (decision("The application is allowed.", "JUDGMENT\nTHIS COURT’S JUDGMENT is that the application for judicial review is allowed and the matter is sent back to another officer."), "case", "granted", False),
        (
            decision("The motion is dismissed.", "ORDER\nTHIS COURT ORDERS that the motion is dismissed with costs.", "an order extending the time to file affidavits, by way of motion", "ORDER AND REASONS"),
            "motion", "dismissed", False,
        ),
        # Rule 74: the document that opened the case is taken off the file, and the word "dismissed" is never written
        (
            decision("The appeal has no chance of success.", "ORDER\nTHIS COURT ORDERS that the statement of claim shall be removed from the Court file.", "damages from the respondent", "ORDER AND REASONS"),
            "case", "dismissed", False,
        ),
        # a judge steps aside: nobody won
        (
            decision("I cannot hear this matter.", "ORDER\nTHIS COURT ORDERS that he recuse himself from sitting on this trial and that the matter be remitted to the Chief Justice of this Court to be set down for hearing by another judge.", "nothing today", "ORDER"),
            "order", None, False,
        ),
        ("", "no_text", None, False),
    ],
)
def test_a_short_decision(text, kind, result, flagged):
    found = read_outcome(text, "FC")
    assert (found.kind, found.result, found.flagged) == (kind, result, flagged), found
    if result:
        assert text[found.quote_start : found.quote_end].strip() and found.quote_language == "en"


FRENCH = (
    "Date : 20230405\nDossier : IMM-2830-23\nRéférence : 2023 CF 1619\nENTRE :\nJEAN TREMBLAY\ndemandeur\net\nLE MINISTRE\ndéfendeur\nJUGEMENT ET MOTIFS\n"
    "[1] Le demandeur demande le contrôle judiciaire d’une décision de la SAR.\n"
    + "".join(f"[{n}] La SAR a examiné la preuve et a expliqué pourquoi elle ne la retient pas dans ce dossier.\n" for n in range(2, 12))
    + "[12] La décision de la SAR est raisonnable et le contrôle judiciaire est {0}.\n"
    "JUGEMENT dans le dossier IMM-2830-23\nLA COUR REND LE JUGEMENT suivant :\nLe contrôle judiciaire est {0}.\n"
    "« Marie Roy »\nJuge\nCOUR FÉDÉRALE\nAVOCATS INSCRITS AU DOSSIER\n"
)


@pytest.mark.parametrize(("word", "result"), [("rejeté", "dismissed"), ("accueilli", "granted")])
def test_a_decision_published_only_in_french(word, result):
    found = read_outcome(FRENCH.format(word), "FC")
    assert (found.kind, found.result, found.flagged, found.quote_language) == ("case", result, False, "fr"), found


def test_the_french_version_settles_an_english_text_without_a_ruling():
    english = decision("I have looked at everything the parties said.", "", asked="an answer")
    alone, beside = read_outcome(english, "FC"), read_outcome(english, "FC", read_french(FRENCH.format("rejeté"), "FC"))
    assert alone.result is None
    assert (beside.result, beside.quote_language, beside.quote_start) == ("dismissed", "fr", None)


def test_what_is_kept_of_a_french_version_reads_the_same():
    reading = read_french(FRENCH.format("rejeté"), "FC")
    court, citation, parts = pack("FC", "2023 FC 1619", reading)
    kept = unpack(court, parts)
    assert citation == "2023 FC 1619" and (kept.result, kept.kind, kept.source) == (reading.result, reading.kind, reading.source)
    english = decision("I have looked at everything the parties said.", "", asked="an answer")
    assert read_outcome(english, "FC", kept) == read_outcome(english, "FC", reading)


def test_the_french_file_covers_the_three_courts():
    french = load()
    count = {court: sum(key[0] == court for key in french) for court in ("FC", "FCA", "SCC")}
    assert min(count.values()) > 4000 and sum(count.values()) == len(french)


SUPREME_COURT = (
    "Supreme Court of Canada\nSmith v. Jones, [1990] 1 S.C.R. 1\nHeld: The appeal should be {held}.\nThe judgment of the Court was delivered by\n"
    "LA FOREST J. -- This case is about a contract.\n" + "The parties signed it and then disagreed about what it meant.\n" * 20 + "I would {verb} the appeal.\nAppeal {line} with costs.\nSolicitors for the appellant: Roe & Co.\n"
)


@pytest.mark.parametrize(("held", "verb", "result"), [("dismissed", "dismiss", "dismissed"), ("allowed", "allow", "granted")])
def test_the_supreme_court_prints_its_result(held, verb, result):
    found = read_outcome(SUPREME_COURT.format(held=held, verb=verb, line=held), "SCC")
    assert (found.kind, found.result, found.flagged) == ("case", result, False), found
    assert found.quote.startswith("Appeal " + held)


HEADNOTE = (
    "Supreme Court of Canada\nSmith v. Jones, [1990] 1 S.C.R. 1\n{appeals}\nRichard Roe, for the appellant.\nThe judgment of the majority was delivered by\n"
    "LA FOREST J. -- This case is about a contract.\n" + "The parties signed it and then disagreed about what it meant.\n" * 20
    + "I would {majority} the appeal.\nThe following are the reasons delivered by\nCORY J. (dissenting) -- I would {dissent} the appeal.\n{line}\nSolicitors for the appellant: Roe & Co.\n"
)
FROM_ONTARIO, FROM_QUEBEC = (f"APPEAL from a judgment of the Court of Appeal {place}, dismissing the action. Appeal " for place in ("for Ontario", "of Quebec"))


@pytest.mark.parametrize(
    ("appeals", "line", "result"),
    [
        # the last opinion is a dissent: the printed result decides, not the last "I would"
        (FROM_ONTARIO + "dismissed, Cory J. dissenting.", "Appeal dismissed, Cory J. dissenting.", "dismissed"),
        (FROM_ONTARIO + "dismissed.", "Judgment accordingly.", "dismissed"),
        # two appeals that end differently
        (FROM_ONTARIO + "dismissed.\n" + FROM_QUEBEC + "allowed.", "Judgment accordingly.", "granted_in_part"),
    ],
)
def test_the_supreme_court_prints_its_result_in_the_headnote_too(appeals, line, result):
    text = HEADNOTE.format(appeals=appeals, line=line, majority="dismiss", dissent="allow")
    found = read_outcome(text, "SCC")
    assert (found.kind, found.result, found.flagged) == ("case", result, False), found


def test_the_supreme_court_rules_from_the_bench():
    text = "Smith v. Jones, 2026 SCC 99\nThe judgment of the Court was delivered orally by\nThe Chief Justice — We are all of the view to dismiss the appeal, substantially for the reasons of the majority of the Court of Appeal.\n"
    found = read_outcome(text, "SCC")
    assert (found.kind, found.result, found.flagged) == ("case", "dismissed", False), found


MOTION_IN_AN_ACTION = "an order for the production of documents. The plaintiff brings this motion against the defendant"
STRIKE = "an order striking out the plaintiff's statement of claim. The defendant brings this motion"
FROM_PROTHONOTARY = "to set aside an order of Prothonotary Morneau. This is an appeal under Rule 51"
FOR_JUDGMENT = "summary judgment. The plaintiff brings this motion for summary judgment against the defendant"


@pytest.mark.parametrize(
    ("asked", "order", "kind", "result"),
    [
        # the case, or only a motion in it
        (FROM_PROTHONOTARY, "the appeal is dismissed with costs.", "motion", "dismissed"),
        (FROM_PROTHONOTARY, "the appeal is allowed and the order of the Prothonotary is set aside.", "motion", "granted"),
        (FROM_PROTHONOTARY, "the appeal is dismissed and the statement of claim is struck out, without leave to amend.", "case", "dismissed"),
        (MOTION_IN_AN_ACTION, "this application is dismissed.", "motion", "dismissed"),
        (STRIKE, "the motion to strike the plaintiff's statement of claim is granted.", "case", "dismissed"),
        (STRIKE, "the motion is granted and the action is dismissed.", "case", "dismissed"),
        (STRIKE, "the statement of claim is struck out, with leave to amend within 30 days.", "motion", "granted"),
        (STRIKE, "the action on behalf of John Smith is dismissed and John Smith is hereby struck out as a party to this action.", "motion", "granted"),
        (STRIKE, "the plaintiff's application is struck to the extent only that it relies on powers under the Act.", "motion", "granted_in_part"),
        # judgment without a trial: for whom?
        (FOR_JUDGMENT, "the plaintiff's motion for summary judgment is granted.", "case", "granted"),
        (FOR_JUDGMENT.replace("plaintiff", "minister").replace("The minister", "The defendant"), "the defendant's motion for summary judgment is granted.", "case", "dismissed"),
        (FOR_JUDGMENT, "the defendants' motion is dismissed and judgment is granted in favour of the plaintiffs.", "case", "granted"),
        # stays and contempt have a name of their own
        ("a stay of removal", "the motion for a stay of removal is granted until the application is heard.", "stay", "granted"),
        ("a stay of removal", "the motion for a stay of removal is dismissed.", "motion", "dismissed"),
        ("an order finding the respondent in contempt of court", "the contempt proceeding is dismissed with costs.", "contempt", "dismissed"),
        ("an order finding the respondent in contempt of court", "the respondent is guilty of contempt of court and shall pay a fine of $3,000.", "contempt", "granted"),
        # dismissed, whatever else the order says beside it
        (REVIEW, "leave is granted and the application for judicial review is dismissed.", "case", "dismissed"),
        (REVIEW, "the application for judicial review is dismissed. The matter is remitted to the adjudicator to fix the remedies.", "case", "dismissed"),
        (REVIEW, "the application for judicial review is dismissed. The interim order of May 2, 2008 is set aside.", "case", "dismissed"),
        ("damages for patent infringement in this action", "the plaintiff's action is allowed in part. The remaining claims are dismissed.", "case", "granted_in_part"),
        ("damages for patent infringement in this action", "the defendant shall pay to the plaintiff the amount of $10,000 and a lump sum of $3,500 for costs.", "case", "granted"),
    ],
)
def test_what_is_decided(asked, order, kind, result):
    found = read_outcome(decision("I now turn to the order.", f"ORDER\nTHIS COURT ORDERS that {order}", asked, "REASONS FOR ORDER AND ORDER"), "FC")
    assert (found.kind, found.result, found.flagged) == (kind, result, False), found


def test_an_order_quoted_in_the_middle_of_the_reasons_is_not_the_order():
    quoted = "ORDER\nTHIS COURT ORDERS that the application is granted.\n" + "".join(
        f"[{n}] The parties then returned to court and argued about the same facts again.\n" for n in range(13, 26)
    )
    text = decision("In 2005 a judge of this Court made this order:", quoted + "[26] For these reasons, I dismiss this application for judicial review.\n")
    assert read_outcome(text, "FC").result == "dismissed"
