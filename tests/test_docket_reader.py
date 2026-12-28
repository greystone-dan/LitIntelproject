"""The docket reader: one Federal Court docket entry in, what it says out. All names are made up."""

from __future__ import annotations

import pytest

from backend.docket_reader import read_entry

JUDGE = "The Honourable Madam Justice Example"
JUGE = "Monsieur le juge Exemple"


def rulings(text: str) -> list[tuple[str, str]]:
    return [(item["on"], item["result"]) for item in read_entry(text).get("rulings", [])]


@pytest.mark.parametrize(
    ("text", "kind", "by"),
    [
        ("Application for leave and judicial review against a decision IRB-RPD filed on 03-JAN-2006", "application", "applicant"),
        ("Notice of appearance on behalf of the respondent filed on 14-FEB-2013", "appearance", "respondent"),
        ("Avis de comparution de la part de la partie défenderesse déposé le 02-MAR-2015", "appearance", "respondent"),
        ("Memorandum of argument on behalf of the respondent filed on 02-MAR-2020", "memorandum", "respondent"),
        ("First request to IRB; RPD; Vancouver; File VA0-00000 pursuant to Rule 9 dated 06-DEC-2011", "reasons_request", None),
        ("Certified copy of the Original Material - 3 VOLUMES - sent by IRB - Received on 25-APR-2005", "tribunal_record", "tribunal"),
        ("Notice of discontinuance on behalf of the applicant filed on 02-APR-2009", "discontinuance", "applicant"),
        ("****** CANCELLED ****** Application Record filed on 12-NOV-2004", "cancelled", None),
    ],
)
def test_the_kind_of_entry_and_who_it_comes_from(text: str, kind: str, by: str | None) -> None:
    entry = read_entry(text, "2020-01-01")
    assert entry["kind"] == kind
    if by:
        assert entry["by"] == by


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f"(Final decision) Order rendered by {JUDGE} at Ottawa on 24-JAN-2012 dismissing the application for leave Decision endorsed on the record on the back of doc. 1 received on 24-JAN-2012 Considered by the Court without personal appearance", [("leave", "dismissed")]),
        (f"(Décision finale) Ordonnance rendu(e) par {JUGE} à Ottawa le 29-FEV-2012 rejetant la demande d'autorisation Décision inscrite au dossier", [("leave", "dismissed")]),
        (f"(Final decision) Reasons for Judgment and Judgment dated 13-NOV-2019 rendered by {JUDGE} Matter considered with personal appearance The Court's decision is with regard to Judicial Review Result: dismissed Filed on 13-NOV-2019", [("judicial_review", "dismissed")]),
        # Wording the Registry has used since 2025.
        (f"Order (Final) dated 10-FEB-2026 rendered by {JUDGE} without personal appearance regarding Doc # 1 - IMM-CIT - Application for leave and judicial review Result - Leave dismissed Filed on 10-FEB-2026", [("leave", "dismissed")]),
        # No verb between the application and its result.
        (f"(Final decision) Order rendered by {JUDGE} at Vancouver on 15-SEP-2003 'Leave denied. Application for leave and for judicial review dismissed for failure to perfect the application.'", [("leave", "dismissed")]),
        # A request for more time to file the application is not the application.
        (f"(Final decision) Order rendered by {JUDGE} at Ottawa on 21-JAN-2003 granting extension of time to file the application for leave and for judicial review dismissing the application for leave Decision endorsed on the record", [("extension_of_time", "granted"), ("leave", "dismissed")]),
        # An amendment to the application is not the application either.
        (f"Order rendered by {JUDGE} at Ottawa on 05-SEP-2000 granting the motion for an order allowing an amendment to the Application for leave and for Judicial review is allowed", [("amendment", "granted")]),
    ],
)
def test_what_the_court_decided(text: str, expected: list[tuple[str, str]]) -> None:
    assert rulings(text) == expected


def test_the_review_is_dismissed_although_the_result_begins_with_leave_granted() -> None:
    text = f"(Final decision) Reasons for Order and Order dated 26-FEB-2001 rendered by {JUDGE} Matter considered with personal appearance The Court's decision is with regard to Judicial Review Result: leave granted. JR dismissed. Stay is terminated. Filed on 26-FEB-2001"
    assert ("judicial_review", "dismissed") in rulings(text)
    assert ("judicial_review", "granted") not in rulings(text)


def test_a_motion_granted_that_ends_the_application() -> None:
    text = f"Order dated 10-MAY-2011 rendered by {JUDGE} The Court's decision is with regard to Motion in writing Doc. No. 7 Result: granted 1. Order to go dismissing the Application for Leave and Judicial Review. 2. No Order as to costs. Filed on 10-MAY-2011"
    assert rulings(text) == [("motion", "granted"), ("leave", "dismissed")]


def test_leave_order_with_its_timetable() -> None:
    entry = read_entry(
        f"Order rendered by {JUDGE} at Ottawa on 17-JUN-2005 granting the application for leave fixing the hearing at a Special Sitting at Toronto on 13-SEP-2005 to begin at 11:00 "
        "specifying documents to be produced and/or filed as follows: Tribunal record to be sent to parties by July 8, 2005. Respondent's further memorandum on or before August 30, 2005."
    )
    assert entry["rulings"] == [{"on": "leave", "result": "granted"}]
    assert entry["sets_hearing"] == {"date": "2005-09-13", "place": "Toronto", "time": "11:00"}
    assert [(item["what"], item["by"]) for item in entry["deadlines"]] == [("tribunal_record", "2005-07-08"), ("further_memorandum", "2005-08-30")]


def test_the_record_ordered_before_leave_is_not_a_leave_ruling() -> None:
    entry = read_entry(f"Order rendered by {JUDGE} at Ottawa on 19-JUN-2019 specifying documents to be produced and/or filed as follows: the Tribunal shall send CTR to the parties and to Registry within thirty (30) days of receipt of this Order.")
    assert entry["orders_record"] is True
    assert "rulings" not in entry


@pytest.mark.parametrize(
    ("text", "asks"),
    [
        ("Notice of Motion contained within a Motion Record on behalf of Applicant returnable at General Sitting in Toronto on 04-MAR-2014 for a stay of execution of the removal of the Applicant filed on 26-FEB-2014", "stay_of_removal"),
        ("Avis de requête de la part de la partie demanderesse pour sursis d'exécution de la mesure de renvoi prévue pour le 23-OCT-2003 déposé le 16-OCT-2003", "stay_of_removal"),
        ("Notice of Motion on behalf of Applicant in writing for an extension of time to file Application Record filed on 13-NOV-2012", "extension_of_time"),
        ("Notice of Motion on behalf of Applicant in writing for adjournment of hearing Judgment on consent filed on 17-JUN-2005", "adjournment"),
        ("Notice of Motion on behalf of Respondent in writing for an Order on consent granting the application for judicial review filed on 06-NOV-2007", "consent_judgment"),
        ("Notice of Motion on behalf of Respondent in writing for an Order DISMISSING THE APPLICANTS' APP FOR LEAVE AND JR filed on 07-FEB-2013", "strike_or_dismiss"),
    ],
)
def test_what_a_motion_asks_for(text: str, asks: str) -> None:
    assert read_entry(text)["asks"] == asks


def test_the_removal_date_is_not_the_date_of_service_or_of_the_letter() -> None:
    motion = "Notice of Motion on behalf of Applicant for a stay of execution of the Applicant's removal {}with proof of service upon Respondent on 16-SEP-2004 filed on 17-SEP-2004"
    assert "removal" not in read_entry(motion.format("from Canada "))
    assert read_entry(motion.format("scheduled for 20-SEP-2004 to Mexico "))["removal"] == {"date": "2004-09-20", "to": "Mexico"}
    assert "removal" not in read_entry("Letter from the Applicant dated 16-SEP-2004 requesting that this stay of deportation be heard soon received on 16-SEP-2004")


def test_a_hearing_and_how_long_it_took() -> None:
    entry = read_entry(f"Toronto 05-OCT-2005 BEFORE {JUDGE} Language: E Before the Court: Judicial Review Result of Hearing: Matter reserved held in Court Duration per day: 05-OCT-2005 from 09:31 to 11:18 Total Duration: 1h48min Appearances: A. Example representing Applicant")
    assert entry["kind"] == "hearing"
    assert entry["rulings"] == [{"on": "judicial_review", "result": "reserved"}]
    assert (entry["hearing"]["place"], entry["hearing"]["minutes"]) == ("Toronto", 108)


def test_directions_that_put_a_motion_on_a_list_do_not_grant_it() -> None:
    text = f"Oral directions of the Court: {JUDGE} dated 27-SEP-2007 directing that the Applicant's Motion to stay the execution of a removal order is granted leave to be added to the General Sitting of October 1, 2007 in Toronto."
    assert rulings(text) == []


@pytest.mark.parametrize(
    ("text", "track"),
    [
        ("Application for leave and judicial review against a decision IRB filed on 03-JAN-2006", "leave"),
        ("Notice of application with regard to Judicial Review filed on 21-SEP-1998 Tariff fee of $50.00 received: yes", "review_without_leave"),
        ("Statement of Claim filed on 18-NOV-1997 Class II - $ 50.00", "action"),
    ],
)
def test_how_the_file_reached_the_court(text: str, track: str) -> None:
    assert read_entry(text)["track"] == track


def test_a_copy_from_another_file_is_marked() -> None:
    entry = read_entry(f"Copy of Judgment dated 30-JAN-2017 rendered by {JUDGE} placed on file. Original filed on Court File No. IMM-1-16")
    assert (entry["kind"], entry["copy"], entry["files"]) == ("judgment", "related_file", ["IMM-1-16"])


def test_words_it_does_not_know_are_reported_as_unread() -> None:
    assert read_entry("Zzz qqq")["kind"] == "unread"
    assert read_entry("")["kind"] == "unread"


LISTS = [
    # the date simply follows the paper
    "1. tribunal's record: 28-MAR-2001 2. Applicant's further affidavits: 6-APR-2001 3. Respondent's further affidavits: 12-APR-2001; 4. Cross-examinations, if any, on affidavits completed: 25-APR-2001; "
    "5. Applicant's further Memorandum of Argument: 4-MAY-2001; 6. Respondent's further Memorandum of Argument: 14-MAY-2001; 7. transcript of cross-examinations: 18-MAY-2001.",
    # short forms, and capitals after a full stop
    "TRIBUNAL SHALL SEND COPIES OF RECORD ON OR BEFORE MARCH 28/01; FURTHER AFFS. SERVED & FILED BY APPLICANT ON OR BEFORE APRIL 6/01; FURTHER AFFS. SERVED & FILED BY RESPONDENT ON OR BEFORE APRIL 12/01; "
    "CROSS-EXAMS. ON AFFS. COMPLETED ON OR BEFORE APRIL 25/01; A'S FURTHER MEM. OF ARG. SERVED ON OR BEFORE MAY 4/01; R'S FURTHER MEM. OF ARG. SERVED ON OR BEFORE MAY 14/01; TRANSCRIPT OF CROSS-EXAMS. FILED ON OR BEFORE MAY 18/01.",
]


@pytest.mark.parametrize("papers", LISTS)
def test_every_date_in_a_leave_order_is_read(papers):
    text = f"Order rendered by The Honourable Madam Justice Example at Ottawa on 07-MAR-2001 granting the application for leave specifying documents to be produced and/or filed as follows: {papers} Decision filed on 07-MAR-2001"
    steps = [(step["what"], step.get("who"), step["by"]) for step in read_entry(text, "2001-03-07")["deadlines"]]
    assert steps == [
        ("tribunal_record", "tribunal", "2001-03-28"),
        ("further_affidavits", "applicant", "2001-04-06"),
        ("further_affidavits", "respondent", "2001-04-12"),
        ("cross_examination", "both", "2001-04-25"),
        ("further_memorandum", "applicant", "2001-05-04"),
        ("further_memorandum", "respondent", "2001-05-14"),
        ("transcript", "both", "2001-05-18"),
    ]


def test_a_deadline_long_before_its_order_is_not_reported():
    text = (
        "Order rendered by The Honourable Madam Justice Example at Ottawa on 03-JUL-2015 granting the application for leave specifying documents to be produced and/or filed as follows: "
        "Tribunal record on or before July 24, 2015; A's further memo. on or before August 31, 2014 Decision filed on 03-JUL-2015"
    )
    assert [step["by"] for step in read_entry(text, "2015-07-03")["deadlines"]] == ["2015-07-24"]


def test_a_transcript_from_the_tribunal_is_not_an_affidavit():
    entry = read_entry("Certified copy of the transcript sent by IRB Example City on 30-SEP-2002 pursuant to the order of the Court Received on 01-OCT-2002", "2002-10-01")
    assert (entry["kind"], entry["by"]) == ("transcript", "tribunal")
