"""Analytics, judge profile, and Federal Court activity service for AI CaseLibrary.

Owns SQL aggregation queries for judge outcomes, yearly trends, data explorer cross-tabulations,
judge profile resolution and filtering, and Federal Court activity timelines.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from types import SimpleNamespace
from collections import Counter, OrderedDict
from functools import partial
from threading import RLock
from typing import Any, Callable, Optional

import httpx
import numpy as np
from fastapi import HTTPException, status
from sqlalchemy import bindparam, case, func, or_, select, text as sql_text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from fc_ingest.document_scraper import _JUDGE_JUNK_PATTERN
from scripts.fetch_fc_procedural_history import HEADERS, process_imm, upsert_result
from .database import (
	Case,
	CaseChunk,
	CaseChunkEmbedding,
	CaseJudgeProfile,
	CaseSource,
	CaseTag,
	Citation,
	CitationMetrics,
	FCActivityCase,
	FCActivityClassification,
	FCActivityDocument,
	FCProceduralHistory,
	IngestionRun,
	JudgeProfile,
	StatuteReference,
)
from .fc_activity_insights import fetch_fc_activity_judges
from .judge_aliases import alias_map, member_ids
from .judge_fc_activity import combine_rows, match_fc_rows
from .judge_normalization import best_display_name, is_panel_string
from .judge_issue_record import (
	_FEDERAL_COURT_NAMES,
	_ISSUE_OUTCOME_CATEGORIES,
	_JUDGE_ISSUE_MINIMUM_DECISIONS,
	_issue_outcome_category,
	_issue_outcome_summary,
	_stored_issue_labels,
	case_is_not_immigration,
	fetch_judge_profile_issues,
	flagged_not_immigration_ids,
)
from . import decision_results, filter_index, ranked_search, v3_read
from .legal_tagger_v3 import ACTIVE_TAG_TAXONOMY_VERSION
from .case_types.display import case_type_payload
from .case_types.taxonomy import TAXONOMY_VERSION, TYPES_BY_KEY
from .paragraph_search import MAX_CASES, ParagraphSearchTimeout, search_paragraph_cases, search_paragraph_phrase, search_short_query
from .search_matching import (
	FOLDED_TITLE_SQL,
	READER_JSON,
	SENTENCE_MIN_WORDS,
	content_words,
	docket_query,
	english_citation,
	fold_accents,
	identity_sql,
	loose_title_pattern,
	matched_on_sql,
	nearest_name,
	normalized_tokens,
	sentence_hits_sql,
	split_law,
	split_year_hint,
	stored_french_citation,
	tidy_citation,
)
from .decision_dates import shown_date
from .query_syntax import OUTCOME_ALLOWLIST, parse_query
from .ingest_v2.constitution import CHARTER_LAW_ID
from .instrument_resolver import resolve_instrument_key
from .statutes import LEGISLATION_REGISTRY

FC_ACTIVITY_DISPLAY_START_YEAR = 2003

# Set ANALYTICS_CACHE_TTL_SECONDS to a positive number of seconds to configure
# freshness, or to 0 (or less) to disable the cache. No dotenv file is read.
ANALYTICS_CACHE_TTL_ENV = "ANALYTICS_CACHE_TTL_SECONDS"


def _configured_analytics_cache_ttl() -> int:
	return int(os.environ.get(ANALYTICS_CACHE_TTL_ENV, "600"))


class TTLCache:
	"""In-process time-to-live cache for analytics endpoints."""

	def __init__(
		self,
		ttl_seconds: int | None = None,
		enabled: bool = True,
		clock: Optional[Callable[[], float]] = None,
		max_entries: int = 128,
	):
		"""Initialize cache.

		Args:
			ttl_seconds: Time-to-live in seconds (default 600; env-configurable)
			enabled: Whether caching is enabled (default True)
			clock: Optional clock function for testing (default: time.monotonic)
			max_entries: Maximum number of parameterized results retained.
		"""
		self.ttl_seconds = ttl_seconds if ttl_seconds is not None else _configured_analytics_cache_ttl()
		self.enabled = enabled and self.ttl_seconds > 0
		self.clock = clock or time.monotonic
		self.max_entries = max(1, max_entries)
		self._cache: OrderedDict[str, tuple[Any, float]] = OrderedDict()
		self._lock = RLock()

	def _make_key(self, endpoint: str, **params: Any) -> str:
		"""Create a deterministic key from the endpoint and every parsed parameter."""
		key_str = f"{endpoint}:{json.dumps(params, sort_keys=True, separators=(',', ':'), default=str)}"
		return hashlib.sha256(key_str.encode()).hexdigest()

	def get(self, endpoint: str, **params: Any) -> tuple[Any, bool]:
		"""Get cached value if present and not expired.

		Returns:
			Tuple of (value, was_hit) where was_hit is True if cache was hit
		"""
		if not self.enabled:
			return None, False

		key = self._make_key(endpoint, **params)
		with self._lock:
			entry = self._cache.get(key)
			if entry is None:
				return None, False

			value, timestamp = entry
			if self.clock() - timestamp >= self.ttl_seconds:
				del self._cache[key]
				return None, False

			self._cache.move_to_end(key)
			return value, True

	def set(self, endpoint: str, value: Any, **params: Any) -> None:
		"""Set cached value (only if enabled)."""
		if not self.enabled:
			return

		key = self._make_key(endpoint, **params)
		with self._lock:
			self._cache[key] = (value, self.clock())
			self._cache.move_to_end(key)
			while len(self._cache) > self.max_entries:
				self._cache.popitem(last=False)

	def clear(self) -> None:
		"""Clear all cached entries (used by tests and administrative maintenance)."""
		with self._lock:
			self._cache.clear()

	def set_enabled(self, enabled: bool) -> None:
		"""Enable or disable caching."""
		self.enabled = enabled and self.ttl_seconds > 0

	def is_enabled(self) -> bool:
		"""Check if caching is enabled."""
		return self.enabled


# Global cache instance
_analytics_cache = TTLCache()


_SLOW_RESULTS: dict[str, tuple[float, Any]] = {}
_SLOW_LOCKS: dict[str, RLock] = {}
logger = logging.getLogger(__name__)
_SLOW_REFRESHING: set[str] = set()
_SLOW_RETRY_AFTER: dict[str, float] = {}
SLOW_REFRESH_RETRY_SECONDS = 300
_SLOW_GUARD = RLock()
SLOW_RESULT_TTL_SECONDS = 3600


def cached_slow_result(key: str, build: Callable[[Any], Any], db: Any, ttl_seconds: int = SLOW_RESULT_TTL_SECONDS) -> Any:
	"""Whole-library aggregates (13 to 50 s on the live data) are built once an hour; visitors in between get the stored copy.

	Each page has its own lock, so one slow build never holds up another page. Once a copy exists, an expired one is
	still served at once while a background thread builds the next (its own database session). Only the very first
	visit after a restart waits for the build. Follows the analytics cache switch, so tests and an
	ANALYTICS_CACHE_TTL_SECONDS of 0 still compute every time."""
	if not _analytics_cache.enabled:
		return build(db)
	with _SLOW_GUARD:
		lock = _SLOW_LOCKS.setdefault(key, RLock())
		entry = _SLOW_RESULTS.get(key)
	if entry and time.monotonic() - entry[0] < ttl_seconds:
		return entry[1]
	if entry:
		with _SLOW_GUARD:
			start = key not in _SLOW_REFRESHING and time.monotonic() >= _SLOW_RETRY_AFTER.get(key, 0.0)
			if start:
				_SLOW_REFRESHING.add(key)
		if start:
			import threading

			def refresh() -> None:
				try:
					from .database import SessionLocal

					with SessionLocal() as session:
						value = build(session)
					with _SLOW_GUARD:
						_SLOW_RESULTS[key] = (time.monotonic(), value)
						_SLOW_RETRY_AFTER.pop(key, None)
				except Exception:
					# Keep serving the old copy, but do not start another long build on every request.
					logger.exception("Background refresh of %s failed; retrying in %s s", key, SLOW_REFRESH_RETRY_SECONDS)
					with _SLOW_GUARD:
						_SLOW_RETRY_AFTER[key] = time.monotonic() + SLOW_REFRESH_RETRY_SECONDS
				finally:
					with _SLOW_GUARD:
						_SLOW_REFRESHING.discard(key)

			threading.Thread(target=refresh, daemon=True).start()
		return entry[1]
	with lock:
		entry = _SLOW_RESULTS.get(key)
		if entry and time.monotonic() - entry[0] < ttl_seconds:
			return entry[1]
		value = build(db)
		with _SLOW_GUARD:
			_SLOW_RESULTS[key] = (time.monotonic(), value)
		return value


def get_analytics_cache() -> TTLCache:
	"""Get the global analytics cache instance."""
	return _analytics_cache


def clear_analytics_cache() -> None:
	"""Clear entire analytics cache.

	For testing and admin purposes. Clears all cached entries.
	"""
	_SLOW_RESULTS.clear()
	_SLOW_RETRY_AFTER.clear()
	_analytics_cache.clear()


def set_analytics_cache_enabled(enabled: bool) -> None:
	"""Enable/disable analytics cache for testing."""
	_analytics_cache.set_enabled(enabled)


def get_analytics_cache_status() -> dict[str, Any]:
	"""Get cache status for debugging."""
	return {
		"enabled": _analytics_cache.enabled,
		"ttl_seconds": _analytics_cache.ttl_seconds,
		"cached_entries": len(_analytics_cache._cache),
	}


FC_CITY_PROVINCE = {
	"Calgary": "Alberta",
	"Edmonton": "Alberta",
	"Charlottetown": "Prince Edward Island",
	"Fredericton": "New Brunswick",
	"Saint John": "New Brunswick",
	"Halifax": "Nova Scotia",
	"Montréal": "Quebec",
	"Québec": "Quebec",
	"Ottawa": "Ontario",
	"Toronto": "Ontario",
	"Regina": "Saskatchewan",
	"Saskatoon": "Saskatchewan",
	"St. John's": "Newfoundland and Labrador",
	"Vancouver": "British Columbia",
	"Whitehorse": "Yukon",
	"Winnipeg": "Manitoba",
	"Yellowknife": "Northwest Territories",
}

_ANALYTICS_FIELDS = {
	"judge": ("Judge", "metadata_json->'reader_extracted'->>'judge'"),
	"court": ("Court", "court"),
	"decision_year": (
		"Decision year",
		"SUBSTRING(COALESCE(metadata_json->'reader_extracted'->>'date', '') FROM 1 FOR 4)",
	),
	"decision_outcome": (
		"Decision outcome",
		"metadata_json->'reader_extracted'->>'decision outcome'",
	),
	"government_role": (
		"Government role",
		"metadata_json->'reader_extracted'->>'government role'",
	),
	"government_outcome": (
		"Government outcome",
		"metadata_json->'reader_extracted'->>'government outcome'",
	),
}


def _topic_tag_values(query: str) -> list[str]:
	"""Stored-tag spellings (spaces and underscores) of a short plain query, or [] when it is not topic-like."""
	words = re.findall(r"[^\W_]+", query.lower())
	if not words or len(words) > 5 or len(query) > 60:
		return []
	return list(dict.fromkeys([" ".join(words), "_".join(words)]))


def _profile_reader_metadata(case: Case) -> dict[str, Any]:
	raw_metadata = case.metadata_json
	metadata: dict[str, Any] = raw_metadata if isinstance(raw_metadata, dict) else {}
	reader_value = metadata.get("reader_extracted")
	return reader_value if isinstance(reader_value, dict) else {}


def _government_party(case: Case) -> str | None:
	match = re.search(r"\bCanada\s+\(([^)]+)\)", case.title or "", flags=re.IGNORECASE)
	return " ".join(match.group(1).split()) if match else None


def _judge_outcome_counts(cases: list[Case]) -> dict[str, int | float | None]:
	counts = {"government_wins": 0, "individual_wins": 0, "unclassified": 0}
	for case in cases:
		outcome = _profile_reader_metadata(case).get("government outcome")
		if outcome == "won":
			counts["government_wins"] += 1
		elif outcome == "lost":
			counts["individual_wins"] += 1
		else:
			counts["unclassified"] += 1
	classified = counts["government_wins"] + counts["individual_wins"]
	counts["classified"] = classified
	counts["all_linked"] = len(cases)
	counts["government_win_rate"] = (
		round(counts["government_wins"] / classified * 100, 1) if classified else None
	)
	return counts


def _topic_tag_fields(query: str, params: dict[str, Any]) -> str:
	"""" OR ..." matching decisions stored with the query as an exact tag, or "" when it is not topic-like.

	A short topic phrase ("reasonableness", "duty of fairness") is rarely in a case name. Uses the tag index, no body scan and no model."""
	topic_values = _topic_tag_values(query)
	if not topic_values:
		return ""
	params["topic_tag_version"] = ACTIVE_TAG_TAXONOMY_VERSION
	names = []
	for index, value in enumerate(topic_values):
		params[f"topic_tag_{index}"] = value
		names.append(f":topic_tag_{index}")
	if v3_read.enabled():
		return (
			" OR c.id IN (SELECT x.source_case_id FROM (SELECT DISTINCT h.run_id, h.source_case_id "
			"FROM ingest_v2.tag_hits h JOIN ingest_v2.tag_topics tt ON tt.run_id = h.run_id AND tt.topic_key = h.topic_key "
			f"WHERE h.run_id IN {v3_read.FIN_TAG} "
			f"AND lower(replace(tt.name, ' ', '_')) IN ({', '.join(names)})) x "
			f"{v3_read.tag_current('x', 'ct')})"
		)
	return (
		" OR c.id IN (SELECT tq.case_id FROM case_tags tq WHERE tq.taxonomy_version = :topic_tag_version "
		f"AND tq.value IN ({', '.join(names)}))"
	)


def _analytics_case_order_sql(
	query: str,
	sort_by: str,
	*,
	minister_expression: str = "SUBSTRING(c.title FROM 'Canada [(]([^)]*)[)]')",
	search_full_text: bool = False,
	reader: str = READER_JSON,
) -> tuple[str, dict[str, Any]]:
	query = " ".join(query.split())
	params: dict[str, Any] = {}
	if query and sort_by == "relevance":
		params["query_exact"] = query
		params["query_like"] = f"%{query}%"
		params["query_exact_like"] = f"%{query}%"
		folded_title = ""
		if query.isascii():
			# "Dore" ranks "Doré" as high as the accented spelling (the filter already finds it).
			params["query_folded_like"] = f"%{fold_accents(query)}%"
			folded_title = f"WHEN {FOLDED_TITLE_SQL} LIKE :query_folded_like THEN 1000"
		ranking = f"""
			CASE
				WHEN LOWER(COALESCE(c.title, '')) LIKE LOWER(:query_exact_like) THEN 1000
				{folded_title}
				WHEN LOWER(COALESCE(c.citation, '')) LIKE LOWER(:query_exact_like) THEN 900
				WHEN LOWER(COALESCE(c.title, '')) = LOWER(:query_exact) THEN 850
				WHEN LOWER(COALESCE(c.citation, '')) = LOWER(:query_exact) THEN 800
		"""
		if search_full_text:
			ranking += """
				WHEN LOWER(COALESCE(c.full_text, '')) LIKE LOWER(:query_like) THEN 700
				WHEN LOWER(COALESCE(c.summary, '')) LIKE LOWER(:query_like) THEN 600
			"""
		ranking += """
				ELSE 0
			END DESC,
			c.date DESC NULLS LAST,
			c.id DESC
			"""
		if len(normalized_tokens(query)) < 3:
			# One or two characters match almost every title; the per-row caption regexes below would run on all of them.
			return ranking, params
		citation, party, match_params = identity_sql(query, reader)
		params.update(match_params)
		return f"CASE WHEN {citation} THEN 2 WHEN {party} THEN 1 ELSE 0 END DESC, " + ranking, params
	if sort_by == "newest":
		return ("c.date DESC NULLS LAST, c.id DESC", params)
	if sort_by == "oldest":
		return ("c.date ASC NULLS LAST, c.id ASC", params)
	if sort_by == "minister":
		return (
			f"COALESCE({minister_expression}, 'Unknown') ASC, c.date DESC NULLS LAST, c.id DESC",
			params,
		)
	return ("c.date DESC NULLS LAST, c.id DESC", params)


def fetch_outcomes_by_year(db: Session) -> list[dict[str, Any]]:
	rows = db.execute(
		sql_text(
			"""
			SELECT
				EXTRACT(YEAR FROM date)::int AS year,
				COUNT(*) FILTER (WHERE re_->>'government outcome' = 'won') AS government_wins,
				COUNT(*) FILTER (WHERE re_->>'government outcome' = 'lost') AS individual_wins,
				COUNT(*) FILTER (WHERE re_->>'decision outcome' IN ('allowed', 'granted', 'set_aside', 'remitted')) AS relief_decisions,
				COUNT(*) FILTER (WHERE re_->>'decision outcome' IN ('dismissed', 'denied', 'refused')) AS dismissed_decisions
			FROM (
				SELECT id, date, metadata_json->'reader_extracted' AS re_ FROM cases WHERE date IS NOT NULL
			) cases
			WHERE NOT EXISTS (
				SELECT 1 FROM case_type_labels ctl WHERE ctl.case_id = cases.id
				AND ctl.taxonomy_version = :case_type_version AND ctl.status = 'not_immigration'
			)
			GROUP BY year
			HAVING COUNT(*) FILTER (WHERE re_->>'government outcome' IN ('won', 'lost')) > 0
			ORDER BY year
			"""
		),
		{"case_type_version": TAXONOMY_VERSION},
	).mappings().all()
	result: list[dict[str, Any]] = []
	for row in rows:
		government_wins = int(row["government_wins"] or 0)
		individual_wins = int(row["individual_wins"] or 0)
		relief_decisions = int(row["relief_decisions"] or 0)
		dismissed_decisions = int(row["dismissed_decisions"] or 0)
		classified = government_wins + individual_wins
		result.append(
			{
				"year": int(row["year"]),
				"government_wins": government_wins,
				"individual_wins": individual_wins,
				"classified": classified,
				"relief_decisions": relief_decisions,
				"dismissed_decisions": dismissed_decisions,
				"government_win_rate": round(government_wins / classified * 100, 1),
				"individual_win_rate": round(individual_wins / classified * 100, 1),
			}
		)
	return result


def fetch_data_explorer_analytics(
	db: Session,
	*,
	group_by: str = "court",
	split_by: str = "government_outcome",
	limit: int = 50,
) -> dict[str, Any]:
	if group_by not in _ANALYTICS_FIELDS or split_by not in _ANALYTICS_FIELDS:
		raise HTTPException(
			status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported analytics field"
		)
	limit = max(1, min(limit, 100))
	group_label, group_expression = _ANALYTICS_FIELDS[group_by]
	split_label, split_expression = _ANALYTICS_FIELDS[split_by]
	query = sql_text(
		f"""
		WITH grouped AS (
			SELECT
				COALESCE(NULLIF({group_expression}, ''), 'Unknown') AS group_value,
				COALESCE(NULLIF({split_expression}, ''), 'Unknown') AS split_value,
				COUNT(*) AS decisions
			FROM cases
			GROUP BY group_value, split_value
		), totals AS (
			SELECT group_value, SUM(decisions) AS total_decisions
			FROM grouped
			GROUP BY group_value
			ORDER BY total_decisions DESC, group_value ASC
			LIMIT :limit
		)
		SELECT grouped.group_value, grouped.split_value, grouped.decisions, totals.total_decisions
		FROM grouped JOIN totals USING (group_value)
		ORDER BY totals.total_decisions DESC, grouped.group_value ASC, grouped.decisions DESC, grouped.split_value ASC
		"""
	)
	rows = db.execute(query, {"limit": limit}).mappings().all()
	groups: dict[str, dict[str, Any]] = {}
	split_values: list[str] = []
	for row in rows:
		group_value = str(row["group_value"])
		split_value = str(row["split_value"])
		if split_value not in split_values:
			split_values.append(split_value)
		group = groups.setdefault(
			group_value,
			{"value": group_value, "decisions": int(row["total_decisions"]), "breakdown": {}},
		)
		group["breakdown"][split_value] = int(row["decisions"])
	result_groups = list(groups.values())
	return {
		"fields": [{"key": key, "label": label} for key, (label, _) in _ANALYTICS_FIELDS.items()],
		"group_by": {"key": group_by, "label": group_label},
		"split_by": {"key": split_by, "label": split_label},
		"split_values": split_values,
		"groups": result_groups,
		"totals": {"decisions": sum(group["decisions"] for group in result_groups)},
	}


def _fetch_about_stats_impl(db: Session) -> dict[str, int]:
	result = _about_stats_old(db)
	if v3_read.enabled():
		# Counts of what the pipeline produces come from the v3 tables; judge, FC activity and source counts stay as they are.
		counts = v3_read.home_counts(db)
		result.update(
			cases=counts["cases"], case_chunks=counts["paragraphs"], citations=counts["citations"],
			linked_citations=counts["linked_citations"], statute_references=counts["statute_references"], case_tags=counts["tag_hits"],
		)
	return result


def _about_stats_old(db: Session) -> dict[str, int]:
	return {
		"cases": int(db.scalar(select(func.count(Case.id))) or 0),
		"case_chunks": int(db.scalar(select(func.count(CaseChunk.id))) or 0),
		"case_sources": int(db.scalar(select(func.count(CaseSource.id))) or 0),
		"ingestion_runs": int(db.scalar(select(func.count(IngestionRun.id))) or 0),
		"citations": int(db.scalar(select(func.count(Citation.id))) or 0),
		"linked_citations": int(
			db.scalar(select(func.count(Citation.id)).where(Citation.target_case_id.is_not(None)))
			or 0
		),
		"judge_profiles": int(db.scalar(select(func.count(JudgeProfile.id))) or 0),
		"case_judge_profiles": int(db.scalar(select(func.count(CaseJudgeProfile.id))) or 0),
		"citation_metrics": int(db.scalar(select(func.count(CitationMetrics.case_id))) or 0),
		"statute_references": int(db.scalar(select(func.count(StatuteReference.id))) or 0),
		"case_tags": int(
			db.scalar(
				select(func.count(CaseTag.id)).where(
					CaseTag.taxonomy_version == ACTIVE_TAG_TAXONOMY_VERSION
				)
			)
			or 0
		),
		"case_chunk_embeddings": int(db.scalar(select(func.count(CaseChunkEmbedding.id))) or 0),
		"fc_activity_cases": int(db.scalar(select(func.count(FCActivityCase.id))) or 0),
		"fc_activity_documents": int(db.scalar(select(func.count(FCActivityDocument.id))) or 0),
		"fc_procedural_history": int(db.scalar(select(func.count(FCProceduralHistory.id))) or 0),
	}


def _fetch_about_library_impl(db: Session) -> dict[str, Any]:
	"""Decisions per court with the first and last decision year, for the How it works page.

	Only records that hold decision text are counted per court; the few without text are counted apart.
	"""
	rows = db.execute(
		select(
			Case.court,
			func.count(Case.id),
			func.min(func.extract("year", Case.date)),
			func.max(func.extract("year", Case.date)),
		)
		.where(Case.full_text.is_not(None))
		.group_by(Case.court)
	).all()
	without_text = int(db.scalar(select(func.count(Case.id)).where(Case.full_text.is_(None))) or 0)
	courts = [
		{
			"court": str(court or ""),
			"decisions": int(count or 0),
			"first_year": int(first) if first is not None else None,
			"last_year": int(last) if last is not None else None,
		}
		for court, count, first, last in rows
	]
	courts.sort(key=lambda row: (-row["decisions"], row["court"]))
	# Citations found in Federal Court, Federal Court of Appeal and Supreme Court decisions only,
	# so the demo Home page matches its three-court decision count.
	citations_three_courts = int(
		db.scalar(
			select(func.count(Citation.id))
			.join(Case, Case.id == Citation.source_case_id)
			.where(Case.court.in_(("FC", "FCA", "SCC")))
		)
		or 0
	)
	return {
		"courts": courts,
		"total": sum(row["decisions"] for row in courts),
		"without_text": without_text,
		"citations_three_courts": citations_three_courts,
	}


def fetch_about_library(db: Session) -> tuple[dict[str, Any], bool]:
	"""The per-court library breakdown, counted once an hour. Returns (result, was_hit)."""
	was_hit = "about_library" in _SLOW_RESULTS
	return cached_slow_result("about_library", _fetch_about_library_impl, db), was_hit


def fetch_fc_history_imm(db: Session, imm: str) -> dict[str, Any]:
	normalized = (imm or "").strip().upper()
	if not normalized or not re.fullmatch(r"IMM-\d{1,6}-\d{2,4}", normalized, flags=re.IGNORECASE):
		raise HTTPException(
			status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
			detail="Provide an IMM number like IMM-1234-19.",
		)
	try:
		with httpx.Client(headers=HEADERS, follow_redirects=True) as client:
			result = process_imm(client, normalized)
		upsert_result(db, result)
		return result
	except Exception as exc:  # pragma: no cover - network-limited runtime path
		raise HTTPException(
			status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Could not fetch FC history: {exc}"
		)


def fetch_fc_activity_timeline(db: Session, *, city: str = "") -> dict[str, Any]:
	selected_city = city.strip()
	rows = db.execute(
		select(
			FCActivityCase.year.label("year"),
			FCActivityCase.city_filed.label("city"),
			func.count(FCActivityCase.id).label("count"),
		)
		.where(
			FCActivityCase.year.is_not(None),
			FCActivityCase.year >= FC_ACTIVITY_DISPLAY_START_YEAR,
		)
		.group_by(FCActivityCase.year, FCActivityCase.city_filed)
		.order_by(FCActivityCase.year, FCActivityCase.city_filed)
	).all()
	cities = db.scalars(
		select(FCActivityCase.city_filed)
		.where(FCActivityCase.city_filed.is_not(None), FCActivityCase.city_filed != "")
		.distinct()
		.order_by(FCActivityCase.city_filed)
	).all()
	city_counts: dict[str, dict[int, int]] = {}
	province_counts: dict[str, dict[int, int]] = {}
	total_counts: dict[int, int] = {}
	for row in rows:
		year = int(row.year)
		location = str(row.city or "Unknown")
		province = FC_CITY_PROVINCE.get(location, "Unknown")
		city_counts.setdefault(location, {})[year] = int(row.count)
		province_counts.setdefault(province, {})[year] = (
			province_counts.setdefault(province, {}).get(year, 0) + int(row.count)
		)
		total_counts[year] = total_counts.get(year, 0) + int(row.count)
	years = sorted(total_counts)

	def timeline(counts: dict[int, int]) -> list[dict[str, int]]:
		return [{"year": year, "count": counts.get(year, 0)} for year in years]

	province_rows = [
		{"province": province, "rows": timeline(province_counts[province])}
		for province in sorted(province_counts)
	]
	selected_rows = (
		timeline(city_counts.get(selected_city, {})) if selected_city else timeline(total_counts)
	)
	return {
		"city": selected_city or None,
		"cities": list(cities),
		"city_provinces": FC_CITY_PROVINCE,
		"total": (
			sum(total_counts.values())
			if not selected_city
			else sum(row["count"] for row in selected_rows)
		),
		"rows": selected_rows,
		"total_rows": timeline(total_counts),
		"province_rows": [],
	}


def fetch_fc_activity_breakdowns(
	db: Session,
	*,
	city: str = "",
	limit: int = 8,
) -> dict[str, Any]:
	"""Return bounded, structured distributions for the FC History panel."""
	selected_city = city.strip()
	chart_limit = max(1, min(limit, 12))
	filters = [FCActivityCase.year.is_not(None), FCActivityCase.year >= FC_ACTIVITY_DISPLAY_START_YEAR]
	if selected_city:
		filters.append(FCActivityCase.city_filed == selected_city)

	def distribution(column: Any) -> list[dict[str, Any]]:
		label = func.coalesce(func.nullif(column, ""), "Unknown").label("label")
		rows = db.execute(
			select(label, func.count(FCActivityCase.id).label("count"))
			.where(*filters)
			.group_by(label)
			.order_by(func.count(FCActivityCase.id).desc(), label)
			.limit(chart_limit)
		).all()
		return [{"label": str(row.label), "count": int(row.count)} for row in rows]

	return {
		"city": selected_city or None,
		"registry_locations": distribution(FCActivityCase.city_filed),
		"case_classes": distribution(FCActivityCase.case_class),
		"tracks": distribution(FCActivityCase.track),
	}


def fetch_fc_activity_flow(
	db: Session,
	*,
	city: str = "",
	source_type: str = "",
) -> dict[str, Any]:
	"""Return a live, exclusive procedural branch flow for classified activity."""
	classification = FCActivityClassification.classification_json
	direct_review = classification["challenged_decision"]["application_type"].as_string()
	leave_result = classification["leave_decision"]["result"].as_string()
	jr_result = classification["judicial_review_result"]["result"].as_string()
	lifecycle_status = classification["lifecycle_status"]["status"].as_string()
	lifecycle_kind = classification["lifecycle_status"]["status_kind"].as_string()
	branch = case(
		(direct_review == "direct_judicial_review", case(
			(jr_result == "granted", "direct_jr_granted"),
			(jr_result == "dismissed", "direct_jr_dismissed"),
			else_="direct_jr_pending",
		)),
		(leave_result == "refused", "leave_refused"),
		(leave_result == "granted", case(
			(jr_result == "granted", "leave_jr_granted"),
			(jr_result == "dismissed", "leave_jr_dismissed"),
			else_="leave_granted_pending_jr",
		)),
		(lifecycle_status.in_(("active", "abeyance")), "active"),
		(lifecycle_kind.in_(("discontinued", "withdrawn", "administratively_terminated")), "closed_before_leave"),
		else_="unresolved",
	).label("branch")
	statement = select(branch, func.count(FCActivityClassification.id).label("count")).select_from(FCActivityClassification)
	if city.strip():
		statement = statement.where(FCActivityClassification.city_filed == city.strip())
	if source_type.strip():
		statement = statement.where(FCActivityClassification.source_type == source_type.strip())
	counts = {str(row.branch): int(row.count) for row in db.execute(statement.group_by(branch)).all()}
	leaf_keys = (
		"active", "leave_refused", "leave_jr_granted", "leave_jr_dismissed",
		"leave_granted_pending_jr", "direct_jr_granted", "direct_jr_dismissed",
		"direct_jr_pending", "closed_before_leave", "unresolved",
	)
	total = sum(counts.get(key, 0) for key in leaf_keys)
	leave_granted = sum(counts.get(key, 0) for key in ("leave_jr_granted", "leave_jr_dismissed", "leave_granted_pending_jr"))
	direct_jr = sum(counts.get(key, 0) for key in ("direct_jr_granted", "direct_jr_dismissed", "direct_jr_pending"))
	nodes = [
		{"key": "total", "label": "Classified activity cases", "value": total},
		{"key": "active", "label": "Active / live", "value": counts.get("active", 0)},
		{"key": "leave_refused", "label": "Leave dismissed", "value": counts.get("leave_refused", 0)},
		{"key": "leave_granted", "label": "Leave granted", "value": leave_granted},
		{"key": "direct_jr", "label": "Direct JR", "value": direct_jr},
		{"key": "closed_before_leave", "label": "Closed before leave", "value": counts.get("closed_before_leave", 0)},
		{"key": "unresolved", "label": "Unresolved evidence", "value": counts.get("unresolved", 0)},
		{"key": "leave_jr_granted", "label": "JR granted", "value": counts.get("leave_jr_granted", 0)},
		{"key": "leave_jr_dismissed", "label": "JR dismissed", "value": counts.get("leave_jr_dismissed", 0)},
		{"key": "leave_granted_pending_jr", "label": "JR pending / not observed", "value": counts.get("leave_granted_pending_jr", 0)},
		{"key": "direct_jr_granted", "label": "JR granted", "value": counts.get("direct_jr_granted", 0)},
		{"key": "direct_jr_dismissed", "label": "JR dismissed", "value": counts.get("direct_jr_dismissed", 0)},
		{"key": "direct_jr_pending", "label": "JR pending / not observed", "value": counts.get("direct_jr_pending", 0)},
	]
	links = [
		{"source": "total", "target": key, "value": counts.get(key, 0)}
		for key in ("active", "leave_refused", "closed_before_leave", "unresolved")
	]
	links.extend(
		[
			{"source": "total", "target": "leave_granted", "value": leave_granted},
			{"source": "total", "target": "direct_jr", "value": direct_jr},
		]
	)
	links.extend(
		{"source": "leave_granted", "target": key, "value": counts.get(key, 0)}
		for key in ("leave_jr_granted", "leave_jr_dismissed", "leave_granted_pending_jr")
	)
	links.extend(
		{"source": "direct_jr", "target": key, "value": counts.get(key, 0)}
		for key in ("direct_jr_granted", "direct_jr_dismissed", "direct_jr_pending")
	)
	return {
		"city": city.strip() or None,
		"source_type": source_type.strip() or None,
		"total": total,
		"nodes": nodes,
		"links": links,
		"semantics": "exclusive_procedural_branches",
		"note": "Each case is assigned one branch using lifecycle and outcome precedence. Leave, judicial-review, and applicability fields otherwise overlap and are not represented as a cross-field Sankey.",
	}


def _fetch_fc_activity_analytics_impl(
	db: Session,
	*,
	x: str = "year",
	group_by: str = "full_history_resolution",
	year_from: int | None = None,
	year_to: int | None = None,
	city: str = "",
	source_type: str = "",
) -> dict[str, Any]:
	allowed_x = {"year", "city", "case_class", "track"}
	allowed_groups = {
		"full_history_resolution",
		"closing_status",
		"leave_context",
		"application_type",
	}
	if x not in allowed_x or group_by not in allowed_groups:
		raise HTTPException(status_code=422, detail="Unsupported FC analytics dimension")
	group_expression = (
		FCActivityClassification.classification_json["challenged_decision"][
			"application_type"
		]
		if group_by == "application_type"
		else FCActivityClassification.classification_json[group_by]["status"]
	).as_string()
	statement = select(
		FCActivityClassification.year,
		FCActivityClassification.city_filed,
		FCActivityClassification.case_class,
		FCActivityClassification.track,
		group_expression.label("group_value"),
	).select_from(FCActivityClassification)
	if year_from is not None:
		statement = statement.where(FCActivityClassification.year >= year_from)
	if year_to is not None:
		statement = statement.where(FCActivityClassification.year <= year_to)
	if city.strip():
		statement = statement.where(FCActivityClassification.city_filed == city.strip())
	if source_type.strip():
		statement = statement.where(
			FCActivityClassification.source_type == source_type.strip()
		)
	rows = db.execute(statement).all()
	def coverage_statement(model: Any):
		statement = select(func.count()).select_from(model)
		if year_from is not None:
			statement = statement.where(model.year >= year_from)
		if year_to is not None:
			statement = statement.where(model.year <= year_to)
		if city.strip():
			statement = statement.where(model.city_filed == city.strip())
		if source_type.strip():
			statement = statement.where(model.source_type == source_type.strip())
		return statement

	case_coverage = coverage_statement(FCActivityCase)
	classification_coverage = coverage_statement(FCActivityClassification)
	activity_case_count = db.scalar(case_coverage) or 0
	classified_case_count = db.scalar(classification_coverage) or 0
	labels: dict[str, str] = {
		"year": "Year filed",
		"city": "City filed",
		"case_class": "Case class",
		"track": "Track",
	}
	counts: dict[tuple[str, str], int] = {}
	for row in rows:
		value = getattr(row, x) if x != "year" else row.year
		x_value = str(value if value is not None and str(value).strip() else "Unknown")
		group_value = str(row.group_value or "Unknown")
		counts[(x_value, group_value)] = counts.get((x_value, group_value), 0) + 1
	x_values = sorted(
		{key[0] for key in counts},
		key=lambda value: (int(value) if value.isdigit() else value),
	)[:60]
	group_values = sorted({key[1] for key in counts})
	source_counts: dict[str, int] = {}
	for row in rows:
		value = row.source_type or "unknown"
		source_counts[value] = source_counts.get(value, 0) + 1
	return {
		"x": x,
		"x_label": labels[x],
		"group_by": group_by,
		"total": sum(counts.values()),
		"source_type": source_type.strip() or None,
		"source_counts": dict(sorted(source_counts.items())),
		"coverage": {
			"activity_cases": activity_case_count,
			"classified_cases": classified_case_count,
			"missing_classifications": max(activity_case_count - classified_case_count, 0),
		},
		"x_values": x_values,
		"groups": [
			{
				"label": group,
				"values": [counts.get((x_value, group), 0) for x_value in x_values],
			}
			for group in group_values
		],
	}


JUDGE_PROFILE_MAX_LIMIT = 2000  # was 100, which hid every judge past the first hundred


def _fetch_judge_profiles_impl(
	db: Session,
	*,
	q: str = "",
	limit: int = 50,
) -> list[dict[str, Any]]:
	term = q.strip()
	mapping = alias_map(db)
	statement = select(JudgeProfile)
	if term:
		pattern = f"%{term}%"
		statement = statement.where(
			or_(
				JudgeProfile.display_name.ilike(pattern),
				JudgeProfile.normalized_name.ilike(pattern),
			)
		)
	# Whole-panel strings ("A; B; C") from the first backfill are not judges; hide them from the list.
	rows = [row for row in db.scalars(statement) if row.id not in mapping and not is_panel_string(row.display_name)]
	if mapping:
		by_id = {row.id: row for row in db.scalars(select(JudgeProfile))}
		members: dict[int, list[JudgeProfile]] = {}
		for alias_id, canonical_id in mapping.items():
			if alias_id in by_id:
				members.setdefault(canonical_id, []).append(by_id[alias_id])
	else:
		members = {}

	def case_count(row: JudgeProfile) -> int:
		extra = members.get(row.id)
		if not extra:
			return len(row.case_links)
		return len({link.case_id for profile in [row, *extra] for link in profile.case_links})

	counted = [(row, case_count(row)) for row in rows]
	ordered = sorted(counted, key=lambda pair: (-pair[1], pair[0].display_name.lower()))[: max(1, min(JUDGE_PROFILE_MAX_LIMIT, limit))]
	return [
		{
			"slug": row.slug,
			"display_name": best_display_name([row.display_name, *(p.display_name for p in members.get(row.id, []))]) or row.display_name,
			"primary_court": row.primary_court,
			"aliases": sorted({*(row.aliases or []), *(name for p in members.get(row.id, []) for name in [p.display_name, *(p.aliases or [])])}),
			"decision_count": count,
		}
		for row, count in ordered
	]


def _case_influence(case_ids: list[int], db: Session) -> dict[int, tuple[int, int]]:
	"""Per case: distinct citing decisions, and how many of those are FCA or SCC decisions."""
	if not case_ids:
		return {}
	statement = sql_text(
		"SELECT cit.target_case_id AS case_id, "
		"COUNT(DISTINCT cit.source_case_id) AS cited_by, "
		"COUNT(DISTINCT cit.source_case_id) FILTER ("
		"WHERE UPPER(src.court) IN ('FCA', 'SCC', 'FEDERAL COURT OF APPEAL', 'SUPREME COURT OF CANADA')"
		") AS appeal_cited_by "
		"FROM citations cit JOIN cases src ON src.id = cit.source_case_id "
		"WHERE cit.target_case_id IN :case_ids AND cit.source_case_id <> cit.target_case_id "
		"GROUP BY cit.target_case_id"
	).bindparams(bindparam("case_ids", expanding=True))
	rows = db.execute(statement, {"case_ids": case_ids}).all()
	return {int(row.case_id): (int(row.cited_by or 0), int(row.appeal_cited_by or 0)) for row in rows}


def fetch_judge_comparison(db: Session, a: str, b: str) -> dict[str, Any]:
	"""Read-only comparison of two exact canonical JudgeProfile slugs.

	Returns status='unknown_judge' and unknown_slugs (route may map to HTTP 404),
	or status='ok' with shared_issues/outcomes first, then judges a/b.
	Every count/rate carries its denominator; counts are distinct source decisions,
	not tag/citation occurrences. Rates exclude unclassified outcomes explicitly.
	Issues use ONLY the stored Case.issues JSON list: whitespace/case normalized,
	deduplicated per decision, with no inferred issues or metadata fallback. These
	are recorded issue labels, not findings of dispositiveness. Shared issues need
	at least five decisions for EACH judge, independently of outcome coverage.
	Authorities group by resolved target Case ID, otherwise stored normalized
	citation (citation_text fallback); resolved Case citation/title labels prevail.
	No writes, judge ranking, bias or harshness inference. Caller order is retained.
	"""
	with db.no_autoflush:
		return _fetch_judge_comparison(db, a.strip(), b.strip())


def _fetch_judge_comparison(db: Session, a: str, b: str) -> dict[str, Any]:
	profiles = {
		row.slug: row
		for row in db.execute(
			select(JudgeProfile.id, JudgeProfile.slug, JudgeProfile.display_name, JudgeProfile.primary_court)
			.where(JudgeProfile.slug.in_([a, b]))
		)
	}
	unknown = list(dict.fromkeys(slug for slug in (a, b) if slug not in profiles))
	if unknown:
		return {"status": "unknown_judge", "unknown_slugs": unknown}

	def statistic(count: int, denominator: int) -> dict[str, int]:
		return {"count": count, "denominator": denominator}

	def outcomes(rows: list[Any]) -> dict[str, Any]:
		counts = _judge_outcome_counts(rows)
		total = len(rows)
		classified = int(counts["classified"])
		return {
			"government_won": statistic(int(counts["government_wins"]), total),
			"government_lost": statistic(int(counts["individual_wins"]), total),
			"unclassified": statistic(int(counts["unclassified"]), total),
			"classified": statistic(classified, total),
			"government_win_rate": {
				"percent": counts["government_win_rate"], "denominator": classified,
			},
		}

	judges: dict[str, Any] = {}
	issue_cases: dict[str, dict[str, list[Any]]] = {}
	for side, slug in (("a", a), ("b", b)):
		profile = profiles[slug]
		linked_ids = select(CaseJudgeProfile.case_id).where(
			CaseJudgeProfile.judge_profile_id.in_(member_ids(db, profile.id))
		)
		excluded = int(db.scalar(
			select(func.count(Case.id)).where(Case.id.in_(linked_ids), case_is_not_immigration())
		) or 0)
		# Everything below (counts, rates, tags, authorities) uses immigration decisions only.
		linked_ids = select(Case.id).where(Case.id.in_(linked_ids), ~case_is_not_immigration())
		rows = list(db.execute(
			select(Case.id, Case.date, Case.issues, Case.metadata_json)
			.where(Case.id.in_(linked_ids)).order_by(Case.id)
		))
		total = len(rows)
		years: dict[str, int] = {}
		issues: dict[str, list[Any]] = {}
		for row in rows:
			if row.date:
				year = str(row.date)[:4]
				years[year] = years.get(year, 0) + 1
			labels = {
				" ".join(label.split()).casefold()
				for label in (row.issues if isinstance(row.issues, list) else [])
				if isinstance(label, str) and label.strip()
			}
			for label in labels:
				issues.setdefault(label, []).append(row)
		issue_cases[side] = issues
		tag_rows = db.execute(
			select(CaseTag.category, CaseTag.value, func.count(func.distinct(CaseTag.case_id)).label("decisions"))
			.where(CaseTag.case_id.in_(linked_ids))
			.group_by(CaseTag.category, CaseTag.value)
			.order_by(func.count(func.distinct(CaseTag.case_id)).desc(), CaseTag.category, CaseTag.value)
			.limit(10)
		)
		tags = [
			{"category": row.category, "value": row.value, "decisions": statistic(row.decisions, total)}
			for row in tag_rows
		]
		authority_cases: dict[tuple[str, Any], set[int]] = {}
		authority_labels: dict[tuple[str, Any], tuple[str, str | None]] = {}
		for citation in db.execute(
			select(Citation.source_case_id, Citation.target_case_id, Citation.normalized_citation,
				Citation.citation_text, Case.citation.label("target_citation"), Case.title.label("target_title"))
			.outerjoin(Case, Case.id == Citation.target_case_id)
			.where(Citation.source_case_id.in_(linked_ids))
			.order_by(Citation.id)
		):
			label = (citation.target_citation or citation.normalized_citation or citation.citation_text or "").strip()
			if citation.target_case_id is not None:
				key = ("case", citation.target_case_id)
				label = citation.target_citation or citation.target_title or label or str(citation.target_case_id)
			elif label:
				label = " ".join(label.split())
				key = ("citation", label.casefold())
			else:
				continue
			authority_cases.setdefault(key, set()).add(citation.source_case_id)
			authority_labels.setdefault(key, (label, citation.target_title))
		authority_keys = sorted(authority_cases, key=lambda key: (
			-len(authority_cases[key]), authority_labels[key][0].casefold(), str(key),
		))[:10]
		judges[side] = {
			"profile": {"slug": slug, "display_name": profile.display_name, "primary_court": profile.primary_court},
			"decisions": statistic(total, total),
			"excluded_non_immigration": statistic(excluded, excluded + total),
			"outcomes": outcomes(rows),
			"yearly_decisions": [
				{"year": year, "decisions": statistic(count, total)} for year, count in sorted(years.items())
			],
			"undated_decisions": statistic(total - sum(years.values()), total),
			"top_tags": tags,
			"top_authorities": [
				{
					"target_case_id": key[1] if key[0] == "case" else None,
					"citation": authority_labels[key][0], "title": authority_labels[key][1],
					"decisions": statistic(len(authority_cases[key]), total),
				}
				for key in authority_keys
			],
			"issues": [
				{"issue": label, "decisions": statistic(len(cases), total)}
				for label, cases in sorted(issues.items())
			],
			"decisions_with_issues": statistic(len({row.id for cases in issues.values() for row in cases}), total),
		}
	shared = [
		{
			"issue": label,
			**{
				side: {
					"decisions": statistic(len(issue_cases[side][label]), judges[side]["decisions"]["count"]),
					"outcomes": outcomes(issue_cases[side][label]),
				}
				for side in ("a", "b")
			},
		}
		for label in sorted(issue_cases["a"].keys() & issue_cases["b"].keys())
		if all(len(issue_cases[side][label]) >= 5 for side in ("a", "b"))
	]
	return {
		"status": "ok",
		"shared_issues": shared,
		"outcomes": {side: judges[side]["outcomes"] for side in ("a", "b")},
		"judges": judges,
		"metadata": {
			"issue_source": "cases.issues",
			"issue_normalization": "whitespace collapsed and casefolded; distinct per decision; no fallback",
			"shared_issue_minimum_decisions_per_judge": 5,
			"count_unit": "distinct source decisions",
			"count_denominator": "all linked decisions for that judge; issue outcomes use issue decisions",
			"rate_denominator": "classified government outcomes only",
			"outcome_source": "cases.metadata_json.reader_extracted.government outcome",
			"tag_source": "case_tags; all stored taxonomy versions deduplicated by case/category/value",
			"authority_source": "citations; resolved target Case ID or unresolved stored citation label",
			"interpretation": "Stored research signals, not a complete judicial record or a ranking.",
		},
	}


def fetch_judge_profile_by_slug(
	db: Session,
	slug: str,
	*,
	ministers: list[str] | None = None,
) -> dict[str, Any]:
	profile = db.scalar(select(JudgeProfile).where(JudgeProfile.slug == slug))
	if profile is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Judge profile not found")
	merged_ids = member_ids(db, profile.id)
	if merged_ids[0] != profile.id:
		profile = db.get(JudgeProfile, merged_ids[0])
	member_profiles = [profile, *(db.get(JudgeProfile, pid) for pid in merged_ids[1:])]
	all_cases = list(
		{case.id: case for member in member_profiles if member for link in member.case_links if (case := link.case) is not None}.values()
	)
	# Decisions explicitly labelled not_immigration (copyright, tax, competition...) stay out of the figures.
	flagged = flagged_not_immigration_ids(db, [case.id for case in all_cases])
	all_cases = [case for case in all_cases if case.id not in flagged]
	minister_filters = [" ".join(value.split()) for value in (ministers or []) if value.strip()]
	minister_filter_keys = {value.casefold() for value in minister_filters}
	if minister_filter_keys:
		filtered_cases = [
			case
			for case in all_cases
			if _government_party(case) and _government_party(case).casefold() in minister_filter_keys
		]
	else:
		filtered_cases = all_cases
	outcomes = _judge_outcome_counts(filtered_cases)
	years: dict[str, int] = {}
	for case in filtered_cases:
		if case.date:
			year = str(case.date)[:4]
			years[year] = years.get(year, 0) + 1
	influence = _case_influence([case.id for case in filtered_cases], db)
	member_ids_set = {m.id for m in member_profiles if m}
	own_names = [name for m in member_profiles if m for name in [m.display_name, *(m.aliases or [])]]
	other_names = [
		row.display_name for row in db.scalars(select(JudgeProfile)) if row.id not in member_ids_set
	]
	try:  # docket layer is optional; a missing table must not break the profile
		fc_rows = match_fc_rows(fetch_fc_activity_judges(db, min_decisions=1)["judges"], own_names, other_names)
	except SQLAlchemyError:
		fc_rows = []
	return {
		"fc_activity": combine_rows(fc_rows),
		"profile": {
			"slug": profile.slug,
			"display_name": best_display_name([m.display_name for m in member_profiles if m]) or profile.display_name,
			"primary_court": profile.primary_court,
			"aliases": sorted({*(profile.aliases or []), *(name for m in member_profiles[1:] if m for name in [m.display_name, *(m.aliases or [])])}),
		},
		"filter": {
			"ministers": minister_filters,
			"available_ministers": sorted(
				{_government_party(case) for case in all_cases if _government_party(case)},
				key=str.casefold,
			),
		},
		"outcomes": outcomes,
		"excluded_non_immigration": len(flagged),
		"yearly_decisions": [
			{"year": year, "decisions": decisions} for year, decisions in sorted(years.items())
		],
		"decisions": [
			{
				"case_id": case.id,
				"title": case.title,
				"citation": case.citation,
				"court": case.court,
				"date": case.date,
				"government_party": _government_party(case),
				"government_role": _profile_reader_metadata(case).get("government role"),
				"government_outcome": _profile_reader_metadata(case).get("government outcome"),
				"decision_outcome": _profile_reader_metadata(case).get("decision outcome"),
				"case_type": _profile_reader_metadata(case).get("case type"),
				"cited_by_cases": influence.get(case.id, (0, 0))[0],
				"cited_by_appeal_courts": influence.get(case.id, (0, 0))[1],
			}
			for case in sorted(filtered_cases, key=lambda item: item.date or "", reverse=True)
		],
	}


def _query_uses_operators(parsed_query: dict[str, Any]) -> bool:
	"""Return whether the raw query requests syntax beyond legacy plain search."""
	if any(parsed_query["filters"].values()) or any(parsed_query["boolean_ops"].values()):
		return True

	def contains_syntax(node: dict[str, Any] | None) -> bool:
		if not isinstance(node, dict):
			return False
		if node.get("kind") == "field":
			return True
		return any(contains_syntax(child) for child in node.get("operands", [])) or contains_syntax(
			node.get("operand")
		)

	if contains_syntax(parsed_query.get("expression")):
		return True
	raw_query = parsed_query["raw_query"]
	if any(issue.startswith("Unbalanced quote") for issue in parsed_query["issues"]):
		return False
	return bool(
		'"' in raw_query
		or re.search(r"(?<!\w)'[^']*'(?!\w)", raw_query)
	)


def _is_plain_sentence(query: str, parsed_query: dict[str, Any]) -> bool:
	"""A plain-language sentence whose lowercase "and" / "or" are ordinary words, not search operators.

	Operators must be written in capitals (AND, OR, NOT) or as field filters, quotes, brackets or a leading minus, so
	"humanitarian and compassionate" is a phrase and not two terms to combine.
	"""
	if any(parsed_query["filters"].values()):
		return False
	if re.search(r"[\"()]|(?<!\w)-\w|\b(?:AND|OR|NOT)\b", query):
		return False
	return True


def _query_expression_sql(
	expression: dict[str, Any] | None,
	params: dict[str, Any],
	*,
	search_full_text: bool,
	outcome_sql: Callable[[str], str] | None = None,
) -> str:
	"""Compile the parser's fixed-shape Boolean AST into SQL and bound values. `outcome_sql` gives the condition for
	"outcome:" from a bound value's name; without it the old extracted metadata is read."""
	parameter_index = 0
	node_count = 0

	def bind(value: Any) -> str:
		nonlocal parameter_index
		name = f"operator_query_{parameter_index}"
		parameter_index += 1
		params[name] = value
		return f":{name}"

	def compile_node(node: dict[str, Any] | None) -> str:
		nonlocal node_count
		node_count += 1
		if node_count > 100 or not isinstance(node, dict):
			return "FALSE"
		node_type = node.get("type")
		if node_type in {"and", "or"}:
			operands = node.get("operands")
			if not isinstance(operands, list) or not operands:
				return "FALSE"
			joiner = " AND " if node_type == "and" else " OR "
			return "(" + joiner.join(compile_node(operand) for operand in operands) + ")"
		if node_type == "not":
			return f"(NOT {compile_node(node.get('operand'))})"
		if node_type != "atom":
			return "FALSE"

		value = node.get("value")
		if not isinstance(value, str) or not value:
			return "FALSE"
		field_name = node.get("field_name")
		if node.get("kind") == "term":
			search_columns = ["c.title", "c.citation", "c.secondary_citation"]
			if search_full_text:
				search_columns.extend(["c.full_text", "c.summary"])
			value_param = bind(f"%{value}%")
			return "(" + " OR ".join(f"{column} ILIKE {value_param}" for column in search_columns) + ")"
		if field_name == "court":
			if value.strip().upper() == "FC":
				return "UPPER(c.court) IN ('FC', 'FEDERAL COURT')"
			return f"c.court ILIKE {bind(f'%{value}%')}"
		if field_name == "judge":
			return (
				"c.metadata_json->'reader_extracted'->>'judge' "
				f"ILIKE {bind(f'%{value}%')}"
			)
		if field_name == "cites":
			value_param = bind(f"%{value}%")
			return (
				"EXISTS (SELECT 1 FROM citations cited WHERE cited.source_case_id = c.id "
				f"AND (cited.citation_text ILIKE {value_param} "
				f"OR cited.normalized_citation ILIKE {value_param}))"
			)
		if field_name == "outcome":
			if value.lower() not in OUTCOME_ALLOWLIST:
				return "FALSE"
			if outcome_sql:
				return outcome_sql(bind(value.lower()))
			return (
				"LOWER(COALESCE(c.metadata_json->'reader_extracted'->>'decision outcome', '')) "
				f"= LOWER({bind(value)})"
			)
		if field_name == "year":
			year_expression = (
				"NULLIF(SUBSTRING(COALESCE(c.metadata_json->'reader_extracted'->>'date', '') "
				"FROM '^([0-9]{4})'), '')::INTEGER"
			)
			if re.fullmatch(r"\d{4}", value):
				year_value = int(value)
				return (
					f"{year_expression} = {bind(year_value)}"
					if 1000 <= year_value <= 9999
					else "FALSE"
				)
			range_match = re.fullmatch(r"(\d{4})(?:\.\.|-)(\d{4})", value)
			if range_match:
				start_year, end_year = (int(year_part) for year_part in range_match.groups())
				if 1000 <= start_year <= end_year <= 9999:
					return f"{year_expression} BETWEEN {bind(start_year)} AND {bind(end_year)}"
			return "FALSE"
		return "FALSE"

	return compile_node(expression) if expression is not None else "FALSE"


def _law_filter(law: str, params: dict[str, Any], notices: list[str]) -> str:
	"""Decisions that refer to a law, or to one section of it: "IRPA s. 25", "Citizenship Act"."""
	name, section = split_law(law)
	if section and not name:
		name = "IRPA"
		notices.append(f"Law applied is read as IRPA s. {section}. Type the law's name to choose another.")
	if not v3_read.enabled() or not name:
		return "FALSE"
	key = resolve_instrument_key(name, "FC")
	known = LEGISLATION_REGISTRY.get(key or "", {})
	source = re.search(r"/((?:acts|regulations)/[^/]+)/", str(known.get("source_url") or ""))
	params["law_key"] = key or ""
	params["law_id"] = CHARTER_LAW_ID if key == "canada.charter" else source[1] if source else ""
	params["law_names"] = [name.lower(), *(str(alias).lower() for alias in known.get("aliases", ()))]
	if section:
		params["law_section"], params["law_section_below"] = section, f"{section}(%"
	return v3_read.where_law(bool(section))


def _search_facets(db, shared_clause, own_filters, params, cohort_ids, count_outcomes=True):
	"""Counts of matching decisions by court, outcome, year and case type (plain SQL, no model).

	The search runs once, to list the matching ids and which of the court, outcome and case type picks each one meets; the counts
	then read just those rows by id. A group's counts leave out its own pick, so that each is the number that choosing it shows."""
	facet_params = {k: v for k, v in params.items() if k not in ("limit", "offset")}
	picks = "".join(f", ({clause}) IS TRUE AS picked_{name}" for name, clause in own_filters.items())
	match_statement = sql_text(f"SELECT c.id{picks} FROM cases c WHERE {shared_clause}")
	if cohort_ids is not None:
		match_statement = match_statement.bindparams(bindparam("cohort_ids", expanding=True))
	matches = db.execute(match_statement, facet_params).mappings().all()
	by_id = "c.id = ANY(CAST(:facet_match_ids AS integer[]))"

	def meeting(leave_out: str = "") -> dict[str, list[int]]:
		names = [f"picked_{name}" for name in own_filters if name != leave_out]
		return {"facet_match_ids": [int(row["id"]) for row in matches if all(row[name] for name in names)]}

	def run(expr, limit, id_params):
		if not id_params["facet_match_ids"]:
			return []
		statement = sql_text(
			f"SELECT {expr} AS label, COUNT(*) AS n FROM cases c WHERE {by_id} "
			f"AND {expr} IS NOT NULL GROUP BY label ORDER BY n DESC, label LIMIT {limit}"
		)
		return [
			{"value": str(row["label"]), "count": int(row["n"])}
			for row in db.execute(statement, id_params).mappings().all()
			if row.get("label") is not None
		]

	listed, of_types, of_outcomes = meeting(), meeting("case_type"), meeting("government_outcome")
	facets = {
		"court": run("c.court", 8, meeting("court")),
		"year": run("EXTRACT(YEAR FROM c.date)::int", 12, listed),
		"case_type": _case_type_facet(db, by_id, of_types, None) if of_types["facet_match_ids"] else [],
		"case_type_group": _case_type_group_facet(db, by_id, of_types) if of_types["facet_match_ids"] else [],
	}
	if count_outcomes and v3_read.enabled():
		facets["government_outcome"] = [
			{"value": str(row["label"]), "count": int(row["n"])}
			for row in db.execute(sql_text(v3_read.government_counts(db, ":facet_match_ids")), of_outcomes).mappings().all()
		] if of_outcomes["facet_match_ids"] else []
	# Real number of matching decisions, so a page capped at 50 can still say how many there are.
	facets["total"] = len(listed["facet_match_ids"])
	return facets


def _case_type_facet(db, where_clause, facet_params, cohort_ids):
	"""Counts of matching decisions by stored case type (primary or second main type), read from the stored labels."""
	statement = sql_text(
		"SELECT t.label AS label, COUNT(DISTINCT c.id) AS n FROM cases c "
		"JOIN case_type_labels ctl ON ctl.case_id = c.id AND ctl.taxonomy_version = :case_type_version "
		"AND ctl.status = 'classified' "
		"CROSS JOIN LATERAL (VALUES (ctl.primary_type), (ctl.second_type)) AS t(label) "
		f"WHERE {where_clause} AND t.label IS NOT NULL GROUP BY t.label ORDER BY n DESC, t.label LIMIT 40"
	)
	if cohort_ids is not None:
		statement = statement.bindparams(bindparam("cohort_ids", expanding=True))
	rows = db.execute(statement, {**facet_params, "case_type_version": TAXONOMY_VERSION}).mappings().all()
	return [
		{"value": str(row["label"]), "label": TYPES_BY_KEY[row["label"]].label, "count": int(row["n"])}
		for row in rows
		if row.get("label") in TYPES_BY_KEY
	]


def _case_type_group_facet(db, where_clause, facet_params):
	"""Counts of matching decisions by group of case types: a decision with two types of one group counts once in it."""
	rows = db.execute(
		sql_text(
			"SELECT g.name AS label, COUNT(DISTINCT c.id) AS n FROM cases c "
			"JOIN case_type_labels ctl ON ctl.case_id = c.id AND ctl.taxonomy_version = :case_type_version AND ctl.status = 'classified' "
			"JOIN unnest(CAST(:type_keys AS text[]), CAST(:type_groups AS text[])) AS g(type, name) ON g.type IN (ctl.primary_type, ctl.second_type) "
			f"WHERE {where_clause} GROUP BY g.name"
		),
		{**facet_params, "case_type_version": TAXONOMY_VERSION, "type_keys": list(TYPES_BY_KEY), "type_groups": [t.group for t in TYPES_BY_KEY.values()]},
	).mappings().all()
	return [{"value": str(row["label"]), "count": int(row["n"])} for row in rows if row.get("label") is not None]


_REMEMBERED: dict[tuple[int, str], tuple[float, Any]] = {}


def _remembered(held, key: str, read: Callable[[], Any]) -> Any:
	"""What a search found before any filter, kept for ten minutes while the filters are held in memory: changing a filter then
	does not search again."""
	if not held:
		return read()
	entry = _REMEMBERED.get((id(held), key))
	if entry is None or time.monotonic() - entry[0] > _FACET_CACHE_TTL_SECONDS:
		if len(_REMEMBERED) >= _FACET_CACHE_MAX_ENTRIES:
			_REMEMBERED.clear()
		entry = _REMEMBERED[(id(held), key)] = (time.monotonic(), read())
	return entry[1]


_FACET_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
# Longest a whole-text scan (no paragraph index hits) may run before the search answers 'too broad'.
SEARCH_SCAN_TIMEOUT_MS = int(os.getenv("ILIT_SEARCH_SCAN_TIMEOUT_MS", "20000") or 20000)
_FACET_CACHE_TTL_SECONDS = 600
_FACET_CACHE_MAX_ENTRIES = 200


def _facet_cache_key(params: dict[str, Any], where_clause: str) -> str:
	relevant = {k: v for k, v in sorted(params.items()) if k not in ("limit", "offset")}
	return f"{where_clause}|{relevant!r}"


def _facet_cache_get(key: str) -> dict[str, Any] | None:
	entry = _FACET_CACHE.get(key)
	if entry is None or time.monotonic() - entry[0] > _FACET_CACHE_TTL_SECONDS:
		return None
	return entry[1]


def _facet_cache_put(key: str, facets: dict[str, Any]) -> None:
	if len(_FACET_CACHE) >= _FACET_CACHE_MAX_ENTRIES:
		_FACET_CACHE.clear()
	_FACET_CACHE[key] = (time.monotonic(), facets)


_CITED_BY_CACHE: dict[str, Any] = {"at": 0.0, "ids": [], "counts": []}
_CITED_BY_TTL_SECONDS = 6 * 3600
_CITED_BY_LOCK = RLock()


OLD_JUDGE_SQL = "c.metadata_json->'reader_extracted'->>'judge'"
OLD_DECISION_SQL = "c.metadata_json->'reader_extracted'->>'decision outcome'"
OLD_GOV_SQL = "c.metadata_json->'reader_extracted'->>'government outcome'"


def _cited_by_arrays(db) -> tuple[list[int], list[int]]:
	"""Distinct citing-case count per cited case, kept for six hours (counting 1.6M citation rows takes about 7 s).

	One build at a time: a second most-cited search during the first build waits for it instead of repeating it."""
	with _CITED_BY_LOCK:
		if _CITED_BY_CACHE["ids"] and time.monotonic() - _CITED_BY_CACHE["at"] < _CITED_BY_TTL_SECONDS:
			return _CITED_BY_CACHE["ids"], _CITED_BY_CACHE["counts"]
		cited_by_sql = (
			"SELECT target_case_id, COUNT(DISTINCT source_case_id) AS n FROM citations "
			"WHERE target_case_id IS NOT NULL AND source_case_id <> target_case_id GROUP BY target_case_id"
		)
		if v3_read.enabled():
			cited_by_sql = (
				"SELECT r.target_case_id, COUNT(DISTINCT r.source_case_id) AS n FROM ingest_v2.case_citation_resolutions r "
				+ v3_read.res_current("r", whole_table=True)
				+ " WHERE r.resolution = 'resolved' AND r.source_case_id <> r.target_case_id "
				f"AND r.resolve_run_id = {v3_read.RES_IDS} GROUP BY r.target_case_id"
			)
		rows = db.execute(sql_text(v3_read.live(db, cited_by_sql))).all()
		_CITED_BY_CACHE.update(at=time.monotonic(), ids=[int(row[0]) for row in rows], counts=[int(row[1]) for row in rows])
		return _CITED_BY_CACHE["ids"], _CITED_BY_CACHE["counts"]


def fetch_page_citation_counts(db, case_ids: list[int]) -> dict[str, dict[str, int]]:
	return {str(k): v for k, v in _page_citation_counts(db, case_ids[:100]).items()}


def _page_case_types(db, case_ids: list[int]) -> dict[int, dict[str, Any]]:
	"""Stored case-type labels for only the cases on the returned page (one indexed query; no classification at read time)."""
	if not case_ids:
		return {}
	try:
		rows = db.execute(
			sql_text(
				"SELECT case_id, taxonomy_version, status, primary_type, primary_detail, second_type, second_detail "
				"FROM case_type_labels WHERE taxonomy_version = :version AND case_id IN :ids"
			).bindparams(bindparam("ids", expanding=True)),
			{"version": TAXONOMY_VERSION, "ids": case_ids},
		).mappings().all()
	except SQLAlchemyError:
		db.rollback()
		return {}
	found: dict[int, dict[str, Any]] = {}
	for row in rows:
		payload = case_type_payload(SimpleNamespace(**dict(row)))
		if payload is not None:
			found[int(row["case_id"])] = {"primary": payload["primary"], "second": payload["second"]}
	return found


def _page_citation_counts(db, case_ids: list[int]) -> dict[int, dict[str, int]]:
	"""Citation metrics for only the cases on the returned page (two grouped queries, no per-row subqueries)."""
	if not case_ids:
		return {}
	counts: dict[int, dict[str, int]] = {
		case_id: {
			"citation_mentions": 0,
			"unique_cited_authorities": 0,
			"resolved_target_cases": 0,
			"cited_by_cases": 0,
		}
		for case_id in case_ids
	}
	outgoing = sql_text(
		"""
		SELECT source_case_id AS case_id,
			COUNT(*) AS mentions,
			COUNT(DISTINCT COALESCE(NULLIF(normalized_citation, ''), citation_text)) AS authorities,
			COUNT(DISTINCT target_case_id) AS targets
		FROM citations WHERE source_case_id IN :ids AND target_case_id IS DISTINCT FROM source_case_id
		GROUP BY source_case_id
		"""
	).bindparams(bindparam("ids", expanding=True))
	if v3_read.enabled():
		outgoing = sql_text(
			f"""
			SELECT cc.source_case_id AS case_id, COUNT(*) AS mentions,
				COUNT(DISTINCT COALESCE(NULLIF(cc.normalized, ''), cc.citation_text)) AS authorities,
				COUNT(DISTINCT r.target_case_id) AS targets
			FROM ingest_v2.case_citations cc
			{v3_read.cit_current("cc")}
			LEFT JOIN LATERAL (SELECT target_case_id FROM ingest_v2.case_citation_resolutions x
				WHERE x.resolve_run_id = (SELECT max(resolve_run_id) FROM ingest_v2.citation_resolve_runs WHERE state = 'finished' AND citation_run_id = cc.run_id)
				AND x.cite_id = cc.cite_id LIMIT 1) r ON true
			WHERE cc.source_case_id IN :ids
				AND r.target_case_id IS DISTINCT FROM cc.source_case_id
			GROUP BY cc.source_case_id
			"""
		).bindparams(bindparam("ids", expanding=True))
	for row in db.execute(outgoing, {"ids": case_ids}).mappings().all():
		entry = counts[int(row["case_id"])]
		entry["citation_mentions"] = int(row["mentions"] or 0)
		entry["unique_cited_authorities"] = int(row["authorities"] or 0)
		entry["resolved_target_cases"] = int(row["targets"] or 0)
	incoming = sql_text(
		"""
		SELECT target_case_id AS case_id, COUNT(DISTINCT source_case_id) AS n
		FROM citations WHERE target_case_id IN :ids AND source_case_id <> target_case_id GROUP BY target_case_id
		"""
	).bindparams(bindparam("ids", expanding=True))
	if v3_read.enabled():
		incoming = sql_text(v3_read.live(db,
			f"""
			SELECT r.target_case_id AS case_id, COUNT(DISTINCT r.source_case_id) AS n
			FROM ingest_v2.case_citation_resolutions r
			{v3_read.res_current("r")}
			WHERE r.target_case_id IN :ids AND r.source_case_id <> r.target_case_id AND r.resolution = 'resolved'
				AND r.resolve_run_id = {v3_read.RES_IDS}
			GROUP BY r.target_case_id
			"""
		)).bindparams(bindparam("ids", expanding=True))
	for row in db.execute(incoming, {"ids": case_ids}).mappings().all():
		counts[int(row["case_id"])]["cited_by_cases"] = int(row["n"] or 0)
	return counts


def _split_tag_values(raw: str) -> list[str]:
	"""Selected tag values, normalized and de-duplicated, at most as many as the filter files take."""
	seen: list[str] = []
	for part in filter_index.split_tags(raw)[0]:
		value = "_".join(part.strip().lower().replace("_", " ").split())
		if value and value not in seen:
			seen.append(value)
	return seen


# A search looks in the three courts the site is about unless the person picks a court. Tribunal decisions (RPD, RAD) stay
# one click away on the court filter, instead of crowding the results of a topic search.
SEARCH_COURTS = ("FC", "FCA", "SCC")
SEARCH_COURTS_SQL = "c.court IN ('FC', 'FCA', 'SCC')"
_STORED_COURTS = {"FC", "FCA", "SCC", "RPD", "RAD"}
_CASE_NAME_CACHE: dict[str, Any] = {"at": 0.0, "words": {}}
_CASE_NAME_TTL_SECONDS = 6 * 3600


def _search_courts(picked: list[str]) -> tuple[list[str] | None, str]:
	"""The courts whose names and text are searched, as lower-case codes and as SQL: the picked ones, else the three.

	(None, "TRUE") when a picked court is not a stored code ("Appeal"): the court filter itself then does the narrowing."""
	if not picked:
		return [court.lower() for court in SEARCH_COURTS], SEARCH_COURTS_SQL
	codes = list(dict.fromkeys(value.upper() for value in picked))
	if not set(codes) <= _STORED_COURTS:
		return None, "TRUE"
	return [code.lower() for code in codes], "c.court IN (" + ", ".join(f"'{code}'" for code in codes) + ")"


def _case_name_words(db: Session) -> dict[str, int]:
	"""Accent-folded words of the library's case names with how many names hold each (kept for six hours)."""
	if not _CASE_NAME_CACHE["words"] or time.monotonic() - _CASE_NAME_CACHE["at"] > _CASE_NAME_TTL_SECONDS:
		counts: Counter[str] = Counter()
		for row in db.execute(sql_text(f"SELECT c.title FROM public.cases c WHERE {SEARCH_COURTS_SQL}"), {}).all():
			counts.update(set(re.findall(r"[^\W_]+", fold_accents(row[0]))))
		_CASE_NAME_CACHE.update(at=time.monotonic(), words=dict(counts))
	return _CASE_NAME_CACHE["words"]


def _corrected_name(db: Session, query: str, text_hits: int) -> str:
	"""The case name probably meant by a query that is in no case name ("vavlov"), or "".

	A query that the decisions' text does hold is a typo only when the near name is far better known: cited at least 20
	times as often as the typed words are found. "kafala" (in dozens of decisions) is left alone; "vavlov" (in one) is not."""
	names = _case_name_words(db)
	near = nearest_name(query, names) if names else ""
	if not near:
		return ""
	rows = db.execute(
		sql_text(
			"SELECT count(*) AS n, COALESCE(max(cm.in_degree), 0) AS cited FROM public.cases c "
			f"LEFT JOIN citation_metrics cm ON cm.case_id = c.id WHERE {SEARCH_COURTS_SQL} AND {FOLDED_TITLE_SQL} ILIKE :near_name"
		),
		{"near_name": loose_title_pattern(near) or f"%{near}%"},
	).mappings().all()
	return near if rows and rows[0]["n"] and rows[0]["cited"] >= 20 * text_hits else ""


_TAG_VOCABULARY_CACHE: dict[str, Any] = {"version": None, "rows": []}
_TAG_VOCABULARY_LOCK = threading.Lock()


def tag_vocabulary(db) -> list[dict[str, Any]]:
	"""Every stored tag with its number of decisions. Counting takes many seconds on the full library, so it is done once at the
	site's start and again only when a newer tag run is finished, by one request at a time; the others get the list there is."""
	if v3_read.enabled():
		version = db.execute(sql_text("SELECT max(run_id) AS newest FROM ingest_v2.tag_runs WHERE state = 'finished'"), {}).scalar()
	else:
		version = int(time.monotonic() // 3600)
	if _TAG_VOCABULARY_CACHE["version"] == version or not _TAG_VOCABULARY_LOCK.acquire(blocking=False):
		return _TAG_VOCABULARY_CACHE["rows"]
	try:
		if v3_read.enabled():
			# Each decision counts once, from its newest finished run, and only in the courts a search covers, so the number
			# beside a tag is the number of decisions picking it finds. A tag of one exact wording has no category to show.
			# "IS TRUE" keeps the check a lookup beside the index scan; as a plain join the 15 million hits get sorted first.
			vocabulary_sql = (
				"WITH cur AS MATERIALIZED (SELECT d.source_case_id, max(d.run_id) AS run_id FROM ingest_v2.tag_decisions d "
				f"JOIN public.cases c ON c.id = d.source_case_id AND {SEARCH_COURTS_SQL} "
				f"WHERE d.read_status = 'read' AND d.run_id IN {v3_read.FIN_TAG} GROUP BY d.source_case_id) "
				"SELECT REPLACE(LOWER(t.name), ' ', '_') AS value, MIN(CASE WHEN t.tree <> 'flat' THEN t.tree_name END) AS category, SUM(k.n) AS n "
				"FROM (SELECT h.run_id, h.topic_key, COUNT(DISTINCT h.source_case_id) AS n FROM ingest_v2.tag_hits h "
				"WHERE h.run_id = ANY(ARRAY(SELECT DISTINCT run_id FROM cur)) "
				"AND ((h.source_case_id, h.run_id) IN (SELECT source_case_id, run_id FROM cur)) IS TRUE GROUP BY h.run_id, h.topic_key) k "
				"JOIN ingest_v2.tag_topics t ON t.run_id = k.run_id AND t.topic_key = k.topic_key AND :version = :version "
				"GROUP BY 1 ORDER BY n DESC"
			)
		else:
			vocabulary_sql = (
				"SELECT REPLACE(LOWER(value), ' ', '_') AS value, MIN(category) AS category, COUNT(DISTINCT case_id) AS n "
				"FROM case_tags WHERE taxonomy_version = :version GROUP BY 1 ORDER BY n DESC"
			)
		rows = db.execute(sql_text(vocabulary_sql), {"version": ACTIVE_TAG_TAXONOMY_VERSION}).mappings().all()
		_TAG_VOCABULARY_CACHE.update({
			"version": version,
			"rows": [{"value": str(r["value"]), "category": str(r["category"] or ""), "count": int(r["n"] or 0)} for r in rows],
		})
		return _TAG_VOCABULARY_CACHE["rows"]
	finally:
		_TAG_VOCABULARY_LOCK.release()


def fetch_tag_suggestions(db, query: str, limit: int = 12) -> list[dict[str, Any]]:
	"""Stored tag values matching what was typed, with the number of decisions carrying each."""
	needle = " ".join((query or "").lower().replace("_", " ").split())
	matches = [
		{**row, "label": row["value"].replace("_", " ")}
		for row in tag_vocabulary(db)
		if not needle or needle in row["value"].replace("_", " ").lower()
	]
	matches.sort(key=lambda row: (not row["label"].startswith(needle), -row["count"]))
	return matches[: max(1, min(limit, 25))]


def _is_statement_timeout(error: Exception) -> bool:
	message = str(error).lower()
	return "statement timeout" in message or "canceling statement" in message


def fetch_analytics_search_cases(db: Session, **kwargs: Any) -> dict[str, Any]:
	"""Run a case search with a time limit on every statement, so one very common word cannot pin the database.

	The limit (SEARCH_SCAN_TIMEOUT_MS, default 20 s) is set for this transaction only; a statement that
	runs past it is cancelled and the visitor gets a clear "too broad" answer (HTTP 503) instead of a hang."""
	try:
		db.execute(sql_text(f"SET LOCAL statement_timeout = {int(SEARCH_SCAN_TIMEOUT_MS)}"), {})
		return _fetch_analytics_search_cases(db, **kwargs)
	except OperationalError as error:
		if not _is_statement_timeout(error):
			raise
		db.rollback()
		raise HTTPException(
			status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
			detail="That search is too broad to finish in time. Try a more specific term.",
		) from error


def _fetch_analytics_search_cases(
	db: Session,
	*,
	query: str = "",
	cites: str = "",
	government_outcome: str = "",
	decision_outcome: str = "",
	minister: str = "",
	judge: str = "",
	court: str = "",
	year: str = "",
	year_from: str = "",
	year_to: str = "",
	law: str = "",
	country: str = "",
	cites_case_id: int | None = None,
	tags: str = "",
	case_type: str = "",
	search_full_text: bool = False,
	sort_by: str = "relevance",
	limit: int = 50,
	offset: int = 0,
	cohort_ids: list[int] | None = None,
	include_facets: bool = True,
	facets_only: bool = False,
	include_citation_stats: bool = True,
	names_only: bool = False,
	choices_of: str = "",
	choices_like: str = "",
	corrected_from: str = "",
) -> dict[str, Any]:
	"""One page of search results. `names_only` (the suggestions under the search box) never reads the decisions' text.
	`choices_of` (tag, law, cites, country or judge) answers with that filter's choices holding `choices_like` instead."""
	arguments = dict(locals())
	unnamed = False  # no case is named or cited like the query, so there is no name or citation tier to rank by
	limit = max(1, min(limit, 100))
	offset = max(0, offset)
	notices: list[str] = []
	filters = ["TRUE"]
	params: dict[str, Any] = {"limit": limit, "offset": offset}
	if cohort_ids is not None:
		filters.append("c.id IN :cohort_ids")
		params["cohort_ids"] = cohort_ids
	if corrected_from:
		notices.append(f"No case is named \u201c{corrected_from}\u201d, so these are the results for \u201c{query}\u201d.")
	query = english_citation(tidy_citation(" ".join(query.split())))
	docket = docket_query(query)
	if query and not year:
		# "Baker v Canada 1999": the trailing year narrows by decision year instead of being matched against titles.
		query, year_hint = split_year_hint(query)
		year = year_hint
		if year_hint:
			notices.append(f"Showing decisions from {year}, because the search ends in a year. Remove the year to see every year.")
	cites = " ".join(cites.split())
	minister = " ".join(minister.split())
	judge = " ".join(judge.split())
	court = " ".join(court.split())
	year = "".join(character for character in year if character.isdigit())[:4]
	parsed_query = parse_query(query)
	query_uses_operators = _query_uses_operators(parsed_query) and not _is_plain_sentence(query, parsed_query)
	# One or more courts, comma separated (a decision matches when its court is any of them).
	court_values = [value.strip() for value in court.split(",") if value.strip()][:8]
	# Names, tags and text are searched in the three courts whichever of them is picked, and the picked courts narrow the list
	# afterwards like every other filter: the count beside a court is then the number that picking it shows.
	beyond = [value for value in court_values if value.upper() not in SEARCH_COURTS]
	scope, scope_sql = _search_courts(court_values if beyond else [])
	# One judge's results are not counted: the site does not show a judge's record of rulings.
	count_outcomes = not judge and not parsed_query["filters"]["judge"]
	held = None  # the filters held in memory, when they can answer: the three courts, and data unchanged since they were built
	about_topic = None
	picks: dict[str, Any] = {}
	if not (names_only or search_full_text or beyond or cohort_ids is not None or len(year) in (1, 2, 3)) and v3_read.enabled():
		held = filter_index.current(db)
		if held and cites_case_id and not len(held.places([cites_case_id])):
			held = None
	if held:
		picks = filter_index.picked(
			held, notices, government_outcome=government_outcome, decision_outcome=decision_outcome, minister=minister, judge=judge, courts=court_values,
			years=[(year, year), (year_from, year_to)], law=law, country=country, cites_case_id=cites_case_id, tags=tags, case_type=case_type,
		)
		government_outcome = decision_outcome = minister = judge = year = year_from = year_to = law = country = tags = case_type = ""
		cites_case_id, court_values = None, []
	if country:
		notices.append("The country filter is left out: its files are being built again.")
	if not court_values and not parsed_query["filters"]["court"] and not cites_case_id and cohort_ids is None:
		# The decisions citing a case, and a saved set of cases, are listed in full so they match the counts shown for them.
		filters.append(SEARCH_COURTS_SQL)
	paragraph_case_ids: list[int] = []
	paragraph_best_chunk: dict[int, int] = {}
	best_paragraph: dict[int, tuple[int, int]] = {}
	paragraph_counts: dict[int, int] = {}
	minister_expression = "SUBSTRING(c.title FROM 'Canada [(]([^)]*)[)]')"
	citation_match, party_match, match_params = identity_sql(query)
	params.update(match_params)
	match_label, label_params = matched_on_sql(query, search_full_text=search_full_text)
	params.update(label_params)
	if query_uses_operators:
		params["query_match_label"] = "Query operators"
		match_label = ":query_match_label"
		expression_sql = _query_expression_sql(
			parsed_query["expression"],
			params,
			search_full_text=search_full_text,
			outcome_sql=partial(v3_read.where_decision, db) if v3_read.enabled() else None,
		)
		if expression_sql:
			filters.append(expression_sql)
	elif docket:
		params["docket"] = f"%{docket}%"
		filters.append(v3_read.where_docket() if v3_read.enabled() else "c.docket_number ILIKE :docket")
	elif query:
		params["query"] = f"%{query}%"
		# Title and citation only: plain ILIKE can use the trigram indexes. The regex party matcher is no
		# longer part of the filter (it forced a per-row regex scan); the citation matcher is added only
		# when the query actually looks like a citation.
		query_fields = "c.title ILIKE :query OR c.citation ILIKE :query"
		if not names_only and re.fullmatch(r"[^\W_]{2,4}", query):
			# "IFA" is not a part of "Halifax": a very short word must stand alone in a case name.
			params["query_word"] = rf"\m{query}\M"
			query_fields = "c.title ~* :query_word OR c.citation ILIKE :query"
		loose_pattern = loose_title_pattern(query)
		if loose_pattern:
			# Words in order, so "Baker v Canada" finds the caption "Baker v. Canada (Minister ...)".
			params["query_loose"] = loose_pattern
			query_fields += " OR c.title ILIKE :query_loose"
		if "query_word" in params:
			query_fields += f" OR {FOLDED_TITLE_SQL} ~ :query_folded_word"
			params["query_folded_word"] = rf"\m{fold_accents(query)}\M"
		elif query.isascii():
			# "Dore" finds "Doré": compare against the accent-folded title (indexed, see migration 0050).
			params["query_folded"] = f"%{fold_accents(query)}%"
			query_fields += f" OR {FOLDED_TITLE_SQL} ILIKE :query_folded"
		if params.get("match_citation"):
			query_fields += f" OR {citation_match}"
			french = stored_french_citation(query)
			if french:
				params["query_french"] = french
				query_fields += " OR c.citation = :query_french"
		topic_fields = "" if names_only or held else _topic_tag_fields(query, params)
		if held and _topic_tag_values(query):
			about_topic = held.topic_named(query)
		sentence = not names_only and len(content_words(query)) >= SENTENCE_MIN_WORDS
		paragraph_hits = ranked_hits = ranked_search.search(query, scope) if sentence else None
		if ranked_hits is None and sentence:
			paragraph_hits = search_paragraph_cases(db, query, scope)
		phrase_index_used = False
		if not names_only and not params.get("match_citation"):
			# Is anything named like this, or stored with it as a tag? If not it is a topic, and the decisions' text answers it.
			tagged_sql = f"EXISTS (SELECT 1 FROM public.cases c WHERE {scope_sql} AND (FALSE{topic_fields}))" if topic_fields else "FALSE"
			# Counted, not EXISTS: expecting an early first match, the database then reads every case name in turn instead of using
			# the name indexes (0.5 s against 5 ms when no name holds the query).
			probe_sql = f"SELECT (SELECT count(*) FROM public.cases c WHERE {scope_sql} AND ({query_fields})) > 0 AS named, {tagged_sql} AS tagged"
			probe = _remembered(held, f"{probe_sql}|{query}", lambda: db.execute(sql_text(probe_sql), params).mappings().all())
			unnamed = bool(probe) and not probe[0]["named"]
			tagged = bool(probe) and bool(probe[0]["tagged"]) or about_topic is not None
			if probe and cohort_ids is None and not cites_case_id:
				# What the check did not find is left out of the count and the page, which would look for it again. (A saved set
				# and the decisions citing a case can hold other courts than the check read, so they keep every condition.)
				query_fields = "FALSE" if unnamed else query_fields
				topic_fields = topic_fields if tagged else ""
			if not unnamed and topic_fields:
				# On its own, so that the name indexes are used: joined to the tag lookup by OR they cannot be.
				query_fields = f"c.id IN (SELECT c.id FROM public.cases c WHERE {query_fields})"
			if unnamed and not sentence and content_words(query) and not search_full_text:
				paragraph_hits = ranked_hits = ranked_search.search(query, scope)
			if unnamed and not sentence and paragraph_hits:
				short_topic = not tagged
			elif unnamed and not tagged and not paragraph_hits and not search_full_text and len(normalized_tokens(query)) >= 3:
				short_topic = True
				try:
					paragraph_hits = search_short_query(db, query, SEARCH_SCAN_TIMEOUT_MS, scope)
				except ParagraphSearchTimeout as error:
					raise HTTPException(
						status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
						detail="That search was too broad to finish in time. Add more specific words.",
					) from error
			else:
				short_topic = False
			if short_topic:
				near = "" if corrected_from else _corrected_name(db, query, len(paragraph_hits or []))
				if near:
					again = {name: value for name, value in arguments.items() if name not in {"db", "query", "corrected_from"}}
					return _fetch_analytics_search_cases(db, query=near, corrected_from=query, **again)
		if not paragraph_hits and search_full_text:
			# Short query with the full-text option: look in the paragraph index, not in every decision's full text.
			try:
				paragraph_hits = search_paragraph_phrase(db, query, timeout_ms=SEARCH_SCAN_TIMEOUT_MS)
			except ParagraphSearchTimeout as error:
				raise HTTPException(
					status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
					detail="That search was too broad to finish in time. Add more specific words or untick full-text search.",
				) from error
			phrase_index_used = paragraph_hits is not None
		if paragraph_hits:
			# Sentence query with the paragraph index available: cases whose best paragraph matches the words.
			paragraph_case_ids = [hit["case_id"] for hit in paragraph_hits]
			if paragraph_hits is ranked_hits:
				best_paragraph = {hit["case_id"]: hit["best_paragraph"] for hit in paragraph_hits if hit["best_paragraph"]}
			else:
				paragraph_best_chunk = {hit["case_id"]: hit["best_chunk_id"] for hit in paragraph_hits}
			paragraph_counts = {hit["case_id"]: int(hit.get("paragraphs") or 0) for hit in paragraph_hits}
			if any(hit.get("sampled") for hit in paragraph_hits):
				notices.append("This word is very common, so only a sample (the first 40,000 matching paragraphs in storage order) was read, and the paragraph counts are partial. Add more words for a complete result.")
			elif paragraph_hits is ranked_hits:
				if len(paragraph_hits) == ranked_search.MAX_STRONG_CASES and not topic_fields:
					notices.append(f"Showing the {len(paragraph_hits):,} best matches. Add words to narrow the search.")
			elif len(paragraph_hits) >= MAX_CASES:
				notices.append(f"Showing the {MAX_CASES} decisions with the most matching paragraphs. Add words to narrow the search.")
			params["para_ids"] = paragraph_case_ids
			query_fields += " OR c.id = ANY(CAST(:para_ids AS integer[]))"
			match_label = match_label.replace(
				"ELSE 'Metadata' END", "WHEN c.id = ANY(CAST(:para_ids AS integer[])) THEN 'Paragraph match' ELSE 'Metadata' END"
			)
		else:
			if search_full_text:
				# Whole-text phrase scan: only without paragraph hits, as OR-ing it in forces a scan of every case.
				# When the paragraph index answered and found nothing, the full text has no match either.
				query_fields += " OR c.summary ILIKE :query" if phrase_index_used else " OR c.full_text ILIKE :query OR c.summary ILIKE :query"
			sentence_hits, sentence_filter, sentence_params = sentence_hits_sql(query, search_full_text=search_full_text)
			if sentence_filter:
				# A sentence rarely appears verbatim; also accept cases containing most of its content words.
				query_fields += f" OR {sentence_filter}"
				params.update(sentence_params)
		query_fields += topic_fields
		filters.append(f"({query_fields})")
	if cites:
		params["cites"] = f"%{cites}%"
		filters.append(
			v3_read.where_cites_text()
			if v3_read.enabled() else
			"EXISTS (SELECT 1 FROM citations cited WHERE cited.source_case_id = c.id "
			"AND (cited.citation_text ILIKE :cites OR cited.normalized_citation ILIKE :cites))"
		)
	if cites_case_id:
		# A case picked from the suggestions: decisions with a resolved citation to exactly that case.
		params["cites_case_id"] = int(cites_case_id)
		filters.append(
			v3_read.where_cites_case()
			if v3_read.enabled() else
			"EXISTS (SELECT 1 FROM citations picked WHERE picked.source_case_id = c.id "
			"AND picked.target_case_id = :cites_case_id)"
		)
	tag_filters: list[str] = []
	for index, tag_value in enumerate(_split_tag_values(tags)):
		# Stored tags, active taxonomy only: every selected tag, or any one of them ("a|b").
		# Stored values mix "removal_order" and "removal order", so both spellings are matched.
		params[f"tag_{index}"] = tag_value
		params[f"tag_{index}_sp"] = tag_value.replace("_", " ")
		tag_filters.append(
			v3_read.sql_has_tag(index)
			if v3_read.enabled() else
			f"EXISTS (SELECT 1 FROM case_tags ct{index} WHERE ct{index}.case_id = c.id "
			f"AND ct{index}.taxonomy_version = :tag_version "
			f"AND ct{index}.value IN (:tag_{index}, :tag_{index}_sp))"
		)
		params["tag_version"] = ACTIVE_TAG_TAXONOMY_VERSION
	for index, word in enumerate(filter_index.split_words(tags)):
		# A word picked from the decisions' text: every decision that holds it, read from the search files, a case's name or not.
		text_index = ranked_search.current()
		if text_index is None:
			notices.append(f"The word \u201c{word}\u201d was left out: the text search files are not ready.")
			continue
		params[f"text_word_{index}"] = [int(case_id) for case_id in ranked_search.holding(text_index, word)]
		tag_filters.append(f"c.id = ANY(CAST(:text_word_{index} AS integer[]))")
	if filter_index.split_tags(tags)[1] and tag_filters:
		tag_filters = [f"({' OR '.join(tag_filters)})"]
	filters += tag_filters
	own_filters: dict[str, str] = {}  # the filters whose choices show counts
	if government_outcome in {"won", "lost"}:
		params["government_outcome"] = government_outcome
		own_filters["government_outcome"] = (v3_read.where_government(db) if v3_read.enabled() else f"{OLD_GOV_SQL} = :government_outcome")
	if decision_outcome in {"dismissed", "allowed", "granted"}:
		params["decision_outcome"] = decision_outcome
		filters.append(v3_read.where_decision(db) if v3_read.enabled() else f"{OLD_DECISION_SQL} = :decision_outcome")
	if minister:
		params["minister"] = f"%{minister}%"
		filters.append(f"{minister_expression} ILIKE :minister")
	if judge:
		params["judge"] = f"%{judge}%"
		filters.append(v3_read.where_judge() if v3_read.enabled() else f"{OLD_JUDGE_SQL} ILIKE :judge")
	if court_values:
		court_clauses = []
		for index, value in enumerate(dict.fromkeys(court_values)):
			if value.upper() == "FC":
				# Exact match so "FC" does not also match "FCA" or "Federal Court of Appeal".
				court_clauses.append("UPPER(c.court) IN ('FC', 'FEDERAL COURT')")
			else:
				params[f"court_{index}"] = f"%{value}%"
				court_clauses.append(f"c.court ILIKE :court_{index}")
		court_clause = "(" + " OR ".join(court_clauses) + ")"
		if beyond:
			filters.append(court_clause)
		else:
			own_filters["court"] = court_clause
			if cohort_ids is None and not cites_case_id:
				filters.append(SEARCH_COURTS_SQL)
	# One or more case types, comma separated (a decision matches when its primary or second type is any of them).
	case_types = [value.strip() for value in case_type.split(",") if value.strip()][:8]
	if case_types:
		valid = [value for value in dict.fromkeys(case_types) if value in TYPES_BY_KEY]
		if valid:
			params["case_type_version"] = TAXONOMY_VERSION
			names = []
			for index, value in enumerate(valid):
				params[f"case_type_{index}"] = value
				names.append(f":case_type_{index}")
			listed = ", ".join(names)
			own_filters["case_type"] = (
				"EXISTS (SELECT 1 FROM case_type_labels ctl WHERE ctl.case_id = c.id "
				"AND ctl.taxonomy_version = :case_type_version AND ctl.status = 'classified' "
				f"AND (ctl.primary_type IN ({listed}) OR ctl.second_type IN ({listed})))"
			)
		else:
			filters.append("FALSE")
	if year:
		# Same column as the year facet (c.date). The extracted cover-page date is free text ("December 19, 2019"),
		# so a "2019%" prefix match missed most Supreme Court decisions. A range keeps the date index usable.
		if len(year) == 4 and int(year) >= 1000:
			params["year_start"] = f"{int(year)}-01-01"
			params["year_end"] = f"{int(year) + 1}-01-01"
			filters.append("c.date >= CAST(:year_start AS date) AND c.date < CAST(:year_end AS date)")
		else:
			params["year"] = f"{year}%"
			filters.append("CAST(EXTRACT(YEAR FROM c.date) AS text) ILIKE :year")
	first, last = (value if len(value) == 4 and value.isdigit() and int(value) >= 1000 else "" for value in (year_from, year_to))
	if first and last and first > last:
		first, last = last, first
	if first:
		params["years_from"] = f"{first}-01-01"
		filters.append("c.date >= CAST(:years_from AS date)")
	if last:
		params["years_to"] = f"{int(last) + 1}-01-01"
		filters.append("c.date < CAST(:years_to AS date)")
	if law.strip():
		filters.append(_law_filter(law, params, notices))
	shared_clause = " AND ".join(filters)
	where_clause = " AND ".join([shared_clause, *own_filters.values()])
	if choices_of and not held:
		# Without the number: it is of the tag alone, and picking it also finds the longer tags with its words in them.
		rows = fetch_tag_suggestions(db, choices_like, 10) if choices_of == "tag" else []
		choices = [{"value": row["value"], "label": row["label"]} for row in rows]
		if choices_of == "tag" and ranked_search.current() is not None and (word := filter_index.written_choice(choices_like)):
			choices.append(filter_index.word_row(word))
		return {"choices": choices}
	if facets_only and not held:
		if search_full_text:
			return {"facets": {}}
		cache_key = _facet_cache_key(params, where_clause)
		facets = _facet_cache_get(cache_key)
		if facets is None:
			facets = _search_facets(db, shared_clause, own_filters, params, cohort_ids, count_outcomes)
			_facet_cache_put(cache_key, facets)
		return {"facets": facets}
	citation_count = (
		(
			"(SELECT COUNT(*) FROM ingest_v2.case_citations cited WHERE cited.source_case_id = c.id "
			"AND cited.run_id = (SELECT max(d.run_id) FROM ingest_v2.citation_decisions d WHERE d.source_case_id = c.id "
			f"AND d.read_status = 'read' AND d.run_id IN {v3_read.FIN_CIT}) "
			"AND (cited.citation_text ILIKE :cites OR cited.normalized ILIKE :cites))"
			if v3_read.enabled() else
			"(SELECT COUNT(*) FROM citations cited WHERE cited.source_case_id = c.id "
			"AND (cited.citation_text ILIKE :cites OR cited.normalized_citation ILIKE :cites))"
		)
		if cites
		else "0"
	)
	default_sort = (
		"matching_citations DESC, c.date DESC NULLS LAST, c.id DESC"
		if cites
		else "c.date DESC NULLS LAST, c.id DESC"
	)
	sort_order = {
		"newest": "c.date DESC NULLS LAST, c.id DESC",
		"oldest": "c.date ASC NULLS LAST, c.id ASC",
		"minister": f"COALESCE({minister_expression}, 'Unknown') ASC, c.date DESC NULLS LAST, c.id DESC",
		"most_cited": "cited_by.n DESC, c.date DESC NULLS LAST, c.id DESC",
	}.get(sort_by, default_sort)
	# Live count of distinct citing cases (the stored metrics table is stale), kept in a six-hour cache.
	cited_by_join = ""
	if sort_by == "most_cited":
		# The first use after a restart builds the counts (about 7 s); later searches reuse them.
		params["cited_by_ids"], params["cited_by_counts"] = _cited_by_arrays(db)
		cited_by_join = (
			"JOIN (SELECT * FROM unnest(CAST(:cited_by_ids AS integer[]), CAST(:cited_by_counts AS integer[])) "
			"AS t(target_case_id, n)) cited_by ON cited_by.target_case_id = c.id"
		)
	if unnamed and sort_by == "relevance":
		# Best text match first, then the decision other cases cite most. The caption fields of some decisions run into their
		# opening paragraphs, so the party-name tier would put a stray mention of a topic above the decisions about it.
		cited_by_join = "LEFT JOIN citation_metrics cm ON cm.case_id = c.id"
		sort_order = "COALESCE(cm.in_degree, 0) DESC, c.date DESC NULLS LAST, c.id DESC"
		if paragraph_case_ids:
			sort_order = "array_position(CAST(:para_ids AS integer[]), c.id) ASC NULLS LAST, " + sort_order
	elif query and not query_uses_operators and sort_by == "relevance":
		# Read the extracted-metadata JSON once per row (see identity_sql); only the ranked statement joins it.
		reader_join = ""
		if len(normalized_tokens(query)) >= 3:
			reader_join = "LEFT JOIN LATERAL (SELECT c.metadata_json->'reader_extracted' AS x OFFSET 0) rd ON TRUE"
		sort_order_sql, ranking_params = _analytics_case_order_sql(
			query,
			sort_by,
			minister_expression=minister_expression,
			search_full_text=search_full_text,
			reader="rd.x" if reader_join else READER_JSON,
		)
		params.update(ranking_params)
		if paragraph_case_ids:
			# After the exact-phrase tiers, cases whose best paragraph ranked higher come first.
			sort_order_sql = sort_order_sql.replace(
				"c.date DESC NULLS LAST",
				"array_position(CAST(:para_ids AS integer[]), c.id) ASC NULLS LAST, c.date DESC NULLS LAST",
				1,
			)
		else:
			sentence_hits, _, sentence_params = sentence_hits_sql(query, search_full_text=search_full_text)
			if sentence_hits:
				params.update(sentence_params)
				# After the exact-phrase tiers, cases matching more of the words rank first.
				sort_order_sql = sort_order_sql.replace("c.date DESC NULLS LAST", f"{sentence_hits} DESC, c.date DESC NULLS LAST", 1)
			else:
				# Equally good name or citation matches: the decision other cases cite most comes first, then the newest.
				# Uses the stored citation_metrics counts (one indexed join, no ids sent along); they only need to be roughly right.
				cited_by_join = "LEFT JOIN citation_metrics cm ON cm.case_id = c.id"
				sort_order_sql = sort_order_sql.replace(
					"c.date DESC NULLS LAST", "COALESCE(cm.in_degree, 0) DESC, c.date DESC NULLS LAST", 1
				)
		sort_order = sort_order_sql
		cited_by_join += " " + reader_join
	# A short stored excerpt around a plain full-text match, so a result shows why it matched (no model involved).
	snippet_sql = "NULL"
	if search_full_text and query and not query_uses_operators:
		params["snippet_query"] = query.lower()
		snippet_sql = (
			"CASE WHEN POSITION(:snippet_query IN LOWER(COALESCE(c.full_text, ''))) > 0 "
			"THEN SUBSTRING(c.full_text FROM GREATEST(POSITION(:snippet_query IN LOWER(c.full_text)) - 110, 1) FOR 300) END"
		)
	# Pick the page's ids first, then build the card fields for those rows only. Projecting the judge, minister and
	# match label for every matching decision before sorting was the bulk of the cost of a broad search.
	id_statement = sql_text(
		f"""
		SELECT c.id{", " + citation_count + " AS matching_citations" if cites else ""}
		FROM cases c
		{cited_by_join}
		WHERE {where_clause}
		ORDER BY {sort_order}
		LIMIT :limit OFFSET :offset
		"""
	)
	if held:
		only_ranked = bool(paragraph_case_ids) and unnamed and not cites
		in_order = sort_by == "relevance" and bool(cites or (query and not query_uses_operators))
		if not in_order:
			sort_order, cited_by_join = "c.id", ""
		if only_ranked:
			ordered = held.places(paragraph_case_ids)
		elif not query and not cites:
			ordered = np.arange(held.size)
		else:
			found_sql = f"SELECT c.id{', ' + citation_count + ' AS matching_citations' if cites else ''} FROM cases c {cited_by_join} WHERE {where_clause} ORDER BY {sort_order}"
			ordered = _remembered(held, _facet_cache_key(params, found_sql), lambda: held.places(int(row[0]) for row in db.execute(sql_text(found_sql), params).all()))
		if about_topic is not None:
			# then the other decisions that deal with a topic of that name, those cited most first
			also = np.setdiff1d(np.flatnonzero(about_topic), ordered)
			ordered = np.r_[ordered, held.sorted_by(also, "most_cited")]
		if choices_of:
			choices = filter_index.matching(held, choices_of, choices_like, filter_index.kept(held, ordered, picks, choices_of))
			return {"choices": choices if count_outcomes else [{key: value for key, value in row.items() if key != "count"} for row in choices]}
		facets = filter_index.facets(held, ordered, picks, query, count_outcomes)
		if facets_only:
			return {"facets": facets}
		listed = ordered[filter_index.kept(held, ordered, picks)[ordered]]
		if not in_order:
			listed = held.sorted_by(listed, sort_by)
		held_page = held.case_id[listed[offset : offset + limit]].tolist()
	outcome_columns, outcome_join = f"{OLD_DECISION_SQL} AS decision_outcome, {OLD_GOV_SQL} AS government_outcome", ""
	if v3_read.enabled():
		government = decision_results.sql_government_result("o", v3_read.SQL_SIDE)
		outcome_columns = f"o.kind AS outcome_kind, o.result AS outcome_result, o.flagged AS outcome_flagged, {government} AS government_outcome"
		outcome_join = f"LEFT JOIN LATERAL {decision_results.results_table(db, 'case_id = c.id')} o ON true"
	statement = sql_text(
		f"""
		SELECT
			c.id, c.title, c.citation, c.court, c.date,
			{v3_read.SQL_JUDGE if v3_read.enabled() else OLD_JUDGE_SQL} AS judge,
			{outcome_columns},
			{minister_expression} AS minister,
			{citation_count} AS matching_citations
			,{match_label} AS matched_on
			,{snippet_sql} AS snippet
		FROM cases c
		{outcome_join}
		WHERE c.id IN :page_ids
		"""
	).bindparams(bindparam("page_ids", expanding=True))
	facets = facets if held else (
		_search_facets(db, shared_clause, own_filters, params, cohort_ids, count_outcomes)
		if include_facets and offset == 0 and not search_full_text
		else {}
	)
	if cohort_ids is not None:
		id_statement = id_statement.bindparams(bindparam("cohort_ids", expanding=True))
	slow_text_scan = bool(query) and search_full_text and not query_uses_operators and not paragraph_case_ids
	try:
		if slow_text_scan:
			# No paragraph index hits: the whole-text scan is bounded so a demo never hangs.
			db.execute(sql_text(f"SET LOCAL statement_timeout = {int(SEARCH_SCAN_TIMEOUT_MS)}"), {})
		page_ids = held_page if held else [int(row["id"]) for row in db.execute(id_statement, params).mappings().all()]
	except OperationalError as error:
		if "statement timeout" not in str(error).lower() and "canceling statement" not in str(error).lower():
			raise
		db.rollback()
		raise HTTPException(
			status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
			detail="That search was too broad to finish in time. Add more specific words or untick full-text search.",
		) from error
	by_id = (
		{int(row["id"]): row for row in db.execute(statement, {**params, "page_ids": page_ids}).mappings().all()}
		if page_ids
		else {}
	)
	rows = [by_id[case_id] for case_id in page_ids if case_id in by_id]
	paragraph_snippets = _paragraph_snippets(db, rows, paragraph_best_chunk, query) if paragraph_best_chunk else _ranked_snippets(db, rows, best_paragraph, query) if best_paragraph else {}
	citation_counts = _page_citation_counts(db, [int(row["id"]) for row in rows]) if include_citation_stats else {}
	if held and not include_citation_stats:
		# cheap to give at once, so that the page does not have to ask for them
		citation_counts = {case_id: {"cited_by_cases": int(held.cited_by[at])} for case_id, at in zip(page_ids, held.places(page_ids))}
	case_types = _page_case_types(db, [int(row["id"]) for row in rows])
	return {
		"facets": facets,
		"results": [
			{
				"case_id": int(row["id"]),
				"title": row["title"],
				"citation": row["citation"],
				"court": row["court"],
				"date": shown_date(row["citation"], row["date"]),
				"judge": row["judge"],
				"minister": row["minister"],
				"decision_outcome": row["decision_outcome"] if "decision_outcome" in row else decision_results.words(row["outcome_kind"], row["outcome_result"], row["outcome_flagged"]),
				"government_outcome": row["government_outcome"],
				"matching_citations": int(row["matching_citations"] or 0),
				"citation_mentions": citation_counts.get(int(row["id"]), {}).get("citation_mentions", 0),
				"unique_cited_authorities": citation_counts.get(int(row["id"]), {}).get("unique_cited_authorities", 0),
				"resolved_target_cases": citation_counts.get(int(row["id"]), {}).get("resolved_target_cases", 0),
				"cited_by_cases": citation_counts.get(int(row["id"]), {}).get("cited_by_cases", 0 if include_citation_stats else None),
				"case_type": case_types.get(int(row["id"])),
				"matched_on": row.get("matched_on", "Metadata"),
				"paragraph_matches": paragraph_counts.get(int(row["id"])) or None,
				"snippet": clean_search_snippet(row.get("snippet") or paragraph_snippets.get(int(row["id"]))),
			}

			for row in rows
		],
		"limit": limit,
		"offset": offset,
		# Plain words are searched as typed; only a query that uses operators is explained term by term.
		"query_echo": parsed_query["echo"] if query_uses_operators or not query or parsed_query["issues"] else f"search: {query}",
		"matched_in": "text" if paragraph_case_ids else "file number" if docket and not query_uses_operators else None,
		"notice": " ".join(notices) or None,
	}


def _paragraph_snippets(db: Session, rows: list[Any], best_chunk: dict[int, int], query: str = "") -> dict[int, str]:
	"""Each page result's best-matching paragraph, cut around the typed words when they stand there as typed (else its
	opening), so a search of the text shows why a case matched."""
	chunk_ids = [best_chunk[int(row["id"])] for row in rows if int(row["id"]) in best_chunk]
	if not chunk_ids:
		return {}
	try:
		found = db.execute(
			sql_text(
				"SELECT id, SUBSTRING(text FROM GREATEST(POSITION(:typed IN LOWER(text)) - 120, 1) FOR 320) AS excerpt "
				"FROM case_chunks WHERE id = ANY(CAST(:ids AS integer[]))"
			),
			{"ids": chunk_ids, "typed": query.lower() or " "},
		).mappings().all()
	except Exception:
		return {}
	by_chunk = {int(item["id"]): str(item["excerpt"] or "") for item in found}
	return {case_id: by_chunk[chunk_id] for case_id, chunk_id in best_chunk.items() if chunk_id in by_chunk}


def _ranked_snippets(db: Session, rows: list[Any], best_paragraph: dict[int, tuple[int, int]], query: str) -> dict[int, str]:
	"""Each page result's best paragraph (pipeline v3), cut to the part that holds most of the typed words."""
	wanted = {best_paragraph[int(row["id"])]: int(row["id"]) for row in rows if int(row["id"]) in best_paragraph}
	if not wanted:
		return {}
	found = db.execute(
		sql_text(
			"SELECT p.version_id, p.paragraph_index, p.text FROM ingest_v2.paragraphs p JOIN unnest(CAST(:versions AS bigint[]), CAST(:places AS integer[])) "
			"AS w(version_id, paragraph_index) ON w.version_id = p.version_id AND w.paragraph_index = p.paragraph_index"
		),
		{"versions": [version for version, _ in wanted], "places": [place for _, place in wanted]},
	).mappings().all()
	return {wanted[int(r["version_id"]), int(r["paragraph_index"])]: ranked_search.excerpt(str(r["text"] or ""), query) for r in found}


def clean_search_snippet(raw: str | None) -> str | None:
	"""Tidy a stored text excerpt for a result card: collapse whitespace and mark the cut ends (one that opens with its
	paragraph number is not cut there)."""
	text = " ".join((raw or "").split())
	if not text:
		return None
	return f"{text}\u2026" if re.match(r"\[\d+\] ", text) else f"\u2026{text}\u2026"


MINISTER_MENU_MIN_CASES = 3


def clean_minister_options(rows: list[tuple[str, int]]) -> list[str]:
	"""Collapse the minister / government party list for the filter menu.

	Rows are (name, number of cases). Names that differ only by case or spacing become one entry (the most
	common spelling); names with no letters (years such as "1966") are dropped; a rare name that is a near
	copy of a much more common one (a typo such as "Atorney General") is dropped from the menu. The cases
	themselves are untouched, and the filter still matches by text.
	"""
	import difflib

	merged: dict[str, tuple[str, int]] = {}
	for name, count in rows:
		display = " ".join(str(name or "").split())
		if not display or not any(ch.isalpha() for ch in display):
			continue
		key = display.casefold()
		best, total = merged.get(key, (display, 0))
		if count > total and total:
			best = display
		merged[key] = (best if total else display, total + int(count))
	ordered = sorted(merged.values(), key=lambda item: -item[1])
	kept: list[tuple[str, int]] = []
	for display, count in ordered:
		duplicate = any(
			count * 5 <= other_count
			and difflib.SequenceMatcher(None, display.casefold(), other.casefold()).ratio() >= 0.88
			for other, other_count in kept
		)
		# The filter matches by text, so a rare longer spelling ("Minister of Citizenship and Immigration" next to
		# "Citizenship and Immigration") is already found by the common shorter one; one-off names are not worth a menu line.
		covered = any(
			count * 5 <= other_count and other.casefold() in display.casefold() and other.casefold() != display.casefold()
			for other, other_count in kept
		)
		if not duplicate and not covered and count >= MINISTER_MENU_MIN_CASES:
			kept.append((display, count))
	return sorted((display for display, _ in kept), key=str.casefold)


def fetch_analytics_search_ministers(db: Session) -> dict[str, list[str]]:
	rows = db.execute(
		sql_text(
			"""
			SELECT TRIM(SUBSTRING(title FROM 'Canada [(]([^)]*)[)]')) AS minister, COUNT(*) AS n
			FROM cases
			WHERE SUBSTRING(title FROM 'Canada [(]([^)]*)[)]') IS NOT NULL
			AND NOT EXISTS (
				SELECT 1 FROM case_type_labels ctl WHERE ctl.case_id = cases.id
				AND ctl.taxonomy_version = :case_type_version AND ctl.status = 'not_immigration'
			)
			GROUP BY 1
			"""
		),
		{"case_type_version": TAXONOMY_VERSION},
	).all()
	return {"ministers": clean_minister_options([(str(name), int(n)) for name, n in rows if name])}


def _search_case_detail_v3(db: Session, case: Case, full_text: str) -> dict[str, Any]:
	"""The case panel beside the reader, from the v3 tables (ILIT_READ_V3)."""
	rows = [r for r in v3_read.citations(db, case.id) if r["kind"] != "statute"]
	highlights = [
		{
			"text": r["citation_text"],
			"normalized": r["normalized"],
			"offset_start": r["offset_start"],
			"offset_end": r["offset_end"],
			"target_case_id": r["target_case_id"],
			"target_title": r["target_title"],
			"target_citation": r["target_citation"],
		}
		for r in rows
		if r["offset_start"] is not None and r["offset_end"] is not None and r["offset_end"] > r["offset_start"]
	]
	unique = {(r["normalized"] or r["citation_text"] or "").strip() for r in rows} - {""}
	found = decision_results.one(db, case.id) or {}
	gov = v3_read.government(db, case.id)
	return {
		"case": {
			"id": case.id,
			"title": case.title,
			"citation": case.citation,
			"court": case.court,
			"date": shown_date(case.citation, case.date),
			"judge": v3_read.panel_judge(db, case.id),
			"decision_outcome": decision_results.words(found.get("kind"), found.get("result"), found.get("flagged")),
			"outcome_quote": found.get("quote"),
			"government_outcome": gov["result"],
			"government_role": gov["role"],
			"full_text": full_text,
		},
		"citation_metrics": {
			"citation_mentions": len(rows),
			"unique_cited_authorities": len(unique),
			"resolved_target_cases": len({r["target_case_id"] for r in rows if r["target_case_id"]}),
		},
		"citations": highlights,
	}


def fetch_analytics_search_case_detail(db: Session, case_id: int) -> dict[str, Any]:
	case = db.scalar(select(Case).where(Case.id == case_id))
	if case is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
	full_text = case.full_text or case.summary or ""
	if v3_read.enabled():
		return _search_case_detail_v3(db, case, full_text)
	reader_extracted = (case.metadata_json or {}).get("reader_extracted")
	metadata: dict[str, Any] = reader_extracted if isinstance(reader_extracted, dict) else {}
	citation_rows = list(
		db.scalars(
			select(Citation)
			.options(joinedload(Citation.target_case).load_only(Case.id, Case.title, Case.citation))
			.where(Citation.source_case_id == case.id)
			.order_by(Citation.id)
		)
	)
	chunk_ids = {citation.chunk_id for citation in citation_rows if citation.chunk_id is not None}
	chunks = (
		list(
			db.scalars(
				select(CaseChunk)
				.where(CaseChunk.id.in_(chunk_ids))
				.order_by(CaseChunk.chunk_index, CaseChunk.id)
			)
		)
		if chunk_ids
		else []
	)
	chunk_starts: dict[int, int] = {}
	search_start = 0
	for chunk in chunks:
		chunk_text = chunk.text or ""
		chunk_start = full_text.find(chunk_text, search_start)
		if chunk_start < 0:
			chunk_start = full_text.find(chunk_text)
		if chunk_start < 0:
			continue
		chunk_starts[chunk.id] = chunk_start
		search_start = max(search_start, chunk_start + len(chunk_text))
	highlights = []
	for citation in citation_rows:
		if citation.chunk_id is None:
			continue
		chunk_start = chunk_starts.get(citation.chunk_id)
		if chunk_start is None or citation.offset_start is None or citation.offset_end is None:
			continue
		start = chunk_start + citation.offset_start
		end = chunk_start + citation.offset_end
		if start < 0 or end <= start or end > len(full_text):
			continue
		highlights.append(
			{
				"text": citation.citation_text,
				"normalized": citation.normalized_citation,
				"offset_start": start,
				"offset_end": end,
				"target_case_id": citation.target_case_id,
				"target_title": citation.target_case.title if citation.target_case else None,
				"target_citation": citation.target_case.citation if citation.target_case else None,
			}
		)
	unique_cited_authorities = {
		(citation.normalized_citation or citation.citation_text or "").strip()
		for citation in citation_rows
		if (citation.normalized_citation or citation.citation_text or "").strip()
	}
	resolved_target_cases = {
		citation.target_case_id
		for citation in citation_rows
		if citation.target_case_id is not None
	}
	return {
		"case": {
			"id": case.id,
			"title": case.title,
			"citation": case.citation,
			"court": case.court,
			"date": case.date,
			"judge": metadata.get("judge"),
			"decision_outcome": metadata.get("decision outcome"),
			"government_outcome": metadata.get("government outcome"),
			"government_role": metadata.get("government role"),
			"full_text": full_text,
		},
		"citation_metrics": {
			"citation_mentions": len(citation_rows),
			"unique_cited_authorities": len(unique_cited_authorities),
			"resolved_target_cases": len(resolved_target_cases),
		},
		"citations": highlights,
	}


def fetch_tag_trends_by_year(db: Session) -> dict[str, Any]:
	"""Tag frequency trends by year: top tags over time."""
	year_col = func.extract('year', Case.date).label('year')
	count_col = func.count(func.distinct(CaseTag.case_id)).label('case_count')
	query = select(
		year_col,
		CaseTag.category,
		CaseTag.value,
		count_col,
		func.count(CaseTag.id).label('tag_mentions'),
	).join(
		Case, CaseTag.case_id == Case.id
	).where(
		CaseTag.taxonomy_version == ACTIVE_TAG_TAXONOMY_VERSION
	).group_by(
		year_col, CaseTag.category, CaseTag.value
	).order_by(
		year_col.desc(), count_col.desc()
	)
	rows = db.execute(query).all()
	trends = {}
	for year, category, value, case_count, tag_mentions in rows:
		year_str = str(int(year)) if year else 'Unknown'
		if year_str not in trends:
			trends[year_str] = []
		trends[year_str].append({
			'category': category,
			'value': value,
			'case_count': case_count,
			'tag_mentions': tag_mentions,
		})
	return trends


def fetch_tag_by_judge(db: Session) -> dict[str, Any]:
	"""Judge specialization: most common tags per judge."""
	count_col = func.count(func.distinct(CaseTag.case_id)).label('case_count')
	query = select(
		JudgeProfile.display_name,
		CaseTag.category,
		CaseTag.value,
		count_col,
	).join(
		Case, CaseTag.case_id == Case.id
	).join(
		CaseJudgeProfile, CaseJudgeProfile.case_id == Case.id
	).join(
		JudgeProfile, JudgeProfile.id == CaseJudgeProfile.judge_profile_id
	).where(
		CaseTag.taxonomy_version == ACTIVE_TAG_TAXONOMY_VERSION,
	).group_by(
		JudgeProfile.display_name, CaseTag.category, CaseTag.value
	).having(
		func.count(func.distinct(CaseTag.case_id)) >= 2
	).order_by(
		JudgeProfile.display_name, count_col.desc()
	)
	rows = db.execute(query).all()
	judge_tags = {}
	for judge, category, value, case_count in rows:
		if judge not in judge_tags:
			judge_tags[judge] = []
		judge_tags[judge].append({
			'category': category,
			'value': value,
			'case_count': case_count,
		})
	return judge_tags


def fetch_tag_frequency(db: Session) -> list[dict[str, Any]]:
	"""Overall tag frequency across corpus."""
	count_col = func.count(func.distinct(CaseTag.case_id)).label('case_count')
	query = select(
		CaseTag.category,
		CaseTag.value,
		count_col,
		func.count(CaseTag.id).label('tag_mentions'),
	).where(
		CaseTag.taxonomy_version == ACTIVE_TAG_TAXONOMY_VERSION
	).group_by(
		CaseTag.category, CaseTag.value
	).order_by(
		count_col.desc()
	).limit(100)
	rows = db.execute(query).all()
	return [
		{
			'category': category,
			'value': value,
			'case_count': case_count,
			'tag_mentions': tag_mentions,
		}
		for category, value, case_count, tag_mentions in rows
	]


def fetch_all_tag_analytics(db: Session) -> dict[str, Any]:
	"""Aggregate all tag analytics data."""
	trends = fetch_tag_trends_by_year(db)
	judge_tags = fetch_tag_by_judge(db)
	frequency = fetch_tag_frequency(db)

	# Summary stats
	total_tags_query = select(
		func.count(func.distinct(CaseTag.category + ':' + CaseTag.value))
	).where(
		CaseTag.taxonomy_version == ACTIVE_TAG_TAXONOMY_VERSION
	)
	total_tags = db.execute(total_tags_query).scalar() or 0

	unique_cases_query = select(
		func.count(func.distinct(CaseTag.case_id))
	).where(
		CaseTag.taxonomy_version == ACTIVE_TAG_TAXONOMY_VERSION
	)
	unique_cases_tagged = db.execute(unique_cases_query).scalar() or 0

	unique_categories_query = select(
		func.count(func.distinct(CaseTag.category))
	).where(
		CaseTag.taxonomy_version == ACTIVE_TAG_TAXONOMY_VERSION
	)
	unique_categories = db.execute(unique_categories_query).scalar() or 0

	return {
		'trends': trends,
		'judge_tags': judge_tags,
		'frequency': frequency,
		'summary': {
			'total_tags': total_tags,
			'unique_cases_tagged': unique_cases_tagged,
			'unique_categories': unique_categories,
		}
	}


# Cached wrapper functions for analytics endpoints

def fetch_about_stats(db: Session) -> tuple[dict[str, int], bool]:
	"""Fetch about-page statistics with TTL caching.

	Returns tuple of (result, was_hit) where was_hit is True for cache hit.
	"""
	cache = get_analytics_cache()
	cached_value, was_hit = cache.get("about_stats")

	if was_hit:
		return cached_value, True

	# An hour-old copy is served at once while the next one is counted, so no visitor waits for the count (5 s).
	result = cached_slow_result("about_stats", _fetch_about_stats_impl, db)
	cache.set("about_stats", result)
	return result, False


def fetch_fc_activity_analytics(
	db: Session,
	*,
	x: str = "year",
	group_by: str = "full_history_resolution",
	year_from: int | None = None,
	year_to: int | None = None,
	city: str = "",
	source_type: str = "",
) -> tuple[dict[str, Any], bool]:
	"""Fetch FC activity analytics with TTL caching.

	Returns tuple of (result, was_hit). Cache key includes all normalized parameters.
	"""
	cache = get_analytics_cache()
	cached_value, was_hit = cache.get(
		"fc_activity_analytics",
		x=x,
		group_by=group_by,
		year_from=year_from,
		year_to=year_to,
		city=city,
		source_type=source_type,
	)

	if was_hit:
		return cached_value, True

	result = _fetch_fc_activity_analytics_impl(
		db,
		x=x,
		group_by=group_by,
		year_from=year_from,
		year_to=year_to,
		city=city,
		source_type=source_type,
	)
	cache.set(
		"fc_activity_analytics",
		result,
		x=x,
		group_by=group_by,
		year_from=year_from,
		year_to=year_to,
		city=city,
		source_type=source_type,
	)
	return result, False


def fetch_judge_profiles(
	db: Session,
	*,
	q: str = "",
	limit: int = 50,
) -> tuple[list[dict[str, Any]], bool]:
	"""Fetch judge profiles list with TTL caching.

	Returns tuple of (result, was_hit). Cache key includes all normalized parameters.
	"""
	cache = get_analytics_cache()
	cached_value, was_hit = cache.get(
		"judge_profiles",
		q=q,
		limit=limit,
	)

	if was_hit:
		return cached_value, True

	result = _fetch_judge_profiles_impl(
		db,
		q=q,
		limit=limit,
	)
	cache.set(
		"judge_profiles",
		result,
		q=q,
		limit=limit,
	)
	return result, False
def fetch_issue_brief(db: Session, tag: str) -> dict[str, Any]:
	"""Build an issue brief from active-taxonomy tags and stored case outcomes/citations."""
	category, separator, value = tag.partition(":")
	if not separator or not category.strip() or not value.strip():
		return _empty_issue_brief(tag)

	tagged_case_ids = (
		select(CaseTag.case_id)
		.where(
			CaseTag.category == category.strip(),
			CaseTag.value == value.strip(),
			CaseTag.taxonomy_version == ACTIVE_TAG_TAXONOMY_VERSION,
		)
		.distinct()
		.subquery()
	)
	cases = db.scalars(
		select(Case)
		.where(Case.id.in_(select(tagged_case_ids.c.case_id)))
		.order_by(Case.date, Case.id)
	).all()

	year_data: dict[int | None, dict[str, Any]] = {}
	court_counts: dict[str, int] = {}
	decision_links: list[dict[str, Any]] = []
	for case in cases:
		year = case.date.year if case.date else None
		group = year_data.setdefault(year, {"decision_count": 0, "outcomes": {}})
		group["decision_count"] += 1
		metadata = case.metadata_json if isinstance(case.metadata_json, dict) else {}
		reader_metadata = metadata.get("reader_extracted")
		reader_metadata = reader_metadata if isinstance(reader_metadata, dict) else {}
		outcome = reader_metadata.get("decision outcome")
		outcome = str(outcome).strip() if outcome else "unclassified"
		if not outcome:
			outcome = "unclassified"
		group["outcomes"][outcome] = group["outcomes"].get(outcome, 0) + 1
		court = (case.court or "").strip() or "Unspecified"
		court_counts[court] = court_counts.get(court, 0) + 1
		decision_links.append(
			{
				"case_id": case.id,
				"title": case.title,
				"citation": case.citation,
				"date": case.date.isoformat() if case.date else None,
				"year": year,
				"court": court,
				"outcome": outcome,
				"url": f"/case-reader?case_id={case.id}",
			}
		)

	years: list[dict[str, Any]] = []
	for year in sorted(year_data, key=lambda item: (item is None, item or 0)):
		group = year_data[year]
		denominator = group["decision_count"]
		unclassified = group["outcomes"].get("unclassified", 0)
		outcomes = [
			{
				"outcome": outcome,
				"count": count,
				"percentage": round(count / denominator * 100, 1) if denominator else 0.0,
				"unclassified_count": unclassified,
				"denominator": denominator,
			}
			for outcome, count in sorted(group["outcomes"].items())
		]
		years.append(
			{
				"year": year,
				"decision_count": denominator,
				"unclassified_count": unclassified,
				"outcome_splits": outcomes,
			}
		)

	authority_rows = db.execute(
		select(
			Case.id,
			Case.title,
			Case.citation,
			func.count(Citation.id).label("citation_occurrences"),
			func.count(func.distinct(Citation.source_case_id)).label("citing_decisions"),
		)
		.join(Citation, Citation.target_case_id == Case.id)
		.where(
			Citation.source_case_id.in_(select(tagged_case_ids.c.case_id)),
			Citation.target_case_id.is_not(None),
		)
		.group_by(Case.id, Case.title, Case.citation)
		.order_by(func.count(Citation.id).desc(), Case.id)
		.limit(10)
	).all()
	return {
		"tag": tag,
		"decision_count": len(cases),
		"semantics": {
			"tag_matching": "Exact category:value match in the active legal-tag taxonomy; decisions are counted once.",
			"outcomes": "Decision outcome from reader_extracted metadata; missing/blank values are unclassified. Percentages use all tagged decisions in that year, including unclassified outcomes.",
			"citations": "Top authorities count stored citation occurrences with a resolved target_case_id from tagged source decisions; citing_decisions counts distinct tagged source cases. Unresolved citations and statute references are excluded.",
		},
		"years": years,
		"courts": [
			{"court": court, "decision_count": count}
			for court, count in sorted(court_counts.items(), key=lambda item: (-item[1], item[0]))
		],
		"top_authorities": [
			{
				"case_id": row.id,
				"title": row.title,
				"citation": row.citation,
				"citation_occurrences": int(row.citation_occurrences),
				"citing_decisions": int(row.citing_decisions),
				"url": f"/case-reader?case_id={row.id}",
			}
			for row in authority_rows
		],
		"decisions": decision_links,
	}


def _empty_issue_brief(tag: str) -> dict[str, Any]:
	return {
		"tag": tag,
		"decision_count": 0,
		"semantics": {
			"tag_matching": "Exact category:value match in the active legal-tag taxonomy; decisions are counted once.",
			"outcomes": "Decision outcome from reader_extracted metadata; missing/blank values are unclassified. Percentages use all tagged decisions in that year, including unclassified outcomes.",
			"citations": "Top authorities count stored citation occurrences with a resolved target_case_id from tagged source decisions; citing_decisions counts distinct tagged source cases. Unresolved citations and statute references are excluded.",
		},
		"years": [],
		"courts": [],
		"top_authorities": [],
		"decisions": [],
	}
