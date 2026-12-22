"""Where a decision ends and where its order blocks stand (JUDGMENT, ORDER, THIS COURT ORDERS ...)."""

from __future__ import annotations

import re
from typing import NamedTuple

# the page after the decision that lists the docket, the parties and the lawyers
COVER_EN = re.compile(
    r"(?m)^[ \t]*(?:FEDERAL\s+COURT(?:\s+OF\s+(?:CANADA|APPEAL))?|"
    r"COURT\s+MARTIAL\s+APPEAL\s+COURT[^\n]*|"
    r"FEDERAL\s+COURT[^\n]{0,30}DIVISION)[ \t]*\n(?:[ \t]*\n|[ \t]*(?:TRIAL|"
    r"APPEAL)\s+DIVISION[ \t]*\n)*[ \t]*(?:NAMES?|SOLICITORS|COUNSEL|DOCKETS?|STYLE|"
    r"COURT\s+(?:FILE|NO))\b|^[ \t]*(?:NAMES?\s+OF\s+COUNSEL|SOLICITORS\s+OF\s+RECORD|"
    r"COUNSEL\s+OF\s+RECORD|STYLE\s+OF\s+CAUSE)|"
    r"^[ \t]*DOCKETS?[ \t]*:[^\n]*\n(?:[ \t]*\n)*[ \t]*STYLE"
)
COVER_FR = re.compile(
    r"(?m)^[ \t]*(?:COUR\s+(?:F[ÉE]D[ÉE]RALE|"
    r"D['\u2019]APPEL\s+F[ÉE]D[ÉE]RALE)[^\n]{0,30})[ \t]*\n(?:[ \t]*\n|"
    r"[ \t]*SECTION[^\n]*\n)*[ \t]*(?:NOMS?|AVOCATS|DOSSIERS?|INTITUL[ÉE])\b|"
    r"^[ \t]*(?:NOMS?\s+DES\s+AVOCATS|AVOCATS\s+INSCRITS|INTITUL[ÉE]\s*:)|"
    r"^[ \t]*DOSSIERS?[ \t]*:[^\n]*\n(?:[ \t]*\n)*[ \t]*INTITUL"
)
# the headings and phrases that open an order
ORDER_HEADING = (
    r"(?:(?:AMENDED|SUPPLEMENTARY|PUBLIC|FINAL|INTERIM|INTERLOCUTORY|PARTIAL|CONFIDENTIAL|FORMAL|"
    r"CONSENT|CORRECTED|FURTHER)\s+)*(?:JUDGE?MENT|ORDERS?|DISPOSITION|J\s*U\s*D\s*G\s*M\s*E\s*N\s*T|"
    r"O\s*R\s*D\s*E\s*R)(?:\s*(?:AND|/|&)\s*(?:ORDERS?|JUDGE?MENT))?"
)
ORDER_MARK_EN = re.compile(
    r"(?m)^[ \t]*(?:\[?\d+[\].]\s*)?(?:"
    + ORDER_HEADING
    + r"(?:\s+(?:IN|in|In|FOR|for|RE|No|T-|IMM|\(|-|\u2013|"
    r"OF\s+THE\s+COURT)[^\n]{0,120})?\s*:?[ \t]*$|(?:JUDGMENT|ORDER)\s*:\s)|(?:THIS|"
    r"THE)\s+(?:HONOURABLE\s+)?COURT(?:['\u2019\u00b4`]?S)?\s*:?\s*(?:HEREBY\s+)?(?:JUDGE?MENT|"
    r"ORDERS?|ADJUDGES|DECLARES|HEREBY|FURTHER\s+ORDERS|RULES|DISMISSES|GRANTS|ALLOWS)\b|"
    r"\b(?:THIS|THE)\s+COURT\s+(?:MAKES|ISSUES|RENDERS)\s+THE\s+FOLLOWING\s+(?:ORDERS?|"
    r"JUDGE?MENT)|(?m:^[ \t]*(?:This|The)\s+Court\s+(?:hereby\s+)?(?:orders|adjudges|ORDERS|"
    r"ADJUDGES)\b)|\bIT\s+IS\s+(?:HEREBY\s+|THEREFORE\s+|FURTHER\s+)*(?:ORDERED|ADJUDGED|"
    r"DECLARED)|\b(?:IT\s+IS\s+)?THE\s+(?:JUDGE?MENT|ORDER)\s+OF\s+(?:THIS|THE)\s+COURT(?:\s+IS)?|"
    r"(?m:^[ \t]*(?:Order|Judgment|Disposition)[ \t]*:?[ \t]*$)|\b(?:THE|THIS)\s+(?:APPLICATION|"
    r"MOTION|APPEAL|ACTION)S?\s+(?:FOR\s+[A-Z ]+)?(?:IS|ARE)\s+(?:DISMISSED|GRANTED|ALLOWED|"
    r"DENIED)"
)
ORDER_MARK_FR = re.compile(
    r"(?m)^[ \t]*(?:JUGEMENT|ORDONNANCES?|DISPOSITIF)(?:\s+(?:ET|"
    r"MODIFI[ÉE]E?)\s+\w+)?(?:\s+(?:DANS|dans|AU|au|POUR|\()[^\n]{0,120})?\s*:?[ \t]*$|"
    r"\bLA\s+(?:PR[ÉE]SENTE\s+)?COUR\s+(?:STATUE|ORDONNE|REND|D[ÉE]CLARE|ADJUGE|REJETTE|ACCUEILLE|"
    r"ACCORDE)\b|\bLE\s+JUGEMENT\s+DE\s+(?:LA|NOTRE)\s+(?:PR[ÉE]SENTE\s+)?COUR\s+EST|"
    r"\bLE\s+PR[ÉE]SENT\s+JUGEMENT"
)
# a signature: the judge's title alone on a line, or a name in quotation marks alone on a line
SIGNATURE = re.compile(
    r"(?im)^[ \t]*(?:\W{0,2}\(?s(?:gd|"
    r"ign[ée])?\.?\)?[ \t]*)?(?:[\"\u201c\u201d\u00ab][ \t]*[^\n\"\u201c\u201d\u00ab\u00bb"
    r"]{3,45}[\"\u201d\u201c\u00bb][ \t]*(?:J\.?A?\.?|Judge|Prothonotary)?|(?:(?:deputy|chief|"
    r"associate|supernumerary|acting)\s+)*(?:judge|justice|prothonotary|assessment\s+officer|"
    r"juge(?:\s+(?:en\s+chef|adjointe?|suppl[ée]ante?|responsable[^\n]{0,30}))?|"
    r"protonotaire(?:\s+adjointe?)?|officier\s+taxateur|J\.\s?F\.\s?C\.(?:\s?C\.)?|J\.\s?A\.|"
    r"J\.\s?C\.\s?(?:F|A)\.(?:\s?C\.)?|C\.\s?J\.|A\.?C\.\s?J\.|D\.\s?J\.))[ \t]*$"
)
ANNEX = re.compile(r"(?m)^[ \t]*(?:ANNEX(?:E|ES)?|APPENDI(?:X|CES)|SCHEDULE)\b[^\n]{0,40}$")
# the words that open the order already hold the ruling ("THIS COURT DISMISSES ...")
RULING_WORD = re.compile(r"(?i)dismiss|grant|allow|denied|rejette|accueille|accorde")


class OrderBlock(NamedTuple):
    mark: int  # where the words that open the order start
    body: int  # where the order itself starts
    end: int


def end_of_decision(text: str, lang: str = "en") -> int:
    """The position where the decision ends: before the page that lists the lawyers, or before an annex."""
    pattern = COVER_EN if lang == "en" else COVER_FR
    search_from = int(len(text) * 0.45) if len(text) > 4000 else int(len(text) * 0.25)
    match = pattern.search(text, search_from)
    end = match.start() if match else len(text)
    # a signature and then an annex, a schedule or an appendix: the decision ends at the annex
    for annex in ANNEX.finditer(text, int(end * 0.3), end):
        if list(SIGNATURE.finditer(text, max(0, annex.start() - 260), annex.start())):
            return annex.start()
    return end


def order_blocks(text: str, end: int, lang: str = "en") -> list[OrderBlock]:
    """The passages before `end` that look like an order, the last one first."""
    pattern = ORDER_MARK_EN if lang == "en" else ORDER_MARK_FR
    search_from = 0 if end < 2500 else int(end * 0.12)
    groups: list[tuple[int, int]] = []
    for match in pattern.finditer(text, search_from, end):
        body = match.start() if RULING_WORD.search(match.group(0)) else match.end()
        if groups and len(re.sub(r"\s", "", text[groups[-1][1] : match.start()])) < 60:
            groups[-1] = (groups[-1][0], body)
        else:
            groups.append((match.start(), body))
    blocks = []
    for i, (mark, body) in enumerate(groups):
        stop = groups[i + 1][0] if i + 1 < len(groups) else end
        signature = SIGNATURE.search(text, body + 8, stop)
        if signature:
            stop = signature.start()
        annex = ANNEX.search(text, body, stop)
        if annex:
            stop = annex.start()
        blocks.append(OrderBlock(mark, body, stop))
    return blocks[::-1]
