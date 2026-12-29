# Case families: the decisions of one case across the three courts

When a decision is open in the reader, a "Case family" box lists the other Federal Court, Federal Court of Appeal and
Supreme Court decisions of the same case, upheld or overturned, each a click away. The site reads only `links.csv`
(through `backend/case_family.py`). No database table is written and no model runs, on the site or when the list is built.

## Files

- `links.csv`: one row per tie between two decisions: `lower_court`, `lower_citation`, `upper_court`, `upper_citation`,
  `relation`, `rule`, `signs`.
  - `relation = appeal`: the appeal decision says it rules on the earlier one. `rule` says how it was found (below).
  - `relation = same_file`: two decisions of one court carry the same court file number (`signs` holds it), for example a
    stay motion and the judgment, or an appeal and a later costs ruling. Each is joined to the earliest decision of that file.
    A file with more than 25 decisions is left out.
  - Every decision joined by links, directly or through others, is one family.

## How the links are found (`backend/case_family_rules.py`)

Federal Court of Appeal decision, earlier Federal Court decision. Both must share a party name (accents ignored) and the
earlier one must be at most about seven years older.

| rule | what the appeal decision says |
|---|---|
| `cover_cite` | its "appeal from" line (cover page or judgment block) gives the citation |
| `cover_docket` | that line gives the Federal Court file number, and that line or the opening gives the date |
| `opening_cite` | an opening sentence saying what the appeal is from gives the citation |
| `opening_date` | such a sentence gives the date, and the citation or file number is printed too |
| `opening_judge` | such a sentence names the judge; one court file of that judge shares a rare party name; at most three years older |
| `cover_file` | the "appeal from" line names a Federal Court file of the same parties, but no decision of that file in the library has the date it gives (often an unreported order). The reader says "appeal in the same Federal Court file", not "appeal from" |
| `read` | the pair was read in full on 2026-12-28 (`data/appeal_history/readings_2026-12-28.csv`) and the appeal ruled on that decision |

A date or file number on the "appeal from" line rules out a decision with another date or file. A sentence that only
mentions an appeal in passing ("confirmed on judicial review (2005 FC 305) and by this Court on appeal") counts only when
no sentence says what this appeal is from.

Supreme Court decision, earlier Federal Court of Appeal decision: `scc_headnote` when the headnote says "APPEAL from a
judgment of the Federal Court of Appeal ..., 2017 FCA 132"; otherwise (most decisions after about 2015), when the
"On appeal from" line says Federal Court of Appeal, `scc_party`: the Federal Court of Appeal decision it cites that
shares the most party names, the latest when tied, at most five years older.

## Measured (2026-12-29, rules 1.0.0, offline on the A2AJ texts)

- 6,713 links: 2,005 appeal links to the Federal Court of Appeal (257 of them `read`), 155 to the Supreme Court, 4,553
  same-file links; 3,674 families covering 9,811 decisions; 61 families reach all three courts.
- Against the 1,080 pairs read on 2026-12-28 (hard cases: the candidates code had found, including 354 wrong ones): of the
  pairs the rules link by name, 330 of 334 are the very decision under appeal (98.8%); the 4 others are an earlier
  decision of the same dispute. `cover_file` links: 34, all in the right court file (28 the very decision).
- Supreme Court party rule against the 138 Supreme Court decisions that have a headnote, graded as if the headnote were
  absent: 118 the same, 2 different, 18 nothing found.
- A random sample read by Claude on 2026-12-29 (125 links: 100 Federal Court of Appeal, 15 `cover_file`, all 11
  `scc_party`): no link joined two unrelated cases. Before the last fixes, 6 of the 100 pointed at another decision between
  the same parties (5 in the same court file); all 6 are now dropped or worded as file-level.
- Coverage: of 2,416 Federal Court of Appeal decisions since 2003 whose cover page or opening says they are an appeal from
  the Federal Court, 1,551 (64%) are linked. Most of the rest have no file number on an "appeal from" line (741), so it
  cannot be told from the text whether the decision under appeal is in the library; for 79 the file is not in the library
  at all. Supreme Court: 149 of 166 decisions since 2002 on appeal from the Federal Court of Appeal are linked; the rest
  appeal decisions older than the library.

```
python scripts/build_case_family.py --corpus <A2AJ folder> --check
```

prints the first two measures again.

## Rebuilding (new decisions)

1. Have the FC, FCA and SCC `train.parquet` files from huggingface.co/datasets/a2aj/canadian-case-law in one folder
   (`<folder>/FC/train.parquet` ...), or point at the daily intake's download folder (`FC-<tag>.parquet` ...; the newest
   of each court is used). Case text is never committed to the repo.
2. `python scripts/build_case_family.py --corpus <folder> --out data/case_family/links.csv`
3. `python -m pytest -q tests/test_case_family.py tests/test_case_family_rules.py`, then deploy as usual.

The site reads the file again when it changes, so no restart is needed. `ILIT_CASE_FAMILY_PATH` points the site at a file
outside the repo (for a rebuild run after each intake on the PC without touching the checked-out folder).

## Wording

The box lists what was found. A decision missing from a family may still exist (an unreported order, a decision outside the
library, an appeal the rules did not find), so the site never says a decision was not appealed.

## Later

The Federal Court docket record (FC Activity) of an IMM file can join the family: the reader already receives the family's
IMM file numbers (`fc_files`), and `/api/fc-activity/case?imm=` returns that file's reading.
