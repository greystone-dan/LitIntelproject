"""Whole-decision law guess and short-name table: pure logic only (no export, no XML)."""

from collections import Counter
from types import SimpleNamespace

from backend.ingest_v2.research import law_alias, law_guess


def _link(table):
    def link(law_id, provision):
        return SimpleNamespace(status=table.get((law_id, provision), "not_linked"))
    return link


def test_guess_assigns_only_one_exact_fit():
    named = Counter({"acts/A": 3, "acts/B": 1})
    g = law_guess.guess_law("34(1)(f)", named, _link({("acts/A", "34(1)(f)"): "linked"}))
    assert (g.tag, g.law_id) == ("unique_exact", "acts/A")
    g = law_guess.guess_law("34(1)(f)", named, _link({("acts/A", "34(1)(f)"): "linked", ("acts/B", "34(1)(f)"): "linked"}))
    assert (g.tag, g.law_id, g.top) == ("multi_exact", None, "acts/A")
    g = law_guess.guess_law("34(1)(f)", named, _link({("acts/B", "34(1)(f)"): "linked_parent"}))
    assert (g.tag, g.law_id) == ("unique_parent", None)
    assert law_guess.guess_law("34", named, _link({})).tag == "none"
    assert law_guess.guess_law("34", Counter(), _link({})).tag == "no_laws"


def test_rule_label_words():
    for w in ("rule 5", "r. 12", "règle 3", "Rules 4 and 5"):
        assert law_guess.is_rule_label(w)
    assert not law_guess.is_rule_label("section 5")


def test_alias_of():
    assert law_alias.alias_of("s. 34 of the Citizenship Act") == "Citizenship Act"
    assert law_alias.alias_of("the CHRA") == "the CHRA"
    assert law_alias.alias_of("s. 34") is None


def _defined(name, law, n):
    return [{"result": "defined", "law_id": law, "text": f"s. 1 of the {name}"} for _ in range(n)]


def test_learn_thresholds():
    rows = _defined("Foo Act", "acts/F", 19) + _defined("Bar Act", "acts/B", 20) + _defined("Code", "acts/C", 30)
    assert set(law_alias.learn(rows)) == {"Bar Act"}  # 19 uses too few; generic word dropped
    rows = _defined("Baz Act", "acts/Z", 97) + _defined("Baz Act", "acts/Y", 3) + _defined("Qux Act", "acts/Q", 98) + _defined("Qux Act", "acts/P", 2)
    assert set(law_alias.learn(rows)) == {"Qux Act"}  # 97% is not enough, 98% is


def test_learn_key_to_id_thresholds():
    rows = [{"law_id": "acts/A", "instrument_key": "k49"}] * 49 + [{"law_id": "acts/A", "instrument_key": "k50"}] * 50
    assert law_alias.learn_key_to_id(rows) == {"k50": "acts/A"}


def test_is_acronym():
    for n in ("CHRA", "CRB Act", "ETA"):
        assert law_alias.is_acronym(n)
    for n in ("Access Act", "Old Act", "A"):
        assert not law_alias.is_acronym(n)


def test_learn_strict_drops_generic_provincial_shared_title_and_mixed():
    rows = (_defined("Old Act", "acts/O", 60) + _defined("Good Act", "acts/G", 60) + _defined("Mixed Act", "acts/M", 59)
            + _defined("Mixed Act", "acts/N", 1) + _defined("Prov Act", "acts/P", 60) + _defined("Twin Act", "acts/T1", 60)
            + _defined("Few Act", "acts/F", 49)
            + [{"result": "not_federal", "text": "s. 1 of the Prov Act"}])
    titles = {"acts/G": "Good Act", "acts/T1": "Twin", "acts/T2": "Twin"}
    assert set(law_alias.learn_strict(rows, titles)) == {"Good Act"}
