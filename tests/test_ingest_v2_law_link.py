"""Law links (offline): rows are tied to stored provisions with a plain result and cause."""

import shutil
from pathlib import Path

import pytest

from backend.ingest_v2 import law_link

IRPA = Path(__file__).resolve().parents[1] / "data" / "reference_library" / "IRPA DATA" / "IRPA.xml"


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = tmp_path_factory.mktemp("xml")
    (root / "eng" / "acts").mkdir(parents=True)
    shutil.copy(IRPA, root / "eng" / "acts" / "I-2.5.xml")
    return law_link.LawStore(root)


def test_exact_and_nested_labels_link(store):
    r = law_link.link_row("acts/I-2.5", "34(1)(b.1)", store)
    assert (r.status, r.address, r.cause) == ("linked", "34(1)(b.1)", None)
    assert law_link.link_row("acts/I-2.5", "2(1)", store).status in ("linked", "linked_parent")


def test_deeper_label_falls_back_to_parent(store):
    r = law_link.link_row("acts/I-2.5", "34(1)(z)", store)
    assert (r.status, r.address) == ("linked_parent", "34(1)")
    assert "parent_fallback" in r.flags


def test_empty_own_text_is_flagged_and_subsections_are_shown(store):
    r = law_link.link_row("acts/I-2.5", "34", store)
    assert r.address == "34" and "own_text_empty" in r.flags
    shown = store.display_provisions("acts/I-2.5", "34")
    assert shown and shown[0].address.startswith("34(1)") and all(q.text.strip() for q in shown)
    assert store.display_provisions("acts/I-2.5", "2(1)")[0].address == "2(1)"


def test_repealed_target_is_flagged_not_failed(store):
    r = law_link.link_row("acts/I-2.5", "34(2)", store)
    assert r.status == "linked" and "target_repealed" in r.flags


def test_causes_when_not_linked(store):
    assert law_link.link_row(None, "5", store).cause == "no_law"
    assert law_link.link_row("acts/Z-999", "5", store).cause == "law_not_stored"
    assert law_link.link_row("acts/I-2.5", None, store).cause == "no_provision"
    assert law_link.link_row("acts/I-2.5", "99999", store).cause == "beyond_last_section"
    assert law_link.link_row("acts/I-2.5", "99999", store).status == "not_linked"


def test_letter_glued_to_the_number_links_only_when_the_spelled_label_exists(store):
    for glued in ("74d)", "74d"):
        r = law_link.link_row("acts/I-2.5", glued, store)
        assert (r.status, r.address) == ("linked", "74(d)") and "letter_glued" in r.flags
    assert law_link.link_row("acts/I-2.5", "99999b", store).status == "not_linked"
    assert law_link.link_row("acts/I-2.5", "34(1)b", store).status == "not_linked"  # has a bracket: not the glued shape


def test_range_and_list_link_the_first_stored_label(store):
    r = law_link.link_row("acts/I-2.5", "34 to 37", store)  # the whole string is not an address, the labels are
    assert r.status == "linked" and r.address == "34" and "range_first" in r.flags
    r = law_link.link_row("acts/I-2.5", "99999, 34 and 35", store)  # first label missing, the next stored one is used
    assert r.status == "linked" and r.address == "34" and "range_first" in r.flags
    assert law_link.link_row("acts/I-2.5", "99998 to 99999", store).status == "not_linked"


def test_gap_in_numbering_and_other_zone_and_stub_law(store, tmp_path):
    law = store.get("acts/I-2.5")
    gaps = [n for n in range(1, 330) if str(n) not in store.body_index("acts/I-2.5")]
    if gaps:
        r = law_link.link_row("acts/I-2.5", str(gaps[0]), store)
        assert r.cause in ("section_gap", "not_in_body_other_zone")
    other = [a for a in store.other_index("acts/I-2.5") if not a.split(":")[0].isdigit()]
    if other:
        label = other[0].split(":", 1)[-1]
        r = law_link.link_row("acts/I-2.5", other[0], store)
        assert r.status == "not_linked" and r.cause == "not_in_body_other_zone"
    # a stored law with no body text: the cause is the law, not a number above the last section
    stub = tmp_path / "xml" / "eng" / "regulations"
    stub.mkdir(parents=True)
    (stub / "SOR-2000-1.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?><Regulation xml:lang="en"><Identification><ShortTitle>X</ShortTitle>'
        "<InstrumentNumber>SOR/2000-1</InstrumentNumber></Identification><Body></Body></Regulation>",
        encoding="utf-8",
    )
    st = law_link.LawStore(tmp_path / "xml")
    assert st.has("regulations/SOR-2000-1")
    r = law_link.link_row("regulations/SOR-2000-1", "5", st)
    assert (r.status, r.cause) == ("not_linked", "law_has_no_body")


def test_repealed_stub_shows_the_notice(tmp_path):
    d = tmp_path / "xml" / "eng" / "acts"
    d.mkdir(parents=True)
    (d / "N-7.xml").write_text(
        '<?xml version="1.0"?><Statute><Identification><Chapter><ConsolidatedNumber>N-7</ConsolidatedNumber></Chapter></Identification>'
        "<Repealed>[Repealed, 2019, c. 28, s. 44]</Repealed></Statute>",
        encoding="utf-8",
    )
    st = law_link.LawStore(tmp_path / "xml")
    r = law_link.link_row("acts/N-7", "12", st)
    assert (r.status, r.cause) == ("not_linked", "law_repealed_stub")
    assert st.law_notice("acts/N-7") == law_link.REPEALED_NOTICE
    assert st.law_notice(None) is None and st.law_notice("acts/Z-999") is None


def test_missing_member_of_a_cited_range_gets_its_own_cause(store):
    r = law_link.link_row("acts/I-2.5", "204", store, words="ss. 200 to 210 of the Act")
    assert (r.status, r.cause) == ("not_linked", "range_member_not_stored")
    assert law_link.link_row("acts/I-2.5", "204", store, words="section 204 of the Act").cause == "section_gap"
    assert law_link.link_row("acts/I-2.5", "204", store, words="ss. 60, 204 and 71").cause == "range_member_not_stored"


def test_coverage_script_tiers(tmp_path):
    import gzip
    import json
    import subprocess
    import sys

    xml = tmp_path / "xml" / "eng" / "acts"
    xml.mkdir(parents=True)
    shutil.copy(IRPA, xml / "I-2.5.xml")
    base = {"decision_id": 1, "court": "FC", "date": "2020-01-01", "paragraph": 1, "start": 0, "end": 5, "text": "s. 34", "result": "named", "status": "sure", "law_note": None}
    rows = [
        dict(base, law_id="acts/I-2.5", provision="34(1)(b.1)"),          # linked
        dict(base, law_id="acts/I-2.5", provision="99999"),               # not linked
        dict(base, law_id="acts/I-2.5", provision=None),                  # law only
        dict(base, law_id=None, instrument_key="canada.charter", provision="7"),   # outside Justice
        dict(base, law_id=None, instrument_key="canada.criminal_code", provision="265"),  # extraction gap
        dict(base, law_id=None, instrument_key=None, provision="5"),      # no law
    ]
    f = tmp_path / "rows.jsonl.gz"
    with gzip.open(f, "wt", encoding="utf-8") as fh:
        fh.write("\n".join(json.dumps(r) for r in rows))
    script = Path(__file__).resolve().parents[1] / "scripts" / "ingest_v2_laws_link_coverage.py"
    subprocess.run([sys.executable, str(script), "--rows", str(f), "--xml-root", str(tmp_path / "xml"), "--out-prefix", str(tmp_path / "out" / "cov")], check=True, capture_output=True)
    tiers = [line.split(",")[5] for line in (tmp_path / "out" / "cov_rows.csv").read_text(encoding="utf-8").splitlines()[1:]]
    assert tiers == ["linked", "not_linked", "law_only", "outside_justice", "law_id_missing", "no_law"]


def test_an_inferred_law_is_dropped_when_its_label_is_absent(store):
    # the reader's thread and habit rules test the label against the section index only; the law text has the last word
    got = law_link.link_row("acts/I-2.5", "99999", store, None, "context:thread")
    assert (got.status, got.cause, got.law_id) == ("not_linked", "inferred_law_dropped", None)
    assert law_link.link_row("acts/I-2.5", "99999", store, None, "context:habit").cause == "inferred_law_dropped"
    # a law the decision named itself keeps its law and its own cause; an inferred law whose label is stored links
    assert law_link.link_row("acts/I-2.5", "99999", store, None, "R1_justice_title").law_id == "acts/I-2.5"
    assert law_link.link_row("acts/I-2.5", "34(1)", store, None, "context:thread").status == "linked"
    # a deeper label with a stored parent is version drift, not a misread: kept as linked_parent
    held = law_link.link_row("acts/I-2.5", "34(1)(zz)", store, None, "context:thread")
    assert held.status == "linked_parent" and "inferred_parent_only" in held.flags  # held out of a stored run
    assert "inferred_parent_only" not in law_link.link_row("acts/I-2.5", "34(1)(zz)", store, None, "R1_justice_title").flags


def test_an_inferred_parent_only_law_is_dropped_when_another_named_law_holds_the_full_label(store, tmp_path):
    # blind read T3: "117(1)(h)" given the Act (which stores only 117(1)) while the decision names the Regulations,
    # which hold 117(1)(h) exactly. A second copy of the Act under another id stands in for the twin law here.
    root = tmp_path / "xml"
    (root / "eng" / "acts").mkdir(parents=True)
    shutil.copy(IRPA, root / "eng" / "acts" / "I-2.5.xml")
    shutil.copy(IRPA, root / "eng" / "acts" / "TWIN.xml")
    two = law_link.LawStore(root)
    assert law_link.parent_twin("acts/I-2.5", "34(1)(b.1)", ["acts/TWIN"], two) == "acts/TWIN"
    assert law_link.parent_twin("acts/I-2.5", "34(1)(zz)", ["acts/TWIN", "acts/I-2.5"], two) is None
    # no twin named: held out as before; the law itself in the list is not its own twin
    held = law_link.link_row("acts/I-2.5", "34(1)(zz)", store, None, "context:thread", ["acts/I-2.5"])
    assert held.status == "linked_parent" and held.flags.count("inferred_parent_only") == 1
    # a row the decision named itself is never dropped for a twin
    assert law_link.link_row("acts/I-2.5", "34(1)(zz)", two, None, "R1_justice_title", ["acts/TWIN"]).status == "linked_parent"
