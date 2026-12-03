"""Constitution Acts reader: a small page in the Justice layout, cut into Justice-style XML and read by the law reader."""

from backend.ingest_v2 import constitution, laws

PAGE = """<html><body><div id="docCont"><section>
<section class="order"><p>30 &amp; 31 Victoria, c. 3 An Act for the Union.</p></section>
<h2 class="Part"><span class="HTitleText1">VI. Distribution of Legislative Powers</span></h2>
<h3 class="Subheading"><span class="HTitleText2">Powers of the Parliament</span></h3>
<p class="MarginalNote"><span class="wb-invisible">Marginal note:</span>Legislative Authority</p>
<p class="Section"><strong><a class="sectionLabel" id="s-91"><span class="sectionLabel">91</span></a></strong> It shall be lawful, namely:</p>
<ul class="ProvisionList"><li><div class="listItemBlock1"><div class="listItemLabel"><span class="lawlabel">24.</span> </div><div class="listItemText2">Indians, and Lands reserved for the Indians.<a href="#end47"><span class="wb-invisible">End note </span><sup>(47)</sup></a></div></div></li></ul>
<p class="indent-1-0">And any Matter coming within these Classes.</p>
<h2>CONSTITUTION ACT, 1982</h2>
<h2 class="Part"><span class="HLabel1">PART V</span><span class="HTitleText1">Procedure for Amending Constitution of Canada<a href="#end102"><span class="wb-invisible">End note </span><sup>(102)</sup></a></span></h2>
<ul class="Section ProvisionList"><li><p class="Subsection"><strong><a class="sectionLabel" id="s-23"><span class="sectionLabel">23</span></a></strong> <span class="lawlabel">(1)</span> Citizens of Canada</p><ul class="ProvisionList"><li><p class="Paragraph"><span class="lawlabel">(a)</span> whose first language is French; or</p></li><li><p class="Paragraph"><span class="lawlabel">(b)</span> who were schooled in French,</p></li></ul><p class="ContinuedSectionSubsection">have the right to have their children receive instruction in that language.</p></li></ul>
<h2 class="Part"><span class="HLabel1">PART I</span><span class="HTitleText1">Canadian Charter of Rights and Freedoms</span></h2>
<p class="MarginalNote"><span class="wb-invisible">Marginal note:</span>Search or seizure</p>
<p class="Section"><strong><a class="sectionLabel" id="s-8"><span class="sectionLabel">8</span></a></strong> Everyone has the right to be secure.</p>
<p class="MarginalNote"><span class="wb-invisible">Marginal note:</span>Proceedings in criminal and penal matters</p>
<p class="Section"><strong><a class="sectionLabel" id="s-11"><span class="sectionLabel">11</span></a></strong> Any person charged has the right</p>
<ul class="ProvisionList"><li><p class="Paragraph"><span class="lawlabel">(a)</span> to be informed;</p></li><li><p class="Paragraph"><span class="lawlabel">(d)</span> to be presumed innocent.</p></li></ul>
<p class="MarginalNote"><span class="wb-invisible">Marginal note:</span>Enforcement</p>
<ul class="Section ProvisionList"><li><p class="Subsection"><strong><a class="sectionLabel" id="s-24"><span class="sectionLabel">24</span></a></strong> <span class="lawlabel">(1)</span> Anyone whose rights have been infringed.</p></li>
<li><p class="MarginalNote"><span class="wb-invisible">Marginal note:</span>Exclusion of evidence</p><p class="Subsection"><span class="lawlabel">(2)</span> Where evidence is obtained.</p></li></ul>
<ul class="Section ProvisionList"><li><p class="Subsection"><strong><a class="sectionLabel" id="s-35"><span class="sectionLabel">35</span></a></strong> <span class="lawlabel">(1)</span> Rights are recognized.</p></li><li><p class="MarginalNoteDefinedTerm">Definition of <span class="DefinedTerm"><dfn>aboriginal peoples</dfn></span></p><p class="Subsection"><span class="lawlabel">(2)</span> In this Act, aboriginal peoples includes the Indian peoples.</p></li></ul>
</section></div></body></html>"""


def _load():
    # section 91 anchor is the page's own signal that the layout is the expected one
    out = constitution.convert(PAGE)
    return {k: laws.read_law(v[0], k.split("/")[1]) for k, v in out.items()}


def test_page_is_cut_into_addressable_provisions():
    L = _load()
    c67, c82 = L["acts/CONST-1867"], L["acts/CONST-1982"]
    addr = {p.address: p for p in c67.provisions}
    assert addr["91"].marginal_note == "Legislative Authority"
    assert addr["91(24)"].text == "Indians, and Lands reserved for the Indians."  # numbered class is a paragraph; end note dropped
    assert any(p.address.startswith("91~continued") for p in c67.provisions)
    a82 = {p.address: p for p in c82.provisions}
    assert a82["8"].text == "Everyone has the right to be secure." and a82["8"].marginal_note == "Search or seizure"
    assert a82["11(d)"].text == "to be presumed innocent." and "11(a)" in a82
    assert a82["24(1)"].text == "Anyone whose rights have been infringed." and a82["24"].marginal_note == "Enforcement"
    assert a82["24(2)"].marginal_note == "Exclusion of evidence"
    assert [(h.label, h.text) for h in c82.headings][1] == ("PART I", "Canadian Charter of Rights and Freedoms")


def test_law_for_key_maps_only_charter_shaped_numbers():
    f = constitution.law_for_key
    assert f("canada.charter", "24(1)") == "acts/CONST-1982"
    assert f("canada.charter", "34") == "acts/CONST-1982" and f("canada.charter", "35") is None
    assert f("canada.charter", "24.1") is None and f("canada.charter", "18.1") is None
    assert f("canada.charter", None) == "acts/CONST-1982"  # whole-law reference
    assert f("canada.constitution_act_1867", "91(24)") == "acts/CONST-1867"
    assert f("canada.constitution_act_1982", "35") == "acts/CONST-1982"
    assert f("canada.irpa", "34") is None and f(None, "34") is None


def test_words_after_a_nested_list_and_heading_end_notes():
    c82 = _load()["acts/CONST-1982"]
    addr = {p.address: p for p in c82.provisions}
    assert addr["23(1)"].text == "Citizens of Canada" and "23(1)(b)" in addr
    assert addr["23(1)~continued"].text == "have the right to have their children receive instruction in that language."
    assert "End note" not in " ".join(h.text for h in c82.headings)


def test_defined_term_marginal_note_is_a_note_not_text():
    c82 = _load()["acts/CONST-1982"]
    addr = {p.address: p for p in c82.provisions}
    assert addr["35(2)"].marginal_note == "Definition of aboriginal peoples"
    assert not any(p.address.startswith("35(2)~") for p in c82.provisions)


def test_quebec_charter_words_are_never_mapped_to_the_federal_charter():
    f = constitution.law_for_key
    assert f("canada.charter", "10", "s. 10 of the Quebec Charter") is None
    assert f("canada.charter", "10", "article 10 de la Charte des droits et libertés de la personne") is None
    assert f("canada.charter", "7", "Alberta Human Rights Act") is None
    assert f("canada.charter", "10", "section 10 of the Charter") == "acts/CONST-1982"
    assert f("canada.charter", "24(2)", None) == "acts/CONST-1982"
