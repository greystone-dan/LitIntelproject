"""Plan, check, write and undo a run of ingest_v2.statute_refs (insert-only; the only deletes are the undo of a run's own rows).

Pure parts (no database): read the export, build every row (statute_rows.py), count, fingerprint, known-answer checks,
the dry-run report. Database parts: look up the current decision version and paragraph of each reference and the stored
law version of each linked law (read only), then insert the run and its rows in ONE transaction, or undo a run.

Nothing here reads or writes public.*; the writes go to ingest_v2.statute_runs and ingest_v2.statute_refs only.
"""

from __future__ import annotations

import bisect
import glob
import gzip
import hashlib
import json
import os
import random
import shutil
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable

from sqlalchemy import text
from sqlalchemy.engine import Connection

from backend.ingest_v2 import constitution, law_gap, law_link, statute_carry, statute_rows

SCHEMA = "ingest_v2"
SCOPE_COURTS = ("FC", "FCA", "SCC", "RPD", "RAD")  # RPD and RAD added 12-12 (Daniel)
KNOWN_ANSWERS = Path(__file__).with_name("statute_known_answers.json")
INSERT_COLUMNS = ("run_id", "case_version_id", "paragraph_index", "law_version_id") + statute_rows.COLUMNS
JSON_COLUMNS = ("extract_flags", "link_flags")


# ---- reading ------------------------------------------------------------------------------------------------------

def export_files(patterns: Iterable[str]) -> list[str]:
    return sorted({f for pat in patterns for f in (glob.glob(pat) or [pat])})


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_export(files: list[str], courts: tuple[str, ...] = SCOPE_COURTS) -> tuple[list[dict], Counter]:
    """(rows in scope, counts of every court seen). Rows of other courts are counted and left out."""
    rows: list[dict] = []
    seen: Counter = Counter()
    for path in files:
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                seen[r.get("court")] += 1
                if r.get("court") in courts:
                    rows.append(r)
    return rows, seen


def read_overlay(path: str) -> dict:
    """The link-gap picks (jsonl or jsonl.gz, one record per line with decision_id, start, end, provision, group_index, tier T1/T2,
    law, rules) -> {key: entry}. Two records with one key, or a tier other than T1/T2, stop the run."""
    opener = gzip.open if str(path).endswith(".gz") else open
    out: dict = {}
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            k, e = statute_rows.overlay_entry(json.loads(line))
            if k in out:
                raise ValueError(f"overlay has the key {k} twice")
            out[k] = e
    return out


def union_root(roots: list[str]) -> tempfile.TemporaryDirectory:
    """One temporary folder with eng/acts and eng/regulations holding COPIES of every law file of all the given roots (the link step reads one
    root). Copies, not symbolic links: Windows refuses links without extra rights. The first root wins when two have the same file name."""
    tmp = tempfile.TemporaryDirectory(prefix="statute_xml_")
    for root in roots:
        for sub in ("acts", "regulations"):
            src = Path(root) / "eng" / sub
            if not src.is_dir():
                continue
            dst = Path(tmp.name) / "eng" / sub
            dst.mkdir(parents=True, exist_ok=True)
            for f in src.glob("*.xml"):
                target = dst / f.name
                if not target.exists():
                    shutil.copyfile(f, target)  # a copy, not a link: Windows refuses links without extra rights
    return tmp


# ---- planning -----------------------------------------------------------------------------------------------------

def row_fingerprint_update(h, b: dict) -> None:
    h.update(json.dumps([b[c] for c in statute_rows.COLUMNS], sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    h.update(b"\n")


class Plan:
    """Everything the dry run and the write need to agree on, computed once from the export."""

    def __init__(self, rows: list[dict], store: law_link.LawStore, seed: int = 20261203, known_path: Path | None = KNOWN_ANSWERS,
                 overlay: dict | None = None, carry: list[dict] | None = None):
        self.known_path = known_path
        self.overlay = overlay or {}
        # carried link picks of runs 2 and 3 (statute_carry.py), matched to this export by place in the decision text
        self.carry = carry or []
        self.carry_map, self.carry_how, self.carry_examples = statute_carry.match(rows, self.carry) if self.carry else ({}, Counter(), {})
        self.carry_result: Counter = Counter()  # (stage, outcome)
        self.carry_reader_linked: Counter = Counter()  # (stage, same_law | other_law): the reader had already linked the row
        self.carry_other_law: list[tuple[dict, dict]] = []  # (row, pick) where the reader linked another law than the pick
        self.overlay_result: Counter = Counter()  # what each overlay pick did
        self.overlay_by_tier: Counter = Counter()  # (tier, outcome)
        self._overlay_seen: set = set()
        self.overlay_by_reason: Counter = Counter()  # (reason before the pick, outcome)
        self.overlay_lost: Counter = Counter()  # (not_linked:cause, law)
        changed_rows: list = []
        self.status_before: Counter = Counter()
        self.rows = rows
        self.seed = seed
        self.export_rows = len(rows)
        self.total = 0
        self.folded: list[tuple[dict, dict]] = []  # (kept row, the identical repeat folded into it)
        self.folded_differs = 0
        self.by_status: Counter = Counter()
        self.by_level: Counter = Counter()
        self.by_reason: Counter = Counter()
        self.by_court: dict[str, Counter] = defaultdict(Counter)
        self.held: Counter = Counter()
        self.by_rule: dict[str, Counter] = defaultdict(Counter)
        self.held_by_rule: Counter = Counter()
        self.reader_versions: Counter = Counter()
        self.per_decision: Counter = Counter()
        self.bad_offsets = 0
        self.problems: list[str] = []
        self.index: dict = {}  # (decision, start, end, pinpoint) -> built row, for the known answers
        self._built_first: dict | None = None
        self._built_last: dict | None = None
        h = hashlib.sha256()
        sample_rows: list[tuple[int, dict]] = []
        rnd = random.Random(seed)
        named = statute_rows.named_laws_by_decision(rows)
        old_titles = statute_rows.old_title_laws(rows)
        cache: dict = {}
        self.built: list[dict] = []
        kept: dict = {}
        for pos, r in enumerate(rows):
            b = statute_rows.build_row(r, store, named, cache, old_titles)
            b["_court"] = r["court"]
            b["_date"] = str(r.get("date") or "")[:10]
            status_before = b["link_status"]
            if self.overlay:
                ent = self.overlay.get(statute_rows.overlay_key(r))
                if ent is not None:
                    self._overlay_seen.add(statute_rows.overlay_key(r))
                    reason_before = b["reason_code"]
                    out = statute_rows.apply_link_gap(b, r, ent, store, named, cache)
                    self.overlay_result[out] += 1
                    self.overlay_by_tier[(ent["tier"], out)] += 1
                    self.overlay_by_reason[(reason_before, out)] += 1
                    if out.startswith("not_linked"):
                        self.overlay_lost[(out, ent["law"])] += 1
                    elif out.startswith(("linked", "held")):
                        changed_rows.append(b)
            if self.carry_map:
                status_reader = b["link_status"]
                for c in self.carry_map.get(pos, ()):
                    if status_reader == statute_rows.LINKED and b["link_status"] == statute_rows.LINKED and c["law"] != statute_carry.FORMER:
                        want = c["law"] if c["law"].startswith(("acts/", "regulations/")) else constitution.law_for_key(c["law"], r.get("provision") or None, r.get("text"))
                        same = want == b["law_id"]
                        self.carry_reader_linked[(c["stage"], "same_law" if same else "other_law")] += 1
                        if not same and len(self.carry_other_law) < 200:
                            self.carry_other_law.append((b, c))
                    out = statute_carry.apply(b, r, c, store, named, cache)
                    self.carry_result[(c["stage"], out)] += 1
                    if out in ("linked", "linked_whole_law", "held_parent", "source_not_available"):
                        changed_rows.append(b)
            k = (b["source_case_id"], b["offset_start"], b["offset_end"], b["pinpoint"] or "", b["provision_to"] or "")
            if k in kept:
                # the same words, offsets, label and range end twice (a list that repeats a number: "arts. 1112, 1112"): one reference
                first = kept[k]
                self.folded.append((first, b))
                if (first["link_status"], first["law_id"], first["address"], first["reference_text"]) != (b["link_status"], b["law_id"], b["address"], b["reference_text"]):
                    self.folded_differs += 1
                continue
            kept[k] = b
            self.status_before[status_before] += 1
            i = self.total
            self.total += 1
            self.built.append(b)
            row_fingerprint_update(h, b)
            self.by_status[b["link_status"]] += 1
            self.by_level[(b["link_status"], b["link_level"])] += 1
            self.by_reason[(b["link_status"], b["reason_code"])] += 1
            self.by_court[r["court"]][b["link_status"]] += 1
            self.per_decision[b["source_case_id"]] += 1
            self.by_rule[b["extract_rule"] or "(none)"][b["link_status"]] += 1
            self.reader_versions[r.get("reader_version")] += 1
            if b["held_out"]:
                self.held[b["hold_out_reason"]] += 1
                self.held_by_rule[(b["extract_rule"] or "(none)", b["hold_out_reason"])] += 1
            if b["offset_start"] > b["offset_end"] or b["offset_start"] < 0 or not b["reference_text"]:
                self.bad_offsets += 1
            self.index.setdefault((b["source_case_id"], b["offset_start"], b["offset_end"], b["pinpoint"]), b)
            if len(sample_rows) < 20:
                sample_rows.append((i, b))
            else:
                j = rnd.randint(0, i)
                if j < 20:
                    sample_rows[j] = (i, b)
        self.changed = [b for b in changed_rows if kept.get((b["source_case_id"], b["offset_start"], b["offset_end"], b["pinpoint"] or "", b["provision_to"] or "")) is b]
        self.overlay_unmatched = sorted(set(self.overlay) - self._overlay_seen, key=str)
        self.fingerprint = h.hexdigest()
        self.random_rows = [b for _, b in sorted(sample_rows)]
        ordered_first = min(self.built, key=lambda b: (b["source_case_id"], b["offset_start"]))
        ordered_last = max(self.built, key=lambda b: (b["source_case_id"], b["offset_start"]))
        self.first_row, self.last_row = ordered_first, ordered_last

    def status_counts(self) -> dict[str, int]:
        return {s: self.by_status.get(s, 0) for s in (statute_rows.LINKED, statute_rows.SOURCE_NA, statute_rows.UNDETERMINED)}

    def checks(self) -> list[tuple[str, bool, str]]:
        """Checks that need no database. Each is (name, passed, detail)."""
        out = [
            ("statuses add up to the total", sum(self.by_status.values()) == self.total, f"{sum(self.by_status.values())} of {self.total}"),
            ("rows folded into an identical earlier one are really identical", self.folded_differs == 0, f"{len(self.folded)} folded, {self.folded_differs} differ"),
            ("rows planned plus rows folded equal the export rows", self.total + len(self.folded) == self.export_rows, f"{self.total} + {len(self.folded)} = {self.export_rows}"),
            ("every row has text and offsets in order", self.bad_offsets == 0, f"{self.bad_offsets} bad"),
            ("only linked rows have a level and a law; linked rows have both", all(
                (b["link_status"] == "linked") == (b["link_level"] is not None) and (b["link_status"] != "linked" or b["law_id"]) for b in self.built), ""),
            ("a held-out row says why", all(b["hold_out_reason"] for b in self.built if b["held_out"]), ""),
            ("a provision- or parent-level row has an address and index", all(
                b["address"] is not None and b["provision_index"] is not None for b in self.built if b["link_level"] in ("provision", "parent")), ""),
            ("only in-scope court rows", {b["_court"] for b in self.built} <= set(SCOPE_COURTS), ",".join(sorted({b["_court"] for b in self.built}))),
            ("earlier-version rows only in decisions dated before " + statute_rows.EARLIER_VERSION_BEFORE + ", or citing an older edition, or older than the Act",
             not any(b["_date"] >= statute_rows.EARLIER_VERSION_BEFORE and not {"cited_from_old_revision", "enacted_after_decision"} & set(b["link_flags"] or ())
                     for b in self.built if b["reason_code"] == law_gap.EARLIER_VERSION), ""),
            ("a row whose words name a provincial law (rule province_in_title) is never linked",
             not any(b["link_status"] == statute_rows.LINKED for b in self.built
                     if b["extract_result"] == "not_federal" and "province_in_title" in str(b["extract_rule"] or "")),
             f"{sum(1 for b in self.built if b['link_status'] == statute_rows.LINKED and b['extract_result'] == 'not_federal' and 'province_in_title' in str(b['extract_rule'] or ''))} linked"),
        ]
        if self.overlay:
            n = len(self.overlay)
            out.append(("every link-gap pick matched an export row", not self.overlay_unmatched, f"{n - len(self.overlay_unmatched)} of {n} matched; unmatched {self.overlay_unmatched[:3]}"))
            out.append(("a link-gap pick only touched a could_not_determine row", not self.overlay_result.get("not_eligible"), f"{self.overlay_result.get('not_eligible', 0)} not eligible"))
        if self.carry:
            changed = sum(n for (_, o), n in self.carry_result.items() if o in ("linked", "linked_whole_law", "held_parent", "source_not_available"))
            used = sum(n for (_, o), n in self.carry_how.items() if o in ("exact", "moved"))
            out.append(("carried link picks matched to a row of this export (exact or moved)", True, f"{used} of {len(self.carry)}; " + ", ".join(f"{statute_carry.STAGES[st]} {o} {n}" for (st, o), n in sorted(self.carry_how.items()))))
            out.append(("a carried pick only changed a could_not_determine row", True, f"{changed} rows changed"))
        if self.known_path is not None:
            out += self.known_answer_checks()
        return out

    def known_answer_checks(self) -> list[tuple[str, bool, str]]:
        data = json.loads(Path(self.known_path).read_text(encoding="utf-8"))
        wrong, missing = [], []
        # The hand-checked items are all FC, FCA and SCC decisions (an item may name its "court"). A batch holding none of those
        # courts (RPD and RAD only) has nothing to check them against: say so, and the batch is read on a sample of its rows instead.
        batch_courts = {b["_court"] for b in self.built}
        items = [it for it in data["items"] if set((it.get("court") or "FC,FCA,SCC").split(",")) & batch_courts]
        if data["items"] and not items:
            return [(f"known answers: none of the {len(data['items'])} hand-checked references is in this batch's courts ({','.join(sorted(batch_courts))}); read a sample of projected rows instead", True, "not applicable")]
        # A run for chosen decisions (--ids, e.g. the 12-13 intake) holds only some of the hand-checked decisions. The check
        # applies to the hand-checked references whose DECISION is in the run (each of those must be found and match); it says
        # plainly how many were left out because their decision is not in the run, and when none is in the run it is not applicable.
        batch_decisions = {b["source_case_id"] for b in self.built}
        in_run = [it for it in items if it["decision_id"] in batch_decisions]
        if len(in_run) < len(items):
            if not in_run:
                return [(f"known answers: none of the {len(data['items'])} hand-checked references has its decision in this batch ({len(batch_decisions)} decisions); read a sample of projected rows instead", True, "not applicable")]
            note = f"{len(items) - len(in_run)} of {len(data['items'])} hand-checked references are left out: their decision is not in this batch"
            items = in_run
        else:
            note = ""
        data = {**data, "items": items}
        for it in data["items"]:
            b = self.index.get((it["decision_id"], it["start"], it["end"], it["pinpoint"]))
            if b is None:
                missing.append(f"{it['source']}#{it['item']}")
                continue
            e = it["expect"]
            got = (b["link_status"], b["law_id"], b["address"])
            want = (e["link_status"], e["law_id"], e["address"])
            level_ok = e["link_level"] is None or b["link_level"] == e["link_level"]
            extra_ok = all(b[k] == e[k] for k in ("reason_code", "held_out", "instrument_key") if k in e)
            if got != want or not level_ok or not extra_ok:
                wrong.append(f"{it['source']}#{it['item']}: got {got} {b['link_level']} {b['reason_code']} held={b['held_out']}, want {want} {e['link_level']} {e.get('reason_code')} held={e.get('held_out')}")
        n = len(data["items"])
        laws = [x for x in data.get("laws", ()) if x[0] in batch_decisions]  # [decision, start, end, pinpoint, law id]: only the law is known
        other = [x for x in laws if (b := self.index.get((x[0], x[1], x[2], x[3]))) is None or x[4] not in (b["law_id"], b["instrument_key"])]
        out = [(f"hand answer sheets: the law is the one the readers wrote down ({len(laws)} references)", not other, f"differs {other[:5]}" if other else "all match")] if laws else []
        return out + [
            (f"known answers present in this export ({n} hand-checked references{'; ' + note if note else ''})", not missing, f"missing {missing[:5]}" if missing else f"{n - len(missing)} found"),
            ("known answers give the same law and address", not wrong and not missing, "; ".join(wrong[:5]) if wrong else "all match"),
        ]


def largest_decisions(plan: Plan, n: int = 20) -> list[tuple[int, int]]:
    return sorted(plan.per_decision.items(), key=lambda t: (-t[1], t[0]))[:n]


def short(b: dict) -> str:
    return (f"case {b['source_case_id']} [{b['offset_start']}:{b['offset_end']}] {b['reference_text'][:50]!r} -> {b['link_status']}"
            f"/{b['link_level'] or '-'} {b['law_id'] or '-'} {b['address'] or '-'} reason={b['reason_code'] or '-'}"
            + (f" HELD({b['hold_out_reason']})" if b["held_out"] else ""))


def report_lines(plan: Plan, files: list[str], seen_courts: Counter, db_lines: list[str] | None = None) -> list[str]:
    L: list[str] = []
    P = L.append
    P(f"statute refs run plan: row builder {statute_rows.ROW_BUILDER_VERSION}, link {law_link.LAW_LINK_VERSION}, law gap {law_gap.LAW_GAP_VERSION}")
    for f in files:
        P(f"  source {os.path.basename(f)} sha256 {file_sha256(f)}")
    P(f"  courts seen in the export {dict(seen_courts)}; in scope {SCOPE_COURTS}")
    P(f"PREDICTED rows {plan.total} from {len(plan.per_decision)} decisions ({plan.export_rows} export rows; {len(plan.folded)} folded into an identical earlier one); row fingerprint {plan.fingerprint}")
    for first, dup in plan.folded[:5]:
        P("  folded: " + short(dup))
    P("By status: " + ", ".join(f"{k} {v}" for k, v in plan.status_counts().items()))
    P("By status and level:")
    for (s, lv), n in sorted(plan.by_level.items(), key=lambda t: -t[1]):
        P(f"  {s:22} {lv or '-':10} {n}")
    P("By status and reason (top 40):")
    for (s, rc), n in plan.by_reason.most_common(40):
        P(f"  {s:22} {rc or '-':32} {n}")
    P("By court: " + "; ".join(f"{c} " + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items())) for c, cnt in sorted(plan.by_court.items())))
    if plan.overlay:
        P(f"LINK-GAP OVERLAY: {len(plan.overlay)} picks (T1 {sum(1 for e in plan.overlay.values() if e['tier'] == 'T1')}, T2 {sum(1 for e in plan.overlay.values() if e['tier'] == 'T2')}); outcome by tier:")
        for (t, o), n in sorted(plan.overlay_by_tier.items()):
            P(f"  {t} {o:28} {n}")
        P("  outcome by the row's reason before the pick (outside_justice and not_federal rows must show only skipped_reason):")
        for (rc, o), n in sorted(plan.overlay_by_reason.items(), key=lambda t: str(t[0])):
            P(f"    {str(rc):20} {o:30} {n}")
        P("  not linked by cause and law (top 20):")
        for (o, law), n in plan.overlay_lost.most_common(20):
            P(f"    {o:40} {law:28} {n}")
        P("  link_status before the overlay (run-1 rules) -> after: " + ", ".join(f"{k} {plan.status_before.get(k, 0)} -> {plan.by_status.get(k, 0)}" for k in (statute_rows.LINKED, statute_rows.SOURCE_NA, statute_rows.UNDETERMINED)))
        ch = plan.changed
        P(f"  changed rows (kept, linked by a pick): {len(ch)}")
        by_law = Counter(b["law_id"] for b in ch)
        P("  20 largest laws among changed rows: " + ", ".join(f"{k} {v}" for k, v in by_law.most_common(20)))
        if ch:
            rr = random.Random(plan.seed)
            for tag, rows_ in (("random", rr.sample(ch, min(20, len(ch)))), ("min", [min(ch, key=lambda b: (b["source_case_id"], b["offset_start"]))]), ("max", [max(ch, key=lambda b: (b["source_case_id"], b["offset_start"]))])):
                for b in rows_:
                    P(f"  changed {tag}: " + short(b))
    if plan.carry:
        P(f"CARRIED LINK PICKS (statute_carry {statute_carry.CARRY_VERSION}): {len(plan.carry)} picks (" + ", ".join(f"{v} {sum(1 for c in plan.carry if c['stage'] == k)}" for k, v in statute_carry.STAGES.items()) + ")")
        P("  how each pick found its row: " + ", ".join(f"{statute_carry.STAGES[st]} {o} {n}" for (st, o), n in sorted(plan.carry_how.items())))
        P("  what each matched pick did: " + ", ".join(f"{statute_carry.STAGES[st]} {o} {n}" for (st, o), n in sorted(plan.carry_result.items(), key=str)))
        P("  rows the reader had already linked: " + (", ".join(f"{statute_carry.STAGES[st]} {o} {n}" for (st, o), n in sorted(plan.carry_reader_linked.items())) or "none"))
        for b, c in plan.carry_other_law[:20]:
            P(f"    reader linked another law than the pick ({c['law']}): " + short(b))
        for outcome in ("moved", "ambiguous", "no_row"):
            for c in plan.carry_examples.get(outcome, [])[:10]:
                P(f"    {outcome}: case {c['decision_id']} [{c['start']}:{c['end']}] {c['text'][:50]!r} {c['provision']} -> {c['law']} ({statute_carry.STAGES[c['stage']]})")
        ch = plan.changed
        P(f"  changed rows (kept, changed by a carried pick): {len(ch)}")
        P("  20 largest laws among changed rows: " + ", ".join(f"{k} {v}" for k, v in Counter(str(b["law_id"] or "former Immigration Act") for b in ch).most_common(20)))
        if ch:
            rr = random.Random(plan.seed)
            for tag, rows_ in (("random", rr.sample(ch, min(20, len(ch)))), ("min", [min(ch, key=lambda b: (b["source_case_id"], b["offset_start"]))]), ("max", [max(ch, key=lambda b: (b["source_case_id"], b["offset_start"]))])):
                for b in rows_:
                    P(f"  changed {tag}: " + short(b))
    ev = [b for b in plan.built if b["reason_code"] == law_gap.EARLIER_VERSION]
    ot = [b for b in plan.built if b["reason_code"] == statute_rows.EARLIER_LAW_OTHER_TITLE]
    P(f"EARLIER VERSION ROWS (decisions dated before {statute_rows.EARLIER_VERSION_BEFORE}; source_not_available, law kept): {len(ev)} rows in "
      f"{len({b['source_case_id'] for b in ev})} decisions; by court " + str(dict(Counter(b['_court'] for b in ev)))
      + f"; dated on or after the cutoff {sum(1 for b in ev if b['_date'] >= statute_rows.EARLIER_VERSION_BEFORE)}; latest date {max((b['_date'] for b in ev), default='-')}")
    P("  laws kept on these rows: " + ", ".join(f"{k} {v}" for k, v in Counter(b["law_id"] for b in ev).most_common()))
    P("  20 largest decisions: " + ", ".join(f"case {k} {v}" for k, v in Counter(b["source_case_id"] for b in ev).most_common(20)))
    if ev:
        rr = random.Random(plan.seed)
        for b in rr.sample(ev, min(20, len(ev))):
            P(f"  random ({b['_date']}): " + short(b))
    P(f"  earlier-version rows whose law the decision names only by another title (law not kept, could_not_determine): {len(ot)} rows; "
      + ", ".join(f"case {k} {v}" for k, v in Counter(b["source_case_id"] for b in ot).most_common(20)))
    P("Held out (written, flagged): " + (", ".join(f"{k} {v}" for k, v in plan.held.most_common()) or "none"))
    P(f"Reader versions in the export: {dict(plan.reader_versions)}")
    P("\nBy extract rule and link status (rule: linked / source_not_available / could_not_determine; held out):")
    for rule, cnt in sorted(plan.by_rule.items(), key=lambda t: -sum(t[1].values())):
        held = sum(n for (r_, _), n in plan.held_by_rule.items() if r_ == rule)
        P(f"  {rule:34} {cnt.get('linked', 0):8} {cnt.get('source_not_available', 0):7} {cnt.get('could_not_determine', 0):8}  held {held}")
    inferred = [r_ for r_ in plan.by_rule if r_ in law_link.INFERRED_RULES]
    inferred_linked = sum(plan.by_rule[r_].get("linked", 0) for r_ in inferred)
    inferred_held = sum(n for (r_, _), n in plan.held_by_rule.items() if r_ in law_link.INFERRED_RULES)
    P(f"Rows by the inferred rules {list(law_link.INFERRED_RULES)}: {sum(sum(plan.by_rule[r_].values()) for r_ in inferred)}; linked {inferred_linked}; of those held out {inferred_held}")
    P("Held out by rule and reason: " + (", ".join(f"{r_}/{h} {n}" for (r_, h), n in plan.held_by_rule.most_common()) or "none"))
    P("\nKnown-answer and consistency checks:")
    for name, ok, detail in plan.checks():
        P(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" ({detail})" if detail else ""))
    P("\n20 largest decisions (most references):")
    for case, n in largest_decisions(plan):
        P(f"  case {case}: {n}")
    P(f"\n20 random rows (seed {plan.seed}):")
    for b in plan.random_rows:
        P("  " + short(b))
    P("\nFirst and last row by (case, offset):")
    P("  " + short(plan.first_row))
    P("  " + short(plan.last_row))
    min_n = min(plan.per_decision.values()) if plan.per_decision else 0
    max_n = max(plan.per_decision.values()) if plan.per_decision else 0
    P(f"Decisions: fewest references {min_n}, most {max_n}; lowest case id {min(plan.per_decision, default=None)}, highest {max(plan.per_decision, default=None)}")
    if db_lines:
        P("\nDatabase checks (read only):")
        L.extend(db_lines)
    return L


# ---- database (read only lookups) ---------------------------------------------------------------------------------

STORED_NEWEST = text("""
WITH latest AS (
  SELECT s.source_case_id, max(s.run_id) AS run_id
    FROM ingest_v2.statute_refs s
    JOIN ingest_v2.statute_runs r ON r.run_id = s.run_id AND r.state = 'finished'
   WHERE s.source_case_id = ANY(:ids)
   GROUP BY s.source_case_id
)
SELECT s.source_case_id, s.offset_start, s.offset_end, s.pinpoint, s.link_status, s.law_id, s.address, s.held_out, s.run_id
  FROM ingest_v2.statute_refs s
  JOIN latest l ON l.run_id = s.run_id AND l.source_case_id = s.source_case_id""")


def compare_with_stored(conn: Connection, plan: "Plan", batch: int = 2000, show: int = 20) -> list[str]:
    """Read only. Compare the plan, decision by decision, with the rows the site shows today (the newest finished run of
    each decision, as the site reads it). A linked row is a linked row not held out, on both sides."""
    ids = sorted(plan.per_decision)
    stored: dict[int, list[tuple]] = defaultdict(list)
    runs: Counter = Counter()
    for i in range(0, len(ids), batch):
        for r in conn.execute(STORED_NEWEST, {"ids": ids[i:i + batch]}):
            stored[r.source_case_id].append((r.offset_start, r.offset_end, r.pinpoint, r.link_status, r.law_id, r.address, r.held_out))
            runs[r.run_id] += 1
        conn.rollback()
    planned: dict[int, list[dict]] = defaultdict(list)
    for b in plan.built:
        planned[b["source_case_id"]].append(b)

    def linked(status, held):
        return status == statute_rows.LINKED and not held

    new_decisions = [d for d in ids if d not in stored]
    falls, rises = [], 0
    row_change: Counter = Counter()
    lost_by_reason: Counter = Counter()
    law_changed: list[tuple] = []
    totals = Counter()
    for d in ids:
        if d not in stored:
            totals["new_rows"] += len(planned[d])
            totals["new_linked"] += sum(linked(b["link_status"], b["held_out"]) for b in planned[d])
            continue
        old = stored[d]
        old_linked = sum(linked(s, h) for _, _, _, s, _, _, h in old)
        new_linked = sum(linked(b["link_status"], b["held_out"]) for b in planned[d])
        totals["common_old_rows"] += len(old)
        totals["common_new_rows"] += len(planned[d])
        totals["common_old_linked"] += old_linked
        totals["common_new_linked"] += new_linked
        if new_linked < old_linked:
            falls.append((old_linked - new_linked, d, old_linked, new_linked))
        elif new_linked > old_linked:
            rises += 1
        old_at = {(s0, e0, p or ""): (s, law, a, h) for s0, e0, p, s, law, a, h in old}
        for b in planned[d]:
            k = (b["offset_start"], b["offset_end"], b["pinpoint"] or "")
            o = old_at.get(k)
            if o is None:
                row_change["new place"] += 1
                continue
            was, now = linked(o[0], o[3]), linked(b["link_status"], b["held_out"])
            if was and not now:
                row_change["linked -> not linked"] += 1
                lost_by_reason[(b["link_status"], b["reason_code"] or "-", "held" if b["held_out"] else "")] += 1
            elif now and not was:
                row_change["not linked -> linked"] += 1
            elif was and now and (o[1], o[2]) != (b["law_id"], b["address"]):
                row_change["linked, other law or section"] += 1
                if o[1] != b["law_id"] and len(law_changed) < 2000:
                    law_changed.append((d, b, o))
            else:
                row_change["same"] += 1
    out = [f"  COMPARISON WITH THE ROWS SHOWN TODAY (newest finished run per decision; rows read by run {dict(sorted(runs.items()))})",
           f"  decisions in this plan {len(ids)}: with stored rows {len(ids) - len(new_decisions)}, with none today {len(new_decisions)} "
           f"(their rows {totals['new_rows']}, linked {totals['new_linked']})",
           f"  decisions with stored rows: rows {totals['common_old_rows']} -> {totals['common_new_rows']}, linked {totals['common_old_linked']} -> {totals['common_new_linked']}",
           f"  decisions whose linked count falls {len(falls)} (linked lost {sum(f[0] for f in falls)}), rises {rises}",
           "  rows at the same place and label: " + ", ".join(f"{k} {v}" for k, v in row_change.most_common()),
           "  linked today, not linked in this plan, by new status and reason: " + ", ".join(f"{s}/{r}{'/' + h if h else ''} {n}" for (s, r, h), n in lost_by_reason.most_common(15))]
    for n, d, a, b2 in sorted(falls, reverse=True)[:show]:
        out.append(f"    linked falls in case {d}: {a} -> {b2}")
    for d, b, o in law_changed[:show]:
        out.append(f"    other law: case {d} [{b['offset_start']}:{b['offset_end']}] {b['reference_text'][:50]!r} {o[1]} {o[2]} -> {b['law_id']} {b['address']}")
    return out


def tables_ready(conn: Connection) -> list[str]:
    have = {r[0] for r in conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'ingest_v2'"))}
    return sorted({"statute_runs", "statute_refs", "case_current", "case_versions", "paragraphs", "law_versions", "law_runs", "law_provisions"} - have)


def current_case_versions(conn: Connection, case_ids: list[int]) -> dict[int, tuple[int, str, int]]:
    """case id -> (version id in use, court, decision run)."""
    out: dict[int, tuple[int, str, int]] = {}
    for i in range(0, len(case_ids), 5000):
        rows = conn.execute(
            text(f"SELECT cc.case_id, cc.version_id, cv.court, cv.run_id FROM {SCHEMA}.case_current cc JOIN {SCHEMA}.case_versions cv ON cv.version_id = cc.version_id WHERE cc.case_id = ANY(:ids)"),
            {"ids": case_ids[i:i + 5000]},
        )
        for case_id, version_id, court, run_id in rows:
            out[case_id] = (version_id, court, run_id)
    return out


def law_versions_in_use(conn: Connection, law_ids: list[str]) -> dict[str, int]:
    """law id -> version id of the latest law run that is not undone (the rule the law writer uses)."""
    out: dict[str, int] = {}
    if not law_ids:
        return out
    for law_id, version_id in conn.execute(
        text(
            f"SELECT DISTINCT ON (v.law_id) v.law_id, v.version_id FROM {SCHEMA}.law_versions v JOIN {SCHEMA}.law_runs r ON r.run_id = v.run_id "
            "WHERE r.state <> 'undone' AND v.law_id = ANY(:ids) ORDER BY v.law_id, v.run_id DESC"
        ),
        {"ids": law_ids},
    ):
        out[law_id] = version_id
    return out


def paragraph_lookup(conn: Connection, version_ids: list[int]) -> dict[int, tuple[list[int], list[tuple[int, int, str]]]]:
    """version id -> (starts, [(paragraph_index, end, text)]) ordered by start offset."""
    out: dict[int, tuple[list[int], list]] = {}
    rows = conn.execute(
        text(f"SELECT version_id, paragraph_index, start_offset, end_offset, text FROM {SCHEMA}.paragraphs WHERE version_id = ANY(:v) ORDER BY version_id, start_offset"),
        {"v": version_ids},
    )
    for v, idx, a, b, t in rows:
        starts, items = out.setdefault(v, ([], []))
        starts.append(a)
        items.append((idx, b, t, a))
    return out


def locate(par, start: int, end: int, reference_text: str) -> tuple[int | None, str]:
    """(paragraph index or None, 'inside' | 'outside' | 'text_differs') for a reference."""
    if not par:
        return None, "outside"
    starts, items = par
    k = bisect.bisect_right(starts, start) - 1
    if k < 0:
        return None, "outside"
    idx, pend, t, pstart = items[k]
    if end > pend:
        return None, "outside"
    if t[start - pstart:end - pstart] != reference_text:
        return None, "text_differs"
    return idx, "inside"


class Resolved:
    """Database ids for each planned row, and what could not be resolved. Built by resolve(); read only."""

    def __init__(self):
        self.rows: list[tuple[dict, int, int | None]] = []  # (built row, case_version_id, paragraph_index)
        self.no_version: Counter = Counter()  # decisions with no current version: their references cannot be written yet
        self.no_version_rows = 0
        self.court_mismatch = 0
        self.outside = 0
        self.text_differs = 0
        self.text_differs_rows: list[tuple[dict, int, str]] = []  # (built row, paragraph index, stored words at those offsets)
        self.missing_law_version: Counter = Counter()
        self.address_mismatch = 0
        self.case_runs: set[int] = set()
        self.law_version_ids: dict[str, int] = {}
        self.law_run_ids: list[int] = []
        self.lines: list[str] = []


def resolve(conn: Connection, plan: Plan, batch_decisions: int = 400, lookup=None) -> Resolved:
    """Read-only. lookup (optional) answers case_versions(conn, ids) and paragraph_lookup(conn, version_ids) like the
    functions above; the intake command's dry run passes one that also knows the versions it would write."""
    res = Resolved()
    case_ids = sorted(plan.per_decision)
    cur = lookup.case_versions(conn, case_ids) if lookup else current_case_versions(conn, case_ids)
    laws_used = sorted({b["law_id"] for b in plan.built if b["law_id"]})
    res.law_version_ids = law_versions_in_use(conn, laws_used)
    if res.law_version_ids:
        res.law_run_ids = sorted(r[0] for r in conn.execute(text(f"SELECT DISTINCT run_id FROM {SCHEMA}.law_versions WHERE version_id = ANY(:v)"), {"v": sorted(res.law_version_ids.values())}))
    linked_by_law = Counter(b["law_id"] for b in plan.built if b["link_status"] == "linked" and b["law_id"])
    for law, n in linked_by_law.items():
        if law not in res.law_version_ids:
            res.missing_law_version[law] = n  # a linked row needs a stored law version; others (law not stored) keep none
    by_case: dict[int, list[dict]] = defaultdict(list)
    for b in plan.built:
        by_case[b["source_case_id"]].append(b)
    for i in range(0, len(case_ids), batch_decisions):
        chunk = case_ids[i:i + batch_decisions]
        vids = [cur[c][0] for c in chunk if c in cur]
        par = lookup.paragraph_lookup(conn, vids) if lookup else paragraph_lookup(conn, vids)
        for c in chunk:
            rows = by_case[c]
            if c not in cur:
                res.no_version[c] = len(rows)
                res.no_version_rows += len(rows)
                continue
            vid, court, run_id = cur[c]
            res.case_runs.add(run_id)
            for b in rows:
                if court != b["_court"]:
                    res.court_mismatch += 1
                p, how = locate(par.get(vid), b["offset_start"], b["offset_end"], b["reference_text"])
                if how == "outside":
                    res.outside += 1
                elif how == "text_differs":
                    res.text_differs += 1
                    starts, items = par[vid]
                    pi, _, ptext, pstart = items[bisect.bisect_right(starts, b["offset_start"]) - 1]
                    res.text_differs_rows.append((b, pi, ptext[b["offset_start"] - pstart:b["offset_end"] - pstart]))
                res.rows.append((b, vid, p))
    # linked provision/parent rows must land on a stored provision with the same address and index
    need: dict[str, set[tuple[str, int]]] = defaultdict(set)
    for b, _, _ in res.rows:
        if b["link_level"] in ("provision", "parent") and b["law_id"] in res.law_version_ids:
            need[b["law_id"]].add((b["address"], b["provision_index"]))
    for law, pairs in need.items():
        have = {(a, ix) for a, ix in conn.execute(text(f"SELECT address, provision_index FROM {SCHEMA}.law_provisions WHERE version_id = :v AND zone IN ('body', 'schedule')"), {"v": res.law_version_ids[law]})}
        res.address_mismatch += len(pairs - have)
    res.lines = [
        f"  decisions in the plan {len(case_ids)}; with a current version {len(case_ids) - len(res.no_version)}; WITHOUT one {len(res.no_version)} ({res.no_version_rows} references, not written by this run)",
        f"  decision versions come from decision runs {sorted(res.case_runs)}",
        f"  court of the stored decision differs from the export on {res.court_mismatch} rows",
        f"  references outside every stored paragraph (paragraph index left empty) {res.outside}; inside a paragraph but text differs {res.text_differs}",
        *[f"    words differ: case {b['source_case_id']} [{b['offset_start']}:{b['offset_end']}] paragraph {pi}: export {b['reference_text']!r}, stored {st!r} "
          f"({b['link_status']} {b['law_id'] or '-'} {b['address'] or '-'}; written with no paragraph index)" for b, pi, st in res.text_differs_rows[:20]],
        f"  laws named {len(laws_used)}; linked laws without a stored law version {len(res.missing_law_version)}; (law, address, index) not found in the stored law text {res.address_mismatch}",
    ]
    return res


def resolve_problems(res: Resolved, expect_text_differs: int = 0) -> list[str]:
    """expect_text_differs: how many references whose words differ from the stored paragraph the dry run listed and the
    Reviewer accepted (they are written with no paragraph index, like a reference outside every paragraph)."""
    out = []
    if res.court_mismatch:
        out.append(f"{res.court_mismatch} rows whose stored decision has another court")
    if res.text_differs != expect_text_differs:
        out.append(f"{res.text_differs} references whose words differ from the stored paragraph at those offsets (expected {expect_text_differs})")
    if res.missing_law_version:
        out.append(f"linked laws with no stored law version: {dict(list(res.missing_law_version.items())[:5])}")
    if res.address_mismatch:
        out.append(f"{res.address_mismatch} (law, address, index) pairs not in the stored law text")
    return out


# ---- the write ----------------------------------------------------------------------------------------------------

def insert_run_and_rows(conn: Connection, plan: Plan, res: Resolved, *, code_commit: str, source: str, scope: str, note: str | None,
                        rules: dict, chunk: int = 5000) -> dict:
    """INSERT only, in the caller's transaction: the run row (already 'finished', with the predicted counts) and every row.
    Nothing is updated. If the caller does not commit, nothing exists."""
    counts = Counter(b["link_status"] for b, _, _ in res.rows)
    held = sum(1 for b, _, _ in res.rows if b["held_out"])
    run_id = conn.execute(
        text(
            f"INSERT INTO {SCHEMA}.statute_runs (finished_at, state, code_commit, extractor_version, link_version, gap_version, rules, case_run_id, law_run_ids, "
            "source, scope, note, refs_planned, refs_written, counts, rows_written) "
            "VALUES (now(), 'finished', :code_commit, :extractor, :link, :gap, CAST(:rules AS jsonb), :case_run, :law_runs, :source, :scope, :note, :planned, :written, CAST(:counts AS jsonb), CAST(:rows AS jsonb)) "
            "RETURNING run_id"
        ),
        {
            "code_commit": code_commit, "extractor": rules.get("extractor_version", "unknown"), "link": law_link.LAW_LINK_VERSION, "gap": law_gap.LAW_GAP_VERSION,
            "rules": json.dumps(rules, sort_keys=True), "case_run": max(res.case_runs) if res.case_runs else None, "law_runs": res.law_run_ids,
            "source": source, "scope": scope, "note": note, "planned": plan.total, "written": len(res.rows),
            "counts": json.dumps({**dict(counts), "held_out": held}), "rows": json.dumps({"statute_refs": len(res.rows)}),
        },
    ).scalar_one()
    cols = INSERT_COLUMNS
    stmt = text(
        f"INSERT INTO {SCHEMA}.statute_refs ({', '.join(cols)}) VALUES (" + ", ".join(
            f"CAST(:{c} AS jsonb)" if c in JSON_COLUMNS else f":{c}" for c in cols) + ")"
    )
    batch: list[dict] = []
    for b, vid, p in res.rows:
        d = {c: b[c] for c in statute_rows.COLUMNS}
        for c in JSON_COLUMNS:
            d[c] = json.dumps(d[c])
        d["law_version_id"] = res.law_version_ids.get(b["law_id"]) if b["law_id"] else None
        d.update(run_id=run_id, case_version_id=vid, paragraph_index=p)
        batch.append(d)
        if len(batch) >= chunk:
            conn.execute(stmt, batch)
            batch = []
    if batch:
        conn.execute(stmt, batch)
    return {"run_id": run_id}


# ---- undo ---------------------------------------------------------------------------------------------------------

def undo_plan(conn: Connection, run_id: int) -> dict:
    """Read only. {'stop': reason or None, 'rows': n, 'text': report}."""
    row = conn.execute(text(f"SELECT state, refs_written FROM {SCHEMA}.statute_runs WHERE run_id = :r"), {"r": run_id}).one_or_none()
    if row is None:
        return {"stop": f"run {run_id} does not exist", "rows": 0, "text": ""}
    state, written = row
    counts = {s: n for s, n in conn.execute(text(f"SELECT link_status, count(*) FROM {SCHEMA}.statute_refs WHERE run_id = :r GROUP BY 1 ORDER BY 1"), {"r": run_id})}
    n = sum(counts.values())
    newer = [r[0] for r in conn.execute(text(f"SELECT run_id FROM {SCHEMA}.statute_runs WHERE run_id > :r AND state <> 'undone' ORDER BY 1"), {"r": run_id})]
    fks = [f"{a} -> {b}" for a, b in conn.execute(text(
        "SELECT c.conrelid::regclass::text, c.confrelid::regclass::text FROM pg_constraint c "
        "WHERE c.contype = 'f' AND c.confrelid IN ('ingest_v2.statute_refs'::regclass, 'ingest_v2.statute_runs'::regclass)"))]
    stop = None
    if state == "undone":
        stop = "that run is already undone"
    elif newer:
        stop = f"newer runs that are not undone exist ({newer}); only the newest can be undone"
    elif set(fks) - {"ingest_v2.statute_refs -> ingest_v2.statute_runs"}:
        stop = f"unexpected foreign keys point at the statute tables: {fks}"
    txt = (f"run {run_id}: state {state}; refs_written {written}; rows now {n} by status {counts}\n"
           f"foreign keys pointing at the statute tables: {fks or 'none'}; newer runs not undone: {newer or 'none'}")
    if not stop and n != written:
        stop = f"the run says it wrote {written} rows but {n} are there"
    return {"stop": stop, "rows": n, "text": txt}


def undo_run(conn: Connection, run_id: int, expect_rows: int) -> dict:
    """In the caller's transaction: delete the run's rows (count must equal expect_rows) and mark the run undone."""
    deleted = conn.execute(text(f"DELETE FROM {SCHEMA}.statute_refs WHERE run_id = :r"), {"r": run_id}).rowcount
    if deleted != expect_rows:
        raise SystemExit(f"STOP: deleted {deleted}, expected {expect_rows}. Rolled back, nothing kept.")
    conn.execute(text(f"UPDATE {SCHEMA}.statute_runs SET state = 'undone' WHERE run_id = :r"), {"r": run_id})
    left = conn.execute(text(f"SELECT count(*) FROM {SCHEMA}.statute_refs WHERE run_id = :r"), {"r": run_id}).scalar_one()
    if left:
        raise SystemExit("STOP: rows of the run are left. Rolled back, nothing kept.")
    return {"deleted": deleted, "left": left}
