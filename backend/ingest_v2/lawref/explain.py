"""Every reference ends in one of three states, and a reference that does not link says why in one plain sentence.

  linked                 the section (or the law as a whole) is in the stored law text
  source_not_available   we know which law it is; iLit cannot show that text (provincial law, treaty, repealed law, older numbering ...)
  could_not_determine    the decision does not say clearly enough which law it is
"""

from __future__ import annotations

from backend.ingest_v2.lawref.names import PROVINCE_NAMES, Law

# reason code -> sentence; {law} is the law's name, {place} its province or country, {section} the cited section
NOTICES: dict[str, str] = {
    "former_immigration_act": "This is the former Immigration Act (R.S.C. 1985, c. I-2, repealed in 2002). iLit is unable to use the text of this law because of permissions issues.",
    "immigration_regs_1978": "This is the former Immigration Regulations, 1978 (SOR/78-172). iLit does not have this text yet.",
    "former_federal_law": "{law} is a federal law that is not among the federal laws iLit holds as they read today. It was repealed or replaced, or it only changed other laws.",
    "federal_amending_law": "\"{law}\" amended other laws. iLit holds federal laws as they read today, so its own text is not here.",
    "quebec": "{law} is a Quebec law. iLit does not store provincial law text.",
    "provincial": "{law} is a law of {place}. iLit does not store provincial law text.",
    "refugee_convention_protocol": "This is the 1951 Refugee Convention or its 1967 Protocol. iLit is unable to use the text of these instruments because of permissions issues.",
    "printed_in_irpa_schedule": "These words of {law} are shown as printed in the schedule to the Immigration and Refugee Protection Act.",
    "treaty": "{law} is an international instrument. iLit stores Canadian federal law only.",
    "foreign_law": "{law} is a law of another country. iLit stores Canadian federal law only.",
    "early_statute": "{law} is an early statute cited by the year of a king's or queen's reign. iLit holds federal laws as they read today.",
    "earlier_version": "This decision cites an earlier version of {law}, whose sections may have had other numbers. iLit only has today's text.",
    "section_not_in_current_text": "{law} has no section {section} in the version iLit holds (today's text). The section was probably repealed or renumbered after this decision.",
    "part_not_in_current_text": "{law} holds section {section}, but not the exact part cited, in the version iLit holds (today's text).",
    "only_in_schedule": "This part of {law} is in a schedule, which iLit cannot link to yet.",
    "law_text_repealed": "{law} has been repealed. iLit has its title but not its text.",
    "law_not_in_library": "The decision names \"{law}\". iLit does not hold a law under that name.",
    "two_laws_fit": "The decision does not name the law here, and it could be {options}.",
    "no_clear_law": "The decision does not name the law here, and nothing around it points clearly to one.",
    "no_law_named": "The decision does not name the law here.",
}


def why_not_stored(law: Law | None, law_id: str) -> str:
    """The reason code of a law whose text iLit does not hold."""
    if law_id == "old/immigration-act":
        return "former_immigration_act"
    if law_id == "old/immigration-regulations-1978":
        return "immigration_regs_1978"
    if law_id in ("int/refugee-convention", "int/refugee-protocol"):
        return "refugee_convention_protocol"
    if law_id.startswith("int/"):
        return "treaty"
    if law_id.startswith("prov/QC/"):
        return "quebec"
    if law_id.startswith("prov/"):
        return "provincial"
    if law_id.startswith("foreign/"):
        return "foreign_law"
    if law_id.startswith("old/regnal-"):
        return "early_statute"
    if law_id.startswith("old/"):
        return "federal_amending_law" if law is not None and law.kind == "amending" else "former_federal_law"
    return "federal_amending_law" if law is not None and law.kind == "amending" and law.juris == "CA" else "law_not_in_library"


def notice(code: str | None, law_name: str = "", juris: str = "", section: str = "", options: list[str] | None = None) -> str:
    """The sentence a reader shows. Unknown codes give an empty string."""
    if not code or code not in NOTICES:
        return ""
    opts = " or ".join(options or []) or "more than one law"
    return NOTICES[code].format(law=law_name or "This", place=PROVINCE_NAMES.get(juris, "a province"), section=section, options=opts)
