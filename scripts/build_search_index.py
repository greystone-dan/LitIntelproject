"""Build the files behind the ranked case search (backend/ranked_search.py) from the stored paragraphs. Reads the database only.

    python scripts/build_search_index.py --site-dir C:\\ilit\\app --out C:\\ilit\\search_index

It reads the FC, FCA and SCC paragraphs of pipeline v3, which decisions cite which, and which decisions are stored as not about
immigration, and writes one new folder of number files (about 1.3 GB for the whole library) under --out. Nothing is written to
the database and older folders are left alone. The site uses the newest finished folder in ILIT_SEARCH_INDEX_DIR, from its next
start. Run it again after new decisions are added. To go back, delete the newest folder or clear the setting, and restart.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from array import array
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
from sqlalchemy import text

from backend import v3_read
from backend.batch_safety import lower_process_priority, make_limited_engine
from backend.case_types.taxonomy import TAXONOMY_VERSION
from backend.ingest_v2 import store
from backend.ranked_search import INDEX_VERSION, strength, words_of

COURTS = ["FC", "FCA", "SCC"]
BATCH = 500
CASES_SQL = text(
    "SELECT c.id, c.court, EXISTS (SELECT 1 FROM public.case_type_labels t WHERE t.case_id = c.id AND t.taxonomy_version = :taxonomy "
    "AND t.status = 'not_immigration') AS other_law FROM public.cases c JOIN ingest_v2.case_current v ON v.case_id = c.id "
    "WHERE c.court = ANY(:courts) ORDER BY c.id"
)
PARAGRAPHS_SQL = text(
    "SELECT v.case_id, p.version_id, p.paragraph_index, p.text FROM ingest_v2.case_current v JOIN ingest_v2.paragraphs p ON p.version_id = v.version_id "
    "JOIN ingest_v2.parts k ON k.version_id = p.version_id AND k.part_index = p.part_index AND k.kind = 'reasons' "
    "WHERE v.case_id = ANY(:ids) ORDER BY v.case_id, p.paragraph_index"
)
CITES_SQL = text(
    "SELECT DISTINCT r.source_case_id, r.target_case_id FROM ingest_v2.case_citation_resolutions r "
    f"{v3_read.res_current('r', whole_table=True)} WHERE r.target_case_id IS NOT NULL AND r.target_case_id <> r.source_case_id"
)
STEM_SQL = text("SELECT w, (ts_lexize('english_stem', w))[1] FROM unnest(CAST(:words AS text[])) AS w")


def build(
    cases: list[tuple[int, str, bool]],
    paragraphs: Iterable[tuple[int, int, int, str]],
    cites: Iterable[tuple[int, int]],
    stem: Callable[[list[str]], dict[str, str]],
    out: Path,
    note: str = "",
) -> dict[str, object]:
    """Write one index folder. `cases`: (id, court, not about immigration), by id. `paragraphs`: (case id, version id, paragraph index, text)."""
    out.mkdir(parents=True)
    place = {case_id: n for n, (case_id, _, _) in enumerate(cases)}
    number: dict[str, int] = {}
    tokens, starts, owner, version, index = array("i"), array("q", [0]), array("i"), array("q"), array("i")
    for case_id, version_id, paragraph_index, body in paragraphs:
        tokens.extend([number.setdefault(w, len(number)) for w in words_of(body)])
        starts.append(len(tokens))
        owner.append(place[case_id])
        version.append(version_id)
        index.append(paragraph_index)
    if not tokens:
        raise SystemExit("STOP: no paragraph text was read. Nothing usable was written.")

    def save(name: str, values: np.ndarray) -> None:
        np.save(out / f"{name}.npy", values)

    # words to stems: "refused", "refusing" and "refuses" are one term
    stems = stem(list(number))
    term_number: dict[str, int] = {}
    word_term = np.array([term_number.setdefault(stems.get(w) or w, len(term_number)) for w in number], dtype=np.int32)
    spelled = np.array([w.encode("ascii", "ignore") for w in number])
    order = np.argsort(spelled)
    save("words", spelled[order])
    save("word_term", word_term[order])
    terms = word_term[np.frombuffer(tokens, dtype=np.int32)]
    token_start = np.frombuffer(starts, dtype=np.int64)
    save("tokens", terms)
    save("token_start", token_start)
    save("para_case", np.frombuffer(owner, dtype=np.int32))
    save("para_version", np.frombuffer(version, dtype=np.int64))
    save("para_index", np.frombuffer(index, dtype=np.int32))

    # for each term, the paragraphs that hold it and how often
    paragraph_of = np.repeat(np.arange(len(owner), dtype=np.int32), np.diff(token_start))
    by_term = np.argsort(terms, kind="stable")
    sorted_terms, sorted_paragraphs = terms[by_term], paragraph_of[by_term]
    del by_term, paragraph_of
    first = np.r_[True, (np.diff(sorted_terms) != 0) | (np.diff(sorted_paragraphs) != 0)]
    at = np.flatnonzero(first)
    times = np.diff(np.r_[at, len(first)])
    held_in = sorted_paragraphs[at]
    save("post_para", held_in)
    save("post_strength", strength(times.astype(np.float32), np.diff(token_start).astype(np.float32)[held_in], len(tokens) / len(owner)))
    save("term_start", np.r_[0, np.cumsum(np.bincount(sorted_terms[at], minlength=len(term_number)))].astype(np.int64))

    # who cites whom; an authority that few decisions cite says more about a decision than one that everybody cites
    pairs = np.array(sorted({(place[a], place[b]) for a, b in cites if a in place and b in place}), dtype=np.int64).reshape(-1, 2)
    cited = np.bincount(pairs[:, 1], minlength=len(cases)).astype(np.float32)
    weight = np.log(1 + len(cases) / (1 + cited[pairs[:, 1]]))
    length = np.sqrt(np.bincount(pairs[:, 0], weights=weight**2, minlength=len(cases)))
    save("cite_start", np.r_[0, np.cumsum(np.bincount(pairs[:, 0], minlength=len(cases)))].astype(np.int64))
    save("cite_case", pairs[:, 1].astype(np.int32))
    save("cite_weight", (weight / np.maximum(length[pairs[:, 0]], 1e-9)).astype(np.float32))
    save("case_cited", (np.log1p(cited) / max(1e-9, float(np.log1p(cited.max(initial=0))))).astype(np.float32))
    save("case_id", np.array([c[0] for c in cases], dtype=np.int64))
    save("case_court", np.array([COURTS.index(c[1]) for c in cases], dtype=np.uint8))
    save("case_other_law", np.array([c[2] for c in cases], dtype=np.uint8))
    counts: dict[str, object] = {
        "index_version": INDEX_VERSION, "courts": COURTS, "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "note": note,
        "cases": len(cases), "cases_with_text": len(set(owner)), "paragraphs": len(owner), "words": len(number), "terms": len(term_number),
        "tokens": len(tokens), "postings": len(at), "citing_pairs": len(pairs), "other_law": sum(c[2] for c in cases),
    }
    # Written last: a folder without it is an unfinished build, which the site ignores.
    (out / "meta.json").write_text(json.dumps(counts, indent=1), encoding="utf-8")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site-dir")
    parser.add_argument("--database-url")
    parser.add_argument("--out", required=True, help="the folder ILIT_SEARCH_INDEX_DIR names; a new folder is made inside it")
    args = parser.parse_args()
    began = time.time()
    print("priority:", lower_process_priority())
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    engine = make_limited_engine(url, statement_timeout_ms=600_000, idle_in_transaction_ms=600_000, application_name="ilit-search-index")
    with engine.connect() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        cases = [(int(r[0]), str(r[1]), bool(r[2])) for r in db.execute(CASES_SQL, {"courts": COURTS, "taxonomy": TAXONOMY_VERSION})]
        print(f"{len(cases):,} decisions with stored paragraphs ({time.time() - began:.0f} s)", flush=True)
        cites = [(int(a), int(b)) for a, b in db.execute(CITES_SQL)]
        print(f"{len(cites):,} citing pairs ({time.time() - began:.0f} s)", flush=True)

        def paragraphs() -> Iterable[tuple[int, int, int, str]]:
            for at in range(0, len(cases), BATCH):
                yield from db.execute(PARAGRAPHS_SQL, {"ids": [c[0] for c in cases[at : at + BATCH]]})
                if at % (BATCH * 20) == 0:
                    print(f"  read {at:,} decisions ({time.time() - began:.0f} s)", flush=True)

        def stem(words: list[str]) -> dict[str, str]:
            return {w: s for w, s in db.execute(STEM_SQL, {"words": words})}

        folder = Path(args.out) / datetime.now().strftime("%Y%m%d-%H%M%S")
        counts = build(cases, paragraphs(), cites, stem, folder)
    print(json.dumps(counts, indent=1))
    size = sum(f.stat().st_size for f in folder.iterdir()) / 1e9
    print(f"DONE: {folder} ({size:.2f} GB) in {time.time() - began:.0f} s. The site uses it from its next start.")


if __name__ == "__main__":
    main()
