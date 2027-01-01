"""Keyword tags for pipeline v3: find every vocabulary spelling in a decision and say exactly where it is.

Pure function: no database, no network, no model. Tags are explicit word matches only (Daniel, 6 Dec 2026).

Matching rules (all mechanical):
  * text and spellings are folded the same way: accents removed, ligatures split (œ -> oe), curly apostrophes
    straightened, every dash or hyphen read as a space, runs of white space as one;
  * words are compared whole, as tokens: "race" never matches inside "embrace", and punctuation must match
    ("fear, of persecution" is not "fear of persecution");
  * a spelling in mode ``ci`` matches in any case; ``proper`` (names) needs its capitalised words capitalised in
    the text (or the text in capitals); ``cs`` (short forms such as IFA, PRRA) needs the exact capitals;
  * leftmost-longest wins: once a match is taken, nothing inside it is matched again, so "refugee protection"
    inside "Refugee Protection Division" is stored once, as the longer wording.
Every occurrence is returned on its own, with its offsets in the full text and its paragraph.

Context flag (a fixed pattern, nothing inferred): a hit inside a case name ("Dunsmuir v. New Brunswick"), a law report
citation ("[2006] B.C.J. No. 12"), the title of an Act, regulation, code or the Charter ("Canada Evidence Act") or the
name of a company or body ("Bell Canada", "Ontario Hydro") is kept and marked ``case_name``, ``citation``, ``law_title``
or ``org_name``, so the words can be filtered when only the decision's own use of
a term is wanted. Laws and citations themselves are extracted by their own steps.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from backend.ingest_v2.chunker import ChunkResult, chunk_decision
from backend.ingest_v2.tag_vocab import Vocabulary, build, fold_char

TAGS_VERSION = "0.5.0"  # 0.5.0 = names in the front page lists of parties and interveners are marked case_name (2027-01-01); 0.4.3 = a short form that ends a full stop is not matched when it is only the start of a longer abbreviation ("B.C." in "B.C.A.C."); 0.4.2 = capital AI used as Amnesty International's short form is marked org_name; 0.4.1 = a hit knows whether its wording is itself a body or instrument (flat keys carry no tree); 0.4.0 = partial overlaps kept (maximal matches); 0.3.0 = org_name context; 0.2.0 = context flag (case_name, citation, law_title)
_TOKEN = re.compile(r"[^\W_]+|[^\w\s]|_")
_END = "\x00"


def fold_with_offsets(text: str) -> tuple[str, list[int]]:
    """Folded text (case kept) and, for each folded character, the offset of the original character."""
    out: list[str] = []
    offs: list[int] = []
    for i, c in enumerate(text):
        f = fold_char(c)
        out.append(f)
        offs.extend([i] * len(f))
    return "".join(out), offs


def tokens(folded: str) -> list[tuple[str, int, int]]:
    return [(m.group(), m.start(), m.end()) for m in _TOKEN.finditer(folded)]


@dataclass
class Hit:
    start: int                 # offset in the full text (original characters)
    end: int
    surface: str               # the text exactly as found
    spelling: int              # index into Matcher.vocab.spellings
    topic: str
    lang: str
    paragraph_index: int | None = None
    paragraph_number: int | None = None
    para_start: int | None = None      # offset of the hit inside its paragraph
    part_index: int | None = None
    part_kind: str | None = None       # front_matter | reasons | signature | order | appendix | back_matter | tail
    heading_index: int | None = None   # the heading the paragraph sits under, or the heading the hit is in
    in_heading: bool = False
    name_like: bool = False            # the wording is itself a body, organisation or instrument
    context: str | None = None         # case_name | citation | law_title | org_name | None (the decision's own words)


class Matcher:
    def __init__(self, vocab: Vocabulary | None = None):
        self.vocab = vocab or build()
        self.trie: dict = {}
        self.max_len = 1
        for idx, sp in enumerate(self.vocab.spellings):
            folded, _ = fold_with_offsets(sp.text)
            toks = [t for t, _, _ in tokens(folded)]
            if not toks:
                continue
            node = self.trie
            for t in toks:
                node = node.setdefault(t.lower(), {})
            node.setdefault(_END, []).append((idx, sp.mode, toks))
            self.max_len = max(self.max_len, len(toks))

    @staticmethod
    def _case_ok(mode: str, pattern: list[str], found: list[str]) -> bool:
        if mode == "ci":
            return True
        if mode == "cs":
            return pattern == found
        for p, f in zip(pattern, found):   # proper: a capitalised word must be capitalised (or in capitals) in the text
            if p[:1].isupper() and not f[:1].isupper():
                return False
            if p.isupper() and len(p) > 1 and f != p:
                return False
        return True

    @staticmethod
    def _cuts_initials(toks: list[tuple[str, int, int]], j: int) -> bool:
        """The match ends on a full stop that is followed, with no space, by one more initial and its full stop: it is the start
        of a longer abbreviation ("B.C." inside "B.C.A.C." the Court of Appeal, "R.S." inside "R.S.C."), not the short form itself."""
        if toks[j][0] != "." or j + 2 >= len(toks):
            return False
        nxt, stop = toks[j + 1], toks[j + 2]
        return nxt[1] == toks[j][2] and len(nxt[0]) == 1 and nxt[0].isalpha() and stop[0] == "." and stop[1] == nxt[2]

    def find(self, text: str) -> list[Hit]:
        """Every maximal match. At each word the longest spelling that fits is the candidate; a candidate that lies wholly
        inside a longer candidate is dropped (the longer, more specific tag wins: "Supreme Court of Canada" is not also
        "Canada"). Two candidates that only partly overlap are both kept, each with its own position ("well-founded fear"
        and "fear of persecution" in "well-founded fear of persecution"). Daniel, 9 Dec 2026."""
        folded, offs = fold_with_offsets(text)
        toks = tokens(folded)
        low = [t.lower() for t, _, _ in toks]
        n = len(toks)
        cands: list[tuple[int, int, int]] = []   # (first token, last token, spelling index), one per start word
        for i in range(n):
            node = self.trie.get(low[i])
            best = None
            j = i
            while node is not None:
                for idx, mode, pattern in node.get(_END, ()):
                    if self._case_ok(mode, pattern, [toks[k][0] for k in range(i, j + 1)]) and not self._cuts_initials(toks, j):
                        if best is None or j > best[1] or (j == best[1] and idx < best[0]):
                            best = (idx, j)
                j += 1
                if j >= n:
                    break
                node = node.get(low[j])
            if best is not None:
                cands.append((i, best[1], best[0]))
        hits: list[Hit] = []
        max_end = -1
        for i, j, idx in cands:   # already in start order; one candidate per start, so a later start is never longer at the left
            if j <= max_end:
                continue          # wholly inside an earlier, longer candidate
            max_end = j
            s, e = offs[toks[i][1]], offs[toks[j][2] - 1] + 1
            sp = self.vocab.spellings[idx]
            hits.append(Hit(s, e, text[s:e], idx, sp.topic, sp.lang, name_like=sp.name_like or sp.topic.split(".", 1)[0] in NAME_TREES))
        return hits


_CAP = r"(?:[A-Z\u00C0-\u00DE(][\w.'’&()\u00C0-\u017F-]*)"
_LINK = r"(?:of|and|the|for|on|to|in|de|des|du|la|le|et|sur|en|à|d'|l')"
_PARTY = rf"{_CAP}(?:\s+(?:{_LINK}\s+)?{_CAP}){{0,9}}"
CASE_NAME_RE = re.compile(rf"{_PARTY}\s+(?:v|c)\.?\s+{_PARTY}(?:\s*\([^()\n]{{1,90}}\))?")
CITATION_RE = re.compile(r"[\[(](?:1[89]|20)\d\d[\])],?\s+(?:\d{1,4}\s+)?(?:[A-Z][A-Za-z.&']{0,12}\s?){1,6}(?:No\.\s*)?\d{1,6}")
ORG_NAME_RE = re.compile(rf"(?:{_CAP}\s+(?:{_LINK}\s+)*){{1,8}}(?:Inc|Ltd|Ltée|Limited|Corp|Corporation|Co|Company|LLP|LLC|Association|Society|"
                         rf"Foundation|Institute|Band|Nation|Tribe|Bank|Railway|Hydro|Tire|Airlines|Commission|Agency|Council|Union)\b\.?"
                         rf"|\b(?:Bell|Air|Statistics|Pfizer|Sanofi|Kraft|Rogers|Telus)\s+Canada\b")
LAW_TITLE_RE = re.compile(rf"(?:{_CAP}\s+(?:{_LINK}\s+)*){{1,12}}(?:Act|Regulations|Rules|Code|Charter of Rights and Freedoms)\b"
                          rf"|\b(?:Loi|Règlement|Règles|Code)\s+(?:sur|de|des|du|d'|relative?s?\s+(?:à|aux))\s*[^,;.\n]{{3,90}}")


# "AI" in capitals is also Amnesty International's short form, which refugee decisions use all the time ("AI 2011", "the AI
# report", "Amnesty International (AI)"). That is a fixed text pattern, not a reading: the hit is kept and marked ``org_name``
# (the abbreviation of an organisation's name), so the words can be filtered when only the artificial-intelligence sense is
# wanted. No new context value, so no table change.
_AI_TECH = re.compile(r"(?i)artificial intelligence|generative|chat ?gpt|\bLLMs?\b|large language|Clearview|machine learning|"
                      r"\bAI[- ](?:generated|tool|system|software|program|platform|chatbot|model|application)|\b(?:use|using|used|reliance|rely|relied)(?: of| on)? AI\b|"
                      r"\bAI\b(?: and)? (?:hallucinat|Chinook)")
_AI_WORD = re.compile(r"\bAI\b")
_AI_SOURCE = re.compile(r"(?:[Aa]ccording to |\bby )?\bAI(?:,(?<=[Tt]o AI,)| report| Report| document| letter| statement| publication| opinion| Monitor| USA| Index| Inded| Urgent| Action| annual| country| ["
                        r"a-z]*?(?:reports?|reported|notes?|noted|states?|stated|indicates?|indicated|alleges?|alleged|believes?|concluded?|adds|identifies|recommended|characteri[sz]ed|says|said|found|documented|compared|expressed|noted)\b)")
_AI_CITED = re.compile(r"\bAI(?:'s)?\s*(?:[,.]?\s*)(?:(?:\d{1,2}\s+)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?(?:\s+\d{1,2},?)?\s+(?:19|20)\d\d|(?:19|20)\d\d|[A-Z][a-z]+\.?,?\s+(?:19|20)\d\d)")


# The front page's lists of parties and interveners ("Between: ... Appellant and ... Respondent - and - Attorney General of
# Ontario, Canadian Council for Refugees, ... Interveners"): names, not the decision's own words. A hit there is kept and marked
# ``case_name`` (the names of the case's parties; the stored context column allows no other new value), so no name in those
# lists counts as a tag (Daniel, 2027-01-01: "Tag no names in the list").
_ROLE_LINE = re.compile(
    r"(?:^|\s)(?:Interven[eo]rs?|Appellants?|Respondents?|Applicants?|Plaintiffs?|Defendants?|Petitioners?|Moving\s+Part(?:y|ies)|"
    r"Intervenantes?|Intervenants?|Appelantes?|Appelants?|Intimées?|Intimés?|Demanderesses?|Demandeurs?|Défenderesses?|Défendeurs?)\s*[.,;]?\s*$",
    re.I,
)
_LIST_BREAK = re.compile(r"^\s*(?:(?:and\s+|et\s+)?between\s*:?|entre\s*:?|-?\s*and\s*-?|-?\s*et\s*-?|v\.?|c\.)\s*$", re.I)
_LIST_STOP = re.compile(r"^\s*(?:present|coram|indexed\s+as|répertorié|file\s+no|docket|dossier|date|citation|neutral\s+citation|judgment|jugement|reasons|motifs|on\s+appeal|en\s+appel|heard|hearing|counsel|solicitors?|\(?\d{4}\)?\s*:)\b|^\s*\d{4}\s*:", re.I)
_FIRST_PARAGRAPH = re.compile(r"\n\s*\[1\]\s")


def party_list_spans(text: str) -> list[tuple[int, int, str]]:
    """Spans of the party and intervener lists before the first numbered paragraph."""
    first = _FIRST_PARAGRAPH.search(text)
    front = text[: first.start() if first else min(len(text), 12000)]
    spans: list[tuple[int, int, str]] = []
    start: int | None = None     # where the names of the current list began
    after_list = False           # the line before was "and", "v." or a role: a name with its role on one line is a list too
    lines = 0
    pos = 0
    for line in front.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        if _LIST_BREAK.match(body):
            start, lines, after_list = pos + len(line), 0, True
        else:
            role = _ROLE_LINE.search(body)
            begin = start if start is not None else (pos if after_list and role else None)
            if role and begin is not None:
                end = pos + role.start()
                if end > begin:
                    spans.append((begin, end, "case_name"))
                start, lines, after_list = None, 0, True
            elif start is not None and _LIST_STOP.match(body):
                start, after_list = None, False           # the court's header lines: the list was not a list of names
            elif start is not None:
                lines += 1
                if lines > 30 or pos + len(line) - start > 4000:
                    start, after_list = None, False       # too long to be a list of names
            else:
                after_list = False
        pos += len(line)
    return spans


def ai_amnesty_spans(text: str) -> list[tuple[int, int, str]]:
    """Capital AI used as Amnesty International's short form. Fixed patterns only: the decision names Amnesty and has no
    artificial-intelligence wording at all (then every capital AI in it is the short form); or the AI is written the way it
    is cited (AI followed by a date or year), whatever else the decision says; or, with no artificial-intelligence wording in
    the decision, AI is followed by a source word ("AI reports", "AI document", "AI USA") or follows "according to"."""
    if "AI" not in text:
        return []
    no_tech = not _AI_TECH.search(text)
    amnesty_decision = "Amnesty" in text and no_tech
    out = []
    for m in _AI_WORD.finditer(text):
        a, b = m.start(), m.end()
        if amnesty_decision or _AI_CITED.match(text[a:a + 40]) or (no_tech and _AI_SOURCE.match(text[a:a + 60])):
            out.append((a, b, "org_name"))
    return out


NAME_TREES = {"actor", "org", "law"}   # grouped vocabulary only; the flat list sets Spelling.name_like instead


def context_spans(text: str) -> list[tuple[int, int, str]]:
    spans = []
    for kind, rx in (("citation", CITATION_RE), ("case_name", CASE_NAME_RE), ("law_title", LAW_TITLE_RE), ("org_name", ORG_NAME_RE)):
        spans += [(m.start(), m.end(), kind) for m in rx.finditer(text)]
    spans += ai_amnesty_spans(text)
    spans += party_list_spans(text)
    return sorted(spans)


def _mark_context(hits: list[Hit], text: str) -> None:
    spans = context_spans(text)
    if not spans:
        return
    starts = [s for s, _, _ in spans]
    import bisect

    for h in hits:
        k = bisect.bisect_right(starts, h.start)
        for s, e, kind in reversed(spans[max(0, k - 12):k]):
            if s <= h.start and h.end <= e:
                if kind in ("org_name", "law_title") and h.name_like:
                    continue   # the tag is itself a body or instrument ("Canada Border Services Agency"): its own words
                h.context = kind
                break


def _locate(hits: list[Hit], chunks: ChunkResult) -> None:
    paras = sorted(chunks.paragraphs, key=lambda p: p.start)
    heads = sorted(chunks.headings, key=lambda h: h.start)
    parts = sorted(chunks.parts, key=lambda p: p.start)
    pi = hi = qi = 0
    for h in sorted(hits, key=lambda x: x.start):
        while pi < len(paras) and paras[pi].end <= h.start:
            pi += 1
        if pi < len(paras) and paras[pi].start <= h.start < paras[pi].end:
            p = paras[pi]
            h.paragraph_index, h.paragraph_number, h.para_start = p.index, p.number, h.start - p.start
            h.heading_index = p.heading_index
        while hi < len(heads) and heads[hi].end <= h.start:
            hi += 1
        if hi < len(heads) and heads[hi].start <= h.start < heads[hi].end:
            h.in_heading, h.heading_index = True, heads[hi].index
        while qi < len(parts) and parts[qi].end <= h.start:
            qi += 1
        if qi < len(parts) and parts[qi].start <= h.start < parts[qi].end:
            h.part_index, h.part_kind = parts[qi].index, parts[qi].kind


_DEFAULT: Matcher | None = None


def default_matcher() -> Matcher:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Matcher()
    return _DEFAULT


def tag_decision(text: str, court: str | None = None, language: str | None = None,
                 chunks: ChunkResult | None = None, matcher: Matcher | None = None) -> list[Hit]:
    """Every tag occurrence in one decision, with offsets, paragraph, part and heading."""
    text = text or ""
    m = matcher or default_matcher()
    hits = m.find(text)
    _mark_context(hits, text)
    _locate(hits, chunks or chunk_decision(text, court, language))
    return hits
