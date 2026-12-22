"""Plain-language search over the paragraph keyword index (table paragraph_search); no model or AI call.

The index is built outside the app (scripts or a one-off SQL file) so the search degrades safely: when the table
is missing or empty, `search_paragraph_cases` returns None and the caller keeps the older matching.
A query becomes one slot per content word (the word or any of its curated synonyms). Cases are looked up
from strict to loose: all slots, then all but one, then all but two, stopping once enough paragraphs match.
Paragraphs are ranked by tsvector proximity, with a bonus when the exact phrase appears, and rolled up per case.
"""

from __future__ import annotations

import itertools
import os
import re
import time
from typing import Any

from sqlalchemy import text as sql_text

from .search_matching import SENTENCE_MIN_WORDS, content_words, sentence_words
from .search_thesaurus import synonyms_for

TS_CONFIG = "english"
MIN_PARAGRAPHS = 20  # stop loosening once this many paragraphs match
MAX_PARAGRAPHS = 2000  # ranked paragraphs kept per search
MAX_CASES = 300
MAX_LOOSEN = 2
_TABLE_CACHE: dict[str, float | bool] = {"checked": 0.0, "ready": False}
_TABLE_TTL_SECONDS = 60.0


def _enabled() -> bool:
	return os.getenv("ILIT_PARAGRAPH_SEARCH", "1").strip().lower() not in {"0", "false", "no", "off"}


def _term(phrase: str) -> str:
	tokens = re.findall(r"[a-z0-9]+", phrase.lower())
	tokens = [token for token in tokens if len(token) > 1]
	if not tokens:
		return ""
	if len(tokens) == 1:
		return tokens[0]
	return "(" + " <-> ".join(tokens) + ")"


def query_slots(query: str, min_words: int = SENTENCE_MIN_WORDS) -> list[str]:
	"""One OR-group string per content word: the word plus its synonyms."""
	slots: list[str] = []
	for word in sentence_words(query, min_words):
		terms = [_term(word)] + [_term(synonym) for synonym in synonyms_for(word)]
		unique = list(dict.fromkeys(term for term in terms if term))
		if unique:
			slots.append("(" + " | ".join(unique) + ")")
	return slots


def tier_queries(slots: list[str]) -> list[str]:
	"""tsquery strings from strict (all slots) to loose (all but MAX_LOOSEN)."""
	count = len(slots)
	tiers = []
	for missing in range(0, MAX_LOOSEN + 1):
		keep = count - missing
		if keep < 2:
			break
		combos = itertools.combinations(slots, keep)
		tiers.append(" | ".join("(" + " & ".join(combo) + ")" for combo in combos))
	return tiers


def _index_ready(db: Any) -> bool:
	now = time.monotonic()
	if now - float(_TABLE_CACHE["checked"]) < _TABLE_TTL_SECONDS and _TABLE_CACHE["checked"]:
		return bool(_TABLE_CACHE["ready"])
	try:
		ready = bool(
			db.execute(
				sql_text(
					"SELECT to_regclass('public.paragraph_search') IS NOT NULL "
					"AND EXISTS (SELECT 1 FROM paragraph_search LIMIT 1)"
				)
			).scalar()
		)
	except Exception:
		_rollback(db)
		ready = False
	_TABLE_CACHE.update(checked=now, ready=ready)
	return ready


def _rollback(db: Any) -> None:
	try:
		db.rollback()
	except Exception:
		pass


def _ranked_sql(restrict_courts: bool):
	"""The ranking query; with restrict_courts the court filter is applied before the paragraph cut-off."""
	court_join = "JOIN cases c ON c.id = p.case_id AND lower(c.court) = ANY(:courts)" if restrict_courts else ""
	return sql_text(
		f"""
	WITH q AS (
		SELECT to_tsquery('{TS_CONFIG}', :match_query) AS match_q,
		       to_tsquery('{TS_CONFIG}', :rank_query) AS rank_q,
		       phraseto_tsquery('{TS_CONFIG}', :phrase_text) AS phrase_q
	), hits AS (
		SELECT p.chunk_id, p.case_id,
		       ts_rank_cd(p.tsv, q.rank_q, 32)
		       + CASE WHEN p.tsv @@ q.phrase_q THEN 1.0 ELSE 0.0 END AS score
		FROM paragraph_search p {court_join}, q
		WHERE p.tsv @@ q.match_q
		ORDER BY score DESC
		LIMIT :max_paragraphs
	)
	SELECT case_id,
	       max(score) AS best_score,
	       count(*) AS paragraphs,
	       (array_agg(chunk_id ORDER BY score DESC))[1] AS best_chunk_id
	FROM hits
	GROUP BY case_id
	ORDER BY max(score) + 0.05 * least(count(*), 10) DESC, case_id DESC
	LIMIT :max_cases
	"""
	)


_RANKED_SQL = _ranked_sql(False)
_RANKED_COURT_SQL = _ranked_sql(True)

# A very common word ("reasonableness") matches hundreds of thousands of paragraphs. Ranking every one of them with
# ts_rank_cd and sorting took over 20 s, so cases are first chosen by how many paragraphs match (no ranking), and
# only the paragraphs of those cases are ranked to pick each case's best paragraph. If even that is too slow, the
# same query reads only the first PHRASE_SAMPLE_LIMIT matching paragraphs (a sample, and the caller says so).
PHRASE_FULL_TIMEOUT_MS = 6000
PHRASE_SAMPLE_LIMIT = 40000


def _phrase_sql(sampled: bool, restrict_courts: bool = False):
	limit_sql = "LIMIT :sample_limit" if sampled else ""
	court_join = "JOIN cases c ON c.id = m.case_id AND lower(c.court) = ANY(:courts)" if restrict_courts else ""
	return sql_text(
		f"""
	WITH q AS (SELECT phraseto_tsquery('{TS_CONFIG}', :phrase_text) AS phrase_q),
	matches AS MATERIALIZED (
		SELECT p.chunk_id, p.case_id
		FROM paragraph_search p, q
		WHERE p.tsv @@ q.phrase_q
		{limit_sql}
	), top_cases AS (
		SELECT case_id, count(*) AS paragraphs
		FROM matches m {court_join}
		GROUP BY case_id
		ORDER BY count(*) DESC, case_id DESC
		LIMIT :max_cases
	), scored AS (
		SELECT m.chunk_id, m.case_id, tc.paragraphs, ts_rank_cd(p.tsv, q.phrase_q, 32) AS score
		FROM matches m
		JOIN top_cases tc ON tc.case_id = m.case_id
		JOIN paragraph_search p ON p.chunk_id = m.chunk_id, q
	)
	SELECT case_id,
	       max(score) AS best_score,
	       max(paragraphs) AS paragraphs,
	       (array_agg(chunk_id ORDER BY score DESC))[1] AS best_chunk_id
	FROM scored
	GROUP BY case_id
	ORDER BY max(paragraphs) DESC, max(score) DESC, case_id DESC
	"""
	)


_PHRASE_SQL = _phrase_sql(False)
_PHRASE_SAMPLE_SQL = _phrase_sql(True)
_PHRASE_COURT_SQL = _phrase_sql(False, True)
_PHRASE_SAMPLE_COURT_SQL = _phrase_sql(True, True)


_PHRASE_CACHE: dict[str, tuple[float, list[dict[str, Any]], bool]] = {}
_PHRASE_CACHE_TTL_SECONDS = 3600
_PHRASE_SAMPLE_TTL_SECONDS = 300  # a sampled answer is a stopgap; look for an exact count again soon
_PHRASE_CACHE_MAX = 200


def clear_phrase_cache() -> None:
	_PHRASE_CACHE.clear()


class ParagraphSearchTimeout(Exception):
	"""The phrase lookup ran past its time limit (a very common word)."""


def _is_timeout(error: Exception) -> bool:
	return "statement timeout" in str(error).lower() or "canceling statement" in str(error).lower()


def search_paragraph_phrase(
	db: Any, query: str, timeout_ms: int | None = None, courts: list[str] | None = None, full_timeout_ms: int = PHRASE_FULL_TIMEOUT_MS
) -> list[dict[str, Any]] | None:
	"""Cases whose paragraphs contain the typed words as a phrase (stemmed), best paragraph first.

	Used by the full-text option for queries too short for `search_paragraph_cases`. It replaces a scan of every
	decision's full text. Returns None when the index is unusable (caller keeps the older scan), [] when it is
	usable and nothing matches, and raises ParagraphSearchTimeout when `timeout_ms` is exceeded. `courts` (lower-case
	names as stored in cases.court) keeps only those courts before the cut to the first cases."""
	if not _enabled():
		return None
	phrase = " ".join(str(query or "").split())
	if not re.search(r"[A-Za-z0-9]", phrase) or not _index_ready(db):
		return None
	# The same word is searched again and again (and a sample must not change between two searches): keep each answer an hour.
	cache_key = "|".join([phrase.casefold(), *sorted(courts or [])])
	cached = _PHRASE_CACHE.get(cache_key)
	if cached:
		ttl = _PHRASE_SAMPLE_TTL_SECONDS if cached[2] else _PHRASE_CACHE_TTL_SECONDS
		if time.monotonic() - cached[0] < ttl:
			return cached[1]
	params = {"phrase_text": phrase, "max_cases": MAX_CASES, "sample_limit": PHRASE_SAMPLE_LIMIT}
	if courts:
		params["courts"] = [court.lower() for court in courts]

	def run(statement, limit_ms):
		if limit_ms:
			db.execute(sql_text(f"SET LOCAL statement_timeout = {int(limit_ms)}"), {})
		return list(db.execute(statement, params).mappings().all())

	sampled = False
	try:
		try:
			rows = run(_PHRASE_COURT_SQL if courts else _PHRASE_SQL, min(timeout_ms, full_timeout_ms) if timeout_ms else None)
		except Exception as error:
			if not _is_timeout(error):
				raise
			# Too many matches to count exactly: read a bounded sample of them instead of failing.
			_rollback(db)
			sampled = True
			rows = run(_PHRASE_SAMPLE_COURT_SQL if courts else _PHRASE_SAMPLE_SQL, timeout_ms)
	except Exception as error:
		_rollback(db)
		if _is_timeout(error):
			raise ParagraphSearchTimeout(str(error)) from error
		return None
	hits = [
		{
			"case_id": int(row["case_id"]),
			"score": float(row["best_score"]),
			"paragraphs": int(row["paragraphs"]),
			"best_chunk_id": int(row["best_chunk_id"]),
			"sampled": sampled,
		}
		for row in rows
	]
	if len(_PHRASE_CACHE) >= _PHRASE_CACHE_MAX:
		_PHRASE_CACHE.clear()
	_PHRASE_CACHE[cache_key] = (time.monotonic(), hits, sampled)
	return hits


SHORT_PHRASE_FULL_TIMEOUT_MS = 3500  # the everyday search box waits less for an exact count than the full-text option


def search_short_query(db: Any, query: str, timeout_ms: int, courts: list[str] | None = None) -> list[dict[str, Any]] | None:
	"""Decisions for a topic of one or two content words ("duty of fairness", "removal order", "delay").

	The words as a phrase come first. When few paragraphs hold the phrase and there are two words, decisions with both
	words in one paragraph follow, so "torture risk" also finds "risk of torture". None when the index is unusable."""
	hits = search_paragraph_phrase(db, query, timeout_ms=timeout_ms, courts=courts, full_timeout_ms=SHORT_PHRASE_FULL_TIMEOUT_MS)
	if hits is None or sum(hit["paragraphs"] for hit in hits) >= MIN_PARAGRAPHS or len(content_words(query)) < 2:
		return hits
	seen = {hit["case_id"] for hit in hits}
	return hits + [hit for hit in search_paragraph_cases(db, query, courts, min_words=2) or [] if hit["case_id"] not in seen]


def search_paragraph_cases(
	db: Any, query: str, courts: list[str] | None = None, min_words: int = SENTENCE_MIN_WORDS
) -> list[dict[str, Any]] | None:
	"""Cases ranked by their best paragraph; None when the index or query is unusable (use older matching).

	`courts` (lower-case names as stored in cases.court) keeps only those courts before the paragraph cut-off, so a
	small court is not crowded out of the top results by larger ones."""
	if not _enabled():
		return None
	slots = query_slots(query, min_words)
	if len(slots) < 2:
		return None
	if not _index_ready(db):
		return None
	rank_query = " | ".join(slots)
	rows: list[Any] = []
	try:
		for match_query in tier_queries(slots):
			params = {
				"match_query": match_query,
				"rank_query": rank_query,
				"phrase_text": " ".join(query.split()),
				"max_paragraphs": MAX_PARAGRAPHS,
				"max_cases": MAX_CASES,
			}
			if courts:
				params["courts"] = [court.lower() for court in courts]
			result = db.execute(_RANKED_COURT_SQL if courts else _RANKED_SQL, params)
			rows = list(result.mappings().all())
			if sum(int(row["paragraphs"]) for row in rows) >= MIN_PARAGRAPHS:
				break
	except Exception:
		_rollback(db)
		return None
	return [
		{
			"case_id": int(row["case_id"]),
			"score": float(row["best_score"]),
			"paragraphs": int(row["paragraphs"]),
			"best_chunk_id": int(row["best_chunk_id"]),
		}
		for row in rows
	] or None
