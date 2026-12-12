"""Statute scoreboard and the extract / resolve split of the law rows (wave 0: no change to any answer)."""

import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "research"))

import statute_scoreboard as sb  # noqa: E402
from backend.citation_refine import refine_document  # noqa: E402
from backend.ingest_v2.chunker import chunk_decision  # noqa: E402
from backend.ingest_v2.citations import (  # noqa: E402
    _paragraph_lookup,
    extract_law_rows,
    read_citations,
    resolve_law_rows,
)

TEXT = (
    "1. The applicant relies on section 96 of the Immigration and Refugee Protection Act and on s. 7 of the Charter.\n\n"
    "2. In Vavilov, at paragraph 52, the Court said so. Under subsection 18.1(4) of the Federal Courts Act the Court may act.\n"
)


def _law_rows(text=TEXT):
    chunks = chunk_decision(text, "FC", "en")
    refined = refine_document(text)
    return text, extract_law_rows(refined.laws.rows, text, _paragraph_lookup(chunks))


def test_extract_records_only_what_is_printed():
    _, rows = _law_rows()
    assert rows and all(r.kind == "statute" and r.law_id is None and r.result is None for r in rows)
    assert any(r.provision == "96" and "Immigration and Refugee Protection Act" in r.text for r in rows)


def test_resolve_names_the_law_and_sets_status():
    text, rows = _law_rows()
    resolve_law_rows(rows, text, 2020)
    irpa = [r for r in rows if r.provision == "96"][0]
    assert irpa.law_id == "acts/I-2.5" and irpa.status in ("sure", "flagged")


def test_read_citations_gives_each_law_row_a_result():
    rows = [r for r in read_citations(TEXT, "FC", "en", decision_year=2020).rows if r.kind == "statute"]
    # wave R1: the names step answers first (R1_*); the rest keep the older labels (legacy_*)
    assert rows and all(r.result in ("named", "defined", "context", "not_federal", "unresolved") and r.result_rule.startswith(("legacy_", "R1_")) for r in rows)
    assert any(r.result == "named" and r.law_id == "acts/I-2.5" for r in rows)


def test_mentions_skip_decision_pinpoints():
    found = [w for _s, _e, w in sb.mentions_in(TEXT)]
    assert any(w.lower().startswith("section 96") for w in found)
    assert not any("paragraph 52" in w for w in found)


def test_sealed_blocks_are_refused(tmp_path):
    split = tmp_path / "split.csv"
    split.write_text("case_id,court,language,year,source_file,set\n1,FC,en,2020,x.csv,TEST_1\n")
    with pytest.raises(SystemExit):
        sys.argv = ["x", "--split", str(split), "--data-dir", str(tmp_path), "--sets", "TEST_1"]
        sb.main()


def test_compare_counts_changed_rows(tmp_path):
    a = [dict(id="1", start=0, end=5, text="s. 7", gi=None, normalized="A s. 7", provision="7", instrument_key="k", law_id=None, status="sure", flags=[], rule="r", conf=1)]
    b = [dict(a[0], status="flagged")]
    for name, data in (("a", a), ("b", b), ("c", a)):
        with gzip.open(tmp_path / f"{name}.json.gz", "wt") as fh:
            json.dump(data, fh)
    assert sb.compare(str(tmp_path / "a.json.gz"), str(tmp_path / "c.json.gz")) == 0
    assert sb.compare(str(tmp_path / "a.json.gz"), str(tmp_path / "b.json.gz")) == 1
