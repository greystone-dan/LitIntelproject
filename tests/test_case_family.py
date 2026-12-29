"""Case families for the reader, read from a CSV of links (backend/case_family.py)."""

from __future__ import annotations

import pytest

from backend import appeal_history, case_family


@pytest.fixture
def links(tmp_path, monkeypatch):
	path = tmp_path / "links.csv"
	path.write_text(
		"lower_court,lower_citation,upper_court,upper_citation,relation,rule,signs\n"
		"FC,2005 FC 1218,FCA,2007 FCA 24,appeal,cover_docket,cover:date+cover:docket\n"
		"FCA,2007 FCA 24,SCC,2009 SCC 12,appeal,scc_headnote,headnote:cite\n"
		"FC,2015 FC 1108,FC,2018 FC 957,same_file,file_number,T-109-15\n"
		"FC,2018 FC 957,FCA,2020 FCA 84,appeal,cover_file,cover:docket\n"
		"FC,2010 FC 1,FCA,2011 FCA 1,other,x,\n"  # not a relation the site shows
		"FCA,,FCA,2012 FCA 3,same_file,file_number,A-1-12\n",  # incomplete row
		encoding="utf-8",
	)
	empty = tmp_path / "overturned.csv"
	empty.write_text("fc_citation,fca_citation,fca_date,result,note\n2005 FC 1218,2007 FCA 24,2007-01-31,overturned,\n", encoding="utf-8")
	monkeypatch.setattr(case_family, "LIST_PATH", path)
	monkeypatch.setattr(appeal_history, "LIST_PATH", empty)
	case_family.reload()
	appeal_history.reload()
	yield path
	monkeypatch.undo()
	case_family.reload()
	appeal_history.reload()


def test_key_of_reads_any_form():
	assert case_family.key_of(" 2009  scc 12 ") == "2009 SCC 12"
	assert case_family.key_of("2019 CF 123") == "2019 FC 123"
	assert case_family.key_of("2019 CAF 7") == "2019 FCA 7"
	assert case_family.key_of("2001 CFPI 110") == "2001 FCT 110"
	assert case_family.key_of("[2009] 1 SCR 339") is None


def test_three_courts_form_one_family_from_any_member(links):
	family = ["2005 FC 1218", "2007 FCA 24", "2009 SCC 12"]
	assert case_family.family_of("2005 FC 1218") == family
	assert case_family.family_of("2009 CSC 12") == family
	assert case_family.family_of("2011 FCA 1") == []
	assert case_family.family_of("2012 FCA 3") == []


def test_reader_payload_orders_by_court_and_names_each_tie(links):
	out = case_family.for_reader("2007 FCA 24")
	assert out["total"] == 3 and out["fc_files"] == []
	got = [(m["citation"], m["court_name"], m["current"], m["role"], m["appeal_label"]) for m in out["members"]]
	assert got == [
		("2005 FC 1218", "Federal Court", False, "", "Overturned on appeal"),
		("2007 FCA 24", "Federal Court of Appeal", True, "Appeal from 2005 FC 1218", None),
		("2009 SCC 12", "Supreme Court of Canada", False, "Appeal from 2007 FCA 24", None),
	]
	assert all(m["case_id"] is None for m in out["members"])


def test_same_file_and_file_level_appeal_are_worded_apart(links):
	out = case_family.for_reader("2020 FCA 84")
	roles = {m["citation"]: m["role"] for m in out["members"]}
	assert roles["2018 FC 957"] == "Same court file T-109-15"
	assert roles["2020 FCA 84"] == "Appeal in the same Federal Court file as 2018 FC 957"


def test_no_family_and_missing_list(links, tmp_path, monkeypatch):
	assert case_family.for_reader("2016 FC 3") is None
	assert case_family.for_reader(None) is None
	monkeypatch.setattr(case_family, "LIST_PATH", tmp_path / "absent.csv")
	case_family.reload()
	assert case_family.for_reader("2007 FCA 24") is None


def test_rebuilt_list_is_read_without_restart(links):
	assert case_family.family_of("2016 FC 3") == []
	text = links.read_text(encoding="utf-8") + "FC,2016 FC 3,FCA,2017 FCA 4,appeal,opening_cite,opening:cite\n"
	links.write_text(text, encoding="utf-8")
	import os

	st = links.stat()
	os.utime(links, (st.st_atime, st.st_mtime + 5))
	assert case_family.family_of("2016 FC 3") == ["2016 FC 3", "2017 FCA 4"]
