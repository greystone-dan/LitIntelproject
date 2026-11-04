import { readFile, paragraphsFromText } from './readers.js';

const $ = (id) => document.getElementById(id);
const show = (m) => { $('err').textContent = m || ''; $('err').hidden = !m; };
const worker = new Worker('/live-analysis/private/assets/engine-worker.js', { type: 'module' });
let nextId = 1;
const pending = new Map();
worker.onmessage = (e) => {
  const p = pending.get(e.data.id);
  if (!p) return;
  pending.delete(e.data.id);
  if (e.data.error) p.reject(new Error(e.data.error)); else p.resolve(e.data.result);
};
const analyseLocally = (text) => new Promise((resolve, reject) => { const id = nextId++; pending.set(id, { resolve, reject }); worker.postMessage({ id, text }); });

const SHORT = new Set(['case_short', 'generic_short', 'short_form']);
const passOf = (c) => (c.kind === 'neutral' || c.kind === 'case' ? 1 : 2);
const label = (c) => (c.kind === 'neutral' ? 'Citation' : c.kind === 'case' ? 'Case, with citation' : SHORT.has(c.kind) || /short/.test(c.kind) ? 'Short form' : c.kind === 'case_name' ? 'Case name' : c.kind);

function marks(local, lookup) {
  const rows = [];
  local.cases.forEach((c, i) => rows.push({ ...c, type: 'case', result: lookup.cases[i] || {} }));
  local.statutes.forEach((c, i) => rows.push({ ...c, type: 'statute', result: lookup.statutes[i] || {} }));
  return rows.sort((a, b) => a.start - b.start);
}

function render(text, rows) {
  const doc = $('doc');
  doc.replaceChildren();
  let at = 0;
  for (const r of rows) {
    if (r.start < at) continue;
    doc.append(text.slice(at, r.start));
    const m = document.createElement('mark');
    const ok = r.type === 'case' ? r.result.status === 'in_library' : /resolved/.test(r.result.resolution_status || '');
    m.className = 'cite ' + (r.type === 'case' ? (r.result.status || 'unchecked') : ok ? 'in_library' : 'not_found') + (r.type === 'statute' ? ' statute' : '');
    m.textContent = text.slice(r.start, r.end);
    doc.append(m);
    at = r.end;
  }
  doc.append(text.slice(at));
}

function addRow(body, cells) {
  const tr = document.createElement('tr');
  cells.forEach((v) => { const td = document.createElement('td'); td.textContent = v; tr.append(td); });
  body.append(tr);
}

function tables(rows, tags) {
  const body = $('rows');
  body.replaceChildren();
  const seen = new Set();
  for (const r of rows) {
    const key = r.type + '|' + (r.normalized || r.text);
    if (seen.has(key)) continue;
    seen.add(key);
    if (r.type === 'case') {
      const s = r.result.status;
      addRow(body, [passOf(r) === 1 ? '1' : '2', label(r), r.text, s === 'in_library' ? 'In the library' : s === 'not_found' ? 'Not found in the library' : s === 'out_of_scope' ? 'Outside this library (FC, FCA, SCC)' : 'Could not check', r.result.title || '']);
    } else {
      addRow(body, ['1', 'Statute', r.text, r.result.resolution_status === 'unresolved' ? 'Not in the library' : (r.result.resolution_status || '').replace(/_/g, ' '), r.result.authority_document_title || '']);
    }
  }
  const t = $('tags');
  t.replaceChildren();
  const counts = new Map();
  for (const g of tags) { const k = g.category + ': ' + g.value; counts.set(k, (counts.get(k) || 0) + 1); }
  [...counts].sort().forEach(([k, n]) => { const li = document.createElement('li'); li.textContent = n > 1 ? `${k.replace(/_/g, ' ')} (${n})` : k.replace(/_/g, ' '); t.append(li); });
}

/* What leaves the computer for one reference. The extractor's raw text for a full case reference can start with words
   from the sentence before it ("... relies on Canada v Vavilov, 2019 SCC 65"), so for those the extractor's own cleaned
   form is sent instead, and never more than the last 14 words. */
const LONG_FORMS = new Set(['case', 'case_name']);
const lastWords = (t, n) => t.split(/\s+/).slice(-n).join(' ');
const sentText = (r) => lastWords(((LONG_FORMS.has(r.kind) && r.normalized) || r.text).trim(), 14).slice(0, 300);
const sentRef = (r) => ({ kind: r.kind, text: sentText(r), normalized: lastWords((r.normalized || '').trim(), 14).slice(0, 300) });
const refKey = (r) => r.kind + '|' + sentText(r);

function skeleton(local) {
  const uniq = (list) => { const m = new Map(); list.forEach((r) => m.set(refKey(r), sentRef(r))); return [...m.values()]; };
  return { cases: uniq(local.cases), statutes: uniq(local.statutes) };
}

async function run(paragraphs) {
  const text = paragraphs.join('\n\n');
  $('summary').textContent = 'Reading on this computer…';
  const local = await analyseLocally(text);
  const sk = skeleton(local);
  const nothing = !sk.cases.length && !sk.statutes.length;
  const body = JSON.stringify(sk);
  $('sent').textContent = nothing ? '(nothing: no references found, so nothing was sent)' : body;
  let lookup = { cases: [], statutes: [] };
  if (!nothing) {
    const res = await fetch('/live-analysis/lookup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });
    if (!res.ok) throw new Error('The library check failed (' + res.status + '). Nothing but the list shown below was sent.');
    const data = await res.json();
    if (data.lookup_error) show('The library could not be checked just now, so "could not check" does not mean the case is missing.');
    // The server answered for each unique item in the order sent; spread the answers back onto every occurrence.
    const byCase = new Map(sk.cases.map((r, i) => [r.kind + '|' + r.text, data.cases[i]]));
    const byStat = new Map(sk.statutes.map((r, i) => [r.kind + '|' + r.text, data.statutes[i]]));
    lookup = { cases: local.cases.map((c) => byCase.get(refKey(c))), statutes: local.statutes.map((c) => byStat.get(refKey(c))) };
  }
  const rows = marks(local, lookup);
  $('summary').textContent = `${paragraphs.length} paragraph(s) read on this computer: ${local.cases.length} case reference(s), ${local.statutes.length} statute reference(s), ${local.tags.length} tag hit(s).`;
  render(text, rows);
  tables(rows, local.tags);
  $('result').hidden = false;
}

async function go(fn) {
  show('');
  $('go').disabled = true;
  try { await run(await fn()); } catch (e) { show(e.message || 'The document could not be read.'); $('summary').textContent = ''; } finally { $('go').disabled = false; }
}

$('go').addEventListener('click', () => {
  const f = $('file').files[0];
  const t = $('text').value;
  if (f) go(() => readFile(f)); else if (t.trim()) go(async () => paragraphsFromText(t)); else show('Choose a file or paste text first.');
});
$('clear').addEventListener('click', () => {
  $('file').value = ''; $('text').value = ''; $('doc').replaceChildren(); $('rows').replaceChildren(); $('tags').replaceChildren();
  $('sent').textContent = ''; $('result').hidden = true; show('');
});
