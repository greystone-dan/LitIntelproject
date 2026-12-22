"""Build data/statute_index/law_names.json.gz: every law name the law reference reader knows (offline).

Input: the pinned Justice XML root (eng/acts, eng/regulations), the French Act titles of data/statute_index/doj_laws_index.json.gz, the
provincial and territorial Act lists of the public A2AJ canadian-laws dataset (titles and citations only, no law text), and names
collected from decisions (--mined, see build notes in the output's meta).

    python scripts/build_law_names.py --xml-root XML --laws-parquet DIR --out data/statute_index/law_names.json.gz
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.ingest_v2.lawref import cites, text  # noqa: E402

TAG = re.compile(r"<[^>]+>")


def _tag(head: str, name: str) -> str:
    m = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", head, re.S)
    return re.sub(r"\s+", " ", TAG.sub("", m.group(1))).strip() if m else ""


def justice(xml_root: Path) -> tuple[dict, dict]:
    """(law id -> [title, kind, other names, enabling Act ids], annual chapter "2001:27" -> Act ids)."""
    laws, annual = {}, {}
    for kind in ("acts", "regulations"):
        for p in sorted((xml_root / "eng" / kind).glob("*.xml")):
            head = p.read_text(encoding="utf-8-sig", errors="replace")[:9000]
            long, short, run = _tag(head, "LongTitle"), _tag(head, "ShortTitle"), _tag(head, "RunningHead")
            title = short or long or run
            names = [x for x in (short, long if (kind == "regulations" or not short) else "") if x]
            en = re.search(r"<EnablingAuthority.*?</EnablingAuthority>", head, re.S)
            parents = re.findall(r'reference-type="act"[^>]*link="([^"]+)"', en.group(0)) if en else []
            law_id = f"{kind}/{p.stem}"
            laws[law_id] = [title, "act" if kind == "acts" else "reg", names, [f"acts/{x}" for x in parents]]
            for num, year in re.findall(r"<AnnualStatuteNumber[^>]*>(.*?)</AnnualStatuteNumber>\s*<YYYY>(.*?)</YYYY>", head, re.S)[:1]:
                ch = re.match(r"\s*(\d+)", num)
                if ch and "Supp" not in num:
                    annual.setdefault(f"{year.strip()[:4]}:{ch.group(1)}", []).append(law_id)
    return laws, annual


def _fr_ontario(t: str) -> str:
    """"divulgation des traitements (Loi de 1996 sur la)" -> "Loi de 1996 sur la divulgation des traitements"."""
    m = re.match(r"(.*?)\s*\((Loi[^()]*|Code[^()]*)\)\s*$", t)
    return f"{m.group(2)} {m.group(1)}" if m else t


def french_titles(parquet_dir: Path) -> dict[str, str]:
    """Justice law id -> French title, from the federal rows (their source address ends in the Justice file name)."""
    import duckdb

    out = {}
    for kind, f in (("acts", "leg_FED"), ("regulations", "reg_FED")):
        for url, fr in duckdb.connect().execute(f"select source_url_en, name_fr from '{parquet_dir}/{f}.parquet' where name_fr is not null").fetchall():
            out[f"{kind}/{unquote(url).rsplit('/', 1)[-1].removesuffix('.xml')}"] = fr
    return out


def enacting_sections(parquet_dir: Path) -> dict[str, list[str]]:
    """Justice law id -> sections of the omnibus Act that enacted it ("SC 2003, c 22, s 2" enacted one of its laws): not sections of the law."""
    import duckdb

    out = {}
    for url, cit in duckdb.connect().execute(f"select source_url_en, citation_en from '{parquet_dir}/leg_FED.parquet' where citation_en like '%, s%'").fetchall():
        m = re.search(r", ss? ([\d., and]+)$", cit)
        if m:
            out[f"acts/{unquote(url).rsplit('/', 1)[-1].removesuffix('.xml')}"] = re.findall(r"\d+(?:\.\d+)?", m.group(1))
    return out


def provincial_id(dataset: str, cit: str, en: str, taken) -> tuple[str, "cites.Cite | None"]:
    prov = dataset.split("-")[1]
    c = cites.match(text.clean(cit), 0)
    num = c.number if c else re.sub(r"\W+", "-", cit)
    law_id = f"prov/{prov}/{num}" if c and c.revision else f"prov/{prov}/{(c.year if c else '')}-{num}"
    return (law_id + "-" + re.sub(r"\W+", "", en)[:12] if law_id in taken else law_id), c


def provincial_regs(parquet_dir: Path) -> list[list]:
    """[title, law id, citation] of provincial and territorial regulations with a printed number."""
    import duckdb

    out, seen = [], set()
    for ds, cit, en in duckdb.connect().execute(
        f"select dataset, citation_en, name_en from '{parquet_dir}/reg_*.parquet' where dataset not like '%FED' and citation_en is not null order by 1,2"
    ).fetchall():
        prov = ds.split("-")[1]
        law_id = f"prov/{prov}/" + re.sub(r"[^\w.]+", "-", cit)
        if law_id not in seen:
            seen.add(law_id)
            out.append([en.title() if en.isupper() else en, law_id, cit])
    return out


def provincial(parquet_dir: Path) -> tuple[dict, dict]:
    import duckdb

    laws, chapters = {}, {}
    rows = duckdb.connect().execute(
        f"select dataset, citation_en, name_en, name_fr from '{parquet_dir}/leg_*.parquet' where dataset not like '%FED' order by 1,2"
    ).fetchall()
    for ds, cit, en, fr in rows:
        prov = ds.split("-")[1]
        law_id, c = provincial_id(ds, cit, en, laws)
        names = [n for n in (en, _fr_ontario(fr) if fr else None) if n]
        names = [n if not n.isupper() else n.title() for n in names]
        laws[law_id] = [names[0] if names else cit, "act", names, cit]
        if c:
            chapters.setdefault(f"{prov}:{'' if c.revision and prov in ('MB', 'QC') else c.year}:{c.number}", []).append(law_id)
    return laws, chapters


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xml-root", required=True)
    ap.add_argument("--laws-parquet", required=True)
    ap.add_argument("--mined", default=str(ROOT / "data" / "statute_index" / "law_names_mined.json"), help="titles and short names collected from decisions: {names: [[title, law id, title as printed]], short: {short name: law id}}")
    ap.add_argument("--out", default=str(ROOT / "data" / "statute_index" / "law_names.json.gz"))
    a = ap.parse_args()
    fed, annual = justice(Path(a.xml_root))
    idx = json.load(gzip.open(ROOT / "data" / "statute_index" / "doj_laws_index.json.gz"))["laws"]
    for k, v in idx.items():
        if v.get("tf") and k in fed:
            fed[k][2].append(v["tf"])
    for k, fr in french_titles(Path(a.laws_parquet)).items():
        if k in fed and fr not in fed[k][2]:
            fed[k][2].append(fr)
    since = {}
    for k in fed:
        if k.startswith("acts/"):
            v = idx.get(k, {})
            since[k] = v.get("n") or v.get("a") or ""
        else:
            m = re.search(r"/(?:SOR|SI)-(\d{2,4})-", k)
            since[k] = "1978" if "C.R.C" in k else (m.group(1) if len(m.group(1)) == 4 else "19" + m.group(1)[-2:]) if m else ""
    prov, chapters = provincial(Path(a.laws_parquet))
    mined = json.loads(Path(a.mined).read_text(encoding="utf-8")) if a.mined else {}
    out = {"meta": {"federal": len(fed), "provincial": len(prov)}, "federal": fed, "annual": annual, "since": since, "provincial": prov, "chapters": chapters, "mined": mined, "enacting": enacting_sections(Path(a.laws_parquet)), "provincial_regs": provincial_regs(Path(a.laws_parquet))}
    data = json.dumps(out, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    with open(a.out, "wb") as fh, gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as gz:
        gz.write(data)
    print(out["meta"], "annual", len(annual), "chapters", len(chapters), "bytes", Path(a.out).stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
