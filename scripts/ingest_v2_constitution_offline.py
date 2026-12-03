"""Offline build and check of the Constitution Acts text from the Justice Laws page. No database, no network, no model.

    python scripts/ingest_v2_constitution_offline.py --html FullText.html --out-dir OUT [--rows 'EXPORT_part*.jsonl.gz']

Writes OUT/eng/acts/CONST-1867.xml, CANADA-1982.xml and CONST-1982.xml (Justice-style XML for the law reader; OUT is a
valid --xml-root for the link step) and prints counts and checks. With --rows, also counts how many export references
would link to these texts (references that carry an instrument key but no Justice id).
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import re
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from bs4 import BeautifulSoup  # noqa: E402

from backend.ingest_v2 import constitution, law_link, laws  # noqa: E402


def words(s: str) -> list[str]:
    return re.findall(r"[\w’'-]+", s.lower())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--html", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--rows", default="")
    ap.add_argument("--blind-sample", type=int, default=0, help="sealed sample of rows that would link (needs --rows)")
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--exclude-decisions", default="")
    args = ap.parse_args()
    html = Path(args.html).read_bytes()
    out = Path(args.out_dir) / "eng" / "acts"
    out.mkdir(parents=True, exist_ok=True)
    conv = constitution.convert(html)
    laws_read = {}
    for key, (xml, flags) in conv.items():
        (out / f"{key.split('/')[1]}.xml").write_bytes(xml)
        law = laws.read_law(xml, key.split("/")[1])
        law.law_id = key
        laws_read[key] = law
        print(f"{key}: {law.counts()} reader flags {law.flags} converter flags {flags}")

    # check 1: every section anchor of the page is a stored section (one per Act; the Charter preamble is unlabelled)
    soup = BeautifulSoup(html, "lxml")
    anchors = [a.get("id")[2:] for a in soup.find_all("a", class_="sectionLabel") if a.get("id", "").startswith("s-")]
    stored = [p.address for law in laws_read.values() for p in law.provisions if p.zone == "body" and p.level == "section"]
    anchors_l = [a if a else "unlabelled" for a in anchors]
    print(f"check 1 section anchors on the page {len(anchors_l)}, stored body sections {len(stored)}, missing {sorted(set(anchors_l) - set(stored))}, extra {sorted(set(stored) - set(anchors_l))}")

    # check 2: words of the page text outside notes and navigation versus the stored flat text (multiset difference)
    a91 = soup.find("a", id="s-91")
    main_el = a91.find_parent("p").parent
    page = BeautifulSoup(str(main_el), "lxml")
    for x in page.select("a[href^='#end'], span.wb-invisible, p.MarginalNote"):
        x.decompose()
    page_words = Counter(words(page.get_text(" ")))
    flat_words = Counter(w for law in laws_read.values() for w in words(law.flat_text))
    # the flat text also holds the marginal notes and headings; compare only what the page words have and the flat text lacks
    lack = page_words - flat_words
    print(f"check 2 page words {sum(page_words.values())}, missing from stored text {sum(lack.values())} ({100 * sum(lack.values()) / sum(page_words.values()):.3f}%); all missing {sorted(lack.items())}")

    # check 3: spot checks of well-known addresses
    spots = [("acts/CONST-1982", "7"), ("acts/CONST-1982", "8"), ("acts/CONST-1982", "24(1)"), ("acts/CONST-1982", "11(d)"), ("acts/CONST-1982", "15(1)"),
             ("acts/CONST-1982", "35(1)"), ("acts/CONST-1982", "52(1)"), ("acts/CONST-1867", "91(24)"), ("acts/CONST-1867", "92(13)"), ("acts/CONST-1867", "96")]
    for law_id, addr in spots:
        p = next((p for p in laws_read[law_id].provisions if p.address == addr), None)
        print(f"check 3 {law_id} {addr}: {(p.text[:70] if p else 'MISSING')!r}")

    if args.rows:
        store = law_link.LawStore(args.out_dir)
        c, courts = Counter(), Counter()
        cand = []
        n = 0
        for path in sorted(glob.glob(args.rows)):
            for line in gzip.open(path, "rt", encoding="utf-8"):
                r = json.loads(line)
                n += 1
                if r.get("law_id") or not r.get("instrument_key"):
                    continue
                law = constitution.law_for_key(r["instrument_key"], r.get("provision"), r.get("text"))
                if not law:
                    if r["instrument_key"] in constitution.KEY_TO_LAW:
                        c[r["instrument_key"], "not_mapped_charter_number"] += 1
                    continue
                if not r.get("provision"):
                    c[r["instrument_key"], "no_provision"] += 1
                    continue
                res = law_link.link_row(law, r["provision"], store, r.get("text"))
                c[r["instrument_key"], res.status + (":" + res.cause if res.cause else "")] += 1
                if res.status != "not_linked":
                    courts[r["court"]] += 1
                    cand.append((r, law, res))
        for k, v in sorted(c.items()):
            print("rows", k, v)
        t = sum(courts.values())
        print(f"would link {t} of {n} export rows = {100 * t / n:.2f}%; by court {dict(courts)}")
        if args.blind_sample:
            import csv
            import random
            excl = set(Path(args.exclude_decisions).read_text().split()) if args.exclude_decisions else set()
            rnd = random.Random(args.seed)
            cand = [t for t in cand if str(t[0]["decision_id"]) not in excl]
            want = {"canada.charter": 0.6, "canada.constitution_act_1867": 0.2, "canada.constitution_act_1982": 0.2}
            pick = []
            for key, sh in want.items():
                pool = [t for t in cand if t[0]["instrument_key"] == key]
                for court, cs in (("FC", 0.4), ("FCA", 0.3), ("SCC", 0.3)):
                    sub = [t for t in pool if t[0]["court"] == court]
                    pick += rnd.sample(sub, min(round(args.blind_sample * sh * cs), len(sub)))
            rnd.shuffle(pick)
            base = Path(args.out_dir)
            with open(base / "const_blind_questions.csv", "w", newline="", encoding="utf-8") as fq, open(base / "const_blind_answers.csv", "w", newline="", encoding="utf-8") as fa:
                wq, wa = csv.writer(fq), csv.writer(fa)
                wq.writerow(["item", "court", "words_in_decision", "linked_law_id", "linked_law_title", "linked_provision", "linked_text_first_300", "link_status", "context_paragraph", "law_ok?", "provision_ok?", "note"])
                wa.writerow(["item", "decision_id", "paragraph", "start", "end", "extraction_rule", "instrument_key", "provision", "address"])
                for k, (r, law_id, res) in enumerate(pick, 1):
                    law = store.get(law_id)
                    wq.writerow([k, r["court"], r["text"], law_id, law.title if law else "", res.address or "", store.resolved_text(law_id, res.address)[:300] if res.address else "", res.status, "", "", "", ""])
                    wa.writerow([k, r["decision_id"], r.get("paragraph"), r.get("start"), r.get("end"), r.get("rule"), r["instrument_key"], r["provision"], res.address or ""])
            print(f"blind sample {len(pick)} rows; keys {Counter(t[0]['instrument_key'] for t in pick)}; courts {Counter(t[0]['court'] for t in pick)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
