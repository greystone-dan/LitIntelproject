"""Run the keyword tagger over a CSV (or the zipped sample) of decisions. Reads and writes local files only.

Usage:
    python scripts/ingest_v2_tags_offline.py CASES.csv|sample.zip --report report.txt [--out hits.csv]
        [--court FC] [--limit N] [--show PREFIX [--show-n 40]] [--seed 1]

CASES.csv (or cases.csv inside the zip) needs id, court, full_text (citation, language optional). Writes one row per
tag occurrence to --out (decision, paragraph, offsets, text as found, topic, spelling) and a report: counts per tree,
topics per decision, the most common topics and spellings, topics never found, the 20 decisions with the most
hits, 20 random hits, and the min and max rows. --show prints random hits in context for topics whose id starts
with PREFIX (for reading hits by eye).
"""

from __future__ import annotations

import argparse
import collections
import csv
import io
import random
import statistics
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ingest_v2.tag_vocab import build
from backend.ingest_v2.tags import TAGS_VERSION, Matcher, tag_decision


def read_rows(path: str):
    csv.field_size_limit(10**9)
    if path.endswith(".zip"):
        z = zipfile.ZipFile(path)
        fh = io.TextIOWrapper(z.open("cases.csv"), encoding="utf-8-sig")
    else:
        fh = open(path, encoding="utf-8-sig")
    yield from csv.DictReader(fh)


def ctx(text: str, s: int, e: int, w: int = 90) -> str:
    return (text[max(0, s - w):s] + "[[" + text[s:e] + "]]" + text[e:e + w]).replace("\n", " ")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cases")
    ap.add_argument("--report", required=True)
    ap.add_argument("--out")
    ap.add_argument("--court")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--show")
    ap.add_argument("--show-n", type=int, default=40)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    vocab = build()
    matcher = Matcher(vocab)
    topics = vocab.topics
    rng = random.Random(args.seed)
    t0 = time.time()
    out = open(args.out, "w", newline="", encoding="utf-8") if args.out else None
    w = csv.writer(out) if out else None
    if w:
        w.writerow(["id", "court", "paragraph_index", "paragraph_number", "part_kind", "in_heading", "heading_index",
                    "start", "end", "para_start", "surface", "topic", "spelling", "spelling_origin", "lang", "flags", "context"])
    per_dec_topics, per_dec_hits = [], []
    topic_dec, spell_dec, tree_dec, topic_hits = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    courts = collections.Counter()
    sample_hits: list[tuple] = []   # reservoir of (decision id, hit, context)
    show: list[str] = []
    show_seen = 0
    biggest: list[tuple[int, str]] = []
    total = 0
    min_row = max_row = None
    for row in read_rows(args.cases):
        court = (row.get("court") or "").upper()
        if args.court and court != args.court:
            continue
        if args.limit and len(per_dec_hits) >= args.limit:
            break
        text = row.get("full_text") or ""
        hits = tag_decision(text, court, row.get("language"), matcher=matcher)
        courts[court] += 1
        found = {h.topic for h in hits}
        per_dec_topics.append(len(found))
        per_dec_hits.append(len(hits))
        biggest.append((len(hits), row.get("id", "")))
        topic_dec.update(found)
        spell_dec.update({vocab.spellings[h.spelling].text for h in hits})
        tree_dec.update({topics[t].tree_name for t in found})
        topic_hits.update(h.topic for h in hits)
        for h in hits:
            total += 1
            sp = vocab.spellings[h.spelling]
            rec = (row.get("id"), h, ctx(text, h.start, h.end))
            if len(sample_hits) < 20:
                sample_hits.append(rec)
            elif rng.random() < 20 / total:
                sample_hits[rng.randrange(20)] = rec
            key = (row.get("id"), h.start)
            if min_row is None or key < min_row[0]:
                min_row = (key, rec)
            if max_row is None or key > max_row[0]:
                max_row = (key, rec)
            if args.show and h.topic.startswith(args.show):
                show_seen += 1
                line = f"{row.get('id')} {h.topic} ({sp.origin}): {ctx(text, h.start, h.end)}"
                if len(show) < args.show_n:
                    show.append(line)
                elif rng.random() < args.show_n / show_seen:
                    show[rng.randrange(args.show_n)] = line
            if w:
                w.writerow([row.get("id"), court, h.paragraph_index, h.paragraph_number, h.part_kind, int(h.in_heading),
                            h.heading_index, h.start, h.end, h.para_start, h.surface, h.topic, sp.text, sp.origin,
                            h.lang, ",".join(sorted(sp.flags)), h.context or ""])
    if out:
        out.close()
    n = len(per_dec_hits)
    lines = [
        f"Keyword tags dry run, tagger {TAGS_VERSION}, vocabulary {vocab.version}: {len(topics)} topics, "
        f"{len(vocab.spellings)} spellings ({len(vocab.problems)} list problems)",
        f"Decisions: {n} {dict(courts)}; hits: {total}; {time.time() - t0:.0f} s",
    ]
    if n:
        lines.append(f"Topics per decision: median {statistics.median(per_dec_topics)}, min {min(per_dec_topics)}, max {max(per_dec_topics)}")
        lines.append(f"Hits per decision: median {statistics.median(per_dec_hits)}, min {min(per_dec_hits)}, max {max(per_dec_hits)}")
        lines.append(f"Topics found at least once: {len(topic_dec)} of {len(topics)}")
        lines.append("\nDecisions with at least one topic, by tree:")
        lines += [f"  {c:6d}  {k}" for k, c in tree_dec.most_common()]
        lines.append("\nTopics in more than a third of decisions (broad candidates):")
        lines += [f"  {c:6d}  {topics[t].path}{' [broad]' if 'broad' in topics[t].flags else ''}" for t, c in topic_dec.most_common() if c > n / 3]
        lines.append("\n80 most common topics (decisions, hits):")
        lines += [f"  {c:6d} {topic_hits[t]:8d}  {topics[t].path}" for t, c in topic_dec.most_common(80)]
        lines.append("\n80 most common spellings (decisions):")
        lines += [f"  {c:6d}  {s}" for s, c in spell_dec.most_common(80)]
        lines.append("\n20 decisions with the most hits:")
        lines += [f"  {c:6d}  {i}" for c, i in sorted(biggest, reverse=True)[:20]]
        lines.append("\n20 random hits:")
        for i, h, c in sample_hits:
            lines.append(f"  {i} p{h.paragraph_number} {h.part_kind} {h.topic}: {c}")
        for label, r in (("min row", min_row), ("max row", max_row)):
            if r:
                i, h, c = r[1]
                lines.append(f"\n{label}: {i} start {h.start} p{h.paragraph_number} {h.topic}: {c}")
        never = [t for t in topics.values() if t.id not in topic_dec]
        lines.append(f"\nTopics never found: {len(never)} (by tree: {dict(collections.Counter(t.tree for t in never))})")
    if show:
        lines.append(f"\nHits for {args.show} ({show_seen} in all, {len(show)} shown at random):")
        lines += ["  " + s for s in show]
    Path(args.report).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:8]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
