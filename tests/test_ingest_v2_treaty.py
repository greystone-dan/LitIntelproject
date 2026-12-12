"""Refugee Convention and Protocol as stored laws (offline): the split, the addresses and the label rules."""

from pathlib import Path

import pytest

from backend.ingest_v2 import law_link
from backend.ingest_v2.research import treaty

SRC = Path(__file__).resolve().parents[1] / "data" / "reference_library" / "non_xml_authorities"


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = tmp_path_factory.mktemp("treaty") / "xml"
    (root / "eng" / "treaties").mkdir(parents=True)
    for key, spec in treaty.INSTRUMENTS.items():
        xml, flags, _ = treaty.convert_file(key, SRC)
        assert flags == ["unofficial_source_ocr"]
        (root / "eng" / "treaties" / (spec["law_id"].split("/")[1] + ".xml")).write_bytes(xml)
    return law_link.LawStore(root)


def test_convention_has_46_articles_and_protocol_11(store):
    conv = store.get("treaties/UNTS-189")
    prot = store.get("treaties/UNTS-606")
    assert conv.counts()["body_sections"] == 46 and prot.counts()["body_sections"] == 11
    assert not conv.flags and not prot.flags


def test_article_1_sections_and_items(store):
    addr = store.body_index("treaties/UNTS-189")
    for a in ("1(A)(1)", "1(A)(2)", "1(B)(1)(a)", "1(B)(2)", "1(C)(6)", "1(E)", "1(F)(a)", "1(F)(b)", "1(F)(c)", "33(1)", "33(2)", "31(1)", "31(2)"):
        assert a in addr, a
    assert "serious non-political crime outside the country of refuge" in addr["1(F)(b)"].text
    assert addr["1(E)"].text.startswith("This Convention shall not apply to a person who is recognized")


def test_closing_words_of_1b1_and_protocol_footnotes(store):
    conv = store.body_index("treaties/UNTS-189")
    assert conv["1(B)(1)~continued"].text.startswith("and each Contracting State shall make a declaration")
    assert not conv["1(B)(1)(b)"].text.endswith("Convention.")
    prot = store.get("treaties/UNTS-606")
    flat = " ".join(p.text for p in prot.provisions)
    assert "On the recommendation of the Executive Committee" not in flat and "Holy See" not in flat
    assert "28 July 1951" in flat and "195P" not in flat
    assert store.body_index("treaties/UNTS-606")["II(2)(b)"].text.startswith("The implementation of the present Protocol")


def test_ocr_repairs_are_applied(store):
    flat = " ".join(p.text for p in store.body_index("treaties/UNTS-189").values())
    for bad in ("avl himself", "agnst", "reason able", "theii", "shaJl", "(V) ", "Internationa]"):
        assert bad not in flat
    assert "the protection of one of the countries of which he is a national" in flat
    assert "a reasonable period" in flat


def test_reference_labels_are_read_as_printed():
    k = "international.refugee_convention"
    cases = {"1E": "1(E)", "1(e)": "1(E)", "1F(b)": "1(F)(b)", "1(f)(a)": "1(F)(a)", "1Fa)": "1(F)(a)", "1A(2)": "1(A)(2)", "33(2)": "33(2)", "1": "1", "31(1)": "31(1)"}
    for given, want in cases.items():
        assert treaty.normalize_provision(k, given) == want, given
    assert treaty.normalize_provision("canada.irpa", "1E") == "1E"  # other instruments are untouched
    assert treaty.law_for_key(k) == "treaties/UNTS-189" and treaty.law_for_key("international.refugee_protocol") == "treaties/UNTS-606"
    assert treaty.law_for_key("canada.irpa") is None


def test_references_link_through_the_label_rule(store):
    k = "international.refugee_convention"
    law = treaty.law_for_key(k)
    for given, want in (("1F(b)", "1(F)(b)"), ("1E", "1(E)"), ("33", "33"), ("1(f)(a)", "1(F)(a)")):
        r = law_link.link_row(law, treaty.normalize_provision(k, given), store)
        assert (r.status, r.address) == ("linked", want), given
    assert "own_text_empty" in law_link.link_row(law, "1", store).flags


def test_notice_wording_names_the_source():
    text = treaty.UNOFFICIAL_NOTICE.format(name="1951 Refugee Convention", vol="vol. 189")
    assert text.startswith("Unofficial text.") and "may contain reading errors" in text and "vol. 189" in text
