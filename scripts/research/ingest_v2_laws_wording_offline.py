"""Offline run of the quoted wording match (law_wording.py): numbers inside quoted law text take the law whose stored
words the quote repeats. FC and FCA unless --courts says otherwise (the courts whose blind read passed; SCC was not read).

Read only and offline: reads a statute-reference export (jsonl.gz parts; rows with decision_id, court, start, end,
text, provision, result, rule, law_id, instrument_key, normalized), a decision-text file (jsonl or jsonl.gz, one object
per line with decision_id and text; offsets must be the export's), and the Justice XML (--xml-root, folder with
eng/acts and eng/regulations). Writes only the files named by --out-prefix (and --index when it does not exist yet).
No database, no network, no model. Nothing is stored: the output is a list of proposed laws for a later gated step.

    python scripts/ingest_v2_laws_wording_offline.py --rows EXPORT_part*.jsonl.gz --texts TEXTS.jsonl.gz \\
        --xml-root FOLDER --index OUT/wording_index.npz --out-prefix OUT/wording_run
"""

from __future__ import annotations

import argparse
import csv
import glob
import gzip
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2.research import law_wording  # noqa: E402


def _lines(path: str):
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def run(row_files: list[str], text_file: str, index: law_wording.WordingIndex, courts: tuple[str, ...]):
    """Returns (picks, counts). A pick is (row, law id)."""
    by: dict = defaultdict(list)
    for path in row_files:
        for r in _lines(path):
            if r.get("court") in courts:
                by[r["decision_id"]].append(r)
    counts: Counter = Counter()
    picks = []
    for obj in _lines(text_file):
        rows = by.get(obj.get("decision_id"))
        if not rows:
            continue
        counts["decisions_with_text"] += 1
        text = obj["text"]
        marks, cache = law_wording.paragraph_marks(text), {}
        for r in rows:
            if r.get("result") != "unresolved" or r.get("rule") != "R2_inside_quoted_text" or not r.get("provision"):
                continue
            counts["quoted_rows"] += 1
            if text[r["start"] : r["end"]] != (r.get("text") or ""):
                counts["offset_mismatch"] += 1  # this text is not the one the export was read from: never guess
                continue
            got = law_wording.wording_law(r, rows, text, index, marks, cache)
            if got.law:
                counts["given_a_law"] += 1
                picks.append((r, got.law))
            elif got.candidate:
                counts["stopped:" + (got.stopped_by or "")] += 1
            else:
                counts["no_law_owns_the_paragraph"] += 1
    return picks, counts


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", required=True, nargs="+", help="export parts (jsonl.gz); globs allowed")
    ap.add_argument("--texts", required=True)
    ap.add_argument("--xml-root", required=True)
    ap.add_argument("--index", default="", help="run-table file (.npz): loaded when it exists, else built and saved")
    ap.add_argument("--courts", default=",".join(law_wording.COURTS))
    ap.add_argument("--out-prefix", required=True)
    args = ap.parse_args()

    files = sorted(f for pat in args.rows for f in (glob.glob(pat) or [pat]))
    if args.index and Path(args.index).exists():
        index = law_wording.WordingIndex.load(args.index, args.xml_root)
    else:
        index = law_wording.WordingIndex.from_xml(args.xml_root)
        if args.index:
            Path(args.index).parent.mkdir(parents=True, exist_ok=True)
            index.save(args.index)
    courts = tuple(c.strip() for c in args.courts.split(",") if c.strip())
    picks, counts = run(files, args.texts, index, courts)

    out = Path(args.out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(f"{out}_picks.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["decision_id", "court", "start", "end", "words", "provision", "law_id", "rule", "status"])
        for r, law in picks:
            w.writerow([r["decision_id"], r.get("court"), r["start"], r["end"], r.get("text"), r["provision"], law, law_wording.RULE, law_wording.status_for(r.get("court"))])
    lines = [
    ] + [f"{c}: {law_wording.status_for(c)}" for c in courts] + [
        f"quoted wording match offline run, version {law_wording.WORDING_VERSION}, courts {','.join(courts)}",
        f"laws in the run table {len(index.law_ids)}; run-law pairs {len(index.hashes)}",
    ] + [f"  {k:45} {n}" for k, n in sorted(counts.items())]
    Path(f"{out}_summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
