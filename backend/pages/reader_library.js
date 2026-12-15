/* Reader: Save to the JRU library, and notes on single paragraphs.
   Runs only when the shared library is open (ILIT_SHARED_LIBRARY). When it is closed this file does nothing and the
   reader keeps its old Save to Workbench button. The library itself is on /workbench; this is only the reader side.
   Notes are plain typed text kept on the server with the typed name of whoever wrote them. No model is involved. */
(function(){
 'use strict';
 const body=document.getElementById('decisionBody'),head=document.querySelector('#caseReaderPanel .reader-head')||document.querySelector('.reader-head');
 if(!body||!head)return;
 const API='/workbench/api/shared';
 const S={open:false,signedIn:false,name:'',caseId:null,item:null,loading:null,box:false,noting:null,editing:null,askRemove:null,error:''};
 const E=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const when=iso=>{if(!iso)return'';const d=new Date(iso);return isNaN(d)?'':d.toLocaleDateString('en-CA',{month:'short',day:'numeric',year:'numeric'});};
 async function api(method,url,payload){
  const r=await fetch(url,{method,headers:payload?{'Content-Type':'application/json'}:{},body:payload?JSON.stringify(payload):undefined,credentials:'same-origin'});
  let data=null;try{data=await r.json();}catch(e){}
  if(!r.ok){const err=new Error((data&&typeof data.detail==='string'&&data.detail)||'That did not work. Try again.');err.status=r.status;throw err;}
  return data;
 }
 const kicker=()=>document.getElementById('v6Kicker');
 const saveButton=()=>document.getElementById('v6SaveWb');
 const caseIdNow=()=>{const b=saveButton();const id=b&&b.dataset.v6Save;return id?Number(id):null;};

 /* ---------- the button ---------- */
 function paintButton(){
  const b=saveButton();if(!b)return;
  const label=S.item?'In the JRU library ✓':'Save to JRU library';
  if(b.textContent!==label)b.textContent=label;
  if(b.classList.contains('is-saved')!==!!S.item)b.classList.toggle('is-saved',!!S.item);
 }

 /* ---------- the box under the title ---------- */
 function box(){let el=document.getElementById('jruBox');if(!el){el=document.createElement('div');el.id='jruBox';const card=document.getElementById('v6Card');(card||kicker()||head.lastElementChild).after(el);}return el;}
 function paintBox(){
  const el=document.getElementById('jruBox');
  if(!S.box){if(el)el.remove();return;}
  const b=box();
  const err=S.error?`<p class="jru-err" role="alert">${E(S.error)}</p>`:'';
  let html='';
  if(!S.signedIn){
   html=`<h3>Open the JRU library</h3><p>Enter your name. Your notes will carry it. There is no password yet, so use your own name and do not enter anything private.</p><input id="jruName" type="text" maxlength="60" placeholder="Your name" autocomplete="name">${err}<div class="jru-row"><button type="button" class="jru-go" data-jru="signin">Continue</button><button type="button" data-jru="close">Cancel</button></div>`;
  }else if(!S.item){
   html=`<h3>Why is this case being saved?</h3><p>The team will see it with your name, <b>${E(S.name)}</b>.</p><textarea id="jruWhy" maxlength="2000" rows="3" placeholder="What is this case for?"></textarea>${err}<div class="jru-row"><button type="button" class="jru-go" data-jru="save">Save to JRU library</button><button type="button" data-jru="close">Cancel</button></div>`;
  }else{
   const i=S.item,n=(i.note_list||[]).length,pn=(i.paragraph_note_list||[]).length;
   html=`<h3>In the JRU library</h3>${i.why?`<p><b>Why it is here:</b> ${E(i.why)} <span class="jru-by">${E(i.why_by)}</span></p>`:'<p>No reason written yet. Add one in the library.</p>'}<p>${n} note${n===1?'':'s'} on the case, ${pn} on paragraphs. Point at a paragraph and click Note to add one.</p>${err}<div class="jru-row"><a class="jru-go" href="/workbench" target="_blank" rel="noopener">Open the library</a><button type="button" data-jru="close">Close</button></div>`;
  }
  if(b._jru!==html){b._jru=html;b.innerHTML=html;const f=b.querySelector('textarea,input');if(f)f.focus();}
 }

 /* ---------- notes under paragraphs ---------- */
 function noteHtml(n){
  if(S.editing===n.id)return `<div class="jru-n" data-note="${n.id}"><textarea class="jru-edit" maxlength="5000" rows="3">${E(n.body)}</textarea><div class="jru-row"><button type="button" class="jru-go" data-jru="edit-save" data-note="${n.id}">Save</button><button type="button" data-jru="edit-cancel">Cancel</button></div></div>`;
  const mine=n.mine?`<span class="jru-acts"><button type="button" data-jru="edit" data-note="${n.id}">Edit</button><button type="button" data-jru="remove" data-note="${n.id}">${S.askRemove===n.id?'Click again to remove it':'Remove'}</button></span>`:'';
  return `<div class="jru-n" data-note="${n.id}"><div class="jru-nh"><b>${E(n.author)}</b>, ${E(when(n.created_at))}${n.edited?' (edited)':''}${mine}</div><div class="jru-nb">${E(n.body)}</div></div>`;
 }
 function decorate(){
  body.querySelectorAll('.jru-pn,.jru-nbtn').forEach(x=>x.remove());
  if(!S.item)return;
  const by={};(S.item.paragraph_note_list||[]).forEach(n=>{(by[n.paragraph]=by[n.paragraph]||[]).push(n);});
  body.querySelectorAll('.fmt-para[data-para]').forEach(p=>{
   const num=Number(p.dataset.para);if(!Number.isInteger(num)||num<1)return;
   const notes=by[num]||[],typing=S.noting===num;
   const holder=p.querySelector('.fmt-para-body')||p;
   const btn=document.createElement('button');btn.type='button';btn.className='jru-nbtn'+(notes.length?' has':'');btn.dataset.jruPara=String(num);
   btn.setAttribute('aria-label',`Add a note to paragraph ${num}`);holder.append(btn);
   if(!notes.length&&!typing)return;
   const wrap=document.createElement('div');wrap.className='jru-pn';wrap.dataset.jruFor=String(num);
   let html=notes.map(noteHtml).join('');
   if(typing)html+=`<div class="jru-n jru-new"><textarea class="jru-add" maxlength="5000" rows="3" placeholder="Write a note on paragraph ${num}. The team will see it with your name."></textarea>${S.error?`<p class="jru-err" role="alert">${E(S.error)}</p>`:''}<div class="jru-row"><button type="button" class="jru-go" data-jru="note-save" data-para="${num}">Add note</button><button type="button" data-jru="note-cancel">Cancel</button></div></div>`;
   wrap.innerHTML=html;p.after(wrap);
   if(typing){const t=wrap.querySelector('.jru-add');if(t)t.focus();}
  });
 }
 function paintAll(){paintButton();paintBox();decorate();}

 /* ---------- state for the open case ---------- */
 async function loadCase(id){
  S.item=null;S.noting=null;S.editing=null;S.error='';
  if(!id){paintAll();return;}
  const token=S.loading={};
  try{
   const st=await api('GET',`${API}/state?case_id=${encodeURIComponent(id)}`);
   if(S.loading!==token)return;
   S.open=!!st.open;S.signedIn=!!st.signed_in;
   if(st.saved&&st.item_id){const d=await api('GET',`${API}/items/${st.item_id}`);if(S.loading!==token)return;S.item=d;}
  }catch(e){if(S.loading!==token)return;}
  paintAll();
 }
 function refresh(){
  if(!S.open)return;
  const id=caseIdNow();
  if(id!==S.caseId){S.caseId=id;S.box=false;loadCase(id);return;}
  paintButton();
  if(S.box&&!document.getElementById('jruBox'))paintBox();
 }

 /* ---------- clicks ---------- */
 async function run(fn){S.error='';try{await fn();}catch(e){S.error=e.message||'That did not work.';if(e.status===401){S.signedIn=false;}}paintAll();}
 document.addEventListener('click',event=>{
  if(!S.open)return;
  const t=event.target;
  const save=t.closest&&t.closest('[data-v6-save]');
  if(save){event.preventDefault();event.stopImmediatePropagation();S.box=!S.box;S.error='';paintAll();return;}
  const nb=t.closest&&t.closest('.jru-nbtn');
  if(nb){event.stopImmediatePropagation();const n=Number(nb.dataset.jruPara);S.noting=S.noting===n?null:n;S.error='';decorate();return;}
  const a=t.closest&&t.closest('#jruBox [data-jru],.jru-pn [data-jru]');
  if(!a)return;
  const act=a.dataset.jru,id=S.item&&S.item.id;
  if(act==='close'){S.box=false;paintAll();return;}
  if(act==='signin'){const v=(document.getElementById('jruName')||{}).value||'';return void run(async()=>{const r=await api('POST','/workbench/api/signin',{name:v});S.signedIn=true;S.name=r.display||v.trim();const st=await api('GET',`${API}/state?case_id=${S.caseId}`);if(st.saved&&st.item_id)S.item=await api('GET',`${API}/items/${st.item_id}`);});}
  if(act==='save'){const why=(document.getElementById('jruWhy')||{}).value||'';return void run(async()=>{S.item=await api('POST',`${API}/items`,{case_id:S.caseId,why:why.trim()||null});S.box=false;});}
  if(act==='note-cancel'){S.noting=null;S.error='';decorate();return;}
  if(act==='note-save'){const para=Number(a.dataset.para),ta=a.closest('.jru-new').querySelector('textarea'),text=(ta.value||'').trim();if(!text){S.error='Write the note first.';decorate();return;}return void run(async()=>{S.item=await api('POST',`${API}/items/${id}/notes`,{body:text,paragraph:para});S.noting=null;});}
  if(act==='edit'){S.editing=Number(a.dataset.note);S.askRemove=null;decorate();return;}
  if(act==='edit-cancel'){S.editing=null;decorate();return;}
  if(act==='edit-save'){const nid=Number(a.dataset.note),text=(a.closest('.jru-n').querySelector('textarea').value||'').trim();if(!text){S.error='A note cannot be empty. Use Remove instead.';decorate();return;}return void run(async()=>{S.item=await api('PATCH',`${API}/notes/${nid}`,{body:text});S.editing=null;});}
  if(act==='remove'){const nid=Number(a.dataset.note);if(S.askRemove!==nid){S.askRemove=nid;decorate();return;}return void run(async()=>{S.item=await api('DELETE',`${API}/notes/${nid}`);S.askRemove=null;});}
 },true);
 document.addEventListener('keydown',event=>{if(event.key==='Escape'&&(S.noting||S.box)){S.noting=null;S.box=false;paintAll();}});

 /* ---------- start: only when the library is open ---------- */
 api('GET',`${API}/me`).then(me=>{
  if(!me||!me.open)return;
  S.open=true;S.signedIn=!!me.signed_in;S.name=me.display||'';
  let watched=null;const watch=()=>{const k=kicker();if(k&&k!==watched){watched=k;new MutationObserver(refresh).observe(k,{childList:true,subtree:true});}};
  new MutationObserver(()=>{refresh();watch();}).observe(head,{childList:true});
  new MutationObserver(()=>{if(S.item)decorate();}).observe(body,{childList:true});
  watch();refresh();
 }).catch(()=>{});
})();
