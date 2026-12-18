"""Write EVERY statute reference of FC, FCA and SCC into ingest_v2.statute_refs (linked, source not available, or could not
determine, with the reason), as one new run in ingest_v2.statute_runs. Insert-only.

DRY RUN BY DEFAULT. Without a database login it is fully offline: it reads the reference export and the Justice law
XML, builds every row (backend/ingest_v2/statute_rows.py) and prints the PREDICTED counts, the row fingerprint, the known-answer
checks, the 20 largest decisions, 20 random rows and the first and last row. With a read-only login to the database it also
resolves each reference to its current decision version and paragraph and each linked law to its stored law version, and
checks that every linked (law, address, index) exists in the stored law text. Nothing is written.

--apply (needs the login, the two tables from ingest_v2_statute_create_tables.py and Daniel's typed yes to a post naming
this command, the commit and the predicted numbers) writes in ONE transaction: the run row and every reference row, then
counts the run's rows by status and rolls everything back on any difference from the prediction. The script holds no
UPDATE and no DELETE. It stops unless --expect-refs, --expect-counts and --expect-fingerprint all equal the dry run's
numbers, and unless the dry run's checks pass. Decisions with no current ingest_v2 version cannot be written yet; their
references are counted and listed (--expect-no-version N says how many are expected, default 0).
Operational: the plan holds every row in memory (about 4 GB for the first run) and the write is one transaction of that size; the
site can keep running; free disk (about 0.7 to 1.2 GB, an estimate) is stated before the write.
Undo: scripts/ingest_v2_statute_undo.py --run-id R --expect-rows N (its own typed yes: it deletes the run's rows).

    python scripts/ingest_v2_statute_write.py --rows 'EXPORT_part*.jsonl.gz' --xml-root DIR [--xml-root DIR2] --code-commit SHA --dry-run-file out.txt
    python scripts/ingest_v2_statute_write.py ... --site-dir C:\\ilit\\app --apply --expect-refs N --expect-counts linked=A,source_not_available=B,could_not_determine=C --expect-fingerprint H --undo-file undo.txt
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import text

from backend.batch_safety import make_limited_engine
from backend.ingest_v2 import law_link, statute_carry, statute_loader as L, statute_rows, store


def parse_counts(s: str) -> dict[str, int]:
    out = {}
    for part in s.split(","):
        k, _, v = part.partition("=")
        out[k.strip()] = int(v)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", required=True, nargs="+", help="export parts (jsonl.gz); globs allowed")
    ap.add_argument("--xml-root", required=True, action="append", help="folder with eng/acts and eng/regulations; repeat for the Constitution folder")
    ap.add_argument("--courts", default=",".join(L.SCOPE_COURTS))
    ap.add_argument("--code-commit", required=True)
    ap.add_argument("--known-answers", default=str(L.KNOWN_ANSWERS), help="JSON of hand-checked references (default: the file in the repo); 'none' only for tests")
    ap.add_argument("--overlay", default=None, help="link-gap picks (jsonl.gz, tiers T1 and T2 only): could_not_determine rows they name are linked when the pick's law holds the label; everything else is as without it")
    ap.add_argument("--expect-overlay-linked", type=int, default=None, help="with --overlay: how many picks the dry run linked (provision, whole-law and parent-held together)")
    ap.add_argument("--carry", default=None, help="carried link picks of statute runs 2 and 3 (backend/ingest_v2/statute_carry.py); 'default' = "
                    "data/statute_index/statute_link_carry_v1.jsonl.gz. Each pick is tried on the row of this export at the same place, with run 3's rules")
    ap.add_argument("--expect-carry-changed", type=int, default=None, help="with --carry: how many rows the dry run's carried picks changed")
    ap.add_argument("--note", default=None)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--dry-run-file", default=None)
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--site-dir", default=None, help="use the site's own database login, read from its settings in this folder (never printed)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--expect-refs", type=int, default=None)
    ap.add_argument("--expect-counts", default=None)
    ap.add_argument("--expect-fingerprint", default=None)
    ap.add_argument("--expect-no-version", type=int, default=0)
    ap.add_argument("--expect-text-differs", type=int, default=0, help="references whose words differ from the stored paragraph at their offsets, as the dry run listed them (written with no paragraph index)")
    ap.add_argument("--undo-file", default=None)
    ap.add_argument("--compare-stored", action="store_true", help="with a login: compare, decision by decision, with the newest finished stored run (read only)")
    args = ap.parse_args()
    courts = tuple(c.strip() for c in args.courts.split(",") if c.strip())
    if not set(courts) <= set(L.SCOPE_COURTS):
        raise SystemExit("scope is FC, FCA and SCC only")
    if args.apply and not (args.expect_refs is not None and args.expect_counts and args.expect_fingerprint and args.undo_file):
        raise SystemExit("--apply needs --expect-refs, --expect-counts, --expect-fingerprint and --undo-file")
    if args.apply and args.overlay and args.expect_overlay_linked is None:
        raise SystemExit("--apply with --overlay needs --expect-overlay-linked")
    if args.apply and args.carry and args.expect_carry_changed is None:
        raise SystemExit("--apply with --carry needs --expect-carry-changed")
    if args.overlay and args.carry:
        raise SystemExit("--overlay and --carry together would apply run 2's picks twice; --carry already holds them")
    if args.apply and args.known_answers == "none":
        raise SystemExit("--apply never runs without the known-answer checks")
    if args.apply and not (args.database_url or args.site_dir):
        raise SystemExit("--apply needs a database login (--database-url or --site-dir)")

    files = L.export_files(args.rows)
    rows, seen = L.read_export(files, courts)
    tmp = L.union_root(args.xml_root)
    lstore = law_link.LawStore(tmp.name)
    overlay = L.read_overlay(args.overlay) if args.overlay else None
    carry_path = str(statute_carry.CARRY_PATH) if args.carry == "default" else args.carry
    carry = statute_carry.read_carry(carry_path) if carry_path else None
    plan = L.Plan(rows, lstore, args.seed, None if args.known_answers == "none" else Path(args.known_answers), overlay=overlay, carry=carry)
    checks = plan.checks()
    problems = [f"{n} ({d})" for n, ok, d in checks if not ok]
    if overlay and args.expect_overlay_linked is not None:
        got_linked = sum(n for o, n in plan.overlay_result.items() if o.startswith("linked") or o == "held_parent")
        if got_linked != args.expect_overlay_linked:
            problems.append(f"overlay linked {got_linked}, expected {args.expect_overlay_linked}")
    if carry is not None and args.expect_carry_changed is not None and len(plan.changed) != args.expect_carry_changed:
        problems.append(f"carried picks changed {len(plan.changed)} rows, expected {args.expect_carry_changed}")
    db_lines: list[str] = []
    res = None
    engine = None
    if args.database_url or args.site_dir:
        url = store.resolve_url(args.database_url, args.site_dir)
        db_lines.append("  database login: " + store.describe_url(url))
        engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-statute-write")
        with engine.connect() as conn:
            missing = L.tables_ready(conn)
            if missing:
                db_lines.append(f"  STOP: ingest_v2 lacks {', '.join(missing)}")
                problems.append("tables missing: " + ", ".join(missing))
            else:
                res = L.resolve(conn, plan)
                db_lines += res.lines
                problems += L.resolve_problems(res, args.expect_text_differs)
                if res.no_version_rows and len(res.no_version) != args.expect_no_version:
                    problems.append(f"{len(res.no_version)} decisions have no current version (expected {args.expect_no_version})")
            conn.rollback()
    if res is not None and args.compare_stored:
        with engine.connect() as conn:
            db_lines += L.compare_with_stored(conn, plan)
            conn.rollback()
    lines = L.report_lines(plan, files, seen, db_lines)
    lines.append("\nPROBLEMS: " + ("; ".join(problems) if problems else "none"))
    text_out = "\n".join(lines) + "\n"
    if args.dry_run_file:
        Path(args.dry_run_file).write_text(text_out, encoding="utf-8")
    print(text_out)
    if not args.apply:
        print("dry run: nothing written")
        return 1 if problems else 0
    if problems or res is None:
        print("STOP: problems above. Nothing written.")
        return 2
    want = parse_counts(args.expect_counts)
    got = plan.status_counts()
    if args.expect_refs != plan.total or want != {k: got.get(k, 0) for k in want} or set(want) != set(got) or args.expect_fingerprint != plan.fingerprint:
        print(f"STOP: predicted {plan.total} rows {got} fingerprint {plan.fingerprint}; expected {args.expect_refs} {want} {args.expect_fingerprint}. Nothing written.")
        return 2
    writable = Counter(b["link_status"] for b, _, _ in res.rows)
    if len(res.rows) + res.no_version_rows != plan.total:
        print("STOP: rows resolved plus rows without a decision version do not add up. Nothing written.")
        return 2
    scope = ",".join(courts) + " (every reference in the export)"
    source = "; ".join(f"{Path(f).name} {L.file_sha256(f)}" for f in files)
    rules = {"row_builder": statute_rows.ROW_BUILDER_VERSION, "fingerprint": plan.fingerprint, "xml_roots": [Path(r).name for r in args.xml_root],
             "extractor_version": next((r.get("reader_version") for r in rows if r.get("reader_version")), "unknown"),
             "no_version_decisions": len(res.no_version), "text_differs": res.text_differs}
    if carry is not None:
        rules["link_carry"] = {"file": Path(carry_path).name, "sha256": L.file_sha256(carry_path), "picks": len(carry), "version": statute_carry.CARRY_VERSION,
                               "matched": {f"{statute_carry.STAGES[st]}:{o}": n for (st, o), n in sorted(plan.carry_how.items())},
                               "outcomes": {f"{statute_carry.STAGES[st]}:{o}": n for (st, o), n in sorted(plan.carry_result.items(), key=str)}}
    if overlay:
        rules["link_gap_overlay"] = {"file": Path(args.overlay).name, "sha256": L.file_sha256(args.overlay), "picks": len(overlay),
                                     "outcomes": {f"{t}:{o}": n for (t, o), n in sorted(plan.overlay_by_tier.items())}}
    with engine.connect() as conn:
        dup = conn.execute(text("SELECT count(*) FROM ingest_v2.statute_runs WHERE state <> 'undone' AND rules ->> 'fingerprint' = :f"), {"f": plan.fingerprint}).scalar_one()
        conn.rollback()
        if dup:
            print("STOP: a run with this exact fingerprint already exists and is not undone. Nothing written.")
            return 2
        with conn.begin():
            made = L.insert_run_and_rows(conn, plan, res, code_commit=args.code_commit, source=source, scope=scope, note=args.note, rules=rules)
            run_id = made["run_id"]
            actual = {s: n for s, n in conn.execute(text("SELECT link_status, count(*) FROM ingest_v2.statute_refs WHERE run_id = :r GROUP BY 1"), {"r": run_id})}
            actual_total = sum(actual.values())
            expect = {k: writable.get(k, 0) for k in set(writable) | set(actual)}
            if actual_total != len(res.rows) or {k: actual.get(k, 0) for k in expect} != expect:
                raise SystemExit(f"STOP: counted {actual} after writing, predicted {dict(writable)}. Rolled back, nothing kept.")
        print(f"ACTUAL run {run_id}: {actual_total} rows {dict(actual)} (predicted {len(res.rows)} {dict(writable)}); not written, no decision version yet: {res.no_version_rows}")
    Path(args.undo_file).write_text(
        f"run_id {run_id}\nrows {actual_total}\nundo (dry run first): python scripts/ingest_v2_statute_undo.py --site-dir C:\\ilit\\app --run-id {run_id}\n"
        f"undo apply: python scripts/ingest_v2_statute_undo.py --site-dir C:\\ilit\\app --run-id {run_id} --apply --expect-rows {actual_total}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
