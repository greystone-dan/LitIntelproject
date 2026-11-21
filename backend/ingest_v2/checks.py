"""Automatic checks run on every chunked decision (chunking-v2 plan, section 2.7).

Each check adds a flag. A decision with no flags "passed"; with only soft flags it is "flagged" for a look;
with a hard flag (text not word-for-word, parts overlapping, reasons text lost) it "failed" and must not be
made current.
"""

from __future__ import annotations

import re

from backend.ingest_v2.chunker import (
    _LABEL_RE,
    ChunkResult,
    _label_values,
    _labelled_title,
    _roman_value,
    heading_shape,
    opens_reasons,
)

HARD_FLAGS = {
    "part_overlap_or_gap",
    "empty_piece",
    "piece_outside_part",
    "reasons_text_lost",
    "duplicate_number",
}
MAX_PARAGRAPH_CHARS = 15000
MAX_HEADING_WORDS = 35
MAX_LABELLED_HEADING_WORDS = (
    70  # "C. The RAD did not err by finding ...": lettered issue titles run long
)
_MARKER_RE = re.compile(
    r"\[\d{1,3}\]"
)  # "[2000]" in a report citation is not a paragraph number


def check_result(text: str, result: ChunkResult) -> dict:
    flags: list[dict] = []

    def flag(code: str, detail: str = "") -> None:
        flags.append({"code": code, "detail": detail})

    # 1. Parts cover the whole text, in order, with no overlap or gap (white space between parts is fine).
    pos = 0
    for part in result.parts:
        if part.start < pos or text[pos : part.start].strip():
            flag(
                "part_overlap_or_gap",
                f"part {part.index} {part.kind} starts at {part.start}, expected {pos}",
            )
        pos = max(pos, part.end)
    if text[pos:].strip():
        flag("part_overlap_or_gap", f"text after the last part from {pos}")

    parts = {p.index: p for p in result.parts}
    # 2. Every heading and paragraph is non-empty, trimmed and inside its part.
    for kind, items in (("heading", result.headings), ("paragraph", result.paragraphs)):
        for item in items:
            piece = text[item.start : item.end]
            if not piece.strip() or piece != piece.strip():
                flag("empty_piece", f"{kind} {item.index}")
            part = parts.get(item.part_index)
            if part is None or item.start < part.start or item.end > part.end:
                flag("piece_outside_part", f"{kind} {item.index}")

    # 3. Inside each set of reasons, every non-space character belongs to a paragraph, a heading or a title line.
    for part in result.parts:
        if part.kind != "reasons":
            continue
        spans = sorted(
            [(h.start, h.end) for h in result.headings if h.part_index == part.index]
            + [
                (p.start, p.end)
                for p in result.paragraphs
                if p.part_index == part.index
            ]
            + list(part.title_spans)
        )
        cursor = part.start
        lost = 0
        overlap = 0
        for start, end in spans:
            if start < cursor:
                overlap += cursor - start
            else:
                lost += len(text[cursor:start].strip())
            cursor = max(cursor, end)
        lost += len(text[cursor : part.end].strip())
        if lost:
            flag(
                "reasons_text_lost",
                f"part {part.index}: {lost} characters not in any paragraph or heading",
            )
        if overlap:
            flag(
                "reasons_text_lost",
                f"part {part.index}: {overlap} characters counted twice",
            )

    # 3b. The reasons hold most of a long decision. Old reports whose footnotes were read as the numbering left
    # nearly the whole decision in the front matter.
    reasons_chars = sum(p.end - p.start for p in result.parts if p.kind == "reasons")
    for part in result.parts:
        if part.kind not in {"front_matter", "tail"}:
            continue
        size = part.end - part.start
        opens = any(
            opens_reasons(line.strip())
            for line in text[part.start : part.end].split("\n")
            if line.strip()
        )
        if (opens and size > reasons_chars) or (
            size > 10000 and size > 3 * reasons_chars
        ):
            flag(
                "reasons_small",
                f"{part.kind} of {size} characters against {reasons_chars} in the reasons",
            )

    # 4. Numbering: unique within a set of reasons, and missing numbers explained.
    seen: dict[tuple[int, int], int] = {}
    for para in result.paragraphs:
        if para.number is None:
            continue
        key = (para.part_index, para.number)
        if key in seen:
            flag(
                "duplicate_number",
                f"paragraph number {para.number} twice in part {para.part_index}",
            )
        seen[key] = para.index
    if result.missing_numbers:
        absent = [n for n in result.missing_numbers if f"[{n}]" not in text]
        present = [n for n in result.missing_numbers if f"[{n}]" in text]
        if present:
            flag(
                "number_skipped",
                f"numbers in the text but not used as paragraphs: {present[:10]}",
            )
        if absent:
            flag(
                "number_absent_in_source",
                f"numbers not in the source text at all: {absent[:10]}",
            )
    if result.numbering == "none":
        flag(
            "unnumbered",
            "no usable paragraph numbers; each line of the reasons is a paragraph",
        )
    elif sum(1 for p in result.paragraphs if p.number is not None) < 3:
        flag("few_paragraphs", "fewer than 3 numbered paragraphs")

    # 5. Headings look like headings.
    for h in result.headings:
        words = len(h.text.split())
        limit = (
            MAX_LABELLED_HEADING_WORDS if _labelled_title(h.text) else MAX_HEADING_WORDS
        )
        if words > limit or "\n" in h.text:
            flag("long_heading", f"heading {h.index}: {words} words")
        if _MARKER_RE.search(h.text):
            flag("heading_contains_number", f"heading {h.index}: {h.text[:60]!r}")

    # 6. No paragraph ends with a heading-shaped line; no very long paragraph.
    for para in result.paragraphs:
        piece = text[para.start : para.end]
        lines = [ln.strip() for ln in piece.split("\n") if ln.strip()]
        if para.kind == "numbered" and len(lines) > 1:
            last = lines[-1]
            shape = heading_shape(last, lines[-2], "")
            in_list = lines[-2].endswith(":") or _next_item(lines[-2], last)
            if shape is not None and (
                _fills_heading_gap(last, result.headings, para.start, para.end)
                or (
                    not in_list
                    and not re.match(r"^(?:\(?[a-z0-9ivx]{1,4}[.)])\s", last)
                )
            ):
                flag("heading_stuck_at_end", f"paragraph {para.number}: {last[:60]!r}")
        if len(piece) > MAX_PARAGRAPH_CHARS:
            flag(
                "very_long_paragraph",
                f"paragraph {para.number}: {len(piece)} characters",
            )

    codes = {f["code"] for f in flags}
    # Reported for information, not defects: the source itself skips a number; a short judgment of one or two
    # paragraphs that starts at 1.
    soft_ignored = {"number_absent_in_source", "few_paragraphs"}
    if codes & HARD_FLAGS:
        status = "failed"
    elif codes - soft_ignored:
        status = "flagged"
    else:
        status = "passed"
    return {
        "status": status,
        "flags": flags,
        "paragraphs": sum(1 for p in result.paragraphs),
        "numbered": sum(1 for p in result.paragraphs if p.number is not None),
        "headings": len(result.headings),
        "parts": [p.kind for p in result.parts],
        "opinions": sum(1 for p in result.parts if p.kind == "reasons"),
    }


def _item_keys(text: str) -> dict[str, tuple[int, ...]]:
    """The list styles a line's label may belong to, with its value: "10.4." is digit (10, 4), "D." upper (4),
    "IV." roman (4), "(c)" plower (3). A single "I", "V" or "X" may be roman or a letter."""
    match = _LABEL_RE.match(text or "")
    if not match:
        return {}
    if match.group("roman") or match.group("upper"):
        return {style: (value,) for style, value in _label_values(text).items()}
    if match.group("digit"):
        return {"digit": tuple(int(n) for n in match.group("digit").split("."))}
    for key, kind in (
        ("lower", "letter"),
        ("lroman", "roman"),
        ("plower", "letter"),
        ("proman", "roman"),
        ("pdigit", "digit"),
        ("pupper", "letter"),
    ):
        label = match.group(key)
        if label:
            if kind == "letter":
                value = ord(label.lower()) - 96
            elif kind == "roman":
                value = _roman_value(label.upper()) or 0
            else:
                value = int(label)
            keys = {key: (value,)}
            if key in ("lower", "plower") and label in "ivx":
                roman = "lroman" if key == "lower" else "proman"
                keys[roman] = (_roman_value(label.upper()) or 0,)
            return keys
    return {}


def _successor(a: tuple[int, ...], b: tuple[int, ...]) -> bool:
    """b is the item right after a at the same depth: (2,) -> (3,), (10, 3) -> (10, 4)."""
    return len(a) == len(b) and a[:-1] == b[:-1] and a[-1] > 0 and b[-1] == a[-1] + 1


def _next_item(body_line: str, last: str) -> bool:
    """True when ``last`` is the next item of the list ``body_line`` belongs to ("B." after "A. ...", "4." after
    "3."). "IV. Standard of Review" after "D. Did the RAD err ...?" and "10.4. Item (a)" after "10. The
    adjustments ..." are not: those are headings after the list."""
    body, head = _item_keys(body_line), _item_keys(last)
    return any(_successor(body[s], head[s]) for s in body.keys() & head.keys())


def _fills_heading_gap(last: str, headings, start: int, end: int) -> bool:
    """True when ``last`` is the missing step of the decision's own heading sequence: the nearest heading of its
    style before the paragraph is one less and the nearest one after it is one more ("III. Issues" ...
    "IV. Standard of Review" stuck at the end of a paragraph ... "V. Analysis")."""
    keys = _item_keys(last)
    if not keys:
        return False
    for style, value in keys.items():
        before = [
            _item_keys(h.text).get(style)
            for h in headings
            if h.end <= start and style in _item_keys(h.text)
        ]
        after = [
            _item_keys(h.text).get(style)
            for h in headings
            if h.start >= end and style in _item_keys(h.text)
        ]
        if (
            before
            and after
            and _successor(before[-1], value)
            and _successor(value, after[0])
        ):
            return True
    return False
