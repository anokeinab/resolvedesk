"""Expose login, current-user and logout endpoints using server-side sessions and HTTP-only cookies."""

import os

from fastapi import APIRouter, HTTPException, Request, Response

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


router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"],
)

COOKIE_NAME = "resolvedesk_session"
# Local HTTP defaults to an insecure transport cookie; set COOKIE_SECURE=1 under HTTPS.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"


@router.post("/login", response_model=AuthResponse)
def login(data: LoginRequest, request: Request, response: Response):
    """Validate credentials, revoke an existing browser session and issue a new session cookie."""
    user = authenticate_user(data.username, data.password)

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password",
        )

    # Rotate the session on login to avoid retaining an existing token.
    old_token = request.cookies.get(COOKIE_NAME)

    if old_token:
        delete_session(old_token)

    token = create_session(user["id"])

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
        delete_session(token)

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
