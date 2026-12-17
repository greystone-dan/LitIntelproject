"""Read the bug reports saved by the site's "Report a bug" button. Read-only: it only reads files, uses no database and no site login.

    python scripts/read_bug_reports.py                 # the 20 newest, one line each
    python scripts/read_bug_reports.py --limit 50
    python scripts/read_bug_reports.py --show ID       # one report in full, and the path of its screenshot
    python scripts/read_bug_reports.py --dir C:\\ilit\\bug_reports

The folder is ``ILIT_BUG_REPORT_DIR`` (or ``--dir``); with neither it is ``data/bug_reports`` in the repo folder.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def reports_dir(arg: str | None) -> Path:
    return Path(arg or os.getenv("ILIT_BUG_REPORT_DIR") or ROOT / "data" / "bug_reports")


def load(folder: Path) -> dict | None:
    try:
        return json.loads((folder / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def summary_line(report: dict) -> str:
    context = report.get("context") or {}
    who = report.get("signed_in_as") or report.get("contact") or "anonymous"
    text = " ".join((report.get("description") or "").split())
    shot = "shot" if report.get("screenshot_sent") else "no shot"
    return f"{report.get('id')}  {who[:24]:24}  {context.get('path', '?')[:40]:40}  [{shot}]  {text[:90]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", help="reports folder")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--show", metavar="ID", help="print one report in full")
    args = parser.parse_args(argv)
    root = reports_dir(args.dir)
    if not root.is_dir():
        print(f"No reports folder at {root}")
        return 1
    if args.show:
        folder = root / Path(args.show).name                       # a name only, never a path
        report = load(folder)
        if report is None:
            print(f"No report {args.show} in {root}")
            return 1
        print(json.dumps(report, indent=2, ensure_ascii=False))
        if report.get("screenshot_file"):
            print(f"\nScreenshot: {folder / report['screenshot_file']}")
        return 0
    folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)
    shown = 0
    for folder in folders:
        report = load(folder)
        if report is None:
            continue
        print(summary_line(report))
        shown += 1
        if shown >= args.limit:
            break
    print(f"\n{shown} shown, {len(folders)} in {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
