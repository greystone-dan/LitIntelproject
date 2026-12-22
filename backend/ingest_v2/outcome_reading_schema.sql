-- ingest_v2 outcome readings: what each FC, FCA and SCC decision ruled on, the result, the court's own words, and
-- whether a person should check it. Read by backend/ingest_v2/outcome_rules (reader 4). The older table case_outcomes
-- can only say granted, dismissed or granted in part; here a costs assessment or a procedural order is stored as what it
-- is, with no result. RPD and RAD decisions stay in case_outcomes.
--
-- NOT a migration: Alembic does not run this. It is applied once, by hand, on the P5, after Daniel's typed yes:
--     python scripts/ingest_v2_outcome_readings.py create-tables --site-dir ... --apply --expect-sha256 HASH
-- It creates two new, empty tables and their indexes. It changes nothing that exists and has no foreign key into public.*.
--
-- Insert-only: a run adds one row per decision whose reading is new or changed and one row in outcome_reading_runs, in ONE
-- transaction. The row in use for a decision is its row from the latest run that holds one.

CREATE TABLE ingest_v2.outcome_reading_runs (
    run_id             bigserial PRIMARY KEY,
    created_at         timestamptz NOT NULL DEFAULT now(),
    code_commit        text NOT NULL,            -- git commit the code was run from
    reader_version     text NOT NULL,
    reader_sha256      text NOT NULL,            -- SHA-256 over every file of the reader
    french_sha256      text NOT NULL,            -- SHA-256 of the file with the French versions
    selection          text NOT NULL,            -- how the decisions were chosen
    note               text,
    decisions_planned  integer NOT NULL,
    rows_written       integer NOT NULL,
    decisions_same     integer NOT NULL,         -- reading identical to the row in use: nothing written
    results_sha256     text NOT NULL             -- fingerprint of every (id, court, kind, result, flag, reason) written
);

CREATE TABLE ingest_v2.outcome_readings (
    reading_id       bigserial PRIMARY KEY,
    case_id          bigint NOT NULL,             -- public.cases.id (no foreign key on purpose)
    run_id           bigint NOT NULL REFERENCES ingest_v2.outcome_reading_runs (run_id),
    court            text NOT NULL CHECK (court IN ('FC', 'FCA', 'SCC')),
    citation         text,                        -- public.cases.citation at the time of the run
    source_sha256    text NOT NULL,               -- fingerprint of the full_text that was read
    source_length    integer NOT NULL,
    reader_version   text NOT NULL,
    french_used      boolean NOT NULL,            -- the official French version was read beside the text
    kind             text NOT NULL CHECK (kind IN ('case', 'motion', 'stay', 'leave', 'contempt', 'step', 'costs',
                                                   'directions', 'order', 'question', 'reference', 'no_text', 'unknown')),
    result           text CHECK (result IN ('granted', 'dismissed', 'granted_in_part')),  -- empty: nothing won or lost
    flagged          boolean NOT NULL,            -- true = not certain, a person should check it
    reason           text NOT NULL,               -- how the reader got there
    quote            text,                        -- the court's words that state the result
    quote_language   text CHECK (quote_language IN ('en', 'fr')),
    quote_start      integer,                     -- where they stand in full_text; empty for words of the French version
    quote_end        integer,
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (case_id, run_id)
);
CREATE INDEX outcome_readings_run_idx ON ingest_v2.outcome_readings (run_id);
