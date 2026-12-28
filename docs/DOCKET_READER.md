# The docket reader

Reads the Federal Court's own record of an immigration file (the docket) and says what it means. Pure rules, no AI, no database, no network. Nothing on the site uses it yet (2026-12-28).

| File | What it does |
|---|---|
| `backend/docket_reader.py` | `read_entry(text, date)`: one entry in. Out: what kind of paper or event it is, who it comes from, the dates, what a motion asks for, what the Court ruled and on what, the deadlines it set, the hearing it fixed, the position each side took, a removal date. |
| `backend/docket_story.py` | `read_file(entries)`: all entries of one file in. Out: the steps in order, each request with the other side's answer and the ruling that decided it, whether each date the Court set was met, how the file ended and why, or what it is waiting for. `in_words(story)` tells it in plain sentences, each with the number of the entry it rests on. |

## What it takes care of

- **English and French, and three generations of Registry wording**, including the fixed titles used since 2025.
- **A ruling belongs to what it decides.** "Granting the motion to dismiss" ends the application; "Result: leave granted. JR dismissed" is a loss; more time to file the application is not the application.
- **How the file reached the Court** (`track`): with leave; without it (visa officers' decisions before 28 June 2002); or as an action.
- **Since 2018 the Court often orders the tribunal's record before it decides on leave.** That is its own step, not a grant of leave.
- **Groups of files.** The decision may sit only in the lead file; the copy placed here says where.
- **Dates the Court set** (`court_dates`) are compared with the papers that followed. The decision maker's record counts from the day it was sent. `dates_changed` means more time was given or the parties agreed on other dates. `after_the_date` is a fact, not a fault: permission is not always written down. `not_seen` means only that nothing is on the docket; most of those papers are optional.
- **It says so when it cannot tell.** `unread` for words it does not know; an ending of `unclear` when a final order does not say who won; `decided_in_lead_file` when the copy does not give the result.

## Checks made on 2026-12-28

On a random part of the public docket set (Refugee Law Lab, files up to 2022):

- 215,110 entries: 99.5% recognised.
- 16,000 files compared with `scripts/classify_fc_activity.py`. Every ending where both gave an answer and the answers differed was read by hand and the faults found in the reader were fixed. In the last 4,000 files, not looked at while the rules were written, that reading found 3 wrong endings and 3 it could not decide, since fixed.
- 59 whole files read against their stories: 57 endings right. One said "granted on consent" where the docket does not say who won, and one missed that a group of files was discontinued. Both are fixed, with the smaller faults found (a hearing's length, a motion's answer).
- 3,032 orders that list papers and dates. Of the 2,219 that name all seven usual papers, every date is read in 1,947 (88%); 12 of the others were read by hand, and each had a paper left out or a misprint in the docket entry itself.
- 2025 and 2026 wording was checked on masked phrases only, not on whole files. Read whole files from those years before showing them.

Where both readers agree they can still both be wrong; that was only checked in the whole files.

## Changing a rule

Add the entry's wording to `tests/test_docket_reader.py` or `tests/test_docket_story.py` with made-up names (the repository is public), change the rule, then compare the endings of a few thousand files before and after and read every one that changed. Raise `READER_VERSION` or `STORY_VERSION`.
