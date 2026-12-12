"""The statute export script keeps exactly the law rows the citation reader finds, with the fields statute_rows.build_row reads."""
import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("ingest_v2_statute_export", Path(__file__).resolve().parents[1] / "scripts" / "ingest_v2_statute_export.py")
EXP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXP)

TEXT = "The claimant relies on section 96 of the Immigration and Refugee Protection Act and Singh v. Canada, 2016 FC 96. See also s. 97(1)(b) of the IRPA."


def test_export_rows_have_the_fields_the_row_builder_reads():
    rows = EXP.read_batch([(7, "RPD", "TA1-00001", "2015-01-01", "en", TEXT)])
    assert len(rows) == 2 and all(r["decision_id"] == 7 and r["court"] == "RPD" for r in rows)
    for key in ("start", "end", "text", "result", "rule", "status", "flags", "instrument_key", "normalized", "provision", "law_id", "reader_version"):
        assert key in rows[0]


def test_export_count_equals_the_citation_readers_dropped_law_rows():
    from backend.ingest_v2 import citation_store as cs

    rec = cs.read_decision(7, "RPD", "TA1-00001", "2015-01-01", "en", TEXT)
    assert len(EXP.read_batch([(7, "RPD", "TA1-00001", "2015-01-01", "en", TEXT)])) == rec["statute_family_left_out"]


def test_rule_is_the_law_resolution_rule_not_the_extraction_rule():
    """statute_rows.build_row holds out rows by the resolution rule (e.g. "context:3"); the export must carry that in "rule"."""
    from backend.ingest_v2.citations import read_citations

    res = read_citations(TEXT, "RPD", "en", "TA1-00001", 2015)
    laws = [r for r in res.rows if r.kind == "statute"]
    rows = EXP.read_batch([(7, "RPD", "TA1-00001", "2015-01-01", "en", TEXT)])
    assert [r["rule"] for r in rows] == [(l.result_rule or None) for l in laws]
    assert [r["extraction_rule"] for r in rows] == [(l.rule or None) for l in laws]
    assert any(r["rule"] != r["extraction_rule"] for r in rows)
