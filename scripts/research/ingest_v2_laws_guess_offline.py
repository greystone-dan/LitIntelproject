"""Offline measure of the whole-decision law guess over a statute-reference export (jsonl parts). Read only.

For rows that name a section but no law, test the laws the same decision names in its own words (law_guess.py).
Two measures:
  * coverage: how many unresolved section rows get exactly one fitting law, several, or none (per court);
  * hide-and-guess: take rows whose law is already known from the decision's own words, hide it, and see whether the
    rule gives it back. This flatters the rule, so it only decides which tags deserve a blind read.
Optional sealed blind sample (--blind-sample) of rows the rule would assign, for the Reviewer.

    python scripts/ingest_v2_laws_guess_offline.py --rows 'EXPORT_part*.jsonl.gz' --xml-root FOLDER --out-prefix OUT/guess
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import random
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2 import law_link  # noqa: E402
from backend.ingest_v2.research import law_guess  # noqa: E402
from scripts.ingest_v2_laws_link_coverage import read_rows, pct  # noqa: E402

BARE = {"R2_no_rule", "R2_inside_quoted_text", "R2_sentence_names_other_laws", "R2_no_single_law", "R2_law_named_after",
        "R2_act_or_regulations", "R2_charter_shape", "R2_section_not_in_law", "R2_rules_not_checkable"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", required=True)
    ap.add_argument("--xml-root", required=True)
    ap.add_argument("--out-prefix", required=True)
    ap.add_argument("--blind-sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--exclude-decisions", default="")
    args = ap.parse_args()

    rows = read_rows(args.rows)
    store = law_link.LawStore(args.xml_root)

    @lru_cache(maxsize=None)
    def link(law_id, provision):
        return law_link.link_row(law_id, provision, store, None)

    bydec = defaultdict(list)
    for r in rows:
        bydec[r["decision_id"]].append(r)

    def named_counts(rs, skip=None):
        c = Counter()
        for r in rs:
            if r is skip or r.get("result") not in ("named", "defined"):
                continue
            k = r.get("law_id")
            if k and store.has(k) and store.body_index(k):
                c[k] += 1
        return c

    def is_clean(rs):
        """No law is named in the decision's own words that we cannot check (not stored, no id, or not federal)."""
        for r in rs:
            if r.get("result") in ("named", "defined"):
                k = r.get("law_id")
                if not k:
                    if r.get("instrument_key"):
                        return False
                elif not (store.has(k) and store.body_index(k)):
                    return False
            elif r.get("result") == "not_federal":
                return False
        return True

    def top_of(prov):
        m = re.match(r"\d+(?:\.\d+)*", prov or "")
        return m.group(0) if m else None

    def variants(r, g, rs, clean):
        """Round 2 restrictions (chosen from the round 1 causes: the true law is a Charter, provincial or unnamed law)."""
        v = []
        if g.tag != "unique_exact" or not clean:
            return v
        no_charter = not any((x.get("instrument_key") or "") in ("canada.charter",) or x.get("result") == "not_federal" for x in rs)
        cited = any(x is not r and x.get("law_id") == g.law_id and x.get("provision") and top_of(x["provision"]) == top_of(r["provision"])
                    and x.get("result") in ("named", "defined", "context") for x in rs)
        deep = r["provision"].count("(") >= 2
        if cited:
            v.append("V_cited")
        if deep and no_charter and len(named_counts(rs, skip=r)) == 1:
            v.append("V_deep_one_law")
        return v

    cov = defaultdict(Counter)       # court -> tag -> rows (unresolved section rows)
    loo = defaultdict(Counter)       # (source, tag) -> right/wrong/none
    loo_depth = defaultdict(Counter)
    vpicks = []
    picks = []                       # (row, guess) for rows the rule would assign
    unresolved_total = Counter()
    for d, rs in bydec.items():
        counts = named_counts(rs)
        clean = is_clean(rs)
        for r in rs:
            prov = r.get("provision")
            if not prov or law_guess.is_rule_label(r.get("text")):
                continue
            if r.get("result") == "unresolved" and r.get("rule") in BARE:
                g = law_guess.guess_law(prov, counts, link)
                cov[r["court"]][g.tag] += 1
                unresolved_total[r["court"]] += 1
                if g.tag == "unique_exact":
                    cov[r["court"]]["unique_exact_clean" if clean else "unique_exact_unclean"] += 1
                    picks.append((r, g, clean))
                    for vname in variants(r, g, rs, clean):
                        cov[r["court"]][vname] += 1
                        vpicks.append((r, g, vname))
            elif r.get("law_id") and store.has(r["law_id"]) and store.body_index(r["law_id"]) and r.get("result") in ("named", "defined", "context"):
                c2 = named_counts(rs, skip=r)
                g = law_guess.guess_law(prov, c2, link)
                src = r["result"]
                if link(r["law_id"], prov).status != "linked":
                    continue  # the true answer must itself link exactly, or right/wrong cannot be told
                depth = "sub" if "(" in prov else "section_only"
                outcome = "right" if g.law_id == r["law_id"] else ("none" if g.law_id is None else "wrong")
                loo[(src, g.tag + ("/clean" if clean else "/unclean"))][outcome] += 1
                for vname in variants(r, g, rs, clean):
                    loo[(src, vname)][outcome] += 1
                if g.tag == "unique_exact":
                    loo_depth[(src, depth, "clean" if clean else "unclean")][outcome] += 1

    lines = []
    P = lines.append
    P(f"law guess offline run, guess version {law_guess.GUESS_VERSION}, link version {law_link.LAW_LINK_VERSION}, {len(rows)} rows, {len(bydec)} decisions")
    P("\nCoverage on unresolved section rows (no law named; rule-label rows left out):")
    allc = Counter()
    for court in ("FC", "FCA", "SCC"):
        c = cov[court]; n = unresolved_total[court]; allc.update(c)
        P(f"  {court:4} {n:7} rows: " + "; ".join(f"{t} {c[t]} ({pct(c[t], n)})" for t in ("unique_exact", "unique_exact_clean", "unique_exact_unclean", "V_cited", "V_deep_one_law", "multi_exact", "unique_parent", "multi_parent", "none", "no_laws")))
    n = sum(unresolved_total.values())
    P(f"  ALL  {n:7} rows: " + "; ".join(f"{t} {allc[t]} ({pct(allc[t], n)})" for t in ("unique_exact", "unique_exact_clean", "unique_exact_unclean", "V_cited", "V_deep_one_law", "multi_exact", "unique_parent", "multi_parent", "none", "no_laws")))
    P(f"  assigned by the rule (unique_exact): {allc['unique_exact']} = {pct(allc['unique_exact'], len(rows))} of ALL {len(rows)} export rows")
    P("\nHide-and-guess on rows whose law is known (true answer links exactly). source, tag -> right / wrong / none")
    for (src, tag), v in sorted(loo.items()):
        t = v["right"] + v["wrong"]
        P(f"  {src:8} {tag:14} right {v['right']:7} wrong {v['wrong']:6} none {v['none']:6}  right-share {pct(v['right'], t)}")
    P("\nunique_exact by depth of the label:")
    for (src, depth, cl), v in sorted(loo_depth.items()):
        t = v["right"] + v["wrong"]
        P(f"  {src:8} {depth:13} {cl:8} right {v['right']:7} wrong {v['wrong']:6}  right-share {pct(v['right'], t)}")
    P("\nAssigned laws (unique_exact) on unresolved rows, top 15:")
    for k, n in Counter(g.law_id for _, g, _c in picks).most_common(15):
        P(f"  {k:28} {n}")

    out = Path(args.out_prefix)
    with gzip.open(f"{out}_variant_picks.jsonl.gz", "wt", encoding="utf-8") as fp:
        for r, g, vname in vpicks:
            fp.write(json.dumps({"variant": vname, "law_id": g.law_id, "row": r}) + "\n")
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.blind_sample:
        excl = set(Path(args.exclude_decisions).read_text().split()) if args.exclude_decisions else set()
        rnd = random.Random(args.seed)
        cand_all = [(r, g, c) for r, g, c in picks if str(r["decision_id"]) not in excl]
        share = {"FC": 0.4, "FCA": 0.3, "SCC": 0.3}
        pick = []
        for court, sh in share.items():
            m = round(args.blind_sample * sh)
            for want_clean, mm in ((True, round(m * 0.75)), (False, m - round(m * 0.75))):
                pool = [t for t in cand_all if t[0]["court"] == court and t[2] == want_clean]
                sub = [t for t in pool if "(" in (t[0]["provision"] or "")]
                flat = [t for t in pool if "(" not in (t[0]["provision"] or "")]
                pick += rnd.sample(sub, min(mm // 2, len(sub))) + rnd.sample(flat, min(mm - mm // 2, len(flat)))
        rnd.shuffle(pick)
        with open(f"{out}_blind_questions.csv", "w", newline="", encoding="utf-8") as fq, open(f"{out}_blind_answers.csv", "w", newline="", encoding="utf-8") as fa:
            wq, wa = csv.writer(fq), csv.writer(fa)
            wq.writerow(["item", "court", "words_in_decision", "laws_named_in_decision", "guessed_law_id", "guessed_law_title", "guessed_provision", "guessed_text_first_300", "context_paragraph", "law_ok?", "provision_ok?", "note"])
            wa.writerow(["item", "decision_id", "paragraph", "start", "end", "extraction_rule", "provision", "n_named_laws", "address", "decision_clean"])
            for k, (r, g, cl) in enumerate(pick, 1):
                res = link(g.law_id, r["provision"])
                law = store.get(g.law_id)
                named = sorted(named_counts(bydec[r["decision_id"]]))
                text = store.resolved_text(g.law_id, res.address) if res.address else ""
                titles = "; ".join(f"{n} {store.get(n).title if store.get(n) else ''}" for n in named)
                wq.writerow([k, r["court"], r["text"], titles, g.law_id, law.title if law else "", res.address or "", text[:300], "", "", "", ""])
                wa.writerow([k, r["decision_id"], r.get("paragraph"), r.get("start"), r.get("end"), r.get("rule"), r["provision"], len(named), res.address or "", cl])
        P(f"\nBlind sample: {len(pick)} rows, seed {args.seed}; courts {Counter(r['court'] for r, _, _c in pick)}; clean {sum(1 for _, _, c in pick if c)}; with sub-levels {sum(1 for r, _, _c in pick if '(' in r['provision'])}")
    text = "\n".join(lines) + "\n"
    Path(f"{out}_summary.txt").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
