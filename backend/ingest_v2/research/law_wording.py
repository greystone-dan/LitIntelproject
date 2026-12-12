"""Quoted wording match: give a number inside quoted law text the law whose stored words the quote repeats.

Offline, deterministic: no database, no network, no model. Needs the decision's text and the Justice XML (law_link.LawStore
layout), so it is not part of the reader; a separate offline pass runs it over rows the reader left unresolved with the
rule R2_inside_quoted_text.

How: every stored body provision is cut into runs of five words. The paragraph around the reference is cut the same way
and each run that at most three laws contain votes for those laws. The reference takes a law only when ALL of these hold:
  1. one law owns the paragraph: at least 10 runs and at least 4 times the next law;
  2. the cited label is stored in that law (full label);
  3. the decision itself names that law somewhere (a law id on a named or defined row);
  4. at least one stored provision of that law sits at least 80% inside the paragraph (real quoted text, not an echo);
  5. the same law owns the words near the reference too (1,500 characters each side: 6 runs, 4 times the next law);
  6. the paragraph is not an amending text ("is replaced by", "est remplacé");
  7. the words at the number do not say it belongs elsewhere ("of the Act", "of that Act", Article, Convention,
     Schedule; "of the Charter", former, old, previous, an amending chapter note, French "la section", Part, Division);
  8. the law is not a regulation whose quote mentions "the Act" next to the number.
The section thread (law_thread.py) goes first: a row it grades tight is left to it.

Evidence (2026-12-03, answer sheets read blind by Sonnet readers, part re-read by the Reviewer): FC 32 right, 0 wrong;
FCA 24 right, 2 wrong; SCC 5 right, 1 wrong. So the first default was FC only. That figure is from a Sonnet
answer sheet and the author's own scoring, NOT a blind read. Two Reviewer blind reads of earlier filter sets failed (8 of
80, then 4 of 80 wrong) and FC alone had 3 of 32 wrong in each; filters 3 to 8 come from those failures and the full set
had no blind read of its own until W3 (2026-12-03, Reviewer, 117 rows from 65 fresh FC decisions): 1 wrong law, pass.
FCA then passed W5 (2026-12-03, Reviewer, 120 rows from 71 fresh FCA decisions, about 70 distinct passages): 0 wrong law.
So FC and FCA results may be used with those figures (FC 1 wrong law in 117 rows read, FCA 0 in 120); SCC is NOT
BLIND-READ (too few fresh SCC decisions to test): do not store SCC results or count them toward link coverage
(``status_for``). A result means the right law, not the same wording: the stored text can be a newer version.
"""

from __future__ import annotations

import bisect
import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np

from .. import law_thread, laws
from ..law_context import other_document_after

WORDING_VERSION = "0.1.3"  # 0.1.3 adds the shared report, manual, guideline and Statute stop; 0.1.2 added FCA to the default courts after blind read W5; 0.1.1 gave a status per court after blind read W3
INDEX_VERSION = "0.1.0"  # the saved run table; changes only when ``runs`` or what is indexed changes
RULE = "context:wording"
STATUS_NOT_READ = "NOT BLIND-READ: failed two blind reads in earlier forms; do not store these results or count them toward link coverage"
STATUS_BY_COURT = {
    # Reviewer blind read W3, 2026-12-03: 117 rows from 65 fresh FC decisions, at most 2 per decision, graded before the
    # key was opened; 1 wrong law, 1 cannot tell; pass mark set beforehand at 2. Text rebuilt from stored paragraphs.
    "FC": "FC blind read W3 (2026-12-03): 1 wrong law in 117 rows read (about 1 in 100 in that sample, and it could be a few in 100 elsewhere); right law, not always the same wording",
    # Reviewer blind read W5, 2026-12-03: 120 rows from 71 fresh FCA decisions, at most 2 per decision; 0 wrong law, 0 cannot
    # tell; pass mark 2. About 70 distinct passages (English and French, or the same quote in two decisions); a third are
    # the Income Tax Act. Laws with short generic wording (Citizenship Act, Criminal Code) were not tested in FCA.
    "FCA": "FCA blind read W5 (2026-12-03): 0 wrong law in 120 rows read, from about 70 distinct quoted passages, mostly tax and court-rules law; could be a few in 100 elsewhere",
}
STATUS = STATUS_NOT_READ  # kept for callers of 0.1.0


def status_for(court: str | None) -> str:
    """The evidence line that must travel with every result for that court."""
    return STATUS_BY_COURT.get(court or "", STATUS_NOT_READ)
COURTS = ("FC", "FCA")  # the courts whose blind read passed (STATUS_BY_COURT); SCC was not read and stays off
RUN = 5  # words in a run
MAX_LAWS_PER_RUN = 3  # a run more laws share says nothing about which law is quoted
MIN_RUNS, TIMES_NEXT = 10, 4
LOCAL_CHARS, LOCAL_MIN_RUNS = 1500, 6
INSIDE_SHARE, MIN_PROVISION_RUNS = 0.8, 8
BEFORE_CHARS, AFTER_CHARS = 5000, 3000  # the paragraph is capped around the reference

_WORD = re.compile(r"[a-z0-9]+")
_PARA_BRACKET = re.compile(r"\n\s*\[\d{1,4}\]")
_PARA_PLAIN = re.compile(r"\n\s*\d{1,4}\s{1,3}(?=[A-Z])")
_SKIP = re.compile(
    r"of the (?:said |same )?Act|of this Act|of that Act|de la Loi|de cette loi|de la m[eê]me loi|\bArticles?\b|Convention|Protocol|Schedule|annexe"
)
_AMEND = re.compile(r"is (?:hereby )?amended|is replaced by|are replaced by|is repealed and|est modifi|est remplac", re.IGNORECASE)
_ELSEWHERE_AT = re.compile(r"of the (?:Canadian )?Charter|de la Charte|\bformer\b|\bancien|\bold\b|\bprevious\b|\bprédécesseur|\bpredecessor", re.IGNORECASE)
_ELSEWHERE_BEFORE = (
    re.compile(r"(?:\bformer|\bancien\w*|\bold|\bprevious)\s+\S*\s*$", re.IGNORECASE),
    re.compile(r"(?:19|20)\d\d,\s*(?:ch?\.|chap\.?)\s*[\w.-]+,\s*$"),
    re.compile(r"\bla section\s*$|\bde la section\s*$", re.IGNORECASE),
)
_ELSEWHERE_SECTION_DE = re.compile(r"\s*section \d[\w.]* de la", re.IGNORECASE)
_LA_BEFORE = re.compile(r"\b(?:la|cette|ladite)\s*$", re.IGNORECASE)
_SECTION_WORD = re.compile(r"\s*sections?\b", re.IGNORECASE)
_ELSEWHERE_AFTER = re.compile(r"\s*(?:of|de) (?:the )?(?:Part|partie|Division)", re.IGNORECASE)
_THE_ACT = re.compile(r"\bthe Act\b|\bla Loi\b")


def runs(text: str) -> list[int]:
    """Five-word runs of a text as stable 63-bit numbers (same on every machine and run)."""
    w = _WORD.findall(text.lower())
    return [
        int.from_bytes(hashlib.blake2b(" ".join(w[i : i + RUN]).encode(), digest_size=8).digest(), "big") >> 1
        for i in range(len(w) - RUN + 1)
    ]


def _unique(text: str) -> np.ndarray:
    return np.unique(np.array(runs(text), dtype=np.int64))


@dataclass
class _LawBody:
    kind: str
    labels: dict[str, str]  # address -> own text


class WordingIndex:
    """All stored body provisions as five-word runs. Build once per run with ``from_xml``; ``save``/``load`` keep the
    run table between runs (the law bodies are read again from the XML on demand)."""

    def __init__(self, xml_root: str | Path, law_ids: list[str], hashes: np.ndarray, law_no: np.ndarray):
        self.root = Path(xml_root)
        self.law_ids, self.hashes, self.law_no = law_ids, hashes, law_no
        self._body: dict[str, _LawBody | None] = {}
        self._prov_runs: dict[str, list[set[int]]] = {}

    @staticmethod
    def _read(root: Path, law_id: str) -> _LawBody | None:
        path = root / "eng" / f"{law_id}.xml"
        if not path.exists():
            return None
        law = laws.read_law(path.read_bytes(), path.stem)
        body = laws.build_address_index(law.provisions)
        return _LawBody(law.kind or "", {a: p.text or "" for a, p in body.items()}) if body else _LawBody(law.kind or "", {})

    @classmethod
    def from_xml(cls, xml_root: str | Path) -> "WordingIndex":
        root = Path(xml_root)
        ids = sorted(str(p.relative_to(root / "eng").with_suffix("")).replace("\\", "/") for p in (root / "eng").glob("*/*.xml"))
        hs, ls, kept = [], [], []
        for law_id in ids:
            try:
                path = root / "eng" / f"{law_id}.xml"
                law = laws.read_law(path.read_bytes(), path.stem)
            except Exception:  # an unreadable file is simply not in the index
                continue
            body = laws.build_address_index(law.provisions)
            g = _unique(" ".join((p.marginal_note or "") + " " + (p.text or "") for p in body.values()))
            hs.append(g)
            ls.append(np.full(len(g), len(kept), dtype=np.int32))
            kept.append(law_id)
        h = np.concatenate(hs) if hs else np.zeros(0, dtype=np.int64)
        n = np.concatenate(ls) if ls else np.zeros(0, dtype=np.int32)
        order = np.argsort(h, kind="stable")
        return cls(root, kept, h[order], n[order])

    def save(self, path: str | Path) -> None:
        np.savez_compressed(path, hashes=self.hashes, law_no=self.law_no, law_ids=np.array(self.law_ids), version=INDEX_VERSION)

    @classmethod
    def load(cls, path: str | Path, xml_root: str | Path) -> "WordingIndex":
        z = np.load(path, allow_pickle=False)
        if str(z["version"]) != INDEX_VERSION:
            raise ValueError(f"wording run table was built as version {z['version']}, this is {INDEX_VERSION}: rebuild it")
        return cls(xml_root, [str(x) for x in z["law_ids"]], z["hashes"], z["law_no"])

    def body(self, law_id: str) -> _LawBody | None:
        if law_id not in self._body:
            self._body[law_id] = self._read(self.root, law_id)
        return self._body[law_id]

    def has_label(self, law_id: str, provision: str) -> bool:
        b = self.body(law_id)
        return bool(b) and provision in b.labels

    def provision_runs(self, law_id: str) -> list[set[int]]:
        if law_id not in self._prov_runs:
            b = self.body(law_id)
            sets = [set(runs(t)) for t in (b.labels.values() if b else ())]
            self._prov_runs[law_id] = [s for s in sets if len(s) >= MIN_PROVISION_RUNS]
        return self._prov_runs[law_id]

    def votes(self, g: np.ndarray) -> Counter:
        c: Counter = Counter()
        if not len(g) or not len(self.hashes):
            return c
        lo = np.searchsorted(self.hashes, g, "left")
        hi = np.searchsorted(self.hashes, g, "right")
        for a, b in zip(lo, hi):
            if 0 < b - a <= MAX_LAWS_PER_RUN:
                for i in self.law_no[a:b]:
                    c[self.law_ids[i]] += 1
        return c

    def fit(self, law: str, provision: str) -> str:
        """The ``fit`` law_thread.thread_law expects, on the full label."""
        b = self.body(law)
        if not b or not b.labels:
            return "unstored"
        if provision in b.labels:
            return "exact"
        return "parent" if law_thread.top_section(provision) in b.labels else "absent"


def _owner(votes: Counter, least: int) -> str | None:
    top = votes.most_common(2)
    if not top:
        return None
    best, n = top[0]
    nxt = top[1][1] if len(top) > 1 else 0
    return best if n >= least and n >= TIMES_NEXT * max(nxt, 1) else None


def _points_elsewhere(words: str, before: str, after: str) -> bool:
    return bool(
        _ELSEWHERE_AT.search(words + after)
        or any(rx.search(before) for rx in _ELSEWHERE_BEFORE)
        or _ELSEWHERE_SECTION_DE.match(words + after)
        or (_LA_BEFORE.search(before) and _SECTION_WORD.match(words))  # French "la section 2" is Division 2 (blind read W2, item 15)
        or _ELSEWHERE_AFTER.match(after)
        or other_document_after(after)  # "articles 6 et 7 du Statut de Rome" (blind read W3, item 108)
    )


@dataclass
class WordingResult:
    law: str | None  # the law to give, or None
    candidate: str | None = None  # the law that owns the paragraph, when one does
    stopped_by: str | None = None  # the first test that stopped a candidate


def paragraph_marks(text: str) -> list[int]:
    marks = [m.start() for m in _PARA_BRACKET.finditer(text)] or [m.start() for m in _PARA_PLAIN.finditer(text)]
    return [0] + marks + [len(text)]


def wording_law(
    row: dict, decision_rows: Iterable[dict], text: str, index: WordingIndex, marks: list[int] | None = None, cache: dict | None = None
) -> WordingResult:
    """``row`` and ``decision_rows`` are export-style dicts (text, provision, start, end, result, rule, law_id,
    instrument_key, normalized). Only an unresolved R2_inside_quoted_text row with a provision can get a law."""
    p = row.get("provision")
    if not p or row.get("result") != "unresolved" or (row.get("rule") or row.get("result_rule")) != "R2_inside_quoted_text":
        return WordingResult(None)
    rows = decision_rows if isinstance(decision_rows, list) else list(decision_rows)
    marks = marks or paragraph_marks(text)
    cache = cache if cache is not None else {}
    start, end = row["start"], row["end"]
    i = bisect.bisect_right(marks, start) - 1
    a, b = marks[i], marks[min(i + 1, len(marks) - 1)]
    a, b = max(a, start - BEFORE_CHARS), min(b, end + AFTER_CHARS)
    if (a, b) not in cache:
        para = text[a:b]
        g = _unique(para)
        best = _owner(index.votes(g), MIN_RUNS)
        inside = 0
        if best:
            gs = set(g.tolist())
            inside = sum(1 for pr in index.provision_runs(best) if len(pr & gs) / len(pr) >= INSIDE_SHARE)
        cache[(a, b)] = (best, inside, bool(_AMEND.search(para)))
    best, inside, amending = cache[(a, b)]
    if not best:
        return WordingResult(None)
    if not index.has_label(best, p):
        return WordingResult(None, best, "label_not_in_law")
    if law_thread.thread_law(row, rows, index.fit).grade == "tight":
        return WordingResult(None, best, "left_to_thread")
    named = {x.get("law_id") for x in rows if x.get("law_id") and x.get("result") in ("named", "defined")}
    words = row.get("text") or ""
    if _points_elsewhere(words, text[max(0, start - 60) : start], text[end : end + 70]):
        return WordingResult(None, best, "words_point_elsewhere")
    local = _owner(index.votes(_unique(text[max(a, start - LOCAL_CHARS) : min(b, end + LOCAL_CHARS)])), LOCAL_MIN_RUNS)
    if local != best:
        return WordingResult(None, best, "not_owned_near_reference")
    body = index.body(best)
    if body and body.kind != "Act" and _THE_ACT.search(text[max(0, start - 150) : end + 150]):
        return WordingResult(None, best, "regulation_quote_mentions_the_act")
    if _SKIP.search(words + text[end : end + 45]):
        return WordingResult(None, best, "skip_words")
    if amending:
        return WordingResult(None, best, "amending_text")
    if best not in named:
        return WordingResult(None, best, "law_not_named_in_decision")
    if inside < 1:
        return WordingResult(None, best, "no_stored_provision_inside_paragraph")
    return WordingResult(best, best)
