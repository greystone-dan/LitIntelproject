"""In-browser Live Analysis (prototype, behind ILIT_BROWSER_LIVE=1).

The page reads the draft (pasted text, TXT, DOCX or PDF) in the user's browser and analyses it there with the
server's own Python files (citations, statutes, keyword tags), run unchanged in a self-hosted Python runtime.
Only a skeleton goes to the server for the library lookup: the short text of each case and statute reference
(each cut at 300 characters), never the draft or the sentences around the references. No model, no outside
service, no third-party script.
"""

from __future__ import annotations

import ast
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .citations import RawCitationMatch
from .database import Case, get_db
from .pinpoint_fields import MAX_PINPOINT_TEXT_CASES, MAX_PINPOINT_TEXT_PARAGRAPHS
from .pages.live_analysis import live_analysis_page_html
from .live_analysis import _case_alias_terms, _citation_variants, _embedded_identifiers, _resolve_local_cases, _resolve_statute, _row

ENABLED_ENV = "ILIT_BROWSER_LIVE"
MAX_REFERENCES = 2000
MAX_ITEM_CHARS = 300
OTHER_COURT_RE = re.compile(r"^(19|20)\d{2} (RPD|RAD|SST|IRB|ID|IAD) \d+$", re.IGNORECASE)
_REPO = Path(__file__).resolve().parent.parent
_ROOT = _REPO / "site_assets" / "browser_live"
_FONT_NAME_RE = re.compile(r"vendor/standard_fonts/[A-Za-z0-9][A-Za-z0-9._-]*")  # one plain file name: no slash, backslash or ".."
_NO_STORE = {"Cache-Control": "no-store"}
# The page may talk only to this site; no script, font, image or frame from anywhere else.
_PAGE_CSP = (
	"default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
	"img-src 'self' data:; font-src 'self' data:; connect-src 'self'; worker-src 'self'; object-src 'none'; "
	"base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
)
_JS, _CSS = "text/javascript", "text/css"
_ASSETS = {
	"private.js": _JS,
	"engine-worker.js": _JS,
	"readers.js": _JS,
	"page.css": _CSS,
	"engine/engine.py": "text/x-python",
	"engine/skeleton.py": "text/x-python",
	"vendor/pdf.min.mjs": _JS,
	"vendor/pdf.worker.min.mjs": _JS,
	"pyodide/pyodide.mjs": _JS,
	"pyodide/pyodide.asm.js": _JS,
	"pyodide/pyodide.asm.wasm": "application/wasm",
	"pyodide/python_stdlib.zip": "application/zip",
	"pyodide/pyodide-lock.json": "application/json",
	"wheels/beautifulsoup4-4.12.3-py3-none-any.whl": "application/zip",
	"wheels/soupsieve-2.5-py3-none-any.whl": "application/zip",
}
# The browser runs the server's own files, unchanged: they are served straight from backend/, never copied. The set is
# worked out from the imports of live_reader.py, so it cannot fall behind the code. These modules are replaced inside the
# browser by empty stand-ins (they need the database, which the browser does not have).
_STAND_INS = {"backend.database", "backend.paragraph_cited_by_db", "backend.position_tags"}
# fc_ingest.document_scraper is also run unchanged; the rest of that package (its package file imports the database) is not.
_EXTRA_FILES = {"fc_ingest/document_scraper.py", "fc_ingest/errors.py", "fc_ingest/models.py"}
# A text file one of those modules reads when it is imported (a prompt for the stored-data pipeline; never used or sent here).
_DATA_FILES = {"backend/prompts/contextual_authority_teacher.txt"}


def _module_file(module: str) -> tuple[Path, str] | None:
	path = _REPO / module.replace(".", "/")
	if path.with_suffix(".py").is_file():
		return path.with_suffix(".py"), module.rsplit(".", 1)[0]
	if (path / "__init__.py").is_file():
		return path / "__init__.py", module
	return None


def _top_level_nodes(tree: ast.AST):
	"""Every node that runs when a module is imported: not the bodies of functions, which run only when called."""
	pending = [tree]
	while pending:
		node = pending.pop()
		yield node
		pending.extend(child for child in ast.iter_child_nodes(node) if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)))


@lru_cache(maxsize=1)
def python_files() -> frozenset[str]:
	"""Repo paths of the Python files the browser runs: everything ``backend.live_reader`` imports from this project, minus the stand-ins."""
	seen: dict[str, Path] = {}
	stack = ["backend.live_reader"]
	while stack:
		module = stack.pop()
		if module in seen or module in _STAND_INS:
			continue
		found = _module_file(module)
		if found is None:
			continue
		path, package = found
		seen[module] = path
		for node in _top_level_nodes(ast.parse(path.read_text(encoding="utf-8"))):
			if isinstance(node, ast.ImportFrom) and node.level > 0:
				parts = package.split(".")
				base = ".".join(parts[: len(parts) - (node.level - 1)] + ([node.module] if node.module else []))
				stack.append(base)
				stack.extend(f"{base}.{alias.name}" for alias in node.names)
			elif isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "backend":
				stack.append(node.module)
	return frozenset(p.relative_to(_REPO).as_posix() for p in seen.values()) | _EXTRA_FILES | _DATA_FILES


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
	"""Library check for the skeleton. Case answers follow ``live_analysis._analyze_text``; statute answers are the raw ``resolve_legislation_reference`` result (the browser rebuilds its rows from them with the standard code)."""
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
			cases.append({"status": "in_library", "case_id": case.id, "title": case.title, "library_citation": case.citation, "secondary_citation": case.secondary_citation})
		else:
			cases.append({"status": "lookup_failed" if error else "not_found"})
	statutes: list[dict[str, Any]] = []
	cache: dict[str, Any] = {}
	for ref in request.statutes:
		found = _resolve_statute(db, _match(ref), cache)
		document, section = found.document, found.section
		statutes.append(
			{
				"resolution_status": found.resolution_status,
				"instrument_key": found.instrument_key,
				"pinpoint": found.pinpoint,
				"provision_section": found.provision_section,
				"provision_subsection": found.provision_subsection,
				"provision_paragraph": found.provision_paragraph,
				"provision_nested_depth": found.provision_nested_depth,
				"is_range_or_list": found.is_range_or_list,
				"document_title": getattr(document, "title", None),
				"document_url": getattr(document, "source_url", None),
				"section_number": getattr(section, "section_number", None),
				"section_text": getattr(section, "text", None),
			}
		)
	return {"cases": cases, "statutes": statutes, "lookup_error": error}


class PinpointCase(BaseModel):
	case_id: int
	paragraphs: list[int] = Field(max_length=200)


class PinpointRequest(BaseModel):
	"""Which paragraphs of which library cases the pinpoints name: numbers only, no text. ``wanted`` is the capped set to fetch text for; ``pins`` the full pinpoints for the cited-by counts."""

	wanted: dict[int, list[int]] = Field(default_factory=dict, max_length=MAX_PINPOINT_TEXT_CASES)
	pins: list[PinpointCase] = Field(default_factory=list, max_length=MAX_REFERENCES)

	@field_validator("wanted")
	@classmethod
	def _per_case_cap(cls, value: dict[int, list[int]]) -> dict[int, list[int]]:
		if any(len(paragraphs) > MAX_PINPOINT_TEXT_PARAGRAPHS for paragraphs in value.values()):
			raise ValueError("too many paragraphs for one case")
		return value


def _demo_courts() -> tuple[str, ...]:
	# The court column holds a short code or the long name, so use the same label set as the fingerprint store.
	from .case_fingerprint_store import COURT_LABELS

	return tuple(label for labels in COURT_LABELS.values() for label in labels)


def lookup_pinpoints(db: Session, request: PinpointRequest) -> dict[str, Any]:
	"""Stored text of the cited paragraphs and the cited-by counts, as ``_attach_pinpoint_text`` reads them for the standard page."""
	from .live_reader import bracket_paragraph
	from .paragraph_cited_by_db import load_pinpoint_cited_by
	from .reader_service import paragraph_text_from_decision

	from sqlalchemy import func

	from .site_view import is_full_view

	texts: dict[str, str] = {}
	demo = not is_full_view()  # an anonymous demo visitor gets paragraph text and counts for FC, FCA and SCC cases only
	pins = list(request.pins)
	if demo:
		ids = set(request.wanted) | {p.case_id for p in pins}
		allowed = {row[0] for row in db.execute(select(Case.id).where(Case.id.in_(list(ids)), func.upper(Case.court).in_(_demo_courts())))} if ids else set()
		pins = [p for p in pins if p.case_id in allowed]
	else:
		allowed = None
	if request.wanted:
		wanted_ids = [c for c in request.wanted if allowed is None or c in allowed]
		for case_id, full_text in db.execute(select(Case.id, Case.full_text).where(Case.id.in_(wanted_ids))) if wanted_ids else []:
			for paragraph in request.wanted[case_id]:
				text = paragraph_text_from_decision(full_text, paragraph)
				if text:
					texts[f"{case_id}:{paragraph}"] = bracket_paragraph(text, paragraph)
	cited_by: list[dict[str, Any]] = []
	if pins:
		try:
			with db.begin_nested():
				found = load_pinpoint_cited_by(db, {(p.case_id, tuple(p.paragraphs)) for p in pins})
		except Exception:  # noqa: BLE001 - optional stored data; a missing table must not break the page
			found = {}
		cited_by = [{"case_id": case_id, "paragraphs": list(paragraphs), "value": value} for (case_id, paragraphs), value in found.items()]
	return {"texts": texts, "cited_by": cited_by}


def _require_enabled() -> None:
	if not is_enabled():
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


_PRIVACY_NOTE = (
	'<div class="la-privacy" role="note"><strong>Your draft\'s text stays on this computer. The names of cited cases and statutes are sent to look them up.</strong> This page reads the document '
	'here and does the whole analysis in your browser, with the same rules as the standard Live Analysis. What is sent is a '
	'short list of the cases and statutes it found (for example <em>2019 FC 100</em> or <em>IRPA s. 96</em>), then the numbers of cited paragraphs; '
	'never the text, file name, sentences or positions. The exact list is shown under the buttons after each run. A capitalised word just before a case name can be sent with it, '
	'and if the draft names your own matter without a citation, those party names are sent. No AI is used. '
	'<span class="la-private-caveat"><strong>Prototype:</strong> whether this suits protected material is for your organization\'s IT Security and privacy staff to decide. Use public or fictional documents until then.</span></div>'
)
_PATH_DIAGRAM = (
	'<details class="la-path" id="laPathPrivate" open><summary>Where your document goes</summary><div class="lp-body">'
	'<div class="lp-flow">'
	'<div class="lp-step"><b>1. Your browser</b><small>You choose a file or paste text. It stays here.</small></div><span class="lp-arrow" aria-hidden="true">&rarr;</span>'
	'<div class="lp-step"><b>2. Read in your browser</b><small>The text is read and checked on this computer with the same fixed rules as the standard page. The first run downloads about 15 MB of reading code from this site.</small></div><span class="lp-arrow" aria-hidden="true">&rarr;</span>'
	'<div class="lp-step"><b>3. A short list is sent</b><small>Only the names of the cases and statutes found, then the numbers of cited paragraphs. Sent to the site\u2019s server (reached through Cloudflare).</small></div><span class="lp-arrow" aria-hidden="true">&rarr;</span>'
	'<div class="lp-step"><b>4. Library lookup</b><small>The server answers from the public case library. The library is only read, never changed.</small></div><span class="lp-arrow" aria-hidden="true">&rarr;</span>'
	'<div class="lp-step"><b>5. Result built here</b><small>The answers come back and your browser builds the result. The exact list sent is shown under the buttons after each run.</small></div>'
	'</div>'
	'<div class="lp-not"><b>What does not leave your computer</b><ul>'
	'<li>The text of your document, its file name, its sentences and where things sit in it.</li>'
	'<li>Nothing is saved by the site, and no AI is used. Nothing is passed on to any other service (the connection itself is carried by Cloudflare).</li>'
	'</ul></div>'
	'<div class="lp-not"><b>What can still be sent</b><ul>'
	'<li>A capitalised word just before a case name can be sent with the name.</li>'
	'<li>If the draft names your own matter without a citation, those party names are sent.</li>'
	'</ul></div>'
	'<p class="lp-note">Prototype. Use public or made-up documents only.</p>'
	'</div></details>'
)
_ANALYZE_RE = re.compile(r"let response;\s*if\(chosen\)\{.*?open\(await response\.json\(\)\);", re.S)
_SENT_PANEL = '<details id="laSent" class="la-sent" hidden open><summary>What was sent to the server in this run</summary><pre id="laSentBody"></pre></details>'


def private_page_html() -> str:
	"""The standard Live Analysis page with its reading step replaced by the in-browser one.

	Everything else (the reader, markup view, tables, tour) is the standard page. Third-party fonts are removed and the
	decided-issue search, which would send pasted text, is off.
	"""
	html = live_analysis_page_html(issue_matches=False)
	html = re.sub(r"<link[^>]*fonts\.g[^>]*>\n?", "", html)
	html = html.replace("Up to 10 MB.", "Up to 50 MB.")  # the in-browser reader's own limit (readers.js MAX_BYTES)
	html, n = re.subn(r'<div class="la-privacy".*?</div>', lambda _m: _PRIVACY_NOTE + _PATH_DIAGRAM, html, count=1, flags=re.S)
	html, m = _ANALYZE_RE.subn("open(await window.ilitPrivateRead(chosen,text.value));", html, count=1)
	if n != 1 or m != 1:
		raise RuntimeError("private Live Analysis page: the standard page changed shape (privacy note or analyze step not found)")
	html = html.replace('<div class="la-error" id="laError"', _SENT_PANEL + '<div class="la-error" id="laError"', 1)
	html = html.replace("</head>", '<link rel="stylesheet" href="/live-analysis/private/assets/page.css"></head>', 1)
	return html.replace("</body>", '<script type="module" src="/live-analysis/private/assets/private.js"></script></body>', 1)


@router.get("/live-analysis/private", response_class=HTMLResponse, include_in_schema=False)
def browser_live_page() -> Response:
	_require_enabled()
	from .site_view import apply_demo_view_to_live_page

	headers = {**_NO_STORE, "Content-Security-Policy": _PAGE_CSP, "Referrer-Policy": "no-referrer"}
	return HTMLResponse(apply_demo_view_to_live_page(private_page_html()), headers=headers)


@router.get("/live-analysis/private/assets/{name:path}", include_in_schema=False)
def browser_live_asset(name: str) -> Response:
	_require_enabled()
	media = _ASSETS.get(name)
	path = None
	if media is None and _FONT_NAME_RE.fullmatch(name):
		fonts = (_ROOT / "vendor" / "standard_fonts").resolve()
		candidate = (fonts / name[len("vendor/standard_fonts/"):]).resolve()
		# A plain file name only (no slash, backslash or dots at the start); and it must still sit inside the fonts folder.
		if candidate.parent == fonts and candidate.is_file():
			media = "application/octet-stream"  # pdf.js's stock fonts for PDFs that do not embed theirs
			path = candidate
	if media is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
	return FileResponse(path or _ROOT / name, media_type=media, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/live-analysis/private/py/{name:path}", include_in_schema=False)
def browser_live_python(name: str) -> Response:
	_require_enabled()
	if name == "manifest.json":
		return JSONResponse(sorted(python_files()), headers=_NO_STORE)
	if name not in python_files():
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
	return FileResponse(_REPO / name, media_type="text/x-python", headers={"Cache-Control": "no-cache"})


@router.post("/live-analysis/lookup", dependencies=[Depends(_require_enabled)])  # checked before the body, so a bare POST is 404 (not 422) while the flag is off
def browser_live_lookup(body: LookupRequest, db: Session = Depends(get_db)) -> JSONResponse:
	"""Library check for the references the browser found. Receives short strings only; nothing is stored."""
	_require_enabled()
	return JSONResponse(lookup_references(db, body), headers=_NO_STORE)


@router.post("/live-analysis/pinpoints", dependencies=[Depends(_require_enabled)])
def browser_live_pinpoints(body: PinpointRequest, db: Session = Depends(get_db)) -> JSONResponse:
	"""Cited paragraphs of library cases the browser already knows by id. Receives numbers only; nothing is stored."""
	_require_enabled()
	return JSONResponse(lookup_pinpoints(db, body), headers=_NO_STORE)
