"""The "Go to paragraph" buttons in the reader's left panel scroll to the paragraph, whichever paragraph it is.

On 2026-12-29 the buttons only flashed the paragraph on the live site, because they went through a function that knows
only the five most cited paragraphs. The page here is the real one; the decision and the numbers are made up."""
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

from backend.case_formatter import format_decision
from backend.pages.data_explorer import data_explorer_page_html

PAGES = Path(__file__).resolve().parents[1] / "backend" / "pages"


def _node_path():
    if not shutil.which("npm"):
        return ""
    r = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def _chromium_ready():
    return bool(shutil.which("node")) and subprocess.run(
        ["node", "-e", "process.exit(require('fs').existsSync(require('playwright').chromium.executablePath())?0:1)"],
        capture_output=True, env={**os.environ, "NODE_PATH": _node_path()},
    ).returncode == 0


def test_go_to_paragraph_does_not_use_the_five_most_cited_list():
    js = (PAGES / "reader_v6.js").read_text(encoding="utf-8")
    body = js[js.index("function goPara(n){"):js.index("async function fillIntel(")]
    assert "jumpToReaderParagraph(" not in body and "scrollIntoView(" in body and "flash(el)" in body


def _app():
    text = "Reasons\n\n" + "\n\n".join(f"[{n}] " + f"Made-up sentence {n} for the test. " * 12 for n in range(1, 81))
    case = {"id": 7, "title": "Example v. Canada (Citizenship and Immigration)", "citation": "2020 FC 7", "court": "FC",
            "date": "2020-01-07", "judge": "", "full_text": text}
    # No paragraph carries a citation count, as for the case where the fault was found.
    reader = {"case": case, "format_blocks": format_decision(text, {}), "structure_outline": [], "opinion_parts": [],
              "extracted_summary": [], "sources": [], "chunks": [], "citations": [], "tags": [], "extracted_metadata": [],
              "metrics": {"case_id": 7, "in_degree": 9}}
    usage = {"available": True, "citing_cases": 9, "with_paragraph": 9, "with_paragraph_pct": 100, "distinct_paragraphs": 1,
             "paragraphs": [{"number": 45, "cases": 9, "pct": 100, "recent_cases": 0, "recent_pct": 0, "excerpt": "", "sections": []}]}
    sides = {"issues": [{"name": "Example issue", "individual": 3, "government": 2, "url": "/cases-by-side",
                         "paragraphs": [{"number": 5, "decisions": 1}, {"number": 60, "decisions": 2}]}]}
    answers = {
        "/analytics/search/cases/7": {"case": case, "citations": [], "citation_metrics": {"citation_mentions": 0}},
        "/cases/7/reader-data": reader,
        "/api/citation-intelligence/7/overview": {"unique_citing_cases": 9, "total_occurrences": 9, "avg_mentions_per_case": 1},
        "/api/citation-intelligence/7/usage": usage,
        "/api/cases-by-side/case/7": sides,
    }
    app = FastAPI()

    @app.get("/data-explorer", response_class=HTMLResponse)
    def page():
        return data_explorer_page_html()

    @app.api_route("/{path:path}", methods=["GET", "POST"])
    def rest(request: Request):
        found = answers.get(request.url.path)
        return JSONResponse(found if found is not None else {}, status_code=200 if found is not None else 404)

    return app


@pytest.mark.skipif(not _chromium_ready(), reason="needs node + playwright + chromium (run locally)")
def test_go_to_paragraph_scrolls_there_in_a_browser():
    server = uvicorn.Server(uvicorn.Config(_app(), host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        r = subprocess.run(["node", str(Path(__file__).parent / "reader_go_to_paragraph.js"), f"http://127.0.0.1:{port}"],
                           capture_output=True, text=True, timeout=120, env={**os.environ, "NODE_PATH": _node_path()})
    finally:
        server.should_exit = True
        thread.join(5)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for name, seen in out.items():
        assert not seen["before"]["shown"], (name, seen)  # it was off the screen before the press
        assert seen["after"]["shown"], (name, seen)
