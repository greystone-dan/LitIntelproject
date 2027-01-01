# Security

iLit is a read-only reference library of public Canadian court decisions (Federal Court, Federal Court of Appeal,
Supreme Court of Canada). It is currently a proof of concept run by one person, not a production service.

## Reporting a problem

Tell the project owner directly (the owner of this repository). Please do not post details in a public place. There is
no bounty. The first reply should come within a few working days.

## What is in this repository

- Source code, tests, database migrations and documentation.
- No secrets: keys, passwords, tunnel credentials and database dumps are kept out of git (`.env`, `.cloudflared/` and
  dumps are in `.gitignore`). A pattern scan of the files and of the file names in history found none on 10 Nov 2026.
- The repository is public (since 8 Dec 2026). Site settings and the home address list stay on the site's computer.

## How the site protects itself

- Visitors get a limited demo view; routes that change data, and unfinished tools, answer "not found" for them.
- The full view needs a sign-in code that only the owner holds (stored as a salted hash, with a limit on wrong tries).
- Nothing a visitor types is sent to an AI service. The application does not save uploaded documents. In the Live reader
  the document is read in the browser; other upload tools post the file to the server and analyse it in memory
  (temporary handling by the web server is not established; see `docs/government-readiness/data-flow.md`).
- Documents on hosting readiness: [docs/government-readiness/](docs/government-readiness/).

## Hardening of 1 Jan 2027

- Every request first passes `backend/request_guard.py`: a malformed `Host` header or path is refused (it could make the
  sign-in check read a different path from the one served), and request bodies are capped (16 KB on sign-in forms, the
  upload limit elsewhere).
- Static files refuse backslash, colon and NUL paths, which on Windows could make the site contact another computer.
- In the research demo, Live analysis and FC Activity are closed at the server, not only hidden from the menu.
- The owner PIN has a second brake: past 100 wrong PINs in an hour from all addresses together, only the home network may
  try for the rest of that hour.

## Known open items (stated, not hidden)

As of 14 Nov 2026, from an internal code review written with AI help (not an outside security test):

- Protection of write routes is a closed list, not default-deny.
- Some libraries are pinned to old versions and have published advisories; an upgrade is planned.
- Security headers and the heavy-request limiter are switched on by private settings, not by default.
- Fonts and the icon script are served by the site itself (since 2026-11-14); visitors' browsers contact no other service for page assets.
- Some heavy pages have no per-visitor rate limit; request size limits are partial.
- No scheduled off-machine backup and no restore test yet. One workstation, no redundancy.
- No outside penetration test and no load test.
