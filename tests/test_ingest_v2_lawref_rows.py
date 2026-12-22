"""From a decision's text to its law rows (backend/ingest_v2/lawref/rows.py): every row links, or carries a reason with a sentence for the reader."""

import shutil
from pathlib import Path

import pytest

from backend.ingest_v2 import citation_store, law_link, statute_loader, statute_rows
from backend.ingest_v2.lawref import explain, rows
from backend.reader_v3 import law_reference_responses

IRPA = Path(__file__).resolve().parents[1] / "data" / "reference_library" / "IRPA DATA" / "IRPA.xml"
TITLE = "the Immigration and Refugee Protection Act, SC 2001, c 27"


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = tmp_path_factory.mktemp("xml")
    (root / "eng" / "acts").mkdir(parents=True)
    shutil.copy(IRPA, root / "eng" / "acts" / "I-2.5.xml")
    return law_link.LawStore(root)


def build(store, text, date="2015-06-01", court="FC"):
    out = rows.export_rows(1, court, date, text)
    return [statute_rows.build_row(r, store, {}) for r in out]


@pytest.mark.parametrize(
    "text,status,reason,law",
    [
        (f"s. 34(1)(f) of {TITLE}", "linked", None, "acts/I-2.5"),
        (f"He came under {TITLE}.", "linked", "whole_law_reference", "acts/I-2.5"),
        (f"s. 990 of {TITLE}", "source_not_available", "section_not_in_current_text", "acts/I-2.5"),
        ("subsection 69.1(11) of the Immigration Act, R.S.C. 1985, c. I-2", "source_not_available", "former_immigration_act", None),
        ("s. 5 of the Assessment Act, R.S.O. 1990, c. A.31", "source_not_available", "provincial", None),
        ("article 1457 of the Civil Code of Québec", "source_not_available", "quebec", None),
        ("Article 31 of the Vienna Convention on the Law of Treaties", "source_not_available", "treaty", None),
        ("Section 14 requires a public consultation.", "could_not_determine", "no_law_named", None),
    ],
)
def test_every_row_links_or_says_why(store, text, status, reason, law):
    (b,) = build(store, text)
    assert (b["link_status"], b["law_id"]) == (status, law)
    if reason:
        assert b["reason_code"] == reason
    if status != "linked":
        assert explain.notice(b["notice_key"], b["law_note"] or "", "ON", b["pinpoint"] or "")


def test_an_old_decision_does_not_link_to_todays_numbering(store):
    text = f"s. 34 of {TITLE}"
    (b,) = build(store, text, date="1985-05-01")
    assert (b["link_status"], b["reason_code"]) == ("source_not_available", "earlier_version")


def test_the_refugee_convention_article_printed_in_the_irpa_schedule_is_linked_there(store):
    (b,) = build(store, "Article 1F(b) of the Convention Relating to the Status of Refugees")
    assert (b["link_status"], b["law_id"], b["address"], b["notice_key"]) == ("linked", "acts/I-2.5", "S1", "printed_in_irpa_schedule")
    assert b["pinpoint"] == "1F(b)" and b["law_note"] == "Convention Relating to the Status of Refugees"


def test_no_two_rows_share_a_place_and_a_number(store):
    text = f"sections 34 to 37, 34, 34(1)(f) and 36(1)(a) or (b) of {TITLE}"
    built = build(store, text)
    keys = [(b["offset_start"], b["offset_end"], b["pinpoint"], b["provision_to"]) for b in built]
    assert len(keys) == len(set(keys)) and all(text[b["offset_start"]:b["offset_end"]] == b["reference_text"] for b in built)


def test_a_plan_of_these_rows_passes_the_loader_checks(store):
    text = f"[1] He relies on s. 34(1)(f) of {TITLE} (the Act).\n[2] Section 34 of the Act is clear, unlike s. 5 of the Assessment Act, R.S.O. 1990, c. A.31.\n"
    plan = statute_loader.Plan(rows.export_rows(1, "FC", "2015-06-01", text), store, known_path=None)
    assert plan.total >= 3 and not [n for n, ok, _ in plan.checks() if not ok]


def test_the_pipeline_uses_this_reader_for_the_three_courts_only():
    text = f"s. 34(1)(f) of {TITLE}"
    for court, ours in (("FC", True), ("SCC", True), ("RAD", False)):
        _, laws = citation_store.read_decision_and_laws(1, court, None, "2015-06-01", "en", text)
        assert laws and all(rows.is_ours(r) == ours for r in laws)


def test_a_failure_of_this_reader_falls_back_to_the_older_rows(monkeypatch):
    monkeypatch.setattr(rows, "export_rows", lambda *a, **k: 1 / 0)
    _, laws = citation_store.read_decision_and_laws(1, "FC", None, "2015-06-01", "en", f"s. 34(1)(f) of {TITLE}")
    assert laws and not any(rows.is_ours(r) for r in laws)


def _stored(b, **kw):
    base = dict(ref_id=1, law_version_id=None, law_title=None, law_short_title=None, law_current_to=None, provision_text=None, **{k: b[k] for k in (
        "offset_start", "offset_end", "reference_text", "instrument_key", "normalized_reference", "pinpoint", "link_status", "address", "provision_index",
        "provision_section", "provision_subsection", "provision_paragraph", "provision_is_range_or_list", "reason_code", "notice_key", "law_note", "link_flags")})
    base.update(kw)
    return base


def test_the_reader_card_gets_the_law_name_and_the_sentence(store):
    (b,) = build(store, "s. 5 of the Assessment Act, R.S.O. 1990, c. A.31")
    card = law_reference_responses([_stored(b)])[0]
    assert card.authority_document_title == "Assessment Act" and card.unresolved
    assert card.link_note == "Assessment Act is a law of Ontario. iLit does not store provincial law text."


def test_a_code_left_by_an_older_run_is_not_shown_as_a_law_name(store):
    (b,) = build(store, "Section 14 requires a public consultation.")
    card = law_reference_responses([_stored(b, law_note="repealed_not_in_current_list")])[0]
    assert card.authority_document_title is None and card.link_note


def test_a_regulation_made_after_the_decision_is_an_earlier_version():
    class Store:
        has = staticmethod(lambda law: True)
        law_notice = staticmethod(lambda law: None)

    row = {"law_id": "regulations/SOR-2002-156", "law_name": "Rules of the Supreme Court of Canada", "law_since": "2002", "provision": "18", "date": "1995-02-02"}
    store = Store()
    store._lawref_links = {("regulations/SOR-2002-156", "18"): law_link.LinkResult(status="linked", cause=None, law_id="regulations/SOR-2002-156", address="18", provision_index=1, rule="")}
    got = rows.build(row, store, {"link_flags": []})
    assert (got["link_status"], got["reason_code"]) == ("source_not_available", "earlier_version")
    got = rows.build(dict(row, date="2005-02-02"), store, {"link_flags": []})
    assert got["link_status"] == "linked"
