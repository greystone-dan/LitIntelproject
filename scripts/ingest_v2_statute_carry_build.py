"""Build data/statute_index/statute_link_carry_v1.jsonl.gz: every link pick statute runs 2 and 3 applied, with the words it was made on.

Offline and read only: it reads run 3's own input files (the 12-03 reference export, run 2's link-gap overlay and run 3's
combined safe link picks; their SHA-256 are the ones recorded in ingest_v2.statute_runs for runs 2 and 3) and writes one
file. No database, no network. See backend/ingest_v2/statute_carry.py for how a new statute run uses the file.

    python scripts/ingest_v2_statute_carry_build.py --rows 'statute_refs_ce60a6df_part*.jsonl.gz' \\
        --overlay link_gap_overlay_picks_c54ccdd2.jsonl.gz --picks picks_one_row_v2.jsonl.gz --out data/statute_index/statute_link_carry_v1.jsonl.gz
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2 import statute_carry, statute_loader as L, statute_rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", required=True, nargs="+")
    ap.add_argument("--overlay", required=True)
    ap.add_argument("--picks", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    files = L.export_files(args.rows)
    rows, _ = L.read_export(files, ("FC", "FCA", "SCC"))
    text_by_key = {}
    for r in rows:
        text_by_key.setdefault(statute_rows.overlay_key(r), r.get("text") or "")
    out, missing = [], 0
    with gzip.open(args.overlay, "rt", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            o = json.loads(line)
            k = statute_rows.overlay_key(o)
            if k not in text_by_key:
                missing += 1
            out.append(statute_carry.record_from_overlay(o, text_by_key.get(k, "")))
    with gzip.open(args.picks, "rt", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(statute_carry.record_from_pick(json.loads(line)))
    out.sort(key=lambda c: (c["decision_id"], c["start"], c["end"], c["stage"], c["provision"] or "", c["group_index"] if c["group_index"] is not None else -1))
    with gzip.GzipFile(filename="", mode="wb", fileobj=open(args.out, "wb"), mtime=0) as gz:
        for c in out:
            gz.write((json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
    back = statute_carry.read_carry(args.out)
    print(f"carry records {len(back)}: " + ", ".join(f"{statute_carry.STAGES[k]} {v}" for k, v in sorted(Counter(c['stage'] for c in back).items())))
    print(f"run 2 picks whose export row was not found (no words kept): {missing}")
    for f in files + [args.overlay, args.picks, args.out]:
        print(f"  {Path(f).name} sha256 {L.file_sha256(f)}")
    return 0 if missing == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
