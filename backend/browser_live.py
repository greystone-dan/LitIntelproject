"""In-browser Live Analysis (prototype, behind ILIT_BROWSER_LIVE=1).

The page reads the draft (pasted text, TXT, DOCX or PDF) and finds citations entirely in the user's
browser. The only thing it sends here is a short list of neutral citations such as "2019 FC 100",
and this module checks them against the library. The server never receives, and so cannot log,
store or forward, any draft text: ``CitationLookupRequest`` refuses anything that is not exactly a
neutral citation of the Federal Court, Federal Court of Appeal or Supreme Court of Canada.
No model, no outside service, no third-party script.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from .citations import RawCitationMatch
from .database import get_db
from .live_analysis import _citation_variants, _resolve_local_cases

ENABLED_ENV = "ILIT_BROWSER_LIVE"
MAX_CITATIONS = 300
CITATION_RE = re.compile(r"^(19|20)\d{2} (FC|FCA|SCC) [1-9]\d{0,3}$")
_ROOT = Path(__file__).resolve().parent.parent / "site_assets" / "browser_live"
_NO_STORE = {"Cache-Control": "no-store"}
# The page may talk only to this site; no script, font, image or frame from anywhere else.
_PAGE_CSP = (
	"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
	"connect-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
)
_ASSETS = {
	"app.js": "text/javascript",
	"citations.js": "text/javascript",
	"readers.js": "text/javascript",
	"page.css": "text/css",
	"vendor/pdf.min.mjs": "text/javascript",
	"vendor/pdf.worker.min.mjs": "text/javascript",
}

router = APIRouter()


def is_enabled() -> bool:
	return os.getenv(ENABLED_ENV) == "1"


class CitationLookupRequest(BaseModel):
	citations: list[str] = Field(min_length=1, max_length=MAX_CITATIONS)

	@field_validator("citations")
	@classmethod
	def _only_neutral_citations(cls, value: list[str]) -> list[str]:
		for item in value:
			if not CITATION_RE.match(item):
				raise ValueError("Only neutral citations of the FC, FCA and SCC, such as '2019 FC 100', are accepted.")
		return sorted(set(value))


def lookup_citations(db: Session, citations: list[str]) -> dict[str, Any]:
	matches = [RawCitationMatch("neutral", c, c, 0, len(c)) for c in citations]
	resolved, error = _resolve_local_cases(db, matches)
	results: dict[str, Any] = {}
	for citation in citations:
		case = next((resolved[v] for v in sorted(_citation_variants(citation)) if v in resolved), None)
		if case is not None:
			results[citation] = {"status": "in_library", "case_id": case.id, "title": case.title, "library_citation": case.citation}
		else:
			results[citation] = {"status": "lookup_failed" if error else "not_found"}
	return {"results": results, "lookup_error": error}


def _require_enabled() -> None:
	if not is_enabled():
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


@router.get("/live-analysis/private", response_class=HTMLResponse, include_in_schema=False)
def browser_live_page() -> Response:
	_require_enabled()
	headers = {**_NO_STORE, "Content-Security-Policy": _PAGE_CSP, "Referrer-Policy": "no-referrer"}
	return HTMLResponse((_ROOT / "index.html").read_text(encoding="utf-8"), headers=headers)


@router.get("/live-analysis/private/assets/{name:path}", include_in_schema=False)
def browser_live_asset(name: str) -> Response:
	_require_enabled()
	media = _ASSETS.get(name)
	if media is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
	return FileResponse(_ROOT / name, media_type=media, headers={"Cache-Control": "public, max-age=3600"})


@router.post("/live-analysis/lookup")
def browser_live_lookup(body: CitationLookupRequest, db: Session = Depends(get_db)) -> JSONResponse:
	"""Library check for neutral citations the browser found. Receives citation strings only; nothing is stored."""
	_require_enabled()
	return JSONResponse(lookup_citations(db, body.citations), headers=_NO_STORE)
