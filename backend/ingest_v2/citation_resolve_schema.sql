-- ingest_v2 citation resolution: for every case citation stored in ingest_v2.case_citations, the library decision it
-- points to (FC, FCA, SCC), or the stated reason it cannot be resolved. Resolver: backend/ingest_v2/citation_resolve.py, which
-- runs the live resolution code (backend/citation_refine/resolution.py) and applies the ready-but-never-applied fixes on top.
-- APPLIED on the P5 after Daniel's typed yes in the PC thread; kept here as the record of what was created. (Wording only; the SQL below is unchanged.)
--
-- NOT a migration: Alembic does not run this and the site never reads it. Applied once, by hand, on the P5, only after
-- Daniel's typed yes in the PC thread and the Reviewer's clearance of the exact command and file hash. It creates TWO NEW
-- EMPTY tables and their indexes in ingest_v2, and nothing else: no ALTER (case_citations is not touched), no DROP,
-- no INSERT, no foreign key into public.*.
--
-- One row per stored citation (part_seq is 0; the column leaves room for splitting merged rows later). Nothing is overwritten; a better resolver is a new resolve run beside the old one.
--
-- Apply with:  python scripts/ingest_v2_citation_resolve.py --step create --site-dir C:\ilit\app --apply --expect-sha256 HASH

CREATE TABLE ingest_v2.citation_resolve_runs (
    resolve_run_id    bigserial PRIMARY KEY,
    started_at        timestamptz NOT NULL DEFAULT now(),
    finished_at       timestamptz,
    state             text NOT NULL DEFAULT 'running' CHECK (state IN ('running', 'finished', 'failed', 'undone')),
    code_commit       text NOT NULL,
    resolver_version  text NOT NULL,            -- citation_resolve.RESOLVER_VERSION
    resolver_sha256   text NOT NULL,            -- SHA-256 of backend/ingest_v2/citation_resolve.py as run
    citation_run_id   bigint NOT NULL REFERENCES ingest_v2.citation_runs (run_id),   -- the extraction run resolved
    source            text NOT NULL,            -- the plan file (name, SHA-256, fingerprint)
    scope             text NOT NULL,
    note              text,
    library_decisions integer NOT NULL,         -- FC, FCA and SCC decisions in the library the keys were looked up in
    citations_planned integer NOT NULL,         -- stored citation rows read
    parts_planned     integer NOT NULL,         -- resolution rows to write
    counts            jsonb,                    -- by rung, by reason, by reader kind
    rows_written      jsonb                     -- {"case_citation_resolutions": n}
);

CREATE TABLE ingest_v2.case_citation_resolutions (
    resolution_id     bigserial PRIMARY KEY,
    resolve_run_id    bigint NOT NULL REFERENCES ingest_v2.citation_resolve_runs (resolve_run_id),
    cite_id           bigint NOT NULL REFERENCES ingest_v2.case_citations (cite_id),
    part_seq          integer NOT NULL,         -- 0 (reserved for splitting rows that hold several citations)
    source_case_id    bigint NOT NULL,          -- public.cases.id of the citing decision
    resolution        text NOT NULL CHECK (resolution IN ('resolved', 'unresolved')),
    target_case_id    bigint,                   -- public.cases.id of the library decision cited (no foreign key on purpose)
    rung              text CHECK (rung IN ('neutral', 'reporter', 'short_anchor', 'name_group', 'name_year', 'docket')),
    reason            text,                     -- why not resolved (see citation_resolve.REASONS)
    matched_key       text,                     -- the library key used, e.g. "2019 SCC 65" or "[2002] 1 SCR 3"
    name_check        text,                     -- name printed vs library title: match, shorter, cut, differs
    candidate_case_id bigint,                   -- unresolved but one decision was proposed (spliced anchor, competing names)
    anchor_cite_id    bigint REFERENCES ingest_v2.case_citations (cite_id),   -- name_group: the full citation joined
    merged_row        boolean NOT NULL DEFAULT false,   -- the stored row held two or more citations
    competing         integer NOT NULL DEFAULT 0,       -- reserved (always 0 in this version)
    created_at        timestamptz NOT NULL DEFAULT now(),
    CHECK ((resolution = 'resolved') = (target_case_id IS NOT NULL)),
    CHECK ((resolution = 'resolved') = (rung IS NOT NULL)),
    CHECK ((resolution = 'unresolved') = (reason IS NOT NULL))
);
CREATE UNIQUE INDEX case_citation_resolutions_part_uniq ON ingest_v2.case_citation_resolutions (resolve_run_id, cite_id, part_seq);
CREATE INDEX case_citation_resolutions_target_idx ON ingest_v2.case_citation_resolutions (resolve_run_id, target_case_id) WHERE target_case_id IS NOT NULL;
CREATE INDEX case_citation_resolutions_source_idx ON ingest_v2.case_citation_resolutions (resolve_run_id, source_case_id);
CREATE INDEX case_citation_resolutions_reason_idx ON ingest_v2.case_citation_resolutions (resolve_run_id, reason) WHERE reason IS NOT NULL;
