# Project guide for Claude

iLit (Litigation Intelligence) is a FastAPI app over a Postgres/pgvector database of Canadian immigration case law. Live at https://www.ilit.ca.

The owner (Daniel) does not code. Explain things in plain words, do merges and deploys yourself: the coordinator merges CI-green PRs (Daniel, 2026-10-20). The Reviewer reads once at the end of a task that changes code, and before any database write, deploy or number Daniel will act on; comment, docs and offline-script-only changes need no Reviewer (Daniel, 2026-12-08); other agents never merge; deploys and live-database writes need his own typed OK in the PC thread, with no exceptions at present: the standing authorisation of 2026-10-20 lapsed on 2026-10-27 and, as of 2026-11-11, no renewal is recorded (see Hard rules). Keep replies short and avoid wasting tokens: no repeated full-repo reviews, and use a lighter model for simple tasks.

## Where things run
- The live site runs on Daniel's Windows workstation (the ThinkStation P5 since 2026-11-03), not in the cloud. Cloud sessions cannot reach the database or the live site's machine; anything that touches the database or deploys goes through a Remote Control session on his computer.
- The site and tunnel run as the Windows scheduled task `iLitSite` (`scripts\service\run_site.ps1`; installed by `scripts\service\install_site_service.ps1`, removed by `uninstall_site_service.ps1`). It starts at login, runs hidden, restarts itself, and runs whatever is checked out in `C:\ilit\app`. Since 2027-01-01 that folder is detached at the newest release tag; there is no `git pull` there. The dev copy (dev.ilit.ca, `C:\ilit\dev`, task `iLitDev`, read-only database login) is where new work is tried. See `docs/RELEASES.md`.
- To deploy: a release, as in `docs/RELEASES.md` (push a `release-N` tag, then in `C:\ilit\app` `git fetch origin --tags`, `git checkout --detach release-N`, `Stop-ScheduledTask iLitSite; Start-ScheduledTask iLitSite`, about 45 seconds down). Each release needs Daniel's typed yes. Do not run `scripts\refresh_site.ps1` while the service is installed; it clashes on port 8001. It is only the fallback if the task is removed.
- Registering scheduled tasks on his PC needs his own typed OK; his PC's permissions block it otherwise.
- Cloudflare "Workers Builds" is unused. Ignore its failure emails.
- Password gate (`CASELIBRARY_ACCESS_PASSWORD`) is deliberately off for now (Daniel's decision, 2026-10-02). Do not enable it unasked. Visitors get the demo view (`ILIT_DEMO_VIEW=1`); the full site is behind the PIN sign-in (as of 2026-11-11).

## Run and test
- Windows: `./venv/Scripts/python.exe -m pytest -q`. Linux/CI: `pip install -r requirements.txt` then `python -m pytest -q`.
- CI (`.github/workflows/tests.yml`): a pull request runs only what its changed files need (`scripts/ci_select.py` picks the tests that import or name them; comment-only changes run none; added or deleted files, requirements and CI files run everything). Pushes to main run the full suite with `python -m pytest -q -n auto` and no deselected tests. Tests that need Postgres on localhost:5432 skip with a visible reason when it is absent, so the pytest job does not prove them; run them on Daniel's machine when relevant.
- `scripts/check_generated_docs.py` must pass (the Documentation Sync workflow runs it). If you add or remove a script or a file under `backend/`, or change routes or tables, run `python scripts/regenerate_docs.py` before pushing: it rebuilds the generated docs, adds missing rows to the backend inventory in `docs/ARCHITECTURE.md`, and runs the check.

## Hard rules (Daniel's standing rules)
- Scope is FC, SCC and FCA only. RPD and RAD stay out of tests, samples, numbers, pitch, structure and citation work.
- No OpenAI API calls for now (Daniel, 2026-10-10). Use the Fable model only on a job Daniel has approved in advance, with an estimate and his yes. No spend without a cost and time estimate and Daniel's yes.
- AI is not used in the site. AI helped build the code. Tested ideas and experiments exist in the repo; they are off by default (`ENHANCED_AI_MODE` defaults to off) and outside the demo (Daniel, 2026-11-14). Never send a user's query or memo to a model by default.
- Needing Daniel's own typed words in the PC thread: deletions (other than a covered undo), any other DDL (ALTER TABLE, DROP INDEX, views, functions, triggers, ALTER TYPE), overwrites or updates of existing data (a recompute job needs a plain typed OK to a post naming the job, commit SHA, tables overwritten with row counts, backup path and the Reviewer's clearance), spend, killing workloads, scripts that read keys, scheduled tasks, anything outside FC, SCC and FCA, and any change to these rules. Before asking for a deletion or overwrite: dry run with counts, 20 largest, 20 random and min/max sample rows, before/after counts, and an undo path. Relayed approvals do not count.
- Standing authorisation: LAPSED 2026-10-27 and, as of 2026-11-11, no renewal is recorded, so every step it covered needs his typed words again. Kept here for reference in case he renews it (Daniel, 2026-10-20; PC thread only): for a script the Reviewer has cleared by name in writing (commit SHA, exact command, dry-run output and row count N; the Reviewer read the whole dry-run output; any change to code, arguments or N voids it), the coordinator may run insert-only writes, CREATE INDEX CONCURRENTLY builds, new empty tables, deploys and the undo of such runs, without a new typed OK. Judge and citation scripts are NOT eligible until the known-answer checks are live. A requirements.txt change, or any migration beyond CREATE INDEX / CREATE EXTENSION / ADD COLUMN / new empty CREATE TABLE, needs typed words; an undo needs a posted read-only undo dry run equal to N plus the other undo checks. Also required: checked backup or undo path, predicted numbers before and actual numbers after (any difference stops everything), nobody else mid-task. Full conditions: the project instructions' PC work paragraph and HARD_RULES 5b.
- Limit unnecessary token burn (lighter models for simple work, no fan-outs unless asked). Weekly usage target is about 90% without running out (Daniel, 2026-10-20).
- Complaints and observations are discussion, not instructions. Do not start things before he says.
- Label every claim: checked (how), from memory, or inferred, with an as-of date. Say live, merged, tested or untested honestly.
- When compacting, keep: open approvals, current main commit, undo paths, what is live.

## Deploy
Use the `deploy` skill (`.claude/skills/deploy/SKILL.md`). Never restart the site while another session is mid-task on his machine without checking.

## Conventions
- Branch from `main`, one small PR per change (bundle changes only with the reason stated at the top of the PR body), PR body starts with the attribution block the session gives you.
- Never commit `.env`, `.cloudflared/` credentials or database dumps.
