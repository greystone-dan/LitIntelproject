-- One-off migration (DDL, needs Daniel's typed yes in the PC thread): let ingest_v2.citation_decisions hold RPD and RAD.
-- Only the CHECK on court changes; no row is touched. Undo: put the old check back (only possible while no RPD/RAD row exists).
ALTER TABLE ingest_v2.citation_decisions DROP CONSTRAINT citation_decisions_court_check;
ALTER TABLE ingest_v2.citation_decisions ADD CONSTRAINT citation_decisions_court_check CHECK (court IN ('FC', 'FCA', 'SCC', 'RPD', 'RAD'));
