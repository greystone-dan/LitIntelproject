"""The case reader on the v3 tables (ILIT_READ_V3). DRAFT, read only. Called from reader_service when the flag is on.

Builds the same response the reader already expects (CaseReaderDataResponse), from the data in v3_read.py: paragraphs
become the reader's paragraph "chunks", citations carry absolute offsets into the full text (the reader already
handles a citation with no chunk), and tags, outcome, details, law references and the cited-by count come from v3.
Nothing here touches the old enrichment tables. Parts with no v3 source yet (discussion-unit evidence, paragraph
cited-by edges, pagerank) are left empty, as the map says.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import appeal_history, case_family, decision_results, landmark_cases, v3_read
from .case_formatter import format_decision
from .contextual_authority.case_structure import structure_outline
from .contextual_authority.outline_v2 import citation_offset, tag_citation_sections
from .database import Case
from .ingest_v2.lawref.explain import notice as law_notice
from .document_structure import locate_chunk_layers, map_span_to_located_layers
from .opinion_parts import opinion_parts, outline_dividers
from .models import (
	CaseReaderChunkResponse,
	CaseReaderCitationResponse,
	CaseReaderDataResponse,
	CaseReaderMetadataFieldResponse,
	CaseReaderTagResponse,
	CaseResponse,
	CitationMetricsResponse,
)

NOT_PROCESSED = "not_yet_processed"


def _case_family(citation: str | None, db: Session) -> dict | None:
	"""The decisions of the same case (backend/case_family.py); a problem there must never break the reader."""
	try:
		return case_family.for_reader(citation, db)
	except Exception:  # noqa: BLE001
		return None


def _opinion_dividers(text):
	try:
		return outline_dividers(opinion_parts(text or "")["parts"])
	except Exception:  # noqa: BLE001 - never break the reader over the outline dividers
		return []


def _chunks(version: dict[str, Any] | None, paras: list[dict[str, Any]]) -> list[CaseReaderChunkResponse]:
	now = datetime.now(timezone.utc)
	out = []
	for p in paras:
		number = p["number"]
		out.append(
			CaseReaderChunkResponse(
				id=v3_read.paragraph_id(version["version_id"], p["paragraph_index"]),
				chunk_set="paragraph",
				chunk_index=p["paragraph_index"],
				chunk_label=p["heading"],
				paragraph_start=number,
				paragraph_end=number,
				text=p["text"] or "",
				text_length=len(p["text"] or ""),
				token_estimate=len(p["text"] or "") // 4,
				created_at=now,
			)
		)
	return out


def _citation_rows(db: Session, rows: list[dict[str, Any]]) -> list[CaseReaderCitationResponse]:
	wanted: dict[int, list[int]] = {}
	for r in rows:
		if r["target_case_id"] and r["pin_paragraphs"]:
			wanted.setdefault(int(r["target_case_id"]), []).extend(int(n) for n in r["pin_paragraphs"][:5])
	texts = v3_read.pinpoint_texts(db, wanted)
	out = []
	for r in rows:
		pins = [int(n) for n in (r["pin_paragraphs"] or [])]
		first = pins[0] if pins else None
		target = int(r["target_case_id"]) if r["target_case_id"] else None
		landmark = None if target else landmark_cases.named_by(r.get("identifiers"))
		out.append(
			CaseReaderCitationResponse(
				id=int(r["cite_id"]),
				citation_kind=r["kind"] or "unknown",
				chunk_id=None,
				offset_start=r["offset_start"],
				offset_end=r["offset_end"],
				citation_text=r["citation_text"],
				normalized_citation=r["normalized"],
				pinpoint=r["pinpoint"],
				target_case_id=target,
				target_title=r["target_title"],
				target_citation=r["target_citation"],
				target_paragraph=first,
				target_chunk_text=texts.get((target, first)) if target and first else None,
				target_paragraphs=pins or None,
				target_pinpoint_label=r["pin_label"],
				target_pinpoint_open_ended=bool(r["pin_open_ended"]),
				target_pinpoint_capped=bool(r["pin_capped"]),
				target_chunk_texts={str(n): texts[(target, n)] for n in pins if target and (target, n) in texts} or None,
				resolution_status=r["unresolved_reason"],
				case_group=r.get("case_group"),
				landmark_slug=landmark["slug"] if landmark else None,
				landmark_title=landmark["name"] if landmark else None,
				appeal_note=appeal_history.note_for_cited(r["target_citation"]) if target else None,
				provenance="v3",
				unresolved=r["resolution"] != "resolved",
			)
		)
	return out


JUSTICE_LAWS = "https://laws-lois.justice.gc.ca/eng"
_CHARTER_LAST_SECTION = 34  # the Charter is sections 1 to 34 of the Constitution Act, 1982


def justice_laws_url(law_id: str | None, section: str | None, law_name: str | None = None) -> str | None:
	"""The official text on Justice Laws: the section page when a section is known, the law's home page otherwise.

	``law_id`` is the stored Justice id ("acts/I-2.5", "regulations/SOR-2002-227"). The Constitution Acts have no section
	pages, so they open the consolidated Constitution. Anything else (a treaty, a provincial law) has no link."""
	law_id = (law_id or "").strip().strip("/")
	name = (law_name or "").strip()
	if name.startswith(("Constitution Act", "Canadian Charter")) or law_id.lower().startswith("const"):
		return f"{JUSTICE_LAWS}/const/FullText.html"
	if not law_id.startswith(("acts/", "regulations/")):
		return None
	sec = (section or "").strip()
	if sec and re.fullmatch(r"\d+(?:\.\d+)*[A-Za-z]?", sec):
		return f"{JUSTICE_LAWS}/{law_id}/section-{sec}.html"
	return f"{JUSTICE_LAWS}/{law_id}/"


def _shown_law_name(name: str | None, section: str | None) -> str | None:
	"""People cite Charter sections as the Charter, not as the Constitution Act, 1982 that holds it."""
	if name and name.strip().startswith("Constitution Act, 1982") and section and re.fullmatch(r"\d+", section.strip()):
		if 1 <= int(section) <= _CHARTER_LAST_SECTION:
			return "Canadian Charter of Rights and Freedoms"
	return name


def _named_law(row: dict[str, Any]) -> str | None:
	"""The law a reference names when iLit does not hold its text. Rows of older runs keep a code there ("repealed_not_in_current_list"), not a name."""
	note = (row.get("law_note") or "").strip()
	return None if not note or re.fullmatch(r"[a-z0-9_]+", note) else note


def _link_note(row: dict[str, Any], law_name: str | None) -> str | None:
	"""Why a reference shows no law text, or what to know about the text it shows, in one sentence (backend/ingest_v2/lawref/explain.py)."""
	code = row.get("notice_key") or (row.get("reason_code") if row["link_status"] != "linked" else None)
	key = row.get("instrument_key") or ""
	juris = key.split("/")[1] if key.startswith("prov/") and key.count("/") >= 2 else ""
	options = [f[len("option:"):] for f in row.get("link_flags") or [] if str(f).startswith("option:")]
	return law_notice(code, law_name or "", juris, row.get("pinpoint") or "", options) or None


def law_reference_responses(
	rows: list[dict[str, Any]],
	sections: dict[str, dict[str, Any]] | None = None,
	keys: dict[tuple[int, int], str] | None = None,
) -> list[CaseReaderCitationResponse]:
	"""One response per law reference. ``sections``/``keys`` come from v3_read.law_sections: a reference to a paragraph carries
	the key of the whole section around it, and a section whose own words are empty (the words sit in its subsections) is
	still linked, with the subsections' words as its text."""
	sections = sections or {}
	keys = keys or {}
	out = []
	for r in rows:
		key = None
		if r.get("law_version_id") is not None and r.get("provision_index") is not None:
			key = keys.get((int(r["law_version_id"]), int(r["provision_index"])))
		section = sections.get(key) if key else None
		text = r["provision_text"] or ""
		if not text.strip() and section is not None and r["link_status"] == "linked":
			text = v3_read.words_below(section, int(r["provision_index"]))
		linked = r["link_status"] == "linked" and bool(text.strip())
		# the card names the law the way people do ("Immigration and Refugee Protection Act"), not by its long title
		# ("An Act respecting immigration to Canada and the granting of refugee protection ...")
		law_name = _shown_law_name((r.get("law_short_title") or "").strip() or r["law_title"] or _named_law(r), r["provision_section"])
		number = r["address"]
		if r.get("notice_key") == "printed_in_irpa_schedule":  # Article 1F of the Refugee Convention, shown from the schedule to the IRPA
			law_name, number = _named_law(r) or law_name, r["pinpoint"]
		url = justice_laws_url(r.get("law_id"), r["provision_section"], law_name) if r["link_status"] == "linked" else None
		out.append(
			CaseReaderCitationResponse(
				id=int(r["ref_id"]),
				citation_kind="statute",
				chunk_id=None,
				offset_start=r["offset_start"],
				offset_end=r["offset_end"],
				citation_text=r["reference_text"],
				normalized_citation=r["normalized_reference"],
				instrument_key=r["instrument_key"],
				pinpoint=r["pinpoint"],
				authority_document_title=law_name,
				authority_document_url=justice_laws_url(r.get("law_id"), None, law_name) if url else None,
				legislation_url=url,
				authority_section_number=number,
				authority_section_text=text if linked else None,
				source_title=law_name,
				provision_text=text if linked else None,
				provision_section=r["provision_section"],
				provision_subsection=r["provision_subsection"],
				provision_paragraph=r["provision_paragraph"],
				provision_is_range_or_list=r["provision_is_range_or_list"],
				provision_index=int(r["provision_index"]) if section is not None else None,
				section_key=key if section is not None else None,
				statute_version_label=str(r["law_current_to"]) if r["law_current_to"] else None,
				resolution_status=r["link_status"],
				link_note=_link_note(r, law_name),
				provenance="v3",
				unresolved=not linked,
			)
		)
	return out


def _law_responses(db: Session, case_id: int) -> tuple[list[CaseReaderCitationResponse], dict[str, dict[str, Any]]]:
	refs = v3_read.law_references(db, case_id)
	try:
		sections, keys = v3_read.law_sections(db, refs)
	except Exception:  # noqa: BLE001 - a section that cannot be read must never break the reader: the cards fall back to the one row
		db.rollback()  # a failed statement leaves the transaction aborted, and the tags and details reads that follow would fail too
		sections, keys = {}, {}
	return law_reference_responses(refs, sections, keys), sections


def get_case_statute_references_v3(case_id: int, db: Session) -> list[CaseReaderCitationResponse]:
	if db.scalar(select(Case.id).where(Case.id == case_id)) is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
	return _law_responses(db, case_id)[0]


def _inside_case_citation(row: dict[str, Any], spans: list[tuple[int, int]]) -> bool:
	"""True when a tag hit overlaps the words of a case citation: the reader shows those words as the case link only."""
	start, end = row.get("offset_start"), row.get("offset_end")
	if start is None or end is None:
		return False
	return any(start < span_end and span_start < end for span_start, span_end in spans)


def build_case_reader_data_v3(case_id: int, db: Session) -> CaseReaderDataResponse:
	case = db.scalar(select(Case).where(Case.id == case_id))
	if case is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
	version = v3_read.current_version(db, case_id)
	paras = v3_read.paragraphs(db, version["version_id"]) if version else []
	chunks = _chunks(version, paras) if version else []
	law_rows, law_sections = _law_responses(db, case_id)
	case_rows = _citation_rows(db, v3_read.citations(db, case_id))
	# Full-text spans of the case citations, taken before the offsets below are moved onto paragraphs: a tag on the same words
	# ("Vavilov" cited as a case) is left out, so the words show as the case link only (Daniel, 2027-01-01: "Case only").
	case_spans = [(c.offset_start, c.offset_end) for c in case_rows if c.offset_start is not None and c.offset_end is not None]
	citations = case_rows + law_rows

	case_text = case.full_text or ""
	if version and chunks:
		located = locate_chunk_layers(case_text, chunks)
		for c in citations:
			if c.offset_start is None or c.offset_end is None:
				continue
			try:
				spans = map_span_to_located_layers(len(case_text), c.offset_start, c.offset_end, located)
			except Exception:
				continue  # a bad offset skips this span instead of failing the reader
			c.layer_spans = {
				layer: {
					"chunk_id": s.chunk_id,
					"absolute_start": s.absolute_start,
					"absolute_end": s.absolute_end,
					"local_start": s.local_start,
					"local_end": s.local_end,
				}
				for layer, s in spans.items()
			}
			para = spans.get("paragraph")
			if para is not None:
				c.chunk_id, c.offset_start, c.offset_end = para.chunk_id, para.local_start, para.local_end

	parties = v3_read.party_words(case.title)
	tags = [
		CaseReaderTagResponse(
			chunk_id=None,
			category=r["tree_name"],
			value=r["name"],
			score=float(r["hits"]),
			evidence=r["surface"] or "",
			offset_start=r["offset_start"],
			offset_end=r["offset_end"],
			source="v3_tags",
			taxonomy_version="v3",
			topic_key=r["topic_key"],
			path=r["path"],
			sibling_count=r["sibling_count"],
			minor=v3_read.minor_tag(r["topic_key"]),
		)
		for r in v3_read.tags(db, case_id)
		if not v3_read.hidden_tag_hit(r, parties) and not _inside_case_citation(r, case_spans)
	]
	if version and chunks:
		# Tag offsets count characters of the stored version text, like citation offsets: move each onto its paragraph
		# (chunk id plus local offsets) the same way, so the reader highlights the exact words.
		for t in tags:
			if t.offset_start is None or t.offset_end is None:
				continue
			try:
				para = map_span_to_located_layers(len(case_text), t.offset_start, t.offset_end, located).get("paragraph")
			except Exception:
				para = None
			if para is not None:
				t.chunk_id, t.offset_start, t.offset_end = para.chunk_id, para.local_start, para.local_end
			else:
				# a hit in a heading or the front page lies outside the numbered paragraphs the reader draws: a raw offset would
				# land on the wrong words, so keep the tag for the topic chips and give it no position to highlight
				t.offset_start = t.offset_end = None
	metadata = [CaseReaderMetadataFieldResponse(key=r["key"], value=r["value"], source="v3_details") for r in v3_read.details(db, case_id)]
	judge = v3_read.author_line(db, case_id)  # who wrote the reasons (the search card shows the first author)
	if judge:
		metadata.append(CaseReaderMetadataFieldResponse(key="judge", value=judge, source="v3_details"))
	found = decision_results.one(db, case_id)
	if found:
		outcome = decision_results.words(found["kind"], found["result"], found["flagged"])
		metadata.append(CaseReaderMetadataFieldResponse(key="decision_outcome", value=outcome, source="v3_outcomes"))

	blocks = format_decision(case.full_text, {})
	try:
		outline = structure_outline(case.full_text, blocks)
	except Exception:  # noqa: BLE001 - an outline problem must never break the reader
		outline = []
	if outline and outline[0].get("section"):
		try:
			tag_citation_sections(citations, outline, citation_offset, case.full_text)
		except Exception:  # noqa: BLE001
			pass

	return CaseReaderDataResponse(
		case=CaseResponse.model_validate(case, from_attributes=True),
		case_type=None,
		paragraph_cited_by=None,
		format_blocks=blocks,
		structure_outline=outline,
		opinion_parts=_opinion_dividers(case.full_text),
		extracted_summary=[],
		sources=[],
		chunks=chunks,
		citations=citations,
		law_sections=law_sections or None,
		tags=tags,
		extracted_metadata=metadata,
		metrics=CitationMetricsResponse(case_id=case_id, in_degree=v3_read.cited_by_count(db, case_id), out_degree=None, pagerank=None),
		appeal_history=appeal_history.for_reader(case.citation, db),
		case_family=_case_family(case.citation, db),
		formatted_html=None,
		evidence_summary=None,
		case_summary=None,
	)
