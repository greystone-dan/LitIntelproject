# Citation map prototype

A standalone page, not part of the live site (nothing in `backend/` serves or links it). It draws the FC / FCA / SCC citation graph in the browser with Sigma.js (WebGL). Research and design notes: `/mnt/project-files/dataviz-research/` (not Reviewer-checked).

## Run it
Open `index.html` in a browser (double-click is fine; no server needed).
- Default: a made-up sample graph of the real library's size (54,700 cases, about 850k links). Pick 5,000 or 20,000 from the Data box for a faster start.
- Real data, P5 export: pick `nodes.csv` and `edges.csv` (from `C:\ilit\export_citation_map.ps1`) together in the file box. Columns are read by position: nodes = id, neutral citation, court, year, title; edges = citing id, cited id, times cited. A header row is skipped; links to cases missing from the nodes file are counted and skipped. Tested on small made-up CSVs only, not on the real files yet.
- Alternative: `python scripts/export_citation_graph.py` (read-only) writes one `.json.gz` the page also loads. Not run against the database.

## What it does
- Builds clusters (Louvain) and a map layout (ForceAtlas2) once per load, in the browser. Measured on the 54.7k sample in a headless Chromium on a cloud machine: about 100 s (untested on the P5 or a work laptop). A later version should precompute the layout offline and ship coordinates.
- Shows less-cited cases only when zoomed in. Draws links only for the selected case (up to 300 each way). Court filter, year slider, search, colour by court or cluster, case list as a keyboard/screen-reader alternative.
- Libraries are vendored in `vendor/` (sigma 3.0.2, graphology 0.26.0, graphology-library 0.8.0; all MIT, licence checked in each package.json on 2026-11-05), so the page makes no outside requests.

## Not done yet
Accessibility testing with a screen reader, WebGL-off fallback, phone layout, labelling clusters by tags, precomputed layout, hooking up to the site.
