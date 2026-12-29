"""Usage log: what a signed-in person did on the site, kept on the site's own computer to find and fix problems.

Who is recorded: only people who signed in with the site login (``backend/member_login.py``) AND picked "Yes" on the
sign-in page. Their choice is the ``ilit_usage`` cookie (``1`` = yes). Visits from the owner's home network that skip the
login (``backend/home_access.py``) are recorded under the name "home". Anyone else, including the owner's PIN sign-in, is
never recorded. The name is the typed login name: a label, not proof.

What is written, one JSON line per event, to ``<dir>/usage-YYYY-MM-DD.jsonl`` (day in UTC):
- ``request``: every page and API request: time, name, route template, the path (with case ids), the query string, the
  status, milliseconds, the site version and the request id (the same id as in the response header and the slow-request
  log). For the search routes the JSON body fields (search words, filters) and the number of results are added.
- ``client``: sent by ``site_assets/usage/usage.js``: page loads (browser, window size, load times), time on a page, clicks
  (the name of the button or link, never what is typed), page errors and requests that never reached the site.
- ``signin``: a person said yes to the record.

Never written: the password, cookies, addresses, anything typed in a box other than a search, uploaded files, Live
Analysis, de-identify or memo text, Workbench notes. Nothing is sent to any model or outside service.

Settings (on the machine that runs the site, never in the repo):
- ``ILIT_USAGE_LOG=0`` switches the log off. Anything else (or unset) leaves it on; with no consenting member nothing is written.
- ``ILIT_USAGE_LOG_DIR``: the folder. Default ``data/usage_logs`` in the repo folder (git ignores it); on the P5 point it
  outside the repo and outside OneDrive, for example ``C:\\ilit\\usage_logs``.
- ``ILIT_USAGE_KEEP_DAYS``: days a day-file is kept (default 365). Older files are deleted by the site, once a day.
- ``ILIT_USAGE_DAY_MAX_MB``: most one day-file may grow to (default 300); past it, that day stops being written.

Writing never slows or breaks a page: every failure is swallowed.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.requests import Request as StarletteRequest

from . import member_login, pin_login
from .request_context import get_request_id, get_version_info

logger = logging.getLogger(__name__)
router = APIRouter()

CONSENT_COOKIE = "ilit_usage"
_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "site_assets" / "usage" / "usage.js"
SCRIPT_URL = "/usage.js"

# Not recorded: static files, the sign-in and sign-out pages (they carry passwords), health checks, the log's own routes.
_SKIP_PREFIXES = (
    "/usage", "/feedback", "/login", "/logout", "/signin", "/access", "/dev", "/health", "/vendor", "/fonts",
    "/favicon", "/robots", "/api/version",
)
# POST routes whose JSON body is the search itself: the fields (search words, filters) are kept with the request.
BODY_PATHS = frozenset(
    {"/search", "/search/chunks", "/search/chunks/paragraphs", "/search/chunks/local", "/search/chunks/grouped", "/research", "/precedent-finder"}
)
# Routes whose JSON answer is a list of results: the number of results is kept.
COUNT_PATHS = BODY_PATHS | {"/unit-search", "/citation-intelligence/search", "/search/tags/similar"}
_COUNT_KEYS = ("results", "cases", "sources", "items", "units", "matches")
_BODY_CAP = 64 * 1024
_OUT_CAP = 4 * 1024 * 1024
_LINE_CAP = 8000
_SECRET_KEY = re.compile(r"token|pass|secret|key|auth|cookie", re.I)
_DAY_FILE = re.compile(r"^usage-(\d{4}-\d{2}-\d{2})\.jsonl$")

_lock = threading.Lock()
_state: dict[str, Any] = {"day": "", "bytes": 0, "pruned": "", "full_warned": ""}
_recent: dict[str, list[float]] = {}
_version = {"v": None}

EVENT_TYPES = {"page", "leave", "click", "error", "net"}
EVENT_KEYS = {
    "type", "path", "at", "message", "source", "line", "column", "tag", "url", "label", "sel", "status", "error", "title",
    "ref", "ua", "vw", "vh", "sw", "sh", "lang", "tz", "load_ms", "dom_ms", "ttfb_ms", "dwell_ms",
}
_MAX_EVENTS = 50
_MAX_EVENT_BODY = 32 * 1024
_POSTS_PER_WINDOW, _WINDOW = 300, 600


def enabled() -> bool:
    return os.getenv("ILIT_USAGE_LOG", "").strip() != "0"


def log_dir() -> Path:
    return Path(os.getenv("ILIT_USAGE_LOG_DIR") or (_ROOT / "data" / "usage_logs"))


def _int_setting(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, "").strip())
    except ValueError:
        return default
    return value if value > 0 else default


def keep_days() -> int:
    return _int_setting("ILIT_USAGE_KEEP_DAYS", 365)


def day_max_bytes() -> int:
    return _int_setting("ILIT_USAGE_DAY_MAX_MB", 300) * 1024 * 1024


def script_tag() -> str:
    """The script tag for usage.js with a short hash in its address (Cloudflare keeps .js files four hours whatever the
    site says, so a changed file needs a new address)."""
    import hashlib

    try:
        digest = hashlib.sha256(_SCRIPT.read_bytes()).hexdigest()[:12]
        return f'<script src="{SCRIPT_URL}?v={digest}"></script>'
    except OSError:
        return f'<script src="{SCRIPT_URL}"></script>'


def _clip(value: Any, cap: int) -> str:
    text = "" if value is None else str(value)
    text = "".join(ch if ch >= " " else " " for ch in text)
    return text if len(text) <= cap else text[:cap] + "\u2026"


def _site_version() -> str | None:
    if _version["v"] is None:
        try:
            _version["v"] = str(get_version_info().get("commit"))
        except Exception:
            _version["v"] = "unknown"
    return _version["v"]


# ---------------------------------------------------------------------------------------------------------- writing
def _prune(today: datetime) -> None:
    cutoff = (today - timedelta(days=keep_days())).strftime("%Y-%m-%d")
    for entry in log_dir().iterdir():
        found = _DAY_FILE.match(entry.name)
        if found and found.group(1) < cutoff:
            try:
                entry.unlink()
            except OSError:
                pass


def write(record: dict[str, Any]) -> None:
    """Add one line to today's file. Never raises."""
    try:
        now = datetime.now(timezone.utc)
        day = now.strftime("%Y-%m-%d")
        line = json.dumps({"t": now.isoformat(timespec="milliseconds"), **record}, ensure_ascii=False, separators=(",", ":"))
        if len(line) > _LINE_CAP:
            line = json.dumps(
                {"t": now.isoformat(timespec="milliseconds"), "who": record.get("who"), "kind": record.get("kind"), "note": "line too large, left out"},
                ensure_ascii=False,
                separators=(",", ":"),
            )
        with _lock:
            folder = log_dir()
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"usage-{day}.jsonl"
            if _state["day"] != day or _state.get("folder") != str(folder):
                _state.update(day=day, folder=str(folder), bytes=path.stat().st_size if path.exists() else 0)
            if _state["pruned"] != day:
                _state["pruned"] = day
                _prune(now)
            if _state["bytes"] + len(line) > day_max_bytes():
                if _state["full_warned"] != day:
                    _state["full_warned"] = day
                    logger.warning("usage log: today's file reached its size limit; no more is written today")
                return
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
            _state["bytes"] += len(line.encode("utf-8")) + 1
    except Exception:
        pass


# ---------------------------------------------------------------------------------------------------------- who
def _cookies(request: StarletteRequest) -> dict[str, str]:
    try:
        return request.cookies
    except Exception:
        return {}


def who_for(request: StarletteRequest) -> str | None:
    """The signed-in member's name when that member said yes to the record, "home" for a home visit that skipped the login;
    otherwise None (nothing is recorded)."""
    if not enabled():
        return None
    if member_login.member_name(request) is None:
        # Not signed in: a visit from the owner's home network let in without signing in is recorded as "home"
        # (Daniel, 2026-12-29); anyone else is not recorded.
        return member_login.visitor_label(request)
    if _cookies(request).get(CONSENT_COOKIE) != "1":
        return None
    return member_login.member_name(request)


def note_signin(name: str) -> None:
    """Called by the sign-in page when a member said yes."""
    if enabled():
        write({"kind": "signin", "who": name, "consent": True, "v": _site_version()})


# ---------------------------------------------------------------------------------------------------------- requests
def _skip(path: str) -> bool:
    return path.startswith(_SKIP_PREFIXES)


def _query(scope: dict) -> dict[str, str] | None:
    raw = scope.get("query_string") or b""
    if not raw:
        return None
    pairs = parse_qsl(raw.decode("utf-8", "ignore"), keep_blank_values=True)[:25]
    return {_clip(k, 60): _clip(v, 300) for k, v in pairs if not _SECRET_KEY.search(k)} or None


def _body_fields(parts: list[bytes]) -> dict[str, Any] | None:
    try:
        data = json.loads(b"".join(parts).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    out: dict[str, Any] = {}
    for key, value in list(data.items())[:30]:
        if _SECRET_KEY.search(str(key)):
            continue
        if isinstance(value, (int, float, bool)) or value is None:
            out[_clip(key, 60)] = value
        elif isinstance(value, str):
            out[_clip(key, 60)] = _clip(value, 500)
    return out or None


def _result_count(raw: bytes) -> int | None:
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        for key in _COUNT_KEYS:
            if isinstance(data.get(key), list):
                return len(data[key])
    return None


class UsageLogMiddleware:
    """Pure ASGI. Passes every request through untouched and writes one ``request`` line for a consenting member."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not enabled() or _skip(scope.get("path", "")):
            return await self.app(scope, receive, send)
        who = who_for(StarletteRequest(scope))
        if who is None:
            return await self.app(scope, receive, send)

        path, method = scope.get("path", ""), scope.get("method", "GET")
        want_body = method == "POST" and path in BODY_PATHS
        want_count = path in COUNT_PATHS
        body_parts: list[bytes] = []
        body_size = [0]
        out_parts: list[bytes] = []
        out_size = [0]
        seen: dict[str, Any] = {"status": 500, "headers": {}}
        started = time.perf_counter()
        failure: str | None = None

        async def counting_receive():
            message = await receive()
            if want_body and message["type"] == "http.request" and body_size[0] <= _BODY_CAP:
                chunk = message.get("body", b"")
                body_size[0] += len(chunk)
                if body_size[0] <= _BODY_CAP:
                    body_parts.append(chunk)
            return message

        async def capturing_send(message):
            if message["type"] == "http.response.start":
                seen["status"] = message["status"]
                seen["headers"] = {n.lower(): v for n, v in message.get("headers") or []}
            elif message["type"] == "http.response.body" and want_count and out_size[0] <= _OUT_CAP:
                chunk = message.get("body", b"")
                out_size[0] += len(chunk)
                if out_size[0] <= _OUT_CAP:
                    out_parts.append(chunk)
            await send(message)

        try:
            await self.app(scope, counting_receive if want_body else receive, capturing_send)
        except BaseException as exc:
            failure = type(exc).__name__
            raise
        finally:
            try:
                headers = seen["headers"]
                content_type = headers.get(b"content-type", b"").decode("latin-1").lower()
                route = scope.get("route")
                record: dict[str, Any] = {
                    "kind": "request",
                    "who": who,
                    "m": method,
                    "route": getattr(route, "path", "<unmatched>"),
                    "path": _clip(path, 300),
                    "status": seen["status"],
                    "ms": round((time.perf_counter() - started) * 1000),
                    "v": _site_version(),
                }
                if method == "GET" and content_type.startswith("text/html"):
                    record["page"] = True
                query = _query(scope)
                if query:
                    record["query"] = query
                if body_parts and body_size[0] <= _BODY_CAP:
                    fields = _body_fields(body_parts)
                    if fields:
                        record["body"] = fields
                if out_parts and out_size[0] <= _OUT_CAP and seen["status"] == 200 and "json" in content_type:
                    count = _result_count(b"".join(out_parts))
                    if count is not None:
                        record["n"] = count
                request_id = get_request_id()        # the id RequestContextMiddleware (outside this one) puts in X-Request-ID and the slow log
                if request_id:
                    record["rid"] = _clip(request_id, 80)
                if seen["status"] == 503 and headers.get(b"retry-after"):
                    record["busy"] = True
                if failure:
                    record["error"] = failure
                write(record)
            except Exception:
                pass


# ---------------------------------------------------------------------------------------------------------- browser events
def _allow(key: str) -> bool:
    now = time.time()
    with _lock:
        hits = [t for t in _recent.get(key, []) if now - t < _WINDOW]
        if len(hits) >= _POSTS_PER_WINDOW:
            _recent[key] = hits
            return False
        hits.append(now)
        _recent[key] = hits
        if len(_recent) > 5000:
            for stale in [k for k, v in _recent.items() if not v or now - v[-1] >= _WINDOW]:
                _recent.pop(stale, None)
    return True


def _clean_event(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or raw.get("type") not in EVENT_TYPES:
        return None
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in EVENT_KEYS:
            continue
        if isinstance(value, bool) or value is None:
            out[key] = value
        elif isinstance(value, (int, float)):
            out[key] = value if abs(value) < 1e12 else None
        elif isinstance(value, str):
            out[key] = _clip(value, 300)
    return out


@router.post("/usage/event", include_in_schema=False)
async def usage_event(request: Request) -> Response:
    who = who_for(request)
    if who is None:
        return Response(status_code=204)
    if not _allow(pin_login.client_key(request)):
        return Response(status_code=429)
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > _MAX_EVENT_BODY:
        return Response(status_code=413)
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > _MAX_EVENT_BODY:
            return Response(status_code=413)
    try:
        payload = json.loads(bytes(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return Response(status_code=400)
    events = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        return Response(status_code=400)
    for raw in events[:_MAX_EVENTS]:
        event = _clean_event(raw)
        if event is not None:
            write({"kind": "client", "who": who, "v": _site_version(), **event})
    return Response(status_code=204)


@router.get("/usage.js", include_in_schema=False)
def usage_script() -> Response:
    if not _SCRIPT.is_file():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return FileResponse(_SCRIPT, media_type="text/javascript", headers={"Cache-Control": "no-cache"})
