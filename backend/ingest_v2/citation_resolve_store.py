"""Plan, write and undo a run of citation resolutions in ingest_v2 (insert-only; the only deletes are the undo of a run's own rows).

Daniel, 2026-12-05: "do a resolution pass with the new methods and improvements to give the baseline". Input: the stored
citations of one extraction run (ingest_v2.case_citations, read only) and the library's own citation fields (public.cases,
read only). Output: ingest_v2.case_citation_resolutions, a NEW table beside case_citations (which is not altered).

Two steps, as for the extraction run: plan (read-only, writes a plan file with SHA-256 and fingerprint, prints predicted
counts and samples) and write (reads the plan back, checks hashes and that the extraction run and library are unchanged,
inserts in ONE transaction, counts, rolls back on any difference). Nothing here changes what the reader or the site does.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from typing import Iterable, Iterator

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from backend.ingest_v2 import citation_resolve as cr
from backend.ingest_v2.case_reader import links
from backend.ingest_v2.case_reader.resolve import from_case_reader, resolve_rows
from backend.ingest_v2.citation_store import PlanWriter, file_sha256, plan_fingerprint, read_plan  # noqa: F401 (re-exported)

SCHEMA = "ingest_v2"
TABLES = ("citation_resolve_runs", "case_citation_resolutions")
RESOLVE_KINDS = ("case", "case_short", "case_name", "neutral")

LIB_SQL = text("SELECT id, court, citation, secondary_citation, title, date, docket_number FROM cases WHERE court IN ('FC','FCA','SCC') ORDER BY id")
ROWS_SQL = text(
    "SELECT cc.cite_id, cc.source_case_id, cc.row_seq, cc.kind, cc.citation_text, cc.normalized, cc.identifiers, cc.case_name, cc.pinpoint, cc.group_index, cc.offset_start, "
    "cc.offset_end, cc.confidence, cc.flags, "
    # 0.10.0: a window of the paragraph around a short form (250 characters each side) and where the short form sits in it
    "CASE WHEN cc.kind = 'case_short' THEN substr(p.text, greatest(1, cc.offset_start - p.start_offset + 1 - 250), 500) END AS context, "
    "CASE WHEN cc.kind = 'case_short' THEN cc.offset_start - p.start_offset - (greatest(1, cc.offset_start - p.start_offset + 1 - 250) - 1) END AS context_pos "
    f"FROM {SCHEMA}.case_citations cc "
    f"LEFT JOIN {SCHEMA}.case_current cu ON cu.case_id = cc.source_case_id AND cc.kind = 'case_short' "
    f"LEFT JOIN {SCHEMA}.paragraphs p ON p.version_id = cu.version_id AND p.paragraph_index = cc.paragraph_index "
    "WHERE cc.run_id = :r AND cc.source_case_id = ANY(:ids) ORDER BY cc.source_case_id, cc.row_seq")


# 0.11.0: the highest printed paragraph number of each stored decision (current version, numbered decisions only) for the chain rules
PARA_MAX_SQL = text(f"SELECT cu.case_id, max(p.number) FROM {SCHEMA}.case_current cu JOIN {SCHEMA}.paragraphs p ON p.version_id = cu.version_id "
                    "WHERE p.number IS NOT NULL GROUP BY cu.case_id")


# The first page and the style of cause at the end of each decision: the names of all its parties (the title gives one of them).
CAPTION_SQL = text("SELECT id, left(full_text, 5000) AS head, right(full_text, 2500) AS tail FROM cases WHERE court IN ('FC','FCA','SCC') ORDER BY id")


def load_case_library(conn: Connection) -> links.Library:
    """The library for rows of the case reader (1.0.0)."""
    parties = {r.id: links.caption_words(r.head or "", links.style_of_cause(r.tail or "")) for r in conn.execute(CAPTION_SQL)}
    rows = [dict(id=r.id, court=r.court, citation=r.citation, secondary_citation=r.secondary_citation, title=r.title, date=r.date,
                 docket_number=r.docket_number, parties=parties.get(r.id)) for r in conn.execute(LIB_SQL)]
    para_max = {r[0]: r[1] for r in conn.execute(PARA_MAX_SQL)}
    conn.rollback()
    return links.load_library(rows, para_max)


def load_library(conn: Connection) -> dict:
    rows = [dict(id=r.id, court=r.court, citation=r.citation, secondary_citation=r.secondary_citation, title=r.title, date=r.date, docket_number=r.docket_number)
            for r in conn.execute(LIB_SQL)]
    para_max = {r[0]: r[1] for r in conn.execute(PARA_MAX_SQL)}
    conn.rollback()
    lib = cr.build_library(rows, para_max)
    lib["cases"] = load_case_library(conn)
    return lib


def extraction_run(conn: Connection, run_id: int) -> dict:
    r = conn.execute(text(f"SELECT state, rows_written, reader_version FROM {SCHEMA}.citation_runs WHERE run_id = :r"), {"r": run_id}).one_or_none()
    conn.rollback()
    if r is None:
        raise SystemExit(f"extraction run {run_id} does not exist")
    return {"state": r[0], "rows_written": r[1], "reader_version": r[2]}


def decision_ids(conn: Connection, run_id: int) -> list[int]:
    ids = [r[0] for r in conn.execute(text(f"SELECT source_case_id FROM {SCHEMA}.citation_decisions WHERE run_id = :r AND citations_found > 0 ORDER BY 1"), {"r": run_id})]
    conn.rollback()
    return ids


def plan_decisions(conn: Connection, run_id: int, ids: list[int], lib: dict, batch: int = 300) -> Iterator[dict]:
    """One plan record per decision: its resolution parts. SELECT only."""
    for i in range(0, len(ids), batch):
        chunk = ids[i:i + batch]
        by_case: dict[int, list] = defaultdict(list)
        for r in conn.execute(ROWS_SQL, {"r": run_id, "ids": chunk}):
            by_case[r.source_case_id].append(r)
        conn.rollback()
        for cid in chunk:
            yield plan_one(cid, by_case.get(cid, []), lib)


EVIDENCE_RULES = ("declared_alias", "parallel_form", "keys_by_name", "scr_year_slip", "number_slip")


def plan_one(case_id: int, db_rows: Iterable, lib: dict) -> dict:
    rows, cite_of, other = [], {}, 0
    for r in db_rows:
        cite_of[r.row_seq] = r.cite_id
        if r.kind in RESOLVE_KINDS:
            rows.append({"row_seq": r.row_seq, "kind": r.kind, "citation_text": r.citation_text, "normalized": r.normalized,
                         "identifiers": list(r.identifiers or []), "case_name": r.case_name, "pinpoint": getattr(r, "pinpoint", None),
                         "group_index": getattr(r, "group_index", None), "offset_start": r.offset_start,
                         "offset_end": r.offset_end, "confidence": r.confidence, "flags": list(r.flags or []),
                         "context": getattr(r, "context", None), "context_pos": getattr(r, "context_pos", None)})
        else:
            other += 1
    if from_case_reader(rows):      # 1.0.0; rows of the reader before it (citation runs 1 to 3) still go through resolve_decision
        parts = resolve_rows(rows, case_id, lib["cases"], (lib["info"].get(case_id) or {}).get("date"))
    else:
        parts = cr.resolve_decision(rows, case_id, lib, (lib['info'].get(case_id) or {}).get('date'), (lib['info'].get(case_id) or {}).get('title'))
    out = []
    for p in parts:
        out.append({
            "cite_id": cite_of[p["row_seq"]], "part_seq": p["part_seq"], "target_case_id": p["target_case_id"], "rung": p["rung"],
            "reason": p["reason"], "matched_key": p["matched_key"], "name_check": p["name_check"],
            "candidate_case_id": p["candidate_case_id"],
            "anchor_cite_id": cite_of.get(p["anchor_row_seq"]) if p["anchor_row_seq"] is not None else None,
            "merged_row": bool(p["merged_row"]), "competing": p.get("competing", 0),
            "kind": next(r["kind"] for r in rows if r["row_seq"] == p["row_seq"]),
        })
        if p.get("vavilov_date_refused"):        # 0.10.0: counted in the dry run, never inserted
            out[-1]["vavilov_date_refused"] = True
        # 0.10.0 Vavilov and 0.11.0 chain rules: keep the sentence for the dry-run read (plan file only, never inserted)
        if p["name_check"] in ("vavilov_scc", "chain_pin", "chain_follow") or _evidence_rule(p):
            row = next(r for r in rows if r["row_seq"] == p["row_seq"])
            out[-1]["shown"] = row["citation_text"]
            out[-1]["sentence"] = cr._sentence_around(row.get("context"), row.get("context_pos"))
            out[-1]["was_reason"] = p.get("was_reason")
            out[-1]["no_window"] = not row.get("context")
    return {"case_id": case_id, "parts": out, "rows_not_resolved_kind": other}


def _evidence_rule(p: dict) -> str | None:
    """The 0.12.0 rule behind a part, for the dry-run read: the links it adds, and the party names it no longer links."""
    if p["name_check"] in EVIDENCE_RULES and p["target_case_id"]:
        return p["name_check"]
    return "party_word" if p["reason"] == "party_word" and p["candidate_case_id"] else None


class Tally:
    def __init__(self):
        self.decisions = 0
        self.parts = 0
        self.merged_parts = 0
        self.by_rung: Counter = Counter()
        self.by_reason: Counter = Counter()
        self.by_kind_outcome: Counter = Counter()
        self.name_check: Counter = Counter()
        self.skipped_kinds = 0
        self.targets = Counter()
        self.samples: list[tuple[str, dict]] = []
        self.flips: dict[int, list[tuple[str, dict]]] = defaultdict(list)
        self.flip_counts: Counter = Counter()
        self.flip_was: Counter = Counter()
        self.flip_no_window = 0
        self.vavilov_date_refused = 0
        self.chain: list[tuple[str, dict]] = []      # 0.11.0 chain-rule links, for the dry-run read
        self.evidence: dict[str, list[tuple[str, dict]]] = defaultdict(list)      # 0.12.0, one list for each rule
        self.evidence_counts: Counter = Counter()

    def add(self, rec: dict) -> None:
        self.decisions += 1
        self.skipped_kinds += rec["rows_not_resolved_kind"]
        for p in rec["parts"]:
            self.parts += 1
            self.merged_parts += p["merged_row"]
            outcome = p["rung"] or p["reason"]
            (self.by_rung if p["rung"] else self.by_reason)[outcome] += 1
            self.by_kind_outcome[(p["kind"], outcome)] += 1
            if p["name_check"]:
                self.name_check[p["name_check"]] += 1
            if p["target_case_id"]:
                self.targets[p["target_case_id"]] += 1
            key = hashlib.md5(f"{p['cite_id']}:{p['part_seq']}:resolve-2026-12-05".encode()).hexdigest()
            self.vavilov_date_refused += bool(p.get("vavilov_date_refused"))
            if p.get("name_check") == "vavilov_scc":
                self.flip_counts[p["target_case_id"]] += 1
                self.flip_was[p.get("was_reason")] += 1
                self.flip_no_window += bool(p.get("no_window"))
                lst = self.flips[p["target_case_id"]]
                lst.append((key, {**p, "case_id": rec["case_id"]}))
                if len(lst) > 200:
                    self.flips[p["target_case_id"]] = sorted(lst, key=lambda t: t[0])[:20]
            if p.get("name_check") in ("chain_pin", "chain_follow"):
                self.chain.append((key, {**p, "case_id": rec["case_id"]}))
                if len(self.chain) > 5000:
                    self.chain = sorted(self.chain, key=lambda t: t[0])[:500]
            rule = _evidence_rule(p)
            if rule:
                self.evidence_counts[rule] += 1
                self.evidence[rule].append((key, {**p, "case_id": rec["case_id"]}))
                if len(self.evidence[rule]) > 2000:
                    self.evidence[rule] = sorted(self.evidence[rule], key=lambda t: t[0])[:50]
            self.samples.append((key, {**p, "case_id": rec["case_id"]}))
            if len(self.samples) > 2000:
                self.samples = sorted(self.samples, key=lambda t: t[0])[:20]

    @property
    def resolved(self) -> int:
        return sum(self.by_rung.values())

    def counts(self) -> dict:
        return {"decisions": self.decisions, "parts": self.parts, "resolved": self.resolved, "unresolved": self.parts - self.resolved,
                "merged_row_parts": self.merged_parts, "by_rung": dict(sorted(self.by_rung.items())), "by_reason": dict(sorted(self.by_reason.items())),
                "name_check": dict(sorted(self.name_check.items())), "distinct_targets": len(self.targets),
                "by_kind_outcome": {f"{k[0]}/{k[1]}": v for k, v in sorted(self.by_kind_outcome.items())}}

    def random_parts(self, n: int = 20) -> list[dict]:
        return [t[1] for t in sorted(self.samples, key=lambda t: t[0])[:n]]

    def vavilov_links(self, per_target: int = 6, total: int = 100) -> list[dict]:
        """Rows the 0.10.0 Vavilov rule links, a fixed spread (md5 order) over the citing decisions."""
        picked, rounds = [], [sorted(v, key=lambda t: t[0]) for _, v in sorted(self.flips.items())]
        for i in range(per_target):
            for lst in rounds:
                if i < len(lst) and len(picked) < total:
                    picked.append(lst[i][1])
        return picked

    def chain_links(self, total: int = 100) -> list[dict]:
        """Rows the 0.11.0 chain rules link: a fixed spread (md5 order) of up to 100."""
        return [t[1] for t in sorted(self.chain, key=lambda t: t[0])[:total]]

    def evidence_links(self, rule: str, total: int = 20) -> list[dict]:
        """Rows one 0.12.0 rule decides: a fixed spread (md5 order)."""
        return [t[1] for t in sorted(self.evidence[rule], key=lambda t: t[0])[:total]]

    def vavilov_counts(self) -> dict:
        return dict(sorted(self.flip_counts.items()))

    def most_cited(self, n: int = 20) -> list[tuple[int, int]]:
        return sorted(self.targets.items(), key=lambda t: (-t[1], t[0]))[:n]


_INSERT = text(
    f"INSERT INTO {SCHEMA}.case_citation_resolutions (resolve_run_id, cite_id, part_seq, source_case_id, resolution, target_case_id, rung, reason, "
    "matched_key, name_check, candidate_case_id, anchor_cite_id, merged_row, competing) VALUES (:run, :cite_id, :part_seq, :case_id, :resolution, "
    ":target_case_id, :rung, :reason, :matched_key, :name_check, :candidate_case_id, :anchor_cite_id, :merged_row, :competing)")


def tables_exist(conn: Connection) -> list[str]:
    r = [x[0] for x in conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = :s AND table_name = ANY(:t) ORDER BY 1"),
                                    {"s": SCHEMA, "t": list(TABLES)})]
    conn.rollback()
    return r


def check_cites_exist(conn: Connection, run_id: int, cite_ids: list[int]) -> int:
    """How many of the planned cite ids are NOT in case_citations for that extraction run (must be 0)."""
    missing = 0
    for i in range(0, len(cite_ids), 50000):
        found = conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.case_citations WHERE run_id = :r AND cite_id = ANY(:c)"), {"r": run_id, "c": cite_ids[i:i + 50000]}).scalar_one()
        missing += len(cite_ids[i:i + 50000]) - found
    conn.rollback()
    return missing


def insert_run(conn: Connection, records: Iterable[dict], tally: Tally, *, citation_run_id: int, code_commit: str, source: str, scope: str,
               note: str | None, library_decisions: int, citations_planned: int, resolver_sha: str, chunk: int = 5000) -> int:
    counts = tally.counts()
    run = conn.execute(text(
        f"INSERT INTO {SCHEMA}.citation_resolve_runs (finished_at, state, code_commit, resolver_version, resolver_sha256, citation_run_id, source, scope, note, "
        "library_decisions, citations_planned, parts_planned, counts, rows_written) VALUES (now(), 'finished', :cc, :rv, :rsha, :crun, :src, :scope, :note, "
        ":lib, :cp, :pp, CAST(:counts AS jsonb), CAST(:rows AS jsonb)) RETURNING resolve_run_id"),
        {"cc": code_commit, "rv": cr.RESOLVER_VERSION, "rsha": resolver_sha, "crun": citation_run_id, "src": source, "scope": scope, "note": note,
         "lib": library_decisions, "cp": citations_planned, "pp": tally.parts, "counts": json.dumps(counts, sort_keys=True),
         "rows": json.dumps({"case_citation_resolutions": tally.parts})}).scalar_one()
    buf: list[dict] = []
    for rec in records:
        for p in rec["parts"]:
            buf.append({"run": run, "cite_id": p["cite_id"], "part_seq": p["part_seq"], "case_id": rec["case_id"],
                        "resolution": "resolved" if p["target_case_id"] else "unresolved", "target_case_id": p["target_case_id"], "rung": p["rung"],
                        "reason": p["reason"], "matched_key": p["matched_key"], "name_check": p["name_check"],
                        "candidate_case_id": p["candidate_case_id"], "anchor_cite_id": p["anchor_cite_id"], "merged_row": p["merged_row"],
                        "competing": p["competing"]})
            if len(buf) >= chunk:
                conn.execute(_INSERT, buf)
                buf.clear()
    if buf:
        conn.execute(_INSERT, buf)
    return run


def run_count(conn: Connection, run: int) -> int:
    return conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.case_citation_resolutions WHERE resolve_run_id = :r"), {"r": run}).scalar_one()


def run_outcomes(conn: Connection, run: int) -> dict:
    return {(k or "-"): n for k, n in conn.execute(text(f"SELECT coalesce(rung, reason), count(*) FROM {SCHEMA}.case_citation_resolutions WHERE resolve_run_id = :r GROUP BY 1"), {"r": run})}


def undo_plan(conn: Connection, run: int) -> dict:
    row = conn.execute(text(f"SELECT state, rows_written FROM {SCHEMA}.citation_resolve_runs WHERE resolve_run_id = :r"), {"r": run}).one_or_none()
    if row is None:
        return {"stop": f"resolve run {run} does not exist", "n": 0, "text": ""}
    n = run_count(conn, run)
    newer = [r[0] for r in conn.execute(text(f"SELECT resolve_run_id FROM {SCHEMA}.citation_resolve_runs WHERE resolve_run_id > :r AND state <> 'undone'"), {"r": run})]
    fks = sorted(f"{a} -> {b}" for a, b in conn.execute(text(
        "SELECT c.conrelid::regclass::text, c.confrelid::regclass::text FROM pg_constraint c WHERE c.contype = 'f' AND c.confrelid IN "
        "('ingest_v2.citation_resolve_runs'::regclass, 'ingest_v2.case_citation_resolutions'::regclass)")))
    conn.rollback()
    stop = None
    if row[0] == "undone":
        stop = "already undone"
    elif newer:
        stop = f"newer resolve runs exist ({newer})"
    elif fks != ["ingest_v2.case_citation_resolutions -> ingest_v2.citation_resolve_runs"]:
        stop = f"unexpected foreign keys: {fks}"
    elif (row[1] or {}).get("case_citation_resolutions") != n:
        stop = f"run says it wrote {row[1]} but the table holds {n}"
    return {"stop": stop, "n": n, "text": f"resolve run {run}: state {row[0]}; rows written {row[1]}; rows now {n}; foreign keys onto these tables: {fks}; newer runs: {newer or 'none'}"}


def undo_run(conn: Connection, run: int, expect: int) -> None:
    d = conn.execute(text(f"DELETE FROM {SCHEMA}.case_citation_resolutions WHERE resolve_run_id = :r"), {"r": run}).rowcount
    if d != expect:
        raise SystemExit(f"STOP: deleted {d}, expected {expect}. Rolled back, nothing kept.")
    conn.execute(text(f"UPDATE {SCHEMA}.citation_resolve_runs SET state = 'undone' WHERE resolve_run_id = :r"), {"r": run})
