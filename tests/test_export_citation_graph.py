from scripts.export_citation_graph import build_payload


def test_build_payload_keeps_only_three_courts_and_counts_drops():
	cases = [
		(10, "2020 FC 1", "A v. Canada", "FC", 2020),
		(11, "2019 FCA 2", "B v. Canada", "FCA", 2019),
		(12, "2008 SCC 9", "C v. Canada", "SCC", 2008),
		(13, "2015 RPD 5", "D", "RPD", 2015),
		(14, "2016 FC 7", "E v. Canada", "FC", 2016),
	]
	edges = [(10, 11, 2), (10, 12, 1), (11, 12, 3), (10, 13, 4), (10, 10, 1), (14, 99, 5)]
	payload, summary = build_payload(cases, edges, "test")
	assert summary["nodes"] == 4
	assert summary["edges"] == 3
	assert summary["occurrences"] == 6
	assert summary["occurrences_dropped_outside_three_courts"] == 9
	assert summary["self_links_dropped"] == 1
	assert summary["nodes_with_no_links"] == 1
	assert summary["nodes_by_court"] == {"FC": 2, "FCA": 1, "SCC": 1}
	# edges use positions in the node list
	assert payload["edges"][0] == [0, 1, 2]
	assert payload["nodes"][0][:4] == ["2020 FC 1", "A v. Canada", "FC", 2020]
