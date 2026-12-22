"""A stored date that is years away from the neutral citation is not trusted."""

from datetime import date

from backend import citation_intel_v3
from backend.decision_dates import decision_year, shown_date


def test_a_date_years_from_the_citation_gives_way_to_the_citation_year():
	assert decision_year("2020 FC 474", date(2011, 4, 2)) == 2020 and shown_date("2020 FC 474", date(2011, 4, 2)) == "2020"
	assert shown_date("2020 FC 474", "2011-04-02") == "2020"


def test_every_other_date_is_left_alone():
	for citation, stored in [("2020 FC 1", date(2019, 12, 30)), ("[1999] 2 SCR 817", date(1999, 7, 9)), (None, date(2020, 1, 2)), ("2020 FC 1", None)]:
		assert shown_date(citation, stored) == stored
	assert decision_year("[1999] 2 SCR 817", date(1999, 7, 9)) == 1999 and decision_year(None, None) is None


def test_the_timeline_and_table_use_the_citation_year(monkeypatch):
	base = dict(judge_a=None, judge_b=None, gov_side=None, kind=None, result=None, flagged=None, court="FC", title="T", cite_id=1, paragraph_index=0, citation_text="x")

	class DB:
		def execute(self, *args):
			return self

		def mappings(self):
			return [dict(base, source_case_id=1, citation="2020 FC 474", date=date(2011, 4, 2)), dict(base, source_case_id=2, citation="2021 FC 9", date=date(2021, 1, 5))]

	assert [row["year"] for row in citation_intel_v3.timeline(DB(), 5)] == [2020, 2021]
	table = citation_intel_v3.table(DB(), 5, year=2020)
	assert [row["date"] for row in table["rows"]] == ["2020"]
