"""The reader's fixed keyword tags (forum, statute, issue, analysis) for a piece of text.

Pure Python with no database or web imports, so the same file runs on the server (``reader_service``) and,
unchanged, inside the browser for in-browser Live Analysis. Nothing is stored and no model is called.
"""

from __future__ import annotations

import re
from itertools import islice
from typing import Any


def _normalize_whitespace(value: str) -> str:
	return " ".join((value or "").split()).strip()


def keyword_tags(content: str) -> list[dict[str, Any]]:
	catalog: list[tuple[str, str, str]] = [
		("forum", "federal_court", r"\bFederal Court\b|\bFC\b"),
		("forum", "rad", r"\bRAD\b|Refugee Appeal Division"),
		("forum", "rpd", r"\bRPD\b|Refugee Protection Division"),
		("forum", "iad", r"\bIAD\b|Immigration Appeal Division"),
		("forum", "id", r"\bID\b|Immigration Division"),
		("forum", "irb", r"\bIRB\b|Immigration and Refugee Board"),
		("statute", "irpa", r"\b(?:IRPA|Immigration and Refugee Protection Act)\b"),
		("statute", "irpr", r"\b(?:IRPR|Immigration and Refugee Protection Regulations?)\b"),
		("issue", "procedural_fairness", r"procedural fairness|natural justice|right to be heard|fair hearing"),
		("issue", "reasonableness", r"\breasonableness\b|unreasonable decision|reasonable decision"),
		("issue", "standard_of_review", r"standard of review|palpable and overriding error|correctness standard"),
		("issue", "credibility", r"\bcredibility\b|credible evidence|credibility finding"),
		("issue", "jurisdiction", r"\bjurisdiction\b|jurisdictional error"),
		("issue", "delay", r"\bdelay\b|unreasonable delay|mandamus"),
		("issue", "detention", r"\bdetention\b|detained|detention review"),
		("issue", "removal", r"\bremoval\b|removal order|pre-removal risk assessment|\bPRRA\b"),
		("issue", "inadmissibility", r"inadmissib|security certificate|organized criminality|misrepresentation"),
		("issue", "refugee_protection", r"refugee protection|Convention refugee|person in need of protection|\bclaimant\b"),
		("issue", "humanitarian_compassionate", r"humanitarian and compassionate|\bH&C\b|\bH[.]\s*&\s*C[.]\b"),
		("issue", "family_reunification", r"family reunification|family class|spousal sponsorship|sponsorship application"),
		("issue", "temporary_residence", r"temporary resident|study permit|work permit|visitor visa|temporary foreign worker"),
		("issue", "citizenship", r"\bcitizenship\b|citizenship application|citizenship revocation"),
		("analysis", "ifa", r"\bIFA\b|internal flight alternative|alternative of internal flight"),
		("analysis", "charter", r"\bCharter\b|Canadian Charter of Rights and Freedoms|section 7 of the Charter"),
		("analysis", "statutory_interpretation", r"statutory interpretation|purposive interpretation|modern principle of interpretation"),
		("analysis", "adr", r"\bADR\b|\bAdministrative\s+Deferral\s+of\s+Removal\b"),
	]

	tags: list[dict[str, Any]] = []
	max_occurrences_per_tag = 50
	for category, value, pattern in catalog:
		for match in islice(re.finditer(pattern, content, flags=re.IGNORECASE), max_occurrences_per_tag):
			evidence = content[max(0, match.start() - 80) : min(len(content), match.end() + 80)].strip()
			tags.append(
				{
					"category": category,
					"value": value,
					"score": 0.9,
					"evidence": evidence,
					"offset_start": match.start(),
					"offset_end": match.end(),
					"source": "reader_keyword",
					"taxonomy_version": "reader_v1",
				}
			)

	section_hits: dict[str, str] = {}

	def add_section_tag(tag_value: str, evidence: str) -> None:
		if not tag_value or tag_value in section_hits:
			return
		section_hits[tag_value] = evidence

	for match in re.finditer(
		r"\b(?:IRPA|IRPR)\s+(?:s\.|section)\s*(\d{1,3}[A-Za-z]?(?:\s*\(\s*[A-Za-z0-9]+\s*\))*)",
		content,
		flags=re.IGNORECASE,
	):
		section = _normalize_whitespace(match.group(1))
		prefix = "irpr" if re.search(r"\bIRPR\b", match.group(0), flags=re.IGNORECASE) else "irpa"
		add_section_tag(
			f"{prefix}_s_{section}",
			content[max(0, match.start() - 80) : min(len(content), match.end() + 80)].strip(),
		)
		if len(section_hits) >= 20:
			break

	for match in re.finditer(
		r"\b(?:ss?\.|sections?|subsections?|paragraphs?)\s*(\d{1,3}[A-Za-z]?(?:\s*\(\s*[A-Za-z0-9]+\s*\))*(?:\s*(?:to|-|and|or)\s*\d{1,3}[A-Za-z]?(?:\s*\(\s*[A-Za-z0-9]+\s*\))*)*)\s+of\s+(?:the\s+)?(IRPA|IRPR|Immigration and Refugee Protection Act|Immigration and Refugee Protection Regulations|Canadian Charter of Rights and Freedoms|Charter|Criminal Code)\b",
		content,
		flags=re.IGNORECASE,
	):
		sections = match.group(1)
		law = match.group(2)
		prefix = (
			"irpr"
			if re.search(r"\bIRPR\b", law, flags=re.IGNORECASE)
			else "charter"
			if re.search(r"\bCharter\b", law, flags=re.IGNORECASE)
			else "criminal_code"
			if re.search(r"\bCriminal Code\b", law, flags=re.IGNORECASE)
			else "irpa"
		)
		for section_match in re.finditer(r"\d{1,3}[A-Za-z]?(?:\s*\(\s*[A-Za-z0-9]+\s*\))*", sections):
			section = _normalize_whitespace(section_match.group(0))
			add_section_tag(
				f"{prefix}_s_{section}",
				content[max(0, match.start() - 80) : min(len(content), match.end() + 80)].strip(),
			)
		if len(section_hits) >= 20:
			break

	for section, evidence in section_hits.items():
		tags.append(
			{
				"category": "statute_section",
				"value": section,
				"score": 0.85,
				"evidence": evidence,
				"offset_start": None,
				"offset_end": None,
				"source": "reader_keyword",
				"taxonomy_version": "reader_v1",
			}
		)

	return tags
