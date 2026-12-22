"""What the official French versions say, kept in a small file: the database holds the English text only.

One line per decision (JSON, compressed): court, citation, and the parts of the reading that the weighing needs.
Built by scripts/build_outcome_french_readings.py from the public French texts.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

from .model import Passage, Place, Reading
from .supreme_court import Version

FRENCH_FILE = Path(__file__).with_name("french_readings.jsonl.gz")
READING_FIELDS = (
    "result",
    "kind",
    "matter",
    "source",
    "split",
    "words",
    "start",
    "end",
    "in_order",
    "told_late",
    "reasons_end",
)
PASSAGE_FIELDS = ("result", "level", "matter", "words")
EMPTY = Reading(None, "none")


def pack(court: str, citation: str, found: Reading | Version) -> list:
    if isinstance(found, Version):
        parts = {"weak": True} if found.weak else {}
        for name in ("line", "headnote", "held"):
            passage = getattr(found, name)
            if passage:
                parts[name] = [getattr(passage, field) for field in PASSAGE_FIELDS]
        return [court, citation, parts]
    parts = {f: getattr(found, f) for f in READING_FIELDS if getattr(found, f) != getattr(EMPTY, f)}
    if found.translated:
        parts["translated"] = True
    if found.places:
        # where a place stands in the French text says nothing about the English one
        parts["places"] = {name: list(place)[:-3] for name, place in found.places.items()}
    return [court, citation, parts]


def unpack(court: str, parts: dict) -> Reading | Version:
    if court == "SCC":
        found = {
            name: Passage(**dict(zip(PASSAGE_FIELDS, parts[name], strict=True)), start=0, end=0)
            for name in ("line", "headnote", "held")
            if name in parts
        }
        return Version(weak=parts.get("weak", False), **found)
    places = {
        name: Place(*values[:6], tuple(values[6]), *values[7:])
        for name, values in parts.get("places", {}).items()
    }
    rest = {name: value for name, value in parts.items() if name != "places"}
    return Reading(**{"result": None, "kind": "none", **rest}, places=places, language="fr")


def save(lines: Iterable[list], path: Path) -> str:
    """Write the file, the same bytes for the same readings, and return its SHA-256."""
    text = "".join(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n" for line in lines)
    data = gzip.compress(text.encode("utf-8"), compresslevel=9, mtime=0)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def load(path: Path = FRENCH_FILE) -> dict[tuple[str, str], Reading | Version]:
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        return {(court, citation): unpack(court, parts) for court, citation, parts in map(json.loads, lines)}
