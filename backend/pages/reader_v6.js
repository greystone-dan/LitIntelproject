/* Formatted reader, desktop layout: one left panel (Overview / Authorities / Cited by), a title card,
   colour matched hover cards, click cards with a pin, a blue line on paragraphs cited by other cases,
   and "Search this decision". Deterministic only: every figure is stored data read through existing
   endpoints; nothing the user types is sent to a model. */
(function(){
 'use strict';
 const layout=document.querySelector('.reader-layout'),side=document.getElementById('decisionTarget'),body=document.getElementById('decisionBody'),head=document.querySelector('.reader-head');
 if(!layout||!side||!body||!head||typeof sideData!=='function')return;
 const E=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const N=value=>Number(value||0).toLocaleString('en-CA');
 const getJson=async url=>{const response=await fetch(url);if(!response.ok)throw new Error(`Request failed (${response.status})`);return response.json();};
 /* The server sheds load with 503 'busy'; ask again a few times before saying anything about the data. A 404 or an empty answer means nothing is stored. */
 const getJsonRetry=async(url,tries=4)=>{for(let attempt=1;;attempt++){let response=null;try{response=await fetch(url);}catch(error){if(attempt>=tries)throw error;}if(response){if(response.ok)return response.json();if(response.status===404)return null;if(response.status!==503&&response.status!==502&&response.status!==504)throw new Error(`Request failed (${response.status})`);if(attempt>=tries)throw new Error(`Request failed (${response.status})`);}await new Promise(resolve=>setTimeout(resolve,400*attempt));}};
 const v6={caseId:null,tab:'about',isub:'intel',open:null,units:false,view:null,stack:[],filter:'',af:'all',cursor:{},cfind:{},intel:new Map(),judges:new Map(),cards:new Map()};
 const fullCaseUrl=id=>`/data-explorer?case_id=${encodeURIComponent(id)}`;
 const openFull=id=>{if(id)window.open(fullCaseUrl(id),'_blank','noopener');};
 const SHOW_COMPARE=false; /* the Compare page is not pitch-ready; set true to bring the button back */
 const cap=value=>{const text=String(value||'').replace(/_/g,' ').trim();return text.charAt(0).toUpperCase()+text.slice(1);};
 const shortCourt=court=>{const text=String(court||'');if(/supreme court of canada/i.test(text))return 'SCC';if(/federal court of appeal/i.test(text))return 'FCA';if(/federal court/i.test(text))return 'FC';if(/refugee protection/i.test(text))return 'RPD';if(/refugee appeal/i.test(text))return 'RAD';return text;};
 const benchNames=name=>String(name||'').split(';').map(x=>x.trim()).filter(Boolean).map(x=>{const m=/^([^,]+),\s*(.+)$/.exec(x);return m?`${m[2].trim()} ${m[1].trim()}`:x;});
 const benchLabel=name=>{const n=String(name||'').split(';').map(x=>x.trim()).filter(Boolean).length;return n>2?'The Court':String(name||'');};
 const longCourt=court=>({SCC:'Supreme Court of Canada',FCA:'Federal Court of Appeal',FC:'Federal Court',RPD:'Refugee Protection Division',RAD:'Refugee Appeal Division'}[String(court||'').trim()]||court||'');
 /* FC history only exists for IMM dockets; FCA (A-...) and T-... dockets make /api/fc-history answer 422, so no link for them */
 const isFed=court=>/^(FC|FCA)$/.test(String(court||'').trim())||/federal court/i.test(String(court||''));
 const isScc=court=>/supreme court of canada/i.test(String(court||''));

 /* ---------- cited text, formatted ---------- */
 function citedTextHtml(text,statute){
  const parts=String(text||'').split(/\n\s*\n/).map(part=>part.trim()).filter(Boolean);if(!parts.length)return '';
  return parts.map(part=>{const m=/^\[(\d{1,4})\]\s*/.exec(part),label=m?`Paragraph ${m[1]}`:'',raw=m?part.slice(m[0].length):part,lines=raw.split(/\n+/).map(line=>line.trim()).filter(Boolean);
   return `<div class="v6-cited${statute?' is-statute':''}">${label?`<div class="v6-cited-label">${E(label)}</div>`:''}${lines.map((line,index)=>index?`<blockquote>${E(line)}</blockquote>`:`<p>${E(line)}</p>`).join('')}</div>`;}).join('');
 }

 /* ---------- intelligence (stored citation figures) ---------- */
 /* One bar a year with no gaps: a year without a decision is an empty place, not a missing one. `from` is the decision's own year; nothing cites it earlier. */
 function yearBars(rows,key,from,noun){const by=new Map((rows||[]).map(row=>[Number(row.year),Number(row[key])||0]).filter(([year])=>year&&(!from||year>=from)));if(!by.size)return '';
  const first=from&&Math.min(...by.keys())-from<=3?from:Math.min(...by.keys()),last=Math.max(...by.keys()),years=[];for(let year=first;year<=last;year++)years.push(year);
  const max=Math.max(...by.values(),1),step=Math.ceil(years.length/7),label=(year,i)=>i===years.length-1||(i%step===0&&years.length-1-i>=step);
  return `<div class="v6-years" style="--n:${years.length}">${years.map((year,i)=>`<div title="${year}: ${N(by.get(year)||0)} ${noun}"><i style="height:${Math.max(by.get(year)?2:0,(by.get(year)||0)/max*100)}%"></i>${label(year,i)?`<span>${year}</span>`:''}</div>`).join('')}</div>`;}
 function outcomeBar(o){const total=o.total_cases||0;if(!total)return '';const segs=[['government_win','#315d8d','Government won'],['government_loss','#2f8a5a','Government lost'],['mixed','#c28e2d','Mixed'],['unknown','#b9b5a6','No result found']];return `<div class="v6-bar">${segs.map(([k,c])=>`<i style="width:${(o[k]||0)/total*100}%;background:${c}"></i>`).join('')}</div><div class="v6-legend">${segs.map(([k,c,l])=>o[k]?`<span><b style="background:${c}"></b>${l} ${N(o[k])}</span>`:'').join('')}</div>`;}
 function loadIntel(caseId){if(!v6.intel.has(caseId)){const base=`/api/citation-intelligence/${caseId}`;let failed=false;v6.intel.set(caseId,Promise.all(['overview','outcomes','timeline','courts'].map(part=>getJsonRetry(`${base}/${part}`).catch(()=>{failed=true;return null;}))).then(([overview,outcomes,timeline,courts])=>{if(failed)v6.intel.delete(caseId);return {overview,outcomes,timeline,courts,failed};}));}return v6.intel.get(caseId);}
 const citedByHead=n=>`<h3 class="v6-big">Cited by ${N(n)} ${n===1?'decision':'decisions'}</h3>`;
 const NOBODY='<h3 class="v6-big">No decision in the library cites this one yet</h3>';
 function intelHtml(caseId,d,ownYear){const o=d.overview;if(!o&&d.failed)return '<div class="v6-note">The server is busy and could not load who cites this decision. <button type="button" class="v6-lk" data-v6-retry-intel="'+caseId+'">Try again</button></div>';if(!o||!o.unique_citing_cases)return NOBODY;
  const link=window.ILIT_DEMO_VIEW?'<span class="v6-link v6-link-off" aria-disabled="true" title="Not available in the demo">Open full citation intelligence</span>':`<a class="v6-link" href="/data-explorer?tab=citation-intelligence&group=research&case_id=${caseId}" target="_blank" rel="noopener">Open full citation intelligence ↗</a>`;
  return `${citedByHead(o.unique_citing_cases)}<p class="v6-lead">${N(o.total_occurrences)} mention${o.total_occurrences===1?'':'s'} in all</p>
  ${d.outcomes?`<div class="v6-sec"><h4>How those cases turned out</h4>${outcomeBar(d.outcomes)}</div>`:''}
  ${d.timeline&&d.timeline.length?`<div class="v6-sec"><h4>Citing decisions per year</h4>${yearBars(d.timeline,'citing_cases',ownYear,'citing decisions')}</div>`:''}
  ${d.courts&&d.courts.length?`<div class="v6-sec"><h4>By court</h4>${d.courts.map(c=>`<div class="v6-hb"><b>${E(c.court)}</b><span class="t"><i style="width:${c.pct}%"></i></span><span>${N(c.case_count)}</span></div>`).join('')}</div>`:''}
  ${link}`;}
 function similarRows(rows,why){return rows.map(r=>`<button type="button" class="v6-row" data-v6-newtab="${r.case_id}"><span><strong>${E(r.title)}</strong><small>${E([r.citation,r.court,String(r.date||'').slice(0,4)].filter(Boolean).join(' · '))}${why&&r.shared&&r.shared.length?` · in common: ${E(r.shared.join(', '))}`:''}</small></span></button>`).join('');}
 function similarHtml(d){if(!d||!d.available||(!d.similar.length&&!d.shares_authorities.length))return '';return `${d.similar.length?`<div class="v6-sec"><h4>Similar cases</h4><p class="v6-lead">Matched on topics and statute sections</p>${similarRows(d.similar,true)}</div>`:''}${d.shares_authorities.length?`<div class="v6-sec"><h4>Cases that share its authorities</h4><p class="v6-lead">They cite many of the same cases</p>${similarRows(d.shares_authorities,false)}</div>`:''}`;}
 async function fillIntel(box,caseId){const known=box.dataset.v6Known===''||box.dataset.v6Known==null?null:Number(box.dataset.v6Known),ownYear=Number(box.dataset.v6Year)||null;
  box.innerHTML=known===0?NOBODY:`${known?citedByHead(known):''}<p class="v6-lead">Loading who cites it…</p>`;
  if(known!==0){const data=await loadIntel(caseId);if(!box.isConnected)return;box.innerHTML=intelHtml(caseId,data,ownYear);}
  getJson(`/api/cases/${caseId}/similar-cases`).then(similar=>{const html=similarHtml(similar);if(html&&box.isConnected){const link=box.querySelector('.v6-link');if(link)link.insertAdjacentHTML('beforebegin',html);else box.insertAdjacentHTML('beforeend',html);}}).catch(()=>{});}

 /* ---------- judge profiles (stored profiles) ---------- */
 function judgeHtml(profile){const j=profile.profile||{},o=profile.outcomes||{},total=(o.government_wins||0)+(o.individual_wins||0),yearly=(profile.yearly_decisions||profile.yearly||[]).map(y=>({year:y.year,n:y.decisions})),recent=(profile.decisions||profile.recent||[]).slice(0,5);
  return `<div class="v6-tiles"><div class="v6-tile"><b>${N(o.all_linked)}</b><span>Decisions</span></div><div class="v6-tile"><b>${o.government_win_rate!=null?E(o.government_win_rate)+'%':'-'}</b><span>Government won</span></div><div class="v6-tile"><b>${N(o.individual_wins)}</b><span>Individual won</span></div></div>
  ${total?`<div class="v6-sec"><h4>Outcomes</h4><div class="v6-bar"><i style="width:${o.government_wins/total*100}%;background:#315d8d"></i><i style="width:${o.individual_wins/total*100}%;background:#2f8a5a"></i></div><div class="v6-legend"><span><b style="background:#315d8d"></b>Government ${N(o.government_wins)}</span><span><b style="background:#2f8a5a"></b>Individual ${N(o.individual_wins)}</span><span>Unclassified ${N(o.unclassified)}</span></div></div>`:''}
  ${yearly.length?`<div class="v6-sec"><h4>Decisions per year</h4>${yearBars(yearly,'n',null,'decisions')}</div>`:''}
  ${recent.length?`<div class="v6-sec"><h4>Recent decisions</h4>${recent.map(r=>`<div class="v6-line"><strong>${E(r.title)}</strong><small>${E([r.citation,r.date||r.decision_date].filter(Boolean).join(' · '))}</small></div>`).join('')}</div>`:''}
  ${j.slug?`<a class="v6-link" href="/judges/${encodeURIComponent(j.slug)}" target="_blank" rel="noopener">Open full judge profile ↗</a>`:''}`;}
 const plain=text=>String(text||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase().replace(/[^a-z\s'-]/g,' ').replace(/\s+/g,' ').trim();
 const TITLE_WORDS=new Set(['the','honourable','hon','justice','mr','mrs','ms','mme','madam','madame','chief','deputy','associate','puisne','j','ja','cj','cjc','jj','jja']);
 /* A decision-maker string as the case stores it ("Justice Gagné", "Grammond, Sébastien", "Mr. Justice Noël J.") to the words that can identify a profile. */
 function judgeTokens(name){const raw=String(name||'').split(';')[0],comma=/^([^,]+),\s*(.+)$/.exec(raw),ordered=comma?`${comma[2]} ${comma[1]}`:raw;return plain(ordered).split(' ').map(t=>t.replace(/^[-']+|[-']+$/g,'')).filter(t=>t.length>1&&!TITLE_WORDS.has(t));}
 async function loadJudge(name,court){const ck=name+'|'+shortCourt(court);if(!v6.judges.has(ck)){
   v6.judges.set(ck,(async()=>{const tokens=judgeTokens(name);if(!tokens.length)return null;const surname=tokens[tokens.length-1];
    const find=async q=>{try{return await getJson(`/api/judge-profiles?q=${encodeURIComponent(q)}&limit=30`);}catch(error){return [];}};
    let list=await find(surname);if(!(list||[]).length&&surname!==String(name).toLowerCase())list=await find(String(name).replace(/^(?:the\s+)?(?:hon\w*\.?\s+)?(?:(?:mr|mme|madam|madame)\.?\s+)?(?:chief\s+)?justice\s+/i,'').replace(/[,.].*$/,'').trim());
    const wantCourt=shortCourt(court);
    const scored=(list||[]).map(p=>{const hay=plain([p.display_name,...(p.aliases||[])].join(' '));const hits=tokens.filter(t=>new RegExp(`(^| )${t.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')}( |$)`).test(hay)).length;return {p,hits,court:(p.primary_court||'')===wantCourt?1:0,n:p.decision_count||0};}).filter(x=>x.hits>=1&&plain((x.p.display_name+' '+(x.p.aliases||[]).join(' '))).includes(surname)).sort((a,b)=>b.hits-a.hits||b.court-a.court||b.n-a.n);
    const best=scored[0];if(!best)return null;
    try{return await getJson(`/api/judge-profiles/${encodeURIComponent(best.p.slug)}`);}catch(error){return null;}})());}
  return v6.judges.get(ck);}
 async function fillJudge(box,name,court){
  const bench=benchNames(name);
  if(bench.length>1){box.innerHTML=`<div class="v6-who">The Court<small>${bench.length} judges sat. Open a judge to see their profile.</small></div>${bench.map(n=>`<button type="button" class="v6-row" data-v6-judge="${E(n)}"><span><strong>${E(n)}</strong></span><span class="v6-chev">▸</span></button>`).join('')}`;return;}
  if(isScc(court)){box.innerHTML='<div class="v6-note">Judge profiles do not cover the Supreme Court of Canada yet.</div>';return;}
  if(!name){box.innerHTML='<div class="v6-note">The decision maker is not recorded for this case.</div>';return;}
  box.innerHTML='<div class="v6-note">Loading judge profile…</div>';const profile=await loadJudge(name,court);if(!box.isConnected)return;
  box.innerHTML=profile?`<div class="v6-who">${E((profile.profile||{}).display_name||name)}<small>${E((profile.profile||{}).primary_court||'')}</small></div>${judgeHtml(profile)}`:`<div class="v6-note">No judge profile for ${E(name)} yet. Profiles cover Federal Court and Federal Court of Appeal decision-makers.</div>`;}

 /* ---------- left panel ---------- */
 const subTabs=(items,current,attr)=>`<div class="v6-subtabs">${items.map(([key,label])=>`<button type="button" ${attr}="${key}" class="${current===key?'on':''}">${label}</button>`).join('')}</div>`;
 const SECTION_ORDER=['Background','Issues','Analysis','Disposition'];
 const isLive=()=>document.body.classList.contains('live-doc-open');
 /* The decision's own caption is sometimes read as a citation; a case is never listed as its own authority. */
 const caseGroups=d=>sideAuthorityGroups(d.citations).filter(g=>!g.caseId||Number(g.caseId)!==Number(d.item.id));
 const lawCount=d=>sideActCount(sideActGroups(d.citations));
 const outcomeText=o=>o?(o.cls==='is-ind'?'Government lost':o.text):'';
 function sectionLine(row){return row&&row.section_title?row.section_title+(row.section_point?' · '+row.section_point:''):'';}
 function sectionCounts(rows){const c=new Map();rows.forEach(r=>{if(r.section_title)c.set(r.section_title,(c.get(r.section_title)||0)+1);});return SECTION_ORDER.filter(t=>c.has(t)).map(t=>`${t} ×${c.get(t)}`).join(' · ');}
 /* The outline lists the headings the decision prints. Guessed sections (Background, Issues, Analysis, Disposition) are used only for a decision that prints fewer than three headings. */
 function printedOutline(d){const heads=headings(d).filter(h=>h.title.length>=3&&h.title.length<=160&&!/^(?:[IVXLC]{1,6}|[A-Z]|\d{1,3})[.)]?$/.test(h.title)&&!/^(?:emphasis added|footnotes?|translation)$/i.test(h.title)),numbered=((d.readerData&&d.readerData.format_blocks)||[]).some(b=>b.type==='para'&&b.num!=null),keep=heads.filter(h=>!numbered||h.para!=null);return keep.length>=3?withParaEnds(keep.map(h=>({...h,printed:true})),d):null;}
 /* Each printed heading shows the paragraphs it covers (7–19): up to the paragraph before the next heading of the same or a higher level, or the last numbered paragraph. A sub-heading sits inside its section's range and ranges never cross. */
 function withParaEnds(rows,d){const nums=((d.readerData&&d.readerData.format_blocks)||[]).filter(b=>b.type==='para'&&b.num!=null).map(b=>b.num),lastNum=nums.length?Math.max(...nums):null;rows.forEach((row,i)=>{if(row.para==null)return;const next=rows.slice(i+1).find(r=>r.para!=null&&r.para>row.para&&(r.level||1)<=(row.level||1));const end=next?next.para-1:lastNum;if(end!=null&&end>row.para)row.para_end=end;});return rows;}
 /* A split decision (majority, concurring, dissenting) gets a divider in the outline before the first heading of each opinion, from the decision's own part headings. */
 function outlineDivider(rows,i,d){const ops=(d.readerData&&d.readerData.opinion_parts)||[],h=rows[i];if(!ops.length||h.para==null)return '';const p=ops.find(o=>h.para>=o.start&&h.para<=o.end);if(!p||rows.findIndex(r=>r.para!=null&&r.para>=p.start&&r.para<=p.end)!==i)return '';return `<div class="v6-odiv">${E(p.label)}<span>${E(p.end>p.start?'paras '+p.start+'–'+p.end:'para '+p.start)}</span></div>`;}
 function outlineRows(d){const printed=printedOutline(d);if(printed)return printed;const sec=(d.readerData&&d.readerData.structure_outline)||[],heads=headings(d);if(!sec.length)return heads;if(sec[0].section)return sec.slice().sort((a,b)=>a.start-b.start||a.level-b.level);const have=new Set(sec.map(r=>r.start)),extra=heads.filter(h=>!have.has(h.start)).map(h=>({title:h.title,start:h.start,para:h.para,level:2}));return sec.concat(extra).sort((a,b)=>a.start-b.start);}
 function headings(d){const blocks=d.readerData.format_blocks||[],text=Array.from(d.item.full_text||''),out=[];blocks.forEach((b,i)=>{if(b.type!=='heading')return;const title=text.slice(b.start,b.end).join('').replace(/\s+/g,' ').trim();if(!title)return;const next=blocks.slice(i+1).find(x=>x.type==='para'&&x.num!=null);out.push({title,start:b.start,para:next?next.num:null,level:b.level||1});});return out;}
 const LANG={en:'English',fr:'French',english:'English',french:'French'};
 const TAPE='<span class="v6-tape"><b>COMING SOON</b></span>';
 function fileNumbers(d){const md=(d.readerData&&d.readerData.extracted_metadata)||[],out=[],add=v=>{v=String(v||'').trim();if(v&&!out.includes(v))out.push(v);};['header_file_number','docket','back_docket'].forEach(k=>md.filter(r=>r&&r.key===k).forEach(r=>add(r.value)));return out.sort((a,b)=>(/^A-/i.test(b)?1:0)-(/^A-/i.test(a)?1:0));}
 function aboutHtml(d){
  const cf=sideCaseFacts(d),meta=d.meta,fileNos=fileNumbers(d),docket=(fileNos.find(n=>/^IMM-/i.test(n))||fileNos[0])||extractDocketFromPayload(d.item)||cf.docket,tags=Array.from(sideTagGroups(d.tags).flatMap(g=>g.values.map(v=>({...v,category:g.category}))).sort((a,b)=>(sideTagMinor(a)?1:0)-(sideTagMinor(b)?1:0)||b.count-a.count).reduce((seen,v)=>{const key=String(v.value||v.label||v.name||'').replace(/[_\s]+/g,' ').trim().toLowerCase();if(!seen.has(key))seen.set(key,v);return seen;},new Map()).values()).slice(0,10),outl=outlineRows(d);
  /* The header shows the title, outcome, citation and judge; this panel never repeats them. */
  const lang=String(d.item.language||meta.language||'').trim(),fsOK=docket&&isFed(cf.court)&&/^IMM-[0-9]{1,6}-[0-9]{2,4}$/i.test(docket);
  const facts=[[fileNos.length>1?'Dockets':'Docket',fileNos.length?fileNos.join(', '):docket],['Heard',cf.hearing],['Decided',cf.decided],['Court',longCourt(cf.court)],['Panel',cf.panel],['Case type',caseTypeText(d)],['Minister or party',d.item.minister||meta.minister],['Language',LANG[lang.toLowerCase()]||lang],['Text from',d.item.source_name||d.item.source_type]].filter(r=>r[1]);
  return `${outl.length?`<div class="v6-sec"><h4>Outline</h4>${outlineHtml(outl,d)}</div>`:''}
  ${facts.length?`<div class="v6-sec"><h4>Key facts</h4><dl class="v6-facts">${facts.map(([k,v])=>`<dt>${E(k)}</dt><dd>${E(v)}</dd>`).join('')}</dl>${fsOK?`<a class="v6-tl" href="/data-explorer?tab=fc-history&imm=${encodeURIComponent(docket)}" target="_blank" rel="noopener">Full FC activity ↗</a>`:''}</div>`:''}
  ${tags.length?`<div class="v6-sec"><h4>Topics</h4><div class="v6-chips">${tags.map(t=>`<button type="button" class="v6-chip" data-v6-find="tag" data-v6-needles="${E(String(t.value).toLowerCase())}" data-v6-key="tag:${E(t.value)}"${sideTagMinor(t)?' data-v6-minor="1"':''} title="Find it in the decision">${E(cap(t.value))}<b>${t.count}</b></button>`).join('')}</div></div>`:''}${unitsSectionHtml(d)}`;}
 /* "II. The Decision" reads as "The Decision"; the numbering stays in the decision itself. */
 const outlineTitle=title=>String(title||'').replace(/^(?:[IVXLC]{1,6}|[A-Z]|\d{1,2}|\([a-z0-9]{1,4}\))[.)]?\s+(?=\S{3})/,(m)=>/[.)]\s+$/.test(m)?'':m);
 function outlineHtml(outl,d){let first=true;return `<div class="v6-outline${outl.length>14?' is-long':''}">${outl.map((h,i)=>{const range=h.para?String(h.para_end&&h.para_end!==h.para?h.para+'–'+h.para_end:h.para):'',lead=range&&first?(first=false,h.para_end&&h.para_end!==h.para?'paras ':'para '):'';
  return `${outlineDivider(outl,i,d)}<button type="button" class="v6-orow${h.level>2?' v6-sub v6-sub3':h.level>1?' v6-sub':''}" data-v6-outline="${h.start}"><span>${E(outlineTitle(h.title))}${h.printed===false?' <small class="v6-inf" title="The court did not print this heading; the outline placed it">inferred</small>':''}</span>${range?`<span class="v6-ct">${lead}${E(range)}</span>`:''}</button>`;}).join('')}</div>`;}


 /* unit-rows:start */
 /* Discussion units for the left panel: where each unit starts and ends (printed paragraph numbers), the rule-based role
    of the unit, and the paragraphs the position rules read as the applicant's or respondent's argument. Stored data only. */
 const UNIT_ROLE_NAMES={metadata:'Header / footer',overview:'Overview',facts:'Facts',issues:'Issues',analysis:'Analysis',disposition:'Disposition'};
 function unitOutlineRows(rd){
  const es=rd&&rd.evidence_summary,units=(es&&es.units)||[],chunks=(rd&&rd.chunks)||[],blocks=(rd&&rd.format_blocks)||[];
  const numAt=i=>{const c=chunks[i],m=c&&/^\s*\[(\d{1,3})\]/.exec(String(c.text||''));return m?Number(m[1]):null;};
  const startOf=n=>{const b=blocks.find(x=>x.type==='para'&&x.num===n);return b?b.start:null;};
  const rows=[];
  for(const u of units){
   let first=null,last=null;
   if(u.start_number!=null&&u.end_number!=null){first=u.start_number;last=u.end_number;}
   else for(let i=u.start_paragraph;i<=u.end_paragraph;i++){const n=numAt(i);if(n!==null){if(first===null)first=n;last=n;}}
   const by={};
   for(const a of u.party_arguments||[]){const n=a.paragraph_number!=null?a.paragraph_number:numAt(a.paragraph_index);if(n!==null)(by[a.party]=by[a.party]||[]).push(n);}
   rows.push({index:u.unit_index,first:first,last:last,start:first===null?null:startOf(first),role:u.role||null,roleName:u.role?(UNIT_ROLE_NAMES[u.role]||u.role):'',
    parties:['applicant','respondent'].filter(k=>by[k]).map(k=>({party:k,label:k==='applicant'?'Applicant':'Respondent',nums:by[k]}))});
  }
  return {rows:rows,roleNote:(es&&es.role_note)||'',partyNote:(es&&es.party_note)||''};
 }
 /* unit-rows:end */
 function unitsSectionHtml(d){
  const info=unitOutlineRows(d.readerData);if(!info.rows.length)return '';
  const range=r=>r.first===null?'No paragraph number':'¶'+r.first+(r.last!==r.first?'–'+r.last:'');
  const rows=v6.units?`<div class="v6-uwhy">Experimental. Roles and party arguments come from fixed text rules, not a reader.${info.roleNote?' '+E(info.roleNote):''}${info.partyNote?' '+E(info.partyNote):''}</div><div class="v6-outline">${info.rows.map(r=>{
   const label=`<span>${E(range(r))}${r.roleName?' · '+E(r.roleName):''}</span>`,sub=r.parties.length?`<small class="v6-uparty">${r.parties.map(p=>E(p.label)+' '+p.nums.map(n=>'¶'+n).join(', ')).join(' · ')}</small>`:'';
   return r.start!=null?`<button type="button" class="v6-orow v6-urow" data-v6-outline="${r.start}">${label}${sub}</button>`:`<div class="v6-orow v6-urow">${label}${sub}</div>`;}).join('')}</div>`:'';
  return `<div class="v6-sec v6-compact v6-exp"><button type="button" class="v6-outbtn${v6.units?' open':''}" data-v6-units-toggle aria-expanded="${v6.units}"><span class="v6-ot">Discussion units<small>${info.rows.length} unit${info.rows.length===1?'':'s'} · experimental</small></span><span class="v6-chev">${v6.units?'▾':'▸'}</span></button>${rows}</div>`;}

 function authorityRows(d){
  const q=v6.filter.toLowerCase(),cases=v6.af==='stat'?[]:caseGroups(d).filter(g=>!q||(g.label+' '+g.citation).toLowerCase().includes(q)).map(g=>({k:'case',key:'c:'+g.key,g})),
   acts=v6.af==='case'?[]:sideActGroups(d.citations).filter(g=>!q||(g.title+' '+g.sections.map(s=>s.number).join(' ')).toLowerCase().includes(q)).map(g=>({k:'stat',key:'s:'+g.title,g}));
  return cases.concat(acts);}
 /* An often-cited case the library does not hold has a page listing the decisions that cite it. */
 const landmarkSlug=g=>g.caseId?'':g.landmark||'';
 function caseBody(g,d){
  const rows=g.rows.filter(r=>r.target_case_id&&r.target_paragraph!=null),seen=new Set(),pins=[];rows.forEach(r=>{const k=String(r.target_paragraph);if(!seen.has(k)&&pins.length<3){seen.add(k);pins.push(r);}});
  const texts=pins.map(row=>{const r=hoverRow(row.id)||row,info=hoverCitationInfo(r);if(info.fetch&&!r._hoverFetched)hoverFetchText(r).then(ok=>{if(ok)renderPanel();});return info.text?citedTextHtml(info.text):`<div class="v6-note">${E(info.note||'')}</div>`;}).join('');
  const body=g.caseId?(texts||'<div class="v6-note">Cited without a paragraph number, so there is no pinpoint to show.</div>'):landmarkSlug(g)?`<div class="v6-note">iLit does not hold the text of this case. <a class="v6-tl" href="/cited-case/${E(landmarkSlug(g))}" target="_blank" rel="noopener">See the decisions that cite it</a></div>`:'<div class="v6-note">iLit has not matched this citation to a case in its library, so there is no paragraph to show.</div>';
  return `<div class="v6-abody">${sectionCounts(g.rows)?`<p>Cited in: ${E(sectionCounts(g.rows))}</p>`:''}${body}${g.caseId?`<button type="button" class="v6-tl" data-v6-ent="${g.caseId}" data-v6-title="${E(g.label)}" data-v6-cite="${E(g.citation)}">Who cites ${E(g.label.length>40?'this case':g.label)}</button>`:''}</div>`;}
 function actBody(g){
  const secs=lawReaderData().law_sections,buckets=new Map(),blocks=[];
  g.sections.forEach(s=>{const first=s.rows[0],key=first&&first.section_key;if(key&&secs&&secs[key]){let b=buckets.get(key);if(!b){b={rows:[]};buckets.set(key,b);blocks.push(b);}s.rows.forEach(r=>b.rows.push(r));}else blocks.push({plain:s});});
  return `<div class="v6-abody">${blocks.map(b=>{
   if(b.rows){const v=lawSectionView(b.rows[0],secs,b.rows,false);if(v){v.full=true;const counts=new Map();b.rows.forEach(r=>{const a=r.authority_section_number||'';counts.set(a,(counts.get(a)||0)+1);});
    const cl=[...counts.entries()].filter(([a])=>a).map(([a,n])=>`${a}${n>1?` ×${n}`:''}`).join(' · ');
    return `<div class="v6-sect"><div class="v6-sect-h"><strong>${E(v.where||'Section')}</strong><span class="v6-ct">${b.rows.length}</span></div>${cl&&!v.whole?`<div class="v6-cw">Cited in this decision: ${E(cl)}</div>`:''}<div class="v6-lawscroll">${lawBodyHtml(v,E)}</div></div>`;}}
   const s=b.plain||{rows:b.rows,number:'',pinpoint:'',text:''};const name=s.number?`Section ${s.number}${s.pinpoint&&s.pinpoint!==s.number?` (${s.pinpoint})`:''}`:(s.pinpoint?`Pinpoint ${s.pinpoint}`:'Whole Act or general reference');return `<div class="v6-sect"><div class="v6-sect-h"><strong>${E(name)}</strong><span class="v6-ct">${s.rows.length}</span>${s.url?`<a href="${E(s.url)}" target="_blank" rel="noopener noreferrer">Read ↗</a>`:''}</div>${s.text?citedTextHtml(s.text,true):''}</div>`;}).join('')}</div>`;}
 /* Previous and next arrows, only for an authority cited more than once. */
 const findGroup=(n,at,key)=>n>1?`<span class="v6-fg"><button type="button" ${at} data-v6-dir="-1" title="Previous place in the decision" aria-label="Previous place in the decision">↑</button><span data-v6-pos>${E(v6.cfind&&v6.cfind[key]||`${n} places`)}</span><button type="button" ${at} data-v6-dir="1" title="Next place in the decision" aria-label="Next place in the decision">↓</button></span>`:'';
 /* Rows the store already labels "not held" say so, instead of reading like a failed match. */
 const GAP_LABELS={gap_pre2001_fc_fca:'Not in the library (Federal Court or Federal Court of Appeal before 2001)',gap_other_court:'Not in the library (a court outside the Federal Courts and the Supreme Court)',gap_irb_tribunal:'Not in the library (tribunal decision)',gap_in_scope_not_held:'Not in the library (not held yet)'};
 function gapLabel(g){const row=(g.rows||[]).find(r=>GAP_LABELS[r.resolution_status]);return row?GAP_LABELS[row.resolution_status]:'Not matched to a case in the library';}
 function authoritiesHtml(d){
  const all=authorityRows(d),nCase=caseGroups(d).length,nStat=lawCount(d);
  const chips=[['all','All',nCase+nStat],['case','Cases',nCase],['stat','Statutes',nStat]].map(([k,l,n])=>`<button type="button" class="${v6.af===k?'on':''}" aria-pressed="${v6.af===k}" data-v6-af="${k}">${l} ${N(n)}</button>`).join('');
  /* "ss. 200(1)(b), 216(1)(b)" when every provision has a number, otherwise the decision's own words. */
  const lawParts=g=>{const list=g.sections.slice(0,4),more=g.sections.length>4?` and ${g.sections.length-4} more`:'';if(list.length&&list.every(s=>s.number))return (list.length>1?'ss. ':'s. ')+list.map(s=>s.number).join(', ')+more;
   return list.map(s=>s.number?`s. ${s.number}`:String((s.rows[0]&&(s.rows[0].citation_text||s.rows[0].normalized_citation))||'').replace(/\s+/g,' ').trim().replace(/[,;]$/,'').replace(/^(.{0,39}\S)(?=\s|$).*$/,(all,head)=>all.length>40?head+' …':all)).filter(words=>words&&!String(g.title||'').toLowerCase().includes(words.toLowerCase())).join(' · ')+more;};
  /* "para. 15, paras. 10, 25 and 127-128" reads "paras 10, 15, 25, 127-128"; a page pinpoint stays as the decision writes it. */
  const pins=g=>{const list=[...g.paras];if(!list.length)return '';const nums=list.map(x=>/^paras?\.?\s*(\d.*)$/i.exec(x)),parts=nums.every(Boolean)?nums.flatMap(m=>m[1].replace(/\s*[-–—]\s*/g,'-').split(/\s*(?:,|;|&|\band\b|\bet\b)\s*/i).filter(Boolean)):[],all=parts.length>0&&parts.every(p=>/^\d+(?:-\d+)?$/.test(p)),shown=all?[...new Set(parts)].sort((a,b)=>parseInt(a,10)-parseInt(b,10)||a.length-b.length):list,most=all?6:4,more=shown.length>most?` and ${shown.length-most} more`:'';return (all?(shown.length>1||/-/.test(shown[0])?'paras ':'para '):'')+shown.slice(0,most).join(', ')+more;};
  const rows=all.map(r=>{const g=r.g,isCase=r.k==='case',open=v6.open===r.key,name=isCase?g.label:g.title,n=isCase?g.rows.length:g.total,needles=isCase?[...g.jump].join('|'):g.sections.flatMap(s=>[...s.jump]).join('|'),at=`data-v6-find="${isCase?'cite':'act'}" data-v6-needles="${E(needles)}" data-v6-key="${E(r.key)}"`;
   const sub=isCase?(g.caseId?[g.citation&&g.citation!==g.label?g.citation:'',pins(g)].filter(Boolean).join(' · '):gapLabel(g)):lawParts(g);
   const link=isCase?(g.caseId?`<button type="button" class="v6-tl" data-v6-newtab="${g.caseId}" title="Open this decision in a new tab" aria-label="Open ${E(name)} in a new tab">Open</button>`:landmarkSlug(g)?`<a class="v6-tl" href="/cited-case/${E(landmarkSlug(g))}" target="_blank" rel="noopener" aria-label="See who cites ${E(name)}">Who cites it</a>`:''):(g.url?`<a class="v6-tl" href="${E(g.url)}" target="_blank" rel="noopener noreferrer" title="Read it on the Justice Laws site" aria-label="Open ${E(name)} on the Justice Laws site">Open</a>`:'');
   return `<div class="v6-arow${open?' open':''}"><div class="v6-ahead" data-v6-row="${E(r.key)}" ${at}><button type="button" class="v6-aname" aria-expanded="${open}" title="${open?'Close':'Find it in the decision'}">${E(name)}</button><div class="v6-l2"><span data-v6-sub>${E(sub)}</span><span class="v6-aside">${findGroup(n,at,r.key)}${link}</span></div></div>${open?(isCase?caseBody(g,d):actBody(g)):''}</div>`;}).join('');
  return `<input class="v6-filter" type="search" data-v6-filter placeholder="Filter authorities" aria-label="Filter authorities" value="${E(v6.filter)}"><div class="v6-seg" role="group" aria-label="Show">${chips}</div>${rows||`<p class="v6-lead">${v6.filter?'Nothing matches.':'No authorities were found in this decision.'}</p>`}`;}

 const ititle=(name,sub,back,extra)=>`<div class="v6-ititle"><button type="button" class="v6-tl" data-v6-back>← ${E(back)}</button><h3 class="v6-big">${E(name)}</h3>${sub?`<p class="v6-lead">${E(sub)}</p>`:''}${extra||''}</div>`;
 const backLabel=()=>v6.stack.length?v6.stack[v6.stack.length-1].label:'Overview';
 const ownYear=item=>{const m=/\b((?:18|19|20)\d{2})\b/.exec(String(item.date||''))||/\b((?:18|19|20)\d{2})\b/.exec(String(item.citation||''));return m?m[1]:'';};
 function citedByHtml(d){const n=d.metrics&&d.metrics.in_degree;return `<div class="v6-pane"><div data-v6-intel="${readerState.caseId}" data-v6-known="${n==null?'':Number(n)}" data-v6-year="${ownYear(d.item)}"></div></div>`;}
 /* A cited case opened from a citation: who cites it, and its judge, without leaving the decision being read. */
 function entityHtml(entity){
  const pane=v6.isub==='intel'?`<div data-v6-intel="${entity.id}" data-v6-year="${ownYear({citation:entity.cite})}"></div>`:`<div data-v6-judgebox data-v6-judge-name="${E(entity.judge||'')}" data-v6-court="${E(entity.court||'')}" data-v6-entity="${entity.id}"></div>`;
  return ititle(entity.title,entity.cite,backLabel(),`<button type="button" class="v6-tl" data-v6-newtab="${entity.id}">Open this decision ↗</button>`)+(window.ILIT_JUDGES_OFF?'':subTabs([['intel','Cited by'],['judge','Judge']],v6.isub,'data-v6-isub'))+`<div class="v6-pane">${pane}</div>`;}
 function statuteHtml(view){return ititle(view.title,view.sub||'',backLabel())+`<div class="v6-pane"><div class="v6-soon">${TAPE}<h4>Statute intelligence</h4><p>Coming soon.</p></div></div>`;}


 const TABS=[['about','Overview'],['auth','Authorities'],['intel','Cited by']];
 function panelHtml(d){
  if(v6.view&&v6.view.type==='judge')return `${ititle(benchLabel(v6.view.name),'',backLabel())}<div class="v6-pane"><div data-v6-judgebox data-v6-judge-name="${E(v6.view.name)}" data-v6-court="${E(v6.view.court||'')}"></div></div>`;
  if(v6.view&&v6.view.type==='statute')return statuteHtml(v6.view);
  if(v6.view&&v6.view.type==='case')return entityHtml(v6.view.entity);
  /* An uploaded document is not in the library, so nothing can cite it. */
  const count={auth:caseGroups(d).length+lawCount(d),intel:d.metrics&&d.metrics.in_degree},shown=TABS.filter(([k])=>!(k==='intel'&&isLive()));
  const tabs=`<nav class="v6-tabs" role="tablist">${shown.map(([k,l])=>`<button type="button" role="tab" data-v6-tab="${k}" class="${v6.tab===k?'on':''}" aria-selected="${v6.tab===k}">${l}${count[k]==null?'':` <span>${N(count[k])}</span>`}</button>`).join('')}</nav>`;
  const content=v6.tab==='about'?`<div class="v6-pane">${aboutHtml(d)}</div>`:v6.tab==='auth'?`<div class="v6-pane">${authoritiesHtml(d)}</div>`:citedByHtml(d);
  return tabs+content;}
 function renderPanel(){
  if(!readerState.payload)return;
  const d=sideData();
  if(v6.caseId!==readerState.caseId){Object.assign(v6,{caseId:readerState.caseId,tab:'about',isub:'intel',open:null,view:null,stack:[],filter:'',af:'all',cursor:{},cfind:{}});clearCards();}
  const keep=side.querySelector('[data-v6-filter]'),focused=keep&&document.activeElement===keep,pos=keep?keep.selectionStart:0,scroll=side.querySelector('.v6-pane');const top=scroll?scroll.scrollTop:0;
  side.innerHTML=panelHtml(d);
  const pane=side.querySelector('.v6-pane');if(pane&&top)pane.scrollTop=top;
  if(focused){const f=side.querySelector('[data-v6-filter]');if(f){f.focus();f.setSelectionRange(pos,pos);}}
  const intel=side.querySelector('[data-v6-intel]');if(intel)fillIntel(intel,Number(intel.dataset.v6Intel));
  const jb=side.querySelector('[data-v6-judgebox]');
  if(jb){if(jb.dataset.v6Entity&&!jb.dataset.v6JudgeName){const id=Number(jb.dataset.v6Entity);jb.innerHTML='<div class="v6-note">Loading judge profile…</div>';getJson(`/analytics/search/cases/${id}`).then(data=>{const item=data.case||{};if(v6.view&&v6.view.entity){v6.view.entity.judge=sideJudge(item.judge);v6.view.entity.court=item.court||v6.view.entity.court;}if(jb.isConnected)fillJudge(jb,sideJudge(item.judge),item.court||'');}).catch(()=>{jb.innerHTML='<div class="v6-note">The decision maker could not be loaded.</div>';});}
   else fillJudge(jb,jb.dataset.v6JudgeName,jb.dataset.v6Court);}
  renderCard(d);
  syncChips();
  markSection();
 }
 renderReaderSidebar=function(){try{renderPanel();syncChips();}catch(error){console.warn('Reader panel failed',error);}};

 /* ---------- Save to Workbench (demo sign-in; stored server side per demo user) ---------- */
 const wb={signedIn:false,pinned:false};
 function paintSave(label){const b=document.getElementById('v6SaveWb');if(b){b.textContent=label;b.classList.toggle('is-saved',wb.pinned);}}
 /* The card is re-rendered several times per open; ask the server once per case and share the answer. */
 let pinStateFor=null,pinStateReq=null;
 async function syncSave(id){
  if(!id)return;
  if(pinStateFor!==id){pinStateFor=id;pinStateReq=getJson('/workbench/api/pins/state?case_id='+encodeURIComponent(id));}
  const req=pinStateReq;
  try{const r=await req;if(pinStateReq===req){wb.signedIn=r.signed_in;wb.pinned=r.pinned;}}catch(error){if(pinStateReq===req){wb.signedIn=false;wb.pinned=false;pinStateFor=null;}}
  paintSave(wb.pinned?'Saved to Workbench ✓':'Save to Workbench');
 }
 async function saveToWorkbench(id){
  if(wb.pinned){window.open('/workbench#home','_blank','noopener');return;}
  if(!wb.signedIn){window.open('/workbench','_blank','noopener');paintSave('Sign in on the Workbench, then save');return;}
  try{
   const response=await fetch('/workbench/api/pins',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({case_id:Number(id)})});
   if(response.status===401){wb.signedIn=false;window.open('/workbench','_blank','noopener');return;}
   if(!response.ok)throw new Error('failed');
   wb.pinned=true;paintSave('Saved to Workbench ✓');
  }catch(error){paintSave('Could not save, try again');}
 }

 /* ---------- title card ---------- */
 /* stored case type (primary only, no AI); empty for decisions without a label so nothing is drawn */
 function caseTypeText(d){const t=d&&d.readerData&&d.readerData.case_type,p=t&&t.primary;return p&&p.label?p.label+(p.provision?' ('+p.provision+')':''):'';}
 function renderCard(d){
  const title=document.getElementById('decisionTitle');let kick=document.getElementById('v6Kicker'),card=document.getElementById('v6Card');
  if(!kick){kick=document.createElement('div');kick.id='v6Kicker';title.before(kick);}
  if(!card){card=document.createElement('div');card.id='v6Card';title.after(card);}
  const cf=sideCaseFacts(d),item=d.item,outcome=sideOutcome(item);
  const bits=[cf.citation?`<b>${E(cf.citation)}</b>`:'',E(longCourt(cf.court)),cf.decided?`Decided ${E(cf.decided)}`:'',cf.judge?(cf.court==='RPD'?E(benchLabel(cf.judge)):`<button type="button" class="v6-lk" data-v6-go="judge">${E(benchLabel(cf.judge))}</button>`):''].filter(Boolean);
  kick.innerHTML=item.id?`<span class="v6-actions"><button type="button" data-v6-copy>Copy citation</button>${item.source_url?`<a href="${E(item.source_url)}" target="_blank" rel="noopener noreferrer">Source ↗</a>`:''}<button type="button" data-v6-save="${E(item.id)}" id="v6SaveWb">Save to Workbench</button></span>`:'';
  card.innerHTML=`<div class="v6-facts-strip">${outcome?`<span class="v6-pill ${outcome.cls}"${outcome.note?` title="${E(outcome.note)}"`:''}>${E(outcomeText(outcome))}</span>`:''}${bits.map(b=>`<span>${b}</span>`).join('')}</div>`;
   syncSave(item&&item.id);
 }

 /* ---------- find in the text, jump to outline ---------- */
 function flash(el){document.querySelectorAll('.v6-flash').forEach(x=>x.classList.remove('v6-flash'));el.classList.add('v6-flash');setTimeout(()=>el.classList.remove('v6-flash'),1800);}
 /* The court record is folded, and marks inside it cannot be scrolled to until it is open. */
 function reveal(el){for(let box=el.closest('details');box;box=box.parentElement&&box.parentElement.closest('details'))box.open=true;return el;}
 function findMarks(button){return sideFindMarks(button.dataset.v6Find==='cite'?'cite':button.dataset.v6Find,button.dataset.v6Needles||'');}
 function runFind(button,dir){const marks=findMarks(button),key=button.dataset.v6Key,row=button.closest('.v6-arow'),pos=row&&row.querySelector('[data-v6-pos]');
  if(!marks.length){const say=pos||(row?row.querySelector('[data-v6-sub]'):button),old=say.innerHTML;say.textContent='Not found in the text';setTimeout(()=>{say.innerHTML=old;},1800);return;}
  body.querySelectorAll('.v6-found').forEach(m=>m.classList.remove('v6-found'));marks.forEach(m=>m.classList.add('v6-found')); /* what was asked for shows even while its highlight is switched off */
  const index=((v6.cursor[key]??(dir<0?0:-1))+(dir<0?-1:1)+marks.length)%marks.length;v6.cursor[key]=index;const target=reveal(marks[index]);target.scrollIntoView({behavior:'smooth',block:'center'});flash(target);
  if(pos){pos.textContent=`${index+1} of ${marks.length}`;v6.cfind[key]=pos.textContent;}}
 function jumpOutline(start){const el=document.getElementById('decision-source-'+start);if(el){reveal(el).scrollIntoView({behavior:'smooth',block:'start'});flash(el);}}
 /* The outline marks the section being read: the last heading above the upper third of the text. */
 function markSection(){const rows=[...side.querySelectorAll('.v6-outline [data-v6-outline]')];if(!rows.length)return;const pane=body.closest('.reader-pane')||body,line=Math.max(pane.getBoundingClientRect().top,0)+Math.min(pane.clientHeight,window.innerHeight)/3;let on=null;
  rows.forEach(row=>{const el=document.getElementById('decision-source-'+row.dataset.v6Outline);if(el&&el.offsetParent&&el.getBoundingClientRect().top<=line)on=row;});
  rows.forEach(row=>{const is=row===on;if(row.classList.contains('on')!==is){row.classList.toggle('on',is);if(is)row.setAttribute('aria-current','true');else row.removeAttribute('aria-current');}});
  const box=on&&on.closest('.is-long');if(box&&(on.offsetTop<box.scrollTop||on.offsetTop+on.offsetHeight>box.scrollTop+box.clientHeight))box.scrollTop=on.offsetTop-box.clientHeight/3;}
 let marking=false;document.addEventListener('scroll',event=>{if(marking||side.contains(event.target))return;marking=true;requestAnimationFrame(()=>{marking=false;markSection();});},{capture:true,passive:true});


 /* Topic chips count only what the page highlights, so a chip never promises more than the text shows. */
 function syncChips(){const root=document.getElementById('decisionBody');if(!root||!root.querySelector('.fmt-decision'))return;document.querySelectorAll('.v6-chips').forEach(box=>{const counts=new Map();root.querySelectorAll('mark.tag-highlight[data-tag-name]').forEach(m=>{const k=String(m.dataset.tagName||'').toLowerCase();counts.set(k,(counts.get(k)||0)+1);});
  const chips=[...box.querySelectorAll('.v6-chip[data-v6-key^="tag:"]')];if(!chips.length)return;if(!root.querySelector('mark.tag-highlight'))return;
  chips.forEach(c=>{const k=String(c.dataset.v6Key||'').slice(4).toLowerCase(),n=counts.get(k)||0,b=c.querySelector('b');if(!n){c.remove();return;}if(b)b.textContent=n;c.dataset.v6Count=n;});
  [...box.querySelectorAll('.v6-chip')].sort((a,b)=>(+(a.dataset.v6Minor||0))-(+(b.dataset.v6Minor||0))||(+b.dataset.v6Count||0)-(+a.dataset.v6Count||0)).forEach(c=>box.append(c));});}
 /* ---------- left panel clicks ---------- */
 function go(view){if(v6.view)v6.stack.push({view:v6.view,isub:v6.isub,label:v6.view.type==='judge'?'Judge':v6.view.type==='statute'?'Statute':(v6.view.entity.title||'Case').slice(0,28)});else v6.stack.push({view:null,isub:v6.isub,label:v6.tab==='auth'?'Authorities':v6.tab==='intel'?'Cited by':'Overview'});v6.view=view;v6.isub='intel';renderPanel();}
 function back(){const prev=v6.stack.pop();if(prev){v6.view=prev.view;v6.isub=prev.isub;}else v6.view=null;renderPanel();}
 const openPanel=()=>{if(layout.classList.contains('is-target-collapsed'))document.getElementById('toggleCaseInformation')?.click();};
 side.addEventListener('click',event=>{const t=event.target;let m;
  if(m=t.closest('[data-v6-retry-intel]')){const box=m.closest('[data-v6-intel]');if(box)fillIntel(box,Number(m.dataset.v6RetryIntel));return;}
  if(t.closest('[data-v6-back]'))return back();
  if(m=t.closest('[data-v6-tab]')){v6.tab=m.dataset.v6Tab;v6.isub='intel';v6.filter='';return renderPanel();}
  if(m=t.closest('[data-v6-isub]')){v6.isub=m.dataset.v6Isub;return renderPanel();}
  if(m=t.closest('[data-v6-af]')){v6.af=m.dataset.v6Af;return renderPanel();}
  if(m=t.closest('[data-v6-units-toggle]')){v6.units=!v6.units;return renderPanel();}
  if(m=t.closest('[data-v6-dir]'))return runFind(m,Number(m.dataset.v6Dir));
  if(m=t.closest('.v6-aside [data-v6-newtab]'))return openFull(m.dataset.v6Newtab);
  if(m=!t.closest('.v6-aside a')&&t.closest('[data-v6-row]')){const key=m.dataset.v6Row,opening=v6.open!==key;v6.open=opening?key:null;renderPanel();const row=side.querySelector('.v6-arow.open');if(row){row.scrollIntoView({block:'nearest'});runFind(row.querySelector('.v6-ahead'),1);}return;}
  if(m=t.closest('[data-v6-find]'))return runFind(m,1);
  if(m=t.closest('[data-v6-stat]'))return go({type:'statute',title:m.dataset.v6Stat,sub:m.dataset.v6Sub||''});
  if(m=t.closest('[data-v6-outline]'))return jumpOutline(m.dataset.v6Outline);
  if(m=t.closest('[data-v6-judge]'))return go({type:'judge',name:m.dataset.v6Judge});
  if(m=t.closest('[data-v6-ent]')){const id=Number(m.dataset.v6Ent);return go({type:'case',entity:{id,title:m.dataset.v6Title||'Cited case',cite:m.dataset.v6Cite||'',judge:'',court:''}});}
  if(m=t.closest('[data-v6-newtab]'))return openFull(m.dataset.v6Newtab);
 });
 side.addEventListener('input',event=>{if(event.target.matches('[data-v6-filter]')){v6.filter=event.target.value;renderPanel();}});
 head.addEventListener('click',event=>{const t=event.target;let m;
  if(t.closest('[data-v6-save]')){saveToWorkbench(t.closest('[data-v6-save]').dataset.v6Save);return;}
  if(t.closest('[data-v6-copy]')){document.getElementById('readerCopyCite')?.click();const b=t.closest('[data-v6-copy]'),old=b.textContent;b.textContent='Copied';setTimeout(()=>{b.textContent=old;},1400);return;}
  if(t.closest('[data-v6-go="judge"]')){const cf=sideCaseFacts(sideData());openPanel();v6.stack=[];v6.view=null;go({type:'judge',name:cf.judge,court:cf.court});}});

 /* ---------- hover cards: colour matched ---------- */
 const SEL='#decisionBody [data-authority]';
 const kindOf=el=>el.classList.contains('tag-highlight')?'tag':el.classList.contains('chunk-statute')?'stat':'case';
 document.addEventListener('mouseover',event=>{const el=event.target.closest?.(SEL);if(!el)return;const tip=document.querySelector('.reader-hover-tooltip');if(tip){tip.classList.remove('v6-case','v6-stat','v6-tag');tip.classList.add('v6-'+kindOf(el));}});

 /* ---------- click card with a pin ---------- */
 const PIN='<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M9.5 1.5l5 5-1.6.9-2.2 2.2.4 3-1.2 1.2-2.9-2.9-4 4-.8-.8 4-4-2.9-2.9 1.2-1.2 3 .4 2.2-2.2z" fill="currentColor"/></svg>';
 const io=new IntersectionObserver(entries=>entries.forEach(entry=>{const card=entry.target;if(!entry.isIntersecting&&!card.classList.contains('is-pinned'))dropCard(card.dataset.v6Key);}),{threshold:0});
 function dropCard(key){const card=v6.cards.get(key);if(!card)return;io.unobserve(card);card.remove();v6.cards.delete(key);document.querySelectorAll('.v6-sel').forEach(x=>{if(x.dataset.v6CardKey===key)x.classList.remove('v6-sel');});updateClear();}
 function dropUnpinned(){[...v6.cards.entries()].forEach(([key,card])=>{if(!card.classList.contains('is-pinned'))dropCard(key);});}
 function clearCards(){[...v6.cards.keys()].forEach(dropCard);}
 function updateClear(){const n=[...v6.cards.values()].filter(card=>card.classList.contains('is-pinned')).length,b=document.getElementById('v6Clear');if(b){b.hidden=!n;b.textContent=`Clear pinned cards (${n})`;}}
 function blockOf(el){return el.closest('.fmt-para, .fmt-quote, .fmt-heading, .fmt-meta, .fmt-footer-line, .chunk-body, .fmt-decision > *');}
 function citationCardHtml(el){
  const kind=kindOf(el);
  if(kind==='tag'){const title=String(el.getAttribute('title')||''),parts=title.split(': ');return `<div class="v6-ck">Topic</div><div class="v6-ct2">${E(cap(el.dataset.authority||el.textContent))}</div>${parts.length>1?`<div class="v6-cl">${E(cap(parts[0]))}</div>`:''}`;}
  const row=el.dataset.citeId?hoverRow(el.dataset.citeId):null;
  if(!row)return `<div class="v6-ck">${kind==='stat'?'Statute or regulation':'Cited case'}</div><div class="v6-ct2">${E(el.textContent)}</div>`;
  const info=hoverCitationInfo(row);if(info.fetch&&!row._hoverFetched)hoverFetchText(row).then(ok=>{if(!ok)return;const card=v6.cards.get(cardKey(el));if(card&&card.isConnected){const btns=card.querySelector('.v6-cbtns');card.innerHTML=citationCardHtml(el);card.appendChild(btns);}});
  return `<div class="v6-ck">${E(info.kind)}</div><div class="v6-ct2">${E(info.title)}</div>${info.label?`<div class="v6-cl">${E(info.label)}</div>`:''}${sectionLine(row)?`<div class="v6-cw">Cited in the ${E(sectionLine(row))}</div>`:''}${info.section?`<div class="v6-cscroll">${lawBodyHtml(info.section,E)}</div>`:info.text?`<div class="v6-cscroll">${citedTextHtml(info.text,kind==='stat')}</div>`:`<div class="v6-cn">${E(info.note||'')}</div>`}${row.target_case_id?'<div class="v6-dh">Double-click the citation to open this case in a new tab</div>':''}`;}
 /* Card buttons: an "i" that opens who cites the case in the left panel (a statute goes to its Coming soon page) and a pin. */
 const INFO_I='<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="6.4" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="8" cy="4.9" r="1" fill="currentColor"/><path d="M8 7.3v4.2" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>';
 function cardButtons(el){const kind=el?kindOf(el):'para',row=el&&el.dataset.citeId?hoverRow(el.dataset.citeId):null;
  const info=kind==='case'?(row&&row.target_case_id?`<button type="button" class="v6-ibtn" data-v6-i="case" title="Who cites this case" aria-label="Who cites this case">${INFO_I}</button>`:`<button type="button" class="v6-ibtn" disabled title="iLit has not matched this citation to a case in its library" aria-label="Not matched to a case in the library">${INFO_I}</button>`):kind==='stat'?`<button type="button" class="v6-ibtn" data-v6-i="stat" title="Statute intelligence" aria-label="Statute intelligence">${INFO_I}</button>`:'';
  return `<span class="v6-cbtns">${info}<button type="button" class="v6-pinbtn" title="Pin this card so it stays" aria-label="Pin card">${PIN}</button></span>`;}
 function openIntel(card){const key=card.dataset.v6Key,el=[...document.querySelectorAll('#decisionBody [data-v6-card-key]')].find(x=>x.dataset.v6CardKey===key);if(!el)return;
  openPanel();
  if(kindOf(el)==='stat'){const row=el.dataset.citeId?hoverRow(el.dataset.citeId):null,info=row?hoverCitationInfo(row):null;go({type:'statute',title:(info&&info.title)||el.textContent,sub:(info&&info.label)||''});}
  else{const row=el.dataset.citeId?hoverRow(el.dataset.citeId):null;if(!row||!row.target_case_id)return;go({type:'case',entity:{id:row.target_case_id,title:row.target_title||row.target_citation||el.textContent,cite:row.target_citation||'',judge:'',court:''}});}
  side.scrollTop=0;}
 const cardKey=el=>'c:'+(el.dataset.citeId||el.textContent);
 function showCard(el){
  const key=cardKey(el),old=v6.cards.get(key);
  if(old){if(!old.classList.contains('is-pinned'))dropCard(key);return;}
  dropUnpinned();const block=blockOf(el);if(!block)return;
  const card=document.createElement('div');card.className='v6-card2 v6-'+kindOf(el);card.dataset.v6Key=key;card.innerHTML=citationCardHtml(el)+cardButtons(el);
  block.after(card);v6.cards.set(key,card);el.classList.add('v6-sel');el.dataset.v6CardKey=key;requestAnimationFrame(()=>io.observe(card));}
 function showParaCard(para){
  const key='p:'+para.dataset.para,old=v6.cards.get(key);if(old){if(!old.classList.contains('is-pinned'))dropCard(key);return;}
  dropUnpinned();const title=String(para.getAttribute('title')||''),count=(/(\d[\d,]*)/.exec(title)||[])[1]||'';
  const card=document.createElement('div');card.className='v6-card2 v6-para';card.dataset.v6Key=key;
  card.innerHTML=`<div class="v6-ck">Paragraph ${E(para.dataset.para)}</div><div class="v6-ct2">${count?`Cited by ${E(count)} case${Number(count.replace(/,/g,''))===1?'':'s'}`:'Cited by other cases'}</div><div class="v6-cl">${E(title.replace(/^Cited by [\d,]+ cases?[.:]?\s*/i,'')||'Other decisions in the iLit library cite this paragraph by number.')}</div>${cardButtons(null)}`;
  para.after(card);v6.cards.set(key,card);requestAnimationFrame(()=>io.observe(card));}
 let clickTimer=null;
 body.addEventListener('click',event=>{
  const ib=event.target.closest('.v6-ibtn');if(ib){if(!ib.disabled)openIntel(ib.closest('.v6-card2'));return;}
  const pin=event.target.closest('.v6-pinbtn');if(pin){const card=pin.closest('.v6-card2');card.classList.toggle('is-pinned');pin.title=card.classList.contains('is-pinned')?'Unpin':'Pin this card so it stays';updateClear();return;}
  const num=event.target.closest('.fmt-para.is-cited-by .fmt-para-num');if(num){showParaCard(num.closest('.fmt-para'));return;}
  const el=event.target.closest(SEL);if(!el||event.target.closest('.v6-card2'))return;if(body.classList.contains('hide-'+{case:'cites',stat:'laws',tag:'tags'}[kindOf(el)]))return;event.stopImmediatePropagation();clearTimeout(clickTimer);clickTimer=setTimeout(()=>showCard(el),230);},true);
 body.addEventListener('dblclick',event=>{const el=event.target.closest(SEL);if(!el)return;clearTimeout(clickTimer);window.getSelection().removeAllRanges();
  const row=el.dataset.citeId?hoverRow(el.dataset.citeId):null;if(!row)return;
  if(row.target_case_id)return openFull(row.target_case_id);
  const sec=/^\d{1,3}(?:\.\d+)?[A-Za-z]?/.exec(String(row.section_number||row.pinpoint||''));
  if(row.instrument_key&&sec)return void window.open(`/statute-library?act=${encodeURIComponent(row.instrument_key)}&section=${encodeURIComponent(sec[0])}`,'_blank','noopener');
  const url=row.legislation_url||row.authority_document_url;if(url)window.open(url,'_blank','noopener');});
 openLinkedCase=function(){};
 document.addEventListener('keydown',event=>{if(event.key==='Escape'&&[...v6.cards.values()].some(c=>c.classList.contains('is-pinned')))clearCards();});

 /* ---------- Search this decision ---------- */
 const bar=document.querySelector('.reader-evidence-bar');let hits=[],cursor=-1,input,counter,prev,next;
 if(bar){const wrap=document.createElement('div');wrap.className='v6-ft';wrap.innerHTML='<input id="v6Search" type="search" placeholder="Search this decision" autocomplete="off" aria-label="Search this decision"><span class="v6-ftc" id="v6SearchCount" aria-live="polite"></span><button type="button" id="v6SearchPrev" title="Previous (Shift+Enter)" disabled>Previous</button><button type="button" id="v6SearchNext" title="Next (Enter)" disabled>Next</button>';
  const clear=document.createElement('button');clear.type='button';clear.id='v6Clear';clear.className='v6-clear';clear.hidden=true;clear.addEventListener('click',clearCards);
  const hide=document.createElement('button');hide.type='button';hide.className='v6-hide';const sayHide=()=>{const off=layout.classList.contains('is-target-collapsed');hide.textContent=off?'Show panel':'Hide panel';hide.setAttribute('aria-expanded',String(!off));};
  hide.addEventListener('click',()=>document.getElementById('toggleCaseInformation')?.click());new MutationObserver(sayHide).observe(layout,{attributes:true,attributeFilter:['class']});sayHide();
  bar.append(clear,wrap,hide);input=wrap.querySelector('#v6Search');counter=wrap.querySelector('#v6SearchCount');prev=wrap.querySelector('#v6SearchPrev');next=wrap.querySelector('#v6SearchNext');}
 function clearHits(){document.querySelectorAll('#decisionBody .v6-hit').forEach(span=>{const parent=span.parentNode;span.replaceWith(document.createTextNode(span.textContent));parent.normalize();});hits=[];cursor=-1;}
 function showHit(){hits.forEach((h,i)=>h.classList.toggle('cur',i===cursor));if(hits[cursor])reveal(hits[cursor]).scrollIntoView({behavior:'smooth',block:'center'});counter.textContent=hits.length?`${cursor+1} of ${N(hits.length)}`:(input.value.trim().length>1?'Not found':'');prev.disabled=next.disabled=!hits.length;}
 function runSearch(){clearHits();const value=input.value.trim();if(value.length<2){showHit();return;}
  const re=new RegExp(value.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'gi'),root=body.querySelector('.fmt-decision')||body,walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,{acceptNode:n=>n.parentElement&&n.parentElement.closest('.v6-card2, script, style')?NodeFilter.FILTER_REJECT:NodeFilter.FILTER_ACCEPT}),nodes=[];
  while(walker.nextNode())nodes.push(walker.currentNode);
  nodes.forEach(node=>{const text=node.nodeValue;re.lastIndex=0;let m,last=0,frag=null;while((m=re.exec(text))){if(!m[0].length){re.lastIndex++;continue;}frag=frag||document.createDocumentFragment();frag.append(text.slice(last,m.index));const span=document.createElement('span');span.className='v6-hit';span.textContent=m[0];frag.append(span);hits.push(span);last=m.index+m[0].length;}if(frag){frag.append(text.slice(last));node.replaceWith(frag);}});
  cursor=hits.length?0:-1;showHit();}
 const step=delta=>{if(!hits.length)return;cursor=(cursor+delta+hits.length)%hits.length;showHit();};
 if(input){input.addEventListener('input',runSearch);input.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();step(event.shiftKey?-1:1);}if(event.key==='Escape'){input.value='';runSearch();input.blur();event.stopPropagation();}});prev.addEventListener('click',()=>step(-1));next.addEventListener('click',()=>step(1));
  document.addEventListener('keydown',event=>{if((event.ctrlKey||event.metaKey)&&event.key==='f'&&!document.getElementById('caseReaderPanel').hidden){event.preventDefault();input.focus();input.select();}});}

 /* A fresh render of the text drops the cards and the hits. */
 const previousSetReaderMode=setReaderMode;
 setReaderMode=function(mode){clearCards();if(input){hits=[];cursor=-1;if(counter){counter.textContent='';prev.disabled=next.disabled=true;}input.value='';}previousSetReaderMode(mode);syncChips();};
 /* Highlights in the order Citations, Statutes, Topics (the old bar says Acts and Tags). Only citations are on at first; each person's choice is kept in their browser. */
 (function(){const legend=document.querySelector('.reader-layer-legend');if(!legend)return;const by=k=>legend.querySelector(`[data-layer="${k}"]`);
  const names={cites:'Citations',laws:'Statutes',tags:'Topics'},KEY='ilit-reader-highlights';let on={cites:true,laws:false,tags:false};try{on={...on,...JSON.parse(localStorage.getItem(KEY)||'{}')};}catch(error){}
  const title=document.createElement('span');title.className='v6-hl';title.textContent='Highlight';legend.prepend(title);
  ['cites','laws','tags'].forEach(k=>{const b=by(k);if(!b)return;legend.append(b);const dot=b.querySelector('i,.dot,span');const label=[...b.childNodes].reverse().find(n=>n.nodeType===3&&n.nodeValue.trim());if(label)label.nodeValue=' '+names[k];else if(!dot)b.textContent=names[k];b.title=`Show or hide ${names[k].toLowerCase()} in the text`;b.setAttribute('aria-pressed',String(!!on[k]));body.classList.toggle('hide-'+k,!on[k]);});
  legend.addEventListener('click',event=>{const b=event.target.closest('[data-layer]');if(!b)return;setTimeout(()=>{on[b.dataset.layer]=b.getAttribute('aria-pressed')==='true';try{localStorage.setItem(KEY,JSON.stringify(on));}catch(error){}});});})();

 /* Everything the court prints above the first paragraph (parties, counsel, court record, headnote) folds into one line, together with a
    copy of the record from the end of the decision. Headings just above the first paragraph stay with the text. A decision whose first
    numbered paragraph is not 1 keeps its text open: only its opening caption lines fold, so no reasons are ever hidden. */
 const FRONT='.fmt-source,.fmt-courtline,.fmt-connector,.fmt-caption,.fmt-role,.fmt-doctitle,.fmt-meta';
 function recordEnd(kids){const firstPara=kids.findIndex(k=>k.matches('.fmt-para'));let end;
  if(firstPara>=0&&kids[firstPara].dataset.para==='1'){end=firstPara;while(end>0&&kids[end-1].matches('.fmt-heading'))end--;return end;}
  end=kids.findIndex(k=>!k.matches(FRONT));return end<0?0:end;}
 function foldRecord(){const root=body.querySelector('.fmt-decision');if(!root||root.querySelector('.v6-record'))return;
  const kids=[...root.children],end=recordEnd(kids);
  const front=kids.slice(0,end),foot=kids.slice(end).filter(k=>k.matches('.fmt-footer'));if(!front.length&&!foot.length)return;
  const long=front.reduce((sum,k)=>sum+k.textContent.length,0)>4000,box=document.createElement('details');box.className='v6-record';box.innerHTML=`<summary>${long?'Parties, counsel, court record and headnote':'Parties, counsel and court record'}</summary>`;root.prepend(box);box.append(...front);
  foot.forEach(k=>{const copy=k.cloneNode(true);copy.classList.add('fmt-footer-top');[copy,...copy.querySelectorAll('[id]')].forEach(n=>n.removeAttribute('id'));box.append(copy);});
  box.querySelectorAll('details').forEach(k=>{k.open=true;});markSection();}
 new MutationObserver(foldRecord).observe(body,{childList:true});foldRecord();

 new MutationObserver(()=>syncChips()).observe(body,{childList:true});
 if(readerState.payload)renderPanel();
})();
