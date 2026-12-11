"""READ-ONLY export for the six-cell old-vs-new audit (2026-12-11, option B: 200 per cell).

SELECT only (the transaction is set READ ONLY; nothing is created, updated or deleted).
Writes into --out, a NEW folder (refuses if it exists), one .jsonl per table plus totals.txt.

Cells: court (FC, FCA, SCC) x era (decision year before 2010, 2010 on). Scope FC, FCA, SCC only.

Decision samples (chunks, metadata, outcomes, citations) come from ONE master ranking per cell:
decisions held in the pipeline v3 tables are ranked by md5(case id + SEED); decisions from the
first audit's fresh random draws go first within their cell (their reads can be reused), then
hash order. Chunks, metadata and citations take rank <= --per-cell (200); outcomes take
rank <= --outcome-per-cell (240, drawn 20% over because motions and costs orders cannot be scored).
Because the ranking is fixed, the first 100 of every cell are a subset of the 200.

Row-level samples (statutes, pinpoints) are drawn per cell the same way (fixed hash order,
at most 3 rows per decision): new statute rows 200 linked + 100 could_not_determine per cell,
old statute rows 200 per cell, new pinpoint rows 200 per cell, old pinpoint links 200 per cell.
Law text: --law-per-group provisions in each of four groups (Acts or regulations x current_to 2024
or later or earlier; "regulations" = title with Regulations, Rules, Order, Orders, By-law).
Tags: counts only per cell (no sample, nothing to read).
cell_totals.jsonl: whole-library counts per cell for scaling the sample rates.

Usage: python scripts/export_audit_cells.py --out D:\\ilit_v2_trial\\audit_cells_2026-12-11
"""
import argparse, json, sys
from pathlib import Path
from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

SEED = "audit-cells-2026-12-11"
COURTS = ("FC", "FCA", "SCC")
IDS_DIR = Path(__file__).resolve().parent / "audit_ids"
CTX_BEFORE, CTX_AFTER = 600, 300
MAX_PER_DECISION = 3

# cases.court spellings -> FC / FCA / SCC; era from the decision date year
COURT_SQL = """(case c.court when 'FC' then 'FC' when 'Federal Court' then 'FC'
    when 'FCA' then 'FCA' when 'Federal Court of Appeal' then 'FCA'
    when 'SCC' then 'SCC' when 'Supreme Court of Canada' then 'SCC' end)"""
ERA_SQL = "(case when left(c.date::text, 4)::int < 2010 then 'pre2010' else 'y2010on' end)"


class Out:
    def __init__(self, folder):
        self.folder = folder
        self.counts = {}

    def jsonl(self, name, rows):
        n = 0
        with (self.folder / (name + ".jsonl")).open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
                n += 1
        self.counts[name] = n
        print(name, n, flush=True)


def dicts(result):
    keys = list(result.keys())
    return [dict(zip(keys, r)) for r in result]


def window(full_text, start, end):
    if full_text is None or start is None:
        return None
    s = max(int(start) - CTX_BEFORE, 0)
    e = int(end if end is not None else start) + CTX_AFTER
    return {"text": full_text[s:e], "hit_start": int(start) - s, "hit_end": int(end if end is not None else start) - s}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--per-cell", type=int, default=200)
    ap.add_argument("--outcome-per-cell", type=int, default=240)
    ap.add_argument("--law-per-group", type=int, default=100)
    a = ap.parse_args()
    if a.out.exists():
        sys.exit("output folder exists; refusing to overwrite")
    a.out.mkdir(parents=True)
    out = Out(a.out)
    first = json.loads((IDS_DIR / "first_audit_fresh_by_layer.json").read_text())
    first_union = sorted({i for v in first.values() for i in v})
    top = max(a.per_cell, a.outcome_per_cell)

    from backend.database import SessionLocal
    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        db.execute(text("SET LOCAL statement_timeout = '45min'"))

        def q(sql, **p):
            return db.execute(text(sql), p)

        # master ranking per cell
        ranked = dicts(q(f"""
            select * from (
              select c.id as case_id, {COURT_SQL} as court, {ERA_SQL} as era,
                     row_number() over (partition by {COURT_SQL}, {ERA_SQL}
                       order by (case when c.id = any(:first) then 0 else 1 end), md5(c.id::text || :seed)) as rank
              from cases c join ingest_v2.case_current cc on cc.case_id = c.id
              where {COURT_SQL} is not null and c.date is not null
            ) r where r.rank <= :top order by court, era, rank""",
            first=first_union, seed=SEED, top=top))
        for r in ranked:
            r["reused"] = [layer for layer, ids in first.items() if r["case_id"] in set(ids)]
        out.jsonl("cell_ranking", ranked)
        by_layer = {
            "chunks": [r["case_id"] for r in ranked if r["rank"] <= a.per_cell],
            "metadata": [r["case_id"] for r in ranked if r["rank"] <= a.per_cell],
            "citations": [r["case_id"] for r in ranked if r["rank"] <= a.per_cell],
            "outcomes": [r["case_id"] for r in ranked if r["rank"] <= a.outcome_per_cell],
        }
        text_ids = sorted({i for v in by_layer.values() for i in v})

        rows = q("""select id, court, citation, date, docket_number, title, full_text from cases
                    where id = any(:ids) order by id""", ids=text_ids).all()
        out.jsonl("decisions", ({"case_id": r[0], "court": r[1], "citation": r[2], "date": r[3],
                                 "docket_number": r[4], "title": r[5], "full_text": r[6]} for r in rows))

        # 1 chunks
        ids = by_layer["chunks"]
        out.jsonl("old_chunks", dicts(q("""select case_id, chunk_set, chunk_index, chunk_label, paragraph_start,
                paragraph_end, text from case_chunks where case_id = any(:ids) order by case_id, chunk_set, chunk_index""", ids=ids)))
        vlist = [r[0] for r in q("select version_id from ingest_v2.case_current where case_id = any(:ids)", ids=ids)]
        out.jsonl("new_case_versions", dicts(q("""select version_id, case_id, court, citation, chunker_version, numbering,
                status, flags, missing_numbers from ingest_v2.case_versions where version_id = any(:v) order by case_id""", v=vlist)))
        out.jsonl("new_parts", dicts(q("""select version_id, part_index, kind, opinion_number, title, start_offset, end_offset
                from ingest_v2.parts where version_id = any(:v) order by version_id, part_index""", v=vlist)))
        out.jsonl("new_headings", dicts(q("""select version_id, heading_index, part_index, parent_index, level, label, style,
                text, start_offset, end_offset from ingest_v2.headings where version_id = any(:v) order by version_id, heading_index""", v=vlist)))
        out.jsonl("new_paragraphs", dicts(q("""select version_id, paragraph_index, part_index, heading_index, number, kind,
                start_offset, end_offset, text from ingest_v2.paragraphs where version_id = any(:v) order by version_id, paragraph_index""", v=vlist)))

        # 2 metadata
        ids = by_layer["metadata"]
        out.jsonl("old_metadata", dicts(q("""select c.id as case_id, c.court, c.citation, c.docket_number, c.date, c.title,
                c.metadata_json, (select json_agg(json_build_object('raw_name', j.raw_name, 'judge_profile_id', j.judge_profile_id))
                from case_judge_profiles j where j.case_id = c.id) as judge_links
                from cases c where c.id = any(:ids) order by c.id""", ids=ids)))
        out.jsonl("new_metadata", dicts(q("""select distinct on (case_id) metadata_id, run_id, case_id, court, citation, status,
                flags, held_fields, docket_number, decision_date, judge, fields from ingest_v2.case_metadata_all
                where case_id = any(:ids) order by case_id, run_id desc""", ids=ids)))

        # 3 outcomes
        ids = by_layer["outcomes"]
        out.jsonl("old_outcomes", dicts(q("""select case_id, classifier_version, decision_outcome, outcome_status, winner_side,
                loser_side, government_outcome, disposition_evidence, confidence, source
                from case_outcomes where case_id = any(:ids) order by case_id, classifier_version""", ids=ids)))
        out.jsonl("new_outcomes", dicts(q("""select distinct on (case_id) outcome_id, run_id, case_id, court, citation, reader_version,
                outcome, flagged, reason from ingest_v2.case_outcomes where case_id = any(:ids)
                order by case_id, run_id desc""", ids=ids)))

        # 4 statute references: new (200 linked + 100 could_not_determine per cell), old (200 per cell)
        newest = "(select max(run_id) from ingest_v2.statute_runs where state = 'finished')"
        stat = []
        for status, n in (("linked", 200), ("could_not_determine", 100)):
            stat += dicts(q(f"""select * from (
                  select x.*, row_number() over (partition by x.court, x.era order by x.h) as cell_rank from (
                    select r.ref_id, r.run_id, r.source_case_id, {COURT_SQL} as court, {ERA_SQL} as era,
                      r.offset_start, r.offset_end, r.reference_text, r.extract_result, r.extract_rule, r.instrument_key,
                      r.pinpoint, r.link_status, r.link_level, r.reason_code, r.law_id, r.law_version_id, r.address,
                      r.provision_index, r.link_rule, r.link_flags, r.held_out, c.full_text, lp.text as provision_text,
                      lv.title as law_title, md5(r.ref_id::text || :seed) as h,
                      row_number() over (partition by r.source_case_id order by md5(r.ref_id::text || :seed)) as per_dec
                    from ingest_v2.statute_refs r join cases c on c.id = r.source_case_id
                    left join ingest_v2.law_provisions lp on lp.version_id = r.law_version_id and lp.provision_index = r.provision_index
                    left join ingest_v2.law_versions lv on lv.version_id = r.law_version_id
                    where r.run_id = {newest} and r.link_status = :s and r.held_out = false
                      and {COURT_SQL} is not null and c.date is not null) x
                  where x.per_dec <= {MAX_PER_DECISION}) y where y.cell_rank <= :n order by court, era, cell_rank""",
                s=status, seed=SEED + "stat", n=n))
        for r in stat:
            r["context"] = window(r.pop("full_text"), r["offset_start"], r["offset_end"])
        out.jsonl("new_statute_sample", stat)
        old_stat = dicts(q(f"""select * from (
              select x.*, row_number() over (partition by x.court, x.era order by x.h) as cell_rank from (
                select s.id, s.source_case_id, {COURT_SQL} as court, {ERA_SQL} as era, s.offset_start, s.offset_end,
                  s.reference_text, s.normalized_reference, s.instrument_key, s.pinpoint, s.provision_section,
                  s.provision_subsection, s.provision_paragraph, s.reference_kind, s.statute_version_id,
                  st.title as statute_title, left(s.section_text, 1500) as section_text, c.full_text,
                  md5(s.id::text || :seed) as h,
                  row_number() over (partition by s.source_case_id order by md5(s.id::text || :seed)) as per_dec
                from statute_references s join cases c on c.id = s.source_case_id
                left join statute_versions sv on sv.id = s.statute_version_id
                left join statutes st on st.id = sv.statute_id
                where {COURT_SQL} is not null and c.date is not null and s.reference_text is not null) x
              where x.per_dec <= {MAX_PER_DECISION}) y where y.cell_rank <= 200 order by court, era, cell_rank""",
            seed=SEED + "oldstat"))
        for r in old_stat:
            r["context"] = window(r.pop("full_text"), r["offset_start"], r["offset_end"])
        out.jsonl("old_statute_sample", old_stat)

        # 5 law text: four groups, current version of each law
        out.jsonl("law_provisions_sample", dicts(q("""select * from (
              select lp.version_id, lv.law_id, lv.title, lv.current_to, lp.provision_index, lp.zone, lp.level, lp.label,
                lp.address, lp.marginal_note, lp.text, lp.status,
                (case when lv.title ~* '(regulations|rules|order|orders|by-law)' then 'regulation' else 'act' end) as kind,
                (case when lv.current_to >= '2024-01-01' then 'recent' else 'older' end) as consolidation,
                row_number() over (partition by (case when lv.title ~* '(regulations|rules|order|orders|by-law)' then 'regulation' else 'act' end),
                  (case when lv.current_to >= '2024-01-01' then 'recent' else 'older' end)
                  order by md5(lp.version_id::text || ':' || lp.provision_index::text || :seed)) as grp_rank
              from ingest_v2.law_provisions lp join ingest_v2.law_versions lv on lv.version_id = lp.version_id
              where lp.zone = 'body'
                and lv.version_id = (select max(x.version_id) from ingest_v2.law_versions x where x.law_id = lv.law_id)) z
            where z.grp_rank <= :n order by kind, consolidation, grp_rank""", seed=SEED + "law", n=a.law_per_group)))

        # 7 citations (decisions of the cell sample)
        ids = by_layer["citations"]
        out.jsonl("old_citations", dicts(q("""select id, source_case_id, target_case_id, citation_kind, citation_text,
                normalized_citation, anchor_citation_text, declared_alias, target_paragraph, target_chunk_id, provenance,
                offset_start, offset_end, unresolved from citations where source_case_id = any(:ids)
                order by source_case_id, offset_start, id""", ids=ids)))
        out.jsonl("new_citations", dicts(q("""select cite_id, run_id, source_case_id, row_seq, paragraph_number, offset_start,
                offset_end, kind, citation_text, normalized, identifiers, pinpoint, case_name, confidence, rule, status, flags
                from ingest_v2.case_citations where source_case_id = any(:ids)
                  and run_id = (select max(run_id) from ingest_v2.citation_runs where state = 'finished')
                order by source_case_id, row_seq""", ids=ids)))
        out.jsonl("new_resolutions", dicts(q("""select distinct on (r.cite_id) r.resolution_id, r.resolve_run_id, r.cite_id, r.part_seq,
                r.source_case_id, r.resolution, r.target_case_id, r.rung, r.reason, r.matched_key, r.name_check,
                r.candidate_case_id, r.anchor_cite_id, r.merged_row
                from ingest_v2.case_citation_resolutions r where r.source_case_id = any(:ids)
                order by r.cite_id, r.resolve_run_id desc, r.part_seq""", ids=ids)))

        # 8 pinpoints: new (200 per cell, status ok) and old (200 per cell, stored paragraph)
        def with_ctx(rows):
            for r in rows:
                r["context"] = window(r.pop("full_text"), r["offset_start"], r["offset_end"])
            return rows

        out.jsonl("new_pinpoint_sample", with_ctx(dicts(q(f"""select * from (
              select x.*, row_number() over (partition by x.court, x.era order by x.h) as cell_rank from (
                select p.pinpoint_id, p.cite_id, p.source_case_id, p.target_case_id, {COURT_SQL} as court, {ERA_SQL} as era,
                  p.raw, p.paragraphs, p.found, p.status, k.citation_text, k.offset_start, k.offset_end, c.full_text,
                  (select string_agg(pp.text, E'\\n--\\n' order by pp.paragraph_index) from ingest_v2.paragraphs pp
                     where pp.version_id = p.target_version_id and pp.paragraph_index = any(p.indexes)) as target_paragraph_text,
                  md5(p.pinpoint_id::text || :seed) as h,
                  row_number() over (partition by p.source_case_id order by md5(p.pinpoint_id::text || :seed)) as per_dec
                from ingest_v2.case_citation_pinpoints p join ingest_v2.case_citations k on k.cite_id = p.cite_id
                join cases c on c.id = p.source_case_id
                where p.status = 'ok' and p.pin_run_id = (select max(pin_run_id) from ingest_v2.case_citation_pinpoints)
                  and {COURT_SQL} is not null and c.date is not null) x
              where x.per_dec <= {MAX_PER_DECISION}) y where y.cell_rank <= 200 order by court, era, cell_rank""",
            seed=SEED + "newpin"))))
        out.jsonl("old_pinpoint_sample", with_ctx(dicts(q(f"""select * from (
              select x.*, row_number() over (partition by x.court, x.era order by x.h) as cell_rank from (
                select ci.id, ci.source_case_id, ci.target_case_id, {COURT_SQL} as court, {ERA_SQL} as era, ci.citation_text,
                  ci.target_paragraph, ci.target_chunk_id, ci.offset_start, ci.offset_end, ch.text as target_chunk_text, c.full_text,
                  md5(ci.id::text || :seed) as h,
                  row_number() over (partition by ci.source_case_id order by md5(ci.id::text || :seed)) as per_dec
                from citations ci join cases c on c.id = ci.source_case_id
                left join case_chunks ch on ch.id = ci.target_chunk_id
                where ci.target_paragraph is not null and ci.target_case_id is not null
                  and {COURT_SQL} is not null and c.date is not null) x
              where x.per_dec <= {MAX_PER_DECISION}) y where y.cell_rank <= 200 order by court, era, cell_rank""",
            seed=SEED + "oldpin"))))

        # 9 tags: counts per cell, whole library (no sample)
        out.jsonl("tags_by_cell", dicts(q(f"""
            with o as (select case_id, count(*) n, count(distinct value) v from case_tags group by case_id),
                 n as (select source_case_id as case_id, count(*) n, count(distinct topic_key) v
                       from ingest_v2.tag_hits group by source_case_id)
            select {COURT_SQL} as court, {ERA_SQL} as era, count(*) as decisions,
              count(o.case_id) as decisions_with_old_tags, coalesce(sum(o.n), 0) as old_tag_rows,
              count(n.case_id) as decisions_with_new_tags, coalesce(sum(n.n), 0) as new_tag_hits,
              coalesce(avg(o.v), 0) as old_mean_distinct_topics_per_decision, coalesce(avg(n.v), 0) as new_mean_distinct_topics_per_decision
            from cases c left join o on o.case_id = c.id left join n on n.case_id = c.id
            where {COURT_SQL} is not null and c.date is not null group by 1, 2 order by 1, 2""")))
        out.jsonl("tags_distinct_topics_by_cell", dicts(q(f"""
            select * from (
              select {COURT_SQL} as court, {ERA_SQL} as era, 'old' as side, count(distinct t.value) as distinct_topics
              from case_tags t join cases c on c.id = t.case_id where {COURT_SQL} is not null and c.date is not null group by 1, 2
              union all
              select {COURT_SQL}, {ERA_SQL}, 'new', count(distinct h.topic_key)
              from ingest_v2.tag_hits h join cases c on c.id = h.source_case_id where {COURT_SQL} is not null and c.date is not null group by 1, 2
            ) z order by court, era, side""")))

        # whole-library counts per cell, for scaling the sample rates
        totals = []
        for label, sql in (
            ("decisions", f"select {COURT_SQL} k1, {ERA_SQL} k2, count(*) n from cases c where {COURT_SQL} is not null and c.date is not null group by 1, 2"),
            ("old_statute_refs", f"select {COURT_SQL}, {ERA_SQL}, count(*) from statute_references s join cases c on c.id = s.source_case_id where {COURT_SQL} is not null and c.date is not null group by 1, 2"),
            ("new_statute_refs_linked", f"select {COURT_SQL}, {ERA_SQL}, count(*) from ingest_v2.statute_refs r join cases c on c.id = r.source_case_id where r.run_id = {newest} and r.link_status = 'linked' and {COURT_SQL} is not null and c.date is not null group by 1, 2"),
            ("new_statute_refs_could_not_determine", f"select {COURT_SQL}, {ERA_SQL}, count(*) from ingest_v2.statute_refs r join cases c on c.id = r.source_case_id where r.run_id = {newest} and r.link_status = 'could_not_determine' and {COURT_SQL} is not null and c.date is not null group by 1, 2"),
            ("old_citation_rows", f"select {COURT_SQL}, {ERA_SQL}, count(*) from citations ci join cases c on c.id = ci.source_case_id where {COURT_SQL} is not null and c.date is not null group by 1, 2"),
            ("old_citation_rows_linked", f"select {COURT_SQL}, {ERA_SQL}, count(*) from citations ci join cases c on c.id = ci.source_case_id where ci.target_case_id is not null and {COURT_SQL} is not null and c.date is not null group by 1, 2"),
            ("new_citation_rows", f"select {COURT_SQL}, {ERA_SQL}, count(*) from ingest_v2.case_citations k join cases c on c.id = k.source_case_id where k.run_id = (select max(run_id) from ingest_v2.citation_runs where state = 'finished') and {COURT_SQL} is not null and c.date is not null group by 1, 2"),
            ("new_pinpoint_ok_rows", f"select {COURT_SQL}, {ERA_SQL}, count(*) from ingest_v2.case_citation_pinpoints p join cases c on c.id = p.source_case_id where p.status = 'ok' and p.pin_run_id = (select max(pin_run_id) from ingest_v2.case_citation_pinpoints) and {COURT_SQL} is not null and c.date is not null group by 1, 2"),
            ("old_pinpoint_links", f"select {COURT_SQL}, {ERA_SQL}, count(*) from citations ci join cases c on c.id = ci.source_case_id where ci.target_paragraph is not null and ci.target_case_id is not null and {COURT_SQL} is not null and c.date is not null group by 1, 2"),
            ("old_outcome_rows_any", f"select {COURT_SQL}, {ERA_SQL}, count(distinct o.case_id) from case_outcomes o join cases c on c.id = o.case_id where {COURT_SQL} is not null and c.date is not null group by 1, 2"),
            ("new_outcome_rows_any", f"select {COURT_SQL}, {ERA_SQL}, count(distinct o.case_id) from ingest_v2.case_outcomes o join cases c on c.id = o.case_id where {COURT_SQL} is not null and c.date is not null group by 1, 2"),
        ):
            for k1, k2, n in q(sql):
                totals.append({"measure": label, "court": k1, "era": k2, "n": n})
        out.jsonl("cell_totals", totals)

    with (a.out / "totals.txt").open("w", encoding="utf-8") as f:
        for k, v in out.counts.items():
            f.write(f"{k}: {v} rows\n")
    print("done ->", a.out)


if __name__ == "__main__":
    main()
