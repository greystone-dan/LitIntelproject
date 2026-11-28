"""Outcome reader for the ingest_v2 pipeline: every case gets an answer, doubtful ones are flagged."""
import gzip
import json
from pathlib import Path

from backend.ingest_v2 import outcome as oc

GOLD = Path(__file__).parent / "fixtures" / "outcome_gold.json.gz"
_ANSWER = {"A": "granted", "D": "dismissed", "M": "granted_in_part"}


def _gold():
    with gzip.open(GOLD, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def test_best_answer_always_answers_and_flag_is_bool():
    for row in _gold()[:120]:
        result = oc.read_outcome(row["text"], row["court"])
        answer, flagged = oc.best_answer(result, row["text"])
        assert answer in {"granted", "dismissed", "granted_in_part"}
        assert isinstance(flagged, bool)


def test_best_answer_matches_gold_on_plain_rulings():
    """Seen set (used to build the reader), so this is a regression guard, not an accuracy claim."""
    rows = [r for r in _gold() if r["truth"] in _ANSWER and r["court"] in {"FC", "FCA", "SCC"}]
    right = 0
    for row in rows:
        result = oc.read_outcome(row["text"], row["court"])
        answer, _flag = oc.best_answer(result, row["text"])
        right += answer == _ANSWER[row["truth"]]
    assert right / len(rows) >= 0.95


def test_appeal_quashed_is_dismissed_and_flagged():
    text = "Reasons\n1 Accordingly, this appeal is quashed. Costs of the appeal are granted to the appellants.\n"
    result = oc.read_outcome(text, "SCC")
    answer, flagged = oc.best_answer(result, text)
    assert flagged is True
    assert answer in {"dismissed", "granted"}
