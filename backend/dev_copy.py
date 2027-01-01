"""The dev copy of the site: a second copy on the same computer where new work is tried before users see it.

``ILIT_DEV_COPY=1`` (set only in the dev copy's own settings file, never the live one) does three things:

- the site does not create tables or extensions when it starts (its database login can only read);
- every request must come from the computer itself, or from a browser that has signed in with the owner's PIN
  (``/signin``, ``backend/pin_login.py``). Anything else gets 404 (``/`` goes to the sign-in page). Signing out
  (``/signin/logout``) keeps that browser let in for the rest of the 12 hours, showing the site as a visitor sees it;
- experimental features can be switched on by name in ``ILIT_EXPERIMENTS`` (``experiment_on``).

Without ``ILIT_DEV_COPY`` nothing here changes anything: every request passes and every experiment is off.
"""

from __future__ import annotations

import os

from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response

from .site_view import VIEW_COOKIE, make_view_cookie, read_view_cookie

_TRUE = {"1", "true", "yes", "on"}
_LOOPBACK = {"127.0.0.1", "::1"}
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_SIGN_IN_PATHS = {"/signin", "/signin/token"}
PASS_COOKIE = "ilit_dev_pass"   # "this browser has signed in", kept when the full view is signed out


def is_dev_copy() -> bool:
    return os.getenv("ILIT_DEV_COPY", "").strip().lower() in _TRUE


def experiment_on(name: str) -> bool:
    """True only on the dev copy, and only when ``name`` (or ``all``) is listed in ``ILIT_EXPERIMENTS``."""
    if not is_dev_copy():
        return False
    listed = {item.strip().lower() for item in os.getenv("ILIT_EXPERIMENTS", "").split(",")}
    return name.strip().lower() in listed or "all" in listed


def from_this_computer(request: Request) -> bool:
    """A request made on the computer itself, not one that came in through the tunnel."""
    client = request.client.host if request.client else ""
    forwarded = any(name in request.headers for name in ("cf-connecting-ip", "cf-ray", "x-forwarded-for"))
    return client in _LOOPBACK and not forwarded and (request.url.hostname or "") in _LOCAL_HOSTS


class DevCopyGate:
    """Pure ASGI, outermost: on the dev copy nobody gets past this without signing in."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket") or not is_dev_copy():
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        request = Request(scope)
        signed_in = read_view_cookie(request.cookies.get(VIEW_COOKIE))
        passed = read_view_cookie(request.cookies.get(PASS_COOKIE))
        if signed_in and not passed:
            return await self.app(scope, receive, _with_pass(send, signed_in))
        path = scope.get("path", "")   # the path actually served (request.url is rebuilt from the Host header)
        if passed or from_this_computer(request) or path in _SIGN_IN_PATHS:
            return await self.app(scope, receive, send)
        headers = {"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "private, no-store"}
        if path == "/":
            response: Response = RedirectResponse("/signin", status_code=303, headers=headers)
        else:
            response = JSONResponse({"detail": "Not Found"}, status_code=404, headers=headers)
        return await response(scope, receive, send)


def _with_pass(send, role: str):
    cookie = Response()
    cookie.set_cookie(PASS_COOKIE, make_view_cookie(role), max_age=12 * 3600, httponly=True, secure=True, samesite="lax", path="/")
    extra = [header for header in cookie.raw_headers if header[0] == b"set-cookie"]

    async def wrapped(message):
        if message["type"] == "http.response.start":
            message = dict(message, headers=list(message.get("headers", [])) + extra)
        await send(message)

    return wrapped
