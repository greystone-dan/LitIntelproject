"""The Home counts must work with ILIT_READ_V3 off (a stray block once broke them) and use v3 counts only when on."""
from unittest.mock import MagicMock

from backend import analytics_service as a


def test_about_stats_flag_off_uses_old_counts(monkeypatch):
    monkeypatch.delenv("ILIT_READ_V3", raising=False)
    db = MagicMock()
    db.scalar.return_value = 7
    result = a._fetch_about_stats_impl(db)
    assert result["cases"] == 7 and result["citations"] == 7 and "judge_profiles" in result


def test_about_stats_flag_on_overrides_pipeline_counts(monkeypatch):
    monkeypatch.setenv("ILIT_READ_V3", "1")
    db = MagicMock()
    db.scalar.return_value = 1
    monkeypatch.setattr(
        a.v3_read, "home_counts",
        lambda _db: {"cases": 5, "paragraphs": 6, "citations": 7, "linked_citations": 8, "statute_references": 9, "tag_hits": 10},
    )
    result = a._fetch_about_stats_impl(db)
    assert (result["cases"], result["case_chunks"], result["citations"], result["linked_citations"],
            result["statute_references"], result["case_tags"]) == (5, 6, 7, 8, 9, 10)
    assert result["judge_profiles"] == 1  # unchanged keys stay
