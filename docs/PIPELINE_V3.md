# Pipeline v3: one command for new decisions

Pipeline v3 is the set of rule-based readers that turn a decision's text into the tables the site reads (database schema `ingest_v2`; `ILIT_READ_V3=1`). No AI is used at any step. This page is the reference for running it. The audit behind it: `/mnt/project-files/pipeline-audit/PIPELINE_V3_AUDIT_2026-12-12.md` (project files).

## The layers, in order

| # | Layer | Reader | Writes (schema `ingest_v2`) |
|---|---|---|---|
| 1 | Paragraphs, headings, parts | `chunker.py`, `checks.py` | `runs`, `case_versions`, `parts`, `headings`, `paragraphs`, `case_current` |
| 2 | Details (docket, date, judge, parties...) | `metadata.py` | `metadata_all_runs`, `case_metadata_all` |
| 3 | Outcome (FC, FCA, SCC) | `outcome_rules/` (reader 4) | `outcome_reading_runs`, `outcome_readings` |
| 3 | Outcome (RPD, RAD) | `outcome.py` + `outcome_ending.py` (reader 3) | `outcome_runs`, `case_outcomes` |
| 4 | Case citations | `citations.py`, `case_reader/` | `citation_runs`, `citation_decisions`, `case_citations`, `citation_gaps` |
| 5 | Links to library decisions | `case_reader/links.py` (rows of reader 1.0.0), `citation_resolve.py` (older rows) | `citation_resolve_runs`, `case_citation_resolutions` |
| 6 | Pinpoints | `citation_pinpoints.py` | `case_citation_pinpoints` |
| 7 | Law references | the law reader (`backend/ingest_v2/lawref/`, see [LAW_REFERENCES.md](LAW_REFERENCES.md)); `statute_rows.py`, `law_link.py` | `statute_runs`, `statute_refs` |
| 8 | Tags | `tags.py`, `tag_vocab.py` | `tag_runs`, `tag_topics`, `tag_spellings`, `tag_decisions`, `tag_hits` |

Not per decision (run on their own when needed): law text (`scripts/ingest_v2_laws_write.py`, when laws are added or updated) and table creation (`scripts/ingest_v2_*_create_tables.py`, once per database).

Every layer is insert-only. A new run adds rows beside the old ones; the site reads, per decision, the newest finished run that holds it. Each run records its code commit and reader versions.

## Taking new decisions in

Step 1, add them to the library list (`public.cases`): `scripts/daily_intake.py --skip-activity` (its own dry run and approval). Since 12 Dec 2026 it no longer runs the old processing layers (`--old-layers` keeps them for the old pages).

Step 2, one command through all eight layers: `scripts/ilit_ingest.py`.

```
# dry run (SELECT only): predicted rows per table, decisions held out, one line per decision, manifest SHA-256
python scripts/ilit_ingest.py --site-dir C:\ilit\app --new --xml-root C:\ilit\law_xml_855cdfc6 --xml-root <Constitution folder> --code-commit <main SHA> --out D:\ilit_intake\<date>

# apply (Daniel's typed yes to a post naming the command, the commit, the manifest SHA-256 and the predicted rows)
python scripts/ilit_ingest.py ...same arguments... --apply --expect-manifest <SHA-256> --undo-file D:\ilit_intake\<date>\undo.json

# undo one intake (dry run, then --apply --expect-total N with its own typed yes)
python scripts/ilit_ingest.py --site-dir C:\ilit\app --undo D:\ilit_intake\<date>\undo.json
```

`--new` takes every decision with text and no stored paragraphs; `--ids FILE` takes a list. The apply computes the plan again and stops unless the manifest is identical to the approved one. Then each layer is one transaction: insert, count, and roll back and stop on any difference from the prediction. The undo record is saved after each layer, so a stop part-way says exactly what was kept.

Step 3, rebuild the files behind the ranked case search, so that new decisions are found by their text: `python scripts/build_search_index.py --site-dir C:\ilit\app --out <the folder ILIT_SEARCH_INDEX_DIR names>`, then restart the site. It only reads the database. Until then a new decision is found by its name, citation and tags, but not by its text. Without the setting the site uses the older paragraph search.

Step 4, rebuild the points of law (`/points-of-law`) from the new citations and outcomes: `python scripts/build_points_of_law.py --site-dir C:\ilit\app --out <the same folder>`, a few minutes, also read only, before the same restart. The older file keeps working until then; it only lacks the newest rulings.

Cases by side (`/cases-by-side`) is not rebuilt with new decisions. Its list was sorted once, offline, by rules and one reading by AI, and `scripts/build_cases_by_side.py` turns that list into the file the pages read. New decisions appear there only after a new offline sorting. Decisions keep their ids, so the older file keeps working.

## What to know

- **Links to a new decision from older ones.** The intake links the new decisions' own citations. Older decisions that cite a new decision keep "not in the library" until a full re-link of their citation run (`scripts/ingest_v2_citation_resolve.py`), which is its own run and approval.
- **Law-reference rules.** FC, FCA and SCC decisions are read by `backend/ingest_v2/lawref/`. The picks carried from statute runs 2 and 3 (`statute_carry.py`) are for exports of the older reader only.
- **Outcomes (reader 4).** For each decision it finds the sentence in which the court rules, in the order, at the end of the reasons and in the opening, in the stored text and in the official French version, and weighs them. It stores what was ruled on (`kind`: the case, a motion, a stay, costs, directions ...), the result, the court's own words, and `flagged` when it is not certain. A decision that rules on nothing keeps its kind and no result; it is never guessed. The site (`backend/decision_results.py`) shows a flagged result as "not certain" and counts only certain rulings on the case itself as a government win or loss.
- **French versions.** The database holds one text per decision, English where there is one. What the French versions of the existing library say is in `outcome_rules/french_readings.jsonl.gz`, built from the public French texts by `scripts/build_outcome_french_readings.py`; rebuild it when the French rules change. A new decision is read from its own text only, unless its French version is in that file.
- **Reading every outcome again** (after a change to the rules): `scripts/check_outcome_reader.py` against the graded decisions first, then `scripts/ingest_v2_outcome_readings.py store`, which writes only the decisions whose reading changed, then `scripts/build_filter_index.py` and a restart.
- **Chunking that fails its checks.** Such a decision gets no paragraphs and is left out of layers 4 to 8 (they need paragraphs); details and outcome are still written. The dry run names it.
- **Tags.** Each tag run stores its own copy of the vocabulary (about 7,200 topics and 40,500 spellings), so a small intake run still writes those rows. The site must read tags per decision before the first small tag run (the other layers already are).
- **Run modes.** The paragraphs layer's run table only allows `pilot`, `full` or `redo`; intake runs are stored as `redo` with the note `intake <manifest>`.

## Where the code lives

- `backend/ingest_v2/`: the readers and stores the intake uses (`intake.py` imports them), plus `laws_store.py` (law text, loaded separately), `outcome_sides.py` (government side, read by the site), `statute_store.py` (table names) and `metadata_store.py` (superseded by `metadata_all_store.py`; kept for its existing run and undo).
- `backend/ingest_v2/research/`: research-only code from the law-link rounds (law guesses, aliases, earlier wording, treaties, statute checks, link-gap guards and worker ports). Nothing in the intake or the site imports it.
- `scripts/research/`: the offline reports and trials that use that code, and `statute_scoreboard.py` (how the law-reference export for run 2 was made).
- Old pipeline (writes the old public tables, not pipeline v3), marked LEGACY at the top of each file: `backend/case_processing.py`, `scripts/run_v2_pipeline*.py`, `scripts/chunk_cases.py`, `scripts/tag_cases*.py`. `daily_intake.py` runs it only with `--old-layers`.
