"""Old and new paragraphs side by side, for a list of decisions (chunking-v2). READ ONLY.

For each decision it reads, in one read-only transaction:
  - the paragraph rows the site uses now (public.case_chunks, chunk_set = 'paragraph'), and
  - the current ingest_v2 version (parts, headings and paragraphs, with its status and flags),
and writes ONE self-contained HTML page: old rows on the left, the new headings and paragraphs on the right.
Nothing is written to the database. The page holds decision text, so keep it inside the project.

Usage:
    python scripts/ingest_v2_side_by_side.py --site-dir C:\\ilit\\app --ids ids.csv --out side_by_side.html

The ids file is a CSV with an "id" column, or one id per line (at most 300 ids).
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import text  # noqa: E402

from backend.batch_safety import make_limited_engine  # noqa: E402
from backend.ingest_v2 import store  # noqa: E402

MAX_IDS = 300

CASE = text("SELECT id, court, citation FROM cases WHERE id = :id")
OLD_ROWS = text(
    "SELECT chunk_index, chunk_label, paragraph_start, text FROM case_chunks "
    "WHERE case_id = :id AND chunk_set = 'paragraph' ORDER BY chunk_index"
)
VERSION = text(
    "SELECT v.version_id, v.run_id, v.chunker_version, v.status, v.flags FROM ingest_v2.case_current c "
    "JOIN ingest_v2.case_versions v ON v.version_id = c.version_id WHERE c.case_id = :id"
)
PARTS = text(
    "SELECT part_index, kind, title FROM ingest_v2.parts WHERE version_id = :v ORDER BY part_index"
)
HEADINGS = text(
    "SELECT heading_index, part_index, text, start_offset FROM ingest_v2.headings "
    "WHERE version_id = :v ORDER BY heading_index"
)
PARAGRAPHS = text(
    "SELECT paragraph_index, part_index, number, text, start_offset FROM ingest_v2.paragraphs "
    "WHERE version_id = :v ORDER BY paragraph_index"
)

STYLE = """
:root { --bg: #ffffff; --fg: #111111; --line: #c8c8c8; --old: #fff7e6; --new: #eef6ff; --head: #e3e8ef; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #16181c; --fg: #f0f0f0; --line: #444a52; --old: #2a2418; --new: #182230; --head: #2a3240; }
}
body { background: var(--bg); color: var(--fg); font: 17px/1.5 system-ui, sans-serif; margin: 0 16px 40px; }
h1 { font-size: 24px; } h2 { font-size: 21px; margin-top: 40px; border-top: 2px solid var(--line); padding-top: 16px; }
.cols { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
@media (max-width: 800px) { .cols { grid-template-columns: 1fr; } }
.col h3 { font-size: 18px; margin: 8px 0; }
.row { border: 1px solid var(--line); border-radius: 6px; padding: 8px 10px; margin: 6px 0; white-space: pre-wrap; }
.old .row { background: var(--old); } .new .row { background: var(--new); }
.new .heading { background: var(--head); font-weight: 600; }
.part { font-weight: 600; margin: 14px 0 4px; }
.label { font-weight: 600; margin-right: 6px; }
.meta { margin: 6px 0; }
"""


def read_ids(path: str) -> list[int]:
    lines = [
        ln.strip()
        for ln in Path(path).read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    if lines and lines[0].split(",")[0].strip().lower() == "id":
        lines = lines[1:]
    ids = [int(ln.split(",")[0]) for ln in lines]
    if len(ids) > MAX_IDS:
        raise SystemExit(f"at most {MAX_IDS} ids")
    return list(dict.fromkeys(ids))


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def decision_html(conn, case_id: int) -> tuple[str, str]:
    case = conn.execute(CASE, {"id": case_id}).first()
    title = (
        f"{case.citation or case_id} ({case.court})"
        if case
        else f"id {case_id} (not found)"
    )
    old = list(conn.execute(OLD_ROWS, {"id": case_id}))
    version = conn.execute(VERSION, {"id": case_id}).first()
    out = [f'<h2 id="d{case_id}">{esc(title)}</h2>']
    if version:
        flags = (
            version.flags
            if isinstance(version.flags, list)
            else json.loads(version.flags or "[]")
        )
        out.append(
            f'<div class="meta">New: chunker {esc(version.chunker_version)}, run {version.run_id}, '
            f"status <b>{esc(version.status)}</b>"
            + (
                "; " + esc("; ".join(f"{f['code']}: {f['detail']}" for f in flags))
                if flags
                else ""
            )
            + "</div>"
        )
    out.append('<div class="cols"><div class="col old">')
    out.append(f"<h3>Old: {len(old)} rows</h3>")
    for row in old:
        label = (
            row.paragraph_start
            if row.paragraph_start not in (None, 0)
            else row.chunk_label
        )
        out.append(
            f'<div class="row"><span class="label">{esc(label)}</span>{esc(row.text)}</div>'
        )
    out.append('</div><div class="col new">')
    if not version:
        out.append("<h3>New: no version in ingest_v2</h3>")
    else:
        parts = {
            p.part_index: p for p in conn.execute(PARTS, {"v": version.version_id})
        }
        heads = list(conn.execute(HEADINGS, {"v": version.version_id}))
        paras = list(conn.execute(PARAGRAPHS, {"v": version.version_id}))
        out.append(f"<h3>New: {len(paras)} paragraphs, {len(heads)} headings</h3>")
        items = sorted(
            [(h.start_offset, 0, "heading", h) for h in heads]
            + [(p.start_offset, 1, "para", p) for p in paras],
            key=lambda x: (x[0], x[1]),
        )
        shown_part = None
        for _, _, kind, item in items:
            if item.part_index != shown_part:
                shown_part = item.part_index
                part = parts.get(shown_part)
                if part:
                    name = part.kind.replace("_", " ") + (
                        f": {part.title}" if part.title else ""
                    )
                    out.append(f'<div class="part">{esc(name)}</div>')
            if kind == "heading":
                out.append(f'<div class="row heading">{esc(item.text)}</div>')
            else:
                out.append(
                    f'<div class="row">{esc(item.text)}</div>'
                )  # the text starts with its own number
    out.append("</div></div>")
    return title, "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--ids", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--database-url", default=None)
    parser.add_argument(
        "--site-dir",
        default=None,
        help="use the site's own database login, read from its settings in this folder (never printed)",
    )
    args = parser.parse_args()
    ids = read_ids(args.ids)
    url = store.resolve_url(args.database_url, args.site_dir)
    print("database login:", store.describe_url(url))
    engine = make_limited_engine(
        url, statement_timeout_ms=60_000, application_name="ilit-ingest-v2-side-by-side"
    )
    sections, index = [], []
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        for case_id in ids:
            title, body = decision_html(conn, case_id)
            index.append(f'<li><a href="#d{case_id}">{esc(title)}</a></li>')
            sections.append(body)
        conn.rollback()
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Old and new paragraphs</title><style>{STYLE}</style></head><body>"
        f"<h1>Old and new paragraphs ({len(ids)} decisions)</h1>"
        "<p>Left: the paragraph rows the site uses now. Right: the new chunking in ingest_v2, with headings "
        "on their own rows and the part of the decision each paragraph belongs to.</p>"
        f"<ul>{''.join(index)}</ul>{''.join(sections)}</body></html>"
    )
    Path(args.out).write_text(page, encoding="utf-8")
    print(f"wrote {args.out}: {len(ids)} decisions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
