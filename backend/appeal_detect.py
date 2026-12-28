"""Find, with fixed rules and no model, the Federal Court decision a Federal Court of Appeal decision rules on, and whether
the appeal court set it aside.

Two steps, each read from the appeal decision's own text:

1. Which Federal Court decision is under appeal. The strongest signs are the cover-page line ("APPEAL FROM A JUDGMENT OF
   ... DATED FEBRUARY 13, 2020, NO. T-277-19"), and an opening sentence that says "appeal from ... (2019 FC 1039)" or gives
   the judge and date. A Federal Court decision merely cited, or an earlier ruling in the same dispute, is not the one under
   appeal, so a candidate needs one of those signs, not just a shared party name.
2. What the court did. The disposition sentences ("I would allow the appeal, set aside the judgment of the Federal Court",
   "the appeal is dismissed", "allowed in part") are read from the end of the reasons and from a formal judgment block.
   Conflicting dispositions (a dissent, an appeal and a cross-appeal decided differently), costs-only changes and anything
   unclear are flagged, never guessed.

Only a pair with a strong under-appeal sign and one clear disposition is "certain"; every other pair is flagged. The site
shows only pairs that were read and added to the checked list. The rules were graded against 1,080 pairs, each read in
full on 2026-12-28 with Claude's help while building the list (data/appeal_history/readings_2026-12-28.csv);
scripts/check_appeal_detect.py prints the agreement. The site does not import this module and no model runs at any point.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable

VERSION = "1.0.0"

MONTHS = {m: i + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}
MOIS = {m: i + 1 for i, m in enumerate("janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split())}

FC_CITE = re.compile(r"\b((?:19|20)\d\d)\s+(FC|FCT|CF|CFPI)\s+(\d{1,4})\b")
DOCKET = re.compile(r"\b(IMM|T|ITA|DES)\s*[-–‑]\s*(\d{1,6})\s*[-–‑]\s*(\d{2,4})\b", re.I)
COUNSEL_PAGE = re.compile(
	r"(?:NAMES OF )?COUNSEL AND SOLICITORS OF RECORD|SOLICITORS OF RECORD|AVOCATS INSCRITS AU DOSSIER|AVOCATS ET AVOCATS INSCRITS"
)
# the cover-page line of an appeal from the Federal Court (Trial Division before 2003)
COVER_APPEAL = re.compile(
	r"(?is)\(?\s*(?:ON\s+)?APPEALS?\s+(?:FROM|OF|AGAINST)\b(?P<body>[^)\n]{0,420}?(?:FEDERAL COURT(?!\s+OF\s+APPEAL)|TRIAL DIVISION|"
	r"PROTHONOTARY|JUSTICE|JUDGE|\bJ\.)[^)\n]{0,300})"
	r"|\(?\s*APPEL\s+D(?:'|’|E\s+L(?:'|’))?(?:UN|UNE|U)?\b(?P<fbody>[^)\n]{0,420}?(?:COUR FÉDÉRALE(?!\s+D.APPEL)|PREMIÈRE INSTANCE|JUGE)[^)\n]{0,300})"
)
APPEAL_WORDS = re.compile(r"(?i)\b(?:appeals?|appealed|appel(?:s|ante?s?)?|interjet\w*)\b")
FROM_FC = re.compile(
	r"(?i)federal court(?!\s+of\s+appeal)|trial division|the (?:application|applications|motions?|trial|reviewing|federal court) judge|"
	r"prothonotary|\b(?:Mr\.|Madam|Madame)?\s*Justice\s+[A-Z]|\b[A-Z][a-zA-Z'’-]+\s+J\.(?!A)|cour fédérale(?!\s+d.appel)|"
	r"section de première instance|juge de première instance|protonotaire|\bla juge\b|\ble juge\b"
)


def norm_cite(year: str, court: str, num: str) -> str:
	court = court.upper()
	return f"{year} {'FCT' if court == 'CFPI' else 'FC' if court == 'CF' else court} {int(num)}"


def docket_key(prefix: str, number: str, year: str) -> tuple[str, int, str]:
	return (prefix.upper(), int(number), year[-2:])


def dates_in(text: str) -> set[date]:
	out: set[date] = set()
	for mo, dd, yy in re.findall(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+((?:19|20)\d\d)", text, re.I):
		try:
			out.add(date(int(yy), MONTHS[mo.lower()], int(dd)))
		except ValueError:
			pass
	for dd, mo, yy in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th|er)?\s+(January|February|March|April|May|June|July|August|September|October|November|December|janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s*,?\s+((?:19|20)\d\d)", text, re.I):
		key = mo.lower()
		try:
			out.add(date(int(yy), MONTHS.get(key) or MOIS[key], int(dd)))
		except ValueError:
			pass
	return out


# words too common in case names to tie two decisions together
_COMMON = set(
	"canada minister ministre citizenship immigration attorney general procureur général public safety emergency preparedness "
	"sécurité publique protection civile national revenue revenu limited company corporation canadian her majesty queen right "
	"department agency commission commissioner board tribunal government gouvernement federal fédéral inc ltd ltée llc l.p. "
	"société compagnie the and des les du de la le et of v. c. v c others autres re in matter affaire".split()
)


def party_words(title: str) -> frozenset[str]:
	return frozenset(w for w in re.findall(r"[a-zà-ÿ0-9]{3,}", (title or "").lower()) if w not in _COMMON)


@dataclass(frozen=True)
class FCDecision:
	key: str  # neutral citation, normalised ("2006 FC 16")
	decided: date
	dockets: tuple[tuple[str, int, str], ...] = ()
	parties: frozenset[str] = frozenset()


@dataclass
class Index:
	"""Federal Court decisions by citation and by file number."""

	by_cite: dict[str, FCDecision] = field(default_factory=dict)
	by_docket: dict[tuple[str, int, str], list[FCDecision]] = field(default_factory=dict)

	def add(self, citation: str, decided: date, header_text: str = "", title: str = "") -> None:
		m = FC_CITE.search(citation or "")
		if not m:
			return
		dockets = tuple(sorted({docket_key(*d) for d in DOCKET.findall(header_text or "")}))
		item = FCDecision(norm_cite(*m.groups()), decided, dockets, party_words(title))
		self.by_cite[item.key] = item
		for d in dockets:
			self.by_docket.setdefault(d, []).append(item)


def body_of(text: str) -> tuple[str, str]:
	"""(reasons, cover page). The cover page is the counsel page at the end, where the "appeal from" line usually sits."""
	start = text.find("Decision Content")
	body = text[start + len("Decision Content"):] if start >= 0 else text
	half = len(body) // 2
	m = COUNSEL_PAGE.search(body, half)
	if m:
		return body[: m.start()], body[m.start():]
	return body, ""


@dataclass
class UnderAppeal:
	key: str
	strength: str  # "cover" (cover page names it), "opening" (the opening says so), "weak"
	signs: list[str]


def under_appeal(fca_text: str, fca_date: date, index: Index, fca_title: str = "") -> list[UnderAppeal]:
	"""Federal Court decisions the appeal decision says it rules on, strongest first. With the appeal decision's title, a
	candidate that shares no party name with it is only a weak match (a misprinted citation points at an unrelated case)."""
	reasons, cover = body_of(fca_text)
	found: dict[str, UnderAppeal] = {}

	def note(item: FCDecision, strength: str, sign: str) -> None:
		if item.decided > fca_date or (fca_date - item.decided).days > 2500:
			return
		rank = {"cover": 3, "opening": 2, "weak": 1}
		cur = found.get(item.key)
		if cur is None:
			found[item.key] = UnderAppeal(item.key, strength, [sign])
		else:
			cur.signs.append(sign)
			if rank[strength] > rank[cur.strength]:
				cur.strength = strength

	def from_window(window: str, strength: str, label: str) -> None:
		ds = dates_in(window)
		for y, c, n in FC_CITE.findall(window):
			item = index.by_cite.get(norm_cite(y, c, n))
			if item:
				note(item, strength, f"{label}:cite")
		for d in DOCKET.findall(window):
			for item in index.by_docket.get(docket_key(*d), ()):
				if item.decided in ds:
					note(item, strength, f"{label}:docket+date")
				else:
					note(item, "weak", f"{label}:docket")

	cover_dates: set[date] = set()
	for m in COVER_APPEAL.finditer(cover):
		cover_dates |= dates_in(m.group(0))
		from_window(m.group(0), "cover", "cover")
	# the opening: the sentences of the first few numbered paragraphs that speak of the appeal and the court below
	p1 = reasons.find("[1]")
	opening = reasons[p1 if p1 >= 0 else 0:][:4000]
	for sentence in _sentences(opening):
		if APPEAL_WORDS.search(sentence) and FROM_FC.search(sentence) and not re.search(r"(?i)\bearlier\b|\bprevious(?:ly)?\b|\bprior\b|\bfirst\s+(?:decision|judgment|appeal)\b", sentence):
			from_window(sentence, "opening", "opening")
	mine = party_words(fca_title)
	if mine:
		for key, u in found.items():
			if u.strength != "weak" and not (index.by_cite[key].parties & mine):
				u.strength = "weak"
				u.signs.append("no-shared-party")
	# a cover line that gives the date of the judgment under appeal rules out a candidate with another date
	if cover_dates:
		for key, u in list(found.items()):
			item = index.by_cite[key]
			if item.decided not in cover_dates and u.strength != "weak":
				u.strength = "weak"
				u.signs.append("cover-date-differs")
	# the formal judgment block some decisions print before the reasons
	head = reasons[: p1 if p1 > 0 else 1500][:3000]
	for m in APPEAL_WORDS.finditer(head):
		window = head[max(0, m.start() - 200): m.start() + 400]
		if FROM_FC.search(window):
			from_window(window, "opening", "header")
	order = {"cover": 0, "opening": 1, "weak": 2}
	return sorted(found.values(), key=lambda u: (order[u.strength], u.key))


# ---------- what the appeal court did ----------

_BE = r"(?:is|are|was|were|will\s+be|would\s+be|should\s+be|shall\s+be|must\s+be|ought\s+to\s+be|be|is\s+hereby|are\s+hereby|accordingly|therefore|hereby)?\s*(?:accordingly\s+|therefore\s+|hereby\s+)?"
ALLOW = re.compile(
	r"(?i)\b(?:(?:the|this|these|both|each|main|principal|present)\s+)?(?:appeals?)(?!\s+(?:Division|Board|Tribunal|Court|Panel))\s+" + _BE + r"(?:allowed|granted)"
	r"|\b(?:would|will|shall|should|must|do|therefore|accordingly)\s+(?:therefore\s+|accordingly\s+)?allow\s+(?:the|this|these|both|each)\s+(?:appeals?\b(?!\s+(?:Division|Board|Tribunal|Panel))|appeal\s+in\s+each)"
	r"|\ballow(?:ing)?\s+the\s+appeals?\b(?!\s+(?:Division|Board|Tribunal|Panel))"
	r"|\bappel(?:s)?\s+(?:est|sont|soit|soient|sera|seront|devrait\s+être|doit\s+être|serait)\s+accueilli"
	r"|\baccueillerais\s+l.appel|\baccueille\s+l.appel"
)
DISMISS = re.compile(
	r"(?i)\b(?:(?:the|this|these|both|each|main|principal|present)\s+)?(?:appeals?)(?!\s+(?:Division|Board|Tribunal|Court|Panel))\s+" + _BE + r"(?:dismissed|quashed|rejected)"
	r"|\b(?:would|will|shall|should|must|do|therefore|accordingly)\s+(?:therefore\s+|accordingly\s+)?dismiss\s+(?:the|this|these|both|each)\s+appeals?\b(?!\s+(?:Division|Board|Tribunal|Panel))"
	r"|\bdismiss(?:ing)?\s+the\s+appeals?\b(?!\s+(?:Division|Board|Tribunal|Panel))"
	r"|\bappel(?:s)?\s+(?:est|sont|soit|soient|sera|seront|devrait\s+être|doit\s+être|serait)\s+rejeté"
	r"|\brejetterais\s+l.appel|\brejette\s+l.appel"
)
CROSS = re.compile(r"(?i)cross[- ]appeals?|appel\s+incident")
IN_PART = re.compile(
	r"(?i)\ballowed\s+in\s+part|\ballow\s+(?:the|this)\s+appeals?\s+in\s+part|\bin\s+part\b[^.]{0,40}\ballowed|\bpartially\s+allowed|"
	r"\bonly\s+(?:to\s+the\s+extent|insofar|in\s+so\s+far|with\s+respect\s+to|as\s+to|in\s+respect\s+of)|\bto\s+the\s+(?:limited\s+)?extent\s+(?:that|of)|"
	r"\bin\s+part\b|accueilli\s+en\s+partie|en\s+partie|partiellement"
)
COSTS_ONLY = re.compile(
	r"(?i)(?:allowed|granted|allow\s+the\s+appeal)[^.]{0,80}\b(?:only|solely|for\s+the\s+(?:sole|limited)\s+purpose)\b[^.]{0,80}\bcosts?\b"
	r"|\bonly\s+(?:on|as\s+to|with\s+respect\s+to|in\s+respect\s+of)\s+(?:the\s+(?:issue|question|matter)\s+of\s+)?costs\b"
	r"|\bappeal\s+as\s+to\s+costs\b|\bcosts\s+only\b|\bcosts\s+order\b[^.]{0,60}\bvaried\b|uniquement\s+quant\s+aux\s+dépens"
)
SET_ASIDE = re.compile(r"(?i)\bset\s+aside\b|\breverse[ds]?\b|\bquash(?:ed)?\b|\bannul\w*|\binfirm\w*|rendering\s+the\s+judgment|making\s+the\s+order\s+that")
DISSENT = re.compile(r"(?i)\bdissent(?:ing)?\b|\bmotifs\s+dissidents\b")


@dataclass
class Disposition:
	result: str  # overturned | partly | costs_only | upheld | unclear
	reason: str
	sentence: str = ""


def _sentences(text: str) -> list[str]:
	text = re.sub(r"\s+", " ", text)
	return [s.strip() for s in re.split(r"(?<=[.;:])\s+(?=[A-Z\[(“\"«])|\s(?=\[\d{1,3}\]\s)", text) if s.strip()]


CROSS_ALLOWED = re.compile(r"(?i)\ballow(?:ing)?\s+the\s+cross[- ]appeals?|cross[- ]appeals?\s+" + _BE + r"(?:allowed|granted)|appel\s+incident\s+(?:est|soit|sera)\s+accueilli")
REST_DISMISSED = re.compile(r"(?i)in\s+all\s+other\s+respects|otherwise\s+dismiss|\bexcept\s+(?:for|on|as|that|in)\b|dismissed,?\s+except|à\s+tous\s+autres\s+égards")
SKIP = re.compile(
	r"(?i)no\s+reason\s+to|\bnot\s+(?:be\s+)?(?:allow|dismiss)|\bcannot\b|would\s+not\b|\bmay\b[^.]{0,80}\b(?:allow|dismiss)|\(a\)|"
	r"pending\s+(?:the\s+)?appeal|court\s+of\s+appeal\s+(?:allowed|dismissed)|this\s+court\s+(?:allowed|dismissed)|\b(?:was|were|had\s+been|had)\s+(?:allowed|dismissed)|"
	r"leave\s+to\s+appeal|extension\s+of\s+time|\bin\s+the\s+event\b|\bif\s+(?:the|this)\s+appeal|\b(?:invited|asks?|asked|urges?|urged|seeks?|sought|submits?|submitted|argues?|argued|requests?|requested|wants?)\b[^.]{0,60}\b(?:allow|dismiss)|motion\s+(?:is|be|will\s+be|should\s+be)\s+(?:allowed|granted|dismissed)"
)
LIMITED = re.compile(r"(?i)\bfor\s+the\s+(?:sole|limited|only)\s+purpose|\bsolely\b|\bonly\s+to\b|\bonly\s+for\b|\buniquement\b")
SIGNATURE = re.compile(r"[“\"]([^”\"\n]{3,60})[”\"]\s*\n?\s*(?:J\.A\.|C\.J\.|JA\b|J\.C\.A\.|j\.c\.a\.|Chief Justice|Juge en chef)")
MAJORITY_AUTHOR = re.compile(r"(?i)REASONS FOR (?:JUDGMENT|ORDER) (?:OF THE COURT )?BY\s*:?\s*([A-ZÀ-Ý][A-Za-zÀ-ÿ'’.-]+(?:\s+[A-ZÀ-Ý][A-Za-zÀ-ÿ'’.-]+)*)")


def _decisive(part: str) -> list[tuple[str, bool, bool]]:
	out = []
	for s in _sentences(part):
		if SKIP.search(s):
			continue
		a, d = bool(ALLOW.search(s)), bool(DISMISS.search(s))
		c = bool(CROSS_ALLOWED.search(s))
		if a or d or c:
			out.append((s, a, d))
	return out


def _majority_end(reasons: str) -> tuple[int, str]:
	"""Where the reasons whose result counts end. With dissenting reasons, the end of the reasons by the author named after
	"REASONS FOR JUDGMENT BY"; without, the end of the text. (-1, why) when it cannot be told."""
	header = reasons[:3000]
	if not DISSENT.search(header):
		return len(reasons), ""
	m = MAJORITY_AUTHOR.search(header)
	if not m:
		return -1, "dissenting reasons, majority author not named"
	surname = re.sub(r"[^A-Za-zÀ-ÿ'’-]", " ", m.group(1)).split()
	surname = [w for w in surname if w.upper() not in {"J", "JA", "C", "CJ"}]
	if not surname:
		return -1, "dissenting reasons, majority author not named"
	last = surname[-1].lower()
	for sig in SIGNATURE.finditer(reasons):
		if last in sig.group(1).lower():
			return sig.start(), ""
	return -1, "dissenting reasons, majority signature not found"


def disposition(fca_text: str) -> Disposition:
	reasons, _cover = body_of(fca_text)
	p1 = reasons.find("[1]")
	head = reasons[: p1 if p1 > 0 else 0][:3000]
	end, why = _majority_end(reasons)
	if end < 0:
		return Disposition("unclear", why)
	tail = reasons[max(0, end - 3500): end]
	hits = _decisive(head) + _decisive(tail)
	if not hits:
		return Disposition("unclear", "no disposition sentence")
	cross_allowed = any(CROSS_ALLOWED.search(h[0]) for h in hits)
	main = [h for h in hits if not CROSS.search(h[0]) or (h[1] or h[2]) and re.search(r"(?i)\bthe\s+appeals?\b(?!\s*,?\s*cross)", h[0])]
	if not main:
		return Disposition("unclear", "only a cross-appeal disposition", hits[-1][0])
	allows = [h for h in main if h[1] and not h[2]]
	dismisses = [h for h in main if h[2] and not h[1]]
	mixed = [h for h in main if h[1] and h[2]]
	if mixed or (allows and dismisses):
		return Disposition("unclear", "both allowed and dismissed (several appeals or a quoted ruling)", (mixed or allows)[-1][0])
	if dismisses:
		sentence = dismisses[-1][0]
		if cross_allowed:
			return Disposition("partly", "appeal dismissed, cross-appeal allowed", sentence)
		if REST_DISMISSED.search(" ".join(h[0] for h in dismisses)):
			return Disposition("partly", "appeal dismissed except in part", sentence)
		return Disposition("upheld", "appeal dismissed", sentence)
	sentence = allows[-1][0]
	window = " ".join(h[0] for h in allows)
	if COSTS_ONLY.search(window):
		return Disposition("costs_only", "allowed only as to costs", sentence)
	if LIMITED.search(window):
		return Disposition("unclear", "allowed for a limited purpose", sentence)
	if IN_PART.search(window) or REST_DISMISSED.search(window):
		return Disposition("partly", "allowed in part", sentence)
	if cross_allowed:
		return Disposition("unclear", "appeal and cross-appeal both allowed", sentence)
	return Disposition("overturned", "appeal allowed", sentence)


@dataclass
class Finding:
	fc_key: str
	result: str  # overturned | partly | costs_only | upheld | unclear
	certain: bool
	under_appeal: str
	reason: str
	sentence: str


def detect(fca_text: str, fca_date: date, index: Index, fca_title: str = "") -> list[Finding]:
	"""Each Federal Court decision this appeal decision rules on, with what happened to it."""
	found = under_appeal(fca_text, fca_date, index, fca_title)
	if not found:
		return []
	disp = disposition(fca_text)
	strong = [u for u in found if u.strength in ("cover", "opening")]
	out = []
	for u in found:
		certain = (
			u.strength in ("cover", "opening")
			and len(strong) == 1
			and disp.result in ("overturned", "partly", "upheld", "costs_only")
		)
		out.append(Finding(u.key, disp.result, certain, u.strength, disp.reason + "; " + ",".join(u.signs), disp.sentence))
	return out


def build_index(rows: Iterable[tuple[str, date, str, str]]) -> Index:
	"""rows: (citation, decided, opening text of the decision where its file number is printed, title)."""
	index = Index()
	for citation, decided, head, title in rows:
		index.add(citation, decided, head, title)
	return index
