"""One command for pipeline v3: take a set of decisions through every layer, in order, insert-only.

Used by scripts/ilit_ingest.py. The layers and their order (each needs the ones before it):

  1 paragraphs      chunker + checks             -> runs, case_versions, parts, headings, paragraphs, case_current
  2 details         metadata reader              -> metadata_all_runs, case_metadata_all
  3 outcome         outcome reader               -> outcome_runs, case_outcomes
  4 citations       citation reader              -> citation_runs, citation_decisions, case_citations, citation_gaps
  5 links           resolver (layer 4's run)     -> citation_resolve_runs, case_citation_resolutions
  6 pinpoints       pinpoint parser (layer 5's)  -> case_citation_pinpoints
  7 law_references  law rows of the SAME reader pass as layer 4, linked to the stored law text -> statute_runs, statute_refs
  8 tags            tagger + vocabulary          -> tag_runs, tag_topics, tag_spellings, tag_decisions, tag_hits

Nothing here decides anything new: every layer calls the same reader and the same store functions as its own write script
(scripts/ingest_v2_*_write.py), so a small intake run stores exactly what a full run would store for those decisions.

DRY RUN (plan): SELECT only. Every reader runs in memory. Layers that need a stored version (4 to 8) are given the versions
layer 1 WOULD write, through a lookup that answers like the database (negative ids stand for versions not yet written), and
links and pinpoints get stand-in ids for citations not yet written. The result is a manifest: the decisions, the code
versions, and the predicted rows per table and outcome. Its SHA-256 is what an approval names.

APPLY: computes the plan again and stops unless the manifest is identical to the approved one (same decisions, same text,
same code, same predictions). Then it writes the layers in order. Each layer is ONE transaction: insert, count what was
written, roll back and stop on any difference from the prediction. After each layer the undo record is saved, so a stop
part-way leaves a record of exactly what was kept. Layer 1 needs its rows committed before layer 4 can point at them,
which is why the layers are separate transactions (and the store helpers end their reads with a rollback).

UNDO: removes the runs of one intake, newest first, in ONE transaction, after checking that nothing else points at them.

Known limits (also in docs/PIPELINE_V3.md): links FROM older decisions TO a new decision need a full re-link run of the
older citation runs; law references get the rules in the repo (statute run 3's extra picks were made outside it); a
decision whose chunking fails its checks is held out of layers 1 and 4 to 8 and named in the report.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from backend.ingest_v2 import CHUNKER_VERSION
from backend.ingest_v2 import citation_pinpoint_store as pins
from backend.ingest_v2 import citation_resolve as resolver
from backend.ingest_v2 import citation_resolve_store as links
from backend.ingest_v2 import citation_store as cites
from backend.ingest_v2 import metadata_all_store as details
from backend.ingest_v2 import outcome_reading_store as readings
from backend.ingest_v2 import outcome_store as outcomes
from backend.ingest_v2 import statute_loader as laws
from backend.ingest_v2 import store as chunks
from backend.ingest_v2 import tag_store as tags
from backend.ingest_v2.citation_pinpoints import PIN_VERSION
from backend.ingest_v2.outcome_rules import READER_VERSION
from backend.ingest_v2.runlib import module_file_sha256

SCHEMA = "ingest_v2"
INTAKE_VERSION = "1.0.0"
COURTS = ("FC", "FCA", "SCC", "RPD", "RAD")
LAYERS = ("paragraphs", "details", "outcome", "outcome_readings", "citations", "links", "pinpoints", "law_references", "tags")

SELECT_NEW = text(
    "SELECT c.id FROM public.cases c WHERE c.court IN :courts AND c.full_text IS NOT NULL AND c.full_text <> '' "
    f"AND NOT EXISTS (SELECT 1 FROM {SCHEMA}.case_current cc WHERE cc.case_id = c.id) ORDER BY c.id"
).bindparams(bindparam("courts", expanding=True))
SELECT_DECISIONS = text(
    "SELECT id, court, citation, date, language, full_text FROM public.cases WHERE id IN :ids AND court IN :courts "
    "AND full_text IS NOT NULL AND full_text <> '' ORDER BY id"
).bindparams(bindparam("ids", expanding=True), bindparam("courts", expanding=True))
REQUIRED_TABLES = (
    "runs", "case_versions", "case_current", "parts", "headings", "paragraphs", "metadata_all_runs", "case_metadata_all",
    "outcome_runs", "case_outcomes", "outcome_reading_runs", "outcome_readings", "citation_runs", "citation_decisions", "case_citations", "citation_gaps",
    "citation_resolve_runs", "case_citation_resolutions", "case_citation_pinpoints", "statute_runs", "statute_refs",
    "law_runs", "law_versions", "law_provisions", "tag_runs", "tag_topics", "tag_spellings", "tag_decisions", "tag_hits",
)


class StopIntake(RuntimeError):
    """A check failed: nothing more is written. The message says what and why."""


@dataclass
class Decision:
    id: int
    court: str
    citation: str | None
    date: str | None
    language: str | None
    full_text: str


@dataclass
class IntakePlan:
    """Everything computed in memory for one set of decisions. `manifest` is the part an approval names."""

    decisions: list[Decision]
    manifest: dict
    chunk_write: list = field(default_factory=list)          # store.CaseRows to write
    detail_write: list = field(default_factory=list)         # metadata_all_store.MetadataRow
    detail_same: int = 0
    outcome_write: list = field(default_factory=list)        # outcome_store.OutcomeRow (RPD and RAD)
    outcome_same: int = 0
    outcome_latest_run: int | None = None
    reading_write: list = field(default_factory=list)        # outcome_reading_store.ReadingRow (FC, FCA and SCC)
    reading_same: int = 0
    reading_latest_run: int | None = None
    citation_records: list = field(default_factory=list)     # citation_store plan records
    law_plan: object | None = None                           # statute_loader.Plan (None when the decisions hold no law rows)
    tag_vocab: dict | None = None
    tag_records: list = field(default_factory=list)
    links_resolved: dict = field(default_factory=dict)       # case id -> resolved links predicted
    report: list = field(default_factory=list)               # lines for the person reading the dry run


# ---------------------------------------------------------------------------------------------------- the lookup

class PendingLookup:
    """Answers like the database for decisions that already have a version, and for the versions layer 1 would write
    (stand-in version id = minus the case id, decision run 0). Read only."""

    def __init__(self, pending: dict[int, object]):
        self.pending = pending  # case id -> store.CaseRows

    def current_versions(self, conn, case_ids):
        out = cites.current_versions(conn, [c for c in case_ids if c not in self.pending])
        for c in case_ids:
            rows = self.pending.get(c)
            if rows is not None:
                v = rows.version
                out[c] = (-c, v["court"], v["source_sha256"], v["source_length"], 0)
        return out

    def _paras(self, vid: int) -> list[dict]:
        return sorted(self.pending[-vid].paragraphs, key=lambda p: p["start_offset"])

    def paragraph_spans(self, conn, version_ids):
        out = cites.paragraph_spans(conn, [v for v in version_ids if v > 0])
        for v in version_ids:
            if v < 0:
                ps = self._paras(v)
                out[v] = ([p["start_offset"] for p in ps], [(p["paragraph_index"], p["end_offset"]) for p in ps])
        return out

    def case_versions(self, conn, case_ids):
        return {c: (vid, court, run) for c, (vid, court, _sha, _ln, run) in self.current_versions(conn, case_ids).items()}

    def paragraph_lookup(self, conn, version_ids):
        out = laws.paragraph_lookup(conn, [v for v in version_ids if v > 0])
        for v in version_ids:
            if v < 0:
                ps = self._paras(v)
                out[v] = ([p["start_offset"] for p in ps], [(p["paragraph_index"], p["end_offset"], p["text"], p["start_offset"]) for p in ps])
        return out

    def targets(self, conn, target_ids: list[int]) -> dict:
        """Cited decisions' numbered paragraphs, as citation_pinpoint_store.export_targets gives them."""
        stored = [t for t in target_ids if t not in self.pending]
        records = list(pins.export_targets(conn, stored)) if stored else []
        for t in target_ids:
            rows = self.pending.get(t)
            if rows is not None:
                pairs = [[p["number"], p["paragraph_index"]] for p in sorted(rows.paragraphs, key=lambda p: p["paragraph_index"]) if p["number"] is not None]
                records.append({"case_id": t, "version_id": -t, "numbering": rows.version["numbering"], "pairs": pairs})
        return pins.targets_from_records(records)


# ---------------------------------------------------------------------------------------------------- selection

def missing_tables(conn: Connection) -> list[str]:
    have = {r[0] for r in conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = :s"), {"s": SCHEMA})}
    conn.rollback()
    return sorted(set(REQUIRED_TABLES) - have)


def new_decision_ids(conn: Connection, courts=COURTS) -> list[int]:
    ids = [r[0] for r in conn.execute(SELECT_NEW, {"courts": list(courts)})]
    conn.rollback()
    return ids


def fetch_decisions(conn: Connection, ids: list[int], courts=COURTS, batch: int = 500) -> list[Decision]:
    out: list[Decision] = []
    for i in range(0, len(ids), batch):
        for r in conn.execute(SELECT_DECISIONS, {"ids": ids[i:i + batch], "courts": list(courts)}):
            out.append(Decision(int(r.id), r.court, r.citation, r.date.isoformat() if r.date else None, r.language, r.full_text))
        conn.rollback()
    return out


# ---------------------------------------------------------------------------------------------------- helpers

def _sha(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def manifest_sha256(manifest: dict) -> str:
    """SHA-256 of the manifest without its 'made_at' time: the value an approval names."""
    return _sha({k: v for k, v in manifest.items() if k != "made_at"})


def _resolve_counts(res) -> dict:
    return {"decisions": res.written_decisions, "rows": res.written_rows, "gaps": res.written_gaps, "no_version": sorted(res.no_version),
            "outside_paragraph": res.outside, "source_mismatch": sorted(res.source_mismatch), "court_mismatch": sorted(res.court_mismatch)}


def _tag_counts(res, vocab) -> dict:
    return {"tag_topics": len(vocab["topics"]), "tag_spellings": len(vocab["spellings"]), "tag_decisions": res.written_decisions,
            "tag_hits": res.written_hits, "no_version": sorted(res.no_version), "outside_paragraph": res.outside,
            "source_mismatch": sorted(res.source_mismatch), "court_mismatch": sorted(res.court_mismatch)}


def _law_counts(res) -> dict:
    by_status = Counter(b["link_status"] for b, _, _ in res.rows)
    return {"statute_refs": len(res.rows), "by_status": dict(sorted(by_status.items())),
            "held_out": sum(1 for b, _, _ in res.rows if b["held_out"]), "no_version_rows": res.no_version_rows,
            "outside_paragraph": res.outside, "text_differs": res.text_differs, "address_mismatch": res.address_mismatch,
            "missing_law_version": dict(res.missing_law_version), "court_mismatch": res.court_mismatch}


def _link_rows_from_records(records: list[dict], written: set[int]) -> dict[int, list]:
    """Stand-in database rows for the resolver: what ingest_v2.case_citations would hold for the decisions written,
    with cite ids that stand for the ones the database will give (negative, in insert order)."""
    by_case: dict[int, list] = {}
    next_id = -1
    for rec in records:
        c = rec["case_id"]
        if c not in written:
            continue
        rows = []
        for r in rec["rows"]:
            rows.append(SimpleNamespace(cite_id=next_id, source_case_id=c, row_seq=r["row_seq"], kind=r["kind"], citation_text=r["citation_text"],
                                        normalized=r["normalized"], identifiers=r["identifiers"], case_name=r["case_name"],
                                        offset_start=r["offset_start"], offset_end=r["offset_end"], confidence=r["confidence"], flags=r["flags"],
                                        pinpoint=r["pinpoint"], group_index=r["group_index"]))
            next_id -= 1
        if rows:
            by_case[c] = rows
    return by_case


def _pinpoint_cites(link_records: list[dict], pinpoint_of: dict[int, str | None], resolution_ids=None) -> list[dict]:
    """The resolved citations that carry pinpoint words, as citation_pinpoint_store.export_cites would read them back.
    resolution_ids: {(cite_id, part_seq): id}; without it stand-in ids are used (dry run)."""
    out = []
    n = -1
    for rec in link_records:
        for p in rec["parts"]:
            rid = resolution_ids[(p["cite_id"], p["part_seq"])] if resolution_ids is not None else n
            n -= 1
            words = pinpoint_of.get(p["cite_id"])
            if p["target_case_id"] and words and words.strip():
                out.append({"resolution_id": rid, "cite_id": p["cite_id"], "source_case_id": rec["case_id"],
                            "target_case_id": p["target_case_id"], "merged_row": bool(p["merged_row"]), "pinpoint": words})
    return out


def _pin_tally(records) -> pins.Tally:
    t = pins.Tally()
    for r in records:
        t.add(r)
    return t


def _link_tally(records) -> links.Tally:
    t = links.Tally()
    for r in records:
        t.add(r)
    return t


# ---------------------------------------------------------------------------------------------------- the plan

def reader_versions() -> dict:
    from backend.ingest_v2 import tag_vocab
    from backend.ingest_v2 import tags as tagger
    from backend.ingest_v2.citations import CITATIONS_VERSION

    return {"chunker": CHUNKER_VERSION, "metadata": details.reader.METADATA_VERSION, "outcome": outcomes.reader.OUTCOME_VERSION,
            "outcome_readings": READER_VERSION,
            "citations": CITATIONS_VERSION, "resolver": resolver.RESOLVER_VERSION, "pinpoints": PIN_VERSION,
            "law_link": laws.law_link.LAW_LINK_VERSION, "law_gap": laws.law_gap.LAW_GAP_VERSION,
            "row_builder": laws.statute_rows.ROW_BUILDER_VERSION, "tagger": tagger.TAGS_VERSION, "vocabulary": tag_vocab.VOCAB_VERSION}


def _reading_words(row: dict) -> str:
    return f"{row['kind']} {row['result'] or 'no result'}{' (flagged)' if row['flagged'] else ''}"


def build_plan(conn: Connection, decisions: list[Decision], *, law_store, code_commit: str, selection: str,
               withheld=details.WITHHELD_DEFAULT) -> IntakePlan:
    """Dry run: every layer in memory, SELECT only. Returns the plan and its manifest."""
    from backend.ingest_v2 import tag_vocab
    from backend.ingest_v2 import tags as tagger
    from backend.ingest_v2.citations import CITATIONS_VERSION

    if not decisions:
        raise StopIntake("no decisions to take in")
    if len({d.id for d in decisions}) != len(decisions):
        raise StopIntake("a decision is listed twice")
    ids = [d.id for d in decisions]
    plan = IntakePlan(decisions=decisions, manifest={})
    say = plan.report.append
    m: dict = {
        "intake_version": INTAKE_VERSION, "code_commit": code_commit, "selection": selection,
        "decisions": [[d.id, d.court, d.citation, len(d.full_text), hashlib.sha256(d.full_text.encode("utf-8")).hexdigest()] for d in decisions],
        "by_court": dict(sorted(Counter(d.court for d in decisions).items())),
        "readers": reader_versions(),
        "layers": {},
        "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    # 1 paragraphs
    built = [chunks.build_rows(d.id, d.court, d.citation, d.full_text) for d in decisions]
    current = chunks.current_fingerprints(conn, ids)
    conn.rollback()
    failed = [r for r in built if r.status == "failed"]
    write, same = chunks.split_changed([r for r in built if r.status != "failed"], current)
    plan.chunk_write = write
    predicted = Counter()
    for r in write:
        predicted.update(r.counts())
    pointer_updates = sum(1 for r in write if r.case_id in current)
    m["layers"]["paragraphs"] = {
        "rows": {k: predicted.get(k, 0) for k in chunks.ROW_TABLES}, "new_versions": len(write), "same": len(same),
        "pointers_new": len(write) - pointer_updates, "pointers_moved": pointer_updates,
        "held_out_failed_checks": sorted(r.case_id for r in failed),
        "status": dict(sorted(Counter(r.status for r in built).items())),
    }
    lookup = PendingLookup({r.case_id: r for r in write})
    usable = {r.case_id for r in write} | {r.case_id for r in same}

    # 2 details
    rows = [details.build_row(d.id, d.court, d.citation, d.full_text, d.date, d.language, withheld) for d in decisions]
    plan.detail_write, unchanged = details.split_changed(rows, details.current_fingerprints(conn, ids))
    conn.rollback()
    plan.detail_same = len(unchanged)
    m["layers"]["details"] = {"case_metadata_all": len(plan.detail_write), "same": plan.detail_same,
                              "status": dict(sorted(Counter(x.row["status"] for x in plan.detail_write).items()))}

    # 3 outcome: the court decisions with reader 4, the RPD and RAD ones with the older reader
    rows = [readings.build_row(d.id, d.court, d.citation, d.full_text) for d in decisions if d.court in readings.SCOPE]
    plan.reading_write, unchanged = readings.split_changed(rows, readings.current_fingerprints(conn, ids))
    plan.reading_same = len(unchanged)
    plan.reading_latest_run = readings.latest_run_id(conn)
    m["layers"]["outcome_readings"] = {
        "outcome_readings": len(plan.reading_write), "same": plan.reading_same,
        "results_sha256": readings.results_sha256(plan.reading_write) if plan.reading_write else None,
        "answers": dict(sorted(Counter(_reading_words(x.row) for x in plan.reading_write).items())),
    }
    rows = [outcomes.build_row(d.id, d.court, d.citation, d.full_text) for d in decisions if d.court not in readings.SCOPE]
    plan.outcome_write, unchanged = outcomes.split_changed(rows, outcomes.current_fingerprints(conn, ids))
    plan.outcome_same = len(unchanged)
    plan.outcome_latest_run = outcomes.latest_run_id(conn)
    conn.rollback()
    m["layers"]["outcome"] = {"case_outcomes": len(plan.outcome_write), "same": plan.outcome_same,
                              "results_sha256": outcomes.results_sha256(plan.outcome_write) if plan.outcome_write else None,
                              "answers": dict(sorted(Counter(f"{x.row['outcome']}{' (flagged)' if x.row['flagged'] else ''}" for x in plan.outcome_write).items()))}

    # 4 citations (and the law rows of the same reader pass, for layer 7)
    law_rows: list[dict] = []
    for d in decisions:
        rec, lrows = cites.read_decision_and_laws(d.id, d.court, d.citation, d.date, d.language, d.full_text)
        plan.citation_records.append(rec)
        if d.id in usable:
            law_rows.extend(lrows)
    ctally = cites.Tally()
    for rec in plan.citation_records:
        ctally.add(rec)
    cres = cites.resolve(conn, plan.citation_records, lookup=lookup)
    conn.rollback()
    m["layers"]["citations"] = {**_resolve_counts(cres), "fingerprint": _sha([cites.record_line(r) for r in plan.citation_records]),
                                "failed_reads": sorted(r["case_id"] for r in plan.citation_records if r["read_status"] == "failed")}

    # 5 links of the citations above, against the library as it is now (new decisions included: they are in public.cases)
    written = set(cres.version)
    lib = links.load_library(conn)
    by_case = _link_rows_from_records([r for r in plan.citation_records if r["rows"]], written)
    link_records = [links.plan_one(c, by_case[c], lib) for c in sorted(by_case)]
    m["layers"]["links"] = {**_link_tally(link_records).counts(), "library_decisions": len(lib["info"])}
    plan.links_resolved = {r["case_id"]: sum(1 for p in r["parts"] if p["target_case_id"]) for r in link_records}

    # 6 pinpoints of the resolved links
    pinpoint_of = {r.cite_id: r.pinpoint for rows_ in by_case.values() for r in rows_}
    pcites = _pinpoint_cites(link_records, pinpoint_of)
    targets = lookup.targets(conn, sorted({c["target_case_id"] for c in pcites}))
    conn.rollback()
    precords = list(pins.plan_from_cites(pcites, targets))
    m["layers"]["pinpoints"] = _pin_tally(precords).counts()

    # 7 law references
    if law_rows:
        plan.law_plan = laws.Plan(law_rows, law_store, known_path=None)
        lres = laws.resolve(conn, plan.law_plan, lookup=lookup)
        conn.rollback()
        m["layers"]["law_references"] = {**_law_counts(lres), "fingerprint": plan.law_plan.fingerprint,
                                         "checks_failed": [n for n, ok, _d in plan.law_plan.checks() if not ok],
                                         "problems": laws.resolve_problems(lres)}
    else:
        m["layers"]["law_references"] = {"statute_refs": 0}

    # 8 tags
    vocab = tag_vocab.build()
    if vocab.problems:
        raise StopIntake(f"the tag vocabulary has {len(vocab.problems)} problems, first: {vocab.problems[:3]}")
    plan.tag_vocab = tags.vocab_record(vocab)
    plan.tag_records = [tags.read_decision(d.id, d.court, d.citation, d.language, d.full_text) for d in decisions]
    tres = tags.resolve(conn, plan.tag_records, keep=False, lookup=lookup)
    conn.rollback()
    m["layers"]["tags"] = {**_tag_counts(tres, plan.tag_vocab), "vocab_sha256": plan.tag_vocab["vocab_sha256"],
                           "fingerprint": _sha([tags.record_line(r) for r in plan.tag_records]),
                           "failed_reads": sorted(r["case_id"] for r in plan.tag_records if r["read_status"] == "failed")}

    plan.manifest = m
    plan.report = report_lines(plan)
    return plan


def problems_in(manifest: dict) -> list[str]:
    """What must stop an apply (also printed by the dry run)."""
    L = manifest["layers"]
    out = []
    for name in ("citations", "tags"):
        if L[name].get("source_mismatch"):
            out.append(f"{name}: stored version made from different text for {L[name]['source_mismatch'][:5]}")
        if L[name].get("court_mismatch"):
            out.append(f"{name}: stored version has another court for {L[name]['court_mismatch'][:5]}")
        if L[name].get("failed_reads"):
            out.append(f"{name}: the reader failed on {L[name]['failed_reads'][:5]}")
    lr = L["law_references"]
    if lr.get("checks_failed"):
        out.append(f"law references: checks failed: {lr['checks_failed']}")
    if lr.get("problems"):
        out.append(f"law references: {'; '.join(lr['problems'])}")
    return out


def report_lines(plan: IntakePlan) -> list[str]:
    m = plan.manifest
    L = m["layers"]
    out = [
        f"pipeline v3 intake {m['intake_version']}, code commit {m['code_commit']}",
        f"selection: {m['selection']}",
        f"decisions: {len(m['decisions'])} by court {m['by_court']}",
        f"readers: {m['readers']}",
        "",
        "PREDICTED rows per layer (nothing written):",
        f"  1 paragraphs: {L['paragraphs']['rows']}; new versions {L['paragraphs']['new_versions']} "
        f"(new decisions {L['paragraphs']['pointers_new']}, changed text {L['paragraphs']['pointers_moved']}); same as stored {L['paragraphs']['same']}; "
        f"held out, chunking failed its checks: {L['paragraphs']['held_out_failed_checks'] or 'none'}",
        f"  2 details: case_metadata_all {L['details']['case_metadata_all']} (same as stored {L['details']['same']}) {L['details']['status']}",
        f"  3 outcome: outcome_readings {L['outcome_readings']['outcome_readings']} (same as stored {L['outcome_readings']['same']}) "
        f"{L['outcome_readings']['answers']}; RPD and RAD: case_outcomes {L['outcome']['case_outcomes']} (same as stored {L['outcome']['same']}) "
        f"{L['outcome']['answers']}",
        f"  4 citations: citation_decisions {L['citations']['decisions']}, case_citations {L['citations']['rows']}, citation_gaps {L['citations']['gaps']}; "
        f"no version (not written) {L['citations']['no_version'] or 'none'}",
        f"  5 links: case_citation_resolutions {L['links']['parts']} (resolved {L['links']['resolved']}, unresolved {L['links']['unresolved']}); "
        f"by rung {L['links']['by_rung']}",
        f"  6 pinpoints: case_citation_pinpoints {L['pinpoints']['rows']} {L['pinpoints'].get('by_status', {})}",
        f"  7 law references: statute_refs {L['law_references']['statute_refs']} {L['law_references'].get('by_status', {})}",
        f"  8 tags: tag_topics {L['tags']['tag_topics']}, tag_spellings {L['tags']['tag_spellings']}, tag_decisions {L['tags']['tag_decisions']}, "
        f"tag_hits {L['tags']['tag_hits']}",
        "",
        "Per decision (paragraphs, citations, links resolved, law references, tag hits, outcome):",
    ]
    per = per_decision_rows(plan)
    shown = per if len(per) <= 60 else (sorted(per, key=lambda r: -(r[4] or 0))[:20] + sorted(per, key=lambda r: hashlib.md5(str(r[0]).encode()).hexdigest())[:20])
    if len(per) > 60:
        out.append(f"  ({len(per)} decisions: the 20 with most citations, then 20 in a fixed random order)")
    for r in shown:
        out.append("  id {:<7} {:<4} {:<28} paragraphs {:<5} citations {:<5} linked {:<5} law refs {:<5} tag hits {:<6} {}".format(*[x if x is not None else "-" for x in r]))
    probs = problems_in(m)
    out += ["", "PROBLEMS: " + ("; ".join(probs) if probs else "none")]
    return out


def per_decision_rows(plan: IntakePlan) -> list[tuple]:
    paras = {r.case_id: len(r.paragraphs) for r in plan.chunk_write}
    ncites = {r["case_id"]: len(r["rows"]) for r in plan.citation_records}
    nlaws = Counter(b["source_case_id"] for b in plan.law_plan.built) if plan.law_plan else Counter()
    nhits = {r["case_id"]: len(r["hits"]) for r in plan.tag_records}
    outcome = {x.case_id: x.row["outcome"] for x in plan.outcome_write} | {x.case_id: _reading_words(x.row) for x in plan.reading_write}
    return [(d.id, d.court, (d.citation or "")[:28], paras.get(d.id), ncites.get(d.id, 0), plan.links_resolved.get(d.id, 0), nlaws.get(d.id, 0), nhits.get(d.id, 0), outcome.get(d.id))
            for d in plan.decisions]


# ---------------------------------------------------------------------------------------------------- resume

RESUME_LAYERS = ("pinpoints", "law_references", "tags")


def resume_plan(conn: Connection, record: dict, manifest: dict, *, law_store, code_commit: str) -> tuple[IntakePlan, int, list[str]]:
    """Read only. For an intake that stopped after layer 5: check that layers 1 to 5 still stand exactly as the undo record says,
    that the decisions, their text and the readers are the manifest's, and rebuild what layers 6 to 8 need.
    Returns (plan, the links run the pinpoints read, the layers still to write). Raises StopIntake on any difference."""
    from backend.ingest_v2 import tag_vocab

    sha = manifest_sha256(manifest)
    if record.get("manifest_sha256") != sha:
        raise StopIntake(f"the manifest is {sha}, the undo record names {record.get('manifest_sha256')}")
    done = {r["layer"]: r for r in record["runs"]}
    if "links" not in done:
        raise StopIntake("the undo record has no links run: layers 1 to 5 did not finish, resume does not apply")
    todo = [x for x in RESUME_LAYERS if x not in done]
    if not todo:
        raise StopIntake("the undo record already holds pinpoints, law references and tags: nothing to resume")
    if manifest["readers"] != reader_versions():
        raise StopIntake(f"the readers differ from the manifest's: manifest {manifest['readers']}, code {reader_versions()}")
    # layers 1 to 5 stand as written
    for layer, item in done.items():
        now = _row_count(conn, layer, item["run_id"])
        drop = ("case_current",) if layer == "paragraphs" else ()
        if {k: v for k, v in now.items() if k not in drop} != {k: v for k, v in item["rows"].items() if k not in drop}:
            raise StopIntake(f"{layer} run {item['run_id']}: rows now {now}, the undo record says {item['rows']}")
    conn.rollback()
    # the decisions and their text are the manifest's
    ids = [d[0] for d in manifest["decisions"]]
    decisions = fetch_decisions(conn, ids, tuple(manifest["by_court"]))
    got = [[d.id, d.court, d.citation, len(d.full_text), hashlib.sha256(d.full_text.encode("utf-8")).hexdigest()] for d in decisions]
    if got != manifest["decisions"]:
        raise StopIntake("the decisions or their text differ from the manifest (public.cases changed since the dry run)")
    plan = IntakePlan(decisions=decisions, manifest=manifest)
    L = manifest["layers"]
    usable = set(chunks.current_fingerprints(conn, ids))
    conn.rollback()
    if "law_references" in todo:
        law_rows: list[dict] = []
        for d in decisions:
            _rec, lrows = cites.read_decision_and_laws(d.id, d.court, d.citation, d.date, d.language, d.full_text)
            if d.id in usable:
                law_rows.extend(lrows)
        if law_rows:
            plan.law_plan = laws.Plan(law_rows, law_store, known_path=None)
            if plan.law_plan.fingerprint != L["law_references"].get("fingerprint"):
                raise StopIntake("the law rows differ from the manifest's (fingerprint)")
        elif L["law_references"].get("statute_refs"):
            raise StopIntake("no law rows now, but the manifest predicted law references")
    if "tags" in todo:
        vocab = tag_vocab.build()
        if vocab.problems:
            raise StopIntake(f"the tag vocabulary has {len(vocab.problems)} problems, first: {vocab.problems[:3]}")
        plan.tag_vocab = tags.vocab_record(vocab)
        plan.tag_records = [tags.read_decision(d.id, d.court, d.citation, d.language, d.full_text) for d in decisions]
        if plan.tag_vocab["vocab_sha256"] != L["tags"]["vocab_sha256"] or _sha([tags.record_line(r) for r in plan.tag_records]) != L["tags"]["fingerprint"]:
            raise StopIntake("the tag vocabulary or the tag reading differs from the manifest's (fingerprint)")
    return plan, int(done["links"]["run_id"]), todo


def resume_run(conn: Connection, undo_file: Path, manifest: dict, *, law_store, code_commit: str, note: str, apply: bool, say=print) -> dict:
    """Layers 6 to 8 only, for an intake stopped after layer 5. Never touches layers 1 to 5; stops on any count difference;
    adds each new run to the same undo record. apply=False checks everything and writes nothing."""
    record = json.loads(Path(undo_file).read_text(encoding="utf-8"))
    plan, resolve_run, todo = resume_plan(conn, record, manifest, law_store=law_store, code_commit=code_commit)
    say(f"resume of intake {record['intake']} (manifest {record['manifest_sha256']}): layers still to do: {', '.join(todo)}")
    undo = UndoRecord.resume(undo_file, record["manifest_sha256"]) if apply else None
    actual: dict = {}
    conn.rollback()
    return apply_tail(conn, plan, resolve_run=resolve_run, code_commit=code_commit, note=note, undo=undo, actual=actual, say=say, write=apply, layers=tuple(todo))


# ---------------------------------------------------------------------------------------------------- apply

class UndoRecord:
    """The runs one intake wrote, saved after every layer so a stop part-way leaves an exact record."""

    def __init__(self, path: Path, label: str, manifest_sha: str):
        self.path = Path(path)
        self.data = {"intake": label, "manifest_sha256": manifest_sha, "runs": []}
        if self.path.exists():
            raise StopIntake(f"{self.path} exists already: never overwritten")
        self.save()

    @classmethod
    def resume(cls, path: Path, manifest_sha: str) -> "UndoRecord":
        """Open an existing undo record to add the layers a stopped intake did not reach (nothing already in it is changed)."""
        self = cls.__new__(cls)
        self.path = Path(path)
        if not self.path.exists():
            raise StopIntake(f"{self.path} does not exist: nothing to resume")
        self.data = json.loads(self.path.read_text(encoding="utf-8"))
        if self.data.get("manifest_sha256") != manifest_sha:
            raise StopIntake(f"{self.path} belongs to manifest {self.data.get('manifest_sha256')}, not {manifest_sha}")
        return self

    def add(self, layer: str, run_id: int, rows: dict) -> None:
        self.data["runs"].append({"layer": layer, "run_id": int(run_id), "rows": rows})
        self.save()

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _same(layer: str, predicted, actual) -> None:
    if predicted != actual:
        raise StopIntake(f"{layer}: predicted {predicted}, actual {actual}. That layer was rolled back; layers before it stay (see the undo record).")


def apply_plan(conn: Connection, plan: IntakePlan, *, code_commit: str, note: str, undo: UndoRecord, say=print) -> dict:
    """Write the layers in order. Each layer: one transaction, insert, count, compare with the manifest, keep or roll back."""
    L = plan.manifest["layers"]
    actual: dict = {}
    conn.rollback()

    # 1 paragraphs
    if plan.chunk_write:
        with conn.begin():
            run = chunks.start_run(conn, mode="redo", code_commit=code_commit, selection=plan.manifest["selection"],
                                   decisions_planned=len(plan.decisions), note=note)
            ids = [r.case_id for r in plan.chunk_write]
            now = chunks.current_fingerprints(conn, ids)
            if chunks.split_changed(plan.chunk_write, now)[0] != plan.chunk_write:
                raise StopIntake("paragraphs: a decision's stored version changed since the plan")
            written = chunks.write_batch(conn, run, plan.chunk_write)
            chunks.finish_run(conn, run, state="finished", decisions_written=written["case_versions"],
                              decisions_same=L["paragraphs"]["same"], rows_written=dict(written))
            got = chunks.run_row_counts(conn, run)
            _same("paragraphs", {**L["paragraphs"]["rows"], "case_current": L["paragraphs"]["new_versions"]},
                  {k: got.get(k, 0) for k in (*chunks.ROW_TABLES, "case_current")})
        undo.add("paragraphs", run, got)
        actual["paragraphs"] = {"run_id": run, **got}
        say(f"  1 paragraphs: run {run} {got}")

    # 2 details
    if plan.detail_write:
        with conn.begin():
            run = details.start_run(conn, code_commit=code_commit, selection=plan.manifest["selection"], decisions_planned=len(plan.decisions), note=note)
            n = details.write_batch(conn, run, plan.detail_write)
            details.finish_run(conn, run, state="finished", rows_written=n, decisions_same=plan.detail_same)
            got = details.run_row_count(conn, run)
            _same("details", L["details"]["case_metadata_all"], got)
        undo.add("details", run, {"case_metadata_all": got})
        actual["details"] = {"run_id": run, "case_metadata_all": got}
        say(f"  2 details: run {run} case_metadata_all {got}")

    # 3 outcome
    if plan.reading_write:
        with conn.begin():
            run = readings.write_run(conn, plan.reading_write, code_commit=code_commit, selection=plan.manifest["selection"],
                                     decisions_planned=len(plan.reading_write) + plan.reading_same, decisions_same=plan.reading_same,
                                     seen_latest_run=plan.reading_latest_run, note=note)
            got = readings.run_row_count(conn, run)
            _same("outcome_readings", L["outcome_readings"]["outcome_readings"], got)
        undo.add("outcome_readings", run, {"outcome_readings": got})
        actual["outcome_readings"] = {"run_id": run, "outcome_readings": got}
        say(f"  3 outcome: run {run} outcome_readings {got}")
    if plan.outcome_write:
        with conn.begin():
            run = outcomes.write_run(conn, plan.outcome_write, code_commit=code_commit, selection=plan.manifest["selection"],
                                     decisions_planned=len(plan.decisions), decisions_same=plan.outcome_same,
                                     seen_latest_run=plan.outcome_latest_run, note=note)
            got = outcomes.run_row_count(conn, run)
            _same("outcome", L["outcome"]["case_outcomes"], got)
        undo.add("outcome", run, {"case_outcomes": got})
        actual["outcome"] = {"run_id": run, "case_outcomes": got}
        say(f"  3 outcome: run {run} case_outcomes {got}")

    # 4 citations
    from backend.ingest_v2 import citations as reader

    citation_run = None
    cres = cites.resolve(conn, plan.citation_records)
    conn.rollback()
    _same("citations (before writing)", {k: v for k, v in _resolve_counts(cres).items()},
          {k: v for k, v in L["citations"].items() if k not in ("fingerprint", "failed_reads")})
    if cres.written_decisions:
        ctally = cites.Tally()
        for rec in plan.citation_records:
            ctally.add(rec)
        with conn.begin():
            made = cites.insert_run_and_rows(
                conn, plan.citation_records, cres, ctally, code_commit=code_commit, source=f"intake manifest {undo.data['manifest_sha256']}",
                scope=f"intake: {','.join(plan.manifest['by_court'])} ({cres.written_decisions} decisions)", note=note,
                reader_version=reader.CITATIONS_VERSION, reader_sha=module_file_sha256(reader), chunker_version=CHUNKER_VERSION,
                decisions_planned=len(plan.citation_records), citations_planned=ctally.rows)
            citation_run = made["run_id"]
            got = cites.run_counts(conn, citation_run)
            _same("citations", {"citation_decisions": cres.written_decisions, "case_citations": cres.written_rows, "citation_gaps": cres.written_gaps}, got)
        undo.add("citations", citation_run, got)
        actual["citations"] = {"run_id": citation_run, **got}
        say(f"  4 citations: run {citation_run} {got}")

    # 5 links (read back from the stored citations, exactly as scripts/ingest_v2_citation_resolve.py --step plan does)
    resolve_run = None
    link_records: list[dict] = []
    if citation_run is not None:
        lib = links.load_library(conn)
        link_records = list(links.plan_decisions(conn, citation_run, links.decision_ids(conn, citation_run), lib))
        ltally = _link_tally(link_records)
        _same("links (before writing)", {k: v for k, v in L["links"].items() if k != "library_decisions"}, ltally.counts())
        if ltally.parts:
            with conn.begin():
                resolve_run = links.insert_run(conn, link_records, ltally, citation_run_id=citation_run, code_commit=code_commit,
                                               source=f"intake manifest {undo.data['manifest_sha256']}",
                                               scope=f"intake citation run {citation_run}; targets FC, FCA, SCC", note=note,
                                               library_decisions=len(lib["info"]), citations_planned=ltally.parts,
                                               resolver_sha=module_file_sha256(resolver))
                got = links.run_count(conn, resolve_run)
                _same("links", ltally.parts, got)
            undo.add("links", resolve_run, {"case_citation_resolutions": got})
            actual["links"] = {"run_id": resolve_run, "case_citation_resolutions": got}
            say(f"  5 links: resolve run {resolve_run} case_citation_resolutions {got}")

    apply_tail(conn, plan, resolve_run=resolve_run, code_commit=code_commit, note=note, undo=undo, actual=actual, say=say)
    return actual


def apply_tail(conn: Connection, plan: IntakePlan, *, resolve_run: int | None, code_commit: str, note: str, undo: "UndoRecord | None",
               actual: dict, say=print, write: bool = True, layers=("pinpoints", "law_references", "tags")) -> dict:
    """Layers 6 to 8. Each is read, compared with the manifest, and (write=True) written in its own transaction.
    write=False is the read-only dry run of the same checks. Used by apply_plan and by the resume path."""
    L = plan.manifest["layers"]

    # 6 pinpoints (read back from the stored links, as scripts/ingest_v2_citation_pinpoints.py --step export does)
    if "pinpoints" in layers and resolve_run is not None:
        # one connection only (the command's engine allows no second one), so read without streaming
        pcites = list(pins.export_cites(conn, resolve_run, stream=False))
        targets = pins.targets_from_records(pins.export_targets(conn, sorted({c["target_case_id"] for c in pcites})))
        precords = list(pins.plan_from_cites(pcites, targets))
        _same("pinpoints (before writing)", L["pinpoints"], _pin_tally(precords).counts())
        say(f"  6 pinpoints: {len(precords)} rows planned, equal to the manifest")
        if precords and write:
            pin_run = pins.next_run(conn)
            with conn.begin():
                n = pins.insert_run(conn, precords, pin_run, code_commit)
                got = sum(pins.run_outcomes(conn, pin_run).values())
                _same("pinpoints", len(precords), got)
                _same("pinpoints (rows inserted)", len(precords), n)
            undo.add("pinpoints", pin_run, {"case_citation_pinpoints": got})
            actual["pinpoints"] = {"run_id": pin_run, "case_citation_pinpoints": got}
            say(f"  6 pinpoints: pin run {pin_run} case_citation_pinpoints {got}")

    # 7 law references
    if "law_references" in layers and plan.law_plan is not None:
        lres = laws.resolve(conn, plan.law_plan)
        conn.rollback()
        _same("law references (before writing)", {k: v for k, v in L["law_references"].items() if k not in ("fingerprint", "checks_failed", "problems")},
              _law_counts(lres))
        say(f"  7 law references: {_law_counts(lres)['statute_refs']} refs planned, equal to the manifest")
        if lres.rows and write:
            from backend.ingest_v2.citations import CITATIONS_VERSION

            rules = {"row_builder": laws.statute_rows.ROW_BUILDER_VERSION, "fingerprint": plan.law_plan.fingerprint,
                     "extractor_version": CITATIONS_VERSION, "no_version_decisions": len(lres.no_version), "intake": undo.data["manifest_sha256"]}
            with conn.begin():
                made = laws.insert_run_and_rows(conn, plan.law_plan, lres, code_commit=code_commit, source=f"intake manifest {undo.data['manifest_sha256']}",
                                                scope=f"intake: {','.join(plan.manifest['by_court'])}", note=note, rules=rules)
                law_run = made["run_id"]
                got = {s: n for s, n in conn.execute(text(f"SELECT link_status, count(*) FROM {SCHEMA}.statute_refs WHERE run_id = :r GROUP BY 1"), {"r": law_run})}
                _same("law references", L["law_references"]["by_status"], dict(sorted(got.items())))
            undo.add("law_references", law_run, {"statute_refs": sum(got.values())})
            actual["law_references"] = {"run_id": law_run, "statute_refs": sum(got.values()), "by_status": got}
            say(f"  7 law references: run {law_run} statute_refs {sum(got.values())} {got}")

    # 8 tags
    from backend.ingest_v2 import tags as tagger

    if "tags" not in layers:
        return actual
    tres = tags.resolve(conn, plan.tag_records, keep=False)
    conn.rollback()
    _same("tags (before writing)", {k: v for k, v in L["tags"].items() if k not in ("vocab_sha256", "fingerprint", "failed_reads")},
          _tag_counts(tres, plan.tag_vocab))
    say(f"  8 tags: {_tag_counts(tres, plan.tag_vocab)} planned, equal to the manifest")
    if tres.written_decisions and write:
        ttally = tags.Tally(plan.tag_vocab)
        for rec in plan.tag_records:
            ttally.add(rec)
        with conn.begin():
            made = tags.insert_run_and_rows(conn, plan.tag_vocab, plan.tag_records, tres, ttally, code_commit=code_commit,
                                            source=f"intake manifest {undo.data['manifest_sha256']}",
                                            scope=f"intake: {','.join(plan.manifest['by_court'])} ({tres.written_decisions} decisions)", note=note,
                                            tagger_version=tagger.TAGS_VERSION, tagger_sha=module_file_sha256(tagger), chunker_version=CHUNKER_VERSION)
            tag_run = made["run_id"]
            got = tags.run_counts(conn, tag_run)
            _same("tags", made["predicted"], got)
        undo.add("tags", tag_run, got)
        actual["tags"] = {"run_id": tag_run, **got}
        say(f"  8 tags: run {tag_run} {got}")
    return actual


# ---------------------------------------------------------------------------------------------------- undo

_NEWER = {
    "paragraphs": f"SELECT count(*) FROM {SCHEMA}.runs WHERE run_id > :r AND state <> 'undone'",
    "details": f"SELECT count(*) FROM {SCHEMA}.metadata_all_runs WHERE run_id > :r AND state <> 'undone'",
    "outcome": f"SELECT count(*) FROM {SCHEMA}.outcome_runs WHERE run_id > :r",
    "outcome_readings": f"SELECT count(*) FROM {SCHEMA}.outcome_reading_runs WHERE run_id > :r",
    "citations": f"SELECT count(*) FROM {SCHEMA}.citation_runs WHERE run_id > :r AND state <> 'undone'",
    "links": f"SELECT count(*) FROM {SCHEMA}.citation_resolve_runs WHERE resolve_run_id > :r AND state <> 'undone'",
    "pinpoints": f"SELECT count(DISTINCT pin_run_id) FROM {SCHEMA}.case_citation_pinpoints WHERE pin_run_id > :r",
    "law_references": f"SELECT count(*) FROM {SCHEMA}.statute_runs WHERE run_id > :r AND state <> 'undone'",
    "tags": f"SELECT count(*) FROM {SCHEMA}.tag_runs WHERE run_id > :r AND state <> 'undone'",
}
# Rows of OTHER runs that point at this run's rows (must be 0 when this run is undone; the intake's own dependants go first).
_DEPENDANTS = {
    "paragraphs": [
        f"SELECT count(*) FROM {SCHEMA}.case_citations x JOIN {SCHEMA}.case_versions v ON v.version_id = x.case_version_id WHERE v.run_id = :r",
        f"SELECT count(*) FROM {SCHEMA}.statute_refs x JOIN {SCHEMA}.case_versions v ON v.version_id = x.case_version_id WHERE v.run_id = :r",
        f"SELECT count(*) FROM {SCHEMA}.tag_hits x JOIN {SCHEMA}.case_versions v ON v.version_id = x.case_version_id WHERE v.run_id = :r",
        f"SELECT count(*) FROM {SCHEMA}.citation_decisions x JOIN {SCHEMA}.case_versions v ON v.version_id = x.case_version_id WHERE v.run_id = :r",
        f"SELECT count(*) FROM {SCHEMA}.tag_decisions x JOIN {SCHEMA}.case_versions v ON v.version_id = x.case_version_id WHERE v.run_id = :r",
    ],
    "citations": [
        f"SELECT count(*) FROM {SCHEMA}.case_citation_resolutions x JOIN {SCHEMA}.case_citations c ON c.cite_id = x.cite_id WHERE c.run_id = :r",
        f"SELECT count(*) FROM {SCHEMA}.citation_resolve_runs WHERE citation_run_id = :r AND state <> 'undone'",
    ],
    "links": [
        f"SELECT count(*) FROM {SCHEMA}.case_citation_pinpoints x JOIN {SCHEMA}.case_citation_resolutions r ON r.resolution_id = x.resolution_id WHERE r.resolve_run_id = :r",
    ],
}


def _row_count(conn: Connection, layer: str, run: int) -> dict:
    if layer == "paragraphs":
        got = chunks.run_row_counts(conn, run)
        return {k: got[k] for k in ("case_versions", "parts", "headings", "paragraphs", "case_current")}
    if layer == "details":
        return {"case_metadata_all": details.run_row_count(conn, run)}
    if layer == "outcome":
        return {"case_outcomes": outcomes.run_row_count(conn, run)}
    if layer == "outcome_readings":
        return {"outcome_readings": readings.run_row_count(conn, run)}
    if layer == "citations":
        return cites.run_counts(conn, run)
    if layer == "links":
        return {"case_citation_resolutions": links.run_count(conn, run)}
    if layer == "pinpoints":
        return {"case_citation_pinpoints": sum(pins.run_outcomes(conn, run).values())}
    if layer == "law_references":
        return {"statute_refs": conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.statute_refs WHERE run_id = :r"), {"r": run}).scalar_one()}
    if layer == "tags":
        return tags.run_counts(conn, run)
    raise ValueError(layer)


def undo_check(conn: Connection, record: dict) -> tuple[list[str], list[str], int]:
    """Read only. (report lines, reasons to stop, total rows to delete). The runs are taken newest layer first."""
    lines, stops, total = [], [], 0
    for item in reversed(record["runs"]):
        layer, run, rows = item["layer"], item["run_id"], item["rows"]
        now = _row_count(conn, layer, run)
        newer = conn.execute(text(_NEWER[layer]), {"r": run}).scalar_one()
        lines.append(f"  {layer}: run {run} rows written {rows}; rows now {now}; newer runs of this layer not undone {newer}")
        if layer == "paragraphs":
            # case_current rows still pointing at this run (removed by the undo, or moved back for a changed decision)
            if {k: v for k, v in now.items() if k != "case_current"} != {k: v for k, v in rows.items() if k != "case_current"}:
                stops.append(f"{layer} run {run}: rows now differ from the rows written")
        elif now != rows:
            stops.append(f"{layer} run {run}: rows now {now} differ from the rows written {rows}")
        if newer:
            stops.append(f"{layer} run {run}: a newer run of this layer exists; undo that one first")
        total += sum(v for k, v in now.items() if k != "case_current")
    conn.rollback()
    return lines, stops, total


def undo_apply(conn: Connection, record: dict, expect_total: int) -> list[str]:
    """Delete the intake's runs, newest layer first, in ONE transaction. Dependants are checked right before each run."""
    lines, stops, total = undo_check(conn, record)
    if stops:
        raise StopIntake("; ".join(stops))
    if total != expect_total:
        raise StopIntake(f"{total} rows to delete, expected {expect_total}")
    out = []
    with conn.begin():
        for item in reversed(record["runs"]):
            layer, run, rows = item["layer"], item["run_id"], item["rows"]
            for q in _DEPENDANTS.get(layer, []):
                n = conn.execute(text(q), {"r": run}).scalar_one()
                if n:
                    raise StopIntake(f"{layer} run {run}: {n} rows of other runs still point at it ({q.split('FROM')[1].split()[0]}). Rolled back.")
            if layer == "paragraphs":
                chunks.undo_run(conn, run)
            elif layer == "details":
                details.undo_run(conn, run)
            elif layer == "outcome":
                outcomes.undo_run(conn, run)
            elif layer == "outcome_readings":
                readings.undo_run(conn, run)
            elif layer == "citations":
                cites.undo_run(conn, run, rows)
            elif layer == "links":
                links.undo_run(conn, run, rows["case_citation_resolutions"])
            elif layer == "pinpoints":
                pins.undo_run(conn, run, rows["case_citation_pinpoints"])
            elif layer == "law_references":
                laws.undo_run(conn, run, rows["statute_refs"])
            elif layer == "tags":
                tags.undo_run(conn, run, rows)
            out.append(f"  undone: {layer} run {run} {rows}")
    return out
