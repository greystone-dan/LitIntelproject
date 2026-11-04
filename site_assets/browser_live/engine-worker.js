/* Runs the server's own Python (citations, statutes, tags) in this browser tab. Everything it loads comes from this site.
   Messages in: {id, text}. Messages out: {id, result} or {id, error}. The text never leaves this worker except as the result. */
const BASE = '/live-analysis/private/';
const PY_FILES = [
  'backend/citations.py', 'backend/statutes.py', 'backend/reader_keyword_tags.py',
  'backend/citation_pipeline/__init__.py', 'backend/citation_pipeline/canlii.py', 'backend/citation_pipeline/models.py',
  'backend/citation_pipeline/pipeline.py', 'backend/citation_pipeline/rules.py',
];
let ready;

async function boot() {
  const { loadPyodide } = await import(BASE + 'assets/pyodide/pyodide.mjs');
  const py = await loadPyodide({ indexURL: BASE + 'assets/pyodide/' });
  py.FS.mkdir('/app'); py.FS.mkdir('/app/backend'); py.FS.mkdir('/app/backend/citation_pipeline');
  py.FS.writeFile('/app/backend/__init__.py', '');
  for (const f of PY_FILES) {
    const res = await fetch(BASE + 'py/' + f);
    if (!res.ok) throw new Error('Could not load ' + f);
    py.FS.writeFile('/app/' + f, new Uint8Array(await res.arrayBuffer()));
  }
  const engine = await fetch(BASE + 'assets/engine/engine.py');
  py.FS.writeFile('/app/engine.py', new Uint8Array(await engine.arrayBuffer()));
  py.runPython("import sys; sys.path.insert(0, '/app'); import engine");
  return py;
}

self.onmessage = async (e) => {
  const { id, text } = e.data;
  try {
    ready = ready || boot();
    const py = await ready;
    py.globals.set('DOC', text);
    const result = py.runPython('import engine; engine.analyse(DOC)');
    self.postMessage({ id, result: JSON.parse(result) });
  } catch (err) {
    self.postMessage({ id, error: String((err && err.message) || err) });
  }
};
