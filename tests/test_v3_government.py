"""v3_read.government(): no stored government side must give "no government party", never crash (it did on 27 of 50 panels)."""
from backend import decision_results, v3_read


def _patch(monkeypatch, ruling, detail_values, kind="case", flagged=False):
    monkeypatch.setattr(v3_read, "_rows", lambda *a, **k: [])  # no sides table rows
    monkeypatch.setattr(decision_results, "one", lambda db, c: {"kind": kind, "result": ruling, "flagged": flagged} if ruling else None)
    monkeypatch.setattr(v3_read, "details", lambda db, c: [{"key": "government_side", "value": v} for v in detail_values])


class _Db:
    def begin_nested(self):
        import contextlib
        return contextlib.nullcontext()


def test_no_side_stored(monkeypatch):
    _patch(monkeypatch, "dismissed", [])
    assert v3_read.government(_Db(), 1) == {"role": "none", "result": "no_government_party", "winner": "respondent"}


def test_one_side(monkeypatch):
    _patch(monkeypatch, "dismissed", ["respondent"])
    assert v3_read.government(_Db(), 1)["result"] == "won"


def test_first_value_is_used_and_combined_value_is_undetermined(monkeypatch):
    _patch(monkeypatch, "granted", ["applicant", "respondent"])
    assert v3_read.government(_Db(), 1)["role"] == "applicant"  # first stored value, as the SQL reads it
    _patch(monkeypatch, "granted", ["applicant and respondent"])
    assert v3_read.government(_Db(), 1)["role"] == "none"


def test_no_ruling(monkeypatch):
    _patch(monkeypatch, None, ["respondent"])
    assert v3_read.government(_Db(), 1) == {"role": None, "result": None, "winner": None}


def test_a_motion_or_an_uncertain_reading_counts_for_neither_side(monkeypatch):
    for reading in ({"kind": "motion"}, {"flagged": True}):
        _patch(monkeypatch, "dismissed", ["respondent"], **reading)
        assert v3_read.government(_Db(), 1) == {"role": "respondent", "result": None, "winner": None}
