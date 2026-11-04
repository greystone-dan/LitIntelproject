/* Finds neutral citations of the Federal Court, Federal Court of Appeal and Supreme Court of Canada in text.
   Runs in the browser. Narrower than the server's extractor: neutral citations only (no case names, no statutes). */
const COURT = { FC: 'FC', CF: 'FC', FCA: 'FCA', CAF: 'FCA', SCC: 'SCC', CSC: 'SCC' };
const RE = /\b((?:19|20)\d{2})\s+(FCA|CAF|FC|CF|SCC|CSC)\s+([1-9]\d{0,3})\b/g;

export function findCitations(text) {
  const found = [];
  RE.lastIndex = 0;
  let m;
  while ((m = RE.exec(text)) !== null) {
    found.push({ start: m.index, end: m.index + m[0].length, written: m[0], normalized: `${m[1]} ${COURT[m[2]]} ${m[3]}` });
  }
  return found;
}
