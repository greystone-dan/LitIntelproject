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


def test_normalize_side_appellant_and_intervener():
    from backend.ingest_v2.outcome_sides import normalize_side as n

    assert n("applicant") == "applicant"
    assert n("appellant") == "applicant"
    assert n("appellant and intervener") == "applicant"
    assert n("respondent and intervener") == "respondent"
    assert n("intervener") is None
    assert n("applicant and respondent") is None
    assert n(None) is None


def test_python_and_sql_side_rules_agree():
    import sqlalchemy as sa

    from backend import v3_read
    from backend.ingest_v2.outcome_sides import normalize_side

    cases = ["respondent.", "applicant/appellant", "non-appellant", "Appellant (respondent in the court below)",
             "appellant and intervener", "Respondent", "intervener", ""]
    expected = ["respondent", "applicant", None, None, "applicant", "respondent", None, None]
    assert [normalize_side(c) for c in cases] == expected
    import os
    url = os.environ.get("ILIT_V3_TEST_URL")
    if not url:
        return
    with sa.create_engine(url).connect() as c:
        got = [c.execute(sa.text("select " + v3_read.sql_side(":x")), {"x": v}).scalar() for v in cases]
    assert got == expected
