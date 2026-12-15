"""Workbench library page: the analyst's saved decisions, why each was saved, notes and paragraph notes.

Shown at ``/workbench`` to visitors of the research demo (``ILIT_RESEARCH_DEMO=1``) and always at
``/workbench/library``. The older Workbench page (case list, deadlines, live analysis, de-identifier) is kept
unchanged at ``/workbench/classic``. Everything is drawn from ``/workbench/api/pins*``; nothing is sent to a
model or an outside service.
"""

from __future__ import annotations

_PAGE = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Library | iLIT</title>
<link rel="stylesheet" href="/fonts/fonts-892db3.css">
<style>
:root{--bg:#f1efe8;--surface:#fffef9;--border:#d8d5ca;--text:#202522;--ink:#202522;--teal:#176c68;--tint:#eef4f2}
*{box-sizing:border-box}html,body{margin:0;min-height:100%}
body{background:var(--bg);color:var(--text);font:16px/1.5 "IBM Plex Sans",sans-serif}
button,input,select,textarea{font:inherit;color:inherit}
a{color:var(--teal)}
:focus-visible{outline:2px solid var(--teal);outline-offset:2px}
.hidden{display:none!important}
.topbar{display:flex;align-items:center;flex-wrap:wrap;gap:16px;min-height:68px;padding:10px 28px;border-bottom:1px solid var(--border);background:var(--surface)}
.brand{margin-right:auto;display:flex;align-items:baseline;gap:14px;color:inherit;text-decoration:none}
.brand-name{font:700 28px/1 "Newsreader",serif}.brand-sub{font-size:15px}
.topnav{display:flex;gap:8px}
.topnav a{padding:10px 16px;border-radius:5px;color:var(--text);font-size:15px;font-weight:600;text-decoration:none}
.topnav a.active{background:var(--ink);color:#fff}
.who{font-size:15px}.who button{border:0;background:none;color:var(--teal);text-decoration:underline;cursor:pointer;padding:0 0 0 8px}
main{padding:24px 32px 48px}
.titlebar{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:18px}
h1{margin:0;font:600 34px/1.1 "Newsreader",serif}
.search{width:480px;max-width:100%;padding:11px 14px;background:#fff;border:1px solid var(--border);border-radius:5px}
.grid{display:grid;grid-template-columns:250px minmax(0,1fr) 520px;gap:28px;align-items:start}
.side .row{display:flex;justify-content:space-between;width:100%;padding:8px 10px;border:0;background:none;text-align:left;border-radius:5px;cursor:pointer}
.side .row.on{background:#e4e2d8;font-weight:700}
.side h3{margin:18px 10px 6px;font-size:15px;font-weight:700;letter-spacing:.06em}
.side .link{display:block;padding:8px 10px;color:var(--teal);font-weight:600;background:none;border:0;cursor:pointer}
.side input{width:100%;padding:8px 10px;border:1px solid var(--border);border-radius:5px;background:#fff}
.listhead{display:flex;justify-content:space-between;align-items:baseline;padding-bottom:8px;border-bottom:2px solid var(--ink)}
.listhead b{font:600 24px/1.2 "Newsreader",serif}.listhead span{font-size:16px}
.items{background:var(--surface);border:1px solid var(--border);border-top:0}
.item{display:block;width:100%;text-align:left;padding:15px 20px;border:0;border-bottom:1px solid var(--border);background:none;cursor:pointer}
.item.on{background:var(--tint)}
.item .t{font:600 21px/1.3 "Newsreader",serif}
.item div{margin-top:3px}.item .t{margin-top:0}
.item .more{color:var(--teal);font-weight:600}
.empty{padding:24px 20px;font-size:17px}
.detail{background:var(--surface);border:1px solid var(--border);padding:24px 26px}
.detail h2{margin:0;font:600 26px/1.25 "Newsreader",serif}
.detail .meta{margin:4px 0 14px}
.btn{display:inline-block;padding:9px 16px;border-radius:5px;border:1px solid var(--border);background:var(--surface);font-weight:700;font-size:15px;cursor:pointer;text-decoration:none;color:var(--text)}
.btn.ink{background:var(--ink);color:#fff;border-color:var(--ink)}
.lbl{display:flex;justify-content:space-between;align-items:baseline;margin:24px 0 6px;font-weight:700}
.lbl span{font-weight:400;color:var(--teal)}
textarea{width:100%;padding:12px 14px;background:#fff;border:1px solid var(--border);border-radius:5px;resize:vertical;line-height:1.5}
.pn{border-top:1px solid var(--border);padding:10px 0}
.pn blockquote{margin:8px 0;padding:2px 0 2px 14px;border-left:3px solid var(--ink);font:500 18px/1.55 "Newsreader",serif}
.pn .rm{border:0;background:none;color:var(--teal);font-weight:600;cursor:pointer;padding:0;margin-left:12px}
.foot{display:flex;gap:14px;align-items:center;margin-top:26px;padding-top:16px;border-top:1px solid var(--border)}
.foot select{padding:8px 10px;border:1px solid var(--border);border-radius:5px;background:#fff}
.foot .danger{margin-left:auto;border:0;background:none;color:#a4412b;font-weight:600;cursor:pointer}
.signin{max-width:560px;background:var(--surface);border:1px solid var(--border);padding:26px 28px}
.signin h2{margin:0 0 8px;font:600 26px/1.2 "Newsreader",serif}
.signin input{width:100%;padding:11px 14px;margin:12px 0;border:1px solid var(--border);border-radius:5px;background:#fff}
.err{color:#a4412b;font-weight:600;min-height:1.5em}
@media(max-width:1100px){.grid{grid-template-columns:minmax(0,1fr)}}
</style>
</head>
<body>
<header class="topbar">
<a class="brand" href="/data-explorer?tab=about&group=info"><span class="brand-name">ILIT</span><span class="brand-sub">Immigration Litigation Intelligence Tool</span></a>
<nav class="topnav" aria-label="Primary navigation"><a href="/data-explorer?tab=about">Home</a><a href="/data-explorer?tab=search">Research</a><a href="/workbench" class="active" aria-current="page">Workbench</a></nav>
<div class="who hidden" id="who"><span>Signed in as <b id="whoName"></b></span><button id="signOut" type="button">Sign out</button></div>
</header>
<main>
<section id="signin" class="hidden"><div class="signin">
<h2>Open your library</h2>
<div>Enter your name. There is no password yet: anyone who enters the same name sees the same library.</div>
<input id="nameIn" maxlength="60" placeholder="Your name" autocomplete="off" aria-label="Your name">
<div class="err" id="signErr"></div>
<button class="btn ink" id="signGo" type="button">Open my library</button>
</div></section>
<section id="lib" class="hidden">
<div class="titlebar"><h1>Library</h1><input class="search" id="q" type="search" placeholder="Search saved decisions and notes" aria-label="Search saved decisions and notes"></div>
<div class="grid">
<nav class="side" id="side" aria-label="Collections"></nav>
<section><div class="listhead"><b id="listTitle">All saved</b><span id="listCount"></span></div><div class="items" id="items"></div></section>
<aside id="detail"></aside>
</div>
</section>
</main>
<script>
(function(){
const $=id=>document.getElementById(id);
const E=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let pins=[],folder='all',sel=null,detail=null,query='',extra=[];
try{extra=JSON.parse(localStorage.getItem('ilit_wb_collections')||'[]')}catch(e){}
async function api(url,opt){const r=await fetch(url,opt);let j=null;try{j=await r.json()}catch(e){}if(!r.ok)throw new Error((j&&j.detail)||'Something went wrong. Try again.');return j}
const send=(m,url,body)=>api(url,{method:m,headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
function dateText(d){if(!d)return '';const x=new Date(d+'T12:00:00');return isNaN(x)?d:x.toLocaleDateString('en-CA',{year:'numeric',month:'short',day:'numeric'})}
function meta(p){return [p.citation,p.court,dateText(p.date)].filter(Boolean).map(E).join(' &middot; ')+(p.outcome?' &middot; <b>'+E(p.outcome)+'</b>':'')}
function folders(){return [...new Set([...pins.map(p=>p.folder),...extra].filter(Boolean))].sort((a,b)=>a.localeCompare(b))}
function visible(){const q=query.trim().toLowerCase();return pins.filter(p=>(folder==='all'||(folder==='unfiled'?!p.folder:p.folder===folder))&&(!q||[p.title,p.citation,p.why,p.notes].join(' ').toLowerCase().includes(q)))}
function renderSide(){
  const fs=folders(),unf=pins.filter(p=>!p.folder).length;
  const row=(k,label,n)=>`<button class="row ${folder===k?'on':''}" data-f="${E(k)}"><span>${E(label)}</span><span>${n}</span></button>`;
  $('side').innerHTML=row('all','All saved',pins.length)+(unf&&unf!==pins.length?row('unfiled','Unfiled',unf):'')+(fs.length?'<h3>COLLECTIONS</h3>'+fs.map(f=>row(f,f,pins.filter(p=>p.folder===f).length)).join(''):'')+'<button class="link" id="newColl" type="button">New collection</button>';
  $('side').querySelectorAll('[data-f]').forEach(b=>b.onclick=()=>{folder=b.dataset.f;sel=null;detail=null;render()});
  $('newColl').onclick=()=>{$('newColl').outerHTML='<input id="newName" maxlength="80" placeholder="Name, then Enter" aria-label="New collection name">';const i=$('newName');i.focus();i.onkeydown=e=>{if(e.key==='Enter'&&i.value.trim()){const n=i.value.trim().slice(0,80);if(!extra.includes(n)){extra.push(n);try{localStorage.setItem('ilit_wb_collections',JSON.stringify(extra))}catch(x){}}folder=n;render()}if(e.key==='Escape')renderSide()}};
}
function renderList(){
  const list=visible();
  $('listTitle').textContent=folder==='all'?'All saved':folder==='unfiled'?'Unfiled':folder;
  $('listCount').textContent=list.length+(list.length===1?' decision':' decisions');
  if(!pins.length){$('items').innerHTML='<div class="empty">Nothing saved yet. Open a decision in the case reader and choose Save to Workbench.</div>';return}
  if(!list.length){$('items').innerHTML='<div class="empty">Nothing here.</div>';return}
  $('items').innerHTML=list.map(p=>`<button class="item ${p.id===sel?'on':''}" data-id="${p.id}"><div class="t">${E(p.title)}</div><div>${meta(p)}</div><div>${p.why?'Why: '+E(p.why):'Why: <span class="more">add a reason</span>'}</div>${p.paragraph_notes?`<div class="more">${p.paragraph_notes} paragraph note${p.paragraph_notes===1?'':'s'}</div>`:''}</button>`).join('');
  $('items').querySelectorAll('[data-id]').forEach(b=>b.onclick=()=>open(Number(b.dataset.id)));
}
async function open(id){sel=id;renderList();$('detail').innerHTML='<div class="detail">Loading&hellip;</div>';try{detail=await api('/workbench/api/pins/'+id);renderDetail()}catch(e){$('detail').innerHTML='<div class="detail">'+E(e.message)+'</div>'}}
function mergePin(d){detail=d;const i=pins.findIndex(p=>p.id===d.id);if(i>=0){const {paragraph_note_list,...rest}=d;pins[i]=rest}}
function renderDetail(){
  if(!detail){$('detail').innerHTML=pins.length?'<div class="detail">Choose a decision to see why you saved it and your notes.</div>':'';return}
  const d=detail,notes=d.paragraph_note_list||[],fs=folders();
  $('detail').innerHTML=`<div class="detail"><h2>${E(d.title)}</h2><div class="meta">${meta(d)}</div>
<a class="btn ink" href="/data-explorer?tab=search&case_id=${d.case_id}" target="_blank" rel="noopener">Open in the reader</a>
<div class="lbl"><label for="whyIn">Why I saved it</label><span id="whySt"></span></div><textarea id="whyIn" rows="3" maxlength="2000">${E(d.why)}</textarea>
<div class="lbl"><label for="notesIn">Notes</label><span id="notesSt"></span></div><textarea id="notesIn" rows="6" maxlength="20000">${E(d.notes)}</textarea>
${notes.length?'<div style="margin-top:14px">'+notes.map(n=>`<div class="pn"><b>&para; ${n.paragraph}</b>${n.quote?`<blockquote>${E(n.quote)}</blockquote>`:''}<div>${E(n.note)}</div><div style="margin-top:4px"><a href="/data-explorer?tab=search&case_id=${d.case_id}&paragraph=${n.paragraph}" target="_blank" rel="noopener">Open at &para; ${n.paragraph}</a><button class="rm" data-rm="${n.id}" type="button">Remove note</button></div></div>`).join('')+'</div>':''}
<div class="foot"><label>Collection <select id="folderIn"><option value="">Unfiled</option>${fs.map(f=>`<option ${f===d.folder?'selected':''} value="${E(f)}">${E(f)}</option>`).join('')}</select></label><button class="danger" id="rmPin" type="button">Remove from library</button></div></div>`;
  const save=async(field,el,st)=>{if(el.value===(detail[field]||''))return;$(st).textContent='Saving';try{const r=await send('PATCH','/workbench/api/pins/'+d.id,{[field]:el.value});mergePin(r);$(st).textContent='Saved';renderList()}catch(e){$(st).textContent=e.message}};
  $('whyIn').onblur=()=>save('why',$('whyIn'),'whySt');
  $('notesIn').onblur=()=>save('notes',$('notesIn'),'notesSt');
  $('folderIn').onchange=async()=>{try{mergePin(await send('PATCH','/workbench/api/pins/'+d.id,{folder:$('folderIn').value}));render()}catch(e){alert(e.message)}};
  $('detail').querySelectorAll('[data-rm]').forEach(b=>b.onclick=async()=>{try{mergePin(await api('/workbench/api/paragraph-notes/'+b.dataset.rm,{method:'DELETE'}));renderDetail();renderList()}catch(e){alert(e.message)}});
  let armed=false;$('rmPin').onclick=async()=>{if(!armed){armed=true;$('rmPin').textContent='Click again to remove it and its notes';return}try{await api('/workbench/api/pins/'+d.id,{method:'DELETE'});pins=pins.filter(p=>p.id!==d.id);sel=null;detail=null;render()}catch(e){alert(e.message)}};
}
function render(){renderSide();renderList();renderDetail()}
async function enter(me){$('signin').classList.add('hidden');$('lib').classList.remove('hidden');$('who').classList.remove('hidden');$('whoName').textContent=me.display||'';try{pins=(await api('/workbench/api/pins')).pins}catch(e){pins=[]}render();if(pins.length)open(pins[0].id)}
function showSignin(){$('lib').classList.add('hidden');$('who').classList.add('hidden');$('signin').classList.remove('hidden');$('nameIn').focus()}
$('q').oninput=e=>{query=e.target.value;renderList()};
$('signGo').onclick=async()=>{$('signErr').textContent='';try{enter(await send('POST','/workbench/api/signin',{name:$('nameIn').value}))}catch(e){$('signErr').textContent=e.message}};
$('nameIn').onkeydown=e=>{if(e.key==='Enter')$('signGo').click()};
$('signOut').onclick=async()=>{await send('POST','/workbench/api/signout');pins=[];sel=null;detail=null;showSignin()};
(async function(){try{const me=await api('/workbench/api/me');me.signed_in?enter(me):showSignin()}catch(e){showSignin()}})();
})();
</script>
</body></html>
'''


def workbench_library_html() -> str:
	return _PAGE
