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
