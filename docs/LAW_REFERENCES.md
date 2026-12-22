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
2. `names.py` finds every law named: about 9,500 federal titles (English and French), provincial Acts, treaties, former laws, short names a decision defines ("(the Act)", "[IRPA]") and printed citations (`cites.py`). A chapter number alone does not settle the law, because one chapter can hold several Acts ("S.O. 1997, c. 25"): the printed title has to agree with it. A book about a law ("Martin's Annual Criminal Code") is not the law, and neither is a case named after one ("Re B.C. Motor Vehicle Act, [1985] 2 S.C.R. 486", "Reference re Securities Act"). A First Nation's own election Act is not the province's.
   A title is taken whole ("Provincial Court Judges Act", never "Judges Act"), and an Act that only amends another is not that other Act. "Ontario Act", "Special Act" or "International Treaty" are descriptions, not titles, so they give no row of their own. The later British North America Acts, the Acts that founded provinces and the Hague conventions each keep their own name.
3. `pins.py` finds every section, rule or article number, with its lists and ranges, and leaves out paragraph numbers of decisions, law reports, addresses and dates.
4. `reader.py` ties a number to the law printed beside it. Numbers of a contract, policy, affidavit or judgment are dropped ("2010 FC 119 at para 33(6)"), and so is the French "section 9 de la partie 1", which is a division.
5. A number with no law beside it is weighed against each law the decision names: does that law have the section, which law is named nearest, what the rest of the decision uses the number for, what the library usually means by it (`priors.py`), and whether the words around it are about that section's subject (`shapes.py`). The best law is taken only when its chance is at least 0.8 (0.9 in Supreme Court decisions). Otherwise the row says that two laws fit, or that none is clear.
   "Rule N" is given only to a law that has rules, and "former Rule N" in a Federal Courts decision after 1998 means the rules before 1998.
6. `rows.py` looks the section up in the stored law text and writes the ending and its reason.

The same decision always gives the same rows: no step may depend on the order of a Python set (a test runs the reader under two hash seeds).

Decisions dated before 12 December 1988, or citing an older edition, use section numbers that later changed. Those rows name the law and are not linked to today's section. The same holds for an Act or regulation made after the decision was written.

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

Whole library, 54,607 decisions of the three courts. "Before" is the stored run of 2026-12-19, "After" is reader 1.0.3. The "After" counts are close, not exact: after the last rule changes only the decisions those changes can touch were read again (about 16,000). The dry run gives the exact numbers.

| | Before | After |
|---|---|---|
| References | 1,243,551 | 1,341,376 |
| Linked | 726,004 (58.4%) | 935,574 (69.7%) |
| Law known, text not held, reason given | 55,202 (4.4%) | 324,209 (24.2%) |
| Law not determined | 462,345 (37.2%) | 81,593 (6.1%) |

- The hand reading below was done on reader 1.0.0. Reader 1.0.1 changed about 15,900 references of the whole library: the rules above on titles, case names and dates, and a tie that fell differently from run to run.
- The Reviewer's blind read of reader 1.0.1 found the wrong law in 7 of 100 rows of "law known, text not held" and 2 of 60 newly linked rows. Reader 1.0.2 fixed the patterns behind them, mostly titles cut short: its fresh read found 4 of 100 and 4 of 60. Reader 1.0.3 fixes those patterns (cases named after a law, papers and protocols of the parties, old statutes cited by regnal year, "the Act" taken for the Charter). It has not been read by hand yet.
- On 3,000 decisions kept out of building and tuning, after a first look at that set and five general fixes: 37,637 links are the same as before; hand reading of 130 of the new or changed links found about 93% of "was not linked", 97% of "was not found" and 83% of "other law than before" right. Together with the unchanged links, about 98 to 99 of 100 links are right. The samples are small.
- With the printed law hidden (7,311 references), the reader names a law for 87.6% of them and is right for 97.5% of those.
- Of 1,885 decisions with no law reference at all, 3 had one that was missed.

Known gaps: sections of the former Immigration Act quoted in decisions after 2002, New Brunswick and federal Official Languages Acts side by side, French quotations where the Privacy Act and the Access to Information Act alternate, and lower-case "code civil".
