from backend import v3_read


def _rows(*pairs):
    return [{"key": k, "value": v} for k, v in pairs]


def test_the_author_of_the_reasons_comes_before_the_first_panel_judge(monkeypatch):
    monkeypatch.setattr(v3_read, "details", lambda db, case_id: _rows(("author", "Sharlow"), ("panel_judge", "Linden"), ("panel_judge", "Sharlow")))
    assert v3_read.panel_judge(None, 1) == "Sharlow"
    assert v3_read.author_line(None, 1) == "Sharlow"


def test_joint_authors_are_all_named_and_a_court_decision_says_so(monkeypatch):
    monkeypatch.setattr(v3_read, "details", lambda db, case_id: _rows(("author", "Abella"), ("author", "Moldaver"), ("panel_judge", "McLachlin")))
    assert v3_read.author_line(None, 1) == "Abella and Moldaver"
    monkeypatch.setattr(v3_read, "details", lambda db, case_id: _rows(("author", "A"), ("author", "B"), ("author", "C"), ("author", "D"), ("author", "E")))
    assert v3_read.author_line(None, 1) == "A, B, C and 2 others"
    monkeypatch.setattr(v3_read, "details", lambda db, case_id: _rows(("by_the_court", "unanimous"), ("panel_judge", "McLachlin")))
    assert v3_read.author_line(None, 1) == "The Court"
    monkeypatch.setattr(v3_read, "details", lambda db, case_id: _rows(("panel_judge", "Near")))
    assert v3_read.author_line(None, 1) == "Near"
