import base64
import binascii
import hmac
import logging
import os
import threading
import time
from pathlib import Path
from contextlib import asynccontextmanager
from hashlib import sha256

from fastapi import FastAPI, Form, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Match, Mount
from starlette.staticfiles import StaticFiles
from starlette.routing import get_route_path

from . import analytics_service, filter_index, load_shedding, ranked_search, v3_read
from .audit import RequestAuditMiddleware
from .database import SessionLocal, init_db
from .dev_copy import DevCopyGate, is_dev_copy
from .db_limits import register_timeout_handlers
from .degraded_mode import register_degraded_mode
from .judge_feature import is_hidden_judge_path, is_judge_grouping_request, judge_profiles_enabled
from .dev_login import router as dev_login_router
from .pin_login import router as pin_login_router
from . import home_access, member_login
from .bug_report import BugButtonMiddleware, router as bug_report_router
from .cited_case_routes import router as cited_case_router
from .points_routes import router as points_router
from .side_routes import router as side_router
from .usage_log import UsageLogMiddleware, router as usage_log_router
from .site_view import SiteViewMiddleware
from .health import liveness, readiness
from .request_guard import RequestGuard, static_path_ok
from .request_context import (
    RequestContextMiddleware,
    get_version_info,
)
from .overruling_risk_routes import router as overruling_risk_router
from .routes import router
from .workbench import router as workbench_router
from .shared_library import router as shared_library_router
from .security_headers import SecurityHeadersMiddleware
from .tour_cache import TourCacheMiddleware


def _prepare() -> None:
    """The slow first reads, done once at the start instead of by the first visitor. The site answers meanwhile."""
    try:
        ranked_search.warm()
        if v3_read.enabled():
            with SessionLocal() as db:
                filter_index.warm(db)
                analytics_service.tag_vocabulary(db)
                analytics_service.fetch_about_stats(db)
                analytics_service.fetch_about_library(db)
    except Exception:
        logging.getLogger(__name__).warning("the first reads at the start failed; the first visitor waits for them", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not is_dev_copy():   # the dev copy's database login can only read
        init_db()
    threading.Thread(target=_prepare, daemon=True).start()
    home_access.start_refresher()   # keeps the home address file current; idle unless the file asks for it
    yield


app = FastAPI(lifespan=lifespan)

# Fonts and the icon script are served by the site itself, so a visitor's browser contacts no other service.
_SITE_ASSETS = Path(__file__).resolve().parent.parent / "site_assets"


class SafeStaticFiles(StaticFiles):
    """StaticFiles that answers 404 before touching the disk for a path with a backslash, colon or NUL (request_guard)."""

    def get_path(self, scope) -> str:
        if not static_path_ok(get_route_path(scope)):
            raise StarletteHTTPException(status_code=404)
        return super().get_path(scope)


app.mount("/fonts", SafeStaticFiles(directory=_SITE_ASSETS / "fonts"), name="fonts")
app.mount("/vendor", SafeStaticFiles(directory=_SITE_ASSETS / "vendor"), name="vendor")
register_timeout_handlers(app)
load_shedding.register(app)
register_degraded_mode(app)
app.add_middleware(TourCacheMiddleware)   # innermost: inside the access gate, audit and load shedding


ACCESS_COOKIE = "caselibrary_access"


def _private_access_config() -> tuple[str | None, str, int]:
    password = os.getenv("CASELIBRARY_ACCESS_PASSWORD")
    secret = os.getenv("CASELIBRARY_SESSION_SECRET") or os.getenv("SECRET_KEY") or password or ""
    try:
        lifetime = max(300, int(os.getenv("CASELIBRARY_SESSION_SECONDS", "86400")))
    except ValueError:
        lifetime = 86400
    return password, secret, lifetime


def _access_signature(issued_at: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), issued_at.encode("ascii"), sha256).hexdigest()


def _valid_access_cookie(value: str | None, secret: str, lifetime: int) -> bool:
    if not value or "." not in value:
        return False
    issued_at, supplied_signature = value.split(".", 1)
    if (
        not issued_at.isascii()
        or not issued_at.isdigit()
        or len(issued_at) > 20
        or not supplied_signature.isascii()
        or not hmac.compare_digest(supplied_signature, _access_signature(issued_at, secret))
    ):
        return False
    return 0 <= int(time.time()) - int(issued_at) <= lifetime


def _is_localhost_request(request: Request) -> bool:
    hostnames = {
        "localhost",
        "127.0.0.1",
        "0.0.0.0",
        "::1",
    }
    requested_host = (request.url.hostname or "").lower()
    client_host = (request.client.host if request.client else "").lower()
    forwarded_host = (request.headers.get("x-forwarded-host") or "").split(",", 1)[0].strip().lower()
    host_candidates = {requested_host, client_host, forwarded_host}
    return bool(host_candidates & hostnames) or any(host.startswith("localhost") for host in host_candidates if host)


def _login_page(error: str = "") -> HTMLResponse:
    message = f'<p class="error">{error}</p>' if error else ""
    return HTMLResponse(
        content=f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow,noarchive"><title>Private site access</title>
<style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#f1efe8;color:#202522;font-family:system-ui,sans-serif}}main{{width:min(360px,calc(100% - 32px));padding:28px;background:#fffef9;border:1px solid #d8d5ca;border-radius:8px}}h1{{margin:0 0 8px;font-size:22px}}p{{color:#69726d;font-size:13px;line-height:1.5}}label{{display:block;margin:18px 0 6px;font-size:12px;font-weight:700}}input,button{{box-sizing:border-box;width:100%;height:42px;padding:0 12px;border:1px solid #d8d5ca;border-radius:5px;font:inherit}}button{{margin-top:12px;background:#202522;color:white;font-weight:700;cursor:pointer}}.error{{color:#a4412b}}</style></head>
<body><main><h1>Private research site</h1><p>Enter the access password to continue.</p>{message}<form method="post" action="/access/login"><label for="password">Access password</label><input id="password" name="password" type="password" autocomplete="current-password" required autofocus><button type="submit">Continue</button></form></main></body></html>""",
        status_code=401 if error else 200,
    )


@app.middleware("http")
async def reject_nul_in_query(request: Request, call_next):
    """Answer 400 for a NUL byte in the query string; Postgres rejects it and it would be a raw 500."""
    if "\x00" in request.url.query or "%00" in request.url.query:
        return JSONResponse({"detail": "Query parameters must not contain NUL bytes."}, status_code=400)
    return await call_next(request)


@app.middleware("http")
async def hide_judge_profiles(request: Request, call_next):
    """While ILIT_JUDGE_PROFILES is off, the judge profile pages and APIs, and statistics grouped by judge, answer 404."""
    if not judge_profiles_enabled() and (
        is_hidden_judge_path(request.scope["path"]) or is_judge_grouping_request(request.scope["path"], request.url.query)
    ):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return await call_next(request)


@app.middleware("http")
async def private_access_and_noindex(request: Request, call_next):
    password, secret, lifetime = _private_access_config()
    path = request.scope["path"]   # the path actually served; request.url is rebuilt from the Host header
    public_path = path in {
        "/access",
        "/access/login",
        "/health",
        "/health/live",
        "/health/ready",
        "/health/limits",
    }
    matched_route = next(
        (route for route in app.routes if route.matches(request.scope)[0] == Match.FULL),
        None,
    ) if password else None
    static_asset = isinstance(matched_route, Mount) and isinstance(matched_route.app, StaticFiles)
    if password and not public_path and not static_asset and not _valid_access_cookie(
        request.cookies.get(ACCESS_COOKIE), secret, lifetime
    ):
        if "text/html" in request.headers.get("accept", "") and not (
            path == "/api" or path.startswith("/api/")
        ):
            response = RedirectResponse(url="/access", status_code=303)
        else:
            response = JSONResponse({"detail": "Authentication required."}, status_code=401)
    else:
        response = await call_next(request)
    response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    return response


@app.middleware("http")
async def member_login_gate(request: Request, call_next):
    """With ILIT_MEMBER_LOGIN=1, a visitor without a signed-in session gets the sign-in page (HTML) or 401 (everything else)."""
    refusal = member_login.gate(request)
    if refusal is not None:
        refusal.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        return refusal
    return await call_next(request)


# Outside the judge-hiding and access-gate middleware above (it must set the visitor's view first) and inside the
# security headers, audit and request-id middleware below, so a closed route is still logged and carries its headers.
app.add_middleware(UsageLogMiddleware)   # writes the usage record for members who said yes; passes every request through untouched
app.add_middleware(BugButtonMiddleware)   # adds the Report a bug button to every full page; inside the view and header layers
app.add_middleware(SiteViewMiddleware)
app.add_middleware(SecurityHeadersMiddleware)  # decides itself: on with CASELIBRARY_SECURITY_HEADERS=1 or in the demo view
app.add_middleware(RequestAuditMiddleware)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(DevCopyGate)   # does nothing unless ILIT_DEV_COPY=1 (backend/dev_copy.py)
app.add_middleware(RequestGuard)  # outermost: refuses a malformed Host header or path and oversized bodies (backend/request_guard.py)


app.include_router(router)
from .browser_live import router as browser_live_router
app.include_router(browser_live_router)
app.include_router(overruling_risk_router)
app.include_router(workbench_router)
app.include_router(shared_library_router)
app.include_router(dev_login_router)
app.include_router(pin_login_router)
app.include_router(member_login.router)
app.include_router(bug_report_router)
app.include_router(cited_case_router)
app.include_router(points_router)
app.include_router(side_router)
app.include_router(usage_log_router)


@app.get("/")
def root():
    return RedirectResponse(url="/data-explorer", status_code=307)


@app.get("/welcome", include_in_schema=False)
def welcome_page_moved() -> RedirectResponse:
    # The old Demo / Admin chooser is gone; old bookmarks open the site.
    return RedirectResponse(url="/data-explorer", status_code=307)


@app.get("/health")
def health():
    return {"message": "AI CaseLibrary backend is running"}


@app.get("/health/live")
def health_live():
    return liveness()


@app.get(
    "/health/ready",
    responses={503: {"description": "A required dependency is unavailable"}},
)
def health_ready():
    document, is_ready = readiness()
    # Add safe version information to readiness response
    version_info = get_version_info()
    document["version"] = version_info
    return JSONResponse(document, status_code=200 if is_ready else 503)


@app.get("/api/version", response_model=dict[str, str | int])
def api_version() -> dict[str, str | int]:
    """Return safe application version information.

    The response contains only a sanitized commit, process start time, and
    interpreter version.
    """
    return get_version_info()


@app.exception_handler(Exception)
async def unhandled_exception_with_request_id(request: Request, _exc: Exception):
    """Preserve request correlation on the framework's generic 500 response."""
    request_id = getattr(request.state, "request_id", None)
    headers = {"X-Request-ID": request_id} if request_id else {}
    return Response(
        content="Internal Server Error",
        status_code=500,
        media_type="text/plain",
        headers=headers,
    )


_NOT_FOUND_HTML = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width,initial-scale=1">'
    '<meta name="robots" content="noindex,nofollow">'
    '<link rel="icon" href="/favicon.ico" type="image/svg+xml"><title>Page not found | iLIT</title>'
    '<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;'
    'background:#f6f4ef;color:#1d2b2a;font:16px/1.5 system-ui,sans-serif}main{max-width:420px;padding:24px}'
    'h1{font-size:28px;margin:0 0 8px}a{color:#0f766e;font-weight:600}</style></head>'
    '<body><main><h1>Page not found</h1><p>That page does not exist or has moved.</p>'
    '<p><a href="/">Go to the iLIT home page</a></p></main></body></html>'
)

_FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#0f766e"/>'
    '<text x="16" y="23" text-anchor="middle" font-family="Georgia,serif" font-size="20" font-weight="700" fill="#fff">i</text></svg>'
)


@app.exception_handler(StarletteHTTPException)
async def http_exception_with_html_404(request: Request, exc: StarletteHTTPException):
    """Browsers get a small HTML 404 page; API and JSON clients keep the JSON body."""
    if exc.status_code == 404 and request.method in ("GET", "HEAD"):
        accept = request.headers.get("accept", "")
        if "text/html" in accept:
            return HTMLResponse(_NOT_FOUND_HTML, status_code=404, headers=dict(exc.headers or {}))
    return await http_exception_handler(request, exc)


@app.get("/favicon.ico", response_class=Response, include_in_schema=False)
def favicon() -> Response:
    return Response(content=_FAVICON_SVG, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/robots.txt", response_class=Response, include_in_schema=False)
def robots() -> Response:
    return Response(content="User-agent: *\nDisallow: /\n", media_type="text/plain", headers={"X-Robots-Tag": "noindex, nofollow, noarchive"})


@app.get("/access", response_class=HTMLResponse, include_in_schema=False)
def access_page() -> HTMLResponse:
    password, _, _ = _private_access_config()
    if not password:
        return HTMLResponse("Private access is not configured.", status_code=503)
    return _login_page()


@app.post("/access/login", response_class=HTMLResponse, include_in_schema=False)
def access_login(request: Request, password: str = Form(...)) -> Response:
    configured_password, secret, lifetime = _private_access_config()
    if not configured_password or not hmac.compare_digest(
        password.encode("utf-8"), configured_password.encode("utf-8")
    ):
        return _login_page("That password was not accepted.")
    issued_at = str(int(time.time()))
    response = RedirectResponse(url="/data-explorer", status_code=303)
    response.set_cookie(
        ACCESS_COOKIE,
        f"{issued_at}.{_access_signature(issued_at, secret)}",
        max_age=lifetime,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    return response


@app.post("/access/logout", include_in_schema=False)
def access_logout(request: Request) -> Response:
    password, _, _ = _private_access_config()
    response = RedirectResponse(url="/access" if password else "/data-explorer", status_code=303)
    response.delete_cookie(
        ACCESS_COOKIE,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    return response
