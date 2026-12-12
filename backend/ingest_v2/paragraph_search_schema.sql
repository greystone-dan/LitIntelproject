-- ingest_v2 search index: one row per paragraph with its keyword vector, so search can read v3 paragraphs instead of the
-- old public.paragraph_search (which points at old case_chunks). DRAFT (12 Dec 2026), not applied.
--
-- Same method as the old index (backend/paragraph_search.py): to_tsvector('english', paragraph text), searched with
-- tsquery and ranked by proximity. No model, no AI. Only the key changes: (version_id, paragraph_index) replaces chunk_id.
--
-- NOT a migration. New, empty table and index only; no foreign key into public.*. Insert-only: rows for a version are
-- added when that version is written, so a new version of a decision (changed paragraphs) adds new rows and the old
-- version's rows stay until undone. Search joins ingest_v2.case_current to use the version in force. Fill in batches by
-- version; build the GIN index after the first bulk fill with CREATE INDEX CONCURRENTLY (not inside a transaction),
-- with free disk space stated first. Undo: DROP TABLE of this new table (typed yes), or delete a version's rows.

CREATE TABLE ingest_v2.paragraph_search (
    version_id       bigint NOT NULL REFERENCES ingest_v2.case_versions (version_id),
    paragraph_index  integer NOT NULL,
    case_id          bigint NOT NULL,             -- public.cases.id, copied so a search can filter by court and date through cases
    tsv              tsvector NOT NULL,
    PRIMARY KEY (version_id, paragraph_index)
);
CREATE INDEX paragraph_search_case_idx ON ingest_v2.paragraph_search (case_id);
-- built after the bulk fill, CONCURRENTLY, outside a transaction:
-- CREATE INDEX CONCURRENTLY paragraph_search_tsv_idx ON ingest_v2.paragraph_search USING gin (tsv);
