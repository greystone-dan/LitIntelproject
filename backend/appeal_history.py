"""Federal Court decisions that the Federal Court of Appeal set aside, read from a checked list kept in the repository.

Every row of data/appeal_history/fc_overturned.csv was read by hand-style review of the appeal decision (its "appeal from"
line and its judgment), so the site warns only on a pair that was checked. The list covers the library as it stood when it
was built; an appeal decided later is not in it until the list is rebuilt. It can say a decision was overturned, never that
a decision is still good law, because an appeal the matching did not find is simply absent.

Rows are matched by neutral citation, so the list does not depend on database ids. No database table is read or written.
"""

from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

LIST_PATH = Path(__file__).resolve().parent.parent / "data" / "appeal_history" / "fc_overturned.csv"

# result column: what the appeal court did to the Federal Court decision
RESULTS = {
	"overturned": "Overturned on appeal",
	"partly": "Partly overturned on appeal",
}
COLUMNS = ("fc_citation", "fca_citation", "fca_date", "result", "note")


def norm_citation(value: Any) -> str:
	"""'2006 FC 16', '2006 fc 16' and '2006  FC  16' are one key; the older FCT and French CF/CFPI forms keep their own."""
	return re.sub(r"\s+", " ", str(value or "")).strip().upper()


@lru_cache(maxsize=1)
def _rows() -> tuple[dict[str, list[dict[str, str]]], dict[str, list[dict[str, str]]]]:
	"""(by lower decision, by appeal decision). A missing list means no warnings, never an error."""
	below: dict[str, list[dict[str, str]]] = {}
	above: dict[str, list[dict[str, str]]] = {}
	if not LIST_PATH.exists():
		return below, above
	with LIST_PATH.open(encoding="utf-8", newline="") as handle:
		for raw in csv.DictReader(handle):
			row = {k: (raw.get(k) or "").strip() for k in COLUMNS}
			if row["result"] not in RESULTS or not row["fc_citation"] or not row["fca_citation"]:
				continue
			below.setdefault(norm_citation(row["fc_citation"]), []).append(row)
			above.setdefault(norm_citation(row["fca_citation"]), []).append(row)
	return below, above


def reload() -> None:
	_rows.cache_clear()


def overturned_by(citation: Any) -> list[dict[str, str]]:
	"""Appeal decisions that set aside the decision with this citation (usually one)."""
	return list(_rows()[0].get(norm_citation(citation), ()))


def overturned(citation: Any) -> list[dict[str, str]]:
	"""Federal Court decisions that the appeal decision with this citation set aside."""
	return list(_rows()[1].get(norm_citation(citation), ()))


def note_for_cited(citation: Any) -> str | None:
	"""Short words for a cited case that was overturned, e.g. 'Overturned on appeal: 2007 FCA 198'."""
	rows = overturned_by(citation)
	if not rows:
		return None
	row = rows[0]
	return f"{RESULTS[row['result']]}: {row['fca_citation']}"


def _case_ids(db: Any, citations: set[str]) -> dict[str, int]:
	if db is None or not citations:
		return {}
	from sqlalchemy import select

	from .database import Case

	found: dict[str, int] = {}
	for case_id, citation in db.execute(select(Case.id, Case.citation).where(Case.citation.in_(sorted(citations)))).all():
		found.setdefault(norm_citation(citation), case_id)
	return found


def for_reader(citation: Any, db: Any = None) -> dict[str, Any] | None:
	"""What the reader shows for one decision: the appeals that overturned it, or the decisions it overturned. None when neither."""
	down = overturned_by(citation)
	up = overturned(citation)
	if not down and not up:
		return None
	ids = _case_ids(db, {r["fca_citation"] for r in down} | {r["fc_citation"] for r in up})

	def item(row: dict[str, str], other: str) -> dict[str, Any]:
		return {
			"citation": row[other],
			"case_id": ids.get(norm_citation(row[other])),
			"appeal_date": row["fca_date"] or None,
			"result": row["result"],
			"label": RESULTS[row["result"]],
			"note": row["note"] or None,
		}

	return {
		"overturned_by": [item(r, "fca_citation") for r in down],
		"overturned": [item(r, "fc_citation") for r in up],
	}
