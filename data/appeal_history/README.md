# Appeal history: Federal Court decisions overturned on appeal

The site warns on a Federal Court decision that the Federal Court of Appeal set aside, in whole or in part. It reads only
`fc_overturned.csv` (through `backend/appeal_history.py`). No database table is written and no model runs on the site.

## Files

- `fc_overturned.csv`: the checked list the site shows. One row per Federal Court decision: `fc_citation`, `fca_citation`,
  `fca_date`, `result` (`overturned` or `partly`), `note` (the Court of Appeal's own judgment words, copied verbatim).
  Built 2026-12-28 from 1,080 candidate pairs, each read in full.
- `readings_2026-12-28.csv`: the verdict for each of those 1,080 pairs (`overturned`, `partly`, `upheld`, `costs_only`,
  `not_this_decision`, `unsure`). It is the answer key for the rules below.
- `held_supreme_court.csv`: appeal decisions the Supreme Court later ruled on. The Federal Court result may stand again, so
  those pairs are left out of the list.

## Finding new ones without a model

`backend/appeal_detect.py` holds fixed rules: which Federal Court decision an appeal decision rules on (cover-page "appeal
from" line, opening sentence, file number and date), and what the court did (allowed, in part, dismissed, costs only).
Anything unclear is flagged, never guessed.

Measured on 2026-12-28 against the readings (`python scripts/check_appeal_detect.py --corpus <A2AJ folder> --part all`):
of the 201 pairs the rules mark certain overturned or partly, 198 (98.5%) were read as overturned or partly; on the half
kept mostly aside while writing them, 93 of 94. The rules find about a third of the overturned pairs; the rest stay flagged. Telling
"overturned" from "partly" is weaker (about 87% the same), so a pair found only by the rules is read before it is added.

## Rebuilding or extending the list

1. Download the public A2AJ texts (FC, FCA and SCC `train.parquet` from huggingface.co/datasets/a2aj/canadian-case-law)
   into one folder. Case text is never committed to the repo.
2. Run `python scripts/find_overturned.py --corpus <folder> --out findings.csv`. Each certain finding is `listed`
   (already shown), `new`, or `held` (the Supreme Court later ruled on the appeal).
3. Read each `new` row's appeal decision. If it did set aside the Federal Court decision, add a row to `fc_overturned.csv`
   with the court's own judgment words in `note`. Check the Supreme Court has not since ruled on the appeal; if it has,
   add the pair to `held_supreme_court.csv` instead.
4. Run `python -m pytest -q tests/test_appeal_history.py tests/test_appeal_detect.py`, then deploy as usual.

When changing a rule, rerun `scripts/check_appeal_detect.py` on `--part holdout` and `--part all` and read every pair whose
answer changed.

## Wording

The site says a decision was overturned or partly overturned, names the appeal decision and asks the reader to read it.
It never says a decision not on the list is still good law: the list covers only appeals to the Federal Court of Appeal
that were found and read.
