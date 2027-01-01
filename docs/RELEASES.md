# Live site, dev copy and releases

Takes effect once the dev copy job has run on the site's computer (its own post, Daniel's typed yes). Until then, deploys
work as in `.claude/skills/deploy/SKILL.md`.

| | Live (www.ilit.ca) | Dev copy (dev.ilit.ca) |
|---|---|---|
| Folder | `C:\ilit\app` | `C:\ilit\dev` |
| Code | the newest release tag | `main`, or any branch being tried |
| Task / port | `iLitSite` / 8001 (with the tunnel) | `iLitDev` / 8002 (no tunnel) |
| Database | site login | same database, login `ilit_dev` (read only) |
| Search, filter, points, sides files | the live search folder | `D:\ilit_dev_index` (copies) |

Reach dev at https://dev.ilit.ca/signin with the owner PIN (the same one as on the live site). Signed in, you see the
full view; https://dev.ilit.ca/signin/logout shows what a visitor sees, for the rest of the 12 hours.

An experimental file (`sides-*.sqlite`, a trial `points-*.sqlite`, a trial search build) goes in the dev folder only:
the live site uses whatever it finds in its own folder at its next restart.

## Unfinished work
Big unfinished work stays on its branch; the dev copy checks that branch out. Unfinished work that has to be on `main`
is written behind `backend.dev_copy.experiment_on("name")`, which is always off on the live site.

## Try something on dev
In `C:\ilit\dev`: `git fetch origin`, then `git checkout main; git pull` or `git checkout --detach origin/<branch>`, then
`Stop-ScheduledTask iLitDev; Start-ScheduledTask iLitDev`. Run `pip install -r requirements.txt` with the dev folder's
own venv if requirements changed. No user is affected.

## Release
Needs Daniel's typed yes to a post naming the tag and the commit. Between 06:00 and 23:00 Eastern only: the nightly
court records task runs the live folder's code outside those hours.

1. Choose the commit on `main`. List the batch: `git log --oneline release-N..SHA`, migrations added, and the
   `requirements.txt` difference. The Reviewer reads the batch once. Try that exact commit on dev.
2. `git tag release-M SHA; git push origin release-M`.
3. In `C:\ilit\app`: `git fetch origin --tags`, `git checkout --detach release-M`, install requirements if they changed,
   `Stop-ScheduledTask iLitSite; Start-ScheduledTask iLitSite`.
4. Check `/health`, `/health/ready`, `/api/version` equals the commit, https://www.ilit.ca/health, and a page the batch
   changed.

A release carries no change to existing database tables. New tables and data are made earlier by their own job.

## Roll back
In `C:\ilit\app`: `git checkout --detach release-N` (the previous tag), restart `iLitSite`. About a minute.

## Urgent fix
Start from the live tag (`git checkout --detach release-M`), `git cherry-pick` the merged fix, tag it `release-M.1`,
push the tag, try it on dev, then release it as above. The fix is already on `main`, so the next release includes it.

## Data jobs that need newer code than live
Run the script from the dev folder's code (or another checkout at the approved commit) with `--site-dir C:\ilit\app`,
so the live site's code does not move. These jobs write to the live database and need their own typed yes, as before.
