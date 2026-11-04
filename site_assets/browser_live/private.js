/* Private mode glue: the standard Live Analysis page calls window.ilitPrivateRead(file, pastedText) where it used to post the
   document to the server. This reads the document here, asks the server only about the short references found, and returns the
   same reader payload the server would have built. */
import { readFile, paragraphsFromText } from './readers.js';

const MAX_CHARS = 500000;
const worker = new Worker('/live-analysis/private/assets/engine-worker.js', { type: 'module' });
let nextId = 1;
const pending = new Map();
worker.onmessage = (e) => {
  const p = pending.get(e.data.id);
  if (!p) return;
  pending.delete(e.data.id);
  if (e.data.error) p.reject(new Error(e.data.error)); else p.resolve(e.data.result);
};
const ask = (msg) => new Promise((resolve, reject) => { const id = nextId++; pending.set(id, { resolve, reject }); worker.postMessage({ id, ...msg }); });

async function post(path, body) {
  const res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error('The library check failed (' + res.status + '). The document was not affected.');
  return res.json();
}

function showSent(parts) {
  const box = document.getElementById('laSent');
  if (!box) return;
  document.getElementById('laSentBody').textContent = parts.map(([label, body]) => label + '\n' + JSON.stringify(body, null, 1)).join('\n\n');
  box.hidden = false;
}

window.ilitPrivateRead = async (file, pasted) => {
  const isPdf = !!file && file.name.toLowerCase().endsWith('.pdf');
  const paragraphs = file ? await readFile(file) : paragraphsFromText(pasted);
  const filename = file ? file.name : 'Pasted text';
  // Reading time grows faster than the length (about 12 s for 120,000 characters, over 3 minutes for 1,000,000 in testing), so a very long document stops here with a clear message.
  const total = paragraphs.reduce((n, para) => n + (typeof para === 'string' ? para.length : String((para && para.text) || '').length), 0);
  if (total > MAX_CHARS) throw new Error('This document is too long for the in-browser reader (over ' + MAX_CHARS.toLocaleString('en-CA') + ' characters). Nothing was sent.');
  const sk = await ask({ op: 'skeleton', paragraphs, filename, pages: isPdf });
  const sent = [['Cases and statutes found (POST /live-analysis/lookup)', sk]];
  let answers = { cases: [], statutes: [], lookup_error: null };
  if (sk.cases.length || sk.statutes.length) answers = await post('/live-analysis/lookup', sk);
  let built = await ask({ op: 'build', answers });
  if (built.wanted && Object.keys(built.wanted.wanted).length) {
    const pinReq = { wanted: built.wanted.wanted, pins: built.wanted.pins };
    sent.push(['Cited paragraph numbers (POST /live-analysis/pinpoints)', pinReq]);
    const pins = await post('/live-analysis/pinpoints', pinReq);
    built = await ask({ op: 'build', answers, pins });
  }
  showSent(sent);
  return built.payload;
};
