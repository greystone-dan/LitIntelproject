"""How the site words an outcome, and which stored table it reads. The full check on Postgres is in tests/v3_smoke_script.py."""

import pytest

from backend import decision_results
from backend.ingest_v2.outcome_rules import KINDS


class DB:
    """Answers whether the new tables exist and whether they hold a run."""

    def __init__(self, table, run):
        self.answers, self.asked = {"to_regclass": table, "EXISTS": run}, 0

    def execute(self, statement, params=None):
        self.asked += 1
        self.answer = next(answer for word, answer in self.answers.items() if word in str(statement))
        return self

    def scalar(self):
        return self.answer


@pytest.fixture(autouse=True)
def forget(monkeypatch):
    monkeypatch.setattr(decision_results, "_readings_stored", False)
    monkeypatch.setattr(decision_results, "_looked_at", 0.0)


def test_every_kind_has_words():
    for kind in KINDS:
        assert decision_results.words(kind, None, False)
        for result in ("granted", "dismissed", "granted_in_part"):
            if kind in decision_results.WORDS:
                assert decision_results.words(kind, result, False)
    assert decision_results.words("motion", "granted_in_part", True) == "motion granted in part (not certain)"
    assert decision_results.words(None, None, None) is None
    assert set(decision_results.RULED_ON) < set(KINDS) and set(decision_results.WORDS) | set(decision_results.WITHOUT_RESULT) == set(KINDS)


def test_only_a_certain_ruling_on_the_case_says_who_won():
    won = decision_results.government_result
    assert [won("case", "dismissed", False, side) for side in ("respondent", "applicant", None)] == ["won", "lost", "no_government_party"]
    assert won("case", "granted_in_part", False, "respondent") == "mixed"
    assert won("motion", "dismissed", False, "respondent") is won("case", "dismissed", True, "respondent") is won("costs", None, False, "respondent") is None


def test_the_older_table_serves_until_a_run_of_readings_is_stored():
    before = DB(None, False)
    sql = decision_results.results_table(before, "case_id = 7")
    assert "outcome_readings" not in sql and "case_id = 7" in sql and "outcome_reading_runs" not in decision_results.latest_run(before)
    assert before.asked == 1  # the answer is kept for a while
    decision_results._looked_at = 0.0
    assert not decision_results.readings_stored(DB("ingest_v2.outcome_reading_runs", False))
    decision_results._looked_at = 0.0
    after = DB("ingest_v2.outcome_reading_runs", True)
    sql = decision_results.results_table(after, "case_id = 7")
    assert sql.count("case_id = 7") == 2 and "AND court IN ('RPD', 'RAD')" in sql and "outcome_reading_runs" in decision_results.latest_run(after)
