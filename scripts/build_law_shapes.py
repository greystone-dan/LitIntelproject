"""Build two files from the pinned Justice XML and the public A2AJ canadian-laws dataset (offline): data/statute_index/law_shapes.json.gz, the addresses of every stored federal law
plus a hash of each provision's first words, and law_words.json.gz, the few most telling word stems of each section (which subject it is on).

    python scripts/build_law_shapes.py --xml-root XML --laws-parquet DIR [--workers 4]

No law text is written: addresses, hashes, and unordered word stems. backend/ingest_v2/lawref/shapes.py reads the file.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import multiprocessing
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.ingest_v2.lawref import text  # noqa: E402
from backend.ingest_v2.lawref.shapes import code, fingerprint, stems  # noqa: E402


KEEP = 14


def one(path: str) -> tuple[str, str, dict[str, Counter]]:
    from backend.ingest_v2 import laws

    p = Path(path)
    law = laws.read_law(p.read_bytes(), p.stem)
    out, seen = [], set()
    words: dict[str, Counter] = {}
    for q in law.provisions:
        if q.zone != "body" or not q.address or q.address in seen or '"' in q.address:
            continue
        seen.add(q.address)
        out.append(f"{q.address}|{fingerprint(q.text) or ''}")
        c = words.setdefault(q.address.split("(", 1)[0], Counter())
        c.update(stems(q.text))
        c.update(stems(q.marginal_note or "") * 3)
    return f"{p.parent.name}/{p.stem}", "\n".join(out), words


_LEAD = re.compile(r"\s*((?:\((?:\d{1,3}(?:\.\d{1,3})?|[a-zA-Z]{1,4}(?:\.\d{1,2})?)\)\s*)*)(?:([a-z]{1,2}(?:\.\d{1,2})?)\)\s*)?")


def lines_of(sections: str) -> tuple[list[str], dict[str, Counter]]:
    """(["34(1)|hash", ...], {"34": stems}) of one law given as {"34": "(1) text\n\na) text"}: the French federal text, provincial Acts."""
    out: list[str] = []
    words: dict[str, Counter] = {}
    for sec, body in json.loads(sections).items():
        if not re.fullmatch(r"[\w.-]{1,12}", sec) or not sec[0].isdigit():
            continue
        out.append(sec + "|")
        c = words.setdefault(sec, Counter())
        base: list[str] = []
        for ln in re.split(r"\n+", text.clean(body)):
            m = _LEAD.match(ln)
            subs = re.findall(r"\(([^()]+)\)", m.group(1)) + ([m.group(2)] if m.group(2) else [])
            if subs:
                base = subs if subs[0][0].isdigit() or not base or not base[0][0].isdigit() else base[:1] + subs
            c.update(stems(ln))
            h = fingerprint(ln[m.end():].replace("*", ""))
            if h:
                out.append(sec + "".join(f"({x})" for x in base) + "|" + h)
    return out, words


def other_texts(parquet_dir: Path) -> tuple[dict[str, str], dict[str, str]]:
    """(Justice law id -> French sections, provincial Act id -> sections) from the public A2AJ canadian-laws dataset."""
    import duckdb

    from scripts.build_law_names import provincial_id

    db, french, provincial = duckdb.connect(), {}, {}
    for kind, f in (("acts", "leg_FED"), ("regulations", "reg_FED")):
        for url, sec in db.execute(f"select source_url_en, unofficial_sections_fr from '{parquet_dir}/{f}.parquet' where unofficial_sections_fr is not null").fetchall():
            french[f"{kind}/{unquote(url).rsplit('/', 1)[-1].removesuffix('.xml')}"] = sec
    seen: set = set()
    for ds, cit, en, sec in db.execute(f"select dataset, citation_en, name_en, unofficial_sections_en from '{parquet_dir}/leg_*.parquet' where dataset not like '%FED' order by 1,2").fetchall():
        law_id, _ = provincial_id(ds, cit, en, seen)
        seen.add(law_id)
        if sec:
            provincial[law_id] = sec
    return french, provincial


def telling(all_words: dict[str, dict[str, Counter]], french: dict[str, dict[str, Counter]]) -> dict:
    """For each section the KEEP stems (and as many French ones) that set it apart: often in the section, rare across the sections of all laws."""
    df = Counter(w for part in (all_words, french) for law in part.values() for c in law.values() for w in c)
    n = sum(len(law) for law in all_words.values())
    vocab = sorted(w for w, k in df.items() if k >= 2)
    ids = {w: i for i, w in enumerate(vocab)}
    laws = {}
    for law, secs in all_words.items():
        rows = []
        for sec, c in secs.items():
            best: list[str] = []
            for cc in (c, french.get(law, {}).get(sec, {})):
                best += [w for w in sorted((w for w in cc if w in ids), key=lambda w: (-(1 + math.log(cc[w])) * math.log(n / df[w]), w))[:KEEP] if w not in best]
            if best:
                rows.append(sec + "|" + "".join(code(ids[w]) for w in best))
        laws[law] = "\n".join(rows)
    return {"n": n, "vocab": vocab, "df": [df[w] for w in vocab], "laws": laws}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xml-root", required=True)
    ap.add_argument("--laws-parquet", required=True)
    ap.add_argument("--cited", default=str(ROOT / "data" / "statute_index" / "law_ids_cited.json"), help="JSON list of law ids the library cites; French and provincial parts are kept for these only")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default=str(ROOT / "data" / "statute_index" / "law_shapes.json.gz"))
    ap.add_argument("--words-out", default=str(ROOT / "data" / "statute_index" / "law_words.json.gz"))
    a = ap.parse_args()
    files = [str(p) for k in ("acts", "regulations") for p in sorted((Path(a.xml_root) / "eng" / k).glob("*.xml"))]
    with multiprocessing.Pool(a.workers) as pool:
        got = list(pool.imap(one, files, chunksize=20))
        laws = {k: v for k, v, _ in got}
        words = {k: w for k, _, w in got}
        french, provincial = other_texts(Path(a.laws_parquet))
        if a.cited:  # laws no decision has cited keep only their English part: the file stays small
            cited = set(json.loads(Path(a.cited).read_text()))
            french, provincial = ({k: v for k, v in d.items() if k in cited} for d in (french, provincial))
        fr = dict(zip(french, pool.imap(lines_of, french.values(), chunksize=20)))
        pr = dict(zip(provincial, pool.imap(lines_of, provincial.values(), chunksize=20)))
    fr_words = {}
    for k, (lines, w) in fr.items():
        if k in laws:
            have = {x.split("|")[0] for x in laws[k].split("\n")}
            laws[k] += "\n" + "\n".join(x for x in dict.fromkeys(lines) if not x.endswith("|") and x.split("|")[0] in have)
            fr_words[k] = w
    for k, (lines, w) in pr.items():
        laws[k] = "\n".join(dict.fromkeys(x.split("|")[0] + "|" if k.startswith("prov/QC/") or "(" in x.split("|")[0] else x for x in lines))
        if not k.startswith("prov/QC/"):
            words[k] = w
    for path, obj in ((a.out, {"laws": laws}), (a.words_out, telling(words, fr_words))):
        with open(path, "wb") as fh, gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as gz:
            gz.write(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode())
    print(len(laws), "laws,", sum(v.count("\n") + 1 for v in laws.values() if v), "addresses,", Path(a.out).stat().st_size, "bytes; words", Path(a.words_out).stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
