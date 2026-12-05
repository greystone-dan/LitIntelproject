"""Guards for the stored-run readers: runlib helpers, the duplicate-decision check, and a pinned output hash.

The pinned hash covers what the chunker, both metadata readers and the outcome reader (with the site code it calls,
backend/metadata_outcomes.py) produce for the first 100 decisions of tests/fixtures/outcome_gold.json.gz. If it
changes, the output of a step changed: that is only right when the change is intended. Then re-run
``python tests/test_ingest_v2_pinned_output.py`` and put the new value in PINNED (and say so in the PR).
"""

import gzip
import hashlib
import json
from pathlib import Path

import pytest

from backend.ingest_v2 import metadata_all_store as mas
from backend.ingest_v2 import metadata_store as ms
from backend.ingest_v2 import outcome_store as os_
from backend.ingest_v2 import runlib, store

GOLD = Path(__file__).parent / "fixtures" / "outcome_gold.json.gz"
PINNED = "38217cebe86e8de7a79d2f60278adbae43bb1ead21000e2a4ed2602c289983c2"


def _fingerprint(limit: int = 100) -> str:
    rows = json.load(gzip.open(GOLD, "rt", encoding="utf-8"))[:limit]
    h = hashlib.sha256()
    for i, r in enumerate(rows):
        text, court = r["text"], r["court"]
        built = store.build_rows(i, court, "x", text)
        parts = [json.dumps(built.version, sort_keys=True, default=str), json.dumps(built.counts())]
        for fn in (
            lambda: ms.build_row(i, court, "x", text, None, None).row,
            lambda: mas.build_row(i, court, "x", text, None, None).row,
            lambda: os_.build_row(i, court, "x", text).row,
        ):
            try:
                parts.append(json.dumps(fn(), sort_keys=True, default=str))
            except ValueError as exc:  # a court a store does not take
                parts.append("refused:" + str(exc))
        h.update("\n".join(parts).encode())
    return h.hexdigest()


def test_stored_run_readers_output_is_pinned():
    assert _fingerprint() == PINNED


def test_runlib_helpers():
    assert runlib.sha256_text("a") == hashlib.sha256(b"a").hexdigest()
    assert runlib.distinct(["b", "a", "b", "c", "a"]) == ["b", "a", "c"]
    assert runlib.module_file_sha256(runlib) == hashlib.sha256(Path(runlib.__file__).read_bytes()).hexdigest()
    assert store.sha256 is runlib.sha256_text


def test_write_batch_refuses_a_decision_twice_before_inserting():
    text = "Reasons\n[1] This is a paragraph of the decision.\n[2] Another paragraph.\n[3] A third paragraph.\n"
    rows = store.build_rows(7, "FC", "2020 FC 1", text)

    class NoDatabase:
        def execute(self, *a, **k):  # any insert would end up here
            raise AssertionError("an insert was attempted")

    with pytest.raises(RuntimeError, match="twice"):
        store.write_batch(NoDatabase(), 1, [rows, rows])


if __name__ == "__main__":
    print(_fingerprint())
