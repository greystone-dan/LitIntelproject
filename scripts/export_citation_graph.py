"""Export the FC / FCA / SCC citation graph to a file for the citation map prototype (read-only).

Only SELECT statements are issued, inside a READ ONLY transaction; nothing is written to the
database. The output holds public case metadata only (citation, title, court, year) and the
links between decisions that are in the library. Links to anything outside FC, FCA and SCC
(for example RPD or RAD decisions) and unresolved citations are left out and counted.

Dry run first (prints counts, the 20 most-cited and 20 random decisions, year range; writes no file):

    python scripts/export_citation_graph.py --dry-run

Then the real export (writes one .json.gz file; default goes under exports/, which is not committed):

    python scripts/export_citation_graph.py --out exports/citation_graph.json.gz

Load the file in side_projects/citation_map_prototype/index.html with "Load an export file".
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
	sys.path.insert(0, str(PROJECT_ROOT))

COURTS = ("FC", "FCA", "SCC")


def build_payload(case_rows, edge_rows, generated: str) -> tuple[dict, dict]:
	"""Turn query rows into the prototype's file format and a summary of what was kept.

	case_rows: (case_id, citation, title, court, year) for FC/FCA/SCC decisions only.
	edge_rows: (source_case_id, target_case_id, occurrences) for resolved citations.
	"""
	index: dict[int, int] = {}
	nodes: list[list] = []
	for case_id, citation, title, court, year in case_rows:
		if court not in COURTS or case_id in index:
			continue
		index[case_id] = len(nodes)
		nodes.append([citation or "", title or "", court, int(year) if year else 0, case_id])
	edges: list[list[int]] = []
	outside = 0
	self_links = 0
	occurrences = 0
	for src, tgt, count in edge_rows:
		if src == tgt:
			self_links += 1
			continue
		if src not in index or tgt not in index:
			outside += int(count)
			continue
		edges.append([index[src], index[tgt], int(count)])
		occurrences += int(count)
	linked = set()
	for s, t, _ in edges:
		linked.add(s)
		linked.add(t)
	summary = {
		"nodes": len(nodes),
		"edges": len(edges),
		"occurrences": occurrences,
		"occurrences_dropped_outside_three_courts": outside,
		"self_links_dropped": self_links,
		"nodes_with_no_links": len(nodes) - len(linked),
		"nodes_by_court": dict(Counter(n[2] for n in nodes)),
	}
	payload = {"version": 1, "generated": generated, "nodes": nodes, "edges": edges}
	return payload, summary


def _fetch(session):
	from sqlalchemy import extract, func, select, text

	from backend.database import Case, Citation

	session.execute(text("SET TRANSACTION READ ONLY"))
	case_rows = session.execute(
		select(Case.id, Case.citation, Case.title, Case.court, extract("year", Case.date))
		.where(Case.court.in_(COURTS))
		.order_by(Case.id)
		.execution_options(stream_results=True)
	).all()
	edge_rows = session.execute(
		select(Citation.source_case_id, Citation.target_case_id, func.count(Citation.id))
		.where(Citation.target_case_id.is_not(None))
		.group_by(Citation.source_case_id, Citation.target_case_id)
		.execution_options(stream_results=True)
	).all()
	court_values = session.execute(select(Case.court, func.count(Case.id)).group_by(Case.court)).all()
	return case_rows, edge_rows, court_values


def main() -> int:
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("--out", default="exports/citation_graph.json.gz", help="output file (.json or .json.gz)")
	parser.add_argument("--dry-run", action="store_true", help="print counts and samples, write nothing")
	parser.add_argument("--seed", type=int, default=1, help="seed for the random sample shown in the dry run")
	args = parser.parse_args()

	from backend.database import SessionLocal

	with SessionLocal() as session:
		try:
			case_rows, edge_rows, court_values = _fetch(session)
		finally:
			session.rollback()

	generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
	payload, summary = build_payload(case_rows, edge_rows, generated)

	print("Courts in the database (all):", {str(c): int(n) for c, n in court_values})
	print("Kept:", json.dumps(summary, indent=2))
	indeg: Counter = Counter()
	for _s, t, c in payload["edges"]:
		indeg[t] += c
	nodes = payload["nodes"]
	print("\n20 most-cited decisions (citation occurrences):")
	for idx, count in indeg.most_common(20):
		print(f"  {count:6d}  {nodes[idx][0]:<18} {nodes[idx][2]:<4} {nodes[idx][1][:70]}")
	rng = random.Random(args.seed)
	print("\n20 random decisions:")
	for idx in rng.sample(range(len(nodes)), min(20, len(nodes))):
		print(f"  {nodes[idx][0]:<18} {nodes[idx][2]:<4} {nodes[idx][3]}  {nodes[idx][1][:70]}")
	years = [n[3] for n in nodes if n[3]]
	if years:
		print(f"\nYear range: {min(years)} to {max(years)}")
	if args.dry_run:
		print("\nDry run: no file written.")
		return 0

	out = Path(args.out)
	out.parent.mkdir(parents=True, exist_ok=True)
	text_out = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
	if out.suffix == ".gz":
		with gzip.open(out, "wt", encoding="utf-8", compresslevel=6) as fh:
			fh.write(text_out)
	else:
		out.write_text(text_out, encoding="utf-8")
	print(f"\nWrote {out} ({out.stat().st_size / 1_000_000:.1f} MB)")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
