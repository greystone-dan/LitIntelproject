"""Bug reports from the site itself: a floating "Report a bug" button on every page, saved as files on the machine
that runs the site.

What happens:
- ``BugButtonMiddleware`` adds one ``<script src="/feedback.js">`` to every full HTML page (not sign-in pages, not frames).
  The script (``site_assets/bug_report/feedback.js``) draws the button, the form, the keyboard shortcuts and the
  Alt/Shift + right click, takes the screenshot in the visitor's own browser and posts the report to this site.
- ``POST /feedback/report`` checks the report, adds who sent it and which code was running, and writes a folder
  ``<reports dir>/<YYYYMMDD-HHMMSS>-<id>/`` holding ``report.json`` and, if sent, ``screenshot.png`` or ``screenshot.jpg``.
  ``report.json`` is written last, so a folder that has it is complete. No database table is used.
- Nothing leaves the machine: no outside service, no model. Nothing here ever serves a saved report back to a visitor.

Settings (on the machine that runs the site, never in the repo):
- ``ILIT_BUG_REPORTS=0`` switches the button and the route off. Anything else (or unset) leaves them on.
- ``ILIT_BUG_REPORT_DIR``: where reports are saved. Default ``data/bug_reports`` inside the repo folder (git ignores it);
  on the P5 point it outside the repo, for example ``C:\\ilit\\bug_reports``.

Limits: 100 reports per visitor address per hour (``ILIT_BUG_PER_HOUR``), 500 per day for the whole site
(``ILIT_BUG_PER_DAY``), 20,000 reports in the folder (``ILIT_BUG_MAX_REPORTS``), text 5,000 characters, screenshot 3 MB and a
real PNG or JPEG, the whole request 5 MB. A report is usually 0.2 to 1 MB with its screenshot, so a full folder is about
4 to 20 GB (60 GB if every screenshot were the 3 MB maximum). Every stored value is cut to a fixed length and depth.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import member_login, pin_login, usage_log
from .request_context import get_version_info
from .site_view import current_role

logger = logging.getLogger(__name__)
router = APIRouter()

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "site_assets" / "bug_report" / "feedback.js"
SCRIPT_URL = "/feedback.js"
_version_cache: dict = {"stamp": None, "hash": ""}

MAX_BODY = 5 * 1024 * 1024
MAX_SHOT = 3 * 1024 * 1024
MAX_TEXT = 5000
MAX_CONTACT = 120
PER_VISITOR_WINDOW = 3600
_STRING_CAP, _LIST_CAP, _KEY_CAP, _DEPTH_CAP, _CONTEXT_CAP = 2000, 60, 60, 6, 120_000
_SHOT_URL = re.compile(r"^data:image/(png|jpeg);base64,([A-Za-z0-9+/=\s]+)$")

_lock = threading.Lock()
_recent: dict[str, list[float]] = {}
_day = {"day": "", "n": 0}

# Pages that never get the button: sign-in and sign-out, health checks, the API listing, and the feedback files themselves.
_SKIP_PREFIXES = ("/feedback", "/login", "/logout", "/signin", "/access", "/dev", "/health", "/docs", "/redoc", "/openapi", "/api/")
_FRAME_DESTINATIONS = {b"iframe", b"frame", b"embed", b"object"}
_HOLD_MAX = 3 * 1024 * 1024


def _setting(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, "").strip() or default))
    except ValueError:
        return default


def per_visitor() -> int:
    """Reports one visitor address may send in an hour (``ILIT_BUG_PER_HOUR``, default 100)."""
    return _setting("ILIT_BUG_PER_HOUR", 100)


def per_day() -> int:
    """Reports the whole site accepts in a day (``ILIT_BUG_PER_DAY``, default 500)."""
    return _setting("ILIT_BUG_PER_DAY", 500)


def max_reports() -> int:
    """Report folders kept before the site stops taking new ones (``ILIT_BUG_MAX_REPORTS``, default 20,000)."""
    return _setting("ILIT_BUG_MAX_REPORTS", 20000)


def enabled() -> bool:
    return os.getenv("ILIT_BUG_REPORTS", "").strip() != "0"


def reports_dir() -> Path:
    return Path(os.getenv("ILIT_BUG_REPORT_DIR") or (_ROOT / "data" / "bug_reports"))


def script_tag() -> str:
    """The script tag, with a short hash of feedback.js in its address. Cloudflare tells browsers to keep a .js file for four
    hours whatever the site says, so without the hash a fixed script would not reach a visitor until that time ran out; with
    it, a changed file has a new address and loads on the next page view."""
    try:
        info = _SCRIPT.stat()
        stamp = (info.st_mtime_ns, info.st_size)
        if _version_cache["stamp"] != stamp:
            _version_cache.update(stamp=stamp, hash=hashlib.sha256(_SCRIPT.read_bytes()).hexdigest()[:12])
        return f'<script src="{SCRIPT_URL}?v={_version_cache["hash"]}"></script>'
    except OSError:
        return f'<script src="{SCRIPT_URL}"></script>'


def inject_script(html: str) -> str:
    """The page with the feedback script added at the end of <head> (or, with no head, at the end of <body>)."""
    if SCRIPT_URL in html:
        return html
    for closing in ("</head>", "</body>"):
        at = html.lower().rfind(closing) if closing == "</body>" else html.lower().find(closing)
        if at >= 0:
            return html[:at] + usage_log.script_tag() + script_tag() + html[at:]
    return html


class BugButtonMiddleware:
    """Pure ASGI. Adds the feedback script to a 200 text/html GET answer that is uncompressed, not a download and not
    larger than 3 MB; everything else passes through untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "GET" or not enabled() or self._skip(scope):
            return await self.app(scope, receive, send)
        held: list = []
        chunks: list[bytes] = []

        async def wrapped(message):
            if message["type"] == "http.response.start" and not held:
                headers = {n.lower(): v for n, v in message.get("headers") or []}
                eligible = (
                    message.get("status") == 200
                    and headers.get(b"content-type", b"").lower().startswith(b"text/html")
                    and b"content-encoding" not in headers
                    and b"content-disposition" not in headers
                )
                if eligible:
                    held.append(message)
                    return
                await send(message)
                return
            if held and message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if sum(map(len, chunks)) > _HOLD_MAX:                         # too big: send what we hold, untouched
                    await send(held.pop())
                    for chunk in chunks[:-1]:
                        await send({"type": "http.response.body", "body": chunk, "more_body": True})
                    await send({**message, "body": chunks[-1]})
                    chunks.clear()
                    return
                if message.get("more_body"):
                    return
                start, raw = held.pop(), b"".join(chunks)
                try:
                    body = inject_script(raw.decode("utf-8")).encode("utf-8")
                except UnicodeDecodeError:
                    body = raw
                headers = [(n, v) for n, v in start.get("headers") or [] if n.lower() != b"content-length"]
                headers.append((b"content-length", str(len(body)).encode()))
                await send({**start, "headers": headers})
                await send({"type": "http.response.body", "body": body})
                return
            await send(message)

        await self.app(scope, receive, wrapped)

    @staticmethod
    def _skip(scope) -> bool:
        path = scope.get("path", "")
        if path == "/api" or path.startswith(_SKIP_PREFIXES):
            return True
        for name, value in scope.get("headers") or []:
            if name == b"sec-fetch-dest" and value.strip().lower() in _FRAME_DESTINATIONS:
                return True
        return False


def _clip(value: Any, depth: int = 0) -> Any:
    """A copy of a JSON value with every string, list, object and nesting depth cut to a fixed size."""
    if isinstance(value, str):
        return value[:_STRING_CAP]
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return value
    if depth >= _DEPTH_CAP:
        return None
    if isinstance(value, list):
        return [_clip(item, depth + 1) for item in value[:_LIST_CAP]]
    if isinstance(value, dict):
        return {str(key)[:_KEY_CAP]: _clip(item, depth + 1) for key, item in list(value.items())[:_LIST_CAP]}
    return None


def _text(value: Any, cap: int) -> str:
    return value.strip()[:cap] if isinstance(value, str) else ""


def _allow(key: str) -> str | None:
    """None when this visitor may send a report now; otherwise the reason (counts the report when allowed)."""
    now = time.time()
    today = datetime.now(timezone.utc).date().isoformat()
    with _lock:
        if _day["day"] != today:
            _day.update(day=today, n=0)
        if _day["n"] >= per_day():
            return "The site has reached today's limit for reports. Try again tomorrow."
        recent = [t for t in _recent.get(key, []) if now - t < PER_VISITOR_WINDOW]
        if len(recent) >= per_visitor():
            _recent[key] = recent
            return "Too many reports from this address. Try again in an hour."
        recent.append(now)
        _recent[key] = recent
        _day["n"] += 1
        if len(_recent) > 5000:                                   # keep the table small
            for stale in [k for k, v in _recent.items() if not v or now - v[-1] > PER_VISITOR_WINDOW]:
                _recent.pop(stale, None)
    return None


def _decode_screenshot(raw: Any) -> tuple[bytes, str] | None:
    """(bytes, extension) for a PNG or JPEG data URL of at most 3 MB, else None."""
    if not isinstance(raw, str) or len(raw) > MAX_SHOT * 4 // 3 + 64:
        return None
    match = _SHOT_URL.match(raw)
    if not match:
        return None
    try:
        data = base64.b64decode(re.sub(r"\s+", "", match.group(2)), validate=True)
    except ValueError:
        return None
    if len(data) > MAX_SHOT:
        return None
    if match.group(1) == "png" and data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, "png"
    if match.group(1) == "jpeg" and data.startswith(b"\xff\xd8\xff"):
        return data, "jpg"
    return None


async def _read_body(request: Request) -> bytes | None:
    """The request body, or None when it is larger than MAX_BODY (read in pieces, so a big one is never held whole)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY:
        return None
    body = bytearray()
    async for piece in request.stream():
        body += piece
        if len(body) > MAX_BODY:
            return None
    return bytes(body)


def _write_report(report: dict, shot: tuple[bytes, str] | None) -> str:
    root = reports_dir()
    root.mkdir(parents=True, exist_ok=True)
    if sum(1 for _ in root.iterdir()) >= max_reports():
        raise OverflowError("report folder is full")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    report_id = f"{stamp}-{secrets.token_hex(3)}"
    folder = root / report_id
    folder.mkdir()
    report["id"] = report_id
    if shot is not None:
        name = f"screenshot.{shot[1]}"
        (folder / name).write_bytes(shot[0])
        report["screenshot_file"] = name
    temporary = folder / "report.json.tmp"
    temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, folder / "report.json")                 # report.json last: a folder that has it is complete
    return report_id


def _refuse(status: int, message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/feedback.js", include_in_schema=False)
def feedback_script() -> Response:
    if not enabled() or not _SCRIPT.is_file():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return FileResponse(_SCRIPT, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.post("/feedback/report", include_in_schema=False)
async def submit_report(request: Request) -> Response:
    if not enabled():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    if "application/json" not in request.headers.get("content-type", "").lower():
        return _refuse(415, "Send the report as JSON.")
    raw = await _read_body(request)
    if raw is None:
        return _refuse(413, "The report is too large. Send it without the screenshot.")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return _refuse(400, "The report could not be read.")
    if not isinstance(payload, dict):
        return _refuse(400, "The report could not be read.")
    description = _text(payload.get("description"), MAX_TEXT)
    if not description:
        return _refuse(422, "Type what is wrong first.")
    context = _clip(payload.get("context")) if isinstance(payload.get("context"), dict) else {}
    if len(json.dumps(context)) > _CONTEXT_CAP:
        context = {"note": "page details were too large and were left out"}
    shot_sent = payload.get("screenshot") not in (None, "")
    shot = _decode_screenshot(payload.get("screenshot")) if shot_sent else None
    reason = _allow(pin_login.client_key(request))
    if reason:
        return _refuse(429, reason)
    report = {
        "received_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "description": description,
        "contact": _text(payload.get("contact"), MAX_CONTACT),
        "signed_in_as": member_login.visitor_label(request),
        "role": current_role(),
        "site_version": get_version_info().get("commit"),
        "screenshot_sent": shot is not None,
        "screenshot_rejected": bool(shot_sent and shot is None),
        "context": context,
    }
    try:
        report_id = _write_report(report, shot)
    except OverflowError:
        return _refuse(507, "The report folder is full. Tell the iLit team.")
    except OSError:
        logger.exception("bug report could not be saved")
        return _refuse(500, "The report could not be saved. Tell the iLit team.")
    logger.info("bug report saved: %s", report_id)
    return JSONResponse({"ok": True, "id": report_id}, headers={"Cache-Control": "no-store"})
