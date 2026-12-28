# Rolling FC Activity task

`scripts/fc_activity_rolling.py` keeps the FC Activity data current, one night at a time. No AI or model calls.

## What one night does
1. **New IMM numbers.** For the current year (and last year in January) it asks the Court's public registry for the numbers after the highest one stored, until 10 in a row do not exist. It also re-asks gaps within 50 numbers below the highest and numbers that were missing in the last 14 days.
2. **Rolling refresh.** Files our rule classifier does not call closed, when due: last entry within 30 days every 7 days, within 6 months every 30, older or none every 90, older than a year and already re-pulled once every 365. Filing years of the last four calendar years go first, then older files; oldest last-pulled first.

3. **One-time list** (only with `--numbers-file`). IMM numbers or ranges, one per line (`IMM-11001-22..IMM-13600-22`), pulled after step 1 and before step 2, up to `--list-cap` a night. Numbers already pulled since the list was first used are skipped, so the same command runs every night until the list is done. Use it for a range that was never collected, or for files stored without their city and nature.

One request per file is enough: the registry repeats the file's own facts (filing date, city, nature, class, track, style of cause) on every docket row. A second request is made only when a file has no docket rows yet.

**Off for now:** reading the changed files again after each night. `scripts/classify_fc_activity.py --changed` counts the files with entries newer than their reading; with `--write` it replaces their stored readings (`fc_activity_classifications`, `fc_activity_summaries`, `fc_activity_motions`), which has no undo of its own. It is not part of the nightly task until Daniel approves it as its own job, with a backup. Until then, outcomes and stages of files change only when the readings are rebuilt.

"Closed" is our classifier's guess, not a Court status.

## Writes
Insert-only. New files and missing docket entries are added; existing rows are never changed. Each pull adds one row to `fc_activity_checks` (that is the "last pulled" record). When the table `fc_activity_file_facts` exists, the Court's facts about the file are added there each time they are new or changed; the reader and filters use them where the file itself has a blank. Each night's added rows are listed in `data/fc_activity_rolling/ledger_<run id>.jsonl`, and `undo <run id>` removes exactly those rows (dry run unless `--yes`). One row per night goes to `ingestion_runs` (source_type `fc_activity_rolling`).

## Politeness and stopping
- At least 2 s between files plus jitter, one file at a time, identified user agent, lowest process priority.
- Runs only inside the window (default 23:00 to 06:00 Eastern; the end is a hard stop) and under `--max-minutes`.
- Back-off on HTTP 429/5xx, a timeout, or five replies in a row slower than 3 times normal: pause 5 min and double the gap (2 s up to 30 s); a second signal within the hour pauses 15 min; a third in a night pauses 30 min and keeps the slowest rate. After 50 clean files the gap steps down by a quarter. A Retry-After from the Court is always honoured as the minimum pause. Any throttle after the third back-off ends the night. Each throttled attempt counts toward "10 failures in a row". (Daniel chose back-off over stop-at-once on 2026-11-21.)
- Stops at once on HTTP 403 or an HTML challenge/login page (never worked around), after 10 failures in a row, after 10 previously active files in a row come back empty, or when `data/fc_activity_rolling/stop.txt` exists.
- If a night was throttled twice or more, the next night's caps are halved.

## Records of failures
A file that fails gets an `error` check row; after 3 errors in a week it is left alone until they age out. A file that comes back missing gets a `missing` row, which counts as its last pull, so it is not picked again every night.

## Do not use the older backlog runner meanwhile
`scripts/fc_activity_backlog.py` (`store_additive`) finds an existing file only by citation or two key hashes. Files stored only under `raw_payload.imm_number` would get a duplicate file there. The rolling task's `find_case_id` also checks `raw_payload` and is safe. Do not run the backlog runner until that is fixed.

## Step-up
`--step-up 1500,3000,5000` sets tonight's refresh cap from a list. The first night uses the first size. The task moves one step up only after a clean night at the full step size: no throttling, no errors, and it ended because it finished or reached the time or window limit. A night that ran halved after throttling keeps the same step. Otherwise it stays on the same step. It never goes past the last size, and the halving rule above still applies. The step is kept in `data/fc_activity_rolling/state.json` (`step_index`).

## Nightly scheduled task (needs Daniel's typed yes to install)
- `scripts/service/install_fc_rolling_task.ps1` registers `iLitFcRolling`. It runs every day at 23:00 as the signed-in user (S4U, so nobody needs to be signed in, with the same user as `iLitSite`). It runs hidden at low priority, with one copy at a time, a safety limit of 7.5 hours, and no late start when a night is missed. Default arguments: `--step-up 1500,3000,5000 --new-cap 500 --max-minutes 420`. Change them with `-RunArgs "..."`.
- `scripts/service/run_fc_rolling.ps1` is what the task runs (`fc_activity_rolling.py run` plus the arguments). The log is `logs\fc_rolling\rolling-YYYYMMDD.log`.
- Pause or stop: create `data\fc_activity_rolling\stop.txt`. A running night stops within one file, and later nights do nothing until the file is deleted. To remove the task, run `scripts/service/uninstall_fc_rolling_task.ps1`. One night's rows can be removed with `undo <run id>`.
- The script reads the database login from the repo's `.env`, the same way the site does.

## Commands
```
python scripts/fc_activity_rolling.py plan                       # read only, no Court contact
python scripts/fc_activity_rolling.py create-table               # dry run; --apply --expect-sha256 HASH needs Daniel's yes
python scripts/fc_activity_rolling.py create-table --table facts # the same, for fc_activity_file_facts
python scripts/fc_activity_rolling.py run --dry-run --limit 20 --ignore-window   # contacts the Court, writes nothing
python scripts/fc_activity_rolling.py run                        # steady night: 1,200 refreshes, 150 new files, 120 min
python scripts/fc_activity_rolling.py run --cap 5000 --new-cap 500 --max-minutes 420   # catch-up night (step up 1,500 / 3,000 / 5,000)
python scripts/fc_activity_rolling.py run --numbers-file list.txt --list-cap 3000      # one-time list first, then the usual refresh
python scripts/classify_fc_activity.py --changed                 # how many files have entries newer than their reading; --write reads them again
python scripts/fc_activity_rolling.py undo <run id> [--yes]
```
Live writes, the table, catch-up sizes and any scheduled task each need Daniel's typed yes (project rules).
