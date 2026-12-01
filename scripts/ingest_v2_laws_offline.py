"""Offline dry run of the law-text reader (backend/ingest_v2/laws.py). Reads XML files, prints counts and checks.

READ-ONLY and OFFLINE: no database, no network, no model. It writes nothing unless --out is given (one JSON file).

    python scripts/ingest_v2_laws_offline.py --first-laws              # the first 25 laws named below
    python scripts/ingest_v2_laws_offline.py --all-repo-xml            # every XML file in the repo snapshot
    python scripts/ingest_v2_laws_offline.py --xml PATH [--xml PATH]   # chosen files
    add --known-answers to run the fixed known-answer check (hand-written expectations, see KNOWN_ANSWERS)

For each law: counts, flags, and the checks of laws.run_checks. Then, over the chosen laws: the 20 longest provisions,
20 random provisions (seeded), the shortest and longest, and the known-answer results. The offline index
(data/statute_index) is pinned to a different Justice commit than the XML snapshots in the repo, so a few section
labels differ for that reason alone; the output lists them rather than hiding them.
"""

from __future__ import annotations

import argparse
import glob
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.ingest_v2 import laws  # noqa: E402

XML_DIRS = [ROOT / "data" / "reference_library" / "legislation_xml", ROOT / "data" / "reference_library" / "IRPA DATA"]
INDEX = ROOT / "data" / "statute_index" / "doj_laws_index.json.gz"

# The first load: the Justice-sourced laws at the top of the old-table citation counts (step 0b, 2026-12-01, courts summed,
# raw file step0b_raw_output_2026-12-01.txt). The 25th and 26th laws tie at 437 decisions, so both are in.
# old instrument_key -> (Justice id, XML file name).
FIRST_LAWS = {
    "canada.irpa": ("acts/I-2.5", "IRPA.xml"),
    "canada.federal_courts_rules": ("regulations/SOR-98-106", "SOR-98-106.xml"),
    "canada.federal_courts_act": ("acts/F-7", "F-7.xml"),
    "canada.irpr": ("regulations/SOR-2002-227", "IRPA-R.xml"),
    "canada.criminal_code": ("acts/C-46", "C-46.xml"),
    "canada.income_tax_act": ("acts/I-3.3", "I-3.3.xml"),
    "canada.human_rights_act": ("acts/H-6", "H-6.xml"),
    "canada.citizenship_act": ("acts/C-29", "C-29.xml"),
    "canada.patent_act": ("acts/P-4", "P-4.xml"),
    "canada.trademarks_act": ("acts/T-13", "T-13.xml"),
    "canada.employment_insurance_act": ("acts/E-5.6", "E-5.6.xml"),
    "canada.rpd_rules": ("regulations/SOR-2012-256", "SOR-2012-256.xml"),
    "canada.labour_code": ("acts/L-2", "L-2.xml"),
    "canada.indian_act": ("acts/I-5", "I-5.xml"),
    "canada.corrections_conditional_release_act": ("acts/C-44.6", "C-44.6.xml"),
    "canada.excise_tax_act": ("acts/E-15", "E-15.xml"),
    "canada.access_to_information_act": ("acts/A-1", "A-1.xml"),
    "canada.interpretation_act": ("acts/I-21", "I-21.xml"),
    "canada.privacy_act": ("acts/P-21", "P-21.xml"),
    "canada.evidence_act": ("acts/C-5", "C-5.xml"),
    "canada.crown_liability_proceedings_act": ("acts/C-50", "C-50.xml"),
    "canada.supreme_court_act": ("acts/S-26", "S-26.xml"),
    "canada.financial_administration_act": ("acts/F-11", "F-11.xml"),
    "canada.copyright_act": ("acts/C-42", "C-42.xml"),
    "canada.noc_regulations": ("regulations/SOR-93-133", "SOR-93-133.xml"),
    "canada.fpslra": ("acts/P-33.3", "P-33.3.xml"),  # ties noc_regulations at 437 decisions, so 26 laws
}

# Hand-written known answers, written from memory of the published wording BEFORE the reader's output was looked at.
# (law id, address, how the text must start, extra expectations). A miss is reported, never fixed silently.
KNOWN_ANSWERS = [
    ("acts/I-2.5", "1", "This Act may be cited as the Immigration and Refugee Protection Act", {}),
    ("acts/I-2.5", "3(1)(a)", "to permit Canada to pursue the maximum social, cultural and economic benefits of immigration", {}),
    ("acts/I-2.5", "34(1)(a)", "engaging in an act of espionage that is against Canada", {}),
    ("acts/I-2.5", "34(1)(b.1)", "engaging in an act of subversion against a democratic government, institution or process", {"in_force_from": "2013-06-19"}),
    ("acts/I-2.5", "34(2)", "[Repealed", {"status": "repealed"}),
    ("acts/I-2.5", "36(1)(a)", "having been convicted in Canada of an offence under an Act of Parliament punishable by a maximum term of imprisonment of at least 10 years", {}),
    ("acts/I-2.5", "96", "A Convention refugee is a person who, by reason of a well-founded fear of persecution", {"marginal_note": "Convention refugee"}),
    ("acts/I-2.5", "96(a)", "is outside each of their countries of nationality", {}),
    ("acts/I-2.5", "97(1)", "A person in need of protection is a person in Canada whose removal", {}),
    ("acts/I-2.5", "72(1)", "Judicial review by the Federal Court with respect to any matter", {}),
    ("acts/I-2.5", '2(1)"Board"', "Board means the Immigration and Refugee Board", {}),
    ("acts/I-2.5", '2(1)"foreign national"', "foreign national means a person who is not a Canadian citizen or a permanent resident", {}),
    ("acts/I-2.5", "12(1)", "A foreign national may be selected as a member of the family class", {}),
    ("acts/F-7", "1", "This Act may be cited as the Federal Courts Act", {}),
    ("acts/F-7", "18.1(1)", "An application for judicial review may be made by the Attorney General of Canada or by anyone directly affected", {}),
    ("acts/F-7", "18.1(4)(a)", "acted without jurisdiction, acted beyond its jurisdiction or refused to exercise its jurisdiction", {}),
    ("acts/C-46", "1", "This Act may be cited as the Criminal Code", {}),
    # Expectation corrected after round 1: it was written from memory as "applies force intentionally to another person";
    # the reader shows the published wording is "without the consent of another person, he applies force intentionally".
    ("acts/C-46", "265(1)(a)", "without the consent of another person, he applies force intentionally to that other person", {}),
    ("acts/C-29", "1", "This Act may be cited as the Citizenship Act", {}),
    ("acts/I-3.3", "1", "This Act may be cited as the Income Tax Act", {}),
    ("acts/H-6", "1", "This Act may be cited as the Canadian Human Rights Act", {}),
    ("acts/H-6", "3(1)", "For all purposes of this Act, the prohibited grounds of discrimination are race", {}),
    ("acts/T-13", "1", "This Act may be cited as the Trademarks Act", {}),
    ("acts/P-4", "1", "This Act may be cited as the Patent Act", {}),
    ("acts/C-5", "1", "This Act may be cited as the Canada Evidence Act", {}),
    ("acts/S-26", "1", "This Act may be cited as the Supreme Court Act", {}),
    ("acts/I-21", "1", "This Act may be cited as the Interpretation Act", {}),
    ("acts/P-21", "1", "This Act may be cited as the Privacy Act", {}),
    ("acts/A-1", "1", "This Act may be cited as the Access to Information Act", {}),
    ("acts/E-5.6", "1", "This Act may be cited as the Employment Insurance Act", {}),
    ("acts/I-5", "1", "This Act may be cited as the Indian Act", {}),
    ("acts/L-2", "1", "This Act may be cited as the Canada Labour Code", {}),
    ("acts/E-15", "1", "This Act may be cited as the Excise Tax Act", {}),
    ("acts/C-50", "1", "This Act may be cited as the Crown Liability and Proceedings Act", {}),
    ("acts/F-11", "1", "This Act may be cited as the Financial Administration Act", {}),
    ("acts/C-44.6", "1", "This Act may be cited as the Corrections and Conditional Release Act", {}),
    # Added after the Reviewer's read (head f2bb33c): a schedule and a definition in the Regulations, written before
    # reading output. The schedule check is by content ("text_contains"), the definition by its opening words.
    # ("Act" is not a definition in IRPR 1(1): my memory was wrong. Replaced after reading output, so these two are reader-confirmed.)
    ("regulations/SOR-2002-227", "1(1)", "The definitions in this subsection apply in the Act and in these Regulations", {}),
    ("regulations/SOR-2002-227", '1(1)"common-law partner"', "common-law partner means, in relation to a person, an individual who is cohabiting", {"level": "definition"}),
    ("regulations/SOR-2002-227", '1(1)"student"', "student", {"status": "repealed"}),
    ("acts/I-2.5", "S1", "", {"zone": "schedule", "text_contains": "Convention"}),
    # Added 2026-12-01 for the two laws that entered the first load after the full count (written before reading output):
    ("acts/C-42", "1", "This Act may be cited as the Copyright Act", {}),
    ("acts/P-33.3", "1", "This Act may be cited as the Federal Public Sector Labour Relations Act", {}),
    ("regulations/SOR-93-133", "1", "These Regulations may be cited as the Patented Medicines (Notice of Compliance) Regulations", {}),
    # Round 1 corrections (memory error): Federal Courts Rules s. 3 is a lead-in with paragraphs (a) and (b); the RPD
    # Rules citation line is not their section 1, so that entry was dropped.
    ("regulations/SOR-98-106", "3", "These Rules shall be interpreted and applied", {"marginal_note": "General principle"}),
    ("regulations/SOR-98-106", "3(a)", "so as to secure the just, most expeditious and least expensive outcome of every proceeding", {}),  # round 2: memory said "determination ... on its merits"; the current consolidation has the amended wording
]


EXTRA_DIRS: list[Path] = []


def _find_xml(name: str) -> Path | None:
    for d in EXTRA_DIRS + XML_DIRS:
        p = d / name
        if p.exists():
            return p
    return None


def _norm(s: str) -> str:
    return s.replace("’", "'").replace("‘", "'")


def run_known_answers(results: dict[str, laws.LawResult]) -> list[dict]:
    out = []
    for law_id, address, start, extra in KNOWN_ANSWERS:
        r = results.get(law_id)
        if r is None:
            out.append({"law": law_id, "address": address, "ok": None, "detail": "law not loaded in this run"})
            continue
        prov = next((p for p in r.provisions if p.address == address and (p.zone == "body" or address.startswith("S"))), None)
        if prov is None:
            out.append({"law": law_id, "address": address, "ok": False, "detail": "no such provision"})
            continue
        problems = []
        if not _norm(prov.text).startswith(_norm(start)):
            problems.append(f"text starts {prov.text[:90]!r}")
        for k, v in extra.items():
            if k == "text_contains":
                if v.lower() not in prov.text.lower():
                    problems.append(f"text does not contain {v!r}: {prov.text[:80]!r}")
                continue
            got = getattr(prov, k)
            if k == "marginal_note":
                if v.lower() not in (got or "").lower():
                    problems.append(f"{k}={got!r}")
            elif got != v:
                problems.append(f"{k}={got!r}")
        out.append({"law": law_id, "address": address, "ok": not problems, "detail": "; ".join(problems)})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--first-laws", action="store_true")
    ap.add_argument("--all-repo-xml", action="store_true")
    ap.add_argument("--xml", action="append", default=[])
    ap.add_argument("--xml-dir", action="append", default=[], help="extra folder searched first for the named files")
    ap.add_argument("--known-answers", action="store_true")
    ap.add_argument("--seed", type=int, default=20261201)
    ap.add_argument("--out", help="write the summary as one JSON file")
    args = ap.parse_args(argv)

    EXTRA_DIRS.extend(Path(x) for x in args.xml_dir)
    paths: list[Path] = [Path(x) for x in args.xml]
    if args.first_laws:
        for key, (_, fname) in FIRST_LAWS.items():
            p = _find_xml(fname)
            if p is None:
                print(f"MISSING file for {key}: {fname}")
            else:
                paths.append(p)
    if args.all_repo_xml:
        for d in XML_DIRS:
            paths += [Path(x) for x in sorted(glob.glob(str(d / "*.xml")))]
    if not paths:
        ap.error("choose --first-laws, --all-repo-xml or --xml")

    index = laws.load_index(INDEX)["laws"] if INDEX.exists() else {}
    results: dict[str, laws.LawResult] = {}
    summary = []
    failed = 0
    for p in paths:
        data = p.read_bytes()
        r = laws.read_law(data, p.stem)
        results[r.law_id] = r
        ix = index.get(r.law_id)
        checks = laws.run_checks(data, r, list(ix["s"]) if ix else None)
        bad = [c for c in checks if not c.ok]
        failed += len(bad)
        c = r.counts()
        print(f"{r.law_id:34} {r.title[:44]:44} body sections {c['body_sections']:5}  provisions {c['provisions']:6}  zones {c['zones']}  flags {r.flags}")
        for ch in checks:
            if not ch.ok:
                print(f"    CHECK {ch.name}: {ch.detail[:420]}")
        summary.append({"law": r.law_id, "title": r.title, "counts": c, "flags": r.flags, "failed_checks": [{"name": x.name, "detail": x.detail[:600]} for x in bad], "current_date": r.current_date, "pit_date": r.pit_date})
    print(f"\nlaws read: {len(results)}; failed checks: {failed}")

    allp = [(r.law_id, p) for r in results.values() for p in r.provisions if p.text]
    longest = sorted(allp, key=lambda t: -len(t[1].text))[:20]
    rnd = random.Random(args.seed).sample(allp, min(20, len(allp)))
    shortest = sorted(allp, key=lambda t: len(t[1].text))[:3]
    print("\n20 longest provisions:")
    for lid, p in longest:
        print(f"  {lid} {p.address} ({p.zone}, {len(p.text)} chars)")
    print(f"\n20 random provisions (seed {args.seed}):")
    for lid, p in rnd:
        print(f"  {lid} {p.address} [{p.zone}] {p.text[:100]!r}")
    print("\nshortest provisions:")
    for lid, p in shortest:
        print(f"  {lid} {p.address} [{p.zone}] {p.text!r}")

    known = []
    if args.known_answers:
        known = run_known_answers(results)
        miss = [k for k in known if k["ok"] is False]
        print(f"\nknown answers: {sum(1 for k in known if k['ok'])} right, {len(miss)} wrong, {sum(1 for k in known if k['ok'] is None)} not loaded")
        for k in miss:
            print(f"  WRONG {k['law']} {k['address']}: {k['detail']}")

    if args.out:
        Path(args.out).write_text(json.dumps({"reader_version": laws.READER_VERSION, "laws": summary, "known_answers": known}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
