"""Write the text of laws (current text only) into ingest_v2: law, parts, headings and provisions.

DRY RUN BY DEFAULT. It reads the XML files named in the manifest from a checkout of the Justice XML repository
(--justice-root), checks every file's SHA-256 against the manifest, cuts each law with backend/ingest_v2/laws.py,
runs the checks, and prints what it WOULD insert: counts per law and in total, the 20 largest provisions, 20 fixed
random provisions, the shortest, and the laws that carry a flag. With no database login it is fully offline; with
--site-dir or --database-url (the read-only login is enough) it also says which laws are already stored. Nothing is
written. --dry-run-file saves the output.

--apply inserts, insert-only, into ingest_v2.law_runs, law_versions, law_parts, law_headings and law_provisions only
(never public.*, never an existing row), in ONE transaction. It needs the five tables (scripts/ingest_v2_laws_create_tables.py)
and Daniel's typed yes to a post naming this command, the commit and the predicted counts. It stops before writing
unless --expect-laws, --expect-parts, --expect-headings and --expect-provisions all equal the predicted counts, and
after writing it counts the run's rows and rolls everything back if any count differs. Undo:
scripts/ingest_v2_laws_undo.py --run-id R.

Usage:
    python scripts/ingest_v2_laws_write.py --justice-root PATH_TO_laws-lois-xml --code-commit SHA --dry-run-file out.txt
    python scripts/ingest_v2_laws_write.py --justice-root PATH --code-commit SHA --site-dir C:\\ilit\\app --apply \\
        --expect-laws N --expect-parts N --expect-headings N --expect-provisions N
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2 import laws, laws_store

MANIFEST = PROJECT_ROOT / "data" / "law_text" / "first26_manifest.json"
INDEX = PROJECT_ROOT / "data" / "statute_index" / "doj_laws_index.json.gz"


class Tee:
    def __init__(self, path: str | None):
        self.lines: list[str] = []
        self.path = path

    def __call__(self, line: str = "") -> None:
        print(line)
        self.lines.append(line)

    def save(self) -> None:
        if self.path:
            Path(self.path).write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def build_all(justice_root: Path, out: Tee, manifest_path: Path = MANIFEST) -> tuple[list[laws_store.LawRows], dict, str]:
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    index = laws.load_index(INDEX)["laws"] if INDEX.exists() else {}
    built: list[laws_store.LawRows] = []
    id_from_file_name: list[str] = []
    for entry in manifest["laws"]:
        path = justice_root / entry["path"]
        if not path.exists():
            raise SystemExit(f"STOP: {path} is missing. Nothing read further.")
        data = path.read_bytes()
        got = hashlib.sha256(data).hexdigest()
        if got != entry["sha256"]:
            raise SystemExit(f"STOP: {entry['path']} has hash {got}, the manifest says {entry['sha256']}. Is the checkout at commit {manifest['source_commit']}?")
        law = laws.read_law(data, path.stem)
        if law.law_id != entry["law_id"]:
            # The file's own name is the Justice id. A few files print a different number inside (an en dash in
            # SI/2006-16, "P.C. 1945-7421" in file SI-45-7421), so the manifest's id (from the file path) is kept,
            # but only when its file name is exactly this file's and its folder agrees with the law's kind.
            folder = "acts" if law.kind == "Act" else "regulations"
            if entry["law_id"] != f"{folder}/{path.stem}":
                raise SystemExit(f"STOP: {entry['path']} reads as {law.law_id}, the manifest says {entry['law_id']}.")
            law.law_id = entry["law_id"]
            id_from_file_name.append(entry["law_id"])
        ix = index.get(law.law_id)
        built.append(laws_store.build_law_rows(law, data, instrument_key=entry["instrument_key"], index_sections=list(ix["s"]) if ix else None))
    if id_from_file_name:
        out(f"note: {len(id_from_file_name)} laws take their id from the file name because the number printed inside differs: {id_from_file_name[:10]}")
    return built, manifest, manifest_sha


def totals(built: list[laws_store.LawRows]) -> dict[str, int]:
    t = {"law_versions": 0, "law_parts": 0, "law_headings": 0, "law_provisions": 0}
    for b in built:
        for k, v in b.counts().items():
            t[k] += v
    return t


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--justice-root", required=True, help="checkout of justicecanada/laws-lois-xml at the manifest's commit")
    ap.add_argument("--code-commit", required=True, help="git commit this code runs from (recorded in the run)")
    ap.add_argument("--manifest", default=str(MANIFEST), help="manifest of the laws to load (default: the first 26)")
    ap.add_argument("--apply", action="store_true", help="insert (default: dry run)")
    ap.add_argument("--expect-laws", type=int)
    ap.add_argument("--expect-parts", type=int)
    ap.add_argument("--expect-headings", type=int)
    ap.add_argument("--expect-provisions", type=int)
    ap.add_argument("--dry-run-file", default=None)
    ap.add_argument("--seed", type=int, default=20261201)
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--site-dir", default=None, help="use the site's own database login, read from its settings in this folder (never printed)")
    args = ap.parse_args()
    out = Tee(args.dry_run_file)

    built, manifest, manifest_sha = build_all(Path(args.justice_root), out, Path(args.manifest))
    tot = totals(built)
    out(f"manifest sha256 {manifest_sha}; source commit {manifest['source_commit']}; reader {laws.READER_VERSION}; code {args.code_commit}")
    out(f"{'law':28} {'parts':>5} {'headings':>8} {'provisions':>10}  status  flags")
    for b in built:
        c = b.counts()
        out(f"{b.law_id:28} {c['law_parts']:5} {c['law_headings']:8} {c['law_provisions']:10}  {b.version['status']:7} {b.version['flags']}")
    blocked = [b.law_id for b in built if b.failed_checks]
    out(f"\nPREDICTED: {tot['law_versions']} laws, {tot['law_parts']} parts, {tot['law_headings']} headings, {tot['law_provisions']} provisions; flat text {sum(len(b.version['flat_text']) for b in built):,} characters")
    if blocked:
        out(f"STOP: blocking checks failed for {blocked}")
    allp = [(b.law_id, p) for b in built for p in b.provisions if p["text"]]
    out("\n20 largest provisions:")
    for lid, p in sorted(allp, key=lambda t: -len(t[1]["text"]))[:20]:
        out(f"  {lid} {p['address']} ({p['zone']}, {len(p['text'])} chars)")
    out(f"\n20 random provisions (seed {args.seed}):")
    for lid, p in random.Random(args.seed).sample(allp, min(20, len(allp))):
        out(f"  {lid} {p['address']} [{p['zone']}] {p['text'][:100]!r}")
    out("\nshortest and longest provision text:")
    lo = min(allp, key=lambda t: len(t[1]["text"]))
    hi = max(allp, key=lambda t: len(t[1]["text"]))
    out(f"  shortest {lo[0]} {lo[1]['address']} {lo[1]['text']!r}")
    out(f"  longest  {hi[0]} {hi[1]['address']} {len(hi[1]['text'])} chars")

    url = None
    if args.database_url or args.site_dir or args.apply:
        from backend.batch_safety import make_limited_engine
        from backend.ingest_v2 import store

        url = store.resolve_url(args.database_url, args.site_dir)
        out("\ndatabase login: " + store.describe_url(url))
    if url is None:
        out("\noffline: no database login given, so stored laws were not compared")
        if not args.apply:
            out("dry run: nothing written")
            out.save()
            return 1 if blocked else 0

    engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-ingest-v2-laws-write")
    with engine.connect() as conn:
        have = laws_store.tables_exist(conn)
        if len(have) != len(laws_store.TABLES):
            out(f"the law tables are not all there yet (found: {', '.join(have) or 'none'})")
            conn.rollback()
            if args.apply:
                out("STOP: create the tables first. Nothing written.")
                out.save()
                return 2
            out("dry run: nothing written")
            out.save()
            return 1 if blocked else 0
        current = laws_store.current_fingerprints(conn, [b.law_id for b in built])
        write, same = laws_store.split_changed(built, current)
        conn.rollback()
        out(f"already stored with the same file and reader: {len(same)} laws; to insert: {len(write)} laws")
        if not args.apply:
            out("dry run: nothing written (use --apply with the --expect-* counts)")
            out.save()
            return 1 if blocked else 0
        if blocked:
            out("STOP: blocking checks failed. Nothing written.")
            out.save()
            return 2
        want = totals(write)
        expect = {"law_versions": args.expect_laws, "law_parts": args.expect_parts, "law_headings": args.expect_headings, "law_provisions": args.expect_provisions}
        if any(v is None for v in expect.values()):
            raise SystemExit("--apply needs --expect-laws, --expect-parts, --expect-headings and --expect-provisions")
        if want != expect:
            out(f"STOP: would insert {want}, expected {expect}. Nothing written.")
            out.save()
            return 2
        with conn.begin():
            run_id = laws_store.start_run(
                conn,
                code_commit=args.code_commit,
                source_commit=manifest["source_commit"],
                selection=f"manifest {manifest_sha}: {len(built)} laws",
                laws_planned=len(built),
                note=f"law-text load: current text, {len(built)} laws from {Path(args.manifest).name}",
            )
            for b in write:
                laws_store.write_law(conn, run_id, b)
            got = laws_store.run_counts(conn, run_id)
            if got != want:
                raise RuntimeError(f"actual {got} differs from predicted {want}: rolling back")
            laws_store.finish_run(conn, run_id, state="finished", laws_written=len(write), rows_written=got)
        out(f"WRITTEN run {run_id}: ACTUAL {got} = PREDICTED {want}")
    out.save()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
