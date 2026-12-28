"""Rules that find overturned Federal Court decisions (backend/appeal_detect.py), on short made-up texts."""

from datetime import date

from backend import appeal_detect as ad


def _index():
	return ad.build_index(
		[
			("2019 FC 1039", date(2019, 8, 9), "Docket: T-277-19", "Smith v. Canada (Citizenship and Immigration)"),
			("2018 FC 500", date(2018, 5, 1), "Docket: IMM-100-18", "Jones v. Canada (Public Safety)"),
		]
	)


def _fca(reasons: str, cover: str = "") -> str:
	return "Decision Content\n" + reasons + "\n" + ("x " * 200) + "\n" + cover


OPENING = "[1] This is an appeal from a judgment of the Federal Court (2019 FC 1039) dismissing the application.\n"


def test_opening_citation_and_allowed_appeal_is_certain():
	text = _fca(OPENING + "[30] For these reasons, I would allow the appeal and set aside the judgment of the Federal Court.")
	found = ad.detect(text, date(2020, 6, 1), _index(), "Smith v. Canada")
	assert [(f.fc_key, f.result, f.certain) for f in found] == [("2019 FC 1039", "overturned", True)]


def test_cover_line_with_docket_and_date():
	cover = "SOLICITORS OF RECORD\nAPPEAL FROM A JUDGMENT OF THE HONOURABLE JUSTICE ROE DATED AUGUST 9, 2019, NO. T-277-19\n"
	text = _fca("[1] The appellant appeals.\n[20] The appeal is dismissed with costs.", cover)
	found = ad.detect(text, date(2020, 6, 1), _index(), "Smith v. Canada")
	assert found and found[0].fc_key == "2019 FC 1039"
	assert found[0].result == "upheld"


def test_no_shared_party_is_only_weak():
	text = _fca(OPENING + "[30] I would allow the appeal.")
	found = ad.detect(text, date(2020, 6, 1), _index(), "Acme Ltd. v. Widget Inc.")
	assert found and not found[0].certain


def test_dissent_reads_the_majority():
	text = (
		"Decision Content\nREASONS FOR JUDGMENT BY: STRATAS J.A.\n" + OPENING
		+ "[20] I would dismiss the appeal.\n“Stratas”\nJ.A.\n"
		+ "DISSENTING REASONS\n[40] I would allow the appeal.\n“Roe”\nJ.A.\n"
	)
	assert ad.disposition(text).result in ("upheld", "unclear")


def test_cross_appeal_allowed_is_partly():
	text = _fca(OPENING + "[50] I would dismiss the appeal and allow the cross-appeal, with costs.")
	assert ad.disposition(text).result == "partly"


def test_allowed_in_part():
	text = _fca(OPENING + "[29] For those reasons, this appeal is allowed in part.")
	assert ad.disposition(text).result == "partly"


def test_costs_only():
	text = _fca(OPENING + "[12] The appeal is allowed solely to vary the costs order of the Federal Court.")
	assert ad.disposition(text).result in ("costs_only", "unclear")


def test_negation_and_reported_requests_are_skipped():
	text = _fca(
		OPENING
		+ "[22] The respondent invited the Court to dismiss the appeal as moot.\n"
		+ "[24] Counsel seek, in the event that this appeal is dismissed, exceptional fees.\n"
		+ "[25] I would not allow the appeal on that ground.\n"
		+ "[26] I would dismiss the appeal, with costs."
	)
	assert ad.disposition(text).result == "upheld"


def test_appeal_division_is_not_this_court():
	text = _fca(OPENING + "[5] The Appeal Division allowed the appeal in 2017.\n[30] The appeal is dismissed.")
	assert ad.disposition(text).result == "upheld"


def test_cited_decision_outside_date_window_is_ignored():
	text = _fca(OPENING + "[30] I would allow the appeal.")
	assert ad.detect(text, date(2019, 1, 1), _index(), "Smith v. Canada") == []
