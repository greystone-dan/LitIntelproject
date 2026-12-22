INSERT INTO cases(id,title,citation,court,date,full_text) VALUES (1,'A v. Minister','2020 FC 1','FC','2020-05-01','[1] Intro para with Baker v. Canada, 2 SCR 817 at para 5 and IRPA s 96 here.
[2] Second paragraph.'),
 (2,'Baker v. Canada','[1999] 2 SCR 817','SCC','1999-07-09','[1] one\n[2] two\n[5] five text of Baker.');
INSERT INTO ingest_v2.runs(mode,code_commit,chunker_version,selection,decisions_planned) VALUES ('full','c','1','s',2);
INSERT INTO ingest_v2.case_versions(case_id,run_id,court,source_sha256,source_length,output_sha256,chunker_version,numbering,status) VALUES (1,1,'FC','a',10,'b','1','bracket','passed'),(2,1,'SCC','a',10,'b','1','bracket','passed');
INSERT INTO ingest_v2.case_current(case_id,version_id,run_id) VALUES (1,1,1),(2,2,1);
INSERT INTO ingest_v2.parts(version_id,part_index,kind,start_offset,end_offset) VALUES (1,0,'main',0,50),(2,0,'main',0,50);
INSERT INTO ingest_v2.headings(version_id,heading_index,part_index,level,style,text,start_offset,end_offset) VALUES (1,0,0,1,'caps','INTRODUCTION',0,12);
INSERT INTO ingest_v2.paragraphs(version_id,paragraph_index,part_index,heading_index,number,kind,start_offset,end_offset,text,text_sha256) VALUES
 (1,0,0,0,1,'numbered',0,70,'[1] Intro para with Baker v. Canada, 2 SCR 817 at para 5 and IRPA s 96 here.','x'),
 (1,1,0,0,2,'numbered',71,95,'[2] Second paragraph.','x'),
 (2,0,0,NULL,5,'numbered',0,30,'[5] five text of Baker.','x');
INSERT INTO ingest_v2.citation_runs(code_commit,reader_version,reader_sha256,chunker_version,source,scope,decisions_planned,citations_planned) VALUES ('c','r','s','1','src','sc',1,1);
INSERT INTO ingest_v2.case_citations(run_id,source_case_id,case_version_id,row_seq,offset_start,offset_end,kind,citation_text,confidence,status,normalized,pinpoint) VALUES (1,1,1,0,26,60,'case','Baker v. Canada, 2 SCR 817 at para 5',0.9,'sure','[1999] 2 SCR 817','at para 5');
INSERT INTO ingest_v2.citation_resolve_runs(code_commit,resolver_version,resolver_sha256,citation_run_id,source,scope,library_decisions,citations_planned,parts_planned) VALUES ('c','r','s',1,'src','sc',2,1,1);
INSERT INTO ingest_v2.case_citation_resolutions(resolve_run_id,cite_id,part_seq,source_case_id,resolution,target_case_id,rung) VALUES (1,1,0,1,'resolved',2,'reporter');
INSERT INTO ingest_v2.case_citation_pinpoints(pin_run_id,resolution_id,cite_id,source_case_id,target_case_id,raw,paragraphs,pages,open_ended,capped,year_dropped,found,missing,indexes,ambiguous,status,parser_version,code_commit,label) VALUES (1,1,1,1,2,'at para 5','{5}','{}',false,false,false,'{5}','{}','{0}','{}','ok','p','c','para 5');
INSERT INTO ingest_v2.metadata_all_runs(code_commit,reader_version,reader_sha256,chunker_version,selection,decisions_planned) VALUES ('c','r','s','1','s',2);
INSERT INTO ingest_v2.case_metadata_all(case_id,run_id,court,source_sha256,source_length,output_sha256,reader_version,status,fields) VALUES
 (1,1,'FC','a',10,'b','r','passed','{"judge":[{"value":"Justice Smith"}],"government_side":[{"value":"respondent"}],"docket":[{"value":"IMM-1-20"}]}'),
 (2,1,'SCC','a',10,'b','r','passed','{}');
INSERT INTO ingest_v2.outcome_runs(code_commit,reader_version,reader_sha256,base_sha256,selection,decisions_planned,rows_written,decisions_same,results_sha256) VALUES ('c','r','s','b','s',2,2,0,'h');
INSERT INTO ingest_v2.case_outcomes(case_id,run_id,court,source_sha256,source_length,reader_version,outcome,flagged,reason) VALUES (1,1,'FC','a',10,'r','dismissed',false,'agree-sure'),(2,1,'SCC','a',10,'r','granted',false,'agree-sure');
INSERT INTO ingest_v2.law_runs(code_commit,reader_version,source_commit,selection,laws_planned) VALUES ('c','r','s','s',1);
INSERT INTO ingest_v2.law_versions(law_id,run_id,kind,title,source_sha256,flat_text,flat_sha256,reader_version,status,current_to) VALUES ('IRPA',1,'Act','Immigration and Refugee Protection Act','s','t','h','r','passed','2024-01-01');
INSERT INTO ingest_v2.law_parts(version_id,part_index,kind,start_offset,end_offset) VALUES (1,0,'body',0,10);
INSERT INTO ingest_v2.law_provisions(version_id,provision_index,part_index,zone,level,address,text,text_sha256,start_offset,end_offset,label) VALUES (1,0,0,'body','section','96','A Convention refugee is a person...','x',0,10,'96');
INSERT INTO ingest_v2.statute_runs(code_commit,extractor_version,link_version,source,scope,refs_planned) VALUES ('c','e','l','s','sc',1);
INSERT INTO ingest_v2.statute_refs(run_id,source_case_id,case_version_id,offset_start,offset_end,reference_text,link_status,link_level,law_id,instrument_key,normalized_reference,law_version_id,address,provision_index) VALUES (1,1,1,62,70,'IRPA s 96','linked','provision','IRPA','IRPA','IRPA s 96',1,'96',0);
INSERT INTO ingest_v2.tag_runs(code_commit,tagger_version,tagger_sha256,vocab_version,vocab_sha256,chunker_version,source,scope,decisions_planned,hits_planned) VALUES ('c','t','s','v','s','1','s','sc',1,1);
INSERT INTO ingest_v2.tag_topics(run_id,topic_key,name,tree,tree_name,level,path) VALUES (1,'t1','Procedural fairness','pf','Grounds',1,'Grounds > Procedural fairness');
INSERT INTO ingest_v2.tag_spellings(run_id,spelling_id,spelling,topic_key,lang,mode,origin) VALUES (1,1,'intro','t1','en','ci','written');
INSERT INTO ingest_v2.tag_hits(run_id,source_case_id,case_version_id,hit_seq,offset_start,offset_end,surface,spelling_id,topic_key,lang) VALUES (1,1,1,0,4,9,'Intro',1,'t1','en');

-- Runs are read only once finished; the citing decision is listed in its citation run.
INSERT INTO ingest_v2.citation_decisions(run_id,source_case_id,case_version_id,court,source_sha256,source_length,reader_version,read_status,citations_found) VALUES (1,1,1,'FC','a',10,'r','read',1);
UPDATE ingest_v2.citation_runs SET state='finished';
UPDATE ingest_v2.citation_resolve_runs SET state='finished';
UPDATE ingest_v2.statute_runs SET state='finished';
UPDATE ingest_v2.tag_runs SET state='finished';
UPDATE ingest_v2.metadata_all_runs SET state='finished';
INSERT INTO ingest_v2.tag_decisions(run_id,source_case_id,case_version_id,court,source_sha256,source_length,read_status,hits_found,topics_found) SELECT run_id,1,1,'FC','a',10,'read',1,1 FROM ingest_v2.tag_runs LIMIT 1;
