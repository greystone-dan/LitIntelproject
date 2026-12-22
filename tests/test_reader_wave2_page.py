"""Reader page fixes from the 12-18 hunts (wave 2): tag marks, Authorities and Statutes lists, Heard line, busy server."""

import ast
import json
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path("backend/pages/data_explorer.py").read_text(encoding="utf-8")
READER_JS = Path("backend/pages/reader_v6.js").read_text(encoding="utf-8")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _page_script() -> str:
	for node in ast.walk(ast.parse(SOURCE)):
		if isinstance(node, ast.Constant) and isinstance(node.value, str) and "function highlightedDecision(" in node.value:
			return node.value
	raise AssertionError("page script not found")


def _run(tmp_path, body: str):
	page = _page_script()
	side = page[page.index("function sideIsStatute") : page.index("function sideCaseTypeText")]
	hl_start = page.index("function highlightedDecision(")
	hl = page[hl_start : page.index("\nfunction ", hl_start + 10)]
	script = (
		"const document={querySelector:()=>null};const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;');\n"
		+ side
		+ "\n"
		+ hl
		+ "\nconst NL=String.fromCharCode(10);\n"
		+ body
	)
	path = tmp_path / "check.js"
	path.write_text(script, encoding="utf-8")
	result = subprocess.run(["node", str(path)], capture_output=True, text=True, check=True)
	return json.loads(result.stdout)


@needs_node
def test_a_tag_highlight_never_hides_a_case_or_law_mark(tmp_path):
	out = _run(
		tmp_path,
		"""
const t='In Marie, supra the Court held that Sault Ste. Marie applies.';
const a=t.indexOf('Sault Ste. Marie');
const cite=[{id:1,citation_kind:'case_short',offset_start:t.indexOf('Marie,'),offset_end:t.indexOf('Marie,')+5,target_case_id:9,target_title:'R v Sault Ste. Marie',citation_text:'Marie'}];
// the tag starts before the citation and covers the same words: the case link must still be drawn
const tags=[{value:'Sault Ste. Marie',offset_start:0,offset_end:t.indexOf('Marie,')+5},{value:'Court',offset_start:t.indexOf('Court'),offset_end:t.indexOf('Court')+5}];
console.log(JSON.stringify(highlightedDecision(t,cite,tags)));
""",
	)
	assert 'class="citation-link"' in out and ">Marie</span>" in out
	assert 'data-tag-name="Court"' in out  # a tag clear of every citation is still drawn


@needs_node
def test_authorities_drop_caption_treatise_and_bare_reporter_rows_and_merge_spellings(tmp_path):
	out = _run(
		tmp_path,
		"""
const row=(o)=>({citation_kind:'case',resolution_status:null,target_case_id:null,citation_text:'',normalized_citation:'',...o});
const rows=[
 row({id:1,citation_kind:'case_name',resolution_status:'no_key_name_only',citation_text:'HE MINISTER OF CITIZENSHIP AND IMMIGRATION v. WALTER',normalized_citation:'HE MINISTER OF CITIZENSHIP AND IMMIGRATION v. WALTER'}),
 row({id:2,citation_kind:'case_name',resolution_status:'no_key_name_only',citation_text:'Schreiber v. Her'}),
 row({id:3,citation_text:'Hathaway, The Law of Refugee Status, at pp. 108-109',normalized_citation:'Hathaway, at p. 108'}),
 row({id:4,citation_kind:'neutral',resolution_status:'other_reporter',citation_text:'32 Imm. L.R. (2d) 1 (F.C.A.) (Madhi)'}),
 row({id:5,citation_text:'R. v. Hinchey, [1996] 3 S.C.R. 1128, at paras. 112 to 115',normalized_citation:'R. v. Hinchey, [1996] 3 S.C.R. 1128'}),
 row({id:6,target_case_id:77,target_title:'R. v. Hinchey',target_citation:'[1996] 3 SCR 1128',citation_text:'R. v. Hinchey, [1996] 3 S.C.R. 1128',normalized_citation:'R. v. Hinchey, [1996] 3 S.C.R. 1128'}),
 row({id:7,citation_text:'Air Canada v. Toronto Port Authority Et Al',normalized_citation:'Air Canada v. Toronto Port Authority Et Al'}),
 row({id:8,citation_kind:'case_short',resolution_status:'other_reporter',citation_text:'Dueck, supra',normalized_citation:'Dueck'}),
 row({id:9,citation_text:'Noel J. in Canada (M.C.I.) v. Dueck, [1999] 3 F.C. 203',normalized_citation:'Canada (M.C.I.) v. Dueck, [1999] 3 F.C. 203'}),
];
const groups=sideAuthorityGroups(rows);
console.log(JSON.stringify(groups.map(g=>({label:g.label,n:g.rows.length,caseId:g.caseId}))));
""",
	)
	labels = {g["label"]: g for g in out}
	assert "R. v. Hinchey" in labels and labels["R. v. Hinchey"]["n"] == 2  # same reporter cite, one authority
	assert labels["Air Canada v. Toronto Port Authority"]["n"] == 1  # "Et Al" is not part of the name
	assert labels["Canada (M.C.I.) v. Dueck"]["n"] == 2  # the short form joins its one full citation
	assert len(out) == 3  # caption rows, the textbook row and the bare reporter string are not authorities


@needs_node
def test_neutral_key_does_not_credit_a_short_form_to_a_case_of_another_court(tmp_path):
	out = _run(
		tmp_path,
		"""
const full={id:1,citation_kind:'case',target_case_id:5,target_title:'Canada v. Vavilov',target_citation:'2017 FCA 132',citation_text:'Canada v. Vavilov, 2017 FCA 132',normalized_citation:'Canada v. Vavilov, 2017 FCA 132'};
const short={id:2,citation_kind:'case_short',citation_text:'Vavilov SCC, above',normalized_citation:'Vavilov 2017 FCA 132'};
const groups=sideAuthorityGroups([full,short]);
console.log(JSON.stringify(groups.map(g=>g.rows.length)));
""",
	)
	assert sorted(out) == [1, 1]


@needs_node
def test_law_list_does_not_make_laws_out_of_the_word_act_or_section_numbers(tmp_path):
	out = _run(
		tmp_path,
		"""
const row=(o)=>({citation_kind:'statute',resolution_status:'could_not_determine',citation_text:'',normalized_citation:'',...o});
const rows=[
 row({id:1,citation_text:'s. 18(3) of the Act',normalized_citation:'Act s. 18(3)'}),
 row({id:2,citation_text:'r. 334.16(1)(c)',normalized_citation:'r. 334.16(1)(c)'}),
 row({id:3,citation_text:'paragraphe 576(1) de la Loi',normalized_citation:'Loi sur la marine marchande du Canada paragraphe 576(1)'}),
 row({id:4,citation_text:'s. 10 of the Citizenship Act',normalized_citation:'Citizenship Act s. 10',authority_document_title:'An Act respecting citizenship',resolution_status:'linked'}),
];
const groups=sideActGroups(rows);
console.log(JSON.stringify(groups.map(g=>({title:g.title,total:g.total,undetermined:g.undetermined}))));
""",
	)
	titles = {g["title"]: g for g in out}
	assert "Act" not in titles and "Law not determined" in titles
	assert titles["Law not determined"]["total"] == 2  # "the Act" and a bare rule are undetermined, not laws
	assert "Loi sur la marine marchande du Canada" in titles  # the section number is not part of the law's name
	assert titles["Citizenship Act"]["total"] == 1


@needs_node
def test_heard_line_uses_stored_hearing_keys_and_keeps_capitals(tmp_path):
	out = _run(
		tmp_path,
		"""
const base={id:1,title:'A v. B',court:'FCA',date:'2026-12-01'};
const a=sideCaseFacts({item:{...base,metadata_json:{}},meta:{hearing_place:'Halifax, Nova Scotia',hearing_date:'2026-11-24'}});
const b=sideCaseFacts({item:{...base,metadata_json:{reader_extracted:{'place of hearing':'VANCOUVER, B.C.','date of hearing':'DECEMBER 7 AND 8, 2015'}}},meta:{}});
const c=sideCaseFacts({item:{...base,metadata_json:{reader_extracted:{'place of hearing':'Vancouver, B.C.','date of hearing':'June 20, 2017 Supplementary Written Submissions Received September 1, 2017'}}},meta:{}});
console.log(JSON.stringify([a.hearing,b.hearing,c.hearing]));
""",
	)
	assert out[0] == "Halifax, Nova Scotia · November 24, 2026"
	assert out[1] == "Vancouver, B.C. · December 7 and 8, 2015"
	assert out[2] == "Vancouver, B.C. · June 20, 2017"


def test_pipeline_status_words_are_not_printed_in_the_source_line():
	assert "status: ${d.item.processing_status}" not in READER_JS


def test_intelligence_tab_retries_a_busy_server_and_does_not_call_it_not_stored():
	assert "const getJsonRetry=" in READER_JS
	assert "data-v6-retry-intel" in READER_JS
	assert "getJsonRetry(`${base}/${part}`)" in READER_JS


@needs_node
def test_cover_prefers_the_stored_author_line_and_lists_the_panel(tmp_path):
	out = _run(
		tmp_path,
		"""
const rows=[['judge',"Binnie, Rothstein, Deschamps and Fish"],['panel_judge','McLachlin'],['panel_judge','Binnie'],['panel_judge','Binnie'],['panel_judge','Fish']];
const meta={},lists={};rows.forEach(([k,v])=>{if(!(k in meta))meta[k]=v;(lists[k]=lists[k]||[]).push(v);});
const d={item:{title:'Khosa',judge:'Binnie',court:'SCC'},meta,lists};
const one={item:{title:'X',judge:'Sharlow',court:'FC'},meta:{},lists:{}};
console.log(JSON.stringify({cover:sideCaseFacts(d),single:sideCaseFacts(one),minor:[sideTagMinor({key:'place.north_america.canada_domestic'}),sideTagMinor({key:'actor.federal_courts.federal_court'}),sideTagMinor({key:'topic.admin_law.judicial_review'}),sideTagMinor({path:'actor.parties.minister'}),sideTagMinor(sideTagGroups([{value:'Canada',topic_key:'term.canada',minor:true}])[0].values[0])]}));
""",
	)
	assert out["cover"]["judge"] == "Binnie, Rothstein, Deschamps and Fish"
	assert out["cover"]["panel"] == "McLachlin, Binnie, Fish"
	assert out["single"]["judge"] == "Sharlow" and out["single"]["panel"] == ""
	assert out["minor"] == [True, True, False, False, True]


@needs_node
def test_a_tag_steps_only_through_its_own_words(tmp_path):
	page = _page_script()
	start = page.index("function sideFindMarks(")
	out = _run(
		tmp_path,
		page[start : page.index("\nfunction ", start)]
		+ """
const mark=(name,words)=>({textContent:words,dataset:{tagName:name,tagTitle:'Exact words: '+name,authority:'Tag: '+name},getAttribute:()=>null});
const marks=[mark('child','child'),mark("child's best interests","child's best interests"),mark('Child protection','child protection'),mark('child','Child')];
document.querySelectorAll=()=>marks;
console.log(JSON.stringify([sideFindMarks('tag','child').length,sideFindMarks('tag','child protection').length,sideFindMarks('tag','words').length]));
""",
	)
	assert out == [2, 1, 0]


def test_place_and_court_chips_are_listed_after_legal_topics():
	assert "sideTagMinor(a)?1:0" in READER_JS and "data-v6-minor" in READER_JS and "v6Minor" in READER_JS


@needs_node
def test_one_treaty_is_one_group_however_its_articles_are_written(tmp_path):
	"""Ezokola: the Refugee Convention was one group, plus a second with the treaty series cut in, plus 74 article rows under Law not determined."""
	out = _run(
		tmp_path,
		"""
const row=(o)=>({citation_kind:'statute',resolution_status:'linked',citation_text:'',normalized_citation:'',instrument_key:null,...o});
const K='international.refugee_convention';
const rows=[
 row({id:1,citation_text:'Convention Relating to the Status of Refugees, Can. T.S. 1969 No. 6, art. 1F(a)',normalized_citation:'art. 1F(a) of Refugee Convention',instrument_key:K}),
 row({id:2,citation_text:'Convention Relating to the Status of Refugees',normalized_citation:'Convention Relating to the Status of Refugees',instrument_key:K}),
 row({id:3,citation_text:'Convention Relating to the Status of Refugees',normalized_citation:'Convention Relating to the Status of Refugees',instrument_key:K}),
 row({id:4,citation_text:'Convention Relating to the Status of Refugees, Can. T.S. 1969 No. 6',normalized_citation:'Convention Relating to the Status of Refugees, Can. T. s. 1F(a)',instrument_key:K}),
 row({id:5,citation_text:'art. 1F(a)',normalized_citation:'art. 1F(a) of Refugee Convention'}),
 row({id:6,citation_text:'Article 25',normalized_citation:'art. 25 of Refugee Convention'}),
 row({id:7,citation_text:'paragraph 1F(a) of the United Nations Refugee Convention',normalized_citation:'art. 1F(a) of Refugee Convention',instrument_key:K}),
 row({id:8,citation_text:'Refugee Convention',normalized_citation:'Convention Relating to the Status of Refugees',instrument_key:K}),
 row({id:9,citation_text:'s. 98',normalized_citation:'Act s. 98',resolution_status:'could_not_determine'}),
];
console.log(JSON.stringify(sideActGroups(rows).map(g=>({title:g.title,total:g.total,undetermined:g.undetermined,sections:g.sections.length}))));
""",
	)
	titles = {g["title"]: g for g in out}
	assert titles["Convention Relating to the Status of Refugees"]["total"] == 8
	assert [g["title"] for g in out].count("Convention Relating to the Status of Refugees") == 1
	assert titles["Law not determined"]["total"] == 1  # only the bare "s. 98" of an unnamed Act
	assert len(out) == 2


@needs_node
def test_tag_hover_card_shows_the_exact_words_of_the_highlight(tmp_path):
	"""Daniel 12-22: hovering words must show those words, never a topic name ("Complaint to police" over "reported to the police")."""
	page = _page_script()
	start = page.index("(function(){let card=null,cur=null;")
	hover = page[start : page.index("})();", start) + 5]
	script = (
		"""
const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;');
const listeners={};
const made=[];
const mk=(name,path,words,sib)=>({textContent:words,dataset:{tagName:name,tagPath:path,tagSib:sib},getBoundingClientRect:()=>({bottom:10,top:0,left:0}),closest:function(){return this}});
const marks=[mk('Complaint to police','Legal issues > Complaint to police','reported to the police','2'),mk('Complaint to police','Legal issues > Complaint to police','reported to the police','2'),mk('Credibility','Legal issues > Credibility','Credibility','3')];
const document={addEventListener:(t,f)=>{listeners[t]=f},querySelectorAll:()=>marks,createElement:()=>{const c={style:{},offsetHeight:10,offsetWidth:10};made.push(c);return c},body:{appendChild:()=>{}}};
const window={innerHeight:800,innerWidth:1000,addEventListener:()=>{}};
"""
		+ hover
		+ """
const out=[];
for(const m of marks.slice(0,3)){listeners.mouseover({target:m});out.push(made[0].innerHTML)}
console.log(JSON.stringify(out));
"""
	)
	path = tmp_path / "hover.js"
	path.write_text(script, encoding="utf-8")
	result = subprocess.run(["node", str(path)], capture_output=True, text=True, check=True)
	first, _second, third = json.loads(result.stdout)
	assert '<div class="thc-name">reported to the police</div>' in first
	assert "Complaint to police" not in first and "other tag" not in first
	assert "2 times in this decision" in first
	assert '<div class="thc-name">Credibility</div>' in third and "3 other tags in Legal issues" in third


@needs_node
def test_an_unplaced_law_reference_is_grouped_by_its_own_words_not_the_old_guess(tmp_path):
	"""2006 FC 1394: "1(F)(a)" of the Refugee Convention was guessed as IRPA s. 1(f)(a) and listed under IRPA (22 Dec 2026)."""
	out = _run(
		tmp_path,
		"""
const irpa={citation_kind:'statute',provenance:'v3',resolution_status:'linked',authority_document_title:'Immigration and Refugee Protection Act',authority_section_number:'97',citation_text:'section 97 of the IRPA',normalized_citation:'Immigration and Refugee Protection Act, S.C. 2001, c. 27 s. 97',instrument_key:'canada.irpa'};
const guess={citation_kind:'statute',provenance:'v3',resolution_status:'could_not_determine',citation_text:'subparagraphs 1(F)(a) and 1(F)(c)',normalized_citation:'Immigration and Refugee Protection Act, S.C. 2001, c. 27 s. 1(f)(a)',instrument_key:null};
const conv={citation_kind:'statute',provenance:'v3',resolution_status:'could_not_determine',citation_text:'section 1(F) of the Convention',normalized_citation:'Convention s. 1(f)',instrument_key:null};
const cat={citation_kind:'statute',provenance:'v3',resolution_status:'could_not_determine',citation_text:'section 3 of the Convention Against Torture',normalized_citation:'art. 3 of Convention against Torture',instrument_key:null};
const groups=sideActGroups([irpa,guess,conv,cat]);
console.log(JSON.stringify(groups.map(g=>[g.title,g.total])));
""",
	)
	titles = dict(out)
	assert titles["Immigration and Refugee Protection Act"] == 1  # the guess is no longer counted under IRPA
	assert titles["Law not determined"] == 2  # "1(F)(a)" and "of the Convention": no law named by the decision's own words
	assert titles["Convention Against Torture"] == 1  # the decision names it, so it keeps its group
	assert "Convention" not in titles
