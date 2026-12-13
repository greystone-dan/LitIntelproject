"""Export, plan, write and undo of paragraph pinpoints in ingest_v2 (insert-only; the only deletes are the undo of a run's own rows).

Daniel, 2026-12-08: pinpoint linking for the stored citations, then citations are parked. Input: the resolved citations of one
resolve run (ingest_v2.case_citation_resolutions, read only) with their stored pinpoint words (ingest_v2.case_citations, read only), and
the stored paragraphs of the cited decisions (ingest_v2.case_current / paragraphs, read only). Output: ingest_v2.case_citation_pinpoints,
a NEW table beside the resolutions. Nothing existing is altered.

Steps: export (read only: three files), plan (offline from the export files), write (reads the plan back, checks hashes, inserts in ONE
transaction, counts, rolls back on any difference), undo (deletes exactly that run's rows). sample (read only) gathers the citing text
and the cited paragraphs for a list of resolution ids, for the blind accuracy read.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Iterable, Iterator

from sqlalchemy import text
from sqlalchemy.engine import Connection

from backend.ingest_v2 import citation_pinpoints as cp
from backend.ingest_v2.citation_store import PlanWriter, file_sha256, plan_fingerprint, read_plan  # noqa: F401 (re-exported)

SCHEMA = "ingest_v2"
TABLE = "case_citation_pinpoints"
CONTEXT_BEFORE, CONTEXT_AFTER = 500, 300


def write_jsonl_gz(path: str | Path, records: Iterable[dict]) -> int:
    n = 0
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
            n += 1
    return n


# ---------------------------------------------------------------- export (SELECT only)

CITES_SQL = text(
    f"SELECT r.resolution_id, r.cite_id, r.source_case_id, r.target_case_id, r.merged_row, c.pinpoint FROM {SCHEMA}.case_citation_resolutions r "
    f"JOIN {SCHEMA}.case_citations c ON c.cite_id = r.cite_id WHERE r.resolve_run_id = :run AND r.resolution = 'resolved' "
    "AND c.pinpoint IS NOT NULL AND btrim(c.pinpoint) <> '' ORDER BY r.resolution_id")
TARGET_VERSION_SQL = text(
    f"SELECT cc.case_id, cc.version_id, v.numbering FROM {SCHEMA}.case_current cc JOIN {SCHEMA}.case_versions v ON v.version_id = cc.version_id "
    "WHERE cc.case_id = ANY(:ids) ORDER BY cc.case_id")
TARGET_PARAS_SQL = text(
    f"SELECT version_id, number, paragraph_index FROM {SCHEMA}.paragraphs WHERE version_id = ANY(:v) AND number IS NOT NULL ORDER BY version_id, paragraph_index")


def export_cites(conn: Connection, run: int, stream: bool = True) -> Iterator[dict]:
    """stream=True reads row by row (sets stream_results on the connection it is given, so give it a connection of its own);
    stream=False reads on the connection as it is, for a caller that holds the only one (a one-connection engine)."""
    result = (conn.execution_options(stream_results=True) if stream else conn).execute(CITES_SQL, {"run": run})
    for r in result:
        yield {"resolution_id": r[0], "cite_id": r[1], "source_case_id": r[2], "target_case_id": r[3], "merged_row": bool(r[4]), "pinpoint": r[5]}
    conn.rollback()


def export_targets(conn: Connection, target_ids: list[int], batch: int = 400) -> Iterator[dict]:
    for i in range(0, len(target_ids), batch):
        ids = target_ids[i:i + batch]
        versions = {r[0]: (r[1], r[2]) for r in conn.execute(TARGET_VERSION_SQL, {"ids": ids})}
        pairs: dict[int, list] = {v[0]: [] for v in versions.values()}
        for vid, number, index in conn.execute(TARGET_PARAS_SQL, {"v": [v[0] for v in versions.values()]}):
            pairs[vid].append([number, index])
        conn.rollback()
        for case_id in ids:
            if case_id in versions:
                vid, numbering = versions[case_id]
                yield {"case_id": case_id, "version_id": vid, "numbering": numbering, "pairs": pairs[vid]}
            else:
                yield {"case_id": case_id, "version_id": None, "numbering": None, "pairs": []}


def sample_context(conn: Connection, ids: list[int], run: int) -> Iterator[dict]:
    """For the blind read: the citing text around the citation and the stored text of the cited paragraphs (read only)."""
    for resolution_id in ids:
        r = conn.execute(text(
            f"SELECT r.resolution_id, r.source_case_id, r.target_case_id, c.pinpoint, c.citation_text, c.offset_start, c.offset_end "
            f"FROM {SCHEMA}.case_citation_resolutions r JOIN {SCHEMA}.case_citations c ON c.cite_id = r.cite_id "
            "WHERE r.resolution_id = :i AND r.resolve_run_id = :run"), {"i": resolution_id, "run": run}).one_or_none()
        if r is None:
            continue
        flat = conn.execute(text("SELECT full_text FROM cases WHERE id = :i"), {"i": r.source_case_id}).scalar_one_or_none() or ""
        tgt = conn.execute(text("SELECT citation, title FROM cases WHERE id = :i"), {"i": r.target_case_id}).one_or_none()
        ver = conn.execute(text(f"SELECT version_id FROM {SCHEMA}.case_current WHERE case_id = :i"), {"i": r.target_case_id}).scalar_one_or_none()
        paras = []
        if ver is not None:
            rec = cp.build(r.pinpoint, {"numbering": "bare", "by_number": {}})
            numbers = rec["paragraphs"][:6] if rec else []
            if numbers:
                paras = [{"number": n, "index": ix, "text": t} for n, ix, t in conn.execute(text(
                    f"SELECT number, paragraph_index, text FROM {SCHEMA}.paragraphs WHERE version_id = :v AND number = ANY(:n) ORDER BY paragraph_index"),
                    {"v": ver, "n": numbers})]
        conn.rollback()
        yield {"resolution_id": r.resolution_id, "source_case_id": r.source_case_id, "target_case_id": r.target_case_id,
               "target_citation": tgt[0] if tgt else None, "target_title": tgt[1] if tgt else None, "pinpoint": r.pinpoint,
               "citation_text": r.citation_text,
               "context": flat[max(0, r.offset_start - CONTEXT_BEFORE): r.offset_end + CONTEXT_AFTER],
               "cited_paragraphs": paras}


# ---------------------------------------------------------------- plan (offline)

def load_targets(path: str | Path) -> dict[int, dict | None]:
    return targets_from_records(read_plan(path))


def targets_from_records(records: Iterable[dict]) -> dict[int, dict | None]:
    """Target records (as export_targets yields them) -> {case id: {version_id, numbering, by_number} or None}."""
    out: dict[int, dict | None] = {}
    for rec in records:
        if rec["version_id"] is None:
            out[rec["case_id"]] = None
            continue
        by_number: dict[int, list[int]] = {}
        for number, index in rec["pairs"]:
            by_number.setdefault(number, []).append(index)
        out[rec["case_id"]] = {"version_id": rec["version_id"], "numbering": rec["numbering"], "by_number": by_number}
    return out


def plan_records(cites_path: str | Path, targets: dict[int, dict | None]) -> Iterator[dict]:
    return plan_from_cites(read_plan(cites_path), targets)


def plan_from_cites(cites: Iterable[dict], targets: dict[int, dict | None]) -> Iterator[dict]:
    """Cite records (as export_cites yields them) -> pinpoint records; a cite with nothing to record gives none."""
    for c in cites:
        t = targets.get(c["target_case_id"])
        rec = cp.build(c["pinpoint"], t, merged_row=c["merged_row"])
        if rec is None:
            continue
        yield {"resolution_id": c["resolution_id"], "cite_id": c["cite_id"], "source_case_id": c["source_case_id"],
               "target_case_id": c["target_case_id"], "target_version_id": t["version_id"] if t else None, **rec}


class Tally:
    def __init__(self, seed: str = "pinpoints-2026-12-08"):
        self.seed = seed
        self.rows = 0
        self.by_status: Counter = Counter()
        self.flags: Counter = Counter()
        self.targets: Counter = Counter()
        self.samples: list[tuple[str, dict]] = []
        self.biggest: dict | None = None
        self.smallest: dict | None = None

    def add(self, rec: dict) -> None:
        self.rows += 1
        self.by_status[rec["status"]] += 1
        for flag in ("open_ended", "capped", "year_dropped"):
            self.flags[flag] += bool(rec[flag])
        self.flags["pages_too"] += bool(rec["pages"] and rec["paragraphs"])
        self.flags["paragraphs_named"] += len(rec["paragraphs"])
        self.targets[rec["target_case_id"]] += 1
        key = hashlib.md5(f"{rec['resolution_id']}:{self.seed}".encode()).hexdigest()
        self.samples.append((key, rec))
        if len(self.samples) > 2000:
            self.samples = sorted(self.samples, key=lambda t: t[0])[:20]
        n = len(rec["paragraphs"])
        if self.biggest is None or n > len(self.biggest["paragraphs"]):
            self.biggest = rec
        if rec["paragraphs"] and (self.smallest is None or rec["paragraphs"][0] < self.smallest["paragraphs"][0]):
            self.smallest = rec

    def counts(self) -> dict:
        return {"rows": self.rows, "by_status": dict(sorted(self.by_status.items())), "flags": dict(sorted(self.flags.items())),
                "distinct_targets": len(self.targets)}

    def random_rows(self, n: int = 20) -> list[dict]:
        return [t[1] for t in sorted(self.samples, key=lambda t: t[0])[:n]]


# ---------------------------------------------------------------- write / undo

_INSERT = text(
    f"INSERT INTO {SCHEMA}.{TABLE} (pin_run_id, resolution_id, cite_id, source_case_id, target_case_id, target_version_id, raw, paragraphs, pages, label, "
    "open_ended, capped, year_dropped, found, missing, indexes, ambiguous, status, parser_version, code_commit) VALUES "
    "(:run, :resolution_id, :cite_id, :source_case_id, :target_case_id, :target_version_id, :raw, :paragraphs, :pages, :label, :open_ended, :capped, "
    ":year_dropped, :found, :missing, :indexes, :ambiguous, :status, :pv, :cc)")


def table_exists(conn: Connection) -> bool:
    r = conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = :s AND table_name = :t"), {"s": SCHEMA, "t": TABLE}).scalar_one()
    conn.rollback()
    return bool(r)


def next_run(conn: Connection) -> int:
    n = conn.execute(text(f"SELECT coalesce(max(pin_run_id), 0) + 1 FROM {SCHEMA}.{TABLE}")).scalar_one()
    conn.rollback()
    return n


def check_resolutions_exist(conn: Connection, resolve_run: int, ids: list[int]) -> int:
    """How many planned resolution ids are NOT resolved rows of that resolve run (must be 0)."""
    missing = 0
    for i in range(0, len(ids), 50000):
        chunk = ids[i:i + 50000]
        found = conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.case_citation_resolutions WHERE resolve_run_id = :r AND resolution = 'resolved' AND resolution_id = ANY(:c)"),
                             {"r": resolve_run, "c": chunk}).scalar_one()
        missing += len(chunk) - found
    conn.rollback()
    return missing


def insert_run(conn: Connection, records: Iterable[dict], run: int, code_commit: str, chunk: int = 5000) -> int:
    buf: list[dict] = []
    n = 0
    for rec in records:
        buf.append({"run": run, "resolution_id": rec["resolution_id"], "cite_id": rec["cite_id"], "source_case_id": rec["source_case_id"],
                    "target_case_id": rec["target_case_id"], "target_version_id": rec["target_version_id"], "raw": rec["raw"],
                    "paragraphs": rec["paragraphs"], "pages": rec["pages"], "label": rec["label"], "open_ended": rec["open_ended"],
                    "capped": rec["capped"], "year_dropped": rec["year_dropped"], "found": rec["found"], "missing": rec["missing"],
                    "indexes": rec["indexes"], "ambiguous": rec["ambiguous"], "status": rec["status"], "pv": cp.PIN_VERSION, "cc": code_commit})
        n += 1
        if len(buf) >= chunk:
            conn.execute(_INSERT, buf)
            buf.clear()
    if buf:
        conn.execute(_INSERT, buf)
    return n


def run_outcomes(conn: Connection, run: int) -> dict:
    return {k: n for k, n in conn.execute(text(f"SELECT status, count(*) FROM {SCHEMA}.{TABLE} WHERE pin_run_id = :r GROUP BY 1"), {"r": run})}


def undo_plan(conn: Connection, run: int) -> dict:
    n = conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.{TABLE} WHERE pin_run_id = :r"), {"r": run}).scalar_one()
    newer = conn.execute(text(f"SELECT count(DISTINCT pin_run_id) FROM {SCHEMA}.{TABLE} WHERE pin_run_id > :r"), {"r": run}).scalar_one()
    fks = sorted(f"{a} -> {b}" for a, b in conn.execute(text(
        "SELECT c.conrelid::regclass::text, c.confrelid::regclass::text FROM pg_constraint c WHERE c.contype = 'f' AND c.confrelid = 'ingest_v2.case_citation_pinpoints'::regclass")))
    conn.rollback()
    stop = None
    if n == 0:
        stop = f"pin run {run} holds no rows"
    elif fks:
        stop = f"something references the table: {fks}"
    return {"stop": stop, "n": n, "text": f"pin run {run}: rows now {n}; newer pin runs: {newer}; foreign keys onto this table: {fks or 'none'}"}


def undo_run(conn: Connection, run: int, expect: int) -> None:
    d = conn.execute(text(f"DELETE FROM {SCHEMA}.{TABLE} WHERE pin_run_id = :r"), {"r": run}).rowcount
    if d != expect:
        raise SystemExit(f"STOP: deleted {d}, expected {expect}. Rolled back, nothing kept.")
