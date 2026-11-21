-- ingest_v2: the new database section for chunker v2 output (plan: chunking-v2, section 2.6).
--
-- NOT a migration: Alembic does not run this and the site never reads it. It is applied once, by hand, on the P5,
-- only after Daniel's typed yes (it creates a schema and tables). It creates new objects only. It reads nothing,
-- changes nothing in any other schema, and has no foreign keys into public.* (case_id is a plain number), so it
-- cannot block or alter the current tables.
--
-- Fixable per decision: nothing is overwritten. Each run adds new versions; case_current points at the version
-- in use and remembers the one before it, so undo is moving the pointer back and deleting that run's versions.
-- Every row below case_versions is deleted with its version (ON DELETE CASCADE), so a run can be undone cleanly.
--
-- Apply with:  psql ... -v ON_ERROR_STOP=1 -1 -f backend/ingest_v2/schema.sql   (-1 = all or nothing)

CREATE SCHEMA ingest_v2;

-- One row per run of the method (pilot, full run, re-do of some decisions).
CREATE TABLE ingest_v2.runs (
    run_id             bigserial PRIMARY KEY,
    started_at         timestamptz NOT NULL DEFAULT now(),
    finished_at        timestamptz,
    state              text NOT NULL DEFAULT 'running'
                       CHECK (state IN ('running', 'finished', 'failed', 'undone')),
    mode               text NOT NULL CHECK (mode IN ('pilot', 'full', 'redo')),
    code_commit        text NOT NULL,            -- git commit the code was run from
    chunker_version    text NOT NULL,            -- CHUNKER_VERSION
    selection          text NOT NULL,            -- how the decisions were chosen (ids file and its SHA-256, courts)
    note               text,
    decisions_planned  integer NOT NULL,
    decisions_written  integer NOT NULL DEFAULT 0,  -- new versions written
    decisions_same     integer NOT NULL DEFAULT 0,  -- output identical to the current version: nothing written
    rows_written       jsonb                      -- {"case_versions": n, "parts": n, "headings": n, "paragraphs": n}
);

-- One row per decision per run in which its output changed (or that first wrote it).
CREATE TABLE ingest_v2.case_versions (
    version_id       bigserial PRIMARY KEY,
    case_id          bigint NOT NULL,             -- public.cases.id (no foreign key on purpose)
    run_id           bigint NOT NULL REFERENCES ingest_v2.runs (run_id),
    court            text NOT NULL CHECK (court IN ('FC', 'FCA', 'SCC', 'RPD', 'RAD')),
    citation         text,
    source_sha256    text NOT NULL,               -- fingerprint of the full_text the offsets point into
    source_length    integer NOT NULL,
    output_sha256    text NOT NULL,               -- fingerprint of the parts, headings and paragraphs
    chunker_version  text NOT NULL,
    numbering        text NOT NULL,               -- bracket | bare | none
    status           text NOT NULL CHECK (status IN ('passed', 'flagged', 'failed')),
    flags            jsonb NOT NULL DEFAULT '[]'::jsonb,
    missing_numbers  integer[] NOT NULL DEFAULT '{}',
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (case_id, run_id)
);
CREATE INDEX case_versions_case_idx ON ingest_v2.case_versions (case_id);
CREATE INDEX case_versions_run_idx ON ingest_v2.case_versions (run_id);

-- One row per decision: the version in use, and the one before it (for undo).
CREATE TABLE ingest_v2.case_current (
    case_id              bigint PRIMARY KEY,
    version_id           bigint NOT NULL REFERENCES ingest_v2.case_versions (version_id),
    previous_version_id  bigint REFERENCES ingest_v2.case_versions (version_id),
    run_id               bigint NOT NULL REFERENCES ingest_v2.runs (run_id),
    updated_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX case_current_run_idx ON ingest_v2.case_current (run_id);

-- Parts of a decision: front_matter, reasons (one per set of reasons), signature, order, appendix, back_matter, tail.
CREATE TABLE ingest_v2.parts (
    version_id      bigint NOT NULL REFERENCES ingest_v2.case_versions (version_id) ON DELETE CASCADE,
    part_index      integer NOT NULL,
    kind            text NOT NULL,
    opinion_number  integer,                      -- 1, 2, 3 ... for reasons parts
    title           text,                         -- "Reasons for judgment delivered by ...", or the judge's name
    start_offset    integer NOT NULL,
    end_offset      integer NOT NULL,
    PRIMARY KEY (version_id, part_index),
    CHECK (start_offset <= end_offset)
);

-- Headings, stored on their own: never part of a paragraph's text.
CREATE TABLE ingest_v2.headings (
    version_id     bigint NOT NULL REFERENCES ingest_v2.case_versions (version_id) ON DELETE CASCADE,
    heading_index  integer NOT NULL,
    part_index     integer NOT NULL,
    parent_index   integer,                       -- the heading this one sits under, or NULL
    level          integer NOT NULL,
    label          text,                          -- "II", "A", "1" ... or NULL
    style          text NOT NULL,
    text           text NOT NULL,
    start_offset   integer NOT NULL,
    end_offset     integer NOT NULL,
    PRIMARY KEY (version_id, heading_index),
    FOREIGN KEY (version_id, part_index) REFERENCES ingest_v2.parts (version_id, part_index) ON DELETE CASCADE,
    CHECK (start_offset < end_offset)
);

-- Paragraphs: the text exactly as in the decision, the printed number, and the heading it sits under.
CREATE TABLE ingest_v2.paragraphs (
    version_id       bigint NOT NULL REFERENCES ingest_v2.case_versions (version_id) ON DELETE CASCADE,
    paragraph_index  integer NOT NULL,            -- order in the decision, from 0
    part_index       integer NOT NULL,
    heading_index    integer,
    number           integer,                     -- printed number; NULL for unnumbered decisions
    kind             text NOT NULL CHECK (kind IN ('numbered', 'unnumbered')),
    start_offset     integer NOT NULL,
    end_offset       integer NOT NULL,
    text             text NOT NULL,
    text_sha256      text NOT NULL,
    PRIMARY KEY (version_id, paragraph_index),
    FOREIGN KEY (version_id, part_index) REFERENCES ingest_v2.parts (version_id, part_index) ON DELETE CASCADE,
    CHECK (start_offset < end_offset)
);
CREATE INDEX paragraphs_number_idx ON ingest_v2.paragraphs (version_id, number);

-- Manual fixes for a decision the rules should not be bent for (not used by the writer yet).
CREATE TABLE ingest_v2.fixes (
    fix_id       bigserial PRIMARY KEY,
    case_id      bigint NOT NULL,
    instruction  jsonb NOT NULL,                  -- for example {"heading_line": 212}
    reason       text NOT NULL,
    added_by     text NOT NULL,
    added_at     timestamptz NOT NULL DEFAULT now(),
    active       boolean NOT NULL DEFAULT true
);
CREATE INDEX fixes_case_idx ON ingest_v2.fixes (case_id) WHERE active;
