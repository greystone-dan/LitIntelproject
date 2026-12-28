"""Find Federal Court decisions that the Federal Court of Appeal set aside, with fixed rules and no model, and say which are
new compared with the checked list the site shows (data/appeal_history/fc_overturned.csv).

Offline, on the public A2AJ texts (FC, FCA and SCC train.parquet in --corpus); no database, no network.

    python scripts/find_overturned.py --corpus /path/to/a2aj --out findings.csv

Each row is one Federal Court decision the rules are certain was overturned or partly overturned, with the appeal
decision, the rules' version, the disposition sentence, and a status:
- listed: already in the checked list.
- new: not in the list. Read it before adding it (see data/appeal_history/README.md).
- held: a Supreme Court decision later ruled on that appeal (data/appeal_history/held_supreme_court.csv, or an SCC decision
  that cites the appeal decision in its "APPEAL from" line), so the Federal Court result may stand again.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import appeal_detect as ad  # noqa: E402
from scripts.check_appeal_detect import load_corpus  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data" / "appeal_history"
FCA_CITE = re.compile(r"\b((?:19|20)\d\d)\s+(?:FCA|CAF)\s+(\d{1,4})\b")


def main() -> int:
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("--corpus", type=Path, required=True)
	ap.add_argument("--out", type=Path, required=True)
	args = ap.parse_args()

	with (DATA / "fc_overturned.csv").open(encoding="utf-8", newline="") as h:
		listed = {re.sub(r"\s+", " ", r["fc_citation"]).upper() for r in csv.DictReader(h)}
	with (DATA / "held_supreme_court.csv").open(encoding="utf-8", newline="") as h:
		held = {r["fca_citation"]: r["scc_citation"] for r in csv.DictReader(h)}
	# appeal decisions an SCC decision names in its "APPEAL from" line
	for citation, _d, text, _t in load_corpus(args.corpus, "SCC"):
		head = text[:15000]
		for m in re.finditer(r"(?is)APPEALS?\s+from\s+a\s+judgment\s+of\s+the\s+Federal\s+Court\s+of\s+Appeal.{0,600}", head):
			for y, n in FCA_CITE.findall(m.group(0)):
				held.setdefault(f"{y} FCA {int(n)}", citation)

	index = ad.build_index((c, d, t[:3000], ti) for c, d, t, ti in load_corpus(args.corpus, "FC", both_forms=True))
	rows = []
	seen = set()
	for citation, decided, text, title in load_corpus(args.corpus, "FCA"):
		if citation in seen:
			continue
		seen.add(citation)
		for f in ad.detect(text, decided, index, title):
			if not (f.certain and f.result in ("overturned", "partly")):
				continue
			status = "held" if citation in held else "listed" if f.fc_key.upper() in listed else "new"
			rows.append({
				"fc_citation": f.fc_key, "fca_citation": citation, "fca_date": decided.isoformat(), "result": f.result,
				"status": status, "scc_citation": held.get(citation, ""), "rules": ad.VERSION, "sentence": f.sentence[:400],
			})
	rows.sort(key=lambda r: (r["status"], r["fca_date"]))
	with args.out.open("w", encoding="utf-8", newline="") as h:
		w = csv.DictWriter(h, fieldnames=list(rows[0]) if rows else ["fc_citation"])
		w.writeheader()
		w.writerows(rows)
	counts = {s: sum(r["status"] == s for r in rows) for s in ("listed", "new", "held")}
	print(f"rules {ad.VERSION}: {len(rows)} certain findings: {counts}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
