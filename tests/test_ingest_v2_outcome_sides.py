import pytest

from backend.ingest_v2 import outcome_sides as s


@pytest.mark.parametrize(
    "ruling,side,result,winner",
    [
        ("dismissed", "respondent", "won", "respondent"),
        ("granted", "respondent", "lost", "applicant"),
        ("dismissed", "applicant", "lost", "respondent"),  # the Minister appealed and lost
        ("granted", "applicant", "won", "applicant"),
        ("granted_in_part", "respondent", "mixed", "mixed"),
        ("granted_in_part", "applicant", "mixed", "mixed"),
    ],
)
def test_result_follows_ruling_and_side(ruling, side, result, winner):
    got = s.decide(ruling, side)
    assert (got.government_side, got.government_result, got.winner_side) == (side, result, winner)


def test_no_government_party_is_its_own_value():
    got = s.decide("dismissed", None)
    assert got.government_side == "none"
    assert got.government_result == "no_government_party"
    assert got.winner_side == "respondent"


def test_bad_input_is_refused():
    with pytest.raises(ValueError):
        s.decide("withdrawn", "applicant")
    with pytest.raises(ValueError):
        s.decide("granted", "both")
