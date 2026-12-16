"""Read, plan, write and undo a run of keyword tags in ingest_v2 (insert-only; the only deletes are the undo of a run's own rows).

Daniel, 9 Dec 2026: a large nested keyword tag system as the last extraction step of pipeline v3; each occurrence stored on
its own with its location. The tagger (backend/ingest_v2/tags.py) and its vocabulary (backend/ingest_v2/tag_vocab/) are called
exactly as scripts/ingest_v2_tags_offline.py calls them. Five new tables, defined in tag_schema.sql (new, empty, applied by
hand after Daniel's typed yes).

Two steps, so the tagger runs once (same shape as citation_store.py):
1. plan: read each decision (public.cases, SELECT only), tag it, and write the vocabulary (first line) and one line per
   decision to a plan file (jsonl.gz) with its SHA-256. Counts, samples and the fingerprint come from that file.
2. write: read the plan file back, check the SHA-256 and fingerprint, check each decision's stored version was made from
   the same text, and insert in ONE transaction.

Nothing in the site imports this module. It never writes to public.*.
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

from backend.ingest_v2.citation_store import current_versions, file_sha256, paragraph_of, paragraph_spans, record_line
from backend.ingest_v2.runlib import sha256_text

SCHEMA = "ingest_v2"
TABLES = ("tag_runs", "tag_topics", "tag_spellings", "tag_decisions", "tag_hits")
SCOPE = ("FC", "FCA", "SCC")
# a hit in the plan file: a list, to keep the file small
HIT_FIELDS = ("hit_seq", "paragraph_number", "para_offset", "part_kind", "in_heading", "heading_index", "offset_start",
              "offset_end", "surface", "spelling_id", "topic_key", "lang", "context")
PLAN_VERSION = 1

__all__ = ["file_sha256"]


# ---- vocabulary snapshot ------------------------------------------------------------------------------------------

def vocab_sha256() -> str:
    """SHA-256 over tag_vocab.py and every vocabulary file, in name order, so a run records exactly which lists it used."""
    from backend.ingest_v2 import tag_vocab

    h = hashlib.sha256()
    root = Path(tag_vocab.VOCAB_DIR)
    files = [Path(tag_vocab.__file__)] + sorted(q for q in root.rglob("*") if q.is_file())
    for p in files:
        h.update((p.name if p.parent == Path(tag_vocab.__file__).parent else p.relative_to(root).as_posix()).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def vocab_record(vocab) -> dict:
    topics = [{"topic_key": t.id, "name": t.name, "name_fr": (t.fr_names or [None])[0], "parent_key": t.parent, "tree": t.tree,
               "tree_name": t.tree_name, "level": t.level, "path": t.path, "flags": sorted(t.flags), "notes": t.notes, "also_under": list(t.also), "related": list(t.related)}
              for t in vocab.topics.values()]
    spellings = [{"spelling_id": i, "spelling": s.text, "topic_key": s.topic, "lang": s.lang, "mode": s.mode, "origin": s.origin,
                  "flags": sorted(s.flags)} for i, s in enumerate(vocab.spellings)]
    return {"kind": "vocabulary", "plan_version": PLAN_VERSION, "vocab_version": vocab.version, "vocab_sha256": vocab_sha256(),
            "topics": topics, "spellings": spellings}


# ---- reading one decision -----------------------------------------------------------------------------------------

_MATCHER = None


def _matcher():
    global _MATCHER
    if _MATCHER is None:
        from backend.ingest_v2.tags import Matcher

        _MATCHER = Matcher()
    return _MATCHER


def read_decision(case_id: int, court: str, citation: str | None, language: str | None, full_text: str) -> dict:
    """The plan record of one decision. One bad decision must not stop a run: an exception becomes read_status 'failed'."""
    from backend.ingest_v2.tags import tag_decision

    rec = {"kind": "decision", "case_id": int(case_id), "court": court, "citation": citation, "source_sha256": sha256_text(full_text),
           "source_length": len(full_text), "read_status": "read", "error": None, "hits": []}
    try:
        hits = tag_decision(full_text, court, language, matcher=_matcher())
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        rec["read_status"] = "failed"
        rec["error"] = repr(exc)[:500]
        return rec
    for seq, h in enumerate(sorted(hits, key=lambda x: x.start)):
        rec["hits"].append([seq, h.paragraph_number, h.para_start, h.part_kind, h.in_heading, h.heading_index, h.start, h.end,
                            h.surface, h.spelling, h.topic, h.lang, h.context])
    return rec


def read_batch(items: list[tuple]) -> list[dict]:
    """For a worker process: [(id, court, citation, language, full_text)] -> plan records, same order."""
    return [read_decision(*it) for it in items]


def hit_dict(h: list) -> dict:
    return dict(zip(HIT_FIELDS, h))


# ---- the plan file ------------------------------------------------------------------------------------------------

class PlanWriter:
    """Writes records (one line each) and keeps the fingerprint (SHA-256 over the lines in order). Gzip with a fixed header
    time so the same records always give the same file."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._raw = open(self.path, "wb")
        self._gz = gzip.GzipFile(filename="", mode="wb", fileobj=self._raw, mtime=0)
        self._h = hashlib.sha256()

    def add(self, rec: dict) -> None:
        line = (record_line(rec) + "\n").encode("utf-8")
        self._h.update(line)
        self._gz.write(line)

    def close(self) -> str:
        self._gz.close()
        self._raw.close()
        return self._h.hexdigest()


def read_plan(path: str | Path) -> Iterator[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def plan_vocab(path: str | Path) -> dict:
    vocab = next(read_plan(path))
    if vocab.get("kind") != "vocabulary":
        raise SystemExit("plan file does not start with the vocabulary line")
    return vocab


def plan_records(path: str | Path) -> Iterator[dict]:
    """The decision lines of a plan file, streamed (the vocabulary line skipped)."""
    for rec in read_plan(path):
        if rec.get("kind") != "vocabulary":
            yield rec


def plan_fingerprint(path: str | Path) -> str:
    h = hashlib.sha256()
    with gzip.open(path, "rb") as f:
        for line in f:
            if line.strip():
                h.update(line)
    return h.hexdigest()


class Tally:
    """Counts, samples and checks over the records, in one pass."""

    def __init__(self, vocab: dict, seed: str = "tags-v4-2026-12-09", sample: int = 20):
        self.seed, self.n_sample = seed, sample
        self.topics = {t["topic_key"]: t for t in vocab["topics"]}
        self.spellings = vocab["spellings"]
        self.decisions = 0
        self.by_court: Counter = Counter()
        self.hits = 0
        self.by_tree: Counter = Counter()
        self.by_lang: Counter = Counter()
        self.by_part: Counter = Counter()
        self.by_origin: Counter = Counter()
        self.by_context: Counter = Counter()
        self.flagged: Counter = Counter()
        self.topic_decisions: Counter = Counter()
        self.topic_hits: Counter = Counter()
        self.outside_paragraphs = 0
        self.failed: list[tuple[int, str]] = []
        self.no_hits = 0
        self.ids: list[int] = []
        self.per_decision: list[int] = []
        self._largest: list[tuple[int, int]] = []
        self._random: list[tuple[str, tuple]] = []
        self.first: tuple | None = None
        self.last: tuple | None = None
        self.min_row: tuple | None = None   # shortest surface
        self.max_row: tuple | None = None   # longest surface

    def add(self, rec: dict) -> None:
        cid = rec["case_id"]
        self.decisions += 1
        self.ids.append(cid)
        self.by_court[rec["court"]] += 1
        if rec["read_status"] == "failed":
            self.failed.append((cid, rec["error"] or ""))
        n = len(rec["hits"])
        self.per_decision.append(n)
        if not n and rec["read_status"] == "read":
            self.no_hits += 1
        self.hits += n
        self._largest.append((n, cid))
        if len(self._largest) > 400:
            self._largest = sorted(self._largest, key=lambda t: (-t[0], t[1]))[: self.n_sample]
        seen = set()
        for h in rec["hits"]:
            d = hit_dict(h)
            t = self.topics[d["topic_key"]]
            sp = self.spellings[d["spelling_id"]]
            self.by_tree[t["tree_name"]] += 1
            self.by_lang[d["lang"]] += 1
            self.by_part[d["part_kind"] or "none"] += 1
            self.by_origin[sp["origin"]] += 1
            self.by_context[d["context"] or "own_words"] += 1
            for f in set(t["flags"]) | set(sp["flags"]):
                self.flagged[f] += 1
            self.topic_hits[d["topic_key"]] += 1
            seen.add(d["topic_key"])
            if d["paragraph_number"] is None and d["para_offset"] is None:
                self.outside_paragraphs += 1
            tup = (cid, rec["court"], rec["citation"], d)
            key = hashlib.md5(f"{cid}:{d['hit_seq']}:{self.seed}".encode()).hexdigest()
            self._random.append((key, tup))
            if len(self._random) > 2000:
                self._random = sorted(self._random, key=lambda x: x[0])[: self.n_sample]
            if self.first is None:
                self.first = tup
            self.last = tup
            ln = len(d["surface"])
            if self.min_row is None or (ln, cid, d["hit_seq"]) < (len(self.min_row[3]["surface"]), self.min_row[0], self.min_row[3]["hit_seq"]):
                self.min_row = tup
            if self.max_row is None or (ln, -cid, -d["hit_seq"]) > (len(self.max_row[3]["surface"]), -self.max_row[0], -self.max_row[3]["hit_seq"]):
                self.max_row = tup
        self.topic_decisions.update(seen)

    def largest(self) -> list[tuple[int, int]]:
        return sorted(self._largest, key=lambda t: (-t[0], t[1]))[: self.n_sample]

    def random_rows(self) -> list[tuple]:
        return [t[1] for t in sorted(self._random, key=lambda t: t[0])[: self.n_sample]]

    def counts(self) -> dict:
        return {"decisions": self.decisions, "hits": self.hits, "by_tree": dict(sorted(self.by_tree.items())),
                "by_lang": dict(sorted(self.by_lang.items())), "by_part": dict(sorted(self.by_part.items())),
                "by_origin": dict(sorted(self.by_origin.items())),
                "by_context": dict(sorted(self.by_context.items())), "flagged": dict(sorted(self.flagged.items())),
                "topics_found": len(self.topic_decisions), "failed_decisions": len(self.failed),
                "decisions_with_no_hits": self.no_hits, "by_court": dict(sorted(self.by_court.items()))}


def brief(d: dict) -> str:
    return (f"seq {d['hit_seq']} | p{d['paragraph_number']} | {d['part_kind']} | {d['offset_start']}-{d['offset_end']} | "
            f"{d['surface'][:80]!r} | {d['topic_key']} | {d['lang']} | {d['context'] or 'own words'}")


def report_lines(tally: Tally, plan_path: str, plan_sha: str, fingerprint: str, versions: str) -> list[str]:
    c = tally.counts()
    pd = sorted(tally.per_decision)
    med = pd[len(pd) // 2] if pd else 0
    out = [
        versions,
        f"plan file {Path(plan_path).name} sha256 {plan_sha}",
        f"plan fingerprint (sha256 over the lines) {fingerprint}",
        f"vocabulary: {len(tally.topics)} topics, {len(tally.spellings)} spellings (rows to write in tag_topics and tag_spellings)",
        f"decisions read: {c['decisions']} by court {c['by_court']}",
        f"PREDICTED hits to write (tag_hits): {c['hits']}",
        f"  by tree: {c['by_tree']}",
        f"  by language: {c['by_lang']}; by part of the decision: {c['by_part']}; by spelling origin: {c['by_origin']}",
        f"  by context (case name, citation and law title hits are kept and marked): {c['by_context']}",
        f"  hits on broad or ambiguous vocabulary: {c['flagged']}; outside the tagger's paragraphs: {tally.outside_paragraphs}",
        f"hits per decision: min {pd[0] if pd else 0}, median {med}, max {pd[-1] if pd else 0}; topics found at least once {c['topics_found']} of {len(tally.topics)}",
        f"decisions with no hits: {c['decisions_with_no_hits']}; decisions the tagger failed on: {c['failed_decisions']}",
    ]
    if tally.failed:
        out.append("FAILED decisions (first 20): " + "; ".join(f"{i}: {e[:120]}" for i, e in tally.failed[:20]))
    n = max(tally.decisions, 1)
    out.append("\nTopics in more than a third of decisions (candidates for broad.list):")
    out += [f"  {k}: {v} decisions{' [broad]' if 'broad' in tally.topics[k]['flags'] else ''}" for k, v in tally.topic_decisions.most_common() if v > n / 3]
    out.append("\n40 most common topics (decisions, hits):")
    out += [f"  {v:7d} {tally.topic_hits[k]:9d}  {tally.topics[k]['path']}" for k, v in tally.topic_decisions.most_common(40)]
    out.append("\n20 largest decisions (most hits):")
    out += [f"  id {i}: {k} hits" for k, i in tally.largest()]
    out.append("\n20 random rows (fixed order by md5 of decision id, hit, seed):")
    out += [f"  id {cid} | {court} | {cit} | " + brief(d) for cid, court, cit, d in tally.random_rows()]
    out.append("\nfirst and last row:")
    out += [f"  id {t[0]} | {t[1]} | {t[2]} | " + brief(t[3]) for t in (tally.first, tally.last) if t]
    out.append("\nshortest and longest matched words (min and max row):")
    out += [f"  id {t[0]} | {t[1]} | {t[2]} | " + brief(t[3]) for t in (tally.min_row, tally.max_row) if t]
    if tally.ids:
        out.append(f"\nlowest and highest decision id: {min(tally.ids)}, {max(tally.ids)}")
    return out


# ---- the database side --------------------------------------------------------------------------------------------

def tables_exist(conn: Connection) -> list[str]:
    return [r[0] for r in conn.execute(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema = :s AND table_name = ANY(:t) ORDER BY 1"),
        {"s": SCHEMA, "t": list(TABLES)})]


def tables_ready(conn: Connection) -> list[str]:
    have = {r[0] for r in conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'ingest_v2'"))}
    return sorted((set(TABLES) | {"case_current", "case_versions", "paragraphs", "runs"}) - have)


class Resolved:
    def __init__(self):
        self.version: dict[int, int] = {}
        self.paragraph: dict[tuple[int, int], int | None] = {}
        self.no_version: list[int] = []
        self.no_version_hits = 0
        self.court_mismatch: list[int] = []
        self.source_mismatch: list[int] = []
        self.case_runs: set[int] = set()
        self.in_paragraph = 0
        self.outside = 0
        self.written_decisions = 0
        self.written_hits = 0
        self.lines: list[str] = []


def resolve_into(res: Resolved, conn: Connection, records: list[dict], keep: bool = True, lookup=None) -> None:
    """Read-only. For one batch of planned decisions: the stored version each points at and the stored paragraph of each hit.
    keep=False only counts (the whole library's paragraph map would not fit in memory). lookup: see citation_store.DatabaseLookup."""
    by_id = {r["case_id"]: r for r in records}
    ids = sorted(by_id)
    cur = lookup.current_versions(conn, ids) if lookup else current_versions(conn, ids)
    vids = [cur[c][0] for c in ids if c in cur]
    spans = (lookup.paragraph_spans(conn, vids) if lookup else paragraph_spans(conn, vids)) if cur else {}
    for c in ids:
        rec = by_id[c]
        if c not in cur:
            res.no_version.append(c)
            res.no_version_hits += len(rec["hits"])
            continue
        vid, court, sha, ln, run = cur[c]
        if court != rec["court"]:
            res.court_mismatch.append(c)
        if sha != rec["source_sha256"] or ln != rec["source_length"]:
            res.source_mismatch.append(c)
            continue
        res.case_runs.add(run)
        if keep:
            res.version[c] = vid
        res.written_decisions += 1
        res.written_hits += len(rec["hits"])
        for h in rec["hits"]:
            p = paragraph_of(spans.get(vid), h[6], h[7])
            if keep:
                res.paragraph[(c, h[0])] = p
            if p is None:
                res.outside += 1
            else:
                res.in_paragraph += 1


def finish_lines(res: Resolved, planned: int) -> None:
    res.lines = [
        f"  decisions in the plan {planned}; with a current stored version made from the same text {res.written_decisions}; "
        f"WITHOUT any version {len(res.no_version)} ({res.no_version_hits} hits, not written by this run); "
        f"version made from DIFFERENT text {len(res.source_mismatch)}",
        f"  decision versions come from decision runs {sorted(res.case_runs)}; court differs from the plan on {len(res.court_mismatch)} decisions",
        f"  hits to write {res.written_hits}: inside a stored paragraph {res.in_paragraph}, outside every stored paragraph {res.outside}",
    ]


def batches(records: Iterable[dict], size: int = 400) -> Iterator[list[dict]]:
    b: list[dict] = []
    for r in records:
        if r.get("kind") == "vocabulary":
            continue
        b.append(r)
        if len(b) >= size:
            yield b
            b = []
    if b:
        yield b


def resolve(conn: Connection, records: Iterable[dict], keep: bool = False, lookup=None) -> Resolved:
    """Read-only, streaming over the records in batches."""
    res = Resolved()
    n = 0
    for b in batches(records):
        n += len(b)
        resolve_into(res, conn, b, keep=keep, lookup=lookup)
    finish_lines(res, n)
    return res


def resolve_problems(res: Resolved) -> list[str]:
    out = []
    if res.court_mismatch:
        out.append(f"{len(res.court_mismatch)} decisions whose stored version has another court (first: {res.court_mismatch[:5]})")
    if res.source_mismatch:
        out.append(f"{len(res.source_mismatch)} decisions whose stored version was made from different text (first: {res.source_mismatch[:5]}); re-plan")
    return out


_TOPIC_INSERT = text(
    f"INSERT INTO {SCHEMA}.tag_topics (run_id, topic_key, name, name_fr, parent_key, tree, tree_name, level, path, flags, notes, also_under, related) "
    "VALUES (:run_id, :topic_key, :name, :name_fr, :parent_key, :tree, :tree_name, :level, :path, :flags, CAST(:notes AS jsonb), :also_under, :related)")
_SPELL_INSERT = text(
    f"INSERT INTO {SCHEMA}.tag_spellings (run_id, spelling_id, spelling, topic_key, lang, mode, origin, flags) "
    "VALUES (:run_id, :spelling_id, :spelling, :topic_key, :lang, :mode, :origin, :flags)")
_DEC_INSERT = text(
    f"INSERT INTO {SCHEMA}.tag_decisions (run_id, source_case_id, case_version_id, court, citation, source_sha256, source_length, "
    "read_status, error, hits_found, topics_found) VALUES (:run_id, :source_case_id, :case_version_id, :court, :citation, :source_sha256, "
    ":source_length, :read_status, :error, :hits_found, :topics_found)")
_HIT_INSERT = text(
    f"INSERT INTO {SCHEMA}.tag_hits (run_id, source_case_id, case_version_id, hit_seq, paragraph_index, paragraph_number, para_offset, "
    "part_kind, in_heading, heading_index, offset_start, offset_end, surface, spelling_id, topic_key, lang, context) VALUES (:run_id, "
    ":source_case_id, :case_version_id, :hit_seq, :paragraph_index, :paragraph_number, :para_offset, :part_kind, :in_heading, :heading_index, "
    ":offset_start, :offset_end, :surface, :spelling_id, :topic_key, :lang, :context)")


def insert_run_and_rows(conn: Connection, vocab: dict, records: Iterable[dict], res: Resolved, tally: Tally, *, code_commit: str,
                        source: str, scope: str, note: str | None, tagger_version: str, tagger_sha: str, chunker_version: str,
                        chunk: int = 5000) -> dict:
    """INSERT only, in the caller's transaction: run row, the vocabulary, then decisions and hits. Nothing is updated."""
    predicted = {"tag_topics": len(vocab["topics"]), "tag_spellings": len(vocab["spellings"]),
                 "tag_decisions": res.written_decisions, "tag_hits": res.written_hits}
    counts = {**tally.counts(), "not_written_no_version_decisions": len(res.no_version)}
    run_id = conn.execute(text(
        f"INSERT INTO {SCHEMA}.tag_runs (finished_at, state, code_commit, tagger_version, tagger_sha256, vocab_version, vocab_sha256, "
        "chunker_version, case_run_id, source, scope, note, decisions_planned, hits_planned, counts, rows_written) VALUES (now(), 'finished', "
        ":commit, :tv, :tsha, :vv, :vsha, :chunker, :case_run, :source, :scope, :note, :dp, :hp, CAST(:counts AS jsonb), CAST(:rows AS jsonb)) "
        "RETURNING run_id"),
        {"commit": code_commit, "tv": tagger_version, "tsha": tagger_sha, "vv": vocab["vocab_version"], "vsha": vocab["vocab_sha256"],
         "chunker": chunker_version, "case_run": max(res.case_runs) if res.case_runs else None, "source": source, "scope": scope,
         "note": note, "dp": tally.decisions, "hp": tally.hits, "counts": json.dumps(counts, sort_keys=True),
         "rows": json.dumps(predicted, sort_keys=True)}).scalar_one()
    for i in range(0, len(vocab["topics"]), chunk):
        conn.execute(_TOPIC_INSERT, [{**t, "run_id": run_id, "notes": json.dumps(t["notes"], sort_keys=True), "also_under": t.get("also_under", []), "related": t.get("related", [])} for t in vocab["topics"][i:i + chunk]])
    for i in range(0, len(vocab["spellings"]), chunk):
        conn.execute(_SPELL_INSERT, [{**s, "run_id": run_id} for s in vocab["spellings"][i:i + chunk]])
    dec_b: list[dict] = []
    hit_b: list[dict] = []

    def flush(force: bool = False) -> None:
        for stmt, b in ((_DEC_INSERT, dec_b), (_HIT_INSERT, hit_b)):
            if b and (force or len(b) >= chunk):
                conn.execute(stmt, b)
                b.clear()

    for batch in batches(records):
        local = Resolved()
        resolve_into(local, conn, batch, keep=True)
        for rec in batch:
            c = rec["case_id"]
            vid = local.version.get(c)
            if vid is None:
                continue
            dec_b.append({"run_id": run_id, "source_case_id": c, "case_version_id": vid, "court": rec["court"], "citation": rec["citation"],
                          "source_sha256": rec["source_sha256"], "source_length": rec["source_length"], "read_status": rec["read_status"],
                          "error": rec["error"], "hits_found": len(rec["hits"]), "topics_found": len({h[10] for h in rec["hits"]})})
            for h in rec["hits"]:
                d = hit_dict(h)
                d.update(run_id=run_id, source_case_id=c, case_version_id=vid, paragraph_index=local.paragraph[(c, h[0])],
                         in_heading=bool(d["in_heading"]))
                hit_b.append(d)
            flush()
    flush(force=True)
    return {"run_id": run_id, "predicted": predicted}


def run_counts(conn: Connection, run_id: int) -> dict[str, int]:
    return {t: conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.{t} WHERE run_id = :r"), {"r": run_id}).scalar_one()
            for t in ("tag_topics", "tag_spellings", "tag_decisions", "tag_hits")}


# ---- undo ---------------------------------------------------------------------------------------------------------

def undo_plan(conn: Connection, run_id: int) -> dict:
    """Read only. {'stop': reason or None, 'rows': {table: n}, 'text': report}."""
    row = conn.execute(text(f"SELECT state, rows_written FROM {SCHEMA}.tag_runs WHERE run_id = :r"), {"r": run_id}).one_or_none()
    if row is None:
        return {"stop": f"run {run_id} does not exist", "rows": {}, "text": ""}
    state, written = row
    rows = run_counts(conn, run_id)
    newer = [r[0] for r in conn.execute(text(f"SELECT run_id FROM {SCHEMA}.tag_runs WHERE run_id > :r AND state <> 'undone' ORDER BY 1"), {"r": run_id})]
    fks = sorted(f"{a} -> {b}" for a, b in conn.execute(text(
        "SELECT c.conrelid::regclass::text, c.confrelid::regclass::text FROM pg_constraint c WHERE c.contype = 'f' AND c.confrelid IN "
        "('ingest_v2.tag_runs'::regclass, 'ingest_v2.tag_topics'::regclass, 'ingest_v2.tag_spellings'::regclass, "
        "'ingest_v2.tag_decisions'::regclass, 'ingest_v2.tag_hits'::regclass)")))
    allowed = {f"ingest_v2.{t} -> ingest_v2.tag_runs" for t in ("tag_topics", "tag_spellings", "tag_decisions", "tag_hits")}
    allowed |= {"ingest_v2.tag_spellings -> ingest_v2.tag_topics", "ingest_v2.tag_hits -> ingest_v2.tag_spellings"}
    stop = None
    if state == "undone":
        stop = "that run is already undone"
    elif newer:
        stop = f"newer runs that are not undone exist ({newer}); only the newest can be undone"
    elif set(fks) - allowed:
        stop = f"unexpected foreign keys point at the tag tables: {fks}"
    elif rows != (written or {}):
        stop = f"the run says it wrote {written} but the tables hold {rows}"
    txt = (f"run {run_id}: state {state}; rows written {written}; rows now {rows}\n"
           f"foreign keys pointing at the tag tables: {fks or 'none'}; newer runs not undone: {newer or 'none'}")
    return {"stop": stop, "rows": rows, "text": txt}


def undo_run(conn: Connection, run_id: int, expect: dict[str, int]) -> dict:
    """In the caller's transaction: delete the run's rows (counts must equal expect) and mark the run undone."""
    deleted = {}
    for t in ("tag_hits", "tag_decisions", "tag_spellings", "tag_topics"):
        deleted[t] = conn.execute(text(f"DELETE FROM {SCHEMA}.{t} WHERE run_id = :r"), {"r": run_id}).rowcount
    if deleted != expect:
        raise SystemExit(f"STOP: deleted {deleted}, expected {expect}. Rolled back, nothing kept.")
    conn.execute(text(f"UPDATE {SCHEMA}.tag_runs SET state = 'undone' WHERE run_id = :r"), {"r": run_id})
    left = run_counts(conn, run_id)
    if any(left.values()):
        raise SystemExit("STOP: rows of the run are left. Rolled back, nothing kept.")
    return {"deleted": deleted, "left": left}
