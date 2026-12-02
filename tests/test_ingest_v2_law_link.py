"""Law links (offline): rows are tied to stored provisions with a plain result and cause."""

import shutil

import pytest

from backend.ingest_v2 import law_link
from tests.test_ingest_v2_laws import IRPA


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


def test_repealed_target_is_flagged_not_failed(store):
    r = law_link.link_row("acts/I-2.5", "34(2)", store)
    assert r.status == "linked" and "target_repealed" in r.flags


def test_causes_when_not_linked(store):
    assert law_link.link_row(None, "5", store).cause == "no_law"
    assert law_link.link_row("acts/Z-999", "5", store).cause == "law_not_stored"
    assert law_link.link_row("acts/I-2.5", None, store).cause == "no_provision"
    assert law_link.link_row("acts/I-2.5", "99999", store).cause == "beyond_last_section"
    assert law_link.link_row("acts/I-2.5", "99999", store).status == "not_linked"
