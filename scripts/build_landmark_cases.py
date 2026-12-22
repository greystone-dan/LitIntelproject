"""Build the list of often-cited federal decisions the library does not hold (backend/pages show who cites them).

Reads an export of stored citation rows (JSON lines, gzip) and writes data/landmark_cases/landmark_cases_v1.json. Offline: no
database, no network. Each input line holds case_id, kind, identifiers, case_name, citation_text, target (the linked library
decision or null) and reason (why it is not linked).

One old decision is printed many ways ("157 F.T.R. 35", "[1998] F.C.J. No. 1425", "1998 CanLII 8667"). Two printings are one case
when they stand in the same citation at least twice, the first-named parties agree and the years are close. Only the identity of
each case is stored here; who cites it is always counted from the live citation tables.

    python scripts/build_landmark_cases.py --rows rows.jsonl.gz --min-citing 20
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.ingest_v2.title_check import _tokens  # noqa: E402

OUT = ROOT / "data" / "landmark_cases" / "landmark_cases_v1.json"
# Reports whose volume numbers restart every year: the year is part of the key. For the others the volume and page are enough.
_YEARLY = re.compile(r"^(\d{4}) (\d+ )?(FC|FCT|CF|FCR|RCF|SCR|RCS|CANLII|FCJ|ACF|FCA|SCC|SCJ|ACS) (\d+)$")
_VOLUME = re.compile(r"^(?:\d{4} )?(\d+ [A-Z][A-Z0-9]* \d+)$")
# "2001 FC 297" is "[2001] 2 F.C. 297" with its volume lost: the court's own numbers read FCT until 2003.
_LOST_VOLUME = re.compile(r"^(?:\d{1,3}|1\d{3}|200[0-2]) (?:FC|CF|FCR|RCF) \d+$")
_SAME = {"CF": "FC", "FCT": "FC", "FCR": "FC", "RCF": "FC", "ACF": "FCJ", "RCS": "SCR"}
_GENERIC = {
    "canada", "minister", "citizenship", "immigration", "attorney", "general", "queen", "crown", "majesty", "company", "ministre", "employment",
    "national", "revenue", "solicitor", "mci", "mei", "multiculturalism", "procureur", "citoyennete", "emploi", "l", "her", "re",
}
# First-named public bodies: such a case is known by the other party ("Canada (Human Rights Commission) v. Pathak" is Pathak).
_BODY = re.compile(r"^(?:Canada(?: \(.*\))?|R\.?|(?:The )?(?:Queen|King)|(?:The )?Minister of .*|Registrar of Trade.?Marks|(?:The )?Attorney General.*|M\.?N\.?R\.?)$", re.I)
# A numbered company whose number was lost ("Inc. v. Bohna", "Ontario Ltd. v. Canada") is not a usable name.
_BROKEN_NAME = re.compile(r"^(?:Inc|Ltd|Ltée|Corp|Co|Limited|(?:Ontario|Canada|Alberta|Québec|Quebec|B\.C\.) (?:Inc|Ltd|Ltée|Limited)|Ontario|Québec|Quebec|Alberta)\b\.?\s*(?:v\. |$)", re.I)
_MISSING = {"gap_pre2001_fc_fca", "gap_in_scope_not_held", "pre2001_not_held", "not_in_library"}
_ELSEWHERE = {"gap_other_court", "other_court_neutral", "gap_irb_tribunal"}
_APPEAL = re.compile(r"\(?\b(?:F\.?\s?C\.?\s?A\.?|C\.\s?A\.?|CA|CAF|C\.A\.F\.|Fed\.?\s?C\.?\s?A\.?|App\.?\s?D(?:iv)?\.?)\b", re.I)
_TRIAL = re.compile(r"\b(?:F\.?\s?C\.?\s?T\.?\s?D\.?|T\.\s?D\.?|TD|1re inst|T\.?r\.? Div|C\.F\. 1)", re.I)
_REPORT_NAMES = {
    "FTR": "FTR", "NR": "NR", "FC": "FC", "FCJ": "FCJ No", "CANLII": "CanLII", "IMMLR2D": "Imm LR (2d)", "IMMLR3D": "Imm LR (3d)", "IMMLR": "Imm LR",
    "DLR4TH": "DLR (4th)", "DLR3D": "DLR (3d)", "CPR3D": "CPR (3d)", "CPR4TH": "CPR (4th)", "CPR2D": "CPR (2d)",
}


def key_of(identifier: str) -> str | None:
    """The key two printings of one report share, or None for an identifier that does not name one decision."""
    text = re.sub(r"\s+", " ", identifier.strip()).upper()
    yearly = _YEARLY.match(text)
    if yearly:
        report = _SAME.get(yearly[3], yearly[3])
        if report == "FC" and not yearly[2] and int(yearly[1]) < 2001:
            return None  # the court numbered its decisions from 2001; "1998 FC 53" is a report citation whose volume was lost
        return f"{yearly[1]} {yearly[2] or ''}{report} {yearly[4]}"
    if "CARSWELL" in text or re.match(r"^\d+ (?:FC|CF|FCR|RCF|SCR|RCS|FCJ|ACF) \d+$", text):
        return None
    volume = _VOLUME.match(text)
    return volume[1] if volume and not re.match(r"^\d{4} ", volume[1]) else None


def _year(key: str) -> int | None:
    match = re.match(r"^(1[89]\d\d|20\d\d) ", key)
    return int(match[1]) if match else None


def _slug(name: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def _short_name(name: str) -> str:
    """"Cepeda-Gutierrez" from "Cepeda-Gutierrez v. Canada (…)"; the private party when the Crown is named first."""
    first, _, second = name.partition(" v. ")
    if second and _BODY.match(first):
        return name if _BODY.match(second) else second
    return re.sub(r"\s*\((?:Re|Canada)\)\s*$", "", first).strip()


def _printed(key: str) -> str:
    parts = key.split()
    if len(parts) == 3 and parts[1] in ("FC", "FCA", "SCC"):
        return key
    report = _REPORT_NAMES.get(parts[-2])
    if not report:
        return ""
    if parts[-2] == "FC":
        return f"[{parts[0]}] {parts[1]} FC {parts[-1]}"
    if parts[-2] == "FCJ":
        return f"[{parts[0]}] FCJ No {parts[-1]}"
    return f"{parts[0]} {report} {parts[-1]}"


def _tidy_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name.replace("’", "'")).strip(" ,;")
    name = re.sub(r"\s+(?:v|c|vs)\.?\s+", " v. ", name, count=1)
    name = re.sub(r"\s+cited?$", "", name)
    return name


def build(lines, min_citing: int) -> list[dict]:
    decisions: dict[str, set[int]] = defaultdict(set)
    raw: dict[str, set[str]] = defaultdict(set)
    names: dict[str, Counter] = defaultdict(Counter)
    reasons: dict[str, Counter] = defaultdict(Counter)
    courts: dict[str, Counter] = defaultdict(Counter)
    linked: Counter = Counter()
    pairs: Counter = Counter()
    for line in lines:
        row = json.loads(line)
        keys: list[str] = []
        for identifier in row["identifiers"]:
            key = key_of(identifier)
            if key:
                raw[key].add(identifier)
                if key not in keys:
                    keys.append(key)
        for key in keys:
            decisions[key].add(row["case_id"])
            reasons[key][row["reason"]] += 1
            linked[key] += row["target"] is not None
            if row["kind"] == "case" and row["case_name"]:
                names[key][_tidy_name(row["case_name"])] += 1
                text = row["citation_text"]
                courts[key]["FCA" if _APPEAL.search(text) else "FC" if _TRIAL.search(text) else ""] += 1
        if row["kind"] == "case" and len(keys) <= 4:
            pairs.update(tuple(sorted((a, b))) for i, a in enumerate(keys) for b in keys[:i])

    def party(key: str) -> set[str]:
        words: Counter = Counter()
        for name, count in names[key].items():
            for word in set(_tokens(name)) - _GENERIC:
                words[word] += count
        total = sum(names[key].values()) or 1
        return {word for word, count in words.items() if count / total >= 0.4}

    parties = {key: party(key) for key in decisions}
    parent: dict[str, str] = {}

    def find(key: str) -> str:
        parent.setdefault(key, key)
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for (a, b), together in sorted(pairs.items(), key=lambda item: (-item[1], item[0])):
        smaller = min(len(decisions[a]), len(decisions[b]))
        if (together < 2 and smaller > 2) or together < 0.03 * smaller:
            continue
        if parties[a] and parties[b] and not parties[a] & parties[b]:
            continue
        if _year(a) and _year(b) and abs(_year(a) - _year(b)) > 2:
            continue
        parent[find(a)] = find(b)

    groups: dict[str, list[str]] = defaultdict(list)
    for key in decisions:
        groups[find(key)].append(key)
    cases, slugs = [], set()
    for keys in groups.values():
        citing = set().union(*(decisions[key] for key in keys))
        why = sum((reasons[key] for key in keys), Counter())
        missing, elsewhere = sum(why[r] for r in _MISSING), sum(why[r] for r in _ELSEWHERE)
        if len(citing) < min_citing or sum(linked[k] for k in keys) >= 0.2 * sum(why.values()) or missing < max(1, elsewhere):
            continue
        name_counts = Counter({n: v for n, v in sum((names[key] for key in keys), Counter()).items() if not _BROKEN_NAME.match(n)})
        if not name_counts:
            continue
        name = max(name_counts, key=lambda n: (name_counts[n], len(n)))
        keys.sort(key=lambda k: (-len(decisions[k]), k))
        keys = [key for i, key in enumerate(keys) if i == 0 or len(decisions[key]) >= 2]
        # The year of the decision: from its court or CanLII number, else as printed beside a report ("(1993), 160 N.R. 315"). A bracketed
        # report year ("[1994] 1 F.C. 589") can be a year late, so it only goes into the page address.
        dated = [k for k in keys if " FCJ " in k] or [k for k in keys if " CANLII " in k or re.match(r"^\d{4} FCA? \d+$", k)]
        printed = Counter(_year(i) for key in keys if not _year(key) for i in raw[key] if _year(i))
        year = _year(dated[0]) if dated else printed.most_common(1)[0][0] if printed else None
        court = sum((courts[key] for key in keys), Counter())
        known = court["FCA"] + court["FC"]
        case = {
            "slug": "", "name": name, "short": _short_name(name), "year": year, "_year": year or next((_year(k) for k in keys if _year(k)), None),
            "court": ("FCA" if court["FCA"] >= 0.7 * known else "FC" if court["FC"] >= 0.7 * known else None) if known >= 3 else None,
            "citations": [_printed(k) for k in keys if _printed(k) and len(decisions[k]) >= 0.03 * len(decisions[keys[0]])][:4],
            "keys": sorted(set().union(*(raw[key] for key in keys)) - {i for key in keys for i in raw[key] if _LOST_VOLUME.match(i)}),
            "citing_when_built": len(citing), "_citing": citing, "_series": {k.split()[-2] for k in keys},
        }
        if case["citations"]:
            cases.append(case)
    # One case whose printings never stand together ("[1999] F.C.J. No. 1438" and "175 F.T.R. 116"): same name, same year, no report in
    # common, and a name that no third case has.
    same_name: dict[str, list[dict]] = defaultdict(list)
    for case in cases:
        same_name[case["name"].lower()].append(case)
    for pair in same_name.values():
        if len(pair) == 2 and pair[0]["year"] and pair[0]["year"] == pair[1]["year"] and not pair[0]["_series"] & pair[1]["_series"]:
            keep, drop = sorted(pair, key=lambda c: -c["citing_when_built"])
            keep["_citing"] |= drop["_citing"]
            keep.update(citing_when_built=len(keep["_citing"]), keys=sorted({*keep["keys"], *drop["keys"]}), court=keep["court"] or drop["court"], citations=(keep["citations"] + drop["citations"])[:4])
            cases.remove(drop)
    for case in cases:
        del case["_citing"], case["_series"]
    cases.sort(key=lambda c: (-c["citing_when_built"], c["name"]))
    for case in cases:
        slug = base = _slug(f"{case['short']} {case.pop('_year') or ''}")
        n = 2
        while slug in slugs:
            slug, n = f"{base}-{n}", n + 1
        slugs.add(slug)
        case["slug"] = slug
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--rows", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--min-citing", type=int, default=20)
    args = parser.parse_args()
    with gzip.open(args.rows, "rt", encoding="utf-8") as lines:
        cases = build(lines, args.min_citing)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    body = ",\n".join(json.dumps(case, ensure_ascii=False) for case in cases)
    args.out.write_text('{"version": 1, "min_citing": %d, "cases": [\n%s\n]}\n' % (args.min_citing, body), encoding="utf-8")
    print(f"{len(cases)} cases written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
