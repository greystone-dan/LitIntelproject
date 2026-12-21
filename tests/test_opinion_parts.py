import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.opinion_parts import describe, opinion_parts, part_of  # noqa: E402

RANGED = """MediaQMI inc. v. Kamel
Held (Wagner C.J. and Rowe, Martin and Kasirer JJ. dissenting): The appeal should be dismissed.
Reasons for Judgment: (paras. 1 to 73)
Joint Dissenting Reasons: (paras. 74 to 143)
[1] Text. [73] Text. [74] Text. [143] Text."""

PLAIN = """Windsor (City) v. Canadian Transit Co.
Held (Abella, Moldaver, Côté and Brown JJ. dissenting): The appeal should be allowed.
Reasons for Judgment:
Joint Dissenting Reasons:
Dissenting Reasons:
The judgment of McLachlin C.J. and Cromwell, Karakatsanis, Wagner and Gascon JJ. was delivered by
[1] Text. [72] Text.
The reasons of Moldaver, Côté and Brown JJ. were delivered by
[73] Text. [121] Text.
The following are the reasons delivered by
[122] Text. [131] Text."""


class OpinionPartsTests(unittest.TestCase):
	def test_ranged_headings(self):
		info = opinion_parts(RANGED)
		self.assertEqual([(p["kind"], p["start"], p["end"]) for p in info["parts"]], [("majority", 1, 73), ("dissenting", 74, 143)])
		self.assertIn("appeal should be dismissed", info["held"])
		self.assertEqual(part_of(info["parts"], 80), "dissenting")
		self.assertIn("MAJORITY", describe(info))

	def test_plain_headings_with_delivered_by_lines(self):
		info = opinion_parts(PLAIN)
		self.assertEqual([(p["kind"], p["start"], p["end"]) for p in info["parts"]], [("majority", 1, 72), ("dissenting", 73, 121), ("dissenting", 122, 131)])

	def test_unanimous_decision_has_no_parts_line(self):
		info = opinion_parts("Ali v. Canada\n[1] The applicant seeks judicial review. [2] Dismissed.")
		self.assertEqual(info["parts"], [])
		self.assertEqual(part_of(info["parts"], 2), "majority")
		self.assertEqual(describe(info), "")


KHOSA = """Coram: McLachlin C.J. and Bastarache,* Binnie JJ.
Reasons for Judgment:
(paras. 1 to 68)
Reasons Concurring in the Result:
(paras. 69 to 137)
Reasons Concurring in the Result:
(para. 138)
Dissenting Reasons:
(paras. 139 to 161)
Binnie J. (McLachlin C.J. concurring)
[1] Text. [68] Text. [69] Text. [138] Text. [139] Text. [161] Text."""


class OpinionDividerTests(unittest.TestCase):
	def test_concurring_in_the_result_and_one_paragraph_opinion(self):
		from backend.opinion_parts import outline_dividers

		parts = opinion_parts(KHOSA)["parts"]
		self.assertEqual(
			[(p["kind"], p["start"], p["end"]) for p in parts],
			[("majority", 1, 68), ("concurring", 69, 137), ("concurring", 138, 138), ("dissenting", 139, 161)],
		)
		self.assertEqual(len(outline_dividers(parts)), 4)

	def test_a_single_opinion_gets_no_dividers(self):
		from backend.opinion_parts import outline_dividers

		self.assertEqual(outline_dividers(opinion_parts("Reasons for Judgment:\n(paras. 1 to 20)\n[1] Text.")["parts"]), [])


if __name__ == "__main__":
	unittest.main()
