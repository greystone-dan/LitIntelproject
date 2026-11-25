-- ingest_v2 metadata, all fields: one row per decision with every field the reader (backend/ingest_v2/metadata.py)
-- read and is sure of, for FC, FCA, SCC, RPD and RAD (Daniel, 2026-11-25).
--
-- NOT a migration: Alembic does not run this and the site never reads it. It is applied once, by hand, on the P5,
-- only after Daniel's typed yes (it creates two tables). It needs the ingest_v2 section to exist already
-- (backend/ingest_v2/schema.sql). It creates new, empty objects only. It reads nothing, changes nothing that
-- exists (the 11-25 tables metadata_runs and case_metadata stay as they are), and has no foreign keys into
-- public.* (case_id is a plain number), so it cannot block or alter the current tables.
--
-- Insert-only: a run adds one row per decision whose reading is new or changed. The row in use for a decision is
-- its row from the latest run that is not undone. Undo of a run deletes that run's rows and nothing else.
--
-- Apply with:  python scripts/ingest_v2_metadata_create_tables.py --all-fields --site-dir ... --apply --expect-sha256 HASH

-- One row per run of the all-fields metadata writer.
CREATE TABLE ingest_v2.metadata_all_runs (
    run_id             bigserial PRIMARY KEY,
    started_at         timestamptz NOT NULL DEFAULT now(),
    finished_at        timestamptz,
    state              text NOT NULL DEFAULT 'running'
                       CHECK (state IN ('running', 'finished', 'failed', 'undone')),
    code_commit        text NOT NULL,            -- git commit the code was run from
    reader_version     text NOT NULL,            -- METADATA_VERSION
    reader_sha256      text NOT NULL,            -- SHA-256 of backend/ingest_v2/metadata.py as run
    chunker_version    text NOT NULL,            -- CHUNKER_VERSION (the reader uses the chunker's parts)
    selection          text NOT NULL,            -- how the decisions were chosen
    note               text,
    decisions_planned  integer NOT NULL,
    rows_written       integer NOT NULL DEFAULT 0,
    decisions_same     integer NOT NULL DEFAULT 0   -- reading identical to the row in use: nothing written
);

-- One row per decision per run in which its reading changed (or that first wrote it).
-- A field is stored only when the reader read it and no check put it in doubt; a doubted field is left out of
-- "fields" (with the facts that only repeat it) and named in held_fields. Empty means "not read or not sure".
CREATE TABLE ingest_v2.case_metadata_all (
    metadata_id      bigserial PRIMARY KEY,
    case_id          bigint NOT NULL,             -- public.cases.id (no foreign key on purpose)
    run_id           bigint NOT NULL REFERENCES ingest_v2.metadata_all_runs (run_id),
    court            text NOT NULL CHECK (court IN ('FC', 'FCA', 'SCC', 'RPD', 'RAD')),
    citation         text,                        -- public.cases.citation at the time of the run (not read from the text)
    source_sha256    text NOT NULL,               -- fingerprint of the full_text that was read
    source_length    integer NOT NULL,
    output_sha256    text NOT NULL,               -- fingerprint of everything below
    reader_version   text NOT NULL,
    status           text NOT NULL CHECK (status IN ('passed', 'flagged', 'failed')),
    flags            jsonb NOT NULL DEFAULT '[]'::jsonb,   -- every flag the checks raised
    held_fields      text[] NOT NULL DEFAULT '{}',         -- fields left empty because a check put them in doubt
    docket_number    text,                        -- the first file number (as cases.docket_number holds one)
    decision_date    date,
    judge            text,                        -- the author of the reasons (or the member), when exactly one was read
    fields           jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {field: [{value, seq, start, end, rule, attrs}]}: every field kept
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (case_id, run_id)
);
CREATE INDEX case_metadata_all_case_idx ON ingest_v2.case_metadata_all (case_id);
CREATE INDEX case_metadata_all_run_idx ON ingest_v2.case_metadata_all (run_id);
