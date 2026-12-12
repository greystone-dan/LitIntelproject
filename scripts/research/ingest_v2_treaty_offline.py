"""Refugee Convention and Protocol as stored laws, offline: split the OCR text, write Justice-style XML and a manifest,
and measure how many export references would link.

    python scripts/ingest_v2_treaty_offline.py --source-dir data/reference_library/non_xml_authorities --out-dir OUT
        [--vocab-root JUSTICE_XML_ROOT] [--rows 'EXPORT_part*.jsonl.gz']

Writes OUT/eng/treaties/UNTS-189.xml, UNTS-606.xml, OUT/batch_treaty_manifest.json and OUT/treaty_join_log.txt (every word
rejoined across a line break and every OCR repair applied). --vocab-root (a Justice XML checkout, folder holding eng/) is
the word list used to decide whether a line-end split is one word. Read only: no database, no network, no model.
"""

from __future__ import annotations

import argparse
import glob
import gzip
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2 import law_link, laws
from backend.ingest_v2.research import treaty


def vocabulary(root: Path | None) -> Counter:
    words: Counter = Counter()
    if root is None:
        return words
    for f in sorted(glob.glob(str(root / "eng" / "acts" / "*.xml"))):
        words.update(w.lower() for w in re.findall(r"[A-Za-z]+", Path(f).read_text(encoding="utf-8", errors="replace")))
    return words


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--vocab-root", default="")
    ap.add_argument("--rows", default="")
    args = ap.parse_args()
    vocab = vocabulary(Path(args.vocab_root) if args.vocab_root else None)
    own = Counter(w.lower() for spec in treaty.INSTRUMENTS.values() for w in re.findall(r"[A-Za-z]+", (Path(args.source_dir) / spec["file"]).read_text(encoding="utf-8")))
    for w, n in own.items():
        if n >= 3 and len(w) >= 5:
            vocab[w] += n  # words the treaty itself prints whole at least 3 times
    # a piece counts as a word of its own only when it is common (a fragment such as "ment" is rare as a word)
    is_word = (lambda w, piece=False: vocab[w] >= (100 if piece else 1)) if vocab else None
    out = Path(args.out_dir)
    (out / "eng" / "treaties").mkdir(parents=True, exist_ok=True)
    entries, log_lines = [], []
    for key, spec in treaty.INSTRUMENTS.items():
        xml, flags, log = treaty.convert_file(key, args.source_dir, is_word)
        name = spec["law_id"].split("/")[1]
        path = out / "eng" / "treaties" / f"{name}.xml"
        path.write_bytes(xml)
        law = laws.read_law(xml, name)
        law.law_id = spec["law_id"]
        print(f"{spec['law_id']}: {law.counts()} reader flags {law.flags} converter flags {flags}; line-break joins {len(log)}")
        entries.append({"instrument_key": key, "law_id": spec["law_id"], "path": f"eng/treaties/{name}.xml", "sha256": hashlib.sha256(xml).hexdigest(),
                        "unofficial_source": True, "notice": treaty.UNOFFICIAL_NOTICE.format(name=spec["name"], vol=spec["vol"])})
        log_lines += [f"{spec['law_id']} {w}: {a!r} -> {b!r}" for w, a, b in log]
        log_lines += [f"{spec['law_id']} OCR repair, article {art}: {bad!r} -> {good!r}" for art, bad, good in treaty.OCR_FIXES if (art.isdigit() and not spec["roman"])]
    manifest = {
        "source": "United Nations Treaty Series vol. 189 (No. 2545) and vol. 606 (No. 8791), English text layer of the scans in data/reference_library/non_xml_authorities",
        "source_commit": "repository file, OCR text; unofficial source",
        "note": "Treaty batch: 1951 Refugee Convention and 1967 Protocol, split by backend/ingest_v2/research/treaty.py. UNOFFICIAL source (OCR): the page says so.",
        "laws": entries,
    }
    (out / "batch_treaty_manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    (out / "treaty_join_log.txt").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    print(f"manifest and join log written to {out}")

    if args.rows:
        store = law_link.LawStore(out)
        c = Counter()
        n = 0
        linked_by_label = Counter()
        for path in sorted(glob.glob(args.rows)):
            for line in gzip.open(path, "rt", encoding="utf-8"):
                r = json.loads(line)
                n += 1
                key = r.get("instrument_key")
                if r.get("law_id") or key not in treaty.KEY_TO_LAW:
                    continue
                law = treaty.law_for_key(key)
                if not r.get("provision"):
                    c[key, "no_provision"] += 1
                    continue
                prov = treaty.normalize_provision(key, r["provision"])
                res = law_link.link_row(law, prov, store, r.get("text"))
                c[key, res.status + (":" + res.cause if res.cause else "")] += 1
                if res.status != "not_linked":
                    linked_by_label[key, r["provision"], res.address] += 1
        for k, v in sorted(c.items()):
            print("rows", k, v)
        tot = sum(v for (k, s), v in c.items() if s.startswith("linked"))
        print(f"would link {tot} of {n} export rows = {100 * tot / n:.2f}%")
        print("top labels read:", linked_by_label.most_common(15))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
