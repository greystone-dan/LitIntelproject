-- RPD and RAD copy of citation_schema.sql (Daniel, 2026-12-06: "Yes add rpd and rad"; the baseline tables are left untouched, no ALTER).
-- Same four columns and rules, table names start irb_, court check is RPD/RAD. Four NEW EMPTY tables and indexes, nothing else.
-- Apply: python scripts/ingest_v2_citations_create_tables.py --irb --site-dir ... [--apply --expect-sha256 HASH] after Daniel's typed yes.
-- ingest_v2 case citations: every case citation the pipeline v3 citation reader (backend/ingest_v2/citations.py) finds in
-- a decision, stored as it is, for FC, FCA and SCC (Daniel, 2026-12-05: "that's our baseline, we will work from there").
-- DRAFT: nothing is created until Daniel types yes in the PC thread.
--
-- NOT a migration: Alembic does not run this and the site never reads it. It is applied once, by hand, on the P5, only
-- after Daniel's typed yes in the PC thread and the Reviewer's clearance of the exact command and file hash. It creates
-- four NEW EMPTY tables and their indexes in the existing ingest_v2 schema, and nothing else: no ALTER, no DROP, no
-- INSERT, no foreign key into public.*. Same pattern as statute_schema.sql and metadata_all_schema.sql.
--
-- What goes in: one row per citation the reader found that is NOT a statute or other law reference (those are already in
-- ingest_v2.statute_refs): full case citations, short forms, bare case names, neutral citations. Sure and flagged rows
-- both go in, so the weak ones stay visible. One row per decision read (citation_decisions) so a decision with no
-- citations, and a decision the reader failed on, are visible. The citation-shaped text the reader could not cover
-- (its "gaps") goes in too.
--
-- Nothing is ever overwritten. A later pass (a better reader) is a NEW run with its own run_id; its rows sit beside the
-- old run's rows. A reader of the tables takes, for each decision, the rows of the newest finished run that has rows
-- for that decision. Undo of a run is deleting that run's rows (scripts/ingest_v2_citations_undo.py, with a count check).
--
-- Apply with:  python scripts/ingest_v2_citations_create_tables.py --site-dir C:\ilit\app --apply --expect-sha256 HASH
--   or:        psql ... -v ON_ERROR_STOP=1 -1 -f backend/ingest_v2/citation_schema.sql   (-1 = all or nothing)

-- One row per load.
CREATE TABLE ingest_v2.irb_citation_runs (
    run_id            bigserial PRIMARY KEY,
    started_at        timestamptz NOT NULL DEFAULT now(),
    finished_at       timestamptz,
    state             text NOT NULL DEFAULT 'running' CHECK (state IN ('running', 'finished', 'failed', 'undone')),
    code_commit       text NOT NULL,            -- git commit the code was run from
    reader_version    text NOT NULL,            -- citations.CITATIONS_VERSION
    reader_sha256     text NOT NULL,            -- SHA-256 of backend/ingest_v2/citations.py as run
    chunker_version   text NOT NULL,            -- CHUNKER_VERSION (the reader uses the chunker's paragraphs)
    case_run_id       bigint REFERENCES ingest_v2.runs (run_id),  -- the decision run whose paragraphs paragraph_index points into
    source            text NOT NULL,            -- the plan file written by the dry run (name and SHA-256)
    scope             text NOT NULL,            -- which decisions: courts and how chosen (RPD, RAD only)
    note              text,
    decisions_planned integer NOT NULL,
    citations_planned integer NOT NULL,
    counts            jsonb,                    -- {"by_kind": {...}, "by_status": {...}, "statute_family_left_out": n, "failed_decisions": n}
    rows_written      jsonb                     -- {"citation_decisions": n, "case_citations": n, "citation_gaps": n}
);

-- One row per decision read in a run (every decision, with or without citations).
CREATE TABLE ingest_v2.irb_citation_decisions (
    run_id            bigint NOT NULL REFERENCES ingest_v2.irb_citation_runs (run_id),
    source_case_id    bigint NOT NULL,          -- public.cases.id (no foreign key on purpose, as in case_versions)
    case_version_id   bigint NOT NULL REFERENCES ingest_v2.case_versions (version_id),
    court             text NOT NULL CHECK (court IN ('RPD', 'RAD')),
    citation          text,                     -- public.cases.citation at the time of the run
    source_sha256     text NOT NULL,            -- fingerprint of the full_text that was read
    source_length     integer NOT NULL,
    reader_version    text NOT NULL,
    read_status       text NOT NULL CHECK (read_status IN ('read', 'failed')),
    error             text,                     -- only when failed
    decision_flags    jsonb NOT NULL DEFAULT '[]'::jsonb,   -- e.g. uncovered_citation_shapes, no_paragraphs
    citations_found   integer NOT NULL DEFAULT 0,           -- rows in case_citations for this decision
    statute_family_left_out integer NOT NULL DEFAULT 0,     -- law rows (in ingest_v2.statute_refs, not here)
    gaps_found        integer NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, source_case_id),
    CHECK ((read_status = 'failed') = (error IS NOT NULL))
);
CREATE INDEX irb_citation_decisions_case_idx ON ingest_v2.irb_citation_decisions (source_case_id, run_id);

-- One row per citation per run, as the reader gave it.
CREATE TABLE ingest_v2.irb_case_citations (
    cite_id           bigserial PRIMARY KEY,
    run_id            bigint NOT NULL REFERENCES ingest_v2.irb_citation_runs (run_id),
    source_case_id    bigint NOT NULL,
    case_version_id   bigint NOT NULL REFERENCES ingest_v2.case_versions (version_id),
    row_seq           integer NOT NULL,         -- position among the decision's rows in the reader's order (start, end)
    paragraph_index   integer,                  -- the stored paragraph holding it (NULL when it sits outside the paragraphs)
    paragraph_number  integer,                  -- the paragraph number as the reader gave it
    offset_start      integer NOT NULL,         -- offsets into the decision's flat text
    offset_end        integer NOT NULL,
    kind              text NOT NULL,            -- the reader's kind: case | case_short | case_name | neutral | ...
    citation_text     text NOT NULL,            -- exactly as printed
    normalized        text,                     -- the reader's normal form
    normalized_base   text,                     -- the normal form without the pinpoint
    identifiers       text[] NOT NULL DEFAULT '{}',   -- the reader's identifier keys (2019 FC 100, [2008] 1 SCR 190 ...)
    pinpoint          text,
    case_name         text,
    confidence        real NOT NULL,
    rule              text,                     -- the step that found it
    status            text NOT NULL CHECK (status IN ('sure', 'flagged')),
    flags             jsonb NOT NULL DEFAULT '[]'::jsonb,
    group_index       integer,
    group_size        integer,
    created_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (offset_start <= offset_end)
);
CREATE UNIQUE INDEX irb_case_citations_seq_uniq ON ingest_v2.irb_case_citations (run_id, source_case_id, row_seq);
CREATE INDEX irb_case_citations_case_idx ON ingest_v2.irb_case_citations (source_case_id, run_id);
CREATE INDEX irb_case_citations_run_idx ON ingest_v2.irb_case_citations (run_id, kind, status);

-- Citation-shaped text the reader could not cover (it names no citation row).
CREATE TABLE ingest_v2.irb_citation_gaps (
    gap_id            bigserial PRIMARY KEY,
    run_id            bigint NOT NULL REFERENCES ingest_v2.irb_citation_runs (run_id),
    source_case_id    bigint NOT NULL,
    case_version_id   bigint NOT NULL REFERENCES ingest_v2.case_versions (version_id),
    gap_seq           integer NOT NULL,
    offset_start      integer NOT NULL,
    offset_end        integer NOT NULL,
    words             text NOT NULL,
    reason            text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (offset_start <= offset_end)
);
CREATE UNIQUE INDEX irb_citation_gaps_seq_uniq ON ingest_v2.irb_citation_gaps (run_id, source_case_id, gap_seq);
CREATE INDEX irb_citation_gaps_run_idx ON ingest_v2.irb_citation_gaps (run_id, reason);
