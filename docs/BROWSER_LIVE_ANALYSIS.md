# In-browser Live Analysis (prototype)

Status: prototype on a branch, off unless `ILIT_BROWSER_LIVE=1`. Not deployed. Page: `/live-analysis/private`.
The existing `/live-analysis` page and all other pages are unchanged.

## Goal
The draft never leaves the user's computer. The browser reads it and finds the citations; only short citation strings go to the server for the library lookup ("option 3", 2 Nov).

## What runs in the browser (`site_assets/browser_live/`)
- Paste, `.txt`: read directly.
- `.docx`: a ~50-line zip reader plus the browser's own `DecompressionStream`, then `DOMParser` on `word/document.xml`. No library.
- `.pdf` (text PDFs only, no OCR): pdf.js 4.10.38 legacy build, unmodified, vendored under `vendor/` and served by this site. Document bytes go straight into pdf.js memory; the worker is ours, not a CDN.
- Citation finder (`citations.js`): neutral citations of FC, FCA, SCC only (English and French court codes), e.g. `2019 FC 100`.

## What the server sees
One request, `POST /live-analysis/lookup`, body `{"citations": ["2019 SCC 65", ...]}` (at most 300). The request model rejects anything that is not exactly `YYYY (FC|FCA|SCC) N`, so a pasted sentence, a file name or an RPD/RAD citation gets a 422 and is never looked up. The lookup reuses `_resolve_local_cases` from the standard Live Analysis. No draft text, no file name, no surrounding words. Nothing stored; response is `no-store`.

## What the page tells the user
That the text stays on their computer, that the exact list sent is shown after every run ("What was sent to the server"), that it is a prototype, and that whether it is acceptable for protected material is for their IT Security and privacy staff to decide (use public or fictional documents until then).

## Guards
- CSP on the page: `default-src 'none'; script-src 'self'; connect-src 'self'; worker-src 'self'` plus no inline script. No third-party script, font or image.
- Tests (`tests/test_browser_live.py`): flag off gives 404; page and scripts contain no outside URL; the code has exactly one `fetch`; the server refuses non-citation input; and, when Node + Playwright + Chromium are present, a real-browser test pastes, uploads a DOCX and uploads a PDF carrying a marker phrase and asserts that the only POST is the citation list and that no request URL or body contains the marker (CI skips this one; run it on a dev machine).

## Not done / limits
- Finds fewer citations than the standard page: no case names alone, no statute references, no short forms. No reader view, paragraph roles or issue matching.
- Scanned PDFs are not read. PDF text order is pdf.js's.
- A citation list is itself information (which cases a memo relies on); it is sent over the site's normal HTTPS connection, which passes through Cloudflare like every other request.
- Not tested: Safari/Firefox, very large files, DOCX with unusual zip layouts (ZIP64, encrypted).
- pdf.js adds ~1.8 MB to the repository (vendored, Apache-2.0).
- Real-database lookup untested here (cloud session has no database); the lookup function is the standard one, mocked in tests.
- 422 responses from FastAPI echo the rejected input back to the sender only; nothing logs request bodies, but this is unverified for the deployed logging setup.
