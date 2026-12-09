-- ingest_v2 paragraph pinpoints: for a resolved citation that names paragraphs ("at paras 27-29"), the paragraph numbers named and
-- where they sit in the cited library decision's stored paragraphs. Built by backend/ingest_v2/citation_pinpoints.py.
-- APPLIED on the P5 after Daniel's typed yes in the PC thread; kept here as the record of what was created. (Wording only; the SQL below is unchanged.)
--
-- NOT a migration: Alembic does not run this and the site never reads it. Applied once, by hand, on the P5, only after Daniel's typed
-- yes in the PC thread and the Reviewer's clearance of the exact command and file hash. It creates ONE NEW EMPTY table and its
-- indexes in ingest_v2, and nothing else: no ALTER (case_citation_resolutions is not touched), no DROP, no INSERT.
-- Insert-only: a better parser is a new pin_run_id beside the old rows; the undo of a run deletes only that run's own rows.
--
-- Apply with:  python scripts/ingest_v2_citation_pinpoints.py --step create --site-dir C:\ilit\app --apply --expect-sha256 HASH

CREATE TABLE ingest_v2.case_citation_pinpoints (
    pinpoint_id       bigserial PRIMARY KEY,
    pin_run_id        integer NOT NULL,         -- one number per write run (undo removes one run)
    resolution_id     bigint NOT NULL REFERENCES ingest_v2.case_citation_resolutions (resolution_id),
    cite_id           bigint NOT NULL,          -- ingest_v2.case_citations (the citing row)
    source_case_id    bigint NOT NULL,          -- public.cases.id of the citing decision
    target_case_id    bigint NOT NULL,          -- public.cases.id of the cited library decision
    target_version_id bigint,                   -- the stored version of the cited decision the numbers were checked against (NULL: none stored)
    raw               text NOT NULL,            -- the pinpoint words as stored, e.g. "at paras. 27-29"
    paragraphs        integer[] NOT NULL,       -- paragraph numbers named, in order written (empty for a page-only pinpoint)
    pages             integer[] NOT NULL,       -- page numbers named (kept, not linked)
    label             text,                        -- "paras 27-29"
    open_ended        boolean NOT NULL,         -- "para 45 ff": the extent is not stated
    capped            boolean NOT NULL,         -- a very long range was cut at 30 paragraphs
    year_dropped      boolean NOT NULL,         -- a trailing year ("at para 46, 2002") was removed from the numbers
    found             integer[] NOT NULL,       -- numbers that exist in the cited decision
    missing           integer[] NOT NULL,       -- numbers that do not
    indexes           integer[] NOT NULL,       -- ingest_v2.paragraphs.paragraph_index of the found numbers (in the target version)
    ambiguous         integer[] NOT NULL,       -- found numbers printed on more than one paragraph (separate opinions)
    status            text NOT NULL CHECK (status IN ('ok', 'ok_ambiguous', 'partly_missing', 'none_exist', 'target_unnumbered',
                                                       'target_not_stored', 'page_only', 'merged_row')),
    parser_version    text NOT NULL,
    code_commit       text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX case_citation_pinpoints_uniq ON ingest_v2.case_citation_pinpoints (pin_run_id, resolution_id);
CREATE INDEX case_citation_pinpoints_target_idx ON ingest_v2.case_citation_pinpoints (pin_run_id, target_case_id) WHERE status IN ('ok', 'ok_ambiguous', 'partly_missing');
CREATE INDEX case_citation_pinpoints_source_idx ON ingest_v2.case_citation_pinpoints (pin_run_id, source_case_id);
