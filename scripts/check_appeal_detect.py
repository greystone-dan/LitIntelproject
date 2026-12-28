"""Grade the no-AI overturned-on-appeal rules (backend/appeal_detect.py) against the 1,080 pairs read on 2026-12-28.

Offline: reads the public A2AJ texts the library was built from (https://huggingface.co/datasets/a2aj/canadian-case-law,
files FC/train.parquet and FCA/train.parquet in --corpus). No database, no network, no model.

    python scripts/check_appeal_detect.py --corpus /path/to/a2aj [--part dev|holdout|all] [--show-wrong]

dev = appeal decisions with an odd position in the sorted answer key, holdout = even. The rules were tuned on dev; holdout
was graded after the last two rounds and its disagreements were read, so it is not fully unseen. Prints how many pairs the rules mark certain overturned or partly and
how many of those the readings agree with.
"""

from __future__ import annotations

import argparse
import collections
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import appeal_detect as ad  # noqa: E402

KEY = Path(__file__).resolve().parent.parent / "data" / "appeal_history" / "readings_2026-12-28.csv"
POSITIVE = ("overturned", "partly")


def load_corpus(folder: Path, court: str, both_forms: bool = False):
	"""(citation, date, text, title) for one court of the A2AJ dataset; with both_forms, a decision cited in both languages
	("2007 FCA 198" and "2007 CAF 198") comes once under each, so either form can be looked up."""
	import pyarrow.parquet as pq

	table = pq.read_table(folder / court / "train.parquet", columns=[
		"citation_en", "citation_fr", "name_en", "name_fr", "document_date_en", "document_date_fr", "unofficial_text_en", "unofficial_text_fr",
	]).to_pylist()
	for r in table:
		citation = r["citation_en"] or r["citation_fr"]
		when = r["document_date_en"] or r["document_date_fr"]
		text = r["unofficial_text_en"] or r["unofficial_text_fr"] or ""
		if citation and when and text:
			yield citation, when.date(), text, r["name_en"] or r["name_fr"] or ""
			if both_forms and r["citation_fr"] and r["citation_fr"] != citation:
				yield r["citation_fr"], when.date(), text, r["name_en"] or r["name_fr"] or ""


def fc_key(citation: str) -> str | None:
	m = ad.FC_CITE.search(citation or "")
	return ad.norm_cite(*m.groups()) if m else None


def main() -> int:
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("--corpus", type=Path, required=True)
	ap.add_argument("--part", choices=("dev", "holdout", "all"), default="all")
	ap.add_argument("--show-wrong", action="store_true")
	args = ap.parse_args()

	with KEY.open(encoding="utf-8", newline="") as handle:
		key_rows = list(csv.DictReader(handle))
	fcas = sorted({r["fca_citation"] for r in key_rows})
	keep = {c for i, c in enumerate(fcas) if args.part == "all" or (i % 2 == 1) == (args.part == "dev")}
	truth: dict[str, dict[str, str]] = collections.defaultdict(dict)
	for r in key_rows:
		if r["fca_citation"] in keep:
			truth[r["fca_citation"]][fc_key(r["fc_citation"]) or r["fc_citation"]] = r["verdict"]

	index = ad.build_index((c, d, t[:3000], ti) for c, d, t, ti in load_corpus(args.corpus, "FC", both_forms=True))
	fca = {c: (d, t, ti) for c, d, t, ti in load_corpus(args.corpus, "FCA", both_forms=True) if c in truth}

	table = collections.Counter()
	wrong = []
	positives = found = certain = agree = same = 0
	for citation, pairs in truth.items():
		if citation not in fca:
			continue
		decided, text, title = fca[citation]
		findings = {f.fc_key: f for f in ad.detect(text, decided, index, title)}
		for fc, verdict in pairs.items():
			f = findings.get(fc)
			code = (f.result if f.certain else "flagged") if f else "not found"
			table[(verdict, code)] += 1
			positives += verdict in POSITIVE
			if f and f.certain and f.result in POSITIVE:
				certain += 1
				agree += verdict in POSITIVE
				same += verdict == f.result
				found += verdict in POSITIVE
				if verdict not in POSITIVE:
					wrong.append((citation, fc, verdict, f.result, f.sentence[:160]))
	print(f"rules {ad.VERSION}, part {args.part}: {sum(len(v) for v in truth.values())} pairs read")
	print(f"marked certain overturned or partly: {certain}")
	print(f"  readings agree it was overturned or partly: {agree} ({agree / max(certain, 1):.1%}); same of the two: {same} ({same / max(certain, 1):.1%})")
	print(f"  readings' overturned or partly pairs found: {found} of {positives} ({found / max(positives, 1):.1%})")
	for (verdict, code), n in sorted(table.items()):
		print(f"    reading {verdict:18} rules {code:12} {n}")
	if args.show_wrong:
		for w in wrong:
			print("  disagree:", " | ".join(w))
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
