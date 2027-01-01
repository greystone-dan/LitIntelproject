"""First check on every request, before any sign-in or view decision is made.

Three things, all cheap and all refusals (nothing is changed):

- The ``Host`` header must be a plain host name or address, with an optional port. The web framework rebuilds
  ``request.url`` from that header, and a value such as ``www.ilit.ca/login?x=`` would make ``request.url.path`` read
  ``/login`` while the page actually served is another one (a published flaw in Starlette before 1.0.1). The sign-in
  checks read the real path, and this refuses such a header outright. Cloudflare already refuses it at its edge (400,
  checked 2027-01-01); this keeps it refused for a request that reaches the site any other way.
- The path must start with ``/`` (a path such as ``@example.com`` moves the host part of ``request.url``; fixed in
  Starlette 1.3.0).
- A request body may not be larger than the route can use. The sign-in forms take a few hundred bytes but were read
  whole before being cut, so a stranger could make the site hold a very large body in memory. Sign-in routes get
  ``SIGNIN_MAX_BODY``; everything else gets the upload limit plus a margin. A declared ``Content-Length`` over the limit
  is refused at once (413); a body sent without one is counted as it arrives and stopped when it passes the limit.
"""

from __future__ import annotations

import json
import re

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .resource_limits import MAX_UPLOAD_BYTES

SIGNIN_MAX_BODY = 16 * 1024
DEFAULT_MAX_BODY = MAX_UPLOAD_BYTES + 1024 * 1024   # a whole upload plus its form wrapping
SIGNIN_PATHS = frozenset({"/login", "/signin", "/signin/token", "/access/login", "/workbench/api/signin", "/dev"})

_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_HOST = re.compile(rf"^(?:{_LABEL}(?:\.{_LABEL})*\.?|\[[0-9A-Fa-f:.]{{2,45}}\])(?::[0-9]{{1,5}})?$")


def host_ok(value: str) -> bool:
    """True for an absent header (the server's own address is used then) or a plain ``host[:port]``."""
    return value == "" or bool(_HOST.match(value))


def body_limit(path: str) -> int:
    return SIGNIN_MAX_BODY if path.rstrip("/") in SIGNIN_PATHS else DEFAULT_MAX_BODY


class _TooLarge(Exception):
    pass


class RequestGuard:
    """Pure ASGI, the outermost layer of the site."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = scope.get("headers") or []
        host = next((v.decode("latin-1") for k, v in headers if k == b"host"), "")
        path = scope.get("path", "")
        if not path.startswith("/") or not host_ok(host):
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            return await _answer(send, 400, "Bad request.")
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        limit = body_limit(path)
        declared = next((v for k, v in headers if k == b"content-length"), None)
        if declared is not None:
            try:
                size = int(declared)
            except ValueError:
                return await _answer(send, 400, "Bad request.")
            if size < 0:
                return await _answer(send, 400, "Bad request.")
            if size > limit:
                return await _answer(send, 413, "The request is too large.")

        received = 0
        started = False

        async def counted_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _TooLarge()
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted_receive, tracked_send)
        except _TooLarge:
            if not started:
                await _answer(send, 413, "The request is too large.")


async def _answer(send: Send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"cache-control", b"no-store"),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


_BAD_STATIC = re.compile(r"[\\:\x00]")


def static_path_ok(route_path: str) -> bool:
    """A path under a static folder may not hold a backslash, a colon or a NUL.

    On Windows (the site's computer) a backslash path such as ``\\\\host\\share`` or a drive such as ``C:`` is absolute, so
    the framework's join drops the served folder and its ``realpath`` contacts that host over SMB before the containment
    check refuses it, sending the Windows account's NTLM hash (Starlette flaw fixed in 1.1.0). No real file name here has
    any of these characters.
    """
    return not _BAD_STATIC.search(route_path) and "//" not in route_path
