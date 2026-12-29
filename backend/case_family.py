"""Case families for the reader: the Federal Court, Federal Court of Appeal and Supreme Court decisions of one case.

Read from data/case_family/links.csv, which scripts/build_case_family.py writes offline with fixed rules and no model
(backend/case_family_rules.py). Two kinds of link join decisions:
- appeal: the appeal decision says it rules on the earlier decision (or, for rule cover_file, on an order in that court file);
- same_file: two decisions of one court carry the same court file number.
Every decision joined by links, directly or through others, is one family. Rows are matched by neutral citation, so the list
does not depend on database ids. No database table is written; the reader looks up the members' ids, titles and outcomes.

A family shows what was found. A decision missing from it may still exist (an unreported order, a decision outside the
library, an appeal the rules did not find), so the reader never says a decision was not appealed.
"""

from __future__ import annotations

import csv
import os
import re
from pathlib import Path
from typing import Any

from . import appeal_history

LIST_PATH = Path(os.environ.get("ILIT_CASE_FAMILY_PATH") or Path(__file__).resolve().parent.parent / "data" / "case_family" / "links.csv")
MAX_MEMBERS = 30  # a family larger than this shows its first 30 by court and date
COURT_ORDER = {"FC": 0, "FCA": 1, "SCC": 2}
COURT_NAMES = {"FC": "Federal Court", "FCA": "Federal Court of Appeal", "SCC": "Supreme Court of Canada"}
_CITE = re.compile(r"\b((?:19|20)\d\d)\s+(FCA|CAF|FCT|CFPI|FC|CF|SCC|CSC)\s+(\d{1,4})\b", re.I)
_FORMS = {"FC": ("FC", "CF"), "FCT": ("FCT", "CFPI"), "FCA": ("FCA", "CAF"), "SCC": ("SCC", "CSC")}
_ENGLISH = {"CF": "FC", "CFPI": "FCT", "CAF": "FCA", "CSC": "SCC"}

_state: dict[str, Any] = {"mtime": None, "family": {}, "members": {}, "edges": {}}


def key_of(citation: Any) -> str | None:
	"""'2019 SCC 65', '2007 FCA 198', '2006 FC 16', '2001 FCT 110' from any spacing, case or the French forms."""
	m = _CITE.search(str(citation or ""))
	if not m:
		return None
	word = m.group(2).upper()
	return f"{m.group(1)} {_ENGLISH.get(word, word)} {int(m.group(3))}"


def court_of(key: str) -> str:
	word = key.split()[1]
	return "FC" if word in ("FC", "FCT") else word


def _load() -> None:
	"""Read the list again when the file changed (a rebuilt list needs no restart). A missing list means no families."""
	try:
		mtime = LIST_PATH.stat().st_mtime
	except OSError:
		mtime = None
	if mtime == _state["mtime"]:
		return
	parent: dict[str, str] = {}

	def find(x: str) -> str:
		parent.setdefault(x, x)
		while parent[x] != x:
			parent[x] = parent[parent[x]]
			x = parent[x]
		return x

	edges: dict[str, list[dict[str, str]]] = {}
	if mtime is not None:
		with LIST_PATH.open(encoding="utf-8", newline="") as handle:
			for raw in csv.DictReader(handle):
				low, up = key_of(raw.get("lower_citation")), key_of(raw.get("upper_citation"))
				if not low or not up or low == up or raw.get("relation") not in ("appeal", "same_file"):
					continue
				parent[find(low)] = find(up)
				edge = {"lower": low, "upper": up, "relation": raw["relation"], "rule": raw.get("rule") or "", "signs": raw.get("signs") or ""}
				edges.setdefault(low, []).append(edge)
				edges.setdefault(up, []).append(edge)
	family = {x: find(x) for x in parent}
	members: dict[str, list[str]] = {}
	for x, root in family.items():
		members.setdefault(root, []).append(x)
	_state.update(mtime=mtime, family=family, members=members, edges=edges)


def reload() -> None:
	_state["mtime"] = object()  # never equal to a real mtime, so the next call reads the file
	_load()


def family_of(citation: Any) -> list[str]:
	"""Neutral citations of every decision in the same family (the decision itself included), or [] when it has none."""
	_load()
	key = key_of(citation)
	root = _state["family"].get(key) if key else None
	return sorted(_state["members"].get(root, ())) if root else []


def _role(key: str, keys: set[str]) -> str:
	"""How a member is tied to the others, in plain words: 'Appeal from 2005 FC 1218', 'Same court file T-109-15'."""
	appeals = [e for e in _state["edges"].get(key, ()) if e["upper"] == key and e["relation"] == "appeal" and e["lower"] in keys]
	if appeals:
		files = [e for e in appeals if e["rule"] == "cover_file"]
		named = sorted({e["lower"] for e in appeals if e["rule"] != "cover_file"})
		if named:
			return "Appeal from " + ", ".join(named)
		return "Appeal in the same Federal Court file as " + ", ".join(sorted({e["lower"] for e in files}))
	same = [e for e in _state["edges"].get(key, ()) if e["relation"] == "same_file"]
	if same:
		return "Same court file " + ", ".join(sorted({e["signs"] for e in same if e["signs"]}))
	return ""


def _lookup(db: Any, keys: list[str]) -> dict[str, dict[str, Any]]:
	"""Database rows of the members, found by any written form of their citation."""
	if db is None or not keys:
		return {}
	from sqlalchemy import select

	from .database import Case

	forms = set()
	for k in keys:
		year, word, num = k.split()
		forms |= {f"{year} {w} {num}" for w in _FORMS.get(word, (word,))}
	found: dict[str, dict[str, Any]] = {}
	rows = db.execute(select(Case.id, Case.citation, Case.title, Case.date, Case.court, Case.docket_number).where(Case.citation.in_(sorted(forms)))).all()
	for case_id, citation, title, decided, court, docket in rows:
		k = key_of(citation)
		if k and k not in found:
			found[k] = {"case_id": case_id, "title": title, "date": decided.isoformat() if decided else None, "court": court, "docket": docket}
	return found


def _outcome(db: Any, case_id: int | None) -> str | None:
	if db is None or not case_id:
		return None
	try:
		from . import decision_results

		found = decision_results.one(db, case_id)
		return decision_results.words(found["kind"], found["result"], found["flagged"]) if found else None
	except Exception:  # noqa: BLE001 - an outcome that cannot be read must never break the reader
		return None


def for_reader(citation: Any, db: Any = None) -> dict[str, Any] | None:
	"""What the reader shows: every decision of the family, by court then date, each with how it is tied to the others.
	None when the decision has no family."""
	keys = family_of(citation)
	if len(keys) < 2:
		return None
	me = key_of(citation)
	found = _lookup(db, keys)

	def order(k: str) -> tuple:
		row = found.get(k) or {}
		return (COURT_ORDER.get(court_of(k), 9), row.get("date") or k.split()[0], int(k.split()[2]))

	keys = sorted(keys, key=order)
	shown = keys[:MAX_MEMBERS]
	if me in keys and me not in shown:
		shown = shown[:-1] + [me]
	keyset = set(keys)
	members = []
	for k in shown:
		row = found.get(k) or {}
		down = appeal_history.overturned_by(k)
		members.append({
			"citation": k,
			"court": court_of(k),
			"court_name": COURT_NAMES.get(court_of(k), court_of(k)),
			"case_id": row.get("case_id"),
			"title": row.get("title"),
			"date": row.get("date"),
			"current": k == me,
			"role": _role(k, keyset),
			"outcome": _outcome(db, row.get("case_id")) if k != me else None,
			"appeal_label": appeal_history.RESULTS[down[0]["result"]] if down else None,
		})
	files = sorted({
		str(row["docket"]).strip().upper() for k, row in found.items()
		if court_of(k) == "FC" and row.get("docket") and re.fullmatch(r"IMM-\d{1,6}-\d{2,4}", str(row["docket"]).strip(), re.I)
	})
	return {"members": members, "total": len(keys), "fc_files": files}
