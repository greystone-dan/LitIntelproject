"""In-browser Live Analysis (prototype, behind ILIT_BROWSER_LIVE=1).

The page reads the draft (pasted text, TXT, DOCX or PDF) in the user's browser and analyses it there with the
server's own Python files (citations, statutes, keyword tags), run unchanged in a self-hosted Python runtime.
Only a skeleton goes to the server for the library lookup: the short text of each case and statute reference
(each cut at 300 characters), never the draft or the sentences around the references. No model, no outside
service, no third-party script.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .citations import RawCitationMatch
from .database import get_db
from .live_analysis import _case_alias_terms, _citation_variants, _embedded_identifiers, _resolve_local_cases, _resolve_statute, _row

ENABLED_ENV = "ILIT_BROWSER_LIVE"
MAX_REFERENCES = 2000
MAX_ITEM_CHARS = 300
OTHER_COURT_RE = re.compile(r"^(19|20)\d{2} (RPD|RAD|SST|IRB|ID|IAD) \d+$", re.IGNORECASE)
_REPO = Path(__file__).resolve().parent.parent
_ROOT = _REPO / "site_assets" / "browser_live"
_NO_STORE = {"Cache-Control": "no-store"}
# The page may talk only to this site; no script, font, image or frame from anywhere else.
_PAGE_CSP = (
	"default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' data:; "
	"connect-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
)
_JS, _CSS = "text/javascript", "text/css"
_ASSETS = {
	"app.js": _JS,
	"engine-worker.js": _JS,
	"readers.js": _JS,
	"page.css": _CSS,
	"engine/engine.py": "text/x-python",
	"vendor/pdf.min.mjs": _JS,
	"vendor/pdf.worker.min.mjs": _JS,
	"pyodide/pyodide.mjs": _JS,
	"pyodide/pyodide.asm.js": _JS,
	"pyodide/pyodide.asm.wasm": "application/wasm",
	"pyodide/python_stdlib.zip": "application/zip",
	"pyodide/pyodide-lock.json": "application/json",
}
# The browser runs the server's own files, unchanged: these are served straight from backend/, never copied.
_PY_FILES = {
	"backend/citations.py", "backend/statutes.py", "backend/reader_keyword_tags.py",
	"backend/citation_pipeline/__init__.py", "backend/citation_pipeline/canlii.py", "backend/citation_pipeline/models.py",
	"backend/citation_pipeline/pipeline.py", "backend/citation_pipeline/rules.py",
}

router = APIRouter()


def is_enabled() -> bool:
	return os.getenv(ENABLED_ENV) == "1"


class Reference(BaseModel):
	"""One data point from the browser's reading: what kind of reference it is and the short text of it (no position, no surrounding words)."""

	kind: str = Field(max_length=40)
	text: str = Field(max_length=MAX_ITEM_CHARS)
	normalized: str = Field(default="", max_length=MAX_ITEM_CHARS)


class LookupRequest(BaseModel):
	"""The skeleton of a document: its case references and statute references, as short strings.

	The shape is deliberately loose: anything the browser recognised is accepted, and only size is limited, so a
	paragraph can never fit in one field. That the draft itself is not sent is guaranteed by the page's code and by
	its network test, not by refusing odd input here.
	"""

	cases: list[Reference] = Field(default_factory=list, max_length=MAX_REFERENCES)
	statutes: list[Reference] = Field(default_factory=list, max_length=MAX_REFERENCES)


def _match(ref: Reference) -> RawCitationMatch:
	return RawCitationMatch(ref.kind, ref.text, ref.normalized or ref.text, 0, len(ref.text))


def lookup_references(db: Session, request: LookupRequest) -> dict[str, Any]:
	"""Library check for the skeleton. Case rows follow ``live_analysis._analyze_text`` and statute rows use its ``_row``/``_resolve_statute``."""
	case_matches = [_match(r) for r in request.cases]
	out_of_scope = [bool(OTHER_COURT_RE.match(r.normalized or r.text)) for r in request.cases]
	resolved, error = _resolve_local_cases(db, [m for m, skip in zip(case_matches, out_of_scope) if not skip])
	cases: list[dict[str, Any]] = []
	for match, skip in zip(case_matches, out_of_scope):
		if skip:
			cases.append({"status": "out_of_scope"})  # the library work here is FC, FCA and SCC only
			continue
		case = next((resolved.get(v) for v in sorted(_citation_variants(match.normalized_citation)) if v in resolved), None)
		if case is None:
			case = next((resolved.get(v) for f in sorted(_embedded_identifiers(match)) for v in sorted(_citation_variants(f)) if v in resolved), None)
		if case is None:
			case = next((resolved.get(t) for t in _case_alias_terms(match) if t in resolved), None)
		if case is not None:
			cases.append({"status": "in_library", "case_id": case.id, "title": case.title, "library_citation": case.citation})
		else:
			cases.append({"status": "lookup_failed" if error else "not_found"})
	statutes: list[dict[str, Any]] = []
	cache: dict[str, Any] = {}
	for ref in request.statutes:
		row = _row("", [], _match(ref), legislation_resolution=_resolve_statute(db, _match(ref), cache))
		statutes.append({k: row[k] for k in ("resolution_status", "instrument_key", "pinpoint", "section_number", "authority_document_title", "authority_document_url", "provision_text", "authority_section_text", "legislation_url")})
	return {"cases": cases, "statutes": statutes, "lookup_error": error}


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
	if media is None and name.startswith("vendor/standard_fonts/") and "/" not in name[22:] and (_ROOT / name).is_file():
		media = "application/octet-stream"  # pdf.js's stock fonts for PDFs that do not embed theirs
	if media is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
	return FileResponse(_ROOT / name, media_type=media, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/live-analysis/private/py/{name:path}", include_in_schema=False)
def browser_live_python(name: str) -> Response:
	_require_enabled()
	if name not in _PY_FILES:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
	return FileResponse(_REPO / name, media_type="text/x-python", headers={"Cache-Control": "no-cache"})


@router.post("/live-analysis/lookup")
def browser_live_lookup(body: LookupRequest, db: Session = Depends(get_db)) -> JSONResponse:
	"""Library check for the references the browser found. Receives short strings only; nothing is stored."""
	_require_enabled()
	return JSONResponse(lookup_references(db, body), headers=_NO_STORE)
