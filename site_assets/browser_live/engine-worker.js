/* Runs the server's own Live Analysis Python in this browser tab. Everything it loads comes from this site.
   Messages in: {id, op, ...}. Out: {id, result} or {id, error}. The document only ever enters this worker; what leaves
   it is the skeleton (short reference strings) and the finished reader payload, both handed back to the page. */
const BASE = '/live-analysis/private/';
const WHEELS = ['beautifulsoup4-4.12.3-py3-none-any.whl', 'soupsieve-2.5-py3-none-any.whl'];
let ready;

async function getBytes(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error('Could not load ' + url);
  return new Uint8Array(await res.arrayBuffer());
}

function mkdirs(py, dir) {
  let cur = '';
  for (const part of dir.split('/').filter(Boolean)) {
    cur += '/' + part;
    try { py.FS.mkdir(cur); } catch (e) { /* exists */ }
  }
}

async function boot() {
  const { loadPyodide } = await import(BASE + 'assets/pyodide/pyodide.mjs');
  const py = await loadPyodide({ indexURL: BASE + 'assets/pyodide/' });
  const files = await (await fetch(BASE + 'py/manifest.json')).json();
  mkdirs(py, '/app/backend');
  py.FS.writeFile('/app/backend/__init__.py', '');
  await Promise.all(files.map(async (f) => {
    const bytes = await getBytes(BASE + 'py/' + f);
    mkdirs(py, '/app/' + f.split('/').slice(0, -1).join('/'));
    py.FS.writeFile('/app/' + f, bytes);
  }));
  for (const w of WHEELS) py.unpackArchive(await getBytes(BASE + 'assets/wheels/' + w), 'wheel', { extractDir: '/app/site' });
  py.FS.writeFile('/app/skeleton.py', await getBytes(BASE + 'assets/engine/skeleton.py'));
  py.FS.writeFile('/app/engine.py', await getBytes(BASE + 'assets/engine/engine.py'));
  py.runPython("import sys; sys.path[:0] = ['/app', '/app/site']; import engine");
  return py;
}

self.onmessage = async (e) => {
  const { id, op } = e.data;
  try {
    ready = ready || boot();
    const py = await ready;
    let result;
    if (op === 'skeleton') {
      py.globals.set('ARG1', JSON.stringify(e.data.paragraphs));
      py.globals.set('ARG2', e.data.filename);
      py.globals.set('ARG3', !!e.data.pages);
      result = JSON.parse(py.runPython('engine.skeleton(ARG1, ARG2, ARG3)'));
    } else if (op === 'build') {
      py.globals.set('ARG1', JSON.stringify(e.data.answers || {}));
      py.globals.set('ARG2', e.data.pins ? JSON.stringify(e.data.pins) : null);
      result = JSON.parse(py.runPython('engine.build(ARG1, ARG2)'));
    } else throw new Error('unknown step');
    self.postMessage({ id, result });
  } catch (err) {
    self.postMessage({ id, error: String((err && err.message) || err) });
  }
};
