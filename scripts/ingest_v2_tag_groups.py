"""Write (or check) the list files made from the vocabulary outline files. Offline: no database, no network.

  python scripts/ingest_v2_tag_groups.py            write the three files in backend/ingest_v2/tag_vocab/
  python scripts/ingest_v2_tag_groups.py --check    fail when either file is not what the outline files produce

flat_terms.tsv   the flat list the tagger uses: one tag per exact wording (wording, capitals mode, the plural and UK/US forms).
tag_groups.tsv   the old nesting kept on the side for the later linking step: per tag, the old topic it sat under and its
                 broad/ambiguous flags. old_topics.tsv holds each old topic: path, parent, extra parents, related links, notes.
                 The tagger never reads either, and nothing in a stored hit depends on them.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ingest_v2 import tag_vocab as tv  # noqa: E402

OUT = {
    "flat_terms.tsv": (lambda g, f: tv.flat_rows(f), tv.FLAT_COLUMNS),
    "tag_groups.tsv": (tv.grouping_rows, tv.GROUPING_COLUMNS),
    "old_topics.tsv": (lambda g, f: tv.old_topic_rows(g), tv.OLD_TOPIC_COLUMNS),
}


def expected() -> dict[str, str]:
    grouped = tv.build_grouped()
    flat = tv.flatten(grouped)
    out = {}
    for name, (fn, cols) in OUT.items():
        rows = fn(grouped, flat)
        out[name] = tv.tsv_text(rows, cols)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    bad = 0
    for name, text in expected().items():
        path = Path(tv.VOCAB_DIR) / name
        if a.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                print(f"{name} is out of date: run python scripts/ingest_v2_tag_groups.py")
                bad = 1
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path} ({text.count(chr(10)) - 1} rows)")
    return bad


if __name__ == "__main__":
    raise SystemExit(main())
