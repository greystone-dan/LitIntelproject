"""The docket story: all entries of one file in, how it went out. All names are made up."""

from __future__ import annotations

from datetime import date

from backend.docket_story import in_words, read_file

JUDGE = "The Honourable Madam Justice Example"
TODAY = date(2026, 12, 28)
APPLICATION = ("2013-01-03", 1, "Application for leave and judicial review against a decision IRB-RPD filed on 03-JAN-2013")
LEAVE = ("2013-06-03", 6, f"Order rendered by {JUDGE} at Ottawa on 03-JUN-2013 granting the application for leave fixing the hearing at a Special Sitting at Toronto on 29-AUG-2013 to begin at 11:00 specifying documents to be produced and/or filed as follows: Tribunal record on or before June 24, 2013. Applicant's further affidavits on or before July 4, 2013.")
REFUSED = ("2013-05-02", None, f"(Final decision) Order rendered by {JUDGE} at Ottawa on 02-MAY-2013 dismissing the application for leave Decision endorsed on the record on doc. #1 received on 02-MAY-2013 Considered by the Court without personal appearance")


def story(*entries: tuple[str, int | None, str]) -> dict:
    return read_file([{"entry": number, "doc": doc, "date": day, "text": text} for number, (day, doc, text) in enumerate(entries, start=1)], today=TODAY)


def test_a_file_that_goes_to_judgment() -> None:
    result = story(
        APPLICATION,
        LEAVE,
        ("2013-07-10", None, "Certified copy of the record sent by IRB Toronto on 09-JUL-2013 Received on 10-JUL-2013"),
        ("2013-08-29", None, f"Toronto 29-AUG-2013 BEFORE {JUDGE} Language: E Before the Court: Judicial Review Result of Hearing: Matter reserved held in Court Total Duration: 1h 30min"),
        ("2013-09-20", 9, f"(Final decision) Reasons for Judgment and Judgment dated 20-SEP-2013 rendered by {JUDGE} Matter considered with personal appearance The Court's decision is with regard to Judicial Review Result: granted Filed on 20-SEP-2013"),
    )
    assert result["stage"] == "ended"
    assert result["ending"] == {"how": "granted", "date": "2013-09-20", "entry": 5}
    assert [(item["what"], item["status"]) for item in result["court_dates"]] == [("tribunal_record", "late"), ("further_affidavits", "not_seen")]
    assert [line["text"] for line in in_words(result)] == [
        "The application for leave was filed.",
        "Leave was granted.",
        "The hearing was set for 2013-08-29 in Toronto.",
        "The decision maker's full record arrived.",
        "The judicial review was heard in Toronto (90 minutes).",
        "The judicial review was granted.",
    ]


def test_leave_refused_because_no_record_was_filed() -> None:
    ending = story(APPLICATION, REFUSED)["ending"]
    assert ending["how"] == "leave_refused"
    assert ending["why"] == [{"code": "no_applicant_record", "source": "none on the docket"}]


def test_a_stay_request_is_joined_to_the_answer_and_the_ruling() -> None:
    # The order carries a lower entry number than the motion it decides: the Registry entered it first.
    result = story(
        APPLICATION,
        ("2013-01-08", 3, f"Order rendered by {JUDGE} at Ottawa on 08-JAN-2013 granting the stay of execution of the deportation order Decision filed on 08-JAN-2013 Considered by the Court with personal appearance"),
        ("2013-01-08", 6, "Notice of Motion contained within a Motion Record on behalf of Applicant returnable at Special Sitting in Ottawa on 08-JAN-2013 for a stay of execution of a removal order filed on 08-JAN-2013"),
        ("2013-01-08", 11, "Motion Record in response to Motion Doc. No. 6 on behalf of Respondent filed on 08-JAN-2013"),
        REFUSED,
    )
    (request,) = result["requests"]
    assert (request["asks"], request["other_side"], request["result"], request["decided"]) == ("stay_of_removal", "opposes", "granted", "2013-01-08")


def test_a_letter_with_consent_answers_the_request() -> None:
    result = story(
        APPLICATION,
        LEAVE,
        ("2013-06-15", 20, "Notice of Motion contained within a Motion Record on behalf of Applicant in writing for leave to adjourn the hearing of the Judicial Review filed on 15-JUN-2013"),
        ("2013-06-18", None, "Letter from Respondent dated 18-JUN-2013 advising that the Respondent consents to the Applicant's motion to adjourn the judicial review received on 18-JUN-2013"),
        ("2013-06-20", 25, f"Order rendered by {JUDGE} at Ottawa on 20-JUN-2013 adjourning the Judicial Review hearing to a new date to be fixed by the Judicial Administrator Decision filed on 20-JUN-2013"),
    )
    (request,) = result["requests"]
    assert (request["asks"], request["other_side"], request["result"]) == ("adjournment", "consents", "granted")
    assert result["stage"] == "preparing_for_hearing"
    assert "ending" not in result


def test_losing_at_the_hearing_is_not_an_answer_to_a_consent_motion() -> None:
    result = story(
        APPLICATION,
        LEAVE,
        ("2013-06-17", 10, "Notice of Motion on behalf of Applicant in writing for judgment on consent filed on 17-JUN-2013"),
        ("2013-08-29", None, f"Toronto 29-AUG-2013 BEFORE {JUDGE} Language: E Before the Court: Judicial Review Result of Hearing: Matter reserved held in Court"),
        ("2013-09-20", 19, f"(Final decision) Order rendered by {JUDGE} at Ottawa on 20-SEP-2013 dismissing the application for judicial review Decision filed on 20-SEP-2013 Considered by the Court with personal appearance"),
    )
    assert result["ending"]["how"] == "dismissed"
    assert result["requests"][0].get("result") is None
    assert result["requests"][0]["left_unanswered"] == "file_ended_first"


def test_consent_judgment_and_a_final_order_that_does_not_say_who_won() -> None:
    order = ("2013-07-07", 16, f"(Final decision) Order rendered by {JUDGE} at Toronto on 07-JUL-2013 granting the motion Decision filed on 07-JUL-2013 Considered by the Court without personal appearance")
    agreed = story(APPLICATION, LEAVE, ("2013-07-01", 11, "Notice of Motion on behalf of Respondent in writing for an Order on consent granting the application for judicial review filed on 01-JUL-2013"), order)
    assert (agreed["ending"]["how"], agreed["ending"]["on_consent"]) == ("granted", True)
    unknown = story(APPLICATION, LEAVE, ("2013-07-01", 11, "Notice of Motion on behalf of Respondent in writing to vacate the hearing date filed on 01-JUL-2013"), order)
    assert unknown["ending"]["how"] == "unclear"


def test_a_motion_to_dismiss_that_is_granted_ends_the_file() -> None:
    result = story(APPLICATION, ("2013-02-23", 9, f"(Final decision) Order rendered by {JUDGE} at Ottawa on 23-FEB-2013 granting the motion to dismiss Decision filed on 23-FEB-2013 Considered by the Court without personal appearance"))
    assert result["ending"]["how"] == "leave_refused"


def test_a_visa_office_file_needed_no_leave() -> None:
    result = story(
        ("1998-09-21", 1, "Notice of application with regard to Judicial Review filed on 21-SEP-1998 Tariff fee of $50.00 received: yes"),
        ("1999-03-18", 7, f"(Final decision) Order rendered by {JUDGE} at Ottawa on 18-MAR-1999 dismissing the application for judicial review (Visa Officer) Decision filed on 18-MAR-1999 Considered by the Court without personal appearance"),
    )
    assert (result["track"], result["ending"]["how"]) == ("review_without_leave", "dismissed")


def test_decided_with_the_lead_file() -> None:
    copy = "Copy of Reasons for Judgment and Judgment dated 23-JUN-2014 rendered by {} {}placed on file. Original filed on Court File No. IMM-1-13"
    known = story(APPLICATION, ("2014-06-23", None, copy.format(JUDGE, "concerning Judicial Review (dismissed) ")))
    assert (known["ending"]["how"], known["ending"]["decided_in"]) == ("dismissed", ["IMM-1-13"])
    silent = story(APPLICATION, ("2014-06-23", None, copy.format(JUDGE, "")))
    assert silent["ending"]["how"] == "decided_in_lead_file"
    mixed = story(APPLICATION, ("2014-06-23", None, copy.format(JUDGE, "concerning 1. The application for judicial review (IMM-1-13) is dismissed; 2. The application for judicial review (IMM-2-13) is allowed ")))
    assert mixed["ending"]["how"] == "decided_in_lead_file"


def test_a_refusal_that_is_set_aside_leaves_the_file_open() -> None:
    result = story(APPLICATION, REFUSED, ("2013-07-18", 4, f'Order rendered by {JUDGE} at Ottawa on 18-JUL-2013 "IT IS ORDERED that: 1. the Court\'s Order in this matter dated May 2, 2013, is set aside" Decision filed on 18-JUL-2013'))
    assert "ending" not in result


def test_an_amended_judgment_is_not_a_second_judgment() -> None:
    result = story(
        APPLICATION,
        LEAVE,
        ("2013-08-29", 13, f"(Final decision) Order rendered by {JUDGE} at Ottawa on 29-AUG-2013 granting the application for judicial review Decision filed on 29-AUG-2013 Considered by the Court with personal appearance"),
        ("2013-12-19", 15, f"Amended Judgment rendered on 19-DEC-2013 by {JUDGE} filed on 19-DEC-2013 amending the Judgment allowing the JR, Doc #13"),
    )
    assert result["ending"]["date"] == "2013-08-29"
    assert [step["step"] for step in result["steps"]].count("judicial_review_granted") == 1


def test_an_open_file_says_what_it_waits_for() -> None:
    result = story(APPLICATION, ("2013-02-03", 4, "Applicant's Record Number of copies received/prepared: 1 on behalf of Applicant filed on 03-FEB-2013"))
    assert result["stage"] == "leave_arguments"
    assert result["next"]
    assert story()["stage"] == "started"
