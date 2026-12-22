"""How a decision ended, as the site shows it: what the court ruled on, the result, and whether the reading is certain.

FC, FCA and SCC decisions come from ingest_v2.outcome_readings (outcome reader 4), RPD and RAD ones from the older
ingest_v2.case_outcomes. Until the readings are stored every court is read from the older table, where each decision is a
win or a loss.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from .ingest_v2 import outcome_sides

RULED_ON = ("case", "motion", "stay", "leave", "contempt")  # the kinds the filter "allowed or dismissed" looks at
OLDER_COURTS = ("RPD", "RAD")
RECHECK_SECONDS = 300

ALLOWED = {"granted": "allowed", "dismissed": "dismissed", "granted_in_part": "mixed"}  # the words of the search filter
WORDS = {
    "case": {"granted": "allowed", "dismissed": "dismissed", "granted_in_part": "allowed in part"},
    "motion": {"granted": "motion granted", "dismissed": "motion dismissed", "granted_in_part": "motion granted in part"},
    "stay": {"granted": "stay granted", "dismissed": "stay refused", "granted_in_part": "stay granted in part"},
    "leave": {"granted": "leave granted", "dismissed": "leave refused", "granted_in_part": "leave granted in part"},
    "contempt": {"granted": "contempt found", "dismissed": "contempt not found", "granted_in_part": "contempt found in part"},
    "step": {"granted": "procedural request granted", "dismissed": "procedural request refused", "granted_in_part": "procedural request granted in part"},
}
WITHOUT_RESULT = {
    "costs": "decision on costs",
    "directions": "directions to the parties",
    "order": "procedural order",
    "question": "ruling on a question of law",
    "reference": "reference answered",
    "no_text": "text not available",
    "unknown": "result not found",
}

_readings_stored = False
_looked_at = 0.0


def readings_stored(db: Session) -> bool:
    """Has a run of outcome readings been stored? Once it has, the answer is remembered."""
    global _readings_stored, _looked_at
    if not _readings_stored and (not _looked_at or time.monotonic() - _looked_at > RECHECK_SECONDS):
        there = db.execute(text("SELECT to_regclass('ingest_v2.outcome_reading_runs')")).scalar()
        _readings_stored = bool(there and db.execute(text("SELECT EXISTS (SELECT 1 FROM ingest_v2.outcome_reading_runs)")).scalar())
        _looked_at = time.monotonic()
    return _readings_stored


def results_table(db: Session, among: str = "TRUE") -> str:
    """SQL for (case_id, kind, result, flagged) of the decisions `among` keeps, from each decision's newest run. Flagged = the
    reader was not certain; the older table is shown as it always was, without that mark."""
    older = (
        "SELECT DISTINCT ON (case_id) case_id, 'case' AS kind, outcome AS result, false AS flagged FROM ingest_v2.case_outcomes "
        f"WHERE {among}{{courts}} ORDER BY case_id, run_id DESC"
    )
    if not readings_stored(db):
        return f"({older.format(courts='')})"
    newer = (
        "SELECT DISTINCT ON (case_id) case_id, kind, result, flagged FROM ingest_v2.outcome_readings "
        f"WHERE {among} ORDER BY case_id, run_id DESC"
    )
    return f"(({newer}) UNION ALL ({older.format(courts=f' AND court IN {OLDER_COURTS}')}))"


def latest_run(db: Session) -> str:
    """SQL for a number that changes when a new run is stored."""
    older = "(SELECT coalesce(max(run_id), 0) FROM ingest_v2.outcome_runs)"
    if not readings_stored(db):
        return older
    return f"({older} + 1000000 * (SELECT max(run_id) FROM ingest_v2.outcome_reading_runs))"


def sql_filter_word(results: str) -> str:
    """SQL for the word of the search filter (allowed, dismissed, mixed), given the alias of a results table."""
    cases = " ".join(f"WHEN '{result}' THEN '{word}'" for result, word in ALLOWED.items())
    return f"(CASE WHEN {results}.kind IN {RULED_ON} THEN CASE {results}.result {cases} END END)"


def sql_government_result(results: str, side: str) -> str:
    """SQL twin of government_result, given the alias of a results table and the SQL of the government's side."""
    return (
        f"(CASE WHEN {results}.kind <> 'case' OR {results}.flagged OR {side} IS NULL THEN NULL WHEN {results}.result = 'granted_in_part' THEN 'mixed' "
        f"WHEN {results}.result = 'dismissed' THEN CASE {side} WHEN 'applicant' THEN 'lost' ELSE 'won' END "
        f"WHEN {results}.result = 'granted' THEN CASE {side} WHEN 'applicant' THEN 'won' ELSE 'lost' END END)"
    )


def government_result(kind: str | None, result: str | None, flagged: bool, side: str | None) -> str | None:
    """won, lost, mixed or no_government_party. Only a certain ruling on the case itself says who won: who brought a motion is
    not stored, so a motion counts for neither side."""
    if kind != "case" or not result or flagged:
        return None
    return outcome_sides.decide(result, side).government_result


def one(db: Session, case_id: int) -> dict[str, Any] | None:
    """The outcome of one decision, with the court's own words where they are stored."""
    if readings_stored(db):
        row = db.execute(
            text(
                "SELECT kind, result, flagged, reason, reader_version, quote, quote_language FROM ingest_v2.outcome_readings "
                "WHERE case_id = :c ORDER BY run_id DESC LIMIT 1"
            ),
            {"c": case_id},
        ).mappings().first()
        if row:
            return dict(row)
    row = db.execute(
        text(
            "SELECT 'case' AS kind, outcome AS result, false AS flagged, reason, reader_version, NULL AS quote, NULL AS quote_language "
            "FROM ingest_v2.case_outcomes WHERE case_id = :c ORDER BY run_id DESC LIMIT 1"
        ),
        {"c": case_id},
    ).mappings().first()
    return dict(row) if row else None


def words(kind: str | None, result: str | None, flagged: bool | None) -> str | None:
    """The outcome in plain words: "dismissed", "motion granted in part", "decision on costs", "allowed (not certain)"."""
    if not kind:
        return None
    if not result:
        return WITHOUT_RESULT.get(kind, WITHOUT_RESULT["unknown"])
    return WORDS[kind][result] + (" (not certain)" if flagged else "")
