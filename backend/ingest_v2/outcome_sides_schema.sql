-- ingest_v2 outcome sides: which side the government is on, and whether it won, for each decision. DRAFT (12 Dec 2026),
-- not applied. Daniel, 2026-12-12: the government win/loss result must be kept ("no government party" is its own value).
--
-- Why: the old site stores "government role", "government outcome", "case winner" and "case loser"
-- (backend/metadata_outcomes.py). The v3 outcome code (outcome.py) works out the government side and the winning
-- side but ingest_v2.case_outcomes keeps only the ruling, so the site cannot show government win/loss from v3.
-- The result is not guessed here: it follows from the ruling (case_outcomes.outcome) and the government side.
--
-- NOT a migration: Alembic does not run this and the site does not read it until the switch-over step. Applied once,
-- by hand, on the P5, only after Daniel's typed yes in the PC thread and the Reviewer's clearance. It creates two
-- new, empty tables and nothing else: no ALTER, no foreign key into public.*, case_outcomes is not touched.
-- Insert-only: a run adds one row per decision whose answer is new or changed; the row in use is the one from the
-- latest run that holds one. Undo of a run deletes that run's rows and its run row, nothing else.

CREATE TABLE ingest_v2.outcome_side_runs (
    run_id             bigserial PRIMARY KEY,
    created_at         timestamptz NOT NULL DEFAULT now(),
    code_commit        text NOT NULL,
    reader_version     text NOT NULL,
    reader_sha256      text NOT NULL,
    outcome_run_id     bigint NOT NULL REFERENCES ingest_v2.outcome_runs (run_id),   -- the ruling run the results rest on
    selection          text NOT NULL,
    note               text,
    decisions_planned  integer NOT NULL,
    rows_written       integer NOT NULL,
    decisions_same     integer NOT NULL,
    results_sha256     text NOT NULL
);

CREATE TABLE ingest_v2.case_outcome_sides (
    side_id            bigserial PRIMARY KEY,
    case_id            bigint NOT NULL,             -- public.cases.id (no foreign key on purpose)
    run_id             bigint NOT NULL REFERENCES ingest_v2.outcome_side_runs (run_id),
    court              text NOT NULL CHECK (court IN ('FC', 'FCA', 'SCC', 'RPD', 'RAD')),
    source_sha256      text NOT NULL,               -- fingerprint of the full_text that was read
    ruling             text NOT NULL CHECK (ruling IN ('granted', 'dismissed', 'granted_in_part')),   -- copied from case_outcomes
    government_side    text NOT NULL CHECK (government_side IN ('applicant', 'respondent', 'none')),
                                                    -- none = the role rules found no government party (private parties, or the
                                                    -- rules could not tell: the reader returns nothing in both cases)
    government_result  text NOT NULL CHECK (government_result IN ('won', 'lost', 'mixed', 'undetermined', 'no_government_party')),
    winner_side        text CHECK (winner_side IN ('applicant', 'respondent', 'mixed')),
    rule               text NOT NULL,               -- which cue found the government side (style of cause, between block, counsel line)
    flagged            boolean NOT NULL,            -- true = the reader is not sure of this answer
    reason             text NOT NULL,
    created_at         timestamptz NOT NULL DEFAULT now(),
    UNIQUE (case_id, run_id),
    CHECK ((government_result = 'no_government_party') = (government_side = 'none'))
);
CREATE INDEX case_outcome_sides_case_idx ON ingest_v2.case_outcome_sides (case_id);
CREATE INDEX case_outcome_sides_run_idx ON ingest_v2.case_outcome_sides (run_id);
