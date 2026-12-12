"""Offline measure of the short-name table and the key-to-id table over a statute-reference export. Read only.

  * alias table: unresolved rows (legacy_no_law, R2_name_not_resolved) whose printed name is in the learned table take
    that law when the section then links exactly;
  * key table: rows with an instrument key but no law id take the id the key almost always has (law_id_missing);
  * hide test for the alias table: for ``named`` rows, would the table give back the known law from the printed name.
Optional sealed blind sample (--blind-sample).
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
import gzip
import json
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.ingest_v2 import law_link  # noqa: E402
from backend.ingest_v2.research import law_alias  # noqa: E402
from scripts.ingest_v2_laws_link_coverage import read_rows, pct  # noqa: E402

NAME_RULES = ("legacy_no_law", "R2_name_not_resolved")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", required=True)
    ap.add_argument("--xml-root", required=True)
    ap.add_argument("--out-prefix", required=True)
    ap.add_argument("--strict", action="store_true", help="round 2 table: 100% one law, no generic or provincial names")
    ap.add_argument("--alias-share", type=float, default=0.75, help="share of the blind sample taken from the short-name table (rest from the key table)")
    ap.add_argument("--blind-sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--exclude-decisions", default="")
    args = ap.parse_args()
    rows = read_rows(args.rows)
    store = law_link.LawStore(args.xml_root)

    @lru_cache(maxsize=None)
    def link(law_id, provision):
        return law_link.link_row(law_id, provision, store, None)

    titles = {k: v.get("t") for k, v in json.load(gzip.open(PROJECT_ROOT / "data/statute_index/doj_laws_index.json.gz", "rt"))["laws"].items()} if args.strict else None
    table = law_alias.learn_strict(rows, titles) if args.strict else law_alias.learn(rows)
    # round 2 gate: the decision must name the aliased law elsewhere in its own words, unless the name is an acronym
    named_by_dec = defaultdict(set)
    for r in rows:
        if r.get("result") in ("named", "defined") and r.get("law_id"):
            named_by_dec[r["decision_id"]].add(r["law_id"])
    def allowed(r, a, law):
        return (not args.strict) or law_alias.is_acronym(a) or law in named_by_dec[r["decision_id"]]
    k2id = law_alias.learn_key_to_id(rows)
    lines = []
    P = lines.append
    P(f"law alias offline run, alias version {law_alias.ALIAS_VERSION}, link version {law_link.LAW_LINK_VERSION}, {len(rows)} rows")
    P(f"alias table: {len(table)} names (round 1 table: >=20 uses, >=98% one law; strict: >=50 uses, one law); key table: {len(k2id)} keys")

    # --- alias table on unresolved name rows
    hit = []
    seen = Counter()
    for r in rows:
        if r.get("law_id") or r.get("result") != "unresolved" or r.get("rule") not in NAME_RULES:
            continue
        seen[r["court"]] += 1
        a = law_alias.alias_of(r.get("text"))
        if a in table and r.get("provision") and allowed(r, a, table[a][0]):
            law = table[a][0]
            res = link(law, r["provision"])
            if res.status == "linked":
                hit.append((r, law, a, "alias"))
    P("\nAlias table on unresolved name rows (section cited, name printed, section links exactly to the aliased law):")
    for court in ("FC", "FCA", "SCC"):
        n = sum(1 for h in hit if h[0]["court"] == court)
        P(f"  {court:4} {n:6} rows of {seen[court]} unresolved name rows")
    P(f"  ALL  {len(hit)} rows = {pct(len(hit), len(rows))} of {len(rows)} rows")
    P("  top names: " + str(Counter((h[2], h[1]) for h in hit).most_common(12)))

    # --- key table
    kh = []
    for r in rows:
        if r.get("law_id") or not r.get("instrument_key") or r.get("law_note") or r.get("result") not in ("named", "defined", "context"):
            continue
        law = k2id.get(r["instrument_key"])
        if law and r.get("provision") and link(law, r["provision"]).status == "linked":
            kh.append((r, law, r["instrument_key"], "key"))
    P("\nKey table on rows with an instrument key but no law id (section links exactly):")
    P(f"  {len(kh)} rows = {pct(len(kh), len(rows))}; top keys: {Counter((h[2], h[1]) for h in kh).most_common(8)}")

    # --- hide test for aliases on named rows: learn on half of the decisions, test on the other half
    half_a = {r["decision_id"] for r in rows if int(r["decision_id"]) % 2 == 0}
    half_b = {r["decision_id"] for r in rows} - half_a
    def hide(learn_on, test_on):
        t = (lambda rs: law_alias.learn_strict(rs, titles) if args.strict else law_alias.learn(rs))([r for r in rows if r["decision_id"] in learn_on])
        ok = bad = miss = 0
        wrong = Counter()
        for r in rows:
            if r["decision_id"] in test_on and r.get("result") == "named" and r.get("law_id") and r.get("provision"):
                a = law_alias.alias_of(r.get("text"))
                if a in t:
                    if t[a][0] == r["law_id"]:
                        ok += 1
                    else:
                        bad += 1; wrong[(a, t[a][0], r["law_id"])] += 1
                else:
                    miss += 1
        return len(t), ok, bad, miss, wrong
    for name, (la, te) in (("learn even ids, test odd", (half_a, half_b)), ("learn odd ids, test even", (half_b, half_a))):
        n, ok, bad, miss, wrong = hide(la, te)
        P(f"\nHide test, {name}: {n} names learned; test rows with name in table: right {ok}, wrong {bad} (right-share {pct(ok, ok + bad)}); name not in table {miss}; wrong examples {wrong.most_common(4)}")

    out = Path(args.out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    allhits = hit + kh
    if args.blind_sample:
        excl = set(Path(args.exclude_decisions).read_text().split()) if args.exclude_decisions else set()
        rnd = random.Random(args.seed)
        cand = [h for h in allhits if str(h[0]["decision_id"]) not in excl]
        pick = []
        for kind, n in (("alias", round(args.blind_sample * args.alias_share)), ("key", args.blind_sample - round(args.blind_sample * args.alias_share))):
            pool = [h for h in cand if h[3] == kind]
            # spread over courts: sample per court proportionally 40/30/30
            for court, sh in (("FC", 0.4), ("FCA", 0.3), ("SCC", 0.3)):
                sub = [h for h in pool if h[0]["court"] == court]
                pick += rnd.sample(sub, min(round(n * sh), len(sub)))
        rnd.shuffle(pick)
        with open(f"{out}_blind_questions.csv", "w", newline="", encoding="utf-8") as fq, open(f"{out}_blind_answers.csv", "w", newline="", encoding="utf-8") as fa:
            wq, wa = csv.writer(fq), csv.writer(fa)
            wq.writerow(["item", "court", "words_in_decision", "guessed_law_id", "guessed_law_title", "guessed_provision", "guessed_text_first_300", "context_paragraph", "law_ok?", "provision_ok?", "note"])
            wa.writerow(["item", "decision_id", "paragraph", "start", "end", "extraction_rule", "provision", "source", "name_or_key", "address"])
            for k, (r, law, a, kind) in enumerate(pick, 1):
                res = link(law, r["provision"])
                lw = store.get(law)
                wq.writerow([k, r["court"], r["text"], law, lw.title if lw else "", res.address or "", store.resolved_text(law, res.address)[:300] if res.address else "", "", "", "", ""])
                wa.writerow([k, r["decision_id"], r.get("paragraph"), r.get("start"), r.get("end"), r.get("rule"), r["provision"], kind, a, res.address or ""])
        P(f"\nBlind sample: {len(pick)} rows, seed {args.seed}; {Counter(h[3] for h in pick)}; courts {Counter(h[0]['court'] for h in pick)}")
    text = "\n".join(lines) + "\n"
    Path(f"{out}_summary.txt").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
