"""Read layer for the pipeline v3 tables (schema ingest_v2). DRAFT, off by default (ILIT_READ_V3).

The site reads the old enrichment tables today (case_chunks, citations, statute_references, case_tags, case_outcomes,
paragraph_cited_by). When ILIT_READ_V3 is on, the reader, the case panel and the Home counts read the v3 tables
instead, through this module. Map and reasons: /mnt/project-files/site-v3-map/SITE_TO_V3_MAP_2026-12-12.md.

Read only: every statement here is a SELECT. Nothing here writes to any table. Each function takes a SQLAlchemy
Session and returns plain dicts, so the callers keep their own response models.

"Current" for a layer means the newest row for that decision: paragraphs follow case_current; citations, outcomes,
tags and law references take the newest run that holds the decision; citation links and pinpoints take the newest
resolve run and pin run per citation. A decision with no v3 rows gets empty lists and ``has_v3`` False, never a quiet
fall back to the old tables (the reader shows "not yet processed").
"""

from __future__ import annotations

import os
import re
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import decision_results

_TRUE = {"1", "true", "yes", "on"}
CHUNK_ID_BASE = 100_000  # a paragraph's reader id = version_id * CHUNK_ID_BASE + paragraph_index (the reader needs a number)


# "Current" rows: a decision's newest finished run, whatever other runs hold other decisions (a run over some courts
# adds to the data instead of hiding the rest). Citation runs are read per decision from citation_decisions; a
# citation run's resolutions come from its newest finished resolve run; statute runs are read per decision.
# A citation run counts only once its links are stored too: a new reading of every decision would otherwise show no links
# until the resolve run that follows it is finished.
FIN_CIT = (
    "(SELECT run_id FROM ingest_v2.citation_runs WHERE state = 'finished' "
    "AND run_id IN (SELECT citation_run_id FROM ingest_v2.citation_resolve_runs WHERE state = 'finished'))"
)
CUR_CIT = (
    "(SELECT DISTINCT ON (d.source_case_id) d.source_case_id, d.run_id FROM ingest_v2.citation_decisions d "
    f"WHERE d.read_status = 'read' AND d.run_id IN {FIN_CIT} ORDER BY d.source_case_id, d.run_id DESC)"
)
CUR_RES = (
    "(SELECT citation_run_id, max(resolve_run_id) AS rid FROM ingest_v2.citation_resolve_runs "
    "WHERE state = 'finished' GROUP BY citation_run_id)"
)
RES_IDS = f"ANY(ARRAY(SELECT rid FROM {CUR_RES} cr))"  # a few run ids: lets the run-id-leading indexes be used
# Every pin run, newest first per citation (ORDER BY pin_run_id DESC LIMIT 1 picks the newest that holds the row).
PIN_IDS = "ANY(ARRAY(SELECT generate_series(1, (SELECT max(pin_run_id) FROM ingest_v2.case_citation_pinpoints))))"
FIN_TAG = "(SELECT run_id FROM ingest_v2.tag_runs WHERE state = 'finished')"
CUR_TAG = (
    "(SELECT DISTINCT ON (d.source_case_id) d.source_case_id, d.run_id FROM ingest_v2.tag_decisions d "
    f"WHERE d.read_status = 'read' AND d.run_id IN {FIN_TAG} ORDER BY d.source_case_id, d.run_id DESC)"
)
FIN_STAT = "(SELECT run_id FROM ingest_v2.statute_runs WHERE state = 'finished')"


def _cur_run_of(src: str, tag: str) -> str:
    """LATERAL lookup of one decision's current citation run (an index probe on citation_decisions per row)."""
    return (
        "JOIN LATERAL (SELECT max(d.run_id) AS run_id FROM ingest_v2.citation_decisions d "
        f"WHERE d.source_case_id = {src}.source_case_id AND d.read_status = 'read' AND d.run_id IN {FIN_CIT}) cd{tag} ON true"
    )


# RES_IDS holds the newest resolve run of EVERY finished citation run, and PIN_IDS every pin run, so each new run made every
# link lookup of a much-cited decision slower (Dunsmuir's side panel 6.3 s -> 8.6 s after the 01-01 citation run), although
# res_current then throws away every row of a citation run that is no longer any decision's current one. live() cuts both
# lists, in the query text, to the runs that can still hold a current row: the resolve runs of citation runs that are current
# for at least one decision, and the pin runs built on those. The answer is the same (res_current still decides per row);
# only rows that would be thrown away are no longer read. The lists are kept for an hour and worked out again at once when
# any citation, resolve or pin run is added, finished or removed (one small query per call compares that).
LIVE_SECONDS = 3600
_LIVE_KEY = (
    "SELECT (SELECT coalesce(max(run_id), 0) FROM ingest_v2.citation_runs WHERE state = 'finished'), "
    "(SELECT count(*) FROM ingest_v2.citation_runs WHERE state = 'finished'), "
    "(SELECT coalesce(max(resolve_run_id), 0) FROM ingest_v2.citation_resolve_runs WHERE state = 'finished'), "
    "(SELECT count(*) FROM ingest_v2.citation_resolve_runs WHERE state = 'finished'), "
    "(SELECT coalesce(max(pin_run_id), 0) FROM ingest_v2.case_citation_pinpoints)"
)
_LIVE_CIT = (
    "SELECT DISTINCT run_id FROM (SELECT max(d.run_id) AS run_id FROM ingest_v2.citation_decisions d "
    f"WHERE d.read_status = 'read' AND d.run_id IN {FIN_CIT} GROUP BY d.source_case_id) x"
)
# The resolve runs of a pin run's lowest and highest resolution ids: min and max on the (pin_run_id, resolution_id) index, then
# the key of each, so a few index probes per pin run, also for a run that was undone (on the PC a LIMIT 1 without ORDER BY
# took 2.3 s; min/max took under 1 ms on a 1,050,000-row test table). A pin run is built on one resolve run; one whose two
# ends differ is kept whatever they are.
_PIN_ENDS = (
    "SELECT g, (SELECT r.resolve_run_id FROM ingest_v2.case_citation_resolutions r WHERE r.resolution_id = "
    "(SELECT min(y.resolution_id) FROM ingest_v2.case_citation_pinpoints y WHERE y.pin_run_id = g)), "
    "(SELECT r.resolve_run_id FROM ingest_v2.case_citation_resolutions r WHERE r.resolution_id = "
    "(SELECT max(y.resolution_id) FROM ingest_v2.case_citation_pinpoints y WHERE y.pin_run_id = g)) "
    "FROM generate_series(1, :top) g"
)
_LIVE: dict[str, Any] = {"key": None, "at": 0.0, "res": None, "pin": None}
_LIVE_LOCK = threading.Lock()


def runs_key(db: Session) -> tuple[Any, ...] | None:
    """Five numbers that change whenever a citation, resolve or pin run is added, finished or removed (None if unreadable)."""
    try:
        with db.begin_nested():
            return tuple(db.execute(text(_LIVE_KEY)).one())
    except Exception:  # noqa: BLE001 - a missing table or a fake session in tests
        return None


def _id_list(ids: list[int]) -> str:
    return "ANY(ARRAY[" + ",".join(str(int(i)) for i in ids) + "]::integer[])"


def live_runs(db: Session) -> tuple[list[int], list[int]] | None:
    """(resolve runs, pin runs) that can hold a current row, or None when they cannot be worked out (use the full lists)."""
    try:
        with db.begin_nested():
            key = tuple(db.execute(text(_LIVE_KEY)).one())
            with _LIVE_LOCK:
                if _LIVE["key"] == key and time.monotonic() - _LIVE["at"] < LIVE_SECONDS:
                    return _LIVE["res"], _LIVE["pin"]
            live = {int(r) for r in db.execute(text(_LIVE_CIT)).scalars()}
            res = sorted({int(rid) for cit, rid in db.execute(text(f"SELECT citation_run_id, rid FROM {CUR_RES} cr")).all() if int(cit) in live})
            pin = sorted(
                int(g) for g, first, last in db.execute(text(_PIN_ENDS), {"top": int(key[4])}).all()
                if first is not None and (first != last or int(first) in res)
            )
    except Exception:  # noqa: BLE001 - a missing table or a fake session in tests: the full lists are still right, only slower
        return None
    if not res:
        return None
    with _LIVE_LOCK:
        _LIVE.update(key=key, at=time.monotonic(), res=res, pin=pin)
    return res, pin


def live(db: Session, sql: str) -> str:
    """sql with RES_IDS and PIN_IDS cut to the runs that can hold a current row (see live_runs); unchanged if neither is in it."""
    if RES_IDS not in sql and PIN_IDS not in sql:
        return sql
    runs = live_runs(db)
    if runs is None:
        return sql
    res, pin = runs
    return sql.replace(RES_IDS, _id_list(res)).replace(PIN_IDS, _id_list(pin or [0]))


def res_current(r: str, tag: str = "", whole_table: bool = False) -> str:
    """JOINs that keep only a resolution row of the decision's current citation run and that run's newest resolve run.

    Per row by default (cheap for the few thousand rows of one case or a list of cases); whole_table=True builds the
    current run of every decision once, for counts over every row."""
    cur = (
        f"JOIN {CUR_CIT} cd{tag} ON cd{tag}.source_case_id = {r}.source_case_id" if whole_table else _cur_run_of(r, tag)
    )
    return f"{cur} JOIN {CUR_RES} cb{tag} ON cb{tag}.citation_run_id = cd{tag}.run_id AND cb{tag}.rid = {r}.resolve_run_id"


def cit_current(cc: str, tag: str = "", whole_table: bool = False) -> str:
    if whole_table:
        return f"JOIN {CUR_CIT} cd{tag} ON cd{tag}.source_case_id = {cc}.source_case_id AND cd{tag}.run_id = {cc}.run_id"
    return f"{_cur_run_of(cc, tag)} AND cd{tag}.run_id = {cc}.run_id"


def tag_current(h: str, alias: str) -> str:
    """JOIN keeping only a tag hit from its decision's newest finished tag run (one index probe per row; give it distinct decisions)."""
    return (
        "JOIN LATERAL (SELECT max(d.run_id) AS run_id FROM ingest_v2.tag_decisions d "
        f"WHERE d.source_case_id = {h}.source_case_id AND d.read_status = 'read' AND d.run_id IN {FIN_TAG}) {alias} "
        f"ON {alias}.run_id = {h}.run_id"
    )


def stat_current_join(s: str, ids_param: str) -> str:
    """JOIN keeping each listed decision's rows from its newest finished statute run (one index probe per decision)."""
    return (
        f"JOIN (SELECT z.source_case_id, max(z.run_id) AS rid FROM ingest_v2.statute_refs z "
        f"WHERE z.source_case_id = ANY({ids_param}) AND z.run_id IN {FIN_STAT} GROUP BY z.source_case_id) sm "
        f"ON sm.source_case_id = {s}.source_case_id AND sm.rid = {s}.run_id"
    )


def stat_current(s: str) -> str:
    """Predicate: the statute reference row is from the decision's newest finished statute run."""
    return (
        f"{s}.run_id = (SELECT max(z.run_id) FROM ingest_v2.statute_refs z "
        f"WHERE z.source_case_id = {s}.source_case_id AND z.run_id IN {FIN_STAT})"
    )


def enabled() -> bool:
    return os.getenv("ILIT_READ_V3", "").strip().lower() in _TRUE


def paragraph_id(version_id: int, paragraph_index: int) -> int:
    return int(version_id) * CHUNK_ID_BASE + int(paragraph_index)


def _rows(db: Session, sql: str, params: dict[str, Any]) -> list[Any]:
    return list(db.execute(text(live(db, sql)), params).mappings())


def current_version(db: Session, case_id: int) -> dict[str, Any] | None:
    rows = _rows(
        db,
        "SELECT v.version_id, v.source_sha256, v.numbering, v.status, v.flags FROM ingest_v2.case_current c "
        "JOIN ingest_v2.case_versions v ON v.version_id = c.version_id WHERE c.case_id = :c",
        {"c": case_id},
    )
    return dict(rows[0]) if rows else None


def paragraphs(db: Session, version_id: int) -> list[dict[str, Any]]:
    """Paragraphs of one stored version in reading order, with their heading text."""
    return [
        dict(r)
        for r in _rows(
            db,
            "SELECT p.paragraph_index, p.number, p.kind, p.start_offset, p.end_offset, p.text, h.text AS heading "
            "FROM ingest_v2.paragraphs p LEFT JOIN ingest_v2.headings h "
            "ON h.version_id = p.version_id AND h.heading_index = p.heading_index "
            "WHERE p.version_id = :v ORDER BY p.paragraph_index",
            {"v": version_id},
        )
    ]


def citations(db: Session, case_id: int) -> list[dict[str, Any]]:
    """What the decision cites: extraction, the newest link row per citation, the newest pinpoint row per link."""
    return [
        dict(r)
        for r in _rows(
            db,
            f"""
            WITH cur AS (SELECT max(run_id) AS run_id FROM ingest_v2.citation_decisions WHERE source_case_id = :c AND read_status = 'read' AND run_id IN {FIN_CIT})
            SELECT cc.cite_id, cc.offset_start, cc.offset_end, cc.kind, cc.citation_text, cc.normalized, cc.pinpoint,
                   cc.case_name, cc.status AS extract_status, cc.paragraph_index, cc.identifiers,
                   CASE WHEN cc.flags::text LIKE '%"how:%' THEN cc.group_index END AS case_group,
                   r.resolution, r.target_case_id, r.rung, r.reason AS unresolved_reason, r.resolution_id,
                   t.title AS target_title, t.citation AS target_citation,
                   pp.paragraphs AS pin_paragraphs, pp.label AS pin_label, pp.open_ended AS pin_open_ended,
                   pp.capped AS pin_capped, pp.status AS pin_status, pp.found AS pin_found
              FROM ingest_v2.case_citations cc
              JOIN cur ON cur.run_id = cc.run_id
              LEFT JOIN LATERAL (
                    SELECT * FROM ingest_v2.case_citation_resolutions x
                     WHERE x.resolve_run_id = (SELECT max(resolve_run_id) FROM ingest_v2.citation_resolve_runs WHERE state = 'finished' AND citation_run_id = cc.run_id)
                       AND x.cite_id = cc.cite_id ORDER BY x.part_seq LIMIT 1) r ON true
              LEFT JOIN LATERAL (
                    SELECT * FROM ingest_v2.case_citation_pinpoints y
                     WHERE y.pin_run_id = {PIN_IDS}
                       AND y.resolution_id = r.resolution_id ORDER BY y.pin_run_id DESC LIMIT 1) pp ON true
              LEFT JOIN public.cases t ON t.id = r.target_case_id
             WHERE cc.source_case_id = :c AND r.target_case_id IS DISTINCT FROM :c
             ORDER BY cc.offset_start, cc.cite_id
            """,
            {"c": case_id},
        )
    ]


def pinpoint_texts(db: Session, targets: dict[int, list[int]], limit_cases: int = 25) -> dict[tuple[int, int], str]:
    """Text of the cited paragraphs: {(target_case_id, paragraph number): text}, from the target's current version."""
    out: dict[tuple[int, int], str] = {}
    for target_id, numbers in list(targets.items())[:limit_cases]:
        if not numbers:
            continue
        rows = _rows(
            db,
            "SELECT p.number, p.text FROM ingest_v2.case_current c JOIN ingest_v2.paragraphs p ON p.version_id = c.version_id "
            "WHERE c.case_id = :t AND p.number = ANY(:n) ORDER BY p.paragraph_index",
            {"t": target_id, "n": sorted(set(numbers))},
        )
        for r in rows:
            out.setdefault((target_id, int(r["number"])), r["text"])
    return out


def law_references(db: Session, case_id: int) -> list[dict[str, Any]]:
    """Law references of the decision (newest statute run holding it), with the linked provision text."""
    return [
        dict(r)
        for r in _rows(
            db,
            """
            WITH cur AS (SELECT max(run_id) AS run_id FROM ingest_v2.statute_refs WHERE source_case_id = :c AND run_id IN (SELECT run_id FROM ingest_v2.statute_runs WHERE state = 'finished'))
            SELECT s.ref_id, s.offset_start, s.offset_end, s.reference_text, s.instrument_key, s.normalized_reference,
                   s.pinpoint, s.link_status, s.link_level, s.law_version_id, s.address, s.provision_index,
                   s.provision_section, s.provision_subsection, s.provision_paragraph, s.provision_is_range_or_list,
                   s.reason_code, s.notice_key, s.law_note, s.link_flags,
                   lv.title AS law_title, lv.short_title AS law_short_title, lv.current_to AS law_current_to, lv.law_id,
                   lp.text AS provision_text, lp.label AS provision_label, lp.marginal_note
              FROM ingest_v2.statute_refs s JOIN cur ON cur.run_id = s.run_id
              LEFT JOIN ingest_v2.law_versions lv ON lv.version_id = s.law_version_id
              LEFT JOIN ingest_v2.law_provisions lp ON lp.version_id = s.law_version_id AND lp.provision_index = s.provision_index
             WHERE s.source_case_id = :c AND NOT s.held_out
             ORDER BY s.offset_start, s.ref_id
            """,
            {"c": case_id},
        )
    ]


SECTION_ROW_CAP = 400  # provision rows read below one section (a few sections, such as definitions, are very long)
SECTION_CHAR_CAP = 16000  # words kept per section for the reader; rows holding a cited provision are always kept


def _section_roots(db: Session, version_id: int, indexes: set[int]) -> dict[int, int]:
    """{provision index: index of the top of its parent chain (the section)}, read level by level on the primary key."""
    parent: dict[int, int | None] = {}
    now = {ix: ix for ix in indexes}
    for _ in range(12):
        need = sorted({c for c in now.values() if c not in parent})
        if need:
            for r in _rows(
                db,
                "SELECT provision_index, parent_index FROM ingest_v2.law_provisions WHERE version_id = :v AND provision_index = ANY(:ix)",
                {"v": version_id, "ix": need},
            ):
                parent[int(r["provision_index"])] = None if r["parent_index"] is None else int(r["parent_index"])
        moved = False
        for start, cur in list(now.items()):
            up = parent.get(cur)
            if up is not None:
                now[start] = up
                moved = True
        if not moved:
            break
    return now


def _section_rows(db: Session, version_id: int, root: int, cited: set[int]) -> dict[str, Any]:
    """One section of a law as the reader shows it: the section and everything below it, in document order, each row with
    its depth, label, own words and marginal note. Rows holding a cited provision, and the rows above them, are always kept."""
    rows = _rows(
        db,
        "SELECT provision_index, parent_index, zone, level, label, address, marginal_note, text, status, heading_index, notes FROM ingest_v2.law_provisions "
        "WHERE version_id = :v AND provision_index >= :r AND provision_index < :e ORDER BY provision_index",
        {"v": version_id, "r": root, "e": root + SECTION_ROW_CAP + 1},
    )
    depth: dict[int, int] = {}
    parent_of: dict[int, int | None] = {}
    out: list[dict[str, Any]] = []
    ended = False
    for r in rows:
        ix = int(r["provision_index"])
        if ix != root:
            if r["zone"] != "body":
                continue  # quoted amendment text sitting inside the section is not part of it
            par = r["parent_index"]
            if par is None or int(par) not in depth:
                ended = True  # pre-order: the first body row outside the subtree is the next section
                break
            # words that trail a list ("continued") hang one level below their provision and are drawn at its indent
            depth[ix] = depth[int(par)] + 1
        else:
            depth[ix] = 0
        parent_of[ix] = None if r["parent_index"] is None else int(r["parent_index"])
        out.append(
            {
                "ix": ix,
                "depth": depth[ix],
                "level": r["level"],
                "label": r["label"],
                "text": r["text"] or "",
                "note": r["marginal_note"],
                "repealed": r["status"] == "repealed",
                "address": r["address"],
            }
        )
    truncated = not ended and len(rows) > SECTION_ROW_CAP
    must: set[int] = set()
    for ix in cited:
        cur: int | None = ix
        while cur is not None and cur not in must and cur in parent_of:
            must.add(cur)
            cur = parent_of[cur]
    kept: list[dict[str, Any]] = []
    chars = 0
    for r in out:
        if r["ix"] in must or chars < SECTION_CHAR_CAP:
            kept.append(r)
            chars += len(r["text"])
        else:
            truncated = True
    root_row = out[0] if out else {}
    first = rows[0] if rows and int(rows[0]["provision_index"]) == root else {}
    return {
        "key": f"{version_id}:{root}",
        "root_ix": root,
        "label": root_row.get("label"),
        "address": root_row.get("address"),
        "note": root_row.get("note"),
        "rows": kept,
        "truncated": truncated,
        "heading_index": first.get("heading_index"),
        "history": amendment_history(first.get("notes")),
    }


# Amendment notes of a section as Justice Laws prints them, run together where the source had line breaks:
# "2001, c. 27, s. 112; 2010, c. 8, s. 15; 2015, c. 3, s. 114(E)2019, c. 29, s. 308". Each amending law starts with
# its year: "2010, c. 8" (an Act) or "SOR/2012-154" / "SI/2005-1" (a regulation or order).
_AMENDING_LAW = re.compile(r"(?:(?<![/-])((?:18|19|20)\d\d), c\. |(?<![A-Za-z])(?:SOR|SI)/((?:18|19|20)\d\d)-)")


def amendment_history(notes: Any) -> list[dict[str, Any]]:
    """[{"year": 2012, "lang": "E" | "F" | None}, ...] for each amending law listed in a section's notes, in order.

    The first entry of an Act's own section ("2001, c. 27, s. 112") is the Act that made the section, not an amendment,
    and is still returned: the reader compares years with the decision date, and the making year is never after it.
    "lang" is set when the amendment changed only the English (E) or only the French (F) wording."""
    if not notes:
        return []
    if isinstance(notes, str):
        notes = [notes]
    out: list[dict[str, Any]] = []
    for note in notes:
        note = str(note or "")
        hits = list(_AMENDING_LAW.finditer(note))
        for i, m in enumerate(hits):
            piece = note[m.start() : hits[i + 1].start() if i + 1 < len(hits) else len(note)]
            lang = re.search(r"\(([EF])\)\s*;?\s*$", piece.strip())
            out.append({"year": int(m.group(1) or m.group(2)), "lang": lang.group(1) if lang else None})
    return out


def _heading_path(db: Session, version_id: int, heading_index: int | None) -> str:
    """Where a section sits in its law: "Part 2 Refugee Protection > Division 3 Pre-removal Risk Assessment".

    Numbered headings (Part, Division, Subdivision) are kept from the top down. A law with no numbered heading above
    the section keeps the nearest plain heading instead ("Humanitarian and Compassionate Considerations")."""
    if heading_index is None:
        return ""
    chain: list[dict[str, Any]] = []
    cur: int | None = int(heading_index)
    for _ in range(8):
        if cur is None:
            break
        got = _rows(
            db,
            "SELECT heading_index, parent_index, label, text FROM ingest_v2.law_headings WHERE version_id = :v AND heading_index = :h",
            {"v": version_id, "h": cur},
        )
        if not got:
            break
        chain.append(got[0])
        cur = None if got[0]["parent_index"] is None else int(got[0]["parent_index"])
    chain.reverse()

    def words(h: dict[str, Any]) -> str:
        label = re.sub(r"\s+", " ", str(h.get("label") or "")).strip()
        label = " ".join(w.capitalize() if w.isupper() and len(w) > 1 and w.isalpha() else w for w in label.split())
        return " ".join(x for x in (label, re.sub(r"\s+", " ", str(h.get("text") or "")).strip()) if x)

    numbered = [h for h in chain if (h.get("label") or "").strip()]
    keep = numbered or chain[-1:]
    return " \u203a ".join(w for w in (words(h) for h in keep) if w)


def law_sections(db: Session, refs: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[tuple[int, int], str]]:
    """The section each linked law reference lands in, built once per section however often it is cited.

    Returns ({section key: section}, {(law version, provision index): section key}). A reference to a paragraph reads the
    whole section around it, so the reader can show the words above and beside the cited ones."""
    want: dict[int, set[int]] = {}
    for r in refs:
        if r.get("link_status") == "linked" and r.get("law_version_id") is not None and r.get("provision_index") is not None:
            want.setdefault(int(r["law_version_id"]), set()).add(int(r["provision_index"]))
    # in an Act's own section the first amendment note is the law that made the section, not a change to it
    acts = {int(r["law_version_id"]) for r in refs if r.get("law_version_id") is not None and str(r.get("law_id") or "").startswith("acts/")}
    sections: dict[str, dict[str, Any]] = {}
    keys: dict[tuple[int, int], str] = {}
    for version_id, indexes in want.items():
        roots = _section_roots(db, version_id, indexes)
        by_root: dict[int, set[int]] = {}
        for ix, root in roots.items():
            by_root.setdefault(root, set()).add(ix)
        for root, cited in by_root.items():
            sec = _section_rows(db, version_id, root, cited)
            if not sec["rows"]:
                continue
            sec["path"] = _heading_path(db, version_id, sec.pop("heading_index", None))
            if version_id in acts and sec.get("history"):
                sec["history"][0]["made"] = True
            sections[sec["key"]] = sec
            shown = {r["ix"] for r in sec["rows"]}
            for ix in cited:
                if ix in shown:  # a cited row past the row cap is not in the section: that reference keeps the one-row card
                    keys[(version_id, ix)] = sec["key"]
    return sections, keys


def words_below(section: dict[str, Any], ix: int) -> str:
    """The words of the provisions below one provision (document order): what a reader shows for a section whose own text is empty."""
    rows = section["rows"]
    pos = next((i for i, r in enumerate(rows) if r["ix"] == ix), None)
    if pos is None:
        return ""
    base = rows[pos]["depth"]
    parts = []
    for r in rows[pos + 1 :]:
        if r["depth"] <= base:
            break
        if r["text"].strip():
            parts.append(((r["label"] + " ") if r["label"] else "") + r["text"].strip())
    return "\n\n".join(parts)


def tags(db: Session, case_id: int, limit: int = 20000) -> list[dict[str, Any]]:
    """One row per tag occurrence (offsets in the full text), newest finished tag run holding the decision.

    The reader highlights each row it is given, so every occurrence must come back, not only the first one of each topic.
    ``context`` says the words sit inside a case name, a report citation, the title of a law or the name of a body
    (NULL = the decision's own words); read with to_jsonb so a table built without the column still answers.
    A flat run (tree 'flat', vocabulary tags-v6) has one tag per exact wording and no parent: no siblings are counted for it.
    """
    return [
        dict(r)
        for r in _rows(
            db,
            """
            WITH cur AS (SELECT max(run_id) AS run_id FROM ingest_v2.tag_decisions WHERE source_case_id = :c AND read_status = 'read' AND run_id IN (SELECT run_id FROM ingest_v2.tag_runs WHERE state = 'finished'))
            , sib AS (SELECT parent_key, tree, count(*) AS n FROM ingest_v2.tag_topics WHERE run_id = (SELECT run_id FROM cur) GROUP BY parent_key, tree)
            SELECT h.topic_key, t.name, t.tree_name, t.path, t.level, 1 AS hits,
                   h.offset_start, h.offset_end, h.surface, to_jsonb(h) ->> 'context' AS context, CASE WHEN t.tree = 'flat' THEN 0 ELSE greatest(coalesce(sib.n, 1) - 1, 0) END AS sibling_count
              FROM ingest_v2.tag_hits h JOIN cur ON cur.run_id = h.run_id
              JOIN ingest_v2.tag_topics t ON t.run_id = h.run_id AND t.topic_key = h.topic_key
              LEFT JOIN sib ON sib.parent_key IS NOT DISTINCT FROM t.parent_key AND sib.tree = t.tree
             WHERE h.source_case_id = :c AND h.offset_end > h.offset_start
             ORDER BY h.offset_start, h.offset_end DESC LIMIT :lim
            """,
            {"c": case_id, "lim": limit},
        )
    ]


_MINOR_TOPIC = re.compile(r"place\.|actor\.[a-z_.]*court")
_CANADA_AS_PARTY = "place.canada_as_party_in_case_names"


@lru_cache(maxsize=1)
def _earlier_topics() -> dict[str, str]:
    """The topic each tag of one exact wording ("term.toronto") came from ("place.toronto"), from the vocabulary's own list."""
    with (Path(__file__).parent / "ingest_v2" / "tag_vocab" / "tag_groups.tsv").open(encoding="utf-8") as rows:
        columns = (line.rstrip("\n").split("\t") for line in rows)
        return {c[0]: c[2] for c in columns if len(c) > 2 and c[0].startswith("term.")}


def _topic_of(topic_key: str | None) -> str:
    key = topic_key or ""
    return _earlier_topics().get(key, key) if key.startswith("term.") else key


def minor_tag(topic_key: str | None) -> bool:
    """A place or a court: true of most decisions, so it is listed after the topics that tell decisions apart."""
    return bool(_MINOR_TOPIC.match(_topic_of(topic_key)))


HIDDEN_TAG_CONTEXTS = {"case_name", "citation", "law_title", "org_name"}

# Words of a case title that are not a party's own name: the Crown side, role words and joining words. A tag hit on one of
# these is a real topic word (an "Immigration" topic in "Minister of Citizenship and Immigration v. X" stays visible).
_TITLE_WORDS_KEPT = {
    "canada", "minister", "citizenship", "immigration", "public", "safety", "emergency", "preparedness", "attorney", "general",
    "her", "his", "majesty", "king", "queen", "regina", "rex", "crown", "the", "of", "and", "et", "al", "in", "for", "on", "to", "re",
    "refugee", "protection", "board", "border", "services", "agency", "revenue", "national", "department", "ministre",
    "citoyennete", "immigration", "securite", "publique", "procureur", "general", "reine", "roi", "sa", "majeste", "la", "le", "les",
}


def _plain_word(word: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", word.lower()) if unicodedata.category(c) != "Mn")


def party_words(title: str | None) -> frozenset[str]:
    """The party-name words of a decision's title ("Ezokola v. Canada (Citizenship and Immigration)" gives {"ezokola"}):
    every word of the title that is not the Crown, a role word or a joining word, and not a short or all-number word."""
    words: set[str] = set()
    for w in re.findall(r"[^\W\d_][\w'’-]*", title or ""):
        for part in re.split(r"['’-]", w):
            p = _plain_word(part)
            if len(p) >= 4 and p not in _TITLE_WORDS_KEPT:
                words.add(p)
    return frozenset(words)


def party_name_hit(row: dict[str, Any], parties: frozenset[str]) -> bool:
    """True when the words a tag matched are only a party's name written with capital letters: "Ezokola" in the body of
    Ezokola v. Canada is the party, not the topic the tag names (Daniel, 18 Dec 2026). A lowercase word is never a party name."""
    surface = (row.get("surface") or "").strip()
    if not parties or not surface or row.get("tree_name") == "Places" or _topic_of(row.get("topic_key")).startswith("place."):
        return False  # a place stays a topic: "Quebec" in A.G. (Que.) v. Quebec Protestant School Boards is still the province
    words = re.findall(r"[^\W\d_][\w'’-]*", surface)
    if not words or not all(w[0].isupper() for w in words):
        return False
    return all(len(_plain_word(w)) >= 4 and _plain_word(w) in parties for w in words)


def hidden_tag_hit(row: dict[str, Any], parties: frozenset[str] | None = None) -> bool:
    """A tag hit the reader leaves out: words inside a case name, a report citation, the title of a law or the name of a
    body are not the decision's own words (Daniel, 17 Dec 2026), and nor is a party's own name. The hit stays stored; "Canada
    as party in case names" is by definition case-name words, so it is left out whatever its context flag says."""
    if (row.get("context") in HIDDEN_TAG_CONTEXTS) or row.get("name") == "Canada as party in case names" or _topic_of(row.get("topic_key")) == _CANADA_AS_PARTY:
        return True
    return bool(parties) and party_name_hit(row, parties or frozenset())


def details(db: Session, case_id: int) -> list[dict[str, Any]]:
    """Every field kept by the details reader, flattened: [{key, value}], newest run holding the decision."""
    return [
        dict(r)
        for r in _rows(
            db,
            """
            SELECT f.key, v.value ->> 'value' AS value
              FROM (SELECT fields FROM ingest_v2.case_metadata_all WHERE case_id = :c AND run_id IN (SELECT run_id FROM ingest_v2.metadata_all_runs WHERE state = 'finished') ORDER BY run_id DESC LIMIT 1) m,
                   LATERAL jsonb_each(m.fields) AS f(key, arr),
                   LATERAL jsonb_array_elements(f.arr) WITH ORDINALITY AS v(value, ord)
             ORDER BY f.key, v.ord
            """,
            {"c": case_id},
        )
        if r["value"]
    ]


def cited_by_count(db: Session, case_id: int) -> int:
    """Decisions that cite this one (distinct citing decisions, newest resolve run per citation)."""
    row = db.execute(
        text(live(db,
            "SELECT count(DISTINCT r.source_case_id) FROM ingest_v2.case_citation_resolutions r "
            + res_current("r") +
            " WHERE r.target_case_id = :c AND r.source_case_id <> :c AND r.resolution = 'resolved' "
            f"AND r.resolve_run_id = {RES_IDS}"
        )),
        {"c": case_id},
    ).scalar()
    return int(row or 0)


def home_counts(db: Session) -> dict[str, int]:
    """Counts for Home from the v3 tables (current rows only)."""
    sql = {
        "cases": "SELECT count(*) FROM public.cases",
        "paragraphs": "SELECT count(*) FROM ingest_v2.case_current c JOIN ingest_v2.paragraphs p ON p.version_id = c.version_id",
        "citations": f"SELECT coalesce(sum(d.citations_found), 0) FROM ingest_v2.citation_decisions d JOIN {CUR_CIT} cd ON cd.source_case_id = d.source_case_id AND cd.run_id = d.run_id",
        "linked_citations": (
            "SELECT count(*) FROM ingest_v2.case_citation_resolutions r " + res_current("r", whole_table=True) +
            f" WHERE r.resolution = 'resolved' AND r.resolve_run_id = {RES_IDS}"
        ),
        "statute_references": (
            "SELECT count(*) FROM ingest_v2.statute_refs s JOIN (SELECT source_case_id, max(run_id) AS rid "
            f"FROM ingest_v2.statute_refs WHERE run_id IN {FIN_STAT} GROUP BY source_case_id) m "
            "ON m.source_case_id = s.source_case_id AND m.rid = s.run_id"
        ),
        "tag_hits": f"SELECT coalesce(sum(d.hits_found), 0) FROM ingest_v2.tag_decisions d JOIN {CUR_TAG} ct ON ct.source_case_id = d.source_case_id AND ct.run_id = d.run_id",
    }
    return {name: int(db.execute(text(live(db, q))).scalar() or 0) for name, q in sql.items()}


def government(db: Session, case_id: int) -> dict[str, Any]:
    """Government side and result for the case panel: the sides table when it exists, otherwise worked out from the
    stored government_side detail and the stored ruling with the same logic the sides table will hold."""
    from .ingest_v2 import outcome_sides

    try:
        with db.begin_nested():
            rows = _rows(
                db,
                "SELECT government_side, government_result, winner_side FROM ingest_v2.case_outcome_sides "
                "WHERE case_id = :c ORDER BY run_id DESC LIMIT 1",
                {"c": case_id},
            )
        if rows:
            r = rows[0]
            return {"role": r["government_side"], "result": r["government_result"], "winner": r["winner_side"]}
    except Exception:  # noqa: BLE001 - the table is not created yet: use the fallback below
        pass
    found = decision_results.one(db, case_id)
    if not found:
        return {"role": None, "result": None, "winner": None}
    raw = next((d["value"] for d in details(db, case_id) if d["key"] == "government_side"), None)  # first stored value, as the SQL does
    side = outcome_sides.normalize_side(raw)
    result = decision_results.government_result(found["kind"], found["result"], found["flagged"], side)
    winner = outcome_sides.decide(found["result"], side).winner_side if result else None
    return {"role": side or "none", "result": result, "winner": winner}


JUDGE_KEYS = ("author", "panel_judge", "header_judge", "back_judge", "panel_member")  # who wrote the reasons comes before who sat


def panel_judge(db: Session, case_id: int) -> str | None:
    """The judge the search card and the filters use: the author of the reasons, else the first judge of the panel."""
    rows = details(db, case_id)
    for key in JUDGE_KEYS:
        for d in rows:
            if d["key"] == key:
                return d["value"]
    return None


def author_line(db: Session, case_id: int) -> str | None:
    """The decision maker line of the reader cover: every author of the reasons ("Abella and Moldaver"), "The Court" for a
    decision by the Court, else the same judge as panel_judge."""
    rows = details(db, case_id)
    authors = list(dict.fromkeys(d["value"] for d in rows if d["key"] == "author"))
    if authors:
        if len(authors) > 4:  # a decision with many joint authors: the first three, then the number left
            return ", ".join(authors[:3]) + f" and {len(authors) - 3} others"
        return authors[0] if len(authors) == 1 else ", ".join(authors[:-1]) + " and " + authors[-1]
    if any(d["key"] == "by_the_court" for d in rows):
        return "The Court"
    # no stated author and more than one judge sat: the reasons are the Court's, and the first name on a list of the bench
    # is not their author ("Bench of 8" or "Abella" for a nine-judge decision)
    sat = {n.strip().lower() for d in rows if d["key"] == "panel_judge" for n in str(d["value"] or "").split(";") if n.strip()}
    if len(sat) > 1:
        return "The Court"
    for key in JUDGE_KEYS[1:]:
        for d in rows:
            if d["key"] == key:
                return d["value"]
    return None


# SQL fragments for the search filters and result cards (alias c = public.cases). Scalar subqueries on indexed case ids.
_MD = "(SELECT m.fields FROM ingest_v2.case_metadata_all m WHERE m.case_id = c.id AND m.run_id IN (SELECT run_id FROM ingest_v2.metadata_all_runs WHERE state = 'finished') ORDER BY m.run_id DESC LIMIT 1)"


def sql_side(raw: str) -> str:
    """SQL twin of outcome_sides.normalize_side: applicant | respondent | NULL from the stored government_side text."""
    b = f"(coalesce({raw}, '') ~* '(^|[^a-z-])(applicant|appellant|plaintiff)($|[^a-z-])')"
    r = f"(coalesce({raw}, '') ~* '(^|[^a-z-])(respondent|defendant)($|[^a-z-])')"
    return f"(CASE WHEN {b} AND NOT {r} THEN 'applicant' WHEN {r} AND NOT {b} THEN 'respondent' END)"


SQL_SIDE = sql_side(f"{_MD} -> 'government_side' -> 0 ->> 'value'")
SQL_JUDGE = (
    f"coalesce({_MD} -> 'author' -> 0 ->> 'value', {_MD} -> 'panel_judge' -> 0 ->> 'value', "
    f"{_MD} -> 'header_judge' -> 0 ->> 'value', {_MD} -> 'back_judge' -> 0 ->> 'value', {_MD} -> 'panel_member' -> 0 ->> 'value')"
)
_LATEST_DETAILS = (
    "(SELECT DISTINCT ON (case_id) case_id, fields FROM ingest_v2.case_metadata_all WHERE run_id IN (SELECT run_id FROM ingest_v2.metadata_all_runs WHERE state = 'finished') ORDER BY case_id, run_id DESC)"
)


def government_results(db: Session, among: str = "TRUE") -> str:
    """(case_id, result) for the decisions `among` keeps: won, lost, mixed, or NULL. Only the small government_side text goes
    through the per-decision sort (not the whole metadata document), and the side is worked out once per row."""
    return (
        f"(SELECT g.case_id, {decision_results.sql_government_result('o', 'sd.s')} AS result "
        "FROM (SELECT DISTINCT ON (case_id) case_id, "
        "fields -> 'government_side' -> 0 ->> 'value' AS gside FROM ingest_v2.case_metadata_all "
        f"WHERE run_id IN (SELECT run_id FROM ingest_v2.metadata_all_runs WHERE state = 'finished') AND {among} "
        "ORDER BY case_id, run_id DESC) g "
        f"JOIN {decision_results.results_table(db, among)} o ON o.case_id = g.case_id "
        f"JOIN LATERAL (SELECT {sql_side('g.gside')} AS s) sd ON true)"
    )


def where_government(db: Session, param: str = ":government_outcome") -> str:
    """Set-based filter on who won."""
    return f"c.id IN (SELECT w.case_id FROM {government_results(db)} w WHERE w.result = {param})"


def government_counts(db: Session, ids_param: str) -> str:
    """How many of the listed decisions the government won and lost."""
    listed = f"case_id = ANY(CAST({ids_param} AS integer[]))"
    return f"SELECT w.result AS label, count(*) AS n FROM {government_results(db, listed)} w WHERE w.result IN ('won', 'lost') GROUP BY w.result"


def where_law(section: bool) -> str:
    """Decisions that refer to a law (:law_names, lower case; :law_key when the site knows it by a key), or to one section of it
    (:law_section, with whatever stands below it: 25 finds 25(1), not 25.1)."""
    pinned = " AND (s.address = :law_section OR s.address LIKE :law_section_below)" if section else ""
    return (
        "c.id IN (SELECT x.source_case_id FROM (SELECT DISTINCT s.run_id, s.source_case_id FROM ingest_v2.statute_refs s "
        "WHERE s.link_status = 'linked' AND NOT s.held_out AND s.law_id IN (SELECT lv.law_id FROM ingest_v2.law_versions lv "
        "WHERE lv.instrument_key = :law_key OR lv.law_id = :law_id OR lower(lv.title) = ANY(CAST(:law_names AS text[])) "
        f"OR lower(lv.short_title) = ANY(CAST(:law_names AS text[]))){pinned}) x WHERE {stat_current('x')})"
    )


def where_decision(db: Session, param: str = ":decision_outcome") -> str:
    """Decisions the court allowed, dismissed, or allowed in part ("mixed")."""
    return f"c.id IN (SELECT o.case_id FROM {decision_results.results_table(db)} o WHERE {decision_results.sql_filter_word('o')} = {param})"


def where_docket(param: str = ":docket") -> str:
    """Decisions with this court file number. A joined decision lists several, so every stored one is read."""
    return (
        f"(c.docket_number ILIKE {param} OR c.id IN (SELECT m.case_id FROM {_LATEST_DETAILS} m "
        f"WHERE (m.fields -> 'docket')::text ILIKE {param}))"
    )


def where_judge(param: str = ":judge") -> str:
    return (
        f"c.id IN (SELECT m.case_id FROM {_LATEST_DETAILS} m WHERE coalesce(m.fields -> 'author' -> 0 ->> 'value', "
        f"m.fields -> 'panel_judge' -> 0 ->> 'value', m.fields -> 'header_judge' -> 0 ->> 'value', "
        f"m.fields -> 'back_judge' -> 0 ->> 'value', m.fields -> 'panel_member' -> 0 ->> 'value') ILIKE {param})"
    )


def where_cites_text(param: str = ":cites") -> str:
    return (
        "c.id IN (SELECT cited.source_case_id FROM ingest_v2.case_citations cited "
        + cit_current("cited") +
        f" WHERE cited.run_id IN {FIN_CIT} "
        f"AND (cited.citation_text ILIKE {param} OR cited.normalized ILIKE {param}))"
    )


def where_cites_case(param: str = ":cites_case_id") -> str:
    return (
        "c.id IN (SELECT r.source_case_id FROM ingest_v2.case_citation_resolutions r "
        + res_current("r") +
        f" WHERE r.resolve_run_id = {RES_IDS} "
        f"AND r.target_case_id = {param} AND r.resolution = 'resolved')"
    )


def sql_has_tag(index: int) -> str:
    """Filter: the decision has the tag with this name, or a longer one with its words in it, as in filter_index.Filters.tagged
    (tags arrive as snake_case words in :tag_N / :tag_N_sp). Words inside a case name, a citation or a law's title do not count."""
    def words(column: str) -> str:
        return f"(' ' || regexp_replace({column}, '[^[:alnum:]]+', ' ', 'g') || ' ')"

    asked = f"trim({words(f'CAST(:tag_{index}_sp AS text)')})"
    return (
        f"c.id IN (SELECT x{index}.source_case_id FROM (SELECT DISTINCT h{index}.run_id, h{index}.source_case_id "
        f"FROM ingest_v2.tag_topics tt{index} JOIN ingest_v2.tag_hits h{index} "
        f"ON h{index}.run_id = tt{index}.run_id AND h{index}.topic_key = tt{index}.topic_key AND h{index}.context IS NULL "
        f"WHERE tt{index}.run_id IN {FIN_TAG} AND (lower(tt{index}.name) IN (:tag_{index}_sp, :tag_{index}) "
        f"OR {words(f'lower(tt{index}.name)')} LIKE ANY (ARRAY['% ' || {asked} || ' %', '% ' || {asked} || 's %']))) x{index} "
        f"{tag_current(f'x{index}', f'ct{index}')})"
    )


def incoming_citation_rows(db: Session, case_id: int) -> list[dict[str, Any]]:
    """Mentions of this decision in other decisions (newest resolve run), one row per resolved citation."""
    return [
        dict(r)
        for r in _rows(
            db,
            f"""
            SELECT cc.cite_id, r.source_case_id, r.target_case_id, cc.kind, cc.citation_text, cc.normalized,
                   cc.offset_start, cc.offset_end
              FROM ingest_v2.case_citation_resolutions r JOIN ingest_v2.case_citations cc ON cc.cite_id = r.cite_id
              {res_current('r')}
             WHERE r.target_case_id = :c AND r.source_case_id <> :c AND r.resolution = 'resolved'
               AND r.resolve_run_id = {RES_IDS}
             ORDER BY r.source_case_id, cc.offset_start
            """,
            {"c": case_id},
        )
    ]


def out_degree(db: Session, case_id: int) -> int:
    row = db.execute(
        text(f"SELECT count(*) FROM ingest_v2.case_citations WHERE source_case_id = :c AND run_id = (SELECT max(run_id) FROM ingest_v2.citation_decisions WHERE source_case_id = :c AND read_status = 'read' AND run_id IN {FIN_CIT})"),
        {"c": case_id},
    ).scalar()
    return int(row or 0)
