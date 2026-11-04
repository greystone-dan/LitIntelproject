# In-browser Live Analysis (prototype)

Status: prototype on a branch (PR 690), off unless `ILIT_BROWSER_LIVE=1`. Not deployed. Page: `/live-analysis/private`.
The existing `/live-analysis` page and all other pages are unchanged.

## Goal
Same findings, same rules, less data leaving the computer. The browser reads the draft and does the analysis; only a skeleton of short data points goes to the server for the library lookup ("option 3", 2 Nov).

## What runs in the browser (`site_assets/browser_live/`)
- Reading the file: paste and `.txt` directly; `.docx` with a small zip reader plus the browser's own inflate; text `.pdf` with pdf.js 4.10.38 (vendored, unmodified, with its stock fonts).
- Analysis: the server's own Python, run unchanged in Pyodide 0.27.7 (vendored, self-hosted) inside a Web Worker. The files are not copied: `/live-analysis/private/py/...` serves `backend/citations.py`, `statutes.py`, `reader_keyword_tags.py` and `citation_pipeline/*.py` straight from `backend/`, so the browser and the server cannot drift. Only the database imports are replaced by empty stand-ins (`engine/engine.py`).
- So the passes are the server's: full citations and statute references first, then short forms and case names anchored to them. Statute references and the reader's keyword tags (forum, statute, issue, analysis, statute section) come from the same code as the server.
- `backend/reader_keyword_tags.py` is new: the tag rules moved out of `reader_service.py` (which now calls it) into a file with no database or web imports. Output checked identical to the old function on 530 tags.

## What the server sees
One request, `POST /live-analysis/lookup`: `{"cases": [{kind, text, normalized}], "statutes": [...]}`, the short text of each distinct reference (at most 2000, each at most 300 characters). No draft text, no file name, no positions, no tags. The server accepts any short string (only size is limited) and answers with library status per reference using the standard lookup code. Nothing stored; response `no-store`. A raw full-case match can begin with words from the sentence before it, so the page sends the extractor's cleaned form for those and never more than 14 words (the real-browser test caught this on its first run).

## What the page tells the user
The text stays on their computer; the exact skeleton sent is shown after every run; prototype; whether it suits protected material is for their IT Security and privacy staff to decide (public or fictional documents until then).

## Guards and tests (`tests/test_browser_live.py`)
- CSP: own site only; `script-src 'self' 'wasm-unsafe-eval'` (needed for the Python runtime), no inline script, no outside URL in the page's own files.
- The browser's Python files are byte-identical to `backend/` (tested).
- Real browser (Node + Playwright + Chromium; skipped where absent, so not in CI): paste, DOCX and PDF with a marker phrase. Asserts the only POST is the skeleton, no request URL or body contains the marker, every request is to this site, and the skeleton equals the server extractor's own result on the same text.
- By hand: the in-browser Python gave identical case and statute results to the server on the 7/7 mock memo and on a 122,000-character memo (520 case, 400 statute references).

## Not done / limits
- Not yet in the browser: paragraph structure and headings, the case-reader markup view, paragraph roles and positions (learned weights), issue matching, pinpoint text and cited-by counts (these need library data; they would be extra skeleton lookups). Today the page shows highlighted text, a reference table and tag list.
- First run downloads about 14 MB (Python runtime) and takes a few seconds; a 122,000-character memo took about 4 s to read in Node.
- Scanned PDFs are not read. PDF line breaks can split a citation (same as on the server).
- A reference list is itself information (which cases a memo relies on); it travels over the site's normal HTTPS connection, through Cloudflare like every other request.
- Not tested: Safari/Firefox, very large files, DOCX with unusual zip layouts (ZIP64, encrypted), the real database lookup (mocked here), phones.
- Repository size: about 17 MB of vendored runtime and PDF code (Pyodide MPL-2.0, pdf.js Apache-2.0).
