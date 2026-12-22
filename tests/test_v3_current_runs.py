"""Which stored run the site reads. The full check against Postgres is in tests/v3_smoke_script.py."""

from backend import v3_read


def test_a_citation_run_is_read_only_once_its_links_are_stored():
	assert "SELECT citation_run_id FROM ingest_v2.citation_resolve_runs WHERE state = 'finished'" in v3_read.FIN_CIT
	assert v3_read.FIN_CIT in v3_read.CUR_CIT
	seen = []

	class DB:
		def execute(self, statement, params=None):
			seen.append(str(statement))
			return self

		def mappings(self):
			return self

		def __iter__(self):
			return iter([])

	v3_read.citations(DB(), 1)
	assert v3_read.FIN_CIT in seen[0]


def test_a_court_file_number_is_looked_up_in_every_stored_number_of_a_decision():
	sql = v3_read.where_docket()
	assert "c.docket_number ILIKE :docket" in sql and "m.fields -> 'docket'" in sql
