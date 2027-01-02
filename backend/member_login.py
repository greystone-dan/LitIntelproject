"""Site login: a username plus one shared password, for the research alpha.

Off unless ``ILIT_MEMBER_LOGIN=1``. When on, every page and API call needs a signed ``ilit_member`` cookie (or the
owner's / Claude's existing ``ilit_view`` cookie from the PIN or token sign-in), or must come from the owner's home
network (``backend/home_access.py``). The username is only a name: it picks the
Workbench and shared-library bucket and is shown on saved items and notes. It is not an account.

Settings (on the P5 only, never in the repo; make them with ``scripts/set_member_login.py``):
- ``ILIT_MEMBER_PASSWORD_HASH``: ``scrypt$n$r$p$salt$hash``. The shared password is never stored.
- ``ILIT_CLAUDE_TEST_HASH`` and ``ILIT_CLAUDE_TEST_EXPIRES`` (``YYYY-MM-DD``): a second password for Claude's test
  sessions, with an end date. It signs in as the name "Claude test" whatever name is typed, so its saves stay apart.
  Unset the two lines (or let the date pass) and it stops working.
- ``ILIT_VIEW_SECRET`` (32 characters or more) signs the cookie. Missing or short: nobody can sign in (fails closed).

Brake: 10 wrong passwords per address per 15 minutes, checked before any hash is run; no global lock. Every failure
shows the same message, and the name is never used to decide anything before the password is right. Nothing secret is
logged; a per-day count of wrong tries is.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
import threading
import time
from datetime import date
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from . import home_access, pin_login
from .site_view import current_role

logger = logging.getLogger(__name__)
router = APIRouter()

COOKIE = "ilit_member"
USAGE_COOKIE = "ilit_usage"   # "1" = the member said yes to the usage record (see backend/usage_log.py)
TEST_NAME = "Claude test"
WINDOW = 900
LIMIT = 10
FAIL_TEXT = "Could not sign in. Check the name and the password."
NAME_TEXT = "Enter your name, 2 to 60 letters or numbers."
_TRUE = {"1", "true", "yes", "on"}
_MIN_SECRET = 32
_fails: dict[str, list[float]] = {}
_daily = {"day": "", "n": 0}
_HASHING = threading.Semaphore(2)
# A sign-in that finds both hash slots taken waits for one (a check takes about 0.15 s) instead of being turned away
# with "Could not sign in", which read as a wrong password when three people signed in within a fifth of a second. At most
# _WAIT_PLACES sign-ins wait at once and none waits longer than _WAIT_SECONDS, so a flood is still refused fast.
_WAITING = threading.Semaphore(6)
_WAIT_SECONDS = 3.0

# Open without a session: the sign-in page itself, the health checks and version (the deploy check reads them), and the
# owner's PIN / Cloudflare Access sign-ins, which check their own credentials and answer 404 to anyone else.
_OPEN_PATHS = frozenset(
    {
        "/login", "/logout", "/health", "/health/live", "/health/ready", "/health/limits", "/api/version",
        "/robots.txt", "/favicon.ico", "/signin", "/signin/token", "/signin/logout", "/dev", "/dev/logout",
    }
)
_NAME_OK = re.compile(r"^[\w .'’-]{2,60}$")
_SLUG_CHARS = re.compile(r"[^a-z0-9]+")


def member_login_on() -> bool:
    return os.getenv("ILIT_MEMBER_LOGIN", "").strip().lower() in _TRUE


def _lifetime() -> int:
    try:
        return max(300, int(os.getenv("ILIT_MEMBER_SECONDS", str(12 * 3600))))
    except ValueError:
        return 12 * 3600


def _secret() -> bytes | None:
    secret = os.getenv("ILIT_VIEW_SECRET", "")
    return secret.encode("utf-8") if len(secret) >= _MIN_SECRET else None


def _sign(body: str, secret: bytes) -> str:
    return hmac.new(secret, f"member.{body}".encode("ascii"), hashlib.sha256).hexdigest()


def clean_name(raw: str) -> str | None:
    """The typed name tidied (one space between words), or None if it cannot be a name."""
    name = " ".join((raw or "").split())
    if not _NAME_OK.match(name) or not re.search(r"[a-z0-9]", name.lower()):
        return None
    return name


def _slug(name: str) -> str:
    return _SLUG_CHARS.sub("-", name.strip().lower()).strip("-")


def make_cookie(name: str, kind: str, now: int | None = None) -> str:
    """Signed cookie value ``name.kind.issued.sig``. kind is ``m`` (a member) or ``t`` (Claude's test password)."""
    secret = _secret()
    if secret is None:
        raise ValueError("ILIT_VIEW_SECRET must be set to at least 32 characters")
    body = f"{base64.urlsafe_b64encode(name.encode('utf-8')).decode('ascii').rstrip('=')}.{kind}.{int(time.time() if now is None else now)}"
    return f"{body}.{_sign(body, secret)}"


def read_cookie(value: str | None, now: int | None = None) -> str | None:
    """The name a cookie holds, or None when it is absent, malformed, forged or expired."""
    secret = _secret()
    if not value or secret is None:
        return None
    parts = value.split(".")
    if len(parts) != 4:
        return None
    b64, kind, issued, signature = parts
    body = ".".join(parts[:3])
    if (
        kind not in ("m", "t")
        or not value.isascii()
        or not issued.isdigit()
        or len(issued) > 20
        or not hmac.compare_digest(signature, _sign(body, secret))
    ):
        return None
    if not 0 <= int(time.time() if now is None else now) - int(issued) <= _lifetime():
        return None
    try:
        name = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).decode("utf-8")
    except Exception:
        return None
    return TEST_NAME if kind == "t" else clean_name(name)


def member_name(request: Request) -> str | None:
    """The signed-in member's name for this request; None when the login is off or the visitor has no valid cookie."""
    if not member_login_on():
        return None
    return read_cookie(request.cookies.get(COOKIE))


def visitor_label(request: Request) -> str | None:
    """The signed-in member's name, else "home" for a visit from the owner's home network let in without signing in."""
    name = member_name(request)
    if name is None and member_login_on() and home_access.is_home(request):
        return home_access.LABEL
    return name


def gate(request: Request) -> Response | None:
    """None to let the request through; otherwise the answer for a visitor who has not signed in."""
    path = request.scope["path"]   # the path actually served (request.url is rebuilt from the Host header)
    if not member_login_on() or path.rstrip("/") in _OPEN_PATHS or current_role() is not None:
        return None
    if read_cookie(request.cookies.get(COOKIE)) is not None:
        return None
    if home_access.is_home(request):             # the owner's home network skips the sign-in (backend/home_access.py)
        return None
    if request.method in ("GET", "HEAD") and "text/html" in request.headers.get("accept", "") and not path.startswith("/api/"):
        response: Response = RedirectResponse(url="/login", status_code=303)
    else:
        response = JSONResponse({"detail": "Sign in required."}, status_code=401)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _blocked(key: str) -> bool:
    now = time.time()
    recent = [t for t in _fails.get(key, []) if now - t < WINDOW]
    if recent:
        _fails[key] = recent
    else:
        _fails.pop(key, None)
    return len(recent) >= LIMIT


def _record_fail(key: str) -> None:
    _fails.setdefault(key, []).append(time.time())
    today = date.today().isoformat()
    if _daily["day"] != today:
        _daily.update(day=today, n=0)
    _daily["n"] += 1
    logger.warning("member login: wrong password today=%d", _daily["n"])


def _test_live() -> bool:
    try:
        return date.fromisoformat(os.getenv("ILIT_CLAUDE_TEST_EXPIRES", "").strip()) >= date.today()
    except ValueError:
        return False


def _take_hash_slot() -> bool:
    if _HASHING.acquire(blocking=False):
        return True
    if not _WAITING.acquire(blocking=False):
        return False
    try:
        return _HASHING.acquire(timeout=_WAIT_SECONDS)
    finally:
        _WAITING.release()


def _check(password: str) -> tuple[bool, str | None]:
    """(busy, kind): kind is "m", "t" or None. Both hashes always run, so the work is the same whatever is set."""
    if not _take_hash_slot():
        return True, None
    try:
        member_hash = os.getenv("ILIT_MEMBER_PASSWORD_HASH", "").strip()
        test_hash = os.getenv("ILIT_CLAUDE_TEST_HASH", "").strip() if _test_live() else ""
        is_member = pin_login.check_pin(password, member_hash or pin_login._DUMMY) and bool(member_hash)
        is_test = pin_login.check_pin(password, test_hash or pin_login._DUMMY) and bool(test_hash)
        return False, "m" if is_member else "t" if is_test else None
    finally:
        _HASHING.release()


_CONSENT_HTML = (
    "<fieldset><legend>Record of my use</legend>"
    "<p>To find and fix problems, iLit can keep a record of the pages and cases I open, what I search for, what I click and any "
    "page errors, with my name and the time, for one year. It stays on the iLit computer. It is not sent to anyone and no AI reads it. "
    "The password and anything typed into notes or documents is never recorded. To change my answer I sign out and sign in again.</p>"
    '<label class="opt"><input type="radio" name="usage" value="yes" required checked> Yes, record my use</label>'
    '<label class="opt"><input type="radio" name="usage" value="no" required> No, do not record my use</label></fieldset>'
)


def _page(message: str = "", name: str = "") -> HTMLResponse:
    note = f'<p class="err" role="alert">{message}</p>' if message else ""
    shown = name.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    html = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex,nofollow,noarchive"><title>Sign in | iLit</title>'
        "<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f6f4ef;color:#1d2b2a;font:17px/1.5 system-ui,sans-serif}"
        "main{width:min(92vw,380px);background:#fffef9;border:1px solid #d8d5ca;border-top:4px solid #1d2b2a;border-radius:6px;padding:28px 30px}"
        "h1{margin:0 0 6px;font-size:26px}p{margin:0 0 14px}label{display:block;margin:14px 0 6px;font-weight:700}"
        "input,button{box-sizing:border-box;width:100%;height:46px;padding:0 12px;border:1px solid #1d2b2a;border-radius:4px;font:inherit}"
        "button{margin-top:18px;background:#1d2b2a;color:#fffef9;font-weight:700;cursor:pointer}.err{color:#8a2d16;font-weight:700}"
        "fieldset{margin:18px 0 0;padding:12px 14px;border:1px solid #1d2b2a;border-radius:4px}legend{font-weight:700;padding:0 6px}"
        "fieldset p{margin:0 0 8px}.opt{display:flex;gap:10px;align-items:center;margin:6px 0;font-weight:400}.opt input{width:auto;height:auto;margin:0}</style></head><body><main>"
        "<h1>Sign in to iLit</h1><p>Enter your name and the shared password. Your name is shown on the items and notes you save.</p>"
        f'{note}<form method="post" action="/login"><label for="u">Your name</label>'
        f'<input id="u" name="username" type="text" autocomplete="username" maxlength="60" value="{shown}" required autofocus>'
        '<label for="p">Password</label><input id="p" name="password" type="password" autocomplete="current-password" maxlength="200" required>'
        f"{_CONSENT_HTML}"
        '<button type="submit">Sign in</button></form></main></body></html>'
    )
    return HTMLResponse(html, headers={"Cache-Control": "private, no-store"})


@router.get("/login", include_in_schema=False)
def login_form():
    return _page() if member_login_on() else JSONResponse({"detail": "Not Found"}, status_code=404)


@router.post("/login", include_in_schema=False)
async def login_submit(request: Request):
    if not member_login_on():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    key = pin_login.client_key(request)
    if _blocked(key):                                           # checked before any hash is run
        return _page(FAIL_TEXT)
    body = (await request.body())[:1024].decode("utf-8", "ignore")
    fields = parse_qs(body)
    typed = (fields.get("username") or [""])[0]
    password = (fields.get("password") or [""])[0]
    if _secret() is None:                                       # no usable signing secret: nobody can sign in
        return _page(FAIL_TEXT, typed)
    busy, kind = await run_in_threadpool(_check, password) if password else (False, None)
    if busy:                                                    # too many hashes at once: plain message, not a wrong try
        return _page(FAIL_TEXT, typed)
    if kind is None:
        _record_fail(key)
        return _page(FAIL_TEXT, typed)
    name = TEST_NAME if kind == "t" else clean_name(typed)
    if name is None or (kind == "m" and _slug(name) == _slug(TEST_NAME)):   # right password, unusable name: not a wrong try
        return _page(NAME_TEXT, typed)
    consent = (fields.get("usage") or [""])[0] == "yes"         # Yes is ticked on the page (Daniel, 2027-01-01); no answer sent counts as no
    response = RedirectResponse(url="/data-explorer", status_code=303)
    response.set_cookie(COOKIE, make_cookie(name, kind), max_age=_lifetime(), httponly=True, secure=True, samesite="lax", path="/")
    # The record-my-use answer. Not signed and readable by the page's script: someone who edits it can only turn the record
    # on for their own session, and the log still needs the signed name.
    response.set_cookie(USAGE_COOKIE, "1" if consent else "0", max_age=_lifetime(), httponly=False, secure=True, samesite="lax", path="/")
    if consent:
        from . import usage_log                                  # imported here: usage_log imports this module

        usage_log.note_signin(name)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@router.get("/logout", include_in_schema=False)
def logout():
    response = RedirectResponse(url="/login" if member_login_on() else "/data-explorer", status_code=303)
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    response.delete_cookie(USAGE_COOKIE, path="/", secure=True, httponly=False, samesite="lax")
    response.headers["Cache-Control"] = "private, no-store"
    return response
