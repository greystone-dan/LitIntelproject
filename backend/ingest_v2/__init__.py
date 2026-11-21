"""Second-generation ingestion for FC, FCA and SCC decisions (plan: chunking-v2, 2026-11-21).

Pure functions only: nothing here reads or writes the database. The chunker turns a decision's text into
parts (front matter, each set of reasons, order, signatures, appendix, back matter), headings (with level and
parent) and paragraphs (each linked to the heading it sits under). Every piece is stored as character offsets
into the unchanged source text, so it is always word-for-word.
"""

from backend.ingest_v2.checks import check_result
from backend.ingest_v2.chunker import (
    CHUNKER_VERSION,
    ChunkResult,
    Heading,
    Paragraph,
    Part,
    chunk_decision,
)

__all__ = [
    "CHUNKER_VERSION",
    "ChunkResult",
    "Heading",
    "Paragraph",
    "Part",
    "check_result",
    "chunk_decision",
]
