"""Protect browser API mutations and attach baseline response security headers."""

import os
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from backend.app.services import audit_service

# Configure exact public HTTPS origins before deploying behind a load balancer.
DEFAULT_ORIGINS = "http://127.0.0.1:8002,http://localhost:8002"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def trusted_origins() -> set[str]:
    """Read the explicit origin allowlist; never trust a supplied Host header."""
    return {value.strip() for value in os.getenv(
        "RESOLVEDESK_TRUSTED_ORIGINS", DEFAULT_ORIGINS
    ).split(",") if value.strip()}


def trusted_mutation(request: Request) -> bool:
    """Reject cross-origin browser writes, including login and logout.

    Non-browser callers without Origin/Referer must explicitly supply the
    custom header. Cross-origin browser scripts cannot send it without a
    successful CORS preflight; this application does not enable CORS.
    """
    if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
        return False
    origins = trusted_origins()
    origin = request.headers.get("origin")
    if origin is not None:
        return origin in origins
    referer = request.headers.get("referer")
    if referer is not None:
        try:
            parsed = urlsplit(referer)
            return f"{parsed.scheme}://{parsed.netloc}" in origins
        except ValueError:
            return False
    return request.headers.get("x-resolvedesk-request") == "1"


async def security_middleware(request: Request, call_next):
    """Apply CSRF checks and baseline headers to API responses, including errors."""
    is_api = request.url.path.startswith("/api/")
    ip = request.client.host if request.client else None
    if is_api and request.method not in SAFE_METHODS and not trusted_mutation(request):
        response = JSONResponse({"detail": "Untrusted request origin"}, status_code=403)
        # The origin check precedes authentication; never attribute this request
        # to a cookie identity or log the untrusted Origin/Referer headers.
        await run_in_threadpool(
            audit_service.record_rejection, 'csrf_rejected', source_ip=ip,
            method=request.method, route='/api/*', status_code=403,
            detail='Untrusted mutation origin rejected',
        )
    else:
        response = await call_next(request)
        if is_api:
            route = getattr(request.scope.get('route'), 'path', None)
            actor = getattr(request.state, 'audit_actor', None)
            status = response.status_code
            if request.url.path == '/api/auth/login' and status == 422:
                await run_in_threadpool(
                    audit_service.record_rejection, 'login_failed',
                    source_ip=ip, method='POST', route='/api/auth/login',
                    status_code=422, detail='Invalid login data',
                )
            elif request.url.path != '/api/auth/login' and (
                status in (401, 403) or
                (status == 404 and actor is not None and route in audit_service.AUDIT_ROUTES)
            ):
                # A 404 on a protected resource deliberately means missing OR
                # inaccessible; do not assert an attacker or actual resource.
                await run_in_threadpool(
                    audit_service.record_rejection, 'access_denied', actor=actor,
                    source_ip=ip, method=request.method, route=route or '/api/*',
                    status_code=status,
                    detail={401: 'Authentication required', 403: 'Permission denied',
                            404: 'Resource missing or access unavailable'}[status],
                )

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if is_api:
        response.headers["Cache-Control"] = "no-store"
    return response
