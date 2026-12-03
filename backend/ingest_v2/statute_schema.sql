-- ingest_v2 statute references: where EVERY statute reference found in a decision, and what the link step made of it, will
-- be stored (DRAFT). Linked, "law known but text not stored" and "could not determine" rows all go in, so the ones that
-- did not link stay visible (Daniel, 2026-12-03: "we cannot see unlinked statute references if we only write linked ones").
--
-- NOT a migration: Alembic does not run this and the site never reads it. It is applied once, by hand, on the P5, only
-- after Daniel's typed yes in the PC thread and the Reviewer's clearance of the exact command and file hash. It creates
-- two NEW EMPTY tables and their indexes in the existing ingest_v2 schema, and nothing else: no ALTER, no DROP, no
-- INSERT, no foreign key into public.*. Same pattern as laws_schema.sql and schema.sql.
--
-- Nothing is ever overwritten. A later pass (new rules, new law text) is a NEW run with its own run_id; its rows sit
-- beside the old run's rows. A reader takes, for each decision, the rows of the newest finished run that has rows for
-- that decision. Undo of a run is deleting that run's rows (scripts, with a count check), never an update of old rows.
--
-- Apply with:  python scripts/ingest_v2_statute_create_tables.py --site-dir C:\ilit\app --apply --expect-sha256 HASH
--   or:        psql ... -v ON_ERROR_STOP=1 -1 -f backend/ingest_v2/statute_schema.sql   (-1 = all or nothing)

-- One row per load (a first full pass, a re-run with new rules, a re-do of some decisions).
CREATE TABLE ingest_v2.statute_runs (
    run_id            bigserial PRIMARY KEY,
    started_at        timestamptz NOT NULL DEFAULT now(),
    finished_at       timestamptz,
    state             text NOT NULL DEFAULT 'running' CHECK (state IN ('running', 'finished', 'failed', 'undone')),
    code_commit       text NOT NULL,            -- git commit the code was run from
    extractor_version text NOT NULL,            -- version of the reference reader (the rows' extraction side)
    link_version      text NOT NULL,            -- law_link.LAW_LINK_VERSION
    gap_version       text,                     -- law_gap.LAW_GAP_VERSION (the "text not stored" groups)
    rules             jsonb NOT NULL DEFAULT '{}'::jsonb,  -- every rule and table version used, e.g. {"thread": "..", "alias": ".."}
    case_run_id       bigint REFERENCES ingest_v2.runs (run_id),  -- the decision run whose paragraphs the offsets point into
    law_run_ids       bigint[] NOT NULL DEFAULT '{}',      -- the law-text runs the links were made against
    source            text NOT NULL,            -- the reference file read (name and SHA-256)
    scope             text NOT NULL,            -- which decisions: courts and how chosen (FC, FCA, SCC only)
    note              text,
    refs_planned      integer NOT NULL,
    refs_written      integer NOT NULL DEFAULT 0,
    counts            jsonb,                    -- {"linked": n, "source_not_available": n, "could_not_determine": n, "held_out": n}
    rows_written      jsonb                     -- {"statute_refs": n}
);

-- One row per reference per run: where it is in the decision, what the reader said, and what the link step made of it.
CREATE TABLE ingest_v2.statute_refs (
    ref_id            bigserial PRIMARY KEY,
    run_id            bigint NOT NULL REFERENCES ingest_v2.statute_runs (run_id),
    source_case_id    bigint NOT NULL,          -- public.cases.id (same name as the live statute_references; no foreign key on purpose, as in case_versions)
    case_version_id   bigint NOT NULL REFERENCES ingest_v2.case_versions (version_id),
    paragraph_index   integer,                  -- the paragraph holding the reference (NULL when it sits outside the paragraphs)
    offset_start      integer NOT NULL,         -- offsets into the decision's flat text (live statute_references names)
    offset_end        integer NOT NULL,
    reference_text    text NOT NULL,            -- the reference exactly as printed
    -- what the reader found
    extract_result    text,                     -- named | defined | context | unresolved ...
    extract_rule      text,                     -- the rule that chose the law (R1_*, context:quote ...)
    extract_status    text,
    extract_flags     jsonb NOT NULL DEFAULT '[]'::jsonb,
    group_index       integer,
    group_size        integer,
    law_note          text,
    instrument_key    text,                     -- the old register key (canada.irpa) when the reader gave one
    normalized_reference text,                  -- the reader's normal form: law name and label
    reference_kind    text,                     -- as in the live statute_references (statute, regulation, ...) when the reader gives one
    pinpoint          text,                     -- the label as read ("34(1)(b.1)"), NULL when none (live name: pinpoint)
    provision_to      text,                     -- the end of a range
    provision_section text,                     -- the pinpoint split as in the live table: section, subsection, paragraph
    provision_subsection text,
    provision_paragraph text,
    provision_is_range_or_list boolean NOT NULL DEFAULT false,
    -- what the link step made of it
    link_status       text NOT NULL CHECK (link_status IN ('linked', 'source_not_available', 'could_not_determine')),
    link_level        text CHECK (link_level IN ('provision', 'parent', 'law')),  -- only for linked rows
    reason_code       text,                     -- the cause, the source-gap group or the reason no law was found
    law_id            text,                     -- Justice id (acts/I-2.5) when a stored law was chosen
    law_version_id    bigint REFERENCES ingest_v2.law_versions (version_id),
    address           text,                     -- the stored provision the reference lands on
    provision_index   integer,                  -- its index in that law version
    link_rule         text,                     -- how the link was made (exact, letter_glued_to_number, range_first ...)
    link_flags        jsonb NOT NULL DEFAULT '[]'::jsonb,  -- own_text_empty, target_repealed, wording_newer_than_decision ...
    notice_key        text,                     -- which plain notice a reader shows (former_immigration_act, repealed_law ...)
    -- held out of any display or count until a later read passes (still written, never hidden)
    held_out          boolean NOT NULL DEFAULT false,
    hold_out_reason   text,                     -- inferred_parent_only, letter_glued_context_quote, inferred_old_act ...
    created_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (offset_start <= offset_end),
    CHECK (link_status <> 'linked' OR (law_id IS NOT NULL AND link_level IS NOT NULL)),
    CHECK (link_level IS NULL OR link_status = 'linked'),
    CHECK (NOT held_out OR hold_out_reason IS NOT NULL)
);
CREATE UNIQUE INDEX statute_refs_ref_uniq ON ingest_v2.statute_refs (run_id, source_case_id, offset_start, offset_end, (COALESCE(pinpoint, '')), (COALESCE(provision_to, '')));
CREATE INDEX statute_refs_case_idx ON ingest_v2.statute_refs (source_case_id, run_id);
CREATE INDEX statute_refs_run_idx ON ingest_v2.statute_refs (run_id);
CREATE INDEX statute_refs_law_idx ON ingest_v2.statute_refs (law_id, address) WHERE link_status = 'linked';
CREATE INDEX statute_refs_status_idx ON ingest_v2.statute_refs (run_id, link_status, reason_code);
