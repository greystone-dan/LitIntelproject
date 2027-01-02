# Generated Script Catalog

This file is generated from active `scripts/*.py` modules by `scripts/generate_script_catalog.py`. Do not edit it manually.

Run every script from the repository root with the project virtual environment. For database/network writers, read `--help`, use dry-run/preflight/limit options where available, and confirm no other bulk PostgreSQL writer is active.

Active scripts documented: 272

## Catalog

| Script | Class | Risk | Safe first command |
| --- | --- | --- | --- |
| `a2aj_case_importer.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\a2aj_case_importer.py --help` |
| `acquire_case_html.py` | Orchestration | database/network job runner | `.\venv\Scripts\python.exe scripts\acquire_case_html.py --list-jobs` |
| `adjudicate_fc_metadata.py` | Metadata adjudication | OpenAI and database writer | `.\venv\Scripts\python.exe scripts\adjudicate_fc_metadata.py --help` |
| `agent_harness.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\agent_harness.py --help` |
| `agent_policy.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\agent_policy.py --help` |
| `analyze_unlinked_citations.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\analyze_unlinked_citations.py --help` |
| `apply_judge_aliases.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\apply_judge_aliases.py --help` |
| `audit_discussion_unit_structure.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\audit_discussion_unit_structure.py --help` |
| `audit_fc_activity_motion_unknowns_openai.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\audit_fc_activity_motion_unknowns_openai.py --help` |
| `audit_fc_activity_openai.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\audit_fc_activity_openai.py --help` |
| `audit_fc_metadata_extraction.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\audit_fc_metadata_extraction.py --help` |
| `audit_paragraph_chunks.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\audit_paragraph_chunks.py --help` |
| `audit_self_citations.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\audit_self_citations.py --help` |
| `backfill_case_metadata_outcomes.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\backfill_case_metadata_outcomes.py --help` |
| `backfill_case_outcomes.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\backfill_case_outcomes.py --help` |
| `backfill_case_tags_v3.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\backfill_case_tags_v3.py --help` |
| `backfill_fc_case_metadata.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\backfill_fc_case_metadata.py --help` |
| `backfill_judge_profiles.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\backfill_judge_profiles.py --help` |
| `backfill_panel_judges.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\backfill_panel_judges.py --help` |
| `backfill_rpd_header.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\backfill_rpd_header.py --help` |
| `backfill_statute_instrument_keys.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\backfill_statute_instrument_keys.py --help` |
| `backfill_statute_provisions.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\backfill_statute_provisions.py --help` |
| `benchmark_case_citations.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\benchmark_case_citations.py --help` |
| `benchmark_citation_resolution.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\benchmark_citation_resolution.py --help` |
| `browser_smoke.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\browser_smoke.py --help` |
| `build_alert_digest.py` | Saved-search digest rendering | offline JSON input; filesystem output only; no database, network or sending | `.\venv\Scripts\python.exe scripts\build_alert_digest.py --help` |
| `build_case_family.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_case_family.py --help` |
| `build_case_fingerprints.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_case_fingerprints.py --help` |
| `build_case_reference_tables.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_case_reference_tables.py --help` |
| `build_cases_by_side.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_cases_by_side.py --help` |
| `build_changelog.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_changelog.py --help` |
| `build_citation_sample_candidate.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_citation_sample_candidate.py --help` |
| `build_core_immigration_set.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_core_immigration_set.py --help` |
| `build_discussion_unit_priority_lists.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_discussion_unit_priority_lists.py --help` |
| `build_fc_activity_audit_report.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_fc_activity_audit_report.py --help` |
| `build_fc_citation_gold_template.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_fc_citation_gold_template.py --help` |
| `build_fc_citation_seed.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_fc_citation_seed.py --help` |
| `build_fc_metadata_gold_set.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_fc_metadata_gold_set.py --help` |
| `build_filter_index.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_filter_index.py --help` |
| `build_five_case_citation_gold_candidate.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_five_case_citation_gold_candidate.py --help` |
| `build_label_habit.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_label_habit.py --help` |
| `build_landmark_cases.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_landmark_cases.py --help` |
| `build_law_names.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_law_names.py --help` |
| `build_law_priors.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_law_priors.py --help` |
| `build_law_shapes.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_law_shapes.py --help` |
| `build_mason_argument_citation_fixture.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_mason_argument_citation_fixture.py --help` |
| `build_mason_citation_review_ledger.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_mason_citation_review_ledger.py --help` |
| `build_outcome_french_readings.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_outcome_french_readings.py --help` |
| `build_paragraph_cited_by.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_paragraph_cited_by.py --help` |
| `build_points_of_law.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_points_of_law.py --help` |
| `build_position_layers.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_position_layers.py --help` |
| `build_position_preview.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_position_preview.py --help` |
| `build_position_preview_lf.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_position_preview_lf.py --help` |
| `build_position_tags.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_position_tags.py --help` |
| `build_refined_citations.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_refined_citations.py --help` |
| `build_search_index.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_search_index.py --help` |
| `build_statute_demand_report.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_statute_demand_report.py --help` |
| `build_statute_index.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_statute_index.py --help` |
| `build_treatment_distillation.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_treatment_distillation.py --help` |
| `build_treatment_review_packet.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_treatment_review_packet.py --help` |
| `build_treatment_teacher_fixture.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\build_treatment_teacher_fixture.py --help` |
| `chat_demo.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\chat_demo.py --help` |
| `check_appeal_detect.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\check_appeal_detect.py --help` |
| `check_argument_lists.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\check_argument_lists.py --help` |
| `check_citation_usage.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\check_citation_usage.py --help` |
| `check_generated_docs.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\check_generated_docs.py --help` |
| `check_outcome_reader.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\check_outcome_reader.py --help` |
| `check_saved_searches.py` | Saved-search alert check | bounded database reader; --apply writes unseen case alerts; dry-run is default | `.\venv\Scripts\python.exe scripts\check_saved_searches.py --help` |
| `check_site_tour.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\check_site_tour.py --help` |
| `check_tour_window.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\check_tour_window.py --help` |
| `chunk_cases.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\chunk_cases.py --help` |
| `ci_select.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\ci_select.py --help` |
| `classify_case_types.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\classify_case_types.py --help` |
| `classify_fc_activity.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\classify_fc_activity.py --help` |
| `compare_eval_runs.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\compare_eval_runs.py --help` |
| `compare_pipeline_case.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\compare_pipeline_case.py --help` |
| `curate_a2aj_cases.py` | A2AJ curation and canonical import | database writer | `.\venv\Scripts\python.exe scripts\curate_a2aj_cases.py --help` |
| `curate_a2aj_immigration_cases.py` | A2AJ curation and canonical import | database writer | `.\venv\Scripts\python.exe scripts\curate_a2aj_immigration_cases.py --help` |
| `daily_intake.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\daily_intake.py --help` |
| `deduplicate_a2aj.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\deduplicate_a2aj.py --help` |
| `dev_copy.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\dev_copy.py --help` |
| `discover_recent_case_themes.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\discover_recent_case_themes.py --help` |
| `discussion_units_ledger.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\discussion_units_ledger.py --help` |
| `download_reference_library.py` | Reference acquisition | network and filesystem writer | `.\venv\Scripts\python.exe scripts\download_reference_library.py --help` |
| `dry_run_paragraph_evidence_bridge.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\dry_run_paragraph_evidence_bridge.py --help` |
| `embed_a2aj_cases.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\embed_a2aj_cases.py --help` |
| `embed_documentation_appendices.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\embed_documentation_appendices.py --help` |
| `embed_local_chunks.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\embed_local_chunks.py --help` |
| `embed_openai_chunks.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\embed_openai_chunks.py --help` |
| `eval_models.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\eval_models.py --help` |
| `eval_position_rules.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\eval_position_rules.py --help` |
| `evaluate_case_structure.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\evaluate_case_structure.py --help` |
| `evaluate_citation_refinement.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\evaluate_citation_refinement.py --help` |
| `evaluate_data_quality.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\evaluate_data_quality.py --help` |
| `evaluate_discussion_unit_boundaries.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\evaluate_discussion_unit_boundaries.py --help` |
| `evaluate_fc_activity_deterministic.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\evaluate_fc_activity_deterministic.py --help` |
| `evaluate_fc_citation_extraction.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\evaluate_fc_citation_extraction.py --help` |
| `evaluate_retrieval.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\evaluate_retrieval.py --help` |
| `evaluate_retrieval_benchmark.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\evaluate_retrieval_benchmark.py --help` |
| `evaluate_statute_extraction.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\evaluate_statute_extraction.py --help` |
| `evaluate_statute_sections.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\evaluate_statute_sections.py --help` |
| `evidence_gate.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\evidence_gate.py --help` |
| `export_audit_cells.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\export_audit_cells.py --help` |
| `export_audit_old_new.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\export_audit_old_new.py --help` |
| `export_fc_activity_package.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\export_fc_activity_package.py --help` |
| `extract_a2aj_case_citations_resumable.py` | Citation extraction maintenance | database writer | `.\venv\Scripts\python.exe scripts\extract_a2aj_case_citations_resumable.py --help` |
| `extract_a2aj_provincial_acts.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\extract_a2aj_provincial_acts.py --help` |
| `extract_citation_network.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\extract_citation_network.py --help` |
| `extract_fc_citation_evidence.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\extract_fc_citation_evidence.py --help` |
| `extract_irpa_irpr_references.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\extract_irpa_irpr_references.py --help` |
| `fc_activity_backlog.py` | Orchestration | database/network job runner | `.\venv\Scripts\python.exe scripts\fc_activity_backlog.py --list-jobs` |
| `fc_activity_extractors.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fc_activity_extractors.py --help` |
| `fc_activity_laptop.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fc_activity_laptop.py --help` |
| `fc_activity_rolling.py` | Orchestration | database/network job runner | `.\venv\Scripts\python.exe scripts\fc_activity_rolling.py --list-jobs` |
| `fc_portal_collector.py` | Federal Court source acquisition | network and filesystem writer | `.\venv\Scripts\python.exe scripts\fc_portal_collector.py --help` |
| `fetch_fc_procedural_history.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\fetch_fc_procedural_history.py --help` |
| `fetch_position_texts.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\fetch_position_texts.py --help` |
| `fill_fca_headline_outcomes.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fill_fca_headline_outcomes.py --help` |
| `fill_paragraph_search.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fill_paragraph_search.py --help` |
| `find_overturned.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\find_overturned.py --help` |
| `fix_common.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fix_common.py --help` |
| `fix_french_metadata.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fix_french_metadata.py --help` |
| `fix_junk_judge_profiles.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fix_junk_judge_profiles.py --help` |
| `fix_junk_judges.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fix_junk_judges.py --help` |
| `fix_non_immigration_report.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fix_non_immigration_report.py --help` |
| `fix_own_caption_links.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fix_own_caption_links.py --help` |
| `fix_self_citations.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\fix_self_citations.py --help` |
| `flag_weak_short_form_links.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\flag_weak_short_form_links.py --help` |
| `generate_api_reference.py` | Documentation generation | read-only | `.\venv\Scripts\python.exe scripts\generate_api_reference.py` |
| `generate_schema_reference.py` | Documentation generation | read-only | `.\venv\Scripts\python.exe scripts\generate_schema_reference.py` |
| `generate_script_catalog.py` | Documentation generation | read-only | `.\venv\Scripts\python.exe scripts\generate_script_catalog.py` |
| `ilit_ingest.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\ilit_ingest.py --help` |
| `import_a2aj_decisions.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\import_a2aj_decisions.py --help` |
| `import_a2aj_full.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\import_a2aj_full.py --help` |
| `import_canlaw_staging.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\import_canlaw_staging.py --help` |
| `import_fc_decisions.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\import_fc_decisions.py --help` |
| `import_historical_statutes.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\import_historical_statutes.py --help` |
| `import_seed_cases_from_a2aj_api.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\import_seed_cases_from_a2aj_api.py --help` |
| `import_statutes.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\import_statutes.py --help` |
| `index_legislation.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\index_legislation.py --help` |
| `ingest_a2aj_api.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_a2aj_api.py --help` |
| `ingest_a2aj_citation_network.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_a2aj_citation_network.py --help` |
| `ingest_a2aj_parquet.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_a2aj_parquet.py --help` |
| `ingest_canlii_seed_cases.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_canlii_seed_cases.py --help` |
| `ingest_hf_fc_activity.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_hf_fc_activity.py --help` |
| `ingest_synthetic_cases.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_synthetic_cases.py --help` |
| `ingest_v2_citation_pinpoints.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_citation_pinpoints.py --help` |
| `ingest_v2_citation_resolve.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_citation_resolve.py --help` |
| `ingest_v2_citation_resolve_offline.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_citation_resolve_offline.py --help` |
| `ingest_v2_citations_create_tables.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_citations_create_tables.py --help` |
| `ingest_v2_citations_offline.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_citations_offline.py --help` |
| `ingest_v2_citations_undo.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_citations_undo.py --help` |
| `ingest_v2_citations_write.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_citations_write.py --help` |
| `ingest_v2_compare_stored.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_compare_stored.py --help` |
| `ingest_v2_constitution_offline.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_constitution_offline.py --help` |
| `ingest_v2_create_schema.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_create_schema.py --help` |
| `ingest_v2_fingerprints.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_fingerprints.py --help` |
| `ingest_v2_laws_create_tables.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_laws_create_tables.py --help` |
| `ingest_v2_laws_link_coverage.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_laws_link_coverage.py --help` |
| `ingest_v2_laws_link_offline.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_laws_link_offline.py --help` |
| `ingest_v2_laws_offline.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_laws_offline.py --help` |
| `ingest_v2_laws_undo.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_laws_undo.py --help` |
| `ingest_v2_laws_write.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_laws_write.py --help` |
| `ingest_v2_measures.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_measures.py --help` |
| `ingest_v2_metadata_all_write.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_metadata_all_write.py --help` |
| `ingest_v2_metadata_create_tables.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_metadata_create_tables.py --help` |
| `ingest_v2_metadata_offline.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_metadata_offline.py --help` |
| `ingest_v2_metadata_undo.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_metadata_undo.py --help` |
| `ingest_v2_metadata_write.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_metadata_write.py --help` |
| `ingest_v2_offline_run.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_offline_run.py --help` |
| `ingest_v2_outcome_create_tables.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_outcome_create_tables.py --help` |
| `ingest_v2_outcome_dry_run.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_outcome_dry_run.py --help` |
| `ingest_v2_outcome_readings.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_outcome_readings.py --help` |
| `ingest_v2_outcome_undo.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_outcome_undo.py --help` |
| `ingest_v2_outcome_write.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_outcome_write.py --help` |
| `ingest_v2_side_by_side.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_side_by_side.py --help` |
| `ingest_v2_site_coverage_check.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_site_coverage_check.py --help` |
| `ingest_v2_site_coverage_check2.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_site_coverage_check2.py --help` |
| `ingest_v2_statute_carry_build.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_statute_carry_build.py --help` |
| `ingest_v2_statute_create_tables.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_statute_create_tables.py --help` |
| `ingest_v2_statute_export.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_statute_export.py --help` |
| `ingest_v2_statute_undo.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_statute_undo.py --help` |
| `ingest_v2_statute_write.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_statute_write.py --help` |
| `ingest_v2_tag_groups.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_tag_groups.py --help` |
| `ingest_v2_tags_create_tables.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_tags_create_tables.py --help` |
| `ingest_v2_tags_offline.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_tags_offline.py --help` |
| `ingest_v2_tags_undo.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_tags_undo.py --help` |
| `ingest_v2_tags_write.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_tags_write.py --help` |
| `ingest_v2_undo_run.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_undo_run.py --help` |
| `ingest_v2_widen_courts.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_widen_courts.py --help` |
| `ingest_v2_write.py` | Source acquisition or canonical import | network and/or database writer | `.\venv\Scripts\python.exe scripts\ingest_v2_write.py --help` |
| `inspect_context_variants.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\inspect_context_variants.py --help` |
| `inspect_discussion_units.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\inspect_discussion_units.py --help` |
| `judge_alias_report.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\judge_alias_report.py --help` |
| `judge_reconciliation_report.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\judge_reconciliation_report.py --help` |
| `link_citation_pinpoints.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\link_citation_pinpoints.py --help` |
| `link_refined_citations.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\link_refined_citations.py --help` |
| `load_case_frames.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\load_case_frames.py --help` |
| `load_core150_layers.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\load_core150_layers.py --help` |
| `load_issue_maps.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\load_issue_maps.py --help` |
| `load_note_links.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\load_note_links.py --help` |
| `load_position_tags.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\load_position_tags.py --help` |
| `load_test_site.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\load_test_site.py --help` |
| `map_fc_seed_to_local_cases.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\map_fc_seed_to_local_cases.py --help` |
| `measure_refined_pinpoints.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\measure_refined_pinpoints.py --help` |
| `merge_argument_lists.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\merge_argument_lists.py --help` |
| `package_discussion_units_llm.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\package_discussion_units_llm.py --help` |
| `plan_self_citation_cleanup.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\plan_self_citation_cleanup.py --help` |
| `populate_fc_gold_case_ids.py` | Evaluation artifact maintenance | filesystem writer | `.\venv\Scripts\python.exe scripts\populate_fc_gold_case_ids.py --help` |
| `prepare_discussion_units_cohort.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\prepare_discussion_units_cohort.py --help` |
| `prepare_treatment_teacher_batch.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\prepare_treatment_teacher_batch.py --help` |
| `profile_reader.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\profile_reader.py --help` |
| `quick_search_engine.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\quick_search_engine.py --help` |
| `reacquire_source_html.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\reacquire_source_html.py --help` |
| `read_bug_reports.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\read_bug_reports.py --help` |
| `read_usage_log.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\read_usage_log.py --help` |
| `rebuild_citations_controlled.py` | Citation-only rebuild | database writer; dry-run is default and --apply requires explicit confirmation | `.\venv\Scripts\python.exe scripts\rebuild_citations_controlled.py --help` |
| `recompute_citation_metrics.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\recompute_citation_metrics.py --help` |
| `reextract_statute_references.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\reextract_statute_references.py --help` |
| `refresh_recent_5000_artifact.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\refresh_recent_5000_artifact.py --help` |
| `regenerate_docs.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\regenerate_docs.py --help` |
| `remove_redundant_judge_links.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\remove_redundant_judge_links.py --help` |
| `remove_self_case_citations.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\remove_self_case_citations.py --help` |
| `remove_self_citations.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\remove_self_citations.py --help` |
| `repair_glued_word_sections.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\repair_glued_word_sections.py --help` |
| `repair_range_word_sections.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\repair_range_word_sections.py --help` |
| `report_fc_activity_coverage.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\report_fc_activity_coverage.py --help` |
| `report_fc_activity_motion_unknowns.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\report_fc_activity_motion_unknowns.py --help` |
| `report_incomplete_short_form_anchors.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\report_incomplete_short_form_anchors.py --help` |
| `report_unresolved_citation_shapes.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\report_unresolved_citation_shapes.py --help` |
| `resolve_citation_targets.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\resolve_citation_targets.py --help` |
| `resolve_short_citation_targets.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\resolve_short_citation_targets.py --help` |
| `resplit_paragraph_chunks.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\resplit_paragraph_chunks.py --help` |
| `review_fc_activity_local.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\review_fc_activity_local.py --help` |
| `run_case_intelligence_request.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_case_intelligence_request.py --help` |
| `run_citation_rebuild_progress.py` | Orchestration | database/network job runner | `.\venv\Scripts\python.exe scripts\run_citation_rebuild_progress.py --list-jobs` |
| `run_discussion_units_cohort.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_discussion_units_cohort.py --help` |
| `run_fc_activity_openai_structured_pilot.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_fc_activity_openai_structured_pilot.py --help` |
| `run_jobs.py` | Standalone interval orchestration | DB-free scheduler; opt-in child commands may write or use network; defaults disabled | `.\venv\Scripts\python.exe scripts\run_jobs.py --list` |
| `run_live_analysis_mocks.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_live_analysis_mocks.py --help` |
| `run_local_paragraph_summary_baseline.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_local_paragraph_summary_baseline.py --help` |
| `run_model_paragraph_experiment.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_model_paragraph_experiment.py --help` |
| `run_outcome_checker.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_outcome_checker.py --help` |
| `run_overnight.py` | Orchestration | database/network job runner | `.\venv\Scripts\python.exe scripts\run_overnight.py --list-jobs` |
| `run_position_tags_library.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_position_tags_library.py --help` |
| `run_scc_text_only.py` | Orchestration | database/network job runner | `.\venv\Scripts\python.exe scripts\run_scc_text_only.py --list-jobs` |
| `run_treatment_teacher_batch.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_treatment_teacher_batch.py --help` |
| `run_v2_pipeline.py` | Orchestration | database/network job runner | `.\venv\Scripts\python.exe scripts\run_v2_pipeline.py --list-jobs` |
| `run_v2_pipeline_case.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_v2_pipeline_case.py --help` |
| `run_v2_text_only_fast.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\run_v2_text_only_fast.py --help` |
| `sample_pinpoint_forms.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\sample_pinpoint_forms.py --help` |
| `sample_statute_extraction.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\sample_statute_extraction.py --help` |
| `scheduled_intake_daemon.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\scheduled_intake_daemon.py --help` |
| `score_position_holder.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\score_position_holder.py --help` |
| `score_search_gold.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\score_search_gold.py --help` |
| `seed_tour_fixture.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\seed_tour_fixture.py --help` |
| `select_discussion_unit_cohort.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\select_discussion_unit_cohort.py --help` |
| `set_dev_pin.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\set_dev_pin.py --help` |
| `set_home_address.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\set_home_address.py --help` |
| `set_member_login.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\set_member_login.py --help` |
| `speed_probe.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\speed_probe.py --help` |
| `study_name_only_context.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\study_name_only_context.py --help` |
| `tag_cases.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\tag_cases.py --help` |
| `tag_cases_v2.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\tag_cases_v2.py --help` |
| `tag_cases_v3.py` | Canonical enrichment or maintenance | database writer unless dry-run is documented | `.\venv\Scripts\python.exe scripts\tag_cases_v3.py --help` |
| `top_unlinked_cited.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\top_unlinked_cited.py --help` |
| `train_learned_positions.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\train_learned_positions.py --help` |
| `train_learned_roles.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\train_learned_roles.py --help` |
| `train_role_correction.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\train_role_correction.py --help` |
| `unlink_impossible_citation_targets.py` | Utility | inspect implementation before execution | `.\venv\Scripts\python.exe scripts\unlink_impossible_citation_targets.py --help` |
| `verify_citation_extraction.py` | Evaluation, audit, or build artifact | usually read-only/filesystem output | `.\venv\Scripts\python.exe scripts\verify_citation_extraction.py --help` |
| `verify_fc_case_existence.py` | Source verification | network and filesystem output | `.\venv\Scripts\python.exe scripts\verify_fc_case_existence.py --help` |

## `scripts/a2aj_case_importer.py`

**Purpose:** A2AJ case law importer for Federal courts (FC, FCA, SCC, RAD, RPD). Loads A2AJ Canadian case law dataset, deduplicates against existing iLit cases, and reports how many new decisions per court would be added. This enables expansion of case database with 100k+ academic dataset cases.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\a2aj_case_importer.py --help
```

## `scripts/acquire_case_html.py`

**Purpose:** Bounded, resumable source-HTML acquisition for canonical cases.

**Operational class:** Orchestration

**Write/network risk:** database/network job runner

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\acquire_case_html.py --list-jobs
```

## `scripts/adjudicate_fc_metadata.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Metadata adjudication

**Write/network risk:** OpenAI and database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\adjudicate_fc_metadata.py --help
```

## `scripts/agent_harness.py`

**Purpose:** Small repo-local control plane for managed agent task runs.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\agent_harness.py --help
```

## `scripts/agent_policy.py`

**Purpose:** Fail-closed policy checks for managed-task command requests.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\agent_policy.py --help
```

## `scripts/analyze_unlinked_citations.py`

**Purpose:** Read-only study of case citations that have no target case in the library. Counts linked and unlinked case citations from FC, FCA and SCC decisions, sorts every unlinked row into a reason bucket, and writes a stratified sample for hand checking. Only SELECTs run, inside one READ ONLY transaction. No model, no network, no writes. Use --counts-only first: it skips the per-row bucketing and is quick. python scripts/analyze_unlinked_citations.py --counts-only python scripts/analyze_unlinked_citations.py --output-dir C:\ilit_backups\unlinked_study

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\analyze_unlinked_citations.py --help
```

## `scripts/apply_judge_aliases.py`

**Purpose:** Propose, apply or revert judge profile aliases (reversible; dry-run by default). Duplicate judge profiles (same person under different strings) are mapped onto one canonical profile in `judge_profile_aliases`. No profile or case link is rewritten or deleted. python scripts/apply_judge_aliases.py # dry run: print proposed merges python scripts/apply_judge_aliases.py --prune # dry run first: rule rows the current rules no longer propose python scripts/apply_judge_aliases.py --apply --expected-count N # write alias rows (needs Daniel's go); saves an undo file python scripts/apply_judge_aliases.py --undo data/db_fix_backups/judge_aliases_<stamp>.jsonl # delete exactly the rows that run wrote python scripts/apply_judge_aliases.py --prune --apply --expected-count N # delete those rows (e.g. Marc/Simon Noël) python scripts/apply_judge_aliases.py --revert # delete every source='rule' alias row (all runs, not one) The dry run lists every merge group with each member's case count, court and date span, and flags groups whose members sit in different courts (CROSS-COURT) or overlap in time while in different courts (OVERLAP): those are the ones that may be two different people. Read every group before approving.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\apply_judge_aliases.py --help
```

## `scripts/audit_discussion_unit_structure.py`

**Purpose:** Audit retained Discussion Unit reports for review-only structural risks.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\audit_discussion_unit_structure.py --help
```

## `scripts/audit_fc_activity_motion_unknowns_openai.py`

**Purpose:** Send all unknown FC Activity motions for bounded OpenAI subtype suggestions.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\audit_fc_activity_motion_unknowns_openai.py --help
```

## `scripts/audit_fc_activity_openai.py`

**Purpose:** Audit deterministic FC Activity events with a bounded OpenAI sample.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\audit_fc_activity_openai.py --help
```

## `scripts/audit_fc_metadata_extraction.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\audit_fc_metadata_extraction.py --help
```

## `scripts/audit_paragraph_chunks.py`

**Purpose:** Read-only audit of paragraph chunk rows: hanging headings, glued headings, missing numbering. For a seeded random sample of decisions per court it checks two row sets and prints per-court rates: stored - the "paragraph" rows now in the database fresh - the rows the current chunker would build from the decision text (``reader_paragraph_layout``) A row is flagged when: hang_end its last line is a heading ("II. Analysis", "DETERMINATION") that belongs to the next paragraph; hang_start a numbered paragraph row begins with heading text before its "[n]" marker; glued a heading and "[n]" share a row start ("I. Overview [1] The Applicant..."); gap paragraph numbers skip or repeat; unnumbered the decision has no usable numbered paragraphs at all. Nothing is written to the database. Examples: python scripts/audit_paragraph_chunks.py --court SCC --court FC --court FCA --per-court 100 --report audit.csv python scripts/audit_paragraph_chunks.py --text-json case_10452.json

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\audit_paragraph_chunks.py --help
```

## `scripts/audit_self_citations.py`

**Purpose:** Bounded, read-only audit of existing citation self-links.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\audit_self_citations.py --help
```

## `scripts/backfill_case_metadata_outcomes.py`

**Purpose:** Apply the current metadata and outcome extractor to every case with full text.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\backfill_case_metadata_outcomes.py --help
```

## `scripts/backfill_case_outcomes.py`

**Purpose:** Backfill the dedicated deterministic outcome table in bounded batches.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\backfill_case_outcomes.py --help
```

## `scripts/backfill_case_tags_v3.py`

**Purpose:** Backfill all cases with V3 legal tags. Resumable and idempotent.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\backfill_case_tags_v3.py --help
```

## `scripts/backfill_fc_case_metadata.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\backfill_fc_case_metadata.py --help
```

## `scripts/backfill_judge_profiles.py`

**Purpose:** Create canonical judge profiles from existing extracted case metadata.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\backfill_judge_profiles.py --help
```

## `scripts/backfill_panel_judges.py`

**Purpose:** Create one judge profile per panel member for multi-judge cases (SCC) and link them (dry-run by default). SCC cases store the whole panel in one field ("Wagner, Richard; Abella, Rosalie; ..."). The first profile backfill turned each distinct panel string into a single fake judge. This script splits the panel, finds or creates one profile per judge, and links each case to every panel member. Existing profiles and links are never edited or deleted; reruns add nothing new. python scripts/backfill_panel_judges.py # dry run, SCC python scripts/backfill_panel_judges.py --apply # write (needs Daniel's go) python scripts/backfill_panel_judges.py --courts FCA # panel = the "present" lines ("STRATAS J.A.") FCA decisions store the authoring judge in `judge` (already linked) and the full bench in `present`, one judge per line. Panel members reuse the profile of the same raw string ("NOËL J.A."), so no duplicates appear, and only "J.A." / "C.J." lines count (assessment officers and clerks are skipped).

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\backfill_panel_judges.py --help
```

## `scripts/backfill_rpd_header.py`

**Purpose:** Fix the panel member and place of hearing stored for Refugee Protection Division decisions. Dry run by default. The old extractor left RPD decision makers blank and let "place of hearing" run on through the cover page. This re-reads those two fields from the cover page (`backend.metadata._rpd_header_fields`) and updates only `metadata_json -> reader_extracted -> judge` and `-> place of hearing` on RPD cases. python scripts/backfill_rpd_header.py --limit 20 # dry run: print before/after for 20 cases python scripts/backfill_rpd_header.py --apply # write (needs Daniel's go for the live database) python scripts/backfill_rpd_header.py --revert-file undo.json # put the old values back

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\backfill_rpd_header.py --help
```

## `scripts/backfill_statute_instrument_keys.py`

**Purpose:** Fill statute_references.instrument_key for rows that name a registered act but were stored without a key. About 59% of statute_references have no instrument_key, and most of those name an act the registry already knows ("Patent Act", "Federal Court Rules", "Immigration and Refugee Protection Act, S.C. 2001, c. 27"). This resolves the act name with backend/instrument_resolver.py (exact normalized names only, court-aware for names shared with provincial acts) and writes only the instrument_key column, only where it is still NULL. Dry run by default (counts per instrument and samples). --apply first writes an undo file of every id and key it is about to set; --undo FILE puts those rows back to NULL, only where the key is still the one written.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\backfill_statute_instrument_keys.py --help
```

## `scripts/backfill_statute_provisions.py`

**Purpose:** Fill statute_references.provision_section/subsection/paragraph from the stored pinpoint. The provision_* columns were added after most references were stored, so about 99.9% of rows have a pinpoint such as "36(1)(a)" but an empty provision_section. Statute-consideration queries filter on provision_section and so find almost nothing. This derives the columns from the pinpoint with the same parser the extractor uses. It never changes the pinpoint, the instrument or any other column, and only touches rows whose provision_section is still NULL. Dry run by default (counts and samples only). Use --apply to write.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\backfill_statute_provisions.py --help
```

## `scripts/benchmark_case_citations.py`

**Purpose:** Bounded, read-only baseline for case-to-case citation extraction.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\benchmark_case_citations.py --help
```

## `scripts/benchmark_citation_resolution.py`

**Purpose:** Bounded, read-only benchmark for citation occurrence resolution.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\benchmark_citation_resolution.py --help
```

## `scripts/browser_smoke.py`

**Purpose:** Bounded browser smoke checks for the active Data Explorer workflow.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\browser_smoke.py --help
```

## `scripts/build_alert_digest.py`

**Purpose:** Build an offline saved-search digest from enriched JSON on stdin or --input.

**Operational class:** Saved-search digest rendering

**Write/network risk:** offline JSON input; filesystem output only; no database, network or sending

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_alert_digest.py --help
```

## `scripts/build_case_family.py`

**Purpose:** Build the case-family links the reader shows (data/case_family/links.csv), with fixed rules and no model. Offline, on the public A2AJ texts the library is built from: FC, FCA and SCC train.parquet (huggingface.co/datasets/a2aj/ canadian-case-law). --corpus is a folder holding either FC/train.parquet, FCA/train.parquet and SCC/train.parquet, or the daily intake's downloads (FC-<tag>.parquet ...; the newest of each court is used). No database, no network. python scripts/build_case_family.py --corpus /path/to/a2aj --out data/case_family/links.csv python scripts/build_case_family.py --corpus /path/to/a2aj --check Pairs read in full on 2026-12-28 (data/appeal_history/readings_2026-12-28.csv) where the Federal Court of Appeal ruled on the Federal Court decision are added as rule "read", whether or not the rules find them. --check grades the rules: Federal Court links against those readings (a reading of "not_this_decision" means the pair is wrong), Supreme Court links against the headnote of every Supreme Court decision that has one (the party rule is graded as if the headnote were absent).

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_case_family.py --help
```

## `scripts/build_case_fingerprints.py`

**Purpose:** Compute stored case fingerprints for cases that have none (batch job; not run by the live site). Dry run by default: it reports how many cases would be fingerprinted. Use --apply to write. Cheap and read-mostly: it reads cases.full_text and writes only case_fingerprints.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_case_fingerprints.py --help
```

## `scripts/build_case_reference_tables.py`

**Purpose:** Learn, from the library's own decisions, which numbers and names belong to which library decision. Reads and writes local files only. Usage: python scripts/build_case_reference_tables.py CASES.csv [--out backend/ingest_v2/case_reader/data] [--workers 4] CASES.csv needs id, court, citation, secondary_citation, title, date, docket_number, full_text (FC, FCA and SCC). Four tables come out, and hold only names, numbers and counts, never the words of a decision: known_numbers.csv second report numbers printed beside a library number: "174 DLR4TH 193" is 1999 2 SCR 817 known_case_names.csv full names printed beside the numbers of one case in 95% of cases or more. The case can be one the library does not hold ("Rasaratnam v. Canada", 1991 CANLII 13517): the linker then says which court decided it second_names.csv a name two or more decisions print beside a library number although the library title is another one known_short_names.csv short names ("Dunsmuir") that two or more decisions define, nine in ten for the same case Reading the whole library takes about 15 minutes on four cores.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_case_reference_tables.py --help
```

## `scripts/build_cases_by_side.py`

**Purpose:** Write the file behind the Cases by side pages (backend/cases_by_side.py) from the finished list of citations by side. The list is made offline, once: rules find the sentences where a judge says that a side cites a case and sort them by issue, and one reading by AI checks and completes the sorting. This script does none of that. It reads the list (one JSON line for each citation, after a first line with the areas, issues, points and cited cases), adds the counts and the search tables, and writes one file. No database and no network. The list holds sentences of decisions, so it never goes into the repository. python scripts/build_cases_by_side.py --entries cases_by_side_entries.jsonl.gz --out D:\ilit_search_index

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_cases_by_side.py --help
```

## `scripts/build_changelog.py`

**Purpose:** Build the About-page changelog from GitHub records plus hand-written entries. Inputs (all committed under data/changelog/): entries.json hand-written, plain-language entries. Each one lists the merged PRs ("#216"), commits (short sha) or work-history days it summarises. An entry that cites merged PRs takes the date of the latest one, so dates always match GitHub. skip.json merged PRs deliberately left out (docs-only, CI tweaks, reverts, scratch work), with a reason. github_records.json cache of merged PRs and commits, written by --refresh. Output: data/changelog/changelog.json, which the About page embeds. Nothing is fetched when the page is viewed. python scripts/build_changelog.py rebuild changelog.json from the committed inputs python scripts/build_changelog.py --refresh first pull merged PRs and commits from GitHub (GITHUB_TOKEN, or the gh CLI) python scripts/build_changelog.py --check exit 1 if changelog.json is out of date (used by tests) python scripts/build_changelog.py --uncovered list merged PRs that have no entry and are not skipped Merged PRs that have no entry and are not skipped still appear, as short "auto" entries built from the PR title, so a refresh never loses work; write a proper entry for them in entries.json when convenient.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_changelog.py --help
```

## `scripts/build_citation_sample_candidate.py`

**Purpose:** Build a deterministic, read-only citation extraction candidate report.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_citation_sample_candidate.py --help
```

## `scripts/build_core_immigration_set.py`

**Purpose:** Build a deterministic ~300-case immigration prototype set from A2AJ data. This script reads the local A2AJ Federal Court parquet source, applies transparent ranking rules, maps selected citations to local case IDs, and exports a CSV for prototype testing and embedding workflows.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_core_immigration_set.py --help
```

## `scripts/build_discussion_unit_priority_lists.py`

**Purpose:** Build the bounded Discussion Unit priority lists without database writes.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_discussion_unit_priority_lists.py --help
```

## `scripts/build_fc_activity_audit_report.py`

**Purpose:** Build a readable, source-backed audit report from an FC Activity package.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_fc_activity_audit_report.py --help
```

## `scripts/build_fc_citation_gold_template.py`

**Purpose:** Generate a gold-annotation template from normalized FC seed links. This is a fixture-construction helper for citation QA. It does not perform extraction.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_fc_citation_gold_template.py --help
```

## `scripts/build_fc_citation_seed.py`

**Purpose:** Build a normalized Federal Court seed list for citation-system rebuild. This script is intentionally extraction-only infrastructure. It normalizes a user-provided case list into canonical FC item URLs and produces deterministic artifacts: - accepted seeds - rejects with reason codes - summary stats Supported input formats: - .txt / .md: plain text with links - .csv: scans common URL columns and any cell text - .docx: extracts hyperlink targets and plain-text links

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_fc_citation_seed.py --help
```

## `scripts/build_fc_metadata_gold_set.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_fc_metadata_gold_set.py --help
```

## `scripts/build_filter_index.py`

**Purpose:** Write the files behind the search filters (backend/filter_index.py): what every FC, FCA and SCC decision can be filtered by. Reads the site database only (a read-only transaction) and writes one new folder of about 20 MB, filters-<date>, beside the ranking files. No model and no network. Run it after new decisions are added or a new run of the citations, laws, tags, outcomes or details is stored, then restart the site; until then the site answers with its slower database filters. python scripts/build_filter_index.py --site-dir C:\ilit\app --out D:\ilit_search_index

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_filter_index.py --help
```

## `scripts/build_five_case_citation_gold_candidate.py`

**Purpose:** Build a deterministic, proposed five-case citation review fixture.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_five_case_citation_gold_candidate.py --help
```

## `scripts/build_label_habit.py`

**Purpose:** Build the library-habit table for law links (offline, read only: no database, no network, no model). Reads a statute-reference export (jsonl.gz parts) and writes data/statute_index/label_habit.json.gz: for each exact section label (per court, rule labels apart), the one law that label goes to in at least 97% of at least 20 decisions that name the law in their own words. Used by backend/ingest_v2/law_thread.py (habit_law). python scripts/build_label_habit.py --rows 'statute_refs_ce60a6df_part*.jsonl.gz' --export-name statute_refs_ce60a6df

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_label_habit.py --help
```

## `scripts/build_landmark_cases.py`

**Purpose:** Build the list of often-cited federal decisions the library does not hold (backend/pages show who cites them). Reads an export of stored citation rows (JSON lines, gzip) and writes data/landmark_cases/landmark_cases_v1.json. Offline: no database, no network. Each input line holds case_id, kind, identifiers, case_name, citation_text, target (the linked library decision or null) and reason (why it is not linked). One old decision is printed many ways ("157 F.T.R. 35", "[1998] F.C.J. No. 1425", "1998 CanLII 8667"). Two printings are one case when they stand in the same citation at least twice, the first-named parties agree and the years are close. Only the identity of each case is stored here; who cites it is always counted from the live citation tables. python scripts/build_landmark_cases.py --rows rows.jsonl.gz --min-citing 20

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_landmark_cases.py --help
```

## `scripts/build_law_names.py`

**Purpose:** Build data/statute_index/law_names.json.gz: every law name the law reference reader knows (offline). Input: the pinned Justice XML root (eng/acts, eng/regulations), the French Act titles of data/statute_index/doj_laws_index.json.gz, the provincial and territorial Act lists of the public A2AJ canadian-laws dataset (titles and citations only, no law text), and names collected from decisions (--mined, see build notes in the output's meta). python scripts/build_law_names.py --xml-root XML --laws-parquet DIR --out data/statute_index/law_names.json.gz

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_law_names.py --help
```

## `scripts/build_law_priors.py`

**Purpose:** Build data/statute_index/law_priors.json.gz from counts of printed references (offline; counts only, no decision text). Input: a pickle of Counter {(court group, label class, address, law id): decisions} collected by running the reader over decision texts and keeping only the references that print their law ("s. 97 of the IRPA"). Test decisions are left out of the counts. python scripts/build_law_priors.py counts.pkl

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_law_priors.py --help
```

## `scripts/build_law_shapes.py`

**Purpose:** Build two files from the pinned Justice XML and the public A2AJ canadian-laws dataset (offline): data/statute_index/law_shapes.json.gz, the addresses of every stored federal law plus a hash of each provision's first words, and law_words.json.gz, the few most telling word stems of each section (which subject it is on). python scripts/build_law_shapes.py --xml-root XML --laws-parquet DIR [--workers 4] No law text is written: addresses, hashes, and unordered word stems. backend/ingest_v2/lawref/shapes.py reads the file.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_law_shapes.py --help
```

## `scripts/build_mason_argument_citation_fixture.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_mason_argument_citation_fixture.py --help
```

## `scripts/build_mason_citation_review_ledger.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_mason_citation_review_ledger.py --help
```

## `scripts/build_outcome_french_readings.py`

**Purpose:** Build backend/ingest_v2/outcome_rules/french_readings.jsonl.gz: what the official French versions say about each outcome. The database holds the English text only (French for the few decisions published in French alone). The French version is a second, independent statement of the result, so the outcome reader weighs it too. This script reads the French texts of the public A2AJ case files (one folder per court, each with its train.parquet) and keeps only what the reader needs: no database, no network. Run it again after a change to the French rules, or to add the French versions of newer decisions, and commit the file. python scripts/build_outcome_french_readings.py --parquet-dir a2aj

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_outcome_french_readings.py --help
```

## `scripts/build_paragraph_cited_by.py`

**Purpose:** Build the paragraph-level "cited by" tables from stored citation occurrences. For every case that cites another library case by paragraph, store which paragraph it cites, how often, and the signal phrase written next to the citation ("see also", "followed in", "distinguished", ...). The reader's Markup view reads these rows. Safe by default: with no flags it only reports what it would do. Nothing is written without --apply. No AI. It is built so it cannot slow the live site down (lowest process priority, one database connection, short time limits, rests between small batches, optional site health check, stop file). python scripts/build_paragraph_cited_by.py # plan only python scripts/build_paragraph_cited_by.py --apply --max-minutes 30 --health-url http://127.0.0.1:8001/health/ready python scripts/build_paragraph_cited_by.py --report-cited 1292 # show what is stored for a case Resumable: a citing case counts as done once its status row is written, so stopping (Ctrl+C, the stop file, --max-minutes) and running the same command again carries on. To redo everything after changing the classifier, raise ALGO_VERSION in backend/paragraph_cited_by.py. Read docs/PARAGRAPH_CITED_BY.md before running.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_paragraph_cited_by.py --help
```

## `scripts/build_points_of_law.py`

**Purpose:** Write the file behind the Points of law pages (backend/points_of_law.py): each paragraph that Federal Court immigration rulings rely on, what the judges who cite it say it stands for, and who won those rulings. Reads the site database only (a read-only transaction) and writes one new file of about 60 MB, points-<date>.sqlite, beside the search files. No model and no network. Run it after new decisions are added or a new run of the citations, links, pinpoints or outcomes is stored, then restart the site. python scripts/build_points_of_law.py --site-dir C:\ilit\app --out D:\ilit_search_index

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_points_of_law.py --help
```

## `scripts/build_position_layers.py`

**Purpose:** Build per-paragraph rule-based holder and layer files for the reader preview. Offline: reads two folders of JSON (propositions files for the paragraph numbers, case reports for the text), no database, no model, no network. Output ``data/position_layers/case_<id>.json``: {"case_id": 28105, "source": {...}, "frame": "...", "paragraphs": {"13": {"l": 2, "h": ["respondent"], "law": false, "mixed": false, "c": "explicit"}}} ``l`` is the one layer the reader shows (1 judge, 2 submissions to the court, 3 earlier decision maker, 4 first-instance party as reported, 5 witness or document, 6 legal framework / precedent commentary), the same field name the reader preview uses for a stored layer. ``h`` are the rules' holders, ``law`` marks a paragraph with any layer-6 sentence, ``mixed`` marks two or more of layers 1-4 in the paragraph, ``c`` is how the paragraph layer was decided (explicit cue, lead_in, carried, default). python scripts/build_position_layers.py --props ai_poc_data/bundle5/props --reports ai_poc_data/bundle4/recent/reports

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_position_layers.py --help
```

## `scripts/build_position_preview.py`

**Purpose:** Build the compact per-decision "whose position" files the reader preview reads. Input: the propositions run (batch 4) JSON files, one per decision, e.g. ``case_28105_prop_prop_v4_gpt-4.1-mini.json``. Output: ``data/position_preview/case_<id>.json``. Offline and read-only against the database: no AI calls. python scripts/build_position_preview.py --src path/to/bundle5/props

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_position_preview.py --help
```

## `scripts/build_position_preview_lf.py`

**Purpose:** Build "whose position" preview files from the proof-of-concept labelling runs (arm LF, one JSON per decision). Input: folders of ``case_<id>_LF_<model>.json`` files (paragraphs with propositions: holder, layer, kind, text, quote). Output: ``data/position_preview/case_<id>.json`` in the format the reader already loads (see ``build_position_preview.py``), plus a paragraph level ``l`` derived the way the proof of concept found most reliable: a rule-of-law point about the law is the legal framework, otherwise the level follows the holder (the model's own layer answers were less reliable). Offline: no database, no model, no network. Decisions that already have a file are left alone. python scripts/build_position_preview_lf.py --src ai_poc_wide/out/LF --src ai_poc_wide/out_wave2/LF --src ai_poc_wide/out_wave3_300/LF

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_position_preview_lf.py --help
```

## `scripts/build_position_tags.py`

**Purpose:** Tag decisions with the rules + learned whose-position tagger and write one compact file per decision. Offline: reads decision texts from a folder of <id>.json files (title, full_text; ``scripts/fetch_position_texts.py`` writes them) and writes ``<out>/case_<id>.json`` in the shape ``backend/position_tags.py`` reads when ILIT_LEARNED_POSITIONS=1. No database, no network, no model call. Nothing is loaded anywhere by this script. python scripts/build_position_tags.py --texts position_texts --out data/position_learned [--limit 100]

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_position_tags.py --help
```

## `scripts/build_refined_citations.py`

**Purpose:** Build side-by-side refined case citations (second-pass extraction) for decisions. Writes only to the new tables `citations_refined` and `citation_refine_status`; the live `citations` table is never touched, so the site keeps reading pass-one data. DRY RUN BY DEFAULT: nothing is written without `--apply`. python scripts/build_refined_citations.py --limit 500 # dry run: counts and a compare to pass one python scripts/build_refined_citations.py --limit 500 --apply # write the first 500 decisions python scripts/build_refined_citations.py --language fr --random-seed 1 --limit 500 # random French sample, dry run python scripts/build_refined_citations.py --apply --court FC # continue (resumable; skips done decisions) python scripts/build_refined_citations.py --revert --yes # delete all refined rows and status rows for this version One decision per transaction, resumable (decisions with a status row for the same refine version are skipped), capped by --limit, with an optional stop file checked between decisions. Docket rows are not stored (no column for them yet). Statute references and paragraph links are a later step.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_refined_citations.py --help
```

## `scripts/build_search_index.py`

**Purpose:** Build the files behind the ranked case search (backend/ranked_search.py) from the stored paragraphs. Reads the database only. python scripts/build_search_index.py --site-dir C:\ilit\app --out C:\ilit\search_index It reads the FC, FCA and SCC paragraphs of pipeline v3 with their headings, where each decision cites which other decision, and which decisions are stored as not about immigration, and writes one new folder of number files (about 1.2 GB for the whole library) under --out. Nothing is written to the database and older folders are left alone. The site uses the newest finished folder in ILIT_SEARCH_INDEX_DIR, from its next start. Run it again after new decisions are added. To go back, delete the newest folder or clear the setting, and restart.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_search_index.py --help
```

## `scripts/build_statute_demand_report.py`

**Purpose:** Build a read-only statute and legal-instrument demand catalogue.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_statute_demand_report.py --help
```

## `scripts/build_statute_index.py`

**Purpose:** Build the compact Justice Canada laws index used by backend/ingest_v2/statute_check.py. Offline, read-only, no database, no network. Input: a checkout of https://github.com/justicecanada/laws-lois-xml (Open Government Licence - Canada). Output: data/statute_index/doj_laws_index.json.gz and doj_laws_index.meta.json. python scripts/build_statute_index.py PATH_TO_laws-lois-xml [--out data/statute_index] The commit of the checkout is recorded in the output so the index is pinned to a known version of the laws.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_statute_index.py --help
```

## `scripts/build_treatment_distillation.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_treatment_distillation.py --help
```

## `scripts/build_treatment_review_packet.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_treatment_review_packet.py --help
```

## `scripts/build_treatment_teacher_fixture.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\build_treatment_teacher_fixture.py --help
```

## `scripts/chat_demo.py`

**Purpose:** Throwaway local-model chat demo ("Under development"); separate from the iLit site. Run by hand on the PC, never as part of the site or a scheduled task: ILIT_CHAT_DEMO=1 python scripts/chat_demo.py It binds to 127.0.0.1:8765 only and talks only to the local Ollama on the same machine. Messages are never stored or logged; only counters are kept in memory. Without ILIT_CHAT_DEMO=1 it refuses to start. CHAT_DEMO_STUB=1 swaps the model for a canned reply (used for tests and screenshots).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\chat_demo.py --help
```

## `scripts/check_appeal_detect.py`

**Purpose:** Grade the no-AI overturned-on-appeal rules (backend/appeal_detect.py) against the 1,080 pairs read on 2026-12-28. Offline: reads the public A2AJ texts the library was built from (https://huggingface.co/datasets/a2aj/canadian-case-law, files FC/train.parquet and FCA/train.parquet in --corpus). No database, no network, no model. python scripts/check_appeal_detect.py --corpus /path/to/a2aj [--part dev|holdout|all] [--show-wrong] dev = appeal decisions with an odd position in the sorted answer key, holdout = even. The rules were tuned on dev; holdout was graded after the last two rounds and its disagreements were read, so it is not fully unseen. Prints how many pairs the rules mark certain overturned or partly and how many of those the readings agree with.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\check_appeal_detect.py --help
```

## `scripts/check_argument_lists.py`

**Purpose:** Score the arguments in an exported case-frame list and flag the least supported ones (files only). Reads a JSON list of decisions ``{"id", "applicant_is_minister", "paragraphs": {"12": "text"}, "arguments": [{"side", "para", "text"}]}`` and writes the same list with a score on every argument and the weakest marked ``flagged``. Nothing is deleted and the database is not touched. Off unless ILIT_ARGUMENT_CHECKER is set.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\check_argument_lists.py --help
```

## `scripts/check_citation_usage.py`

**Purpose:** Read-only live checks for "how a case is cited" (backend/citation_usage.py) before the site serves it. 1. Timing: the usage figures for 2019 SCC 65 (Vavilov) and two mid-size cases (citing decisions nearest 500 and 5,000), first call (no cache, with the time of each query in it) and second call (cache), then the Python memory peak of a third uncached call (measured apart, because tracing memory slows Python down several times). 2. Sample: 60 random linked citations that sit inside a citing decision's paragraphs, each with its heading chain and the part assigned to it, for a person to grade. Every statement is a SELECT. Nothing is written to the database. Run from the site folder so the site's .env is read: python scripts/check_citation_usage.py --out D:\ilit_checks\citation_usage_check.txt

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\check_citation_usage.py --help
```

## `scripts/check_generated_docs.py`

**Purpose:** Check that checked-in generated documentation matches its generators.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\check_generated_docs.py --help
```

## `scripts/check_outcome_reader.py`

**Purpose:** Check the outcome reader against the decisions a person or a careful read has graded (tests/fixtures/graded_outcomes.csv). Offline: the texts come from the public A2AJ case files, one folder per court with its train.parquet; no database, no network, no model. Run it after any change to backend/ingest_v2/outcome_rules, before the outcomes are read again. A wrong answer that the reader is certain of is a failure; one that it flags is only listed. About 170 of the 1,724 grades were corrected on 2026-12-22, after the decision was read again beside the reader's answer. So this shows whether a change makes the reader worse; it is not an independent measure of how often it is right. python scripts/check_outcome_reader.py --parquet-dir a2aj

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\check_outcome_reader.py --help
```

## `scripts/check_saved_searches.py`

**Purpose:** Check saved case searches and optionally persist previously unseen matches.

**Operational class:** Saved-search alert check

**Write/network risk:** bounded database reader; --apply writes unseen case alerts; dry-run is default

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\check_saved_searches.py --help
```

## `scripts/check_site_tour.py`

**Purpose:** Check the site tour in a real browser: every step's target must resolve, and the controls must work. Needs Playwright with Chromium and a running copy of the site. python scripts/check_site_tour.py --base-url http://localhost:8001 --walk --shots /tmp/tour-shots python scripts/check_site_tour.py --base-url http://localhost:8001 --walk --require-data # on the PC that serves the site python scripts/check_site_tour.py --walk --sizes 1440x900,1920x1080 --shots /tmp/tour-shots # geometry at both desktop sizes python scripts/check_site_tour.py --steps-only # only validate site_tour_steps.json (no browser) python scripts/check_site_tour.py --pick-case # read-only: which cessation decision the tour should open --walk takes the tour as a visitor does (start on About, press only Next) and prints, for each step, the milliseconds from pressing Next to the card being ready, any step that was skipped, and, at every card, the geometric checks in geometry_problems(): each ring goes right round its element, the card covers no lit element, stays on screen and does not jump when its last place was still clear, and the pointer is never on the card. Like a visitor's tour it signs in to the Workbench demo and pins the example decisions. Without --walk (or with --each) every step is also opened on its own, as after a refresh; that mode is read-only unless --demo-sign-in is given. A step marked optional, or one that names a feature in "needs", may be skipped without failing the check; every other step must show its card on the page it names. Exit code 1 if any required step failed, a geometric check failed, or the page raised an error.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\check_site_tour.py --help
```

## `scripts/check_tour_window.py`

**Purpose:** Walk the recorded tour window the way a visitor does: press Next from step 1 to the end, and report what looks wrong. python scripts/check_tour_window.py --base http://127.0.0.1:8001 [--width 1440 --height 900] [--shots DIR] It needs Playwright and a running site. It checks that every step settles, that no picture or script fails to load, that no page error is raised, that the card sits inside the stage and clear of every highlight (a card may sit on a highlight that wraps the whole page), and that Exit hands control back to the page. With --shots it saves the settled frame of every step. It reads the site's own tour pages only; nothing is written anywhere.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\check_tour_window.py --help
```

## `scripts/chunk_cases.py`

**Purpose:** LEGACY (old pipeline: writes the old tables, not pipeline v3; new cases go through scripts/ilit_ingest.py). Create resumable text chunks for canonical cases without embedding calls.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\chunk_cases.py --help
```

## `scripts/ci_select.py`

**Purpose:** Pick which CI jobs a pull request needs, from the files it changes (standard library only).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ci_select.py --help
```

## `scripts/classify_case_types.py`

**Purpose:** Label every decision with its case type (deterministic rules, no AI). Dry run by default. python scripts/classify_case_types.py --limit 200 # dry run: print counts only python scripts/classify_case_types.py --court FC --apply # write rows to case_type_labels python scripts/classify_case_types.py --revert # delete rows of this taxonomy version Only reads `cases` and writes `case_type_labels`. Resumable: decisions that already have a row for the current taxonomy version are skipped.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\classify_case_types.py --help
```

## `scripts/classify_fc_activity.py`

**Purpose:** Deterministically classify Federal Court activity milestones without writing to the database.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\classify_fc_activity.py --help
```

## `scripts/compare_eval_runs.py`

**Purpose:** Compare two model-evaluation runs using paired bootstrap confidence intervals.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\compare_eval_runs.py --help
```

## `scripts/compare_pipeline_case.py`

**Purpose:** Snapshot and compare one case across V2 Pipeline derived layers.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\compare_pipeline_case.py --help
```

## `scripts/curate_a2aj_cases.py`

**Purpose:** Select and import 25 transparent A2AJ refugee-risk evaluation cases.

**Operational class:** A2AJ curation and canonical import

**Write/network risk:** database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\curate_a2aj_cases.py --help
```

## `scripts/curate_a2aj_immigration_cases.py`

**Purpose:** Select and import a core A2AJ immigration dataset. This script builds a balanced immigration-focused seed set from the full A2AJ Federal Court parquet source. It prioritizes cases with immigration-party signals, immigration issue keywords, and case patterns commonly seen in Federal Court immigration review work.

**Operational class:** A2AJ curation and canonical import

**Write/network risk:** database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\curate_a2aj_immigration_cases.py --help
```

## `scripts/daily_intake.py`

**Purpose:** Daily intake: new decisions from A2AJ, then new Federal Court (IMM) activity records. One run does, in order: 1. Cases. For each court (default FC, FCA, SCC) it asks Hugging Face whether the A2AJ partition has changed since the last completed run (one HEAD request, no download). Only if it changed does it download the partition, import decisions newer than what the library holds (minus a small overlap) and skip anything already present. The new decisions are then taken into pipeline v3 by its own command, with its own dry run and approval: ``python scripts/ilit_ingest.py --new`` (see docs/PIPELINE_V3.md). ``--old-layers`` still runs the old processing layers (old tables, which the site no longer shows when ILIT_READ_V3=1); off by default since 12-12. 2. FC activity. New IMM files are found by walking forward from the highest IMM number already stored for the current year, fetching each from the Federal Court registry until several numbers in a row do not exist. A few recently active files are also re-fetched so their newest docket entries arrive. Touched files are re-classified with the existing rule classifier. Everything is deterministic: no AI or model calls. Each run writes one row to ingestion_runs (started, then finished with finished_at and counts). Caps keep a run small: --max-cases, --max-fc-requests, --max-minutes. Re-running is safe: existing cases and docket entries are never duplicated. Usage: python scripts/daily_intake.py --dry-run # report only, writes nothing python scripts/daily_intake.py # the real daily run python scripts/daily_intake.py --skip-activity # cases only python scripts/daily_intake.py --skip-cases # FC activity only

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\daily_intake.py --help
```

## `scripts/deduplicate_a2aj.py`

**Purpose:** Deduplication logic for A2AJ decisions against existing iLit corpus. Matches A2AJ decisions to existing decisions using: 1. Neutral citation (normalized) + decision date 2. Case name + date (fallback) This prevents duplicate storage and enables citation linking. Note: This is a dry-run proof-of-concept showing dedup logic. Actual implementation requires database access and citation normalization rules.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\deduplicate_a2aj.py --help
```

## `scripts/dev_copy.py`

**Purpose:** Set up the dev copy of the site beside the live one (backend/dev_copy.py). DRY RUN unless --apply is given. settings write the dev folder's .env from the live one: same display settings and database, its own folders and secrets, no AI keys, no database password yet. Values are never printed. files copy the newest search, filter and points files (and any --extra file) into the dev copy's own search folder, plus the data folders git does not hold. Nothing is added to the live folders. login create the read-only database login ilit_dev and put it in the dev .env. --apply needs Daniel's typed yes; --undo drops the login again. The password is never printed. python scripts/dev_copy.py settings --live-dir C:\ilit\app --dev-dir C:\ilit\dev --index-dir D:\ilit_dev_index python scripts/dev_copy.py files --live-dir C:\ilit\app --dev-dir C:\ilit\dev --index-dir D:\ilit_dev_index [--extra F] python scripts/dev_copy.py login --live-dir C:\ilit\app --dev-dir C:\ilit\dev [--apply | --undo [--apply]]

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\dev_copy.py --help
```

## `scripts/discover_recent_case_themes.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\discover_recent_case_themes.py --help
```

## `scripts/discussion_units_ledger.py`

**Purpose:** Atomic, report-only ledger for resumable Discussion Unit runs.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\discussion_units_ledger.py --help
```

## `scripts/download_reference_library.py`

**Purpose:** Download a provenance-preserving reference corpus kept separate from cases.

**Operational class:** Reference acquisition

**Write/network risk:** network and filesystem writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\download_reference_library.py --help
```

## `scripts/dry_run_paragraph_evidence_bridge.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\dry_run_paragraph_evidence_bridge.py --help
```

## `scripts/embed_a2aj_cases.py`

**Purpose:** Chunk and embed raw A2AJ cases. This is the first paid API operation.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\embed_a2aj_cases.py --help
```

## `scripts/embed_documentation_appendices.py`

**Purpose:** Embed linked documentation appendices into the canonical system reference.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\embed_documentation_appendices.py --help
```

## `scripts/embed_local_chunks.py`

**Purpose:** Generate resumable local BGE-M3 embeddings for existing case chunks.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\embed_local_chunks.py --help
```

## `scripts/embed_openai_chunks.py`

**Purpose:** Generate resumable OpenAI embeddings for existing case chunks with a hard budget cap.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\embed_openai_chunks.py --help
```

## `scripts/eval_models.py`

**Purpose:** Evaluate local embedding and JSON-generation models on frozen datasets.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\eval_models.py --help
```

## `scripts/eval_position_rules.py`

**Purpose:** Score the deterministic whose-position rules against graded labels, with a fixed train / held-out split. Offline, no model. Inputs: --gold one or more JSON files {case_id: {para: {"h": [holders], "l": [layers], "src": ...}}} (reader grades: data/eval/position_gold_reader.json; AI tags: data/eval/position_gold_ai.json; both hold labels only) --texts folder of case_<id>.json or <id>.json files holding {"title", "court", "full_text"} (``scripts/fetch_position_texts.py`` writes them from the public pages; nothing is stored in the database) The split is by decision (sha1 of the case id), so a decision is never in both sets. Develop on ``train``; ``test`` is the held-out set and is reported, never tuned on. Metrics are per paragraph: the set of holders the rules found against the set the label says. Layers are compared with the one layer the reader shows for the paragraph (``paragraph_layer``) and count as right when it is among the labelled layers.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\eval_position_rules.py --help
```

## `scripts/evaluate_case_structure.py`

**Purpose:** Score deterministic case-structure labelling against hand-labelled decisions. Gold: 22 Federal Court decisions from 2001-2004 (data/eval/case_structure/gold_fc_2001_2004_v2.json, paragraphs from the stored reports), 30 more hand-labelled FC / FCA / SCC decisions (gold_new_cases.json) and 18 RPD decisions (gold_rpd_labels.json, text read from an extract that is not in the repository). Each case has a 'dev', 'holdout' or 'holdout2' split. Only dev cases may be used for tuning; the holdouts are scored at declared checkpoints. Approaches (all offline, no database, network or AI): main the segmentation on main (continuity + boundary rules) with deterministic unit role labels structure paragraph role labelling by cues + ordered skeleton, units from role changes structure+h the same plus a split at each major heading inside the analysis Run: python scripts/evaluate_case_structure.py [--per-case] [--splits dev holdout holdout2]

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evaluate_case_structure.py --help
```

## `scripts/evaluate_citation_refinement.py`

**Purpose:** Shadow-mode comparison of pass-one citation extraction and the step-2 refinement layers. Never writes to the database. Two input modes: --text-file PATH a decision as .txt or .html (no database needed) --case-id N / --limit N decisions from the database (read-only) With --resolve (database mode) it also links rows to cases, paragraphs and statute provisions, and reports how many more reach each level than pass one. Outputs go to --output-dir (default data/eval/reports/citation_refinement): rows.csv every refined/dropped row with its step, action and notes summary.json counts by step/action and, with --resolve, linking statuses

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evaluate_citation_refinement.py --help
```

## `scripts/evaluate_data_quality.py`

**Purpose:** Automated data quality and corpus integrity evaluation script. Audits canonical cases, chunk distributions, citation resolution, statute references, metadata completeness, and graph consistency. Emits structured JSON reports and console markdown summaries.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evaluate_data_quality.py --help
```

## `scripts/evaluate_discussion_unit_boundaries.py`

**Purpose:** Score discussion-unit boundaries against hand-read gold labels. One evaluator for every version of ``backend/contextual_authority/discussion_units.py``. Everything runs offline from the stored deterministic case reports (``data/eval/llm_discussion_units_pilot/core_300_run/reports``); no database, network or model calls. Counting is per boundary (a boundary is a unit start paragraph index): * hits = gold starts that the algorithm also predicts (exact) * missed = gold starts not predicted * spurious = predicted starts not in gold * within-1 = gold starts matched one-to-one to a predicted start at most one paragraph away (exact matches are paired first, so one predicted start can never satisfy two gold starts) Paragraph 0 is a boundary in every gold label and every prediction, so the "interior" columns repeat the counts without it. Usage: python scripts/evaluate_discussion_unit_boundaries.py # working tree python scripts/evaluate_discussion_unit_boundaries.py --rev origin/main --rev ded7069 python scripts/evaluate_discussion_unit_boundaries.py --stored # units saved in the reports

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evaluate_discussion_unit_boundaries.py --help
```

## `scripts/evaluate_fc_activity_deterministic.py`

**Purpose:** Build a seeded, read-only evaluation report for FC Activity extraction.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evaluate_fc_activity_deterministic.py --help
```

## `scripts/evaluate_fc_citation_extraction.py`

**Purpose:** Evaluate citation extraction output against gold annotations. The gold file can be partially complete. Only rows with sufficient annotation fields are scored.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evaluate_fc_citation_extraction.py --help
```

## `scripts/evaluate_retrieval.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evaluate_retrieval.py --help
```

## `scripts/evaluate_retrieval_benchmark.py`

**Purpose:** Evaluate the Data Explorer case-search ranking against a fixed benchmark.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evaluate_retrieval_benchmark.py --help
```

## `scripts/evaluate_statute_extraction.py`

**Purpose:** Evaluate deterministic statute extraction against exact-span fixtures.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evaluate_statute_extraction.py --help
```

## `scripts/evaluate_statute_sections.py`

**Purpose:** Measure section-level statute extraction against the frozen gold set. Gold file: data/eval/statute_section_gold.json (synthetic CBSA-style sentences with the instrument and pinpoint a careful reader would extract; lists are expected one pair per section). Cases with "holdout": true are frozen for before/after comparison: never tune extraction rules on them. Pure measurement, no database, no network. Usage: python scripts/evaluate_statute_sections.py [--split dev|holdout|all] [--misses] [--json out.json]

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evaluate_statute_sections.py --help
```

## `scripts/evidence_gate.py`

**Purpose:** Validate manager-owned completion evidence for a task run.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\evidence_gate.py --help
```

## `scripts/export_audit_cells.py`

**Purpose:** READ-ONLY export for the six-cell old-vs-new audit (2026-12-11, option B: 200 per cell). SELECT only (the transaction is set READ ONLY; nothing is created, updated or deleted). Writes into --out, a NEW folder (refuses if it exists), one .jsonl per table plus totals.txt. Cells: court (FC, FCA, SCC) x era (decision year before 2010, 2010 on). Scope FC, FCA, SCC only. Decision samples (chunks, metadata, outcomes, citations) come from ONE master ranking per cell: decisions held in the pipeline v3 tables are ranked by md5(case id + SEED); decisions from the first audit's fresh random draws go first within their cell (their reads can be reused), then hash order. Chunks, metadata and citations take rank <= --per-cell (200); outcomes take rank <= --outcome-per-cell (240, drawn 20% over because motions and costs orders cannot be scored). Because the ranking is fixed, the first 100 of every cell are a subset of the 200. Row-level samples (statutes, pinpoints) are drawn per cell the same way (fixed hash order, at most 3 rows per decision): new statute rows 200 linked + 100 could_not_determine per cell, old statute rows 200 per cell, new pinpoint rows 200 per cell, old pinpoint links 200 per cell. Law text: --law-per-group provisions in each of four groups (Acts or regulations x current_to 2024 or later or earlier; "regulations" = title with Regulations, Rules, Order, Orders, By-law). Tags: counts only per cell (no sample, nothing to read). cell_totals.jsonl: whole-library counts per cell for scaling the sample rates. Usage: python scripts/export_audit_cells.py --out D:\ilit_v2_trial\audit_cells_2026-12-11

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\export_audit_cells.py --help
```

## `scripts/export_audit_old_new.py`

**Purpose:** READ-ONLY export for the large old-vs-new audit (2026-12-11). SELECT only (the transaction is set READ ONLY; nothing is created, updated or deleted). Writes into --out, a NEW folder (refuses if it exists), one .jsonl per table plus totals.txt. Every sample is drawn by this script in a fixed hash order (SEED below), so a re-run draws the same rows. FC, FCA and SCC decisions only for the decision samples; the tag samples run over every stored hit (including RPD and RAD) because the stored tag run covers them. Samples (see audit-old-vs-new/LARGE_AUDIT_PLAN_2026-12-11.md): chunks 100 decisions per court, old chunk rows and new parts/headings/paragraphs metadata 120 fresh per court + the 240 already hand-read ids (scripts/audit_ids/) outcomes 100 fresh per court + the already graded ids (scripts/audit_ids/) citations 100 fresh per court + the 300 wave-0 ids (scripts/audit_ids/); old rows, new rows, newest resolution of each new row, pinpoints statutes 400 linked + 200 could_not_determine new rows, with the law text they land on law text 300 random stored provisions tags about 1,500 old hits and 1,500 new hits, uniform over ALL hits extras 200 name_year links, 300 held short forms, 300 old and 300 new pinpoint rows, and every distinct citing-to-cited pair old and new (pairs_*.csv) Usage: python scripts/export_audit_old_new.py --out D:\ilit_v2_trial\audit_old_new_2026-12-11

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\export_audit_old_new.py --help
```

## `scripts/export_fc_activity_package.py`

**Purpose:** Export reproducible Federal Court Activity source and derived cohorts.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\export_fc_activity_package.py --help
```

## `scripts/extract_a2aj_case_citations_resumable.py`

**Purpose:** Extract case-to-case citations for RPD/SCC A2AJ cases with per-case timeouts.

**Operational class:** Citation extraction maintenance

**Write/network risk:** database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\extract_a2aj_case_citations_resumable.py --help
```

## `scripts/extract_a2aj_provincial_acts.py`

**Purpose:** Cut a few provincial acts out of the A2AJ canadian-laws parquet files into small JSON snapshots. Source: https://huggingface.co/datasets/a2aj/canadian-laws (one LEGISLATION-<PROVINCE>.parquet per jurisdiction). Only the acts listed in ACTS are taken, never whole provinces. Each snapshot carries the upstream licence text and is indexed by scripts/index_legislation.py (source format "json_sections"). Tier "open": the dataset's licence note permits reproduction with attribution (Ontario, Alberta, Manitoba). Tier "held": British Columbia (licence field blank), Quebec (CC BY-NC-ND 4.0, non-commercial, no derivatives) and Saskatchewan (non-commercial use by permission). Held acts are only counted unless --include-held is given; do not commit their snapshots until the licence question is settled. Usage: python scripts/extract_a2aj_provincial_acts.py --parquet-dir DIR [--write] [--include-held] Without --write it only prints section counts.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\extract_a2aj_provincial_acts.py --help
```

## `scripts/extract_citation_network.py`

**Purpose:** Backfill the citation network from case texts and/or stored chunks.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\extract_citation_network.py --help
```

## `scripts/extract_fc_citation_evidence.py`

**Purpose:** Extract citation evidence rows for FC-focused evaluation. This script is read-only against the main case DB. It does not write citation rows. Use it to produce transparent extraction evidence before pipeline integration changes.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\extract_fc_citation_evidence.py --help
```

## `scripts/extract_irpa_irpr_references.py`

**Purpose:** Extract recognized statute and legal-instrument references into the statute-reference layer.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\extract_irpa_irpr_references.py --help
```

## `scripts/fc_activity_backlog.py`

**Purpose:** Overnight FC Activity backlog: fetch docket activity for IMM files that are not resolved yet. "Known" IMM numbers are the union of: fc_activity_cases (citation or raw_payload.imm_number), fc_procedural_history rows with a style of cause, and IMM docket numbers on FC decisions in `cases`. A known number is "resolved" when its fc_activity file has docket entries AND the stored classification says lifecycle_status.status = 'closed'. Everything else is unresolved: not_in_activity known only from decisions / procedural history, no fc_activity file no_documents fc_activity file exists but holds zero docket entries open_or_unknown has entries, lifecycle not 'closed' (or not classified yet) Subcommands (all read-only except `run` without --dry-run/--out-file, `import` and `undo --yes`): counts totals and a by-year breakdown, plus a runtime estimate export-list FILE write the ordered unresolved list (for a machine with no database) run --dry-run fetch and parse the first N unresolved numbers (default 20), write nothing; use --limit 200 to see the speed before a full night run the real run: additive writes only, resumable, stop file, progress file run --list-file F --out-file R.jsonl [--shard i/n] second-machine mode: no database; fetched results go to a JSONL file import R.jsonl add a results file to the database (additive, ledgered, safe to repeat) undo list (default) or remove (--yes) the rows a run added, from its ledger Writes are additive: new fc_activity_cases / fc_activity_documents rows only. Existing files only gain missing docket entries (and a blank case name/date is filled); nothing is overwritten or deleted. No AI calls. Two requests per file, one file at a time. Pace follows the earlier live sweep (2026-09-25/26, 98,301 files at 2,300-11,500 files/hour, no blocks): start at 100 ms between files with a 2 s pause per 20 files (sub-2 s is the fetcher's explicit opt-in, approved by Daniel on 2026-10-07 with back-off), double the delay after any failure up to 2 s, speed up again after 50 clean files. Any HTTP 403/429 stops the run at once; it is never retried around.

**Operational class:** Orchestration

**Write/network risk:** database/network job runner

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fc_activity_backlog.py --list-jobs
```

## `scripts/fc_activity_extractors.py`

**Purpose:** Additional evidence-backed fields extracted from Federal Court docket entries. Each extractor reads the docket entries of one IMM file (``ActivityEvent`` objects from ``scripts.classify_fc_activity``) and returns a JSON-ready dict. Every value carries the entry it came from so a reviewer can check it, and a field is left ``unknown`` rather than guessed when the registry text does not say.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fc_activity_extractors.py --help
```

## `scripts/fc_activity_laptop.py`

**Purpose:** FC Activity laptop runner: fetch docket activity for a list of IMM numbers, no database, no installs. Standard library only (Python 3.9+). One file. It reads a plain-text list of IMM numbers (one per line, made on the iLit PC with `fc_activity_backlog.py export-list`), fetches each from the Federal Court site (2 requests per file, one file at a time) and appends the results to a .jsonl file. The PC later imports that file (`fc_activity_backlog.py import`). Nothing is sent anywhere else. Pace follows the 2026-09-25/26 live sweep that fetched 98,300 files with zero errors and no 403/429: 100 ms between files, a 2 s pause after every 20 files. Safety (kept on): * after a failed file the delay doubles (up to 2 s), the run pauses 10 s (doubling to 5 min), and it speeds up again after 50 clean files * any HTTP 403 or 429 stops the whole run at once; it is never retried * 10 failed files in a row stop the run * a stop file ends the run cleanly after the current file; running again resumes where it left off Usage: python fc_activity_laptop.py --list imm_list.txt --test # 200-file speed test, results kept separate python fc_activity_laptop.py --list imm_list.txt # the real run (add --max-minutes 600) stop: create an empty file named stop.txt in the data folder

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fc_activity_laptop.py --help
```

## `scripts/fc_activity_rolling.py`

**Purpose:** Rolling FC Activity task: find new IMM files and re-pull open files that have not been pulled for a while. Design: /mnt/project-files/fc-activity-rolling/PROPOSAL_ROLLING_FC_ACTIVITY_2026-11-21.md (Daniel, 2026-11-21). No AI or model calls. One request per file to the Court's public registry, and a second one only when a file has no docket entries. One request at a time. One night does, in order: A. New IMM numbers: for the current year (and last year in January) ask for the numbers just after the highest stored one until --miss-streak in a row do not exist. It also re-asks gaps within 50 numbers below the highest and numbers that were missing in the last 14 days (the registry can show a later number before an earlier one). A new year with no file stored yet starts at IMM-1, when last year has files stored (walk_start). B. Rolling refresh: files the rule classifier does not call closed, oldest last-pulled first, only when due: last entry within 30 days -> every 7 days; within 6 months -> every 30; older or none -> every 90; older than a year and already re-pulled once with nothing new -> every 365. Filing years of the last four calendar years come first, then older "active" files, then files stored without a single entry (nearly all are numbers the registry has no file for). C. Only with --numbers-file: a one-time list of IMM numbers (a range never collected, or files stored without their city and nature). It runs after A and before B, up to --list-cap a night, and skips numbers already pulled since the list was first used, so the same command can run every night until the list is done. "Closed" is OUR classifier's guess (fc_activity_classifications), not a Court status. Writes are insert-only: new fc_activity_cases / fc_activity_documents rows, and one fc_activity_checks row per pull (that table records "last pulled"; nothing existing is updated or deleted). Where fc_activity_file_facts exists, what the Court says about the file itself (filing date, city, nature, class, track) is added there whenever it is new or changed. Every row added is in a per-night ledger file so the night can be undone. Re-running is safe. Politeness and safety: at least 2 s between requests plus jitter; lowest process priority; runs only inside the night window (default 23:00 to 06:00 Eastern; the window end is a hard stop) and under --max-minutes. Back-off when the Court slows or throttles: HTTP 429/5xx, a timeout, or replies much slower than normal -> pause 5 min and double the gap between files (2 s up to 30 s); a second signal within the hour -> pause 15 min; a third in one night -> pause 30 min and stay at the slowest rate. A Retry-After from the Court is always honoured as the minimum pause. Any throttle after that third back-off ends the night. Each throttled attempt counts toward "10 failures in a row". Daniel chose back-off over stop-at-once on 2026-11-21. HTTP 403 or a login/challenge page stops the night at once and is never worked around. Also stops after 10 failures in a row, 10 missing files in a row among files that had entries, or when a stop file appears. Subcommands: plan read only, no Court contact: what is due, by tier and year group, and where the new-number walk starts create-table create fc_activity_checks, or with --table facts fc_activity_file_facts (dry run by default; --apply --expect-sha256 needs Daniel's typed yes) run the night run (--dry-run fetches and parses --limit files but writes nothing; it DOES contact the Court) undo list (default) or remove (--yes) the rows one night added, from its ledger

**Operational class:** Orchestration

**Write/network risk:** database/network job runner

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fc_activity_rolling.py --list-jobs
```

## `scripts/fc_portal_collector.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Federal Court source acquisition

**Write/network risk:** network and filesystem writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fc_portal_collector.py --help
```

## `scripts/fetch_fc_procedural_history.py`

**Purpose:** Fetch Federal Court procedural history for a list of IMM numbers. Hits one FC API endpoint per IMM number, and a second one only when a file has no docket rows yet: - proceedingQueriesRE → all DOC_DT / RECORDED_ENTRY events, and on every row the file's own facts (filing date, office, nature, class, track, style of cause) - proceedingQueriesCourtNumberList → the file's own facts, for a file with no docket rows Parses leave decision, JR decision, case status, judge, and full activity text using the same priority-based logic as the VBA original. Results are upserted into the fc_procedural_history table, tagged by IMM number. Input sources (choose one or more): --imm-numbers IMM-1234-19 IMM-5678-20 (space-separated on command line) --imm-file FILE CSV/text file, one IMM per line or 'imm_number' column --from-prototype Pull IMM numbers from prototype cohort (source_id field) Options: --update Re-fetch and overwrite entries that already exist --delay-ms Milliseconds between requests (default 2000) --diagnostic-allow-sub-2000ms-delay Explicitly allow a faster diagnostic probe; never use for routine collection --dry-run Parse and print without writing to DB

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fetch_fc_procedural_history.py --help
```

## `scripts/fetch_position_texts.py`

**Purpose:** Fetch decision texts for the position-rule scorer from the public pages of the live site. Read-only: one GET per decision on the public ``/cases/<id>`` page, no database and no login. Writes ``<out>/<id>.json`` with title, court, citation and full_text, the folder ``scripts/eval_position_rules.py --texts`` reads. python scripts/fetch_position_texts.py --gold data/eval/position_gold_reader.json --gold data/eval/position_gold_ai.json --out position_texts

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fetch_position_texts.py --help
```

## `scripts/fill_fca_headline_outcomes.py`

**Purpose:** Fill blank FCA headline outcomes from the stored deterministic_outcome_v2 result (dry run by default). Only decisions whose headline ("decision outcome" in metadata_json.reader_extracted) is blank are touched, and only when v2 says allowed, dismissed or mixed. Undetermined, unclear and procedural v2 results are left blank, and any headline that already has a value is never changed. --apply writes an undo file with the old value of every row. Examples: python scripts/fill_fca_headline_outcomes.py --case-ids-csv fca_ids.csv python scripts/fill_fca_headline_outcomes.py --apply --undo-file undo_fca_headlines.json python scripts/fill_fca_headline_outcomes.py --undo undo_fca_headlines.json

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fill_fca_headline_outcomes.py --help
```

## `scripts/fill_paragraph_search.py`

**Purpose:** Add decisions that are missing from the paragraph keyword index (table paragraph_search). Dry run by default. The index behind the case search box and unit search was filled once by a one-off SQL file. Decisions whose paragraph chunks were created after that, or below the id it resumed from, are not in it, so they never show up in search. The dry run counts, per court, paragraph chunks and how many are indexed. --apply adds only the missing rows (nothing is changed or deleted), in small committed batches, so it can be stopped and run again. python scripts/fill_paragraph_search.py # dry run: counts per court python scripts/fill_paragraph_search.py --apply --court RAD # add the missing RAD rows Undo: DELETE FROM paragraph_search WHERE case_id IN (SELECT id FROM cases WHERE court ILIKE '%Refugee Appeal%'); (only valid when the dry run showed no RAD rows indexed before). If a court shows no paragraph chunks at all, it needs `scripts/chunk_cases.py` first; this script cannot help.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fill_paragraph_search.py --help
```

## `scripts/find_overturned.py`

**Purpose:** Find Federal Court decisions that the Federal Court of Appeal set aside, with fixed rules and no model, and say which are new compared with the checked list the site shows (data/appeal_history/fc_overturned.csv). Offline, on the public A2AJ texts (FC, FCA and SCC train.parquet in --corpus); no database, no network. python scripts/find_overturned.py --corpus /path/to/a2aj --out findings.csv Each row is one Federal Court decision the rules are certain was overturned or partly overturned, with the appeal decision, the rules' version, the disposition sentence, and a status: - listed: already in the checked list. - new: not in the list. Read it before adding it (see data/appeal_history/README.md). - held: a Supreme Court decision later ruled on that appeal (data/appeal_history/held_supreme_court.csv, or an SCC decision that cites the appeal decision in its "APPEAL from" line), so the Federal Court result may stand again.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\find_overturned.py --help
```

## `scripts/fix_common.py`

**Purpose:** Shared helpers for the scripts/fix_*.py database repair scripts (undo files, batching). Every fix script is a dry run unless --apply is given, writes an undo file BEFORE it changes anything, and can put the rows back with --undo FILE. Undo files are JSON lines (one row per line) in data/db_fix_backups/ (ignored by git).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fix_common.py --help
```

## `scripts/fix_french_metadata.py`

**Purpose:** Re-read the judge, file number and outcome of French Federal Court / Court of Appeal decisions. Dry run by default. French decisions (citation "CF" or "CAF") were read with English-only rules: wrong judge (the first name of the panel), a file number with the next heading glued on, and no outcome. Since the French-decisions fix the current extractor reads them. This script recomputes those fields from the stored text and writes them into cases.metadata_json -> reader_extracted, for the French rows only, and only the keys listed below. python scripts/fix_french_metadata.py # dry run: counts and 50 random old -> new python scripts/fix_french_metadata.py --apply --expected-count N # save an undo file, then write python scripts/fix_french_metadata.py --undo data/db_fix_backups/french_metadata_<stamp>.jsonl Keys touched: judge and docket (only when the stored one is the same file number with extra words after it). Outcomes are NOT touched unless --include-outcomes is given: the outcome set (decision outcome, government role, government outcome, case winner, case loser, outcome status), only for rows that have no decision outcome yet, so a stored outcome is never overwritten. Do not use that flag until a fresh 35-decision check, not chosen by ruling phrase, shows about 90% of the written French outcomes correct (see PR 592). Backup first: this edits cases.metadata_json for the listed rows; the undo file holds the old values of every key. Does not rebuild judge profiles: run backfill_judge_profiles.py separately, after checking the dry run.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fix_french_metadata.py --help
```

## `scripts/fix_junk_judge_profiles.py`

**Purpose:** Delete judge profiles that exist only because of junk judge strings ("SOLICITORS OF RECORD", "AND ORDER"). Dry run by default. Run after scripts/fix_junk_judges.py and scripts/backfill_judge_profiles.py. A profile is junk when every raw name linked to it (case_judge_profiles.raw_name) is junk by the extractor's own test, or its name has no letters. Deleting a profile also removes its case links and any alias rows pointing at it (the tables cascade). Profiles with even one real raw name are left alone. python scripts/fix_junk_judge_profiles.py # dry run: junk profiles, their case counts python scripts/fix_junk_judge_profiles.py --csv names.csv # also list every junk profile (and the review-only ones) in a CSV python scripts/fix_junk_judge_profiles.py --apply --expected-count N # save an undo file, then delete (--expected-count is required) python scripts/fix_junk_judge_profiles.py --undo LOG # dry run of the undo: counts of profiles, links and alias rows it would restore python scripts/fix_junk_judge_profiles.py --undo LOG --apply # restore them (LOG = data/db_fix_backups/junk_judge_profiles_<stamp>.jsonl) Review-only names ("THE COURT") are never counted as junk or deleted here: some are real attributions to the court as a whole. The dry run and CSV list those profiles with how many decisions have no other judge link (where deleting the link would leave the decision without any judge), so a human can check before any of them is cleaned up. Does NOT remove the profiles made from SCC panel strings (several judges in one string); that is a separate cleanup. Run order: fix_junk_judges.py (add --include-label-only to also clear "AND ORDER", which needs its own approval), check a sample of the changed rows, backfill_judge_profiles.py, then this script, then apply_judge_aliases.py. "AND ORDER" counts as junk here whether or not fix_junk_judges was run with that flag; if it was not, the next backfill recreates that profile from the cases that still carry the label. Backup first: judge_profiles, case_judge_profiles and judge_profile_aliases. The undo file holds every deleted profile, its links and its alias rows, and --undo puts them back with their original ids. Restored profiles and links get the restore time as created_at/updated_at, not their original timestamps. --undo on its own is a read-only dry run (one READ ONLY transaction); add --apply to write.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fix_junk_judge_profiles.py --help
```

## `scripts/fix_junk_judges.py`

**Purpose:** Clear or replace junk judge values in cases.metadata_json -> reader_extracted -> judge. Dry run by default. Why not just re-run scripts/backfill_fc_case_metadata.py: since PR 576 the extractor (fc_ingest/document_scraper.py, _is_judge_junk) throws away court names, annex lines, counsel labels and rule lines, but that backfill only overwrites a field when the new extraction HAS a value ("if not value: continue"). When the fixed extractor finds no judge at all, the old junk value stays. It also only looks at the newest --limit FC/FCA decisions and has no undo. This script touches only the `judge` key, only on rows whose stored judge is junk by the same test. python scripts/fix_junk_judges.py # dry run: counts by court, top junk strings, planned replacements python scripts/fix_junk_judges.py --apply --expected-count N # save an undo file, then fix the rows python scripts/fix_junk_judges.py --undo data/db_fix_backups/junk_judges_<stamp>.jsonl For each junk row the text is re-extracted with the current extractor. A usable judge replaces the junk; if none is found the judge key is removed (so the case simply has no judge). --no-reextract only removes. Backup first: this edits the cases table (metadata_json is rewritten for the listed rows only); the undo file holds the old judge value of every row. After --apply, judge pages only change once judge profiles are rebuilt: run python scripts/backfill_judge_profiles.py (adds profiles for the new values; it does NOT delete old junk profiles or case_judge_profiles links, which need a separate cleanup), and recompute any cached judge stats.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fix_junk_judges.py --help
```

## `scripts/fix_non_immigration_report.py`

**Purpose:** Read-only report: non-immigration decisions in FC / FCA / SCC and how much they skew judge win rates (T7, T9). The existing marker is `case_type_labels.status = 'not_immigration'` (rule-based, written by scripts/classify_case_types.py, one row per decision and taxonomy version). Nothing in the judge statistics reads it yet, so this script never writes: it shows (1) how many decisions of each court are labelled, (2) the not_immigration candidates per court, and (3) per judge, the government win rate with and without them. python scripts/fix_non_immigration_report.py # all three courts, top 25 judges python scripts/fix_non_immigration_report.py --courts FCA --top 50 python scripts/fix_non_immigration_report.py --export data/db_fix_backups/non_immigration_candidates.csv If the coverage lines show unlabelled decisions, label them first (this is the reversible writer that already exists; it is a dry run unless --apply, and --revert removes the rows): python scripts/classify_case_types.py --court FCA --apply Win rate = government outcome 'won' / ('won' + 'lost') from reader_extracted, the same rule the judge pages use.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fix_non_immigration_report.py --help
```

## `scripts/fix_own_caption_links.py`

**Purpose:** Unlink citation rows that resolved a decision's own caption to a different case (site review R6). Dry run by default. Example: Baker v. Canada (case 35899) prints "Indexed as: Baker v. Canada". The bare name was stored as a citation row and the title resolver (scripts/resolve_citation_targets.py) linked it to 2005 FCA 185 (case 36940), another decision with the same caption, because it removes the source case from the candidates and then accepts the one that is left. Fixed going forward in backend/citations.py (is_self_case_name_match) and in the resolver; this script cleans the rows that already exist. A row is a candidate when ALL of these hold (this is the exact selection): citation_kind IN ('case_name', 'case_short') AND target_case_id IS NOT NULL AND target_case_id <> source_case_id AND the row's text is the whole caption of the source case (same test the extractor now uses) AND (default) the first 6000 characters of the source text contain "Indexed as: <that caption>". --any-own-caption drops the last condition (every bare mention of the source's own caption). python scripts/fix_own_caption_links.py # dry run: list candidates python scripts/fix_own_caption_links.py --apply --expected-count N # save an undo file, then unlink python scripts/fix_own_caption_links.py --undo data/db_fix_backups/own_caption_links_<stamp>.jsonl Apply sets target_case_id = NULL, unresolved = true, target_paragraph = NULL, target_chunk_id = NULL on the listed rows only (the row is kept; nothing is deleted). Do not run scripts/resolve_citation_targets.py from an older checkout afterwards: it would link them again. Afterwards recompute the cited-by numbers (python scripts/recompute_citation_metrics.py --apply) and, for a target with paragraph links, rebuild scripts/build_paragraph_cited_by.py for the source case.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fix_own_caption_links.py --help
```

## `scripts/fix_self_citations.py`

**Purpose:** Remove citation rows where a decision cites itself (site review R5). Dry run by default, reversible. A row in `citations` with source_case_id = target_case_id makes a decision list its own caption as an authority and adds one to its own "Cited by" count. This is the exact-match cleanup (same test as scripts/audit_self_citations.py); the older scripts/remove_self_citations.py has no restore step and recomputes all metrics. python scripts/fix_self_citations.py # dry run: counts by court and a sample python scripts/fix_self_citations.py --apply --expected-count N # save every row to an undo file, then delete in batches python scripts/fix_self_citations.py --undo data/db_fix_backups/self_citations_<stamp>.jsonl # put them back Take a database backup first if you can (pg_dump of the citations table); the undo file is a second safety net. After --apply nothing needs recomputing for citation_metrics (compute_citation_metrics already ignores self links); the live "Cited by" numbers drop on their own. If the dry run reports paragraph_citation_edges self rows, rebuild them with scripts/build_paragraph_cited_by.py (see docs/PARAGRAPH_CITED_BY.md).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\fix_self_citations.py --help
```

## `scripts/flag_weak_short_form_links.py`

**Purpose:** PARKED 2026-10-06: Daniel asked to leave the live cleanup for later; do not run --apply. Evidence note: /mnt/project-files/citation-refinement/wrong-short-form-links-evidence-2026-10-06.md Find (and optionally unlink) live short-form citations that point at the wrong case. Pass one anchored many capitalised common words ("Lake", "Bank", "Council", "Quebec") to a nearby full citation, and the resolver then linked those rows to the anchored case, so cited-by counts on the live site include links that are not citations of that case. This script re-judges every LINKED short-form row with the same rules the refinement uses (`backend/citation_refine/short_forms.py`) plus one more: the alias must appear as whole words in the linked case's own title. DRY RUN BY DEFAULT: it only reads, prints counts by reason, and writes the suspect rows to a CSV for review. python scripts/flag_weak_short_form_links.py --backup logs/weak_links.csv # dry run python scripts/flag_weak_short_form_links.py --backup logs/weak_links.csv --apply # unlink the suspects python scripts/flag_weak_short_form_links.py --revert-from logs/weak_links.csv --apply # put the links back `--apply` sets `target_case_id` to NULL and `unresolved` to true on the suspect rows only (the backup CSV holds each row's id and previous target and is written BEFORE any change). Cited-by counts and paragraph cited-by data derive from these links and need their usual recompute afterwards; nothing here recomputes them.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\flag_weak_short_form_links.py --help
```

## `scripts/generate_api_reference.py`

**Purpose:** Generate the checked-in API appendix from the FastAPI OpenAPI schema.

**Operational class:** Documentation generation

**Write/network risk:** read-only

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\generate_api_reference.py
```

## `scripts/generate_schema_reference.py`

**Purpose:** Generate the checked-in schema reference and ERD from SQLAlchemy metadata.

**Operational class:** Documentation generation

**Write/network risk:** read-only

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\generate_schema_reference.py
```

## `scripts/generate_script_catalog.py`

**Purpose:** Generate an operational script catalog from active script modules.

**Operational class:** Documentation generation

**Write/network risk:** read-only

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\generate_script_catalog.py
```

## `scripts/ilit_ingest.py`

**Purpose:** Take decisions into pipeline v3: every layer, in order, insert-only. One command (backend/ingest_v2/intake.py). Three uses. Every one prints what it does; nothing is written without --apply. 1) DRY RUN (default). SELECT only. Reads the chosen decisions, runs every layer in memory and prints the predicted rows per table, the decisions held out and why, and one line per decision. Saves the manifest (the exact decisions, code versions and predictions) to --out and prints its SHA-256: the number the approval names. python scripts/ilit_ingest.py --site-dir C:\ilit\app --new --xml-root C:\ilit\law_xml_855cdfc6 --xml-root C:\ilit\law_batch9\root --code-commit SHA --out D:\ilit_intake\2026-12-20 2) APPLY. Needs Daniel's typed yes to a post naming the command, the commit, the manifest SHA-256 and the predicted rows. Computes the plan again, stops unless the manifest is identical, then writes layer by layer (one transaction each, counted, rolled back on any difference). The undo record is saved after every layer. python scripts/ilit_ingest.py ... same arguments ... --apply --expect-manifest SHA256 --undo-file D:\ilit_intake\2026-12-20\undo.json 3) UNDO of one intake. Dry run by default (counts what would be removed, checks nothing else points at it); --apply with --expect-total N removes it in one transaction (its own typed yes: it deletes rows). python scripts/ilit_ingest.py --site-dir C:\ilit\app --undo D:\ilit_intake\2026-12-20\undo.json [--apply --expect-total N] 4) RESUME of an intake that stopped after layer 5 (for example "QueuePool limit"). Writes only pinpoints, law references and tags, for the decisions of the saved manifest, and adds their runs to the same undo file. Never rewrites layers 1 to 5; stops on any count difference from the manifest. Dry run by default; --apply needs --expect-manifest (the manifest's SHA). python scripts/ilit_ingest.py --site-dir C:\ilit\app --resume UNDO.json --manifest MANIFEST.json --xml-root ... --code-commit SHA [--apply --expect-manifest SHA256] Which decisions: --new = every decision of the chosen courts with text and no stored paragraphs yet (for example the ones scripts/daily_intake.py just imported); --ids FILE = these ids (one per line). New decisions come into the library list (public.cases) through scripts/daily_intake.py, which is its own step with its own yes. The database login comes from --site-dir (the site's own settings, never printed) or --database-url. --xml-root is the Justice law XML the law references are linked against (repeat it for the Constitution folder), as for the statute runs.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ilit_ingest.py --help
```

## `scripts/import_a2aj_decisions.py`

**Purpose:** Dry-run importer for A2AJ Canadian case law decisions. Demonstrates mapping from A2AJ HuggingFace dataset to iLit decision schema. Supports: RPD (Refugee Protection Division), RAD (Refugee Appeal Division), FC (Federal Court), FCA (Federal Court of Appeal), and other Canadian courts. Note: This is a dry-run proof-of-concept. Actual import would require: 1. Database write permissions 2. Deduplication against existing iLit decisions 3. Citation linking setup 4. Embedding generation

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\import_a2aj_decisions.py --help
```

## `scripts/import_a2aj_full.py`

**Purpose:** Full A2AJ Canadian case law importer with deduplication and database writes. Loads A2AJ dataset (226,147 decisions from 29 courts), deduplicates against existing iLit corpus, and imports non-duplicate cases from target courts: - Federal Court (FC): 35,990 decisions - Federal Court of Appeal (FCA): 7,813 decisions - Supreme Court of Canada (SCC): 10,893 decisions - Refugee Appeal Division (RAD): 14,216 decisions - Refugee Protection Division (RPD): 6,729 decisions Total target: 75,641 new cases available for import.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\import_a2aj_full.py --help
```

## `scripts/import_canlaw_staging.py`

**Purpose:** Import Hugging Face staging records into the primary CaseLibrary database.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\import_canlaw_staging.py --help
```

## `scripts/import_fc_decisions.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\import_fc_decisions.py --help
```

## `scripts/import_historical_statutes.py`

**Purpose:** Importer for historical point-in-time statute versions from justice.gc.ca. Fetches statute versions from PITIndex.html and extracts text from point-in-time HTML pages. Stores multiple versions with their in-force dates to enable decision-date matching (core of Phase 1 requirement). Example: IRPA had 12+ versions between 2017-2026; this importer stores them with their effective dates so a decision from 2019-06-15 can be matched to the IRPA version that was in force on that date.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\import_historical_statutes.py --help
```

## `scripts/import_seed_cases_from_a2aj_api.py`

**Purpose:** Import missing seed cases via A2AJ REST API /fetch. Designed for targeted backfill of known citations (not bulk scraping).

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\import_seed_cases_from_a2aj_api.py --help
```

## `scripts/import_statutes.py`

**Purpose:** Importer for Canadian federal statutes from Justice Laws XML (justice.gc.ca). Imports statute text with versioning information (in-force dates) for: - Immigration and Refugee Protection Act (IRPA) - Immigration and Refugee Protection Regulations (IRPR) - Citizenship Act - Customs Act - Federal Courts Act - Federal Courts Rules - Canadian Charter of Rights and Freedoms Uses: justice.gc.ca REST API for statute versions and text. License: Open Government License (Canada)

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\import_statutes.py --help
```

## `scripts/index_legislation.py`

**Purpose:** Index authoritative legal sources into section-addressable references.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\index_legislation.py --help
```

## `scripts/ingest_a2aj_api.py`

**Purpose:** Ingest A2AJ records from a paginated API into local /ingest. This complements parquet ingestion by allowing direct sync from a live A2AJ API.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_a2aj_api.py --help
```

## `scripts/ingest_a2aj_citation_network.py`

**Purpose:** Ingest A2AJ citation-network data into local provenance tables and graph edges.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_a2aj_citation_network.py --help
```

## `scripts/ingest_a2aj_parquet.py`

**Purpose:** Raw-ingest A2AJ case-law Parquet records without OpenAI calls.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_a2aj_parquet.py --help
```

## `scripts/ingest_canlii_seed_cases.py`

**Purpose:** Ingest seed immigration cases from CanLII by citation. Mode A: direct HTML fetch + parse from CanLII case pages. Notes: - CanLII may return anti-bot 403 pages for some requests. This script logs those failures and continues so you can still ingest whatever is accessible. - The script posts normalized payloads to the existing local /ingest endpoint.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_canlii_seed_cases.py --help
```

## `scripts/ingest_hf_fc_activity.py`

**Purpose:** Load the Hugging Face FC activity dataset into the canonical database tables.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_hf_fc_activity.py --help
```

## `scripts/ingest_synthetic_cases.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_synthetic_cases.py --help
```

## `scripts/ingest_v2_citation_pinpoints.py`

**Purpose:** Paragraph pinpoints for the resolved citations in ingest_v2 (new table beside case_citation_resolutions), insert-only. Steps (--step): export read only (SELECT), site login: writes the resolved citations that carry pinpoint words (--cites-out) and the numbered paragraphs of the cited decisions (--targets-out), jsonl.gz. Needs Daniel's typed yes for the site login. sample read only, site login: for the resolution ids in --ids-file (one per line) writes the citing text and the cited paragraphs' stored text (--sample-out) for the blind accuracy read. plan OFFLINE, no database: reads the two export files, builds every pinpoint record, writes the plan file (--plan-out) and prints PREDICTED counts, 20 random rows, min/max, SHA-256 and fingerprint (--dry-run-file saves it). create DRY RUN by default; --apply --expect-sha256 HASH creates the one new empty table (backend/ingest_v2/citation_pinpoint_schema.sql). Needs a typed yes (DDL). apply needs the table, the plan and its hashes, the predicted counts and a typed yes naming them: inserts one pin run in ONE transaction, counts, rolls back on any difference from the prediction. No UPDATE, no DELETE. undo DRY RUN by default; --apply --expect-rows N deletes that pin run's own rows (its own typed yes). python scripts/ingest_v2_citation_pinpoints.py --step export --site-dir C:\ilit\app --resolve-run 3 --cites-out cites.jsonl.gz --targets-out targets.jsonl.gz python scripts/ingest_v2_citation_pinpoints.py --step plan --cites-file cites.jsonl.gz --targets-file targets.jsonl.gz --plan-out plan.jsonl.gz --dry-run-file dry.txt

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_citation_pinpoints.py --help
```

## `scripts/ingest_v2_citation_resolve.py`

**Purpose:** Resolve the stored case citations to library decisions in ingest_v2 (new table beside case_citations), insert-only. Four steps (--step), all with the site's own login (--site-dir), because the stored citations live in ingest_v2: create DRY RUN by default; --apply --expect-sha256 HASH creates the two new empty tables from backend/ingest_v2/citation_resolve_schema.sql in one transaction. Needs Daniel's typed yes (DDL). plan read only (SELECT): reads the library (public.cases, FC/FCA/SCC) and the stored citations of --citation-run, resolves, writes the plan file (--plan-out, jsonl.gz) and prints PREDICTED counts, 20 random parts, the 20 most-cited targets, min/max, SHA-256 and fingerprint (--dry-run-file saves it). Needs Daniel's typed yes for the site login. apply needs the tables, the plan file and its hashes, the predicted counts, and Daniel's typed yes naming them: checks the hashes, that every planned cite id still exists in the extraction run, inserts the run and all rows in ONE transaction, counts, rolls back on any difference from the prediction. No UPDATE, no DELETE in this step. undo DRY RUN by default; --apply --expect-rows N deletes that run's rows (its own typed yes) and marks the run undone. python scripts/ingest_v2_citation_resolve.py --step plan --site-dir C:\ilit\app --citation-run 1 --plan-out PLAN.jsonl.gz --dry-run-file out.txt python scripts/ingest_v2_citation_resolve.py --step apply --site-dir C:\ilit\app --citation-run 1 --code-commit SHA --plan-file PLAN.jsonl.gz \ --expect-plan-sha256 H1 --expect-fingerprint H2 --expect-parts N --expect-resolved R --undo-file undo.txt

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_citation_resolve.py --help
```

## `scripts/ingest_v2_citation_resolve_offline.py`

**Purpose:** Run the citation resolver over saved files only. Reads and writes local files only. Use it to see what a resolver change would do before a plan step on the P5 (about 80 seconds for the whole library). python scripts/ingest_v2_citation_resolve_offline.py --library-csv LIBRARY.csv --plan-glob "PLAN.jsonl.gz.part*" --out resolved.json --library-csv: the library decisions (the columns backend.ingest_v2.citation_resolve.build_library expects). --plan-glob: the extraction plan file(s) (jsonl.gz, one line per decision), whole or split into parts. --out: json list of [case_id, row_seq, part_seq, target_case_id, reason, competing, name_check, candidate_case_id, anchor_row_seq].

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_citation_resolve_offline.py --help
```

## `scripts/ingest_v2_citations_create_tables.py`

**Purpose:** Create the four empty ingest_v2 citation tables from backend/ingest_v2/citation_schema.sql. DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), whether the ingest_v2 section exists, whether the tables already exist, and the SHA-256 of citation_schema.sql. --apply runs citation_schema.sql in ONE transaction (all of it or nothing) and lists the tables created. It needs Daniel's typed yes, and --expect-sha256 equal to the file hash named in that post. It creates new, empty objects only, in ingest_v2 only; nothing in public.*. Undo (also needs his yes, while the tables are empty or after undoing their runs), in this order: DROP TABLE ingest_v2.citation_gaps; DROP TABLE ingest_v2.case_citations; DROP TABLE ingest_v2.citation_decisions; DROP TABLE ingest_v2.citation_runs; Usage: python scripts/ingest_v2_citations_create_tables.py --site-dir C:\ilit\app [--apply --expect-sha256 HASH]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_citations_create_tables.py --help
```

## `scripts/ingest_v2_citations_offline.py`

**Purpose:** Run the citation reader over a CSV of decisions. Reads and writes local files only. Usage: python scripts/ingest_v2_citations_offline.py CASES.csv --out rows.csv [--gaps gaps.csv] [--court FC] CASES.csv needs id, court, citation, full_text (date optional). Writes one row per citation found (with paragraph, status and flags), optionally the uncovered citation-shaped text, and prints counts per court.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_citations_offline.py --help
```

## `scripts/ingest_v2_citations_undo.py`

**Purpose:** Undo one run of ingest_v2 case citations: delete that run's rows and mark the run undone. DRY RUN BY DEFAULT (read only): shows the run, its row counts per table, whether a newer run exists, and the foreign keys that point at the citation tables (only the three row tables -> citation_runs may). --apply (needs Daniel's own typed yes: it DELETES the run's rows) needs --expect-decisions, --expect-citations and --expect-gaps equal to the dry run's counts, deletes in one transaction, checks nothing of the run is left, and marks the run 'undone'. A run is never edited. Only the newest run that is not undone can be undone. python scripts/ingest_v2_citations_undo.py --site-dir C:\ilit\app --run-id R python scripts/ingest_v2_citations_undo.py --site-dir C:\ilit\app --run-id R --apply --expect-decisions D --expect-citations N --expect-gaps G

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_citations_undo.py --help
```

## `scripts/ingest_v2_citations_write.py`

**Purpose:** Store the pipeline v3 citation reader's output for FC, FCA and SCC in ingest_v2 (baseline run), insert-only. Two steps. The reader runs once, in step 1. STEP 1, PLAN (default; reads only, writes no database row): reads every FC, FCA and SCC decision with text from public.cases (SELECT only; the read-only login is enough), runs backend/ingest_v2/citations.py on it exactly as scripts/ingest_v2_citations_offline.py does, and writes one line per decision to --plan-out (jsonl.gz). It prints the PREDICTED counts, the plan file's SHA-256 and fingerprint, the 20 largest decisions, 20 random rows, the first and last row and the lowest and highest confidence rows (--dry-run-file saves that output). With a login that can see ingest_v2 (the site's own) it also checks each decision against its stored version and paragraphs, and says how many rows would be written. --cases-csv FILE (id, court, citation, date, language, full_text) reads a CSV instead of the database, for tests. STEP 2, --apply (needs the site login, the four tables from ingest_v2_citations_create_tables.py and Daniel's typed yes to a post naming this command, the commit and the predicted numbers): reads --plan-file back, stops unless its SHA-256 and fingerprint equal the approved ones and the recounted numbers equal --expect-*, stops on any decision whose stored version was made from different text, then inserts the run and all rows in ONE transaction, counts what it wrote and rolls everything back on any difference from the prediction. The script holds no UPDATE and no DELETE. Rows of decisions with no ingest_v2 version cannot be written yet; they are counted (--expect-no-version N, default 0). Undo: scripts/ingest_v2_citations_undo.py --run-id R --apply --expect-citations N ... (its own typed yes). python scripts/ingest_v2_citations_write.py --site-dir C:\ilit\app --code-commit SHA --workers 6 --plan-out PLAN.jsonl.gz --dry-run-file out.txt python scripts/ingest_v2_citations_write.py --site-dir C:\ilit\app --code-commit SHA --apply --plan-file PLAN.jsonl.gz --expect-plan-sha256 H1 \ --expect-fingerprint H2 --expect-decisions D --expect-citations N --expect-gaps G --undo-file undo.txt

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_citations_write.py --help
```

## `scripts/ingest_v2_compare_stored.py`

**Purpose:** Compare chunker v2 with the paragraph rows the site holds now. Reads files only: no database, no network. Usage: python scripts/ingest_v2_compare_stored.py CASES.csv CHUNKS.csv --out compare.csv CASES.csv needs id, court, citation, language, full_text. CHUNKS.csv is an export of case_chunks rows with case_id, chunk_set, chunk_index, chunk_label, paragraph_start, text (only chunk_set = 'paragraph' is used). For every paragraph number found by either side it records whether the two texts are the same, the new one is shorter (usually a heading or signature moved out), longer (usually a paragraph the old rows lost), different, or present on one side only. Writes one row per decision and prints a summary per court.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_compare_stored.py --help
```

## `scripts/ingest_v2_constitution_offline.py`

**Purpose:** Offline build and check of the Constitution Acts text from the Justice Laws page. No database, no network, no model. python scripts/ingest_v2_constitution_offline.py --html FullText.html --out-dir OUT [--rows 'EXPORT_part*.jsonl.gz'] Writes OUT/eng/acts/CONST-1867.xml, CANADA-1982.xml and CONST-1982.xml (Justice-style XML for the law reader; OUT is a valid --xml-root for the link step) and prints counts and checks. With --rows, also counts how many export references would link to these texts (references that carry an instrument key but no Justice id).

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_constitution_offline.py --help
```

## `scripts/ingest_v2_create_schema.py`

**Purpose:** Create the ingest_v2 database section from backend/ingest_v2/schema.sql (plan: chunking-v2, step 4). DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), whether that login may create a schema in this database, whether ingest_v2 already exists, and the SHA-256 of schema.sql. --apply runs schema.sql in ONE transaction (all of it or nothing) and lists the tables created. It needs Daniel's typed yes, and --expect-sha256 equal to the schema file hash named in that post. It creates new objects only and touches no other schema. Undo (also needs his yes, while the section is empty or after undoing its runs): DROP SCHEMA ingest_v2 CASCADE; Usage: python scripts/ingest_v2_create_schema.py --site-dir C:\ilit\app [--apply --expect-sha256 HASH]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_create_schema.py --help
```

## `scripts/ingest_v2_fingerprints.py`

**Purpose:** Fingerprint decisions offline, the way the ingest_v2 writer does. Reads files only: no database, no network. Usage: python scripts/ingest_v2_fingerprints.py CASES.csv --ids IDS.csv --out fingerprints.csv [--code-dir DIR] For each listed decision it writes the source_sha256 and output_sha256 that scripts/ingest_v2_write.py would compare with the stored version, plus the row counts. Run it once with the code that wrote a run (--code-dir: an unpacked copy of that commit) and once with the new code: the decisions whose output_sha256 differs are exactly the ones the writer will write again (when the text itself has not changed). That gives the --expect-versions number before the writer's own dry run, which must then print the same number. CASES.csv needs the columns id, court, citation, full_text. IDS.csv has an "id" column or one id per line.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_fingerprints.py --help
```

## `scripts/ingest_v2_laws_create_tables.py`

**Purpose:** Create the five empty ingest_v2 law-text tables from backend/ingest_v2/laws_schema.sql. DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), whether the ingest_v2 section exists, whether the tables already exist, and the SHA-256 of laws_schema.sql. --apply runs laws_schema.sql in ONE transaction (all of it or nothing) and lists the tables created. It needs Daniel's typed yes, and --expect-sha256 equal to the file hash named in that post. It creates new, empty objects only, in ingest_v2 only; nothing in public.*. Undo (also needs his yes, while the tables are empty or after undoing their runs), in this order: DROP TABLE ingest_v2.law_provisions; DROP TABLE ingest_v2.law_headings; DROP TABLE ingest_v2.law_parts; DROP TABLE ingest_v2.law_versions; DROP TABLE ingest_v2.law_runs; Usage: python scripts/ingest_v2_laws_create_tables.py --site-dir C:\ilit\app [--apply --expect-sha256 HASH]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_laws_create_tables.py --help
```

## `scripts/ingest_v2_laws_link_coverage.py`

**Purpose:** Offline coverage and quality run for law links over a statute-reference export (jsonl or jsonl.gz parts). Reads the export (one JSON row per reference: decision_id, court, date, paragraph, start, end, text, result, law_id, instrument_key, provision, provision_to, status, flags, ...), links every row to the stored Justice law text (backend/ingest_v2/law_link.py) and writes counts and, when asked, a fixed-seed blind-read sample. Read only and offline: no database, no network, no model. Output files only go to --out-prefix. Coverage tiers (every row falls in exactly one): linked law and provision found in the stored text (exact or parent) law_only the law is named and stored but the row has no provision (a whole-Act reference) outside_justice the row names a law that Justice's current list does not hold on purpose (Charter, Constitution Acts, repealed federal Acts such as the Immigration Act, treaties, provincial law); nothing to link to source_not_available the law is identified for certain but iLit does not have its text (former Immigration Act and Regulations 1978, Quebec codes, provincial laws, bare "Securities Act", and the Refugee Convention/Protocol, which iLit may not use for permission reasons); counted apart, a source gap and not a linking failure (backend/ingest_v2/law_gap.py) law_id_missing the row names a law (instrument key set) that Justice holds and the library stores, but the extraction gave no Justice id (an extraction gap, not a gap in the law text) no_law the extraction found no law for the row not_linked law and provision present but the provision is not in the stored text (cause counted) python scripts/ingest_v2_laws_link_coverage.py --rows 'EXPORT_part*.jsonl.gz' --xml-root FOLDER --out-prefix OUT/cov [--blind-sample 200 --seed 20261203]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_laws_link_coverage.py --help
```

## `scripts/ingest_v2_laws_link_offline.py`

**Purpose:** Offline quality run for law links: read statute rows, link each to the stored law text, count what links and why not. Read only and offline: it reads a rows file (a .json or .json.gz list of rows with court, year, law_id, provision, text, before, after), the Justice XML at the pinned commit (--xml-root, folder with eng/acts and eng/regulations), and writes only the files named by --out-prefix. No database, no network, no model. python scripts/ingest_v2_laws_link_offline.py --rows ROWS.json.gz --xml-root FOLDER --out-prefix OUT/link_run # blind-read package: N rows picked by a fixed seed from the rows whose result is shown, never looked at before python scripts/ingest_v2_laws_link_offline.py --rows ROWS.json.gz --xml-root FOLDER --out-prefix OUT/link_run \ --blind-sample 160 --seed 20261202 --sample-sets DEV_open

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_laws_link_offline.py --help
```

## `scripts/ingest_v2_laws_offline.py`

**Purpose:** Offline dry run of the law-text reader (backend/ingest_v2/laws.py). Reads XML files, prints counts and checks. READ-ONLY and OFFLINE: no database, no network, no model. It writes nothing unless --out is given (one JSON file). python scripts/ingest_v2_laws_offline.py --first-laws # the first 25 laws named below python scripts/ingest_v2_laws_offline.py --all-repo-xml # every XML file in the repo snapshot python scripts/ingest_v2_laws_offline.py --xml PATH [--xml PATH] # chosen files add --known-answers to run the fixed known-answer check (hand-written expectations, see KNOWN_ANSWERS) For each law: counts, flags, and the checks of laws.run_checks. Then, over the chosen laws: the 20 longest provisions, 20 random provisions (seeded), the shortest and longest, and the known-answer results. The offline index (data/statute_index) is pinned to a different Justice commit than the XML snapshots in the repo, so a few section labels differ for that reason alone; the output lists them rather than hiding them.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_laws_offline.py --help
```

## `scripts/ingest_v2_laws_undo.py`

**Purpose:** Undo one run of the ingest_v2 law-text writer: delete that run's law_versions rows (parts, headings and provisions follow by cascade) and mark the run undone. DRY RUN BY DEFAULT, read only: prints how many rows the run holds in each table. --apply deletes them in one transaction; it needs Daniel's typed yes and --expect-laws N, --expect-provisions N equal to the dry-run counts. Only the latest run that is not undone can be undone. Nothing outside the five law tables is touched. Usage: python scripts/ingest_v2_laws_undo.py --site-dir C:\ilit\app --run-id R [--apply --expect-laws N --expect-provisions N]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_laws_undo.py --help
```

## `scripts/ingest_v2_laws_write.py`

**Purpose:** Write the text of laws (current text only) into ingest_v2: law, parts, headings and provisions. DRY RUN BY DEFAULT. It reads the XML files named in the manifest from a checkout of the Justice XML repository (--justice-root), checks every file's SHA-256 against the manifest, cuts each law with backend/ingest_v2/laws.py, runs the checks, and prints what it WOULD insert: counts per law and in total, the 20 largest provisions, 20 fixed random provisions, the shortest, and the laws that carry a flag. With no database login it is fully offline; with --site-dir or --database-url (the read-only login is enough) it also says which laws are already stored. Nothing is written. --dry-run-file saves the output. --apply inserts, insert-only, into ingest_v2.law_runs, law_versions, law_parts, law_headings and law_provisions only (never public.*, never an existing row), in ONE transaction. It needs the five tables (scripts/ingest_v2_laws_create_tables.py) and Daniel's typed yes to a post naming this command, the commit and the predicted counts. It stops before writing unless --expect-laws, --expect-parts, --expect-headings and --expect-provisions all equal the predicted counts, and after writing it counts the run's rows and rolls everything back if any count differs. Undo: scripts/ingest_v2_laws_undo.py --run-id R. Usage: python scripts/ingest_v2_laws_write.py --justice-root PATH_TO_laws-lois-xml --code-commit SHA --dry-run-file out.txt python scripts/ingest_v2_laws_write.py --justice-root PATH --code-commit SHA --site-dir C:\ilit\app --apply \ --expect-laws N --expect-parts N --expect-headings N --expect-provisions N

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_laws_write.py --help
```

## `scripts/ingest_v2_measures.py`

**Purpose:** Independent measures for chunker v2 and for the stored paragraph rows. Reads files only: no database, no network. Usage: python scripts/ingest_v2_measures.py v2 CASES.csv --out measures.csv python scripts/ingest_v2_measures.py stored CASES.csv --chunks CHUNKS.csv --out measures.csv The same per-decision measures as the chunking baseline of 2026-11-21 (chunking-v2/baseline), so the new chunker is not graded only by its own checks: stuck_heading_real a heading-shaped line (today's chunker's own rule, scripts/chunk_cases.py) at the end of a paragraph that is not the last one, and is not a signature, date, place or list item stuck_end_lines signature, date, place or name lines left at the end of the last paragraph parts_tile_text v2 only: 1 if the parts cover the text in order with no overlap and only white space between The signature and date patterns are copied here, not imported from backend.ingest_v2.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_measures.py --help
```

## `scripts/ingest_v2_metadata_all_write.py`

**Purpose:** Write every metadata field for FC, FCA, SCC, RPD and RAD decisions into ingest_v2.case_metadata_all. DRY RUN BY DEFAULT: it reads the decisions (SELECT on public.cases), reads each with the metadata reader exactly as the offline test script does, compares with the rows already in use (if the tables exist), and prints what it WOULD insert: counts per court and per field (filled, held), the 20 largest rows, 20 fixed random rows, and the lowest and highest rows. Nothing is written. A dry run works with the read-only login. --dry-run-file saves that output; --report writes one CSV row per decision with every field. --apply inserts, insert-only, into ingest_v2.case_metadata_all and metadata_all_runs only (never public.*, never an existing row). It needs the two tables (scripts/ingest_v2_metadata_create_tables.py --all-fields) and Daniel's typed yes to a post naming this command, the commit and the predicted count. With --expect-rows N it stops before writing anything unless the count of rows to insert equals N. After writing it counts the run's rows and reports any difference. Undo: scripts/ingest_v2_metadata_undo.py --all-fields --run-id R. A field in doubt is left empty and named in held_fields (see backend/ingest_v2/metadata_all_store.py). --withhold COURT:FIELD,... holds fields not cleared for writing (default FC:solicitor); the dry run names them. If the first metadata tables (ingest_v2.case_metadata, run 1) exist, the dry run also compares docket, decision date and judge with the row in use there, court by court, and lists up to 20 differences of each kind. Usage: python scripts/ingest_v2_metadata_all_write.py --site-dir C:\ilit\app --code-commit SHA --dry-run-file out.txt python scripts/ingest_v2_metadata_all_write.py --site-dir C:\ilit\app --code-commit SHA --apply --expect-rows N

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_metadata_all_write.py --help
```

## `scripts/ingest_v2_metadata_create_tables.py`

**Purpose:** Create the two empty ingest_v2 metadata tables from backend/ingest_v2/metadata_schema.sql. DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), whether the ingest_v2 section exists, whether the two tables already exist, and the SHA-256 of metadata_schema.sql. --apply runs metadata_schema.sql in ONE transaction (all of it or nothing) and lists the tables created. It needs Daniel's typed yes, and --expect-sha256 equal to the file hash named in that post. It creates new, empty objects only, in ingest_v2 only. Undo (also needs his yes, while the tables are empty or after undoing their runs): DROP TABLE ingest_v2.case_metadata; DROP TABLE ingest_v2.metadata_runs; Usage: python scripts/ingest_v2_metadata_create_tables.py --site-dir C:\ilit\app [--apply --expect-sha256 HASH] python scripts/ingest_v2_metadata_create_tables.py --all-fields --site-dir C:\ilit\app [--apply --expect-sha256 HASH]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_metadata_create_tables.py --help
```

## `scripts/ingest_v2_metadata_offline.py`

**Purpose:** Run the metadata reader v2 over a CSV of decisions and report what it read. Reads files only: no database, no network, no model calls. Usage: python scripts/ingest_v2_metadata_offline.py CASES.csv --out report.csv [--facts facts.csv] [--court FC] CASES.csv needs the columns id, court, citation, full_text; the column date (the dataset's decision date) is used for a check when present. FC, FCA, SCC, RPD and RAD rows are read. Writes one row per decision (status, flags and the main facts) and prints, per court, how many decisions have each fact and each flag. With --facts it also writes every fact as its own row with the words it was read from.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_metadata_offline.py --help
```

## `scripts/ingest_v2_metadata_undo.py`

**Purpose:** Undo one run of the ingest_v2 metadata writer: delete that run's rows in ingest_v2.case_metadata (or, with --all-fields, in ingest_v2.case_metadata_all). DRY RUN BY DEFAULT, read only: prints how many rows the run holds. --apply deletes them in one transaction and marks the run undone; it needs Daniel's typed yes and --expect-rows N equal to the dry-run count. Only the latest run that is not undone can be undone. Nothing outside that table and its runs table is touched. Usage: python scripts/ingest_v2_metadata_undo.py --site-dir C:\ilit\app --run-id R [--apply --expect-rows N] python scripts/ingest_v2_metadata_undo.py --all-fields --site-dir C:\ilit\app --run-id R [--apply --expect-rows N]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_metadata_undo.py --help
```

## `scripts/ingest_v2_metadata_write.py`

**Purpose:** Write docket, decision date and judge for FC, FCA and SCC decisions into ingest_v2.case_metadata. DRY RUN BY DEFAULT: it reads the decisions (SELECT on public.cases), reads each with the metadata reader exactly as the offline test script does, compares with the rows already in use (if the tables exist), and prints what it WOULD insert: counts per court and field, the 20 largest rows, 20 fixed random rows, and the lowest and highest rows. Nothing is written. A dry run works with the read-only login. --dry-run-file saves that output. --apply inserts, insert-only, into ingest_v2.case_metadata and metadata_runs only (never public.*, never an existing row). It needs the two tables (scripts/ingest_v2_metadata_create_tables.py) and Daniel's typed yes to a post naming this command, the commit and the predicted count from the dry run. With --expect-rows N it stops before writing anything unless the count of rows to insert equals N. After writing it counts the run's rows in the database and reports any difference. Undo: scripts/ingest_v2_metadata_undo.py --run-id R (--undo-file saves the exact undo command). A field in doubt is left empty (see backend/ingest_v2/metadata_store.py). Counsel and parties are not written. Usage: python scripts/ingest_v2_metadata_write.py --site-dir C:\ilit\app --code-commit SHA --dry-run-file out.txt python scripts/ingest_v2_metadata_write.py --site-dir C:\ilit\app --code-commit SHA --apply --expect-rows N

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_metadata_write.py --help
```

## `scripts/ingest_v2_offline_run.py`

**Purpose:** Run chunker v2 over a CSV of decisions and report the checks. Reads files only: no database, no network. Usage: python scripts/ingest_v2_offline_run.py CASES.csv --out report.csv [--json-dir DIR] [--court FC] CASES.csv needs the columns id, court, citation, language, full_text (the audit export qa_cases.csv has them). Writes one row per decision (status, counts, flags) and prints a summary per court. With --json-dir it also writes each decision's parts, headings and paragraphs as JSON for reading.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_offline_run.py --help
```

## `scripts/ingest_v2_outcome_create_tables.py`

**Purpose:** Create the two empty ingest_v2 outcome tables from backend/ingest_v2/outcome_schema.sql. DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), whether the ingest_v2 section exists, whether the two tables already exist, and the SHA-256 of outcome_schema.sql. --apply runs outcome_schema.sql in ONE transaction (all of it or nothing) and lists the tables created. It needs Daniel's typed yes, and --expect-sha256 equal to the file hash named in that post. It creates new, empty objects only, in ingest_v2 only. Removing them again (also needs his yes, while the tables are empty or after undoing their runs) is two statements: drop table ingest_v2.case_outcomes, then drop table ingest_v2.outcome_runs. Usage: python scripts/ingest_v2_outcome_create_tables.py --site-dir C:\ilit\app [--apply --expect-sha256 HASH]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_outcome_create_tables.py --help
```

## `scripts/ingest_v2_outcome_dry_run.py`

**Purpose:** Dry run of the outcome reader (how the case ended) over FC, FCA, SCC, RPD and RAD decisions. READ ONLY. It reads the decisions (SELECT on public.cases, nothing else), reads each with outcome reader 3.1.1 (backend/ingest_v2/outcome_ending.py over outcome.py) and prints what a later write WOULD store: per court the count of granted, dismissed and granted in part, how many answers carry the doubt flag, and why; then the 20 largest decisions, 20 fixed random decisions, and the lowest and highest ids, each with its answer and flag. This script cannot write: it has no apply option and holds no INSERT, UPDATE, DELETE or DDL statement. It works with the read-only login. Writing the answers anywhere is a separate script and needs Daniel's typed yes. Usage: python scripts/ingest_v2_outcome_dry_run.py --site-dir C:\ilit\app --code-commit SHA --dry-run-file out.txt --report rows.csv python scripts/ingest_v2_outcome_dry_run.py --cases-csv CASES.csv --code-commit SHA (no database: columns id, court, citation, full_text)

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_outcome_dry_run.py --help
```

## `scripts/ingest_v2_outcome_readings.py`

**Purpose:** Read and store how every FC, FCA and SCC decision ended (ingest_v2.outcome_readings), with outcome reader 4. Three commands, each a DRY RUN unless --apply is given. --apply needs Daniel's typed yes in the PC thread. create-tables creates the two empty tables of backend/ingest_v2/outcome_reading_schema.sql, in one transaction. --apply needs --expect-sha256, the hash of that file as named in the approval post. store reads every decision (SELECT on public.cases), compares it with the row in use, and prints what it would insert: counts per court and kind, how many are flagged for a person to check, the fingerprint of all the readings, the 20 largest, 20 fixed random decisions and the lowest and highest ids. --apply inserts them in ONE transaction, only if the count and the fingerprint equal --expect-rows and --expect-results-sha256, then counts the rows again. No existing row is changed. --compare FILE says how many readings equal an earlier report (matched by court and citation). undo counts the rows of the latest run. --apply --expect-rows N deletes that run's rows and its run row. python scripts/ingest_v2_outcome_readings.py create-tables --site-dir C:\ilit\app python scripts/ingest_v2_outcome_readings.py store --site-dir C:\ilit\app --code-commit SHA --output out.txt --report rows.csv python scripts/ingest_v2_outcome_readings.py undo --site-dir C:\ilit\app --run-id R

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_outcome_readings.py --help
```

## `scripts/ingest_v2_outcome_undo.py`

**Purpose:** Undo one run of the ingest_v2 outcome writer: delete that run's rows in ingest_v2.case_outcomes and its row in ingest_v2.outcome_runs. DRY RUN BY DEFAULT, read only: prints how many rows the run holds. --apply deletes them in one transaction; it needs Daniel's typed yes and --expect-rows N equal to the dry-run count. Only the latest run can be undone. Nothing outside those two tables is touched. Usage: python scripts/ingest_v2_outcome_undo.py --site-dir C:\ilit\app --run-id R [--apply --expect-rows N]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_outcome_undo.py --help
```

## `scripts/ingest_v2_outcome_write.py`

**Purpose:** Store how each decision ended (outcome reader 3.1.1) for FC, FCA, SCC, RPD and RAD in ingest_v2.case_outcomes. DRY RUN BY DEFAULT: it reads the decisions (SELECT on public.cases), reads each with the outcome reader exactly as scripts/ingest_v2_outcome_dry_run.py does, compares with the rows already in use (if the tables exist), and prints what it WOULD insert: per court the count of granted, dismissed and granted in part and how many carry the doubt flag; the fingerprint of all the answers; the 20 largest decisions, 20 fixed random decisions, and the lowest and highest ids. Nothing is written. A dry run works with the read-only login. --apply inserts, insert-only, into ingest_v2.case_outcomes and ingest_v2.outcome_runs only (never public.*, never an existing row; this script holds no statement that changes or removes a row). It needs the two tables (scripts/ingest_v2_outcome_create_tables.py) and Daniel's typed yes to a post naming this command, the commit and the predicted count. --expect-rows N (required) stops it before writing unless the count of rows to insert equals N; --expect-results-sha256 H stops it unless the answers have that fingerprint. The whole run is ONE transaction: the run row and every decision row are stored together or not at all, and the rows are counted before it is kept. Every decision is stored with its answer; a doubtful answer is stored with flagged = true. Undo: scripts/ingest_v2_outcome_undo.py --run-id R (saved to --undo-file). --results-csv FILE only prints the fingerprint of a dry-run CSV report (columns id, court, answer, flag, why): no database is opened. Usage: python scripts/ingest_v2_outcome_write.py --database-url URL --code-commit SHA --dry-run-file out.txt python scripts/ingest_v2_outcome_write.py --site-dir C:\ilit\app --code-commit SHA --apply --expect-rows N --expect-results-sha256 H --undo-file undo.txt

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_outcome_write.py --help
```

## `scripts/ingest_v2_side_by_side.py`

**Purpose:** Old and new paragraphs side by side, for a list of decisions (chunking-v2). READ ONLY. For each decision it reads, in one read-only transaction: - the paragraph rows the site uses now (public.case_chunks, chunk_set = 'paragraph'), and - the current ingest_v2 version (parts, headings and paragraphs, with its status and flags), and writes ONE self-contained HTML page: old rows on the left, the new headings and paragraphs on the right. Nothing is written to the database. The page holds decision text, so keep it inside the project. Usage: python scripts/ingest_v2_side_by_side.py --site-dir C:\ilit\app --ids ids.csv --out side_by_side.html The ids file is a CSV with an "id" column, or one id per line (at most 300 ids).

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_side_by_side.py --help
```

## `scripts/ingest_v2_site_coverage_check.py`

**Purpose:** Coverage check for moving the site to the v3 tables. READ ONLY, counts and names only: no decision text, no keys. For each v3 layer (paragraphs, details, outcomes, tags, citations, law references, pinpoints) it counts, per court, how many library decisions with text have a row, and lists the first 20 decision ids that have none. It also prints the latest run id of each layer, the indexes on the ingest_v2 tables, the field names held in case_metadata_all, the outcome reason codes with counts, estimated row counts, and how much of the old paragraph keyword index covers the old paragraph chunks (the search stays on the old index for now). Written for step 1 of the ordered plan (/mnt/project-files/site-v3-map/SITE_TO_V3_MAP_2026-12-12.md, section 4). This script cannot write: it holds only SELECT statements, no apply option, no INSERT, UPDATE, DELETE or DDL. It needs the site's database login, so it runs only after the PC thread has posted this command and Daniel has typed his yes there. Usage: python scripts/ingest_v2_site_coverage_check.py --site-dir "C:\Users\danny\OneDrive\Desktop\AI CaseLibrary" --out coverage.txt

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_site_coverage_check.py --help
```

## `scripts/ingest_v2_site_coverage_check2.py`

**Purpose:** Second coverage check (follow-up to ingest_v2_site_coverage_check.py). READ ONLY: SELECT statements, counts and ids only. Settles which "missing" rows in the first check are real gaps and which are natural (a decision with no citations has no citation links; a decision naming no law has no law references): 1. decisions where citations were found but no citation link row exists, by court (plus 20 ids); 2. resolved citations that print a pinpoint but have no pinpoint row, by court of the citing decision; 3. decisions with zero citations found (so no links expected), by court; 4. what each statute run covered (scope text cut to 300 characters, run counts, rows); 5. decisions whose text names IRPA or the Regulations (plain text match, counted only) but have no law reference row, by court. It cannot write. It needs the site login, so it runs only after the PC thread posts this command and Daniel types his yes. Usage: python scripts/ingest_v2_site_coverage_check2.py --site-dir "C:\Users\danny\OneDrive\Desktop\AI CaseLibrary" --out coverage2.txt

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_site_coverage_check2.py --help
```

## `scripts/ingest_v2_statute_carry_build.py`

**Purpose:** Build data/statute_index/statute_link_carry_v1.jsonl.gz: every link pick statute runs 2 and 3 applied, with the words it was made on. Offline and read only: it reads run 3's own input files (the 12-03 reference export, run 2's link-gap overlay and run 3's combined safe link picks; their SHA-256 are the ones recorded in ingest_v2.statute_runs for runs 2 and 3) and writes one file. No database, no network. See backend/ingest_v2/statute_carry.py for how a new statute run uses the file. python scripts/ingest_v2_statute_carry_build.py --rows 'statute_refs_ce60a6df_part*.jsonl.gz' \ --overlay link_gap_overlay_picks_c54ccdd2.jsonl.gz --picks picks_one_row_v2.jsonl.gz --out data/statute_index/statute_link_carry_v1.jsonl.gz

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_statute_carry_build.py --help
```

## `scripts/ingest_v2_statute_create_tables.py`

**Purpose:** Create the two empty ingest_v2 statute-reference tables from backend/ingest_v2/statute_schema.sql. DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), whether the ingest_v2 section exists, whether the tables already exist, and the SHA-256 of statute_schema.sql. --apply runs statute_schema.sql in ONE transaction (all of it or nothing) and lists the tables created. It needs Daniel's typed yes, and --expect-sha256 equal to the file hash named in that post. It creates new, empty objects only, in ingest_v2 only; nothing in public.*. Undo (also needs his yes, while the tables are empty or after undoing their runs), in this order: DROP TABLE ingest_v2.statute_refs; DROP TABLE ingest_v2.statute_runs; Usage: python scripts/ingest_v2_statute_create_tables.py --site-dir C:\ilit\app [--apply --expect-sha256 HASH]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_statute_create_tables.py --help
```

## `scripts/ingest_v2_statute_export.py`

**Purpose:** Read-only export of the law references of decisions, in the file format of ingest_v2_statute_write.py. The statute writer loads an export file of reader rows. This script runs the law reader (backend/ingest_v2/lawref, see docs/LAW_REFERENCES.md) over stored decision texts and writes its rows. It writes nothing to any database. python scripts/ingest_v2_statute_export.py --courts RPD,RAD --site-dir C:\ilit\app --out-prefix OUT\statute_refs_rpdrad --workers 4 python scripts/ingest_v2_statute_export.py --courts RPD,RAD --cases-csv cases.csv --out-prefix OUT\x # from a CSV (tests) Output: OUT_part0.jsonl.gz ... (one JSON row per law reference: decision_id, court, start, end, text, result, rule, status, flags, group_index, group_size, law_note, instrument_key, normalized, provision, provision_to, law_id, law_name, reason, score, reader_version, date (the decision's date: laws were renumbered in 1988); "rule" says how the law was found, e.g. "after:title" or "context") and a manifest line with the row count, per-court counts and each part's SHA-256.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_statute_export.py --help
```

## `scripts/ingest_v2_statute_undo.py`

**Purpose:** Undo one run of ingest_v2.statute_refs: delete that run's rows and mark the run undone. DRY RUN BY DEFAULT (read only): shows the run, its row count by status, whether a newer run exists, and the foreign keys that point at the two tables (only statute_refs -> statute_runs may). --apply (needs Daniel's own typed yes: it DELETES the run's rows) needs --expect-rows N equal to the run's count, deletes in one transaction, checks nothing of the run is left, and marks the run 'undone'. A run is never edited. Only the newest run that is not undone can be undone. python scripts/ingest_v2_statute_undo.py --site-dir C:\ilit\app --run-id R python scripts/ingest_v2_statute_undo.py --site-dir C:\ilit\app --run-id R --apply --expect-rows N

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_statute_undo.py --help
```

## `scripts/ingest_v2_statute_write.py`

**Purpose:** Write EVERY statute reference of FC, FCA and SCC into ingest_v2.statute_refs (linked, source not available, or could not determine, with the reason), as one new run in ingest_v2.statute_runs. Insert-only. DRY RUN BY DEFAULT. Without a database login it is fully offline: it reads the reference export and the Justice law XML, builds every row (backend/ingest_v2/statute_rows.py) and prints the PREDICTED counts, the row fingerprint, the known-answer checks, the 20 largest decisions, 20 random rows and the first and last row. With a read-only login to the database it also resolves each reference to its current decision version and paragraph and each linked law to its stored law version, and checks that every linked (law, address, index) exists in the stored law text. Nothing is written. --apply (needs the login, the two tables from ingest_v2_statute_create_tables.py and Daniel's typed yes to a post naming this command, the commit and the predicted numbers) writes in ONE transaction: the run row and every reference row, then counts the run's rows by status and rolls everything back on any difference from the prediction. The script holds no UPDATE and no DELETE. It stops unless --expect-refs, --expect-counts and --expect-fingerprint all equal the dry run's numbers, and unless the dry run's checks pass. Decisions with no current ingest_v2 version cannot be written yet; their references are counted and listed (--expect-no-version N says how many are expected, default 0). Operational: the plan holds every row in memory (about 4 GB for the first run) and the write is one transaction of that size; the site can keep running; free disk (about 0.7 to 1.2 GB, an estimate) is stated before the write. Undo: scripts/ingest_v2_statute_undo.py --run-id R --expect-rows N (its own typed yes: it deletes the run's rows). python scripts/ingest_v2_statute_write.py --rows 'EXPORT_part*.jsonl.gz' --xml-root DIR [--xml-root DIR2] --code-commit SHA --dry-run-file out.txt python scripts/ingest_v2_statute_write.py ... --site-dir C:\ilit\app --apply --expect-refs N --expect-counts linked=A,source_not_available=B,could_not_determine=C --expect-fingerprint H --undo-file undo.txt

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_statute_write.py --help
```

## `scripts/ingest_v2_tag_groups.py`

**Purpose:** Write (or check) the list files made from the vocabulary outline files. Offline: no database, no network. python scripts/ingest_v2_tag_groups.py write the three files in backend/ingest_v2/tag_vocab/ python scripts/ingest_v2_tag_groups.py --check fail when either file is not what the outline files produce flat_terms.tsv the flat list the tagger uses: one tag per exact wording (wording, capitals mode, the plural and UK/US forms). tag_groups.tsv the old nesting kept on the side for the later linking step: per tag, the old topic it sat under and its broad/ambiguous flags. old_topics.tsv holds each old topic: path, parent, extra parents, related links, notes. The tagger never reads either, and nothing in a stored hit depends on them.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_tag_groups.py --help
```

## `scripts/ingest_v2_tags_create_tables.py`

**Purpose:** Create the five empty ingest_v2 keyword tag tables from backend/ingest_v2/tag_schema.sql. DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), whether the ingest_v2 section exists, whether the tables already exist, and the SHA-256 of tag_schema.sql. --apply runs tag_schema.sql in ONE transaction (all of it or nothing) and lists the tables created. It needs Daniel's typed yes, and --expect-sha256 equal to the file hash named in that post. It creates new, empty objects only, in ingest_v2 only; nothing in public.*. Undo (also needs his yes, while the tables are empty or after undoing their runs), in this order: DROP TABLE ingest_v2.tag_hits; DROP TABLE ingest_v2.tag_decisions; DROP TABLE ingest_v2.tag_spellings; DROP TABLE ingest_v2.tag_topics; DROP TABLE ingest_v2.tag_runs; Usage: python scripts/ingest_v2_tags_create_tables.py --site-dir C:\ilit\app [--apply --expect-sha256 HASH]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_tags_create_tables.py --help
```

## `scripts/ingest_v2_tags_offline.py`

**Purpose:** Run the keyword tagger over a CSV (or the zipped sample) of decisions. Reads and writes local files only. Usage: python scripts/ingest_v2_tags_offline.py CASES.csv|sample.zip --report report.txt [--out hits.csv] [--court FC] [--limit N] [--show PREFIX [--show-n 40]] [--seed 1] CASES.csv (or cases.csv inside the zip) needs id, court, full_text (citation, language optional). Writes one row per tag occurrence to --out (decision, paragraph, offsets, text as found, topic, spelling) and a report: counts per tree, topics per decision, the most common topics and spellings, topics never found, the 20 decisions with the most hits, 20 random hits, and the min and max rows. --show prints random hits in context for topics whose id starts with PREFIX (for reading hits by eye).

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_tags_offline.py --help
```

## `scripts/ingest_v2_tags_undo.py`

**Purpose:** Undo one run of ingest_v2 keyword tags: delete that run's rows and mark the run undone. DRY RUN BY DEFAULT (read only): shows the run, its row counts per table, whether a newer run exists, and the foreign keys that point at the tag tables (only the tag tables themselves may). --apply (needs Daniel's own typed yes: it DELETES the run's rows) needs --expect-topics, --expect-spellings, --expect-decisions and --expect-hits equal to the dry run's counts, deletes in one transaction, checks nothing of the run is left, and marks the run 'undone'. A run is never edited. Only the newest run that is not undone can be undone. python scripts/ingest_v2_tags_undo.py --site-dir C:\ilit\app --run-id R python scripts/ingest_v2_tags_undo.py --site-dir C:\ilit\app --run-id R --apply --expect-topics T --expect-spellings S --expect-decisions D --expect-hits N

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_tags_undo.py --help
```

## `scripts/ingest_v2_tags_write.py`

**Purpose:** Store the pipeline v3 keyword tags (one row per occurrence, with location) in ingest_v2, insert-only. Two steps. The tagger runs once, in step 1. STEP 1, PLAN (default; reads only, writes no database row): reads every decision with text in the chosen courts from public.cases (SELECT only), tags it with backend/ingest_v2/tags.py exactly as scripts/ingest_v2_tags_offline.py does, and writes the vocabulary (first line) and one line per decision to --plan-out (jsonl.gz). It prints the PREDICTED counts, the plan file's SHA-256 and fingerprint, counts by tree and language, topics in more than a third of decisions (broad candidates), the 20 largest decisions, 20 random rows, the first and last row and the min and max rows (--dry-run-file saves that output). With a login that can see ingest_v2 and the new tables it also checks each decision against its stored version and paragraphs. --cases-csv FILE (id, court, citation, language, full_text) reads a CSV instead of the database. STEP 2, --apply (needs the site login, the five tables from ingest_v2_tags_create_tables.py and Daniel's typed yes to a post naming this command, the commit and the predicted numbers): reads --plan-file back, stops unless its SHA-256 and fingerprint equal the approved ones and the recounted numbers equal --expect-*, stops on any decision whose stored version was made from different text, then inserts the run, the vocabulary and all rows in ONE transaction, counts what it wrote and rolls everything back on any difference from the prediction. The script holds no UPDATE and no DELETE. Undo: scripts/ingest_v2_tags_undo.py --run-id R (its own typed yes). python scripts/ingest_v2_tags_write.py --site-dir C:\ilit\app --code-commit SHA --workers 6 --plan-out PLAN.jsonl.gz --dry-run-file out.txt python scripts/ingest_v2_tags_write.py --site-dir C:\ilit\app --code-commit SHA --apply --plan-file PLAN.jsonl.gz --expect-plan-sha256 H1 \ --expect-fingerprint H2 --expect-decisions D --expect-hits N --undo-file undo.txt

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_tags_write.py --help
```

## `scripts/ingest_v2_undo_run.py`

**Purpose:** Undo one ingest_v2 run (plan: chunking-v2, section 2.6). Touches the ingest_v2 section only. DRY RUN BY DEFAULT: prints what the undo would do (rows per table, pointers moved back, pointers removed), read only. --apply needs --expect-versions N equal to the dry run's case_versions count, then in ONE transaction moves each decision's current pointer back to its previous version (or removes it if the run wrote its first version), deletes the run's versions with their parts, headings and paragraphs, and marks the run "undone" (the run row is kept as the record). Only the latest run that is not already undone can be undone. An undo is a deletion: it needs Daniel's typed yes to a post with the dry-run output. Usage: python scripts/ingest_v2_undo_run.py --run-id R [--apply --expect-versions N]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_undo_run.py --help
```

## `scripts/ingest_v2_widen_courts.py`

**Purpose:** Let ingest_v2 hold RPD and RAD decisions: widen the court check on ingest_v2.case_versions (chunking-v2). DRY RUN BY DEFAULT, read only: prints the login it would use (never the password), the current court check on ingest_v2.case_versions and the number of versions per court. --apply replaces that check, in ONE transaction, with CHECK (court IN ('FC', 'FCA', 'SCC', 'RPD', 'RAD')). It is DDL on ingest_v2 only (no other schema, no rows changed) and needs Daniel's typed yes. It stops unless the current check is the original FC, FCA and SCC one. --undo puts the original check back, also in one transaction and also with his typed yes. It stops while any RPD or RAD version is stored (undo those runs first with scripts/ingest_v2_undo_run.py). Usage: python scripts/ingest_v2_widen_courts.py --site-dir C:\ilit\app [--apply | --undo]

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_widen_courts.py --help
```

## `scripts/ingest_v2_write.py`

**Purpose:** Write chunker v2 output into the ingest_v2 database section (plan: chunking-v2, steps 5 and 6). DRY RUN BY DEFAULT: it reads the decisions (SELECT on public.cases), chunks and checks them, compares them with what ingest_v2 already holds (if the section exists), and prints the rows it WOULD write per table and court. Nothing is written. A dry run works with the read-only login. --apply writes, insert-only, into ingest_v2 only (never public.*). It needs the section to exist (backend/ingest_v2/schema.sql) and Daniel's typed yes to a post naming this command, the commit and the predicted counts from the dry run. With --expect-versions N it stops before writing anything unless the count of new versions equals N (the number in that post). After writing it counts the run's rows in the database and reports any difference from the prediction. Undo: scripts/ingest_v2_undo_run.py --run-id R. Usage: python scripts/ingest_v2_write.py --ids pilot_ids.csv --mode pilot --code-commit SHA [--apply --expect-versions N] python scripts/ingest_v2_write.py --all --mode full --code-commit SHA [--apply --expect-versions N] The database login comes from --site-dir (the site's own settings, never printed), --database-url or DATABASE_URL. The job holds one connection, runs at low priority, gives each statement a time limit and, with --health-url, pauses while the site answers slowly.

**Operational class:** Source acquisition or canonical import

**Write/network risk:** network and/or database writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\ingest_v2_write.py --help
```

## `scripts/inspect_context_variants.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\inspect_context_variants.py --help
```

## `scripts/inspect_discussion_units.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\inspect_discussion_units.py --help
```

## `scripts/judge_alias_report.py`

**Purpose:** Read-only report of proposed same-person judge merge groups (no writes).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\judge_alias_report.py --help
```

## `scripts/judge_reconciliation_report.py`

**Purpose:** Report stored judge metadata and canonical profile-link mismatches without writes.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\judge_reconciliation_report.py --help
```

## `scripts/link_citation_pinpoints.py`

**Purpose:** Persist resolved case-citation paragraph links from stored paragraph chunks.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\link_citation_pinpoints.py --help
```

## `scripts/link_refined_citations.py`

**Purpose:** Link refined citation rows (side table ``citations_refined``) to library cases. Dry run by default: reports how many refined rows would link, by kind, and prints examples. ``--apply`` sets ``target_case_id`` on refined rows that resolve to exactly one case (never on the live ``citations`` table) and marks unmatched formal citations ``unresolved``. Resumable: only rows still without a target are looked at. ``--revert --yes`` clears every link this script wrote for the refine version. Nothing on the site reads these rows unless ``CITATIONS_SOURCE=refined`` is set.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\link_refined_citations.py --help
```

## `scripts/load_case_frames.py`

**Purpose:** Load stored case frames (one JSON file per decision) into case_frames. Dry run by default. Additive only: it adds frames that are missing and never updates or deletes existing ones. A file is named <COURT>_<case id>.json (for example FC_1445.json) and holds the frame with "id" inside. A frame is skipped when its case does not exist, its "id" does not match the file name, or it fails the text-match check (a frame written for a different decision). python scripts/load_case_frames.py DIR # dry run: counts, nothing written python scripts/load_case_frames.py DIR --apply # write (live database: needs the go-ahead) Undo: DROP TABLE case_frames; (or alembic downgrade 0046_paragraph_positions) Run `alembic upgrade head` first so the table exists.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\load_case_frames.py --help
```

## `scripts/load_core150_layers.py`

**Purpose:** Load the three stored layers for the 150 core Federal Court decisions: case frames, issue maps, paragraph notes. Dry run by default. Reads data/core150/{frames,issue_maps,paragraph_notes}.jsonl.gz. Each row is keyed by the neutral citation written with underscores (2005_FC_1103) and linked to the library case with that exact citation. Additive only: it adds rows that are missing and never updates or deletes existing ones. python scripts/load_core150_layers.py # dry run: counts per layer, nothing written python scripts/load_core150_layers.py --apply # write (live database: needs the go-ahead) python scripts/load_core150_layers.py --undo # dry run of the undo: what would be removed python scripts/load_core150_layers.py --undo --apply # remove only the rows this script added Skipped, and counted in the output: a citation with no single library case; a case that already has the layer (frames at this version, any issue map, any notes at this version); a frame that fails the text-match check; a case whose notes do not line up with its paragraphs (the first words of a note's paragraph must be found in the stored text for at least --min-match of the notes). A second set (e.g. the next 158) is loaded with its own labels so its undo never touches the core rows: python scripts/load_core150_layers.py --data data/next158 --frame-source next158-haiku-v3 --note-source next158-v12 [--apply] python scripts/load_core150_layers.py --data data/next158 --frame-source next158-haiku-v3 --note-source next158-v12 --undo [--apply] Without those arguments the labels are core150-haiku-v3 and core150-v12 as before. The issue-map undo removes only rows identical to the file (same decision key, issue number and issue text), so an older map stored for the same decision is never touched. Undo also works by hand: DELETE FROM case_frames WHERE source = 'core150-haiku-v3'; DELETE FROM paragraph_notes WHERE source = 'core150-v12'; DELETE FROM issue_maps WHERE source_key ~ '^[0-9]{4}_[A-Z]+_[0-9]+$'; Run `alembic upgrade head` first (0048 adds paragraph_notes and the new issue_maps columns).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\load_core150_layers.py --help
```

## `scripts/load_issue_maps.py`

**Purpose:** Load the stored issue maps (data/issue_maps/issue_maps.jsonl.gz) into issue_maps and issue_map_questions. Dry run by default. Additive only: it adds rows that are missing and never updates or deletes existing ones. Each row is linked to a library case by the live case id in the file when that case exists, otherwise by an exact citation match. python scripts/load_issue_maps.py # dry run: counts, how many rows link to a case, nothing written python scripts/load_issue_maps.py --apply # write (live database: needs the go-ahead) Undo: DROP TABLE issue_map_questions; DROP TABLE issue_maps; (or alembic downgrade 0044_refined_pinpoints) Run `alembic upgrade head` first so the tables exist.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\load_issue_maps.py --help
```

## `scripts/load_note_links.py`

**Purpose:** Load stored "possibly the same point" links between paragraph notes. Dry run by default. Reads data/note_links/links.jsonl.gz: rows {citation_key, para, other_citation_key, other_para, score}. Each end is linked to the library case with that exact citation (neutral citation written with underscores). A link is added only when both decisions are in the library and both paragraph notes are already stored (run scripts/load_core150_layers.py first). Additive: existing links are never updated or deleted. python scripts/load_note_links.py # dry run: counts, nothing written python scripts/load_note_links.py --apply # write (live database: needs the go-ahead) python scripts/load_note_links.py --undo # dry run of the undo python scripts/load_note_links.py --undo --apply # remove only rows with this --source label Undo by hand: DELETE FROM paragraph_note_links WHERE source = 'links-v1'; (or DROP TABLE paragraph_note_links). Run `alembic upgrade head` first (0049 adds the table).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\load_note_links.py --help
```

## `scripts/load_position_tags.py`

**Purpose:** Load the whose-position tag files (one case_<id>.json per decision) into paragraph_positions. Dry run by default. Additive only: it adds a row for each decision that has none and never updates or deletes existing rows. Files whose decision is not in the library are skipped and counted. python scripts/load_position_tags.py --dir data/position_learned # dry run: counts, nothing written python scripts/load_position_tags.py --dir data/position_learned --apply # write (live database: needs the go-ahead) Undo: DROP TABLE paragraph_positions; (or alembic downgrade 0045_issue_maps) Run `alembic upgrade head` first so the table exists. Reading the tags in the reader still needs ILIT_LEARNED_POSITIONS=1.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\load_position_tags.py --help
```

## `scripts/load_test_site.py`

**Purpose:** Act as several people using the site at once, and time every request. Reads pages only (GET); no sign-in, nothing is stored. python scripts/load_test_site.py http://127.0.0.1:8001 --people 12 --seconds 60 Each person opens the search page, searches in plain words, opens one of the first decisions with everything the reader asks for, looks at who cites it, then searches for a case name; between steps they pause for 2 to 6 seconds, as a reader does. No two people search for the same thing at the same time. `--people 1` gives the numbers to compare with. A person who meets an error goes on with the next step. A run is stopped early when more than a tenth of the requests fail, so that a struggling site is left alone (a page the site does not have, 404, is shown but not counted for that).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\load_test_site.py --help
```

## `scripts/map_fc_seed_to_local_cases.py`

**Purpose:** Map normalized FC/CanLII seed links to local case IDs. This creates a deterministic bridge from seed links to local DB cases so citation evidence extraction can run on a concrete case set.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\map_fc_seed_to_local_cases.py --help
```

## `scripts/measure_refined_pinpoints.py`

**Purpose:** Measure pinpoints on refined citations, read-only (nothing is written). The refined table does not store the pinpoint yet, so this re-runs the refiner on decisions that already have refined rows and counts the rows that carry a pinpoint. It also counts the same for the first pass alone (pass-one rows, pinpoints read only from the row's own text), which is the "before". python scripts/measure_refined_pinpoints.py --sample 500 --random-seed 7 python scripts/measure_refined_pinpoints.py --sample 500 --csv pinpoint_measure.csv Also checks that the stored refined row count for each decision matches a fresh run (a mismatch means the table was built with older rules).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\measure_refined_pinpoints.py --help
```

## `scripts/merge_argument_lists.py`

**Purpose:** Merge the full-text and notes argument lists for each decision with the vote rule and the side-label rule (files only). Reads a JSON list ``{"id", "full_text": [{"side", "text", "para"}], "notes": [{"side", "text", "paras"}], "repeat_runs": [[...], [...]]}`` (``repeat_runs`` are extra independent full-text reads) and writes the same list with a ``merged`` list per decision. Needs the ``sentence-transformers`` package for the similarity (BAAI/bge-base-en-v1.5, runs on CPU). Nothing is sent anywhere and the database is not touched. Off unless ILIT_ARGUMENT_CHECKER is set.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\merge_argument_lists.py --help
```

## `scripts/package_discussion_units_llm.py`

**Purpose:** Prepare and optionally run a bounded LLM Discussion Unit review.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\package_discussion_units_llm.py --help
```

## `scripts/plan_self_citation_cleanup.py`

**Purpose:** Plan self-citation cleanup candidates without modifying the database.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\plan_self_citation_cleanup.py --help
```

## `scripts/populate_fc_gold_case_ids.py`

**Purpose:** Populate local_case_id in FC gold template from seed-to-case mapping.

**Operational class:** Evaluation artifact maintenance

**Write/network risk:** filesystem writer

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\populate_fc_gold_case_ids.py --help
```

## `scripts/prepare_discussion_units_cohort.py`

**Purpose:** Prepare deterministic reports and no-network requests for a Discussion Unit cohort.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\prepare_discussion_units_cohort.py --help
```

## `scripts/prepare_treatment_teacher_batch.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\prepare_treatment_teacher_batch.py --help
```

## `scripts/profile_reader.py`

**Purpose:** Time where a decision's reader payload spends its time (read-only). Runs build_case_reader_data for one case with per-stage wall times, SQL statement count and the slowest statements, then the real FastAPI route through TestClient (validation, JSON encoding, middleware) so any gap between the function and the HTTP response is visible. Only SELECTs are issued; the session is rolled back. python scripts/profile_reader.py 35874 python scripts/profile_reader.py 35874 28926 --profile-file logs/profile_reader.txt

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\profile_reader.py --help
```

## `scripts/quick_search_engine.py`

**Purpose:** Quick semantic search tester over chunk embeddings. Usage: python -m scripts.quick_search_engine "non-refoulement risk evidence"

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\quick_search_engine.py --help
```

## `scripts/reacquire_source_html.py`

**Purpose:** Bounded HTML snapshot reacquisition for the curated core case subset.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\reacquire_source_html.py --help
```

## `scripts/read_bug_reports.py`

**Purpose:** Read the bug reports saved by the site's "Report a bug" button. Read-only: it only reads files, uses no database and no site login. python scripts/read_bug_reports.py # the 20 newest, one line each python scripts/read_bug_reports.py --limit 50 python scripts/read_bug_reports.py --show ID # one report in full, and the path of its screenshot python scripts/read_bug_reports.py --dir C:\ilit\bug_reports The folder is ``ILIT_BUG_REPORT_DIR`` (or ``--dir``); with neither it is ``data/bug_reports`` in the repo folder.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\read_bug_reports.py --help
```

## `scripts/read_usage_log.py`

**Purpose:** Read the usage record the site keeps for members who said yes (backend/usage_log.py). Read-only: it only reads files, uses no database and no site login. python scripts/read_usage_log.py --summary # per person and day: requests, pages, searches, errors, slowest python scripts/read_usage_log.py --who "Dana Lee" # one person's trail, newest day first (add --day / --days) python scripts/read_usage_log.py --searches # search words, filters, number of results (0 results marked) python scripts/read_usage_log.py --slow 3000 # requests slower than 3000 ms python scripts/read_usage_log.py --errors # 500s, 503 "busy", other failed requests, page errors python scripts/read_usage_log.py --page /cases/ # lines whose path or route contains this python scripts/read_usage_log.py --rid ID # every line with this request id python scripts/read_usage_log.py --day 2026-12-18 --days 7 --limit 200 --dir C:\ilit\usage_logs Days are UTC. With no --day the last --days (default 1) days up to today are read. The folder is ``ILIT_USAGE_LOG_DIR`` (or ``--dir``); with neither it is ``data/usage_logs`` in the repo folder.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\read_usage_log.py --help
```

## `scripts/rebuild_citations_controlled.py`

**Purpose:** Run a bounded, citation-only rebuild with baseline and recovery evidence.

**Operational class:** Citation-only rebuild

**Write/network risk:** database writer; dry-run is default and --apply requires explicit confirmation

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\rebuild_citations_controlled.py --help
```

## `scripts/recompute_citation_metrics.py`

**Purpose:** Refresh the stored "cited by" numbers (citation_metrics). Dry run by default. The stored in_degree was last computed before many citation links were added or cleaned (Baker showed 0 with about 2,900 citing cases), and counted citation rows. It now counts distinct citing cases, as search does. python scripts/recompute_citation_metrics.py # dry run: stored vs live for sample cases and totals python scripts/recompute_citation_metrics.py --apply # recompute and write all rows (needs Daniel's go)

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\recompute_citation_metrics.py --help
```

## `scripts/reextract_statute_references.py`

**Purpose:** Re-extract statute references with the current rules; dry run compares, apply replaces. Why: older extraction dropped decimal sections ("18.1" stored as "18") and mis-handled lists. This reads the same text the original build used (the preferred chunk set, else full text), runs the current extractor, and compares with the stored rows of the same cases. Dry run (default) writes nothing: it reports counts before and after (rows, rows with an instrument, decimal sections, list rows, rows per instrument) and sample changes. --apply with --confirm-statute-reextract first writes every old row of each case to a JSONL backup file, then replaces that case's rows (one transaction per batch). --restore BACKUP puts the backed-up rows back (every column, original ids): for each case in the file it deletes the case's current rows and re-inserts the saved ones. If a case appears more than once in the file (re-runs append), the first entry, the oldest rows, is used. --restore-dry-run reports what it would do. Cases are chosen by --case-id, or by a seeded random sample (--sample N --seed S), or --all; --skip-cases-in BACKUP drops cases a previous apply already backed up (the rest after a first tranche).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\reextract_statute_references.py --help
```

## `scripts/refresh_recent_5000_artifact.py`

**Purpose:** Refresh the derived recent-5000 paragraph retrieval artifact.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\refresh_recent_5000_artifact.py --help
```

## `scripts/regenerate_docs.py`

**Purpose:** Regenerate every checked-in generated doc and sync the backend file inventory. Run this before pushing any change that adds, renames or removes a script or a file under backend/, or changes routes or tables: python scripts/regenerate_docs.py It rewrites docs/API_REFERENCE.generated.md, docs/SCHEMA_REFERENCE.generated.md and docs/SCRIPT_CATALOG.generated.md, then adds a row to the backend inventory in docs/ARCHITECTURE.md for each new backend file (description taken from the module docstring; edit it afterwards if you like) and drops rows for files that no longer exist. Finally it runs scripts/check_generated_docs.py.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\regenerate_docs.py --help
```

## `scripts/remove_redundant_judge_links.py`

**Purpose:** Remove the redundant judge links the 2026-10-20 08:12 backfill_judge_profiles run added. Dry run by default. That run wrote 28,584 case_judge_profiles rows (ids 158,683-187,266). On decisions that already had a link from before the run (id <= 158,682) it added a second one because it only checks for the exact case + profile pair, not for the same judge under another spelling. This script removes a new link only where its decision already had an older link, Federal Court (FC) and Federal Court of Appeal (FCA) only, and only when it is plainly the same judge or junk (the same-judge gate below). Supreme Court (SCC) is left alone: its extra links belong to the panel-string profiles, which are a separate cleanup. New links on decisions with no older link are never touched, and neither are older links or any judge profile. python scripts/remove_redundant_judge_links.py # dry run: pairs, counts, samples, checks python scripts/remove_redundant_judge_links.py --projected-csv out.csv # also write every pair to a CSV python scripts/remove_redundant_judge_links.py --apply --expected-count N # write the change log, then delete (needs Daniel's typed OK) python scripts/remove_redundant_judge_links.py --undo LOG # dry run of the undo: how many rows would go back python scripts/remove_redundant_judge_links.py --undo LOG --apply # put them back (LOG = data/db_fix_backups/redundant_judge_links_<stamp>.jsonl) Same-judge gate: a new link is removed only if its name has the same surname (the last name token, so "Marc Nadon" and "Marc Noël" do not match on "Marc") as a kept (older) name on that decision, or the new name is itself K3 junk. Every other new link is NOT removed: it is listed as "new name differs, needs a human look", with counts per court (THE COURT and "I concur." are not K3 junk, so they wait for a human look). --expected-count is the number of links that would be removed, not counting those. New links are those with id in the run range AND created_at between 2026-10-20 08:12:00 and 08:13:00 (-04:00). Dry runs and the undo dry run use one READ ONLY transaction. The id ranges used are printed, and refuse to be overridden together with --apply. Junk guard: if an OLD link's profile name looks like junk (starts with and/order/judgment/reasons/schedule/annex/ appendix/between/style of cause, or holds a digit or U+FFFD, the K3 pattern), the decision is skipped and listed, because the old link cannot be trusted as the keeper. The dry run then prints K7 (links per decision against the ceilings FC 1, FCA 5), K10 (the same name twice on one decision) and K11 (two names sharing a surname) for the database now and as it would be after the removal, plus before/after counts. The change log (JSON lines) starts with a header line (the id ranges and created_at window used), then holds id, case_id, judge_profile_id, raw_name and created_at of every removed link. --undo --apply puts the rows back with the same ids and created_at, skipping any whose case or profile no longer exists. Backup the table first. Orphaned backfill profiles (id > 1,694 with no links left) are a separate step.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\remove_redundant_judge_links.py --help
```

## `scripts/remove_self_case_citations.py`

**Purpose:** Remove false-positive self-case short-form citation rows. Dry-run is the default. Use --apply only after reviewing the reported count.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\remove_self_case_citations.py --help
```

## `scripts/remove_self_citations.py`

**Purpose:** Guarded removal of exact citation self-links.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\remove_self_citations.py --help
```

## `scripts/repair_glued_word_sections.py`

**Purpose:** Repair statute_references.provision_section values like "25s" or "2d" that came from a word glued to the number. The stored pinpoint has its spaces removed, so "s. 25 ss. 3" or "S. 2(d)" read as section "25s" or "2d" in the first backfill. Real lettered sections are uppercase ("224A", "83A", "1F", "39B") or lowercase before a bracket ("224a(1)"), so this touches only rows whose stored pinpoint has LOWERCASE letters straight after the digits and no bracket, never rows of the Criminal Code or Income Tax Act (old lettered sections), and only when the section can be read again from the cited text itself (reference_text: "section 20.1" -> 20.1, "S. 2d" -> 2). Rows where the text gives no section are left alone. Dry run by default; --apply first writes an undo CSV (id, old section, new section); --undo FILE restores the old values where the row still holds the new one.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\repair_glued_word_sections.py --help
```

## `scripts/repair_range_word_sections.py`

**Purpose:** Repair statute_references.provision_section values like "34t" (from "34 to 37") or "25s" (from "25 s. 3"). The first backfill read the "t" of "to" (or the "a" of "and") as a section suffix, so a range or list pinpoint such as "34 to 37" was stored with provision_section "34t". This re-derives only the rows whose section ends in a letter and whose pinpoint runs the section straight into "to", "and" or "th"; it changes a row only when the corrected section is the old one minus that letter. Dry run by default; --apply writes. Safe to run twice.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\repair_range_word_sections.py --help
```

## `scripts/report_fc_activity_coverage.py`

**Purpose:** Produce counts-only coverage metrics for the Federal Court Activity tables.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\report_fc_activity_coverage.py --help
```

## `scripts/report_fc_activity_motion_unknowns.py`

**Purpose:** Report recurring evidence patterns among unknown FC Activity motions.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\report_fc_activity_motion_unknowns.py --help
```

## `scripts/report_incomplete_short_form_anchors.py`

**Purpose:** Report stored short-form anchors that can be lengthened from source text.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\report_incomplete_short_form_anchors.py --help
```

## `scripts/report_unresolved_citation_shapes.py`

**Purpose:** Report unresolved citation shapes and exact local recovery signals. The database query is read-only. The report distinguishes exact citation, canonical-title, alias, self-case, and ambiguous signals so a later writer can be limited to a measured, precision-safe family.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\report_unresolved_citation_shapes.py --help
```

## `scripts/resolve_citation_targets.py`

**Purpose:** Resolve stored citation rows to locally available target cases. This intentionally does not extract citations again or call external services.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\resolve_citation_targets.py --help
```

## `scripts/resolve_short_citation_targets.py`

**Purpose:** Link stored case names and shortened citations to unambiguous authorities.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\resolve_short_citation_targets.py --help
```

## `scripts/resplit_paragraph_chunks.py`

**Purpose:** Re-split stored paragraph rows with the reader's paragraph numbering (dry run by default). Only the "paragraph" chunk set of each chosen decision is replaced; full_case and section rows are left alone. References that point at an old paragraph row are moved to the new row that holds the same text, so citations, refined citations, statute references and tags keep their ids and their resolved targets (nothing is rebuilt): - rows in the same decision (citations, citations_refined, statute_references, statute_references_refined, case_tags) are moved by character position and their offsets re-based; - rows in other decisions that point at this decision's paragraphs (citations.target_chunk_id, citations_refined.target_chunk_id) are moved by their stated paragraph number, or cleared when no single new row holds that paragraph. A new row whose text is identical to an old row keeps that row's stored embedding; embeddings of rows whose text changes are dropped (the report counts both). The dry run does the whole change inside a transaction and rolls it back, so its reference and embedding counts are exact. The paragraph keyword index (table paragraph_search, no foreign key) is kept in step in the same transaction: the decision's old index rows are deleted and every new row is indexed; the undo record lists the old indexed chunk ids so --undo restores them. Every applied decision first writes a JSON undo record (old rows with their original ids and embeddings, and the old values of every reference changed). `--undo FILE` puts the old rows back and restores the references. Examples: python scripts/resplit_paragraph_chunks.py --case-ids-csv ids.csv --report report.csv python scripts/resplit_paragraph_chunks.py --court SCC --year-from 2005 --apply --undo-dir undo_resplit

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\resplit_paragraph_chunks.py --help
```

## `scripts/review_fc_activity_local.py`

**Purpose:** Run one bounded, evidence-constrained FC Activity review through the local provider.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\review_fc_activity_local.py --help
```

## `scripts/run_case_intelligence_request.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_case_intelligence_request.py --help
```

## `scripts/run_citation_rebuild_progress.py`

**Purpose:** Run a bounded citation rebuild in 10-case progress batches and print compact extraction counts.

**Operational class:** Orchestration

**Write/network risk:** database/network job runner

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_citation_rebuild_progress.py --list-jobs
```

## `scripts/run_discussion_units_cohort.py`

**Purpose:** Run a manifest of Discussion Unit cases with durable skip/retry state.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_discussion_units_cohort.py --help
```

## `scripts/run_fc_activity_openai_structured_pilot.py`

**Purpose:** Run a bounded, review-only structured FC Activity extraction pilot.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_fc_activity_openai_structured_pilot.py --help
```

## `scripts/run_jobs.py`

**Purpose:** Run opt-in interval jobs in a separate process, without database or dotenv imports.

**Operational class:** Standalone interval orchestration

**Write/network risk:** DB-free scheduler; opt-in child commands may write or use network; defaults disabled

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_jobs.py --list
```

## `scripts/run_live_analysis_mocks.py`

**Purpose:** Run the synthetic Live Analysis documents and score them against expected.json (read-only, nothing stored). Usage: python scripts/run_live_analysis_mocks.py [folder] [--no-library] The default folder is tests/live_analysis_mocks; the long speed document (03) lives in /mnt/project-files/live-analysis/mock-docs and is only scored when it is in the folder given.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_live_analysis_mocks.py --help
```

## `scripts/run_local_paragraph_summary_baseline.py`

**Purpose:** Generate a bounded, report-only local paragraph-summary baseline.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_local_paragraph_summary_baseline.py --help
```

## `scripts/run_model_paragraph_experiment.py`

**Purpose:** Run a bounded model-paragraph versus deterministic-paragraph experiment.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_model_paragraph_experiment.py --help
```

## `scripts/run_outcome_checker.py`

**Purpose:** Second-opinion outcome reader for cases the rules leave "unclear" (advisory data, never overwrites). Dry run by default: counts the cases, estimates tokens and cost, calls nothing. A real run needs --confirm-spend and OPENAI_API_KEY, stops at --max-usd (never above 1.00), and writes JSONL files to --out. Only open case law is sent. Use --source gold to measure the checker against the hand-read gold set (class-by-class agreement).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_outcome_checker.py --help
```

## `scripts/run_overnight.py`

**Purpose:** Run resumable case acquisition and corpus maintenance jobs overnight.

**Operational class:** Orchestration

**Write/network risk:** database/network job runner

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_overnight.py --list-jobs
```

## `scripts/run_position_tags_library.py`

**Purpose:** Tag the library's immigration decisions (2005 or later) with the rules + learned whose-position tagger. READ-ONLY against the database (SELECT only, no commit). Writes one compact file per decision (``<out>/case_<id>.json``, the shape ``backend/position_tags.py`` reads when ILIT_LEARNED_POSITIONS=1) and one summary JSON. No model call, no network. Safe to stop and rerun: decisions already written are skipped unless --force. python scripts/run_position_tags_library.py --out data/position_learned --summary position-learned-summary.json python scripts/run_position_tags_library.py --out scratch_positions --summary scratch.json --sample 500 # dry run Scope: courts FC, FCA, RAD, RPD, IAD; decision date 2005-01-01 or later; not French; immigration (the same test the tagger was trained and measured on: title, tribunal, or the Immigration and Refugee Protection Act in the first 20,000 characters); at least one numbered paragraph.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_position_tags_library.py --help
```

## `scripts/run_scc_text_only.py`

**Purpose:** Run the SCC-specific text-only enrichment pipeline.

**Operational class:** Orchestration

**Write/network risk:** database/network job runner

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_scc_text_only.py --list-jobs
```

## `scripts/run_treatment_teacher_batch.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_treatment_teacher_batch.py --help
```

## `scripts/run_v2_pipeline.py`

**Purpose:** LEGACY (old pipeline: writes the old tables, not pipeline v3; new cases go through scripts/ilit_ingest.py). Run the complete V2 Pipeline with durable state and per-case quarantine.

**Operational class:** Orchestration

**Write/network risk:** database/network job runner

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_v2_pipeline.py --list-jobs
```

## `scripts/run_v2_pipeline_case.py`

**Purpose:** LEGACY (old pipeline: writes the old tables, not pipeline v3; new cases go through scripts/ilit_ingest.py). Run and compare the complete V2 Pipeline for one canonical case.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_v2_pipeline_case.py --help
```

## `scripts/run_v2_text_only_fast.py`

**Purpose:** Fast text-only V2 Pipeline runner for non-SCC cases.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\run_v2_text_only_fast.py --help
```

## `scripts/sample_pinpoint_forms.py`

**Purpose:** Count the pinpoint forms that really occur in decisions (read-only sampling aid). Usage: python scripts/sample_pinpoint_forms.py FCA.parquet RPD.parquet [--limit N] [--verify-target FCA.parquet] Input is any parquet with an ``unofficial_text_en`` column (A2AJ dataset shards). Classifies each paragraph/page pinpoint into a shape such as ``N``, ``N-N``, ``N,N and N``, ``N ff``, then reports how much of each shape the repo parser (``backend.citation_refine.pinpoints``) turns into the right set of numbers.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\sample_pinpoint_forms.py --help
```

## `scripts/sample_statute_extraction.py`

**Purpose:** Draw a random sample of real decisions and write the statute references the extractor finds, for hand-checking. READ-ONLY: SELECTs from cases and runs the extractor in memory; writes nothing to the database. For each sampled decision it records every extracted statute reference (text, instrument, pinpoint, context) and every "loose" provision mention (s. 12, subsection 5(1), paragraph 3(b) ...) that no extracted reference covers, so both precision and recall can be hand-checked. Sampling is deterministic for a given --seed (md5 order), per court, so a second run reproduces it. Usage: python scripts/sample_statute_extraction.py --cases-per-court 40 --seed 20261006 --out sample.jsonl

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\sample_statute_extraction.py --help
```

## `scripts/scheduled_intake_daemon.py`

**Purpose:** Low-priority scheduled intake of new decisions from A2AJ and court sources. Runs continuously on Daniel's PC, checking for new decisions every 6 hours (A2AJ) or 24 hours (court sources), deduplicating, and importing without interfering with the live site. Designed to be pausable, resume-able, and disable-able. Disable by: - Setting SCHEDULED_INTAKE_ENABLED=false in .env - Renaming script to .disabled

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\scheduled_intake_daemon.py --help
```

## `scripts/score_position_holder.py`

**Purpose:** Score backend/position_holder.py against stored model labels. Offline only: reads two folders of JSON (no database, no network). --props folder of proposition files (para number, propositions with holder) --reports folder of deterministic case reports holding the paragraph text Example: python scripts/score_position_holder.py --props ai_poc_data/bundle5/props --reports ai_poc_data/bundle4/recent/reports --out position_holder_scores.json The stored labels are model output, not a lawyer's truth; this measures agreement only.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\score_position_holder.py --help
```

## `scripts/score_search_gold.py`

**Purpose:** Score the case search box against a gold query set (read-only; run on the PC). Modes: legacy (exact-phrase only, the behaviour before the sentence fix), words (most-of-the-words ILIKE), paragraph (paragraph index; needs the paragraph_search table). Example: python scripts/score_search_gold.py --mode paragraph --out scores_paragraph.json python scripts/score_search_gold.py --compare scores_legacy.json scores_paragraph.json Nothing is written to the database. Landmark and citation queries count a hit when an expected citation is in the top 10; topic and French queries count a hit when a top-10 case text matches every oracle regex (a weak, loose check), and the top 3 titles are printed so a person can read them.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\score_search_gold.py --help
```

## `scripts/seed_tour_fixture.py`

**Purpose:** Fill an empty local database with a test library for checking the site tour (scripts/check_site_tour.py). The real library's result lists run to thousands of pixels, so a tour checked on a handful of cases misses what goes wrong on long lists. This adds the 10 example decisions the tour opens (Vavilov, Abadi, Baker, Dunsmuir, Khosa and five made-up Federal Court files) and --bulk more made-up Federal Court files (default 300) that the tour's searches find: best interests of the child, non-refoulement statutory interpretation, and cessation involving Sri Lanka won by the Minister. Every decision says it is a TEST FIXTURE. Then it runs the same processing, case types, judge profiles and pinpoint linking the real library has. Local only: it refuses any base URL other than localhost, and needs --yes. python scripts/seed_tour_fixture.py --base-url http://localhost:8001 --yes python scripts/check_site_tour.py --base-url http://localhost:8001 --walk --sizes 1440x900,1920x1080

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\seed_tour_fixture.py --help
```

## `scripts/select_discussion_unit_cohort.py`

**Purpose:** Select a bounded, report-only cohort for Discussion Unit labeling.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\select_discussion_unit_cohort.py --help
```

## `scripts/set_dev_pin.py`

**Purpose:** Make the setting line for the full-view PIN. Run on the P5: ``python scripts/set_dev_pin.py``. Asks for the PIN twice (nothing shown, never on the command line), prints one line ``ILIT_DEV_PIN_HASH=...`` to put in the site's settings, and writes nothing else. A short PIN is easy to reverse from its hash, so keep that line on the P5 only. Do not use a PIN you use anywhere else.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\set_dev_pin.py --help
```

## `scripts/set_home_address.py`

**Purpose:** Write the home address list that lets visits from Daniel's home network skip the site login (backend/home_access.py). Run on the site's computer, in the site folder: python scripts/set_home_address.py # ask Cloudflare for this computer's public address(es) and write the file python scripts/set_home_address.py --check # say whether the file matches today's address; writes nothing python scripts/set_home_address.py --off # delete the file: nobody skips the login any more The file is ``data/home_access/addresses.txt`` (git ignores it; ``--file`` or ``ILIT_HOME_ACCESS_FILE`` names another). The address is asked of Cloudflare at ``https://www.ilit.ca/cdn-cgi/trace``, once over IPv4 and once over IPv6; IPv6 is kept as its /64 (the whole home network). The file it writes carries a mark that tells the running site to keep it up to date by itself (every 15 minutes), so a new home address needs nothing from anyone. An address seen through a VPN (Cloudflare WARP or Gateway) is never taken, and more than 4 automatic changes in 24 hours pause the automatic update until this script is run again by hand. The site reads the file again within seconds; no restart is needed. The address is never printed: the output says only what was found and whether the file changed, because this output is pasted into chat and the repository is public.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\set_home_address.py --help
```

## `scripts/set_member_login.py`

**Purpose:** Make the settings for the site login (username plus one shared password). Run on the P5, in a terminal you type in. python scripts/set_member_login.py member --env C:\ilit\app\.env python scripts/set_member_login.py test --env C:\ilit\app\.env --out C:\ilit\claude_test_login.txt [--days 14] python scripts/set_member_login.py test-off --env C:\ilit\app\.env ``member`` asks for the shared password twice (nothing shown, never on the command line) and sets only its hash (``ILIT_MEMBER_PASSWORD_HASH``). ``test`` makes a random password for Claude's test sessions, writes it to ``--out`` (refused inside the repository, so it cannot be committed), and sets its hash and end date. ``test-off`` removes the two test lines. With ``--env`` the line is written into that settings file (a ``.bak`` copy is kept next to it); without it the line is only printed. The password itself is never printed, logged or put in the repo. ``ILIT_MEMBER_LOGIN=1`` and a 32-character ``ILIT_VIEW_SECRET`` must also be in the settings file for the login to switch on.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\set_member_login.py --help
```

## `scripts/speed_probe.py`

**Purpose:** Speed and stability probe for the iLit site (read-only; standard library only). It signs in the way a member does, then times the pages and calls the visible site uses (Home, Research search, the reader and its side panels, Citation Intelligence, Workbench reads), tries many users at once, and sends odd input. It writes nothing to the database: every request is a GET, except the sign-in itself. python scripts/speed_probe.py --base http://127.0.0.1:8002 --secret-file C:\ilit\claude_test_login.txt --login member --guard-url http://127.0.0.1:8001/health/ready --out-dir D:\ilit_intake\speed_2027-01-01 Sign-in: ``--login member`` posts the file's text as the shared/test password to /login and asks not to be recorded in the usage log; ``--login token`` posts it as the x-ilit-dev-token header to /signin/token. The secret is read from the file only; it is never printed or saved in the results. Live guard: while it runs, ``--guard-url`` (normally the live site's /health/ready) is polled every 2 seconds. If three polls in a row are slower than ``--guard-ms`` or not 200, the probe stops at once and says so. Phases (``--phases``): single (one user, cold then warm), terms (search timed word by word), ramp (N users at once, browser-like pauses), odd (strange input), repeat (the same search many times), burst (several sign-ins at once; member login only).

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\speed_probe.py --help
```

## `scripts/study_name_only_context.py`

**Purpose:** Read-only: how many name-only unlinked citations could be linked from the same decision. A name-only citation such as "Hunter v. Canada" often sits in a decision that also cites the same case in full ("Hunter v. Canada (MCI), 2010 FC 123") and that full citation is already linked. This study counts, for FC, FCA and SCC citing decisions, unlinked case citations without a formal citation and sorts them by what the same decision shows: SAME_DECISION_LINKED_UNIQUE one linked row with the same party names, one target SAME_DECISION_LINKED_CONFLICT linked rows with the same party names point at different targets SAME_DECISION_FULL_CITE_UNLINKED same names appear with a formal cite that is also unlinked SURNAME_ONLY_LINKED_UNIQUE single-word alias; one linked row in the decision shares the first surname NO_CONTEXT nothing in the decision to go on SELECTs only in a READ ONLY transaction; no model, no network, no writes. python scripts/study_name_only_context.py --output-dir C:\ilit_backups\unlinked_study

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\study_name_only_context.py --help
```

## `scripts/tag_cases.py`

**Purpose:** LEGACY (old pipeline: writes the old tables, not pipeline v3; new cases go through scripts/ilit_ingest.py). Build deterministic text and metadata tags for canonical cases.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\tag_cases.py --help
```

## `scripts/tag_cases_v2.py`

**Purpose:** LEGACY (old pipeline: writes the old tables, not pipeline v3; new cases go through scripts/ilit_ingest.py). Apply the independent Tagging V2 core whitelist to canonical cases.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\tag_cases_v2.py --help
```

## `scripts/tag_cases_v3.py`

**Purpose:** LEGACY (old pipeline: writes the old tables, not pipeline v3; new cases go through scripts/ilit_ingest.py). Apply the inactive Tagging V3 core whitelist to canonical cases.

**Operational class:** Canonical enrichment or maintenance

**Write/network risk:** database writer unless dry-run is documented

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\tag_cases_v3.py --help
```

## `scripts/top_unlinked_cited.py`

**Purpose:** Read-only: most cited case citations that have no target decision in the library. Groups unlinked case citations from FC, FCA and SCC decisions by a cleaned key (neutral or reporter citation when present, otherwise the case name without pinpoint), counts occurrences and distinct citing decisions, and writes the top rows with the library-gap bucket. SELECTs only, one READ ONLY transaction, no model, no network. python scripts/top_unlinked_cited.py --output C:\ilit_backups\unlinked_study\top_unlinked.csv

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\top_unlinked_cited.py --help
```

## `scripts/train_learned_positions.py`

**Purpose:** Train the learned whose-position weights used by backend/learned_positions.py. Labels: data/position_preview/case_<id>.json (main holder of each printed paragraph, from the stored propositions run: model output, not a lawyer's truth). Text: a folder of <id>.json files with title, court, date and full_text (``scripts/fetch_position_texts.py`` writes them). Decisions dated 2005 or later that concern immigration and whose id is a multiple of 5 are the untouched hold-out: never trained on, only scored. Stage 1 is a logistic model over opening words and rule results; stage 2 reads stage 1's out-of-fold guesses (5 folds by decision) for the neighbouring paragraphs. Needs scikit-learn (training only; the site runs numpy only). python scripts/train_learned_positions.py --texts position_texts [--haiku-labels hk_labels.json] [--write]

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\train_learned_positions.py --help
```

## `scripts/train_learned_roles.py`

**Purpose:** Train the learned paragraph-role weights used by backend/contextual_authority/learned_roles.py. Training data (Haiku labels, never the hand-labelled decisions, so evaluate_case_structure.py scores those as a clean hold-out): - data/eval/case_structure/haiku_drafts_v1.json (text from the core_300_run reports) - data/eval/case_structure/haiku_labels_export_v1.json, "train" split only (text from --export-dir, a folder of case_<id>.json files with a "paragraphs" list). Without --export-dir only the drafts are used. Stage 1 is a word + position model; stage 2 is trained on stage-1 log-probabilities from 5-fold (by decision) cross-fitting. Needs scikit-learn (training only; the site runs numpy only). Run: python scripts/train_learned_roles.py [--export-dir PATH] [--c 1.0]

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\train_learned_roles.py --help
```

## `scripts/train_role_correction.py`

**Purpose:** Train the court-specific role correction used by backend/contextual_authority/role_correction.py. Input is a jsonl.gz of labelled decisions, one per line: ``{"source", "court", "id", "text", "labels": {printed paragraph number: role letter}}`` (role letters M O F I A D). ``--train`` picks the sources to fit on and ``--eval`` the sources to report on (labeller alone vs corrected, per court, strict and within one paragraph). ``--cv K`` also reports K-fold cross-validation by decision over the training sources. Needs scikit-learn and scipy (training only; the site runs numpy only). Run: python scripts/train_role_correction.py DATASET --train readers_w1 readers_w2 readers_w3 hand_dev --eval hand_fresh [--cv 5] [--write]

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\train_role_correction.py --help
```

## `scripts/unlink_impossible_citation_targets.py`

**Purpose:** Unlink citations whose target decision is dated after the citing decision (impossible links). Dry run by default: SELECTs in a READ ONLY transaction, prints counts by citing court, kind and wrong target, and writes a sample. Nothing is written without --apply, and --apply refuses to run without --change-log and --expected-count, and prints linked-citation and wrong-target counts before and after. python scripts/unlink_impossible_citation_targets.py --sample-csv C:\ilit_backups\unlink_sample.csv python scripts/unlink_impossible_citation_targets.py --apply --expected-count N --change-log C:\ilit_backups\unlink_changes.csv python scripts/unlink_impossible_citation_targets.py --undo C:\ilit_backups\unlink_changes.csv --apply What --apply does: for rows whose target is dated more than --min-days after the citing decision, set target_case_id = NULL and unresolved = true. The change log (written and flushed before each batch is updated) holds citation id, previous target, previous unresolved value and the dates, so --undo can restore both columns. A row whose cite text already contains the target's own citation is skipped: there the library date, not the link, is wrong.

**Operational class:** Utility

**Write/network risk:** inspect implementation before execution

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\unlink_impossible_citation_targets.py --help
```

## `scripts/verify_citation_extraction.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Evaluation, audit, or build artifact

**Write/network risk:** usually read-only/filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\verify_citation_extraction.py --help
```

## `scripts/verify_fc_case_existence.py`

**Purpose:** No module docstring; inspect this script before use.

**Operational class:** Source verification

**Write/network risk:** network and filesystem output

**Safe first command**

```powershell
.\venv\Scripts\python.exe scripts\verify_fc_case_existence.py --help
```
