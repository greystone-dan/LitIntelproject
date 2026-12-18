"""Read-only export of the law references (statute rows) the citation reader finds, in the file format of ingest_v2_statute_write.py.

Why: the statute writer loads an export file of reader rows. The first export was made by hand (scripts/research/statute_scoreboard.py over psql CSVs).
The citation writer runs the very same reader (backend/ingest_v2/citations.py) and drops the law rows ("statute_family_left_out"), so this
script runs the reader again and keeps exactly those rows. It writes nothing to any database.

    python scripts/ingest_v2_statute_export.py --courts RPD,RAD --site-dir C:\\ilit\\app --out-prefix OUT\\statute_refs_rpdrad --workers 4
    python scripts/ingest_v2_statute_export.py --courts RPD,RAD --cases-csv cases.csv --out-prefix OUT\\x     # from a CSV (tests)

Output: OUT_part0.jsonl.gz ... (one JSON row per law reference: decision_id, court, start, end, text, result, rule, status, flags,
group_index, group_size, law_note, instrument_key, normalized, provision, provision_to, law_id, reader_version, date (the decision's date: statute_rows uses it for laws renumbered in 1988); "rule" is the
law-resolution rule (result_rule, e.g. "context:3"), as statute_rows.build_row expects; "extraction_rule" is the extractor's rule) and a manifest line
with the row count (it must equal the citation plan's "law-family rows left to statute_refs"), per-court counts and each part's SHA-256.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import multiprocessing
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import importlib.util

PART_ROWS = 250_000


def _citations_write():
    spec = importlib.util.spec_from_file_location("ingest_v2_citations_write", PROJECT_ROOT / "scripts" / "ingest_v2_citations_write.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_batch(items: list[tuple]) -> list[dict]:
    """[(id, court, citation, date, language, full_text)] -> export rows of the law references, in reader order."""
    from backend.ingest_v2.citations import CITATIONS_VERSION, read_citations

    out: list[dict] = []
    for case_id, court, citation, date, language, full_text in items:
        year = int(date[:4]) if date and date[:4].isdigit() else None
        try:
            res = read_citations(full_text, court, language, citation, year)  # same call as citation_store.read_decision
        except Exception as exc:  # noqa: BLE001 - counted, not hidden
            out.append({"decision_id": int(case_id), "court": court, "error": repr(exc)[:300]})
            continue
        for r in res.rows:
            if r.kind != "statute":
                continue
            out.append({
                "decision_id": int(case_id), "court": court, "date": date, "start": r.start, "end": r.end, "text": r.text, "result": r.result,
                "rule": getattr(r, "result_rule", None) or None, "extraction_rule": r.rule or None, "status": r.status, "flags": list(r.flags), "group_index": r.group_index, "group_size": r.group_size,
                "law_note": getattr(r, "law_note", None), "instrument_key": r.instrument_key, "normalized": r.normalized,
                "provision": r.provision, "paragraph": r.paragraph_number, "law_candidates": list(getattr(r, "law_candidates", ()) or ()), "provision_to": getattr(r, "provision_to", None), "law_id": r.law_id,
                "reader_version": CITATIONS_VERSION,
            })
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--courts", default="RPD,RAD")
    ap.add_argument("--site-dir", default=None)
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--cases-csv", default=None)
    ap.add_argument("--ids", default=None, help="a file with one decision id per line (default: every decision with text)")
    ap.add_argument("--out-prefix", required=True)
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()
    courts = tuple(c.strip().upper() for c in args.courts.split(",") if c.strip())
    cw = _citations_write()
    if args.cases_csv:
        batches = cw.items_from_csv(args.cases_csv, courts)
        conn = None
    else:
        from backend.batch_safety import make_limited_engine
        from backend.ingest_v2 import store

        if not (args.site_dir or args.database_url):
            raise SystemExit("needs --site-dir or --database-url, or --cases-csv")
        engine = make_limited_engine(store.resolve_url(args.database_url, args.site_dir), statement_timeout_ms=600_000,
                                     application_name="ilit-ingest-v2-statute-export")
        conn = engine.connect()
        if args.ids:
            ids = sorted({int(x) for x in Path(args.ids).read_text(encoding="utf-8").split()})
        else:
            ids = [r[0] for r in conn.execute(cw.SELECT_ALL_IDS, {"courts": list(courts)})]
            conn.rollback()
        batches = cw.items_from_db(conn, ids, courts)
    parts: list[tuple[str, hashlib._Hash, int]] = []
    state = {"gz": None, "n": 0, "h": None, "path": None}
    total, by_court, errors = 0, Counter(), 0

    def open_part():
        path = f"{args.out_prefix}_part{len(parts)}.jsonl.gz"
        state.update(gz=gzip.GzipFile(filename="", mode="wb", fileobj=open(path, "wb"), mtime=0), n=0, h=hashlib.sha256(), path=path)

    def close_part():
        if state["gz"] is not None:
            state["gz"].fileobj.flush()
            fo = state["gz"].fileobj
            state["gz"].close()
            fo.close()
            parts.append((state["path"], state["n"]))
            state["gz"] = None

    def add(row: dict) -> None:
        nonlocal total, errors
        if "error" in row:
            errors += 1
            return
        if state["gz"] is None or state["n"] >= PART_ROWS:
            close_part()
            open_part()
        state["gz"].write((json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8"))
        state["n"] += 1
        total += 1
        by_court[row["court"]] += 1

    done = 0
    try:
        if args.workers > 1:
            with multiprocessing.Pool(args.workers) as pool:
                for rows in pool.imap(read_batch, batches):
                    for r in rows:
                        add(r)
                    done += 1
                    if done % 40 == 0:
                        print(f"  batches {done}, rows {total}", flush=True)
        else:
            for b in batches:
                for r in read_batch(b):
                    add(r)
    finally:
        close_part()
        if conn is not None:
            conn.close()
    print(f"export rows {total}; by court {dict(by_court)}; decisions the reader failed on {errors}")
    for path, n in parts:
        h = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        print(f"  {Path(path).name} rows {n} sha256 {h}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
