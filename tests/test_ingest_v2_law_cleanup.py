"""Statute wave E3: cut words, cut section numbers, "as am" amendment notes and "Reference re" case names are not law rows."""
from types import SimpleNamespace

from backend.ingest_v2.citations import read_citations
from backend.ingest_v2.law_cleanup import _drop_reason


def _row(text: str, words: str, provision: str | None):
    s = text.index(words)
    return SimpleNamespace(offset_start=s, offset_end=s + len(words), provision=provision)


def _drops(text: str) -> dict[str, str]:
    res = read_citations(text, "FC", "en", own_citation=None, decision_year=2010)
    return {w: why for _a, _b, w, why in res.not_laws}


def _kept(text: str) -> list[str]:
    res = read_citations(text, "FC", "en", own_citation=None, decision_year=2010)
    return [r.text for r in res.rows if r.kind == "statute"]


def test_words_cut_inside_a_word_are_dropped():
    t = "Intervener: the Women’s Legal Education and Action Fund. The title is “Real and Mixed Actions”."
    d = _drops(t)
    assert d.get("Women’s Legal Education and Act") == "span_cut_inside_word"
    assert d.get("Real and Mixed Act") == "span_cut_inside_word"
    assert not _kept(t)


def test_a_whole_word_is_kept():
    assert _kept("See section 5 of the Immigration and Refugee Protection Act for the test.") == ["section 5 of the Immigration and Refugee Protection Act"]


def test_a_number_cut_out_of_a_longer_number_is_dropped():
    t = "within the meaning of section 101.3.7. The judge did not view it so."
    assert _drop_reason(_row(t, "section 101.3", "101.3"), t) == "number_cut_short"
    t2 = "as stated in section 11.3.10, class actions"
    assert _drop_reason(_row(t2, "section 11.3", "11.3"), t2) == "number_cut_short"
    t3 = "as stated in section 11.3, class actions"
    assert _drop_reason(_row(t3, "section 11.3", "11.3"), t3) is None


def test_sections_of_an_amending_enactment_are_dropped():
    t = "the Immigration and Refugee Protection Regulations, SOR/2002-227, as am SC 2002, c 8, s 182(3)(a):\n75. text"
    assert _drops(t).get("s 182(3)(a)") == "amendment_note"
    t2 = "Rules 15 and 17 of the Federal Courts Rules, SOR/98-106, as am SOR/98-235, ss 1-6,7 (Fr), the Applicant"
    assert _drops(t2).get("ss 1-6,7 (Fr)") == "amendment_note"
    assert _kept("Section 7 of the Charter applies, as amended, and s. 193 of the Criminal Code.") == ["Section 7 of the Charter", "s. 193 of the Criminal Code"]


def test_reference_re_case_names_are_dropped():
    t = "Irwin Toy; Reference re ss. 193 and 195.1(1)(c) of the Criminal Code (Man.), [1990] 1 S.C.R. 1123; Blencoe v. BC. Also s. 193 of the Criminal Code."
    assert _kept(t) == ["s. 193 of the Criminal Code"]
    assert _drops(t).get("ss. 193 and 195.1(1)(c) of the Criminal Code")


def test_a_real_section_after_an_amendment_citation_is_kept():
    t = "under s. 463(1) of the Criminal Code, S.C. 1953-54, c. 51 (as amended by S.C. 1960-61, c. 43, s. 16), and s. 463(3) of the Criminal Code gave no guidance."
    assert "s. 463(3) of the Criminal Code" in _kept(t)
    t2 = "provisions of the Patent Act, R.S.C., 1985, c. P-4 , as amended by S.C. 1993, c. 15, provide as follows:\n10 . [Inspection by the Public]"
    assert _drops(t2) == {}


# ---- wave E4: the Reviewer's carry-over fixes from E3
def test_plural_acts_after_a_name_is_not_a_cut_word():
    t = "the Clean Environment and Clean Air Acts of New Brunswick are provincial."
    assert not any(why == "span_cut_inside_word" for why in _drops(t).values())


def test_a_cut_number_in_a_list_drops_only_that_member():
    t = "relied on ss. 1, 2, 5, 83.44.1 of the Act"
    s0 = t.index("ss. 1")
    end = t.index(".1 of") 
    words = t[s0:end]
    mk = lambda prov: SimpleNamespace(offset_start=s0, offset_end=end, provision=prov, group_size=4)
    assert _drop_reason(mk("83.44"), t) == "number_cut_short"
    assert _drop_reason(mk("5"), t) is None


def test_idem_opens_an_amendment_note():
    t = "Criminal Code [as am. by S.C. 1984, c. 1, s. 84; idem, c. 45, s. 59]"
    d = _drops(t)
    assert d.get("s. 59") == "amendment_note" and d.get("s. 84") == "amendment_note"


def test_a_non_breaking_hyphen_does_not_cut_the_chapter():
    t = "Criminal Code, R.S.C. 1985, c. C‑46, s. 258(1) applies."
    kept = _kept(t)
    assert kept and all("C‑46" in w or "258" in w for w in kept)


def test_french_article_after_a_preposition_gets_a_row():
    t = "Matters to be specified. (b) 120 days in any other case. au titre de l’article 12 en vue de la constitution d’un ensemble."
    assert any("article 12" in w for w in _kept(t))


# ---- wave E5
def test_a_count_of_hours_in_a_list_is_not_a_section():
    t = "des articles 21 à 23.3, 480 heures additionnelles d’emploi assurable"
    s0 = t.index("articles")
    end = t.index(" heures")
    row = SimpleNamespace(offset_start=s0, offset_end=end, provision="480", group_size=2)
    assert _drop_reason(row, t) == "count_not_a_section"
    row2 = SimpleNamespace(offset_start=s0, offset_end=end, provision="21", group_size=2)
    assert _drop_reason(row2, t) is None


def test_generic_words_are_not_a_law_name():
    t = "The statute is clear. Act and Regulations apply."
    res = read_citations(t, "FC", "en", own_citation=None, decision_year=2010)
    assert not [r for r in res.rows if r.kind == "statute" and r.text == "Act and Regulations"]


def test_a_heading_line_is_trimmed_off_a_name():
    t = "Statutes cited\\nAPPENDIX\\nTrade-marks Act, R.S.C. 1985, c. T-13\\nBody."
    res = read_citations(t.replace("\\n", "\n"), "FC", "en", own_citation=None, decision_year=2010)
    assert all(not r.text.startswith("APPENDIX") for r in res.rows if r.kind == "statute")


def test_four_digit_regulation_sections_get_a_row_but_years_do_not():
    t = "Under paragraph 8517(4)(a) and section 8503 of the Income Tax Regulations, in section 2006 of the report."
    kept = _kept(t)
    assert any("8517(4)(a)" in w for w in kept) and any("8503" in w for w in kept)
    assert not any(w.endswith("2006") for w in kept)


def test_quebec_article_with_paragraph_and_code_gets_a_row():
    t = "The claim rests on art. 1457 para. 1 C.C.Q. and nothing else."
    assert any("1457" in w for w in _kept(t))


# ---- wave E5, round 2 (Reviewer's E5 read)
def test_stuck_heading_words_are_trimmed_and_heading_names_dropped():
    t = "Relevant Statutory Provisions\nEmployment Insurance Act, S.C. 1996, c. 23\nBody. Relevant Provisions of the Income Tax Act, R.S.C. 1985, c. 1 (5th Supp.) apply. Purpose of Act. "
    res = read_citations(t, "FC", "en", own_citation=None, decision_year=2010)
    texts = [r.text for r in res.rows if r.kind == "statute"]
    assert not any(x.startswith(("Relevant", "Purpose")) for x in texts)


def test_a_name_cut_at_code_or_rules_before_of_is_dropped():
    t = "Quebec lawyers cite the Code of Civil Procedure and the Rules of Civil Procedure often."
    d = _drops(t)
    assert not [r for r in _kept(t) if r in ("Code", "Rules")]


def test_a_treaty_or_handbook_is_not_a_law():
    t = "Under paragraph 1015(4)(d) of NAFTA and s. 1000 of the CICA Handbook, the claim fails."
    assert _kept(t) == []


# ---- wave E5 round 3 candidates (Reviewer's round 2 read)
def test_a_name_broken_over_two_lines_is_not_trimmed_as_a_heading():
    t = "The claim was under the Pension\nAct, R.S.C. 1985, c. P-6 and nothing else."
    res = read_citations(t, "FC", "en", own_citation=None, decision_year=2010)
    texts = [r.text for r in res.rows if r.kind == "statute"]
    assert not any(x.startswith("Act,") for x in texts)


def test_party_words_and_re_case_names_are_not_laws():
    t = "Between Northern Development and the Director of the Veteran Land Act. See Privacy Act (Can.) (Re.), [2001] 3 SCR 905. and Rules apply."
    texts = _kept(t)
    assert not any(x.startswith("and ") or x.startswith("Privacy Act") for x in texts)


def test_headnote_list_heading_is_trimmed_from_the_law_name():
    # case 53164 (SCC): "Statutes and Regulations Cited" was read as part of the Citizenship Act's name, so the Act and its
    # section stayed undetermined and the heading was drawn as a law mark
    t = ("Al Yamani v. Canada (Solicitor General), [1996] 1 F.C. 174.\nStatutes and Regulations Cited\n"
         "Citizenship Act , R.S.C. 1985, c. C-29, s. 10.5(1) .\nCriminal Records Act , R.S.C. 1985, c. C-47 .\n")
    res = read_citations(t, "SCC", "en", own_citation=None, decision_year=2013)
    laws = [(r.text, r.law_id, r.provision) for r in res.rows if r.kind == "statute"]
    assert ("Citizenship Act", "acts/C-29", None) in laws
    assert ("s. 10.5(1)", "acts/C-29", "10.5(1)") in laws
    assert not any("Statutes" in w for w, _, _ in laws)


def test_pinpoint_into_a_cited_case_is_not_a_law():
    # cases 36472, 36248, 44949 (FCA): the court's note after a paragraph number marks a pinpoint into a decision
    t = ("See Consorzio del Prosciutto di Parma v. Maple Leaf Meats Inc., 2002 FCA 417 at paragraphs 8 and 9 (F.C.A.). "
         "Also Smith v. Jones, [1990] A.C. 1 at paragraph 44 (H.L.). Under paragraph 3(1)(a) of the Citizenship Act, the rule applies.")
    d = _drops(t)
    assert d.get("paragraphs 8 and 9 (F.C.A.)") == "case_pinpoint_not_a_law"
    assert d.get("paragraph 44 (H.L.)") == "case_pinpoint_not_a_law"
    assert any("3(1)(a)" in w for w in _kept(t))
