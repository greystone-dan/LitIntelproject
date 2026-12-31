"""The dev copy of the site: a second copy on the same computer where new work is tried before users see it.

``ILIT_DEV_COPY=1`` (set only in the dev copy's own settings file, never the live one) does three things:

- the site does not create tables or extensions when it starts (its database login can only read);
- every request must come from the computer itself, or carry a genuine Cloudflare Access token
  (``backend/dev_login.py``) for someone listed in ``ILIT_OWNER_EMAILS`` or ``ILIT_CLAUDE_TOKEN_IDS``.
  Anything else gets 404. With the Access settings missing, only the computer itself gets in;
- experimental features can be switched on by name in ``ILIT_EXPERIMENTS`` (``experiment_on``).

Without ``ILIT_DEV_COPY`` nothing here changes anything: every request passes and every experiment is off.
"""

from __future__ import annotations

import os

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from .dev_login import role_for, verified_claims

_TRUE = {"1", "true", "yes", "on"}
_LOOPBACK = {"127.0.0.1", "::1"}
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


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


def _allowed(request: Request) -> bool:
    if from_this_computer(request):
        return True
    claims = verified_claims(request.headers.get("cf-access-jwt-assertion"))
    return bool(claims) and role_for(claims) is not None


class DevCopyGate:
    """Pure ASGI, outermost: on the dev copy nobody else gets past this."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket") or not is_dev_copy():
            return await self.app(scope, receive, send)
        if scope["type"] == "http" and await run_in_threadpool(_allowed, Request(scope)):
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        response = JSONResponse({"detail": "Not Found"}, status_code=404, headers={"X-Robots-Tag": "noindex, nofollow"})
        return await response(scope, receive, send)
