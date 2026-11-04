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

from tests.test_live_analysis import make_docx, make_text_pdf

MARKER = "SECRETDRAFTWORDS"
FAKE = {"results": {"2019 SCC 65": {"status": "in_library", "case_id": 7, "title": "Vavilov", "library_citation": "2019 SCC 65"}, "2020 FC 1": {"status": "not_found"}}, "lookup_error": None}


@pytest.fixture
def on(monkeypatch):
	monkeypatch.setenv(browser_live.ENABLED_ENV, "1")
	monkeypatch.setattr(browser_live, "lookup_citations", lambda db, c: {"results": {x: FAKE["results"].get(x, {"status": "not_found"}) for x in c}, "lookup_error": None})
	app.dependency_overrides[get_db] = lambda: None
	yield TestClient(app)
	app.dependency_overrides.pop(get_db, None)


def test_off_by_default(monkeypatch):
	monkeypatch.delenv(browser_live.ENABLED_ENV, raising=False)
	c = TestClient(app)
	assert c.get("/live-analysis/private").status_code == 404
	assert c.post("/live-analysis/lookup", json={"citations": ["2019 FC 100"]}).status_code == 404


def test_page_only_talks_to_this_site(on):
	r = on.get("/live-analysis/private")
	assert r.status_code == 200
	csp = r.headers["content-security-policy"]
	assert "connect-src 'self'" in csp and "default-src 'none'" in csp
	text = r.text
	assert "http://" not in text and "https://" not in text
	for name in ("app.js", "citations.js", "readers.js", "page.css"):
		body = Path(browser_live._ROOT, name).read_text()
		assert "http://" not in body and "https://" not in body, name
	assert on.get("/live-analysis/private/assets/app.js").status_code == 200
	assert on.get("/live-analysis/private/assets/vendor/pdf.worker.min.mjs").status_code == 200
	assert on.get("/live-analysis/private/assets/../../backend/main.py").status_code == 404


def test_app_makes_only_the_lookup_request():
	src = Path(browser_live._ROOT, "app.js").read_text() + Path(browser_live._ROOT, "readers.js").read_text()
	assert src.count("fetch(") == 1 and "fetch('/live-analysis/lookup'" in src
	assert "XMLHttpRequest" not in src and "sendBeacon" not in src and "WebSocket" not in src


@pytest.mark.parametrize("bad", [MARKER + " 2019 FC 100", "2019 FC 100 and more text", "2019 RPD 100", "2019 RAD 5", "see 2019 FC 100", ""])
def test_server_refuses_anything_but_a_bare_citation(on, bad):
	assert on.post("/live-analysis/lookup", json={"citations": [bad]}).status_code == 422


def test_server_refuses_a_draft_sent_as_text(on):
	assert on.post("/live-analysis/lookup", json={"text": MARKER}).status_code == 422
	assert on.post("/live-analysis/lookup", json={"citations": []}).status_code == 422
	assert on.post("/live-analysis/lookup", json={"citations": ["2019 FC %d" % i for i in range(1, 400)]}).status_code == 422


def test_server_accepts_citations(on):
	r = on.post("/live-analysis/lookup", json={"citations": ["2019 SCC 65", "2020 FC 1"]})
	assert r.status_code == 200 and r.json()["results"]["2019 SCC 65"]["status"] == "in_library"


def test_standard_live_analysis_page_is_untouched(on):
	assert on.get("/live-analysis").status_code == 200


def _chromium_ready():
	return shutil.which("node") and subprocess.run(["node", "-e", "require('playwright')"], capture_output=True, env={**os.environ, "NODE_PATH": _node_path()}).returncode == 0


def _node_path():
	r = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True)
	return r.stdout.strip() if r.returncode == 0 else ""


@pytest.mark.skipif(not _chromium_ready(), reason="needs node + playwright + chromium (run locally)")
def test_no_draft_text_in_any_network_request(tmp_path, monkeypatch):
	monkeypatch.setenv(browser_live.ENABLED_ENV, "1")
	monkeypatch.setattr(browser_live, "lookup_citations", lambda db, c: {"results": {x: FAKE["results"].get(x, {"status": "not_found"}) for x in c}, "lookup_error": None})
	text = f"{MARKER} The Applicant relies on Vavilov, 2019 SCC 65 and 2020 FC 1."
	docx = tmp_path / "d.docx"
	docx.write_bytes(make_docx(text, "Second paragraph " + MARKER))
	pdf = tmp_path / "d.pdf"
	pdf.write_bytes(make_text_pdf(text, "page two"))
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
			capture_output=True, text=True, timeout=240, env={**os.environ, "NODE_PATH": _node_path()})
		assert r.returncode == 0, r.stderr
		out = json.loads(r.stdout.strip().splitlines()[-1])
	finally:
		server.should_exit = True
		thread.join(5)
	for kind, data in out.items():
		assert data["error"] == "", (kind, data["error"])
		assert MARKER in data["doc"], kind  # the browser did read the text
		assert "2019 SCC 65" in data["sent"], kind
		posts = [q for q in data["requests"] if q["method"] == "POST"]
		assert len(posts) == 1 and posts[0]["url"].endswith("/live-analysis/lookup"), (kind, posts)
		assert json.loads(posts[0]["body"]) == {"citations": ["2019 SCC 65", "2020 FC 1"]}, kind
		for q in data["requests"]:
			assert q["url"].startswith("http://127.0.0.1:8765/"), q["url"]  # nothing leaves this site
			assert MARKER not in q["url"] and MARKER not in q["body"], (kind, q["url"])
