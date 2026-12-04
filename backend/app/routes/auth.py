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
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"


@router.post("/login", response_model=AuthResponse)
def login(data: LoginRequest, request: Request, response: Response):
    user = authenticate_user(data.username, data.password)

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password",
        )

    old_token = request.cookies.get(COOKIE_NAME)

    if old_token:
        delete_session(old_token)

    token = create_session(user["id"])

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
    token = request.cookies.get(COOKIE_NAME)

    if token:
        delete_session(token)

    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="strict",
    )

    response.headers["Cache-Control"] = "no-store"

    return {"message": "Successfully logged out"}
