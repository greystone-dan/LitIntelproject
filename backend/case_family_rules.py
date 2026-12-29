"""Find, with fixed rules and no model, which decisions belong to the same case (offline; the site reads the result).

Three kinds of tie: the Federal Court decision a Federal Court of Appeal decision rules on, the Federal Court of Appeal
decision a Supreme Court decision rules on, and decisions filed under the same court file number.

Read only from each decision's own text (its cover page, opening paragraphs, the Supreme Court's "On appeal from" line and
headnote, and the "File numbers" line). The site does not import this module; scripts/build_case_family.py runs it offline
and writes data/case_family/links.csv, which backend/case_family.py reads.

Appeal from the Federal Court (one Federal Court of Appeal decision, each earlier Federal Court decision it might rule on):
- cover_cite: the "appeal from" line (cover page or the judgment block before the reasons) gives the citation.
- cover_docket: that line gives the Federal Court file number, and that line or the opening gives the decision's date.
- opening_cite: an opening sentence that speaks of the appeal and the Federal Court gives the citation.
- opening_date: such a sentence gives the decision's date, and the citation or the file number is also given nearby.
- cover_file: the "appeal from" line names a Federal Court file of the same parties but no decision of that file in the
  library has its date (often an unreported order). The link says the appeal was in that file, not which decision.
- opening_judge: such a sentence names the judge, the two decisions share a rare party name, the earlier one is at most
  three years older, and no other court file fits.
Every rule also needs the two decisions to share a party name (accents ignored) and the earlier one to be at most about seven years older.

Appeal from the Federal Court of Appeal (one Supreme Court decision): the headnote "APPEAL from a judgment of the Federal
Court of Appeal ..., 2017 FCA 132" gives the citation (scc_headnote); without that line (most decisions after about 2015),
a decision whose "On appeal from" line says Federal Court of Appeal is matched to the Federal Court of Appeal decision it
cites that shares the most party names, the latest when tied, at most five years older (scc_party).

Measured on 2026-12-28 readings and Supreme Court headnotes: see scripts/build_case_family.py --check and
data/case_family/README.md. A decision under appeal that is not in the library (most unreported orders, Federal Court
decisions before 2001) cannot be linked.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable

from . import appeal_detect as ad

VERSION = "1.0.0"

FC_CITE = ad.FC_CITE
FCA_CITE = re.compile(r"\b((?:19|20)\d\d)\s+(FCA|CAF)\s+(\d{1,4})\b")
SCC_CITE = re.compile(r"\b((?:19|20)\d\d)\s+(SCC|CSC)\s+(\d{1,4})\b")
DOCKET = re.compile(r"\b(IMM|T|ITA|DES|A)\s*[-–‑]\s*(\d{1,6})\s*[-–‑]\s*(\d{2,4})\b", re.I)
FILE_LINE = re.compile(r"File numbers?\n([^\n]*)")
APPEAL_FROM = re.compile(
	r"(?i)\b(?:on\s+)?appeals?\s+(?:from|of|against)\b|\bappel\s+d(?:'|’|e\s+l(?:'|’)|u\b|e\b)|\bappeal\s+by\b"
)
FC_WORDS = re.compile(
	r"(?i)federal court(?!\s+of\s+appeal)|trial division|\b(?:application|applications|motions?|trial|reviewing|federal court) judge|"
	r"prothonotary|associate judge|cour fédérale(?!\s+d.appel)|section de première instance|juge de première instance|"
	r"protonotaire|juge adjoint"
)
COVER_END = re.compile(r"(?i)STYLE OF CAUSE|INTITULÉ|PLACE OF HEARING|LIEU DE L.AUDIENCE|\bDOCKET\s*:|DOSSIER\s*:")
# an opening sentence that says what this appeal is from, as against one that only mentions an appeal in passing
THIS_APPEAL = re.compile(
	r"(?i)\b(?:this|the present|these)\s+(?:is\s+an?\s+)?appeals?\b|\bappeals?\s+(?:from|of|against)\b|\bappeals?\s+(?:to this court\s+)?from\b|"
	r"\b(?:is|are)\s+appealing\b|\b(?:appeals|appealed)\s+(?:the|a|an)\b|\bunder appeal\b|\bporte(?:nt)? en appel\b|\binterjet\w*\s+appel\b|\bappel\s+d"
)
LOOKS_BACK = re.compile(r"(?i)\bearlier\b|\bprevious(?:ly)?\b|\bprior\b|\bfirst\s+(?:decision|judgment|appeal)\b")
JUDGE_LINE = re.compile(r"(?im)^\s*(?:Before|PRESENT|Présente?|Coram|En présence de)\s*:?\s*(.{0,90})")
_TITLE_WORDS = {
	"The", "Honourable", "Mr", "Mr.", "Ms", "Madam", "Madame", "Justice", "Mister", "Associate", "Judge", "Chief", "Prothonotary",
	"Deputy", "Mme", "Monsieur", "Juge", "Juge.", "Honorable", "L'honorable", "Me",
}
SCC_ON_APPEAL = re.compile(r"On appeal from\n([^\n]+)")
SCC_HEADNOTE = re.compile(r"(?is)APPEALS?\s+from\s+(?:a\s+)?judgments?\s+of\s+the\s+Federal\s+Court\s+of\s+Appeal.{0,700}")

MONTHS = "january february march april may june july august september october november december".split()
MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()

MAX_DAYS_FC = 2600  # a Federal Court decision under appeal is at most about seven years older
MAX_DAYS_JUDGE = 1100
MAX_DAYS_SCC = 1800
STRICT_DATES = True  # a date on the "appeal from" line rules out a decision of another date
RARE_PARTY = 15  # a party word in at most this many Federal Court titles counts as rare

COURTS = ("FC", "FCA", "SCC")


def parties_of(title: str) -> frozenset[str]:
	"""Distinctive party words of a title, accents ignored ("Sauvé" and "Sauve" are one name)."""
	folded = unicodedata.normalize("NFKD", title or "")
	return ad.party_words("".join(ch for ch in folded if not unicodedata.combining(ch)))


def cite_key(court: str, citation: str) -> str | None:
	"""Neutral citation in one form: '2006 FC 16', '2007 FCA 198', '2019 SCC 65' (the French CF, CAF, CSC forms map to these;
	the older FCT keeps its own)."""
	if court == "FC":
		m = FC_CITE.search(citation or "")
		return ad.norm_cite(*m.groups()) if m else None
	pattern, word = (FCA_CITE, "FCA") if court == "FCA" else (SCC_CITE, "SCC")
	m = pattern.search(citation or "")
	return f"{m.group(1)} {word} {int(m.group(3))}" if m else None


def docket_key(prefix: str, number: str, year: str) -> str:
	return f"{prefix.upper()}-{int(number)}-{year[-2:]}"


def file_numbers(text: str) -> tuple[str, ...]:
	"""The court file numbers of a decision: the "File numbers" line of the record, else those printed near the top."""
	m = FILE_LINE.search(text[:3000])
	source = m.group(1) if m else text[:2500]
	return tuple(sorted({docket_key(*d) for d in DOCKET.findall(source)}))


def date_forms(d: date) -> list[str]:
	m, f = MONTHS[d.month - 1], MOIS[d.month - 1]
	day_fr = "1er" if d.day == 1 else str(d.day)
	return [
		f"{m} {d.day}, {d.year}", f"{m} {d.day} {d.year}", f"{d.day} {m} {d.year}", f"{d.day} {m}, {d.year}",
		f"{d.day} {f} {d.year}", f"{day_fr} {f} {d.year}",
	]


_MON3 = {m[:3]: i + 1 for i, m in enumerate(MONTHS)}


def dates_of(text: str) -> set[date]:
	"""Dates written out in a passage: "March 31, 2006", "31 mars 2006", and the cover-page forms "3-FEB-2012",
	"09-OCT-2007" and "MAY 12TH 2005"."""
	out = ad.dates_in(text)
	for dd, mon, yy in re.findall(r"\b(\d{1,2})-([A-Za-z]{3})-((?:19|20)\d\d)\b", text):
		if mon.lower() in _MON3:
			try:
				out.add(date(int(yy), _MON3[mon.lower()], int(dd)))
			except ValueError:
				pass
	for mon, dd, yy in re.findall(r"(?i)\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)\s+((?:19|20)\d\d)\b", text):
		try:
			out.add(date(int(yy), MONTHS.index(mon.lower()) + 1, int(dd)))
		except ValueError:
			pass
	return out


def judge_of(text: str) -> str:
	"""Surname of the judge on the "Before:" or "PRESENT:" line of a Federal Court decision, or ""."""
	m = JUDGE_LINE.search(text[:6000])
	if not m:
		return ""
	words = [w for w in re.findall(r"[A-ZÀ-Ý][\w'’-]+\.?", m.group(1)) if w.rstrip(".") not in _TITLE_WORDS and w not in _TITLE_WORDS]
	words = [w for w in words if not re.fullmatch(r"(?:J|JJ|A|C|CJ|ACJ|JA)\.?", w)]
	return words[0].rstrip(".") if words else ""


@dataclass(frozen=True)
class Decision:
	court: str
	key: str
	decided: date
	title: str
	dockets: tuple[str, ...] = ()
	parties: frozenset[str] = frozenset()
	judge: str = ""


def make_decision(court: str, citation: str, decided: date, text: str, title: str) -> Decision | None:
	key = cite_key(court, citation)
	if not key:
		return None
	return Decision(court, key, decided, title or "", file_numbers(text or ""), parties_of(title), judge_of(text or "") if court == "FC" else "")


@dataclass
class Index:
	"""Decisions of one court by citation, file number and party word."""

	by_key: dict[str, Decision] = field(default_factory=dict)
	by_docket: dict[str, list[Decision]] = field(default_factory=dict)
	by_party: dict[str, list[Decision]] = field(default_factory=dict)

	def add(self, item: Decision) -> None:
		if item.key in self.by_key:
			return
		self.by_key[item.key] = item
		for d in item.dockets:
			self.by_docket.setdefault(d, []).append(item)
		for w in item.parties:
			self.by_party.setdefault(w, []).append(item)

	def rare(self, word: str) -> bool:
		return len(self.by_party.get(word, ())) <= RARE_PARTY


@dataclass
class Link:
	lower: str
	upper: str
	rule: str
	signs: list[str] = field(default_factory=list)


def _windows(text: str) -> list[tuple[str, str]]:
	"""(where, words) passages in which an appeal decision says what it is an appeal from."""
	reasons, cover = ad.body_of(text)
	out = []
	for m in APPEAL_FROM.finditer(cover):
		out.append(("cover", COVER_END.split(cover[m.start(): m.start() + 500], 1)[0]))
	p1 = reasons.find("[1]")
	head = reasons[: p1 if p1 > 0 else 0][:4000]
	for m in APPEAL_FROM.finditer(head):
		out.append(("cover", head[max(0, m.start() - 150): m.start() + 450]))
	opening = reasons[p1 if p1 >= 0 else 0:][:6000]
	for s in ad._sentences(opening):
		if not (ad.APPEAL_WORDS.search(s) or re.search(r"(?i)\bunder appeal\b|\bfrom which\b", s)):
			continue
		if (FC_WORDS.search(s) or FC_CITE.search(s) or re.search(r"(?i)\b(?:judge|juge)\b", s)) and not LOOKS_BACK.search(s):
			out.append(("opening" if THIS_APPEAL.search(s) else "aside", s))
	return out


def fc_under_appeal(text: str, decided: date, title: str, fc: Index) -> list[Link]:
	"""Federal Court decisions a Federal Court of Appeal decision says it rules on (usually one; several when appeals from
	several decisions are heard together)."""
	mine = parties_of(title)
	if not mine:
		return []
	reasons, _cover = ad.body_of(text)
	signs: dict[str, set[str]] = {}

	def ok(item: Decision, max_days: int = MAX_DAYS_FC) -> bool:
		return item.decided <= decided and (decided - item.decided).days <= max_days and bool(item.parties & mine)

	def note(item: Decision, sign: str) -> None:
		if ok(item):
			signs.setdefault(item.key, set()).add(sign)

	near_party = {it.key: it for w in mine for it in fc.by_party.get(w, ()) if ok(it)}
	wins = _windows(text)
	for where, words in wins:
		low = words.lower()
		for g in FC_CITE.findall(words):
			it = fc.by_key.get(ad.norm_cite(*g))
			if it:
				note(it, f"{where}:cite")
		for g in DOCKET.findall(words):
			for it in fc.by_docket.get(docket_key(*g), ()):
				note(it, f"{where}:docket")
		found_dates = dates_of(words)
		for it in near_party.values():
			if it.decided in found_dates or any(f.lower() in low for f in date_forms(it.decided)):
				note(it, f"{where}:date")
	for m in FC_CITE.finditer(reasons):
		it = fc.by_key.get(ad.norm_cite(*m.groups()))
		if it and ok(it) and FC_WORDS.search(reasons[max(0, m.start() - 350): m.end() + 80]):
			note(it, "cited")

	# what the "appeal from" line itself says: its Federal Court file numbers and dates rule out other decisions
	cover_dockets = {docket_key(*g) for where, words in wins if where == "cover" for g in DOCKET.findall(words) if g[0].upper() != "A"}
	cover_dates = set().union(*(dates_of(words) for where, words in wins if where == "cover")) if wins else set()

	def ruled_out(item: Decision, s: set[str]) -> bool:
		if "cover:cite" in s:
			return False
		if cover_dockets and item.dockets and not set(item.dockets) & cover_dockets:
			return True
		return bool(cover_dates) and item.decided not in cover_dates and STRICT_DATES

	# a passing mention ("confirmed on judicial review (2005 FC 305) and by this Court on appeal") counts only when no opening
	# sentence says what this appeal is from
	said = any(x.startswith("opening:") for s in signs.values() for x in s)
	if not said:
		for s in signs.values():
			s |= {"opening:" + x.split(":", 1)[1] for x in s if x.startswith("aside:")}

	links = []
	for key, s in signs.items():
		if ruled_out(fc.by_key[key], s):
			continue
		rule = None
		if "cover:cite" in s:
			rule = "cover_cite"
		elif "cover:docket" in s and ("cover:date" in s or "opening:date" in s):
			rule = "cover_docket"
		elif "opening:cite" in s:
			rule = "opening_cite"
		elif "opening:date" in s and ("cited" in s or "cover:docket" in s or "opening:docket" in s):
			rule = "opening_date"
		if rule:
			links.append(Link(key, "", rule, sorted(s)))
	if links:
		return sorted(links, key=lambda l: l.lower)
	# the "appeal from" line names a Federal Court file of the same parties, but no decision of that file in the library has
	# the date it gives (often an unreported order): the appeal belongs to that file, the decision under appeal is not named
	in_file = [it for d in sorted(cover_dockets) for it in fc.by_docket.get(d, ()) if ok(it)]
	if in_file:
		latest = max(in_file, key=lambda i: (i.decided, i.key))
		return [Link(latest.key, "", "cover_file", sorted(signs.get(latest.key, {"cover:docket"})) + ["date-not-in-library"])]

	# the opening names the Federal Court judge; one court file of that judge shares a rare party name
	court_words = " ".join(w for _where, w in wins if FC_WORDS.search(w))
	if not court_words:
		return []
	opening_dates = set().union(*(dates_of(w) for where, w in wins if where in ("opening", "aside")))
	hits = [
		it for it in near_party.values()
		if (decided - it.decided).days <= MAX_DAYS_JUDGE and not (cover_dates and it.decided not in cover_dates)
		and not (opening_dates and it.decided not in opening_dates)
		and not (cover_dockets and it.dockets and not set(it.dockets) & cover_dockets) and len(it.judge) > 2 and any(fc.rare(w) for w in it.parties & mine)
		and re.search(r"\b" + re.escape(it.judge) + r"\b", court_words)
	]
	files = {it.dockets or (it.key,) for it in hits}
	if len(files) == 1:
		return [Link(it.key, "", "opening_judge", ["opening:judge", "rare-party"]) for it in sorted(hits, key=lambda i: i.key)]
	return []


def fca_under_appeal(text: str, decided: date, title: str, fca: Index) -> list[Link]:
	"""Federal Court of Appeal decisions a Supreme Court decision rules on."""
	m = SCC_ON_APPEAL.search(text[:3000])
	head = SCC_HEADNOTE.search(text[:30000])
	if not head and not (m and "Federal Court of Appeal" in m.group(1)):
		return []
	if head:
		keys = {f"{y} FCA {int(n)}" for y, _c, n in FCA_CITE.findall(head.group(0))}
		found = [Link(k, "", "scc_headnote", ["headnote:cite"]) for k in sorted(keys) if k in fca.by_key and fca.by_key[k].decided <= decided]
		if found:
			return found
	mine = parties_of(title)
	best = None
	for y, _c, n in set(FCA_CITE.findall(text)):
		it = fca.by_key.get(f"{y} FCA {int(n)}")
		if not it or not (0 < (decided - it.decided).days <= MAX_DAYS_SCC):
			continue
		shared = len(it.parties & mine)
		if shared and (best is None or (shared, it.decided, it.key) > best[0]):
			best = ((shared, it.decided, it.key), it)
	return [Link(best[1].key, "", "scc_party", ["cited", f"shared-party:{best[0][0]}"])] if best else []


@dataclass
class Corpus:
	"""Every decision of the three courts, by court, with the text kept only while the links are built."""

	index: dict[str, Index] = field(default_factory=lambda: {c: Index() for c in COURTS})
	texts: dict[tuple[str, str], str] = field(default_factory=dict)

	def add(self, court: str, citation: str, decided: date, text: str, title: str) -> None:
		item = make_decision(court, citation, decided, text, title)
		if item and item.key not in self.index[court].by_key:
			self.index[court].add(item)
			if court in ("FCA", "SCC"):
				self.texts[(court, item.key)] = text


def appeal_links(corpus: Corpus) -> list[dict[str, str]]:
	"""One row per pair (lower decision, the appeal decision that ruled on it)."""
	rows = []
	fc, fca = corpus.index["FC"], corpus.index["FCA"]
	for (court, key), text in sorted(corpus.texts.items()):
		upper = corpus.index[court].by_key[key]
		links = fc_under_appeal(text, upper.decided, upper.title, fc) if court == "FCA" else fca_under_appeal(text, upper.decided, upper.title, fca)
		lower_court = "FC" if court == "FCA" else "FCA"
		for l in links:
			rows.append({
				"lower_court": lower_court, "lower_citation": l.lower, "upper_court": court, "upper_citation": key,
				"relation": "appeal", "rule": l.rule, "signs": "+".join(l.signs),
			})
	return rows


def same_file_links(corpus: Corpus) -> list[dict[str, str]]:
	"""Decisions of one court filed under the same court file number, each joined to the earliest one of that file. A file
	with more than 25 decisions (long-running proceedings, reference files) is left out so a family stays readable."""
	rows = []
	for court in ("FC", "FCA"):
		for docket, items in sorted(corpus.index[court].by_docket.items()):
			items = sorted(set(items), key=lambda i: (i.decided, i.key))
			if len(items) < 2 or len(items) > 25:
				continue
			first = items[0]
			for it in items[1:]:
				rows.append({
					"lower_court": court, "lower_citation": first.key, "upper_court": court, "upper_citation": it.key,
					"relation": "same_file", "rule": "file_number", "signs": docket,
				})
	return rows


def build(rows: Iterable[tuple[str, str, date, str, str]]) -> tuple[list[dict[str, str]], Corpus]:
	"""rows: (court, citation, decided, text, title). Returns the link rows (appeal links first) and the corpus."""
	corpus = Corpus()
	for court, citation, decided, text, title in rows:
		corpus.add(court, citation, decided, text, title)
	links = appeal_links(corpus)
	seen = {(r["lower_citation"], r["upper_citation"]) for r in links}
	links += [r for r in same_file_links(corpus) if (r["lower_citation"], r["upper_citation"]) not in seen]
	return links, corpus
