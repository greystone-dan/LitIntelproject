"""Pinpoint fields for a citation row: the cited paragraphs, their label and the stored text of the leading ones.

Pure Python with no database or web imports, shared by the server (``reader_service``, ``live_reader``) and the
in-browser Live Analysis, which runs this same file."""

from __future__ import annotations

from typing import Any

MAX_PINPOINT_TEXT_CASES = 12
MAX_PINPOINT_TEXT_PARAGRAPHS = 6


def _pinpoint_response_fields(pins: Any, target_case_id: int | None, target_chunks: dict[tuple[int, int], str]) -> dict[str, Any]:
	"""Every paragraph the pinpoint names, the label, and stored text for the leading ones."""
	if pins is None or target_case_id is None:
		return {}
	texts = {
		str(paragraph): target_chunks[(target_case_id, paragraph)]
		for paragraph in pins.paragraphs[:MAX_PINPOINT_TEXT_PARAGRAPHS]
		if (target_case_id, paragraph) in target_chunks
	}
	return {
		"target_paragraphs": list(pins.paragraphs),
		"target_pinpoint_label": pins.label,
		"target_pinpoint_open_ended": pins.open_ended,
		"target_pinpoint_capped": pins.capped,
		"target_chunk_texts": texts,
	}
