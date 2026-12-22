"""Whole-token identity matches shared by case search and analytics SQL.

Identity queries use match hierarchy; non-identity topic scores are untouched.
SQL fragments contain only fixed expressions; all query values are bound parameters.
"""

from __future__ import annotations

import re
from typing import Any


CAPTION_SEPARATOR = r" (v|vs|versus) "
BETWEEN_SEPARATOR = r" (and|applicant|applicants|respondent|respondents) "


def normalized_tokens(value: Any) -> str:
	return " ".join(re.findall(r"[^\W_]+", str(value or "").lower()))


def citation_query(query: str) -> str:
	normalized = _citation_tokens(query)
	# Neutral or reported citation, not a topic/year-only query.
	return normalized if re.fullmatch(r"[12][0-9]{3} (?:[0-9]+ )?[a-z]+ [0-9]+", normalized) else ""


def _citation_tokens(value: Any) -> str:
	return re.sub(r"(?<!\S)s c r(?!\S)", "scr", normalized_tokens(value))


def _contains_tokens(value: Any, query: str) -> bool:
	return bool(query) and f" {query} " in f" {normalized_tokens(value)} "


def _caption_parties(value: Any) -> list[str]:
	caption = normalized_tokens(value)
	return re.split(CAPTION_SEPARATOR, caption)[::2] if re.search(CAPTION_SEPARATOR, caption) else []


def identity_tier(case: Any, query: str) -> int:
	citation = citation_query(query)
	if citation and any(
		f" {citation} " in f" {_citation_tokens(getattr(case, field, None))} "
		for field in ("citation", "secondary_citation")
	):
		return 2
	tokens = normalized_tokens(query)
	metadata = getattr(case, "metadata_json", None)
	metadata = metadata if isinstance(metadata, dict) else {}
	reader = metadata.get("reader_extracted")
	reader = reader if isinstance(reader, dict) else {}
	parties = _caption_parties(getattr(case, "title", None)) + _caption_parties(reader.get("style of cause"))
	between = normalized_tokens(reader.get("between"))
	if between:
		parties += re.split(BETWEEN_SEPARATOR, f" {between} ")[::2]
	return 1 if any(_contains_tokens(party, tokens) for party in parties) else 0


def match_details(case: Any, query: str, mode: str) -> tuple[str, int]:
	"""Calculate label and hierarchy once (4 citation, 3 party, 2 title, 1 body)."""
	tier = identity_tier(case, query)
	if tier:
		return ("Citation", 4) if tier == 2 else ("Party name", 3)
	tokens = normalized_tokens(query)
	if tokens and tokens in normalized_tokens(getattr(case, "title", None)):
		return "Title", 2
	if tokens and any(tokens in normalized_tokens(getattr(case, field, None)) for field in ("full_text", "summary")):
		return "Full text", 1
	return ("Semantic" if mode in {"semantic", "hybrid"} else "Metadata"), 0


def matched_on(case: Any, query: str, mode: str) -> str:
	return match_details(case, query, mode)[0]


def _normalized_sql(expression: str) -> str:
	# Bind the POSIX regex so text() cannot mistake its colon for a bind name.
	return f"TRIM(REGEXP_REPLACE(LOWER(COALESCE({expression}, '')), :match_normalization, ' ', 'g'))"


def _longest_token(query: str) -> str:
	"""The longest word of the query ("" for none). Words are runs of letters/digits, so each one appears
	unchanged in any text whose normalized form contains the query."""
	return max(normalized_tokens(query).split(), key=len, default="")


READER_JSON = "c.metadata_json->'reader_extracted'"


def identity_sql(query: str, reader: str = READER_JSON) -> tuple[str, str, dict[str, str]]:
	"""Return identical citation/party predicates for filtering, ranking and labels.

	`reader` is the SQL expression for the decision's extracted-metadata object. A search that ranks many rows
	passes a value read once per row (a LATERAL column), because every `c.metadata_json->...` read decompresses
	the stored JSON again."""
	params = {
		"match_tokens": normalized_tokens(query),
		"match_citation": citation_query(query),
		"match_normalization": "[^[:alnum:]]+",
		"match_guard": f"%{_longest_token(query)}%",
	}
	citation_fields = [
		f"REGEXP_REPLACE({_normalized_sql(f'c.{field}')}, '(^| )s c r( |$)', '\\1scr\\2', 'g')"
		for field in ("citation", "secondary_citation")
	]
	citation = "(:match_citation <> '' AND (" + " OR ".join(
		f"POSITION(' ' || :match_citation || ' ' IN ' ' || {field} || ' ') > 0" for field in citation_fields
	) + "))"
	captions = [_normalized_sql(expression) for expression in (
		"c.title", f"{reader}->>'style of cause'",
	)]
	party_checks = [
		f"({caption} ~ '{CAPTION_SEPARATOR}' AND EXISTS "
		f"(SELECT 1 FROM REGEXP_SPLIT_TO_TABLE({caption}, '{CAPTION_SEPARATOR}') AS party(name) "
		"WHERE POSITION(' ' || :match_tokens || ' ' IN ' ' || party.name || ' ') > 0))"
		for caption in captions
	]
	between = _normalized_sql(f"{reader}->>'between'")
	party_checks.append(
		f"EXISTS (SELECT 1 FROM REGEXP_SPLIT_TO_TABLE(' ' || {between} || ' ', '{BETWEEN_SEPARATOR}') AS party(name) "
		"WHERE POSITION(' ' || :match_tokens || ' ' IN ' ' || TRIM(party.name) || ' ') > 0)"
	)
	# Cheap necessary condition, checked first: a whole-token party match needs the query's longest word to appear
	# in the title, style of cause or "between" text. Rows without it skip the costly regex split, with the same result.
	guard = "(" + " OR ".join(
		f"LOWER(COALESCE({expression}, '')) LIKE :match_guard"
		for expression in ("c.title", f"{reader}->>'style of cause'", f"{reader}->>'between'")
	) + ")"
	party = f"(:match_tokens <> '' AND {guard} AND (" + " OR ".join(party_checks) + "))"
	return citation, party, params


ACCENTED = "àâäãçéèêëìîïñòôöõùûüÿ"
UNACCENTED = "aaaaceeeeiiinoooouuuy"
FOLDED_TITLE_SQL = f"translate(lower(c.title), '{ACCENTED}', '{UNACCENTED}')"
YEAR_HINT = re.compile(r"^(?P<text>.*\S)\s+\[?(?P<year>1[89][0-9]{2}|20[0-9]{2})\]?$")
CAPTION_WORD = re.compile(r"\b(?:v|vs|versus|c)\b\.?", re.IGNORECASE)


def split_year_hint(query: str) -> tuple[str, str]:
	"""("Baker v Canada", "1999") for the case name "Baker v Canada 1999"; (query, "") for anything else.

	Only a caption (two parties joined by v / vs / c) followed by a year counts, so "2019 SCC 65" and a sentence such
	as "standard of review 2019" keep their meaning. The caller tells the user the year was used as a filter."""
	match = YEAR_HINT.match(" ".join(str(query or "").split()))
	if not match or not CAPTION_WORD.search(match["text"]):
		return query, ""
	if citation_query(match["text"]) or re.search(r"\b(?:scc|fca?|fct|cf|caf|sc|scr|rcs|rpd|rad)\b", match["text"], re.I):
		return query, ""
	return match["text"], match["year"]


_SECTION_NUMBER = r"(\d+(?:\.\d+)*(?:\s*\([0-9A-Za-z.]+\))*)(?![\w.])"
_LAW_SECTION = re.compile(r"\b(?:ss?|sections?|subsections?|paragraphs?|paras?|rules?|r|articles?|arts?|regs?)\b\.?\s*" + _SECTION_NUMBER, re.I)
_BARE_SECTION = re.compile(r"(?<![\w.])(?!(?:18|19|20)\d\d\b)" + _SECTION_NUMBER)


def split_law(value: str) -> tuple[str, str]:
	"""("IRPA", "25(1)") for "IRPA s. 25(1)", "s 25(1) of the IRPA" or "irpa 25(1)"; ("Citizenship Act", "") for a law alone."""
	text = " ".join(str(value or "").split())
	match = _LAW_SECTION.search(text) or _BARE_SECTION.search(text)
	if not match:
		return text.strip(" ,.;"), ""
	name = f"{text[:match.start()]} {text[match.end():]}"
	name = re.sub(r"^(?:\W|\b(?:of|the|under|in)\b)+|(?:\W|\b(?:of|the|under|in)\b)+$", "", name, flags=re.I)
	return " ".join(name.split()), re.sub(r"\s+", "", match[1]).lower()


def loose_title_pattern(query: str) -> str:
	"""%baker%v%canada% for "Baker v Canada": words in order, so the "v." of a caption still matches.

	Needs two words of three or more letters (short words alone would match nearly every title); "" otherwise."""
	tokens = re.findall(r"[^\W_]+", str(query or "").lower())
	if sum(1 for token in tokens if len(token) >= 3) < 2:
		return ""
	return "%" + "%".join(tokens) + "%"


_FRENCH_CITATION_RE = re.compile(r"^\s*(?P<year>\[?[12][0-9]{3}\]?)\s+(?:(?P<vol>[0-9]+)\s+)?(?P<court>CSC|CAF|CF|RCS|RCF|RCC)\s+(?P<num>[0-9]+)\s*$", re.IGNORECASE)
_FRENCH_REPORTER = {"csc": "SCC", "caf": "FCA", "cf": "FC", "rcs": "SCR", "rcf": "FCR", "rcc": "SCC"}


def english_citation(query: str) -> str:
	"""A French citation typed as printed in a French decision ("2024 CSC 25", "[1994] 3 RCS 310") in the English form the
	library stores ("2024 SCC 25", "[1994] 3 SCR 310"). Anything else is returned unchanged."""
	match = _FRENCH_CITATION_RE.match(str(query or ""))
	if not match:
		return query
	volume = f" {match.group('vol')}" if match.group("vol") else ""
	return f"{match.group('year')}{volume} {_FRENCH_REPORTER[match.group('court').lower()]} {match.group('num')}"


_LOOSE_CITATION_RE = re.compile(
	r"^\s*[\[(]?(?P<year>[12][0-9]{3})[\])]?[\s,]*(?:(?P<vol>[0-9]{1,2})\s*)?"
	r"(?P<court>S\.?\s?C\.?\s?C|S\.?\s?C\.?\s?R|F\.?\s?C\.?\s?A|F\.?\s?C\.?\s?T|F\.?\s?C|C\.?\s?S\.?\s?C|C\.?\s?A\.?\s?F|C\.?\s?F)\.?\s*(?P<num>[0-9]{1,4})\s*$",
	re.IGNORECASE,
)


def tidy_citation(query: str) -> str:
	"""A citation typed loosely ("2019scc65", "2019 S.C.C. 65", "1999 2scr817") with the usual spacing ("2019 SCC 65",
	"[1999] 2 SCR 817"). Anything that is not only a citation is returned unchanged."""
	match = _LOOSE_CITATION_RE.match(str(query or ""))
	if not match:
		return query
	court = re.sub(r"[^A-Za-z]", "", match["court"]).upper()
	if court == "SCR":
		return f"[{match['year']}] {match['vol']} SCR {match['num']}" if match["vol"] else f"[{match['year']}] SCR {match['num']}"
	return query if match["vol"] else f"{match['year']} {court} {match['num']}"


_NEUTRAL_RE = re.compile(r"^(?P<year>[12][0-9]{3}) (?P<court>FC|FCA|FCT|SCC) (?P<num>[0-9]+)$")
_FRENCH_NEUTRAL = {"FC": "CF", "FCA": "CAF", "FCT": "CFPI", "SCC": "CSC"}


def stored_french_citation(query: str) -> str:
	"""The French form ("2022 CF 1326") of an English neutral citation, or "": a few hundred decisions are stored under it."""
	match = _NEUTRAL_RE.match(str(query or ""))
	return f"{match['year']} {_FRENCH_NEUTRAL[match['court']]} {match['num']}" if match else ""


_DOCKET_RE = re.compile(r"^\s*(?:(?:court\s+)?file\s+(?:no\.?|number)?\s*|docket\s+)?(?P<kind>IMM|DES|ITA|T|A)\s*[-\u2010-\u2015 ]?\s*(?P<num>[0-9]{1,5})\s*[-\u2010-\u2015/ ]\s*(?:19|20)?(?P<year>[0-9]{2})\s*$", re.IGNORECASE)


def docket_query(query: str) -> str:
	"""A Federal Court or Court of Appeal file number as the decisions print it ("IMM-3433-17"), or ""."""
	match = _DOCKET_RE.match(str(query or ""))
	return f"{match['kind'].upper()}-{int(match['num'])}-{match['year']}" if match else ""


def content_words(query: str) -> list[str]:
	"""Distinct words of three or more letters that are not filler, in the order typed."""
	words = [word for word in re.findall(r"[^\W_]+", str(query or "").lower()) if len(word) >= 3 and word not in SENTENCE_STOPWORDS]
	return list(dict.fromkeys(words))


_LETTERS = "abcdefghijklmnopqrstuvwxyz"


def _one_slip(word: str) -> set[str]:
	"""Every spelling one typing slip away: a letter missing, extra, wrong, or two neighbours swapped."""
	cuts = [(word[:index], word[index:]) for index in range(len(word) + 1)]
	return (
		{left + right[1:] for left, right in cuts if right}
		| {left + right[1] + right[0] + right[2:] for left, right in cuts if len(right) > 1}
		| {left + letter + right[1:] for left, right in cuts if right for letter in _LETTERS}
		| {left + letter + right for left, right in cuts for letter in _LETTERS}
	) - {word}


def nearest_name(query: str, names: dict[str, int]) -> str:
	"""The query with each word that is in no case name replaced by the case-name word one slip away, or "".

	`names` maps the accent-folded words of the library's case names to how many names hold them. Words of eight or more
	letters may be two slips away. "" when nothing needs correcting or any word has no close name, so ordinary words are
	never swapped one by one into a different search."""
	words = [fold_accents(word) for word in re.findall(r"[^\W_]+", str(query or ""))]
	if not words or len(words) > 6:
		return ""
	fixed, changed = [], False
	for word in words:
		if word in names or len(word) < 4 or not word.isalpha() or word in SENTENCE_STOPWORDS:
			fixed.append(word)
			continue
		slips = _one_slip(word)
		close = [other for other in slips if other in names]
		if not close and len(word) >= 8:
			close = [other for slip in slips for other in _one_slip(slip) if other in names]
		if not close:
			return ""
		fixed.append(max(set(close), key=lambda other: (names[other], other)))
		changed = True
	return " ".join(fixed) if changed else ""


def fold_accents(value: str) -> str:
	return str(value or "").lower().translate(str.maketrans(ACCENTED, UNACCENTED))


def matched_on_sql(query: str, *, search_full_text: bool) -> tuple[str, dict[str, str]]:
	citation, party, params = identity_sql(query)
	params["match_like"] = f"%{' '.join(query.split())}%"
	label = f"CASE WHEN {citation} THEN 'Citation' WHEN {party} THEN 'Party name' "
	# Title/body labels use precisely the legacy ranking predicates (including
	# substring matches); only identity matches require whole-token boundaries.
	label += "WHEN :match_tokens <> '' AND c.title ILIKE :match_like THEN 'Title' "
	if search_full_text:
		label += "WHEN :match_tokens <> '' AND (c.full_text ILIKE :match_like OR c.summary ILIKE :match_like) THEN 'Full text' "
	return label + "ELSE 'Metadata' END", params


# Plain-language (sentence) queries: match cases that contain most of the content words, not only the exact phrase.
SENTENCE_STOPWORDS = frozenset(
	"a an the of to in is was were are be been being for on and or my me i he she it they them his her their "
	"its that this these those by with as at from not did do does done if because after before when who which "
	"whom what where why how into than then so out up has have had would could should can may might about over "
	"under against between through during without within also but any all some no our we you your us".split()
)
SENTENCE_MIN_WORDS = 3
SENTENCE_MAX_WORDS = 6


def sentence_words(query: str, min_words: int = SENTENCE_MIN_WORDS) -> list[str]:
	"""Distinct content words of a plain-language query, longest first; [] unless it reads like a sentence."""
	seen = content_words(query)
	if len(seen) < min_words:
		return []
	return sorted(seen, key=lambda value: (-len(value), seen.index(value)))[:SENTENCE_MAX_WORDS]


def sentence_hits_sql(query: str, *, search_full_text: bool) -> tuple[str, str, dict[str, str]]:
	"""Return (hit_count_sql, filter_sql, params) for most-of-the-words matching, or empty strings.

	Needs at least 60% of the content words (min 2) in the title, citation and, when body search is on, the
	summary and full text. Values are bound parameters; no schema or index change.
	"""
	words = sentence_words(query)
	if not words:
		return "", "", {}
	columns = ["c.title", "c.citation"] + (["c.summary", "c.full_text"] if search_full_text else [])
	params: dict[str, str] = {}
	parts = []
	for index, word in enumerate(words):
		name = f"sentence_word_{index}"
		params[name] = f"%{word}%"
		clause = " OR ".join(f"COALESCE({column}, '') ILIKE :{name}" for column in columns)
		parts.append(f"(CASE WHEN {clause} THEN 1 ELSE 0 END)")
	hits = "(" + " + ".join(parts) + ")"
	needed = max(2, -(-len(words) * 3 // 5))
	return hits, f"{hits} >= {needed}", params
