"""Second-generation ingestion (plan: chunking-v2, 2026-11-21). Scope is FC, FCA and SCC; the code and the first chunking
run also accept RPD and RAD, which stay out of tests, numbers and structure work (Daniel's standing rule).

The chunker and checks are pure functions: they never touch the database. The chunker turns a decision's text into
parts (front matter, each set of reasons, order, signatures, appendix, back matter), headings (with level and
parent) and paragraphs (each linked to the heading it sits under). Every piece is stored as character offsets
into the unchanged source text, so it is always word-for-word.

store.py (imported on its own, not from here) is the only module that touches the database: it writes the
output into the separate ingest_v2 schema (schema.sql) and can undo a run. Nothing in the site imports it.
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
