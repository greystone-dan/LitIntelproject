"""Read, plan, write and undo a run of case citations in ingest_v2 (insert-only; the only deletes are the undo of a run's own rows).

Daniel, 2026-12-05: store the pipeline v3 citation reader's output, as it is, for the whole library (FC, FCA, SCC) as a new
run. That is the baseline later improvements are measured against. The reader (backend/ingest_v2/citations.py, version
CITATIONS_VERSION) is called exactly as scripts/ingest_v2_citations_offline.py calls it; nothing here changes what it
returns. Four new tables, defined in citation_schema.sql (new, empty, applied by hand after Daniel's typed yes).

What is kept: every row of the reader that is not a statute or other law reference (those are already in
ingest_v2.statute_refs and are only counted here), sure and flagged alike; one row per decision read, including decisions
with no citations and decisions the reader failed on; the citation-shaped text the reader could not cover (gaps).

Two steps, so the reader runs once:
1. plan: read each decision (public.cases, SELECT only), run the reader, and write one line per decision to a plan file
   (jsonl.gz) with its SHA-256. Counts, samples and the fingerprint come from that file.
2. write: read the plan file back, check the SHA-256 and the fingerprint, check that each decision's stored version was
   made from the same text (source_sha256), and insert in ONE transaction.

Nothing in the site imports this module. It never writes to public.*.
"""

from __future__ import annotations

import bisect
import gzip
import hashlib
import json
import logging
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable, Iterator

from sqlalchemy import text
from sqlalchemy.engine import Connection

from backend.ingest_v2.runlib import sha256_text

SCHEMA = "ingest_v2"
TABLES = ("citation_runs", "citation_decisions", "case_citations", "citation_gaps")
SCOPE = ("FC", "FCA", "SCC", "RPD", "RAD")  # RPD and RAD added 12-12 (Daniel: "all of them fix them")
STATUSES = ("sure", "flagged")
ROW_FIELDS = (
    "row_seq", "paragraph_number", "offset_start", "offset_end", "kind", "citation_text", "normalized", "normalized_base",
    "identifiers", "pinpoint", "case_name", "confidence", "rule", "status", "flags", "group_index", "group_size",
)
PLAN_VERSION = 1
LAW_READER_COURTS = ("FC", "FCA", "SCC")  # read by backend/ingest_v2/lawref; other courts keep the citation reader's law rows
log = logging.getLogger(__name__)


# ---- reading one decision ---------------------------------------------------------------------------------------

def read_decision(case_id: int, court: str, citation: str | None, date: str | None, language: str | None, full_text: str) -> dict:
    """The plan record of one decision: the reader's rows (law-family rows only counted), its gaps, its flags.

    The reader is called with the same arguments as scripts/ingest_v2_citations_offline.py gives it (no library titles).
    One bad decision must not stop a run: an exception becomes a record with read_status 'failed'.
    """
    return _read(case_id, court, citation, date, language, full_text)[0]


def law_export_row(r, case_id: int, court: str, date: str | None, reader_version: str) -> dict:
    """One law-family reader row in the statute-reference export format that statute_loader.read_export and
    statute_rows.build_row read (the same keys as the export files of statute runs 1 to 3)."""
    return {
        "decision_id": int(case_id), "court": court, "date": date, "paragraph": r.paragraph_number, "start": r.start, "end": r.end,
        "text": r.text, "result": r.result, "rule": r.result_rule, "law_id": r.law_id, "law_candidates": list(r.law_candidates or ()),
        "instrument_key": r.instrument_key, "normalized": r.normalized, "provision": r.provision, "provision_to": r.provision_to,
        "status": r.status, "flags": list(r.flags), "extraction_rule": r.rule, "group_index": r.group_index, "group_size": r.group_size,
        "law_note": r.law_note, "reader_version": reader_version,
    }


def read_decision_and_laws(case_id: int, court: str, citation: str | None, date: str | None, language: str | None,
                           full_text: str) -> tuple[dict, list[dict]]:
    """read_decision, plus the decision's law references in the statute export format.

    The law references of FC, FCA and SCC decisions come from their own reader (backend/ingest_v2/lawref); if that reader fails on a decision,
    or for another court, they are the citation reader's law-family rows. A failed read gives no law rows."""
    rec, laws = _read(case_id, court, citation, date, language, full_text)
    if rec["read_status"] == "read" and court in LAW_READER_COURTS:
        from backend.ingest_v2.lawref import rows as lawref_rows

        try:
            laws = lawref_rows.export_rows(case_id, court, date, full_text)
        except Exception as exc:  # noqa: BLE001 - the older rows stand in, and their reader_version shows it
            log.warning("law reader failed on decision %s: %r", case_id, exc)
    return rec, laws


def _read(case_id: int, court: str, citation: str | None, date: str | None, language: str | None, full_text: str) -> tuple[dict, list[dict]]:
    """The citation reader's pass: the plan record, and the law-family rows it leaves out."""
    from backend.ingest_v2.citations import CITATIONS_VERSION, read_citations

    rec = {
        "case_id": int(case_id), "court": court, "citation": citation, "source_sha256": sha256_text(full_text),
        "source_length": len(full_text), "reader_version": CITATIONS_VERSION, "read_status": "read", "error": None,
        "decision_flags": [], "statute_family_left_out": 0, "rows": [], "gaps": [],
    }
    year = int(date[:4]) if date and date[:4].isdigit() else None
    try:
        res = read_citations(full_text, court, language, citation, year)
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        rec["read_status"] = "failed"
        rec["error"] = repr(exc)[:500]
        return rec, []
    rec["decision_flags"] = list(res.flags)
    laws: list[dict] = []
    seq = 0
    for r in res.rows:
        if r.kind == "statute":
            rec["statute_family_left_out"] += 1
            laws.append(law_export_row(r, case_id, court, date, CITATIONS_VERSION))
            continue
        rec["rows"].append({
            "row_seq": seq, "paragraph_number": r.paragraph_number, "offset_start": r.start, "offset_end": r.end, "kind": r.kind,
            "citation_text": r.text, "normalized": r.normalized, "normalized_base": r.normalized_base,
            "identifiers": list(r.identifiers), "pinpoint": r.pinpoint, "case_name": r.case_name,
            "confidence": float(r.confidence), "rule": r.rule or None, "status": r.status, "flags": list(r.flags),
            "group_index": r.group_index, "group_size": r.group_size,
        })
        seq += 1
    for seq, (s, e, words, reason) in enumerate(res.gaps):
        rec["gaps"].append({"gap_seq": seq, "offset_start": s, "offset_end": e, "words": words, "reason": reason})
    return rec, laws


def read_batch(items: list[tuple]) -> list[dict]:
    """For a worker process: [(id, court, citation, date, language, full_text)] -> plan records, same order."""
    return [read_decision(*it) for it in items]


# ---- the plan file ----------------------------------------------------------------------------------------------

def record_line(rec: dict) -> str:
    return json.dumps(rec, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class PlanWriter:
    """Writes records (one line each) and keeps the fingerprint (SHA-256 over the lines in order). Gzip with a fixed header
    time so the same records always give the same file."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._raw = open(self.path, "wb")
        self._gz = gzip.GzipFile(filename="", mode="wb", fileobj=self._raw, mtime=0)
        self._h = hashlib.sha256()
        self.decisions = 0

    def add(self, rec: dict) -> None:
        line = (record_line(rec) + "\n").encode("utf-8")
        self._h.update(line)
        self._gz.write(line)
        self.decisions += 1

    def close(self) -> str:
        self._gz.close()
        self._raw.close()
        return self._h.hexdigest()


def read_plan(path: str | Path) -> Iterator[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def plan_fingerprint(path: str | Path) -> str:
    """The same fingerprint PlanWriter.close() returned, recomputed from the file."""
    h = hashlib.sha256()
    with gzip.open(path, "rb") as f:
        for line in f:
            if line.strip():
                h.update(line)
    return h.hexdigest()


class Tally:
    """Counts, samples and checks over the records, in one pass (the plan never has to fit in memory)."""

    def __init__(self, seed: str = "citation-baseline-2026-12-05", sample: int = 20):
        self.seed, self.n_sample = seed, sample
        self.decisions = 0
        self.by_court: Counter = Counter()
        self.rows = 0
        self.by_kind: Counter = Counter()
        self.by_status: Counter = Counter()
        self.by_court_status: Counter = Counter()
        self.by_flag: Counter = Counter()
        self.decision_flags: Counter = Counter()
        self.gaps = 0
        self.gap_reasons: Counter = Counter()
        self.statute_left_out = 0
        self.failed: list[tuple[int, str]] = []
        self.no_rows = 0
        self.ids: list[int] = []
        self._largest: list[tuple[int, int]] = []     # (rows, case_id)
        self._random: list[tuple[str, tuple]] = []    # (md5 key, (case_id, row_seq))
        self._rows_by_key: dict[tuple[int, int], dict] = {}
        self.first: tuple | None = None
        self.last: tuple | None = None
        self.min_row: dict | None = None
        self.max_row: dict | None = None
        self.longest_text = 0

    def add(self, rec: dict) -> None:
        cid = rec["case_id"]
        self.decisions += 1
        self.ids.append(cid)
        self.by_court[rec["court"]] += 1
        if rec["read_status"] == "failed":
            self.failed.append((cid, rec["error"] or ""))
        for f in rec["decision_flags"]:
            self.decision_flags[f] += 1
        self.statute_left_out += rec["statute_family_left_out"]
        n = len(rec["rows"])
        if not n and rec["read_status"] == "read":
            self.no_rows += 1
        self.rows += n
        self._largest.append((n, cid))
        if len(self._largest) > 400:
            self._largest = sorted(self._largest, key=lambda t: (-t[0], t[1]))[: self.n_sample]
        for r in rec["rows"]:
            self.by_kind[r["kind"]] += 1
            self.by_status[r["status"]] += 1
            self.by_court_status[(rec["court"], r["status"])] += 1
            for f in r["flags"]:
                self.by_flag[f] += 1
            self.longest_text = max(self.longest_text, len(r["citation_text"]))
            key = hashlib.md5(f"{cid}:{r['row_seq']}:{self.seed}".encode()).hexdigest()
            self._random.append((key, (cid, r["row_seq"], rec["court"], rec["citation"], r)))
            if len(self._random) > 2000:
                self._random = sorted(self._random, key=lambda t: t[0])[: self.n_sample]
            tup = (cid, r["row_seq"], rec["court"], rec["citation"], r)
            if self.first is None:
                self.first = tup
            self.last = tup
            if self.min_row is None or (r["confidence"], cid, r["row_seq"]) < (self.min_row["r"]["confidence"], self.min_row["id"], self.min_row["seq"]):
                self.min_row = {"id": cid, "seq": r["row_seq"], "court": rec["court"], "citation": rec["citation"], "r": r}
            if self.max_row is None or (r["confidence"], -cid, -r["row_seq"]) > (self.max_row["r"]["confidence"], -self.max_row["id"], -self.max_row["seq"]):
                self.max_row = {"id": cid, "seq": r["row_seq"], "court": rec["court"], "citation": rec["citation"], "r": r}
        self.gaps += len(rec["gaps"])
        for g in rec["gaps"]:
            self.gap_reasons[g["reason"]] += 1

    def largest(self) -> list[tuple[int, int]]:
        return sorted(self._largest, key=lambda t: (-t[0], t[1]))[: self.n_sample]

    def random_rows(self) -> list[tuple]:
        return [t[1] for t in sorted(self._random, key=lambda t: t[0])[: self.n_sample]]

    def counts(self) -> dict:
        return {
            "decisions": self.decisions, "citations": self.rows, "by_kind": dict(sorted(self.by_kind.items())),
            "by_status": dict(sorted(self.by_status.items())), "gaps": self.gaps,
            "statute_family_left_out": self.statute_left_out, "failed_decisions": len(self.failed),
            "decisions_with_no_citations": self.no_rows, "by_court": dict(sorted(self.by_court.items())),
        }


def brief(row: dict, extra: str = "") -> str:
    r = row
    return (f"seq {r['row_seq']} | {r['kind']} | {r['status']} | conf {r['confidence']} | {r['offset_start']}-{r['offset_end']} | "
            f"{r['citation_text'][:90]!r} | norm {r['normalized']!r} | ids {r['identifiers']} | flags {r['flags']}{extra}")


def report_lines(tally: Tally, plan_path: str, plan_sha: str, fingerprint: str, reader_version: str, reader_sha: str) -> list[str]:
    c = tally.counts()
    out = [
        f"citation reader {reader_version} (citations.py sha256 {reader_sha})",
        f"plan file {Path(plan_path).name} sha256 {plan_sha}",
        f"plan fingerprint (sha256 over the decision lines) {fingerprint}",
        f"decisions read: {c['decisions']} by court {c['by_court']}",
        f"PREDICTED citations to write (case_citations): {c['citations']}",
        f"  by kind: {c['by_kind']}",
        f"  by status: {c['by_status']}",
        "  by court and status: " + ", ".join(f"{k[0]}/{k[1]} {v}" for k, v in sorted(tally.by_court_status.items())),
        f"gaps to write (citation_gaps): {c['gaps']}  by reason: {dict(sorted(tally.gap_reasons.items()))}",
        f"decisions with no citation rows: {c['decisions_with_no_citations']}; decisions the reader failed on: {c['failed_decisions']}",
        f"law-family rows left to ingest_v2.statute_refs (not written here): {c['statute_family_left_out']}",
        f"longest citation text: {tally.longest_text} characters",
        f"decision flags: {dict(sorted(tally.decision_flags.items()))}",
        f"row flags: {dict(sorted(tally.by_flag.items()))}",
    ]
    if tally.failed:
        out.append("FAILED decisions (first 20): " + "; ".join(f"{i}: {e[:120]}" for i, e in tally.failed[:20]))
    out.append("\n20 largest decisions (most citation rows):")
    out += [f"  id {i}: {n} rows" for n, i in tally.largest()]
    out.append("\n20 random rows (fixed order by md5 of decision id, row, seed):")
    for cid, seq, court, cit, r in tally.random_rows():
        out.append(f"  id {cid} | {court} | {cit} | " + brief(r))
    out.append("\nfirst and last row written:")
    for t in (tally.first, tally.last):
        if t:
            out.append(f"  id {t[0]} | {t[2]} | {t[3]} | " + brief(t[4]))
    out.append("\nlowest and highest confidence rows:")
    for t in (tally.min_row, tally.max_row):
        if t:
            out.append(f"  id {t['id']} | {t['court']} | {t['citation']} | " + brief(t["r"]))
    if tally.ids:
        out.append(f"\nlowest and highest decision id: {min(tally.ids)}, {max(tally.ids)}")
    return out


# ---- tables and the database side -------------------------------------------------------------------------------

def tables_exist(conn: Connection) -> list[str]:
    return [r[0] for r in conn.execute(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema = :s AND table_name = ANY(:t) ORDER BY 1"),
        {"s": SCHEMA, "t": list(TABLES)})]


def tables_ready(conn: Connection) -> list[str]:
    """What is missing for a write: the four new tables and the decision tables they point at."""
    have = {r[0] for r in conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'ingest_v2'"))}
    return sorted((set(TABLES) | {"case_current", "case_versions", "paragraphs", "runs"}) - have)


def current_versions(conn: Connection, case_ids: list[int]) -> dict[int, tuple[int, str, str, int, int]]:
    """case id -> (version id in use, court, source_sha256, source_length, decision run)."""
    out: dict[int, tuple] = {}
    for i in range(0, len(case_ids), 5000):
        for cid, vid, court, sha, ln, run in conn.execute(
            text(f"SELECT cc.case_id, cc.version_id, cv.court, cv.source_sha256, cv.source_length, cv.run_id FROM {SCHEMA}.case_current cc "
                 f"JOIN {SCHEMA}.case_versions cv ON cv.version_id = cc.version_id WHERE cc.case_id = ANY(:ids)"),
            {"ids": case_ids[i:i + 5000]}):
            out[cid] = (vid, court, sha, ln, run)
    return out


def paragraph_spans(conn: Connection, version_ids: list[int]) -> dict[int, tuple[list[int], list[tuple[int, int]]]]:
    """version id -> (starts, [(paragraph_index, end)]) ordered by start offset."""
    out: dict[int, tuple[list[int], list]] = {}
    for v, idx, a, b in conn.execute(
        text(f"SELECT version_id, paragraph_index, start_offset, end_offset FROM {SCHEMA}.paragraphs WHERE version_id = ANY(:v) ORDER BY version_id, start_offset"),
        {"v": version_ids}):
        starts, items = out.setdefault(v, ([], []))
        starts.append(a)
        items.append((idx, b))
    return out


def paragraph_of(spans, start: int, end: int) -> int | None:
    """The stored paragraph that holds [start, end], or None when the words sit outside every paragraph (or cross two)."""
    if not spans:
        return None
    starts, items = spans
    k = bisect.bisect_right(starts, start) - 1
    if k < 0:
        return None
    idx, pend = items[k]
    return idx if end <= pend else None


class Resolved:
    """What the database says about the plan, read only: which decisions can be written, and what looks wrong."""

    def __init__(self):
        self.version: dict[int, int] = {}          # case id -> version id to point at
        self.paragraph: dict[tuple[int, int], int | None] = {}   # (case id, row_seq) -> stored paragraph index
        self.gap_ok: set[int] = set()
        self.no_version: list[int] = []
        self.no_version_rows = 0
        self.no_version_gaps = 0
        self.court_mismatch: list[int] = []
        self.source_mismatch: list[int] = []
        self.case_runs: set[int] = set()
        self.in_paragraph = 0
        self.kinds: Counter = Counter()      # kinds and statuses of the rows that will be written
        self.statuses: Counter = Counter()
        self.outside = 0
        self.written_decisions = 0
        self.written_rows = 0
        self.written_gaps = 0
        self.lines: list[str] = []


class DatabaseLookup:
    """Where resolve() finds each decision's version in use and its paragraphs: the database (the default). The intake
    command (backend/ingest_v2/intake.py) passes a lookup that also knows the versions a dry run would write."""

    def current_versions(self, conn: Connection, case_ids: list[int]) -> dict[int, tuple[int, str, str, int, int]]:
        return current_versions(conn, case_ids)

    def paragraph_spans(self, conn: Connection, version_ids: list[int]) -> dict[int, tuple[list[int], list[tuple[int, int]]]]:
        return paragraph_spans(conn, version_ids)


def resolve(conn: Connection, records: Iterable[dict], batch: int = 400, lookup: DatabaseLookup | None = None) -> Resolved:
    """Read-only. Decides, for each planned decision, the stored version it points at and the stored paragraph of each row."""
    lookup = lookup or DatabaseLookup()
    res = Resolved()
    recs = list(records) if not isinstance(records, list) else records
    by_id = {r["case_id"]: r for r in recs}
    ids = sorted(by_id)
    cur = lookup.current_versions(conn, ids)
    for i in range(0, len(ids), batch):
        chunk = ids[i:i + batch]
        spans = lookup.paragraph_spans(conn, [cur[c][0] for c in chunk if c in cur])
        for c in chunk:
            rec = by_id[c]
            if c not in cur:
                res.no_version.append(c)
                res.no_version_rows += len(rec["rows"])
                res.no_version_gaps += len(rec["gaps"])
                continue
            vid, court, sha, ln, run = cur[c]
            if court != rec["court"]:
                res.court_mismatch.append(c)
            if sha != rec["source_sha256"] or ln != rec["source_length"]:
                res.source_mismatch.append(c)
                continue
            res.case_runs.add(run)
            res.version[c] = vid
            res.written_decisions += 1
            res.written_rows += len(rec["rows"])
            res.written_gaps += len(rec["gaps"])
            for r in rec["rows"]:
                p = paragraph_of(spans.get(vid), r["offset_start"], r["offset_end"])
                res.paragraph[(c, r["row_seq"])] = p
                res.kinds[r["kind"]] += 1
                res.statuses[r["status"]] += 1
                if p is None:
                    res.outside += 1
                else:
                    res.in_paragraph += 1
    res.lines = [
        f"  decisions in the plan {len(ids)}; with a current stored version made from the same text {res.written_decisions}; "
        f"WITHOUT any version {len(res.no_version)} ({res.no_version_rows} rows, {res.no_version_gaps} gaps, not written by this run); "
        f"version made from DIFFERENT text {len(res.source_mismatch)}",
        f"  decision versions come from decision runs {sorted(res.case_runs)}; court differs from the plan on {len(res.court_mismatch)} decisions",
        f"  rows to write {res.written_rows}: inside a stored paragraph {res.in_paragraph}, outside every stored paragraph (paragraph index left empty) {res.outside}; gaps to write {res.written_gaps}",
    ]
    return res


def resolve_problems(res: Resolved) -> list[str]:
    out = []
    if res.court_mismatch:
        out.append(f"{len(res.court_mismatch)} decisions whose stored version has another court (first: {res.court_mismatch[:5]})")
    if res.source_mismatch:
        out.append(f"{len(res.source_mismatch)} decisions whose stored version was made from different text (first: {res.source_mismatch[:5]}); re-plan")
    return out


# ---- the write --------------------------------------------------------------------------------------------------

_ROW_INSERT = text(
    f"INSERT INTO {SCHEMA}.case_citations (run_id, source_case_id, case_version_id, row_seq, paragraph_index, paragraph_number, offset_start, offset_end, "
    "kind, citation_text, normalized, normalized_base, identifiers, pinpoint, case_name, confidence, rule, status, flags, group_index, group_size) "
    "VALUES (:run_id, :source_case_id, :case_version_id, :row_seq, :paragraph_index, :paragraph_number, :offset_start, :offset_end, "
    ":kind, :citation_text, :normalized, :normalized_base, :identifiers, :pinpoint, :case_name, :confidence, :rule, :status, CAST(:flags AS jsonb), :group_index, :group_size)"
)
_GAP_INSERT = text(
    f"INSERT INTO {SCHEMA}.citation_gaps (run_id, source_case_id, case_version_id, gap_seq, offset_start, offset_end, words, reason) "
    "VALUES (:run_id, :source_case_id, :case_version_id, :gap_seq, :offset_start, :offset_end, :words, :reason)"
)
_DEC_INSERT = text(
    f"INSERT INTO {SCHEMA}.citation_decisions (run_id, source_case_id, case_version_id, court, citation, source_sha256, source_length, reader_version, "
    "read_status, error, decision_flags, citations_found, statute_family_left_out, gaps_found) "
    "VALUES (:run_id, :source_case_id, :case_version_id, :court, :citation, :source_sha256, :source_length, :reader_version, "
    ":read_status, :error, CAST(:decision_flags AS jsonb), :citations_found, :statute_family_left_out, :gaps_found)"
)


def insert_run_and_rows(conn: Connection, records: Iterable[dict], res: Resolved, tally: Tally, *, code_commit: str, source: str, scope: str,
                        note: str | None, reader_version: str, reader_sha: str, chunker_version: str, decisions_planned: int,
                        citations_planned: int, chunk: int = 5000) -> dict:
    """INSERT only, in the caller's transaction: the run row (already 'finished', with the predicted counts) and every row.
    Nothing is updated. If the caller does not commit, nothing exists."""
    counts = {**tally.counts(), "written_citations": res.written_rows, "written_gaps": res.written_gaps,
              "not_written_no_version_decisions": len(res.no_version)}
    run_id = conn.execute(
        text(
            f"INSERT INTO {SCHEMA}.citation_runs (finished_at, state, code_commit, reader_version, reader_sha256, chunker_version, case_run_id, source, scope, note, "
            "decisions_planned, citations_planned, counts, rows_written) "
            "VALUES (now(), 'finished', :code_commit, :rv, :rsha, :chunker, :case_run, :source, :scope, :note, :dplanned, :cplanned, CAST(:counts AS jsonb), CAST(:rows AS jsonb)) "
            "RETURNING run_id"),
        {"code_commit": code_commit, "rv": reader_version, "rsha": reader_sha, "chunker": chunker_version,
         "case_run": max(res.case_runs) if res.case_runs else None, "source": source, "scope": scope, "note": note,
         "dplanned": decisions_planned, "cplanned": citations_planned, "counts": json.dumps(counts, sort_keys=True),
         "rows": json.dumps({"citation_decisions": res.written_decisions, "case_citations": res.written_rows, "citation_gaps": res.written_gaps})},
    ).scalar_one()
    dec_b: list[dict] = []
    row_b: list[dict] = []
    gap_b: list[dict] = []

    def flush(force: bool = False) -> None:
        for stmt, b in ((_DEC_INSERT, dec_b), (_ROW_INSERT, row_b), (_GAP_INSERT, gap_b)):
            if b and (force or len(b) >= chunk):
                conn.execute(stmt, b)
                b.clear()

    # decisions first, so rows never point at a decision that is not there; the order inside a batch does not matter to the constraints
    for rec in records:
        c = rec["case_id"]
        vid = res.version.get(c)
        if vid is None:
            continue
        dec_b.append({"run_id": run_id, "source_case_id": c, "case_version_id": vid, "court": rec["court"], "citation": rec["citation"],
                      "source_sha256": rec["source_sha256"], "source_length": rec["source_length"], "reader_version": rec["reader_version"],
                      "read_status": rec["read_status"], "error": rec["error"], "decision_flags": json.dumps(rec["decision_flags"]),
                      "citations_found": len(rec["rows"]), "statute_family_left_out": rec["statute_family_left_out"], "gaps_found": len(rec["gaps"])})
        for r in rec["rows"]:
            d = {k: r[k] for k in ROW_FIELDS}
            d["flags"] = json.dumps(r["flags"])
            d.update(run_id=run_id, source_case_id=c, case_version_id=vid, paragraph_index=res.paragraph[(c, r["row_seq"])])
            row_b.append(d)
        for g in rec["gaps"]:
            gap_b.append({**g, "run_id": run_id, "source_case_id": c, "case_version_id": vid})
        flush()
    flush(force=True)
    return {"run_id": run_id}


def run_counts(conn: Connection, run_id: int) -> dict[str, int]:
    return {
        "citation_decisions": conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.citation_decisions WHERE run_id = :r"), {"r": run_id}).scalar_one(),
        "case_citations": conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.case_citations WHERE run_id = :r"), {"r": run_id}).scalar_one(),
        "citation_gaps": conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.citation_gaps WHERE run_id = :r"), {"r": run_id}).scalar_one(),
    }


def run_status_kind_counts(conn: Connection, run_id: int) -> tuple[dict, dict]:
    kinds = {k: n for k, n in conn.execute(text(f"SELECT kind, count(*) FROM {SCHEMA}.case_citations WHERE run_id = :r GROUP BY 1"), {"r": run_id})}
    stat = {k: n for k, n in conn.execute(text(f"SELECT status, count(*) FROM {SCHEMA}.case_citations WHERE run_id = :r GROUP BY 1"), {"r": run_id})}
    return dict(sorted(kinds.items())), dict(sorted(stat.items()))


# ---- undo -------------------------------------------------------------------------------------------------------

def undo_plan(conn: Connection, run_id: int) -> dict:
    """Read only. {'stop': reason or None, 'rows': {table: n}, 'text': report}."""
    row = conn.execute(text(f"SELECT state, rows_written FROM {SCHEMA}.citation_runs WHERE run_id = :r"), {"r": run_id}).one_or_none()
    if row is None:
        return {"stop": f"run {run_id} does not exist", "rows": {}, "text": ""}
    state, written = row
    rows = run_counts(conn, run_id)
    newer = [r[0] for r in conn.execute(text(f"SELECT run_id FROM {SCHEMA}.citation_runs WHERE run_id > :r AND state <> 'undone' ORDER BY 1"), {"r": run_id})]
    fks = sorted(f"{a} -> {b}" for a, b in conn.execute(text(
        "SELECT c.conrelid::regclass::text, c.confrelid::regclass::text FROM pg_constraint c WHERE c.contype = 'f' AND c.confrelid IN "
        "('ingest_v2.citation_runs'::regclass, 'ingest_v2.citation_decisions'::regclass, 'ingest_v2.case_citations'::regclass, 'ingest_v2.citation_gaps'::regclass)")))
    allowed = {f"ingest_v2.{t} -> ingest_v2.citation_runs" for t in ("citation_decisions", "case_citations", "citation_gaps")}
    stop = None
    if state == "undone":
        stop = "that run is already undone"
    elif newer:
        stop = f"newer runs that are not undone exist ({newer}); only the newest can be undone"
    elif set(fks) - allowed:
        stop = f"unexpected foreign keys point at the citation tables: {fks}"
    elif rows != (written or {}):
        stop = f"the run says it wrote {written} but the tables hold {rows}"
    txt = (f"run {run_id}: state {state}; rows written {written}; rows now {rows}\n"
           f"foreign keys pointing at the citation tables: {fks or 'none'}; newer runs not undone: {newer or 'none'}")
    return {"stop": stop, "rows": rows, "text": txt}


def undo_run(conn: Connection, run_id: int, expect: dict[str, int]) -> dict:
    """In the caller's transaction: delete the run's rows (counts must equal expect) and mark the run undone."""
    deleted = {}
    for t in ("citation_gaps", "case_citations", "citation_decisions"):
        deleted[t] = conn.execute(text(f"DELETE FROM {SCHEMA}.{t} WHERE run_id = :r"), {"r": run_id}).rowcount
    if deleted != expect:
        raise SystemExit(f"STOP: deleted {deleted}, expected {expect}. Rolled back, nothing kept.")
    conn.execute(text(f"UPDATE {SCHEMA}.citation_runs SET state = 'undone' WHERE run_id = :r"), {"r": run_id})
    left = run_counts(conn, run_id)
    if any(left.values()):
        raise SystemExit("STOP: rows of the run are left. Rolled back, nothing kept.")
    return {"deleted": deleted, "left": left}
