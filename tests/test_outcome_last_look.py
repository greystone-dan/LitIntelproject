"""Outcome reader 4: the last look at the order, point by point, at the parties, and at what was asked."""

import pytest

from backend.ingest_v2.outcome_rules import hand_read, read_outcome
from backend.ingest_v2.outcome_rules.outcome import KINDS, RESULTS
from backend.ingest_v2.outcome_rules.some_defendants import defendants_named

HEAD = "Date: 20240105\nDocket: T-11-23\nCitation: 2024 FC 10\nBETWEEN:\n{parties}\nREASONS FOR ORDER AND ORDER\n"
MIDDLE = "".join(f"[{n}] The parties led evidence and argued about it at length.\n" for n in range(2, 12))
END = "\n“Mary Jones”\nJudge\nFEDERAL COURT\nSOLICITORS OF RECORD\n"
AN_APPLICATION = "JOHN SMITH\nApplicant\nand\nTHE MINISTER OF HEALTH\nRespondent"
AN_ACTION = "ACME INC.\nPlaintiff\nand\nBETA LTD.\nDefendant"
TWO_DEFENDANTS = "ACME INC.\nPlaintiff\n- and -\nHER MAJESTY THE QUEEN\nDR. BLANKSON\nDefendants"
PATENT = "The plaintiff brings this action for the infringement of its patent."
STRIKE = "The Crown brings this motion for summary judgment."
REVIEW = "This is an application for judicial review of a decision of an officer."


def read(parties, opening, order):
    text = HEAD.format(parties=parties) + f"[1] {opening}\n{MIDDLE}[12] I now turn to the order.\nORDER\nTHIS COURT ORDERS that:\n{order}{END}"
    return read_outcome(text, "FC")


@pytest.mark.parametrize(
    ("parties", "opening", "order", "kind", "result"),
    [
        # one of several defendants is let go: the action goes on
        (TWO_DEFENDANTS, STRIKE, "1. The action against Her Majesty the Queen is dismissed with costs.", "motion", "granted"),
        (AN_ACTION, "The defendant brings this motion for summary judgment.", "1. The action against Beta Ltd. is dismissed with costs.", "case", "dismissed"),
        # only a request on the way
        (AN_APPLICATION, "The applicant seeks an injunction staying their removal from Canada pending the hearing of the case.", "1. This application is dismissed.", "motion", "dismissed"),
        (AN_APPLICATION, "I am faced with a motion by Clinton Roan, Jr., to intervene.", "1. The application of Clinton Roan, Jr., for intervener status is dismissed.", "motion", "dismissed"),
        (AN_APPLICATION, REVIEW, "1. The application for judicial review is dismissed.", "case", "dismissed"),
        # each side wins something
        (AN_ACTION, PATENT, "1. The action is dismissed.\n2. The defendant shall pay to the plaintiff $25,000 in damages for the breach of contract.", "case", "granted_in_part"),
        (AN_APPLICATION, REVIEW, "1. The application is dismissed in file IMM-1-23.\n2. The application is granted in file IMM-2-23.", "case", "granted_in_part"),
    ],
)
def test_the_last_look(parties, opening, order, kind, result):
    found = read(parties, opening, order)
    assert (found.kind, found.result, found.flagged) == (kind, result, False), found


def test_the_defendants_are_read_from_the_heading():
    assert defendants_named(HEAD.format(parties=TWO_DEFENDANTS)) == ["HER MAJESTY THE QUEEN", "DR. BLANKSON"]
    assert defendants_named(HEAD.format(parties=AN_APPLICATION)) == []


def test_a_decision_read_by_hand_gets_that_answer_and_stays_flagged():
    text = "[1] An application.\n" + MIDDLE + "[12] The application to strike the CABIN FEVER & Design registration will be dismissed, but the Register will be ordered amended.\n"
    found = read_outcome(text, "FC", citation="2019 FC 16")
    assert (found.kind, found.result, found.flagged) == ("case", "granted_in_part", True)
    assert "CABIN FEVER" in text[found.quote_start : found.quote_end]
    assert read_outcome(text, "FC", citation="2019 FC 17").why != hand_read.WHY


def test_the_hand_read_list_uses_the_words_of_the_reader():
    for (court, citation), known in hand_read.load().items():
        assert court in ("FC", "FCA", "SCC"), citation
        assert known.kind in KINDS and (known.result in RESULTS.values() or known.kind in ("order", "costs")), citation
