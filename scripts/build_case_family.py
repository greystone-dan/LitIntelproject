"""Build the case-family links the reader shows (data/case_family/links.csv), with fixed rules and no model.

Offline, on the public A2AJ texts the library is built from: FC, FCA and SCC train.parquet (huggingface.co/datasets/a2aj/
canadian-case-law). --corpus is a folder holding either FC/train.parquet, FCA/train.parquet and SCC/train.parquet, or the
daily intake's downloads (FC-<tag>.parquet ...; the newest of each court is used). No database, no network.

    python scripts/build_case_family.py --corpus /path/to/a2aj --out data/case_family/links.csv
    python scripts/build_case_family.py --corpus /path/to/a2aj --check

Pairs read in full on 2026-12-28 (data/appeal_history/readings_2026-12-28.csv) where the Federal Court of Appeal ruled on
the Federal Court decision are added as rule "read", whether or not the rules find them.

--check grades the rules: Federal Court links against those readings (a reading of "not_this_decision" means the pair is
wrong), Supreme Court links against the headnote of every Supreme Court decision that has one (the party rule is graded as
if the headnote were absent).
"""

from __future__ import annotations

import argparse
import collections
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import case_family_rules as cf  # noqa: E402

READINGS = ROOT / "data" / "appeal_history" / "readings_2026-12-28.csv"
FIELDS = ("lower_court", "lower_citation", "upper_court", "upper_citation", "relation", "rule", "signs")
RULED_ON = ("overturned", "partly", "upheld", "costs_only")


def parquet_for(folder: Path, court: str) -> Path:
	nested = folder / court / "train.parquet"
	if nested.exists():
		return nested
	found = sorted(folder.glob(f"{court}-*.parquet"), key=lambda p: p.stat().st_mtime)
	if not found:
		raise SystemExit(f"no {court} parquet in {folder}")
	return found[-1]


def load(folder: Path):
	"""(court, citation, decided, text, title) for every FC, FCA and SCC decision."""
	import pyarrow.parquet as pq

	cols = ["citation_en", "citation_fr", "name_en", "name_fr", "document_date_en", "document_date_fr", "unofficial_text_en", "unofficial_text_fr"]
	for court in cf.COURTS:
		for r in pq.read_table(parquet_for(folder, court), columns=cols).to_pylist():
			citation = r["citation_en"] or r["citation_fr"]
			when = r["document_date_en"] or r["document_date_fr"]
			text = r["unofficial_text_en"] or r["unofficial_text_fr"] or ""
			if citation and when and text:
				yield court, citation, when.date(), text, r["name_en"] or r["name_fr"] or ""


def read_pairs() -> list[tuple[str, str, str]]:
	with READINGS.open(encoding="utf-8", newline="") as h:
		return [(cf.cite_key("FC", r["fc_citation"]) or r["fc_citation"], r["fca_citation"], r["verdict"]) for r in csv.DictReader(h)]


def check(corpus: cf.Corpus, links: list[dict[str, str]]) -> None:
	by_upper = collections.defaultdict(dict)
	for r in links:
		if r["relation"] == "appeal":
			by_upper[r["upper_citation"]][r["lower_citation"]] = r["rule"]
	table = collections.Counter()
	right = wrong = positives = 0
	for fc_key, fca_key, verdict in read_pairs():
		if verdict == "unsure" or ("FCA", fca_key) not in corpus.texts:
			continue
		rule = by_upper.get(fca_key, {}).get(fc_key)
		good = verdict in RULED_ON
		positives += good
		table[(rule or "not linked", "right pair" if good else "wrong pair")] += 1
		if rule:
			right += good
			wrong += not good
	print(f"rules {cf.VERSION}. Federal Court -> Federal Court of Appeal, against the 2026-12-28 readings:")
	print(f"  linked {right + wrong}: right {right}, wrong {wrong} ({right / max(right + wrong, 1):.1%} right)")
	print(f"  read pairs where the appeal ruled on that decision: {positives}, linked by the rules {right} ({right / max(positives, 1):.1%})")
	for (rule, verdict), n in sorted(table.items()):
		print(f"    {rule:14} {verdict:11} {n}")
	# Supreme Court: the party rule graded against headnotes
	fca = corpus.index["FCA"]
	ok = bad = none = 0
	for (court, key), text in corpus.texts.items():
		if court != "SCC":
			continue
		head = cf.SCC_HEADNOTE.search(text[:30000])
		truth = {f"{y} FCA {int(n)}" for y, _c, n in cf.FCA_CITE.findall(head.group(0))} & set(fca.by_key) if head else set()
		if not truth:
			continue
		item = corpus.index["SCC"].by_key[key]
		blank = text.replace(head.group(0), "")
		got = cf.fca_under_appeal("On appeal from\nFederal Court of Appeal\n" + blank, item.decided, item.title, fca)
		if not got:
			none += 1
		elif got[0].lower in truth:
			ok += 1
		else:
			bad += 1
			print(f"    party rule differs from headnote: {key} -> {got[0].lower}, headnote {sorted(truth)}")
	print(f"Supreme Court party rule against {ok + bad + none} headnotes: same {ok}, different {bad}, nothing found {none}")


def main() -> int:
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("--corpus", type=Path, required=True)
	ap.add_argument("--out", type=Path)
	ap.add_argument("--check", action="store_true")
	args = ap.parse_args()
	if not args.out and not args.check:
		ap.error("give --out, --check or both")

	links, corpus = cf.build(load(args.corpus))
	if args.check:
		check(corpus, links)
	# pairs read in full, kept even where the rules miss them
	have = {(r["lower_citation"], r["upper_citation"]) for r in links if r["relation"] == "appeal"}
	for fc_key, fca_key, verdict in read_pairs():
		if verdict in RULED_ON and (fc_key, fca_key) not in have:
			if fc_key in corpus.index["FC"].by_key and fca_key in corpus.index["FCA"].by_key:
				links.append({"lower_court": "FC", "lower_citation": fc_key, "upper_court": "FCA", "upper_citation": fca_key, "relation": "appeal", "rule": "read", "signs": verdict})
				have.add((fc_key, fca_key))
	links.sort(key=lambda r: (r["relation"], r["upper_court"], r["upper_citation"], r["lower_citation"]))
	counts = collections.Counter((r["relation"], r["upper_court"], r["rule"]) for r in links)
	print(f"rules {cf.VERSION}: {len(links)} links")
	for (relation, court, rule), n in sorted(counts.items()):
		print(f"  {relation:9} {court:4} {rule:14} {n}")
	if args.out:
		args.out.parent.mkdir(parents=True, exist_ok=True)
		with args.out.open("w", encoding="utf-8", newline="") as h:
			w = csv.DictWriter(h, fieldnames=FIELDS, lineterminator="\n")
			w.writeheader()
			w.writerows(links)
		print(f"written {args.out}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
