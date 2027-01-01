"""Keyword tag vocabulary for pipeline v3: read the outline files, add spelling variants, check, and build the lookup.

Pure function of the files in ``backend/ingest_v2/tag_vocab/``: no database, no network, no model.

Outline format (one topic per line, two spaces of indent per level):

    TREE: <tree id> | <tree name> [| proper]
    UNDER: <path > to > an existing topic>        (nests the lines below it under that topic)
    <name> | fr: a; b | a: spelling; spelling | flag: broad | ...

Fields: ``a:`` English spellings (no ``a:`` means the name itself is the spelling; ``a: -`` means none),
``fr:`` French spellings, ``cs:`` spellings matched with exact capitals, ``flag:`` broad and/or ambiguous,
``ADD: <path> | a: ... | fr: ...`` adds spellings to an existing topic of the current tree from another file.
``also: <tree> > <path>`` is an extra parent (a filter on it returns this topic); ``related: <tree> > <path>`` is a sideways
link shown with the topic and never part of a filter.
``law:`` / ``lead:`` / ``rel:`` / ``iso:`` / ``note:`` plain notes that never create a tag. A spelling ending in
``{amb}`` is ambiguous (has an ordinary meaning too) and ``{broad}`` very common; both are kept and flagged.
A tree marked ``proper`` matches capitalised words only against capitalised (or all-capital) words in the text.

Tags are explicit word matches only (Daniel, 6 Dec 2026): a topic is tagged only when one of its own spellings
appears. Nesting lives here, in the lists; a parent is never tagged from a child's hit.
"""

from __future__ import annotations

import collections
import glob
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field

VOCAB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tag_vocab")
# The outline files (nesting, extra parents, related links, flags) are the grouping source for the later linking step. The tagger
# never sees them as structure: build() flattens them into one tag per exact wording (Daniel, 16 Dec 2026).
GROUPING_DIR = os.path.join(VOCAB_DIR, "grouping")
VOCAB_VERSION = "tags-v6.1.0"  # 6.1.0 = ID (Immigration Division) and identity-card wordings (Daniel, 2027-01-01)
# French is parked (Daniel, 9 Dec 2026: "park French for now, focus on English"). The fr: spellings stay in the outline
# files and French names stay on the topics, but only the languages listed here become spellings the matcher uses.
LANGUAGES = ("en",)

FIELDS = {"fr": "fr", "a": "en", "cs": "cs", "flag": "flags", "law": "law", "lead": "lead", "rel": "rel", "iso": "iso", "note": "note", "also": "also", "related": "related"}
FLAG_WORDS = {"broad", "ambiguous"}
SECTION_LIKE = re.compile(r"^(?:sections?|ss?\.|subsections?|paragraphs?|articles?|arts?\.|rules?|r\.|règles?|alinéas?|para\.)\s*\d", re.I)


@dataclass
class Topic:
    id: str
    name: str
    tree: str
    tree_name: str
    parent: str | None
    level: int
    path: str
    source: str
    fr_names: list[str] = field(default_factory=list)
    flags: set[str] = field(default_factory=set)
    notes: dict[str, list[str]] = field(default_factory=dict)
    also: list[str] = field(default_factory=list)   # other parents (topic ids): the topic is listed under them too
    related: list[str] = field(default_factory=list)   # sideways links (topic ids): shown with the topic, never part of a filter


@dataclass
class Spelling:
    text: str          # as written (or generated)
    topic: str
    lang: str          # en | fr
    mode: str          # ci (any case) | proper (capitalised words need capitals) | cs (exact capitals)
    origin: str        # written | plural | uk_us
    flags: set[str] = field(default_factory=set)
    base: str | None = None   # for a generated spelling, the written spelling it was made from
    name_like: bool = False   # the wording is itself a body, organisation or instrument (it sat in the actor, org or law lists)


@dataclass
class Vocabulary:
    version: str
    topics: dict[str, Topic]
    spellings: list[Spelling]
    problems: list[str]
    stop: set[str]
    group_of: dict[str, str] = field(default_factory=dict)   # flat vocabulary only: tag key -> the old grouped topic id it came from


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "x"


def _split(v: str) -> list[str]:
    return [x.strip() for x in v.split(";") if x.strip()]


# ---------------------------------------------------------------- variants (fixed rules, every result written out)

UK_US = {}
for _pair in (
    "judgment judgement", "labour labor", "behaviour behavior", "honour honor", "favour favor", "colour color",
    "harbour harbor", "neighbour neighbor", "rumour rumor", "endeavour endeavor", "defence defense",
    "offence offense", "licence license", "centre center", "programme program", "organisation organization",
    "organised organized", "organise organize", "recognise recognize", "recognised recognized", "legalise legalize",
    "criminalise criminalize", "criminalised criminalized", "authorise authorize", "authorised authorized",
    "authorisation authorization", "characterise characterize", "characterisation characterization",
    "analyse analyze", "paralysed paralyzed", "apologise apologize", "jeopardise jeopardize", "naturalisation naturalization",
    "naturalised naturalized", "minimise minimize", "prioritise prioritize", "radicalisation radicalization",
    "radicalised radicalized", "marginalised marginalized", "stigmatised stigmatized", "traumatised traumatized",
    "hospitalisation hospitalization", "hospitalised hospitalized", "civilisation civilization", "mobilisation mobilization",
    "humanisation humanization", "utilise utilize", "fulfil fulfill", "enrol enroll", "enrolment enrollment",
    "travelled traveled", "travelling traveling", "counselling counseling", "counsellor counselor",
    "cancelled canceled", "cancelling canceling", "practise practice", "manoeuvre maneuver", "anaemia anemia",
    "paediatric pediatric", "foetus fetus", "grey gray", "cheque check", "storey story", "kidnapping kidnaping",
    "kidnapped kidnaped", "dependant dependent", "dependants dependents",
):
    _a, _b = _pair.split()
    UK_US[_a], UK_US[_b] = _b, _a
UK_US.pop("check")   # "check" is an ordinary word: only cheque -> check is generated, never the reverse
UK_US.pop("story")

EN_PLURAL_SKIP = {
    "of", "the", "and", "or", "in", "on", "to", "for", "by", "with", "a", "an", "at", "from", "as", "not", "no",
}
FR_STOPWORDS = {"de", "du", "des", "d", "à", "a", "au", "aux", "en", "pour", "sur", "par", "contre", "entre", "dans",
                "l", "la", "le", "les", "et", "ou", "sans", "selon", "vers", "chez", "sous", "avec", "un", "une"}
_WORD = re.compile(r"[^\W\d_]+$")


PLURAL_CHANGES_MEANING = {"damage", "cost", "good", "mean", "custom", "arm", "term", "interest", "premise", "saving",
                          "manner", "pain", "effect", "spirit", "sand", "letter", "glass", "minute", "content", "particular"}


EN_IRREGULAR_PLURAL = {"child": "children"}


def _en_plural(word: str) -> str | None:
    if word in EN_IRREGULAR_PLURAL:
        return EN_IRREGULAR_PLURAL[word]
    if word in EN_IRREGULAR_PLURAL.values():
        return None
    if not _WORD.match(word) or len(word) < 3 or word != word.lower() or word in PLURAL_CHANGES_MEANING:
        return None
    if word.endswith("ss") or word.endswith(("sh", "ch", "x", "z")):
        return word + "es"
    if word.endswith("s"):
        return None
    if word.endswith("y") and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith("fe"):
        return word[:-2] + "ves"
    return word + "s"


def _fr_plural_word(word: str) -> str:
    if word.endswith(("s", "x", "z")):
        return word
    if word.endswith("al") and len(word) > 3:
        return word[:-2] + "aux"
    if word.endswith(("eau", "au", "eu")):
        return word + "x"
    return word + "s"


def variants(text: str, lang: str) -> list[tuple[str, str]]:
    """Generated spellings for one written spelling: (text, origin). Proper names and short forms get none."""
    out: list[tuple[str, str]] = []
    words = text.split(" ")
    if lang == "en":
        swapped = [UK_US.get(w, w) for w in words]
        if swapped != words:
            out.append((" ".join(swapped), "uk_us"))
        for base in [words] + ([swapped] if swapped != words else []):
            # pluralise the last word only when the phrase has no "of", "for", "to"...: in "fear of persecution"
            # the head noun is not last, and a plural of the tail would be wrong English
            if any(w.lower() in EN_PLURAL_SKIP for w in base):
                continue
            p = _en_plural(base[-1])
            if p:
                out.append((" ".join(base[:-1] + [p]), "plural"))
    else:
        if all(w == w.lower() for w in words) and _WORD.match(words[0] or "-"):
            new, stopped = [], False
            for w in words:
                if not stopped and w.lower() in FR_STOPWORDS or "'" in w:
                    stopped = True
                new.append(w if stopped or not _WORD.match(w) else _fr_plural_word(w))
            if new != words:
                out.append((" ".join(new), "plural"))
    return out


# ---------------------------------------------------------------- reading the outline files

def _mode_for(text: str, tree_proper: bool, cs: bool) -> str:
    letters = [c for c in text if c.isalpha()]
    if cs or (letters and all(c.isupper() for c in letters) and len(letters) <= 8):
        return "cs"   # short forms in capitals (IFA, PRRA, H&C) match in capitals only
    if tree_proper and any(w[:1].isupper() for w in text.split()):
        return "proper"
    return "ci"


def _clean_spelling(s: str) -> tuple[str, set[str]]:
    flags = set()
    while True:
        m = re.search(r"\s*\{(amb|broad)\}\s*$", s)
        if not m:
            break
        flags.add("ambiguous" if m.group(1) == "amb" else "broad")
        s = s[: m.start()]
    s = re.sub(r"\s+", " ", s.replace("’", "'").replace("‘", "'")).strip()
    return s, flags


def load_stop(path: str) -> set[str]:
    out = set()
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.split("#", 1)[0].strip()
            if line:
                out.add(fold(line))
    return out


def build_grouped(vocab_dir: str = GROUPING_DIR, languages: tuple[str, ...] = LANGUAGES) -> Vocabulary:
    """The outline files as written: topics with parents, extra parents, related links and flags. Used to make the grouping
    file and the flat list; the tagger works on build(), which is flat."""
    topics: dict[str, Topic] = {}
    raw: dict[str, dict] = {}
    problems: list[str] = []
    trees: dict[str, tuple[str, bool]] = {}
    also_raw: list[tuple[str, str, str]] = []   # (topic id, wanted "tree > path", where written)
    related_raw: list[tuple[str, str, str]] = []
    for path in sorted(glob.glob(os.path.join(vocab_dir, "*.txt"))):
        src = os.path.basename(path)
        tree = None
        tree_proper = False
        stack: list[Topic] = []
        base: list[Topic] = []
        for n, line in enumerate(open(path, encoding="utf-8"), 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            line = line.rstrip("\n")
            if line.startswith("TREE:"):
                bits = [x.strip() for x in line[5:].split("|")]
                tree, name = bits[0], bits[1]
                tree_proper = len(bits) > 2 and bits[2] == "proper"
                if tree in trees and trees[tree][0] != name:
                    problems.append(f"{src}:{n} tree {tree} named twice differently")
                trees.setdefault(tree, (name, tree_proper))
                tree_proper = tree_proper or trees[tree][1]
                stack, base = [], []
                continue
            if tree is None:
                problems.append(f"{src}:{n} line before any TREE:")
                continue
            if line.startswith("ADD:"):
                # ADD: <path of an existing topic in this tree> | a: ... | fr: ...   (more spellings for that topic)
                bits = [x.strip() for x in line[4:].split(" | ")]
                want = " > ".join(x.strip() for x in bits[0].split(">"))
                hit = [t for t in topics.values() if t.tree == tree and t.path == want]
                if len(hit) != 1:
                    problems.append(f"{src}:{n} ADD target not found: {want}")
                    continue
                for p in bits[1:]:
                    k, _, v = p.partition(":")
                    key = FIELDS.get(k.strip())
                    if key in ("en", "fr", "cs"):
                        r = raw[hit[0].id]
                        r[key] = r[key] + _split(v)
                    elif key == "also":
                        also_raw.extend((hit[0].id, x, f"{src}:{n}") for x in _split(v))
                    elif key == "related":
                        related_raw.extend((hit[0].id, x, f"{src}:{n}") for x in _split(v))
                    elif key == "flags":
                        problems.append(f"{src}:{n} ADD cannot change topic flags; mark single spellings with {{amb}} or {{broad}}")
                    else:
                        problems.append(f"{src}:{n} ADD takes only a:, fr:, cs:, also: and related:")
                continue
            if line.startswith("UNDER:"):
                want = " > ".join(x.strip() for x in line[6:].split(">"))
                hit = [t for t in topics.values() if t.tree == tree and t.path == want]
                if len(hit) != 1:
                    problems.append(f"{src}:{n} UNDER target not found: {want}")
                    base = []
                else:
                    chain, t0 = [], hit[0]
                    while t0:
                        chain.insert(0, t0)
                        t0 = topics.get(t0.parent) if t0.parent else None
                    base = chain
                stack = list(base)
                continue
            indent = len(line) - len(line.lstrip(" "))
            if indent % 2:
                problems.append(f"{src}:{n} odd indent")
            depth = indent // 2 + (len(base) - 1 if base else 0)   # lines under UNDER: are indented one level
            parts = [p.strip() for p in line.strip().split(" | ")]
            name = parts[0]
            vals: dict[str, list[str]] = {}
            for p in parts[1:]:
                k, _, v = p.partition(":")
                key = FIELDS.get(k.strip())
                if not key:
                    problems.append(f"{src}:{n} unknown field {k.strip()!r}")
                    continue
                vals[key] = vals.get(key, []) + _split(v)
            stack = stack[:depth]
            if len(stack) != depth:
                problems.append(f"{src}:{n} skipped a level")
                continue
            parent = stack[-1] if stack else None
            tid = (parent.id if parent else tree) + "." + slug(name)
            if tid in topics:
                problems.append(f"{src}:{n} duplicate topic {tid} (also in {topics[tid].source})")
                continue
            flags = set(vals.get("flags", []))
            if flags - FLAG_WORDS:
                problems.append(f"{src}:{n} unknown flag {sorted(flags - FLAG_WORDS)}")
            t = Topic(
                id=tid, name=name, tree=tree, tree_name=trees[tree][0], parent=parent.id if parent else None,
                level=depth + 1, path=(parent.path + " > " if parent else "") + name, source=f"{src}:{n}",
                flags=flags & FLAG_WORDS,
                notes={k: vals[k] for k in ("law", "lead", "rel", "iso", "note") if vals.get(k)},
            )
            topics[tid] = t
            also_raw.extend((tid, x, f"{src}:{n}") for x in vals.get("also", []))
            related_raw.extend((tid, x, f"{src}:{n}") for x in vals.get("related", []))
            en = vals.get("en")
            if en is None:
                en = [name]
            if en == ["-"]:
                en = []
            raw[tid] = {"en": en, "fr": vals.get("fr", []), "cs": vals.get("cs", []), "proper": tree_proper}
            t.fr_names = [s for s in vals.get("fr", [])][:1]
            stack.append(t)

    frmap_path = os.path.join(vocab_dir, "fr_map.tsv")
    if os.path.exists(frmap_path):
        byname = collections.defaultdict(list)
        for t in topics.values():
            byname[t.name].append(t.id)
        for line in open(frmap_path, encoding="utf-8"):
            if "\t" not in line:
                continue
            k, v = line.rstrip("\n").split("\t", 1)
            ids = byname.get(k.strip(), [])
            if not ids:
                problems.append(f"fr_map.tsv: no topic named {k.strip()!r}")
            for tid in ids:
                if not raw[tid]["fr"]:
                    raw[tid]["fr"] = _split(v)
                    topics[tid].fr_names = raw[tid]["fr"][:1]

    # also: <tree id> > <path> lists a topic under a second (third...) parent in any branch. The hit is still stored once,
    # on the topic itself; the extra parents only change where the topic shows up when the tree is browsed or filtered.
    bypath = {(t.tree, t.path): t.id for t in topics.values()}
    for tid, want, where in also_raw:
        bits = [x.strip() for x in want.split(">")]
        target = bypath.get((bits[0], " > ".join(bits[1:])))
        if not target:
            problems.append(f"{where} also: target not found: {want}")
        elif target == tid or target == topics[tid].parent:
            problems.append(f"{where} also: {want} is the topic itself or its own parent")
        elif target not in topics[tid].also:
            anc, t0 = set(), topics[target]
            while t0:
                anc.add(t0.id)
                t0 = topics.get(t0.parent) if t0.parent else None
            if tid in anc:
                problems.append(f"{where} also: {want} sits below the topic (a loop)")
            else:
                topics[tid].also.append(target)

    # related: <tree id> > <path> is a sideways link (Daniel, 9 Dec 2026: "motion for stay could tie to stay of removal
    # or release"). It is shown when a tag is opened and never widens a filter, so it can point anywhere, both ways.
    for tid, want, where in related_raw:
        bits = [x.strip() for x in want.split(">")]
        target = bypath.get((bits[0], " > ".join(bits[1:])))
        if not target:
            problems.append(f"{where} related: target not found: {want}")
        elif target == tid:
            problems.append(f"{where} related: {want} is the topic itself")
        elif target not in topics[tid].related:
            topics[tid].related.append(target)

    stop = load_stop(os.path.join(vocab_dir, "stop.list"))
    spellings: list[Spelling] = []
    owner: dict[tuple[str, str], str] = {}
    seen_key: set[tuple[str, str, str]] = set()

    def add(text: str, tid: str, lang: str, mode: str, origin: str, flags: set[str], base: str | None = None) -> None:
        key = (mode, text if mode == "cs" else fold(text))
        if fold(text) in stop:
            return   # written or generated: a stopped word never matches
        if (key[0], key[1], tid) in seen_key:
            return
        other = owner.get(key)
        if other and other != tid:
            if origin == "written":
                problems.append(f"spelling {text!r} is on two topics: {other} and {tid}")
            return   # a generated variant never takes a spelling another topic wrote
        owner[key] = tid
        seen_key.add((key[0], key[1], tid))
        spellings.append(Spelling(text, tid, lang, mode, origin, set(flags), base))

    # written spellings first (in file order), then generated ones, so a written spelling always wins
    written = []
    for tid, r in raw.items():
        tflags = topics[tid].flags
        for lang, items, cs in (("en", r["en"], False), ("fr", r["fr"], False), ("en", r["cs"], True)):
            if lang not in languages:
                continue
            for s in items:
                s, sflags = _clean_spelling(s)
                if not s or re.fullmatch(r"[0-9][0-9a-z.()]*", s.lower()) or SECTION_LIKE.match(s):
                    continue   # section, rule and article numbers belong to the law step
                mode = _mode_for(s, r["proper"], cs)
                written.append((s, tid, lang, mode, tflags | sflags))
    for s, tid, lang, mode, fl in written:
        add(s, tid, lang, mode, "written", fl)
    for s, tid, lang, mode, fl in written:
        if mode != "ci":
            continue
        for v, origin in variants(s, lang):
            add(v, tid, lang, mode, origin, fl, s)

    # Spelling-level decisions from reading real passages (9 Dec 2026): broad_spellings.list keeps a spelling where it is but
    # flags it broad (it names the general area but does not establish the specific topic, or it is very general).
    # move_up.list (optional) would instead move the spelling to the topic's parent, flagged broad.
    for fname, move in (("move_up.list", True), ("broad_spellings.list", False)):
        lpath = os.path.join(vocab_dir, fname)
        wanted = load_stop(lpath) if os.path.exists(lpath) else set()
        used = set()
        for sp in spellings:
            f = fold(sp.text)
            if f in wanted:
                used.add(f)
                if move and topics[sp.topic].parent:
                    sp.topic = topics[sp.topic].parent
                sp.flags.add("broad")
        for f in sorted(wanted - used):
            problems.append(f"{fname}: no spelling {f!r}")

    broad_path = os.path.join(vocab_dir, "broad.list")
    for tid in sorted(load_stop(broad_path)) if os.path.exists(broad_path) else ():
        hit = [t for t in topics.values() if fold(t.id) == tid]
        if not hit:
            problems.append(f"broad.list: no topic {tid}")
        for t in hit:
            t.flags.add("broad")
    for t in topics.values():
        if t.parent and t.parent not in topics:
            problems.append(f"{t.id}: parent missing")
    # the same words on two topics through different case modes (e.g. "Amhara" as a place and "amhara" as a
    # people) would make one passage count for both; every wording has one owner, the other topic links by also:
    words: dict[str, set[str]] = collections.defaultdict(set)
    for sp in spellings:
        words[fold(sp.text)].add(sp.topic)
    for w, tids in sorted(words.items()):
        if len(tids) > 1:
            problems.append(f"wording {w!r} is on more than one topic: {sorted(tids)}")
    return Vocabulary(VOCAB_VERSION, topics, spellings, problems, stop)


# ---------------------------------------------------------------- the flat list (Daniel, 16 Dec 2026)

NAME_TREES = {"actor", "org", "law"}   # old lists whose wordings are themselves bodies, organisations or instruments
FLAT_TREE = "flat"
FLAT_TREE_NAME = "Exact words"


def flatten(grouped: Vocabulary) -> Vocabulary:
    """One tag per exact wording. A tag is the wording as written plus the forms the fixed rules make from it (plural, UK/US
    spelling, any capitals); a written wording that is only the plural or UK/US form of another written wording of the same
    old topic joins that tag. Nothing is folded across different words: "student visa" and "study permit" are two tags.
    No parent, no extra parents, no related links, no broad/ambiguous flags: the old nesting is kept only in the grouping
    file (see grouping_rows) for the later linking step. A grouping label with no wording of its own is not a tag."""
    written = [sp for sp in grouped.spellings if sp.origin == "written"]
    merged: dict[int, int] = {}   # index in `written` -> index of the written wording whose tag it joins
    has_children: set[int] = set()
    by_topic: dict[tuple[str, str], list[int]] = collections.defaultdict(list)
    for j, w in enumerate(written):
        if w.mode == "ci":
            by_topic[(w.topic, w.lang)].append(j)
    for i, w1 in enumerate(written):
        if i in merged or w1.mode != "ci":
            continue
        made = {fold(v) for v, _o in variants(w1.text, w1.lang)}
        for j in by_topic[(w1.topic, w1.lang)]:
            if j != i and j not in merged and j not in has_children and fold(written[j].text) in made:
                merged[j] = i
                has_children.add(i)
    roots = [i for i in range(len(written)) if i not in merged]
    key_of: dict[int, str] = {}
    used: set[str] = set()
    topics: dict[str, Topic] = {}
    group_of: dict[str, str] = {}
    for i in roots:
        w = written[i]
        base = "term." + slug(w.text)
        key, n = base, 1
        while key in used:
            n += 1
            key = f"{base}_{n}"
        used.add(key)
        key_of[i] = key
        old = grouped.topics[w.topic]
        topics[key] = Topic(id=key, name=w.text, tree=FLAT_TREE, tree_name=FLAT_TREE_NAME, parent=None, level=1, path=w.text,
                            source=old.source)
        group_of[key] = w.topic
    by_text: dict[tuple[str, str, str, str], int] = {}
    for i, w in enumerate(written):
        by_text[(w.topic, w.lang, w.mode, w.text)] = merged.get(i, i)
    out: list[Spelling] = []

    def named(old_topic: str) -> bool:
        return old_topic.split(".", 1)[0] in NAME_TREES

    for i, w in enumerate(written):
        root = merged.get(i, i)
        if i in merged:
            kind = dict((fold(v), o) for v, o in variants(written[root].text, written[root].lang)).get(fold(w.text), "plural")
            out.append(Spelling(w.text, key_of[root], w.lang, w.mode, kind, set(), written[root].text, named(w.topic)))
        else:
            out.append(Spelling(w.text, key_of[i], w.lang, w.mode, "written", set(), None, named(w.topic)))
    for sp in grouped.spellings:
        if sp.origin == "written":
            continue
        src = by_text.get((sp.topic, sp.lang, sp.mode, sp.base or ""))
        if src is None:
            continue
        out.append(Spelling(sp.text, key_of[src], sp.lang, sp.mode, sp.origin, set(), sp.base, named(sp.topic)))
    return Vocabulary(grouped.version, topics, out, list(grouped.problems), grouped.stop, group_of)


def build(vocab_dir: str = GROUPING_DIR, languages: tuple[str, ...] = LANGUAGES) -> Vocabulary:
    """The vocabulary the tagger uses: a flat list of exact wordings (no nesting, no meaning built in)."""
    return flatten(build_grouped(vocab_dir, languages))


def grouping_rows(grouped: Vocabulary, flat: Vocabulary) -> list[dict]:
    """The old grouping, one row per flat tag (which old topic its wording sat under, and the wording's own flags), for the
    later linking step. Never read by the tagger. The old topics themselves are in old_topic_rows."""
    rows = []
    gsp: dict[tuple[str, str], Spelling] = {}
    for sp in grouped.spellings:
        if sp.origin == "written":
            gsp.setdefault((sp.topic, sp.text), sp)
    for key, t in flat.topics.items():
        old = grouped.topics[flat.group_of[key]]
        g = gsp.get((old.id, t.name))
        flags = set(old.flags) | (g.flags if g else set())
        rows.append({"tag_key": key, "wording": t.name, "old_topic_key": old.id, "flags": ",".join(sorted(flags))})
    return rows


def old_topic_rows(grouped: Vocabulary) -> list[dict]:
    """Every old topic (grouping labels included): path, extra parents, related links and notes."""
    def path(tid: str) -> str:
        t = grouped.topics[tid]
        return f"{t.tree_name} > {t.path}"

    return [{
        "old_topic_key": t.id, "path": path(t.id), "parent_key": t.parent or "",
        "also_under": " | ".join(path(a) for a in t.also), "related": " | ".join(path(r) for r in t.related),
        "flags": ",".join(sorted(t.flags)), "notes": json.dumps(t.notes, ensure_ascii=False, sort_keys=True) if t.notes else "",
    } for t in grouped.topics.values()]


GROUPING_COLUMNS = ["tag_key", "wording", "old_topic_key", "flags"]
OLD_TOPIC_COLUMNS = ["old_topic_key", "path", "parent_key", "also_under", "related", "flags", "notes"]
FLAT_COLUMNS = ["tag_key", "wording", "mode", "forms"]


def flat_rows(flat: Vocabulary) -> list[dict]:
    by_key: dict[str, list[Spelling]] = collections.defaultdict(list)
    for sp in flat.spellings:
        by_key[sp.topic].append(sp)
    rows = []
    for key, t in flat.topics.items():
        own = next(sp for sp in by_key[key] if sp.origin == "written" and sp.text == t.name)
        rows.append({"tag_key": key, "wording": t.name, "mode": own.mode,
                     "forms": "; ".join(sp.text for sp in by_key[key] if sp.text != t.name)})
    return rows


def tsv_text(rows: list[dict], columns: list[str]) -> str:
    def cell(v: str) -> str:
        return str(v).replace("\t", " ").replace("\n", " ")
    return "\n".join(["\t".join(columns)] + ["\t".join(cell(r[c]) for c in columns) for r in rows]) + "\n"


# ---------------------------------------------------------------- text folding shared with the matcher

_FOLD_EXTRA = {"œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE", "ß": "ss", "ı": "i", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D", "ł": "l", "Ł": "L"}
_DASHES = "-‐‑‒–—―−"
_APOS = "’‘`´ʼ"


def fold_char(c: str) -> str:
    """One text character to its folded form: accents removed, ligatures split, dashes to space, curly quotes straight."""
    if c in _DASHES:
        return " "
    if c in _APOS:
        return "'"
    if c in _FOLD_EXTRA:
        return _FOLD_EXTRA[c]
    if ord(c) < 128:
        return c
    d = unicodedata.normalize("NFKD", c)
    base = "".join(ch for ch in d if not unicodedata.combining(ch))
    return base if base else c


def fold(text: str) -> str:
    return re.sub(r"\s+", " ", "".join(fold_char(c) for c in text)).strip().lower()


def descendants(vocab: Vocabulary, key: str) -> set[str]:
    """Every topic a filter on `key` should include: the topic, everything below it in the tree, and everything listed under
    it (or under anything below it) with also:. A filter on Sri Lanka therefore includes Colombo (a place linked to the
    country). Hits are stored once, on their own topic; this is how a broad filter reaches the specific ones."""
    below: dict[str, list[str]] = collections.defaultdict(list)
    for t in vocab.topics.values():
        if t.parent:
            below[t.parent].append(t.id)
        for a in t.also:
            below[a].append(t.id)
    out, todo = set(), [key]
    while todo:
        k = todo.pop()
        if k not in out:
            out.add(k)
            todo.extend(below.get(k, ()))
    return out
