"""What may leave the computer for one reference: a short data point, never the sentence around it.

Pure Python, used by the in-browser engine and imported by the tests, so the rule is written once.

A match from the server's extractor can carry words from the sentence before it (a party name is whatever capitalised
words stand before "v."), so a full case reference is cut down before it is sent:
  - if it holds a neutral or SCR citation, only that citation is sent (the library lookup finds the case by it);
  - otherwise only the party names around "v.", at most 6 words each side, capitalised words and name connectors only.
Short forms ("Vavilov, supra") and statute references are already short; they are capped at 8 words.
"""

import re

CONNECTORS = {"of", "the", "and", "de", "du", "des", "la", "le", "les", "for", "in", "&", "v", "v.", "vs", "vs.", "c", "c.", "et"}
LONG_FORMS = {"case", "case_name"}
V_RE = re.compile(r"\s+(?:v\.?|vs\.?|c\.?)\s+", re.IGNORECASE)
ID_RE = re.compile(r"\b\d{4}\s+(?:SCC|FCA|FC|FCT|CAF|CF|CSC)\s+\d{1,4}\b|\[\d{4}\]\s+\d+\s+S\.?C\.?R\.?\s+\d+", re.IGNORECASE)
MAX_CHARS = 300


def _name_word(word):
	bare = word.strip("(),;:")
	return bool(bare) and (bare[0].isupper() or bare.lower() in CONNECTORS or bare.startswith(("(", "&")))


def _party_run(words, from_end):
	"""Up to 6 words of a party name, walking away from the "v." and stopping at the first word that is not part of a name."""
	run = []
	for word in (reversed(words) if from_end else words):
		if len(run) >= 6 or not _name_word(word):
			break
		run.append(word)
	return list(reversed(run)) if from_end else run


def name_only(text):
	text = " ".join((text or "").split())
	text = re.split(r",\s*(?:at\s+)?paras?\b", text, maxsplit=1, flags=re.IGNORECASE)[0]
	parts = V_RE.split(text, maxsplit=1)
	if len(parts) != 2:
		return " ".join(text.split()[-6:])
	left = _party_run(parts[0].split(), True)
	right = _party_run(parts[1].split(), False)
	return " ".join(left + ["v."] + right)


def identifiers(text):
	return [" ".join(found.upper().split()) for found in ID_RE.findall(text or "")]


def _bare(word):
	return word.strip("(),;:.").lower()


def _tail(text, n=8):
	return " ".join((text or "").split()[-n:])


def sent_ref(kind, citation_text, normalized):
	"""``(text, normalized)`` to send for one reference."""
	if kind in LONG_FORMS:
		ids = identifiers(citation_text) or identifiers(normalized)
		cleaned = " ".join(dict.fromkeys(ids)) if ids else name_only(normalized or citation_text)
		return cleaned[:MAX_CHARS], cleaned[:MAX_CHARS]
	if kind in {"neutral", "statute"} or kind.startswith("statute"):
		return _tail(citation_text, 12)[:MAX_CHARS], _tail(normalized, 24)[:MAX_CHARS]
	# Short forms ("Vavilov, supra"). Their normalized form is the anchor's full text, which can hold outside words, so only its
	# citation (or cleaned name) is sent. The short name itself is sent only when it is made of words of that cleaned anchor name:
	# the extractor can also flag a repeated capitalised word, and an arbitrary word of the draft must not go out as a "name".
	ids = identifiers(normalized)
	anchor = name_only(normalized)
	known = {_bare(w) for w in anchor.split()}
	head = re.split(r",|\s+(?:supra|above|ibid|at)\b", citation_text, maxsplit=1, flags=re.IGNORECASE)[0].split()
	text = _tail(citation_text) if head and all(_bare(w) in known for w in head) else ""
	return text[:MAX_CHARS], (" ".join(dict.fromkeys(ids)) if ids else anchor)[:MAX_CHARS]
