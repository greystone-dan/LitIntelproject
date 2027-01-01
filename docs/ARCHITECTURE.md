# iLit architecture overview

This document is a plain-language map for contributors and technical reviewers.
The implementation and generated references remain authoritative; the
[system reference](../SYSTEM_REFERENCE.md) explains current behavior in more
depth.

## At a glance

```mermaid
flowchart LR
    Sources["Court and secondary sources"]
    Collectors["Collectors and staging<br/>scripts/ · fc_ingest/ · canlaw/"]
    Ingest["Validate and merge<br/>backend/ingestion.py"]
    API["FastAPI<br/>backend/main.py · backend/routes.py"]
    DB[("PostgreSQL + pgvector<br/>canonical and derived tables")]
    Process["Deterministic processing<br/>chunks · metadata · citations · statutes · tags"]
    Services["Search and analytics services"]
    Pages["Research pages<br/>Data Explorer · Citation Map · Statute Library · QA tools"]
    Vectors["Optional embeddings"]
    Uploads["Live Analysis upload<br/>memory only"]
    Reference["Separate reference library"]
    Side["Isolated side projects"]

    Sources --> Collectors --> Ingest --> DB
    API --> Ingest
    DB --> Process --> DB
    DB --> Services --> API --> Pages
    Services -. "when configured and available" .-> Vectors
    Pages --> Uploads
    Collectors -. "separate, non-canonical data" .-> Reference
    Side -. "independent storage boundary" .-> DB
```

Collectors acquire or stage source material; validated case records enter
canonical ingestion and merge policy. PostgreSQL stores cases, source history,
and separate derived products. Deterministic processing creates chunks,
metadata, case citations, statute references, tags, and outcomes. Search and
analytics services read those records for API responses and pages. The Statute
Library serves imported legislation sections and point-in-time statute versions
where the versioned source data is available. Embeddings are an optional
retrieval aid, not a replacement for source text or evidence.

Live Analysis is a distinct path: the supplied DOCX or text-based PDF is read
in memory for analysis and is not written to the case database. Legislation and
other reference-library documents, staging collections, Federal Court activity
data, test data, and isolated side-project data remain distinct from canonical
judgment records.

## Where it runs

The live application and PostgreSQL/pgvector database run together on one
workstation. There is no cloud-hosted production database. GitHub stores the
source repository and runs CI; cloud development sessions do not connect to the
live database. A local contributor can run the API against their own configured
PostgreSQL/pgvector instance.

The application password gate and request audit log are disabled unless
explicitly configured. Upload and parsing limits are active by default and can
be adjusted with the `LITINTEL_MAX_*` environment variables. See
[README.md](../README.md) for the short setup/test instructions and
[SYSTEM_REFERENCE.md](../SYSTEM_REFERENCE.md) for configuration details.

## Engine limits and request failure policy

[`backend/db_limits.py`](../backend/db_limits.py) owns opt-in, validated engine
kwargs and precise timeout classification. `database.py` keeps URL precedence,
sessions and ORM ownership; `main.py` only registers the handlers. Unset limits
preserve SQLAlchemy defaults. PostgreSQL timeout options apply per connection;
SQLite keeps its dialect pool and ignores unsupported QueuePool kwargs.
Diagnosed statement/lock timeouts and QueuePool exhaustion return a safe 503
with `Retry-After: 5`; unrelated errors retain their previous handling.

Scripts may opt into a separate `engine_without_timeout()` and must close their
sessions and dispose it; application limits are neither global database changes
nor implicit changes to other processes. This helper does not erase server/role
defaults. See [configuration and accepted ranges](CONFIGURATION_REFERENCE.md#opt-in-database-limits)
and the [database walkthrough](../.swm/2.40nypbay.sw.md#connection-rules).

## Main data tables

The generated [schema reference](SCHEMA_REFERENCE.generated.md) lists every
column, index, and relationship. These are the main groups in plain language:

| Table or group | What it represents |
| --- | --- |
| `cases` | Canonical decision records, including citation identity, text, and normalized metadata |
| `case_sources`, `ingestion_runs` | Source identity, provenance, hashes, merge history, and ingestion-run counts |
| `case_chunks` | Stored passages or structural chunks linked to a case |
| `case_chunk_embeddings`, `recent_case_chunk_embeddings` | Optional vector representations used for similarity retrieval |
| `citations`, `citation_metrics` | Case-citation occurrences, their evidence locations and resolution state, plus case-level metrics |
| `statute_references` | Separate statute or instrument mentions and their evidence locations |
| `statutes`, `statute_versions`, `statute_sections` | Imported federal statutes, their in-force versions, and the sections for each version |
| `legislation_documents`, `legislation_sections` | Separate reference-library authorities and indexed sections |
| `case_tags`, `case_tagging_status` | Evidence-backed legal tags and the processing status for tag layers |
| `case_outcomes` | Versioned outcome classifications with confidence and source evidence |
| `judge_profiles`, `case_judge_profiles` | Normalized judges and links from judges to decisions |
| `saved_searches`, `search_alerts` | User-configured searches and recorded alert state |
| `fc_activity_cases`, `fc_activity_documents`, `fc_activity_classifications`, `fc_activity_motions`, `fc_activity_summaries`, `fc_activity_alerts` | Federal Court procedural/activity data and derived classifications, separate from judgments |
| `fc_procedural_history` | Separate Federal Court docket/procedural-history records |
| `a2aj_cases`, `a2aj_citation_edges`, `a2aj_case_map` | External A2AJ citation-network records and explicit mappings to canonical cases |

Treat citations, statute references, metadata, tags, outcomes, source records,
and embeddings as distinct layers. A source record or activity event is not
itself a judgment.

## Data sources and use

The project preserves source identity and applicable terms as data is staged
and ingested. Broad source categories include official court material,
secondary legal services, third-party datasets such as A2AJ, government
legislation and guidance used as reference material, and synthetic test data.
Unofficial copies must not be treated as authoritative legal text, and
reference-library documents do not enter canonical case tables. Source
priority supports merge decisions; it is not proof of accuracy or permission
to reuse.

For the source-by-source status, known limits, source handling rules, and
licence/terms notes, see the
[Data Source Register](DATA_SOURCE_REGISTER.md). Verify critical legal
propositions against authoritative records and follow upstream terms.

## Repository map

| Location | Responsibility |
| --- | --- |
| `backend/` | Application, API, persistence, processing, retrieval, and page builders; full inventory below |
| `alembic/` | Deployable schema migrations |
| `scripts/` | Source acquisition, import, enrichment, evaluation, documentation generation, and operations |
| `fc_ingest/` | Federal Court source-specific staging and collection |
| `canlaw/` | Local source archive and staging tools |
| `data/` | Local source, evaluation, reference-library, and runtime artifacts |
| `docs/` | Architecture, source governance, setup, and generated references |
| `tests/` | Automated behavior and contract tests |
| `side_projects/` | Independent utilities and datasets outside the canonical case workflow |
| `legacy/` | Historical marker; archived payloads are no longer tracked |
| `.swm/` | Connected walkthroughs for system architecture and workflows |
| `.github/` | CI and repository automation |

## Backend file inventory

Optional [background jobs](BACKGROUND_JOBS.md) run only through
`scripts/run_jobs.py` in a separate process. Their standard-library scheduler
does not import database configuration or start with the web application.

Each file currently under `backend/` is listed once. The documentation contract
test checks that these paths continue to exist.

| File | Responsibility |
| --- | --- |
| `backend/ai_mode.py` | Central off/local/hosted gate for enhanced API search and research |
| `backend/alert_digest.py` | Pure saved-search digest construction and offline HTML/text rendering, with Minister-loss flags and counted shift notes |
| `backend/analytics_service.py` | Analytics, judge profiles, and Federal Court activity service |
| `backend/appeal_detect.py` | Find, with fixed rules and no model, the Federal Court decision a Federal Court of Appeal decision rules on, and whether |
| `backend/appeal_history.py` | Federal Court decisions that the Federal Court of Appeal set aside, read from a checked list kept in the repository |
| `backend/argument_checker.py` | Free check for wrongly listed arguments, the Minister-appellant side fix, and the vote and side-label rules for merging the full-text and notes argument lists (all off by default) |
| `backend/audit.py` | Optional metadata-only request audit middleware |
| `backend/batch_jobs.py` | Batch calculations and cache handling for discussion-unit work |
| `backend/batch_safety.py` | Safety rails for batch jobs next to the live site: low priority, one connection, time limits, throttling, site health gate, stop file |
| `backend/browser_live.py` | In-browser Live Analysis (prototype, behind ILIT_BROWSER_LIVE=1) |
| `backend/bug_report.py` | Bug reports from the site itself: a floating "Report a bug" button on every page, saved as files on the machine |
| `backend/case_compare.py` | Stored ID/citation input resolution and comparison of stored cross-citations and pinpoints |
| `backend/case_comparison.py` | Read-only case facts, outcome provenance, and distinct shared/unique legal signals |
| `backend/case_family.py` | Case families for the reader: the Federal Court, Federal Court of Appeal and Supreme Court decisions of one case |
| `backend/case_family_rules.py` | Find, with fixed rules and no model, which decisions belong to the same case (offline; the site reads the result) |
| `backend/case_fingerprint.py` | Case fingerprint: deterministic "similar cases by subject" and "shares authorities" (no AI) |
| `backend/case_fingerprint_store.py` | Stored case fingerprints: compute at ingest/batch time, read back into a similarity index |
| `backend/case_formatter.py` | Deterministic formatting of stored decision text for the reader |
| `backend/case_frame.py` | Deterministic case frame (court, proceeding, earlier decision maker, which side the Minister is on) built before any paragraph is read; no model |
| `backend/case_frame_plus.py` | Pass 1 of the argument breakdown: a plain "what is this case" frame, built before any paragraph is classified |
| `backend/case_frame_store.py` | Stored case frames for the reader: read one decision's frame from case_frames |
| `backend/case_processing.py` | Coordinates ordered case-processing stages |
| `backend/case_reader_ui.py` | Builds the case reader with statute-reference integration |
| `backend/case_summary.py` | Read-only stored quick-summary API projection with exact paragraph evidence |
| `backend/case_summary_card.py` | Read-only extractive case-summary card projection with stored outcome, authority, and paragraph-pick evidence |
| `backend/case_types/__init__.py` | Deterministic case-type labels ("what kind of case is this"). No AI at any point |
| `backend/case_types/claim_issues.py` | Deterministic "what was the claim decided on" labels for refugee-protection decisions |
| `backend/case_types/classifier.py` | Deterministic "what type of case is this" classifier |
| `backend/case_types/display.py` | Turn a stored case_type_labels row into what the site shows. Reads stored data only; no classification, no AI |
| `backend/case_types/taxonomy.py` | Case-type taxonomy for Canadian immigration and refugee decisions |
| `backend/cases_by_side.py` | Cases by side: which cases individuals cite and which ones the government cites, issue by issue, each with the judge's sentence |
| `backend/citation_intel_v3.py` | Citation Intelligence panels in the reader (overview, years, courts, judges, outcomes, statutes, companions, table) from the v3 tables |
| `backend/citation_intelligence_prompts.py` | Improved LLM prompts for citation intelligence analysis (unit-level issue assessment) |
| `backend/citation_map.py` | Citation graph and authority analytics |
| `backend/citation_pipeline/__init__.py` | Citation-extraction package exports |
| `backend/citation_pipeline/canlii.py` | CanLII source adapter for citation extraction |
| `backend/citation_pipeline/models.py` | Citation candidate and extraction data shapes |
| `backend/citation_pipeline/pipeline.py` | Runs citation rules, ranks, and filters overlaps |
| `backend/citation_pipeline/rules.py` | Deterministic citation extraction rules |
| `backend/citation_refine/__init__.py` | Second-pass citation and statute refinement package |
| `backend/citation_refine/cases.py` | Refines case-citation candidates |
| `backend/citation_refine/context.py` | Shared whole-document context for refinement |
| `backend/citation_refine/instruments.py` | Instrument registry for law-reference refinement |
| `backend/citation_refine/landmarks.py` | Bare short forms of landmark cases: "Vavilov at para 85" with no full citation in the decision |
| `backend/citation_refine/laws.py` | Refines statute and treaty references |
| `backend/citation_refine/linking.py` | Resolve refined citation rows to library cases (side tables only) |
| `backend/citation_refine/models.py` | Shared refinement data shapes |
| `backend/citation_refine/pinpoints.py` | Parses structured citation pinpoints |
| `backend/citation_refine/resolution.py` | Links refined references to cases, paragraphs, and provisions |
| `backend/citation_refine/short_forms.py` | Reject pass-one short forms whose alias cannot be a name of the case they were anchored to |
| `backend/citation_source.py` | Which citation table the read paths use: the live one (default) or the refined side table |
| `backend/citation_treatment.py` | Pure rules that label how a decision treats a cited authority |
| `backend/citation_treatment_service.py` | Loads stored citations and verifies treatment labels against source text |
| `backend/citation_usage.py` | How a case is cited: which of its paragraphs other decisions name, and where in those decisions the citation sits |
| `backend/citations.py` | Extracts, validates, resolves, and measures citation evidence |
| `backend/cited_case_routes.py` | Addresses of the pages for often-cited decisions the library does not hold (see ``landmark_cases.py``) |
| `backend/contextual_authority/__init__.py` | Contextual-authority analysis package |
| `backend/contextual_authority/case_structure.py` | Case structure: label every paragraph of a decision with its structural role (no AI) |
| `backend/contextual_authority/context_units.py` | Builds contextual text units for analysis |
| `backend/contextual_authority/discussion_units.py` | Deterministic paragraph features and discussion-unit boundaries |
| `backend/contextual_authority/heading_reader.py` | Printed headings of a court decision, read with plain rules (no model, no database) |
| `backend/contextual_authority/learned_roles.py` | Paragraph roles from a small learned word/position model blended with the case-structure rules |
| `backend/contextual_authority/learned_roles_weights.npz` | TODO: describe this file |
| `backend/contextual_authority/models.py` | Contextual-authority data models and text hashing |
| `backend/contextual_authority/observations.py` | Observation and evidence structures for contextual analysis |
| `backend/contextual_authority/opinions.py` | Separate opinions inside one decision (majority, concurring, dissenting reasons), found with plain rules |
| `backend/contextual_authority/outline_v2.py` | Reader outline, second version: four sections with sub-points, and the section a citation sits in (no AI) |
| `backend/contextual_authority/role_correction.py` | Court-specific correction of the paragraph roles, trained on paragraphs read by two independent readers |
| `backend/contextual_authority/role_correction_weights.npz` | TODO: describe this file |
| `backend/contextual_authority/structure_units.py` | Discussion units cut along the decision's skeleton (no AI) |
| `backend/contextual_authority/subthemes.py` | Groups discussion-unit subthemes |
| `backend/contextual_authority/teacher_contract.py` | Validates report-only teacher/evaluation outputs |
| `backend/contextual_authority/unit_roles.py` | Deterministic coarse role labels (facts, issues, analysis, disposition...) for discussion units |
| `backend/contextual_authority/unit_voices.py` | Flags the paragraphs in a discussion unit that the position rules read as the applicant's or respondent's argument (experimental, no AI) |
| `backend/contextual_authority/voting.py` | Voting helpers for contextual review |
| `backend/contextual_intelligence.py` | Contextual tag, statute, and citation intelligence service |
| `backend/database.py` | SQLAlchemy engine, sessions, ORM schema, and database setup |
| `backend/db_limits.py` | Opt-in engine limits, script engine helper, and precise safe timeout responses |
| `backend/decision_dates.py` | The year of a decision when its stored date is plainly wrong |
| `backend/decision_results.py` | How a decision ended, as the site shows it: what the court ruled on, the result, and whether the reading is certain |
| `backend/degraded_mode.py` | Narrow database-connection outage classification, safe HTML/JSON 503 responses, and opt-in retryable panel script |
| `backend/deidentify.py` | Reversible document de-identification |
| `backend/deidentify_names.py` | Finds personal names for the de-identification tool |
| `backend/dev_copy.py` | The dev copy of the site: a second copy on the same computer where new work is tried before users see it |
| `backend/dev_login.py` | Login for the full view: ``/dev`` behind a Cloudflare Access application |
| `backend/discussion_units_sandbox.py` | Read-only cohort search for the discussion-unit experiment |
| `backend/docket_reader.py` | Read Federal Court docket entries: what happened, who did it, when, what it answers and what was decided |
| `backend/docket_story.py` | Join the docket entries of one Federal Court file into its story |
| `backend/document_structure.py` | Maps source HTML structure to plain text |
| `backend/embedding_providers.py` | Shared `EmbeddingProvider` interface; disabled, lazy OpenAI, and process-cached SentenceTransformer implementations |
| `backend/fc_activity.py` | Normalizes Federal Court activity source records |
| `backend/fc_activity_insights.py` | Aggregates Federal Court activity summaries for display |
| `backend/filter_index.py` | What every decision can be filtered by, held in memory: court, date, who won, case type, judge, country, tags, laws |
| `backend/health.py` | Bounded liveness and dependency-readiness probes |
| `backend/home_access.py` | Home network access: visitors from the owner's home internet address skip the site login |
| `backend/ingest_v2/__init__.py` | Second-generation ingestion (plan: chunking-v2, 2026-11-21). Scope is FC, FCA and SCC; the code and the first chunking |
| `backend/ingest_v2/case_reader/__init__.py` | The case-citation reader: finds every reference to another decision and groups the references by case. See reader.py |
| `backend/ingest_v2/case_reader/aliases.py` | Which short names a case can go by, and whether two printed names are the same case (pure Python) |
| `backend/ingest_v2/case_reader/data/known_case_names.csv` | Full case names that belong to one case in 95% of the decisions that print them, with the number of that case. Built by `scripts/build_case_reference_tables.py` |
| `backend/ingest_v2/case_reader/data/known_numbers.csv` | Second report numbers of library decisions ("174 DLR4TH 193" is 1999 2 SCR 817). Built by `scripts/build_case_reference_tables.py` |
| `backend/ingest_v2/case_reader/data/known_short_names.csv` | Short names two or more decisions define for the same case. Built by `scripts/build_case_reference_tables.py` |
| `backend/ingest_v2/case_reader/data/second_names.csv` | A second name several decisions print for a library decision. Built by `scripts/build_case_reference_tables.py` |
| `backend/ingest_v2/case_reader/footnotes.py` | Join a footnote to the words it hangs on |
| `backend/ingest_v2/case_reader/known.py` | Short names the courts use for one case ("Dunsmuir", "Newfoundland Nurses"), learned from the library itself |
| `backend/ingest_v2/case_reader/links.py` | Link every case a decision refers to, once per case, and say why when there is no link (pure Python, no database) |
| `backend/ingest_v2/case_reader/names.py` | Read case names (styles of cause) as printed: "Baker v. Canada (Minister of Citizenship and Immigration)", "In re Sproule", "Mercier c. R." |
| `backend/ingest_v2/case_reader/numbers.py` | Find every case-citation number in a decision (pure Python, no database) |
| `backend/ingest_v2/case_reader/reader.py` | Read every reference to another decision, grouped by the case it means (pure Python, no database, no model) |
| `backend/ingest_v2/case_reader/resolve.py` | One decision's stored citation rows -> a link or a plain reason for each (pure Python, no database) |
| `backend/ingest_v2/case_reader/rows.py` | The reader's answer as rows for ingest_v2.case_citations, and back again (pure Python) |
| `backend/ingest_v2/checks.py` | Automatic checks run on every chunked decision (chunking-v2 plan, section 2.7) |
| `backend/ingest_v2/chunker.py` | Chunker v2: split an FC, FCA or SCC decision into parts, headings and paragraphs |
| `backend/ingest_v2/citation_decisions_court_check_rpd_rad.sql` | TODO: describe this file |
| `backend/ingest_v2/citation_forms_v2.csv` | Second numbers of library decisions (SCR, FCR, FCJ, FTR, DLR ...) learned from decisions that print them beside a neutral citation, with how many decisions print each |
| `backend/ingest_v2/citation_link_rules.py` | Evidence rules of the citation resolver (0.12.0): learned numbers, one-digit slips, short names a decision defines, own party names (pure helpers) |
| `backend/ingest_v2/citation_pinpoint_schema.sql` | The one new ingest_v2 table for paragraph pinpoints (applied by hand, insert-only; a record, not a migration) |
| `backend/ingest_v2/citation_pinpoint_store.py` | Export, plan, write and undo of paragraph pinpoints in ingest_v2 (insert-only; the only deletes are the undo of a run's own rows) |
| `backend/ingest_v2/citation_pinpoints.py` | Paragraph pinpoints of resolved case citations, checked against the cited decision's stored paragraphs (pure Python, no database) |
| `backend/ingest_v2/citation_resolve.py` | Resolve the case citations the pipeline v3 reader found to the library decision each one points to |
| `backend/ingest_v2/citation_resolve_schema.sql` | Two new empty ingest_v2 tables (resolve runs and one resolution row per stored citation), applied by hand after a typed yes |
| `backend/ingest_v2/citation_resolve_store.py` | Plan, write and undo a run of citation resolutions in ingest_v2 (insert-only; the only deletes are the undo of a run's own rows) |
| `backend/ingest_v2/citation_schema.sql` | The four ingest_v2 tables for the baseline case-citation run (applied by hand, insert-only; a record, not a migration) |
| `backend/ingest_v2/citation_store.py` | Read, plan, write and undo a run of case citations in ingest_v2 (insert-only; the only deletes are the undo of a run's own rows) |
| `backend/ingest_v2/citations.py` | Citation reader for ingest_v2: finds the cases, statutes and other authorities a decision cites, and anchors each |
| `backend/ingest_v2/constitution.py` | Constitution Acts text: Justice Laws "Constitutional Documents" page (HTML) in, Justice-style XML out (offline, pure) |
| `backend/ingest_v2/intake.py` | One command for pipeline v3: take a set of decisions through every layer, in order, insert-only |
| `backend/ingest_v2/law_cleanup.py` | Law references, extract step (statute wave E3): four cheap fixes for rows that are not law references as printed |
| `backend/ingest_v2/law_context.py` | Wave R2 (resolve): "the Act" and bare numbers, by a short ladder instead of a guess |
| `backend/ingest_v2/law_extract.py` | Law references, extract step repairs (statute wave E1). Pure functions on the rows the finder returns plus the |
| `backend/ingest_v2/law_gap.py` | References to a law that is identified but whose text iLit does not have (offline, pure) |
| `backend/ingest_v2/law_link.py` | Law links: tie a decision's law reference row to a stored provision (offline, no database, no network, no model) |
| `backend/ingest_v2/law_resolve.py` | Law references, resolve step (statute wave R1): names. Which law do the row's own Act words name? |
| `backend/ingest_v2/law_sweep.py` | Law references, extract step (statute wave E2): a row for every law reference, none for things that are not laws |
| `backend/ingest_v2/law_thread.py` | Section thread: a bare section number takes the law its own decision ties that number to (offline, no database) |
| `backend/ingest_v2/lawref/__init__.py` | The law reference reader: finds every law reference of a decision, decides which law it means, and says why when it cannot be linked |
| `backend/ingest_v2/lawref/agreed.py` | Links two readers agree on |
| `backend/ingest_v2/lawref/cites.py` | Printed law citations: "R.S.C., 1985, c. F-14", "SC 2001, c 27", "SOR/2002-227", "C.R.C., c. 663", "R.S.O. 1990, c. H.8" |
| `backend/ingest_v2/lawref/curated.py` | Hand-kept law names that no list gives: the Constitution, treaties, laws that were repealed or renamed, provincial codes, short names |
| `backend/ingest_v2/lawref/explain.py` | Every reference ends in one of three states, and a reference that does not link says why in one plain sentence |
| `backend/ingest_v2/lawref/names.py` | Find every law named in a decision: full titles, unknown titles, short names, generic words ("the Act"), citations and definitions |
| `backend/ingest_v2/lawref/pins.py` | Find every cited section, rule, article or paragraph: "ss. 34, 35(1)(a) to (c) and 37 of", "Rule 369", "97(1)(b)(ii) of the IRPA" |
| `backend/ingest_v2/lawref/priors.py` | How often each section number means each law, counted over the library's own printed references ("s. 97 of the IRPA") |
| `backend/ingest_v2/lawref/reader.py` | Read every law reference of one decision and decide which law each one means (offline, deterministic, no model) |
| `backend/ingest_v2/lawref/rows.py` | From a decision's text to its rows in ingest_v2.statute_refs: read (reader.py), then link each reference to the stored law text |
| `backend/ingest_v2/lawref/shapes.py` | What each stored law holds: its addresses ("34(1)(f)") and a fingerprint of each provision's first words |
| `backend/ingest_v2/lawref/text.py` | Text helpers of the law reference reader: one-to-one character cleaning (offsets never move) and name keys |
| `backend/ingest_v2/laws.py` | Offline reader for the text of federal laws: Justice Laws XML in, headings and provisions out |
| `backend/ingest_v2/laws_schema.sql` | Draft of five new empty tables in ingest_v2 for the text of laws (runs, versions, parts, headings, provisions). Not a migration: applied by hand once, only with Daniel's yes |
| `backend/ingest_v2/laws_store.py` | Store the text of laws (laws.py output) in ingest_v2, one law at a time, and undo a run |
| `backend/ingest_v2/metadata.py` | Metadata reader v2: decision-level facts (dates, file numbers, judges, parties, counsel and more) read by rules from FC, FCA, SCC, RPD and RAD decisions; no database, no model calls |
| `backend/ingest_v2/metadata_all_schema.sql` | Creates the two all-fields metadata tables in ingest_v2 (runs, one row per decision). Not a migration: applied by hand once, with Daniel's yes |
| `backend/ingest_v2/metadata_all_store.py` | Write EVERY field the metadata reader reads into ingest_v2, one row per decision, and undo a run |
| `backend/ingest_v2/metadata_schema.sql` | TODO: describe this file |
| `backend/ingest_v2/metadata_store.py` | Write the metadata reader's first fields (docket, decision date, judge) into ingest_v2, and undo a run |
| `backend/ingest_v2/outcome.py` | Outcome reader for ingest_v2: what the court ordered on the proceeding, with a safety flag for every doubt |
| `backend/ingest_v2/outcome_ending.py` | Outcome reader 3.1.0 (the second reading and the cross-check; the first reading is outcome.py, 2.9.2): how the case ended (granted / dismissed / granted in part) with a true/false doubt flag |
| `backend/ingest_v2/outcome_reading_schema.sql` | Two new empty tables for the outcome readings (runs, one row per decision). Not a migration: applied by hand |
| `backend/ingest_v2/outcome_reading_store.py` | Store the outcome readings of FC, FCA and SCC decisions (reader 4, backend/ingest_v2/outcome_rules) and undo a run |
| `backend/ingest_v2/outcome_rules/__init__.py` | Reads the outcome of a decision from its text, by rules alone (no model, no network) |
| `backend/ingest_v2/outcome_rules/adjust.py` | Last step: an order that rules both ways, or a ruling on one part only, is not a plain win or loss |
| `backend/ingest_v2/outcome_rules/both_ways.py` | Does the order also rule the other way, or only on a part? Words that go against a plain answer |
| `backend/ingest_v2/outcome_rules/case_or_motion.py` | Is it the case that is decided, or only a motion in it? |
| `backend/ingest_v2/outcome_rules/decided_by_the_order.py` | Federal Court: the case, a motion, a stay, costs or a question? The points of the order tell what was decided |
| `backend/ingest_v2/outcome_rules/dissents.py` | Appeal decisions with a dissent: find the dissenting reasons and leave them out |
| `backend/ingest_v2/outcome_rules/each_side_wins.py` | Federal Court: the order gives something to the side that lost, so the result is in part (or the other way round) |
| `backend/ingest_v2/outcome_rules/french.py` | What the official French versions say, kept in a small file: the database holds the English text only |
| `backend/ingest_v2/outcome_rules/french_readings.jsonl.gz` | What the French versions of the library say about each outcome, one line per decision |
| `backend/ingest_v2/outcome_rules/hand_read.csv` | The answers for the few decisions that the rules misread, with the court's words |
| `backend/ingest_v2/outcome_rules/hand_read.py` | The few decisions that the rules misread. Each was read one by one; a person should still check the answer |
| `backend/ingest_v2/outcome_rules/in_passing.py` | A ruling that no plain sentence states: "an order dismissing the motion will issue", "the certificate is reasonable"  |
| `backend/ingest_v2/outcome_rules/model.py` | The data the outcome reader passes from step to step |
| `backend/ingest_v2/outcome_rules/one_text.py` | Read one text (English or French): find the places that state the ruling and pick the one to rely on |
| `backend/ingest_v2/outcome_rules/order_points.py` | Federal Court: the points of the order, and the judge's own words "allowed in part" |
| `backend/ingest_v2/outcome_rules/outcome.py` | The outcome of one decision: what was decided, the result, how sure it is, and the court's own words |
| `backend/ingest_v2/outcome_rules/passage.py` | One answer from the rulings of one passage (an order, the conclusion of the reasons, the opening summary) |
| `backend/ingest_v2/outcome_rules/plain.py` | Is there, in the order or the last words of the reasons, a plain sentence that rules on the whole matter? |
| `backend/ingest_v2/outcome_rules/point_by_point.py` | Federal Court: a last look at the order, point by point. Does it end the case, give judgment, or rule both ways? |
| `backend/ingest_v2/outcome_rules/reasons.py` | Rulings the judge states in the reasons: the conclusion at the end and the summary at the start |
| `backend/ingest_v2/outcome_rules/rulings.py` | Finds every ruling in a passage: the verb, what the court rules on, and the result |
| `backend/ingest_v2/outcome_rules/settled_by_the_order.py` | Federal Court: an answer that is not sure, settled by an order that says it in plain words |
| `backend/ingest_v2/outcome_rules/side_matters.py` | Federal Court: "this application" is only a request on the way: a stay, a new party, more time, costs, contempt |
| `backend/ingest_v2/outcome_rules/some_defendants.py` | Federal Court: the claim is dismissed against one defendant, and the action goes on against the others |
| `backend/ingest_v2/outcome_rules/special.py` | Orders that state a result without the words "granted" or "dismissed": a stay, a payment, a declaration  |
| `backend/ingest_v2/outcome_rules/supreme_court.py` | Supreme Court: the one-line result printed after the reasons, the headnote's "Held", and the same two in French |
| `backend/ingest_v2/outcome_rules/unstated.py` | No ruling word: read the result from what the court orders, or from what it finds about the decision under review |
| `backend/ingest_v2/outcome_rules/vocabulary.py` | The words of a ruling: what the court rules on (matters) and how it rules (verbs), in English and French |
| `backend/ingest_v2/outcome_rules/weigh.py` | Weigh every place that states the ruling, in both languages, and say how sure the answer is |
| `backend/ingest_v2/outcome_rules/without_trial.py` | Federal Court: judgment without a trial. When the plaintiff gets it the action succeeds, when the defendant gets it the action is over |
| `backend/ingest_v2/outcome_rules/zones.py` | Where a decision ends and where its order blocks stand (JUDGMENT, ORDER, THIS COURT ORDERS ...) |
| `backend/ingest_v2/outcome_schema.sql` | TODO: describe this file |
| `backend/ingest_v2/outcome_sides.py` | Draft, offline: which side the government is on and whether it won, from the stored ruling (not wired to any script or table yet) |
| `backend/ingest_v2/outcome_sides_schema.sql` | Draft, not applied: new empty tables for which side the government is on and whether it won |
| `backend/ingest_v2/outcome_store.py` | Store how each decision ended (outcome reader 3.1.0) in ingest_v2, one row per decision, and undo a run |
| `backend/ingest_v2/paragraph_search_schema.sql` | Draft, not applied: keyword index over v3 paragraphs (search stays on the old index for now) |
| `backend/ingest_v2/research/__init__.py` | Research-only code from the pipeline v3 law-link rounds (offline reports, trials, ports of earlier runs) |
| `backend/ingest_v2/research/law_alias.py` | Short-name table learned from the library itself (offline, pure) |
| `backend/ingest_v2/research/law_guess.py` | Law guess from the whole decision (offline, pure, no database, no network, no model) |
| `backend/ingest_v2/research/law_wording.py` | Quoted wording match: give a number inside quoted law text the law whose stored words the quote repeats |
| `backend/ingest_v2/research/link_gap_guards.py` | Link-gap guards and tiers (T1/T2): the second stage of the 2026-12-04 overnight run, ported from research scripts |
| `backend/ingest_v2/research/link_gap_merge.py` | Merge stage of the link-gap run (port of M/merge.py): join the picks of workers A, B and C to the planned rows that are |
| `backend/ingest_v2/research/link_gap_worker_a.py` | Link-gap worker A (bare section numbers with no law named), ported from the 2026-12-04 overnight run (A/lib.py and |
| `backend/ingest_v2/research/link_gap_worker_b.py` | Worker B of the link-gap run (port of B/rb.py and B/rules_b.py): rows that carry a printed title, short form or label but no stored law |
| `backend/ingest_v2/research/link_gap_worker_c.py` | Link-gap worker C (short forms and bare numbers from decision-wide evidence), ported from the 2026-12-04 |
| `backend/ingest_v2/research/statute_checks.py` | Read-only checks on a planned statute-reference run (SELECT only: no write, no temporary object, no key reading) |
| `backend/ingest_v2/research/treaty.py` | Treaties as stored laws (offline): the Refugee Convention (UNTS 189) and its 1967 Protocol (UNTS 606) |
| `backend/ingest_v2/runlib.py` | Small pure helpers shared by the ingest_v2 stores (chunking, metadata, all-fields metadata, outcome) |
| `backend/ingest_v2/schema.sql` | Creates the ingest_v2 section (runs, versions, parts, headings, paragraphs, fixes). Not a migration: applied by hand once, with Daniel's yes |
| `backend/ingest_v2/statute_carry.py` | Carry the stored link picks of statute runs 2 and 3 into a new statute run (pure, offline: no database, no network) |
| `backend/ingest_v2/statute_check.py` | Offline checker for statute references: which federal Act, and does the cited section exist? |
| `backend/ingest_v2/statute_known_answers.json` | TODO: describe this file |
| `backend/ingest_v2/statute_loader.py` | Plan, check, write and undo a run of ingest_v2.statute_refs (insert-only; the only deletes are the undo of a run's own rows) |
| `backend/ingest_v2/statute_rows.py` | Turn statute-reference export rows into the rows of ingest_v2.statute_refs (pure, offline: no database, no network) |
| `backend/ingest_v2/statute_schema.sql` | TODO: describe this file |
| `backend/ingest_v2/statute_store.py` | Where statute references and their link results will be stored in ingest_v2 (names only, for now) |
| `backend/ingest_v2/store.py` | Write chunker v2 output into the ingest_v2 database section, and undo a run (plan: chunking-v2, section 2.6) |
| `backend/ingest_v2/tag_nesting.py` | Which tagged words stand under their topic in a decision, and which do not |
| `backend/ingest_v2/tag_schema.sql` | TODO: describe this file |
| `backend/ingest_v2/tag_store.py` | Read, plan, write and undo a run of keyword tags in ingest_v2 (insert-only; the only deletes are the undo of a run's own rows) |
| `backend/ingest_v2/tag_vocab.py` | Keyword tag vocabulary for pipeline v3: read the outline files, add spelling variants, check, and build the lookup |
| `backend/ingest_v2/tag_vocab/flat_terms.tsv` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/01_issue.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/02_review.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/03_enforcement.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/04_proceeding.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/05_doctrine.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/06_standard.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/07_evidence.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/08_fact.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/09_org.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/10_actor.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/11_law.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/12_term.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/13_places.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/90_added_terms.txt` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/broad.list` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/broad_spellings.list` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/grouping/stop.list` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/nesting.tsv` | Words whose topic depends on the decision: their topic, what the decision has to hold as well, and their topic otherwise |
| `backend/ingest_v2/tag_vocab/old_topics.tsv` | TODO: describe this file |
| `backend/ingest_v2/tag_vocab/tag_groups.tsv` | TODO: describe this file |
| `backend/ingest_v2/tags.py` | Keyword tags for pipeline v3: find every vocabulary spelling in a decision and say exactly where it is |
| `backend/ingest_v2/title_check.py` | Compare a case name the citation reader extracted with the library's own title for the same decision |
| `backend/ingestion.py` | Canonical create/merge policy and source provenance |
| `backend/instrument_resolver.py` | Map the act name in a stored statute reference to a registered instrument key, deterministically |
| `backend/intelligence.py` | Derives case outcomes, roles, issues, and related metadata |
| `backend/issue_match.py` | Live Analysis issue matches: find decided issues close to one argument from a user's draft |
| `backend/job_runner.py` | Standalone opt-in interval scheduler, DB-free per-job locks, subprocess timeouts and signal cleanup |
| `backend/judge_aliases.py` | Read-side helpers for the reversible judge alias layer |
| `backend/judge_fc_activity.py` | Attach Federal Court docket activity (leave, JR, motions, stays) to a canonical judge profile |
| `backend/judge_feature.py` | ILIT_JUDGE_PROFILES switch: hides the judge profile feature (default hidden) |
| `backend/judge_issue_record.py` | Aggregates judge-linked issue outcomes with explicit denominators |
| `backend/judge_normalization.py` | Deterministic judge-name normalization (no database, no AI) |
| `backend/landmark_cases.py` | Often-cited federal decisions the library does not hold, and who cites them |
| `backend/learned_positions.py` | Whose-position tags from the cue rules plus a small learned model (numpy only, no model call) |
| `backend/learned_positions_weights.npz` | TODO: describe this file |
| `backend/legal_tagger.py` | Deterministic evidence-bearing legal tags |
| `backend/legal_tagger_v2.py` | High-precision whitelist tagging comparison layer |
| `backend/legal_tagger_v3.py` | V3 deterministic legal-tag matching layer |
| `backend/live_analysis.py` | In-memory uploaded-document analysis and citation resolution |
| `backend/live_decision.py` | Header details for an uploaded document that is itself a court decision |
| `backend/live_reader.py` | Reader-shaped payload for an uploaded or pasted document (Live Analysis markup view); in memory, no model |
| `backend/load_shedding.py` | Opt-in per-process concurrency buckets and debug-only load status |
| `backend/main.py` | FastAPI app, startup, health, access middleware, and router inclusion |
| `backend/markup_export.py` | Word export of a case with Markup margin notes as real Word comments (pure; standard-library OOXML) |
| `backend/member_login.py` | Site login: a username plus one shared password, for the research alpha |
| `backend/memo_authority_suggestions.py` | Bounded distinct-citation and stored-outcome suggestions for ephemeral memos |
| `backend/memo_citation_check.py` | Checks uploaded legal memos for citation completeness |
| `backend/memo_gap_check.py` | Bounded per-tag missing and possible-contrary authority suggestions for ephemeral memos |
| `backend/memo_suggestion_models.py` | Additive descriptive memo-authority response contracts |
| `backend/metadata.py` | Facade for deterministic source-metadata extraction |
| `backend/metadata_outcomes.py` | Derives outcome and government-role metadata |
| `backend/metadata_subjects.py` | Derives subject metadata |
| `backend/models.py` | Pydantic request and response contracts |
| `backend/opinion_parts.py` | Majority, concurring and dissenting parts of a decision, found by code from the text's own markers |
| `backend/outcome_checker.py` | Advisory second reader for rule-unclear outcomes (batch, open case law only) |
| `backend/overruling_risk.py` | Editable source-backed seeds and cautious direct/indirect indicator response shaping |
| `backend/overruling_risk_routes.py` | Read-only route for direct seed matches and stored resolved citation indicators |
| `backend/pages/__init__.py` | HTML page-builder package |
| `backend/pages/about_content.html` | Content template for the About and architecture surface |
| `backend/pages/about_how.html` | TODO: describe this file |
| `backend/pages/business_case.html` | TODO: describe this file |
| `backend/pages/case_compare.py` | Searchable side-by-side decision comparison page for `/case-compare` and `/compare` |
| `backend/pages/case_quick_summary.py` | Additive formatted-reader Quick summary renderer and verified paragraph links |
| `backend/pages/case_summary_card.py` | Conditional formatted-reader card for exact selected passages and source-paragraph links |
| `backend/pages/cases_by_side.py` | Pages for cases by side: the search (``/cases-by-side``), one issue (``/cases-by-side/issue/<name>``) and one case (``/cases-by-side/case/<id>``) |
| `backend/pages/changelog_tab.py` | About page views: overview text plus the changelog tab rendered from `data/changelog/changelog.json` |
| `backend/pages/citation_map.py` | Citation Map page builder |
| `backend/pages/citation_pass.py` | Citation Pass QA page builder |
| `backend/pages/cited_case.py` | Pages for often-cited decisions the library does not hold: one case (``/cited-case/<slug>``) and the list of all of them |
| `backend/pages/coming_soon_argument.py` | Coming soon: the long page on the argument-breakdown work (whose position) |
| `backend/pages/coming_soon_content.py` | Words for the Coming soon pages |
| `backend/pages/coming_soon_demo.html` | Seven clickable Coming soon demos (reference library, smarter tags, coverage, Supreme Court data expansion, profiles and teams, argument breakdown, live document reader) that run on fixed, invented data in the browser with no network calls. |
| `backend/pages/coming_soon_demo_about.html` | TODO: describe this file |
| `backend/pages/coming_soon_examples.json` | TODO: describe this file |
| `backend/pages/coming_soon_home.html` | TODO: describe this file |
| `backend/pages/coming_soon_home_demo.html` | TODO: describe this file |
| `backend/pages/coming_soon_page.py` | Coming soon: the roadmap, one overview page plus one page per section |
| `backend/pages/coming_soon_preview.html` | Guided, Next-only tour of the Coming soon ideas (library, tags, teams, future local AI) using real screenshots and clearly labelled mock-ups. |
| `backend/pages/coming_soon_preview_page.py` | Coming soon: the public preview of what iLit is adding, written to be shown in a demo |
| `backend/pages/concept_mockups.html` | TODO: describe this file |
| `backend/pages/concepts_shell.html` | TODO: describe this file |
| `backend/pages/data_explorer.py` | Primary Data Explorer interface builder |
| `backend/pages/deidentify.py` | De-identification page builder |
| `backend/pages/discussion_units_sandbox.py` | Experimental discussion-unit page builder |
| `backend/pages/explorer_snapshots.css` | Styles for Explorer snapshot views |
| `backend/pages/explorer_snapshots.js` | Browser behavior for Explorer snapshot views |
| `backend/pages/fc_analytics.py` | Federal Court activity analytics page |
| `backend/pages/feature_inventory.json` | TODO: describe this file |
| `backend/pages/feature_inventory.py` | The single inventory of future features and tabs |
| `backend/pages/future_features.html` | TODO: describe this file |
| `backend/pages/home_about.html` | TODO: describe this file |
| `backend/pages/home_about_demo.html` | TODO: describe this file |
| `backend/pages/ilit_style.css` | TODO: describe this file |
| `backend/pages/ilit_style.py` | The iLit visual style as one stylesheet, shared by every page that carries it |
| `backend/pages/issue_brief.py` | Printable source-linked issue brief page |
| `backend/pages/judge_outcomes.py` | Judge outcomes page builder |
| `backend/pages/lab_page.py` | The Lab home: one page that lists every experimental tool as a card, under five headings |
| `backend/pages/live_analysis.py` | Live Analysis page: the research page with a view that opens your own document in the reader's markup mode |
| `backend/pages/live_analysis_matches.py` | Live Analysis: "Find decided issues" block (default off; see backend/issue_match.py) |
| `backend/pages/markup_mode.css` | Styles for the Markup mode case-reader view |
| `backend/pages/markup_mode.js` | Browser behavior for Markup mode: margin notes built from the loaded reader payload |
| `backend/pages/memo_authority_suggestions.py` | Escaped descriptive renderer for additive memo suggestions |
| `backend/pages/memo_citation_check.py` | Memo citation-check page builder |
| `backend/pages/memo_gap_check.py` | Escaped renderer for rule-based memo gap suggestions |
| `backend/pages/mobile_layout.css` | Phone-width layout rules for the search page and case reader, injected last |
| `backend/pages/overruling_risk_reader.js` | Additive, escaped overruling-risk banner for the active case reader |
| `backend/pages/pitch_nav.py` | Pitch navigation: four top-level tabs on the main explorer page |
| `backend/pages/points_of_law.py` | Pages for points of law: the search (``/points-of-law``) and one point (``/points-of-law/<decision>/<paragraph>``) |
| `backend/pages/precedent_finder.py` | Ephemeral proposition-to-authority research page builder |
| `backend/pages/preview_img/authorities.webp` | Real Authorities-panel screenshot used by the Coming soon preview. |
| `backend/pages/preview_img/live.webp` | Real Live Analysis screenshot used by the Coming soon preview. |
| `backend/pages/preview_img/reader.webp` | Real case-reader screenshot used by the Coming soon preview. |
| `backend/pages/preview_img/workbench.webp` | Real Workbench screenshot used by the Coming soon preview. |
| `backend/pages/prototype.py` | Prototype explorer page builder |
| `backend/pages/quick_search.py` | Lightweight search page builder |
| `backend/pages/reader_frame.css` | TODO: describe this file |
| `backend/pages/reader_frame.js` | TODO: describe this file |
| `backend/pages/reader_library.css` | Styles for the reader's JRU library box and paragraph notes. |
| `backend/pages/reader_library.js` | Reader: Save to the JRU library with a reason, and notes on single paragraphs (does nothing while the library is closed). |
| `backend/pages/reader_positions.css` | TODO: describe this file |
| `backend/pages/reader_positions.js` | TODO: describe this file |
| `backend/pages/reader_sources.py` | The reader's "Where each piece comes from" strip |
| `backend/pages/reader_v6.css` | TODO: describe this file |
| `backend/pages/reader_v6.js` | TODO: describe this file |
| `backend/pages/research.py` | Experimental research page builder |
| `backend/pages/roadmap_page.py` | The Roadmap: one long, expandable page that replaces the separate Coming soon pages |
| `backend/pages/saved_searches.py` | Saved-search and alert page builder |
| `backend/pages/search_v6.css` | TODO: describe this file |
| `backend/pages/search_v6.js` | TODO: describe this file |
| `backend/pages/site_tour.css` | Style sheet for the site tour card and spotlight |
| `backend/pages/site_tour.js` | Site tour script: runs the step-by-step walkthrough of the real site |
| `backend/pages/site_tour_sample_moa.docx` | Fictional Memorandum of Argument the site tour drops on Live analysis (served at /site-tour/sample-memo.docx) |
| `backend/pages/site_tour_steps.json` | The site tour's steps as plain data (edit this to change the tour) |
| `backend/pages/statute_library.py` | Browser page for the section-level statute library |
| `backend/pages/statute_viewer.py` | Statute Library page builder for statute versions and sections |
| `backend/pages/tag_analytics.py` | Legal-tag analytics page builder |
| `backend/pages/tag_finder.py` | Tag-based case similarity page builder |
| `backend/pages/testing.py` | API and search testing page builder |
| `backend/pages/theme_explorer.py` | Theme discovery page builder |
| `backend/pages/tour_window.html` | TODO: describe this file |
| `backend/pages/tour_window_loader.js` | TODO: describe this file |
| `backend/pages/unit_search_ui.css` | TODO: describe this file |
| `backend/pages/unit_search_ui.js` | TODO: describe this file |
| `backend/pages/welcome.py` | Admin / experimental switch (hides development tabs unless turned on) |
| `backend/pages/workbench.py` | Workbench page: demo sign-in, then three views (Analyst home, Live analysis, De-identifier) |
| `backend/pages/workbench_brief.py` | Printable Workbench briefs: one page of plain HTML with print styles (no scripts that send data anywhere) |
| `backend/pages/workbench_library.py` | Workbench library page: the analyst's saved decisions, why each was saved, notes and paragraph notes |
| `backend/paragraph_cited_by.py` | Paragraph cited-by logic: signal phrases and per-paragraph aggregation (pure, no database) |
| `backend/paragraph_cited_by_db.py` | Paragraph cited-by storage and reader loaders (batch job writes, reader reads) |
| `backend/paragraph_cited_by_runner.py` | Paragraph cited-by batch loop (small rested batches, resumable) behind `scripts/build_paragraph_cited_by.py` |
| `backend/paragraph_markers.py` | Shared recognition of paragraph markers that the line-start pattern ``[n] text`` misses |
| `backend/paragraph_search.py` | Plain-language search over the paragraph keyword index (table paragraph_search); no model or AI call |
| `backend/paragraph_similarity.py` | Bounded paragraph matching using stored evidence |
| `backend/pin_login.py` | On-site sign-in for the full view: ``/signin`` (a PIN for the owner) and ``/signin/token`` (a long token for Claude) |
| `backend/pinpoint_fields.py` | Pinpoint fields for a citation row: the cited paragraphs, their label and the stored text of the leading ones |
| `backend/point_statements.py` | What a judge says a cited paragraph stands for, in the judge's own words, and which wording says it best. No model, no database |
| `backend/points_of_law.py` | Points of law: the paragraphs Federal Court immigration rulings rely on, what the judges who cite them say they stand for, and |
| `backend/points_routes.py` | Addresses of the points of law pages (see ``points_of_law.py``). Without the points file they answer 404 |
| `backend/position_holder.py` | Deterministic "whose position is this paragraph reporting" rules (applicant, respondent, earlier decision maker, court, authority, witness); no model |
| `backend/position_tags.py` | Whose-position tags for the reader (preview) |
| `backend/precedent_finder.py` | Bounded V3 tag matching and resolved-authority ranking without storing propositions |
| `backend/prompt_registry.py` | Loads versioned prompt text and header-declared versions |
| `backend/prompts/citation_aware_assessment.txt` | Citation-aware issue-assessment prompt, versioned independently |
| `backend/prompts/citation_issue_focused_assessment.txt` | Issue-focused paragraph-assessment prompt |
| `backend/prompts/citation_lightweight_issue_extraction.txt` | Lightweight issue-extraction prompt |
| `backend/prompts/citation_unit_context_assessment.txt` | Discussion-unit assessment prompt with optional context placeholders |
| `backend/prompts/contextual_authority_teacher.txt` | Contextual-authority treatment teacher prompt |
| `backend/prompts/discussion_paragraph_assessment.txt` | Paragraph-level discussion assessment prompt |
| `backend/prompts/discussion_units.txt` | Discussion-unit grouping prompt |
| `backend/prompts/model_paragraph_segmentation.txt` | Model paragraph segmentation prompt |
| `backend/prompts/research_system.txt` | Experimental `/research` system prompt |
| `backend/query_embedding_providers.py` | Applies enhanced-mode policy to query and case-ingestion provider selection, errors, and vector dimensions |
| `backend/query_syntax.py` | Parses Case Search query operators and builds the interpretation echo |
| `backend/ranked_search.py` | Plain-language case search over index files kept in memory maps: no model, no AI, no database work while ranking |
| `backend/reader_keyword_tags.py` | The reader's fixed keyword tags (forum, statute, issue, analysis) for a piece of text |
| `backend/reader_layers.py` | Stored layers for one decision in the reader: decided issues and one-line paragraph notes |
| `backend/reader_service.py` | Case-reader, citation-pass, and metadata formatting services |
| `backend/reader_v3.py` | The case reader on the v3 tables (ILIT_READ_V3). DRAFT, read only. Called from reader_service when the flag is on |
| `backend/request_context.py` | Request ID generation, validation, and optional slow-request logging for observability |
| `backend/request_guard.py` | First check on every request, before any sign-in or view decision is made |
| `backend/resource_limits.py` | Upload and parsed-document size limits and validation |
| `backend/routes.py` | API contracts, request orchestration, and page integration |
| `backend/search_everyday.tsv` | TODO: describe this file |
| `backend/search_matching.py` | Whole-token identity matching shared by search queries |
| `backend/search_service.py` | Case and passage search/retrieval |
| `backend/search_thesaurus.py` | Curated immigration-law synonym list used to widen plain-language searches |
| `backend/search_words.tsv` | Everyday words and the words judges use for them, each with how close it is (plain data, read by `ranked_search.py`) |
| `backend/security_headers.py` | Opt-in pure-ASGI response security headers |
| `backend/shared_library.py` | The shared JRU library: decisions saved for everyone on the team, with each note showing who wrote it |
| `backend/side_routes.py` | Addresses of the cases by side pages (see ``cases_by_side.py``). Without the file behind them they answer 404 |
| `backend/similar_cases.py` | Read-only "similar cases" for the reader: same subject and shares authorities, from stored fingerprints |
| `backend/site_tour.py` | The "Take a tour" walkthrough: a small self-contained script, style sheet and step list |
| `backend/site_view.py` | Demo view and full view of one site |
| `backend/statute_consideration.py` | Aggregates descriptive decision statistics for statutory sections |
| `backend/statute_sections.py` | Section-level statute library: table of contents with case counts and a per-section view |
| `backend/statute_versioning.py` | Selects statute versions by decision date and links references to versions |
| `backend/statutes.py` | Statute identity and citation parsing |
| `backend/text_generation_providers.py` | Experimental `/research` generation providers: OpenAI, native Ollama, and OpenAI-SDK compatible endpoints with explicit context/token/JSON capabilities |
| `backend/theme_discovery.py` | Groups discussion-unit subthemes for theme discovery |
| `backend/tour_cache.py` | A short-lived server cache for the site tour's fixed demo requests |
| `backend/tour_window.py` | The "Take a tour" window: a recorded walk through the real site |
| `backend/unit_keyword_search.py` | Find the discussion unit, not just the case (no model, no AI call) |
| `backend/usage_log.py` | Usage log: what a signed-in person did on the site, kept on the site's own computer to find and fix problems |
| `backend/v3_read.py` | Read layer for the pipeline v3 tables (schema ingest_v2). DRAFT, off by default (ILIT_READ_V3) |
| `backend/workbench.py` | Workbench: a demo analyst's own space (case list with activity flags, pinned decisions, notes) |

The test suite validates this inventory and the README route list against the
generated API reference. The generated references are rebuilt from code and
must not be edited by hand.

Query and case-ingestion embeddings share the provider interface but retain
separate configuration and vector contracts. `backend/ai_mode.py` gates use
before provider construction: `off` makes no embedding call, `local` permits
only local inference, and `hosted` permits the selected provider. The default
provider is disabled; OpenAI clients and SentenceTransformer models are created
lazily, and local models are cached across provider instances by model and
device. Search query dimensions are checked against the indexed-vector contract;
case embeddings must also match the existing stored-vector dimension.

The vector-table helper is design scaffolding only: the embedding registry does
not yet exist, no runtime path calls the helper, and no table is created. Its
exact `chunk_embeddings_<slug>` naming rule, per-row model identity columns,
proposed schema, future registry-based search and bulk-load flow, and out-of-chain
migration template are under
[`docs/proposed-migrations/`](proposed-migrations/embedding-per-model-tables.md).
