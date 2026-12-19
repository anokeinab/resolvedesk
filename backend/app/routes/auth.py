"""Expose login, current-user and logout endpoints using server-side sessions and HTTP-only cookies."""

import os

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from backend.app.services.login_throttle import reserve_login_attempt
from backend.app.services import audit_service

from backend.app.schemas.auth import (
    LoginRequest,
    AuthResponse,
)
from backend.app.services.auth_service import (
    authenticate_user,
    create_session,
    get_session_user,
    delete_session,
)


class CredentialRoute(APIRoute):
    """Do not reflect submitted credentials in FastAPI validation errors."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def safe_handler(request):
            try:
                return await handler(request)
            except RequestValidationError:
                return JSONResponse(
                    {"detail": "Invalid authentication data"}, status_code=422
                )
        return safe_handler


router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"],
    route_class=CredentialRoute,
)

COOKIE_NAME = "resolvedesk_session"
# Local HTTP defaults to an insecure transport cookie; set COOKIE_SECURE=1 under HTTPS.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"


@router.post("/login", response_model=AuthResponse)
def login(data: LoginRequest, request: Request, response: Response):
    """Validate credentials, revoke an existing browser session and issue a new session cookie."""
    # Use the peer address supplied by the server, not a raw forwarded header.
    ip = request.client.host if request.client else "unknown"
    retry_after = reserve_login_attempt(data.username, ip)
    if retry_after:
        audit_service.record_rejection(
            'login_throttled', attempted_username=data.username,
            source_ip=ip, method='POST', route='/api/auth/login',
            status_code=429, detail='Login rate limit reached',
        )
        raise HTTPException(
            status_code=429,
            detail="Too many sign-in attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    user = authenticate_user(data.username, data.password)

    if user is None:
        audit_service.record_rejection(
            'login_failed', attempted_username=data.username,
            source_ip=ip, method='POST', route='/api/auth/login',
            status_code=401, detail='Invalid credentials or inactive account',
        )
        raise HTTPException(status_code=401, detail="Invalid username or password")

    # Session rotation and successful audit insertion must commit together.
    try:
        token = create_session(user['id'], request.cookies.get(COOKIE_NAME), ip)
    except HTTPException:
        audit_service.record_rejection(
            'login_failed', attempted_username=data.username,
            source_ip=ip, method='POST', route='/api/auth/login',
            status_code=401, detail='Account unavailable during login',
        )
        raise

    # HttpOnly prevents JavaScript from reading the cookie; Strict limits cross-site sends.
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="strict",
        path="/",
    )

    response.headers["Cache-Control"] = "no-store"

    return {"user": user}


@router.get("/me", response_model=AuthResponse)
def me(request: Request, response: Response):
    """Return the authenticated user without exposing password hashes or session tokens."""
    token = request.cookies.get(COOKIE_NAME)

    user = get_session_user(token) if token else None

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
        )

    response.headers["Cache-Control"] = "no-store"

    return {"user": user}


@router.post("/logout")
def logout(request: Request, response: Response):
    """Revoke the current server-side session and remove its browser cookie."""
    token = request.cookies.get(COOKIE_NAME)

    if token:
        delete_session(token, request.client.host if request.client else None)

    # Match the original cookie path and attributes when clearing it.
    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="strict",
    )

    response.headers["Cache-Control"] = "no-store"

    return {"message": "Successfully logged out"}
