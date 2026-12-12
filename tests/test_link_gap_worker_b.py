"""Worker B port: title resolver and rules on a small made-up table (the full comparison with the run is scripts/research/link_gap_worker_b_report.py)."""
import pytest

from backend.ingest_v2.research import link_gap_worker_b as B

INDEX = {
    "acts/I-2.5": {"t": "Immigration and Refugee Protection Act", "tf": "Loi sur l’immigration et la protection des réfugiés"},
    "acts/F-7": {"t": "Federal Courts Act"},
    "acts/C-46": {"t": "Criminal Code"},
    "acts/S-15.3": {"t": "Species at Risk Act"},
    "acts/S-9.5": {"t": "Canada Shipping Act, 2001"},
    "acts/S-9": {"t": "Canada Shipping Act"},
    "regulations/SOR-2002-227": {"t": "Immigration and Refugee Protection Regulations"},
}


@pytest.fixture(autouse=True)
def tables():
    B.set_tables(INDEX, {}, lambda law, prov: "exact", {"alias": {}, "dec_laws": {}}, {}, set())
    yield


def test_exact_title_and_variants():
    assert B.resolve_title("Federal Courts Act")[:2] == ("acts/F-7", "exact")
    assert B.resolve_title("the Criminal Code")[0] == "acts/C-46"
    assert B.resolve_title("Loi sur l'immigration et la protection des réfugiés")[0] == "acts/I-2.5"
    assert B.resolve_title("Nonexistent Statute")[0] is None


def test_version_twin_is_not_guessed():
    # "Canada Shipping Act" vs "Canada Shipping Act, 2001": both exist, so the bare title is a twin and is left unresolved
    assert B.resolve_title("Canada Shipping Act")[:2] == (None, "version_twin")


def test_longer_printed_title_wins():
    lid, how, _ = B.resolve_title("Interpretation Act", before="the Ontario ")
    assert lid is None


def test_classify_title_row():
    text = "Under section 12 of the Federal Courts Act the Court may act."
    start = text.index("section 12")
    row = {"decision_id": "1", "court": "FC", "date": "2018-01-01", "start": start, "end": text.index("Act") + 3, "text": "section 12 of the Federal Courts Act",
           "result": "unresolved", "rule": "section_after_title", "instrument_key": None, "normalized": "Federal Courts Act", "provision": "12",
           "flags": [], "law_note": None, "_grp": "law_id_missing"}
    out = B.classify_decision([row], text)
    assert out[0]["_law"] == "acts/F-7" and out[0]["_rule"] == "B1_title" and out[0]["_fit"] == "exact"


def test_foreign_title_is_reclassified_not_linked():
    text = "the Ontario Courts of Justice Act, s. 5"
    row = {"decision_id": "1", "court": "FC", "date": "2018-01-01", "start": 0, "end": len(text), "text": text, "result": "unresolved", "rule": "title_then_section",
           "instrument_key": None, "normalized": "Ontario Courts of Justice Act", "provision": "5", "flags": [], "law_note": None, "_grp": "law_id_missing"}
    out = B.classify_decision([row], text)
    assert out[0]["_law"] is None
