"""Law-text store (backend/ingest_v2/laws_store.py) and the load manifest: the parts that need no database."""

import json
from pathlib import Path

import pytest
from sqlalchemy.dialects import postgresql

from backend.ingest_v2 import laws, laws_store

ROOT = Path(__file__).resolve().parents[1]

XML = b"""<?xml version="1.0"?>
<Statute xmlns:lims="http://justice.gc.ca/lims" lims:current-date="2026-01-02" xml:lang="en">
<Identification><LongTitle>An Act about tests</LongTitle><Chapter><ConsolidatedNumber>T-9</ConsolidatedNumber></Chapter></Identification>
<Body><Heading level="1"><TitleText>Start</TitleText></Heading>
<Section lims:inforce-start-date="2013-06-19"><MarginalNote>Note</MarginalNote><Label>1</Label>
<Subsection><Label>(1)</Label><Text>One.</Text><Paragraph><Label>(a)</Label><Text>first;</Text></Paragraph></Subsection></Section></Body></Statute>"""


def rows():
    law = laws.read_law(XML, "T-9")
    return law, laws_store.build_law_rows(law, XML, instrument_key="canada.t9")


def test_rows_match_the_reader_and_counts_are_exact():
    law, r = rows()
    assert r.law_id == "acts/T-9" and r.failed_checks == []
    assert r.counts() == {"law_versions": 1, "law_parts": len(law.parts), "law_headings": 1, "law_provisions": len(law.provisions)}
    assert r.version["instrument_key"] == "canada.t9" and r.version["status"] == "passed"
    assert r.version["flat_sha256"] == law.flat_sha256 and r.version["source_sha256"] == law.source_sha256
    p = next(x for x in r.provisions if x["address"] == "1(1)(a)")
    assert p["text"] == "first;" and len(p["text_sha256"]) == 64
    assert str(next(x for x in r.provisions if x["address"] == "1")["in_force_from"]) == "2013-06-19"
    assert str(r.version["current_to"]) == "2026-01-02"


def test_a_failed_blocking_check_refuses_to_write():
    law, _ = rows()
    import dataclasses

    broken = dataclasses.replace(law, provisions=[dataclasses.replace(p, text="") if p.address == "1(1)(a)" else p for p in law.provisions])
    r = laws_store.build_law_rows(broken, XML)
    assert "body_text_matches_independent_read" in r.failed_checks
    with pytest.raises(ValueError):
        laws_store.write_law(None, 1, r)  # raises before touching the connection


def test_index_difference_is_a_flag_not_a_block():
    law = laws.read_law(XML, "T-9")
    r = laws_store.build_law_rows(law, XML, index_sections=["1", "2"])
    assert r.failed_checks == [] and r.version["status"] == "flagged"
    assert "section_labels_vs_offline_index" in r.version["flags"]


def test_split_changed_skips_a_law_already_stored_with_the_same_file_and_reader():
    _, r = rows()
    same = {r.law_id: r.fingerprint}
    assert laws_store.split_changed([r], same) == ([], [r])
    assert laws_store.split_changed([r], {r.law_id: ("other", r.fingerprint[1])}) == ([r], [])
    assert laws_store.split_changed([r], {}) == ([r], [])


def test_table_definitions_match_the_schema_file_and_compile():
    sql = (ROOT / "backend" / "ingest_v2" / "laws_schema.sql").read_text(encoding="utf-8")
    for t in (laws_store.law_runs, laws_store.law_versions, laws_store.law_parts, laws_store.law_headings, laws_store.law_provisions):
        assert f"CREATE TABLE ingest_v2.{t.name} " in sql
        for col in t.columns:
            assert col.name in sql, (t.name, col.name)
        str(t.insert().compile(dialect=postgresql.dialect()))
    assert set(laws_store.TABLES) == {"law_runs", "law_versions", "law_parts", "law_headings", "law_provisions"}


def test_manifest_names_26_laws_at_the_pinned_commit():
    m = json.loads((ROOT / "data" / "law_text" / "first26_manifest.json").read_text(encoding="utf-8"))
    meta = json.loads((ROOT / "data" / "statute_index" / "doj_laws_index.meta.json").read_text(encoding="utf-8"))
    assert m["source_commit"] == meta["commit"]
    assert len(m["laws"]) == 26 and len({e["law_id"] for e in m["laws"]}) == 26
    for e in m["laws"]:
        assert len(e["sha256"]) == 64 and e["path"].startswith("eng/") and e["path"].endswith(".xml")
        assert e["path"] == f"eng/{e['law_id']}.xml"
        assert e["instrument_key"].startswith("canada.")


def test_manifests_do_not_overlap_and_share_one_source_commit():
    import json
    from pathlib import Path

    d = Path(__file__).resolve().parents[1] / "data" / "law_text"
    first = json.loads((d / "first26_manifest.json").read_text(encoding="utf-8"))
    manifests = [first] + [json.loads((d / f"batch{n}_manifest.json").read_text(encoding="utf-8")) for n in range(2, 9)]
    assert len({m["source_commit"] for m in manifests}) == 1
    ids = [l["law_id"] for m in manifests for l in m["laws"]]
    keys = [l["instrument_key"] for m in manifests for l in m["laws"] if l["instrument_key"]]
    assert len(ids) == len(set(ids)) == 5874 and len(keys) == len(set(keys))
    assert all(len(l["sha256"]) == 64 for m in manifests for l in m["laws"])
