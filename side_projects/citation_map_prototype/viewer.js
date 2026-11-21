/* Citation map prototype viewer (Sigma.js, runs fully in the browser; nothing is sent anywhere).
 *
 * Data format (also written by scripts/export_citation_graph.py):
 *   {"version":1,"generated":"...","nodes":[[citation,title,court,year,caseId?], ...],
 *    "edges":[[sourceIndex,targetIndex,occurrences], ...]}   (indexes into "nodes")
 * Without a file the page builds a made-up sample graph of similar size.
 */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var COURT_NAME = { FC: "Federal Court", FCA: "Federal Court of Appeal", SCC: "Supreme Court of Canada" };
  var CLUSTER_COLORS = ["#4e79a7", "#f28e2b", "#59a14f", "#b07aa1", "#e15759", "#76b7b2", "#edc948", "#9c755f", "#ff9da7", "#86bcb6", "#a0cbe8", "#8cd17d"];
  var NEUTRAL = "#9aa7b2";
  var Graph = graphology;
  var LIB = graphologyLibrary;

  var D = null;          // loaded dataset (typed arrays)
  var G = null;          // display graph (nodes only, plus edges of the selected case)
  var renderer = null;
  var sel = -1, nb = new Set(), matches = new Set();
  var lastBucket = -1, runId = 0;
  var colorMode = "court";

  function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function hexToRgba(hex, a) {
    var h = hex.replace("#", ""); if (h.length === 3) h = h.split("").map(function (c) { return c + c; }).join("");
    return "rgba(" + parseInt(h.slice(0, 2), 16) + "," + parseInt(h.slice(2, 4), 16) + "," + parseInt(h.slice(4), 16) + "," + a + ")";
  }
  function status(t) { $("status").textContent = t; }
  function tick() { return new Promise(function (r) { setTimeout(r, 0); }); }

  /* ---------- made-up sample data ---------- */
  function mulberry(a) { return function () { a |= 0; a = a + 0x6D2B79F5 | 0; var t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  function makeSample(n) {
    var R = mulberry(11), K = 9, sur = "Almeida Barakat Chowdhury Dufresne Eze Fontaine Gill Haddad Ibarra Jovanovic Karimi Lefebvre Mendoza Nakamura Okafor Petrov Quesnel Rahimi Sandhu Tran Ullah Vasquez Wong Yilmaz Zhao".split(" ");
    var rows = [];
    for (var i = 0; i < n; i++) {
      var r = R();
      rows.push({ k: Math.floor(R() * K), court: r < 0.66 ? "FC" : r < 0.86 ? "SCC" : "FCA", year: 2024 - Math.floor(29 * Math.pow(R(), 1.5)), sur: sur[Math.floor(R() * sur.length)] });
    }
    rows.sort(function (a, b) { return a.year - b.year; });
    var byK = [], pool = []; for (var k = 0; k < K; k++) { byK.push([]); pool.push([]); }
    var nodes = [], edges = [], seen = new Set();
    rows.forEach(function (row, idx) {
      var num = 1 + Math.floor(R() * (row.court === "FC" ? 1500 : row.court === "SCC" ? 60 : 300));
      nodes.push([row.year + " " + row.court + " " + num, row.sur + " v. Canada (Citizenship and Immigration)", row.court, row.year]);
      var m = Math.floor(R() * 31 * (row.court === "SCC" ? 0.6 : 1.1)) + 1; // about 15 links per case, like the real ratio
      for (var j = 0; j < m; j++) {
        var tk = R() < 0.82 ? row.k : Math.floor(R() * K); if (!byK[tk].length) continue;
        var t = (R() < 0.6 && pool[tk].length) ? pool[tk][Math.floor(R() * pool[tk].length)] : byK[tk][Math.floor(R() * byK[tk].length)];
        var key = idx * 100000 + t; if (t === idx || seen.has(key)) continue; seen.add(key);
        edges.push([idx, t, 1]); pool[tk].push(t); if (nodes[t][2] === "SCC") pool[tk].push(t);
      }
      byK[row.k].push(idx);
    });
    return { version: 1, generated: "sample", sample: true, nodes: nodes, edges: edges };
  }

  /* ---------- load into typed arrays ---------- */
  function ingest(raw) {
    var n = raw.nodes.length, m = raw.edges.length, d = { n: n, sample: !!raw.sample, generated: raw.generated || "" };
    d.cite = new Array(n); d.title = new Array(n); d.court = new Array(n); d.lc = new Array(n);
    d.year = new Int16Array(n); d.indeg = new Int32Array(n); d.outdeg = new Int32Array(n);
    var minY = 9999, maxY = 0;
    for (var i = 0; i < n; i++) {
      var r = raw.nodes[i]; d.cite[i] = r[0] || ""; d.title[i] = r[1] || ""; d.court[i] = r[2]; d.year[i] = r[3] || 0;
      d.lc[i] = (d.title[i] + " " + d.cite[i]).toLowerCase();
      if (d.year[i]) { if (d.year[i] < minY) minY = d.year[i]; if (d.year[i] > maxY) maxY = d.year[i]; }
    }
    d.minY = minY; d.maxY = maxY;
    var es = new Int32Array(m), et = new Int32Array(m), keep = 0;
    for (var e = 0; e < m; e++) { var s = raw.edges[e][0], t = raw.edges[e][1]; if (s === t) continue; es[keep] = s; et[keep] = t; keep++; d.outdeg[s]++; d.indeg[t]++; }
    d.m = keep; d.es = es.subarray(0, keep); d.et = et.subarray(0, keep);
    // CSR adjacency for out and in links
    function csr(from, to, deg) {
      var start = new Int32Array(n + 1); for (var i = 0; i < n; i++) start[i + 1] = start[i] + deg[i];
      var fill = start.slice(0, n), list = new Int32Array(keep);
      for (var e = 0; e < keep; e++) list[fill[from[e]]++] = to[e];
      return { start: start, list: list };
    }
    var o = csr(d.es, d.et, d.outdeg), inn = csr(d.et, d.es, d.indeg);
    d.outStart = o.start; d.outList = o.list; d.inStart = inn.start; d.inList = inn.list;
    var order = Array.from({ length: n }, function (_, i) { return i; }).sort(function (a, b) { return d.indeg[a] - d.indeg[b]; });
    d.rank = new Float32Array(n); order.forEach(function (id, pos) { d.rank[id] = n > 1 ? pos / (n - 1) : 1; });
    d.maxIn = 1; for (var q = 0; q < n; q++) if (d.indeg[q] > d.maxIn) d.maxIn = d.indeg[q];
    return d;
  }
  function outs(i) { return D.outList.subarray(D.outStart[i], D.outStart[i + 1]); }
  function ins(i) { return D.inList.subarray(D.inStart[i], D.inStart[i + 1]); }

  /* ---------- layout and clusters (done once per load, in the browser) ---------- */
  async function computeLayout(myRun) {
    var n = D.n, g = new Graph({ type: "undirected", multi: false, allowSelfLoops: false });
    var R = mulberry(5);
    for (var i = 0; i < n; i++) g.addNode(i, { x: (R() - 0.5) * 100, y: (R() - 0.5) * 100 });
    status("Joining " + D.m.toLocaleString() + " links...");
    await tick();
    for (var e = 0; e < D.m; e++) { var s = D.es[e], t = D.et[e]; if (!g.hasUndirectedEdge(s, t)) g.addUndirectedEdge(s, t); }
    if (myRun !== runId) return null;
    status("Finding citation clusters...");
    await tick();
    LIB.communitiesLouvain.assign(g, { nodeCommunityAttribute: "community", resolution: 1 });
    var iters = +(new URLSearchParams(location.search).get("iter")) || (n > 30000 ? 120 : 200);
    var settings = LIB.layoutForceAtlas2.inferSettings(g);
    settings.barnesHutOptimize = true; settings.slowDown = 4; settings.strongGravityMode = false;
    var t0 = performance.now(), done = 0, step = 10;
    while (done < iters) {
      if (myRun !== runId) return null;
      LIB.layoutForceAtlas2.assign(g, { iterations: step, settings: settings });
      done += step;
      status("Laying out the map: " + Math.round(100 * done / iters) + "% (" + Math.round((performance.now() - t0) / 1000) + " s)");
      await tick();
    }
    var x = new Float32Array(n), y = new Float32Array(n), comm = new Int32Array(n);
    g.forEachNode(function (id, a) { x[id] = a.x; y[id] = a.y; comm[id] = a.community; });
    D.layoutSeconds = Math.round((performance.now() - t0) / 1000);
    return { x: x, y: y, comm: comm };
  }

  /* ---------- display graph ---------- */
  function courtColor(c) { return css("--" + c.toLowerCase()) || NEUTRAL; }
  function clusterOf(i) { return D.clusterRank[D.comm[i]]; }
  function baseColor(i) {
    if (colorMode === "cluster") { var r = clusterOf(i); return r < CLUSTER_COLORS.length ? CLUSTER_COLORS[r] : NEUTRAL; }
    return courtColor(D.court[i]);
  }
  function nodeSize(i) { return 1.2 + 9 * Math.log1p(D.indeg[i]) / Math.log1p(D.maxIn); }

  function buildDisplay(lay) {
    D.x = lay.x; D.y = lay.y; D.comm = lay.comm;
    var counts = new Map(); for (var i = 0; i < D.n; i++) counts.set(D.comm[i], (counts.get(D.comm[i]) || 0) + 1);
    var ranked = Array.from(counts.entries()).sort(function (a, b) { return b[1] - a[1]; });
    D.clusterRank = {}; D.clusters = ranked.map(function (kv, idx) { D.clusterRank[kv[0]] = idx; return { id: kv[0], size: kv[1], top: -1 }; });
    for (var j = 0; j < D.n; j++) { var c = D.clusters[clusterOf(j)]; if (c.top < 0 || D.indeg[j] > D.indeg[c.top]) c.top = j; }
    G = new Graph({ type: "directed", multi: false });
    for (var k = 0; k < D.n; k++) G.addNode(k, { x: D.x[k], y: D.y[k], size: nodeSize(k), color: baseColor(k), label: D.cite[k] });
    if (renderer) renderer.kill();
    renderer = new Sigma(G, $("sg"), {
      renderEdgeLabels: false, labelRenderedSizeThreshold: 8, labelDensity: 0.2, labelGridCellSize: 120,
      labelColor: { color: css("--fg") }, minCameraRatio: 0.005, maxCameraRatio: 2, zIndex: true,
      nodeReducer: nodeReducer, defaultEdgeType: "line"
    });
    renderer.on("clickNode", function (ev) { select(+ev.node); });
    renderer.on("clickStage", function () { select(-1); });
    var tip = $("tip");
    renderer.on("enterNode", function (ev) { var i = +ev.node; tip.textContent = D.title[i] + " · " + D.cite[i] + " · cited " + D.indeg[i] + "×"; tip.style.display = "block"; });
    renderer.on("leaveNode", function () { tip.style.display = "none"; });
    $("sg").addEventListener("mousemove", function (e) { tip.style.left = Math.min(e.clientX + 14, innerWidth - 320) + "px"; tip.style.top = (e.clientY + 14) + "px"; });
    renderer.getCamera().on("updated", function () {
      var b = Math.round(frac() * 25); if (b !== lastBucket) { lastBucket = b; renderer.refresh({ skipIndexation: true }); updateStatus(); }
    });
  }
  function frac() { var r = renderer ? renderer.getCamera().ratio : 1; return Math.min(1, Math.max(0.08, 0.1 / Math.pow(r, 1.3))); }
  function filt() { return { FC: $("cFC").checked, FCA: $("cFCA").checked, SCC: $("cSCC").checked, yr: +$("yr").value }; }
  function passes(i, f) { return f[D.court[i]] !== false && (D.year[i] === 0 || D.year[i] <= f.yr); }
  var curFilt = null;
  function nodeReducer(node, data) {
    var i = +node, f = curFilt || filt();
    if (!passes(i, f)) return Object.assign({}, data, { hidden: true });
    var isNb = nb.has(i), hit = matches.has(i);
    if (!(isNb || hit || D.rank[i] >= 1 - frac())) return Object.assign({}, data, { hidden: true });
    var res = Object.assign({}, data);
    if (sel >= 0 && !isNb) res.color = hexToRgba(data.color.charAt(0) === "#" ? data.color : NEUTRAL, 0.18);
    if (i === sel) { res.highlighted = true; res.forceLabel = true; res.zIndex = 3; res.size = data.size + 3; }
    else if (isNb) { res.zIndex = 2; }
    else if (hit && matches.size <= 30) { res.forceLabel = true; res.highlighted = true; res.zIndex = 2; }
    return res;
  }
  function updateStatus() {
    var f = filt(), total = 0; for (var i = 0; i < D.n; i++) if (passes(i, f)) total++;
    var shown = Math.min(total, Math.round(total * frac()));
    status("About " + shown.toLocaleString() + " of " + total.toLocaleString() + " decisions drawn · zoom in for more" + (D.layoutSeconds ? " · layout took " + D.layoutSeconds + " s" : ""));
  }
  function refresh() { curFilt = filt(); $("yrv").textContent = curFilt.yr; if (renderer) { renderer.refresh({ skipIndexation: true }); updateStatus(); } }

  /* ---------- selection, lists ---------- */
  function top(arr, limit) { return Array.from(arr).sort(function (a, b) { return D.indeg[b] - D.indeg[a]; }).slice(0, limit); }
  function select(i) {
    sel = i; nb = new Set(); matches = new Set(); G.clearEdges();
    if (i >= 0) {
      nb.add(i);
      var o = top(outs(i), 300), n2 = top(ins(i), 300);
      o.forEach(function (t) { nb.add(t); if (!G.hasEdge(i, t)) G.addDirectedEdge(i, t, { color: hexToRgba(css("--out"), 0.75), size: 1.4, zIndex: 1 }); });
      n2.forEach(function (s) { nb.add(s); if (!G.hasEdge(s, i)) G.addDirectedEdge(s, i, { color: hexToRgba(css("--in"), 0.75), size: 1.4, zIndex: 1 }); });
      fit(Array.from(nb));
    }
    renderDetail(); renderer.refresh({ skipIndexation: false });
  }
  function fit(ids) {
    var a = 1e9, b = -1e9, c = 1e9, d = -1e9;
    ids.forEach(function (id) { var q = renderer.getNodeDisplayData(String(id)); if (!q) return; var p = renderer.viewportToFramedGraph(renderer.graphToViewport({ x: q.x, y: q.y })); a = Math.min(a, p.x); b = Math.max(b, p.x); c = Math.min(c, p.y); d = Math.max(d, p.y); });
    var span = Math.max(b - a, d - c, 0.02);
    renderer.getCamera().animate({ x: (a + b) / 2, y: (c + d) / 2, ratio: Math.min(1, Math.max(0.01, span * 1.5)) }, { duration: 450 });
  }
  function li(i) { return '<div class="li" tabindex="0" role="button" data-id="' + i + '"><span>' + esc(D.title[i].split(" (")[0]) + " · " + esc(D.cite[i]) + "</span><span>" + D.indeg[i] + "×</span></div>"; }
  function renderDetail() {
    var s = $("side");
    if (sel < 0) {
      s.innerHTML = '<h2>Case detail</h2><p class="hint">Click a dot on the map, or search for a case, to see what it cites and what cites it.</p><p class="hint">The same links appear here as a list, so the map is never the only way in.</p><div class="note"><b>Read with care.</b> Closeness on the map means decisions are linked by citation. It does not mean they are legally alike. Only citations that link to a decision in the library are drawn.</div>';
      return;
    }
    var i = sel, oc = D.outdeg[i], ic = D.indeg[i];
    s.innerHTML = "<h2>Case detail</h2><h3>" + esc(D.title[i]) + '</h3><div class="hint">' + esc(D.cite[i]) + '</div><div class="meta"><span class="pill">' + (COURT_NAME[D.court[i]] || esc(D.court[i])) + '</span><span class="pill">' + (D.year[i] || "n/a") + '</span><span class="pill">Cluster ' + (clusterOf(i) + 1) + "</span></div>" +
      '<div class="stat"><div><b>' + ic + "</b>cited by</div><div><b>" + oc + "</b>cites</div></div>" +
      '<h2><span class="key" style="background:var(--in)"></span>Cited by (' + ic + ')</h2><div class="list">' + (ic ? top(ins(i), 60).map(li).join("") : '<div class="li hint">No linked citations</div>') + "</div>" +
      '<h2><span class="key" style="background:var(--out)"></span>Cites (' + oc + ')</h2><div class="list">' + (oc ? top(outs(i), 60).map(li).join("") : '<div class="li hint">No linked citations</div>') + "</div>" +
      '<button id="clr">Clear selection</button><div class="note">Lists show the 60 most-cited; the map draws up to 300 per side.</div>';
    $("clr").onclick = function () { select(-1); };
  }
  function renderLegend() {
    var el = $("legend"), h = "";
    if (colorMode === "court") ["FC", "FCA", "SCC"].forEach(function (c) { h += '<div><span class="sw" style="background:' + courtColor(c) + '"></span>' + COURT_NAME[c] + "</div>"; });
    else D.clusters.slice(0, 8).forEach(function (c, idx) { h += '<div><span class="sw" style="background:' + CLUSTER_COLORS[idx] + '"></span>Cluster ' + (idx + 1) + " · " + c.size.toLocaleString() + " cases · e.g. " + esc(D.cite[c.top]) + "</div>"; });
    el.innerHTML = h;
  }
  function recolor() { colorMode = $("cby").value; for (var i = 0; i < D.n; i++) G.setNodeAttribute(i, "color", baseColor(i)); renderLegend(); renderer.refresh({ skipIndexation: false }); }

  /* ---------- search and controls ---------- */
  function onSearch() {
    var q = $("q").value.trim().toLowerCase(); matches = new Set(); $("res").innerHTML = "";
    if (q.length < 2) { refresh(); return; }
    var hits = []; for (var i = 0; i < D.n; i++) if (D.lc[i].indexOf(q) >= 0) hits.push(i);
    hits.sort(function (a, b) { return D.indeg[b] - D.indeg[a]; });
    hits.slice(0, 500).forEach(function (i) { matches.add(i); });
    $("res").innerHTML = hits.slice(0, 6).map(function (i) { return '<li><button data-id="' + i + '">' + esc(D.title[i].split(" (")[0]) + " · " + esc(D.cite[i]) + "</button></li>"; }).join("") +
      '<li class="hint" style="padding:6px 2px">' + (hits.length ? hits.length + " match" + (hits.length > 1 ? "es" : "") + ", most cited first" : "No match") + "</li>";
    refresh();
  }
  $("q").addEventListener("input", onSearch);
  $("res").addEventListener("click", function (e) { var b = e.target.closest("button[data-id]"); if (b) select(+b.dataset.id); });
  $("q").addEventListener("keydown", function (e) { if (e.key === "Enter") { var b = $("res").querySelector("button"); if (b) b.click(); } });
  $("side").addEventListener("click", function (e) { var t = e.target.closest(".li[data-id]"); if (t) select(+t.dataset.id); });
  $("side").addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { var t = e.target.closest(".li[data-id]"); if (t) { e.preventDefault(); select(+t.dataset.id); } } });
  ["cFC", "cFCA", "cSCC"].forEach(function (id) { $(id).onchange = refresh; });
  $("yr").oninput = refresh; $("cby").onchange = function () { if (D && G) recolor(); };
  $("zi").onclick = function () { renderer.getCamera().animatedZoom({ duration: 250 }); };
  $("zo").onclick = function () { renderer.getCamera().animatedUnzoom({ duration: 250 }); };
  $("reset").onclick = function () { $("q").value = ""; matches = new Set(); $("res").innerHTML = ""; select(-1); renderer.getCamera().animatedReset({ duration: 350 }); };

  /* ---------- load flow ---------- */
  async function readFile(file) {
    var buf = await file.arrayBuffer(), bytes = new Uint8Array(buf);
    if (bytes[0] === 0x1f && bytes[1] === 0x8b) {
      var stream = new Blob([buf]).stream().pipeThrough(new DecompressionStream("gzip"));
      return JSON.parse(await new Response(stream).text());
    }
    return JSON.parse(new TextDecoder().decode(bytes));
  }

  /* ---------- CSV loader (P5 export: nodes.csv + edges.csv) ---------- */
  function parseCSV(text) {
    var rows = [], row = [], f = "", q = false;
    if (text.charCodeAt(0) === 0xFEFF) text = text.slice(1);
    for (var i = 0; i < text.length; i++) {
      var c = text[i];
      if (q) { if (c === '"') { if (text[i + 1] === '"') { f += '"'; i++; } else q = false; } else f += c; }
      else if (c === '"') q = true;
      else if (c === ",") { row.push(f); f = ""; }
      else if (c === "\n") { row.push(f); rows.push(row); row = []; f = ""; }
      else if (c !== "\r") f += c;
    }
    if (f.length || row.length) { row.push(f); rows.push(row); }
    return rows.filter(function (r) { return r.length > 1 || (r[0] || "").length; });
  }
  function normCourt(c) {
    var u = String(c || "").trim().toUpperCase();
    if (u === "FC" || u === "FCA" || u === "SCC") return u;
    if (u.indexOf("APPEAL") >= 0) return "FCA"; if (u.indexOf("SUPREME") >= 0) return "SCC"; if (u.indexOf("FEDERAL") >= 0) return "FC";
    return u || "FC";
  }
  function csvToRaw(nodeRows, edgeRows) {
    if (nodeRows.length && isNaN(+nodeRows[0][0])) nodeRows = nodeRows.slice(1);   // header row
    if (edgeRows.length && isNaN(+edgeRows[0][0])) edgeRows = edgeRows.slice(1);
    var idx = new Map(), nodes = [];
    nodeRows.forEach(function (r) {   // id, neutral citation, court, year, title
      var id = r[0].trim(); if (idx.has(id)) return; idx.set(id, nodes.length);
      var yr = parseInt(String(r[3] || "").slice(0, 4), 10);
      nodes.push([r[1] || "", r[4] || "", normCourt(r[2]), isNaN(yr) ? 0 : yr, id]);
    });
    var edges = [], dropped = 0;
    edgeRows.forEach(function (r) {   // citing id, cited id, times cited
      var a = idx.get(String(r[0]).trim()), b = idx.get(String(r[1]).trim());
      if (a === undefined || b === undefined) { dropped++; return; }
      edges.push([a, b, parseInt(r[2], 10) || 1]);
    });
    return { version: 1, generated: "P5 CSV export" + (dropped ? " (" + dropped.toLocaleString() + " links skipped: case not in nodes file)" : ""), nodes: nodes, edges: edges };
  }
  async function readCsvFiles(files) {
    var parsed = [];
    for (var i = 0; i < files.length; i++) parsed.push({ name: files[i].name.toLowerCase(), rows: parseCSV(await files[i].text()) });
    var nodesF = parsed.find(function (p) { return p.name.indexOf("node") >= 0; }), edgesF = parsed.find(function (p) { return p.name.indexOf("edge") >= 0; });
    if (!nodesF || !edgesF) {   // fall back to column count: nodes have 4+ columns, edges 3
      nodesF = nodesF || parsed.find(function (p) { return p !== edgesF && p.rows[0] && p.rows[0].length >= 4; });
      edgesF = edgesF || parsed.find(function (p) { return p !== nodesF; });
    }
    if (!nodesF || !edgesF) throw new Error("choose both nodes.csv and edges.csv together");
    return csvToRaw(nodesF.rows, edgesF.rows);
  }
  async function start(raw) {
    var myRun = ++runId; sel = -1; nb = new Set(); matches = new Set(); lastBucket = -1;
    $("datatag").textContent = raw.sample ? "SAMPLE DATA · made-up cases and links" : "REAL EXPORT · " + (raw.generated || "date unknown");
    status("Reading " + raw.nodes.length.toLocaleString() + " cases and " + raw.edges.length.toLocaleString() + " links...");
    await tick();
    D = ingest(raw);
    $("yr").min = D.minY; $("yr").max = D.maxY; $("yr").value = D.maxY; $("yrv").textContent = D.maxY;
    var lay = await computeLayout(myRun); if (!lay) return;
    buildDisplay(lay); renderLegend(); renderDetail(); curFilt = filt(); renderer.refresh(); updateStatus();
    window.__ilitMap = { renderer: renderer, select: select, ready: true, nodes: D.n, edges: D.m, layoutSeconds: D.layoutSeconds, clusters: D.clusters.length };
  }
  function startSample(n) { return start(makeSample(n)); }
  $("src").onchange = function () { var v = $("src").value.split(":"); startSample(+v[1]); };
  $("file").onchange = async function () {
    var fl = Array.from($("file").files); if (!fl.length) return;
    try {
      status("Reading file...");
      var isCsv = fl.some(function (f) { return /\.csv$/i.test(f.name); });
      await start(isCsv ? await readCsvFiles(fl) : await readFile(fl[0]));
    } catch (err) { status("Could not read that: " + err.message); }
  };
  var p = new URLSearchParams(location.search);
  var size = +p.get("sample") || 54700; $("src").value = "sample:" + (["5000", "20000", "54700"].indexOf(String(size)) >= 0 ? size : 54700);
  startSample(size);
})();
