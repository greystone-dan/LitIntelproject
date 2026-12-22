"""Build the files behind the ranked case search (backend/ranked_search.py) from the stored paragraphs. Reads the database only.

    python scripts/build_search_index.py --site-dir C:\\ilit\\app --out C:\\ilit\\search_index

It reads the FC, FCA and SCC paragraphs of pipeline v3 with their headings, where each decision cites which other decision, and
which decisions are stored as not about immigration, and writes one new folder of number files (about 1.2 GB for the whole
library) under --out. Nothing is written to
the database and older folders are left alone. The site uses the newest finished folder in ILIT_SEARCH_INDEX_DIR, from its next
start. Run it again after new decisions are added. To go back, delete the newest folder or clear the setting, and restart.
"""

from __future__ import annotations

import argparse
import json
import re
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
from backend.ranked_search import INDEX_VERSION, PARAGRAPH_WEIGHT_UNIT, SAID_B, B, strength, words_of
from backend.search_matching import SENTENCE_STOPWORDS, content_words

COURTS = ["FC", "FCA", "SCC"]
BATCH = 500
CASES_SQL = text(
    "SELECT c.id, c.court, EXISTS (SELECT 1 FROM public.case_type_labels t WHERE t.case_id = c.id AND t.taxonomy_version = :taxonomy "
    "AND t.status = 'not_immigration') AS other_law FROM public.cases c JOIN ingest_v2.case_current v ON v.case_id = c.id "
    "WHERE c.court = ANY(:courts) ORDER BY c.id"
)
PARAGRAPHS_SQL = text(
    "SELECT v.case_id, p.version_id, p.paragraph_index, p.text, p.heading_index, p.start_offset FROM ingest_v2.case_current v "
    "JOIN ingest_v2.paragraphs p ON p.version_id = v.version_id "
    "JOIN ingest_v2.parts k ON k.version_id = p.version_id AND k.part_index = p.part_index AND k.kind = 'reasons' "
    "WHERE v.case_id = ANY(:ids) ORDER BY v.case_id, p.paragraph_index"
)
HEADINGS_SQL = text(
    "SELECT h.version_id, h.heading_index, h.parent_index, h.text FROM ingest_v2.case_current v JOIN ingest_v2.headings h ON h.version_id = v.version_id "
    "WHERE v.case_id = ANY(:ids)"
)
CITES_SQL = text(
    "SELECT r.source_case_id, r.target_case_id, cc.case_version_id, cc.paragraph_index, cc.offset_start FROM ingest_v2.case_citation_resolutions r "
    f"{v3_read.res_current('r', whole_table=True)} JOIN ingest_v2.case_citations cc ON cc.cite_id = r.cite_id "
    "WHERE r.target_case_id IS NOT NULL AND r.target_case_id <> r.source_case_id"
)
STEM_SQL = text("SELECT w, (ts_lexize('english_stem', w))[1] FROM unnest(CAST(:words AS text[])) AS w")


# What a paragraph is, from the headings above it (nearest first) and its opening words
ZONES = [
    (zone, re.compile(pattern, re.I))
    for zone, pattern in (
        ("submissions", r"submission|argument|position|contention|parties say"),
        ("issues", r"\bissues?\b|questions? (in issue|to be|raised|at issue)|points? in issue"),
        ("below", r"decision (under|below|in question|of the)|impugned|under review|(board|rpd|rad|officer|panel|tribunal|iad)['\u2019]s? (decision|reasons)"
                  r"|^(the )?decision$|decisions? below"),
        ("facts", r"background|facts?\b|factual|history|context|^introduction|overview|proceedings"),
        ("standard", r"standard of review|standards? of"),
        ("law", r"legislat|statut|relevant (law|provision)|legal framework|regulatory|provisions"),
        ("own", r"analysis|discussion|reasons|merits|assessment|determination|consideration|conclusion|disposition|judgment|order|costs|certif|remedy"),
    )
]
NOT_OWN = {"submissions", "below", "facts", "standard", "law"}
PARTY_SAYS = re.compile(
    r"^\W*(?:\[\d+\]\s*)?(?:(?:first|second|third|finally|further|also|in (?:addition|response|reply)|with respect to|moreover|however),?\s+)*(?:the\s+)?"
    r"(?:principal |male |female |minor |co-)?(applicants?|respondents?|appellants?|minister|crown|attorney general|counsel for|plaintiffs?|defendants?"
    r"|interveners?|mr\.?|ms\.?|mrs\.?)\b[^.]{0,80}\b(submits?|submitted|argues?|argued|contends?|contended|says?|asserts?|asserted|alleges?|alleged"
    r"|maintains?|claims? that|states? that|relies|takes the position|points? (?:out|to)|suggests?|complains?|notes? that|also (?:submits|argues))",
    re.I,
)
DECIDES = re.compile(
    r"\b(I (find|conclude|agree|disagree|am (not )?(satisfied|persuaded|convinced)|accept|do not (agree|accept|find))|in my (view|opinion)|erred|error"
    r"|unreasonabl[ey]|reasonabl[ey]|must (be|not|show|consider|establish)|the test|breach(ed)?|this court has|required to)\b",
    re.I,
)
SETS_ASIDE = re.compile(
    r"\b(immaterial|not necessary to (address|consider|decide)|need not (address|consider|decide)|moot|submits?|submitted|argues?|argued|contends?"
    r"|alleges?|alleged|asserts?|claims? that|takes issue)\b",
    re.I,
)
_SHORTENED = "".join(rf"(?<!\b{word}\.)" for word in ("v", "c", "para", "paras", "No", "Mr", "Ms", "Mrs", "s", "ss", "Dr", "[A-Z]"))
SENTENCE_END = re.compile(_SHORTENED + r"(?<=[.?!;:])[\"\u201d\u2019)]*\s+(?=[A-Z\u201c\"\[(\u2018])")
CITED_NAME = re.compile(
    r"[A-Z][\w\u2019'\-]+(?:,? [A-Z][\w\u2019'\-.]*)* (?:v\.?|c\.) (?:the )?[A-Z][^\[\];]{0,80}?(?:\([^)]{3,70}\))?(?=,|\[|$)|\[[A-Z][^\]]{2,40}\]"
)
CITED_AT = re.compile(
    r"\[?\(?\b(19|20)\d\d\b[\])]?,?\s*\d*\s*[A-Z][A-Za-z.\s]{1,12}\s*(No\.?)?\s*\d+(\s*\([A-Z.]+\))?|at paras?\.?\s*[\d,\s\-\u2013and]+"
)


def paragraph_weight(body: str, headings: list[str]) -> float:
    """How far a paragraph speaks for the judge: the judge's own reasons count in full, a party's argument, the facts or the
    decision under review half; a finding counts for more, words that set the point aside for less."""
    zone = next((zone for heading in headings for zone, pattern in ZONES if pattern.search(heading)), "own")
    own = zone not in NOT_OWN and not PARTY_SAYS.match(body[:220])
    return (1.0 if own else 0.5) * (1.25 if DECIDES.search(body) else 1.0) * (0.7 if SETS_ASIDE.search(body[:200]) else 1.0)


def citing_passages(body: str, cites: list[tuple[int, int]]) -> list[tuple[str, list[int]]]:
    """The sentences of a paragraph that cite a decision, each with the last sentence before it that says something ("Fairness
    requires disclosure: A v. B, [1986] 2 FC 205; C v. D, 2010 FC 9" is said of both), without the citations' own words (a
    party's name says nothing about what the case is cited for). `cites`: (place in the paragraph, decision cited)."""
    cuts = [0, *(m.end() for m in SENTENCE_END.finditer(body)), len(body)]
    cited: dict[int, dict[int, None]] = {}
    for at, target in cites:
        cited.setdefault(min(int(np.searchsorted(cuts, at, side="right")) - 1, len(cuts) - 2), {})[target] = None

    def said(n: int, size: int) -> str:
        sentence = " ".join(body[cuts[n] : cuts[n + 1]].split())[:size]
        return CITED_AT.sub(" ", CITED_NAME.sub(" ", sentence))

    passages = []
    for n, targets in sorted(cited.items()):
        before = next((words for k in range(n - 1, max(-1, n - 6), -1) if len(content_words(words := said(k, 500))) >= 4), "")
        passages.append((f"{said(n, 900)} {before}", list(targets)))
    return passages


def build(
    cases: list[tuple[int, str, bool]],
    paragraphs: Iterable[tuple[int, int, int, str, list[str]]],
    cites: Iterable[tuple[int, int]],
    cited_at: dict[tuple[int, int], list[tuple[int, int]]],
    stem: Callable[[list[str]], dict[str, str]],
    out: Path,
    note: str = "",
) -> dict[str, object]:
    """Write one index folder. `cases`: (id, court, not about immigration), by id. `paragraphs`: (case id, version id, paragraph
    index, text, headings above it, nearest first). `cites`: (citing case, cited case). `cited_at`: (version id,
    paragraph index) to its citations as (place in the paragraph, case cited)."""
    out.mkdir(parents=True)
    place = {case_id: n for n, (case_id, _, _) in enumerate(cases)}
    number: dict[str, int] = {}
    tokens, starts, owner, version, index = array("i"), array("q", [0]), array("i"), array("q"), array("i")
    weights = array("B")
    # each citing passage: its words, who says it, and the decisions it cites
    said, said_starts, said_by, said_cites, said_cite_starts = array("i"), array("q", [0]), array("i"), array("i"), array("q", [0])
    for case_id, version_id, paragraph_index, body, headings in paragraphs:
        tokens.extend([number.setdefault(w, len(number)) for w in words_of(body)])
        starts.append(len(tokens))
        owner.append(place[case_id])
        version.append(version_id)
        index.append(paragraph_index)
        weights.append(round(paragraph_weight(body, headings) * PARAGRAPH_WEIGHT_UNIT))
        for passage, targets in citing_passages(body, [c for c in cited_at.get((version_id, paragraph_index), ()) if c[1] in place and c[1] != case_id]):
            said.extend([number.setdefault(w, len(number)) for w in words_of(passage) if w not in SENTENCE_STOPWORDS])
            said_starts.append(len(said))
            said_by.append(place[case_id])
            said_cites.extend([place[target] for target in targets])
            said_cite_starts.append(len(said_cites))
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

    # for each term, the paragraphs that hold it and how often; the same for the passages that cite a decision
    def postings(name: str, held: np.ndarray, starts: np.ndarray, length_weight: float) -> int:
        owner_of = np.repeat(np.arange(len(starts) - 1, dtype=np.int32), np.diff(starts))
        by_term = np.argsort(held, kind="stable")
        sorted_terms, sorted_owners = held[by_term], owner_of[by_term]
        del by_term, owner_of
        first = np.r_[len(held) > 0, (np.diff(sorted_terms) != 0) | (np.diff(sorted_owners) != 0)][: len(held)]
        at = np.flatnonzero(first)
        times, held_in = np.diff(np.r_[at, len(first)]), sorted_owners[at]
        lengths = np.diff(starts).astype(np.float32)
        save(f"{name}_strength", strength(times.astype(np.float32), lengths[held_in], max(1.0, len(held) / max(1, len(lengths))), length_weight))
        save({"post": "post_para", "say": "say_passage"}[name], held_in)
        save({"post": "term_start", "say": "say_term_start"}[name], np.r_[0, np.cumsum(np.bincount(sorted_terms[at], minlength=len(term_number)))].astype(np.int64))
        return len(at)

    posted = postings("post", terms, token_start, B)
    save("para_weight", np.frombuffer(weights, dtype=np.uint8))
    postings("say", word_term[np.frombuffer(said, dtype=np.int32)], np.frombuffer(said_starts, dtype=np.int64), SAID_B)
    save("say_case", np.frombuffer(said_by, dtype=np.int32))
    save("say_cite_start", np.frombuffer(said_cite_starts, dtype=np.int64))
    save("say_cites", np.frombuffer(said_cites, dtype=np.int32))

    # who cites whom; an authority that few decisions cite says more about a decision than one that everybody cites
    pairs = np.array(sorted({(place[a], place[b]) for a, b in cites if a in place and b in place}), dtype=np.int64).reshape(-1, 2)
    cited = np.bincount(pairs[:, 1], minlength=len(cases)).astype(np.float32)
    weight = np.log(1 + len(cases) / (1 + cited[pairs[:, 1]]))
    length = np.sqrt(np.bincount(pairs[:, 0], weights=weight**2, minlength=len(cases)))
    save("cite_start", np.r_[0, np.cumsum(np.bincount(pairs[:, 0], minlength=len(cases)))].astype(np.int64))
    save("cite_case", pairs[:, 1].astype(np.int32))
    save("case_cited_by", cited.astype(np.int32))
    save("cite_weight", (weight / np.maximum(length[pairs[:, 0]], 1e-9)).astype(np.float32))
    save("case_cited", (np.log1p(cited) / max(1e-9, float(np.log1p(cited.max(initial=0))))).astype(np.float32))
    save("case_id", np.array([c[0] for c in cases], dtype=np.int64))
    save("case_court", np.array([COURTS.index(c[1]) for c in cases], dtype=np.uint8))
    save("case_other_law", np.array([c[2] for c in cases], dtype=np.uint8))
    counts: dict[str, object] = {
        "index_version": INDEX_VERSION, "courts": COURTS, "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "note": note,
        "cases": len(cases), "cases_with_text": len(set(owner)), "paragraphs": len(owner), "words": len(number), "terms": len(term_number),
        "tokens": len(tokens), "postings": posted, "citing_pairs": len(pairs), "citing_passages": len(said_by), "other_law": sum(c[2] for c in cases),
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
        cites: set[tuple[int, int]] = set()
        cited_at: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for source, target, version_id, paragraph_index, offset in db.execute(CITES_SQL):
            cites.add((int(source), int(target)))
            if paragraph_index is not None:
                cited_at.setdefault((int(version_id), int(paragraph_index)), []).append((int(offset), int(target)))
        print(f"{len(cites):,} pairs of decisions, cited in {len(cited_at):,} paragraphs ({time.time() - began:.0f} s)", flush=True)

        def paragraphs() -> Iterable[tuple[int, int, int, str, list[str]]]:
            for at in range(0, len(cases), BATCH):
                ids = {"ids": [c[0] for c in cases[at : at + BATCH]]}
                headings = {(int(v), int(n)): (parent, str(words)) for v, n, parent, words in db.execute(HEADINGS_SQL, ids)}
                for case_id, version_id, paragraph_index, body, heading, start in db.execute(PARAGRAPHS_SQL, ids):
                    above: list[str] = []
                    while heading is not None and (version_id, heading) in headings and len(above) < 8:
                        heading, words = headings[version_id, heading]
                        above.append(words)
                    here = (int(version_id), int(paragraph_index))
                    if here in cited_at:
                        cited_at[here] = [(offset - start, target) for offset, target in cited_at[here]]
                    yield case_id, version_id, paragraph_index, body, above
                if at % (BATCH * 20) == 0:
                    print(f"  read {at:,} decisions ({time.time() - began:.0f} s)", flush=True)

        def stem(words: list[str]) -> dict[str, str]:
            return {w: s for w, s in db.execute(STEM_SQL, {"words": words})}

        folder = Path(args.out) / datetime.now().strftime("%Y%m%d-%H%M%S")
        counts = build(cases, paragraphs(), cites, cited_at, stem, folder)
    print(json.dumps(counts, indent=1))
    size = sum(f.stat().st_size for f in folder.iterdir()) / 1e9
    print(f"DONE: {folder} ({size:.2f} GB) in {time.time() - began:.0f} s. The site uses it from its next start.")


if __name__ == "__main__":
    main()
