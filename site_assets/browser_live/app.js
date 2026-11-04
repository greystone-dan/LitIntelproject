import { findCitations } from './citations.js';
import { readFile, paragraphsFromText } from './readers.js';

const $ = (id) => document.getElementById(id);
const show = (m) => { $('err').textContent = m || ''; $('err').hidden = !m; };

function render(paragraphs, lookup) {
  const target = $('doc');
  target.replaceChildren();
  const status = (c) => (lookup[c.normalized] || {}).status || 'unchecked';
  paragraphs.forEach((text, i) => {
    const p = document.createElement('p');
    let at = 0;
    for (const c of findCitations(text)) {
      p.append(text.slice(at, c.start));
      const mark = document.createElement('mark');
      mark.className = 'cite ' + status(c);
      mark.textContent = c.written;
      p.append(mark);
      at = c.end;
    }
    p.append(text.slice(at));
    p.dataset.n = String(i + 1);
    target.append(p);
  });
}

function table(citations, lookup) {
  const body = $('rows');
  body.replaceChildren();
  for (const c of citations) {
    const r = lookup[c] || {};
    const tr = document.createElement('tr');
    const cells = [c, r.status === 'in_library' ? 'In the library' : r.status === 'not_found' ? 'Not found in the library' : 'Could not check', r.title || ''];
    cells.forEach((v) => { const td = document.createElement('td'); td.textContent = v; tr.append(td); });
    body.append(tr);
  }
}

async function run(paragraphs) {
  const text = paragraphs.join('\n\n');
  const distinct = [...new Set(findCitations(text).map((c) => c.normalized))];
  $('summary').textContent = `${paragraphs.length} paragraph(s) read on this computer. ${distinct.length} FC, FCA or SCC citation(s) found.`;
  let lookup = {};
  if (distinct.length) {
    const body = JSON.stringify({ citations: distinct });
    $('sent').textContent = body;
    const res = await fetch('/live-analysis/lookup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });
    if (!res.ok) throw new Error('The library check failed (' + res.status + '). Your document was not affected; nothing was sent but the list above.');
    const data = await res.json();
    lookup = data.results || {};
    if (data.lookup_error) show('The library could not be checked just now, so "could not check" does not mean the case is missing.');
  } else {
    $('sent').textContent = '(nothing: no citations found, so nothing was sent)';
  }
  render(paragraphs, lookup);
  table(distinct, lookup);
  $('result').hidden = false;
}

async function go(fn) {
  show('');
  $('go').disabled = true;
  try { await run(await fn()); } catch (e) { show(e.message || 'The document could not be read.'); } finally { $('go').disabled = false; }
}

$('go').addEventListener('click', () => {
  const f = $('file').files[0];
  const t = $('text').value;
  if (f) go(() => readFile(f)); else if (t.trim()) go(async () => paragraphsFromText(t)); else show('Choose a file or paste text first.');
});
$('clear').addEventListener('click', () => {
  $('file').value = ''; $('text').value = ''; $('doc').replaceChildren(); $('rows').replaceChildren();
  $('sent').textContent = ''; $('result').hidden = true; show('');
});
