"""Paragraph keyword search: query building, safe fallback, and wiring into the case search box."""

import pytest

from backend import analytics_service, paragraph_search
from backend.paragraph_search import query_slots, search_paragraph_cases, tier_queries
from backend.search_thesaurus import THESAURUS, synonyms_for


class AnalyticsDB:
	"""Records the case-search SQL and parameters; returns one canned row."""

	def __init__(self):
		self.sql, self.params, self.bindparams = "", {}, set()

	def execute(self, statement, params):
		self.page_stats = "FROM cases" not in str(statement)
		self.id_page = "LIMIT :limit" in str(statement)
		if not self.page_stats:
			self.sql += str(statement)
			self.params.update(params)
			self.bindparams |= set(statement._bindparams)
		return self

	def mappings(self):
		return self

	def all(self):
		if self.page_stats:
			return []
		if self.id_page:
			return [dict(id=7)]
		return [dict(id=7, title="Baker v Canada", citation="[1999] 2 SCR 817", court="SCC",
			date="1999-07-09", judge=None, minister=None, decision_outcome=None,
			government_outcome=None, matching_citations=0, citation_mentions=0,
			unique_cited_authorities=0, resolved_target_cases=0, cited_by_cases=0, matched_on="Party name")]


def test_slots_pair_each_content_word_with_synonyms_and_quote_phrases():
	slots = query_slots("officer ignored my medical evidence")
	assert len(slots) == 4
	joined = " ".join(slots)
	assert "psychological" in joined and "(failed <-> to <-> consider)" in joined
	assert "(visa <-> officer)" in joined
	assert all(slot.startswith("(") and slot.endswith(")") for slot in slots)


def test_slot_text_is_sanitized_to_letters_and_digits():
	for slot in query_slots("claimant said 'x'; DROP TABLE cases -- (medical) & evidence | ignored"):
		assert not set(slot) & set("';\"\\$%")


def test_two_word_queries_are_not_handled_here():
	assert query_slots("procedural fairness") == []


def test_tiers_go_from_all_slots_to_all_but_two_and_stop_at_two_slots():
	slots = ["(a)", "(b)", "(c)", "(d)"]
	tiers = tier_queries(slots)
	assert tiers[0] == "((a) & (b) & (c) & (d))"
	assert tiers[1].count("|") == 3 and tiers[1].count("&") == 8
	assert len(tiers) == 3 and "((a) & (b)) | ((a) & (c))" in tiers[2]
	assert len(tier_queries(["(a)", "(b)", "(c)"])) == 2  # never down to a single slot
	assert tier_queries(["(a)"]) == []


def test_thesaurus_is_clean_data():
	assert len(THESAURUS) >= 150
	for word, values in THESAURUS.items():
		assert word == word.lower() and word.strip() == word
		assert values and all(isinstance(value, str) and value for value in values)
	assert synonyms_for("Doctors") == THESAURUS["doctor"] and synonyms_for("zebra") == ()


class FakeResult:
	def __init__(self, rows):
		self.rows = rows

	def scalar(self):
		return True

	def mappings(self):
		return self

	def all(self):
		return self.rows


class FakeDB:
	def __init__(self, tiers):
		self.tiers, self.calls, self.rolled_back = tiers, [], False

	def execute(self, statement, params=None):
		if params is None:
			return FakeResult([])
		self.calls.append(params.get("match_query"))
		return FakeResult(self.tiers.pop(0) if self.tiers else [])

	def rollback(self):
		self.rolled_back = True


def reset_cache(ready=True):
	paragraph_search._TABLE_CACHE.update(checked=0.0, ready=False)


@pytest.fixture(autouse=True)
def fresh_index_check():
	reset_cache()
	yield
	reset_cache()


def row(case_id, score, paragraphs, chunk):
	return {"case_id": case_id, "best_score": score, "paragraphs": paragraphs, "best_chunk_id": chunk}


def test_search_loosens_until_enough_paragraphs_match():
	reset_cache()
	db = FakeDB([[row(1, 1.0, 2, 10)], [row(1, 1.0, 2, 10), row(2, 0.5, 30, 20)]])
	hits = search_paragraph_cases(db, "officer ignored my medical evidence")
	assert [hit["case_id"] for hit in hits] == [1, 2]
	assert len(db.calls) == 2  # stopped after the second tier had 32 paragraphs


def test_search_returns_none_when_nothing_matches_or_query_too_short():
	reset_cache()
	assert search_paragraph_cases(FakeDB([]), "officer ignored my medical evidence") is None
	assert search_paragraph_cases(FakeDB([]), "procedural fairness") is None


def test_search_can_be_switched_off(monkeypatch):
	reset_cache()
	monkeypatch.setenv("ILIT_PARAGRAPH_SEARCH", "0")
	db = FakeDB([[row(1, 1.0, 50, 10)]])
	assert search_paragraph_cases(db, "officer ignored my medical evidence") is None
	assert db.calls == []


def test_missing_index_falls_back_without_error():
	reset_cache()

	class Broken:
		rolled_back = False

		def execute(self, *args, **kwargs):
			raise RuntimeError("relation paragraph_search does not exist")

		def rollback(self):
			self.rolled_back = True

	db = Broken()
	assert search_paragraph_cases(db, "officer ignored my medical evidence") is None
	assert db.rolled_back


def test_case_search_uses_paragraph_hits_for_filter_order_and_label(monkeypatch):
	hits = [
		{"case_id": 7, "score": 2.0, "paragraphs": 3, "best_chunk_id": 70},
		{"case_id": 3, "score": 1.0, "paragraphs": 1, "best_chunk_id": 30},
	]
	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: hits)
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query="officer ignored my medical evidence")
	where, order = db.sql.split("WHERE", 1)[1].split("ORDER BY", 1)
	assert db.params["para_ids"] == [7, 3]
	assert "c.id = ANY(CAST(:para_ids AS integer[]))" in where
	assert "sentence_word_" not in db.sql  # the slower word-count scan is skipped
	assert "THEN 'Paragraph match'" in db.sql
	assert order.index("array_position(CAST(:para_ids") < order.index("c.date DESC")
	assert "officer ignored" not in db.sql


def test_case_search_keeps_word_count_fallback_without_the_index(monkeypatch):
	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: None)
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query="officer ignored my medical evidence")
	assert "para_ids" not in db.params and ":sentence_word_0" in db.sql


def test_citation_file_number_and_operator_queries_never_touch_the_paragraph_index(monkeypatch):
	def boom(db):
		raise AssertionError("paragraph index should not be consulted")

	monkeypatch.setattr(paragraph_search, "_index_ready", boom)
	for query in ["2019 SCC 65", "IMM-3433-17", '"officer ignored my medical evidence"', "fairness AND delay"]:
		analytics_service.fetch_analytics_search_cases(AnalyticsDB(), query=query)


def test_full_text_box_with_paragraph_hits_skips_the_whole_text_scan(monkeypatch):
	hits = [{"case_id": 7, "score": 2.0, "paragraphs": 3, "best_chunk_id": 70}]
	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: hits)
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query="officer ignored my medical evidence", search_full_text=True)
	where = db.sql.split("WHERE TRUE", 1)[1].split("ORDER BY", 1)[0]
	assert "c.full_text ILIKE" not in where and "c.summary ILIKE" not in where
	assert "c.id = ANY(CAST(:para_ids AS integer[]))" in where


def test_full_text_box_without_paragraph_hits_keeps_the_scan_with_a_timeout(monkeypatch):
	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: None)
	statements = []

	class TimedDB(AnalyticsDB):
		def execute(self, statement, params=None):
			statements.append(str(statement))
			return super().execute(statement, params)

	db = TimedDB()
	analytics_service.fetch_analytics_search_cases(db, query="officer ignored my medical evidence", search_full_text=True)
	assert "c.full_text ILIKE" in db.sql
	assert any(sql.startswith("SET LOCAL statement_timeout") for sql in statements)


def test_phrase_search_ranks_cases_by_best_paragraph():
	db = FakeDB([[row(4, 0.9, 12, 40), row(2, 0.3, 1, 21)]])
	hits = paragraph_search.search_paragraph_phrase(db, "reasonableness")
	assert [hit["case_id"] for hit in hits] == [4, 2] and hits[0]["best_chunk_id"] == 40


def test_phrase_search_distinguishes_no_match_from_unusable_index():
	assert paragraph_search.search_paragraph_phrase(FakeDB([]), "zzzzqqq") == []
	assert paragraph_search.search_paragraph_phrase(FakeDB([]), "   ") is None
	assert paragraph_search.search_paragraph_phrase(FakeDB([]), "!!!") is None

	class Broken:
		rolled_back = False

		def execute(self, *args, **kwargs):
			raise RuntimeError("relation paragraph_search does not exist")

		def rollback(self):
			self.rolled_back = True

	broken = Broken()
	assert paragraph_search.search_paragraph_phrase(broken, "asylum") is None and broken.rolled_back


def test_phrase_search_timeout_is_raised_after_rollback(monkeypatch):
	class SlowDB(FakeDB):
		def execute(self, statement, params=None):
			if params is not None and "phrase_text" in params:
				raise RuntimeError("canceling statement due to statement timeout")
			return super().execute(statement, params)

	db = SlowDB([])
	with pytest.raises(paragraph_search.ParagraphSearchTimeout):
		paragraph_search.search_paragraph_phrase(db, "asylum", timeout_ms=5000)
	assert db.rolled_back


def test_full_text_box_on_a_short_query_uses_the_paragraph_index_not_the_text_scan(monkeypatch):
	hits = [{"case_id": 7, "score": 2.0, "paragraphs": 3, "best_chunk_id": 70}]
	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: None)
	monkeypatch.setattr(analytics_service, "search_paragraph_phrase", lambda db, query, timeout_ms=None: hits)
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query="reasonableness", search_full_text=True)
	where = db.sql.split("WHERE TRUE", 1)[1].split("ORDER BY", 1)[0]
	assert db.params["para_ids"] == [7]
	assert "c.id = ANY(CAST(:para_ids AS integer[]))" in where and "c.full_text ILIKE" not in where


def test_full_text_box_with_an_answering_index_and_no_match_does_not_scan_full_text(monkeypatch):
	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: None)
	monkeypatch.setattr(analytics_service, "search_paragraph_phrase", lambda db, query, timeout_ms=None: [])
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query="zzzzqqq", search_full_text=True)
	where = db.sql.split("WHERE TRUE", 1)[1].split("ORDER BY", 1)[0]
	assert "c.full_text ILIKE" not in where and "c.summary ILIKE" in where


def test_phrase_search_is_not_used_without_the_full_text_box(monkeypatch):
	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: None)

	def boom(*args, **kwargs):
		raise AssertionError("the long phrase search is only for the full-text option")

	monkeypatch.setattr(analytics_service, "search_paragraph_phrase", boom)
	monkeypatch.setattr(analytics_service, "search_short_query", lambda *args: None)
	analytics_service.fetch_analytics_search_cases(AnalyticsDB(), query="reasonableness")


def test_phrase_timeout_becomes_the_same_friendly_503(monkeypatch):
	from fastapi import HTTPException

	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: None)

	def slow(db, query, timeout_ms=None):
		raise paragraph_search.ParagraphSearchTimeout("timeout")

	monkeypatch.setattr(analytics_service, "search_paragraph_phrase", slow)
	with pytest.raises(HTTPException) as error:
		analytics_service.fetch_analytics_search_cases(AnalyticsDB(), query="asylum", search_full_text=True)
	assert error.value.status_code == 503 and "too broad" in error.value.detail


def test_scan_timeout_becomes_a_friendly_503(monkeypatch):
	from fastapi import HTTPException
	from sqlalchemy.exc import OperationalError

	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: None)

	class SlowDB(AnalyticsDB):
		rolled_back = False

		def execute(self, statement, params=None):
			if params is not None and "FROM cases" in str(statement):
				raise OperationalError("SELECT", {}, Exception("canceling statement due to statement timeout"))
			return super().execute(statement, params)

		def rollback(self):
			self.rolled_back = True

	db = SlowDB()
	try:
		analytics_service.fetch_analytics_search_cases(db, query="officer ignored my medical evidence", search_full_text=True)
	except HTTPException as error:
		assert error.status_code == 503 and "too broad" in error.detail and db.rolled_back
	else:
		raise AssertionError("expected a 503")


SENTENCE = "the officer ignored medical evidence about the applicant's child and refused humanitarian and compassionate relief"


def test_a_sentence_with_lowercase_and_is_a_plain_sentence_not_an_all_words_operator_query(monkeypatch):
	hits = [{"case_id": 7, "score": 2.0, "paragraphs": 3, "best_chunk_id": 70}]
	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: hits)
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query=SENTENCE, search_full_text=True)
	where = db.sql.split("WHERE TRUE", 1)[1].split("ORDER BY", 1)[0]
	assert "c.id = ANY(CAST(:para_ids AS integer[]))" in where
	assert "c.full_text ILIKE" not in where


def test_a_sentence_without_paragraph_hits_matches_most_words_not_all(monkeypatch):
	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: None)
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query=SENTENCE, search_full_text=True)
	assert "sentence_word_0" in db.sql and ">=" in db.sql


def test_capital_operators_quotes_filters_and_minus_still_use_operator_search(monkeypatch):
	monkeypatch.setattr(analytics_service, "search_paragraph_cases", lambda db, query, *courts: None)
	for query in ["officer fairness AND delay procedural", '"officer ignored" medical evidence child',
			"court:FC officer ignored medical evidence", "officer ignored medical evidence -costs", "damages AND liability"]:
		db = AnalyticsDB()
		analytics_service.fetch_analytics_search_cases(db, query=query)
		assert "sentence_word_0" not in db.sql, query


def test_court_filter_is_applied_inside_the_ranking_query():
	reset_cache()
	seen = []

	class CourtDB(FakeDB):
		def execute(self, statement, params=None):
			if params is not None:
				seen.append((str(statement), params))
			return super().execute(statement, params)

	db = CourtDB([[row(1, 1.0, 25, 7)]])
	hits = search_paragraph_cases(db, "officer ignored my medical evidence", courts=["RAD", "Refugee Appeal Division"])
	assert hits and hits[0]["case_id"] == 1
	sql, params = seen[0]
	assert params["courts"] == ["rad", "refugee appeal division"] and "ANY(:courts)" in sql
	assert "ANY(:courts)" not in str(paragraph_search._RANKED_SQL)


class _PhraseDB:
	"""Fake session: the exact phrase query times out when `full_times_out`; records each statement."""

	def __init__(self, full_times_out=False):
		self.full_times_out, self.calls, self.rollbacks = full_times_out, [], 0

	def execute(self, statement, params=None):
		sql = " ".join(str(statement).split())
		self.calls.append(sql)
		if "to_regclass" in sql:
			return type("R", (), {"scalar": lambda self: True})()
		if "WITH q AS" in sql and "LIMIT :sample_limit" not in sql and self.full_times_out:
			raise RuntimeError("canceling statement due to statement timeout")
		row = dict(case_id=3, best_score=1.0, paragraphs=12, best_chunk_id=99)
		return type("R", (), {"mappings": lambda self: self, "all": lambda self: [row]})()

	def rollback(self):
		self.rollbacks += 1


def test_phrase_search_counts_paragraphs_per_case_without_ranking_every_match():
	from backend import paragraph_search

	paragraph_search._TABLE_CACHE.update(checked=0.0, ready=False)
	paragraph_search.clear_phrase_cache()
	db = _PhraseDB()
	hits = paragraph_search.search_paragraph_phrase(db, "reasonableness", timeout_ms=20000)
	assert hits == [dict(case_id=3, score=1.0, paragraphs=12, best_chunk_id=99, sampled=False)]
	sql = [call for call in db.calls if "WITH q AS" in call][0]
	assert "matches AS MATERIALIZED" in sql and sql.index("GROUP BY case_id") < sql.index("ts_rank_cd")
	assert "LIMIT :sample_limit" not in sql and "ORDER BY score DESC LIMIT" not in sql


def test_phrase_search_reads_a_bounded_sample_when_the_exact_count_times_out():
	from backend import paragraph_search

	paragraph_search._TABLE_CACHE.update(checked=0.0, ready=False)
	paragraph_search.clear_phrase_cache()
	db = _PhraseDB(full_times_out=True)
	hits = paragraph_search.search_paragraph_phrase(db, "reasonableness", timeout_ms=20000)
	assert hits[0]["sampled"] is True and db.rollbacks == 1
	assert any("LIMIT :sample_limit" in call for call in db.calls)
	timeouts = [call for call in db.calls if "SET LOCAL statement_timeout" in call]
	assert timeouts == ["SET LOCAL statement_timeout = 6000", "SET LOCAL statement_timeout = 20000"]


def test_phrase_answers_are_kept_so_a_repeat_search_gives_the_same_sample():
	from backend import paragraph_search

	paragraph_search._TABLE_CACHE.update(checked=0.0, ready=False)
	paragraph_search.clear_phrase_cache()
	db = _PhraseDB(full_times_out=True)
	first = paragraph_search.search_paragraph_phrase(db, "Reasonableness", timeout_ms=20000)
	calls = len(db.calls)
	assert paragraph_search.search_paragraph_phrase(db, "reasonableness", timeout_ms=20000) == first
	assert len(db.calls) == calls


def test_a_sampled_phrase_answer_is_kept_for_minutes_not_an_hour():
	from backend import paragraph_search

	paragraph_search._TABLE_CACHE.update(checked=0.0, ready=False)
	paragraph_search.clear_phrase_cache()
	db = _PhraseDB(full_times_out=True)
	paragraph_search.search_paragraph_phrase(db, "reasonableness", timeout_ms=20000)
	calls = len(db.calls)
	stamp, hits, sampled = paragraph_search._PHRASE_CACHE["reasonableness"]
	assert sampled is True
	# Ten minutes later the sample is looked up again; an exact answer would still be served.
	paragraph_search._PHRASE_CACHE["reasonableness"] = (stamp - 600, hits, sampled)
	paragraph_search.search_paragraph_phrase(db, "reasonableness", timeout_ms=20000)
	assert len(db.calls) > calls
	paragraph_search.clear_phrase_cache()
	exact = _PhraseDB()
	paragraph_search.search_paragraph_phrase(exact, "reasonableness", timeout_ms=20000)
	calls = len(exact.calls)
	stamp, hits, sampled = paragraph_search._PHRASE_CACHE["reasonableness"]
	paragraph_search._PHRASE_CACHE["reasonableness"] = (stamp - 600, hits, sampled)
	paragraph_search.search_paragraph_phrase(exact, "reasonableness", timeout_ms=20000)
	assert len(exact.calls) == calls


HITS = [{"case_id": 7, "score": 2.0, "paragraphs": 30, "best_chunk_id": 70}, {"case_id": 3, "score": 1.0, "paragraphs": 2, "best_chunk_id": 30}]


class ProbedDB(AnalyticsDB):
	"""Answers "is anything named like this, or tagged with it?" and keeps the page statement apart."""

	named = tagged = False
	page_sql = probe_sql = ""

	def execute(self, statement, params):
		self.statement = str(statement)
		if self.statement.startswith("SELECT (SELECT count"):
			self.probe_sql = self.statement
		if "LIMIT :limit" in self.statement:
			self.page_sql = self.statement
		return super().execute(statement, params)

	def all(self):
		if self.statement.startswith("SELECT (SELECT count"):
			return [dict(named=self.named, tagged=self.tagged)]
		return super().all()


@pytest.mark.parametrize("query", ["duty of fairness", "humanitarian and compassionate", "delay", "removal order"])
def test_a_short_topic_reads_the_decisions_text_and_ranks_by_it(monkeypatch, query):
	asked = []
	monkeypatch.setattr(analytics_service, "search_short_query", lambda db, text, timeout, courts: asked.append((text, courts)) or HITS)
	db = ProbedDB()
	result = analytics_service.fetch_analytics_search_cases(db, query=query)
	assert asked == [(query, ["fc", "fca", "scc"])]
	assert db.params["para_ids"] == [7, 3] and result["matched_in"] == "text"
	# no name tier: nothing is named like the query
	assert db.page_sql.split("ORDER BY", 1)[1].lstrip().startswith("array_position(CAST(:para_ids")
	assert result["query_echo"] == f"search: {query}"


@pytest.mark.parametrize(("named", "tagged"), [(True, False), (False, True), (True, True)])
def test_a_short_query_that_is_a_name_or_tag_keeps_those_results(monkeypatch, named, tagged):
	monkeypatch.setattr(analytics_service, "search_short_query", lambda *args: pytest.fail("the text is not read for a case name or a tag"))
	db = ProbedDB()
	db.named, db.tagged = named, tagged
	assert analytics_service.fetch_analytics_search_cases(db, query="Vavilov")["matched_in"] is None
	order = db.page_sql.split("ORDER BY", 1)[1].lstrip()
	assert order.startswith("CASE WHEN") if named else order.startswith("COALESCE(cm.in_degree, 0) DESC")


def test_a_very_short_word_must_stand_alone_in_a_case_name():
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query="IFA")
	assert db.params["query_word"] == r"\mIFA\M" and "c.title ~* :query_word" in db.sql and ":query_folded " not in db.sql
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query="IFA", names_only=True)
	assert "query_word" not in db.params  # half-typed names still match under the search box


def test_suggestions_under_the_search_box_never_read_the_text(monkeypatch):
	for name in ("search_short_query", "search_paragraph_cases", "search_paragraph_phrase"):
		monkeypatch.setattr(analytics_service, name, lambda *args, **kwargs: pytest.fail("suggestions are names and citations only"))
	db = AnalyticsDB()
	for query in ("duty of fair", "officer ignored my medical evidence"):
		analytics_service.fetch_analytics_search_cases(db, query=query, names_only=True)
	assert "case_tags" not in db.sql


def test_two_words_that_are_rare_as_a_phrase_also_match_apart(monkeypatch):
	calls = []
	monkeypatch.setattr(paragraph_search, "search_paragraph_phrase", lambda *a, **k: [dict(case_id=3, paragraphs=1)])
	monkeypatch.setattr(paragraph_search, "search_paragraph_cases", lambda db, query, courts, min_words: calls.append(min_words) or [dict(case_id=3, paragraphs=1), dict(case_id=9, paragraphs=4)])
	assert [hit["case_id"] for hit in paragraph_search.search_short_query(None, "torture risk", 1000)] == [3, 9]
	assert calls == [2]
	assert [hit["case_id"] for hit in paragraph_search.search_short_query(None, "torture", 1000)] == [3] and calls == [2]


def test_a_mistyped_name_is_corrected_and_the_page_says_so(monkeypatch):
	class NamesDB(ProbedDB):
		cited = 8000

		def all(self):
			if self.statement.startswith("SELECT c.title"):
				return [("Canada (Minister of Citizenship and Immigration) v. Vavilov",), ("Kabala v. Canada",)]
			if self.statement.startswith("SELECT count(*) AS n"):
				return [dict(n=1, cited=self.cited)]
			return super().all()

	monkeypatch.setattr(analytics_service, "_CASE_NAME_CACHE", {"at": 0.0, "words": {}})
	monkeypatch.setattr(analytics_service, "search_short_query", lambda *args: HITS[:1])
	result = analytics_service.fetch_analytics_search_cases(NamesDB(), query="vavlov")
	assert "\u201cvavlov\u201d" in result["notice"] and "\u201cvavilov\u201d" in result["notice"]
	assert result["results"]
	# A real word that is one letter from a little-cited name stays as typed.
	NamesDB.cited = 1
	result = analytics_service.fetch_analytics_search_cases(NamesDB(), query="kafala")
	assert result["notice"] is None and result["matched_in"] == "text"


LIMIT_SQL = "WHERE TRUE AND c.court IN ('FC', 'FCA', 'SCC')"


@pytest.mark.parametrize("query", ["", "Baker", "IMM-3433-17"])
def test_search_covers_the_three_courts_unless_a_court_is_picked(query):
	db = AnalyticsDB()
	analytics_service.fetch_analytics_search_cases(db, query=query, include_facets=False)
	assert LIMIT_SQL in db.sql
	for picked in ({"court": "RPD"}, {"court": "FC,RAD"}, {"query": "court:RPD"}, {"cites_case_id": 5}, {"cohort_ids": [1, 2]}):
		db = AnalyticsDB()
		analytics_service.fetch_analytics_search_cases(db, **{"query": query, "include_facets": False, **picked})
		assert LIMIT_SQL not in db.sql


def test_a_picked_tribunal_is_searched_by_name_and_by_text(monkeypatch):
	asked = []
	monkeypatch.setattr(analytics_service, "search_short_query", lambda db, text, timeout, courts: asked.append(courts) or HITS)
	db = ProbedDB()
	result = analytics_service.fetch_analytics_search_cases(db, query="duty of fairness", court="RPD")
	assert asked == [["rpd"]] and result["results"] and db.params["court_0"] == "%RPD%"
	assert "c.court IN ('RPD')" in db.probe_sql and "'SCC'" not in db.probe_sql + db.page_sql
	# a court typed another way still works; the court filter alone narrows it
	assert analytics_service._search_courts(["Refugee"]) == (None, "TRUE")


def test_phrase_search_applies_the_court_filter_before_the_cut_and_keeps_answers_apart():
	paragraph_search.clear_phrase_cache()
	db = _PhraseDB()
	paragraph_search._TABLE_CACHE.update(checked=0.0, ready=False)
	paragraph_search.search_paragraph_phrase(db, "delay", timeout_ms=20000, courts=["FC"])
	paragraph_search.search_paragraph_phrase(db, "delay", timeout_ms=20000)
	limited, every = [call for call in db.calls if "WITH q AS" in call]
	assert limited.index("lower(c.court) = ANY(:courts)") < limited.index("LIMIT :max_cases") and ":courts" not in every
