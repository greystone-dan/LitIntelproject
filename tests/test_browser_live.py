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
OWN_FILES = ("private.js", "engine-worker.js", "readers.js", "page.css", "engine/engine.py", "engine/skeleton.py")


def fake_lookup(db, request):
	return {
		"cases": [{"status": "in_library", "case_id": 7, "title": "Vavilov", "library_citation": "2019 SCC 65"} if "65" in (r.normalized or r.text) else {"status": "not_found"} for r in request.cases],
		"statutes": [{"resolution_status": "unresolved"} for _ in request.statutes],
		"lookup_error": None,
	}


def fake_pinpoints(db, request):
	return {"texts": {"7:10": "[10] A fake library paragraph.", "7:99": "[99] Another fake paragraph."}, "cited_by": []}


@pytest.fixture
def on(monkeypatch):
	monkeypatch.setenv(browser_live.ENABLED_ENV, "1")
	monkeypatch.setattr(browser_live, "lookup_references", fake_lookup)
	monkeypatch.setattr(browser_live, "lookup_pinpoints", fake_pinpoints)
	app.dependency_overrides[get_db] = lambda: None
	yield TestClient(app)
	app.dependency_overrides.pop(get_db, None)


def test_off_by_default(monkeypatch):
	monkeypatch.delenv(browser_live.ENABLED_ENV, raising=False)
	c = TestClient(app)
	assert c.get("/live-analysis/private").status_code == 404
	assert c.post("/live-analysis/lookup", json={"cases": [{"kind": "neutral", "text": "2019 FC 100"}]}).status_code == 404
	assert c.post("/live-analysis/pinpoints", json={"wanted": {"7": [1]}}).status_code == 404
	assert c.get("/live-analysis/private/py/backend/citations.py").status_code == 404


def test_private_page_is_the_standard_page_reading_locally(on):
	r = on.get("/live-analysis/private")
	assert r.status_code == 200
	csp = r.headers["content-security-policy"]
	assert "connect-src 'self'" in csp and "default-src 'self'" in csp and "wasm-unsafe-eval" in csp
	html = r.text
	assert "fonts.googleapis" not in html and "fonts.gstatic" not in html  # no third-party request at all
	assert "window.ilitPrivateRead" in html and "'/live-analysis/reader'" not in html and "'/live-analysis/reader-text'" not in html
	assert "/live-analysis/issue-matches" not in html  # the decided-issue search would send the pasted text
	assert "Your draft&#x27;s text stays on this computer" in html or "Your draft's text stays on this computer" in html
	assert "The names of cited cases and statutes are sent to look them up" in html
	assert 'id="laPathPrivate"' in html and "What can still be sent" in html and "carried by Cloudflare" in html
	standard = on.get("/live-analysis").text
	assert "'/live-analysis/reader'" in standard  # the standard page is untouched
	for name in OWN_FILES:
		body = Path(browser_live._ROOT, name).read_text()
		assert "http://" not in body and "https://" not in body, name
	for name in ("private.js", "engine-worker.js", "pyodide/pyodide.mjs", "pyodide/pyodide.asm.wasm", "pyodide/python_stdlib.zip", "wheels/soupsieve-2.5-py3-none-any.whl", "vendor/pdf.worker.min.mjs"):
		assert on.get("/live-analysis/private/assets/" + name).status_code == 200, name
	assert on.get("/live-analysis/private/assets/../../backend/main.py").status_code == 404


def test_browser_runs_the_servers_own_files_unchanged(on):
	files = on.get("/live-analysis/private/py/manifest.json").json()
	assert "backend/live_reader.py" in files and "backend/citations.py" in files and "backend/reader_keyword_tags.py" in files
	assert "backend/database.py" not in files and "backend/routes.py" not in files and "backend/main.py" not in files
	for name in files:
		r = on.get("/live-analysis/private/py/" + name)
		assert r.status_code == 200 and r.content == Path(name).read_bytes(), name
	for bad in ("backend/database.py", "backend/main.py", "../.env", "backend/browser_live.py", ".env"):
		assert on.get("/live-analysis/private/py/" + bad).status_code == 404


def test_manifest_names_use_forward_slashes_on_every_system():
	# On the Windows PC that runs the site, str(path) gave "backend\\case_formatter.py": the browser then asked for a
	# name the route did not know and the Live reader stopped with "Could not load" (found on www.ilit.ca, 2026-11-06).
	assert all("\\" not in name for name in browser_live.python_files())
	source = Path(browser_live.__file__).read_text(encoding="utf-8")
	assert ".relative_to(_REPO).as_posix()" in source and "str(p.relative_to(_REPO))" not in source


def test_only_the_two_library_requests_leave_the_page():
	glue = Path(browser_live._ROOT, "private.js").read_text()
	worker = Path(browser_live._ROOT, "engine-worker.js").read_text()
	readers = Path(browser_live._ROOT, "readers.js").read_text()
	assert glue.count("fetch(") == 1 and "post('/live-analysis/lookup'" in glue and "post('/live-analysis/pinpoints'" in glue
	assert "fetch(" not in readers
	assert worker.count("fetch(") == 2 and worker.count("fetch(BASE") == 1 and "postData" not in worker  # only loads this site's files
	for src in (glue, worker, readers):
		assert "XMLHttpRequest" not in src and "sendBeacon" not in src and "WebSocket" not in src


def test_server_takes_any_short_skeleton_and_limits_only_size(on):
	odd = {"cases": [{"kind": "case_name", "text": "Baker v. Canada"}, {"kind": "whatever", "text": "see 2019 FC 100 at para 5"}, {"kind": "neutral", "text": "2019 RPD 5"}], "statutes": [{"kind": "statute", "text": "IRPA s. 96", "normalized": "Immigration and Refugee Protection Act s. 96"}]}
	assert on.post("/live-analysis/lookup", json=odd).status_code == 200
	assert on.post("/live-analysis/lookup", json={}).status_code == 200
	assert on.post("/live-analysis/lookup", json={"cases": [{"kind": "case_name", "text": "x" * 301}]}).status_code == 422
	assert on.post("/live-analysis/lookup", json={"cases": [{"kind": "neutral", "text": "2019 FC 1"}] * 2001}).status_code == 422
	assert on.post("/live-analysis/pinpoints", json={"wanted": {"7": [10, 99]}, "pins": [{"case_id": 7, "paragraphs": [10, 99]}]}).status_code == 200
	assert on.post("/live-analysis/pinpoints", json={"wanted": {"7": ["a paragraph of the draft"]}}).status_code == 422  # numbers only
	assert on.post("/live-analysis/pinpoints", json={"wanted": {"7": list(range(1, 8))}}).status_code == 422  # the server's own cap: 6 paragraphs a case
	assert on.post("/live-analysis/pinpoints", json={"wanted": {str(i): [1] for i in range(1, 14)}}).status_code == 422  # and 12 cases


def test_lookup_skeleton_resolution(monkeypatch):
	"""The real lookup with a stubbed library: other courts are out of scope, found cases come back with their title."""
	from types import SimpleNamespace

	monkeypatch.setattr(browser_live, "_resolve_local_cases", lambda db, m: ({"2019 SCC 65": SimpleNamespace(id=9, title="Vavilov", citation="2019 SCC 65", secondary_citation=None)}, None))
	monkeypatch.setattr(browser_live, "_resolve_statute", lambda db, m, cache: SimpleNamespace(document=None, section=None, resolution_status="unresolved", instrument_key=None, pinpoint=None, provision_section=None, provision_subsection=None, provision_paragraph=None, provision_nested_depth=None, is_range_or_list=False))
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


def test_font_route_serves_only_plain_font_names(on):
	font = sorted(p.name for p in (browser_live._ROOT / "vendor" / "standard_fonts").iterdir() if p.is_file())[0]
	assert on.get(f"/live-analysis/private/assets/vendor/standard_fonts/{font}").status_code == 200
	# Windows treats a backslash as a folder separator, so none of these may reach files outside the fonts folder.
	for bad in (
		"vendor/standard_fonts/..\\..\\..\\.env",
		"vendor/standard_fonts/..%5C..%5C..%5C.env",
		"vendor/standard_fonts/..%5C..%5Cprivate.js",
		"vendor/standard_fonts/../private.js",
		"vendor/standard_fonts/sub\\x",
		"vendor/standard_fonts/.hidden",
		"vendor/standard_fonts/",
	):
		assert on.get(f"/live-analysis/private/assets/{bad}").status_code == 404, bad


@pytest.mark.skipif(not _chromium_ready(), reason="needs node + playwright + chromium (run locally)")
def test_no_draft_text_in_any_network_request_and_same_findings_as_server(tmp_path, monkeypatch):
	from backend.citations import extract_case_citation_matches, extract_statute_reference_matches

	monkeypatch.setenv(browser_live.ENABLED_ENV, "1")
	monkeypatch.setattr(browser_live, "lookup_references", fake_lookup)
	monkeypatch.setattr(browser_live, "lookup_pinpoints", fake_pinpoints)
	first = f"{MARKER} relies on Canada (Minister) v Vavilov, 2019 SCC 65, at paras 10, 99."
	second = "Vavilov, supra, at para 10. See 2020 FC 1 and s. 96 of the IRPA."
	text = first + " " + second
	docx = tmp_path / "d.docx"
	docx.write_bytes(make_docx(text, "Second paragraph " + MARKER))
	pdf = tmp_path / "d.pdf"
	pdf.write_bytes(make_text_pdf(first, second))  # one short line a page, as a real PDF wraps its lines
	mini = FastAPI()  # the page's own routes only: the full app's start-up needs the database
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
		r = subprocess.run(["node", str(Path(__file__).parent / "browser_live" / "e2e.js"), "http://127.0.0.1:8765", str(docx), str(pdf)],
			capture_output=True, text=True, timeout=900, env={**os.environ, "NODE_PATH": _node_path(), "DRAFT": text})
		assert r.returncode == 0, r.stderr
		out = json.loads(r.stdout.strip().splitlines()[-1])
	finally:
		server.should_exit = True
		thread.join(5)
	for kind, data in out.items():
		assert data["error"] == "", (kind, data["error"])
		assert MARKER in data["reader"], kind  # the standard reader view was rebuilt, from the document read here
		posts = [q for q in data["requests"] if q["method"] == "POST"]
		assert [q["url"].rsplit("/", 1)[-1] for q in posts] == ["lookup", "pinpoints"], (kind, [q["url"] for q in posts])
		for q in data["requests"]:
			assert q["url"].startswith("http://127.0.0.1:8765/"), q["url"]  # nothing leaves this site
			assert MARKER not in q["url"] and MARKER not in q["body"], (kind, q["url"])
		lookup = json.loads(posts[0]["body"])
		assert set(lookup) == {"cases", "statutes"}, kind
		for ref in lookup["cases"] + lookup["statutes"]:
			assert set(ref) == {"kind", "text", "normalized"} and len(ref["text"]) <= 300, ref  # no positions, no sentences
		pins = json.loads(posts[1]["body"])
		assert pins["wanted"] == {"7": [10, 99]}, (kind, pins)  # numbers only
	# the skeleton equals what the server's own extractor finds in the same text (paste case)
	import sys

	sys.path.insert(0, str(browser_live._ROOT / "engine"))
	import skeleton  # the same rule file the browser runs

	want_cases = sorted({(m.kind, skeleton.sent_ref(m.kind, m.citation_text, m.normalized_citation)[0]) for m in extract_case_citation_matches(text)})
	want_stat = sorted({(m.kind, skeleton.sent_ref(m.kind, m.citation_text, m.normalized_citation)[0]) for m in extract_statute_reference_matches(text)})
	sent = json.loads([q for q in out["paste"]["requests"] if q["method"] == "POST"][0]["body"])
	assert sorted((r["kind"], r["text"]) for r in sent["cases"]) == want_cases
	assert sorted((r["kind"], r["text"]) for r in sent["statutes"]) == want_stat
	assert want_cases and want_stat


def test_skeleton_rule_drops_words_from_the_sentence_before():
	import sys

	sys.path.insert(0, str(browser_live._ROOT / "engine"))
	import skeleton

	ref = skeleton.sent_ref
	assert ref("case", "SECRETDRAFTWORDS Canada (Minister) v. Vavilov, 2019 SCC 65, at paras. 10", "SECRETDRAFTWORDS Canada (Minister) v. Vavilov, 2019 SCC 65")[0] == "2019 SCC 65"
	assert ref("case_short", "Vavilov, supra", "SECRETDRAFTWORDS Canada (Minister) v. Vavilov, 2019 SCC 65") == ("Vavilov, supra", "2019 SCC 65")
	assert ref("case_name", "the secret client said Baker v. Canada", "the secret client said Baker v. Canada")[0] == "Baker v. Canada"
	assert ref("case_name", "x" * 400 + " Baker v. Canada", "x" * 400 + " Baker v. Canada")[0] == "Baker v. Canada"
	assert ref("neutral", "2020 FC 1", "2020 FC 1") == ("2020 FC 1", "2020 FC 1")
	# a repeated capitalised word that is not part of the anchor's name is not sent
	assert ref("case_short", "Clientname", "Canada (Minister) v. Vavilov, 2019 SCC 65") == ("", "2019 SCC 65")
	# known limit: a capitalised word directly before a party name is indistinguishable from the name
	assert "Clientname" in ref("case_name", "Clientname Smith v. Canada", "Clientname Smith v. Canada")[0]


def test_new_routes_are_load_shed_in_the_live_analysis_bucket_and_closed_in_the_demo(monkeypatch):
	from backend import load_shedding, site_view

	assert load_shedding.classify_route("/live-analysis/lookup", "POST")[1] == "live_analysis"
	assert load_shedding.classify_route("/live-analysis/pinpoints", "POST")[1] == "live_analysis"
	for path in ("/live-analysis/private", "/live-analysis/private/assets/private.js", "/live-analysis/private/py/manifest.json", "/live-analysis/lookup", "/live-analysis/pinpoints"):
		assert not site_view.is_demo_closed(path), path  # open to the demo; each route still answers 404 unless ILIT_BROWSER_LIVE=1
	for path in ("/live-analysis/analyze", "/live-analysis/resolve", "/live-analysis/issue-matches"):
		assert site_view.is_demo_closed(path), path  # the routes that read a whole document on the server stay closed
	assert site_view.claude_may("POST", "/live-analysis/lookup") and site_view.claude_may("POST", "/live-analysis/pinpoints")


def test_browser_reader_stops_very_long_documents_with_a_clear_message():
	js = Path(browser_live._ROOT, "private.js").read_text()
	assert "MAX_CHARS = 500000" in js and "too long for the in-browser reader" in js and "Nothing was sent" in js
	assert "50 * 1024 * 1024" in Path(browser_live._ROOT, "readers.js").read_text()


def _pinpoint_db():
	from pgvector.sqlalchemy import Vector
	from sqlalchemy import create_engine
	from sqlalchemy.ext.compiler import compiles
	from sqlalchemy.orm import Session
	from sqlalchemy.pool import StaticPool

	from datetime import date

	from backend.database import Base, Case

	@compiles(Vector, "sqlite")
	def _vec(_type, _compiler, **_kw):
		return "JSON"

	engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
	Base.metadata.create_all(engine, tables=[Case.__table__])
	session = Session(engine)
	body = "Some header\nREASONS FOR JUDGMENT\n[1] First paragraph text here.\n[2] Second paragraph text.\n[3] Third paragraph.\n"
	for cid, court in ((1, "FC"), (2, "RPD"), (3, "SCC"), (4, "RAD"), (5, "Federal Court"), (6, "Refugee Protection Division")):
		session.add(Case(id=cid, title=f"Case {cid}", citation=f"2020 {court} {cid}", court=court, date=date(2020, 1, 1), full_text=body))
	session.commit()
	return session


def test_demo_visitors_get_pinpoint_text_for_fc_fca_and_scc_only(monkeypatch):
	from backend import site_view

	db = _pinpoint_db()
	request = browser_live.PinpointRequest(wanted={1: [1], 2: [1], 3: [2], 4: [1], 5: [1], 6: [1]}, pins=[])
	monkeypatch.setattr(site_view, "is_full_view", lambda: False)
	demo = browser_live.lookup_pinpoints(db, request)
	assert {k.split(":")[0] for k in demo["texts"]} == {"1", "3", "5"}, demo  # FC, SCC and a long-name "Federal Court" row; RPD, RAD and the long-name RPD row get nothing
	monkeypatch.setattr(site_view, "is_full_view", lambda: True)
	full = browser_live.lookup_pinpoints(db, request)
	assert {k.split(":")[0] for k in full["texts"]} == {"1", "2", "3", "4", "5", "6"}  # the owner's view is unchanged


def test_font_name_rule_rejects_backslash_and_dot_names():
    # The live site runs on Windows, where "\" separates folders; Linux test runs cannot show the walk-out itself, so the rule is checked directly.
    ok = browser_live._FONT_NAME_RE
    assert ok.fullmatch("vendor/standard_fonts/FoxitFixed.pfb")
    for bad in (
        "vendor/standard_fonts/..\\..\\..\\.env",
        "vendor/standard_fonts/sub\\x",
        "vendor/standard_fonts/../x",
        "vendor/standard_fonts/.env",
        "vendor/standard_fonts/a/b",
        "vendor/standard_fonts/",
        "vendor/standard_fonts/x\n",
    ):
        assert not ok.fullmatch(bad), bad


def test_private_page_drop_box_says_50_mb():
    from backend import browser_live

    html = browser_live.private_page_html()
    assert "Up to 50 MB." in html and "Up to 10 MB" not in html
