"""References to a law that is identified but whose text iLit does not have (offline, pure).

A reference that names no stored law is not always a linking failure. Some point at a law we can identify for certain
(the former Immigration Act, the Immigration Regulations 1978, a Quebec code, a provincial statute) but whose text is not
stored. They are counted apart, as "source not available" (a source gap), not as "no law" and not as linked. Each group has
a plain notice that a reader shows as the body of the reference.

Daniel, 2026-12-03: the former Immigration Act and Regulations, Quebec codes and provincial laws are in this state. Later the
same day (after the UN terms and the HeinOnline terms were read) the Refugee Convention and Protocol and the former Immigration
Act were set to a "unable to use the content because of permissions issues" notice: "better safe than sorry". Bare-title "Securities Act" rows are included with a notice
that the province is not identified. Whether rows where the Act is only inferred from context ("the Act") are included is one
switch (INCLUDE_INFERRED_OLD_ACT).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LAW_GAP_VERSION = "0.2.0"

# Daniel, 2026-12-03 (after the blind read: 3 wrong of 94, all inferred rows): hold the guessed former-Act rows out for now.
# Rows whose own words name the Act stay in. Re-examine on the next pass.
INCLUDE_INFERRED_OLD_ACT = False

FORMER_ACT = "former_immigration_act"
FORMER_REGS = "immigration_regs_1978"
QUEBEC = "quebec"
PROVINCIAL = "provincial"
SECURITIES = "securities_act_province_unknown"
REFUGEE_TREATY = "refugee_convention_protocol"
EARLIER_VERSION = "earlier_version"  # set by statute_rows.build_row from the decision's date, not by classify()

NOTICES = {
    FORMER_ACT: "This reference is to the former Immigration Act (R.S.C. 1985, c. I-2, repealed in 2002). iLit is unable to use the text of this law because of permissions issues.",
    FORMER_REGS: "This reference is to the former Immigration Regulations, 1978 (SOR/78-172). iLit does not have this text yet.",
    QUEBEC: "This reference is to a Quebec law. iLit does not store provincial law text.",
    PROVINCIAL: "This reference is to a provincial law. iLit does not store provincial law text.",
    REFUGEE_TREATY: "This reference is to the 1951 Refugee Convention or its 1967 Protocol. iLit is unable to use the text of these instruments because of permissions issues.",
    EARLIER_VERSION: "This decision is older than the Revised Statutes of Canada, 1985 (in force 12 December 1988), which renumbered most federal laws. The section it cites is from an earlier version of this law; iLit only has today's text.",
    SECURITIES: "This reference is to a provincial Securities Act. The province is not identified. iLit does not store provincial law text.",
}

_CONSTITUTION_OR_TREATY = re.compile(r"canadian charter|charte canadienne|constitution act|loi constitutionnelle", re.IGNORECASE)
_REGS_1978 = re.compile(r"immigration regulations,? 1978|SOR/78-172", re.IGNORECASE)
_OLD_ACT = re.compile(r"^(?:the\s+)?(?:former\s+)?immigration act\b", re.IGNORECASE)
_QUEBEC = re.compile(
    r"civil code|\bc\.?c\.?q\.?\b|\bccq\b|code of civil procedure|\bc\.?c\.?p\.?\b|\bc\.?c\.?l\.?c\.?\b|code civil|code de proc[eé]dure"
    r"|charter of human rights and freedoms|qu[eé]bec",
    re.IGNORECASE,
)
_PROVINCE = re.compile(
    r"\b(?:Ontario|Alberta|British Columbia|B\.C\.|Manitoba|Saskatchewan|Nova Scotia|New Brunswick|Newfoundland|Prince Edward Island|P\.E\.I\.|Yukon|Northwest Territories|Nunavut)\b"
    r"|\b(?:R\.S\.O\.|S\.O\.|R\.S\.B\.C\.|S\.B\.C\.|R\.S\.A\.|S\.M\.|C\.C\.S\.M\.|R\.S\.S\.|S\.N\.S\.|R\.S\.N\.S\.|S\.N\.B\.|R\.S\.N\.B\.|S\.Q\.|R\.S\.Q\.|C\.Q\.L\.R\.|RSBC|RSO|RSA|SBC|CQLR)"
)
_SECURITIES = re.compile(r"^securities act\b", re.IGNORECASE)


@dataclass
class Gap:
    group: str
    notice: str
    certain: bool  # the row names the law in its own words (or by key); False = inferred from the decision's context


def classify(row: dict) -> Gap | None:
    """The source-gap group of an export row that has no stored law, or None. Rows with a Justice law id are never here."""
    if row.get("law_id"):
        return None
    key = row.get("instrument_key") or ""
    note = row.get("law_note")
    words = f"{row.get('normalized') or ''} {row.get('text') or ''}"
    flags = set(row.get("flags") or [])
    certain = "instrument_not_named" not in flags and "instrument_inferred" not in flags
    if _REGS_1978.search(words):
        return Gap(FORMER_REGS, NOTICES[FORMER_REGS], certain)
    norm = (row.get("normalized") or "").strip()
    if key == "canada.immigration_act" or (note == "federal_not_in_current_list" and _OLD_ACT.match(norm)):
        if not certain and not INCLUDE_INFERRED_OLD_ACT:
            return None
        return Gap(FORMER_ACT, NOTICES[FORMER_ACT], certain)
    if key in ("international.refugee_convention", "international.refugee_protocol"):
        return Gap(REFUGEE_TREATY, NOTICES[REFUGEE_TREATY], True)  # named by key; the UN terms do not allow iLit to store or show the text
    if key or _CONSTITUTION_OR_TREATY.search(words):
        return None  # Charter, Constitution Acts, treaties and every other keyed law are handled elsewhere
    if not (row.get("result") == "not_federal" or note == "not_federal"):
        return None
    if _QUEBEC.search(words):
        return Gap(QUEBEC, NOTICES[QUEBEC], certain)
    if _PROVINCE.search(words):
        return Gap(PROVINCIAL, NOTICES[PROVINCIAL], certain)
    if _SECURITIES.match(norm):
        return Gap(SECURITIES, NOTICES[SECURITIES], certain)
    return None
