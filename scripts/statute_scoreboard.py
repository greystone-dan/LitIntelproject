"""Statute scoreboard: runs the law-reference reader over the decisions of the statute test split and prints the numbers
used to judge each wave of the statute work (same numbers every wave). Offline: reads local files only, no database, no
network, no model.

Usage:
    python scripts/statute_scoreboard.py --split STATUTE_WAVE_SPLIT.csv --data-dir DIR_WITH_EXPORT_CSVS \\
        [--sets DEV_audit_read,DEV_open] [--rows-out rows.json.gz] [--misses-out misses.csv] [--summary-out summary.json]
    python scripts/statute_scoreboard.py --compare OLD_rows.json.gz NEW_rows.json.gz     # changed-rows check

The split file has one line per decision (case_id, court, language, year, source_file, set). Sets named TEST_* are the
sealed blind-test blocks: they are refused unless named in --open-sealed, which is only for that wave's blind test.

What it prints, for decisions from 2000 on and for older ones, and by court:
  * statute rows, how many are "sure", and the plain `result` of each row;
  * section mentions (see MENTION_RE) and how many have no statute row (the miss report);
  * with --rows-out, every statute row from 2000 on, with the words around it, so a reader can check the numbers.
Numbers that need a person reading rows (wrong law among accepted rows, right section number) are not computed here.
"""

from __future__ import annotations

import argparse
import collections
import csv
import gzip
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TARGET_YEAR = 2000  # the target is decisions from 2000 on; older ones are counted on a separate line
COURTS = ("FC", "FCA", "SCC")

# A "section mention": a section-shaped word followed by a number. Frozen in wave 0: the Reviewer's list of uncovered
# mentions is drawn from this definition. English and French. A bare number after "paragraph" that is a pointer into a
# decision ("at paragraph 52", "paragraph 11 above") is not counted (statute_check.looks_like_decision_pinpoint).
# The audit of 2026-11-30 did not record its own pattern; this one is broader (6,758 mentions, 3,734 with no row on the
# 275 audit decisions, against 5,373 and 2,657 in the audit), so the audit's "49%" and this script's figure are not the
# same measure. Compare waves only against the figures this script prints.
MENTION_RE = re.compile(
    r"\b(?P<word>sections?|subsections?|paragraphs?|articles?|rules?|ss?|subs?|arts?|paras?|paragraphes?|alinéas?|règles?)\b\.?\s*"
    r"(?P<num>\d{1,4}(?:\.\d+)?(?:\s?\([a-zA-Z0-9.]{1,6}\))*)",
    re.IGNORECASE,
)


def is_law_shaped(words: str) -> bool:
    """Wave E2: a mention that can be a law reference. Not: "para." / "paras." (a pointer into a decision) and a bare
    "paragraph 36" / "paragraphs 39 to 86" with no bracket (the same). The frozen count above still includes them."""
    m = MENTION_RE.match(words)
    if m is None:
        return True
    word, num = m.group("word").lower().rstrip("."), m.group("num")
    if word in ("para", "paras", "par"):
        return False
    if word in ("paragraph", "paragraphs", "paragraphe", "paragraphes") and "(" not in num:
        return False
    return True


def split_rows(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def load_decisions(split: list[dict], data_dir: str) -> dict[str, dict]:
    """The decision rows (id, court, language, citation, date, full_text) named by the split, read from the export CSVs."""
    csv.field_size_limit(10**9)
    want: dict[str, dict] = {}
    by_file: dict[str, set[str]] = collections.defaultdict(set)
    for s in split:
        by_file[s["source_file"]].add(s["case_id"])
        want[s["case_id"]] = s
    out: dict[str, dict] = {}
    for fname, ids in by_file.items():
        path = Path(data_dir) / fname
        if not path.exists():
            raise SystemExit(f"missing export file: {path}")
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("id") in ids and r.get("full_text") and r["id"] not in out:
                    out[r["id"]] = r
    missing = sorted(set(want) - set(out))
    if missing:
        print(f"WARNING: {len(missing)} decisions in the split have no text in the exports (first: {missing[:5]})", file=sys.stderr)
    return out


def mentions_in(text: str) -> list[tuple[int, int, str]]:
    from backend.ingest_v2.statute_check import looks_like_decision_pinpoint

    out = []
    for m in MENTION_RE.finditer(text):
        if looks_like_decision_pinpoint(text[max(0, m.start() - 100) : m.start()], m.group("word"), m.group("num"), text[m.end() : m.end() + 40]):
            continue
        out.append((m.start(), m.end(), m.group(0)))
    return out


def run(split: list[dict], data_dir: str, sets: set[str]):
    from backend.ingest_v2.citations import CITATIONS_VERSION, read_citations

    chosen = [s for s in split if s["set"] in sets]
    decisions = load_decisions(chosen, data_dir)
    rows_out: list[dict] = []
    misses: list[dict] = []
    per = collections.defaultdict(collections.Counter)  # (period, court) -> counter
    t0 = time.time()
    for s in chosen:
        d = decisions.get(s["case_id"])
        if not d:
            continue
        text = d["full_text"]
        year = int(d["date"][:4]) if (d.get("date") or "")[:4].isdigit() else (int(s["year"]) if s["year"].isdigit() else None)
        period = "2000_on" if (year or 0) >= TARGET_YEAR else "older"
        court = s["court"]
        try:
            res = read_citations(text, court, d.get("language") or None, own_citation=d.get("citation") or None, decision_year=year)
        except Exception as exc:  # one bad decision must not stop a run
            per[(period, court)]["exceptions"] += 1
            print(f"ERROR {s['case_id']}: {exc!r}", file=sys.stderr)
            continue
        c = per[(period, court)]
        c["decisions"] += 1
        laws = [r for r in res.rows if r.kind == "statute"]
        spans = sorted((r.start, r.end) for r in laws)
        not_laws = list(getattr(res, "not_laws", []))  # law-shaped text dropped as not a law reference (wave E1); counted as handled
        spans_with_drops = spans + [(a, b) for a, b, _w, _why in not_laws]
        for _a, _b, _w, why in not_laws:
            c["not_law_" + why] += 1
        for r in laws:
            c["rows"] += 1
            c["sure"] += r.status == "sure"
            c["result_" + (r.result or "none")] += 1
            if year and year >= TARGET_YEAR:
                rows_out.append(
                    dict(id=s["case_id"], set=s["set"], court=court, year=year, lang=d.get("language"), text=r.text, start=r.start,
                         end=r.end, normalized=r.normalized, provision=r.provision, instrument_key=r.instrument_key, law_id=r.law_id, law_candidates=list(getattr(r, "law_candidates", ()) or ()), law_note=getattr(r, "law_note", None),
                         status=r.status, result=r.result, result_rule=r.result_rule, provision_to=getattr(r, "provision_to", None), flags=list(r.flags), rule=r.rule,
                         conf=r.confidence, gi=r.group_index, gs=r.group_size,
                         before=text[max(0, r.start - 400) : r.start], after=text[r.end : r.end + 200])
                )
        for ms, me, words in mentions_in(text):
            c["mentions"] += 1
            shaped = is_law_shaped(words)
            c["law_shaped"] += shaped
            if not any(cs < me and ms < ce for cs, ce in spans_with_drops):
                c["mentions_no_row"] += 1
                c["law_shaped_no_row"] += shaped
                misses.append(dict(id=s["case_id"], court=court, year=year, period=period, words=words, start=ms, end=me,
                                   context=text[max(0, ms - 150) : me + 100].replace("\n", " ")))
    return CITATIONS_VERSION, per, rows_out, misses, time.time() - t0


def summarize(per) -> dict:
    out: dict = {}
    for period in ("2000_on", "older"):
        tot = collections.Counter()
        by_court = {}
        for court in COURTS:
            c = per.get((period, court), collections.Counter())
            by_court[court] = dict(c)
            tot.update(c)
        out[period] = dict(total=dict(tot), by_court=by_court)
    return out


def print_report(version: str, summary: dict, seconds: float) -> None:
    print(f"statute scoreboard, citation reader {version}, {round(seconds)} s")
    for period, label in (("2000_on", "Decisions from 2000 on"), ("older", "Older decisions (counted, never decide pass or fail)")):
        print(f"\n{label}")
        for name, c in [("all", summary[period]["total"])] + list(summary[period]["by_court"].items()):
            if not c:
                continue
            rows, mentions = c.get("rows", 0), c.get("mentions", 0)
            sure, miss = c.get("sure", 0), c.get("mentions_no_row", 0)
            results = {k[7:]: v for k, v in c.items() if k.startswith("result_")}
            dropped = {k[8:]: v for k, v in c.items() if k.startswith("not_law_")}
            print(
                f"  {name:>4}: {c.get('decisions', 0)} decisions, {rows} rows, sure {sure}"
                f" ({round(100 * sure / rows) if rows else 0}%), results {results},"
                f" section mentions {mentions}, no row {miss} ({round(100 * miss / mentions) if mentions else 0}%),"
                f" law-shaped mentions {c.get('law_shaped', 0)}, no row {c.get('law_shaped_no_row', 0)}"
                f" ({round(100 * c.get('law_shaped_no_row', 0) / c['law_shaped']) if c.get('law_shaped') else 0}%)"
                + (f", dropped as not a law {dropped}" if dropped else "")
            )


def write_rows(path: str, rows: list[dict]) -> None:
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False)


def compare(old_path: str, new_path: str, show: int = 20) -> int:
    """Changed-rows check: rows that exist in one file and not the other, or differ in the answer fields."""
    def load(p):
        with gzip.open(p, "rt", encoding="utf-8") as fh:
            return json.load(fh)

    def key(r):
        return (str(r["id"]), int(r["start"]), int(r["end"]), r.get("text"), r.get("gi"))

    fields = ("normalized", "provision", "provision_to", "instrument_key", "law_id", "status", "flags", "rule", "conf", "result")
    old, new = {key(r): r for r in load(old_path)}, {key(r): r for r in load(new_path)}
    only_old, only_new = sorted(set(old) - set(new)), sorted(set(new) - set(old))
    changed = [k for k in old if k in new and any(str(old[k].get(f)) != str(new[k].get(f)) for f in fields)]
    print(f"rows: old {len(old)}, new {len(new)}; only in old {len(only_old)}; only in new {len(only_new)}; changed answer fields {len(changed)}")
    for label, ks in (("only in old", only_old), ("only in new", only_new), ("changed", changed)):
        for k in ks[:show]:
            print(label, k)
    return len(only_old) + len(only_new) + len(changed)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split")
    ap.add_argument("--data-dir")
    ap.add_argument("--sets", default="DEV_audit_read,DEV_open")
    ap.add_argument("--open-sealed", default="", help="comma list of TEST_n blocks to open (only for that wave's blind test)")
    ap.add_argument("--rows-out")
    ap.add_argument("--misses-out")
    ap.add_argument("--summary-out")
    ap.add_argument("--compare", nargs=2, metavar=("OLD", "NEW"))
    args = ap.parse_args()
    if args.compare:
        return 1 if compare(*args.compare) else 0
    if not args.split or not args.data_dir:
        ap.error("--split and --data-dir are required")
    sets = {x for x in args.sets.split(",") if x}
    allowed = {x for x in args.open_sealed.split(",") if x}
    sealed = {s for s in sets if s.startswith("TEST_") and s not in allowed}
    if sealed:
        raise SystemExit(f"refusing to open sealed blocks {sorted(sealed)}: name them in --open-sealed only for that wave's blind test")
    version, per, rows, misses, seconds = run(split_rows(args.split), args.data_dir, sets)
    summary = summarize(per)
    print_report(version, summary, seconds)
    if args.summary_out:
        Path(args.summary_out).write_text(json.dumps(dict(version=version, sets=sorted(sets), summary=summary), indent=1), encoding="utf-8")
    if args.rows_out:
        write_rows(args.rows_out, rows)
    if args.misses_out:
        with open(args.misses_out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["id", "court", "year", "period", "words", "start", "end", "context"])
            w.writeheader()
            w.writerows(misses)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
