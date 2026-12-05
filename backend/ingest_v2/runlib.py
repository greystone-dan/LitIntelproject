"""Small pure helpers shared by the ingest_v2 stores (chunking, metadata, all-fields metadata, outcome).

Only hashing and de-duplication live here. Each store keeps its own tables and SQL: their "row in use" and undo
rules differ on purpose (see docs in each store), so they are not merged. No database, no network.
"""

from __future__ import annotations

import hashlib
from pathlib import Path


def sha256_text(value: str) -> str:
    """SHA-256 of a string, as UTF-8."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def module_file_sha256(module) -> str:
    """SHA-256 of a module's source file as loaded, so a run records exactly which reader file it used."""
    return hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()


def distinct(values: list[str]) -> list[str]:
    """The values without repeats, first occurrence kept, order kept."""
    return list(dict.fromkeys(values))
