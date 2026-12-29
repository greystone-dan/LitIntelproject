from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from .memo_suggestion_models import MemoAuthoritySuggestions


class SimilarParagraphResponse(BaseModel):
	case_id: int
	title: str
	citation: str | None = None
	paragraph_number: int
	excerpt: str
	score: int
	shared_tags: list[str]
	shared_authorities: list[str]
	why_matched: str


class ParagraphSimilarityCoverage(BaseModel):
	partial: bool
	candidate_cases_checked: int
	source_row_budget: int
	signal_budget: int
	postings_per_signal: int
	candidate_case_budget: int
	paragraph_row_budget: int
	note: str


class ParagraphSimilarityResponse(BaseModel):
	results: list[SimilarParagraphResponse]
	coverage: ParagraphSimilarityCoverage


class CaseIngestRequest(BaseModel):
	title: str = Field(min_length=1, max_length=255)
	court: str = Field(min_length=1, max_length=255)
	jurisdiction: str | None = Field(default=None, max_length=100)
	date: date
	citation: str | None = Field(default=None, max_length=255)
	docket_number: str | None = Field(default=None, max_length=255)
	summary: str | None = Field(default=None, min_length=1)
	full_text: str | None = None
	source_html: str | None = None
	issues: list[str] | None = None
	metadata_json: dict[str, Any] | None = None
	source_url: str | None = Field(default=None, max_length=2048)
	source_name: str | None = Field(default=None, max_length=255)
	secondary_citation: str | None = Field(default=None, max_length=255)
	source_id: str | None = Field(default=None, max_length=255)
	source_type: str | None = Field(default=None, max_length=100)
	dataset_version: str | None = Field(default=None, max_length=100)
	upstream_license: str | None = None
	scraped_at: datetime | None = None
	language: str | None = Field(default=None, max_length=10)
	full_text_hash: str | None = Field(default=None, min_length=64, max_length=64)
	processing_status: Literal["raw", "embedded"] = "raw"
	cases_cited: list[str] | None = None
	cases_citing: list[str] | None = None
	citing_cases_count: int | None = Field(default=None, ge=0)

	@model_validator(mode="after")
	def require_text(self) -> "CaseIngestRequest":
		if not self.summary and not self.full_text:
			raise ValueError("summary or full_text is required")
		return self


class LiveAnalysisReferenceResponse(BaseModel):
	kind: str
	reference_text: str
	normalized_reference: str
	offset_start: int
	offset_end: int
	paragraph_index: int | None = None
	paragraph_text: str | None = None
	page_number: int | None = None
	context: str
	resolved_case_id: int | None = None
	resolved_case_title: str | None = None
	resolved_case_citation: str | None = None
	instrument_key: str | None = None
	pinpoint: str | None = None
	legislation_url: str | None = None
	authority_document_title: str | None = None
	authority_document_url: str | None = None
	authority_section_number: str | None = None
	authority_section_text: str | None = None
	source_title: str | None = None
	source_text: str | None = None
	# Which part of this decision the citation sits in (Background, Issues, Analysis, Disposition) and the sub-point
	# under it; set only with ILIT_OUTLINE_V2=1.
	section: str | None = None
	section_title: str | None = None
	section_point: str | None = None
	source_url: str | None = None
	resolution_status: str | None = None
	section_number: str | None = None
	provision_text: str | None = None


class LiveAnalysisSummaryResponse(BaseModel):
	case_citations: int
	resolved_case_citations: int
	unresolved_case_citations: int
	statute_references: int


class LiveAnalysisResponse(BaseModel):
	filename: str = Field(min_length=1)
	text: str
	text_length: int
	paragraph_count: int
	case_citations: list[LiveAnalysisReferenceResponse]
	statute_references: list[LiveAnalysisReferenceResponse]
	summary: LiveAnalysisSummaryResponse


class CaseSearchRequest(BaseModel):
	query: str = Field(min_length=1)
	search_mode: Literal["semantic", "lexical", "hybrid", "metadata"] = "lexical"
	semantic_weight: float = Field(default=0.7, ge=0.0, le=1.0)
	lexical_weight: float = Field(default=0.3, ge=0.0, le=1.0)
	candidate_pool: int = Field(default=100, ge=10, le=500)
	title_contains: str | None = Field(default=None, max_length=255)
	court: str | None = Field(default=None, max_length=255)
	jurisdiction: str | None = Field(default=None, max_length=100)
	source_name_contains: str | None = Field(default=None, max_length=255)
	source_url_contains: str | None = Field(default=None, max_length=2048)
	source_id_contains: str | None = Field(default=None, max_length=255)
	dataset_version_contains: str | None = Field(default=None, max_length=100)
	upstream_license_contains: str | None = None
	secondary_citation_contains: str | None = Field(default=None, max_length=255)
	party_filters: list[str] | None = None
	cited_case: str | None = Field(default=None, max_length=255)
	citation_contains: str | None = Field(default=None, max_length=255)
	cases_cited_contains: str | None = Field(default=None, max_length=255)
	cases_citing_contains: str | None = Field(default=None, max_length=255)
	date_from: date | None = None
	date_to: date | None = None
	scraped_from: date | None = None
	scraped_to: date | None = None
	source_type: str | None = Field(default=None, max_length=100)
	case_cohort: Literal["recent_5000"] | None = None
	chunk_set: str | None = Field(default=None, max_length=50)
	embedding_model: str | None = Field(default=None, max_length=100)
	language: str | None = Field(default=None, max_length=10)
	processing_status: str | None = Field(default=None, max_length=30)
	tag_filters: list[str] | None = Field(default=None, max_length=20)
	citing_cases_min: int | None = Field(default=None, ge=0)
	citing_cases_max: int | None = Field(default=None, ge=0)
	page: int = Field(default=1, ge=1)
	page_size: int = Field(default=15, ge=1, le=50)

	@model_validator(mode="after")
	def validate_hybrid_weights(self) -> "CaseSearchRequest":
		if self.search_mode == "hybrid" and (self.semantic_weight + self.lexical_weight) <= 0:
			raise ValueError("hybrid search requires semantic_weight + lexical_weight > 0")
		for tag_filter in self.tag_filters or []:
			category, separator, value = tag_filter.partition(":")
			if not separator or not category.strip() or not value.strip():
				raise ValueError("tag_filters must use category:value")
		return self


class CaseResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	id: int
	title: str
	court: str
	jurisdiction: str | None = None
	date: date
	citation: str | None = None
	docket_number: str | None = None
	summary: str | None = None
	full_text: str | None = None
	issues: list[str] | None = None
	metadata_json: dict[str, Any] | None = None
	source_url: str | None = None
	source_name: str | None = None
	secondary_citation: str | None = None
	source_id: str | None = None
	source_type: str | None = None
	dataset_version: str | None = None
	upstream_license: str | None = None
	scraped_at: Any = None
	language: str | None = None
	full_text_hash: str | None = None
	processing_status: str = "raw"
	cases_cited: list[str] | None = None
	cases_citing: list[str] | None = None
	citing_cases_count: int | None = None


class CaseMergeResponse(BaseModel):
	action: Literal["created", "merged"]
	changed_fields: list[str]
	case: CaseResponse


class CaseSourceResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	id: int
	source_type: str
	source_name: str | None = None
	source_id: str | None = None
	source_url: str | None = None
	dataset_version: str | None = None
	upstream_license: str | None = None
	scraped_at: datetime | None = None
	is_primary: bool
	metadata_json: dict[str, Any] | None = None
	created_at: datetime


class CaseReaderChunkResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	id: int
	chunk_set: str = "legacy"
	chunk_index: int
	chunk_label: str | None = None
	paragraph_start: int | None = None
	paragraph_end: int | None = None
	text: str
	text_length: int
	token_estimate: int
	created_at: datetime


class CaseReaderCitationResponse(BaseModel):
	id: int
	citation_kind: str = "unknown"
	chunk_id: int | None = None
	offset_start: int | None = None
	offset_end: int | None = None
	citation_text: str | None = None
	normalized_citation: str | None = None
	instrument_key: str | None = None
	pinpoint: str | None = None
	target_case_id: int | None = None
	target_title: str | None = None
	target_citation: str | None = None
	target_paragraph: int | None = None
	target_chunk_text: str | None = None
	# All paragraphs the pinpoint names ("paras 45-48 and 52"); target_paragraph is the first.
	target_paragraphs: list[int] | None = None
	target_pinpoint_label: str | None = None
	# "para 45 ff": the extent after the stated paragraph is unknown, so only stated paragraphs are listed.
	target_pinpoint_open_ended: bool = False
	# A long range was cut to its leading paragraphs (heuristic limit).
	target_pinpoint_capped: bool = False
	# Stored text for the leading paragraphs, keyed by paragraph number as a string.
	target_chunk_texts: dict[str, str] | None = None
	# The cited case was set aside on appeal (checked list): "Overturned on appeal: 2007 FCA 198".
	appeal_note: str | None = None
	legislation_url: str | None = None
	authority_document_title: str | None = None
	authority_document_url: str | None = None
	authority_section_number: str | None = None
	authority_section_text: str | None = None
	source_title: str | None = None
	source_text: str | None = None
	source_url: str | None = None
	resolution_status: str | None = None
	section_number: str | None = None
	provision_text: str | None = None
	provision_section: str | None = None
	provision_subsection: str | None = None
	provision_paragraph: str | None = None
	provision_nested_depth: int | None = None
	provision_is_range_or_list: bool | None = None
	# An often-cited case the library does not hold has a page of its own (/cited-case/<slug>).
	landmark_slug: str | None = None
	# Which case of this decision the row means: rows with one number are mentions of the same case.
	case_group: int | None = None
	landmark_title: str | None = None
	# v3 law references: the stored row this reference lands on, and the key of the whole section around it in the
	# reader data's law_sections (the reader shows the section with the cited words marked).
	provision_index: int | None = None
	section_key: str | None = None
	# One sentence for a law reference with no stored text (which law it is and why its text is not here), or a caution about a linked one.
	link_note: str | None = None
	provenance: str = "local"
	unresolved: bool = False
	layer_spans: dict[str, dict[str, int | None]] | None = None
	statute_version_label: str | None = None
	# Stored paragraph cited-by summary for the cited paragraph (batch job; None until it has run).
	target_cited_by: dict | None = None
	# Outline section the citation sits in (background/issues/analysis/disposition), when ILIT_OUTLINE_V2 is on.
	section: str | None = None
	section_title: str | None = None
	section_point: str | None = None


class LegislationCaseOccurrenceResponse(BaseModel):
	case_id: int
	title: str | None = None
	citation: str | None = None
	reference_id: int
	reference_text: str | None = None
	instrument_key: str
	pinpoint: str
	legislation_url: str | None = None
	chunk_id: int | None = None
	offset_start: int | None = None
	offset_end: int | None = None


class LegislationSectionResponse(BaseModel):
	instrument_key: str
	title: str
	citation: str | None = None
	section_number: str
	label: str | None = None
	text: str
	source_url: str | None = None


class LegislationSectionCaseResponse(BaseModel):
	case_id: int
	title: str | None = None
	citation: str | None = None
	pinpoint: str


class LegislationSectionLookupResponse(BaseModel):
	section: LegislationSectionResponse
	cases: list[LegislationSectionCaseResponse]


class CaseReaderTagResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	id: int | None = None
	chunk_id: int | None = None
	category: str
	value: str
	score: float
	evidence: str
	offset_start: int | None = None
	offset_end: int | None = None
	source: str
	taxonomy_version: str
	created_at: datetime | None = None
	topic_key: str | None = None
	path: str | None = None  # "Criminal conduct at issue > Tax and customs offences > Strict liability offence"
	sibling_count: int | None = None  # other tags directly under the same parent
	minor: bool = False  # a place or a court: listed after the other topics


class CaseReaderMetadataFieldResponse(BaseModel):
	key: str
	value: str
	source: str = "reader_extracted"
	evidence: str | None = None


class CaseReaderExtractedSummaryItemResponse(BaseModel):
	"""Verified full_text excerpt with an exact formatter anchor (code-point offsets).

	block_start disambiguates repeated paragraph numbers and anchors unnumbered
	header blocks. start/end are the evidence range, not chunk-local offsets.
	"""
	key: str
	label: str
	value: str
	source: str
	evidence: str
	start: int
	end: int
	block_start: int
	block_type: str
	paragraph_number: int | None = None


class CaseEvidenceSpanResponse(BaseModel):
	role: str
	text: str
	chunk_id: int
	start_offset: int
	end_offset: int
	paragraph_index: int
	context_text: str
	source_text_hash: str


class CaseSubThemeSummaryResponse(BaseModel):
	subtheme_id: str
	paragraph_indices: list[int]
	key_terms: list[str]
	display_key_terms: list[str]
	argument_roles: list[str]
	explanation: str
	evidence: list[CaseEvidenceSpanResponse] = Field(default_factory=list)


class CaseUnitPartyArgumentResponse(BaseModel):
	paragraph_index: int
	paragraph_number: int | None = None  # printed paragraph number, when the text has one
	party: str  # "applicant" or "respondent"


class CaseDiscussionUnitSummaryResponse(BaseModel):
	discussion_unit_id: str
	unit_index: int
	start_paragraph: int
	end_paragraph: int
	paragraph_count: int
	start_number: int | None = None  # printed paragraph numbers of the unit's first and last paragraph
	end_number: int | None = None
	subthemes: list[CaseSubThemeSummaryResponse] = Field(default_factory=list)
	# Experimental, rule-based role (metadata, overview, facts, issues, analysis, disposition); see role_note.
	role: str | None = None
	# Experimental, rule-based: paragraphs in this unit that report a party's argument; see party_note.
	party_arguments: list[CaseUnitPartyArgumentResponse] = Field(default_factory=list)


class CaseEvidenceSummaryResponse(BaseModel):
	method: str
	version: str
	total_units: int
	total_subthemes: int
	note: str
	units: list[CaseDiscussionUnitSummaryResponse] = Field(default_factory=list)
	role_note: str | None = None
	party_note: str | None = None


class CaseSummarySectionItemResponse(BaseModel):
	section_role: str
	subtheme_id: str
	text: str
	paragraph_indices: list[int] = Field(default_factory=list)
	evidence: list[CaseEvidenceSpanResponse] = Field(default_factory=list)


class CaseSummarySectionResponse(BaseModel):
	section_id: str
	title: str
	available: bool
	unavailable_reason: str | None = None
	items: list[CaseSummarySectionItemResponse] = Field(default_factory=list)


class CaseSummaryResponse(BaseModel):
	method: str
	version: str
	disclaimer: str
	sections: list[CaseSummarySectionResponse] = Field(default_factory=list)
	total_available_sections: int
	total_unavailable_sections: int


class CaseReaderDataResponse(BaseModel):
	case: CaseResponse
	sources: list[CaseSourceResponse]
	chunks: list[CaseReaderChunkResponse]
	citations: list[CaseReaderCitationResponse]
	# v3: each law section the decision cites, built once ({key: {rows: [...], label, note, truncated}}), None on the old tables.
	law_sections: dict[str, dict] | None = None
	tags: list[CaseReaderTagResponse]
	extracted_metadata: list[CaseReaderMetadataFieldResponse] = []
	extracted_summary: list[CaseReaderExtractedSummaryItemResponse] = []
	metrics: "CitationMetricsResponse | None" = None
	formatted_html: str | None = None
	format_blocks: list[dict] = []
	# Deterministic case-structure outline (Overview, Facts, Issues, Analysis, Disposition); computed on request, not stored.
	structure_outline: list[dict] = []
	# Majority, concurring and dissenting parts with their paragraph ranges, read from the decision's own markers; empty for a single opinion.
	opinion_parts: list[dict] = []
	evidence_summary: CaseEvidenceSummaryResponse | None = None
	case_summary: CaseSummaryResponse | None = None
	# Stored per-paragraph "cited by" from the batch job (None until it has run for this case).
	paragraph_cited_by: dict | None = None
	# Stored rule-based case type (None until labels are populated, and for unclear or non-immigration decisions).
	case_type: dict | None = None
	# Checked appeal history (backend/appeal_history.py): {"overturned_by": [...], "overturned": [...]}, None when neither.
	appeal_history: dict | None = None
	# Case family (backend/case_family.py): {"members": [...], "total": n, "fc_files": [...]}, None when the decision has none.
	case_family: dict | None = None


class MarkupExportComment(BaseModel):
	block: int | None = None
	label: str = Field(default="", max_length=120)
	text: str = Field(default="", max_length=4000)
	quote: str | None = Field(default=None, max_length=400)
	author: str = Field(default="iLit Markup", max_length=40)


class MarkupExportRequest(BaseModel):
	comments: list[MarkupExportComment] = Field(default_factory=list, max_length=3000)
	highlights: list[int] = Field(default_factory=list, max_length=3000)


class InventoryCaseResponse(BaseModel):
	id: int
	title: str
	court: str
	date: date
	citation: str | None = None
	source_type: str | None = None
	source_name: str | None = None
	source_id: str | None = None
	source_count: int
	sources: list[CaseSourceResponse]


class InventorySourceSummary(BaseModel):
	source_type: str
	case_count: int


class InventoryResponse(BaseModel):
	total_cases: int
	total_sources: int
	source_breakdown: list[InventorySourceSummary]
	cases: list[InventoryCaseResponse]


class CaseSearchResponse(CaseResponse):
	similarity: float
	match_source: str | None = None
	matched_on: str | None = None
	search_mode_effective: str | None = None
	ai_disabled_reason: str | None = None


class ChunkSearchResponse(CaseResponse):
	chunk_index: int
	chunk_text: str
	similarity: float
	search_mode_effective: str | None = None
	ai_disabled_reason: str | None = None


class LocalChunkSearchRequest(CaseSearchRequest):
	model_config = ConfigDict(protected_namespaces=())

	model_name: str = Field(default="BAAI/bge-m3", min_length=1, max_length=255)


class ChunkGroupSearchRequest(CaseSearchRequest):
	max_chunks_per_case: int = Field(default=2, ge=1, le=10)
	ranking_mode: Literal["paragraph", "balanced_rag"] = "paragraph"


class ChunkPassage(BaseModel):
	chunk_index: int
	chunk_text: str
	similarity: float


class GroupedChunkCaseResponse(CaseResponse):
	best_similarity: float
	chunks: list[ChunkPassage]


class GroupedChunkSearchResponse(BaseModel):
	result_type: Literal["grouped_by_case"] = "grouped_by_case"
	total_cases: int
	total_chunks: int
	max_chunks_per_case: int
	cases: list[GroupedChunkCaseResponse]
	search_mode_effective: str | None = None
	ai_disabled_reason: str | None = None


class CitationResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	id: int
	source_case_id: int
	target_case_id: int | None = None
	citation_kind: str = "unknown"
	citation_text: str | None = None
	normalized_citation: str | None = None
	provenance: str = "local"
	chunk_id: int | None = None
	offset_start: int | None = None
	offset_end: int | None = None
	unresolved: bool = False


class CitationMetricsResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	case_id: int
	in_degree: int | None = None
	out_degree: int | None = None
	pagerank: float | None = None


class CitationMapSummaryResponse(BaseModel):
	total_cases: int
	resolved_occurrences: int
	unresolved_occurrences: int
	aggregated_edges: int
	connected_cases: int
	metrics_cases: int


class CitationMapCaseNode(BaseModel):
	case_id: int
	title: str
	citation: str | None = None
	court: str
	date: date
	in_degree: int = 0
	out_degree: int = 0
	pagerank: float | None = None


class CitationMapAuthorityResponse(CitationMapCaseNode):
	citing_cases: int
	citation_occurrences: int


class CitationMapEdgeResponse(BaseModel):
	source_case_id: int
	target_case_id: int
	occurrence_count: int


class CitationMapNeighborhoodResponse(BaseModel):
	focus: CitationMapCaseNode
	nodes: list[CitationMapCaseNode]
	edges: list[CitationMapEdgeResponse]


class CitationMapSharedAuthority(BaseModel):
	case_id: int
	title: str
	citation: str | None = None
	citing_cases: int


class CitationMapSimilarCaseResponse(BaseModel):
	case: CitationMapCaseNode
	shared_authority_count: int
	rarity_weighted_score: float
	shared_authorities: list[CitationMapSharedAuthority]


class CitationMapCoCitationResponse(BaseModel):
	authority: CitationMapCaseNode
	shared_citing_cases: int
	citation_occurrences: int


class CitationMapCommonCiterResponse(BaseModel):
	case: CitationMapCaseNode
	matched_authority_count: int
	citation_occurrences: int


class CitationMapPathResponse(BaseModel):
	path_case_ids: list[int]
	hop_count: int
	total_occurrences: int
	nodes: list[CitationMapCaseNode]
	edge_occurrences: list[int]


class CitationMapPathHopResponse(BaseModel):
	source_case_id: int
	target_case_id: int
	occurrence_count: int
	contexts: list["CitationMapContextResponse"]


class CitationMapContextualPathResponse(CitationMapPathResponse):
	hops: list[CitationMapPathHopResponse]


class CitationMapContextResponse(BaseModel):
	citation_id: int
	source_case_id: int
	source_title: str
	source_citation: str | None = None
	target_case_id: int
	target_title: str
	target_citation: str | None = None
	chunk_id: int
	chunk_index: int
	citation_text: str | None = None
	normalized_citation: str | None = None
	offset_start: int
	offset_end: int
	context_start: int
	context_end: int
	context: str


class CitationMapEdgeVariantResponse(BaseModel):
	normalized_citation: str | None = None
	occurrences: int


class CitationMapEdgeSummaryResponse(BaseModel):
	source_case: CitationMapCaseNode
	target_case: CitationMapCaseNode
	occurrence_count: int
	distinct_chunks: int
	first_chunk_index: int | None = None
	last_chunk_index: int | None = None
	top_normalized_citations: list[CitationMapEdgeVariantResponse]
	sample_contexts: list[CitationMapContextResponse]


class CitationMapAuthoritySignalResponse(BaseModel):
	authority: CitationMapCaseNode
	occurrence_count: int
	distinct_chunks: int
	gravity_share: float
	global_citing_cases: int
	surprise_score: float
	originality_score: float
	boilerplate_hits: int
	first_chunk_index: int | None = None
	last_chunk_index: int | None = None
	sample_contexts: list[CitationMapContextResponse]


class CitationMapReplacementYearResponse(BaseModel):
	year: int
	old_citing_cases: int
	new_citing_cases: int
	new_share: float


class CitationMapReplacementResponse(BaseModel):
	old_authority: CitationMapCaseNode
	new_authority: CitationMapCaseNode
	replacement_score: float
	status: str
	series: list[CitationMapReplacementYearResponse]


class CitationMapLandmarkWindow(BaseModel):
	start_year: int
	end_year: int


class CitationMapLandmarkCandidateResponse(BaseModel):
	case: CitationMapCaseNode
	recent_citing_cases: int
	baseline_citing_cases: int
	emergence_score: float
	lift_ratio: float
	recent_window: CitationMapLandmarkWindow
	baseline_window: CitationMapLandmarkWindow


class CitationMapSurpriseResponse(BaseModel):
	source_case: CitationMapCaseNode
	authority: CitationMapCaseNode
	occurrence_count: int
	global_citing_cases: int
	gravity_share: float
	surprise_score: float


class CitationMapHiddenBridgeResponse(BaseModel):
	bridge_case: CitationMapCaseNode
	path_count: int
	weighted_support: float
	average_relative_position: float
	average_path_hops: float


class CitationMapInheritanceChainResponse(BaseModel):
	chain_case_ids: list[int]
	depth: int
	total_occurrences: int
	nodes: list[CitationMapCaseNode]
	edge_occurrences: list[int]


class CitationMapMissingAuthorityResponse(BaseModel):
	authority: CitationMapCaseNode
	peer_citing_cases: int
	peer_coverage: float
	peer_occurrences: int
	rarity_boost: float
	priority_score: float


class CitationMapAuthorityLifecycleResponse(BaseModel):
	authority: CitationMapCaseNode
	recent_citing_cases: int
	prior_citing_cases: int
	total_citing_cases: int
	velocity: float
	decay: float
	lifecycle_stage: str


class CitationMapCourtFlowResponse(BaseModel):
	source_court: str
	target_court: str
	citing_case_count: int
	citation_occurrences: int


class CitationMapPositionProfileResponse(BaseModel):
	authority: CitationMapCaseNode
	occurrence_count: int
	avg_chunk_index: float
	first_chunk_index: int | None = None
	last_chunk_index: int | None = None
	first_half_hits: int
	second_half_hits: int


class CitationMapCompletionSuggestionResponse(BaseModel):
	authority: CitationMapCaseNode
	peer_citing_cases: int
	peer_coverage: float
	rarity_boost: float
	expected_occurrences: int
	recommendation_score: float


class CitationMapShiftDashboardResponse(BaseModel):
	category: str
	value: str
	replacement_candidates: list[CitationMapReplacementResponse]
	emerging_authorities: list[CitationMapAuthorityLifecycleResponse]
	declining_authorities: list[CitationMapAuthorityLifecycleResponse]
	surprises: list[CitationMapSurpriseResponse]


class CitationMapLegalTagResponse(BaseModel):
	category: str
	value: str
	score: float
	evidence: str
	source: str
	taxonomy_version: str


class CitationMapTopicResponse(BaseModel):
	category: str
	value: str
	case_count: int


class CitationIssueMapResponse(BaseModel):
	category: str
	value: str
	available_cases: int
	nodes: list[CitationMapCaseNode]
	edges: list[CitationMapEdgeResponse]


class A2AJCaseResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	id: int
	a2aj_case_id: str
	neutral_citation: str | None = None
	court: str | None = None
	decision_date: date | None = None
	cases_cited: list[str] | None = None
	cases_citing: list[str] | None = None
	citing_cases_count: int | None = None


class A2AJCitationEdgeResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	id: int
	source_a2aj_case_id: str
	target_a2aj_case_id: str | None = None
	normalized_citation: str | None = None


class A2AJCaseMapResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	a2aj_case_id: str
	local_case_id: int


class ResearchRequest(ChunkGroupSearchRequest):
	search_mode: Literal["semantic", "lexical", "hybrid", "metadata"] = "hybrid"
	max_cases: int = Field(default=8, ge=1, le=10)
	temperature: float = Field(default=0.3, ge=0.0, le=1.0)
	chunk_set: Literal["paragraph"] = "paragraph"
	embedding_model: Literal["text-embedding-3-small"] = "text-embedding-3-small"
	ranking_mode: Literal["paragraph", "balanced_rag"] = "balanced_rag"
	paragraph_weight: float = Field(default=0.55, ge=0.0, le=1.0)
	case_similarity_weight: float = Field(default=0.30, ge=0.0, le=1.0)
	citation_weight: float = Field(default=0.15, ge=0.0, le=1.0)
	candidate_pool: int = Field(default=300, ge=10, le=500)
	max_chunks_per_case: int = Field(default=4, ge=1, le=10)
	page_size: int = Field(default=50, ge=1, le=50)

	@model_validator(mode="after")
	def validate_ranking_weights(self) -> "ResearchRequest":
		if self.ranking_mode == "balanced_rag" and (
			self.paragraph_weight + self.case_similarity_weight + self.citation_weight <= 0
		):
			raise ValueError("balanced_rag requires positive ranking weights")
		return self
	# override ChunkGroupSearchRequest defaults for richer context
	max_chunks_per_case: int = Field(default=3, ge=1, le=10)
	page_size: int = Field(default=20, ge=1, le=50)


class ResearchSource(BaseModel):
	case_id: int
	title: str
	citation: str | None
	court: str | None
	date: date | None
	source_url: str | None
	excerpts: list[str]


class ResearchResponse(BaseModel):
	model_config = ConfigDict(protected_namespaces=())

	question: str
	answer: str
	sources: list[ResearchSource]
	model_used: str
	prompt_version: str
	prompt_tokens: int
	completion_tokens: int


class JudgeAnalyticsResponse(BaseModel):
	"""Judge and outcome information for a unit."""
	judges: list[str]
	disposition: str | None
	outcome_status: str | None
	winner_side: str | None


class UnitSearchResultResponse(BaseModel):
	"""Result from unit-level search."""
	case_id: int
	unit_index: int
	start_paragraph: int
	end_paragraph: int
	subtheme_id: str
	key_terms: list[str]
	judges: list[str]
	disposition: str | None
	score: float
	match_type: str


class UnitSearchResponse(BaseModel):
	"""Response from unit search endpoint."""
	query: str
	total_results: int
	results: list[UnitSearchResultResponse]


class ThemeJudgePattern(BaseModel):
	"""Judge pattern for a theme."""
	judge_name: str
	occurrence_count: int


class ThemeDispositionSplit(BaseModel):
	"""Disposition outcomes for a theme."""
	disposition: str
	count: int


class ThemeWithJudgeAnalyticsResponse(BaseModel):
	"""Enhanced theme with judge analytics."""
	theme_id: str
	theme_name: str
	occurrence_count: int
	top_key_terms: list[str]
	top_argument_roles: list[str]
	occurrences: list[dict[str, Any]]  # Includes judge/outcome/disposition info
	judge_patterns: dict[str, Any] = Field(default_factory=dict)


class ThemeOccurrenceResponse(BaseModel):
	"""One occurrence of a theme in a case's discussion unit."""
	case_id: int
	unit_index: int
	subtheme_id: str


class DiscoveredThemeResponse(BaseModel):
	"""A discovered recurring theme across the case corpus."""
	theme_id: str
	theme_name: str
	top_key_terms: list[str]
	top_argument_roles: list[str]
	occurrence_count: int
	occurrences: list[ThemeOccurrenceResponse] = Field(default_factory=list)


class ThemeDiscoveryResponse(BaseModel):
	"""Response from theme discovery endpoint."""
	total_themes: int
	themes: list[DiscoveredThemeResponse] = Field(default_factory=list)


class MemoCitationAnalysis(BaseModel):
	total_authorities_cited: int
	resolved_authorities: int
	authorities_with_treatment: int
	missing_authorities_found: int


class MemoCitationCheckResponse(BaseModel):
	filename: str
	text: str
	text_length: int
	paragraph_count: int
	case_citations: list[Any]  # EnhancedCitationResponse
	statute_references: list[Any]  # LiveAnalysisReferenceResponse
	missing_authorities: list[Any]  # MissingAuthorityResponse
	memo_analysis: MemoCitationAnalysis
	suggestions: MemoAuthoritySuggestions = Field(default_factory=MemoAuthoritySuggestions)
	gap_suggestions: dict[str, Any] = Field(
		default_factory=dict
	)


class SavedSearchCreateRequest(BaseModel):
	name: str = Field(min_length=1, max_length=255)
	description: str | None = Field(default=None, max_length=1000)
	query: str = ""
	search_mode: Literal["semantic", "lexical", "hybrid", "metadata"] = "semantic"
	filters: dict[str, Any] = Field(default_factory=dict)


class SavedSearchUpdateRequest(BaseModel):
	name: str | None = Field(default=None, min_length=1, max_length=255)
	description: str | None = Field(default=None, max_length=1000)
	query: str | None = None
	search_mode: Literal["semantic", "lexical", "hybrid", "metadata"] | None = None
	filters: dict[str, Any] | None = None


class SearchAlertResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	id: int
	search_id: int
	case_id: int
	chunk_id: int | None = None
	match_type: str
	relevance_score: float | None = None
	discovered_at: datetime
	case_title: str | None = None
	case_citation: str | None = None
	case_date: date | None = None
	chunk_text: str | None = None


class SavedSearchResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	id: int
	name: str
	description: str | None = None
	query: str
	search_mode: str
	filters: dict[str, Any]
	created_at: datetime
	updated_at: datetime
	last_alert_check: datetime | None = None
	alert_count: int = 0


class SavedSearchDetailResponse(SavedSearchResponse):
	alerts: list[SearchAlertResponse] = Field(default_factory=list)


class SearchDigestRequest(BaseModel):
	search_id: int
	include_fc_activity: bool = True


class SearchDigestResponse(BaseModel):
	search_id: int
	search_name: str
	generated_at: datetime
	new_case_matches: list[SearchAlertResponse]
	new_fc_activity: list[dict[str, Any]] = Field(default_factory=list)
	total_new_results: int
