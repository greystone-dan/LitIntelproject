-- ingest_v2 outcomes: how each decision ended (granted, dismissed, granted in part) with a true/false doubt flag,
-- one row per decision, for FC, FCA, SCC, RPD and RAD (Daniel, 2026-11-28: "write the results to the new database
-- section, leave flags there"). Read by backend/ingest_v2/outcome_ending.py (3.1.0) over outcome.py (2.9.2).
--
-- NOT a migration: Alembic does not run this and the site never reads it. It is applied once, by hand, on the P5,
-- only after Daniel's typed yes (it creates two tables). It needs the ingest_v2 section to exist already
-- (backend/ingest_v2/schema.sql). It creates new, empty objects only. It reads nothing, changes nothing that
-- exists, and has no foreign keys into public.* (case_id is a plain number), so it cannot block or alter the
-- current tables.
--
-- Insert-only: a run adds one row per decision whose answer is new or changed, and one row in outcome_runs, all in
-- ONE transaction (all of it or nothing). No row is ever updated. The row in use for a decision is its row from
-- the latest run that holds one. Undo of a run deletes that run's rows and its outcome_runs row, nothing else.
--
-- Apply with:  python scripts/ingest_v2_outcome_create_tables.py --site-dir ... --apply --expect-sha256 HASH

-- One row per finished run of the outcome writer (written in the same transaction as the run's rows).
CREATE TABLE ingest_v2.outcome_runs (
    run_id             bigserial PRIMARY KEY,
    created_at         timestamptz NOT NULL DEFAULT now(),
    code_commit        text NOT NULL,            -- git commit the code was run from
    reader_version     text NOT NULL,            -- OUTCOME_VERSION of outcome_ending.py
    reader_sha256      text NOT NULL,            -- SHA-256 of backend/ingest_v2/outcome_ending.py as run
    base_sha256        text NOT NULL,            -- SHA-256 of backend/ingest_v2/outcome.py as run
    selection          text NOT NULL,            -- how the decisions were chosen
    note               text,
    decisions_planned  integer NOT NULL,
    rows_written       integer NOT NULL,
    decisions_same     integer NOT NULL,         -- answer identical to the row in use: nothing written
    results_sha256     text NOT NULL             -- fingerprint of every (id, court, answer, flag, reason) written
);

-- One row per decision per run in which its answer changed (or that first wrote it). Every decision is answered;
-- doubt is the flag, never an empty answer.
CREATE TABLE ingest_v2.case_outcomes (
    outcome_id       bigserial PRIMARY KEY,
    case_id          bigint NOT NULL,             -- public.cases.id (no foreign key on purpose)
    run_id           bigint NOT NULL REFERENCES ingest_v2.outcome_runs (run_id),
    court            text NOT NULL CHECK (court IN ('FC', 'FCA', 'SCC', 'RPD', 'RAD')),
    citation         text,                        -- public.cases.citation at the time of the run
    source_sha256    text NOT NULL,               -- fingerprint of the full_text that was read
    source_length    integer NOT NULL,
    reader_version   text NOT NULL,
    outcome          text NOT NULL CHECK (outcome IN ('granted', 'dismissed', 'granted_in_part')),
    flagged          boolean NOT NULL,            -- true = the reader is not sure of this answer
    reason           text NOT NULL,               -- why: agree-sure, agree-motion, differ-new, base-only, ...
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (case_id, run_id)
);
CREATE INDEX case_outcomes_case_idx ON ingest_v2.case_outcomes (case_id);
CREATE INDEX case_outcomes_run_idx ON ingest_v2.case_outcomes (run_id);
