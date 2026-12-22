"""The year of a decision when its stored date is plainly wrong.

A neutral citation ("2020 FC 474") carries the year the court issued the decision. A handful of stored dates are years away
from it (a date read from the hearing or from another case), which put citing decisions of a 2019 judgment in 2011. When
the two are two or more years apart the citation's year is used and the stored day is not shown."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

_NEUTRAL_YEAR = re.compile(r"^\s*((?:19|20)\d{2})\s+(?:SCC|CSC|FCA|CAF|FCT|CFPI|FC|CF)\s+\d+", re.IGNORECASE)
MAX_YEARS_APART = 1  # a decision heard late in one year and numbered in the next is normal


def _stored_year(stored: Any) -> int | None:
	if isinstance(stored, date):
		return stored.year
	head = str(stored or "")[:4]
	return int(head) if head.isdigit() else None


def date_is_wrong(citation: str | None, stored: Any) -> bool:
	match, year = _NEUTRAL_YEAR.match(citation or ""), _stored_year(stored)
	return bool(match and year and abs(int(match[1]) - year) > MAX_YEARS_APART)


def decision_year(citation: str | None, stored: Any) -> int | None:
	return int(_NEUTRAL_YEAR.match(citation or "")[1]) if date_is_wrong(citation, stored) else _stored_year(stored)


def shown_date(citation: str | None, stored: Any) -> Any:
	"""The stored date, or only the citation's year ("2020") when the stored date is plainly wrong."""
	return str(decision_year(citation, stored)) if date_is_wrong(citation, stored) else stored
