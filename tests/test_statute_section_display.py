"""Statute references in the reader show the whole section around the cited provision (option A, 18 Dec 2026).

Backend: v3_read.law_sections builds each section once (no database: _rows is replaced by a small stored law).
Page: lawSectionView / lawBodyHtml / hoverCitationInfo run under node on the real page script."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend import v3_read
from backend.pages.data_explorer import data_explorer_page_html
from backend.reader_v3 import law_reference_responses

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# IRPA s. 34 as stored: one row per section, subsection and paragraph, each with only its own words.
LEAD = "A permanent resident or a foreign national is inadmissible on security grounds for"


def _p(ix, parent, level, label, text, zone="body", note=None, status="normal"):
    return {
        "provision_index": ix, "parent_index": parent, "zone": zone, "level": level, "label": label,
        "address": f"34{label if label and label.startswith('(') else ''}" if ix else "34", "marginal_note": note,
        "text": text, "status": status,
    }


LAW = [
    _p(0, None, "section", "34", "", note="Security"),
    _p(1, 0, "subsection", "(1)", LEAD),
    _p(2, 1, "paragraph", "(a)", "engaging in an act of espionage that is against Canada or that is contrary to Canada’s interests;"),
    _p(3, 1, "paragraph", "(b)", "engaging in or instigating the subversion by force of any government;"),
    _p(4, 1, "paragraph", "(b.1)", "engaging in an act of subversion against a democratic government;"),
    _p(5, 1, "paragraph", "(c)", "engaging in terrorism;"),
    _p(6, 1, "paragraph", "(d)", "being a danger to the security of Canada;"),
    _p(7, 1, "paragraph", "(e)", "engaging in acts of violence that would or might endanger the lives or safety of persons in Canada; or"),
    _p(8, 1, "paragraph", "(f)", "being a member of an organization that there are reasonable grounds to believe engages in acts referred to in paragraph (a)."),
    _p(9, 0, "subsection", "(2)", "[Repealed, 2013, c. 16, s. 13]", status="repealed"),
    _p(10, None, "section", "35", "Quoted amendment", zone="amendment-quote"),  # a quoted block inside the pre-order span
    _p(11, None, "section", "35", "A different section"),
    _p(12, 11, "subsection", "(1)", "Not part of section 34"),
]


@pytest.fixture
def stored_law(monkeypatch):
    def fake_rows(db, sql, params):
        if "ANY(:ix)" in sql:
            return [{"provision_index": r["provision_index"], "parent_index": r["parent_index"]} for r in LAW if r["provision_index"] in params["ix"]]
        lo, hi = params["r"], params["e"]
        return [r for r in LAW if lo <= r["provision_index"] < hi]

    monkeypatch.setattr(v3_read, "_rows", fake_rows)


def _ref(ref_id, ix, address, text, **extra):
    row = {
        "ref_id": ref_id, "offset_start": 100, "offset_end": 150, "reference_text": f"paragraph {address} of IRPA",
        "instrument_key": "canada.irpa", "normalized_reference": address, "pinpoint": address, "link_status": "linked",
        "link_level": "provision", "law_version_id": 7, "address": address, "provision_index": ix, "provision_section": "34",
        "provision_subsection": None, "provision_paragraph": None, "provision_is_range_or_list": False,
        "law_title": "An Act respecting immigration to Canada", "law_short_title": "Immigration and Refugee Protection Act",
        "law_current_to": "2026-09-30", "provision_text": text, "provision_label": None, "marginal_note": None,
    }
    row.update(extra)
    return row


def test_a_section_is_built_once_with_its_subsections_in_order_and_stops_at_the_next_section(stored_law):
    refs = [_ref(1, 2, "34(1)(a)", LAW[2]["text"]), _ref(2, 8, "34(1)(f)", LAW[8]["text"]), _ref(3, 1, "34(1)", LEAD)]
    sections, keys = v3_read.law_sections(None, refs)
    assert list(sections) == ["7:0"]
    sec = sections["7:0"]
    assert [r["ix"] for r in sec["rows"]] == [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]  # not the quoted block, not section 35
    assert [r["depth"] for r in sec["rows"]] == [0, 1, 2, 2, 2, 2, 2, 2, 2, 1]
    assert sec["label"] == "34" and sec["note"] == "Security" and not sec["truncated"]
    assert keys == {(7, 2): "7:0", (7, 8): "7:0", (7, 1): "7:0"}


def test_a_paragraph_row_carries_the_section_key_and_a_whole_section_with_empty_words_is_still_linked(stored_law):
    refs = [_ref(1, 2, "34(1)(a)", LAW[2]["text"]), _ref(2, 0, "34", "")]
    sections, keys = v3_read.law_sections(None, refs)
    rows = law_reference_responses(refs, sections, keys)
    para, whole = rows
    assert para.section_key == "7:0" and para.provision_index == 2 and not para.unresolved
    assert para.authority_document_title == "Immigration and Refugee Protection Act"
    # section 34 has no words of its own: it is linked, shown with the words of its subsections, never "not in the library"
    assert whole.section_key == "7:0" and not whole.unresolved
    assert LEAD in whole.provision_text and "espionage" in whole.provision_text and whole.provision_text.index("(1)") < whole.provision_text.index("(a)")


def test_references_that_cannot_show_a_section_keep_the_old_behaviour(stored_law):
    law_only = _ref(1, None, None, "", link_level="law")
    unlinked = _ref(2, 2, "34(1)(a)", "", link_status="could_not_determine")
    sections, keys = v3_read.law_sections(None, [law_only, unlinked])
    assert sections == {}
    out = law_reference_responses([law_only, unlinked], sections, keys)
    assert all(r.unresolved and r.section_key is None for r in out)
    # and the old call (no sections) still works
    assert law_reference_responses([_ref(3, 2, "34(1)(a)", "text")])[0].provision_text == "text"


def test_a_long_section_keeps_the_cited_rows_and_the_rows_above_them(stored_law, monkeypatch):
    monkeypatch.setattr(v3_read, "SECTION_CHAR_CAP", 150)
    sections, _ = v3_read.law_sections(None, [_ref(1, 8, "34(1)(f)", LAW[8]["text"])])
    sec = sections["7:0"]
    kept = [r["ix"] for r in sec["rows"]]
    assert sec["truncated"] and 8 in kept and 1 in kept and 0 in kept  # the cited paragraph, its subsection and the section
    assert 7 not in kept or 9 not in kept


def test_a_cited_row_past_the_row_cap_keeps_the_one_row_card(stored_law, monkeypatch):
    monkeypatch.setattr(v3_read, "SECTION_ROW_CAP", 3)  # rows 0..3 only: paragraph (f) (index 8) is not read
    refs = [_ref(1, 8, "34(1)(f)", LAW[8]["text"]), _ref(2, 2, "34(1)(a)", LAW[2]["text"])]
    sections, keys = v3_read.law_sections(None, refs)
    assert (7, 8) not in keys and keys[(7, 2)] == "7:0"
    rows = law_reference_responses(refs, sections, keys)
    assert rows[0].section_key is None and rows[0].provision_text == LAW[8]["text"] and not rows[0].unresolved
    assert rows[1].section_key == "7:0"


def test_a_failed_section_read_rolls_the_transaction_back(monkeypatch):
    from backend import reader_v3

    class Db:
        rolled = False

        def rollback(self):
            self.rolled = True

    db = Db()
    monkeypatch.setattr(v3_read, "law_references", lambda d, c: [_ref(1, 2, "34(1)(a)", "words")])
    monkeypatch.setattr(v3_read, "law_sections", lambda d, refs: (_ for _ in ()).throw(RuntimeError("boom")))
    rows, sections = reader_v3._law_responses(db, 1)
    assert db.rolled and sections == {} and rows[0].provision_text == "words" and rows[0].section_key is None


def test_words_below_joins_the_provisions_under_one_row(stored_law):
    sections, _ = v3_read.law_sections(None, [_ref(1, 1, "34(1)", LEAD)])
    below = v3_read.words_below(sections["7:0"], 1)
    assert below.startswith("(a) engaging") and below.count("\n\n") == 6
    assert v3_read.words_below(sections["7:0"], 2) == ""


# ---------------------------------------------------------------- the page script
def _script():
    html = data_explorer_page_html()
    start = html.index("function hoverParagraph")
    end = html.index("let hoverRowsKey", start)
    return html[start:end]


def _section_json(stored_law_rows):
    rows = []
    depth = {0: 0}
    for r in stored_law_rows[:10]:
        if r["provision_index"]:
            depth[r["provision_index"]] = depth[r["parent_index"]] + 1
        rows.append({"ix": r["provision_index"], "depth": depth[r["provision_index"]], "level": r["level"], "label": r["label"],
                     "text": r["text"], "note": r["marginal_note"], "repealed": r["status"] == "repealed", "address": r["address"]})
    return {"7:0": {"key": "7:0", "root_ix": 0, "label": "34", "address": "34", "note": "Security", "rows": rows, "truncated": False}}


PROBE = """
const assert=require('node:assert/strict');
const sections=%s;
const base={citation_kind:'statute',section_key:'7:0',authority_document_title:'Immigration and Refugee Protection Act',statute_version_label:'2026-09-30',resolution_status:'linked',chunk_id:5,offset_start:10,offset_end:60};
const a={...base,id:1,provision_index:2,authority_section_number:'34(1)(a)'},f={...base,id:2,provision_index:8,authority_section_number:'34(1)(f)'};
// one highlight citing (a) and (f): both are marked, the paragraphs between are folded, the lead-in is kept
globalThis.readerState={payload:{readerData:{law_sections:sections,citations:[a,f]}}};
const info=hoverCitationInfo(a);
assert.ok(info.section);assert.equal(info.note,'');assert.equal(info.title,'Immigration and Refugee Protection Act');
assert.match(info.label,/^s\\. 34 \\u00b7 Security \\u00b7 cited: 34\\(1\\)\\(a\\), 34\\(1\\)\\(f\\)$/);
const lines=info.section.lines;
assert.deepEqual(lines.map(l=>l.gap?'gap:'+l.text:(l.label+(l.cited?'*':''))),['(1)','(a)*','gap:(b) to (e): 5 more paragraphs','(f)*','gap:(2): 1 more subsection']);
assert.deepEqual(lines.map(l=>l.depth),[0,1,1,1,0]);
const html=lawBodyHtml(info.section,s=>String(s).replace(/</g,'&lt;'));
assert.match(html,/ls-hl/);assert.doesNotMatch(html,/ls-foot/);assert.match(html,/espionage/);
// a reference to one paragraph alone marks only it
globalThis.readerState={payload:{readerData:{law_sections:sections,citations:[a,f]}}};
const lone=hoverCitationInfo({...a,offset_start:900,offset_end:950});
assert.equal(lone.section.lines.filter(l=>l.cited).length,1);
// the full view (Authorities) shows every paragraph, none folded, and notes nothing is hidden
const full=lawSectionView(a,sections,[a,f],false);
assert.equal(full.lines.filter(l=>l.gap).length,0);assert.equal(full.lines.filter(l=>l.cited).length,2);assert.equal(full.lines.length,9);
// a whole-section reference marks nothing and says so; long sections are cut to the first words
const whole=lawSectionView({...base,provision_index:0,authority_section_number:'34'},sections,null,true);
assert.equal(whole.whole,true);assert.deepEqual(whole.cited,[]);assert.equal(whole.lines.filter(l=>l.cited).length,0);
const wholeInfo=hoverCitationInfo({...base,id:3,provision_index:0,authority_section_number:'34',offset_start:1,offset_end:2});
assert.match(wholeInfo.label,/cited as a whole/);
// stored words are text, never markup
const tricky=JSON.parse(JSON.stringify(sections));tricky['7:0'].rows[2].text='<img src=x onerror=alert(1)>';
const trickyHtml=lawBodyHtml(lawSectionView(a,tricky,[a],false),esc);assert.ok(!trickyHtml.includes('<img'));
// none of the cited rows is in the section (a cut long section): the old one-row card, not a bare count
globalThis.readerState={payload:{readerData:{law_sections:sections,citations:[]}}};
assert.equal(lawSectionView({...base,provision_index:99},sections,null,true),null);
assert.equal(hoverCitationInfo({...base,provision_index:99,provision_text:'own words'}).section,undefined);
// honest notes where there is no section
assert.match(hoverCitationInfo({citation_kind:'statute',provenance:'v3',resolution_status:'could_not_determine'}).note,/could not tell/);
assert.match(hoverCitationInfo({citation_kind:'statute',provenance:'v3',resolution_status:'source_not_available'}).note,/does not hold the text/);
assert.match(hoverCitationInfo({citation_kind:'statute',provenance:'v3',resolution_status:'linked'}).note,/Named as a whole/);
assert.match(hoverCitationInfo({citation_kind:'statute',provenance:'statute_references'}).note,/not in the iLit library/);
"""


@needs_node
def test_the_page_script_shows_the_section_with_cited_words_marked_and_the_rest_folded(stored_law):
    probe = PROBE % json.dumps(_section_json(LAW))
    esc = "const esc=value=>String(value??'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}[c]));\n"
    res = subprocess.run(["node", "-e", esc + _script() + probe], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


@needs_node
def test_the_reader_script_still_parses_and_the_authorities_list_uses_the_section_view():
    js = Path("backend/pages/reader_v6.js")
    res = subprocess.run(["node", "--check", str(js)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    text = js.read_text(encoding="utf-8")
    assert "lawSectionView(b.rows[0],secs,b.rows,false)" in text and "lawBodyHtml(info.section,E,{link:true})" in text
    css = Path("backend/pages/reader_v6.css").read_text(encoding="utf-8")
    assert ".ls-hl" in css and ".reader-hover-tooltip.is-law" in css


# ---------------------------------------------------------------- 22 Dec 2026: changed since the decision, where it sits, official text
def test_amendment_history_reads_the_years_run_together_in_the_justice_notes():
    irpa_112 = ["2001, c. 27, s. 112; 2010, c. 8, s. 15; 2012, c. 17, ss. 38, 60, 84; 2015, c. 3, s. 114(E)2019, c. 29, s. 3082023, c. 32, s. 62(F)2026, c. 4, s. 52"]
    got = v3_read.amendment_history(irpa_112)
    assert [h["year"] for h in got] == [2001, 2010, 2012, 2015, 2019, 2023, 2026]
    assert [h["lang"] for h in got] == [None, None, None, "E", None, "F", None]
    regs = ["SOR/2004-167, s. 56; SOR/2018-61, s. 1SOR/2019-148, s. 1SOR/2022-142, s. 6"]
    assert [h["year"] for h in v3_read.amendment_history(regs)] == [2004, 2018, 2019, 2022]
    mixed = ["SOR/2016-136, s. 8(F)2023, c. 19, s. 212023, c. 32, s. 69"]
    assert [(h["year"], h["lang"]) for h in v3_read.amendment_history(mixed)] == [(2016, "F"), (2023, None), (2023, None)]
    assert [h["year"] for h in v3_read.amendment_history(["R.S., 1985, c. F-7, s. 18; 1990, c. 8, s. 4"])] == [1985, 1990]
    assert v3_read.amendment_history(None) == [] and v3_read.amendment_history([]) == []


def test_heading_path_keeps_numbered_headings_or_the_nearest_plain_one(monkeypatch):
    heads = {
        54: {"heading_index": 54, "parent_index": None, "label": "PART 2", "text": "Refugee Protection"},
        68: {"heading_index": 68, "parent_index": 54, "label": "DIVISION 3", "text": "Pre-removal Risk Assessment"},
        69: {"heading_index": 69, "parent_index": 68, "label": None, "text": "Protection"},
        5: {"heading_index": 5, "parent_index": None, "label": None, "text": "Humanitarian and Compassionate Considerations"},
    }
    monkeypatch.setattr(v3_read, "_rows", lambda db, sql, params: [heads[params["h"]]] if params["h"] in heads else [])
    assert v3_read._heading_path(None, 1, 69) == "Part 2 Refugee Protection \u203a Division 3 Pre-removal Risk Assessment"
    assert v3_read._heading_path(None, 1, 5) == "Humanitarian and Compassionate Considerations"
    assert v3_read._heading_path(None, 1, None) == ""


def test_linked_references_carry_the_justice_laws_link_and_charter_sections_are_named_as_the_charter(stored_law):
    from backend.reader_v3 import justice_laws_url

    assert justice_laws_url("acts/I-2.5", "112") == "https://laws-lois.justice.gc.ca/eng/acts/I-2.5/section-112.html"
    assert justice_laws_url("regulations/SOR-2002-227", "230") == "https://laws-lois.justice.gc.ca/eng/regulations/SOR-2002-227/section-230.html"
    assert justice_laws_url("acts/F-7", "18.1") == "https://laws-lois.justice.gc.ca/eng/acts/F-7/section-18.1.html"
    assert justice_laws_url("acts/I-2.5", None) == "https://laws-lois.justice.gc.ca/eng/acts/I-2.5/"
    assert justice_laws_url("const/1982", "7", "Constitution Act, 1982") == "https://laws-lois.justice.gc.ca/eng/const/FullText.html"
    assert justice_laws_url(None, "3") is None and justice_laws_url("treaty/x", "1") is None
    sections, keys = v3_read.law_sections(None, [_ref(1, 2, "34(1)(a)", LAW[2]["text"])])
    [irpa] = law_reference_responses([_ref(1, 2, "34(1)(a)", LAW[2]["text"], law_id="acts/I-2.5")], sections, keys)
    assert irpa.legislation_url == "https://laws-lois.justice.gc.ca/eng/acts/I-2.5/section-34.html"
    assert irpa.authority_document_url == "https://laws-lois.justice.gc.ca/eng/acts/I-2.5/"
    charter = _ref(2, 99, "7", "Everyone has the right to life", law_id="const/1982", provision_section="7",
                   law_title="Constitution Act, 1982", law_short_title=None)
    s35 = _ref(3, 98, "35(1)", "The existing aboriginal rights", law_id="const/1982", provision_section="35",
               law_title="Constitution Act, 1982", law_short_title=None)
    unplaced = _ref(4, None, "1(f)(a)", None, link_status="could_not_determine", law_version_id=None, law_title=None,
                    law_short_title=None, law_id=None, provision_text=None)
    out = law_reference_responses([charter, s35, unplaced])
    assert [r.authority_document_title for r in out] == ["Canadian Charter of Rights and Freedoms", "Constitution Act, 1982", None]
    assert out[2].legislation_url is None and out[2].authority_document_url is None


CHANGE_PROBE = """
const assert=require('node:assert/strict');
const today='September 30, 2026';
const h112=[{year:2001},{year:2010},{year:2012},{year:2015,lang:'E'},{year:2019},{year:2023,lang:'F'},{year:2026}];
let n=lawChangeNote(h112,'2006-11-17',today);
assert.equal(n.changed,true);
assert.equal(n.text,"This section was amended after this decision (2010, 2012, 2015, 2019, 2026). The text shown is today\u2019s, current to September 30, 2026.");
// a change to the French wording only is not a change to what the reader shows
n=lawChangeNote([{year:2001},{year:2023,lang:'F'}],'2006-01-01',today);
assert.equal(n.changed,false);assert.equal(n.text,'');
n=lawChangeNote([{year:2001},{year:2013}],'2019-05-02',today);
assert.equal(n.changed,false);assert.equal(n.text,'');
n=lawChangeNote([{year:2001},{year:2019}],'2019-05-02',today);
assert.equal(n.changed,true);assert.match(n.text,/the year of this decision/);
// the law that made an Act's section in the decision's year is not an amendment
assert.equal(lawChangeNote([{year:2019,made:true}],'2019-05-02',today).text,'');
// no amendment list or no decision date: no note at all
assert.equal(lawChangeNote([],'2019-05-02',today).text,'');
assert.equal(lawChangeNote(h112,'',today).text,'');
// the body shows where the section sits, the change note, and the link only when asked
const sections=%s;sections['7:0'].path='Part 1 \\u203a Division 4 Inadmissibility';sections['7:0'].history=h112;
const row={citation_kind:'statute',section_key:'7:0',provision_index:2,authority_section_number:'34(1)(a)',authority_document_title:'Immigration and Refugee Protection Act',statute_version_label:'2026-09-30',resolution_status:'linked',legislation_url:'https://laws-lois.justice.gc.ca/eng/acts/I-2.5/section-34.html',chunk_id:5,offset_start:1,offset_end:2};
globalThis.readerState={payload:{readerData:{law_sections:sections,citations:[row],case:{date:'2006-11-17'}}}};
const v=lawSectionView(row,sections,[row],true);
const hover=lawBodyHtml(v,esc),card=lawBodyHtml(v,esc,{link:true});
assert.match(hover,/ls-where/);assert.match(hover,/Division 4 Inadmissibility/);assert.match(hover,/ls-changed/);assert.match(hover,/amended after this decision \\(2010/);
assert.ok(!hover.includes('Justice Laws'));assert.match(card,/href="https:\\/\\/laws-lois\\.justice\\.gc\\.ca\\/eng\\/acts\\/I-2\\.5\\/section-34\\.html"/);
// an unplaced reference shows the decision's own words, never the old guessed law
const guess={citation_kind:'statute',provenance:'v3',resolution_status:'could_not_determine',citation_text:'subparagraphs 1(F)(a) and 1(F)(c)',normalized_citation:'Immigration and Refugee Protection Act, S.C. 2001, c. 27 s. 1(f)(a)',authority_section_number:'1(f)(a)'};
const g=hoverCitationInfo(guess);
assert.equal(g.kind,'Law not determined');assert.equal(g.title,'\\u201csubparagraphs 1(F)(a) and 1(F)(c)\\u201d');assert.equal(g.label,'');assert.match(g.note,/rather than a guess/);
assert.ok(!JSON.stringify(g).includes('Immigration and Refugee'));
// a law named as a whole lists the sections of it the decision cites
const regs={citation_kind:'statute',provenance:'v3',resolution_status:'linked',authority_document_title:'Immigration and Refugee Protection Regulations',authority_document_url:'https://laws-lois.justice.gc.ca/eng/regulations/SOR-2002-227/'};
const s165={...regs,id:9,authority_section_number:'165',provision_index:4},s230={...regs,id:10,authority_section_number:'230',provision_index:5};
globalThis.readerState={payload:{readerData:{citations:[regs,s165,s230,{...s230,id:11}]}}};
const w=hoverCitationInfo(regs);
assert.equal(w.label,'Named as a whole here');assert.equal(w.note,'Sections of it this decision cites: s. 165 \\u00b7 s. 230');assert.equal(w.url,regs.authority_document_url);
"""


@needs_node
def test_the_card_says_whether_the_section_changed_since_the_decision_and_shows_no_guessed_law(stored_law):
    probe = CHANGE_PROBE % json.dumps(_section_json(LAW))
    esc = "const esc=value=>String(value??'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}[c]));\n"
    res = subprocess.run(["node", "-e", esc + _script() + probe], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_the_first_note_of_an_acts_section_is_marked_as_the_law_that_made_it(stored_law, monkeypatch):
    monkeypatch.setitem(LAW[0], "notes", ["2001, c. 27, s. 34", "2013, c. 16, s. 13"])
    act, _ = v3_read.law_sections(None, [_ref(1, 2, "34(1)(a)", LAW[2]["text"], law_id="acts/I-2.5")])
    assert act["7:0"]["history"] == [{"year": 2001, "lang": None, "made": True}, {"year": 2013, "lang": None}]
    reg, _ = v3_read.law_sections(None, [_ref(1, 2, "34(1)(a)", LAW[2]["text"], law_id="regulations/SOR-2002-227")])
    assert reg["7:0"]["history"] == [{"year": 2001, "lang": None}, {"year": 2013, "lang": None}]  # a regulation's notes list amendments only
