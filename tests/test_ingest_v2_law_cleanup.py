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
