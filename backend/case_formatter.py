"""Deterministic reader formatting for stored decision text.

``format_decision`` classifies the lines of ``Case.full_text`` into typed blocks.
It never edits text: every block is a ``[start, end)`` code-point range into the
original string (the same offsets citations, tags and discussion units use), so
the reader can render structure while the intelligence layers stay aligned.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

from .paragraph_markers import find_marker, plausible

DECISION_MARKER = "Decision Content"

_ROLE_RE = re.compile(
    r"^(?:Applicants?|Respondents?|Appellants?|Plaintiffs?|Defendants?|Intervener|Interveners|"
    r"Petitioners?|Moving Party|Responding Party)(?:\s*\(.*\))?[,.]?$",
    re.IGNORECASE,
)
_CONNECTOR_RE = re.compile(r"^(?:BETWEEN:?|and|v\.?|‑ and ‑|- and -)$", re.IGNORECASE)
_DOCTITLE_RE = re.compile(
    r"^(?:(?:JUDGMENT|REASONS|ORDER|DIRECTION|AMENDED)[A-Z ,]*(?: and [A-Z ,]+)?"
    r"|REASONS FOR (?:JUDGMENT|ORDER|ASSESSMENT)[A-Z ,]*(?: and [A-Z ,]+)?)$"
)
_PARA_RE = re.compile(r"^\[(\d{1,3})\]\s+(?=\S)")
_GLUED_PARA_RE = re.compile(r"^(?P<head>(?:[IVX]+|[A-Z]|\d{1,2})\.\s+\S.{0,160}?)\s+(?P<mark>\[(?P<n>\d{1,3})\])\s+(?=\S)")
_HEADING_RE = re.compile(r"^(?P<label>[IVX]+|[A-Z]|\d{1,2})\.\s+(?P<title>[A-Z][^\n]{1,160})$")
# A lettered or numbered issue heading that is a long question ("C. Do the guidelines ... fetter the discretion ... ?").
_LONG_QUESTION_HEADING_RE = re.compile(r"^(?P<label>[IVX]+|[A-Z]|\d{1,2})\.\s+(?P<title>[A-Z][^\n]{160,300}\?)$")
_UPPER_HEADING_RE = re.compile(r"^[A-Z][A-Z0-9 ,;:&’'()/\-]{3,80}$")
_LISTITEM_RE = re.compile(r"^(?:\([a-z]{1,3}\)|\([ivx]{1,5}\)|\(\d{1,2}\)|\d{1,2}\))\s+\S")
_FOOTER_START_RE = re.compile(r"^(?:(?:NAMES OF COUNSEL AND )?SOLICITORS OF RECORD|APPEARANCES):?$")
_COUNSEL_START_RE = re.compile(r"^(?:Solicitors?|Attorneys?|Counsel|Appeal (?:allowed|dismissed)|Judgment accordingly)", re.IGNORECASE)
_BARE_PARA_RE = re.compile(r"^(\d{1,3})\s+(?=\S)(?!(?:January|February|March|April|May|June|July|August|September|October|November|December|janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)\s+\d{4}\b)", re.IGNORECASE)
_FOOTNOTE_RE = re.compile(r"^\[(\d{1,3})\]\s+(?=\S)")
_SIGNATURE_RE = re.compile(
    r"^(?:[A-ZÀ-Ý][A-ZÀ-Ý'’ .\-]{2,40} (?:J\.A\.|J\.|C\.J\.|C\.J\.C\.|P\.)|J\.A\.|J\.|Judge|Prothonotary|Justice|Juge|Assessment Officer)$"
)
_SIGNED_NAME_RE = re.compile(r'^[“"][A-Z][^“”"]{3,60}[”"]$')
# "I agree. C. Michael Ryer J.A." and "D. G. Near J.A." (mixed case, with initials, optional closing quote mark)
_SIGNED_JUDGE_RE = re.compile(
    r"^[“\"]?(?:I (?:agree|concur)\.?\s+)?(?:[A-Z][A-Za-z’'\-]*\.?\s+){1,4}(?:J\.A\.|J\.|C\.J\.|C\.J\.C\.|P\.)[”\"]?$"
)
# the judge line of an old-format cover: "Muldoon, J ." (a stray space before the full stop)
_COVER_JUDGE_RE = re.compile(r"^[A-Z][\w’'\-]+(?: [A-Z][\w’'\-]+)*,\s*(?:J\.A\.|C\.J\.|J|P)\s*\.?$")
_COURTLINE_START_RE = re.compile(
    r"^(?:Heard at|Judgment delivered|Reasons for judgment|REASONS FOR JUDGMENT|Concurred in by|Dissenting reasons|Certified true translation|Date:|Docket:)",
    re.IGNORECASE,
)
_PLAIN_HEADING_RE = re.compile(
    r"^(?:Analysis(?: and decision)?|Conclusion|Background|Issues?|Facts|Overview|Introduction|Decision|Disposition|Standard of review|Relevant legislation|Costs?)$",
    re.IGNORECASE,
)
_OPERATIVE_RE = re.compile(r"^(?:THIS COURT[’']S (?:JUDGMENT|ORDER)(?: is)?(?: that)?:?|JUDGMENT|ORDER)$")
_QUOTE_FILLER_RE = re.compile(r"^(?:\[…\]|…|\.\.\.|\[Emphasis (?:added\.?|in original\.?)\]|\[footnotes? omitted\]|\[Citations? omitted\])$", re.IGNORECASE)
_NOTE_SHAPE_RE = re.compile(
    r"^\[(\d{1,3})\]\s+(?:\(\d{4}\)|\[\d{4}\]|\d{1,3}\s+(?:\d{1,3}\s+)?[A-Z][A-Za-z.]*\s|(?:Ibid|Id\.|Supra|Pp?\.\s|Vol\.?\s|Ch\.\s|R\.\s?&\s|L\.\s?R\.\s))"
)
# "IV. ANALYSIS A. STANDARD OF REVIEW": two printed headings run together on one line
_DOUBLE_HEADING_RE = re.compile(r"^(?P<h1>(?:[IVX]+)\.\s+[A-Z][A-Z ,’'\-]{2,60}?)\s+(?P<h2>[A-Z]\.\s+[A-Z][A-Z ,’'\-]{2,80})$")
# the same in mixed case: "V. The Tribunal's treatment of the evidence A. The principles"
_MIXED_DOUBLE_HEADING_RE = re.compile(r"^(?P<h1>[IVX]+\.\s+[A-Z][^.\n?;:]{2,120}?)\s+(?P<h2>[A-HJ-UW-Z]\.\s+[A-Z][^.\n?;:]{2,120})$")
_LIST_LABEL_RE = re.compile(r"^(?:(?P<num>\d{1,2})|(?P<let>[A-Z]))\.\s+\S")
_TRANSCRIPT_RE = re.compile(r"^[QA]\.\s+\S")
_SIGNED_NAME_LINE_RE = re.compile(r"^[“\"]?[A-ZÀ-Ý][\w’'\-.]*(?:\s+[\wÀ-ÿ’'\-.]+){1,4}[”\"]?$")
_SIGNED_TITLE_LINE_RE = re.compile(r"^(?:J\.A\.|JJ\.A\.|J\.|JJ\.|C\.J\.|C\.J\.C\.|P\.)[”\"]?$")
_TOC_START_RE = re.compile(r"^(?:table of contents|table des matières|contents)\b.{0,20}$", re.IGNORECASE)
_TOC_LABEL_RE = re.compile(r"^(?:paragraphs?|pages?|paras?\.?|paragraphes?)$", re.IGNORECASE)
_TOC_TAIL_RE = re.compile(r"\s*\[\d{1,3}\]$")
_APPENDIX_RE = re.compile(r"^(?:APPENDIX|Appendix|ANNEX|Annex|ANNEXE|Annexe)(?:\s+[A-Z0-9IVX]{1,4})?[.:]?$")
_COUNSEL_FOR_RE = re.compile(r"^(?:solicitors?|attorneys?(?:\s+general)?)\s+for\s+(?:the\s+)?[\w ,.'’()-]{3,80}:", re.IGNORECASE)
_LOWER_AFTER_MARK_RE = re.compile(r"\[\d{1,3}\]\s+[a-zà-ÿ]")
_ROMAN = {"I", "V", "X"}
_SUBHEADING_MAX_WORDS = 20
_SUBHEADING_MAX_CHARS = 140
_NON_HEADING_UPPER = {"SOLICITORS OF RECORD", "APPEARANCES"}


def _lines(text: str) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    pos = 0
    for raw in text.split("\n"):
        out.append((pos, pos + len(raw), raw))
        pos += len(raw) + 1
    return out


def _block(kind: str, start: int, end: int, **extra: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"type": kind, "start": start, "end": end}
    row.update({key: value for key, value in extra.items() if value is not None})
    return row


def _looks_like_subheading(text: str) -> bool:
    """A short unnumbered line in title case with no closing punctuation ("Definitions", "(2) General Questions of Law ...")."""
    body = re.sub(r"^(?:\(\d{1,2}\)|\([a-z]{1,3}\))\s+", "", text)
    if re.match(r"^\([a-z]{1,3}\)\s", text) and re.search(r"\d", body):
        return False  # a lettered item with a number in it ("(a) CIMA 1") is a list entry, not a heading
    words = body.split()
    if not words or len(text) > _SUBHEADING_MAX_CHARS or len(words) > _SUBHEADING_MAX_WORDS:
        return False
    if not body[0].isupper() or text.endswith((".", ",", ";", ":", "?", "!", "”", '"')):
        return False
    # title case: every long word starts with a capital letter, apart from small joining words
    small = {"of", "the", "and", "or", "to", "in", "on", "for", "as", "a", "an", "by", "at", "with", "et", "de", "du", "des", "la", "le", "les", "à", "au", "aux", "d'", "l'"}
    return all(w[0].isupper() or w[0].isdigit() or w.lower() in small or not w[0].isalpha() for w in words)


def _next_is_paragraph(lines: list[tuple[int, int, str]], i: int, last: int) -> bool:
    """The next non-empty line is a numbered paragraph ("[17] ..." or the next bare number): a heading sits before one."""
    for j in range(i + 1, len(lines)):
        raw = lines[j][2]
        if not raw.strip():
            continue
        if _PARA_RE.match(raw):
            return True
        bare = _BARE_PARA_RE.match(raw)
        return bool(bare and int(bare.group(1)) == last + 1)
    return False


def _prev_text(lines: list[tuple[int, int, str]], i: int) -> str:
    for j in range(i - 1, -1, -1):
        if lines[j][2].strip():
            return lines[j][2].strip()
    return ""


def _next_text_index(lines: list[tuple[int, int, str]], i: int) -> int | None:
    for j in range(i + 1, len(lines)):
        if lines[j][2].strip():
            return j
    return None


def _footer_next(lines: list[tuple[int, int, str]], i: int) -> str:
    """The line after a "FEDERAL COURT" footer line, looking past a "TRIAL DIVISION" line (old decisions print both)."""
    for j in range(i + 1, min(len(lines), i + 3)):
        t = lines[j][2].strip()
        if t and not re.match(r"^(?:TRIAL DIVISION|TRIBUNAL DIVISION|SECTION DE PREMI[ÈE]RE INSTANCE)$", t):
            return t
    return ""


def _toc_lines(lines: list[tuple[int, int, str]], body_from: int) -> set[int]:
    """Lines of a printed table of contents: "Table of Contents", then entries (each may end "[14]"), then the first entry again as the real heading."""
    out: set[int] = set()
    i = body_from
    while i < len(lines):
        if not _TOC_START_RE.match(lines[i][2].strip()):
            i += 1
            continue
        window = [j for j in range(i + 1, min(len(lines), i + 400)) if lines[j][2].strip()][:160]
        entries = [j for j in window if not _TOC_LABEL_RE.match(lines[j][2].strip())]
        if len(entries) < 4:
            i += 1
            continue
        first = entries[0]
        key = _TOC_TAIL_RE.sub("", lines[first][2].strip()).lower()
        repeat = next((j for j in entries[2:] if lines[j][2].strip().lower() == key), None)
        if repeat is None:
            i += 1
            continue
        out.update(j for j in range(i, repeat) if lines[j][2].strip())
        i = repeat
    return out


def _list_lines(lines: list[tuple[int, int, str]], body_from: int) -> set[int]:
    """Lines of "1. ..." / "2. ..." (or "A." / "B.") runs: consecutive same-kind labels counting up are a list, never section headings."""
    out: set[int] = set()
    run: list[int] = []
    prev: tuple[str, int] | None = None
    for i in range(body_from, len(lines)):
        t = lines[i][2].strip()
        if not t:
            continue
        m = _LIST_LABEL_RE.match(t)
        cur = None
        if m:
            cur = ("n", int(m.group("num"))) if m.group("num") else ("l", ord(m.group("let")))
        if cur and prev and cur[0] == prev[0] and cur[1] == prev[1] + 1 and run:
            run.append(i)
        else:
            if len(run) >= 2:
                out.update(run)
            run = [i] if cur else []
        prev = cur
    if len(run) >= 2:
        out.update(run)
    return out


def _quoted_number(lines: list[tuple[int, int, str]], i: int, last: int, top: int, seen: bool) -> bool:
    """True when the "[n]" line at ``i`` is a paragraph number of a quoted decision, not the next paragraph of this one.

    A number that follows the paragraph before it (or the highest so far, as the glued-marker rule does) is a paragraph.
    Any other number is a quotation only when one of the next numbered lines does continue this decision's own sequence
    (a quoted [89] between [42] and [43]); a real jump forward (a gap in the printed numbers) carries on as paragraphs.
    """
    if not seen:
        return False
    n = int(_PARA_RE.match(lines[i][2]).group(1))
    prev = _prev_text(lines, i)
    opens_quote = bool(re.match(r"^\[\d{1,3}\]\s+[“\"«]", lines[i][2]))
    introduced = prev.endswith(":") or opens_quote
    if n == last:
        # a repeated number is a typing slip in the decision, unless the line before introduces a quotation
        return introduced
    if n == last + 1 and introduced:
        # "...as follows:" then a quoted [41], then the decision's own [41]: the first of the two is the quotation
        for j in range(i + 1, len(lines)):
            m = _PARA_RE.match(lines[j][2])
            if m:
                if int(m.group(1)) == n:
                    return True
                break
    if n > last + 1:
        # a quoted [5] ahead of the real [4]: the number that should come next is one of the next three numbered lines
        seen_next = 0
        for j in range(i + 1, len(lines)):
            m = _PARA_RE.match(lines[j][2])
            if not m:
                continue
            if int(m.group(1)) == last + 1:
                return True
            seen_next += 1
            if seen_next >= 3:
                break
    if plausible(n, last, top):
        return False
    looked = 0
    for j in range(i + 1, len(lines)):
        m = _PARA_RE.match(lines[j][2])
        if not m:
            continue
        if plausible(int(m.group(1)), last, top):
            return True
        looked += 1
        if looked >= 8:
            break
    return False


def _heading_match(text: str):
    """The heading pattern, plus the long question headings that the 160-character cap would turn into body text."""
    return _HEADING_RE.match(text) or (_LONG_QUESTION_HEADING_RE.match(text) if len(text) > 160 else None)


def _heading_level(label: str) -> int:
    if label.isdigit():
        return 3
    if len(label) == 1 and label not in _ROMAN:
        return 2
    return 1


def _drop_repeated_cover(blocks: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """Court of Appeal PDFs print the cover lines (date, docket, citation, coram, parties) on the title page and again above the reasons: keep the first copy."""
    first_para = next((k for k, b in enumerate(blocks) if b["type"] == "para"), len(blocks))
    cover = blocks[:first_para]
    start = 1 if cover and cover[0]["type"] == "meta" else 0
    if len(cover) - start < 12:
        return blocks
    lines = [text[b["start"] : b["end"]].strip() for b in cover]
    for j in range(start + 4, len(cover)):
        if lines[j] != lines[start]:
            continue
        k = 0
        while j + k < len(cover) and start + k < j and lines[j + k] == lines[start + k]:
            k += 1
        if k >= 5:
            drop = set(range(j, j + k))
            return [b for idx, b in enumerate(blocks) if idx not in drop]
        break
    return blocks


_QUOTE_NUMBERED = re.compile(r"^(?!(?:19|20)\d\d\b)(?:¶\s*)?\d+(?:\.\d+)*\.?\s*(?:\(\d+(?:\.\d+)?\)\s*)?\s[^\W\d_]")
_QUOTE_NOTE = re.compile(r"^[\[(](?:emphasis|my emphasis|underlining|translation|traduction|je souligne|soulignement)\b", re.I)
_LIST_START = re.compile(r"^(?:[•·▪●◦\-–—*]|\(?[A-Za-z]{1,4}[.)]|\(\d+\))")


def _looks_quoted(line: str) -> bool:
    """A line that shows it is quoted material rather than the Court's own list (see _quotes_after_colon)."""
    line = line.strip()
    if not line or line.endswith("?"):
        return False
    if _QUOTE_NOTE.match(line) or _QUOTE_NUMBERED.match(line):
        return True
    return len(line) > 160 and not _LIST_START.match(line)


def _quotes_after_colon(blocks: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """Lines quoted after a paragraph that ends with a colon are a block quote, even without quotation marks.

    "[24] ... the IRPA, which provides:" followed by the quoted sections (their title lines, "36 (1) ...", "(a) ...") came
    out as ordinary text at the paragraph's margin (bug report of 2026-12-17). The unnumbered lines between such a paragraph
    and the next numbered paragraph or heading are quoted material in the stored decisions (checked on a sample of FC
    decisions), so they take the quote style, but only when the run shows a sign of quoted material: a line that starts with
    a section or paragraph number ("36 (1) ...", "121 To constitute ..."), a long line of prose that does not start with a
    bullet or a letter, or an "[Emphasis added]" / "[translation]" note. The Court's own short lists (the issues, a list of
    factors, "a. ... b. ...", bullets, questions) have none of these and keep their own style (checked 2027-01-01 on 400
    random FC, FCA and SCC decisions).
    """
    out = [dict(block) for block in blocks]
    i = 0
    while i < len(out):
        block = out[i]
        if block["type"] == "para" and text[block["start"]:block["end"]].rstrip().endswith(":"):
            j = i + 1
            while j < len(out) and out[j]["type"] in ("text", "listitem", "quote"):
                j += 1
            if any(out[k]["type"] == "text" and _looks_quoted(text[out[k]["start"]:out[k]["end"]]) for k in range(i + 1, j)):
                for k in range(i + 1, j):
                    out[k]["type"] = "quote"
            i = j
            continue
        i += 1
    return out


def format_decision(
    text: str | None, cited_paragraph_counts: Mapping[int, int] | None = None
) -> list[dict[str, Any]]:
    """Return ordered, non-overlapping typed blocks covering the non-blank lines of ``text``."""
    if not text:
        return []
    lines = _lines(text)
    marker = next((i for i, (_, _, raw) in enumerate(lines) if raw.strip() == DECISION_MARKER), None)
    blocks: list[dict[str, Any]] = []
    body_from = 0
    if marker is not None:
        header_end = lines[marker][1]
        if header_end > 0:
            blocks.append(_block("meta", 0, header_end))
        body_from = marker + 1

    footer_from = len(lines)
    court_footer = [
        i
        for i in range(body_from, len(lines) - 1)
        if re.match(r"^FEDERAL COURT(?: OF (?:APPEAL|CANADA))?$", lines[i][2].strip())
        and _FOOTER_START_RE.match(_footer_next(lines, i))
    ]
    if court_footer:
        footer_from = court_footer[-1]
    else:
        for i in range(len(lines) - 1, body_from - 1, -1):
            if _FOOTER_START_RE.match(lines[i][2].strip()):
                footer_from = i
                break
    toc_lines = _toc_lines(lines, body_from)
    list_lines = _list_lines(lines, body_from)
    in_appendix = False
    skip_until = -1
    in_counsel = False
    first_para_seen = False
    last_num = 0
    top_num = 0  # highest paragraph number seen; decisions with a mistyped number must not stall the sequence
    for i in range(body_from, len(lines)):
        start, end, raw = lines[i]
        stripped = raw.strip()
        if not stripped or i <= skip_until:
            continue
        if i >= footer_from:
            blocks.append(_block("footer", start, end))
            continue
        if i in toc_lines:
            blocks.append(_block("toc", start, end))
            continue
        if first_para_seen and not in_appendix and _APPENDIX_RE.match(stripped):
            in_appendix = True  # extracts printed after the reasons carry the numbers of the decisions they quote
        if not in_counsel and first_para_seen and (_TRANSCRIPT_RE.match(stripped) or in_appendix and _PARA_RE.match(raw)):
            near = [lines[j][2].strip() for j in (i - 1, i + 1) if 0 <= j < len(lines) and lines[j][2].strip()]
            if in_appendix and _PARA_RE.match(raw) or any(_TRANSCRIPT_RE.match(t) and t[0] != stripped[0] for t in near):
                blocks.append(_block("quote", start, end))
                continue
        double = (_DOUBLE_HEADING_RE.match(stripped) or _MIXED_DOUBLE_HEADING_RE.match(stripped)) if not in_counsel else None
        if double:
            first = double.group("h1")
            second_start = start + raw.index(double.group("h2"))
            blocks.append(_block("heading", start, start + len(first), level=_heading_level(first.split(".")[0])))
            blocks.append(_block("heading", second_start, end, level=_heading_level(double.group("h2").split(".")[0])))
            continue
        glued = _GLUED_PARA_RE.match(raw)
        if glued:
            label = glued.group("head")
            hm = _heading_match(label)
            if hm:
                head_end = start + len(glued.group("head"))
                blocks.append(_block("heading", start, head_end, level=_heading_level(hm.group("label"))))
                mark_start = start + glued.start("mark")
                blocks.append(
                    _block("para", mark_start, end, num=int(glued.group("n")), mark_end=mark_start + len(glued.group("mark")))
                )
                first_para_seen = True
                continue
        para = _PARA_RE.match(raw)
        if para and len(raw) <= 120 and _NOTE_SHAPE_RE.match(raw):
            blocks.append(_block("footnote", start, end, num=int(para.group(1))))
            continue
        prior = _prev_text(lines, i)
        if para and not in_counsel and not first_para_seen and prior and _LOWER_AFTER_MARK_RE.match(raw) and not prior.endswith((".", "?", "!", ":", ";", "”", '"', ")")):
            # "...Court of Appeal[1]" then "[1] sustaining, by a majority, ...": a footnote marker inside a sentence
            blocks.append(_block("text", start, end))
            continue
        if para and not in_counsel and _quoted_number(lines, i, last_num, top_num, first_para_seen):
            # "[16] ..." inside a quotation from another decision: not a paragraph of this one
            blocks.append(_block("quote", start, end))
            continue
        if para and not in_counsel:
            first_para_seen = True
            last_num = int(para.group(1))
            top_num = max(top_num, last_num)
            blocks.append(_block("para", start, end, num=last_num, mark_end=start + len(para.group(0).rstrip())))
            continue
        bare = _BARE_PARA_RE.match(raw)
        # Modern SCC reasons number paragraphs without brackets; only trust the next number in sequence.
        if bare and not in_counsel and int(bare.group(1)) == last_num + 1 and marker is not None:
            first_para_seen = True
            last_num += 1
            blocks.append(_block("para", start, end, num=last_num, mark_end=start + len(bare.group(1))))
            continue
        if not in_counsel and not _PARA_RE.match(raw):
            found = find_marker(raw, last_num, top_num)
            if found is not None and not first_para_seen and found.head_end and raw[found.mark_end :].lstrip()[:1].islower():
                found = None  # "...British Columbia [1] sustaining ...": a footnote marker inside a sentence
            if found is not None:
                if found.head_end:
                    blocks.append(_block("heading", start, start + found.head_end, level=2))
                first_para_seen = True
                last_num = found.num
                top_num = max(top_num, last_num)
                blocks.append(_block("para", start + found.mark_start, end, num=found.num, mark_end=start + found.mark_end))
                continue
        if in_counsel and _FOOTNOTE_RE.match(raw):
            blocks.append(_block("footnote", start, end, num=int(_FOOTNOTE_RE.match(raw).group(1))))
            continue
        if (stripped.lower().startswith("solicitors for") or _COUNSEL_FOR_RE.match(stripped)) and not _PARA_RE.match(raw):
            in_counsel = True
            blocks.append(_block("footer", start, end))
            continue
        if in_counsel:
            blocks.append(_block("footer", start, end))
            continue
        if not first_para_seen:
            if _DOCTITLE_RE.match(stripped):
                blocks.append(_block("doctitle", start, end))
            elif _ROLE_RE.match(stripped):
                blocks.append(_block("role", start, end))
            elif _CONNECTOR_RE.match(stripped):
                blocks.append(_block("connector", start, end))
            elif _SIGNATURE_RE.match(stripped) or _COVER_JUDGE_RE.match(stripped) or _COURTLINE_START_RE.match(stripped):
                blocks.append(_block("courtline", start, end))
            elif re.match(r"^(?:Date|Docket|Citation|Neutral citation|Neutral Citation|File No\.?|Present|PRESENT|Coram|CORAM):", stripped) or re.match(
                r"^(?:Ottawa|Toronto|Montréal|Montreal|Vancouver|Calgary|Winnipeg|Halifax|Edmonton|Quebec|Québec),\s", stripped
            ):
                blocks.append(_block("courtline", start, end))
            else:
                hm = _heading_match(stripped)
                if hm and not stripped.endswith("."):
                    blocks.append(_block("heading", start, end, level=_heading_level(hm.group("label"))))
                elif _UPPER_HEADING_RE.match(stripped) and stripped not in _NON_HEADING_UPPER and len(stripped.split()) <= 8:
                    blocks.append(_block("caption", start, end))
                else:
                    blocks.append(_block("text", start, end))
            continue
        prev = blocks[-1]["type"] if blocks else None
        nxt = _next_text_index(lines, i)
        if (
            len(stripped) < 50
            and _SIGNED_NAME_LINE_RE.match(stripped)
            and not _SIGNATURE_RE.match(stripped)
            and nxt is not None
            and _SIGNED_TITLE_LINE_RE.match(lines[nxt][2].strip())
        ):
            blocks.append(_block("signature", start, lines[nxt][1]))  # "Yves de Montigny" / "J.A." is one signature
            skip_until = nxt
            continue
        if _SIGNATURE_RE.match(stripped) or _SIGNED_JUDGE_RE.match(stripped) or (_SIGNED_NAME_RE.match(stripped) and len(stripped) < 50):
            blocks.append(_block("signature", start, end))
        elif _COURTLINE_START_RE.match(stripped):
            blocks.append(_block("courtline", start, end))
        elif _OPERATIVE_RE.match(stripped) or _PLAIN_HEADING_RE.match(stripped):
            blocks.append(_block("heading", start, end, level=1))
        elif _QUOTE_FILLER_RE.match(stripped) and prev in ("quote", "text", "para"):
            blocks.append(_block("quote", start, end))
        elif stripped[0] in "“\"" and len(stripped) >= 80:
            blocks.append(_block("quote", start, end))
        else:
            hm = _heading_match(stripped)
            listed = bool(hm) and hm.group("label") not in _ROMAN and len(hm.group("label")) < 3 and (
                i in list_lines or _prev_text(lines, i).endswith(":")
            )
            if hm and listed:
                blocks.append(_block("listitem", start, end))  # a numbered question or list item, not a section heading
            elif hm and not stripped.endswith((".", ",", ";", ":")):
                blocks.append(_block("heading", start, end, level=_heading_level(hm.group("label"))))
            elif _UPPER_HEADING_RE.match(stripped) and stripped not in _NON_HEADING_UPPER and len(stripped.split()) <= 8:
                blocks.append(_block("heading", start, end, level=1))
            elif _looks_like_subheading(stripped) and _next_is_paragraph(lines, i, last_num):
                blocks.append(_block("heading", start, end, level=2))
            elif _LISTITEM_RE.match(stripped):
                blocks.append(_block("listitem", start, end))
            else:
                blocks.append(_block("text", start, end))
    blocks = _quotes_after_colon(blocks, text)
    blocks = _drop_repeated_cover(blocks, text)
    for block in blocks:
        if block["type"] != "para":
            continue
        count = int((cited_paragraph_counts or {}).get(block["num"], 0))
        if count > 0:
            block["cited_by_count"] = count
            block["citation_tooltip"] = f"Cited by {count} case{'s' if count != 1 else ''}"
    return blocks
