"""Reader batch fixes (18 Dec 2026): party names are not topics, "The Court" for a bench with no author, formatter leftovers,
French outline words, law short names, printed outline ranges. Code only, no database."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend import v3_read
from backend.case_formatter import format_decision
from backend.contextual_authority.case_structure import is_french_text, structure_outline
from backend.paragraph_markers import find_marker
from backend.reader_v3 import law_reference_responses

READER_JS = Path("backend/pages/reader_v6.js").read_text(encoding="utf-8")
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


# ---- K1: party names are not topics
def test_a_party_name_in_the_body_is_not_a_topic_but_a_real_topic_word_is():
    parties = v3_read.party_words("Ezokola v. Canada (Citizenship and Immigration)")
    assert parties == frozenset({"ezokola"})
    assert v3_read.hidden_tag_hit({"surface": "Ezokola", "name": "Ezokola"}, parties)
    # lower case is never a party name, and the Crown and role words stay real topics
    assert not v3_read.hidden_tag_hit({"surface": "removal", "name": "Removal from Canada"}, parties)
    assert not v3_read.hidden_tag_hit({"surface": "Immigration", "name": "Immigration"}, parties)
    # a place stays a topic even when it is part of a party's name
    assert not v3_read.hidden_tag_hit({"surface": "Quebec", "name": "Quebec", "tree_name": "Places"}, v3_read.party_words("Anderson v. IMTT-Québec Inc."))
    # the same three with tags of one exact wording, which all sit in one tree
    exact = {"tree_name": "Exact words"}
    school = v3_read.party_words("A.G. (Que.) v. Quebec Protestant School Boards")
    assert "quebec" in school and not v3_read.hidden_tag_hit({**exact, "surface": "Quebec", "name": "Quebec", "topic_key": "term.quebec"}, school)
    assert v3_read.hidden_tag_hit({**exact, "surface": "v. Canada", "name": "v. Canada", "topic_key": "term.v_canada"})
    assert v3_read.hidden_tag_hit({**exact, "surface": "Ezokola", "name": "Ezokola", "topic_key": "term.ezokola"}, v3_read.party_words("Ezokola v. Canada"))
    # without parties (or any context flag) the old rules still apply
    assert not v3_read.hidden_tag_hit({"surface": "Ezokola", "name": "x"})
    assert v3_read.hidden_tag_hit({"surface": "x", "name": "x", "context": "case_name"})


def test_party_words_skip_the_crown_short_words_and_accents():
    assert v3_read.party_words("Al Omani v. Canada (Minister of Public Safety and Emergency Preparedness)") == frozenset({"omani"})
    assert v3_read.party_words("Doré c. Barreau du Québec") == frozenset({"dore", "barreau", "quebec"})
    assert v3_read.party_name_hit({"surface": "Doré"}, v3_read.party_words("Doré c. Barreau du Québec"))
    assert not v3_read.party_name_hit({"surface": ""}, frozenset({"x"}))


# ---- K2: no author and several judges sat: "The Court"
def _rows(*pairs):
    return [{"key": k, "value": v} for k, v in pairs]


def test_a_bench_with_no_stated_author_is_the_court_not_its_first_judge(monkeypatch):
    panel = _rows(*[("panel_judge", n) for n in ("Abella", "Moldaver", "Karakatsanis")])
    monkeypatch.setattr(v3_read, "details", lambda db, case_id: panel)
    assert v3_read.author_line(None, 1) == "The Court"
    monkeypatch.setattr(v3_read, "details", lambda db, case_id: _rows(("panel_judge", "Abella; Moldaver; Wagner")))
    assert v3_read.author_line(None, 1) == "The Court"
    monkeypatch.setattr(v3_read, "details", lambda db, case_id: panel + _rows(("author", "Moldaver")))
    assert v3_read.author_line(None, 1) == "Moldaver"
    monkeypatch.setattr(v3_read, "details", lambda db, case_id: _rows(("panel_judge", "Near")))
    assert v3_read.author_line(None, 1) == "Near"


def test_the_cover_says_the_court_not_bench_of_n():
	assert "Bench of ${n}" not in READER_JS and "Bench of ${bench.length}" not in READER_JS
	assert "return n>2?'The Court'" in READER_JS


# ---- K3: formatter leftovers
def test_a_date_line_is_not_paragraph_one():
    text = "Doe v. Canada\nDecision Content\nDate: 20020801\nREASONS FOR ORDER\n1 August 2002\n1 The first real paragraph.\n2 The second."
    paras = [(b["num"], text[b["start"] : b["end"]]) for b in format_decision(text) if b["type"] == "para"]
    assert paras[0][1].startswith("1 The first")


def test_a_question_heading_glued_to_its_paragraph_number_draws_the_paragraph():
    q = "Are any of the Trademarks clearly descriptive or deceptively misdescriptive in the English language of the character of the services in association with which they are used or proposed to be used, and therefore unregistrable at the date of their registration, contrary to sections 12(1)(b) and 18(1)(a) of the TMA?"
    assert len(q) > 200
    found = find_marker(f"{q} [43] Section 12(1)(b) stipulates:", 42, 42)
    assert found is not None and found.num == 43
    assert find_marker("see the long sentence that is not a heading at all but runs " * 12 + " [43] text", 42, 42) is None


def test_old_court_footer_with_trial_division_is_a_footer():
    text = "\n".join(["Doe v. Canada", "Decision Content", "[1] First.", "[2] Second.", "FEDERAL COURT OF CANADA", "TRIAL DIVISION", "NAMES OF COUNSEL AND SOLICITORS OF RECORD", "DOCKET: T-1-01"])
    kinds = {text[b["start"] : b["end"]]: b["type"] for b in format_decision(text)}
    assert kinds["FEDERAL COURT OF CANADA"] == "footer" and kinds["DOCKET: T-1-01"] == "footer"


def test_two_mixed_case_headings_on_one_line_are_two_headings():
    text = "Doe v. Canada\nDecision Content\n[1] First.\nV. The Tribunal's treatment of the evidence A. The principles\n[2] Second."
    heads = [text[b["start"] : b["end"]] for b in format_decision(text) if b["type"] == "heading"]
    assert heads == ["V. The Tribunal's treatment of the evidence", "A. The principles"]


def test_a_lettered_title_case_line_before_a_paragraph_is_a_heading_but_a_list_entry_is_not():
    text = "Doe v. Canada\nDecision Content\n[1] First.\n(b) The Significance of the Standard\n[2] Second.\n(a) CIMA 1\n[3] Third."
    kinds = {text[b["start"] : b["end"]]: b["type"] for b in format_decision(text)}
    assert kinds["(b) The Significance of the Standard"] == "heading"
    assert kinds["(a) CIMA 1"] == "listitem"


# ---- K4: French section words
def test_a_french_decision_gets_french_section_words():
    fr = "Le demandeur est un citoyen de la Chine. La Cour est saisie de la décision de la commissaire qui a rejeté la demande. " * 20
    en = "The applicant is a citizen of China. The Court is seized of the decision of the officer who refused the application. " * 20
    assert is_french_text(fr) and not is_french_text(en)
    paras = [
        "[1] Le demandeur est un citoyen de la Chine qui a présenté une demande d'asile.",
        "[2] Les faits à l'origine de la demande sont les suivants : il est arrivé au Canada en 2019.",
        "[3] La question en litige est de savoir si la décision de la commissaire est raisonnable.",
        "[4] La norme de contrôle applicable est celle de la décision raisonnable selon l'arrêt Vavilov.",
        "[5] Pour les motifs qui précèdent, la demande de contrôle judiciaire est rejetée.",
        "[6] Aucune question n'est certifiée.",
    ] * 2
    text = "\n".join(paras)
    blocks, pos = [], 0
    for line in paras:
        blocks.append({"type": "para", "start": pos, "end": pos + len(line), "num": len(blocks) + 1})
        pos += len(line) + 1
    titles = {r["title"] for r in structure_outline(text, blocks)}
    assert titles and titles <= {"En-tête", "Aperçu", "Faits", "Questions en litige", "Analyse", "Dispositif"}


# ---- K5: law cards use the short name
def test_a_law_reference_is_named_by_its_short_title():
    row = {
        "ref_id": 1, "link_status": "linked", "provision_text": "x", "offset_start": 0, "offset_end": 5, "reference_text": "s 1",
        "normalized_reference": "n", "instrument_key": "I-2.5", "pinpoint": None, "law_title": "An Act respecting immigration to Canada",
        "law_short_title": "Immigration and Refugee Protection Act", "address": "1", "provision_section": "1", "provision_subsection": None,
        "provision_paragraph": None, "provision_is_range_or_list": False, "law_current_to": None,
    }
    out = law_reference_responses([row, {**row, "ref_id": 2, "law_short_title": None}])
    assert out[0].authority_document_title == "Immigration and Refugee Protection Act" == out[0].source_title
    assert out[1].authority_document_title == "An Act respecting immigration to Canada"


# ---- K6: printed outline ranges
@needs_node
def test_printed_outline_rows_carry_paragraph_ranges_that_nest_and_never_cross(tmp_path):
    def grab(name: str) -> str:
        i = READER_JS.index(f" function {name}(")
        return READER_JS[i : READER_JS.index("\n", i)]

    body = """
const text='HHH'.repeat(14);
const mk=(b)=>({item:{full_text:text},readerData:{format_blocks:b,structure_outline:[]}});
const H=(s,lvl)=>({type:'heading',start:s*3,end:s*3+3,level:lvl}),P=(s,n)=>({type:'para',start:s*3,end:s*3+3,num:n});
const blocks=[H(0,1),P(1,1),P(2,2),H(3,1),P(4,3),H(5,2),P(6,4),P(7,5),H(8,2),P(9,6),H(10,1),P(11,7)];
const rows=outlineRows(mk(blocks));
console.log(JSON.stringify(rows.map(r=>[r.para,r.para_end||null])));
"""
    script = "\n".join(grab(n) for n in ("printedOutline", "withParaEnds", "outlineRows", "headings", "outlineCount")) + "\n" + body
    path = tmp_path / "ranges.js"
    path.write_text(script, encoding="utf-8")
    rows = json.loads(subprocess.run(["node", str(path)], capture_output=True, text=True, check=True).stdout)
    # I (1-2), II (3-6) holding two sub-headings (4-5) and (6), III (7)
    assert rows == [[1, 2], [3, 6], [4, 5], [6, None], [7, None]]


# ---- follow-up (12-18): the French words also reach the outline the page really uses (outline v2), and bare numerals are not outline entries
def test_french_decision_outline_v2_rows_use_french_words_but_citations_keep_the_english_section_name(monkeypatch):
    monkeypatch.setenv("ILIT_OUTLINE_V2", "1")
    from backend.contextual_authority.outline_v2 import SECTION_TITLES, section_for_offset

    paras = [
        "[1] Le demandeur est un citoyen de la Chine qui a présenté une demande d'asile au Canada.",
        "[2] Les faits à l'origine de la demande sont les suivants : il est arrivé au Canada en 2019.",
        "[3] La question en litige est de savoir si la décision de la commissaire est raisonnable.",
        "[4] La norme de contrôle applicable est celle de la décision raisonnable selon l'arrêt Vavilov.",
        "[5] La commissaire a conclu que le demandeur n'était pas crédible, ce qui est raisonnable.",
        "[6] Pour les motifs qui précèdent, la demande de contrôle judiciaire est rejetée.",
    ] * 3
    paras = [f"[{i + 1}]" + p[p.index("]") + 1 :] for i, p in enumerate(paras)]
    text = "\n".join(paras)
    blocks, pos = [], 0
    for line in paras:
        blocks.append({"type": "para", "start": pos, "end": pos + len(line), "num": len(blocks) + 1})
        pos += len(line) + 1
    rows = structure_outline(text, blocks)
    assert rows and all(r["title"] not in SECTION_TITLES.values() for r in rows if r.get("kind") == "section")
    found = section_for_offset(rows, rows[0]["start"])
    assert found and found["section_title"] in SECTION_TITLES.values()


@needs_node
def test_bare_roman_numerals_are_not_printed_outline_entries(tmp_path):
    def grab(name: str) -> str:
        i = READER_JS.index(f" function {name}(")
        return READER_JS[i : READER_JS.index("\n", i)]

    body = """
const text='V. Decision in This Case'+'\\n[1] a\\nIII\\n[2] b\\nIV\\n[3] c\\nVI. After\\n[4] d\\nVII. More\\n[5] e\\n';
const at=s=>text.indexOf(s);
const H=(s,e,l)=>({type:'heading',start:at(s),end:at(s)+e,level:l}),P=(s,n)=>({type:'para',start:at(s),end:at(s)+5,num:n});
const blocks=[H('V. Decision',24,1),P('[1]',1),H('III',3,2),P('[2]',2),H('IV',2,2),P('[3]',3),H('VI. After',9,1),P('[4]',4),H('VII. More',10,1),P('[5]',5)];
const rows=outlineRows({item:{full_text:text},readerData:{format_blocks:blocks,structure_outline:[]}});
console.log(JSON.stringify(rows.map(r=>r.title)));
"""
    script = "\n".join(grab(n) for n in ("printedOutline", "withParaEnds", "outlineRows", "headings")) + "\n" + body
    path = tmp_path / "numerals.js"
    path.write_text(script, encoding="utf-8")
    titles = json.loads(subprocess.run(["node", str(path)], capture_output=True, text=True, check=True).stdout)
    assert titles == ["V. Decision in This Case", "VI. After", "VII. More"]


# ---- 2027-01-01 (Daniel: "Case only"): a word cited as a case shows as the case link, not also as a tag
def test_a_tag_on_the_words_of_a_case_citation_is_left_out():
    from backend.reader_v3 import _inside_case_citation

    spans = [(100, 107), (300, 340)]  # "Vavilov" cited as a case; a full citation
    assert _inside_case_citation({"offset_start": 100, "offset_end": 107}, spans)
    assert _inside_case_citation({"offset_start": 320, "offset_end": 330}, spans)
    # the same word elsewhere in the decision ("the Vavilov framework") keeps its tag
    assert not _inside_case_citation({"offset_start": 500, "offset_end": 507}, spans)
    assert not _inside_case_citation({"offset_start": 107, "offset_end": 115}, spans)
    assert not _inside_case_citation({"offset_start": None, "offset_end": None}, spans)
