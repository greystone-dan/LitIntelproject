/* Case search page (see search_v6.css): floating search bar, Advanced filter panel, boxed result rows, Recent cases, Show more.
   Search stays lexical: nothing typed here is sent to any model. Wraps functions defined earlier on the page. */
(function(){
const panel=document.getElementById('searchPanel');
if(!panel)return;
const $=id=>document.getElementById(id);
const escHtml=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmtNum=value=>Number(value).toLocaleString('en-CA');
const PAGE=50;

/* keep the sticky offsets matched to the real height of the search bar */
const topBar=panel.querySelector('.sp-top');
function syncTopOffset(){if(topBar)panel.style.setProperty('--sp-top',topBar.offsetHeight+'px');}
syncTopOffset();window.addEventListener('resize',syncTopOffset);
if(window.ResizeObserver&&topBar)new ResizeObserver(syncTopOffset).observe(topBar);

/* result rows */
const outcomeOf=item=>{
 if(item.government_outcome==='won')return {cls:'gov',text:'Government won'};
 if(item.government_outcome==='lost')return {cls:'ind',text:'Individual won'};
 const result=String(item.decision_outcome||'').toLowerCase();
 if(result==='unclear'||result==='procedural')return {cls:'',text:'Unclear'};
 return {cls:'',text:item.decision_outcome?String(item.decision_outcome).replace(/^./,c=>c.toUpperCase()):''};
};
const courtClass=court=>['SCC','FCA','FC'].includes(court)?'ct-'+court:'ct-other';
/* stored case type (no AI); nothing is drawn for decisions without a label */
/* checked appeal history (data/appeal_history/fc_overturned.csv): a red box when the Federal Court of Appeal set this decision aside */
const appealBox=item=>item.appeal_label?`<span class="sp-bx appeal" title="${escHtml(item.appeal_label+(item.appeal_citation?': '+item.appeal_citation:''))}. Read the appeal before relying on this decision.">${escHtml(item.appeal_label)}${item.appeal_citation?` (${escHtml(item.appeal_citation)})`:''}</span>`:'';
const typeBox=t=>{if(window.CASE_TYPE_PARKED!==false||!t||!t.primary||!t.primary.label)return '';const text=t.primary.label+(t.primary.provision?` (${t.primary.provision})`:'');return `<div class="sp-boxes sp-typeline"><span class="sp-bx type" title="Case type, worked out from the statute provisions the decision discusses (no AI)">Case type: ${escHtml(text)}</span></div>`;};
window.professionalResultCard=function(item){
 const out=outcomeOf(item),known=item.cited_by_cases!==undefined&&item.cited_by_cases!==null,count=known?item.cited_by_cases:null;
 const people=[item.judge].filter(Boolean);
 const boxes=[item.citation?`<span class="sp-bx cit">${escHtml(item.citation)}</span>`:'',item.court?`<span class="sp-bx ct ${courtClass(item.court)}">${escHtml(item.court)}</span>`:'',appealBox(item),item.date?`<span class="sp-bx">Decision date ${escHtml(item.date)}</span>`:'',...people.map(name=>`<span class="sp-bx">${escHtml(name)}</span>`)].filter(Boolean).join('');
 const cited=known?`Cited by <b>${fmtNum(count)}</b> ${count===1?'decision':'decisions'}<span class="sp-tip"><b>Cited by ${fmtNum(count)} ${count===1?'decision':'decisions'}</b>Other cases in the library that cite this one.</span>`:'Cited by …';
 const snippet=item.snippet&&typeof snippetHtml==='function'?`<p class="sp-snippet">${snippetHtml(item.snippet,window.__spQuery||'')}</p>`:'';
 return `<div class="rc-wrap"><button type="button" class="case-result sp-row" data-case-id="${item.case_id}" aria-label="Open ${escHtml(item.title||'decision')}"><div class="rc-main"><div class="sp-title-line">${escHtml(item.title||'Untitled decision')}</div><div class="sp-boxes">${boxes}</div>${typeBox(item.case_type)}${snippet}</div><div class="sp-out ${out.cls}">${out.text?`<i></i>${escHtml(out.text)}`:''}</div><div class="sp-cited">${cited}</div></button></div>`;
};

/* "14 decisions" instead of the long status sentence */
const baseSetStatus=window.setSearchStatus;
window.setSearchStatus=function(message,state){
 const match=/^Showing (\d[\d,]*) matching decisions?\./.exec(message||'');
 if(match){const n=match[1],query=($('searchQuery').value||'').trim();
  /* a full page of 50 may be only part of the matches: say "50+" until the real total arrives */
  message=`${Number(n.replace(/,/g,''))>=PAGE?n+'+':n} decision${n==='1'?'':'s'}${query?` for “${query}”`:''}`;}
 panel.classList.toggle('sp-loading',state==='loading');
 return baseSetStatus(message,state);
};
/* the real number of matches, once the counts arrive (a page is capped at 50 rows) */
let knownTotal=0;
function refreshMeta(total){
 const meta=$('searchMeta');if(!meta||meta.dataset.state!=='success')return;
 const query=($('searchQuery').value||'').trim(),rows=document.querySelectorAll('#searchResults .case-result').length;
 meta.textContent=`${fmtNum(total)} decision${total===1?'':'s'}${query?` for “${query}”`:''}${total>rows?` · showing the first ${fmtNum(rows)}`:''}`;
}
window.__spShowTotal=function(total){
 total=Number(total);if(!Number.isFinite(total)||total<=0)return;
 knownTotal=total;
 refreshMeta(total);
 const rows=document.querySelectorAll('#searchResults .case-result').length;
 if(moreButton&&!moreButton.hidden&&rows>=total)moreButton.hidden=true;
};

/* Show more: next page by offset, appended under the current rows */
const moreButton=$('searchMore');
let shown=0,lastValues=null;
function searchParams(values,offset){
 const params=new URLSearchParams();
 Object.entries(values).forEach(([key,value])=>{if(value)params.set(key,value)});
 params.set('facets','0');params.set('citation_stats','0');params.set('limit',String(PAGE));params.set('offset',String(offset));
 return params;
}
function afterSearch(){
 const rows=document.querySelectorAll('#searchResults .case-result').length;
 shown=rows;lastValues=searchValues();window.__spQuery=lastValues.query;
 rememberSearch(lastValues.query);
 if(moreButton){moreButton.hidden=rows<PAGE||(knownTotal>0&&rows>=knownTotal);moreButton.textContent=`Show ${PAGE} more`;}
}
/* Recent searches: kept in this browser only, shown on the Workbench home. */
function rememberSearch(query){
 const q=String(query||'').trim().slice(0,200);if(!q)return;
 try{const list=JSON.parse(localStorage.getItem('ilit_recent_searches')||'[]').filter(x=>x&&x.q&&x.q.toLowerCase()!==q.toLowerCase());
  list.unshift({q,at:new Date().toISOString()});localStorage.setItem('ilit_recent_searches',JSON.stringify(list.slice(0,20)));}catch(error){}
}
/* A search that names an often-cited case the library does not hold gets a line to the page of decisions citing it. */
const landmarkBox=document.createElement('div');landmarkBox.id='landmarkMatch';landmarkBox.hidden=true;$('searchResults').before(landmarkBox);
let landmarkRun=0;
async function showLandmark(){
 const run=++landmarkRun,query=String(searchValues().query||'').trim();
 landmarkBox.hidden=true;landmarkBox.textContent='';
 if(!query)return;
 const found=await fetch('/api/landmark-cases?q='+encodeURIComponent(query.slice(0,300))).then(r=>r.ok?r.json():null).catch(()=>null);
 if(run!==landmarkRun||!found||!found.results.length)return;
 found.results.forEach(item=>{
  const line=document.createElement('p'),link=document.createElement('a'),name=document.createElement('b');
  name.textContent=item.name;link.href=item.url;link.textContent=`See the ${Number(item.cited_by).toLocaleString('en-CA')} decisions that cite it`;
  line.append(name,document.createTextNode(`${item.year?` (${item.year})`:''} is not in the library. `),link);landmarkBox.append(line);
 });
 landmarkBox.hidden=false;
}
/* A search that points of law answer gets a line to them (see points_of_law.py). */
const pointsBox=document.createElement('div');pointsBox.id='pointsMatch';pointsBox.hidden=true;$('searchResults').before(pointsBox);
let pointsRun=0;
async function showPoints(){
 const run=++pointsRun,query=String(searchValues().query||'').trim();
 pointsBox.hidden=true;pointsBox.textContent='';
 if(!query)return;
 const found=await fetch('/api/points-of-law?q='+encodeURIComponent(query.slice(0,300))).then(r=>r.ok?r.json():null).catch(()=>null);
 if(run!==pointsRun||!found||!found.count)return;
 const line=document.createElement('p'),link=document.createElement('a');
 link.href=found.url;link.textContent=found.count===1?'See 1 point of law on this':`See ${Number(found.count).toLocaleString('en-CA')} points of law on this`;
 line.append(link,document.createTextNode(': what judges say, the paragraph they rely on, and who won.'));
 pointsBox.append(line);pointsBox.hidden=false;
}
/* A search about one issue or one case gets a line to the cases each side cites (see cases_by_side.py). */
const sidesBox=document.createElement('div');sidesBox.id='sidesMatch';sidesBox.hidden=true;$('searchResults').before(sidesBox);
let sidesRun=0;
async function showSides(){
 const run=++sidesRun,query=String(searchValues().query||'').trim();
 sidesBox.hidden=true;sidesBox.textContent='';
 if(!query)return;
 const found=await fetch('/api/cases-by-side?q='+encodeURIComponent(query.slice(0,300))).then(r=>r.ok?r.json():null).catch(()=>null);
 if(run!==sidesRun||!found||!found.url)return;
 const line=document.createElement('p'),link=document.createElement('a');
 link.href=found.url;link.textContent=found.kind==='case'?`See how each side uses ${found.name}`:'See the cases each side cites';
 line.append(link,document.createTextNode(found.kind==='case'?': what individuals and the government cite it for.':` on this issue: ${found.name}`));
 sidesBox.append(line);sidesBox.hidden=false;
}
const baseRun=window.runProfessionalSearch;
window.runProfessionalSearch=async function(){
 if(moreButton)moreButton.hidden=true;
 knownTotal=0;
 showLandmark();
 showPoints();
 showSides();
 const result=await baseRun.apply(this,arguments);
 afterSearch();
 return result;
};
moreButton?.addEventListener('click',async()=>{
 if(!lastValues)return;
 moreButton.disabled=true;moreButton.textContent='Loading…';
 try{
  const response=await fetch(`/analytics/search/cases?${searchParams(lastValues,shown)}`);
  if(!response.ok)throw new Error('failed');
  const data=await response.json(),results=data.results||[],box=$('searchResults');
  const holder=document.createElement('div');
  holder.innerHTML=results.map(item=>window.professionalResultCard(item)).join('');
  const start=box.children.length;
  [...holder.children].forEach(node=>box.appendChild(node));
  box.querySelectorAll('.case-result').forEach((button,index)=>{if(index>=start&&!button.dataset.bound){button.dataset.bound='1';button.addEventListener('click',()=>openDecision(Number(button.dataset.caseId)));}});
  shown+=results.length;
  if(knownTotal)refreshMeta(knownTotal);
  moreButton.hidden=results.length<PAGE;
  if(results.length){
   const stats=await fetch(`/analytics/search/citation-stats?ids=${results.map(item=>item.case_id).join(',')}`).then(r=>r.ok?r.json():null).catch(()=>null);
   if(stats){results.forEach((item,i)=>{Object.assign(item,(stats.stats||{})[item.case_id]||{});const wrap=box.children[start+i];if(wrap){const cell=wrap.querySelector('.sp-cited');const fresh=document.createElement('div');fresh.innerHTML=window.professionalResultCard(item);cell.innerHTML=fresh.querySelector('.sp-cited').innerHTML;}});}
  }
 }catch(error){setSearchStatus('Could not load more decisions. Try again.','error');}
 moreButton.disabled=false;moreButton.textContent=`Show ${PAGE} more`;
});

/* Advanced opens and closes the left filter panel. Captured early so the older toggle/clear handlers never run. */
const advancedButton=$('toggleAdvancedSearch');
function setAdvanced(open){
 panel.classList.toggle('sp-adv',open);
 advancedButton.setAttribute('aria-expanded',String(open));
 advancedButton.textContent=open?'Hide advanced':'Advanced';
 syncTopOffset();
 if(open&&!lastValues&&!offered.total)offerFromLibrary();
}
/* Opened before any search: the choices of the whole library. */
async function offerFromLibrary(){
 const found=await fetch('/analytics/search/facets').then(r=>r.ok?r.json():null).catch(()=>null);
 if(found&&found.facets&&!lastValues)window.paintSearchRefine(found.facets,searchValues(),0);
}
document.addEventListener('click',event=>{
 const target=event.target;
 if(!target.closest)return;
 if(target.closest('#toggleAdvancedSearch')){event.stopImmediatePropagation();event.stopPropagation();setAdvanced(!panel.classList.contains('sp-adv'));return;}
 if(target.closest('#clearSearch,#clearSearchTop')){
  event.stopImmediatePropagation();event.stopPropagation();
  $('caseSearch').reset();$('advancedSearchOptions').reset();
  ['governmentOutcome','courtFilter','citesFilter','citesCaseId','tagSearch','tagFilter','lawFilter','countryFilter','judgeFilter','yearFilter','yearToFilter','caseTypeFilter'].forEach(id=>{const el=$(id);if(el)el.value='';});document.querySelectorAll('#caseTypeBoxes .sp-ct-box').forEach(box=>{box.checked=false;});if(window.__ctSyncFromHidden)window.__ctSyncFromHidden();if(window.__ctCollapse)window.__ctCollapse();
  $('ministerFilter').value='';$('searchSort').value='newest';$('quickSort').value='newest';
  if(window.__pickReset)window.__pickReset();
  $('searchResults').innerHTML='';if(moreButton)moreButton.hidden=true;landmarkRun++;landmarkBox.hidden=true;
  setSearchStatus('Search by issue, case name or citation, or use Show recent cases or Show most cited.');
  if(typeof qfSync==='function')qfSync();if(typeof updateSearchFilterSummary==='function')updateSearchFilterSummary();
  return;
 }
},true);
$('advancedSearchOptions').addEventListener('submit',event=>{event.preventDefault();$('caseSearch').requestSubmit();});
$('applyFilters')?.addEventListener('click',event=>{event.preventDefault();$('caseSearch').requestSubmit();});

/* Advanced: every filter offers what the listed decisions hold, with how many of them each choice leaves. Picking one runs the
   search again at once. Stored data only, no AI. */
const filterForm=$('advancedSearchOptions');
let runTimer=0,offered={},tags=[],anyTag=false,caseName='';
function applyFilters(){clearTimeout(runTimer);runTimer=setTimeout(()=>{qfSync();updateSearchFilterSummary();$('caseSearch').requestSubmit();},120);}
window.__applyFilters=applyFilters;
const PICKS={
 tag:{input:'tagSearch',list:'tagPickList',offer:'tagOffer',shown:6},
 law:{input:'lawFilter',list:'lawPickList',offer:'lawOffer',shown:5},
 cites:{input:'citesFilter',list:'citesPickList',offer:'citesOffer',shown:5},
 country:{input:'countryFilter',list:'countryPickList',offer:'countryOffer',shown:5},
 judge:{input:'judgeFilter',list:'judgePickList'},
};
const pickedValue=group=>group==='cites'?$('citesCaseId').value:group==='tag'?'':$(PICKS[group].input).value.trim();
function setPick(group,row){
 if(group==='tag'){if(row&&tags.length<12&&!tags.some(t=>t.value===row.value))tags.push({value:row.value,label:row.label});$('tagSearch').value='';paintTags();}
 else if(group==='cites'){$('citesCaseId').value=row?row.value:'';caseName=row?row.label:'';$('citesFilter').value=caseName;}
 else $(PICKS[group].input).value=row?row.value:'';
}
/* Several tags: decisions with all of them, or with any of them. */
function paintTags(){
 const several=tags.length>1,joined=$('tagJoin');if(!several)anyTag=false;
 $('tagFilter').value=tags.map(t=>t.value).join(anyTag?'|':',');
 joined.hidden=!several;joined.querySelectorAll('button').forEach(b=>{const on=(b.dataset.join==='any')===anyTag;b.classList.toggle('is-active',on);b.setAttribute('aria-pressed',on);});
 $('tagChips').innerHTML=tags.map(t=>`<span class="sp-tag">${escHtml(t.label)} <button type="button" data-v="${escHtml(t.value)}" aria-label="Remove tag ${escHtml(t.label)}">&times;</button></span>`).join('');
}
const countText=row=>row.count===undefined?'':fmtNum(row.count);
/* A few choices under each box, before anything is typed. */
function paintOffers(facets){
 offered=facets||{};
 Object.entries(PICKS).forEach(([group,pick])=>{
  const box=pick.offer&&$(pick.offer);if(!box)return;
  const on=pickedValue(group).toLowerCase(),rows=(offered[group]||[]).slice(0,pick.shown);
  box.innerHTML=rows.map(row=>`<button type="button" class="qf-chip${on&&on===String(row.value).toLowerCase()?' is-active':''}" data-pick="${group}" data-value="${escHtml(row.value)}" title="${escHtml([row.label,row.detail].filter(Boolean).join(', '))}"><span>${escHtml(row.label)}</span> <em>${countText(row)}</em></button>`).join('');
 });
 paintYears(offered.years);
}
filterForm.addEventListener('click',event=>{
 const chip=event.target.closest('.sp-offer [data-pick]');
 if(!chip)return;
 const group=chip.dataset.pick,row=(offered[group]||[]).find(item=>String(item.value)===chip.dataset.value);
 setPick(group,chip.classList.contains('is-active')?null:row);applyFilters();
});
$('tagChips').addEventListener('click',event=>{
 const button=event.target.closest('button[data-v]');if(!button)return;
 tags=tags.filter(t=>t.value!==button.dataset.v);paintTags();applyFilters();
});
$('tagJoin').addEventListener('click',event=>{
 const button=event.target.closest('button[data-join]');if(!button)return;
 anyTag=button.dataset.join==='any';paintTags();applyFilters();
});
/* Typing in a box looks through every choice, not only the ones offered. */
const lists={};
function closeLists(){Object.values(PICKS).forEach(pick=>{const list=$(pick.list);list.hidden=true;list.innerHTML='';});}
Object.entries(PICKS).forEach(([group,pick])=>{
 const input=$(pick.input),list=$(pick.list);let run=0,timer=0;
 const paint=rows=>{
  lists[group]=rows;
  list.innerHTML=rows.map((row,index)=>`<button type="button" data-index="${index}"><b>${escHtml(row.label)}</b><span>${escHtml([row.detail,row.count===undefined?'':`${countText(row)} decision${row.count===1?'':'s'}`].filter(Boolean).join(' · '))}</span></button>`).join('')||'<div class="sp-pick-empty">Nothing in these decisions</div>';
  list.hidden=false;
 };
 const lookup=async()=>{
  const q=input.value.trim(),mine=++run;
  if(!q){if((offered[group]||[]).length)paint(offered[group]);else{list.hidden=true;}return;}
  const params=new URLSearchParams({group,q});
  Object.entries(searchValues()).forEach(([key,value])=>{if(value&&!['sort_by','limit',group==='cites'?'cites':'',group].includes(key))params.set(key,value)});
  const found=await fetch(`/analytics/search/choices?${params}`).then(r=>r.ok?r.json():null).catch(()=>null);
  if(found&&mine===run&&document.activeElement===input)paint((found.choices||[]).filter(row=>group!=='tag'||!tags.some(t=>t.value===row.value)));
 };
 input.addEventListener('focus',lookup);
 input.addEventListener('input',()=>{if(group==='cites'){$('citesCaseId').value='';caseName='';}clearTimeout(timer);timer=setTimeout(lookup,150);});
 input.addEventListener('keydown',event=>{
  if(event.key==='Escape'){closeLists();return;}
  if(event.key!=='Enter')return;
  event.preventDefault();clearTimeout(timer);run++;
  if(group==='tag'&&input.value.trim()){
   /* The first choice shown, or, when none is shown, the typed word itself, looked for in the decisions' text. */
   const first=!list.hidden&&lists.tag&&lists.tag[0],word=input.value.replace(/[,|]+/g,' ').trim().replace(/\s+/g,' ').slice(0,60);
   if(first)setPick('tag',first);else if(word.replace(/\s/g,'').length>=2)setPick('tag',{value:'text:'+word,label:'\u201c'+word+'\u201d in the text'});
  }
  closeLists();applyFilters();
 });
 input.addEventListener('change',()=>{if(!input.value.trim()&&group!=='tag'){setPick(group,null);applyFilters();}});
 list.addEventListener('mousedown',event=>event.preventDefault());
 list.addEventListener('click',event=>{
  const button=event.target.closest('button[data-index]');if(!button)return;
  setPick(group,lists[group][Number(button.dataset.index)]);run++;closeLists();input.blur();applyFilters();
 });
 input.addEventListener('blur',()=>{run++;setTimeout(()=>{if(document.activeElement!==input)list.hidden=true;},150);});
});
$('ministerFilter').addEventListener('change',applyFilters);
['yearFilter','yearToFilter'].forEach(id=>$(id).addEventListener('change',()=>{if(/^(\d{4})?$/.test($(id).value.trim()))applyFilters();}));
/* Decisions by year: click a bar for one year, or drag across several. */
const yearBox=$('yearBars'),yearNote=$('yearNote');let firstBar=null;
function paintYears(rows){
 rows=rows||[];yearBox.hidden=rows.length<2;if(yearBox.hidden){yearNote.textContent='';return;}
 /* The first bar holds the few oldest decisions together, so that a handful of very old ones do not flatten the rest. */
 const all=rows.reduce((sum,row)=>sum+row[1],0),oldest=rows[0][0],to=rows[rows.length-1][0];
 let early=0;const from=rows.find(row=>(early+=row[1])>all*.02)[0],step=Math.max(1,Math.ceil((to-from+1)/44)),counts=new Map();
 rows.forEach(([year,n])=>{const at=to-Math.floor((to-Math.max(year,from))/step)*step;counts.set(at,(counts.get(at)||0)+n)});
 const top=Math.max(...counts.values()),a=Number($('yearFilter').value)||0,b=Number($('yearToFilter').value)||9999,bars=[];
 const first=to-Math.floor((to-from)/step)*step;
 for(let last=first;last<=to;last+=step){
  const n=counts.get(last)||0,start=last===first?Math.min(oldest,last-step+1):last-step+1,inside=last>=a&&start<=b;
  bars.push(`<button type="button" tabindex="-1" class="${inside?'':'out'}" data-from="${start}" data-to="${last}" data-n="${n}" aria-label="${start===last?last:`${start} to ${last}`}: ${fmtNum(n)}"><i style="height:${n?Math.max(4,Math.round(100*n/top)):0}%"></i></button>`);
 }
 yearBox.innerHTML=bars.join('');
 yearNote.textContent=spanText([oldest,to]);yearNote.dataset.rest=yearNote.textContent;
}
const barAt=event=>document.elementFromPoint(event.clientX,event.clientY)?.closest?.('#yearBars button');
const spanOf=(one,two)=>[Math.min(one.dataset.from,two.dataset.from),Math.max(one.dataset.to,two.dataset.to)];
const spanText=([from,to])=>from===to?String(from):`${from} to ${to}`;
yearBox.addEventListener('pointerdown',event=>{firstBar=barAt(event);if(firstBar)event.preventDefault();});
document.addEventListener('pointermove',event=>{
 const bar=barAt(event);
 if(!bar){if(!firstBar&&yearNote.dataset.rest)yearNote.textContent=yearNote.dataset.rest;return;}
 const span=spanOf(firstBar||bar,bar),within=[...yearBox.children].filter(b=>b.dataset.from>=span[0]&&b.dataset.to<=span[1]);
 if(firstBar)[...yearBox.children].forEach(b=>b.classList.toggle('out',!within.includes(b)));
 const total=within.reduce((sum,b)=>sum+Number(b.dataset.n),0);
 yearNote.textContent=`${spanText(span)}: ${fmtNum(total)} decision${total===1?'':'s'}`;
});
document.addEventListener('pointerup',event=>{
 if(!firstBar)return;
 const last=barAt(event)||firstBar,[from,to]=spanOf(firstBar,last);firstBar=null;
 const same=$('yearFilter').value===String(from)&&$('yearToFilter').value===String(to);
 $('yearFilter').value=same?'':from;$('yearToFilter').value=same?'':to;applyFilters();
});
/* The filters in use, above the results; each can be taken off there. */
const pickedBar=document.createElement('div');pickedBar.id='spPicked';pickedBar.hidden=true;$('searchRefine').after(pickedBar);
function paintPicked(){
 const values=searchValues(),rows=[];
 const add=(label,clear)=>rows.push({label,clear});
 if(values.government_outcome)add(values.government_outcome==='won'?'Government won':'Individual won',()=>{$('governmentOutcome').value='';});
 values.court.split(',').filter(Boolean).forEach(court=>add(court,()=>{$('courtFilter').value=values.court.split(',').filter(c=>c&&c!==court).join(',');}));
 values.case_type.split(',').filter(Boolean).forEach(type=>{const box=document.querySelector(`#caseTypeBoxes .sp-ct-box[value="${CSS.escape(type)}"]`);add(box?box.nextElementSibling.textContent:type,()=>{$('caseTypeFilter').value=values.case_type.split(',').filter(t=>t&&t!==type).join(',');window.__ctSyncFromHidden?.();});});
 tags.forEach((tag,at)=>add(at&&anyTag?`or ${tag.label}`:tag.label,()=>{tags=tags.filter(t=>t!==tag);paintTags();}));
 if(values.law)add(values.law,()=>setPick('law',null));
 if(values.cites_case_id||values.cites)add(`Citing ${caseName||values.cites}`,()=>setPick('cites',null));
 if(values.country)add(values.country,()=>setPick('country',null));
 if(values.judge)add(`Judge ${values.judge}`,()=>setPick('judge',null));
 if(values.minister)add(values.minister,()=>{$('ministerFilter').value='';});
 if(values.year_from||values.year_to)add(values.year_from&&values.year_to?spanText([values.year_from,values.year_to]):values.year_from?`From ${values.year_from}`:`Up to ${values.year_to}`,()=>{$('yearFilter').value='';$('yearToFilter').value='';});
 pickedBar.hidden=!rows.length;pickedBar.textContent='';
 rows.forEach(row=>{const button=document.createElement('button');button.type='button';button.textContent=`${row.label} ×`;button.setAttribute('aria-label',`Remove filter ${row.label}`);button.addEventListener('click',()=>{row.clear();applyFilters();});pickedBar.append(button);});
}
window.__pickReset=()=>{tags=[];caseName='';paintTags();closeLists();$('citesCaseId').value='';paintPicked();};
{const basePaint=window.paintSearchRefine;window.paintSearchRefine=function(facets){if(facets&&facets.total!==undefined)paintOffers(facets);paintPicked();return basePaint.apply(this,arguments);};}

/* Recent cases: newest decisions first, current filters kept */
$('recentCases')?.addEventListener('click',()=>{
 $('searchQuery').value='';window.__sortChosen=true;
 $('searchSort').value='newest';if($('quickSort'))$('quickSort').value='newest';
 $('caseSearch').requestSubmit();
});

/* Most cited: cases cited by the most other cases, current filters kept */
$('mostCitedCases')?.addEventListener('click',()=>{
 $('searchQuery').value='';window.__sortChosen=true;
 $('searchSort').value='most_cited';if($('quickSort'))$('quickSort').value='most_cited';
 $('caseSearch').requestSubmit();
});

setSearchStatus('Search by issue, case name or citation, or use Show recent cases or Show most cited.');
{ /* ?q= opens the search with that text (Workbench recent searches link here) */
 const wanted=new URLSearchParams(location.search).get('q');
 if(wanted&&!$('searchQuery').value){$('searchQuery').value=wanted;setTimeout(()=>$('caseSearch').requestSubmit(),0);}
}
})();


/* Advanced: case type, a multi-select. The ticked types go to the search as a comma-separated list; counts come from the
   facets of the current results (stored labels only, no AI). Courts without labels simply never match a chosen type. */
(function(){
 const $=id=>document.getElementById(id),fmtNum=value=>Number(value).toLocaleString('en-CA');
 const hidden=$('caseTypeFilter'),boxes=$('caseTypeBoxes'),note=$('caseTypeNote');
 if(!hidden||!boxes)return;
 const boxList=()=>[...boxes.querySelectorAll('.sp-ct-box')];
 const sync=()=>{
  const picked=boxList().filter(box=>box.checked).map(box=>box.value);
  hidden.value=picked.join(',');
  if(note)note.textContent=picked.length?picked.length+' selected':'pick one or more';
  boxes.querySelectorAll('.sp-ct-group').forEach(group=>{
   const subs=[...group.querySelectorAll('.sp-ct-box')],on=subs.filter(box=>box.checked).length,all=group.querySelector('.sp-ct-all');
   group.classList.toggle('has-pick',on>0);
   if(all){all.checked=on>0&&on===subs.length;all.indeterminate=on>0&&on<subs.length;}
  });
 };
 /* Ticking a main case type ticks every subtype under it; its arrow (or name) opens the list. */
 boxes.addEventListener('click',event=>{
  const all=event.target.closest?.('.sp-ct-all');
  if(!all)return;
  const group=all.closest('.sp-ct-group'),wasOpen=group.open;
  group.querySelectorAll('.sp-ct-box').forEach(box=>{box.checked=all.checked;});
  setTimeout(()=>{group.open=wasOpen;},0);
  sync();
  window.__applyFilters();
 });
 window.__ctCollapse=()=>{boxes.querySelectorAll('.sp-ct-group').forEach(group=>{group.open=false;});};
 boxes.addEventListener('change',event=>{
  if(!event.target.classList.contains('sp-ct-box'))return;
  sync();
  window.__applyFilters();
 });
 /* Chip in the results bar: drop a ticked type, or all of them. */
 window.__ctSyncFromHidden=()=>{const wanted=new Set(String(hidden.value||'').split(',').filter(Boolean));boxList().forEach(box=>{box.checked=wanted.has(box.value);});sync();};
 window.__ctCounts=(rows,groups)=>{
  const ofGroup=new Map((groups||[]).map(row=>[row.value,row.count]));
  boxes.querySelectorAll('[data-ct-group-count]').forEach(el=>{const n=ofGroup.get(el.dataset.ctGroupCount);el.textContent=n?fmtNum(n):'';});
  const counts=new Map((rows||[]).map(row=>[row.value,row.count]));
  boxes.querySelectorAll('[data-ct-count]').forEach(el=>{const n=counts.get(el.dataset.ctCount);el.textContent=n?fmtNum(n):'';});
 };
 const basePaint=window.paintSearchRefine;
 if(typeof basePaint==='function')window.paintSearchRefine=function(facets,values,count){
  window.__ctCounts((facets||{}).case_type,(facets||{}).case_type_group);
  /* The number beside an outcome or a court is how many decisions picking it shows. */
  ['outcome','court'].forEach(group=>{
   const rows=(facets||{})[group==='outcome'?'government_outcome':'court'],counts=new Map((rows||[]).map(row=>[row.value,row.count]));
   document.querySelectorAll(`#quickFilters [data-qf="${group}"]`).forEach(chip=>{
    const n=counts.get(chip.dataset.value);let em=chip.querySelector('em');
    if(!n){em?.remove();return;}
    if(!em){em=document.createElement('em');chip.append(' ',em);}
    em.textContent=fmtNum(n);
   });
  });
  return basePaint.apply(this,arguments);
 };
 sync();
})();
