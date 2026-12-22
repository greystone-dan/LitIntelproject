"""Join a footnote to the words it hangs on.

Decisions printed before about 1970 name a case in the text ("Tulk v. Moxhay[3]", "Tulk v. Moxhay (3)", "Tulk v. Moxhay 3") and give
its number in a note at the end ("[3] 2 Ph. 774"). Notes may restart at 1 on every printed page, so marks and notes are matched in
order, not by number alone.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass

_NOTE_LINE = re.compile(r"^[ \t]*(?:\[(?P<a>\d{1,3})\]|\((?P<b>\d{1,3})\)|(?P<c>\d{1,3}))\.?[ \t\u00a0]+(?P<body>\S[^\n]*)$", re.M)
_CITEISH = re.compile(r"\[?1[6-9]\d\d\]?|\d+\s+[A-Z][A-Za-z.& ]{0,14}\s*\(?\w*\)?\s*\d+|\b[Ii]bid|\bsupra\b|\bv\.\s|L\.\s?R\.|\bp\.\s?\d|\bR\.S\.|\bc\.\s?\d|\bs\.\s?\d|\bed\.")
_MARK = re.compile(r"(?<![\n\w])(?:\[(?P<a>\d{1,3})\]|\((?P<b>\d{1,3})\))|(?<=[A-Za-z.,’'\]\")])\[(?P<a2>\d{1,3})\]|(?<=[a-zé.,’'\")])[ \u00a0](?P<c>\d{1,3})(?=[ \u00a0,.;:\n—-])(?!\s*(?:[A-Z][a-z]?\.|per\b|%|days|years|months|of\b|and\b|to\b))|(?<=[a-z][.,;’'\")])(?<!\bs\.)(?<!\bc\.)(?<!\bp\.)(?<!pp\.)(?<!ss\.)(?<!art\.)(?<!ara\.)(?<!ras\.)(?<!sec\.)(?<!ect\.)(?<!ol\.)(?<![Nn]o\.) ?(?P<d>\d{1,2})(?=[\s;,)])|(?<=[a-zé])(?P<e>\d{1,2})(?=[\s,.;:)]|$)")


_NEXT_NAME = re.compile(r";|\sv\.\s|\bsupra\b|\b(?:Re|In\s+re|Ex\s+parte)\s+[A-Z]")       # the mark after another name belongs to that name, and "supra" needs no note


@dataclass
class _Note:
    number: int
    start: int          # start of the line
    body: int           # start of the note's words
    end: int
    style: str


class Notes:
    def __init__(self, notes: list[_Note], marks: list[tuple[int, int]], text: str = "") -> None:
        self._text = text
        self.notes = notes
        self.marks = marks                      # (position of the mark, index of its note)
        self._starts = [n.start for n in notes]
        self._mark_pos = [m[0] for m in marks]
        self._by_number: dict[int, int] = {}
        for i, n in enumerate(notes):
            self._by_number.setdefault(n.number, i)

    def __bool__(self) -> bool:
        return bool(self.notes)

    def note_at(self, pos: int) -> int | None:
        i = bisect.bisect_right(self._starts, pos) - 1
        return i if i >= 0 and pos < self.notes[i].end else None

    def is_note_start(self, pos: int) -> bool:
        i = self.note_at(pos)
        return i is not None and pos - self.notes[i].body <= 6

    def index_of(self, number: int) -> int | None:
        return self._by_number.get(number)

    def note_for(self, pos: int, reach: int = 160) -> int | None:
        """The note whose mark is the first one after a name that ends at ``pos``."""
        i = bisect.bisect_left(self._mark_pos, pos - 1)
        if i < len(self.marks) and self.marks[i][0] - pos <= reach and not _NEXT_NAME.search(self._text, pos, max(pos, self.marks[i][0])):
            return self.marks[i][1]
        return None


def read_notes(text: str, body_start: int) -> Notes | None:
    lines = [m for m in _NOTE_LINE.finditer(text, body_start)]
    if not lines:
        return None
    # the notes are the last run of lines of this shape; most of them hold a citation
    run: list = []
    for m in reversed(lines):
        gap = text[m.end() : run[-1].start()] if run else text[m.end() :]
        if run and (len(gap) > 700 or gap.count("\n") > 6):
            break
        if not run and len(gap) > 6000:
            break
        run.append(m)
    run.reverse()
    while run and not _CITEISH.search(run[0].group("body")[:160]):
        run.pop(0)
    # cut at the first line numbered 1 when paragraphs with the same shape come before
    ones = [i for i, m in enumerate(run) if int(m.group("a") or m.group("b") or m.group("c")) == 1]
    if ones:
        run = run[ones[0] :]
    good = [m for m in run if _CITEISH.search(m.group("body")[:200])]
    if not run or len(good) < max(1, 0.5 * len(run)):
        return None
    if sum(len(m.group("body")) for m in run) / len(run) > 420:
        return None
    first = run[0].start()
    if first < body_start + 200:
        return None
    notes = []
    for i, m in enumerate(run):
        style = "a" if m.group("a") else "b" if m.group("b") else "c"
        end = run[i + 1].start() if i + 1 < len(run) else min(len(text), m.end() + 400)
        notes.append(_Note(int(m.group("a") or m.group("b") or m.group("c")), m.start(), m.start("body"), end, style))
    styles = {n.style for n in notes}
    wanted = {n.number for n in notes}
    marks: list[tuple[int, int]] = []
    for m in _MARK.finditer(text, body_start, first):
        kind = "a" if m.group("a") or m.group("a2") else "b" if m.group("b") else "c"
        if kind != "a" and kind not in styles and not (kind == "b" and "a" in styles and False):
            continue
        n = int(m.group("a") or m.group("a2") or m.group("b") or m.group("c") or m.group("d") or m.group("e"))
        if n in wanted:
            marks.append((m.start(), n))
    # match in order: the next note with the same number, at or after the last one matched
    by_number: dict[int, list[int]] = {}
    for i, n in enumerate(notes):
        by_number.setdefault(n.number, []).append(i)
    unique = all(len(v) == 1 for v in by_number.values())
    matched: list[tuple[int, int]] = []
    at = -1
    for pos, n in marks:
        options = by_number[n]
        if unique:
            matched.append((pos, options[0]))
            continue
        later = [i for i in options if i > at]
        if later and later[0] - at <= 12:
            at = later[0]
            matched.append((pos, at))
        elif at in options:
            matched.append((pos, at))
    return Notes(notes, matched, text)
