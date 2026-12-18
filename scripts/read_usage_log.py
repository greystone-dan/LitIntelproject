"""Read the usage record the site keeps for members who said yes (backend/usage_log.py). Read-only: it only reads files,
uses no database and no site login.

    python scripts/read_usage_log.py --summary                 # per person and day: requests, pages, searches, errors, slowest
    python scripts/read_usage_log.py --who "Dana Lee"          # one person's trail, newest day first (add --day / --days)
    python scripts/read_usage_log.py --searches                # search words, filters, number of results (0 results marked)
    python scripts/read_usage_log.py --slow 3000               # requests slower than 3000 ms
    python scripts/read_usage_log.py --errors                  # 500s, 503 "busy", other failed requests, page errors
    python scripts/read_usage_log.py --page /cases/            # lines whose path or route contains this
    python scripts/read_usage_log.py --rid ID                  # every line with this request id
    python scripts/read_usage_log.py --day 2026-12-18 --days 7 --limit 200 --dir C:\\ilit\\usage_logs

Days are UTC. With no --day the last --days (default 1) days up to today are read. The folder is ``ILIT_USAGE_LOG_DIR`` (or
``--dir``); with neither it is ``data/usage_logs`` in the repo folder.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parent.parent


def log_dir(arg: str | None) -> Path:
    return Path(arg or os.getenv("ILIT_USAGE_LOG_DIR") or ROOT / "data" / "usage_logs")


def day_list(day: str | None, days: int) -> list[date]:
    last = date.fromisoformat(day) if day else datetime.now(timezone.utc).date()
    return [last - timedelta(days=i) for i in range(max(days, 1))]


def read_days(folder: Path, days: list[date]) -> Iterator[dict]:
    for day in days:
        path = folder / f"usage-{day.isoformat()}.jsonl"
        try:
            handle = path.open(encoding="utf-8")
        except OSError:
            continue
        with handle:
            for line in handle:
                try:
                    yield json.loads(line)
                except ValueError:
                    continue


def short(event: dict) -> str:
    when = (event.get("t") or "")[:19].replace("T", " ")
    who = (event.get("who") or "?")[:20]
    kind = event.get("kind")
    if kind == "request":
        extra = []
        if event.get("query"):
            extra.append("q=" + json.dumps(event["query"], ensure_ascii=False))
        if event.get("body"):
            extra.append("body=" + json.dumps(event["body"], ensure_ascii=False))
        if "n" in event:
            extra.append(f"n={event['n']}")
        if event.get("busy"):
            extra.append("BUSY")
        if event.get("error"):
            extra.append("error=" + event["error"])
        if event.get("rid"):
            extra.append("rid=" + event["rid"])
        return f"{when}  {who:20}  {event.get('m', ''):4} {event.get('path', '')[:70]:70} {event.get('status')}  {event.get('ms')} ms  {' '.join(extra)}"
    if kind == "client":
        details = {k: v for k, v in event.items() if k not in {"t", "kind", "who", "v", "type", "path", "at"} and v not in (None, "")}
        return f"{when}  {who:20}  [{event.get('type')}] {event.get('path', '')[:60]:60} {json.dumps(details, ensure_ascii=False)[:300]}"
    return f"{when}  {who:20}  [{kind}] consent={event.get('consent')}"


def is_error(event: dict) -> bool:
    if event.get("kind") == "request":
        return (event.get("status") or 0) >= 500 or event.get("busy") or bool(event.get("error"))
    return event.get("kind") == "client" and event.get("type") in {"error", "net"}


def summary(events: list[dict]) -> None:
    table: dict[tuple[str, str], dict] = defaultdict(lambda: {"requests": 0, "pages": 0, "searches": 0, "errors": 0, "slowest": 0, "slowest_path": ""})
    for event in events:
        if event.get("kind") not in {"request", "client"}:
            continue
        row = table[((event.get("t") or "")[:10], event.get("who") or "?")]
        if event.get("kind") == "request":
            row["requests"] += 1
            row["pages"] += 1 if event.get("page") else 0
            row["searches"] += 1 if ("body" in event and "n" in event) or "n" in event else 0
            if (event.get("ms") or 0) > row["slowest"]:
                row["slowest"], row["slowest_path"] = event.get("ms") or 0, event.get("path", "")
        if is_error(event):
            row["errors"] += 1
    print(f"{'day':10}  {'who':20}  {'requests':>8}  {'pages':>5}  {'searches':>8}  {'errors':>6}  slowest")
    for (day, who), row in sorted(table.items(), reverse=True):
        print(f"{day:10}  {who[:20]:20}  {row['requests']:8}  {row['pages']:5}  {row['searches']:8}  {row['errors']:6}  {row['slowest']} ms {row['slowest_path'][:50]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir")
    parser.add_argument("--day", help="last day to read, YYYY-MM-DD (UTC); default today")
    parser.add_argument("--days", type=int, default=1, help="how many days back, counting --day (default 1)")
    parser.add_argument("--who", help="part of a name")
    parser.add_argument("--page", help="text the path or route contains")
    parser.add_argument("--rid", help="a request id")
    parser.add_argument("--slow", type=int, metavar="MS")
    parser.add_argument("--errors", action="store_true")
    parser.add_argument("--searches", action="store_true")
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args(argv)

    folder = log_dir(args.dir)
    if not folder.is_dir():
        print(f"No usage folder at {folder}.", file=sys.stderr)
        return 1
    try:
        days = day_list(args.day, args.days)
    except ValueError:
        print("--day must look like 2026-12-18", file=sys.stderr)
        return 2
    events = list(read_days(folder, days))
    if args.who:
        events = [e for e in events if args.who.lower() in (e.get("who") or "").lower()]
    if args.page:
        events = [e for e in events if args.page in (e.get("path") or "") or args.page in (e.get("route") or "")]
    if args.rid:
        events = [e for e in events if e.get("rid") == args.rid]
    if args.summary:
        summary(events)
        return 0
    if args.searches:
        events = [e for e in events if e.get("kind") == "request" and (e.get("body") or {}).get("query") or (e.get("query") or {}).get("q")]
    if args.slow is not None:
        events = [e for e in events if e.get("kind") == "request" and (e.get("ms") or 0) >= args.slow]
    if args.errors:
        events = [e for e in events if is_error(e)]
    events.sort(key=lambda e: e.get("t") or "", reverse=True)
    shown = events[: max(args.limit, 1)]
    for event in shown:
        line = short(event)
        if args.searches and event.get("n") == 0:
            line += "  ZERO RESULTS"
        print(line)
    print(f"-- {len(shown)} of {len(events)} lines", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
