"""On-site sign-in for the full view: ``/signin`` (a PIN for the owner) and ``/signin/token`` (a long token for Claude).

Works only when ``ILIT_DEMO_VIEW=1``; otherwise both routes answer 404 and the site is unchanged. It runs on
www.ilit.ca itself (no Cloudflare Access page), so it works on computers that block that host.

Settings (on the P5 only, never in the repo; see ``scripts/set_dev_pin.py``):
- ``ILIT_DEV_PIN_HASH``: ``scrypt$n$r$p$salt$hash`` (base64). The PIN is never stored. A short PIN is easy to
  reverse from its hash, so treat the setting as secret and keep it out of every copy that leaves the P5.
- ``ILIT_DEV_TOKEN_SHA256`` and ``ILIT_DEV_TOKEN_EXPIRES`` (``YYYY-MM-DD``): Claude's token, hash only, with an end date.
- ``ILIT_VIEW_SECRET`` signs the resulting cookie (see ``site_view.py``).

Brake (Daniel's call, 2026-11-04: keep it simple, "harden it after"): 10 wrong PINs per address per 15 minutes, checked
before the hash is run. Claude's token has its own counters. Hardened 2027-01-01: one address can be one of very many (a
single IPv6 allocation holds thousands of /64 networks), so the per-address brake alone does not stop a patient guesser.
Past ``GLOBAL_PIN_LIMIT`` wrong PINs from all addresses together in an hour, PIN tries are refused for an hour for everyone
except the owner's home network (``backend/home_access.py``), which keeps its per-address brake: a stranger can shut the
PIN page elsewhere for an hour but cannot lock the owner out at home.
Every failure shows the same plain message. Nothing secret (PIN, token, Cookie header) is logged; a per-day count of
wrong tries is, so the owner can see whether the page is being hit.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import logging
import os
import threading
import time
from datetime import date

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from . import home_access
from .site_view import VIEW_COOKIE, demo_view_on, make_view_cookie

logger = logging.getLogger(__name__)
router = APIRouter()

WINDOW = 900            # seconds
PIN_LIMIT = 10          # wrong PINs per address per window
GLOBAL_WINDOW = 3600    # seconds
GLOBAL_PIN_LIMIT = 100  # wrong PINs from all addresses together per GLOBAL_WINDOW before only the home network may try
TOKEN_LIMIT = 10        # wrong tokens per address per window (separate counters)
FAIL_TEXT = "Could not sign in."
_fails: dict[str, dict[str, list[float]]] = {"pin": {}, "token": {}}
_HASHING = threading.Semaphore(2)   # at most two PIN hashes at once, so a flood cannot stall the site
_daily = {"day": "", "pin": 0, "token": 0}
_global_pin_fails: list[float] = []

# Used when the PIN setting is missing, so the work done is the same either way.
_DUMMY = "scrypt$32768$8$1$" + base64.b64encode(b"0" * 16).decode() + "$" + base64.b64encode(b"0" * 32).decode()


def hash_pin(pin: str, n: int = 2**15, r: int = 8, p: int = 1) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(pin.encode(), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=128 * 1024 * 1024)
    b64 = lambda raw: base64.b64encode(raw).decode()
    return f"scrypt${n}${r}${p}${b64(salt)}${b64(digest)}"


def check_pin(pin: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, want = stored.split("$")
        digest = hashlib.scrypt(pin.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32,
                                maxmem=128 * 1024 * 1024)
        return hmac.compare_digest(digest, base64.b64decode(want))
    except Exception:
        return False


def client_key(request: Request) -> str:
    """The visitor's address. CF-Connecting-IP is believed only when the socket peer is this machine (the tunnel)."""
    peer = request.client.host if request.client else ""
    raw = peer
    try:
        if ipaddress.ip_address(peer).is_loopback:
            raw = request.headers.get("cf-connecting-ip", peer).strip()
        addr = ipaddress.ip_address(raw)
        if addr.version == 6 and addr.ipv4_mapped:
            return str(addr.ipv4_mapped)
        if addr.version == 6:                                     # a whole /64 is one visitor
            return str(ipaddress.ip_network(f"{addr}/64", strict=False))
        return str(addr)
    except ValueError:
        return "unknown"


def _blocked(kind: str, key: str, limit: int) -> bool:
    now = time.time()
    recent = [t for t in _fails[kind].get(key, []) if now - t < WINDOW]
    if recent:
        _fails[kind][key] = recent
    else:
        _fails[kind].pop(key, None)                               # do not remember every address that ever posted
    return len(recent) >= limit


def _global_pin_blocked(request: Request) -> bool:
    """True while the all-addresses brake is on and the visit is not from the owner's home network."""
    now = time.time()
    _global_pin_fails[:] = [t for t in _global_pin_fails if now - t < GLOBAL_WINDOW]
    if len(_global_pin_fails) < GLOBAL_PIN_LIMIT:
        return False
    return not home_access.is_home(request)


def _record_fail(kind: str, key: str) -> None:
    if kind == "pin":
        _global_pin_fails.append(time.time())
        if len(_global_pin_fails) == GLOBAL_PIN_LIMIT:
            logger.warning("signin: %d wrong PINs in an hour from all addresses; PIN tries now only from home", GLOBAL_PIN_LIMIT)
    _fails[kind].setdefault(key, []).append(time.time())
    today = date.today().isoformat()
    if _daily["day"] != today:
        _daily.update(day=today, pin=0, token=0)
    _daily[kind] += 1
    logger.warning("signin: wrong %s today=%d", kind, _daily[kind])


def _not_found() -> JSONResponse:
    return JSONResponse({"detail": "Not Found"}, status_code=404)


def _page(message: str = "") -> HTMLResponse:
    note = f'<p role="alert">{message}</p>' if message else ""
    html = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex"><title>Sign in</title>'
        "<style>body{font:16px system-ui,sans-serif;background:#efe9d8;color:#1b1d1c;display:grid;place-items:center;min-height:100vh;margin:0}"
        "form{background:#fffef9;border:1px solid #d6d0bd;border-top:4px solid #1b1d1c;border-radius:6px;padding:28px 32px;display:grid;gap:12px;width:min(88vw,280px)}"
        "input{font:600 22px ui-monospace,monospace;letter-spacing:.3em;text-align:center;padding:10px;border:1px solid #1b1d1c;border-radius:4px}"
        "button{font:600 15px system-ui;padding:11px;border:0;border-radius:4px;background:#1b1d1c;color:#fffef9}a{color:#0f766e;font-size:13px}</style></head><body>"
        '<form method="post" action="/signin"><label for="pin">PIN</label>'
        '<input id="pin" name="pin" type="password" autocomplete="off" autofocus>'
        f'<button type="submit">Sign in</button>{note}<a href="/data-explorer">Back to the demo</a></form></body></html>'
    )
    return HTMLResponse(html, headers={"Cache-Control": "private, no-store"})


def _signed_in(role: str, to: str | None) -> RedirectResponse | JSONResponse:
    try:
        cookie = make_view_cookie(role)
    except ValueError:                                           # no usable ILIT_VIEW_SECRET: fail closed
        return _not_found()
    response = RedirectResponse(url=to, status_code=303) if to else JSONResponse({"signed_in": True, "role": role})
    response.set_cookie(VIEW_COOKIE, cookie, max_age=12 * 3600, httponly=True, secure=True, samesite="lax", path="/")
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _verify(pin: str, stored: str) -> tuple[bool, bool]:
    """Run the hash off the event loop, at most two at a time. Returns (busy, ok)."""
    if not _HASHING.acquire(blocking=False):
        return True, False
    try:
        return False, check_pin(pin, stored or _DUMMY) and bool(stored) and bool(pin)
    finally:
        _HASHING.release()


@router.get("/signin", include_in_schema=False)
def signin_form():
    return _page() if demo_view_on() else _not_found()


@router.post("/signin", include_in_schema=False)
async def signin_submit(request: Request):
    if not demo_view_on():
        return _not_found()
    key = client_key(request)
    if _blocked("pin", key, PIN_LIMIT) or _global_pin_blocked(request):   # checked before the hash is run
        return _page(FAIL_TEXT)
    body = (await request.body())[:512].decode("utf-8", "ignore")
    from urllib.parse import parse_qs

    pin = (parse_qs(body).get("pin") or [""])[0].strip()
    stored = os.getenv("ILIT_DEV_PIN_HASH", "").strip()
    busy, ok = await run_in_threadpool(_verify, pin, stored)
    if busy:                                                     # too many hashes at once: plain message, not a wrong PIN
        return _page(FAIL_TEXT)
    if not ok:
        _record_fail("pin", key)
        return _page(FAIL_TEXT)
    return _signed_in("owner", "/data-explorer")


@router.post("/signin/token", include_in_schema=False)
def signin_token(request: Request):
    if not demo_view_on():
        return _not_found()
    key = client_key(request)
    if _blocked("token", key, TOKEN_LIMIT):
        return JSONResponse({"detail": FAIL_TEXT}, status_code=401)
    supplied = request.headers.get("x-ilit-dev-token", "")
    want = os.getenv("ILIT_DEV_TOKEN_SHA256", "").strip().lower()
    expires = os.getenv("ILIT_DEV_TOKEN_EXPIRES", "").strip()
    try:
        live = date.fromisoformat(expires) >= date.today()
    except ValueError:
        live = False
    got = hashlib.sha256(supplied.encode()).hexdigest()
    ok = bool(supplied) and bool(want) and live and hmac.compare_digest(got, want or "0" * 64)
    if not ok:
        _record_fail("token", key)
        return JSONResponse({"detail": FAIL_TEXT}, status_code=401)
    return _signed_in("claude", None)


@router.get("/signin/logout", include_in_schema=False)
def signin_logout():
    """Sign out of the full view: clear the cookie and return to the demo."""
    if not demo_view_on():
        return _not_found()
    response = RedirectResponse(url="/data-explorer", status_code=303)
    response.delete_cookie(VIEW_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    response.headers["Cache-Control"] = "private, no-store"
    return response
