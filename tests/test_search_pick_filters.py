from backend import analytics_service


class AnalyticsDB:
	def execute(self, statement, params):
		if "FROM cases" in str(statement):
			self.sql, self.params = str(statement), params
		return self

	def mappings(self):
		return self

	def all(self):
		return []


def test_cites_case_id_filters_on_resolved_citation_with_bound_param():
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, cites_case_id=35874)
	assert "picked.target_case_id = :cites_case_id" in db.sql
	assert db.params["cites_case_id"] == 35874
	assert "35874" not in db.sql


def test_tags_filter_requires_every_selected_tag_and_matches_both_spellings():
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, tags="Removal Order, reasonableness,removal_order")
	assert db.sql.count("FROM case_tags") == 2
	assert db.params["tag_0"] == "removal_order" and db.params["tag_0_sp"] == "removal order"
	assert db.params["tag_1"] == "reasonableness"
	assert db.params["tag_version"] == analytics_service.ACTIVE_TAG_TAXONOMY_VERSION
	assert "reasonableness" not in db.sql


def test_tags_are_capped_and_hostile_text_is_never_interpolated():
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, tags="x'; DROP TABLE cases;--," + ",".join(f"t{n}" for n in range(20)))
	assert db.sql.count("FROM case_tags") == 12
	assert "DROP TABLE" not in db.sql


def test_any_of_several_tags_is_one_filter():
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, tags="bond|flight risk")
	assert ") OR EXISTS (SELECT 1 FROM case_tags ct1" in db.sql and db.params["tag_1_sp"] == "flight risk"


def test_no_tag_or_picked_case_adds_no_filter():
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query="Baker")
	assert "case_tags ct0" not in db.sql and "picked" not in db.sql


class VocabDB:
	calls = 0

	def execute(self, statement, params):
		VocabDB.calls += 1
		return self

	def mappings(self):
		return self

	def all(self):
		return [
			dict(value="reasonableness", category="issue", n=900),
			dict(value="removal_order", category="issue", n=300),
			dict(value="unreasonable_delay", category="issue", n=50),
		]


def test_tag_suggestions_match_substring_prefix_first_and_cache_the_vocabulary():
	analytics_service._TAG_VOCABULARY_CACHE.update({"version": None, "rows": []})
	VocabDB.calls = 0
	rows = analytics_service.fetch_tag_suggestions(VocabDB(), "reason")
	assert rows[0]["value"] == "reasonableness" and rows[0]["count"] == 900
	assert [r["label"] for r in analytics_service.fetch_tag_suggestions(VocabDB(), "removal order")] == ["removal order"]
	assert VocabDB.calls == 1


def test_the_tags_are_counted_again_only_for_a_newer_run_and_by_one_request_at_a_time(monkeypatch):
	class RunsDB(VocabDB):
		newest = 1

		def scalar(self):
			return self.newest

	monkeypatch.setattr(analytics_service.v3_read, "enabled", lambda: True)
	monkeypatch.setattr(analytics_service, "_TAG_VOCABULARY_CACHE", {"version": None, "rows": []})
	db, VocabDB.calls = RunsDB(), 0
	assert len(analytics_service.tag_vocabulary(db)) == 3 and VocabDB.calls == 2
	analytics_service.tag_vocabulary(db)
	assert VocabDB.calls == 3  # the newest run was asked for, the tags were not counted
	db.newest = 2
	with analytics_service._TAG_VOCABULARY_LOCK:  # another request is counting: this one gets the list there is
		assert len(analytics_service.tag_vocabulary(db)) == 3 and VocabDB.calls == 4
	analytics_service.tag_vocabulary(db)
	assert VocabDB.calls == 6 and analytics_service._TAG_VOCABULARY_CACHE["version"] == 2


def test_short_topic_query_also_matches_stored_tags():
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query="Duty of Fairness")
	assert "FROM case_tags tq" in db.sql
	assert db.params["topic_tag_0"] == "duty of fairness" and db.params["topic_tag_1"] == "duty_of_fairness"


def test_year_filter_uses_case_date_like_the_facets():
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, year="2019")
	assert "reader_extracted'->>'date'" not in db.sql
	assert "c.date >= CAST(:year_start AS date)" in db.sql
	assert db.params["year_start"] == "2019-01-01" and db.params["year_end"] == "2020-01-01"


def test_places_and_courts_stay_last_when_a_tag_is_one_exact_wording():
	from backend import v3_read

	assert v3_read.minor_tag("place.north_america.canada_domestic") and v3_read.minor_tag("actor.federal_courts.federal_court")
	assert v3_read.minor_tag("term.canada") and v3_read.minor_tag("term.toronto_ontario") and v3_read.minor_tag("term.federal_court")
	assert not any(v3_read.minor_tag(key) for key in ("term.credibility", "term.judicial_review", "issue.refugee_protection", "", None))
