"""Build the compact Justice Canada laws index used by backend/ingest_v2/statute_check.py.

Offline, read-only, no database, no network. Input: a checkout of https://github.com/justicecanada/laws-lois-xml
(Open Government Licence - Canada). Output: data/statute_index/doj_laws_index.json.gz and doj_laws_index.meta.json.

    python scripts/build_statute_index.py PATH_TO_laws-lois-xml [--out data/statute_index]

The commit of the checkout is recorded in the output so the index is pinned to a known version of the laws.
"""

from __future__ import annotations

import argparse
import datetime
import re
import gzip
import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

LIMS = "{http://justice.gc.ca/lims}"


def _sections(root: ET.Element) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for sec in root.iter("Section"):
        label = (sec.findtext("Label") or "").strip()
        if label:
            subs = [s for s in ((x.findtext("Label") or "").strip() for x in sec.iter("Subsection")) if s]
            # the same section number can occur twice (e.g. in a schedule): keep the union
            out[label] = sorted(set(out.get(label, [])) | set(subs), key=lambda v: (len(v), v))
    return out


def _section_dates(root: ET.Element) -> dict[str, str]:
    """Current wording of each section: the date it came into force in its present form (max if a label repeats)."""
    out: dict[str, str] = {}
    for sec in root.iter("Section"):
        label = (sec.findtext("Label") or "").strip()
        d = (sec.get(LIMS + "inforce-start-date") or "")[:10]
        if label and d and d > out.get(label, ""):
            out[label] = d
    return out


_MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], 1)}


def _act_dates(root: ET.Element) -> dict[str, str]:
    """Assent date (BillHistory) and the "in force <date>" date from the reader's note, when the XML has them."""
    out: dict[str, str] = {}
    for st in root.iter("Stages"):
        if st.get("stage") == "assented-to":
            dt = st.find("Date")
            if dt is not None:
                try:
                    out["a"] = datetime.date(int(dt.findtext("YYYY")), int(dt.findtext("MM")), int(dt.findtext("DD"))).isoformat()
                except (TypeError, ValueError):
                    pass
    ident = root.find("Identification")
    note = "".join(ident.find("ReaderNote").itertext()) if ident is not None and ident.find("ReaderNote") is not None else ""
    m = re.search(r"in force ([A-Z][a-z]+) (\d{1,2}), (\d{4})", note)
    if m and m.group(1) in _MONTHS:
        out["n"] = datetime.date(int(m.group(3)), _MONTHS[m.group(1)], int(m.group(2))).isoformat()
    return out


def build(laws_dir: Path) -> dict:
    laws: dict[str, dict] = {}
    for sub, kind in (("acts", "act"), ("regulations", "reg")):
        for path in sorted((laws_dir / "eng" / sub).glob("*.xml")):
            try:
                root = ET.parse(path).getroot()
            except ET.ParseError:
                continue
            title = (root.findtext(".//ShortTitle") or root.findtext(".//Title") or "").strip()
            laws[f"{sub}/{path.stem}"] = {
                "t": title,
                "k": kind,
                "y": (root.get(LIMS + "inforce-start-date") or "")[:4],
                "s": _sections(root),
                "d": _section_dates(root),
                **_act_dates(root),
            }
    # Official numbers from the lookup list, so SOR/xx-yy and chapter numbers resolve to a file.
    numbers: dict[str, str] = {}
    lookup = ET.parse(laws_dir / "lookup" / "lookupfull.xml").getroot()
    for tag, sub, fld in (("Statute", "acts", "ChapterNumber"), ("Regulation", "regulations", "AlphaNumber")):
        for e in lookup.iter(tag):
            if e.findtext("Language") != "en":
                continue
            num = (e.findtext(fld) or "").strip()
            law_id = f"{sub}/{num.replace('/', '-')}"
            if num and law_id in laws:
                numbers[num] = law_id
                short = (e.findtext("ShortTitle") or e.findtext("Title") or "").strip()
                if short:
                    laws[law_id]["t"] = short
    return {"laws": laws, "numbers": numbers}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("laws_dir")
    ap.add_argument("--out", default="data/statute_index")
    args = ap.parse_args(argv)
    laws_dir = Path(args.laws_dir)
    commit = subprocess.run(["git", "-C", str(laws_dir), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    index = build(laws_dir)
    index["meta"] = {
        "source": "https://github.com/justicecanada/laws-lois-xml",
        "licence": "Open Government Licence - Canada",
        "commit": commit,
        "laws": len(index["laws"]),
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(index, separators=(",", ":"), ensure_ascii=False, sort_keys=True).encode("utf-8")
    gz = out / "doj_laws_index.json.gz"
    gz.write_bytes(gzip.compress(blob, mtime=0))
    meta = dict(index["meta"], sha256=hashlib.sha256(gz.read_bytes()).hexdigest())
    (out / "doj_laws_index.meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
