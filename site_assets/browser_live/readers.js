/* Reads a draft inside the browser. Every function here works on bytes already in memory; none makes a network
   request for the document. DOCX: a small zip reader plus the browser's own inflate. PDF: pdf.js, served by this site. */
const MAX_BYTES = 50 * 1024 * 1024;
const MAX_XML = 50 * 1024 * 1024;

export function paragraphsFromText(text) {
  return text.replace(/\r\n?/g, '\n').split(/\n[ \t]*\n/);
}

async function inflateRaw(bytes) {
  if (typeof DecompressionStream !== 'function') throw new Error('This browser cannot open DOCX files. Paste the text instead, or use a current Chrome, Edge, Firefox or Safari.');
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
  const out = new Uint8Array(await new Response(stream).arrayBuffer());
  if (out.length > MAX_XML) throw new Error('The document is too large to read here.');
  return out;
}

async function zipEntry(buf, wanted) {
  const v = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  let eocd = -1;
  for (let i = buf.length - 22; i >= Math.max(0, buf.length - 65557); i--) {
    if (v.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd < 0) throw new Error('That file is not a DOCX document.');
  const count = v.getUint16(eocd + 10, true);
  let p = v.getUint32(eocd + 16, true);
  const dec = new TextDecoder();
  for (let n = 0; n < count; n++) {
    if (v.getUint32(p, true) !== 0x02014b50) break;
    const method = v.getUint16(p + 10, true), csize = v.getUint32(p + 20, true);
    const nlen = v.getUint16(p + 28, true), elen = v.getUint16(p + 30, true), clen = v.getUint16(p + 32, true);
    const lho = v.getUint32(p + 42, true);
    const name = dec.decode(buf.subarray(p + 46, p + 46 + nlen));
    if (name === wanted) {
      const lnlen = v.getUint16(lho + 26, true), lelen = v.getUint16(lho + 28, true);
      const data = buf.subarray(lho + 30 + lnlen + lelen, lho + 30 + lnlen + lelen + csize);
      if (method === 0) return data;
      if (method === 8) return inflateRaw(data);
      throw new Error('That DOCX uses a compression this reader does not support.');
    }
    p += 46 + nlen + elen + clen;
  }
  return null;
}

export async function paragraphsFromDocx(file) {
  if (file.size > MAX_BYTES) throw new Error('The file is over 50 MB.');
  const buf = new Uint8Array(await file.arrayBuffer());
  const xmlBytes = await zipEntry(buf, 'word/document.xml');
  if (!xmlBytes) throw new Error('That file is not a Word document (no word/document.xml).');
  const doc = new DOMParser().parseFromString(new TextDecoder().decode(xmlBytes), 'application/xml');
  if (doc.getElementsByTagName('parsererror').length) throw new Error('The document could not be read.');
  const out = [];
  for (const p of doc.getElementsByTagNameNS('*', 'p')) {
    let t = '';
    const walk = (node) => {
      for (const c of node.childNodes) {
        if (c.nodeType !== 1) continue;
        const n = c.localName;
        if (n === 't') t += c.textContent;
        else if (n === 'tab') t += '\t';
        else if (n === 'br' || n === 'cr') t += '\n';
        else if (n !== 'instrText') walk(c);
      }
    };
    walk(p);
    out.push(t);
  }
  return out;
}

export async function paragraphsFromPdf(file) {
  if (file.size > MAX_BYTES) throw new Error('The file is over 50 MB.');
  const base = new URL('./vendor/', import.meta.url).href;
  const pdfjs = await import(base + 'pdf.min.mjs');
  pdfjs.GlobalWorkerOptions.workerSrc = base + 'pdf.worker.min.mjs';
  const data = new Uint8Array(await file.arrayBuffer());
  const pdf = await pdfjs.getDocument({ data, isEvalSupported: false, standardFontDataUrl: base + 'standard_fonts/', disableAutoFetch: true, disableStream: true, useSystemFonts: false }).promise;
  const pages = [];
  for (let i = 1; i <= Math.min(pdf.numPages, 500); i++) {
    const content = await (await pdf.getPage(i)).getTextContent();
    let t = '';
    for (const item of content.items) t += item.str + (item.hasEOL ? '\n' : '');
    pages.push(t);
  }
  await pdf.destroy();
  if (!pages.join('').trim()) throw new Error('No text found in this PDF. It may be a scan; this reader cannot do OCR.');
  return pages;
}

export async function readFile(file) {
  const name = file.name.toLowerCase();
  if (name.endsWith('.docx')) return paragraphsFromDocx(file);
  if (name.endsWith('.pdf')) return paragraphsFromPdf(file);
  if (name.endsWith('.txt')) return paragraphsFromText(await file.text());
  throw new Error('Choose a .docx, .pdf or .txt file, or paste the text.');
}
