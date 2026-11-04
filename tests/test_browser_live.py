"""In-browser Live Analysis: the server must never receive draft text (prototype, ILIT_BROWSER_LIVE=1)."""
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import browser_live
from backend.database import get_db
from backend.main import app

import importlib.util

_spec = importlib.util.spec_from_file_location("_live_analysis_helpers", Path(__file__).with_name("test_live_analysis.py"))
_helpers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_helpers)  # reuse that file's DOCX/PDF builders without relying on how pytest sets up packages
make_docx, make_text_pdf = _helpers.make_docx, _helpers.make_text_pdf

MARKER = "SECRETDRAFTWORDS"
OWN_FILES = ("app.js", "engine-worker.js", "readers.js", "page.css", "index.html", "engine/engine.py")


def fake_lookup(db, request):
	return {
		"cases": [{"status": "in_library", "case_id": 7, "title": "Vavilov"} if "65" in (r.normalized or r.text) else {"status": "not_found"} for r in request.cases],
		"statutes": [{"resolution_status": "resolved_section", "authority_document_title": "IRPA"} for _ in request.statutes],
		"lookup_error": None,
	}


@pytest.fixture
def on(monkeypatch):
	monkeypatch.setenv(browser_live.ENABLED_ENV, "1")
	monkeypatch.setattr(browser_live, "lookup_references", fake_lookup)
	app.dependency_overrides[get_db] = lambda: None
	yield TestClient(app)
	app.dependency_overrides.pop(get_db, None)


def test_off_by_default(monkeypatch):
	monkeypatch.delenv(browser_live.ENABLED_ENV, raising=False)
	c = TestClient(app)
	assert c.get("/live-analysis/private").status_code == 404
	assert c.post("/live-analysis/lookup", json={"cases": [{"kind": "neutral", "text": "2019 FC 100"}]}).status_code == 404
	assert c.get("/live-analysis/private/py/backend/citations.py").status_code == 404


def test_page_only_talks_to_this_site(on):
	r = on.get("/live-analysis/private")
	assert r.status_code == 200
	csp = r.headers["content-security-policy"]
	assert "connect-src 'self'" in csp and "default-src 'none'" in csp and "script-src 'self' 'wasm-unsafe-eval'" in csp
	for name in OWN_FILES:
		body = Path(browser_live._ROOT, name).read_text()
		assert "http://" not in body and "https://" not in body, name
	for name in ("app.js", "engine-worker.js", "pyodide/pyodide.mjs", "pyodide/pyodide.asm.wasm", "pyodide/python_stdlib.zip", "pyodide/pyodide-lock.json", "vendor/pdf.worker.min.mjs"):
		assert on.get("/live-analysis/private/assets/" + name).status_code == 200, name
	assert on.get("/live-analysis/private/assets/../../backend/main.py").status_code == 404


def test_browser_runs_the_servers_own_files_unchanged(on):
	for name in browser_live._PY_FILES:
		r = on.get("/live-analysis/private/py/" + name)
		assert r.status_code == 200 and r.content == Path(name).read_bytes(), name
	for bad in ("backend/database.py", "backend/main.py", "../.env", "backend/browser_live.py"):
		assert on.get("/live-analysis/private/py/" + bad).status_code == 404


def test_only_the_lookup_request_leaves_the_page():
	app_js = Path(browser_live._ROOT, "app.js").read_text()
	worker = Path(browser_live._ROOT, "engine-worker.js").read_text()
	readers = Path(browser_live._ROOT, "readers.js").read_text()
	assert app_js.count("fetch(") == 1 and "fetch('/live-analysis/lookup'" in app_js
	assert "fetch(" not in readers
	# the worker only loads files from this site, and never sends the document anywhere
	assert worker.count("fetch(") == 2 and worker.count("fetch(BASE") == 2 and "postData" not in worker
	for src in (app_js, worker, readers):
		assert "XMLHttpRequest" not in src and "sendBeacon" not in src and "WebSocket" not in src


def test_server_takes_any_short_skeleton_and_limits_only_size(on):
	odd = {"cases": [{"kind": "case_name", "text": "Baker v. Canada"}, {"kind": "whatever", "text": "see 2019 FC 100 at para 5"}, {"kind": "neutral", "text": "2019 RPD 5"}], "statutes": [{"kind": "statute", "text": "IRPA s. 96", "normalized": "Immigration and Refugee Protection Act s. 96"}]}
	assert on.post("/live-analysis/lookup", json=odd).status_code == 200
	assert on.post("/live-analysis/lookup", json={}).status_code == 200
	assert on.post("/live-analysis/lookup", json={"cases": [{"kind": "case_name", "text": "x" * 301}]}).status_code == 422
	assert on.post("/live-analysis/lookup", json={"cases": [{"kind": "neutral", "text": "2019 FC 1"}] * 2001}).status_code == 422


def test_lookup_skeleton_resolution(monkeypatch):
	"""The real lookup with a stubbed library: other courts are out of scope, found cases come back with their title."""
	from types import SimpleNamespace

	monkeypatch.setattr(browser_live, "_resolve_local_cases", lambda db, m: ({"2019 SCC 65": SimpleNamespace(id=9, title="Vavilov", citation="2019 SCC 65")}, None))
	monkeypatch.setattr(browser_live, "_resolve_statute", lambda db, m, cache: SimpleNamespace(document=None, section=None, resolution_status="unresolved", instrument_key=None, pinpoint=None))
	out = browser_live.lookup_references(None, browser_live.LookupRequest(
		cases=[{"kind": "neutral", "text": "2019 SCC 65", "normalized": "2019 SCC 65"}, {"kind": "neutral", "text": "2019 RPD 5", "normalized": "2019 RPD 5"}, {"kind": "neutral", "text": "2020 FC 9", "normalized": "2020 FC 9"}],
		statutes=[{"kind": "statute", "text": "IRPA s. 96", "normalized": "Immigration and Refugee Protection Act s. 96"}]))
	assert [c["status"] for c in out["cases"]] == ["in_library", "out_of_scope", "not_found"]
	assert out["cases"][0]["title"] == "Vavilov" and out["statutes"][0]["resolution_status"] == "unresolved"


def test_keyword_tags_module_is_pure_and_used_by_the_reader():
	src = Path("backend/reader_keyword_tags.py").read_text()
	assert "sqlalchemy" not in src and "fastapi" not in src and "from ." not in src
	from backend.reader_keyword_tags import keyword_tags

	tags = keyword_tags("The Federal Court considered procedural fairness under section 96 of the IRPA.")
	assert {"forum", "issue", "statute", "statute_section"} <= {t["category"] for t in tags}


def _chromium_ready():
	return bool(shutil.which("node")) and subprocess.run(["node", "-e", "require('playwright')"], capture_output=True, env={**os.environ, "NODE_PATH": _node_path()}).returncode == 0


def _node_path():
	if not shutil.which("npm"):
		return ""
	r = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True)
	return r.stdout.strip() if r.returncode == 0 else ""


@pytest.mark.skipif(not _chromium_ready(), reason="needs node + playwright + chromium (run locally)")
def test_no_draft_text_in_any_network_request_and_same_findings_as_server(tmp_path, monkeypatch):
	from backend.citations import extract_case_citation_matches, extract_statute_reference_matches

	monkeypatch.setenv(browser_live.ENABLED_ENV, "1")
	monkeypatch.setattr(browser_live, "lookup_references", fake_lookup)
	first = f"{MARKER} Applicant relies on Canada (Minister) v Vavilov, 2019 SCC 65 and 2020 FC 1."
	second = "Vavilov, supra, at para 10 applies. See section 96 of the IRPA and s. 25(1) of the IRPA."
	text = first + " " + second
	docx = tmp_path / "d.docx"
	docx.write_bytes(make_docx(text, "Second paragraph " + MARKER))
	pdf = tmp_path / "d.pdf"
	pdf.write_bytes(make_text_pdf(first, second))  # one short line a page, as a real PDF wraps its lines
	mini = FastAPI()  # just this feature's routes: the full app's start-up needs the database
	mini.include_router(browser_live.router)
	mini.dependency_overrides[get_db] = lambda: None
	server = uvicorn.Server(uvicorn.Config(mini, host="127.0.0.1", port=8765, log_level="warning"))
	thread = threading.Thread(target=server.run, daemon=True)
	thread.start()
	for _ in range(50):
		if server.started:
			break
		time.sleep(0.1)
	try:
		r = subprocess.run(["node", str(Path(__file__).parent / "browser_live" / "e2e.js"), "http://127.0.0.1:8765", str(docx), str(pdf), MARKER],
			capture_output=True, text=True, timeout=600, env={**os.environ, "NODE_PATH": _node_path(), "DRAFT": text})
		assert r.returncode == 0, r.stderr
		out = json.loads(r.stdout.strip().splitlines()[-1])
	finally:
		server.should_exit = True
		thread.join(5)
	for kind, data in out.items():
		assert data["error"] == "", (kind, data["error"])
		assert MARKER in data["doc"], kind  # the browser did read the text
		posts = [q for q in data["requests"] if q["method"] == "POST"]
		assert len(posts) == 1 and posts[0]["url"].endswith("/live-analysis/lookup"), (kind, posts)
		sent = json.loads(posts[0]["body"])
		assert set(sent) == {"cases", "statutes"}, kind
		for ref in sent["cases"] + sent["statutes"]:
			assert set(ref) == {"kind", "text", "normalized"} and len(ref["text"]) <= 300, ref  # no positions, no sentences
		for q in data["requests"]:
			assert q["url"].startswith("http://127.0.0.1:8765/"), q["url"]  # nothing leaves this site
			assert MARKER not in q["url"] and MARKER not in q["body"], (kind, q["url"])
	# same findings as the server's own extractor, from the browser's run (paste case: the text is exactly `text`)
	# (a full case reference is sent as the extractor's own cleaned form, so it carries no words from the sentence before it)
	sent_form = lambda m: m.normalized_citation if m.kind in ("case", "case_name") and m.normalized_citation else m.citation_text
	want_cases = sorted({(m.kind, sent_form(m)) for m in extract_case_citation_matches(text)})
	want_stat = sorted({(m.kind, m.citation_text) for m in extract_statute_reference_matches(text)})
	sent = json.loads([q for q in out["paste"]["requests"] if q["method"] == "POST"][0]["body"])
	assert sorted((r["kind"], r["text"]) for r in sent["cases"]) == want_cases
	assert sorted((r["kind"], r["text"]) for r in sent["statutes"]) == want_stat
	assert want_cases and want_stat
