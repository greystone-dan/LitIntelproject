-- ingest_v2 law text: where the text of federal laws, cut into headings and provisions, will be stored (DRAFT).
--
-- NOT a migration: Alembic does not run this and the site never reads it. It is applied once, by hand, on the P5,
-- only after Daniel's typed yes in the PC thread and the Reviewer's clearance of the exact command. It creates new
-- empty tables only, in the existing ingest_v2 schema, with no foreign keys into public.* (the old statute_* and
-- legislation_* tables are untouched). Same pattern as schema.sql for decisions: composite keys of
-- (version_id, index), every row below law_versions deleted with its version (ON DELETE CASCADE).
--
-- Current text only (Daniel, 2026-11-30). Past versions of a law are a later task: it will add more law_versions rows
-- (with in-force dates) and a law_current pointer. Until then the version in use for a law is the one from the latest
-- finished run that holds it, and undo of a run is deleting that run's rows.
--
-- Apply with:  psql ... -v ON_ERROR_STOP=1 -1 -f backend/ingest_v2/laws_schema.sql   (-1 = all or nothing)

-- One row per load (first laws, the rest, a re-do of some laws).
CREATE TABLE ingest_v2.law_runs (
    run_id         bigserial PRIMARY KEY,
    started_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz,
    state          text NOT NULL DEFAULT 'running' CHECK (state IN ('running', 'finished', 'failed', 'undone')),
    code_commit    text NOT NULL,            -- git commit the code was run from
    reader_version text NOT NULL,            -- laws.READER_VERSION
    source_commit  text NOT NULL,            -- justicecanada/laws-lois-xml commit the XML came from (the pinned one)
    selection      text NOT NULL,            -- how the laws were chosen (id list and its SHA-256)
    note           text,
    laws_planned   integer NOT NULL,
    laws_written   integer NOT NULL DEFAULT 0,
    rows_written   jsonb                     -- {"law_versions": n, "parts": n, "headings": n, "provisions": n}
);

-- One row per law per run: the law's identity, where it came from, and its flat text (offsets point into it).
CREATE TABLE ingest_v2.law_versions (
    version_id      bigserial PRIMARY KEY,
    law_id          text NOT NULL,           -- Justice id: acts/I-2.5, regulations/SOR-98-106
    run_id          bigint NOT NULL REFERENCES ingest_v2.law_runs (run_id),
    instrument_key  text,                    -- the old register key (canada.irpa) when there is one: the bridge to old rows
    kind            text NOT NULL CHECK (kind IN ('Act', 'Regulation')),
    lang            text NOT NULL DEFAULT 'en',
    title           text NOT NULL,
    short_title     text,
    number          text,                    -- consolidated number or instrument number as printed
    current_to      date,                    -- the date the consolidation is current to (XML current-date)
    pit_date        date,
    last_amended    date,
    source_sha256   text NOT NULL,           -- fingerprint of the XML file
    flat_text       text NOT NULL,           -- built by the written rule in laws.py; offsets below point into it
    flat_sha256     text NOT NULL,
    reader_version  text NOT NULL,
    status          text NOT NULL CHECK (status IN ('passed', 'flagged', 'failed')),
    flags           jsonb NOT NULL DEFAULT '[]'::jsonb,
    counts          jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (law_id, run_id)
);
CREATE INDEX law_versions_law_idx ON ingest_v2.law_versions (law_id);
CREATE INDEX law_versions_run_idx ON ingest_v2.law_versions (run_id);
CREATE INDEX law_versions_key_idx ON ingest_v2.law_versions (instrument_key) WHERE instrument_key IS NOT NULL;

-- Parts of a law: enacting words, the body, each schedule.
CREATE TABLE ingest_v2.law_parts (
    version_id    bigint NOT NULL REFERENCES ingest_v2.law_versions (version_id) ON DELETE CASCADE,
    part_index    integer NOT NULL,
    kind          text NOT NULL CHECK (kind IN ('enacting', 'body', 'schedule')),
    title         text,
    start_offset  integer NOT NULL,
    end_offset    integer NOT NULL,
    PRIMARY KEY (version_id, part_index),
    CHECK (start_offset <= end_offset)
);

-- Headings (Part, Division, group headings), stored on their own, never inside a provision's text.
CREATE TABLE ingest_v2.law_headings (
    version_id     bigint NOT NULL REFERENCES ingest_v2.law_versions (version_id) ON DELETE CASCADE,
    heading_index  integer NOT NULL,
    part_index     integer NOT NULL,
    parent_index   integer,                  -- the heading this one sits under, or NULL
    level          integer NOT NULL,
    label          text,
    text           text NOT NULL,
    start_offset   integer NOT NULL,
    end_offset     integer NOT NULL,
    PRIMARY KEY (version_id, heading_index),
    FOREIGN KEY (version_id, part_index) REFERENCES ingest_v2.law_parts (version_id, part_index) ON DELETE CASCADE,
    CHECK (start_offset <= end_offset)
);

-- Provisions: section, subsection, paragraph, subparagraph, clause, definition, words that follow a nested
-- provision (continued), a schedule. In document order. parent_index is a plain index inside the version.
CREATE TABLE ingest_v2.law_provisions (
    version_id       bigint NOT NULL REFERENCES ingest_v2.law_versions (version_id) ON DELETE CASCADE,
    provision_index  integer NOT NULL,       -- order in the law, from 0
    part_index       integer NOT NULL,
    heading_index    integer,
    parent_index     integer,
    zone             text NOT NULL CHECK (zone IN ('body', 'related-not-in-force', 'amendment-quote', 'schedule', 'enacting')),
    level            text NOT NULL,          -- section | subsection | paragraph | subparagraph | clause | subclause |
                                             -- subsubclause | definition | continued | schedule | enacting
    label            text,                   -- as printed: 34, (1), (b.1); NULL for definitions and unlabelled text
    address          text NOT NULL,          -- 34(1)(b.1); 2(1)"Board"; quoted zones carry R1: / A1: / S1: prefixes
    marginal_note    text,
    text             text NOT NULL,
    text_sha256      text NOT NULL,
    in_force_from    date,                   -- start of this wording (XML inforce-start-date)
    status           text NOT NULL DEFAULT 'normal' CHECK (status IN ('normal', 'repealed')),
    defined_term     text,
    notes            jsonb NOT NULL DEFAULT '[]'::jsonb,   -- amendment history notes and footnotes, kept apart from the text
    start_offset     integer NOT NULL,
    end_offset       integer NOT NULL,
    PRIMARY KEY (version_id, provision_index),
    FOREIGN KEY (version_id, part_index) REFERENCES ingest_v2.law_parts (version_id, part_index) ON DELETE CASCADE,
    CHECK (start_offset <= end_offset)
);
CREATE INDEX law_provisions_address_idx ON ingest_v2.law_provisions (version_id, address);
CREATE INDEX law_provisions_zone_idx ON ingest_v2.law_provisions (version_id, zone, level);
