"""Runs inside the browser (Pyodide). Reads one document with the server's own Live Analysis code, unchanged.

The server builds the reader view in ``backend.live_reader.build_live_reader_payload``. Here that same function runs on
the user's own computer. The only parts replaced are the ones that need the library (a database the browser does not
have): they are answered from a short "skeleton" lookup the page sends to the server, so the server learns which
cases and statutes are named, never the document.

Steps (called from the worker):
  skeleton(paragraphs, filename, pages)  -> the short data points to look up
  build(answers, pins)                   -> the reader payload; says which pinpoint paragraphs it still needs
"""

import json
import sys
import types
from types import SimpleNamespace


class _Stub:
	def __getattr__(self, name):
		return _Stub()

	def __call__(self, *args, **kwargs):
		return _Stub()


def _module(name, **attrs):
	m = types.ModuleType(name)
	m.__getattr__ = lambda attr: _Stub()
	for k, v in attrs.items():
		setattr(m, k, v)
	sys.modules[name] = m
	return m


# Third-party and database imports the browser run never calls into.
for _name in ("sqlalchemy", "sqlalchemy.orm", "docx", "pypdf", "requests", "numpy", "backend.database"):
	_module(_name)
_module("backend.paragraph_cited_by_db", load_pinpoint_cited_by=lambda *a, **k: {})
_module("backend.position_tags", live_positions=lambda *a, **k: [])  # experimental paragraph-role labels: not in the browser yet
_pkg = types.ModuleType("fc_ingest")
_pkg.__path__ = ["/app/fc_ingest"]
sys.modules["fc_ingest"] = _pkg

import backend.live_analysis as live_analysis  # noqa: E402
import backend.live_reader as live_reader  # noqa: E402
from backend.citations import (  # noqa: E402
	RawCitationMatch,
	ResolvedLegislationReference,
	extract_case_citation_matches,
	extract_statute_reference_matches,
	parse_legislation_citation,
)
from backend.live_analysis import LiveParagraph  # noqa: E402

import skeleton as sk_rules  # noqa: E402  (what may leave the computer, one rule file)

STATE = {}


def sent_ref(m):
	text, normalized = sk_rules.sent_ref(m.kind, m.citation_text, m.normalized_citation)
	return {"kind": m.kind, "text": text, "normalized": normalized}


def case_key(m):
	return f"{m.kind}|{sent_ref(m)['text']}|{sent_ref(m)['normalized']}"


statute_key = case_key


def _paragraphs(raw, pages):
	out, parts, offset = [], [], 0
	for index, text in enumerate(raw):
		out.append(LiveParagraph(index, text, offset, offset + len(text), index + 1 if pages else None))
		parts.append(text)
		offset += len(text) + 2
	return "\n\n".join(parts), out


def skeleton(paragraphs_json, filename, pages):
	text, paragraphs = _paragraphs(json.loads(paragraphs_json), pages)
	cases = extract_case_citation_matches(text)
	statutes = extract_statute_reference_matches(text)
	STATE.update(text=text, paragraphs=paragraphs, filename=filename, cases=cases, statutes=statutes)
	uniq = lambda ms, key: list({key(m): sent_ref(m) for m in ms}.values())
	return json.dumps({"cases": uniq(cases, case_key), "statutes": uniq(statutes, statute_key)})


def _answers_by_key(sent, answers, key_of, matches):
	by_key = {key_of(m): None for m in matches}
	order = list({key_of(m): m for m in matches})
	for key, answer in zip(order, answers):
		by_key[key] = answer
	return by_key


def _install_answers(answers, pins):
	"""Answer the server's library reads from the lookup the page already made."""
	case_answers = _answers_by_key(None, answers.get("cases", []), case_key, STATE["cases"])
	stat_answers = _answers_by_key(None, answers.get("statutes", []), statute_key, STATE["statutes"])

	def resolve_cases(session, matches):
		resolved = {}
		for m in matches:
			a = case_answers.get(case_key(m)) or {}
			if a.get("status") != "in_library":
				continue
			case = live_analysis._LibraryCase(a["case_id"], a.get("title"), a.get("library_citation"), a.get("secondary_citation"))
			keys = set()
			if m.kind == "neutral":
				keys |= live_analysis._citation_variants(m.normalized_citation)
			keys |= {v for f in live_analysis._embedded_identifiers(m) for v in live_analysis._citation_variants(f)}
			if m.kind in {"case", "case_short", "case_name"}:
				keys |= live_analysis._case_alias_terms(m)
			for k in keys:
				resolved.setdefault(k, case)
		error = answers.get("lookup_error")
		return resolved, error

	def resolve_statute(session, m, cache):
		a = stat_answers.get(statute_key(m)) or {}
		parsed = parse_legislation_citation(m.normalized_citation or m.citation_text)
		doc = SimpleNamespace(title=a.get("document_title"), source_url=a.get("document_url")) if a.get("document_title") or a.get("document_url") else None
		sec = SimpleNamespace(section_number=a.get("section_number"), text=a.get("section_text")) if a.get("section_number") else None
		return ResolvedLegislationReference(
			citation_text=m.citation_text,
			normalized_citation=m.normalized_citation,
			offset_start=m.offset_start,
			offset_end=m.offset_end,
			instrument_key=a.get("instrument_key") or (parsed.instrument_key if parsed else None),
			pinpoint=a.get("pinpoint") if a.get("pinpoint") is not None else (parsed.pinpoint if parsed else None),
			provision_section=a.get("provision_section"),
			provision_subsection=a.get("provision_subsection"),
			provision_paragraph=a.get("provision_paragraph"),
			provision_nested_depth=a.get("provision_nested_depth"),
			is_range_or_list=bool(a.get("is_range_or_list")),
			resolution_status=a.get("resolution_status") or "unresolved",
			document=doc,
			section=sec,
		)

	def attach_pinpoints(session, rows):
		pins_by_row = live_reader.collect_pinpoints(rows)
		if not pins_by_row:
			return
		wanted = live_reader.wanted_paragraphs(rows, pins_by_row)
		STATE["wanted"] = {"wanted": {str(c): sorted(p) for c, p in wanted.items()}, "pins": [{"case_id": next(r["target_case_id"] for r in rows if r["id"] == rid), "paragraphs": list(p.paragraphs)} for rid, p in pins_by_row.items()]}
		if pins is None:
			return
		texts = {(int(k.split(":")[0]), int(k.split(":")[1])): v for k, v in pins.get("texts", {}).items()}
		cited_by = {(item["case_id"], tuple(item["paragraphs"])): item["value"] for item in pins.get("cited_by", [])}
		live_reader.apply_pinpoint_answers(rows, pins_by_row, wanted, texts, cited_by)

	live_analysis._resolve_local_cases = resolve_cases
	live_analysis._resolve_statute = resolve_statute
	live_reader._attach_pinpoint_text = attach_pinpoints


def build(answers_json, pins_json):
	answers = json.loads(answers_json) if answers_json else {}
	pins = json.loads(pins_json) if pins_json else None
	STATE.pop("wanted", None)
	_install_answers(answers, pins)
	payload = live_reader.build_live_reader_payload(STATE["text"], STATE["paragraphs"], STATE["filename"], session=object())
	return json.dumps({"payload": payload, "wanted": STATE.get("wanted")}, default=str)
