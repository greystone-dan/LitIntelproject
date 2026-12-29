"""No-AI rules that find which earlier decision an appeal decision rules on (backend/case_family_rules.py)."""

from __future__ import annotations

from datetime import date

from backend import case_family_rules as cf

FC_TEXT = "{title}\nCourt (s) Database\nFederal Court Decisions\nDate\n{d}\nNeutral citation\n{cite}\nFile numbers\n{file}\nDecision Content\nDocket: {file}\nPresent: The Honourable Mr. Justice {judge}\nBETWEEN:\n"


def corpus_with(*fc: tuple[str, date, str, str, str]) -> cf.Corpus:
	corpus = cf.Corpus()
	for cite, d, title, file, judge in fc:
		corpus.add("FC", cite, d, FC_TEXT.format(title=title, d=d, cite=cite, file=file, judge=judge), title)
	return corpus


def fca_text(opening: str, cover: str = "") -> str:
	body = "Decision Content\nDocket: A-1-20\nREASONS FOR JUDGMENT\n[1] " + opening + "\n" + ("filler text. " * 200)
	if cover:
		body += "\nNAMES OF COUNSEL AND SOLICITORS OF RECORD\nDOCKET: A-1-20\n(" + cover + ")\nSTYLE OF CAUSE: X v. Y\n"
	return body


def test_cover_line_with_file_number_and_date():
	corpus = corpus_with(("2019 FC 506", date(2019, 4, 24), "Canada (National Revenue) v. Roofmart Ontario Inc.", "T-1587-18", "Campbell"))
	text = fca_text("Roofmart appeals.", "APPEAL FROM AN ORDER OF THE FEDERAL COURT DATED APRIL 24, 2019, IN COURT FILE NO. T-1587-18")
	links = cf.fc_under_appeal(text, date(2020, 5, 11), "Roofmart Ontario Inc. v. Canada (National Revenue)", corpus.index["FC"])
	assert [(l.lower, l.rule) for l in links] == [("2019 FC 506", "cover_docket")]


def test_opening_citation_needs_a_shared_party():
	corpus = corpus_with(("2018 FC 1108", date(2018, 11, 2), "Langlois v. Canada (Attorney General)", "T-48-18", "Martineau"))
	text = fca_text("This is an appeal from a decision by Justice Martineau of the Federal Court dated November 2, 2018 (2018 FC 1108).")
	fc = corpus.index["FC"]
	assert [l.rule for l in cf.fc_under_appeal(text, date(2019, 10, 2), "Langlois v. Canada (Attorney General)", fc)] == ["opening_cite"]
	assert cf.fc_under_appeal(text, date(2019, 10, 2), "Tremblay v. Canada (Attorney General)", fc) == []


def test_a_passing_mention_does_not_beat_the_decision_under_appeal():
	corpus = corpus_with(
		("2005 FC 305", date(2005, 2, 25), "Sheriff v. Canada (Attorney General)", "T-1687-02", "Blais"),
		("2005 FC 1726", date(2005, 12, 20), "Sheriff v. Canada (Attorney General)", "T-199-05", "Blais"),
	)
	text = fca_text(
		"This is an appeal from an order of a Judge of the Federal Court dated December 20, 2005 and reported as 2005 FC 1726. "
		"[7] This liability determination was confirmed on judicial review before the Federal Court (reported as 2005 FC 305) and by this Court on appeal."
	)
	links = cf.fc_under_appeal(text, date(2007, 3, 6), "Canada (Attorney General) v. Sheriff", corpus.index["FC"])
	assert [l.lower for l in links] == ["2005 FC 1726"]


def test_cover_date_rules_out_another_decision_of_the_same_file():
	corpus = corpus_with(("2015 FC 1341", date(2015, 12, 3), "Figueroa v. Canada (Foreign Affairs)", "T-146-15", "Fothergill"))
	text = fca_text(
		"This is an appeal brought by Jose Luis Figueroa against an order of the Federal Court wherein Fothergill J. dismissed it.",
		"APPEAL FROM AN ORDER OF THE HONOURABLE MR. JUSTICE FOTHERGILL OF THE FEDERAL COURT, DATED MARCH 31, 2016, NO. T-146-15",
	)
	links = cf.fc_under_appeal(text, date(2017, 3, 23), "Figueroa v. Canada (Foreign Affairs Trade and Development)", corpus.index["FC"])
	# the appeal is in that file, but the order of March 31, 2016 is not in the library: a file-level link, not "appeal from"
	assert [(l.lower, l.rule) for l in links] == [("2015 FC 1341", "cover_file")]


def test_cover_page_date_forms():
	assert cf.dates_of("DATED 3-FEB-2012, FILE NO. IMM-3383-11") == {date(2012, 2, 3)}
	assert cf.dates_of("DECISION OF MADAM JUSTICE HENEGHAN DATED MAY 12TH 2005") == {date(2005, 5, 12)}


def test_judge_line():
	assert cf.judge_of("Present: The Honourable Mr. Justice O'Keefe\n") == "O'Keefe"
	assert cf.judge_of("Before: Pinard J.\n") == "Pinard"


def _scc(cite: str, d: date, title: str, body: str) -> str:
	return f"{title}\nCollection\nSupreme Court Judgments\nDate\n{d}\nNeutral citation\n{cite}\nOn appeal from\nFederal Court of Appeal\nDecision Content\n{body}"


def test_supreme_court_headnote_and_party_rules():
	corpus = cf.Corpus()
	corpus.add("FCA", "2017 FCA 132", date(2017, 6, 21), "x", "Vavilov v. Canada (Citizenship and Immigration)")
	corpus.add("FCA", "2016 FCA 1", date(2016, 1, 5), "x", "Smith v. Canada (Attorney General)")
	fca = corpus.index["FCA"]
	head = _scc("2019 SCC 65", date(2019, 12, 19), "Canada v. Vavilov", "APPEAL from a judgment of the Federal Court of Appeal (Gauthier J.A.), 2017 FCA 132, allowing an appeal.")
	assert [(l.lower, l.rule) for l in cf.fca_under_appeal(head, date(2019, 12, 19), "Canada v. Vavilov", fca)] == [("2017 FCA 132", "scc_headnote")]
	party = _scc("2019 SCC 65", date(2019, 12, 19), "Canada v. Vavilov", "The Federal Court of Appeal (2017 FCA 132) allowed it; see Smith, 2016 FCA 1.")
	assert [(l.lower, l.rule) for l in cf.fca_under_appeal(party, date(2019, 12, 19), "Canada v. Vavilov", fca)] == [("2017 FCA 132", "scc_party")]
	provincial = party.replace("Federal Court of Appeal\nDecision", "Ontario\nDecision")
	assert cf.fca_under_appeal(provincial, date(2019, 12, 19), "Canada v. Vavilov", fca) == []


def test_build_joins_same_file_decisions_and_keeps_appeal_links_first():
	rows = [
		("FC", "2015 FC 1108", date(2015, 9, 23), FC_TEXT.format(title="Canpotex v. Petrobulk", d="2015-09-23", cite="2015 FC 1108", file="T-109-15", judge="Russell"), "Canpotex v. Petrobulk"),
		("FC", "2018 FC 957", date(2018, 9, 28), FC_TEXT.format(title="Canpotex v. Petrobulk", d="2018-09-28", cite="2018 FC 957", file="T-109-15", judge="Russell"), "Canpotex v. Petrobulk"),
	]
	links, _corpus = cf.build(rows)
	assert [(r["lower_citation"], r["upper_citation"], r["relation"], r["signs"]) for r in links] == [("2015 FC 1108", "2018 FC 957", "same_file", "T-109-15")]
