import os, sys, json
os.environ["ILIT_READ_V3"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from backend import v3_read, reader_v3, citation_intel_v3, analytics_service
e = create_engine(sys.argv[1])
from backend.database import CaseTypeLabel
CaseTypeLabel.__table__.create(e, checkfirst=True)  # the search facets read this old table
with Session(e) as db:
    r = reader_v3.build_case_reader_data_v3(1, db)
    print("chunks", [(c.id, c.paragraph_start, c.chunk_label) for c in r.chunks])
    for c in r.citations:
        print("cit", c.citation_kind, c.citation_text, c.target_case_id, c.target_paragraphs, (c.target_chunk_text or "")[:30], c.chunk_id, c.offset_start, c.unresolved, list((c.layer_spans or {}).keys()))
    print("tags", [(t.category, t.value, t.score) for t in r.tags])
    print("meta", [(m.key, m.value) for m in r.extracted_metadata])
    print("metrics", r.metrics)
    print("cited by of case 2:", v3_read.cited_by_count(db, 2))
    print("gov", v3_read.government(db, 1))
    print("panel", json.dumps(analytics_service._search_case_detail_v3(db, db.get(analytics_service.Case, 1), "x"), default=str)[:400])
    print("overview", json.dumps(citation_intel_v3.overview(db, 2), default=str)[:500])
    print("timeline", citation_intel_v3.timeline(db, 2), "outcomes", citation_intel_v3.outcomes(db, 2))
    print("courts", citation_intel_v3.courts(db, 2), "judges", citation_intel_v3.judges(db, 2), "statutes", citation_intel_v3.statutes(db, 2))
    print("companions", citation_intel_v3.companions(db, 2), "table", citation_intel_v3.table(db, 2)["rows"][:1])
    print("home", v3_read.home_counts(db))
    print("stats", analytics_service._page_citation_counts(db, [1, 2]))
    from backend.reader_service import build_case_reader_data, get_case_statute_references
    d = build_case_reader_data(1, db)
    print("json bytes", len(d.model_dump_json()), "statute refs", [(c.citation_text, c.provision_text) for c in get_case_statute_references(1, db)])
    # a decision with no v3 rows must not fall back to old data
    from sqlalchemy import text
    db.execute(text("insert into cases(id,title,court,date,full_text,processing_status,language,created_at,source_type,source_name,source_id,dataset_version,upstream_license,jurisdiction) values (9,'None yet','FC','2020-01-01','[1] x','ready','en',now(),'x','x','9','1','x','CA')")); db.flush()
    e9 = build_case_reader_data(9, db)
    print("case without v3 rows:", len(e9.chunks), len(e9.citations), len(e9.tags))
    db.rollback()
    from backend import routes
    print("out", [(c.id, c.target_case_id, c.unresolved) for c in routes.get_case_outgoing_citations(1, db)])
    print("in", [(c.id, c.source_case_id) for c in routes.get_case_incoming_citations(2, db, None)])
    print("pass", len(routes.get_case_citation_passages(1, db)), "metrics", routes.get_case_citation_metrics(2, db))
    print("treat", routes.get_citation_treatment(1, db), "sim", routes.get_similar_paragraphs(1, 1, 10, db).results)
    for kw in ({"government_outcome": "won"}, {"decision_outcome": "dismissed"}, {"judge": "Smith"}, {"tags": "procedural_fairness"}, {"cites_case_id": 2}, {"cites": "Baker"}, {"court": "FC"}):
        res = analytics_service.fetch_analytics_search_cases(db, **kw)
        print("search", kw, [(r.get("case_id", r.get("id")), r["judge"], r["decision_outcome"], r["government_outcome"]) for r in res["results"]])
    print("tags", analytics_service.fetch_tag_suggestions(db, "proc"))
    db.rollback()
    # a court file number finds the decision through the stored v3 details
    found = analytics_service.fetch_analytics_search_cases(db, query="imm 1 2020")
    assert [r["case_id"] for r in found["results"]] == [1] and found["matched_in"] == "file number", found
    assert not analytics_service.fetch_analytics_search_cases(db, query="IMM-2-20")["results"]
    # a decision tagged again by a newer run counts once beside its tag, and a tag of one exact wording shows no category
    for table, change in (
        ("tag_runs", "{}"), ("tag_topics", '{"tree": "flat", "tree_name": "Exact words"}'), ("tag_spellings", "{}"), ("tag_decisions", "{}"), ("tag_hits", '{"hit_id": 900}'),
    ):
        db.execute(text(f"insert into ingest_v2.{table} select (jsonb_populate_record(x, CAST(:change AS jsonb) || '{{\"run_id\": 99}}')).* from ingest_v2.{table} x"), {"change": change})
    analytics_service._TAG_VOCABULARY_CACHE.update({"version": None, "rows": []})
    assert [(t["count"], t["category"]) for t in analytics_service.fetch_tag_suggestions(db, "proc")] == [(1, "")]
    analytics_service._TAG_VOCABULARY_CACHE.update({"version": None, "rows": []})
    db.rollback()
    # an often-cited case the library does not hold: its page counts the decision that cites it and shows the paragraph
    from backend import landmark_cases
    assert landmark_cases.listing(db) == []
    db.execute(text("insert into ingest_v2.case_citations(run_id,source_case_id,case_version_id,row_seq,offset_start,offset_end,kind,citation_text,confidence,status,normalized,paragraph_index,identifiers) values (1,1,1,9,61,70,'case','Cepeda',0.9,'sure','Cepeda',0,'{1998 CANLII 8667,157 FTR 35}')"))
    assert [(c["slug"], c["cited_by"]) for c in landmark_cases.listing(db)] == [("cepeda-gutierrez-1998", 1)]
    shown = landmark_cases.page(db, "cepeda-gutierrez-1998")
    assert [(r["case_id"], r["mentions"]) for r in shown["rows"]] == [(1, 1)] and (shown["rows"][0]["before"] or shown["rows"][0]["cited"]), shown
    assert [c.landmark_slug for c in reader_v3.build_case_reader_data_v3(1, db).citations if c.citation_text == "Cepeda"] == ["cepeda-gutierrez-1998"]
    # a tribunal decision that cites it is not counted: the page lists the three courts only
    landmark_cases._mentions_cache.clear(), landmark_cases._citing_cache.clear()
    db.execute(text("update cases set court = 'RAD' where id = 1"))
    assert landmark_cases.listing(db) == []
    landmark_cases._mentions_cache.clear(), landmark_cases._citing_cache.clear()
    db.rollback()
    # a newer citation run takes over only once its links are stored; until then the older run and its links stay
    links = [(c["cite_id"], c["target_case_id"]) for c in v3_read.citations(db, 1)]
    assert [target for _, target in links] == [2], links
    db.execute(text("insert into ingest_v2.citation_runs(code_commit,reader_version,reader_sha256,chunker_version,source,scope,decisions_planned,citations_planned) values ('c','r2','s','1','src','sc',1,1)"))
    new_run = db.execute(text("select max(run_id) from ingest_v2.citation_runs")).scalar()
    db.execute(text("insert into ingest_v2.citation_decisions(run_id,source_case_id,case_version_id,court,source_sha256,source_length,reader_version,read_status,citations_found) values (:r,1,1,'FC','a',10,'r2','read',0)"), {"r": new_run})
    db.execute(text("update ingest_v2.citation_runs set state='finished' where run_id = :r"), {"r": new_run})
    assert [(c["cite_id"], c["target_case_id"]) for c in v3_read.citations(db, 1)] == links and v3_read.cited_by_count(db, 2) == 1
    db.execute(text("insert into ingest_v2.citation_resolve_runs(code_commit,resolver_version,resolver_sha256,citation_run_id,source,scope,library_decisions,citations_planned,parts_planned) values ('c','r','s',:r,'src','sc',2,0,0)"), {"r": new_run})
    db.execute(text("update ingest_v2.citation_resolve_runs set state='finished' where citation_run_id = :r"), {"r": new_run})
    assert v3_read.citations(db, 1) == [] and v3_read.cited_by_count(db, 2) == 0
    print("link guard and file number: ok")
    db.rollback()
    # outcomes come from the older table until a run of outcome readings is stored; then every part of the site shows the readings
    from pathlib import Path
    from backend import decision_results
    schema = Path(v3_read.__file__).parent / "ingest_v2" / "outcome_reading_schema.sql"

    def shown(case_id=1):
        card = next(r for r in analytics_service.fetch_analytics_search_cases(db)["results"] if r["case_id"] == case_id)
        panel = analytics_service._search_case_detail_v3(db, db.get(analytics_service.Case, case_id), "x")["case"]
        field = next(m.value for m in reader_v3.build_case_reader_data_v3(case_id, db).extracted_metadata if m.key == "decision_outcome")
        citing = next((r["gov_result"] for r in citation_intel_v3._mentions(db, 2)), None)
        assert card["decision_outcome"] == panel["decision_outcome"] == field and card["government_outcome"] == panel["government_outcome"] == citing, (card, panel, field, citing)
        found = {word: [r["case_id"] for r in analytics_service.fetch_analytics_search_cases(db, decision_outcome=word)["results"]] for word in ("allowed", "dismissed")}
        won = [r["case_id"] for r in analytics_service.fetch_analytics_search_cases(db, government_outcome="won")["results"]]
        return card["decision_outcome"], card["government_outcome"], panel["outcome_quote"], found["dismissed"], won

    assert not decision_results.readings_stored(db) and shown() == ("dismissed", "won", None, [1], [1])
    db.connection().exec_driver_sql(schema.read_text(encoding="utf-8").replace("%", "%%"))
    decision_results._looked_at = 0.0
    assert not decision_results.readings_stored(db)  # the tables alone change nothing
    before = db.execute(text("select " + decision_results.latest_run(db))).scalar()
    decision_results._looked_at = 0.0
    for kind, result, flagged, quote, expected in (
        ("case", "dismissed", False, "The application is dismissed.", ("dismissed", "won", "The application is dismissed.", [1], [1])),
        ("case", "dismissed", True, None, ("dismissed (not certain)", None, None, [1], [])),
        ("motion", "granted_in_part", False, None, ("motion granted in part", None, None, [], [])),
        ("costs", None, False, None, ("decision on costs", None, None, [], [])),
        ("unknown", None, True, None, ("result not found", None, None, [], [])),
    ):
        run = db.execute(text("insert into ingest_v2.outcome_reading_runs(code_commit,reader_version,reader_sha256,french_sha256,selection,decisions_planned,rows_written,decisions_same,results_sha256) values ('c','4','s','f','s',1,1,0,'h') returning run_id")).scalar()
        db.execute(
            text("insert into ingest_v2.outcome_readings(case_id,run_id,court,source_sha256,source_length,reader_version,french_used,kind,result,flagged,reason,quote) values (1,:run,'FC','a',10,'4',false,:kind,:result,:flagged,'x',:quote)"),
            {"run": run, "kind": kind, "result": result, "flagged": flagged, "quote": quote},
        )
        assert shown() == expected, (kind, shown())
        assert db.execute(text("select " + decision_results.latest_run(db))).scalar() > before
    db.execute(text("update cases set court = 'RAD' where id = 2"))
    db.execute(text("update ingest_v2.case_outcomes set court = 'RAD' where case_id = 2"))
    older = db.execute(text(f"select result from {decision_results.results_table(db)} o where case_id = 2")).scalar()
    assert decision_results.one(db, 2)["result"] == older == "granted"  # RPD and RAD stay with the older table
    print("outcomes: ok")
    db.rollback()
