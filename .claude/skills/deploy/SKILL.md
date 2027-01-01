---
name: deploy
description: Release a tagged commit to the live site www.ilit.ca on Daniel's Windows workstation (tag, checkout, restart, verify). Use when asked to deploy, go live, or refresh the site.
---

# Deploy iLit to www.ilit.ca

Runs only on Daniel's computer (the project's default device) through a Remote Control session. A cloud session cannot do this; start the device session first. The live folder `C:\ilit\app` follows release tags: never `git pull` there. The full rules are in `docs/RELEASES.md`.

1. Pick the commit on `main`, list the batch since the last tag, have the Reviewer read it, try that exact commit on dev, and post the tag and commit for Daniel's typed yes. Only between 06:00 and 23:00 Eastern.
2. In `C:\ilit\app` check `git status` is clean. If there are changes you did not make, stop and tell Daniel.
3. `git tag release-M SHA`, `git push origin release-M`, `git fetch origin --tags`, `git checkout --detach release-M`.
4. If `requirements.txt` changed, run `./venv/Scripts/python.exe -m pip install -r requirements.txt`.
5. Restart the site: `Stop-ScheduledTask iLitSite; Start-ScheduledTask iLitSite`. Never run `scripts\refresh_site.ps1` while the service is installed (it clashes on port 8001).
6. Verify, waiting up to about 30 seconds for startup: `/health` and `/health/ready` are ok on port 8001, `/api/version` equals the commit, https://www.ilit.ca/health returns 200, and a page the batch changed loads.
7. Tell Daniel in one or two plain sentences which release is live and that the checks passed, or exactly what failed. To roll back, `git checkout --detach` the previous tag, restart, and report.

Database changes (alembic migrations) are not part of a routine deploy. Ask Daniel before running any.
