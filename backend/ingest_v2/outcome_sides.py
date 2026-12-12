"""Which side the government is on, and whether it won (pipeline v3 draft, offline: no database, no network).

Daniel, 2026-12-12: the government win/loss result must be kept, with "no government party" as its own value.
The old site stores "government role", "government outcome", "case winner" and "case loser"
(backend/metadata_outcomes.py). This module reuses the same role rules (``_resolve_government_role``) and the same
logic, applied to the ruling already stored in ``ingest_v2.case_outcomes`` (granted, dismissed, granted_in_part), so
the two never disagree about the ruling.

The role reader returns nothing both when no government party is named and when it could not tell. Both are stored as
government_side "none" with rule "no_government_role_found"; telling them apart needs a new rule and its own blind read.
Not yet connected to any script or table: see backend/ingest_v2/outcome_sides_schema.sql (draft).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from backend import metadata_outcomes as mo

SIDES_VERSION = "0.1.0-draft"
RULINGS = ("granted", "dismissed", "granted_in_part")
SIDES = ("applicant", "respondent", "none")
RESULTS = ("won", "lost", "mixed", "undetermined", "no_government_party")


@dataclass(frozen=True)
class SideResult:
    government_side: str  # applicant | respondent | none
    government_result: str  # won | lost | mixed | no_government_party
    winner_side: str  # applicant | respondent | mixed ("applicant" = whoever brought the proceeding or appeal)
    rule: str


def government_side(full_text: str) -> str | None:
    """The side the Minister or Attorney General is on, from the old rules; None when none is found."""
    return mo._resolve_government_role(full_text or "", {})


# One pattern, written the same in SQL (backend/v3_read.sql_side): a whole word, where a hyphen joins words
# ("non-appellant" is not "appellant").
_BRING_RE = re.compile(r"(^|[^a-z-])(applicant|appellant|plaintiff)($|[^a-z-])")
_RESPOND_RE = re.compile(r"(^|[^a-z-])(respondent|defendant)($|[^a-z-])")


def normalize_side(raw: str | None) -> str | None:
    """The stored government_side detail ("appellant", "respondent and intervener", ...) as applicant | respondent.

    Applicant means the side that brought the proceeding or appeal (applicant, appellant, plaintiff); respondent means
    the other side (respondent, defendant). Interveners and third parties say nothing about who won, so they are
    ignored. A government on both sides, or on neither, is None (no side)."""
    text = (raw or "").lower()
    bringer = bool(_BRING_RE.search(text))
    responder = bool(_RESPOND_RE.search(text))
    if bringer and not responder:
        return "applicant"
    if responder and not bringer:
        return "respondent"
    return None


def decide(ruling: str, side: str | None) -> SideResult:
    """The result from the stored ruling and the government side, with the old site's logic."""
    if ruling not in RULINGS:
        raise ValueError(f"unknown ruling {ruling!r}")
    if side not in (None, "applicant", "respondent"):
        raise ValueError(f"unknown government side {side!r}")
    # Who won between the two parties depends only on the ruling, never on which one the government is.
    winner = "mixed" if ruling == "granted_in_part" else ("applicant" if ruling == "granted" else "respondent")
    if side is None:
        return SideResult("none", "no_government_party", winner, "no_government_role_found")
    if ruling == "granted_in_part":
        result = "mixed"
    elif ruling == "granted":
        result = "won" if side == "applicant" else "lost"
    else:
        result = "lost" if side == "applicant" else "won"
    return SideResult(side, result, winner, "government_role_rules")


def read_sides(full_text: str, ruling: str) -> SideResult:
    return decide(ruling, government_side(full_text))
