"""Live Analysis page: the case reader's markup view for a document the user brings.

The page is the site's own research page (same header, navigation, styles and reader code), with a
Workbench view where a DOCX, text PDF or pasted text is read in memory and shown in the reader's
markup mode. Nothing is stored and no model is called; see ``backend/live_reader.py``.
"""

from __future__ import annotations

import re

from .. import issue_match
from .data_explorer import data_explorer_page_html
from .live_analysis_matches import MATCH_HTML, SCRIPT as MATCH_SCRIPT, STYLE as MATCH_STYLE

PANEL_HTML = r'''<section id="liveAnalysisPanel" class="panel-card search-layout live-analysis-panel" hidden>
<div class="page-header"><div class="eyebrow">Workbench</div><h2>Live Analysis</h2><p>Bring a memo, factum or decision and read it the way the case reader shows a decision: its case citations and statute references marked in the text, with the cited paragraph, the Act's provision text and the library's cited-by counts in the margin.</p></div>
<div class="la-privacy" role="note"><strong>Not stored, no AI.</strong> The document is read in memory for this request and discarded. It is never saved to the library and never sent to any model. Only the existing rule-based citation and statute checks run, against the library as it already is.</div>
<div class="la-inputs">
<div class="la-dropRow"><label class="la-drop" id="laDrop"><input id="laFile" type="file" accept=".docx,.pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/pdf"><strong id="laFileLabel">Choose a DOCX or text PDF</strong><span>or drop it here. Up to 10 MB. Scanned PDFs are not read.</span></label><div class="la-moa" id="laMoa" draggable="true" tabindex="0" role="button" aria-label="MOCK MOA: fictional sample memo. Drag it into the drop box, or press Enter to load it." title="Drag into the drop box (or click) to analyse the built-in fictional sample"><svg width="44" height="54" viewBox="0 0 44 54" aria-hidden="true"><path d="M4 2h26l10 10v40H4z" fill="#fff" stroke="currentColor" stroke-width="2"/><path d="M30 2v10h10" fill="none" stroke="currentColor" stroke-width="2"/><path d="M10 22h24M10 30h24M10 38h16" stroke="currentColor" stroke-width="2"/></svg><strong>MOCK MOA</strong><span>fictional sample<br>drag into the box</span></div></div>
<div class="la-or">or paste text</div>
<label class="la-paste"><span class="la-sr">Pasted text</span><textarea id="laText" rows="7" placeholder="Paste the text of a memo or decision here. Blank lines separate paragraphs."></textarea></label>
</div>
<div class="la-actions"><button type="button" class="la-go" id="laAnalyze" disabled>Read document</button><button type="button" class="la-clear" id="laClear">Clear</button><span class="la-status" id="laStatus" role="status">Nothing selected yet</span></div>
<div class="la-error" id="laError" role="alert" hidden></div>
<p class="la-note">Headings and paragraph numbers in an uploaded document are worked out from line shape (a heuristic), not read from the file's own styles. The case information panels that rely on a stored decision (judge and discussion units) are not available for your own text.</p>
</section>
'''

STYLE = r'''<style>
.live-analysis-panel .la-privacy{margin:14px 0;padding:11px 14px;border:1px solid var(--border);border-left:3px solid var(--blue,#2563eb);border-radius:4px;background:var(--surface-alt);font-size:14px;line-height:1.55}
.la-inputs{display:grid;grid-template-columns:minmax(0,1fr);gap:10px;max-width:820px}
.la-dropRow{display:flex;gap:14px;align-items:stretch}.la-dropRow .la-drop{flex:1 1 auto;min-width:0}.la-moa{flex:0 0 130px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;padding:10px;border:1.5px solid var(--border);border-radius:6px;background:var(--surface-alt);color:var(--blue,#2563eb);cursor:grab;text-align:center;user-select:none}.la-moa strong{font-size:14px;color:var(--text,inherit)}.la-moa span{font-size:12px;color:var(--muted)}.la-moa:focus{outline:2px solid var(--blue,#2563eb)}@media(max-width:560px){.la-dropRow{flex-direction:column}.la-moa{flex-basis:auto}}
.la-drop{display:block;padding:22px 18px;border:1.5px dashed var(--border);border-radius:6px;background:var(--surface);text-align:center;cursor:pointer}
.la-drop.is-drag,.la-drop:focus-within{border-color:var(--blue,#2563eb);background:var(--surface-alt)}
.la-drop input{position:absolute;opacity:0;width:1px;height:1px}
.la-drop strong{display:block;font-size:16px}.la-drop span{display:block;margin-top:4px;color:var(--muted);font-size:14px}
.la-or{color:var(--muted);font-size:14px;text-align:center}
.la-paste textarea{width:100%;box-sizing:border-box;padding:10px 12px;border:1px solid var(--border);border-radius:6px;font:15px/1.55 var(--sans,Arial,sans-serif);background:var(--surface);color:var(--text);resize:vertical}
.la-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.la-actions{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin:14px 0}
.la-go,.la-clear{padding:8px 16px;border-radius:5px;border:1px solid var(--border);font:600 14px var(--sans,Arial,sans-serif);cursor:pointer;background:var(--surface);color:var(--text)}
.la-go{background:var(--blue,#2563eb);border-color:var(--blue,#2563eb);color:#fff}.la-go:disabled{opacity:.5;cursor:not-allowed}
.la-status{color:var(--muted);font-size:14px}.la-error{margin:0 0 10px;padding:9px 12px;border:1px solid #e3b5b5;border-radius:4px;background:#fdf1f1;color:#8a1f1f;font-size:14px}
.la-note{max-width:820px;color:var(--muted);font-size:13px;line-height:1.55}
html.wb-embedded .topbar,html.wb-embedded #researchViews{display:none!important}
html.wb-embedded .center-pane{padding-top:12px}
/* inside an auto-sizing frame, 100vh is the frame's own height, so the reader grew the frame and the frame grew the reader, forever; a fixed pixel height set from the outer window breaks that loop */
html.la-framed body.live-doc-open .inline-case-reader{height:var(--la-reader-h,640px)!important}
body.live-doc-open #v6Kicker:not(:has(.v6-pill)){display:none}
body.live-doc-open #v6Kicker .v6-court,body.live-doc-open #v6Kicker [data-v6-copy],body.live-doc-open #v6Card .v6-stat[data-v6-go="intel"]{display:none}
.la-tools{padding:6px 14px 8px;flex-wrap:wrap;align-items:center;gap:8px;margin:10px 0 0}
body .reader-head>#laTools#laTools.la-tools{display:flex!important}
.la-tools button{padding:6px 12px;border:1px solid var(--border);border-radius:5px;background:var(--surface);font:600 13px var(--sans,Arial,sans-serif);cursor:pointer;color:var(--text)}
.la-tools button:hover{border-color:var(--teal,#176c68);color:var(--teal,#176c68)}
.la-tools .la-msg{color:var(--muted);font-size:13px}
.la-modal{position:fixed;inset:0;z-index:80;display:flex;align-items:center;justify-content:center;padding:18px;background:rgba(32,37,34,.45)}
.la-modal[hidden]{display:none}
.la-dialog{display:flex;flex-direction:column;width:min(980px,100%);max-height:88vh;border:1px solid var(--border);border-radius:6px;background:var(--surface);box-shadow:0 20px 50px rgba(0,0,0,.25)}
.la-dialog header{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 16px;border-bottom:1px solid var(--border)}
.la-dialog h3{margin:0;font:600 19px var(--sans,Arial,sans-serif)}
.la-dialog .la-scroll{overflow:auto;padding:0 16px 14px}
.la-table{width:100%;min-width:560px;border-collapse:collapse;font-size:14px}
.la-table th{position:sticky;top:0;padding:9px 8px;background:var(--surface);border-bottom:1px solid var(--border);text-align:left;color:var(--muted);font-size:12px;letter-spacing:.06em;text-transform:uppercase}
.la-table td{padding:8px;border-bottom:1px solid var(--border);vertical-align:top}
.la-yes{color:#115450;font-weight:600}.la-no{color:var(--muted)}
.la-foot{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:10px 16px;border-top:1px solid var(--border)}
body.live-doc-open [data-side-tab="about"],body.live-doc-open [data-side-tab="structure"],body.live-doc-open [data-mk-act="export"],body.live-doc-open #readerViewToggle,body.live-doc-open #readerCompareLink,body.live-doc-open #readerCopyCite,body.live-doc-open #readerFormatToggle,body.live-doc-open #readerPrintCitation{display:none!important}
@media(max-width:700px){body.live-doc-open #decisionMeta,body.live-doc-open #decisionEyebrow{display:none}body.live-doc-open .v6-facts-strip{overflow-x:auto;max-width:100%}.la-tools{padding:6px 12px}.la-tools button{padding:5px 9px;font-size:12px}}
</style>
'''

SCRIPT = r'''<script>
/* Live Analysis: send the document to /live-analysis/reader, then show the reader's markup view over the result. */
if(window.self!==window.top)document.documentElement.classList.add('wb-embedded');
(function(){
const $=id=>document.getElementById(id);
const panel=$('liveAnalysisPanel'),file=$('laFile'),text=$('laText'),go=$('laAnalyze'),status=$('laStatus'),err=$('laError'),drop=$('laDrop');
if(!panel)return;
let chosen=null;
const showError=m=>{err.textContent=m||'';err.hidden=!m};
function refresh(){go.disabled=!(chosen||text.value.trim());status.textContent=chosen?`${chosen.name} · ${(chosen.size/1048576).toFixed(2)} MB`:(text.value.trim()?'Pasted text ready':'Nothing selected yet')}
function choose(f){chosen=f||null;$('laFileLabel').textContent=chosen?chosen.name:'Choose a DOCX or text PDF';if(chosen)text.value='';refresh();showError('')}
file.addEventListener('change',()=>choose(file.files[0]));
text.addEventListener('input',()=>{if(text.value.trim()&&chosen){chosen=null;file.value='';$('laFileLabel').textContent='Choose a DOCX or text PDF'}refresh()});
['dragenter','dragover'].forEach(n=>drop.addEventListener(n,e=>{e.preventDefault();drop.classList.add('is-drag')}));
['dragleave','drop'].forEach(n=>drop.addEventListener(n,e=>{e.preventDefault();drop.classList.remove('is-drag')}));
drop.addEventListener('drop',e=>{const f=e.dataTransfer&&e.dataTransfer.files[0];if(f){choose(f);return}if(e.dataTransfer&&e.dataTransfer.types.includes('text/x-mock-moa'))loadMoa()});
const moa=$('laMoa');
async function loadMoa(){try{const r=await fetch('/site-tour/sample-memo.docx');if(!r.ok)throw 0;const b=await r.blob();choose(new File([b],'MOCK MOA (fictional sample).docx',{type:b.type||'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}));analyze()}catch(e){showError('The sample could not be loaded.')}}
if(moa){moa.addEventListener('dragstart',e=>{e.dataTransfer.setData('text/x-mock-moa','1');e.dataTransfer.effectAllowed='copy'});moa.addEventListener('click',loadMoa);moa.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();loadMoa()}})}
$('laClear').addEventListener('click',()=>{chosen=null;file.value='';text.value='';refresh();showError('');if(!$('caseReaderPanel').hidden)closeDecisionReader()});
async function analyze(){
  showError('');go.disabled=true;status.textContent='Reading the document…';
  try{
    let response;
    if(chosen){const body=new FormData();body.append('file',chosen);response=await fetch('/live-analysis/reader',{method:'POST',body})}
    else response=await fetch('/live-analysis/reader-text',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:text.value,title:'Pasted text'})});
    if(!response.ok){let d='The document could not be read.';try{const j=await response.json();if(j&&j.detail)d=typeof j.detail==='string'?j.detail:d}catch(e){}throw new Error(d)}
    open(await response.json());
    status.textContent='';
  }catch(e){showError(e.message||'The document could not be read.')}
  finally{refresh()}
}
go.addEventListener('click',analyze);

/* Authority table: every distinct authority the document cites, with library status, as a table and a CSV. */
const escHtml=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let lastData=null;
function authorityRows(data){
  const map=new Map();
  (data.citations||[]).forEach(c=>{
    const statute=c.citation_kind==='statute';
    const key=(statute?'s|':'c|')+String(c.normalized_citation||c.citation_text||'').toLowerCase();
    let row=map.get(key);
    if(!row){row={kind:statute?'Statute':'Case',text:c.citation_text||'',title:c.target_title||'',caseId:c.target_case_id||null,inLibrary:statute?!c.unresolved:c.target_case_id!=null,mentions:0};map.set(key,row)}
    row.mentions+=1;
    if(!row.title&&c.target_title)row.title=c.target_title;
  });
  return [...map.values()].sort((a,b)=>(a.kind===b.kind?0:a.kind==='Case'?-1:1)||b.mentions-a.mentions);
}
function csvCell(v){let t=String(v??'');if(/^[=+\-@\t\r]/.test(t))t="'"+t;return /[",\n]/.test(t)?'"'+t.replace(/"/g,'""')+'"':t}
function authorityCsv(rows){return ['Kind,Citation as written,Title in library,In library,Mentions,Case ID'].concat(rows.map(r=>[r.kind,r.text,r.title,r.inLibrary?'Yes':'No',r.mentions,r.caseId||''].map(csvCell).join(','))).join('\r\n')}
function downloadCsv(rows,name){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['﻿'+authorityCsv(rows)],{type:'text/csv'}));a.download=name;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},400)}
function ensureModal(){
  let m=$('laModal');if(m)return m;
  m=document.createElement('div');m.id='laModal';m.className='la-modal';m.hidden=true;
  m.innerHTML='<div class="la-dialog" role="dialog" aria-modal="true" aria-labelledby="laModalTitle"><header><h3 id="laModalTitle">Authorities in this document</h3><button type="button" class="la-clear" id="laModalClose">Close</button></header><div class="la-scroll" id="laModalBody"></div><div class="la-foot" id="laModalFoot"></div></div>';
  document.body.appendChild(m);
  m.addEventListener('click',e=>{if(e.target===m)m.hidden=true});
  m.querySelector('#laModalClose').addEventListener('click',()=>{m.hidden=true});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')m.hidden=true});
  return m;
}
async function saveCasesToWorkbench(rows,msg){
  const ids=[...new Set(rows.filter(r=>r.caseId).map(r=>r.caseId))];
  if(!ids.length){msg.textContent='No library cases found to save.';return}
  msg.textContent='Saving…';let ok=0;
  for(const id of ids){
    const r=await fetch('/workbench/api/pins',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({case_id:id})});
    if(r.status===401){msg.textContent='Sign in on the Workbench home first, then try again.';return}
    if(r.ok)ok+=1;
  }
  msg.textContent=`Saved ${ok} of ${ids.length} library cases to your pinned decisions.`;
}
function showAuthorities(){
  if(!lastData)return;
  const rows=authorityRows(lastData),m=ensureModal();
  const cases=rows.filter(r=>r.kind==='Case'),acts=rows.filter(r=>r.kind==='Statute');
  $('laModalBody').innerHTML=rows.length?`<p class="la-note">${cases.length} distinct case citation${cases.length===1?'':'s'} (${cases.filter(r=>r.inLibrary).length} in the library) and ${acts.length} statute reference${acts.length===1?'':'s'}. Citations are matched by fixed rules, so read them against the document.</p><table class="la-table"><thead><tr><th>Kind</th><th>As written</th><th>In the library</th><th>Mentions</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${r.kind}</td><td>${escHtml(r.text)}${r.title?`<div class="la-note">${escHtml(r.title)}</div>`:''}</td><td>${r.caseId?`<a class="la-yes" href="/data-explorer?tab=search&case_id=${r.caseId}" target="_blank" rel="noopener">Open case</a>`:r.inLibrary?'<span class="la-yes">Yes</span>':'<span class="la-no">Not found</span>'}</td><td>${r.mentions}</td></tr>`).join('')}</tbody></table>`:'<p class="la-note">No case or statute citations were found in this document.</p>';
  const foot=$('laModalFoot');
  foot.innerHTML='<button type="button" class="la-clear" id="laCsv">Download CSV</button><button type="button" class="la-clear" id="laPinAll">Save library cases to Workbench</button><span class="la-status" id="laPinMsg"></span>';
  $('laCsv').onclick=()=>downloadCsv(rows,'authorities.csv');
  $('laPinAll').onclick=()=>saveCasesToWorkbench(rows,$('laPinMsg'));
  m.hidden=false;$('laModalClose').focus();
}
function setTools(data){
  lastData=data;
  let bar=$('laTools');
  if(!bar){bar=document.createElement('div');bar.id='laTools';bar.className='la-tools';const toolbar=$('caseReaderPanel').querySelector('.reader-toolbar');(toolbar?toolbar.before.bind(toolbar):$('decisionTarget').before.bind($('decisionTarget')))(bar)}
  bar.innerHTML='<button type="button" id="laAuth">Authority table</button><button type="button" id="laAuthCsv">Download authorities CSV</button>';
  $('laAuth').onclick=showAuthorities;
  $('laAuthCsv').onclick=()=>downloadCsv(authorityRows(lastData),'authorities.csv');
}
function clearTools(){const bar=$('laTools');if(bar)bar.remove();lastData=null}
function fitFramed(){try{if(window.self===window.top)return;document.documentElement.classList.add('la-framed');const r=$('caseReaderPanel').getBoundingClientRect(),top=r.top+window.scrollY;document.documentElement.style.setProperty('--la-reader-h',Math.max(480,Math.round(window.top.innerHeight-top-150))+'px')}catch(e){}}
try{if(window.self!==window.top)window.top.addEventListener('resize',()=>{if(document.body.classList.contains('live-doc-open'))fitFramed()})}catch(e){}
function tellWorkbench(on){try{if(window.self!==window.top)window.parent.postMessage({ilitLive:on?'open':'close'},location.origin)}catch(e){}}
function open(data){
  setTools(data);
  const reader=$('caseReaderPanel');
  document.body.classList.add('live-doc-open');tellWorkbench(true);
  readerState.caseId=null;readerState.payload={item:data.item,citations:data.citations,readerData:data.readerData};readerState.formatted=true;readerState.mode='normalized';
  $('decisionTitle').textContent=data.filename;
  const s=data.summary||{};
  try{console.info('Live Analysis library lookup',{failed:!!s.library_lookup_failed,error:s.library_lookup_error||null,ms:s.library_lookup_ms,cases:s.case_citations,inLibrary:s.resolved_case_citations})}catch(e){}
  $('decisionEyebrow').textContent=(data.decision?'Your decision':'Your document')+' · read in memory, not stored';
  const d=data.decision||null;
  const decisionPills=d?[d.citation,d.docket?'Docket '+d.docket:'',d.date,d.judge,d.outcome?'Outcome (rules): '+d.outcome:'',d.case_type&&window.CASE_TYPE_PARKED===false?'Type (rules): '+d.case_type.label+(d.case_type.provision?' ('+d.case_type.provision+')':''):''].filter(Boolean):[];
  $('decisionMeta').innerHTML=decisionPills.map(v=>`<span class="meta-pill">${escHtml(v)}</span>`).concat([`${s.paragraphs} paragraphs`,`${s.case_citations} case citation${s.case_citations===1?'':'s'} (${s.resolved_case_citations} in the library)`,`${s.statute_references} statute reference${s.statute_references===1?'':'s'}`].concat(s.library_lookup_failed?['Library could not be checked: '+(s.library_lookup_error||'unknown error')]:[]).map(v=>`<span class="meta-pill">${v}</span>`)).join('');
  $('decisionTarget').replaceChildren();
  sideState.caseId=null;sideState.tab='authorities';sideState.linkedId=null;
  const back=reader.querySelector('.return-to-results');if(back)back.innerHTML='&larr; Back to Live Analysis';
  panel.hidden=true;$('searchPanel').hidden=true;reader.hidden=false;
  setReaderMode('normalized');
  const toggle=$('readerMarkupToggle');if(toggle&&toggle.getAttribute('aria-pressed')==='true')toggle.click();
  fitFramed();reader.scrollIntoView({block:'start'});
}
/* A library case opens in a new tab so the uploaded document (held only in this page) is not lost. */
document.addEventListener('click',e=>{
  const foot=e.target.closest&&e.target.closest('[data-mk-foot="open-case"]');
  if(!foot||!document.body.classList.contains('live-doc-open'))return;
  e.preventDefault();e.stopImmediatePropagation();
  window.open('/data-explorer?tab=search&case_id='+encodeURIComponent(foot.dataset.mkArg),'_blank','noopener');
},true);
const previousClose=closeDecisionReader;
closeDecisionReader=function(){
  previousClose.apply(this,arguments);
  if(!document.body.classList.contains('live-doc-open'))return;
  document.body.classList.remove('live-doc-open');tellWorkbench(false);clearTools();
  $('searchPanel').hidden=true;panel.hidden=false;
  const back=$('caseReaderPanel').querySelector('.return-to-results');if(back)back.innerHTML='&larr; Back to case results';
};
refresh();
})();
</script>
'''


def _replace_once(html: str, old: str, new: str) -> str:
	if html.count(old) != 1:
		raise RuntimeError(f"live analysis page: expected one occurrence of {old[:60]!r}, found {html.count(old)}")
	return html.replace(old, new, 1)


_MAIN_BAR = (
	'<header class="topbar">\n'
	'<a class="brand-home" id="brandHome" href="/data-explorer?tab=about&amp;group=info" title="Back to Home" aria-label="ILIT, Immigration Litigation Intelligence System: back to Home"><span class="brand-name">ILIT</span><span class="brand-sub">Immigration Litigation Intelligence System</span></a>\n'
	'<nav class="research-nav primary-groups" aria-label="Primary navigation">\n'
	'<a class="primary-link" href="/data-explorer?tab=about&amp;group=info">Home</a>\n'
	'<a class="primary-link" href="/data-explorer?tab=search&amp;group=research">Research</a>\n'
	'<a class="primary-link" href="/data-explorer?tab=judge-profile&amp;group=intel">Intelligence / Statistics</a>\n'
	'<a class="primary-link active" href="/workbench" aria-current="page">Workbench</a>\n'
	'<a class="primary-link" data-nav-extra href="/data-explorer?tab=soon-themes&amp;group=lab">Lab</a>\n'
	'<button type="button" class="site-experimental-toggle" id="siteExperimentalToggle" aria-pressed="false" title="One click turns all experimental features on or off: development tabs, Testing, units, Find the unit and unfinished reader tools">Experimental: off</button>\n'
	"</nav>\n</header>"
)
_MAIN_BAR_STYLE = (
	"<style>.topbar .brand-home{display:flex;align-items:baseline;gap:13px;margin:0 auto 0 0;padding:6px 10px;border-radius:6px;color:inherit;text-decoration:none;min-width:0}"
	".topbar .brand-home:hover{background:#f1efe6}.topbar .primary-groups{margin-left:auto}"
	".research-nav a.primary-link{display:flex;align-items:center;justify-content:center;min-width:72px;min-height:40px;padding:8px 12px;border-radius:5px;color:var(--muted);font-size:12px;font-weight:600;text-decoration:none}"
	".research-nav a.primary-link:hover{color:var(--teal)}.research-nav a.primary-link.active{background:var(--ink);color:#fff}"
	".ilit-demo a[data-nav-extra]{display:none}html.wb-embedded .topbar{display:none!important}"
	"@media(max-width:600px){.topbar .brand-home{flex-basis:100%;margin:0}.topbar .primary-groups{margin-left:0}}</style>"
)


def live_analysis_page_html(issue_matches: bool | None = None) -> str:
	"""The page. ``issue_matches`` forces the decided-issue search on or off; ``None`` follows the server setting."""
	from ..judge_feature import hide_judge_profiles_in_page

	html = hide_judge_profiles_in_page(data_explorer_page_html(pitch_navigation=False))
	# Same top bar as the main site; the tabs are plain links, so this page keeps its own tab handling.
	html = re.sub(r'<header class="topbar">.*?</header>', lambda _m: _MAIN_BAR, html, count=1, flags=re.S)
	html = _replace_once(
		html,
		'<span class="tab tab-coming-soon" data-nav-group="workbench" aria-disabled="true" title="Live Analysis is coming soon" hidden>Live Analysis</span>',
		'<button class="tab" type="button" data-nav-group="workbench" data-tab="live-analysis" aria-pressed="false" aria-controls="liveAnalysisPanel" hidden>Live Analysis</button>',
	)
	html = _replace_once(html, "workbench:'workbenchPanel',", "workbench:'workbenchPanel','live-analysis':'liveAnalysisPanel',")
	html = _replace_once(html, "workbench:['workbench'],", "workbench:['workbench','live-analysis'],")
	# This page opens on its own view; the research page's default is Research.
	html = _replace_once(
		html,
		"activateResearchTab(params.get('tab')||(researchGroups[group]?lastGroupTabs[group]:([...params.keys()].length?'search':'about')),false)",
		"activateResearchTab(params.get('tab')||(researchGroups[group]?lastGroupTabs[group]:'live-analysis'),false)",
	)
	# The decided-issue search is off unless CASELIBRARY_ISSUE_MATCHES_ENABLED=1; with it off the page is unchanged.
	matches = issue_match.is_enabled() if issue_matches is None else issue_matches
	panel_html = PANEL_HTML.replace("</section>", MATCH_HTML + "</section>", 1) if matches else PANEL_HTML
	html = _replace_once(html, '<section id="caseReaderPanel"', panel_html + '<section id="caseReaderPanel"')
	# This page reads your document in markup mode, so the paused-markup lock on the case reader is lifted here.
	html = _replace_once(html, ' data-coming-soon disabled aria-disabled="true" title="Markup mode is coming soon"', ' title="Markup mode: the decision with notes in the margin"')
	html = _replace_once(html, "<title>Immigration Litigation Intelligence Tool | iLIT</title>", "<title>Live Analysis | iLIT</title>")
	html = html.replace("</head>", _MAIN_BAR_STYLE + STYLE + (MATCH_STYLE if matches else "") + "</head>", 1)
	return html.replace("</body>", SCRIPT + (MATCH_SCRIPT if matches else "") + "</body>", 1)
