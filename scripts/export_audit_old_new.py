"""READ-ONLY export for the large old-vs-new audit (2026-12-11).

SELECT only (the transaction is set READ ONLY; nothing is created, updated or deleted).
Writes into --out, a NEW folder (refuses if it exists), one .jsonl per table plus totals.txt.
Every sample is drawn by this script in a fixed hash order (SEED below), so a re-run draws the
same rows. FC, FCA and SCC decisions only for the decision samples; the tag samples run over
every stored hit (including RPD and RAD) because the stored tag run covers them.

Samples (see audit-old-vs-new/LARGE_AUDIT_PLAN_2026-12-11.md):
  chunks     100 decisions per court, old chunk rows and new parts/headings/paragraphs
  metadata   120 fresh per court + the 240 already hand-read ids (scripts/audit_ids/)
  outcomes   100 fresh per court + the already graded ids (scripts/audit_ids/)
  citations  100 fresh per court + the 300 wave-0 ids (scripts/audit_ids/); old rows, new rows,
             newest resolution of each new row, pinpoints
  statutes   400 linked + 200 could_not_determine new rows, with the law text they land on
  law text   300 random stored provisions
  tags       about 1,500 old hits and 1,500 new hits, uniform over ALL hits
  extras     200 name_year links, 300 held short forms, 300 old and 300 new pinpoint rows,
             and every distinct citing-to-cited pair old and new (pairs_*.csv)

Usage: python scripts/export_audit_old_new.py --out D:\\ilit_v2_trial\\audit_old_new_2026-12-11
"""
import argparse, csv, json, sys
from pathlib import Path
from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

SEED = "audit-old-new-2026-12-11"
COURTS = ("FC", "FCA", "SCC")
IDS_DIR = Path(__file__).resolve().parent / "audit_ids"
CTX_BEFORE, CTX_AFTER = 600, 300


def read_ids(name):
    return {int(x) for x in (IDS_DIR / name).read_text().split() if x.strip()}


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

    def csv(self, name, header, rows):
        n = 0
        with (self.folder / (name + ".csv")).open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            for r in rows:
                w.writerow(r)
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
    a = ap.parse_args()
    if a.out.exists():
        sys.exit("output folder exists; refusing to overwrite")
    a.out.mkdir(parents=True)
    out = Out(a.out)

    from backend.database import SessionLocal
    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        db.execute(text("SET LOCAL statement_timeout = '30min'"))

        def q(sql, **p):
            return db.execute(text(sql), p)

        def fresh(per_court, exclude, salt):
            ids = []
            for c in COURTS:
                rows = q("""
                    select v.case_id from ingest_v2.case_current cc
                    join ingest_v2.case_versions v on v.version_id = cc.version_id
                    where v.court = :c order by md5(v.case_id::text || :seed) limit :n""",
                    c=c, seed=SEED + salt, n=per_court + len(exclude)).all()
                got = [r[0] for r in rows if r[0] not in exclude][:per_court]
                ids += got
            return ids

        known_meta, known_out, known_cite = read_ids("metadata_audited.txt"), read_ids("outcome_graded.txt"), read_ids("citation_wave0.txt")
        chunk_ids = fresh(100, set(), "chunks")
        meta_fresh = fresh(120, known_meta, "meta")
        out_fresh = fresh(100, known_out, "outcomes")
        cite_fresh = fresh(100, known_cite, "citations")
        meta_ids = sorted(set(meta_fresh) | known_meta)
        out_ids = sorted(set(out_fresh) | known_out)
        cite_ids = sorted(set(cite_fresh) | known_cite)
        text_ids = sorted(set(chunk_ids) | set(meta_fresh) | set(out_fresh) | set(cite_ids))
        out.jsonl("sample_ids", [{"sample": n, "fresh": f, "ids": i} for n, f, i in (
            ("chunks", chunk_ids, chunk_ids), ("metadata", meta_fresh, meta_ids),
            ("outcomes", out_fresh, out_ids), ("citations", cite_fresh, cite_ids))])

        # decision texts
        texts = {}
        rows = q("""select id, court, citation, date, docket_number, title, full_text from cases
                    where id = any(:ids) order by id""", ids=text_ids).all()
        for r in rows:
            texts[r[0]] = r[6]
        out.jsonl("decisions", ({"case_id": r[0], "court": r[1], "citation": r[2], "date": r[3],
                                 "docket_number": r[4], "title": r[5], "full_text": r[6]} for r in rows))

        # 1 chunks: old and new
        out.jsonl("old_chunks", dicts(q("""select case_id, chunk_set, chunk_index, chunk_label, paragraph_start,
                paragraph_end, text from case_chunks where case_id = any(:ids) order by case_id, chunk_set, chunk_index""",
                ids=chunk_ids)))
        vids = {r[0]: r[1] for r in q("select case_id, version_id from ingest_v2.case_current where case_id = any(:ids)",
                                       ids=chunk_ids)}
        vlist = list(vids.values())
        out.jsonl("new_case_versions", dicts(q("""select version_id, case_id, court, citation, chunker_version, numbering,
                status, flags, missing_numbers from ingest_v2.case_versions where version_id = any(:v) order by case_id""", v=vlist)))
        out.jsonl("new_parts", dicts(q("""select version_id, part_index, kind, opinion_number, title, start_offset, end_offset
                from ingest_v2.parts where version_id = any(:v) order by version_id, part_index""", v=vlist)))
        out.jsonl("new_headings", dicts(q("""select version_id, heading_index, part_index, parent_index, level, label, style,
                text, start_offset, end_offset from ingest_v2.headings where version_id = any(:v) order by version_id, heading_index""", v=vlist)))
        out.jsonl("new_paragraphs", dicts(q("""select version_id, paragraph_index, part_index, heading_index, number, kind,
                start_offset, end_offset, text from ingest_v2.paragraphs where version_id = any(:v) order by version_id, paragraph_index""", v=vlist)))

        # 2 metadata: old columns and judge links, new newest row per decision
        out.jsonl("old_metadata", dicts(q("""select c.id as case_id, c.court, c.citation, c.docket_number, c.date, c.title,
                c.metadata_json, (select json_agg(json_build_object('raw_name', j.raw_name, 'judge_profile_id', j.judge_profile_id))
                from case_judge_profiles j where j.case_id = c.id) as judge_links
                from cases c where c.id = any(:ids) order by c.id""", ids=meta_ids)))
        out.jsonl("new_metadata", dicts(q("""select distinct on (case_id) metadata_id, run_id, case_id, court, citation, status,
                flags, held_fields, docket_number, decision_date, judge, fields from ingest_v2.case_metadata_all
                where case_id = any(:ids) order by case_id, run_id desc""", ids=meta_ids)))

        # 3 outcomes
        out.jsonl("old_outcomes", dicts(q("""select case_id, classifier_version, decision_outcome, outcome_status, winner_side,
                loser_side, government_outcome, disposition_evidence, confidence, source
                from case_outcomes where case_id = any(:ids) order by case_id, classifier_version""", ids=out_ids)))
        out.jsonl("new_outcomes", dicts(q("""select distinct on (case_id) outcome_id, run_id, case_id, court, citation, reader_version,
                outcome, flagged, reason from ingest_v2.case_outcomes where case_id = any(:ids)
                order by case_id, run_id desc""", ids=out_ids)))

        # 4 statute references (new side; the old side is the statute read already run)
        stat = []
        for status, n in (("linked", 400), ("could_not_determine", 200)):
            stat += dicts(q("""select r.ref_id, r.run_id, r.source_case_id, v.court, r.offset_start, r.offset_end, r.reference_text,
                    r.extract_result, r.extract_rule, r.instrument_key, r.pinpoint, r.link_status, r.link_level, r.reason_code,
                    r.law_id, r.law_version_id, r.address, r.provision_index, r.link_rule, r.link_flags, r.held_out,
                    c.full_text, lp.text as provision_text, lv.title as law_title
                    from ingest_v2.statute_refs r
                    join ingest_v2.case_versions v on v.version_id = r.case_version_id
                    join cases c on c.id = r.source_case_id
                    left join ingest_v2.law_provisions lp on lp.version_id = r.law_version_id and lp.provision_index = r.provision_index
                    left join ingest_v2.law_versions lv on lv.version_id = r.law_version_id
                    where r.run_id = (select max(run_id) from ingest_v2.statute_runs where state = 'finished')
                      and r.link_status = :s and v.court in ('FC','FCA','SCC') and r.held_out = false
                    order by md5(r.ref_id::text || :seed) limit :n""", s=status, seed=SEED + "stat", n=n))
        for r in stat:
            r["context"] = window(r.pop("full_text"), r["offset_start"], r["offset_end"])
        out.jsonl("new_statute_sample", stat)

        # 5 law text
        out.jsonl("law_provisions_sample", dicts(q("""select lp.version_id, lv.law_id, lv.title, lv.current_to, lp.provision_index,
                lp.zone, lp.level, lp.label, lp.address, lp.marginal_note, lp.text, lp.status
                from ingest_v2.law_provisions lp join ingest_v2.law_versions lv on lv.version_id = lp.version_id
                where lp.zone = 'body' and lv.version_id = (select max(x.version_id) from ingest_v2.law_versions x where x.law_id = lv.law_id)
                order by md5(lp.version_id::text || ':' || lp.provision_index::text || :seed) limit 300""",
                seed=SEED + "law")))

        # 6 tags: uniform over all hits (row-level Bernoulli draw, then fixed hash order)
        old_tags = dicts(q("""select t.id, t.case_id, t.category, t.value, t.evidence, t.offset_start, t.offset_end,
                t.taxonomy_version, t.source, c.full_text from case_tags t join cases c on c.id = t.case_id
                where t.id in (select id from case_tags tablesample bernoulli (0.2) repeatable (20261211))
                order by md5(t.id::text || :seed) limit 1500""", seed=SEED + "oldtag"))
        for r in old_tags:
            r["context"] = window(r.pop("full_text"), r["offset_start"], r["offset_end"])
        out.jsonl("old_tags_sample", old_tags)
        new_tags = dicts(q("""select h.hit_id, h.run_id, h.source_case_id, h.offset_start, h.offset_end,
                h.surface, h.topic_key, h.lang, h.context as marked_context, h.in_heading, h.part_kind,
                tp.path as topic_path, tp.flags as topic_flags, c.full_text, c.court
                from (select * from ingest_v2.tag_hits tablesample bernoulli (0.02) repeatable (20261211)) h
                join ingest_v2.tag_topics tp on tp.run_id = h.run_id and tp.topic_key = h.topic_key
                join cases c on c.id = h.source_case_id
                order by md5(h.hit_id::text || :seed) limit 1500""", seed=SEED + "newtag"))
        for r in new_tags:
            r["context"] = window(r.pop("full_text"), r["offset_start"], r["offset_end"])
        out.jsonl("new_tags_sample", new_tags)

        # 7 citations
        out.jsonl("old_citations", dicts(q("""select id, source_case_id, target_case_id, citation_kind, citation_text,
                normalized_citation, anchor_citation_text, declared_alias, target_paragraph, target_chunk_id, provenance,
                offset_start, offset_end, unresolved from citations where source_case_id = any(:ids)
                order by source_case_id, offset_start, id""", ids=cite_ids)))
        out.jsonl("new_citations", dicts(q("""select cite_id, run_id, source_case_id, row_seq, paragraph_number, offset_start,
                offset_end, kind, citation_text, normalized, identifiers, pinpoint, case_name, confidence, rule, status, flags
                from ingest_v2.case_citations where source_case_id = any(:ids) and run_id = (select max(run_id) from ingest_v2.citation_runs where state = 'finished')
                order by source_case_id, row_seq""", ids=cite_ids)))
        out.jsonl("new_resolutions", dicts(q("""select distinct on (r.cite_id) r.resolution_id, r.resolve_run_id, r.cite_id, r.part_seq,
                r.source_case_id, r.resolution, r.target_case_id, r.rung, r.reason, r.matched_key, r.name_check,
                r.candidate_case_id, r.anchor_cite_id, r.merged_row
                from ingest_v2.case_citation_resolutions r where r.source_case_id = any(:ids)
                order by r.cite_id, r.resolve_run_id desc, r.part_seq""", ids=cite_ids)))
        out.jsonl("new_pinpoints", dicts(q("""select p.pinpoint_id, p.pin_run_id, p.resolution_id, p.cite_id, p.source_case_id,
                p.target_case_id, p.raw, p.paragraphs, p.pages, p.found, p.missing, p.ambiguous, p.status
                from ingest_v2.case_citation_pinpoints p where p.source_case_id = any(:ids)
                order by p.cite_id, p.pin_run_id desc""", ids=cite_ids)))

        # 8 citation extras (every row sampled gets its sentence from the decision text)
        def with_ctx(rows):
            for r in rows:
                r["context"] = window(r.pop("full_text"), r["offset_start"], r["offset_end"])
            return rows

        latest = "(select max(resolve_run_id) from ingest_v2.citation_resolve_runs where state = 'finished')"
        out.jsonl("extra_name_year_links", with_ctx(dicts(q(f"""select r.resolution_id, r.cite_id, r.source_case_id, r.target_case_id,
                r.matched_key, r.name_check, k.citation_text, k.case_name, k.offset_start, k.offset_end, t.title as target_title,
                t.citation as target_citation, c.full_text
                from ingest_v2.case_citation_resolutions r join ingest_v2.case_citations k on k.cite_id = r.cite_id
                join cases c on c.id = r.source_case_id join cases t on t.id = r.target_case_id
                where r.resolve_run_id = {latest} and r.resolution = 'resolved' and r.rung = 'name_year'
                order by md5(r.resolution_id::text || :seed) limit 200""", seed=SEED + "nameyear"))))
        out.jsonl("extra_held_short_forms", with_ctx(dicts(q(f"""select r.resolution_id, r.cite_id, r.source_case_id,
                r.candidate_case_id, r.reason, k.citation_text, k.case_name, k.offset_start, k.offset_end,
                t.title as candidate_title, t.citation as candidate_citation, c.full_text
                from ingest_v2.case_citation_resolutions r join ingest_v2.case_citations k on k.cite_id = r.cite_id
                join cases c on c.id = r.source_case_id left join cases t on t.id = r.candidate_case_id
                where r.resolve_run_id = {latest} and r.resolution = 'unresolved' and r.reason = 'short_form_competing_names'
                order by md5(r.resolution_id::text || :seed) limit 300""", seed=SEED + "held"))))
        out.jsonl("extra_old_pinpoint_links", with_ctx(dicts(q("""select ci.id, ci.source_case_id, ci.target_case_id, ci.citation_text,
                ci.target_paragraph, ci.target_chunk_id, ci.offset_start, ci.offset_end, ch.text as target_chunk_text, c.full_text
                from citations ci join cases c on c.id = ci.source_case_id join cases src on src.id = ci.source_case_id
                left join case_chunks ch on ch.id = ci.target_chunk_id
                where ci.target_paragraph is not null and ci.target_case_id is not null
                  and src.court in ('FC','FCA','SCC','Federal Court','Federal Court of Appeal','Supreme Court of Canada')
                order by md5(ci.id::text || :seed) limit 300""", seed=SEED + "oldpin"))))
        out.jsonl("extra_new_pinpoint_rows", with_ctx(dicts(q("""select p.pinpoint_id, p.cite_id, p.source_case_id, p.target_case_id,
                p.raw, p.paragraphs, p.found, p.status, k.citation_text, k.offset_start, k.offset_end, c.full_text,
                (select string_agg(pp.text, E'\\n--\\n' order by pp.paragraph_index) from ingest_v2.paragraphs pp
                   where pp.version_id = p.target_version_id and pp.paragraph_index = any(p.indexes)) as target_paragraph_text
                from ingest_v2.case_citation_pinpoints p join ingest_v2.case_citations k on k.cite_id = p.cite_id
                join cases c on c.id = p.source_case_id
                where p.status = 'ok' and p.pin_run_id = (select max(pin_run_id) from ingest_v2.case_citation_pinpoints)
                order by md5(p.pinpoint_id::text || :seed) limit 300""", seed=SEED + "newpin"))))

        # citing-to-cited pairs, whole library, FC/FCA/SCC citing decisions
        out.csv("pairs_old", ["source_case_id", "target_case_id"], q("""select distinct ci.source_case_id, ci.target_case_id
                from citations ci join cases s on s.id = ci.source_case_id
                where ci.target_case_id is not null and ci.source_case_id <> ci.target_case_id
                  and s.court in ('FC','FCA','SCC','Federal Court','Federal Court of Appeal','Supreme Court of Canada')
                order by 1, 2"""))
        out.csv("pairs_new_latest_resolve_run", ["source_case_id", "target_case_id"], q(f"""select distinct r.source_case_id, r.target_case_id
                from ingest_v2.case_citation_resolutions r
                where r.resolve_run_id = {latest} and r.resolution = 'resolved' and r.target_case_id <> r.source_case_id
                order by 1, 2"""))

        # totals for context
        tot = []
        for label, sql in (
            ("old case_tags rows", "select count(*) from case_tags"),
            ("old case_tags by taxonomy", "select taxonomy_version || ':' || count(*) from case_tags group by taxonomy_version"),
            ("new tag_hits rows", "select count(*) from ingest_v2.tag_hits"),
            ("new statute_refs by link_status", "select link_status || ':' || count(*) from ingest_v2.statute_refs group by link_status"),
            ("old citations rows", "select count(*) from citations"),
            ("new case_citations rows (all runs)", "select count(*) from ingest_v2.case_citations"),
            ("citation_resolve_runs finished", "select resolve_run_id::text || ' ' || resolver_version from ingest_v2.citation_resolve_runs where state='finished' order by 1"),
        ):
            tot.append((label, [r[0] for r in q(sql)]))
    with (a.out / "totals.txt").open("w", encoding="utf-8") as f:
        for k, v in out.counts.items():
            f.write(f"{k}: {v} rows\n")
        for label, vals in tot:
            f.write(f"{label}: {vals}\n")
    print("done ->", a.out)


if __name__ == "__main__":
    main()
