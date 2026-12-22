# Law references

How iLit finds every reference to a law in a decision, decides which law it means, and links it to the stored text. Code: `backend/ingest_v2/lawref/`. No model is used and nothing leaves the machine.

## The three endings

| Status | Meaning |
|---|---|
| `linked` | The section, or the law as a whole, is in the stored federal law text. |
| `source_not_available` | iLit knows which law it is but cannot show that text: a provincial law, a treaty, a former federal law, an older numbering, a repealed section. |
| `could_not_determine` | The decision does not say clearly enough which law it is. Nothing is guessed. |

Every row that does not link has a reason code, and `explain.py` has one plain sentence for each code. The reader card shows that sentence (`link_note`).

## Steps

1. `text.py` makes a copy of the decision with odd spaces, dashes and quotes made plain. It has the same length, so every offset still points at the stored text.
2. `names.py` finds every law named: about 9,500 federal titles (English and French), provincial Acts, treaties, former laws, short names a decision defines ("(the Act)", "[IRPA]") and printed citations (`cites.py`).
3. `pins.py` finds every section, rule or article number, with its lists and ranges, and leaves out paragraph numbers of decisions, law reports, addresses and dates.
4. `reader.py` ties a number to the law printed beside it. Numbers of a contract, policy, affidavit or judgment are dropped.
5. A number with no law beside it is weighed against each law the decision names: does that law have the section, which law is named nearest, what the rest of the decision uses the number for, what the library usually means by it (`priors.py`), and whether the words around it are about that section's subject (`shapes.py`). The best law is taken only when its chance is at least 0.8 (0.9 in Supreme Court decisions). Otherwise the row says that two laws fit, or that none is clear.
6. `rows.py` looks the section up in the stored law text and writes the ending and its reason.

Decisions dated before 12 December 1988, or citing an older edition, use section numbers that later changed. Those rows name the law and are not linked to today's section.

## Data files (`data/statute_index/`)

| File | What it holds | Built by |
|---|---|---|
| `law_names.json.gz` | Titles, short names, chapter numbers | `scripts/build_law_names.py` |
| `law_shapes.json.gz` | Which sections each law has, and a hash of the first words of each | `scripts/build_law_shapes.py` |
| `law_words.json.gz` | A few telling word stems per section | `scripts/build_law_shapes.py` |
| `law_priors.json.gz` | How often each section number means each law in the library | `scripts/research/lawref_corpus.py count`, then `scripts/build_law_priors.py` |
| `law_names_mined.json`, `law_ids_cited.json` | Former titles and short names seen in decisions; the laws decisions cite | kept by hand |

No decision text, no provincial law text and no treaty text is stored in them. Quebec laws are held by title and section number only.

## Checking a change

- `python -m pytest -q tests/test_ingest_v2_lawref_reader.py tests/test_ingest_v2_lawref_rows.py`
- `backend/ingest_v2/statute_known_answers.json` holds hand-checked references (48 by the Reviewer, and the law of 513 more from the hand answer sheets). `statute_loader.Plan` compares every run with it and stops on a difference.
- `scripts/research/lawref_corpus.py guess` and `fit` hide the printed law and measure how often the reader still finds it.

## Measured on 2026-12-22 (offline, nothing written to the database)

Whole library, 54,607 decisions of the three courts. "Before" is the stored run of 2026-12-19.

| | Before | After |
|---|---|---|
| References | 1,243,551 | 1,347,379 |
| Linked | 726,004 (58.4%) | 936,442 (69.5%) |
| Law known, text not held, reason given | 55,202 (4.4%) | 326,045 (24.2%) |
| Law not determined | 462,345 (37.2%) | 84,892 (6.3%) |

- On 3,000 decisions kept out of building and tuning, after a first look at that set and five general fixes: 37,637 links are the same as before; hand reading of 130 of the new or changed links found about 93% of "was not linked", 97% of "was not found" and 83% of "other law than before" right. Together with the unchanged links, about 98 to 99 of 100 links are right. The samples are small.
- With the printed law hidden (7,311 references), the reader names a law for 87.6% of them and is right for 97.5% of those.
- Of 1,885 decisions with no law reference at all, 3 had one that was missed.

Known gaps: sections of the former Immigration Act quoted in decisions after 2002, New Brunswick and federal Official Languages Acts side by side, French quotations where the Privacy Act and the Access to Information Act alternate, and lower-case "code civil".
