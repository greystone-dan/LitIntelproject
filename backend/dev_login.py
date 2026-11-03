"""Login for the full view: ``/dev`` behind a Cloudflare Access application.

Cloudflare Access sits in front of ``/dev`` (and ``/dev/*``) only, and adds a signed token in the
``Cf-Access-Jwt-Assertion`` header. This module never trusts that header's presence. It checks the token's RS256
signature against Cloudflare's published keys for the team, then the audience (the Access application's AUD tag),
the issuer and the expiry, and only then issues the signed ``ilit_view`` cookie described in ``site_view.py``.

Who gets which role:
- a person's token (it carries an ``email`` claim): ``owner`` only if the email is in ``ILIT_OWNER_EMAILS``;
- a service token (it carries ``common_name`` and no email): ``claude`` (read only, see ``site_view``) only if the
  client id is in ``ILIT_CLAUDE_TOKEN_IDS``;
- anything else is refused. Every refusal answers 404, so the route looks absent to anyone not signed in.

Settings (all on the P5, none in the repo): ``ILIT_ACCESS_TEAM_DOMAIN`` (for example ``yourteam.cloudflareaccess.com``),
``ILIT_ACCESS_AUD``, ``ILIT_OWNER_EMAILS`` (comma separated), ``ILIT_CLAUDE_TOKEN_IDS`` (comma separated), plus
``ILIT_VIEW_SECRET``. With any of the first two missing, or with ``ILIT_DEMO_VIEW`` off, ``/dev`` answers 404.
"""

from __future__ import annotations

import logging
import os
import time

import jwt
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .site_view import VIEW_COOKIE, demo_view_on, make_view_cookie

logger = logging.getLogger(__name__)
router = APIRouter()

_KEYS_TTL = 3600
_REFETCH_FLOOR = 60          # an unknown key id never causes more than one fetch a minute
_keys_cache: dict[str, tuple[float, float, dict]] = {}   # domain -> (expires, fetched_at, {kid: key})


def _csv(name: str) -> set[str]:
    return {item.strip().lower() for item in os.getenv(name, "").split(",") if item.strip()}


def _team_domain() -> str:
    domain = os.getenv("ILIT_ACCESS_TEAM_DOMAIN", "").strip().lower()
    return domain.removeprefix("https://").strip("/")


def _fetch_keys(domain: str) -> dict:
    """Cloudflare's signing keys for the team, as {kid: public key}. Cached for an hour."""
    import httpx

    hit = _keys_cache.get(domain)
    if hit and hit[0] > time.time():
        return hit[2]
    response = httpx.get(f"https://{domain}/cdn-cgi/access/certs", timeout=5.0)
    response.raise_for_status()
    keys = {}
    for jwk in response.json().get("keys", []):
        if jwk.get("kty") == "RSA" and jwk.get("kid"):
            keys[jwk["kid"]] = jwt.algorithms.RSAAlgorithm.from_jwk(jwk)
    if not keys:
        raise ValueError("no signing keys published")
    now = time.time()
    _keys_cache[domain] = (now + _KEYS_TTL, now, keys)
    return keys


def _may_refetch(domain: str) -> bool:
    hit = _keys_cache.get(domain)
    return hit is None or time.time() - hit[1] >= _REFETCH_FLOOR


def verified_claims(token: str | None) -> dict | None:
    """The token's claims if it is a genuine, current token for this Access application; otherwise None."""
    domain, aud = _team_domain(), os.getenv("ILIT_ACCESS_AUD", "").strip()
    if not token or not domain or not aud:
        return None
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        key = _fetch_keys(domain).get(kid)
        if key is None and _may_refetch(domain):
            _keys_cache.pop(domain, None)           # keys may have rotated: one fresh fetch, then give up
            key = _fetch_keys(domain).get(kid)
        if key is None:
            return None
        return jwt.decode(
            token,
            key=key,
            algorithms=["RS256"],
            audience=aud,
            issuer=f"https://{domain}",
            options={"require": ["exp", "iat", "iss", "aud"]},
        )
    except Exception:  # noqa: BLE001 - any failure means "not signed in"; never reveal why
        logger.info("dev login: token refused")
        return None


def role_for(claims: dict) -> str | None:
    email = str(claims.get("email") or "").strip().lower()
    if email:
        return "owner" if email in _csv("ILIT_OWNER_EMAILS") else None
    client_id = str(claims.get("common_name") or "").strip().lower()
    if client_id and client_id in _csv("ILIT_CLAUDE_TOKEN_IDS"):
        return "claude"
    return None


def _not_found() -> JSONResponse:
    return JSONResponse({"detail": "Not Found"}, status_code=404)


@router.get("/dev", include_in_schema=False)
def dev_login(request: Request):
    if not demo_view_on():
        return _not_found()
    claims = verified_claims(request.headers.get("cf-access-jwt-assertion"))
    role = role_for(claims) if claims else None
    if role is None:
        return _not_found()
    try:
        cookie = make_view_cookie(role)
    except ValueError:                                   # no usable ILIT_VIEW_SECRET: fail closed
        return _not_found()
    response = RedirectResponse(url="/data-explorer", status_code=303)
    response.set_cookie(VIEW_COOKIE, cookie, max_age=12 * 3600, httponly=True, secure=True, samesite="lax", path="/")
    response.headers["Cache-Control"] = "private, no-store"
    return response


@router.get("/dev/logout", include_in_schema=False)
def dev_logout():
    response = RedirectResponse(url="/data-explorer", status_code=303)
    response.delete_cookie(VIEW_COOKIE, path="/")
    response.headers["Cache-Control"] = "private, no-store"
    return response
