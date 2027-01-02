import os
import json
import math
import csv
import io
import re
from datetime import datetime, timezone
import httpx
from datetime import datetime
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from docx import Document
from pydantic import BaseModel, Field
from openai import OpenAIError
from bs4 import BeautifulSoup, NavigableString
from sqlalchemy import Text, func, or_, select, text as sql_text
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select
from .citation_source import incoming_citations, outgoing_citations
from .models import ParagraphSimilarityCoverage, ParagraphSimilarityResponse
from . import appeal_history, v3_read
from .paragraph_similarity import similar_paragraphs
from .precedent_finder import (
	MAX_BODY_BYTES as PRECEDENT_BODY_BYTES,
	MAX_CHARACTERS as PRECEDENT_CHARACTERS,
	NO_STORE as PRECEDENT_NO_STORE,
	find_precedents,
)
from .pages.precedent_finder import precedent_finder_page_html
from .markup_export import Comment as MarkupComment, build_markup_docx
from .alert_digest import (
	build_alert_digest,
	partition_matches,
	render_digest_html,
)
from .prompt_registry import get_prompt
from .case_summary import router as case_summary_router
from .case_summary_card import router as case_summary_card_router
from .similar_cases import router as similar_cases_router
from .citation_treatment_service import citation_treatment_summary

try:
	import yaml
except Exception:  # pragma: no cover
	yaml = None

from .citation_map import (
	case_authority_map as _case_authority_map,
	citation_authority_signals as _citation_authority_signals,
	citation_completion_suggestions as _citation_completion_suggestions,
	citation_doctrine_shifts as _citation_doctrine_shifts,
	citation_edge_summary as _citation_edge_summary,
	citation_cross_court_flow as _citation_cross_court_flow,
	citation_hidden_bridges as _citation_hidden_bridges,
	citation_authority_lifecycle as _citation_authority_lifecycle,
	citation_inheritance_chains as _citation_inheritance_chains,
	citation_missing_authorities as _citation_missing_authorities,
	citation_position_profiles as _citation_position_profiles,
	citation_shift_dashboard as _citation_shift_dashboard,
	citation_contextual_paths as _citation_contextual_paths,
	case_legal_tags as _case_legal_tags,
	citation_contexts as _citation_contexts,
	citation_issue_map as _citation_issue_map,
	citation_landmark_candidates as _citation_landmark_candidates,
	citation_paths as _citation_paths,
	citation_map_summary as _citation_map_summary,
	citation_map_topics as _citation_map_topics,
	citation_intelligence_overview as _ci_overview,
	citation_intelligence_timeline as _ci_timeline,
	citation_intelligence_outcomes as _ci_outcomes,
	citation_intelligence_courts as _ci_courts,
	citation_intelligence_judges as _ci_judges,
	citation_intelligence_statutes as _ci_statutes,
	citation_intelligence_table as _ci_table,
	citation_neighborhood as _citation_neighborhood,
	citation_replacement_trend as _citation_replacement_trend,
	citation_surprise_feed as _citation_surprise_feed,
	common_citing_cases as _common_citing_cases,
	co_cited_authorities as _co_cited_authorities,
	search_citation_cases as _search_citation_cases,
	similar_cases_by_authority as _similar_cases_by_authority,
	top_authorities as _top_authorities,
)
from .text_generation_providers import (
	TextGenerationConfigurationError,
	get_text_generation_provider,
)
from .ai_mode import AI_DISABLED_MESSAGE, enhanced_mode, mode_status, search_downgrade_reason
from .pages.citation_map import citation_map_html
from .pages.citation_pass import citation_pass_page_html
from .pages.data_explorer import data_explorer_page_html
from .pages.live_analysis import live_analysis_page_html
from .pages.deidentify import deidentify_page_html
from .pages.issue_brief import issue_brief_page_html
from .pages.case_compare import case_compare_page_html
from .case_comparison import fetch_case_comparison
from .case_compare import MAX_CASE_INPUT_CHARS, compare_case_inputs, resolve_case_input
from .pages.memo_citation_check import memo_citation_check_page_html
from .pages.prototype import prototype_page_html
from .pages.quick_search import quick_search_page_html
from .pages.research import research_page_html
from .pages.saved_searches import saved_searches_page_html
from .pages.tag_finder import tag_finder_page_html
from .pages.theme_explorer import theme_explorer_page_html
from . import issue_match
from .live_analysis import MAX_DOCX_BYTES, analyze_document, extract_document, paragraphs_from_pasted_text
from .live_reader import build_live_reader_payload
from .memo_citation_check import analyze_memo_citations
from .deidentify import deidentify_text, reidentify_text, text_from_upload, text_to_docx
from . import resource_limits
from .pages.testing import testing_page_html
from .pages.statute_library import statute_library_page_html
from .pages.statute_viewer import statute_viewer_page_html
from .statute_consideration import router as statute_consideration_router
from .statute_sections import router as statute_sections_router
from .statute_versioning import find_statute_version_at_date, get_statute_version_label
from .citations import build_a2aj_case_map as _build_a2aj_case_map
from .citations import compute_citation_metrics as _compute_citation_metrics
from .citations import convert_a2aj_edges_to_local as _convert_a2aj_edges_to_local
from .citations import extract_case_citation_matches
from .citations import extract_statute_reference_matches
from .citations import parse_legislation_citation
from .citations import extract_raw_citation_matches
from .citations import is_self_case_name_match
from .citations import RawCitationMatch
from .metadata import extract_metadata_observations
from .database import (
	Case,
	CaseChunk,
	CaseChunkEmbedding,
	CaseSource,
	CaseTag,
	JudgeProfile,
	CaseJudgeProfile,
	Citation,
	CitationMetrics,
	FCProceduralHistory,
	FCActivityCase,
	FCActivityClassification,
	FCActivityDocument,
	IngestionRun,
	LegislationDocument,
	LegislationSection,
	SavedSearch,
	SearchAlert,
	StatuteReference,
	Statute,
	StatuteVersion,
	StatuteSection,
	get_db,
)
from .embedding_providers import SentenceTransformerEmbeddingProvider
from .database import A2AJCase, A2AJCaseMap, A2AJCitationEdge
from .ingestion import merge_case_record
from .contextual_intelligence import (
	compute_case_thematic_signature,
	fetch_case_contextual_anchors,
	fetch_statute_tag_affinity,
	fetch_theme_breakdown,
	fetch_theme_catalog,
	find_thematically_similar_cases,
)
from .analytics_service import (
	FC_ACTIVITY_DISPLAY_START_YEAR,
	FC_CITY_PROVINCE,
	_ANALYTICS_FIELDS,
	_analytics_case_order_sql,
	_government_party,
	_judge_outcome_counts,
	_profile_reader_metadata,
	fetch_about_stats,
	fetch_about_library,
	fetch_all_tag_analytics,
	fetch_analytics_search_case_detail,
	fetch_analytics_search_cases,
	fetch_tag_suggestions,
	fetch_page_citation_counts,
	fetch_analytics_search_ministers,
	fetch_data_explorer_analytics,
	fetch_fc_activity_breakdowns,
	fetch_fc_activity_analytics,
	fetch_fc_activity_flow,
	fetch_fc_activity_timeline,
	fetch_fc_history_imm,
	fetch_judge_profile_by_slug,
	fetch_judge_profile_issues,
	fetch_judge_comparison,
	fetch_judge_profiles,
	fetch_issue_brief,
	cached_slow_result,
	fetch_outcomes_by_year,
)
from .fc_activity_insights import (
	fetch_fc_activity_case,
	fetch_fc_activity_counsel,
	fetch_fc_activity_dashboard,
	fetch_fc_activity_insights,
	fetch_fc_activity_judges,
	fetch_fc_activity_motions,
)
from .reader_service import (
	build_case_citation_pass,
	build_case_citation_pass_detail,
	build_case_evidence,
	build_case_reader_data,
	get_case_paragraph_texts as _get_case_paragraph_texts,
	get_case_statute_references as _get_case_statute_references,
	get_case_metadata_pass as _get_case_metadata_pass_impl,
	_build_metadata_pass_normalized_rows,
	_build_reader_extracted_metadata,
	_build_reader_inferred_tags,
	_citation_pass_chunks,
	_is_irpa_irpr_reference,
	_is_statute_like_label,
	_legislation_url_for_reference,
	_stored_case_citation_details,
	_stored_statute_reference_details,
)
from .position_tags import case_positions
from .case_frame_store import case_frame as _case_frame
from .reader_layers import case_issue_map as _case_issue_map, case_paragraph_notes as _case_paragraph_notes, case_note_links as _case_note_links
from .case_reader_ui import (
	statute_viewer_page_html,
)
from .discussion_units_sandbox import (
	discussion_units_sandbox_page_html,
	load_discussion_unit_cohort,
	load_paragraph_assessments,
	require_discussion_unit_case,
	search_cohort_assessments,
	compare_cohort_assessments,
	search_discussion_unit_cases,
)
from .search_service import (
	AI_ROLLOUT,
	EMBEDDING_DIMENSIONS,
	EMBEDDING_MODEL,
	execute_grouped_chunk_search,
	execute_search_cases,
	execute_search_chunks,
	execute_search_paragraphs,
	execute_search_chunks_local,
	_apply_case_filters,
	_case_lexical_rank_expr,
	_case_match_source,
	_case_search_document,
	_chunk_lexical_rank_expr,
	_chunk_search_document,
	_effective_search_mode,
	_embed,
	_env_bool,
	_load_ai_rollout_flags,
	_local_embedding_provider,
	_party_filter_terms,
	_validate_search_ranges,
)
from .query_embedding_providers import embed_case_summary, get_search_embedding_status
from .models import (
	MarkupExportRequest,
	DiscoveredThemeResponse,
	ThemeDiscoveryResponse,
	ThemeOccurrenceResponse,
	CaseIngestRequest,
	CaseMergeResponse,
	CaseReaderChunkResponse,
	CaseReaderCitationResponse,
	LegislationCaseOccurrenceResponse,
	LegislationSectionCaseResponse,
	LegislationSectionLookupResponse,
	LegislationSectionResponse,
	CaseReaderDataResponse,
	CaseReaderMetadataFieldResponse,
	CaseReaderTagResponse,
	CaseResponse,
	CaseSearchRequest,
	CaseSearchResponse,
	CaseSourceResponse,
	InventoryResponse,
	InventorySourceSummary,
	InventoryCaseResponse,
	LocalChunkSearchRequest,
	LiveAnalysisResponse,
	A2AJCaseMapResponse,
	A2AJCaseResponse,
	A2AJCitationEdgeResponse,
	CitationMapAuthorityResponse,
	CitationMapAuthoritySignalResponse,
	CitationMapAuthorityLifecycleResponse,
	CitationMapCaseNode,
	CitationMapCompletionSuggestionResponse,
	CitationMapCoCitationResponse,
	CitationMapCommonCiterResponse,
	CitationMapContextualPathResponse,
	CitationMapContextResponse,
	CitationMapCourtFlowResponse,
	CitationMapEdgeSummaryResponse,
	CitationMapHiddenBridgeResponse,
	CitationMapInheritanceChainResponse,
	CitationMapLandmarkCandidateResponse,
	CitationMapLegalTagResponse,
	CitationMapMissingAuthorityResponse,
	CitationMapPathResponse,
	CitationMapPositionProfileResponse,
	CitationMapReplacementResponse,
	CitationMapShiftDashboardResponse,
	CitationMapSurpriseResponse,
	CitationMapTopicResponse,
	CitationIssueMapResponse,
	CitationMapNeighborhoodResponse,
	CitationMapSimilarCaseResponse,
	CitationMapSummaryResponse,
	CitationMetricsResponse,
	CitationResponse,
	ChunkGroupSearchRequest,
	ChunkPassage,
	ChunkSearchResponse,
	GroupedChunkCaseResponse,
	GroupedChunkSearchResponse,
	MemoCitationCheckResponse,
	ResearchRequest,
	ResearchResponse,
	ResearchSource,
	SavedSearchCreateRequest,
	SavedSearchDetailResponse,
	SavedSearchResponse,
	SavedSearchUpdateRequest,
	SearchAlertResponse,
	SearchDigestResponse,
)

def _data_explorer_page_html() -> str:
	"""Render the active Data Explorer page."""
	from .judge_feature import hide_judge_profiles_in_page
	from .site_view import apply_demo_view_to_page

	return apply_demo_view_to_page(hide_judge_profiles_in_page(data_explorer_page_html()))

router = APIRouter(tags=["cases"])
router.include_router(statute_consideration_router)
router.include_router(statute_sections_router)
router.include_router(case_summary_router)
router.include_router(case_summary_card_router)
router.include_router(similar_cases_router)


@router.get("/api/search-embedding-status")
def search_embedding_status() -> dict[str, str | int | bool | None]:
	return get_search_embedding_status()


async def _read_upload_bounded(file: UploadFile) -> bytes:
	"""Read no more than the configured upload limit plus one detection byte."""
	chunks: list[bytes] = []
	total = 0
	limit = resource_limits.MAX_UPLOAD_BYTES
	while True:
		chunk = await file.read(min(64 * 1024, limit - total + 1))
		if not chunk:
			return b"".join(chunks)
		total += len(chunk)
		if total > limit:
			raise HTTPException(
				status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
				detail=resource_limits.upload_limit_message(),
			)
		chunks.append(chunk)
PROTOTYPE_SET_NAME = "immigration_334_v1"

PROTOTYPE_IDS_CSV = Path(__file__).resolve().parent.parent / "data" / "eval" / "prototype_case_ids_v1.csv"
PROTOTYPE_EDGES_CSV = Path(__file__).resolve().parent.parent / "data" / "eval" / "reports" / "prototype_v1_citation_edges.csv"
FC_PRIORITY_CASE_MAP_CSV = Path(__file__).resolve().parent.parent / "data" / "eval" / "fc_priority_seed_case_map.csv"


@lru_cache(maxsize=4)
def _load_review_case_ids(csv_path: str) -> list[int]:
	path = Path(csv_path)
	if not path.exists():
		return []
	case_ids: list[int] = []
	seen_ids: set[int] = set()
	with path.open("r", encoding="utf-8-sig", newline="") as handle:
		reader = csv.DictReader(handle)
		for row in reader:
			if str(row.get("status") or "") != "matched":
				continue
			raw = str(row.get("local_case_id") or "").strip()
			if raw.isdigit():
				case_id = int(raw)
				if case_id in seen_ids:
					continue
				seen_ids.add(case_id)
				case_ids.append(case_id)
	return case_ids


def _review_fc_priority_cases(db: Session, limit: int) -> list[dict[str, Any]]:
	case_ids = _load_review_case_ids(str(FC_PRIORITY_CASE_MAP_CSV))
	if not case_ids:
		return []
	rows = list(db.scalars(select(Case).where(Case.id.in_(case_ids))))
	rows_by_id = {row.id: row for row in rows}
	ordered_rows = [rows_by_id[case_id] for case_id in case_ids if case_id in rows_by_id]
	if limit > 0:
		ordered_rows = ordered_rows[:limit]
	metrics_by_case = {
		row.case_id: row
		for row in db.scalars(select(CitationMetrics).where(CitationMetrics.case_id.in_([case.id for case in ordered_rows])))
	}
	return [
		{
			"case_id": case.id,
			"title": case.title,
			"citation": case.citation,
			"court": case.court,
			"date": case.date,
			"in_degree": int(getattr(metrics_by_case.get(case.id), "in_degree", 0) or 0),
			"out_degree": int(getattr(metrics_by_case.get(case.id), "out_degree", 0) or 0),
			"pagerank": getattr(metrics_by_case.get(case.id), "pagerank", None),
		}
		for case in ordered_rows
	]


PROTOTYPE_TOPIC_PATTERNS: dict[str, tuple[str, ...]] = {
	"refugee_protection": (
		r"\brefugee\b",
		r"\basylum\b",
		r"\bconvention refugee\b",
		r"\bprotected person\b",
		r"\bnon[- ]?refoulement\b",
		r"\bRPD\b",
		r"\bRAD\b",
	),
	"removal_detention": (
		r"\bremoval order\b",
		r"\bstay of removal\b",
		r"\bdeport\w*\b",
		r"\bdetention\b",
		r"\bPRRA\b",
		r"\bpre[- ]?removal risk assessment\b",
	),
	"inadmissibility_security": (
		r"\binadmissib\w*\b",
		r"\bsecurity\b",
		r"\bserious criminality\b",
		r"\bmisrepresentation\b",
		r"\borganized criminality\b",
		r"\bIRPA s\.?\s*34\b",
	),
	"family_hc": (
		r"\bfamily class\b",
		r"\bsponsorship\b",
		r"\bspouse\b",
		r"\bcommon[- ]law\b",
		r"\bhumanitarian and compassionate\b",
		r"\bH&?C\b",
		r"\bbest interests of the child\b",
	),
	"citizenship_status": (
		r"\bcitizenship\b",
		r"\bpermanent resident\b",
		r"\bresidency obligation\b",
		r"\bcertificate of citizenship\b",
	),
	"judicial_review_procedure": (
		r"\bjudicial review\b",
		r"\bprocedural fairness\b",
		r"\bnatural justice\b",
		r"\breasonableness\b",
		r"\bcorrectness\b",
		r"\bVavilov\b",
	),
}

try:
	from eyecite import get_citations
except Exception:  # pragma: no cover
	get_citations = None



def _prototype_case_ids() -> list[int]:
	if not PROTOTYPE_IDS_CSV.exists():
		return []
	ids: list[int] = []
	with PROTOTYPE_IDS_CSV.open("r", encoding="utf-8", newline="") as file_obj:
		reader = csv.DictReader(file_obj)
		for row in reader:
			raw = row.get("case_id")
			if not raw:
				continue
			try:
				ids.append(int(raw))
			except ValueError:
				continue
	return ids


def _prototype_edges_count() -> int:
	if not PROTOTYPE_EDGES_CSV.exists():
		return 0
	with PROTOTYPE_EDGES_CSV.open("r", encoding="utf-8", newline="") as file_obj:
		row_count = sum(1 for _ in file_obj)
	# subtract header
	return max(0, row_count - 1)


@router.get("/analytics/outcomes-by-year", response_model=list[dict[str, Any]])
def get_outcomes_by_year(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
	return cached_slow_result("outcomes_by_year", fetch_outcomes_by_year, db)

def _prototype_edges() -> list[tuple[int, int, str]]:
	if not PROTOTYPE_EDGES_CSV.exists():
		return []
	edges: list[tuple[int, int, str]] = []
	with PROTOTYPE_EDGES_CSV.open("r", encoding="utf-8", newline="") as file_obj:
		reader = csv.DictReader(file_obj)
		for row in reader:
			try:
				source_case_id = int(row.get("source_case_id", ""))
				target_case_id = int(row.get("target_case_id", ""))
			except ValueError:
				continue
			edges.append((source_case_id, target_case_id, row.get("normalized_citation", "") or ""))
	return edges


def _prototype_topic_scores(text: str) -> dict[str, int]:
	scores: dict[str, int] = {}
	for topic, patterns in PROTOTYPE_TOPIC_PATTERNS.items():
		score = 0
		for pattern in patterns:
			score += len(re.findall(pattern, text, flags=re.IGNORECASE))
		scores[topic] = score
	return scores


def _case_topic_keywords(case: Case) -> list[str]:
	metadata = case.metadata_json or {}
	if isinstance(metadata, dict):
		topic_keywords = metadata.get("topic_keywords")
		if isinstance(topic_keywords, list):
			values = [str(value) for value in topic_keywords if value]
			if values:
				return values
	text = " ".join(
		[
			case.title or "",
			case.summary or "",
			case.full_text or "",
			" ".join(case.cases_cited or []),
		]
	)
	scores = _prototype_topic_scores(text)
	return [topic for topic, score in scores.items() if score > 0]


def _extract_legal_citations(text: str | None) -> list[str]:
	if not text or get_citations is None:
		return []

	results: list[str] = []
	seen: set[str] = set()
	for citation in get_citations(text):
		value: str | None = None
		if hasattr(citation, "corrected_citation"):
			maybe_callable = getattr(citation, "corrected_citation")
			result = maybe_callable() if callable(maybe_callable) else maybe_callable
			value = str(result) if result is not None else None
		if not value and hasattr(citation, "matched_text"):
			maybe_callable = getattr(citation, "matched_text")
			result = maybe_callable() if callable(maybe_callable) else maybe_callable
			value = str(result) if result is not None else None
		if not value:
			value = str(citation)

		normalized = " ".join(str(value).split())
		if normalized and normalized not in seen:
			seen.add(normalized)
			results.append(normalized)
	return results


def _build_case_source(case_data: CaseIngestRequest, case_id: int, *, is_primary: bool = True) -> CaseSource:
	return CaseSource(
		case_id=case_id,
		source_type=(case_data.source_type or "unknown").strip() or "unknown",
		source_name=case_data.source_name,
		source_id=case_data.source_id,
		source_url=case_data.source_url,
		dataset_version=case_data.dataset_version,
		upstream_license=case_data.upstream_license,
		scraped_at=case_data.scraped_at,
		is_primary=is_primary,
		metadata_json=case_data.metadata_json or None,
	)


def _build_ingestion_run(case_data: CaseIngestRequest, *, records_seen: int = 1, records_ingested: int = 1) -> IngestionRun:
	return IngestionRun(
		source_type=(case_data.source_type or "unknown").strip() or "unknown",
		source_name=case_data.source_name,
		run_type="single_ingest",
		status="completed",
		records_seen=records_seen,
		records_ingested=records_ingested,
		records_updated=0,
		records_failed=0,
		metadata_json={
			"court": case_data.court,
			"citation": case_data.citation,
			"source_id": case_data.source_id,
		},
	)


@router.post("/ingest", response_model=CaseResponse, status_code=status.HTTP_201_CREATED)
def ingest_case(case_data: CaseIngestRequest, db: Session = Depends(get_db)) -> Case:
	metadata: dict[str, Any] = dict(case_data.metadata_json or {})
	extracted_citations = _extract_legal_citations(case_data.full_text or case_data.summary)
	if extracted_citations:
		metadata["extracted_citations"] = extracted_citations
	case_embedding = (
		embed_case_summary(case_data.summary)
		if (
			case_data.summary
			and AI_ROLLOUT["embed_on_ingest_enabled"]
			and enhanced_mode() != "off"
		)
		else None
	)

	case = Case(
		title=case_data.title,
		court=case_data.court,
		jurisdiction=case_data.jurisdiction,
		date=case_data.date,
		citation=case_data.citation,
		docket_number=case_data.docket_number,
		summary=case_data.summary,
		full_text=case_data.full_text,
		issues=case_data.issues,
		metadata_json=metadata or None,
		source_url=case_data.source_url,
		source_name=case_data.source_name,
		secondary_citation=case_data.secondary_citation,
		source_id=case_data.source_id,
		source_type=case_data.source_type,
		dataset_version=case_data.dataset_version,
		upstream_license=case_data.upstream_license,
		scraped_at=case_data.scraped_at,
		language=case_data.language,
		full_text_hash=(sha256(case_data.full_text.encode("utf-8")).hexdigest() if case_data.full_text else None),
		processing_status="embedded" if case_embedding is not None else "raw",
		cases_cited=case_data.cases_cited or (extracted_citations or None),
		cases_citing=case_data.cases_citing,
		citing_cases_count=case_data.citing_cases_count,
		embedding=case_embedding,
	)
	db.add(case)
	try:
		db.commit()
	except Exception:
		db.rollback()
		raise
	db.refresh(case)

	source_row = _build_case_source(case_data, case.id)
	run_row = _build_ingestion_run(case_data)
	db.add(source_row)
	db.add(run_row)
	db.commit()
	db.refresh(source_row)
	db.refresh(run_row)
	return case


@router.post("/ingest/merge", response_model=CaseMergeResponse)
def merge_ingest_case(
	case_data: CaseIngestRequest,
	db: Session = Depends(get_db),
) -> CaseMergeResponse:
	if not case_data.cases_cited:
		extracted_citations = _extract_legal_citations(case_data.full_text or case_data.summary)
		if extracted_citations:
			case_data = case_data.model_copy(update={"cases_cited": extracted_citations})

	try:
		case, action, changed_fields = merge_case_record(db, case_data)
	except Exception:
		db.rollback()
		raise
	return CaseMergeResponse(
		action=action,
		changed_fields=sorted(changed_fields),
		case=CaseResponse.model_validate(case),
	)


@router.get("/inventory", response_model=InventoryResponse)
def get_inventory(limit: int = 100, offset: int = 0, db: Session = Depends(get_db)) -> InventoryResponse:
	"""Library totals plus one page of cases with their sources.

	`cases` holds at most `limit` rows (default 100, hard maximum 500) starting at `offset`, ordered by id;
	`total_cases` is always the full count, so page until offset reaches it. Unpaged, this was ~100 MB.
	"""
	limit = max(1, min(500, limit))
	offset = max(0, offset)
	total_cases = db.scalar(select(func.count(Case.id))) or 0
	total_sources = db.scalar(select(func.count(CaseSource.id))) or 0
	source_breakdown = [
		{"source_type": source_type or "unknown", "case_count": count}
		for source_type, count in db.execute(
			select(CaseSource.source_type, func.count(CaseSource.id))
			.group_by(CaseSource.source_type)
			.order_by(CaseSource.source_type)
		).all()
	]

	case_rows = db.execute(
		select(Case.id, Case.title, Case.court, Case.date, Case.citation, Case.source_type, Case.source_name, Case.source_id)
		.order_by(Case.id)
		.limit(limit)
		.offset(offset)
	).all()
	cases: list[dict[str, Any]] = []
	for case_id, title, court, decision_date, citation, source_type, source_name, source_id in case_rows:
		sources = db.scalars(
			select(CaseSource)
			.where(CaseSource.case_id == case_id)
			.order_by(CaseSource.is_primary.desc(), CaseSource.created_at.asc(), CaseSource.id.asc())
		).all()
		cases.append(
			{
				"id": case_id,
				"title": title,
				"court": court,
				"date": decision_date,
				"citation": citation,
				"source_type": source_type,
				"source_name": source_name,
				"source_id": source_id,
				"source_count": len(sources),
				"sources": [
					{
						"id": source_row.id,
						"source_type": source_row.source_type,
						"source_name": source_row.source_name,
						"source_id": source_row.source_id,
						"source_url": source_row.source_url,
						"dataset_version": source_row.dataset_version,
						"upstream_license": source_row.upstream_license,
						"scraped_at": source_row.scraped_at,
						"is_primary": source_row.is_primary,
						"metadata_json": source_row.metadata_json,
						"created_at": source_row.created_at,
					}
					for source_row in sources
				],
			}
		)

	return InventoryResponse(
		total_cases=int(total_cases),
		total_sources=int(total_sources),
		source_breakdown=[InventorySourceSummary.model_validate(item) for item in source_breakdown],
		cases=[InventoryCaseResponse.model_validate(item) for item in cases],
	)


@router.get(
	"/cases/compare",
	response_model=dict[str, Any],
	summary="Compare two decisions using distinct stored research signals",
	description=(
		"Returns side-by-side case facts and stored outcome assignment provenance, "
		"preserving unclassified outcomes and raw labels. Active legal tags, statute "
		"references and case authorities have distinct shared/unique counts; repeated "
		"mentions count once. Read-only; no classification or resolution is performed. "
		"Unknown IDs return 404 with detail.code=unknown_case and unknown_ids."
	),
	responses={404: {"description": "Unknown canonical case ID(s)."}},
)
def case_comparison(
	a: int = Query(gt=0),
	b: int = Query(gt=0),
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	result = fetch_case_comparison(db, a, b)
	if result["status"] == "unknown_case":
		raise HTTPException(status_code=404, detail={
			"code": "unknown_case", "message": "Unknown canonical case ID.",
			"unknown_ids": result["unknown_ids"],
		})
	return result


@router.get("/case-compare", response_class=HTMLResponse, include_in_schema=False)
def case_compare_page(
	a: str = "",
	b: str = "",
	db: Session = Depends(get_db),
) -> HTMLResponse:
	# Empty query parameters are the picker page, not invalid integer inputs.
	for value in (a, b):
		if value and (not value.isascii() or not value.isdigit() or len(value) > 18 or int(value) <= 0):
			raise HTTPException(status_code=422, detail="Case IDs must be positive integers.")
	result = case_comparison(int(a), int(b), db) if a and b else None
	return HTMLResponse(case_compare_page_html(result, a, b))


@router.get("/api/compare", response_model=dict[str, Any])
def compare_cases_by_id_or_citation(
	a: str = Query(
		min_length=1,
		max_length=MAX_CASE_INPUT_CHARS,
		description=f"Case ID or stored citation (maximum {MAX_CASE_INPUT_CHARS} characters).",
	),
	b: str = Query(
		min_length=1,
		max_length=MAX_CASE_INPUT_CHARS,
		description=f"Case ID or stored citation (maximum {MAX_CASE_INPUT_CHARS} characters).",
	),
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	result = compare_case_inputs(db, a, b)
	if result["status"] == "unknown_case":
		raise HTTPException(status_code=404, detail={
			"code": "unknown_case",
			"message": "Could not find a stored decision for each input. Enter a case ID or citation.",
			"unknown_inputs": result["unknown_inputs"],
		})
	if result["status"] == "same_case":
		raise HTTPException(status_code=400, detail={
			"code": "same_case",
			"message": "Choose two different decisions to compare.",
		})
	return result


@router.get("/compare", response_class=HTMLResponse, include_in_schema=False)
def compare_cases_page(
	a: str = "",
	b: str = "",
	db: Session = Depends(get_db),
) -> HTMLResponse:
	resolved: list[str] = []
	for value in (a, b):
		case_id = resolve_case_input(db, value) if value.strip() else None
		if value.strip() and case_id is None:
			message = "We could not find that stored decision. Try a case ID or citation."
			return HTMLResponse(
				f"<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><title>Case not found</title>"
				f"<h1>Case not found</h1><p>{message}</p><p><a href=\"/compare\">Start another comparison</a></p></html>",
				status_code=404,
			)
		resolved.append(str(case_id) if case_id is not None else "")
	if len(resolved) == 2 and all(resolved):
		result = compare_case_inputs(db, a, b)
		if result["status"] == "same_case":
			return HTMLResponse(
				"<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><title>Choose two decisions</title>"
				"<h1>Choose two different decisions</h1><p>A decision cannot be compared with itself.</p>"
				"<p><a href=\"/compare\">Start another comparison</a></p></html>",
				status_code=400,
			)
		return HTMLResponse(case_compare_page_html(result, *resolved, action="/compare"))
	return HTMLResponse(case_compare_page_html(None, *resolved, action="/compare"))


@router.get("/cases/{case_id}", response_model=CaseResponse)
def get_case(case_id: int, db: Session = Depends(get_db)) -> Case:
	case = db.scalar(select(Case).where(Case.id == case_id))
	if case is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
	return case


@router.get("/cases/{case_id}/activity", response_model=dict[str, Any], include_in_schema=False)
def get_case_activity(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	case = _get_case_or_404(case_id, db)
	metadata_text = str(case.metadata_json or {})
	imm_numbers = sorted(
		{
			match.upper().replace(" ", "-")
			for match in re.findall(r"IMM[- ]\d{1,6}[- ]\d{2,4}", " ".join((case.docket_number or "", case.source_id or "", metadata_text)), re.IGNORECASE)
		}
	)
	procedural_rows = list(
		db.scalars(
			select(FCProceduralHistory)
			.where(FCProceduralHistory.imm_number.in_(imm_numbers))
			.order_by(FCProceduralHistory.latest_activity_date.desc().nullslast(), FCProceduralHistory.imm_number)
		)
	) if imm_numbers else []
	activity_cases = list(
		db.scalars(
			select(FCActivityCase)
			.where(
				or_(
					FCActivityCase.citation.in_(imm_numbers),
					# Files collected in September 2026 carry their number only on the reading made from them.
					FCActivityCase.id.in_(
						select(FCActivityClassification.source_case_id).where(FCActivityClassification.imm_number.in_(imm_numbers))
					),
				)
			)
			.order_by(FCActivityCase.date_filed.desc().nullslast(), FCActivityCase.id)
		)
	) if imm_numbers else []
	activity_case_ids = [row.id for row in activity_cases]
	documents = list(
		db.scalars(
			select(FCActivityDocument)
			.where(FCActivityDocument.case_id.in_(activity_case_ids))
			.order_by(FCActivityDocument.doc_dt.desc().nullslast(), FCActivityDocument.id)
		)
	) if activity_case_ids else []
	documents_by_case: dict[int, list[dict[str, Any]]] = {}
	for document in documents:
		documents_by_case.setdefault(document.case_id, []).append({
			"id": document.id,
			"re_no": document.re_no,
			"docno": document.docno,
			"doc_dt": document.doc_dt,
			"recorded_entry": document.recorded_entry,
		})
	return {
		"case_id": case_id,
		"imm_numbers": imm_numbers,
		"procedural_history": [
			{
				"imm_number": row.imm_number,
				"style_of_cause": row.style_of_cause,
				"judge": row.judge,
				"leave_decision": row.leave_decision,
				"leave_date": row.leave_date,
				"jr_decision": row.jr_decision,
				"jr_decision_date": row.jr_decision_date,
				"case_status": row.case_status,
				"latest_activity_date": row.latest_activity_date,
				"entries": row.entries_json or [],
			}
			for row in procedural_rows
		],
		"activity_cases": [
			{
				"id": row.id,
				"citation": row.citation or (row.raw_payload or {}).get("imm_number"),
				"year": row.year,
				"case_name": row.case_name,
				"date_filed": row.date_filed,
				"city_filed": row.city_filed,
				"nature": row.nature,
				"case_class": row.case_class,
				"track": row.track,
				"source_url": row.source_url,
				"documents": documents_by_case.get(row.id, []),
			}
			for row in activity_cases
		],
	}


@router.get("/cases/{case_id}/reader-data", response_model=CaseReaderDataResponse)
def get_case_reader_data(case_id: int, evidence: bool = True, db: Session = Depends(get_db)) -> CaseReaderDataResponse:
	return build_case_reader_data(case_id, db, include_evidence=evidence)


@router.get("/unit-search", response_model=dict[str, Any], include_in_schema=False)
def get_unit_search(
	q: str = Query(..., min_length=3, max_length=300),
	limit: int = Query(default=8, ge=1, le=20),
	court: str = Query(default="", max_length=60, description="Comma-separated courts, e.g. FC,FCA,RAD,RPD"),
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	"""Discussion units matching a plain-language query (experimental, off unless ILIT_UNIT_SEARCH is set)."""
	from .unit_keyword_search import search_units, unit_search_enabled

	if not unit_search_enabled():
		raise HTTPException(status_code=404, detail="Not found")
	found = search_units(db, q, limit=limit, court=court)
	if found is None:
		raise HTTPException(status_code=404, detail="No paragraph matches (or the paragraph index is not available)")
	return found


@router.get("/cases/{case_id}/evidence-summary", response_model=dict[str, Any])
def get_case_evidence_summary(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	"""Discussion-unit evidence and case summary, loaded after the decision text so they never delay it."""
	return build_case_evidence(case_id, db)


@router.post("/cases/{case_id}/markup-export")
def export_case_markup_docx(case_id: int, payload: MarkupExportRequest, db: Session = Depends(get_db)) -> Response:
	"""Word file of the decision with the margin notes the browser sends as Word comments. Nothing is stored."""
	case = db.get(Case, case_id)
	if case is None or not case.full_text:
		raise HTTPException(status_code=404, detail="Case not found or has no text")
	content = build_markup_docx(
		title=case.title or f"Case {case_id}",
		subtitle=" · ".join(part for part in (case.citation, case.court, case.date.isoformat() if case.date else None) if part),
		full_text=case.full_text,
		comments=[MarkupComment(c.block, c.label, c.text, c.quote, c.author) for c in payload.comments],
		highlights=payload.highlights,
	)
	return Response(
		content=content,
		media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
		headers={"Content-Disposition": f'attachment; filename="ilit-case-{case_id}-markup.docx"'},
	)


@router.get("/cases/{case_id}/paragraphs/{n}/similar", response_model=ParagraphSimilarityResponse)
def get_similar_paragraphs(
	case_id: int, n: int, limit: int = Query(default=10, ge=1, le=50),
	db: Session = Depends(get_db),
) -> ParagraphSimilarityResponse:
	if case_id < 1 or n < 1:
		raise HTTPException(status_code=422, detail="Case and paragraph numbers must be positive")
	if v3_read.enabled():
		# Similar paragraphs use stored text embeddings of the old chunks; no v3 source, so none are offered.
		return ParagraphSimilarityResponse(results=[], coverage=ParagraphSimilarityCoverage(partial=False, candidate_cases_checked=0, source_row_budget=0, signal_budget=0, postings_per_signal=0, candidate_case_budget=0, paragraph_row_budget=0, note="No similar paragraphs are offered on the new data yet."))
	return similar_paragraphs(case_id, n, limit, db)


@router.get("/cases/{case_id}/statute-references", response_model=list[CaseReaderCitationResponse])
def get_case_statute_references(case_id: int, db: Session = Depends(get_db)) -> list[CaseReaderCitationResponse]:
	return _get_case_statute_references(case_id, db)


@router.get("/cases/{case_id}/paragraph-text", response_model=dict[str, str])
def get_case_paragraph_text(
	case_id: int,
	paragraphs: str = Query(..., max_length=200, description="Comma-separated paragraph numbers, e.g. 45,46,47"),
	db: Session = Depends(get_db),
) -> dict[str, str]:
	"""Stored text of numbered paragraphs of one case; the reader's citation hover asks for what it was not sent."""
	try:
		numbers = [int(part) for part in paragraphs.split(",") if part.strip()]
	except ValueError:
		raise HTTPException(status_code=422, detail="Paragraphs must be comma-separated numbers") from None
	if case_id < 1 or not numbers or any(number < 1 for number in numbers):
		raise HTTPException(status_code=422, detail="Case and paragraph numbers must be positive")
	return _get_case_paragraph_texts(case_id, numbers, db)


@router.get("/api/legislation/cases", response_model=list[LegislationCaseOccurrenceResponse])
def get_legislation_cases(
	instrument_key: str,
	pinpoint: str,
	db: Session = Depends(get_db),
) -> list[LegislationCaseOccurrenceResponse]:
	"""Find every case that cites one canonical legislation provision."""
	requested_key = instrument_key.strip().lower()
	requested_pinpoint = re.sub(r"\s+", "", pinpoint).strip(".")
	rows = db.execute(
		select(StatuteReference, Case.id, Case.title, Case.citation)
		.join(Case, Case.id == StatuteReference.source_case_id)
		.where(
			or_(
				StatuteReference.instrument_key == requested_key,
				StatuteReference.normalized_reference.ilike(f"%{requested_pinpoint}%"),
			)
		)
		.order_by(Case.id, StatuteReference.offset_start, StatuteReference.id)
	)
	results: list[LegislationCaseOccurrenceResponse] = []
	for reference, case_id, title, citation in rows:
		parsed = parse_legislation_citation(reference.normalized_reference or reference.reference_text)
		if parsed is None or parsed.instrument_key != requested_key:
			continue
		pinpoints = {part.strip() for part in parsed.pinpoint.split(",")}
		if requested_pinpoint not in pinpoints and parsed.pinpoint != requested_pinpoint:
			continue
		results.append(
			LegislationCaseOccurrenceResponse(
				case_id=case_id,
				title=title,
				citation=citation,
				reference_id=reference.id,
				reference_text=reference.reference_text,
				instrument_key=parsed.instrument_key,
				pinpoint=requested_pinpoint,
				legislation_url=reference.legislation_url or parsed.legislation_url,
				chunk_id=reference.chunk_id,
				offset_start=reference.offset_start,
				offset_end=reference.offset_end,
			)
		)
	return results


@router.get("/api/legislation/section", response_model=LegislationSectionLookupResponse)
def get_legislation_section(
	instrument_key: str,
	pinpoint: str,
	db: Session = Depends(get_db),
) -> LegislationSectionLookupResponse:
	"""Return local authoritative section text and cases citing the pinpoint."""
	requested_key = instrument_key.strip().lower()
	requested_pinpoint = re.sub(r"\s+", "", pinpoint).strip(".")
	section_match = re.match(r"(\d{1,3}(?:\.\d+)?[A-Za-z]?)", requested_pinpoint)
	if section_match is None:
		raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid legislation pinpoint")
	document = db.scalar(select(LegislationDocument).where(LegislationDocument.instrument_key == requested_key))
	if document is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Legislation document not indexed")
	section = db.scalar(
		select(LegislationSection).where(
			LegislationSection.document_id == document.id,
			LegislationSection.section_number == section_match.group(1),
		)
	)
	if section is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Legislation section not indexed")
	case_rows = db.execute(
		select(StatuteReference, Case.id, Case.title, Case.citation)
		.join(Case, Case.id == StatuteReference.source_case_id)
		.where(
			or_(
				StatuteReference.instrument_key == requested_key,
				StatuteReference.normalized_reference.ilike(f"%{requested_pinpoint}%"),
			)
		)
		.order_by(Case.id, StatuteReference.offset_start, StatuteReference.id)
	)
	cases: list[LegislationSectionCaseResponse] = []
	seen_cases: set[int] = set()
	for reference, case_id, title, citation in case_rows:
		parsed = parse_legislation_citation(reference.normalized_reference or reference.reference_text)
		if parsed is None or parsed.instrument_key != requested_key:
			continue
		if requested_pinpoint not in {part.strip() for part in parsed.pinpoint.split(",")} and parsed.pinpoint != requested_pinpoint:
			continue
		if case_id in seen_cases:
			continue
		seen_cases.add(case_id)
		cases.append(LegislationSectionCaseResponse(case_id=case_id, title=title, citation=citation, pinpoint=requested_pinpoint))
	return LegislationSectionLookupResponse(
		section=LegislationSectionResponse(
			instrument_key=document.instrument_key,
			title=document.title,
			citation=document.citation,
			section_number=section.section_number,
			label=section.label,
			text=section.text,
			source_url=_legislation_url_for_reference(f"{document.title} s. {section.section_number}"),
		),
		cases=cases,
	)


def _get_case_or_404(case_id: int, db: Session) -> Case:
	case = db.scalar(select(Case).where(Case.id == case_id))
	if case is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
	return case


def _v3_citation_response(case_id: int, r: dict[str, Any]) -> CitationResponse:
	return CitationResponse(
		id=r["cite_id"], source_case_id=case_id, target_case_id=r["target_case_id"], citation_kind=r["kind"] or "unknown",
		citation_text=r["citation_text"], normalized_citation=r["normalized"], provenance="v3",
		offset_start=r["offset_start"], offset_end=r["offset_end"], unresolved=r["resolution"] != "resolved",
	)


@router.get("/cases/{case_id}/citations/outgoing", response_model=list[CitationResponse])
def get_case_outgoing_citations(case_id: int, db: Session = Depends(get_db)) -> list[CitationResponse]:
	_get_case_or_404(case_id, db)
	if v3_read.enabled():
		return [_v3_citation_response(case_id, r) for r in v3_read.citations(db, case_id)]
	return [CitationResponse.model_validate(citation, from_attributes=True) for citation in outgoing_citations(db, case_id)]


@router.get("/cases/{case_id}/citations/incoming", response_model=list[CitationResponse])
def get_case_incoming_citations(
	case_id: int,
	db: Session = Depends(get_db),
	limit: int | None = Query(default=None, ge=1, le=10000),
) -> list[CitationResponse]:
	_get_case_or_404(case_id, db)
	if v3_read.enabled():
		found = v3_read.incoming_citation_rows(db, case_id)
		found = found[:limit] if isinstance(limit, int) else found
		return [
			CitationResponse(
				id=r["cite_id"], source_case_id=r["source_case_id"], target_case_id=r["target_case_id"],
				citation_kind=r["kind"] or "unknown", citation_text=r["citation_text"], normalized_citation=r["normalized"],
				provenance="v3", offset_start=r["offset_start"], offset_end=r["offset_end"], unresolved=False,
			)
			for r in found
		]
	rows = incoming_citations(db, case_id)
	if isinstance(limit, int):  # direct calls leave the Query default in place
		rows = rows[:limit]
	return [CitationResponse.model_validate(citation, from_attributes=True) for citation in rows]


@router.get("/cases/{case_id}/citations/passages", response_model=list[CitationResponse])
def get_case_citation_passages(case_id: int, db: Session = Depends(get_db)) -> list[CitationResponse]:
	_get_case_or_404(case_id, db)
	if v3_read.enabled():
		return [_v3_citation_response(case_id, r) for r in v3_read.citations(db, case_id) if r["paragraph_index"] is not None]
	rows = list(
		db.execute(
			select(Citation).where(Citation.source_case_id == case_id, Citation.chunk_id.is_not(None)).order_by(Citation.chunk_id, Citation.offset_start)
		)
	)
	return [CitationResponse.model_validate(citation, from_attributes=True) for citation, in rows]


@router.get("/cases/{case_id}/citation-metrics", response_model=CitationMetricsResponse)
def get_case_citation_metrics(case_id: int, db: Session = Depends(get_db)) -> CitationMetricsResponse:
	_get_case_or_404(case_id, db)
	if v3_read.enabled():
		return CitationMetricsResponse(
			case_id=case_id, in_degree=v3_read.cited_by_count(db, case_id), out_degree=v3_read.out_degree(db, case_id), pagerank=None
		)
	metrics = db.scalar(select(CitationMetrics).where(CitationMetrics.case_id == case_id))
	if metrics is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Citation metrics not found")
	return CitationMetricsResponse.model_validate(metrics, from_attributes=True)


@router.get("/api/citation-treatment/{case_id}", response_model=dict[str, Any])
def get_citation_treatment(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	"""Experimental read-only paragraph evidence, not permanent authority labels.

	Counts use distinct citing decisions including unknown as their denominator.
	Classes overlap for mixed evidence; unknown means no classifiable evidence.
	No UI, citation metrics, stored data or source offsets are changed.
	"""
	_get_case_or_404(case_id, db)
	if v3_read.enabled():
		return {"case_id": case_id, "available": False, "note": "Citation treatment has no v3 source yet."}
	return citation_treatment_summary(db, case_id)


@router.post("/citation-metrics/recompute", response_model=dict[str, int])
def recompute_citation_metrics(db: Session = Depends(get_db)) -> dict[str, int]:
	updated = _compute_citation_metrics(db)
	return {"cases_updated": updated}


@router.get("/citation-map/summary", response_model=CitationMapSummaryResponse)
def get_citation_map_summary(db: Session = Depends(get_db)) -> dict[str, int]:
	return _citation_map_summary(db)


@router.get("/citation-map", response_class=HTMLResponse)
def citation_map_page() -> str:
	return citation_map_html()


@router.get("/precedent-finder", response_class=HTMLResponse, include_in_schema=False)
def precedent_finder_page() -> HTMLResponse:
	return HTMLResponse(precedent_finder_page_html(), headers=PRECEDENT_NO_STORE)


@router.post(
	"/precedent-finder",
	responses={
		413: {"description": "Proposition or JSON body exceeds the input limit; input is never echoed."},
		422: {"description": "Invalid JSON proposition; input is never echoed."},
		500: {"description": "Research unavailable; input is never echoed."},
	},
	openapi_extra={"requestBody": {"required": True, "content": {
		"application/json": {"schema": {
			"type": "object", "required": ["proposition"], "additionalProperties": False,
			"properties": {"proposition": {"type": "string", "maxLength": PRECEDENT_CHARACTERS}},
		}},
	}}},
)
async def precedent_finder_analyze(request: Request, db: Session = Depends(get_db)) -> JSONResponse:
	"""Ephemeral V3 tag matching with bounded resolved-authority ranking.

	Rank by distinct matching citing decisions, distinct matched tags, authority
	date descending, then citation ascending. Statutes do not influence ranking.
	All responses are no-store; no raw proposition is returned or persisted.
	"""
	# Do not bind a Pydantic body: default validation errors can echo submitted
	# input. All errors here are fixed text, including malformed JSON and 500s.
	def error(code: int, detail: str) -> JSONResponse:
		return JSONResponse({"detail": detail}, status_code=code, headers=PRECEDENT_NO_STORE)

	if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
		return error(422, "Submit a JSON object containing a text proposition.")
	body = bytearray()
	async for chunk in request.stream():
		if len(body) + len(chunk) > PRECEDENT_BODY_BYTES:
			return error(413, "Proposition must be at most 3000 characters.")
		body.extend(chunk)
	try:
		value = json.loads(body)
	except (ValueError, UnicodeError, RecursionError):
		return error(422, "Submit a valid JSON object containing a text proposition.")
	finally:
		body.clear()
	if not isinstance(value, dict) or set(value) != {"proposition"} or not isinstance(value["proposition"], str):
		return error(422, "Submit a JSON object containing a text proposition.")
	proposition = value["proposition"]
	if len(proposition) > PRECEDENT_CHARACTERS:
		return error(413, "Proposition must be at most 3000 characters.")
	try:
		payload = await run_in_threadpool(find_precedents, proposition, db)
	except Exception:
		return error(500, "Precedent research is unavailable. Please try again.")
	return JSONResponse(payload, headers=PRECEDENT_NO_STORE)


@router.get("/live-analysis", response_class=HTMLResponse, include_in_schema=False)
def live_analysis_page(request: Request) -> Response:
	from . import browser_live
	from .site_view import apply_demo_view_to_live_page, is_full_view

	if browser_live.is_enabled() and not is_full_view():
		# Demo view with the in-browser reader switched on: visitors get that page, which has no upload to the server.
		return browser_live.browser_live_page()

	return HTMLResponse(
		content=apply_demo_view_to_live_page(resource_limits.apply_upload_limit_label(live_analysis_page_html())),
		status_code=status.HTTP_200_OK,
	)


@router.post("/live-analysis/analyze", response_model=LiveAnalysisResponse)
async def live_analysis_analyze(
	file: UploadFile = File(...),
	resolve: bool = Query(False),
	db: Session = Depends(get_db),
) -> JSONResponse:
	content = await _read_upload_bounded(file)
	try:
		payload = await run_in_threadpool(analyze_document, content, file.filename or "document.docx", file.content_type, db if resolve else None)
	except resource_limits.ResourceLimitError as exc:
		raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
	except ValueError as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
	except Exception as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The document could not be parsed as DOCX") from exc
	response = LiveAnalysisResponse.model_validate(payload)
	return JSONResponse(content=response.model_dump(mode="json"), headers=_NO_STORE)


@router.post("/live-analysis/resolve", response_model=LiveAnalysisResponse)
async def live_analysis_resolve(
	file: UploadFile = File(...),
	db: Session = Depends(get_db),
) -> JSONResponse:
	content = await _read_upload_bounded(file)
	try:
		payload = await run_in_threadpool(analyze_document, content, file.filename or "document.docx", file.content_type, db)
	except resource_limits.ResourceLimitError as exc:
		raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
	except ValueError as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
	except Exception as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The document could not be resolved") from exc
	response = LiveAnalysisResponse.model_validate(payload)
	return JSONResponse(content=response.model_dump(mode="json"), headers=_NO_STORE)


class IssueMatchRequest(BaseModel):
	text: str = Field(min_length=issue_match.MIN_QUERY_CHARS, max_length=issue_match.MAX_QUERY_CHARS)


@router.post("/live-analysis/issue-matches")
def live_analysis_issue_matches(body: IssueMatchRequest, db: Session = Depends(get_db)) -> JSONResponse:
	"""Decided issues close to one pasted argument. Keyword search only, nothing stored, no model."""
	if not issue_match.is_enabled():
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
	return JSONResponse(content=issue_match.find_issue_matches(db, body.text), headers=_NO_STORE)


class LiveReaderTextRequest(BaseModel):
	text: str = Field(min_length=1)
	title: str = Field(default="Pasted text", max_length=200)


def _live_reader_response(build: Callable[[], dict[str, Any]]) -> JSONResponse:
	try:
		payload = build()
	except resource_limits.ResourceLimitError as exc:
		raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
	except ValueError as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
	except Exception as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The document could not be read") from exc
	return JSONResponse(content=payload, headers=_NO_STORE)


@router.post("/live-analysis/reader")
async def live_analysis_reader(file: UploadFile = File(...), db: Session = Depends(get_db)) -> JSONResponse:
	"""Reader-shaped analysis of an uploaded document for markup mode. In memory only; no model is called."""
	from .analytics_service import get_analytics_cache
	from .site_tour import is_tour_sample_file

	content = await _read_upload_bounded(file)
	name = file.filename or "document.docx"
	# Only the tour's own fictional sample file is ever cached; a person's upload is read once and dropped.
	demo = is_tour_sample_file(content)

	def build() -> dict[str, Any]:
		if demo:
			cached, hit = get_analytics_cache().get("live_reader_demo_file", name=name)
			if hit:
				return cached
		text, paragraphs = extract_document(content, name, file.content_type)
		payload = build_live_reader_payload(text, paragraphs, name, db)
		if demo:
			get_analytics_cache().set("live_reader_demo_file", payload, name=name)
		return payload

	return await run_in_threadpool(_live_reader_response, build)


@router.post("/live-analysis/reader-text")
def live_analysis_reader_text(body: LiveReaderTextRequest, db: Session = Depends(get_db)) -> JSONResponse:
	"""Same as ``/live-analysis/reader`` for pasted text."""

	from .analytics_service import get_analytics_cache
	from .site_tour import is_tour_sample

	title = body.title.strip() or "Pasted text"
	# Only the tour's fictional demo document is ever cached; anything a person pastes is read once and dropped.
	demo = is_tour_sample(body.text)

	def build() -> dict[str, Any]:
		if demo:
			cached, hit = get_analytics_cache().get("live_reader_demo", title=title)
			if hit:
				return cached
		text, paragraphs = paragraphs_from_pasted_text(body.text)
		payload = build_live_reader_payload(text, paragraphs, title, db)
		if demo:
			get_analytics_cache().set("live_reader_demo", payload, title=title)
		return payload

	return _live_reader_response(build)


@router.get("/memo-citation-check", response_class=HTMLResponse, include_in_schema=False)
def memo_citation_check_page() -> HTMLResponse:
	return HTMLResponse(content=resource_limits.apply_upload_limit_label(memo_citation_check_page_html()), status_code=status.HTTP_200_OK)


@router.post("/memo-citation-check", response_model=MemoCitationCheckResponse)
async def memo_citation_check_analyze(
	file: UploadFile = File(...),
	db: Session = Depends(get_db),
) -> MemoCitationCheckResponse:
	content = await _read_upload_bounded(file)
	try:
		payload = await run_in_threadpool(analyze_memo_citations, content, file.filename or "document.docx", file.content_type, db)
	except resource_limits.ResourceLimitError as exc:
		raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
	except ValueError as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
	except Exception as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The document could not be parsed") from exc
	return MemoCitationCheckResponse.model_validate(payload)


# De-identify tool: works entirely in memory. These endpoints never touch the
# database, never write files, and tell browsers and proxies not to cache.
_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


@router.get("/deidentify", response_class=HTMLResponse, include_in_schema=False)
def deidentify_page() -> HTMLResponse:
	html = resource_limits.apply_upload_limit_label(deidentify_page_html())
	if enhanced_mode() == "off":
		# Automatic name finding uses a trained language model; it stays off unless the deployment opts in.
		html = html.replace(
			'<input type="checkbox" id="autoNames" checked> <strong>Find names automatically</strong>',
			'<input type="checkbox" id="autoNames" disabled> <strong>Find names automatically</strong> (off in this deployment)',
			1,
		).replace(
			"A language model on the iLit server looks for people's names. Nothing is sent anywhere else.",
			"Automatic name finding uses a language model and is switched off here. Type the names to hide below; IDs, contact details and dates are still found by fixed rules.",
			1,
		)
	return HTMLResponse(content=html, status_code=status.HTTP_200_OK, headers=_NO_STORE)


async def _deidentify_input_text(file: UploadFile | None, text: str) -> tuple[str, str]:
	if file is not None and file.filename:
		content = await _read_upload_bounded(file)
		try:
			return await run_in_threadpool(text_from_upload, file.filename, content), file.filename
		except ValueError:
			raise
		except Exception as exc:
			raise ValueError("The file could not be read. Is it a valid .docx, .pdf or .txt file?") from exc
	if text.strip():
		resource_limits.validate_pasted_text_length(len(text))
		return text, ""
	raise ValueError("Upload a file or paste some text.")


@router.post("/api/deidentify", include_in_schema=False)
async def deidentify_api(
	file: UploadFile | None = File(None),
	text: str = Form(""),
	names: str = Form(""),
	details: str = Form(""),
	categories: str = Form(""),
	auto_names: bool = Form(True),
	never_hide: str = Form(""),
) -> JSONResponse:
	try:
		source, filename = await _deidentify_input_text(file, text)
	except resource_limits.ResourceLimitError as exc:
		raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
	except ValueError as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
	enabled = [item.strip().upper() for item in categories.split(",") if item.strip()] if categories.strip() else None
	# Automatic name finding runs a language model: only when the deployment has opted in to enhanced AI mode.
	auto_names = auto_names and enhanced_mode() != "off"
	# Name detection is CPU work: run it off the event loop so the rest of the site stays responsive.
	result = await run_in_threadpool(
		deidentify_text,
		source,
		names=_deidentify_lines(names),
		details=_deidentify_lines(details),
		categories=enabled,
		source_name=filename,
		auto_names=auto_names,
		never_hide=_deidentify_lines(never_hide),
	)
	return JSONResponse(content=result, headers=_NO_STORE)


@router.post("/api/reidentify", include_in_schema=False)
async def reidentify_api(
	file: UploadFile | None = File(None),
	text: str = Form(""),
	key: str = Form(...),
) -> JSONResponse:
	try:
		source, _ = await _deidentify_input_text(file, text)
		result = reidentify_text(source, json.loads(key))
	except resource_limits.ResourceLimitError as exc:
		raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
	except json.JSONDecodeError as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The key file is not valid JSON.") from exc
	except ValueError as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
	return JSONResponse(content=result, headers=_NO_STORE)


@router.post("/api/deidentify/docx", include_in_schema=False)
def deidentify_docx_api(text: str = Form(...), filename: str = Form("document.docx")) -> Response:
	try:
		resource_limits.validate_pasted_text_length(len(text))
	except resource_limits.ResourceLimitError as exc:
		raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
	safe_name = re.sub(r"[^\w.-]+", "_", filename)[:100] or "document.docx"
	if not safe_name.lower().endswith(".docx"):
		safe_name += ".docx"
	return Response(
		content=text_to_docx(text),
		media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
		headers={**_NO_STORE, "Content-Disposition": f'attachment; filename="{safe_name}"'},
	)


def _deidentify_lines(raw: str) -> list[str]:
	return [line.strip() for line in re.split(r"[\r\n]+", raw or "") if line.strip()]


@router.get("/case-reader", response_class=HTMLResponse, include_in_schema=False)
def case_reader_page(case_id: int | None = None) -> RedirectResponse:
	target = "/data-explorer"
	if case_id is not None:
		target += f"?case_id={case_id}"
	return RedirectResponse(url=target, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/case-reader/cases", response_model=list[dict[str, Any]], include_in_schema=False)
def case_reader_cases(limit: int = 300, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
	rows = db.scalars(
		select(Case)
		.where(Case.title.is_not(None))
		.order_by(Case.date.desc().nullslast(), Case.id.desc())
		.limit(max(1, min(500, limit)))
	)
	return [
		{
			"case_id": case.id,
			"title": case.title,
			"citation": case.citation,
			"court": case.court,
			"date": case.date,
		}
		for case in rows
	]


@router.get("/tour-window.js", include_in_schema=False)
def tour_window_loader_script() -> Response:
	from .tour_window import window_loader

	return Response(window_loader(), media_type="application/javascript", headers={"Cache-Control": "public, max-age=300"})


@router.get("/tour-window/", include_in_schema=False)
def tour_window_page() -> HTMLResponse:
	from .tour_window import window_html

	return HTMLResponse(window_html(), headers={"Cache-Control": "public, max-age=300"})


@router.get("/tour-window/tour_data.json", include_in_schema=False)
def tour_window_data() -> Response:
	from .tour_window import window_data

	return Response(window_data(), media_type="application/json", headers={"Cache-Control": "public, max-age=300"})


@router.get("/tour-window/img/{name}", include_in_schema=False)
def tour_window_image(name: str) -> Response:
	from .tour_window import window_image

	data = window_image(name)
	if data is None:
		raise HTTPException(status_code=404, detail="No such tour picture")
	return Response(data, media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})


@router.get("/site-tour.js", include_in_schema=False)
def site_tour_script() -> Response:
	from .site_tour import tour_js

	return Response(tour_js(), media_type="application/javascript", headers={"Cache-Control": "public, max-age=300"})


@router.get("/site-tour/sample-memo.docx", include_in_schema=False)
def site_tour_sample_memo() -> Response:
	"""The fictional demo memo the tour drops on Live analysis."""
	from .site_tour import SAMPLE_DOCX_NAME, tour_sample_docx

	return Response(
		tour_sample_docx(),
		media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
		headers={"Cache-Control": "public, max-age=300", "Content-Disposition": f'inline; filename="{SAMPLE_DOCX_NAME}"'},
	)


@router.get("/roadmap", include_in_schema=False)
def roadmap_page() -> HTMLResponse:
	from .pages.roadmap_page import render

	return HTMLResponse(render(), headers={"Cache-Control": "public, max-age=300"})


@router.get("/changelog", include_in_schema=False)
def changelog_page() -> HTMLResponse:
	from .pages.changelog_tab import changelog_page_html

	return HTMLResponse(changelog_page_html(), headers={"Cache-Control": "public, max-age=300"})


@router.get("/lab", include_in_schema=False)
def lab_home_page() -> HTMLResponse:
	from .pages.lab_page import render

	return HTMLResponse(render(), headers={"Cache-Control": "public, max-age=300"})


@router.get("/roadmap/preview", include_in_schema=False)
def coming_soon_preview_html() -> HTMLResponse:
	from .pages.coming_soon_preview_page import render

	return HTMLResponse(render(), headers={"Cache-Control": "public, max-age=300"})


@router.get("/roadmap/coming-soon", include_in_schema=False)
def coming_soon_home_page() -> HTMLResponse:
	from .site_view import demo_about_page_html, drop_demos_section, is_full_view

	if not is_full_view():  # the demo view gets the short "About this demo" page; the signed-in site keeps the full Roadmap
		return HTMLResponse(demo_about_page_html(), headers={"Cache-Control": "public, max-age=300"})
	page = Path(__file__).resolve().parent / "pages" / "coming_soon_home.html"
	return HTMLResponse(_demo_greyed(drop_demos_section(page.read_text(encoding="utf-8"))), headers={"Cache-Control": "public, max-age=300"})


def _demo_greyed(html: str) -> str:
	from .site_view import grey_closed_links, is_full_view

	return html if is_full_view() else grey_closed_links(html)


def _static_page(name: str, *, grey: bool = False) -> HTMLResponse:
	page = Path(__file__).resolve().parent / "pages" / name
	html = page.read_text(encoding="utf-8")
	return HTMLResponse(_demo_greyed(html) if grey else html, headers={"Cache-Control": "public, max-age=300"})


@router.get("/roadmap/future-concepts", include_in_schema=False)
def future_concepts_page() -> HTMLResponse:
	return _static_page("concepts_shell.html")


@router.get("/roadmap/future-overview", include_in_schema=False)
def future_overview_page() -> HTMLResponse:
	return _static_page("future_features.html", grey=True)


@router.get("/roadmap/concept-mockups", include_in_schema=False)
def concept_mockups_page() -> HTMLResponse:
	return _static_page("concept_mockups.html")


@router.get("/roadmap/coming-soon-demo", include_in_schema=False)
def coming_soon_home_demo() -> HTMLResponse:
	page = Path(__file__).resolve().parent / "pages" / "coming_soon_home_demo.html"
	return HTMLResponse(page.read_text(encoding="utf-8"), headers={"Cache-Control": "public, max-age=300"})


@router.get("/roadmap/internal.json", include_in_schema=False)
def roadmap_internal_notes() -> JSONResponse:
	from .pages.roadmap_page import internal_notes

	return JSONResponse(internal_notes(), headers={"Cache-Control": "no-store"})


@router.get("/roadmap/tour", include_in_schema=False)
def roadmap_tour_page() -> HTMLResponse:
	from .pages.roadmap_page import tour_html

	return HTMLResponse(tour_html(), headers={"Cache-Control": "public, max-age=300"})


@router.get("/future-features", include_in_schema=False)
def future_features_page() -> RedirectResponse:
	return RedirectResponse(url="/roadmap#future-features", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/coming-soon-preview", include_in_schema=False)
def coming_soon_preview_page() -> RedirectResponse:
	return RedirectResponse(url="/roadmap#tour", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/coming-soon-demo", include_in_schema=False)
def coming_soon_demo_page() -> HTMLResponse:
	page = Path(__file__).resolve().parent / "pages" / "coming_soon_demo.html"
	return HTMLResponse(page.read_text(encoding="utf-8"), headers={"Cache-Control": "public, max-age=300"})


@router.get("/coming-soon-preview/img/{name}", include_in_schema=False)
def coming_soon_preview_image(name: str) -> Response:
	if name not in {"reader.webp", "workbench.webp", "live.webp", "authorities.webp"}:
		raise HTTPException(status_code=404, detail="Unknown image")
	image = Path(__file__).resolve().parent / "pages" / "preview_img" / name
	return Response(image.read_bytes(), media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})


@router.get("/coming-soon", include_in_schema=False)
@router.get("/coming-soon/", include_in_schema=False)
def coming_soon_index() -> Response:
	return RedirectResponse(url="/roadmap", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/coming-soon/{section}", include_in_schema=False)
def coming_soon_page(section: str) -> RedirectResponse:
	from .pages.roadmap_page import REDIRECT_ANCHORS

	if section not in REDIRECT_ANCHORS:
		raise HTTPException(status_code=404, detail="Unknown Coming soon page")
	return RedirectResponse(url="/roadmap" + REDIRECT_ANCHORS[section], status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/business-case", include_in_schema=False)
def business_case_page() -> HTMLResponse:
	page = Path(__file__).resolve().parent / "pages" / "business_case.html"
	return HTMLResponse(page.read_text(encoding="utf-8"), headers={"Cache-Control": "public, max-age=300"})


@router.get("/site-tour.css", include_in_schema=False)
def site_tour_styles() -> Response:
	from .site_tour import tour_css

	return Response(tour_css(), media_type="text/css", headers={"Cache-Control": "public, max-age=300"})


@router.get("/data-explorer", response_class=HTMLResponse, include_in_schema=False)
def data_explorer_page() -> HTMLResponse:
	return HTMLResponse(content=_data_explorer_page_html(), status_code=status.HTTP_200_OK)


@router.get("/saved-searches-ui", response_class=HTMLResponse, include_in_schema=False)
def saved_searches_page() -> HTMLResponse:
	return HTMLResponse(content=saved_searches_page_html(), status_code=status.HTTP_200_OK)


@router.get("/statute-library", response_class=HTMLResponse, include_in_schema=False)
def statute_library_page_route() -> HTMLResponse:
	return HTMLResponse(content=statute_library_page_html(), status_code=status.HTTP_200_OK)


@router.get("/statutes", response_class=HTMLResponse, include_in_schema=False)
def statute_viewer_page_route() -> HTMLResponse:
	return HTMLResponse(content=statute_viewer_page_html(), status_code=status.HTTP_200_OK)


@router.get("/case-reader-ui/{case_id}", response_class=RedirectResponse, include_in_schema=False)
def case_reader_ui_page(case_id: int) -> RedirectResponse:
	"""The first case reader page is retired; its address opens the same decision in the current reader."""
	return RedirectResponse(url=f"/data-explorer?tab=search&case_id={case_id}", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/api/statutes/{statute_code}")
def get_statute_by_code(statute_code: str, as_of: str | None = Query(None), db: Session = Depends(get_db)) -> dict[str, Any]:
	"""Get statute details, optionally as of a specific date."""
	statute = db.query(Statute).filter(Statute.instrument_key == statute_code).first()
	if not statute:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Statute not found")

	# Determine which version to return
	version = None
	if as_of:
		from datetime import datetime
		try:
			decision_date = datetime.strptime(as_of, "%Y-%m-%d").date()
			version = find_statute_version_at_date(db, statute_code, decision_date)
		except ValueError:
			raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid date format. Use YYYY-MM-DD")

	# If no version found for the date, get the latest version
	if not version:
		version = (
			db.query(StatuteVersion)
			.filter(StatuteVersion.statute_id == statute.id)
			.order_by(StatuteVersion.in_force_date.desc())
			.first()
		)

	if not version:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No statute versions found")

	return {
		"title": statute.title,
		"short_title": statute.short_title or "",
		"statute_type": statute.statute_type,
		"jurisdiction": statute.jurisdiction,
		"current_version": version.version_number,
		"in_force_date": version.in_force_date.strftime("%Y-%m-%d"),
		"license": statute.license or "Open Government License",
		"version_id": version.id,
	}


@router.get("/api/statutes/{statute_code}/versions/{version_id}/sections")
def get_statute_sections(statute_code: str, version_id: int, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
	"""Get sections for a specific statute version."""
	statute = db.query(Statute).filter(Statute.instrument_key == statute_code).first()
	if not statute:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Statute not found")

	version = db.query(StatuteVersion).filter(
		StatuteVersion.id == version_id,
		StatuteVersion.statute_id == statute.id,
	).first()
	if not version:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Statute version not found")

	sections = db.query(StatuteSection).filter(
		StatuteSection.statute_version_id == version.id
	).order_by(
		StatuteSection.section_number,
		StatuteSection.subsection,
		StatuteSection.paragraph,
	).all()

	return [
		{
			"section_number": sec.section_number,
			"subsection": sec.subsection,
			"heading": sec.heading,
			"text": sec.text,
		}
		for sec in sections
	]


@router.get("/discussion-units-sandbox", response_class=HTMLResponse, include_in_schema=False)
def discussion_units_sandbox_page() -> HTMLResponse:
	return HTMLResponse(content=discussion_units_sandbox_page_html(), status_code=status.HTTP_200_OK)


@router.get("/discussion-units-sandbox/search", response_model=dict[str, Any], include_in_schema=False)
def discussion_units_sandbox_search(
	query: str = "",
	cites: str = "",
	government_outcome: str = "",
	decision_outcome: str = "",
	minister: str = "",
	judge: str = "",
	court: str = "",
	year: str = "",
	search_full_text: bool = False,
	sort_by: str = "relevance",
	limit: int = 50,
	offset: int = 0,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	return search_discussion_unit_cases(
		db,
		query=query,
		cites=cites,
		government_outcome=government_outcome,
		decision_outcome=decision_outcome,
		minister=minister,
		judge=judge,
		court=court,
		year=year,
		search_full_text=search_full_text,
		sort_by=sort_by,
		limit=limit,
		offset=offset,
	)


@router.get("/discussion-units-sandbox/cases/{case_id}", response_model=dict[str, Any], include_in_schema=False)
def discussion_units_sandbox_case(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	require_discussion_unit_case(case_id)
	payload = fetch_analytics_search_case_detail(db, case_id)
	cohort = load_discussion_unit_cohort()
	for citation in payload.get("citations", []):
		if citation.get("target_case_id") not in cohort:
			citation.update({"target_case_id": None, "target_title": None, "target_citation": None})
	return payload


@router.get(
	"/discussion-units-sandbox/cases/{case_id}/reader-data",
	response_model=CaseReaderDataResponse,
	include_in_schema=False,
)
def discussion_units_sandbox_reader_data(case_id: int, db: Session = Depends(get_db)) -> CaseReaderDataResponse:
	require_discussion_unit_case(case_id)
	payload = build_case_reader_data(case_id, db)
	cohort = load_discussion_unit_cohort()
	payload.citations = [
		citation.model_copy(
			update={
				"target_case_id": citation.target_case_id if citation.target_case_id in cohort else None,
				"target_title": citation.target_title if citation.target_case_id in cohort else None,
				"target_citation": citation.target_citation if citation.target_case_id in cohort else None,
				"target_paragraph": citation.target_paragraph if citation.target_case_id in cohort else None,
				"target_chunk_text": citation.target_chunk_text if citation.target_case_id in cohort else None,
			}
		)
		for citation in payload.citations
	]
	return payload


@router.get("/discussion-units-sandbox/cases/{case_id}/paragraph-assessments", response_model=dict[str, Any], include_in_schema=False)
def discussion_units_sandbox_paragraph_assessments(case_id: int) -> dict[str, Any]:
	return load_paragraph_assessments(case_id)


@router.get("/discussion-units-sandbox/cases/{case_id}/statute-references", response_model=list[CaseReaderCitationResponse], include_in_schema=False)
def discussion_units_sandbox_statute_references(case_id: int, db: Session = Depends(get_db)) -> list[CaseReaderCitationResponse]:
	require_discussion_unit_case(case_id)
	return _get_case_statute_references(case_id, db)


@router.get("/discussion-units-sandbox/cases/{case_id}/activity", response_model=dict[str, Any], include_in_schema=False)
def discussion_units_sandbox_activity(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	require_discussion_unit_case(case_id)
	return get_case_activity(case_id, db)


@router.get("/analytics/explorer", response_model=dict[str, Any])
def get_data_explorer(
	group_by: str = "court",
	split_by: str = "government_outcome",
	limit: int = 50,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	return fetch_data_explorer_analytics(db, group_by=group_by, split_by=split_by, limit=limit)


@router.get("/api/about/stats", response_model=dict[str, int], include_in_schema=False)
def about_stats(db: Session = Depends(get_db), response: Response = None) -> dict[str, int]:  # type: ignore[assignment]
	result, was_hit = fetch_about_stats(db)
	if response is not None:
		response.headers["X-Cache"] = "hit" if was_hit else "miss"
	return result


@router.get("/api/about/library", response_model=dict[str, Any], include_in_schema=False)
def about_library(db: Session = Depends(get_db), response: Response = None) -> dict[str, Any]:  # type: ignore[assignment]
	"""Decisions per court and the years each covers, read live for the How it works page."""
	result, was_hit = fetch_about_library(db)
	if response is not None:
		response.headers["X-Cache"] = "hit" if was_hit else "miss"
	return result


@router.get("/api/fc-history", response_model=dict[str, Any], include_in_schema=False)
def fetch_fc_history(imm: str, db: Session = Depends(get_db)) -> dict[str, Any]:
	return fetch_fc_history_imm(db, imm)


@router.get("/api/fc-activity/timeline", response_model=dict[str, Any], include_in_schema=False)
def fc_activity_timeline(city: str = "", db: Session = Depends(get_db)) -> dict[str, Any]:
	"""Return yearly FC activity counts by province and total, optionally focused on a city."""
	return fetch_fc_activity_timeline(db, city=city)


@router.get("/api/fc-activity/breakdowns", response_model=dict[str, Any], include_in_schema=False)
def fc_activity_breakdowns(city: str = "", db: Session = Depends(get_db)) -> dict[str, Any]:
	"""Return bounded FC activity distributions using structured case fields."""
	return fetch_fc_activity_breakdowns(db, city=city)


@router.get("/api/fc-activity/flow", response_model=dict[str, Any], include_in_schema=False)
def fc_activity_flow(
	city: str = "",
	source_type: str = "",
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	return fetch_fc_activity_flow(db, city=city, source_type=source_type)


@router.get("/api/fc-activity/analytics", response_model=dict[str, Any], include_in_schema=False)
def fc_activity_analytics(
	x: str = "year",
	group_by: str = "full_history_resolution",
	year_from: int | None = None,
	year_to: int | None = None,
	city: str = "",
	source_type: str = "",
	db: Session = Depends(get_db),
	response: Response = None,  # type: ignore[assignment]
) -> dict[str, Any]:
	result, was_hit = fetch_fc_activity_analytics(
		db,
		x=x,
		group_by=group_by,
		year_from=year_from,
		year_to=year_to,
		city=city,
		source_type=source_type,
	)
	if response is not None:
		response.headers["X-Cache"] = "hit" if was_hit else "miss"
	return result


@router.get("/api/fc-activity/insights", response_model=dict[str, Any], include_in_schema=False)
def fc_activity_insights(
	city: str = "",
	year_from: int | None = None,
	year_to: int | None = None,
	decision_body: str = "",
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	"""Outcome rates, wait times and procedural breakdowns from the classified FC activity summaries."""
	return fetch_fc_activity_insights(db, city=city, year_from=year_from, year_to=year_to, decision_body=decision_body)


@router.get("/api/fc-activity/judges", response_model=dict[str, Any], include_in_schema=False)
def fc_activity_judges(
	min_decisions: int = 25,
	year_from: int | None = None,
	year_to: int | None = None,
	decision_body: str = "",
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	return fetch_fc_activity_judges(db, min_decisions=min_decisions, year_from=year_from, year_to=year_to, decision_body=decision_body)


@router.get("/api/fc-activity/counsel", response_model=dict[str, Any], include_in_schema=False)
def fc_activity_counsel(
	min_files: int = 20,
	year_from: int | None = None,
	year_to: int | None = None,
	decision_body: str = "",
	city: str = "",
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	return fetch_fc_activity_counsel(db, min_files=min_files, year_from=year_from, year_to=year_to, decision_body=decision_body, city=city)


@router.get("/api/fc-activity/motions", response_model=dict[str, Any], include_in_schema=False)
def fc_activity_motions(
	city: str = "",
	year_from: int | None = None,
	year_to: int | None = None,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	return fetch_fc_activity_motions(db, city=city, year_from=year_from, year_to=year_to)


@router.get("/api/fc-activity/dashboard", response_model=dict[str, Any], include_in_schema=False)
def fc_activity_dashboard(
	year_from: int | None = None,
	year_to: int | None = None,
	city: str = "",
	decision_body: str = "",
	application_type: str = "",
	representation: str = "",
	language: str = "",
	office: str = "",
	resolution: str = "",
	judge: str = "",
	counsel: str = "",
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	"""Every aggregate the FC Analytics tab draws, for one filter slice."""
	return fetch_fc_activity_dashboard(
		db, year_from=year_from, year_to=year_to, city=city, decision_body=decision_body, application_type=application_type,
		representation=representation, language=language, office=office, resolution=resolution, judge=judge, counsel=counsel,
	)


@router.get("/api/fc-activity/case", response_model=dict[str, Any], include_in_schema=False)
def fc_activity_case(imm: str, db: Session = Depends(get_db)) -> dict[str, Any]:
	return fetch_fc_activity_case(db, imm)


@router.get("/api/citation-intelligence/search", response_model=list[dict[str, Any]], include_in_schema=False)
def citation_intelligence_search(
	q: str = "",
	limit: int = 12,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	return _search_citation_cases(db, q, limit=max(1, min(50, limit)))


@router.get("/api/citation-intelligence/cases", response_model=list[dict[str, Any]], include_in_schema=False)
def citation_intelligence_cases(
	title: str = "",
	limit: int = 12,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	term = title.strip()
	if not term:
		return []
	rows = db.scalars(
		select(Case)
		.where(Case.title.ilike(f"%{term}%"))
		.order_by(Case.date.desc(), Case.id.desc())
		.limit(max(1, min(50, limit)))
	)
	return [
		{
			"case_id": case.id,
			"title": case.title,
			"citation": case.citation,
			"court": case.court,
			"date": case.date,
		}
		for case in rows
	]


@router.get("/api/citation-intelligence/{case_id}/overview", include_in_schema=False)
def citation_intelligence_overview(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	_get_case_or_404(case_id, db)
	return _ci_overview(db, case_id)


@router.get("/api/citation-intelligence/{case_id}/usage", include_in_schema=False)
def citation_intelligence_usage(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	"""Which paragraphs of the case citing decisions name, and where in those decisions the citations sit."""
	from . import citation_usage

	_get_case_or_404(case_id, db)
	return citation_usage.usage(db, case_id)


@router.get("/api/citation-intelligence/{case_id}/timeline", include_in_schema=False)
def citation_intelligence_timeline(case_id: int, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return _ci_timeline(db, case_id)


@router.get("/api/citation-intelligence/{case_id}/outcomes", include_in_schema=False)
def citation_intelligence_outcomes(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	_get_case_or_404(case_id, db)
	return _ci_outcomes(db, case_id)


@router.get("/api/citation-intelligence/{case_id}/courts", include_in_schema=False)
def citation_intelligence_courts(case_id: int, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return _ci_courts(db, case_id)


@router.get("/api/citation-intelligence/{case_id}/judges", include_in_schema=False)
def citation_intelligence_judges(case_id: int, limit: int = 30, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return _ci_judges(db, case_id, max(1, min(100, limit)))


@router.get("/api/citation-intelligence/{case_id}/statutes", include_in_schema=False)
def citation_intelligence_statutes(case_id: int, limit: int = 25, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return _ci_statutes(db, case_id, max(1, min(100, limit)))


@router.get("/api/citation-intelligence/{case_id}/companions", include_in_schema=False)
def citation_intelligence_companions(case_id: int, limit: int = 20, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return _co_cited_authorities(db, case_id, max(1, min(100, limit)))


@router.get("/api/citation-intelligence/{case_id}/table", include_in_schema=False)
def citation_intelligence_table(
	case_id: int,
	page: int = 1,
	page_size: int = 50,
	year: int | None = None,
	court: str | None = None,
	judge: str | None = None,
	gov_outcome: str | None = None,
	min_mentions: int = 1,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	_get_case_or_404(case_id, db)
	return _ci_table(
		db,
		case_id,
		page=max(1, page),
		page_size=max(1, min(200, page_size)),
		year=year,
		court=court,
		judge=judge,
		gov_outcome=gov_outcome,
		min_mentions=max(1, min_mentions),
	)


@router.get("/api/judge-profiles", response_model=list[dict[str, Any]], include_in_schema=False)
def judge_profiles(
	q: str = "",
	limit: int = 50,
	db: Session = Depends(get_db),
	response: Response = None,  # type: ignore[assignment]
) -> list[dict[str, Any]]:
	result, was_hit = fetch_judge_profiles(db, q=q, limit=limit)
	if response is not None:
		response.headers["X-Cache"] = "hit" if was_hit else "miss"
	return result


@router.get("/api/judge-profiles/{slug}", response_model=dict[str, Any], include_in_schema=False)
def judge_profile(
	slug: str,
	minister: list[str] | None = Query(default=None),
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	from .analytics_service import get_analytics_cache

	ministers = sorted({" ".join(value.split()) for value in (minister or []) if value.strip()})
	cached, hit = get_analytics_cache().get("judge_profile", slug=slug, ministers=ministers)
	if hit:
		return cached
	result = fetch_judge_profile_by_slug(db, slug, ministers=minister)
	get_analytics_cache().set("judge_profile", result, slug=slug, ministers=ministers)
	return result


@router.get(
	"/api/judge-profiles/{slug}/issues",
	response_model=dict[str, Any],
	responses={404: {"description": "Unknown canonical judge slug (detail.code: unknown_judge)"}},
)
def judge_profile_issues(slug: str, db: Session = Depends(get_db)) -> dict[str, Any]:
	result = fetch_judge_profile_issues(db, slug)
	if result["status"] == "unknown_judge":
		raise HTTPException(status_code=404, detail={
			"code": "unknown_judge",
			"message": "Unknown canonical judge slug. Choose a judge from Judge Profile.",
		})
	return result


@router.get("/about", include_in_schema=False)
def about_page() -> RedirectResponse:
	return RedirectResponse(url="/data-explorer?tab=about", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/citation-intelligence", include_in_schema=False)
def citation_intelligence_page() -> RedirectResponse:
	return RedirectResponse(url="/data-explorer?tab=citation-intelligence", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/judges", include_in_schema=False)
def judges_page() -> RedirectResponse:
	return RedirectResponse(url="/data-explorer?tab=judge-profile", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/fc-history", include_in_schema=False)
def fc_history_page() -> RedirectResponse:
	return RedirectResponse(url="/data-explorer?tab=fc-history", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get(
	"/judges/compare",
	response_model=dict[str, Any],
	responses={404: {"description": "Unknown canonical judge slug (detail.code: unknown_judge)"}},
)
def judge_comparison(
	a: str = Query(min_length=1, max_length=200, description="Canonical judge slug"),
	b: str = Query(min_length=1, max_length=200, description="Canonical judge slug"),
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	"""Compare stored research coverage, shared issues and outcomes; not a ranking."""
	result = fetch_judge_comparison(db, a, b)
	if result["status"] == "unknown_judge":
		raise HTTPException(status_code=404, detail={
			"code": "unknown_judge",
			"message": "Unknown canonical judge slug. Choose a judge from Judge Profile.",
			"unknown_slugs": result["unknown_slugs"],
		})
	return result


@router.get("/judges/{slug}", include_in_schema=False)
def judge_profile_page(slug: str) -> RedirectResponse:
	return RedirectResponse(url=f"/data-explorer?tab=judge-profile&judge={slug}", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


_SEARCH_SORT_VALUES = {"relevance", "newest", "oldest", "minister", "most_cited"}


def _reject_invalid_search_values(
	*, year: str = "", year_from: str = "", year_to: str = "", sort_by: str | None = None, limit: int | None = None, offset: int | None = None
) -> None:
	"""422 for values the search would otherwise silently ignore (the site's own pages never send these)."""
	problems: list[str] = []
	for name, value in (("year", year), ("year_from", year_from), ("year_to", year_to)):
		if value and not (len(value) == 4 and value.isascii() and value.isdigit()):
			problems.append(f"{name} must be a four-digit year")
	if sort_by is not None and sort_by not in _SEARCH_SORT_VALUES:
		problems.append("sort_by must be one of " + ", ".join(sorted(_SEARCH_SORT_VALUES)))
	if limit is not None and limit < 1:
		problems.append("limit must be at least 1")
	if offset is not None and offset < 0:
		problems.append("offset must be 0 or more")
	if problems:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="; ".join(problems))


@router.get("/analytics/search/cases", response_model=dict[str, Any])
def search_analytics_cases(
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
	cohort_id: str = "",
	facets: bool = True,
	citation_stats: bool = True,
	suggest: bool = False,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	_reject_invalid_search_values(year=year, year_from=year_from, year_to=year_to, sort_by=sort_by, limit=limit, offset=offset)
	return _run_analytics_case_search(
		db, query=query, cites=cites, government_outcome=government_outcome, decision_outcome=decision_outcome,
		minister=minister, judge=judge, court=court, year=year, year_from=year_from, year_to=year_to, law=law, country=country, cites_case_id=cites_case_id, tags=tags, case_type=case_type, search_full_text=search_full_text,
		sort_by=sort_by, limit=limit, offset=offset, cohort_id=cohort_id, include_facets=facets, include_citation_stats=citation_stats, names_only=suggest,
	)


@router.get("/analytics/search/tags", response_model=dict[str, Any])
def search_analytics_tags(q: str = "", limit: int = 12, db: Session = Depends(get_db)) -> dict[str, Any]:
	"""Stored tag values matching the typed text, with how many decisions carry each (for the Tag filter)."""
	return {"tags": fetch_tag_suggestions(db, q, limit)}


@router.get("/analytics/search/citation-stats", response_model=dict[str, Any])
def search_analytics_citation_stats(ids: str = "", db: Session = Depends(get_db)) -> dict[str, Any]:
	"""Citation counts for the result cards on screen, loaded after the results so they never delay them."""
	case_ids = [int(part) for part in ids.split(",") if part.strip().isdigit()][:100]
	return {"stats": fetch_page_citation_counts(db, case_ids)}


@router.get("/analytics/search/facets", response_model=dict[str, Any])
def search_analytics_facets(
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
	cohort_id: str = "",
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	"""Court, year and case-type counts for the current filters, loaded after the results so they never delay them."""
	_reject_invalid_search_values(year=year, year_from=year_from, year_to=year_to)
	return _run_analytics_case_search(
		db, query=query, cites=cites, government_outcome=government_outcome, decision_outcome=decision_outcome,
		minister=minister, judge=judge, court=court, year=year, year_from=year_from, year_to=year_to, law=law, country=country, cites_case_id=cites_case_id, tags=tags, case_type=case_type, search_full_text=search_full_text,
		cohort_id=cohort_id, facets_only=True,
	)


_CHOICE_GROUPS = ("tag", "law", "cites", "country", "judge")


@router.get("/analytics/search/choices", response_model=dict[str, Any])
def search_analytics_choices(
	group: str,
	q: str = "",
	query: str = "",
	cites: str = "",
	government_outcome: str = "",
	decision_outcome: str = "",
	minister: str = "",
	judge: str = "",
	court: str = "",
	year_from: str = "",
	year_to: str = "",
	law: str = "",
	country: str = "",
	cites_case_id: int | None = None,
	tags: str = "",
	case_type: str = "",
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	"""The choices of one filter that hold the typed text, with how many of the decisions now listed each would leave."""
	_reject_invalid_search_values(year_from=year_from, year_to=year_to)
	if group not in _CHOICE_GROUPS:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="group must be one of " + ", ".join(_CHOICE_GROUPS))
	return _run_analytics_case_search(
		db, query=query, cites=cites, government_outcome=government_outcome, decision_outcome=decision_outcome, minister=minister, judge=judge, court=court,
		year_from=year_from, year_to=year_to, law=law, country=country, cites_case_id=cites_case_id, tags=tags, case_type=case_type,
		choices_of=group, choices_like=" ".join(q.split())[:100],
	)


# Size limits for what a search may be given. The site's own pages never come near them; a 2,000-character search text
# got no answer in 60 s, a list of 400 tags ran to the 20 s limit, and an offset past 2^63 was a 500 (probe 01-02).
SEARCH_TEXT_MAX = 500
SEARCH_FIELD_MAX = 200
SEARCH_TAGS_MAX = 40
SEARCH_OFFSET_MAX = 200_000


def _reject_oversize_search_input(**fields: Any) -> None:
	problems: list[str] = []
	query = fields.get("query") or ""
	if len(query) > SEARCH_TEXT_MAX:
		problems.append(f"search text must be {SEARCH_TEXT_MAX} characters or fewer")
	for name in ("cites", "minister", "judge", "court", "law", "country", "case_type", "choices_like"):
		if len(fields.get(name) or "") > SEARCH_FIELD_MAX:
			problems.append(f"{name} must be {SEARCH_FIELD_MAX} characters or fewer")
	tags = fields.get("tags") or ""
	if len(tags) > 2000 or len([part for part in tags.split(",") if part.strip()]) > SEARCH_TAGS_MAX:
		problems.append(f"at most {SEARCH_TAGS_MAX} tags at once")
	offset = fields.get("offset")
	if offset is not None and offset > SEARCH_OFFSET_MAX:
		problems.append(f"offset must be {SEARCH_OFFSET_MAX} or less")
	if problems:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="; ".join(problems))


def _run_analytics_case_search(db: Session, *, cohort_id: str = "", **kwargs: Any) -> dict[str, Any]:
	_reject_oversize_search_input(**kwargs)
	cohort_ids = None
	if cohort_id:
		if cohort_id != "discussion_units_core_300":
			raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown case cohort")
		cohort_ids = list(load_discussion_unit_cohort())
	found = fetch_analytics_search_cases(
		db,
		cohort_ids=cohort_ids,
		**kwargs,
	)
	# A decision on the checked list of decisions set aside on appeal carries a short label for its result card.
	for item in found.get("results") or ():
		if isinstance(item, dict):
			down = appeal_history.overturned_by(item.get("citation"))
			if down:
				item["appeal_label"] = appeal_history.RESULTS[down[0]["result"]]
				item["appeal_citation"] = down[0]["fca_citation"]
	return found


def _csv_safe_cell(value: Any) -> str:
	text_value = "" if value is None else str(value)
	if text_value.startswith(("=", "+", "-", "@")):
		return "'" + text_value
	return text_value


@router.get(
	"/search/export.csv",
	response_class=Response,
	responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
)
def export_search_analytics_cases(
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
	cohort_id: str = "",
	db: Session = Depends(get_db),
) -> Response:
	cohort_ids = None
	if cohort_id:
		if cohort_id != "discussion_units_core_300":
			raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown case cohort")
		cohort_ids = list(load_discussion_unit_cohort())

	rows: list[dict[str, Any]] = []
	while len(rows) < 1000:
		page = fetch_analytics_search_cases(
			db,
			query=query,
			cites=cites,
			government_outcome=government_outcome,
			decision_outcome=decision_outcome,
			minister=minister,
			judge=judge,
			court=court,
			year=year,
			year_from=year_from,
			year_to=year_to,
			law=law,
			country=country,
			cites_case_id=cites_case_id,
			tags=tags,
			case_type=case_type,
			search_full_text=search_full_text,
			sort_by=sort_by,
			limit=min(100, 1000 - len(rows)),
			offset=len(rows),
			cohort_ids=cohort_ids,
		)
		page_rows = page.get("results", [])
		rows.extend(page_rows[: 1000 - len(rows)])
		if len(page_rows) < 100 or not page_rows:
			break

	output = io.StringIO(newline="")
	writer = csv.writer(output)
	writer.writerow(["citation", "title", "court", "date", "judge", "outcome", "iLit URL"])
	for row in rows:
		government_outcome = row.get("government_outcome")
		outcome = (
			government_outcome
			if government_outcome in {"won", "lost"}
			else row.get("decision_outcome")
		)
		writer.writerow(
			[
				_csv_safe_cell(row.get("citation")),
				_csv_safe_cell(row.get("title")),
				_csv_safe_cell(row.get("court")),
				_csv_safe_cell(row.get("date")),
				_csv_safe_cell(row.get("judge")),
				_csv_safe_cell(outcome),
				_csv_safe_cell(f"/data-explorer?case_id={row['case_id']}"),
			]
		)
	return Response(
		content="\ufeff" + output.getvalue(),
		media_type="text/csv",
		headers={"Content-Disposition": 'attachment; filename="case-search.csv"'},
	)


@router.get("/cases/{case_id}/paragraph-positions", response_model=dict[str, Any])
def get_case_paragraph_positions(case_id: int) -> dict[str, Any]:
	"""Whose-position tags and one-line summaries for a decision (preview). Stored data only; no model call."""
	return case_positions(case_id)


@router.get("/cases/{case_id}/case-frame", response_model=dict[str, Any])
def get_case_frame(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	"""The stored case frame (parties, earlier decisions, issues, arguments, challenged part). Off unless CASELIBRARY_CASE_FRAME_ENABLED=1."""
	return _case_frame(case_id, db)


@router.get("/cases/{case_id}/issue-map", response_model=dict[str, Any])
def get_case_issue_map(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	"""The stored issue map of a decision: each issue the court decided, who won, and the paragraph that says so. Stored data only."""
	return _case_issue_map(case_id, db)


@router.get("/cases/{case_id}/paragraph-notes", response_model=dict[str, Any])
def get_case_paragraph_notes(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	"""One-line notes for the paragraphs of a decision, keyed by paragraph number. Stored data only; no model call."""
	return _case_paragraph_notes(case_id, db)


@router.get("/cases/{case_id}/note-links", response_model=dict[str, Any])
def get_case_note_links(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	"""Stored "possibly the same point" links from this decision's paragraph notes to notes in other decisions. No model call."""
	return _case_note_links(case_id, db)


@router.get("/cases/{case_id}/paragraph-assessments", response_model=dict[str, Any])
def get_case_paragraph_assessments(case_id: int) -> dict[str, Any]:
	return load_paragraph_assessments(case_id, enforce_cohort=False)


@router.get("/analytics/search/cohort-assessments", response_model=dict[str, Any])
def search_cohort_assessment_records(
	query: str = "",
	cohort_id: str = "discussion_units_core_300",
	limit: int = 50,
) -> dict[str, Any]:
	if cohort_id != "discussion_units_core_300":
		raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown case cohort")
	return search_cohort_assessments(query, limit=limit)


@router.get("/analytics/search/cohort-assessments/compare", response_model=dict[str, Any])
def compare_cohort_assessment_records(
	query: str = "",
	topic: str = "",
	role: str = "",
	limit: int = 25,
	cohort_id: str = "discussion_units_core_300",
) -> dict[str, Any]:
	if cohort_id != "discussion_units_core_300":
		raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown case cohort")
	return compare_cohort_assessments(query, topic=topic, role=role, limit=limit)


@router.get("/analytics/search/ministers", response_model=dict[str, list[str]])
def get_analytics_search_ministers(db: Session = Depends(get_db)) -> dict[str, list[str]]:
	return fetch_analytics_search_ministers(db)


@router.get("/analytics/search/cases/{case_id}", response_model=dict[str, Any])
def get_analytics_search_case(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	return fetch_analytics_search_case_detail(db, case_id)


@router.get("/analytics/themes", response_model=dict[str, Any])
def get_analytics_themes(db: Session = Depends(get_db)) -> dict[str, Any]:
	return cached_slow_result("theme_breakdown", fetch_theme_breakdown, db)


@router.get("/analytics/statute-tag-matrix", response_model=dict[str, Any])
def get_statute_tag_matrix(
	pinpoint: str,
	limit_tags: int = 20,
	limit_citations: int = 15,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	return fetch_statute_tag_affinity(
		db,
		pinpoint,
		limit_tags=max(1, min(50, limit_tags)),
		limit_citations=max(1, min(50, limit_citations)),
	)


@router.get("/cases/{case_id}/contextual-anchors", response_model=list[dict[str, Any]])
def get_case_contextual_anchors(
	case_id: int,
	proximity_window: int = 250,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return fetch_case_contextual_anchors(
		db,
		case_id,
		proximity_window=max(50, min(1000, proximity_window)),
	)


@router.get("/cases/{case_id}/thematic-signature", response_model=dict[str, Any])
def get_case_thematic_signature(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	_get_case_or_404(case_id, db)
	sig = compute_case_thematic_signature(db, case_id)
	return sig.__dict__


@router.get("/analytics/cases/{case_id}/thematic-cluster", response_model=dict[str, Any])
def get_case_thematic_cluster(
	case_id: int,
	limit: int = 10,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	_get_case_or_404(case_id, db)
	return find_thematically_similar_cases(
		db,
		case_id,
		limit=max(1, min(50, limit)),
	)


@router.get("/analytics/tags", response_model=dict[str, Any])
def get_tag_analytics(db: Session = Depends(get_db)) -> dict[str, Any]:
	return cached_slow_result("all_tag_analytics", fetch_all_tag_analytics, db)


@router.get(
	"/issue-brief",
	response_model=dict[str, Any],
	summary="Build a legal issue brief for a tag",
	description=(
		"Summarizes active-taxonomy tagged decisions by year, outcome, and court, "
		"with resolved case authorities and traceable decision links. Outcome percentages "
		"use all decisions in the year as denominator and each split includes the "
		"unclassified count and denominator. An empty tag returns an empty brief."
	),
)
def get_issue_brief(
	tag: str = Query("", max_length=356, description="Exact legal tag in category:value form; empty is supported."),
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	return fetch_issue_brief(db, tag)


@router.get("/issue-brief-ui", response_class=HTMLResponse, include_in_schema=False)
def get_issue_brief_ui(
	tag: str = Query("", max_length=356, description="Exact legal tag in category:value form."),
	db: Session = Depends(get_db),
) -> str:
	return issue_brief_page_html(fetch_issue_brief(db, tag))


def get_case_metadata_pass(case_id: int, db: Session) -> dict[str, object]:
	return _get_case_metadata_pass_impl(
		case_id,
		db,
		get_case_fn=_get_case_or_404,
		build_extracted_fn=_build_reader_extracted_metadata,
		build_normalized_fn=_build_metadata_pass_normalized_rows,
	)


@router.get("/citation-pass", response_class=HTMLResponse, include_in_schema=False)
def citation_pass_page() -> str:
	return citation_pass_page_html()


@router.get("/cases/{case_id}/citation-pass", response_model=dict[str, Any])
def get_case_citation_pass(case_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
	return build_case_citation_pass(
		case_id,
		db,
		get_case_fn=_get_case_or_404,
		extract_case_fn=extract_case_citation_matches,
		extract_statute_fn=extract_statute_reference_matches,
		extract_metadata_fn=extract_metadata_observations,
	)


@router.get("/cases/{case_id}/citation-pass/detail", response_model=dict[str, Any])
def get_case_citation_pass_detail(
	case_id: int,
	layer: str,
	offset_start: int,
	offset_end: int,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	return build_case_citation_pass_detail(
		case_id,
		layer,
		offset_start,
		offset_end,
		db,
		get_case_fn=_get_case_or_404,
		extract_case_fn=extract_case_citation_matches,
		extract_statute_fn=extract_statute_reference_matches,
		stored_case_fn=_stored_case_citation_details,
		stored_statute_fn=_stored_statute_reference_details,
	)


@router.get("/citation-map/authorities", response_model=list[CitationMapAuthorityResponse])
def get_citation_map_authorities(
	limit: int = 50,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	return _top_authorities(db, limit=max(1, min(200, limit)))


@router.get("/citation-map/cases", response_model=list[CitationMapCaseNode])
def search_citation_map_cases(
	q: str,
	limit: int = 12,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	return _search_citation_cases(db, q, limit=max(1, min(30, limit)))


@router.get("/citation-map/cases/review/fc-priority", response_model=list[CitationMapCaseNode])
def review_fc_priority_cases(
	limit: int = 300,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	return _review_fc_priority_cases(db, limit=max(1, min(500, limit)))


@router.get("/citation-map/topics", response_model=list[CitationMapTopicResponse])
def get_citation_map_topics(
	q: str = "",
	limit: int = 100,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	return _citation_map_topics(db, q, limit=max(1, min(250, limit)))


@router.get("/citation-map/issues/graph", response_model=CitationIssueMapResponse)
def get_citation_issue_map(
	category: str,
	value: str,
	limit: int = 50,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	if category not in {"issue", "statute", "legal_area"}:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported tag category")
	return _citation_issue_map(db, category, value, limit=max(10, min(200, limit)))


@router.get("/citation-map/cases/{case_id}/authority-map", response_model=CitationMapNeighborhoodResponse)
def get_case_authority_map(
	case_id: int,
	limit: int = 5,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	case = _get_case_or_404(case_id, db)
	return _case_authority_map(db, case, limit=max(1, min(12, limit)))


@router.get("/citation-map/cases/{case_id}/tags", response_model=list[CitationMapLegalTagResponse])
def get_citation_map_case_tags(
	case_id: int,
	limit: int = 100,
	display_limit: int | None = None,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	# Apply display ranking by default, capping at 8-10 tags
	# Can be disabled by passing display_limit=-1
	if display_limit is None:
		display_limit = 10  # Default: show top 10 tags ranked by rarity
	elif display_limit < 0:
		display_limit = None  # Disable ranking/capping

	return _case_legal_tags(
		db, case_id, limit=max(1, min(250, limit)), display_limit=display_limit
	)


@router.get("/citation-map/common-citers", response_model=list[CitationMapCommonCiterResponse])
def get_common_citing_cases(
	case_ids: str,
	limit: int = 50,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	try:
		selected_ids = list(dict.fromkeys(int(value.strip()) for value in case_ids.split(",") if value.strip()))
	except ValueError as exc:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="case_ids must be integers") from exc
	if len(selected_ids) < 2 or len(selected_ids) > 3:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Select two or three distinct cases")
	return _common_citing_cases(db, selected_ids, limit=max(1, min(200, limit)))


@router.get("/citation-map/paths", response_model=list[CitationMapPathResponse])
def get_citation_paths(
	source_case_id: int,
	target_case_id: int,
	max_hops: int = 3,
	limit: int = 5,
	per_node_limit: int = 40,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	_get_case_or_404(source_case_id, db)
	_get_case_or_404(target_case_id, db)
	return _citation_paths(
		db,
		source_case_id,
		target_case_id,
		max_hops=max(1, min(6, max_hops)),
		limit=max(1, min(25, limit)),
		per_node_limit=max(5, min(120, per_node_limit)),
	)


@router.get("/citation-map/paths/contextual", response_model=list[CitationMapContextualPathResponse])
def get_contextual_citation_paths(
	source_case_id: int,
	target_case_id: int,
	max_hops: int = 3,
	limit: int = 5,
	per_node_limit: int = 40,
	hop_context_limit: int = 1,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	_get_case_or_404(source_case_id, db)
	_get_case_or_404(target_case_id, db)
	return _citation_contextual_paths(
		db,
		source_case_id,
		target_case_id,
		max_hops=max(1, min(6, max_hops)),
		limit=max(1, min(25, limit)),
		per_node_limit=max(5, min(120, per_node_limit)),
		hop_context_limit=max(1, min(5, hop_context_limit)),
	)


@router.get("/citation-map/paths/hidden", response_model=list[CitationMapHiddenBridgeResponse])
def get_hidden_citation_bridges(
	source_case_id: int,
	target_case_id: int,
	max_hops: int = 4,
	path_limit: int = 20,
	per_node_limit: int = 60,
	limit: int = 15,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	if source_case_id == target_case_id:
		raise HTTPException(
			status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
			detail="source_case_id and target_case_id must be different",
		)
	_get_case_or_404(source_case_id, db)
	_get_case_or_404(target_case_id, db)
	return _citation_hidden_bridges(
		db,
		source_case_id,
		target_case_id,
		max_hops=max(2, min(8, max_hops)),
		path_limit=max(1, min(40, path_limit)),
		per_node_limit=max(5, min(150, per_node_limit)),
		bridge_limit=max(1, min(60, limit)),
	)


@router.get("/citation-map/paths/hidden.csv")
def export_hidden_citation_bridges(
	source_case_id: int,
	target_case_id: int,
	max_hops: int = 4,
	path_limit: int = 20,
	per_node_limit: int = 60,
	limit: int = 15,
	db: Session = Depends(get_db),
) -> Response:
	rows = get_hidden_citation_bridges(
		source_case_id=source_case_id,
		target_case_id=target_case_id,
		max_hops=max_hops,
		path_limit=path_limit,
		per_node_limit=per_node_limit,
		limit=limit,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = [
		"bridge_case_id",
		"bridge_title",
		"bridge_citation",
		"path_count",
		"weighted_support",
		"average_relative_position",
		"average_path_hops",
	]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		bridge = row.get("bridge_case") or {}
		writer.writerow(
			{
				"bridge_case_id": bridge.get("case_id"),
				"bridge_title": bridge.get("title"),
				"bridge_citation": bridge.get("citation"),
				"path_count": row.get("path_count"),
				"weighted_support": row.get("weighted_support"),
				"average_relative_position": row.get("average_relative_position"),
				"average_path_hops": row.get("average_path_hops"),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": f'attachment; filename="hidden-bridges-{source_case_id}-to-{target_case_id}.csv"'},
	)


@router.get(
	"/citation-map/cases/{case_id}/authority-signals",
	response_model=list[CitationMapAuthoritySignalResponse],
)
def get_citation_authority_signals(
	case_id: int,
	limit: int = 20,
	context_limit: int = 3,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return _citation_authority_signals(
		db,
		case_id,
		limit=max(1, min(80, limit)),
		context_limit=max(1, min(10, context_limit)),
	)


@router.get("/citation-map/cases/{case_id}/authority-signals.csv")
def export_citation_authority_signals(
	case_id: int,
	limit: int = 20,
	context_limit: int = 3,
	db: Session = Depends(get_db),
) -> Response:
	_get_case_or_404(case_id, db)
	rows = _citation_authority_signals(
		db,
		case_id,
		limit=max(1, min(80, limit)),
		context_limit=max(1, min(10, context_limit)),
	)
	buffer = io.StringIO(newline="")
	fieldnames = [
		"authority_case_id",
		"authority_title",
		"authority_citation",
		"occurrence_count",
		"distinct_chunks",
		"gravity_share",
		"global_citing_cases",
		"surprise_score",
		"originality_score",
		"boilerplate_hits",
		"first_chunk_index",
		"last_chunk_index",
	]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		authority = row.get("authority") or {}
		writer.writerow(
			{
				"authority_case_id": authority.get("case_id"),
				"authority_title": authority.get("title"),
				"authority_citation": authority.get("citation"),
				"occurrence_count": row.get("occurrence_count"),
				"distinct_chunks": row.get("distinct_chunks"),
				"gravity_share": row.get("gravity_share"),
				"global_citing_cases": row.get("global_citing_cases"),
				"surprise_score": row.get("surprise_score"),
				"originality_score": row.get("originality_score"),
				"boilerplate_hits": row.get("boilerplate_hits"),
				"first_chunk_index": row.get("first_chunk_index"),
				"last_chunk_index": row.get("last_chunk_index"),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": f'attachment; filename="authority-signals-{case_id}.csv"'},
	)


@router.get(
	"/citation-map/cases/{case_id}/missing-authorities",
	response_model=list[CitationMapMissingAuthorityResponse],
)
def get_citation_missing_authorities(
	case_id: int,
	peer_limit: int = 40,
	limit: int = 20,
	min_peer_share: float = 0.2,
	min_peer_citations: int = 2,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	if not (0.0 <= min_peer_share <= 1.0):
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="min_peer_share must be between 0 and 1")
	_get_case_or_404(case_id, db)
	return _citation_missing_authorities(
		db,
		case_id,
		peer_limit=max(5, min(200, peer_limit)),
		result_limit=max(1, min(100, limit)),
		min_peer_share=min_peer_share,
		min_peer_citations=max(1, min(30, min_peer_citations)),
	)


@router.get("/citation-map/cases/{case_id}/missing-authorities.csv")
def export_citation_missing_authorities(
	case_id: int,
	peer_limit: int = 40,
	limit: int = 20,
	min_peer_share: float = 0.2,
	min_peer_citations: int = 2,
	db: Session = Depends(get_db),
) -> Response:
	rows = get_citation_missing_authorities(
		case_id=case_id,
		peer_limit=peer_limit,
		limit=limit,
		min_peer_share=min_peer_share,
		min_peer_citations=min_peer_citations,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = [
		"authority_case_id",
		"authority_title",
		"authority_citation",
		"peer_citing_cases",
		"peer_coverage",
		"peer_occurrences",
		"rarity_boost",
		"priority_score",
	]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		authority = row.get("authority") or {}
		writer.writerow(
			{
				"authority_case_id": authority.get("case_id"),
				"authority_title": authority.get("title"),
				"authority_citation": authority.get("citation"),
				"peer_citing_cases": row.get("peer_citing_cases"),
				"peer_coverage": row.get("peer_coverage"),
				"peer_occurrences": row.get("peer_occurrences"),
				"rarity_boost": row.get("rarity_boost"),
				"priority_score": row.get("priority_score"),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": f'attachment; filename="missing-authorities-{case_id}.csv"'},
	)


@router.get(
	"/citation-map/cases/{case_id}/position-profiles",
	response_model=list[CitationMapPositionProfileResponse],
)
def get_citation_position_profiles(
	case_id: int,
	limit: int = 30,
	min_occurrences: int = 1,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return _citation_position_profiles(
		db,
		case_id,
		limit=max(1, min(120, limit)),
		min_occurrences=max(1, min(50, min_occurrences)),
	)


@router.get("/citation-map/cases/{case_id}/position-profiles.csv")
def export_citation_position_profiles(
	case_id: int,
	limit: int = 30,
	min_occurrences: int = 1,
	db: Session = Depends(get_db),
) -> Response:
	rows = get_citation_position_profiles(
		case_id=case_id,
		limit=limit,
		min_occurrences=min_occurrences,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = [
		"authority_case_id",
		"authority_title",
		"authority_citation",
		"occurrence_count",
		"avg_chunk_index",
		"first_chunk_index",
		"last_chunk_index",
		"first_half_hits",
		"second_half_hits",
	]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		authority = row.get("authority") or {}
		writer.writerow(
			{
				"authority_case_id": authority.get("case_id"),
				"authority_title": authority.get("title"),
				"authority_citation": authority.get("citation"),
				"occurrence_count": row.get("occurrence_count"),
				"avg_chunk_index": row.get("avg_chunk_index"),
				"first_chunk_index": row.get("first_chunk_index"),
				"last_chunk_index": row.get("last_chunk_index"),
				"first_half_hits": row.get("first_half_hits"),
				"second_half_hits": row.get("second_half_hits"),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": f'attachment; filename="position-profiles-{case_id}.csv"'},
	)


@router.get(
	"/citation-map/cases/{case_id}/completion-suggestions",
	response_model=list[CitationMapCompletionSuggestionResponse],
)
def get_citation_completion_suggestions(
	case_id: int,
	peer_limit: int = 40,
	limit: int = 20,
	min_peer_share: float = 0.2,
	min_peer_citations: int = 2,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	if not (0.0 <= min_peer_share <= 1.0):
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="min_peer_share must be between 0 and 1")
	_get_case_or_404(case_id, db)
	return _citation_completion_suggestions(
		db,
		case_id,
		peer_limit=max(5, min(200, peer_limit)),
		limit=max(1, min(100, limit)),
		min_peer_share=min_peer_share,
		min_peer_citations=max(1, min(30, min_peer_citations)),
	)


@router.get("/citation-map/cases/{case_id}/completion-suggestions.csv")
def export_citation_completion_suggestions(
	case_id: int,
	peer_limit: int = 40,
	limit: int = 20,
	min_peer_share: float = 0.2,
	min_peer_citations: int = 2,
	db: Session = Depends(get_db),
) -> Response:
	rows = get_citation_completion_suggestions(
		case_id=case_id,
		peer_limit=peer_limit,
		limit=limit,
		min_peer_share=min_peer_share,
		min_peer_citations=min_peer_citations,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = [
		"authority_case_id",
		"authority_title",
		"authority_citation",
		"peer_citing_cases",
		"peer_coverage",
		"rarity_boost",
		"expected_occurrences",
		"recommendation_score",
	]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		authority = row.get("authority") or {}
		writer.writerow(
			{
				"authority_case_id": authority.get("case_id"),
				"authority_title": authority.get("title"),
				"authority_citation": authority.get("citation"),
				"peer_citing_cases": row.get("peer_citing_cases"),
				"peer_coverage": row.get("peer_coverage"),
				"rarity_boost": row.get("rarity_boost"),
				"expected_occurrences": row.get("expected_occurrences"),
				"recommendation_score": row.get("recommendation_score"),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": f'attachment; filename="completion-suggestions-{case_id}.csv"'},
	)


@router.get("/citation-map/surprises", response_model=list[CitationMapSurpriseResponse])
def get_citation_surprises(
	category: str | None = None,
	value: str | None = None,
	start_year: int | None = None,
	end_year: int | None = None,
	limit: int = 50,
	min_occurrences: int = 1,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	if bool(category) != bool(value):
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="category and value must be provided together")
	if category and category not in {"issue", "statute", "legal_area", "outcome"}:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported tag category")
	if start_year is not None and end_year is not None and start_year > end_year:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="start_year cannot be greater than end_year")
	return _citation_surprise_feed(
		db,
		category=category,
		value=value,
		start_year=start_year,
		end_year=end_year,
		limit=max(1, min(250, limit)),
		min_occurrences=max(1, min(50, min_occurrences)),
	)


@router.get("/citation-map/surprises.csv")
def export_citation_surprises(
	category: str | None = None,
	value: str | None = None,
	start_year: int | None = None,
	end_year: int | None = None,
	limit: int = 50,
	min_occurrences: int = 1,
	db: Session = Depends(get_db),
) -> Response:
	rows = get_citation_surprises(
		category=category,
		value=value,
		start_year=start_year,
		end_year=end_year,
		limit=limit,
		min_occurrences=min_occurrences,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = [
		"source_case_id",
		"source_title",
		"source_citation",
		"authority_case_id",
		"authority_title",
		"authority_citation",
		"occurrence_count",
		"global_citing_cases",
		"gravity_share",
		"surprise_score",
	]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		source_case = row.get("source_case") or {}
		authority = row.get("authority") or {}
		writer.writerow(
			{
				"source_case_id": source_case.get("case_id"),
				"source_title": source_case.get("title"),
				"source_citation": source_case.get("citation"),
				"authority_case_id": authority.get("case_id"),
				"authority_title": authority.get("title"),
				"authority_citation": authority.get("citation"),
				"occurrence_count": row.get("occurrence_count"),
				"global_citing_cases": row.get("global_citing_cases"),
				"gravity_share": row.get("gravity_share"),
				"surprise_score": row.get("surprise_score"),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": 'attachment; filename="citation-surprises.csv"'},
	)


@router.get("/citation-map/authorities/replacement", response_model=CitationMapReplacementResponse)
def get_citation_replacement_trend(
	old_case_id: int,
	new_case_id: int,
	start_year: int | None = None,
	end_year: int | None = None,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	if old_case_id == new_case_id:
		raise HTTPException(
			status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
			detail="old_case_id and new_case_id must be different",
		)
	if start_year is not None and end_year is not None and start_year > end_year:
		raise HTTPException(
			status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
			detail="start_year cannot be greater than end_year",
		)
	_get_case_or_404(old_case_id, db)
	_get_case_or_404(new_case_id, db)
	return _citation_replacement_trend(
		db,
		old_case_id,
		new_case_id,
		start_year=start_year,
		end_year=end_year,
	)


@router.get("/citation-map/authorities/lifecycle", response_model=list[CitationMapAuthorityLifecycleResponse])
def get_citation_authority_lifecycle(
	category: str | None = None,
	value: str | None = None,
	start_year: int | None = None,
	end_year: int | None = None,
	limit: int = 25,
	recent_years: int = 3,
	prior_years: int = 3,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	if bool(category) != bool(value):
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="category and value must be provided together")
	if category and category not in {"issue", "statute", "legal_area", "outcome"}:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported tag category")
	if start_year is not None and end_year is not None and start_year > end_year:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="start_year cannot be greater than end_year")
	return _citation_authority_lifecycle(
		db,
		category=category,
		value=value,
		start_year=start_year,
		end_year=end_year,
		limit=max(1, min(120, limit)),
		recent_years=max(1, min(10, recent_years)),
		prior_years=max(1, min(10, prior_years)),
	)


@router.get("/citation-map/authorities/lifecycle.csv")
def export_citation_authority_lifecycle(
	category: str | None = None,
	value: str | None = None,
	start_year: int | None = None,
	end_year: int | None = None,
	limit: int = 25,
	recent_years: int = 3,
	prior_years: int = 3,
	db: Session = Depends(get_db),
) -> Response:
	rows = get_citation_authority_lifecycle(
		category=category,
		value=value,
		start_year=start_year,
		end_year=end_year,
		limit=limit,
		recent_years=recent_years,
		prior_years=prior_years,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = [
		"authority_case_id",
		"authority_title",
		"authority_citation",
		"recent_citing_cases",
		"prior_citing_cases",
		"total_citing_cases",
		"velocity",
		"decay",
		"lifecycle_stage",
	]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		authority = row.get("authority") or {}
		writer.writerow(
			{
				"authority_case_id": authority.get("case_id"),
				"authority_title": authority.get("title"),
				"authority_citation": authority.get("citation"),
				"recent_citing_cases": row.get("recent_citing_cases"),
				"prior_citing_cases": row.get("prior_citing_cases"),
				"total_citing_cases": row.get("total_citing_cases"),
				"velocity": row.get("velocity"),
				"decay": row.get("decay"),
				"lifecycle_stage": row.get("lifecycle_stage"),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": 'attachment; filename="authority-lifecycle.csv"'},
	)


@router.get("/citation-map/courts/flow", response_model=list[CitationMapCourtFlowResponse])
def get_citation_cross_court_flow(
	start_year: int | None = None,
	end_year: int | None = None,
	limit: int = 40,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	if start_year is not None and end_year is not None and start_year > end_year:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="start_year cannot be greater than end_year")
	return _citation_cross_court_flow(
		db,
		start_year=start_year,
		end_year=end_year,
		limit=max(1, min(200, limit)),
	)


@router.get("/citation-map/courts/flow.csv")
def export_citation_cross_court_flow(
	start_year: int | None = None,
	end_year: int | None = None,
	limit: int = 40,
	db: Session = Depends(get_db),
) -> Response:
	rows = get_citation_cross_court_flow(
		start_year=start_year,
		end_year=end_year,
		limit=limit,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = ["source_court", "target_court", "citing_case_count", "citation_occurrences"]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		writer.writerow(
			{
				"source_court": row.get("source_court"),
				"target_court": row.get("target_court"),
				"citing_case_count": row.get("citing_case_count"),
				"citation_occurrences": row.get("citation_occurrences"),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": 'attachment; filename="cross-court-flow.csv"'},
	)


@router.get("/citation-map/authorities/landmarks", response_model=list[CitationMapLandmarkCandidateResponse])
def get_citation_landmark_candidates(
	limit: int = 20,
	recent_years: int = 3,
	baseline_years: int = 5,
	min_recent: int = 20,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	return _citation_landmark_candidates(
		db,
		limit=max(1, min(100, limit)),
		recent_years=max(1, min(10, recent_years)),
		baseline_years=max(1, min(20, baseline_years)),
		min_recent=max(1, min(200, min_recent)),
	)


@router.get("/citation-map/authorities/landmarks.csv")
def export_citation_landmark_candidates(
	limit: int = 20,
	recent_years: int = 3,
	baseline_years: int = 5,
	min_recent: int = 20,
	db: Session = Depends(get_db),
) -> Response:
	rows = get_citation_landmark_candidates(
		limit=limit,
		recent_years=recent_years,
		baseline_years=baseline_years,
		min_recent=min_recent,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = [
		"case_id",
		"title",
		"citation",
		"recent_citing_cases",
		"baseline_citing_cases",
		"emergence_score",
		"lift_ratio",
		"recent_start_year",
		"recent_end_year",
		"baseline_start_year",
		"baseline_end_year",
	]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		case_node = row.get("case") or {}
		writer.writerow(
			{
				"case_id": case_node.get("case_id"),
				"title": case_node.get("title"),
				"citation": case_node.get("citation"),
				"recent_citing_cases": row.get("recent_citing_cases"),
				"baseline_citing_cases": row.get("baseline_citing_cases"),
				"emergence_score": row.get("emergence_score"),
				"lift_ratio": row.get("lift_ratio"),
				"recent_start_year": (row.get("recent_window") or {}).get("start_year"),
				"recent_end_year": (row.get("recent_window") or {}).get("end_year"),
				"baseline_start_year": (row.get("baseline_window") or {}).get("start_year"),
				"baseline_end_year": (row.get("baseline_window") or {}).get("end_year"),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": 'attachment; filename="landmark-candidates.csv"'},
	)


@router.get("/citation-map/issues/shifts", response_model=list[CitationMapReplacementResponse])
def get_citation_doctrine_shifts(
	category: str,
	value: str,
	limit: int = 10,
	candidate_limit: int = 12,
	start_year: int | None = None,
	end_year: int | None = None,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	if category not in {"issue", "statute", "legal_area"}:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported tag category")
	if start_year is not None and end_year is not None and start_year > end_year:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="start_year cannot be greater than end_year")
	return _citation_doctrine_shifts(
		db,
		category=category,
		value=value,
		limit=max(1, min(50, limit)),
		candidate_limit=max(4, min(40, candidate_limit)),
		start_year=start_year,
		end_year=end_year,
	)


@router.get("/citation-map/issues/dashboard", response_model=CitationMapShiftDashboardResponse)
def get_citation_shift_dashboard(
	category: str,
	value: str,
	start_year: int | None = None,
	end_year: int | None = None,
	replacement_limit: int = 8,
	lifecycle_limit: int = 40,
	surprise_limit: int = 25,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	if category not in {"issue", "statute", "legal_area"}:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported tag category")
	if start_year is not None and end_year is not None and start_year > end_year:
		raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="start_year cannot be greater than end_year")
	return _citation_shift_dashboard(
		db,
		category=category,
		value=value,
		start_year=start_year,
		end_year=end_year,
		replacement_limit=max(1, min(30, replacement_limit)),
		lifecycle_limit=max(5, min(200, lifecycle_limit)),
		surprise_limit=max(1, min(200, surprise_limit)),
	)


@router.get("/citation-map/issues/dashboard.csv")
def export_citation_shift_dashboard(
	category: str,
	value: str,
	start_year: int | None = None,
	end_year: int | None = None,
	replacement_limit: int = 8,
	lifecycle_limit: int = 40,
	surprise_limit: int = 25,
	db: Session = Depends(get_db),
) -> Response:
	payload = get_citation_shift_dashboard(
		category=category,
		value=value,
		start_year=start_year,
		end_year=end_year,
		replacement_limit=replacement_limit,
		lifecycle_limit=lifecycle_limit,
		surprise_limit=surprise_limit,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = ["section", "case_id", "title", "citation", "score", "status", "meta"]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in payload.get("replacement_candidates", []):
		old_node = row.get("old_authority") or {}
		new_node = row.get("new_authority") or {}
		writer.writerow(
			{
				"section": "replacement_candidate",
				"case_id": f'{old_node.get("case_id")}->{new_node.get("case_id")}',
				"title": f'{old_node.get("title")} -> {new_node.get("title")}',
				"citation": f'{old_node.get("citation")} -> {new_node.get("citation")}',
				"score": row.get("replacement_score"),
				"status": row.get("status"),
				"meta": "",
			}
		)
	for row in payload.get("emerging_authorities", []):
		authority = row.get("authority") or {}
		writer.writerow(
			{
				"section": "emerging_authority",
				"case_id": authority.get("case_id"),
				"title": authority.get("title"),
				"citation": authority.get("citation"),
				"score": row.get("velocity"),
				"status": row.get("lifecycle_stage"),
				"meta": f'recent={row.get("recent_citing_cases")};prior={row.get("prior_citing_cases")}',
			}
		)
	for row in payload.get("declining_authorities", []):
		authority = row.get("authority") or {}
		writer.writerow(
			{
				"section": "declining_authority",
				"case_id": authority.get("case_id"),
				"title": authority.get("title"),
				"citation": authority.get("citation"),
				"score": row.get("decay"),
				"status": row.get("lifecycle_stage"),
				"meta": f'recent={row.get("recent_citing_cases")};prior={row.get("prior_citing_cases")}',
			}
		)
	for row in payload.get("surprises", []):
		authority = row.get("authority") or {}
		source_case = row.get("source_case") or {}
		writer.writerow(
			{
				"section": "surprise",
				"case_id": authority.get("case_id"),
				"title": authority.get("title"),
				"citation": authority.get("citation"),
				"score": row.get("surprise_score"),
				"status": "",
				"meta": f'source={source_case.get("case_id")};occurrences={row.get("occurrence_count")}',
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": 'attachment; filename="shift-dashboard.csv"'},
	)


@router.get("/citation-map/issues/shifts.csv")
def export_citation_doctrine_shifts(
	category: str,
	value: str,
	limit: int = 10,
	candidate_limit: int = 12,
	start_year: int | None = None,
	end_year: int | None = None,
	db: Session = Depends(get_db),
) -> Response:
	rows = get_citation_doctrine_shifts(
		category=category,
		value=value,
		limit=limit,
		candidate_limit=candidate_limit,
		start_year=start_year,
		end_year=end_year,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = [
		"old_case_id",
		"old_title",
		"old_citation",
		"new_case_id",
		"new_title",
		"new_citation",
		"replacement_score",
		"status",
	]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		old_node = row.get("old_authority") or {}
		new_node = row.get("new_authority") or {}
		writer.writerow(
			{
				"old_case_id": old_node.get("case_id"),
				"old_title": old_node.get("title"),
				"old_citation": old_node.get("citation"),
				"new_case_id": new_node.get("case_id"),
				"new_title": new_node.get("title"),
				"new_citation": new_node.get("citation"),
				"replacement_score": row.get("replacement_score"),
				"status": row.get("status"),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": 'attachment; filename="doctrine-shifts.csv"'},
	)


@router.get("/citation-map/authorities/{case_id}/inheritance", response_model=list[CitationMapInheritanceChainResponse])
def get_citation_inheritance_chains(
	case_id: int,
	max_depth: int = 3,
	limit: int = 20,
	per_node_limit: int = 20,
	min_occurrences: int = 1,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return _citation_inheritance_chains(
		db,
		case_id,
		max_depth=max(1, min(6, max_depth)),
		limit=max(1, min(60, limit)),
		per_node_limit=max(1, min(100, per_node_limit)),
		min_occurrences=max(1, min(50, min_occurrences)),
	)


@router.get("/citation-map/authorities/{case_id}/inheritance.csv")
def export_citation_inheritance_chains(
	case_id: int,
	max_depth: int = 3,
	limit: int = 20,
	per_node_limit: int = 20,
	min_occurrences: int = 1,
	db: Session = Depends(get_db),
) -> Response:
	rows = get_citation_inheritance_chains(
		case_id=case_id,
		max_depth=max_depth,
		limit=limit,
		per_node_limit=per_node_limit,
		min_occurrences=min_occurrences,
		db=db,
	)
	buffer = io.StringIO(newline="")
	fieldnames = [
		"chain_case_ids",
		"depth",
		"total_occurrences",
		"edge_occurrences",
	]
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	for row in rows:
		writer.writerow(
			{
				"chain_case_ids": ",".join(str(case_id_value) for case_id_value in row.get("chain_case_ids") or []),
				"depth": row.get("depth"),
				"total_occurrences": row.get("total_occurrences"),
				"edge_occurrences": ",".join(str(value) for value in row.get("edge_occurrences") or []),
			}
		)
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": f'attachment; filename="inheritance-chains-{case_id}.csv"'},
	)


@router.get(
	"/citation-map/cases/{source_case_id}/citations/{target_case_id}/summary",
	response_model=CitationMapEdgeSummaryResponse,
)
def get_citation_edge_summary(
	source_case_id: int,
	target_case_id: int,
	context_limit: int = 3,
	variant_limit: int = 5,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	_get_case_or_404(source_case_id, db)
	_get_case_or_404(target_case_id, db)
	return _citation_edge_summary(
		db,
		source_case_id,
		target_case_id,
		context_limit=max(1, min(20, context_limit)),
		variant_limit=max(1, min(20, variant_limit)),
	)


@router.get(
	"/citation-map/cases/{source_case_id}/citations/{target_case_id}/contexts",
	response_model=list[CitationMapContextResponse],
)
def get_citation_contexts(
	source_case_id: int,
	target_case_id: int,
	limit: int = 50,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	_get_case_or_404(source_case_id, db)
	_get_case_or_404(target_case_id, db)
	return _citation_contexts(db, source_case_id, target_case_id, limit=max(1, min(200, limit)))


@router.get("/citation-map/cases/{source_case_id}/citations/{target_case_id}/contexts.csv")
def export_citation_contexts(
	source_case_id: int,
	target_case_id: int,
	db: Session = Depends(get_db),
) -> Response:
	_get_case_or_404(source_case_id, db)
	_get_case_or_404(target_case_id, db)
	rows = _citation_contexts(db, source_case_id, target_case_id, limit=200)
	buffer = io.StringIO(newline="")
	fieldnames = list(CitationMapContextResponse.model_fields)
	writer = csv.DictWriter(buffer, fieldnames=fieldnames)
	writer.writeheader()
	writer.writerows(rows)
	filename = f"citation-context-{source_case_id}-to-{target_case_id}.csv"
	return Response(
		content="\ufeff" + buffer.getvalue(),
		media_type="text/csv; charset=utf-8",
		headers={"Content-Disposition": f'attachment; filename="{filename}"'},
	)


@router.get("/citation-map/cases/{case_id}/neighborhood", response_model=CitationMapNeighborhoodResponse)
def get_citation_map_neighborhood(
	case_id: int,
	limit: int = 100,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	case = _get_case_or_404(case_id, db)
	return _citation_neighborhood(db, case, limit=max(1, min(500, limit)))


@router.get("/citation-map/cases/{case_id}/similar", response_model=list[CitationMapSimilarCaseResponse])
def get_citation_map_similar_cases(
	case_id: int,
	limit: int = 20,
	min_shared: int = 2,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return _similar_cases_by_authority(
		db,
		case_id,
		limit=max(1, min(100, limit)),
		min_shared=max(1, min(50, min_shared)),
	)


@router.get("/citation-map/authorities/{case_id}/co-cited", response_model=list[CitationMapCoCitationResponse])
def get_citation_map_co_cited_authorities(
	case_id: int,
	limit: int = 30,
	db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
	_get_case_or_404(case_id, db)
	return _co_cited_authorities(db, case_id, limit=max(1, min(100, limit)))


@router.get("/a2aj/cases/{a2aj_case_id}", response_model=A2AJCaseResponse)
def get_a2aj_case(a2aj_case_id: str, db: Session = Depends(get_db)) -> A2AJCase:
	a2aj_case = db.scalar(select(A2AJCase).where(A2AJCase.a2aj_case_id == a2aj_case_id))
	if a2aj_case is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="A2AJ case not found")
	return a2aj_case


@router.get("/a2aj/cases/{a2aj_case_id}/edges", response_model=list[A2AJCitationEdgeResponse])
def get_a2aj_case_edges(a2aj_case_id: str, db: Session = Depends(get_db)) -> list[A2AJCitationEdgeResponse]:
	rows = list(
		db.execute(
			select(A2AJCitationEdge).where(A2AJCitationEdge.source_a2aj_case_id == a2aj_case_id).order_by(A2AJCitationEdge.id)
		)
	)
	return [A2AJCitationEdgeResponse.model_validate(edge, from_attributes=True) for edge, in rows]


@router.get("/a2aj/cases/{a2aj_case_id}/map", response_model=A2AJCaseMapResponse)
def get_a2aj_case_map(a2aj_case_id: str, db: Session = Depends(get_db)) -> A2AJCaseMap:
	mapping = db.scalar(select(A2AJCaseMap).where(A2AJCaseMap.a2aj_case_id == a2aj_case_id))
	if mapping is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="A2AJ case map not found")
	return mapping


@router.post("/a2aj/citation-network/build-map", response_model=dict[str, int])
def build_a2aj_case_map_endpoint(db: Session = Depends(get_db)) -> dict[str, int]:
	updated = _build_a2aj_case_map(db)
	return {"a2aj_case_map_updated": updated}


@router.post("/a2aj/citation-network/convert", response_model=dict[str, int])
def convert_a2aj_edges_endpoint(db: Session = Depends(get_db)) -> dict[str, int]:
	inserted = _convert_a2aj_edges_to_local(db)
	return {"citations_inserted": inserted}


def _quick_search_page_html() -> str:
	return quick_search_page_html()


@router.get("/quick-search", response_class=HTMLResponse, include_in_schema=False)
def quick_search_interface() -> HTMLResponse:
	return HTMLResponse(content=quick_search_page_html(), status_code=status.HTTP_200_OK)


@router.get("/testing", response_class=HTMLResponse, include_in_schema=False)
def testing_interface() -> HTMLResponse:
	return HTMLResponse(content=testing_page_html(), status_code=status.HTTP_200_OK)


@router.get("/prototype", response_class=HTMLResponse, include_in_schema=False)
def prototype_interface() -> HTMLResponse:
	return HTMLResponse(content=prototype_page_html(), status_code=status.HTTP_200_OK)


@router.get("/prototype/summary", response_model=dict[str, Any])
def prototype_summary(db: Session = Depends(get_db)) -> dict[str, Any]:
	ids = _prototype_case_ids()
	if not ids:
		return {
			"prototype_set": PROTOTYPE_SET_NAME,
			"total_cases": 0,
			"embedded_cases": 0,
			"chunked_cases": 0,
			"citation_nodes": 0,
			"citation_edges": 0,
			"topic_distribution": {},
		}

	cases = list(db.scalars(select(Case).where(Case.id.in_(ids)).order_by(Case.id)))
	case_ids = [case.id for case in cases]
	embedded = sum(1 for case in cases if case.processing_status == "embedded" and case.embedding is not None)
	chunked = db.scalar(select(func.count(func.distinct(CaseChunk.case_id))).where(CaseChunk.case_id.in_(case_ids))) or 0

	citation_edges = _prototype_edges_count()

	topic_distribution: dict[str, int] = {}
	for case in cases:
		for topic in _case_topic_keywords(case):
			topic_distribution[topic] = topic_distribution.get(topic, 0) + 1

	return {
		"prototype_set": PROTOTYPE_SET_NAME,
		"total_cases": len(cases),
		"embedded_cases": embedded,
		"chunked_cases": int(chunked),
		"citation_nodes": len(cases),
		"citation_edges": int(citation_edges),
		"topic_distribution": dict(sorted(topic_distribution.items(), key=lambda item: item[0])),
	}


@router.get("/prototype/cases", response_model=dict[str, Any])
def prototype_cases(
	q: str | None = None,
	topic: str | None = None,
	page: int = 1,
	page_size: int = 20,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	if page < 1:
		page = 1
	page_size = max(5, min(100, page_size))

	ids = _prototype_case_ids()
	if not ids:
		return {"total": 0, "page": page, "page_size": page_size, "items": []}

	rows = list(db.scalars(select(Case).where(Case.id.in_(ids)).order_by(Case.date.desc(), Case.id.desc())))
	chunks = list(db.execute(
		select(CaseChunk.case_id, func.count(CaseChunk.id))
		.where(CaseChunk.case_id.in_(ids))
		.group_by(CaseChunk.case_id)
	))
	chunk_counts = {case_id: int(count) for case_id, count in chunks}

	query = (q or "").strip().lower()
	topic_filter = (topic or "").strip()

	filtered: list[Case] = []
	for case in rows:
		topics = _case_topic_keywords(case)
		if topic_filter and topic_filter not in topics:
			continue
		if query:
			document = " ".join(
				[
					(case.title or ""),
					(case.citation or ""),
					(case.summary or ""),
					(case.full_text or ""),
				]
			).lower()
			if query not in document:
				continue
		filtered.append(case)

	total = len(filtered)
	if total > 0 and (page - 1) * page_size >= total:
		page = 1
	start = (page - 1) * page_size
	end = start + page_size
	slice_rows = filtered[start:end]

	items = [
		{
			"case_id": case.id,
			"citation": case.citation,
			"title": case.title,
			"court": case.court,
			"date": case.date.isoformat() if case.date else None,
			"processing_status": case.processing_status,
			"topic_keywords": _case_topic_keywords(case),
			"chunk_count": chunk_counts.get(case.id, 0),
		}
		for case in slice_rows
	]

	return {
		"total": total,
		"page": page,
		"page_size": page_size,
		"items": items,
	}


@router.get("/prototype/graph", response_model=dict[str, Any])
def prototype_graph(
	max_nodes: int = 160,
	topic: str | None = None,
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	max_nodes = max(30, min(280, max_nodes))

	ids = _prototype_case_ids()
	if not ids:
		return {"nodes": [], "edges": [], "meta": {"total_nodes": 0, "total_edges": 0, "returned_nodes": 0, "returned_edges": 0}}

	case_rows = list(db.scalars(select(Case).where(Case.id.in_(ids)).order_by(Case.id)))
	if not case_rows:
		return {"nodes": [], "edges": [], "meta": {"total_nodes": 0, "total_edges": 0, "returned_nodes": 0, "returned_edges": 0}}

	case_by_id = {case.id: case for case in case_rows}
	case_id_set = set(case_by_id.keys())
	edges = [edge for edge in _prototype_edges() if edge[0] in case_id_set and edge[1] in case_id_set]

	in_degree: dict[int, int] = {}
	out_degree: dict[int, int] = {}
	neighbors: dict[int, set[int]] = {}
	for source_case_id, target_case_id, _ in edges:
		out_degree[source_case_id] = out_degree.get(source_case_id, 0) + 1
		in_degree[target_case_id] = in_degree.get(target_case_id, 0) + 1
		neighbors.setdefault(source_case_id, set()).add(target_case_id)
		neighbors.setdefault(target_case_id, set()).add(source_case_id)

	topic_filter = (topic or "").strip()
	base_ids = list(case_id_set)
	if topic_filter:
		base_ids = [
			case_id
			for case_id, case in case_by_id.items()
			if topic_filter in _case_topic_keywords(case)
		]

	if not base_ids:
		return {
			"nodes": [],
			"edges": [],
			"meta": {
				"total_nodes": len(case_rows),
				"total_edges": len(edges),
				"returned_nodes": 0,
				"returned_edges": 0,
			},
		}

	selected: set[int] = set()
	for case_id in sorted(base_ids, key=lambda cid: (-(in_degree.get(cid, 0) + out_degree.get(cid, 0)), cid)):
		if len(selected) >= max_nodes:
			break
		selected.add(case_id)

	if len(selected) < max_nodes:
		for case_id in sorted(base_ids, key=lambda cid: (-(in_degree.get(cid, 0) + out_degree.get(cid, 0)), cid)):
			if len(selected) >= max_nodes:
				break
			for neighbor in neighbors.get(case_id, set()):
				if len(selected) >= max_nodes:
					break
				selected.add(neighbor)

	if len(selected) < max_nodes:
		for case_id in sorted(case_id_set, key=lambda cid: (-(in_degree.get(cid, 0) + out_degree.get(cid, 0)), cid)):
			if len(selected) >= max_nodes:
				break
			selected.add(case_id)

	nodes_payload = []
	for case_id in sorted(selected):
		case = case_by_id.get(case_id)
		if case is None:
			continue
		topics = _case_topic_keywords(case)
		nodes_payload.append(
			{
				"id": case.id,
				"citation": case.citation,
				"title": case.title,
				"court": case.court,
				"date": case.date.isoformat() if case.date else None,
				"topics": topics,
				"in_degree": in_degree.get(case.id, 0),
				"out_degree": out_degree.get(case.id, 0),
				"degree": in_degree.get(case.id, 0) + out_degree.get(case.id, 0),
			}
		)

	selected_edges = [
		{
			"source": source_case_id,
			"target": target_case_id,
			"citation": normalized_citation,
		}
		for source_case_id, target_case_id, normalized_citation in edges
		if source_case_id in selected and target_case_id in selected
	]

	return {
		"nodes": nodes_payload,
		"edges": selected_edges,
		"meta": {
			"prototype_set": PROTOTYPE_SET_NAME,
			"topic": topic_filter or None,
			"max_nodes": max_nodes,
			"total_nodes": len(case_rows),
			"total_edges": len(edges),
			"returned_nodes": len(nodes_payload),
			"returned_edges": len(selected_edges),
		},
	}


@router.post("/search", response_model=list[CaseSearchResponse])
def search_cases(
	search: CaseSearchRequest, db: Session = Depends(get_db)
) -> list[CaseSearchResponse]:
	effective_mode = _effective_search_mode(search.search_mode, rollout=AI_ROLLOUT)
	reason = _ai_disabled_reason(search.search_mode, effective_mode)
	results = execute_search_cases(search, db, embed_fn=_embed, rollout=AI_ROLLOUT)
	return [
		result.model_copy(update={"search_mode_effective": effective_mode, "ai_disabled_reason": reason})
		for result in results
	]


def _ai_disabled_reason(requested_mode: str, effective_mode: str) -> str | None:
	return search_downgrade_reason(requested_mode, effective_mode)


@router.get("/api/ai-mode", response_model=dict[str, str])
def get_ai_mode() -> dict[str, str]:
	return mode_status()


@router.get("/search/export.docx")
def export_search_docx(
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
	limit: int = Query(default=50, ge=1, le=100),
	db: Session = Depends(get_db),
) -> Response:
	"""Export up to 200 cases using the Data Explorer search filters."""
	filters = {
		"cites": cites,
		"government_outcome": government_outcome,
		"decision_outcome": decision_outcome,
		"minister": minister,
		"judge": judge,
		"court": court,
		"year": year,
		"year_from": year_from,
		"year_to": year_to,
		"law": law,
		"country": country,
		"cites_case_id": cites_case_id or "",
		"tags": tags,
		"case_type": case_type,
		"search_full_text": search_full_text,
		"sort_by": sort_by,
		"limit": limit,
	}
	cases: list[dict[str, Any]] = []
	for offset in (0, 100):
		page = fetch_analytics_search_cases(
			db,
			query=query,
			cites=cites,
			government_outcome=government_outcome,
			decision_outcome=decision_outcome,
			minister=minister,
			judge=judge,
			court=court,
			year=year,
			year_from=year_from,
			year_to=year_to,
			law=law,
			country=country,
			cites_case_id=cites_case_id,
			tags=tags,
			case_type=case_type,
			search_full_text=search_full_text,
			sort_by=sort_by,
			limit=100,
			offset=offset,
		)
		page_results = page.get("results", [])
		cases.extend(page_results[: 200 - len(cases)])
		if len(page_results) < 100 or len(cases) == 200:
			break

	filter_summary = ", ".join(
		f"{name}={value}" for name, value in filters.items() if value not in ("", False)
	) or "none"
	header = (
		f"Query: {query} | Filters: {filter_summary} | "
		f"Generated: {datetime.now(timezone.utc).date().isoformat()} | Count: {len(cases)}"
	)
	document = Document(io.BytesIO(text_to_docx(header)))
	table = document.add_table(rows=1, cols=5)
	table.style = "Table Grid"
	for cell, heading in zip(table.rows[0].cells, ("Citation", "Title", "Court", "Date", "Outcome")):
		cell.text = heading
	for case in cases:
		row = table.add_row().cells
		case_date = case.get("date")
		for cell, value in zip(
			row,
			(
				case.get("citation") or "",
				case.get("title") or "",
				case.get("court") or "",
				case_date.isoformat() if hasattr(case_date, "isoformat") else case_date or "",
				case.get("decision_outcome") or case.get("government_outcome") or "",
			),
		):
			cell.text = str(value)
	buffer = io.BytesIO()
	document.save(buffer)

	slug = re.sub(r"[^A-Za-z0-9]+", "-", query).strip("-")[:60] or "results"
	return Response(
		content=buffer.getvalue(),
		media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
		headers={
			**_NO_STORE,
			"Content-Disposition": f'attachment; filename="search-{slug}.docx"',
		},
	)


@router.post("/search/chunks", response_model=list[ChunkSearchResponse])
def search_chunks(
	search: CaseSearchRequest, db: Session = Depends(get_db)
) -> list[ChunkSearchResponse]:
	effective_mode = _effective_search_mode(search.search_mode, rollout=AI_ROLLOUT)
	reason = _ai_disabled_reason(search.search_mode, effective_mode)
	results = execute_search_chunks(search, db, embed_fn=_embed, rollout=AI_ROLLOUT)
	return [
		result.model_copy(update={"search_mode_effective": effective_mode, "ai_disabled_reason": reason})
		for result in results
	]


@router.post("/search/chunks/paragraphs", response_model=list[ChunkSearchResponse])
def search_paragraphs(
	search: CaseSearchRequest, db: Session = Depends(get_db)
) -> list[ChunkSearchResponse]:
	effective_mode = _effective_search_mode("semantic", rollout=AI_ROLLOUT)
	reason = _ai_disabled_reason("semantic", effective_mode)
	results = execute_search_paragraphs(search, db, embed_fn=_embed, rollout=AI_ROLLOUT)
	return [
		result.model_copy(update={"search_mode_effective": effective_mode, "ai_disabled_reason": reason})
		for result in results
	]


@router.post("/search/chunks/local", response_model=list[ChunkSearchResponse])
def search_chunks_local(
	search: LocalChunkSearchRequest,
	db: Session = Depends(get_db),
) -> list[ChunkSearchResponse]:
	return execute_search_chunks_local(search, db, rollout=AI_ROLLOUT)


def _grouped_chunk_search(
	search: ChunkGroupSearchRequest, db: Session
) -> GroupedChunkSearchResponse:
	"""Inner retrieval shared by /search/chunks/grouped and /research."""
	return execute_grouped_chunk_search(search, db, embed_fn=_embed, rollout=AI_ROLLOUT)


@router.post("/search/chunks/grouped", response_model=GroupedChunkSearchResponse)
def search_chunks_grouped(
	search: ChunkGroupSearchRequest, db: Session = Depends(get_db)
) -> GroupedChunkSearchResponse:
	return _grouped_chunk_search(search, db)


_CONTEXT_CHAR_LIMIT = 12_000
_LOCAL_CONTEXT_CHAR_LIMIT = 4_000
_LOCAL_RAG_MAX_TOKENS = 256


def _research_page_html() -> str:
	return research_page_html()


def _research_disabled_page_html() -> str:
	return (
		'<!doctype html><html lang="en"><head><meta charset="utf-8">'
		'<meta name="viewport" content="width=device-width,initial-scale=1"><title>Research answers are off | iLit</title></head>'
		'<body style="font-family:system-ui,sans-serif;max-width:640px;margin:48px auto;padding:0 16px;line-height:1.5">'
		"<h1>Research answers are off</h1>"
		f"<p>{AI_DISABLED_MESSAGE}. Questions you type are not sent to any model.</p>"
		'<p><a href="/data-explorer">Back to Case Search</a></p></body></html>'
	)


@router.get("/research", response_class=HTMLResponse, include_in_schema=False)
def research_interface() -> HTMLResponse:
	if enhanced_mode() == "off":
		return HTMLResponse(content=_research_disabled_page_html(), status_code=status.HTTP_200_OK)
	return HTMLResponse(content=research_page_html(), status_code=status.HTTP_200_OK)


def _saved_search_alert_response(db: Session, alert: SearchAlert) -> SearchAlertResponse:
	case = db.query(Case).filter(Case.id == alert.case_id).first()
	chunk = (
		db.query(CaseChunk).filter(CaseChunk.id == alert.chunk_id).first()
		if alert.chunk_id is not None
		else None
	)
	return SearchAlertResponse(
		id=alert.id,
		search_id=alert.search_id,
		case_id=alert.case_id,
		chunk_id=alert.chunk_id,
		match_type=alert.match_type,
		relevance_score=alert.relevance_score,
		discovered_at=alert.discovered_at,
		case_title=case.title if case else None,
		case_citation=case.citation if case else None,
		case_date=case.date if case else None,
		chunk_text=chunk.text[:200] if chunk else None,
	)


@router.post(
	"/saved-searches",
	response_model=SavedSearchResponse,
	status_code=status.HTTP_201_CREATED,
)
def create_saved_search(
	req: SavedSearchCreateRequest,
	db: Session = Depends(get_db),
) -> SavedSearchResponse:
	search = SavedSearch(
		name=req.name,
		description=req.description,
		query=req.query,
		search_mode=req.search_mode,
		filters=req.filters,
	)
	db.add(search)
	db.commit()
	db.refresh(search)
	return SavedSearchResponse(
		id=search.id,
		name=search.name,
		description=search.description,
		query=search.query,
		search_mode=search.search_mode,
		filters=search.filters,
		created_at=search.created_at,
		updated_at=search.updated_at,
		last_alert_check=search.last_alert_check,
		alert_count=0,
	)


@router.get("/saved-searches", response_model=list[SavedSearchResponse])
def list_saved_searches(db: Session = Depends(get_db)) -> list[SavedSearchResponse]:
	searches = db.query(SavedSearch).order_by(SavedSearch.created_at.desc()).all()
	return [
		SavedSearchResponse(
			id=search.id,
			name=search.name,
			description=search.description,
			query=search.query,
			search_mode=search.search_mode,
			filters=search.filters,
			created_at=search.created_at,
			updated_at=search.updated_at,
			last_alert_check=search.last_alert_check,
			alert_count=db.query(SearchAlert)
			.filter(SearchAlert.search_id == search.id)
			.count(),
		)
		for search in searches
	]


def _saved_search_digest(db: Session, since: datetime | None) -> dict[str, Any]:
	"""Read recorded alerts only; never discover matches or advance checkpoints."""
	searches = db.query(SavedSearch).order_by(SavedSearch.id.asc()).all()
	search_records = [
		{"id": search.id, "name": search.name, "last_alert_check": search.last_alert_check}
		for search in searches
	]
	if not searches:
		return build_alert_digest([], [], [])
	alerts = (
		db.query(SearchAlert)
		.filter(SearchAlert.search_id.in_([search.id for search in searches]))
		.order_by(SearchAlert.discovered_at.asc(), SearchAlert.id.asc())
		.all()
	)
	case_ids = sorted({alert.case_id for alert in alerts})
	# Select metadata columns only, not judgment text, chunks or embeddings.
	cases = {
		case.id: case for case in db.query(
			Case.id, Case.title, Case.citation, Case.court, Case.date, Case.metadata_json,
		).filter(Case.id.in_(case_ids)).all()
	} if case_ids else {}
	matches = []
	for alert in alerts:
		case = cases.get(alert.case_id)
		if case is None:
			continue
		metadata = case.metadata_json if isinstance(case.metadata_json, dict) else {}
		reader = metadata.get("reader_extracted")
		reader = reader if isinstance(reader, dict) else {}
		# Use the same Canada (Minister) title convention as saved-search analytics.
		minister = re.search(r"Canada \(([^)]+)\)", case.title or "")
		matches.append({
			"search_id": alert.search_id, "case_id": alert.case_id,
			"title": case.title, "citation": case.citation, "court": case.court,
			"date": case.date, "discovered_at": alert.discovered_at,
			"minister": minister.group(1) if minister else None,
			"decision_outcome": reader.get("decision outcome"),
			"government_outcome": reader.get("government outcome"),
		})
	new, earlier = partition_matches(search_records, matches, since=since)
	return build_alert_digest(search_records, new, earlier)


@router.get("/saved-searches/digest", response_model=dict[str, Any])
def saved_search_digest(
	since: datetime | None = Query(default=None, description="Override last checks with an ISO timestamp"),
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	"""Build a read-only digest of recorded case alerts, not live search results."""
	return _saved_search_digest(db, since)


@router.get("/saved-searches/digest.html", response_class=HTMLResponse)
def saved_search_digest_html(
	since: datetime | None = Query(default=None, description="Override last checks with an ISO timestamp"),
	db: Session = Depends(get_db),
) -> HTMLResponse:
	"""Render the same read-only digest as self-contained inline-CSS HTML."""
	return HTMLResponse(render_digest_html(_saved_search_digest(db, since)))


@router.get("/saved-searches/{search_id}", response_model=SavedSearchDetailResponse)
def get_saved_search(
	search_id: int,
	db: Session = Depends(get_db),
) -> SavedSearchDetailResponse:
	search = db.query(SavedSearch).filter(SavedSearch.id == search_id).first()
	if search is None:
		raise HTTPException(status_code=404, detail="Saved search not found")
	alerts = (
		db.query(SearchAlert)
		.filter(SearchAlert.search_id == search_id)
		.order_by(SearchAlert.discovered_at.desc())
		.all()
	)
	return SavedSearchDetailResponse(
		id=search.id,
		name=search.name,
		description=search.description,
		query=search.query,
		search_mode=search.search_mode,
		filters=search.filters,
		created_at=search.created_at,
		updated_at=search.updated_at,
		last_alert_check=search.last_alert_check,
		alert_count=len(alerts),
		alerts=[_saved_search_alert_response(db, alert) for alert in alerts],
	)


@router.put("/saved-searches/{search_id}", response_model=SavedSearchResponse)
def update_saved_search(
	search_id: int,
	req: SavedSearchUpdateRequest,
	db: Session = Depends(get_db),
) -> SavedSearchResponse:
	search = db.query(SavedSearch).filter(SavedSearch.id == search_id).first()
	if search is None:
		raise HTTPException(status_code=404, detail="Saved search not found")
	for field in ("name", "description", "query", "search_mode", "filters"):
		value = getattr(req, field)
		if value is not None:
			setattr(search, field, value)
	search.updated_at = datetime.now().astimezone()
	db.commit()
	db.refresh(search)
	alert_count = (
		db.query(SearchAlert).filter(SearchAlert.search_id == search_id).count()
	)
	return SavedSearchResponse(
		id=search.id,
		name=search.name,
		description=search.description,
		query=search.query,
		search_mode=search.search_mode,
		filters=search.filters,
		created_at=search.created_at,
		updated_at=search.updated_at,
		last_alert_check=search.last_alert_check,
		alert_count=alert_count,
	)


@router.delete("/saved-searches/{search_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_search(search_id: int, db: Session = Depends(get_db)) -> None:
	search = db.query(SavedSearch).filter(SavedSearch.id == search_id).first()
	if search is None:
		raise HTTPException(status_code=404, detail="Saved search not found")
	db.delete(search)
	db.commit()


@router.post("/saved-searches/{search_id}/check", response_model=SearchDigestResponse)
def check_saved_search(
	search_id: int,
	db: Session = Depends(get_db),
) -> SearchDigestResponse:
	search = db.query(SavedSearch).filter(SavedSearch.id == search_id).first()
	if search is None:
		raise HTTPException(status_code=404, detail="Saved search not found")
	alerts = (
		db.query(SearchAlert)
		.filter(SearchAlert.search_id == search_id)
		.order_by(SearchAlert.discovered_at.desc())
		.limit(100)
		.all()
	)
	search.last_alert_check = datetime.now().astimezone()
	db.commit()
	db.refresh(search)
	alert_responses = [
		_saved_search_alert_response(db, alert) for alert in alerts
	]
	return SearchDigestResponse(
		search_id=search_id,
		search_name=search.name,
		generated_at=datetime.now().astimezone(),
		new_case_matches=alert_responses,
		total_new_results=len(alert_responses),
	)


@router.get("/tag-finder", response_class=HTMLResponse, include_in_schema=False)
def tag_finder_interface() -> HTMLResponse:
	return HTMLResponse(content=tag_finder_page_html(), status_code=status.HTTP_200_OK)


@router.get("/themes/discovery", response_model=ThemeDiscoveryResponse)
def get_theme_discovery(db: Session = Depends(get_db)) -> ThemeDiscoveryResponse:
	"""Discover recurring legal themes across Core-300 by grouping subthemes with shared key terms."""
	from .theme_discovery import discover_themes, get_core_300_themes
	from .reader_service import build_case_reader_data

	# Load reader data for Core-300 cases to get evidence summaries
	core_300_ids = range(1, 301)  # Core-300 case IDs
	case_evidence_summaries = {}

	for case_id in core_300_ids:
		try:
			reader_data = build_case_reader_data(case_id, db)
			if reader_data.evidence_summary:
				case_evidence_summaries[case_id] = reader_data.evidence_summary
		except Exception:
			continue

	# Discover themes
	discovered_themes = discover_themes(case_evidence_summaries)

	# Convert to response objects
	theme_responses = []
	for theme in discovered_themes:
		occurrence_responses = [
			ThemeOccurrenceResponse(
				case_id=occ.case_id,
				unit_index=occ.unit_index,
				subtheme_id=occ.subtheme_id,
			)
			for occ in theme.occurrences
		]
		theme_responses.append(
			DiscoveredThemeResponse(
				theme_id=theme.theme_id,
				theme_name=theme.theme_name,
				top_key_terms=theme.top_key_terms,
				top_argument_roles=theme.top_argument_roles,
				occurrence_count=theme.occurrence_count,
				occurrences=occurrence_responses,
			)
		)

	return ThemeDiscoveryResponse(
		total_themes=len(theme_responses),
		themes=theme_responses,
	)


@router.get("/themes", response_class=HTMLResponse, include_in_schema=False)
def theme_explorer_page() -> HTMLResponse:
	return HTMLResponse(content=theme_explorer_page_html(), status_code=status.HTTP_200_OK)


@router.post("/research", response_model=ResearchResponse)
def research(search: ResearchRequest, db: Session = Depends(get_db)) -> ResearchResponse:
	if enhanced_mode() == "off":
		raise HTTPException(
			status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
			detail=AI_DISABLED_MESSAGE,
		)
	result = _grouped_chunk_search(search, db)

	top_cases = result.cases[: search.max_cases]
	if not top_cases:
		raise HTTPException(
			status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
			detail="No embedded cases matched the query",
		)

	context_parts: list[str] = []
	for case_number, group in enumerate(top_cases, start=1):
		header = f"[S{case_number}] Case: {group.title} [{group.citation or 'No citation'}] ({group.date or 'Unknown date'})"
		passages = [f"[S{case_number}P{passage_number}] {chunk.chunk_text}" for passage_number, chunk in enumerate(group.chunks, start=1)]
		context_parts.append(f"{header}\n" + "\n".join(passages))

	context = "\n\n---\n\n".join(context_parts)

	try:
		provider = get_text_generation_provider()
	except TextGenerationConfigurationError as exc:
		raise HTTPException(
			status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
			detail=str(exc),
		) from exc

	if len(context) > provider.max_context_chars:
		context = context[:provider.max_context_chars] + "\n[Context truncated at a passage boundary where possible]"

	system_prompt, prompt_version = get_prompt("research_system")

	try:
		completion = provider.create_chat_completion(
			model=provider.model_name,
			temperature=search.temperature,
			max_tokens=provider.default_max_tokens,
			messages=[
				{"role": "system", "content": system_prompt},
				{"role": "user", "content": f"Question: {search.query}\n\nCase excerpts:\n{context}"},
			],
		)
	except (OpenAIError, httpx.HTTPError) as exc:
		raise HTTPException(
			status_code=status.HTTP_502_BAD_GATEWAY,
			detail="The generation service is unavailable",
		) from exc

	answer = completion.choices[0].message.content or ""
	usage = completion.usage

	sources = [
		ResearchSource(
			case_id=group.id,
			title=group.title,
			citation=group.citation,
			court=group.court,
			date=group.date,
			source_url=group.source_url,
			excerpts=[chunk.chunk_text for chunk in group.chunks],
		)
		for group in top_cases
	]

	return ResearchResponse(
		question=search.query,
		answer=answer,
		sources=sources,
		model_used=provider.model_name,
		prompt_version=prompt_version,
		prompt_tokens=usage.prompt_tokens if usage else 0,
		completion_tokens=usage.completion_tokens if usage else 0,
	)


@router.get("/search/tags/similar")
def find_similar_cases_by_tags(
	case_id: int = Query(...),
	limit: int = Query(10, ge=1, le=50),
	db: Session = Depends(get_db),
) -> dict[str, Any]:
	"""Find cases with overlapping tags. Score by Jaccard similarity of tag (category, value) pairs."""
	source_case = db.query(Case).filter(Case.id == case_id).first()
	if not source_case:
		raise HTTPException(status_code=404, detail="Case not found")

	source_tags = db.query(CaseTag).filter(
		CaseTag.case_id == case_id,
		CaseTag.taxonomy_version == "ca_legal_v3_core",
	).all()

	if not source_tags:
		return {
			"source_case": {"id": case_id, "title": source_case.title, "tag_count": 0},
			"similar_cases": [],
			"note": "Source case has no V3 core tags to match against."
		}

	source_tag_set = frozenset((t.category, t.value) for t in source_tags)

	all_tags = db.query(CaseTag, Case).join(Case).filter(
		CaseTag.case_id != case_id,
		CaseTag.taxonomy_version == "ca_legal_v3_core",
	).all()

	case_tag_map = {}
	case_metadata = {}
	for tag, case in all_tags:
		if case.id not in case_tag_map:
			case_tag_map[case.id] = []
			case_metadata[case.id] = case
		case_tag_map[case.id].append((tag.category, tag.value))

	scored_cases = []
	for case_id_other, tags_list in case_tag_map.items():
		case_tag_set = frozenset(tags_list)
		intersection = len(source_tag_set & case_tag_set)
		union = len(source_tag_set | case_tag_set)
		jaccard = intersection / union if union > 0 else 0.0

		if jaccard > 0:
			shared_tags = sorted(list(source_tag_set & case_tag_set))
			scored_cases.append({
				"case_id": case_id_other,
				"case": case_metadata[case_id_other],
				"jaccard_similarity": jaccard,
				"shared_tag_count": intersection,
				"shared_tags": shared_tags,
				"total_tags": len(tags_list),
			})

	scored_cases.sort(key=lambda x: (-x["jaccard_similarity"], -x["shared_tag_count"]))
	top_cases = scored_cases[:limit]

	return {
		"source_case": {
			"id": source_case.id,
			"title": source_case.title,
			"citation": source_case.citation,
			"date": source_case.date,
			"tag_count": len(source_tags),
			"tags": sorted(list(source_tag_set)),
		},
		"similar_cases": [
			{
				"case_id": item["case_id"],
				"title": item["case"].title,
				"citation": item["case"].citation,
				"court": item["case"].court,
				"date": item["case"].date,
				"similarity": round(item["jaccard_similarity"], 4),
				"shared_tag_count": item["shared_tag_count"],
				"shared_tags": item["shared_tags"],
				"total_tags": item["total_tags"],
			}
			for item in top_cases
		],
		"total_similar": len(scored_cases),
	}
