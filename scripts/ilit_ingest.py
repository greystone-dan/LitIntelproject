"""Take decisions into pipeline v3: every layer, in order, insert-only. One command (backend/ingest_v2/intake.py).

Three uses. Every one prints what it does; nothing is written without --apply.

1) DRY RUN (default). SELECT only. Reads the chosen decisions, runs every layer in memory and prints the predicted rows per
   table, the decisions held out and why, and one line per decision. Saves the manifest (the exact decisions, code versions
   and predictions) to --out and prints its SHA-256: the number the approval names.

     python scripts/ilit_ingest.py --site-dir C:\\ilit\\app --new --xml-root C:\\ilit\\law_xml_855cdfc6 --xml-root C:\\ilit\\law_xml_constitution --code-commit SHA --out D:\\ilit_intake\\2026-12-20

2) APPLY. Needs Daniel's typed yes to a post naming the command, the commit, the manifest SHA-256 and the predicted rows.
   Computes the plan again, stops unless the manifest is identical, then writes layer by layer (one transaction each,
   counted, rolled back on any difference). The undo record is saved after every layer.

     python scripts/ilit_ingest.py ... same arguments ... --apply --expect-manifest SHA256 --undo-file D:\\ilit_intake\\2026-12-20\\undo.json

3) UNDO of one intake. Dry run by default (counts what would be removed, checks nothing else points at it); --apply with
   --expect-total N removes it in one transaction (its own typed yes: it deletes rows).

     python scripts/ilit_ingest.py --site-dir C:\\ilit\\app --undo D:\\ilit_intake\\2026-12-20\\undo.json [--apply --expect-total N]

4) RESUME of an intake that stopped after layer 5 (for example "QueuePool limit"). Writes only pinpoints, law references and
   tags, for the decisions of the saved manifest, and adds their runs to the same undo file. Never rewrites layers 1 to 5;
   stops on any count difference from the manifest. Dry run by default; --apply needs --expect-manifest (the manifest's SHA).

     python scripts/ilit_ingest.py --site-dir C:\\ilit\\app --resume UNDO.json --manifest MANIFEST.json --xml-root ... --code-commit SHA [--apply --expect-manifest SHA256]

Which decisions: --new = every decision of the chosen courts with text and no stored paragraphs yet (for example the ones
scripts/daily_intake.py just imported); --ids FILE = these ids (one per line). New decisions come into the library list
(public.cases) through scripts/daily_intake.py, which is its own step with its own yes.

The database login comes from --site-dir (the site's own settings, never printed) or --database-url. --xml-root is the
Justice law XML the law references are linked against (repeat it for the Constitution folder), as for the statute runs.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.batch_safety import lower_process_priority, make_limited_engine  # noqa: E402
from backend.ingest_v2 import intake  # noqa: E402
from backend.ingest_v2 import store  # noqa: E402


def read_ids(path: str) -> list[int]:
    ids = [int(x) for x in Path(path).read_text(encoding="utf-8").split() if x.strip()]
    if len(set(ids)) != len(ids):
        raise SystemExit(f"{path}: an id is listed twice")
    return ids


def resume(a, engine, url) -> int:
    """--resume UNDO_FILE --manifest MANIFEST.json [--apply --expect-manifest SHA]: layers 6 to 8 only (see intake.resume_run)."""
    if not (a.manifest and a.code_commit and a.xml_root):
        raise SystemExit("--resume needs --manifest, --code-commit and --xml-root")
    if a.apply and not a.expect_manifest:
        raise SystemExit("--resume --apply needs --expect-manifest")
    manifest = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
    sha = intake.manifest_sha256(manifest)
    print(f"manifest SHA-256: {sha}")
    if a.apply and sha != a.expect_manifest.lower():
        print(f"STOP: the manifest file is {sha}, the approved one is {a.expect_manifest}. Nothing written.")
        return 2
    from backend.ingest_v2 import law_link
    from backend.ingest_v2 import statute_loader

    xml = statute_loader.union_root(a.xml_root)
    law_store = law_link.LawStore(xml.name)
    note = f"intake {sha[:12]} resumed (layers 6-8)" + (f"; {a.note}" if a.note else "")
    with engine.connect() as conn:
        missing = intake.missing_tables(conn)
        if missing:
            raise SystemExit(f"STOP: ingest_v2 lacks {', '.join(missing)}")
        try:
            intake.resume_run(conn, Path(a.resume), manifest, law_store=law_store, code_commit=a.code_commit, note=note, apply=a.apply)
        except Exception as exc:  # report, stop; whatever was written is in the undo record
            print(f"STOP: {exc}")
            if a.apply:
                print(f"Kept so far is listed in {a.resume}; undo with: python scripts/ilit_ingest.py --site-dir <site folder> --undo {a.resume}")
            return 3
    print("predicted and actual rows match on every layer. Undo record extended: " + a.resume if a.apply else "dry run: nothing written")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--new", action="store_true", help="every decision with text and no stored paragraphs yet")
    which.add_argument("--ids", help="a file with one decision id per line")
    which.add_argument("--undo", help="undo the intake recorded in this undo file")
    which.add_argument("--resume", help="finish an intake that stopped after layer 5: write only pinpoints, law references and tags, "
                                         "adding them to this undo file (needs --manifest)")
    ap.add_argument("--manifest", default=None, help="with --resume: the manifest_<sha12>.json the stopped intake was approved on")
    ap.add_argument("--courts", default=",".join(intake.COURTS), help="default FC,FCA,SCC,RPD,RAD")
    ap.add_argument("--site-dir", default=None, help="use the site's own database login from its settings in this folder (never printed)")
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--xml-root", action="append", default=[], help="Justice law XML folder (eng/acts, eng/regulations); repeat for more")
    ap.add_argument("--code-commit", default=None, help="the git commit this code runs from (recorded in every run)")
    ap.add_argument("--out", default=None, help="folder for the manifest and the dry-run report (created; files never overwritten)")
    ap.add_argument("--note", default=None, help="added to each run's note")
    ap.add_argument("--apply", action="store_true", help="write (default: dry run, nothing written)")
    ap.add_argument("--expect-manifest", default=None, help="with --apply: the manifest SHA-256 from the approved dry run")
    ap.add_argument("--undo-file", default=None, help="with --apply: where to save the undo record (must not exist)")
    ap.add_argument("--expect-total", type=int, default=None, help="with --undo --apply: rows the undo dry run counted")
    a = ap.parse_args(argv)

    url = store.resolve_url(a.database_url, a.site_dir)
    print("database login:", store.describe_url(url))
    print("priority:", lower_process_priority())
    engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-intake")

    if a.undo:
        record = json.loads(Path(a.undo).read_text(encoding="utf-8"))
        with engine.connect() as conn:
            lines, stops, total = intake.undo_check(conn, record)
            print(f"undo of intake {record['intake']} (manifest {record['manifest_sha256']}), newest layer first:")
            print("\n".join(lines))
            print(f"rows to delete: {total}")
            print("PROBLEMS: " + ("; ".join(stops) if stops else "none"))
            if not a.apply:
                print("dry run: nothing deleted (use --apply --expect-total N)")
                return 1 if stops else 0
            if a.expect_total is None:
                raise SystemExit("--undo --apply needs --expect-total N")
            for line in intake.undo_apply(conn, record, a.expect_total):
                print(line)
        print("undo finished")
        return 0

    courts = tuple(c.strip().upper() for c in a.courts.split(",") if c.strip())
    if not courts or not set(courts) <= set(intake.COURTS):
        raise SystemExit("--courts must be among FC, FCA, SCC, RPD and RAD")
    if not a.code_commit:
        raise SystemExit("--code-commit is needed (it is recorded in every run)")
    if not a.xml_root:
        raise SystemExit("--xml-root is needed (the law text the law references are linked against)")
    if a.resume:
        return resume(a, engine, url)
    if a.apply and not (a.expect_manifest and a.undo_file):
        raise SystemExit("--apply needs --expect-manifest and --undo-file")

    from backend.ingest_v2 import law_link
    from backend.ingest_v2 import statute_loader

    xml = statute_loader.union_root(a.xml_root)
    law_store = law_link.LawStore(xml.name)
    t0 = time.time()
    with engine.connect() as conn:
        missing = intake.missing_tables(conn)
        if missing:
            raise SystemExit(f"STOP: ingest_v2 lacks {', '.join(missing)}")
        if a.new:
            ids = intake.new_decision_ids(conn, courts)
            selection = f"new decisions (text, no stored paragraphs) in {','.join(courts)}: {len(ids)} ids"
        else:
            ids = read_ids(a.ids)
            selection = f"ids file {Path(a.ids).name}: {len(ids)} ids, courts {','.join(courts)}"
        if not ids:
            print(f"{selection}: nothing to take in")
            return 0
        decisions = intake.fetch_decisions(conn, ids, courts)
        if len(decisions) != len(ids):
            found = {d.id for d in decisions}
            print(f"note: {len(ids) - len(decisions)} ids have no text or are outside the courts: {sorted(set(ids) - found)[:20]}")
        plan = intake.build_plan(conn, decisions, law_store=law_store, code_commit=a.code_commit, selection=selection)
        sha = intake.manifest_sha256(plan.manifest)
        report = plan.report + [f"\nmanifest SHA-256: {sha}", f"planned in {time.time() - t0:.0f}s"]
        print("\n".join(report))
        if a.out:
            out = Path(a.out)
            out.mkdir(parents=True, exist_ok=True)
            tag = "apply" if a.apply else "dry_run"
            for name, body in ((f"manifest_{sha[:12]}.json", json.dumps(plan.manifest, indent=2, sort_keys=True)), (f"{tag}_{sha[:12]}.txt", "\n".join(report))):
                path = out / name
                if path.exists() and name.startswith("manifest"):
                    continue  # the same manifest again (same SHA): already saved
                if path.exists():
                    raise SystemExit(f"{path} exists: never overwritten")
                path.write_text(body + "\n", encoding="utf-8")
            print(f"saved to {out}")
        problems = intake.problems_in(plan.manifest)
        if not a.apply:
            print("dry run: nothing written")
            return 1 if problems else 0
        if problems:
            print("STOP: problems above. Nothing written.")
            return 2
        if sha != a.expect_manifest.lower():
            print(f"STOP: the manifest is {sha}, the approved one is {a.expect_manifest}. Something changed (decisions, text, code or "
                  "the stored data the plan reads). Nothing written: run the dry run again and post the new numbers.")
            return 2
        undo = intake.UndoRecord(Path(a.undo_file), selection, sha)
        note = f"intake {sha[:12]}" + (f"; {a.note}" if a.note else "")
        print("APPLY, layer by layer (ACTUAL rows):")
        try:
            intake.apply_plan(conn, plan, code_commit=a.code_commit, note=note, undo=undo)
        except Exception as exc:  # report, keep the undo record, stop
            print(f"STOP: {exc}")
            print(f"Kept so far is listed in {a.undo_file}; undo with: python scripts/ilit_ingest.py --site-dir <site folder> --undo {a.undo_file}")
            return 3
        print(f"predicted and actual rows match on every layer. Undo record: {a.undo_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
