"""Checked appeal history: Federal Court decisions set aside by the Federal Court of Appeal, read from a CSV list."""

from __future__ import annotations

import pytest

from backend import appeal_history


@pytest.fixture
def listed(tmp_path, monkeypatch):
	path = tmp_path / "fc_overturned.csv"
	path.write_text(
		"fc_citation,fca_citation,fca_date,result,note\n"
		"2006 FC 16,2007 FCA 198,2007-05-25,overturned,\n"
		"2008 FC 202,2009 FCA 76,2009-03-11,partly,The remedy was changed.\n"
		"2010 FC 1,2011 FCA 1,2011-01-01,upheld,\n"  # not a result the site shows
		",2012 FCA 2,2012-01-01,overturned,\n",  # incomplete row
		encoding="utf-8",
	)
	monkeypatch.setattr(appeal_history, "LIST_PATH", path)
	appeal_history.reload()
	yield
	appeal_history.reload()


def test_lower_decision_is_found_by_citation_in_any_spacing_or_case(listed):
	rows = appeal_history.overturned_by(" 2006  fc 16 ")
	assert [r["fca_citation"] for r in rows] == ["2007 FCA 198"]
	assert appeal_history.overturned("2007 FCA 198")[0]["fc_citation"] == "2006 FC 16"


def test_only_checked_results_are_kept(listed):
	assert appeal_history.overturned_by("2010 FC 1") == []
	assert appeal_history.overturned("2012 FCA 2") == []


def test_note_for_cited_case(listed):
	assert appeal_history.note_for_cited("2006 FC 16") == "Overturned on appeal: 2007 FCA 198"
	assert appeal_history.note_for_cited("2008 FC 202") == "Partly overturned on appeal: 2009 FCA 76"
	assert appeal_history.note_for_cited("2020 FC 1") is None
	assert appeal_history.note_for_cited(None) is None


def test_reader_payload_both_directions_without_database(listed):
	down = appeal_history.for_reader("2008 FC 202")
	assert down["overturned"] == []
	item = down["overturned_by"][0]
	assert item == {
		"citation": "2009 FCA 76",
		"case_id": None,
		"appeal_date": "2009-03-11",
		"result": "partly",
		"label": "Partly overturned on appeal",
		"note": "The remedy was changed.",
	}
	up = appeal_history.for_reader("2007 FCA 198")
	assert up["overturned_by"] == [] and up["overturned"][0]["citation"] == "2006 FC 16"
	assert appeal_history.for_reader("2015 FC 3") is None


def test_missing_list_means_no_warnings(tmp_path, monkeypatch):
	monkeypatch.setattr(appeal_history, "LIST_PATH", tmp_path / "absent.csv")
	appeal_history.reload()
	try:
		assert appeal_history.for_reader("2006 FC 16") is None
	finally:
		appeal_history.reload()


def test_shipped_list_rows_are_well_formed():
	"""Every row in the repository list has both citations, a date and a result the site shows."""
	import csv
	import re

	appeal_history.reload()
	with appeal_history.LIST_PATH.open(encoding="utf-8", newline="") as handle:
		reader = csv.DictReader(handle)
		assert tuple(reader.fieldnames or ()) == appeal_history.COLUMNS
		for row in reader:
			assert re.fullmatch(r"(19|20)\d\d (FC|FCT|CF|CFPI) \d+", row["fc_citation"]), row
			assert re.fullmatch(r"(19|20)\d\d (FCA|CAF) \d+", row["fca_citation"]), row
			assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["fca_date"]), row
			assert row["result"] in appeal_history.RESULTS, row
