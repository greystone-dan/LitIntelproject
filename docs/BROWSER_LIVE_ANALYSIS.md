# In-browser Live Analysis (prototype)

Status: prototype on a branch (PR 690), off unless `ILIT_BROWSER_LIVE=1`. Not deployed. Page: `/live-analysis/private`.
The standard `/live-analysis` page and every other page are unchanged.

## Goal
Same findings and same functionality as the standard Live Analysis, with less data leaving the computer. The browser reads the draft and does the whole analysis; the server is asked only about a skeleton of short data points.

## What the user sees
The standard Live Analysis page (same reader, markup view, authority table, tags, outline) with two changes: its reading step runs in the browser, and its privacy note says so. Third-party fonts and the decided-issue search (which sends pasted text) are removed from this page. After each run the page shows exactly what was sent.

## What runs in the browser (`site_assets/browser_live/`)
- Reading the file: paste and `.txt` directly; `.docx` with a small zip reader plus the browser's own inflate; text `.pdf` with pdf.js 4.10.38 (vendored, unmodified, with its stock fonts).
- Analysis: the server's own `backend.live_reader.build_live_reader_payload` and everything it imports from this project (about 50 files: citations, statutes, citation refinement, case structure and outline, decision details, keyword tags), run unchanged in Pyodide 0.27.7 (vendored) inside a Web Worker. Files are served straight from `backend/` (`/live-analysis/private/py/manifest.json` lists them, worked out from the imports, so it cannot fall behind). `bs4` and `soupsieve` 4.12.3/2.5 are vendored wheels (the decision-metadata code needs them).
- Only what needs the library is replaced, by answers the server gave: case lookup, statute lookup, and cited-paragraph text and counts (`engine/engine.py`). Not in the browser yet: the experimental paragraph-role labels (`position_tags`).
- Refactors in server code to make this possible, each checked identical to before: keyword-tag rules moved to `reader_keyword_tags.py`; pinpoint fields to `pinpoint_fields.py`; `live_reader._attach_pinpoint_text` split into pure collect/apply steps plus the database read.

## What the server sees
1. `POST /live-analysis/lookup`: the skeleton, `{"cases": [{kind, text, normalized}], "statutes": [...]}`, one entry per distinct reference (at most 2000, each at most 300 characters). Rules in `engine/skeleton.py`: a full case reference is sent as its neutral/SCR citation only, or if it has none, as the party names around "v." (capitalised words and name connectors, at most 6 a side). Short forms send the short name only if it is made of words of the anchor's name. Statutes send their short text.
2. `POST /live-analysis/pinpoints`: library case ids (from step 1's answer) and paragraph numbers, to get the cited paragraphs' text and cited-by counts. Numbers only.
No draft text, file name, positions or tags. The server accepts any short string (only size is limited); nothing is stored; responses are `no-store`.

## Guards and tests (`tests/test_browser_live.py`)
- CSP: `connect-src 'self'` (any request to another site is blocked by the browser), no third-party font or script. The standard page needs inline scripts, so `script-src` allows them.
- The browser's Python files are byte-identical to `backend/` (tested), and the list excludes the database, routes and main.
- Real browser (Node + Playwright + Chromium; skipped where absent, so not in CI): paste, DOCX and PDF with a marker phrase. Asserts the only POSTs are lookup and pinpoints, no request URL or body holds the marker, every request is to this site, the skeleton equals what the server's own extractor finds in the same text, the pinpoint request is numbers only, and the standard reader opens with the document in it. It caught two leaks while being written (see limits).
- By hand: the in-browser payload (outline, formatted blocks, tags, citations, summary) equals the server's on the mock memo, and citation/statute results were identical on a 122,000-character memo (520 and 400 references).

## Limits and not done
- Known limit: the extractor can take a capitalised word right before a party name as part of the name ("Clientname Smith v. Canada"), and that word would be sent. Words before a lowercase word are dropped. This cannot be fixed by a rule without losing real names; the skeleton is shown to the user after each run for that reason.
- Not in the browser: experimental paragraph-role labels; the decided-issue search (sends text, so off here).
- First run downloads about 15 MB (Python runtime) and takes a few seconds; a 122,000-character memo took about 4 s in Node.
- DOCX: tables are read too (the server's python-docx skips them). PDF: scanned PDFs are not read; line breaks can split a citation (same as on the server).
- A reference list is itself information (which cases a memo relies on); it travels over the site's normal HTTPS connection, through Cloudflare like every other request.
- Not tested: Safari/Firefox, very large files, DOCX with unusual zip layouts, the real database lookups (mocked here), phones, the demo view.
- Repository size: about 17 MB of vendored runtime and PDF code (Pyodide MPL-2.0, pdf.js Apache-2.0, bs4 MIT, soupsieve MIT).
