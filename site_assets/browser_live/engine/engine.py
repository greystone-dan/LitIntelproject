"""Runs inside the browser (Pyodide). Loads the server's own citation, statute and tag code, unchanged, and reads one document.

Only the database and web imports are replaced by empty stand-ins, because the browser has no database; none of the
functions called here touch one. The result is the full local reading (with positions) plus the "skeleton": the short
data points the page may send to the server for library lookup."""

import json
import sys
import types


class _Stub:
	def __getattr__(self, name):
		return _Stub()

	def __call__(self, *args, **kwargs):
		return _Stub()


for _name in ("sqlalchemy", "sqlalchemy.orm", "backend.database"):
	_module = types.ModuleType(_name)
	_module.__getattr__ = lambda attr: _Stub()
	sys.modules[_name] = _module

from backend.citations import extract_case_citation_matches, extract_statute_reference_matches  # noqa: E402
from backend.reader_keyword_tags import keyword_tags  # noqa: E402

CASE_PASS_ONE = {"neutral"}


def analyse(text):
	cases = extract_case_citation_matches(text)
	statutes = extract_statute_reference_matches(text)
	row = lambda m: {"kind": m.kind, "text": m.citation_text, "normalized": m.normalized_citation, "start": m.offset_start, "end": m.offset_end, "anchor": m.anchor_citation_text}
	return json.dumps(
		{
			"cases": [row(m) for m in cases],
			"statutes": [row(m) for m in statutes],
			"tags": keyword_tags(text),
		}
	)
