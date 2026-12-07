from fastapi import Depends, HTTPException, Request

from backend.app.routes.auth import COOKIE_NAME
from backend.app.services.auth_service import get_session_user


def get_current_user(request: Request):
    token = request.cookies.get(COOKIE_NAME)

    user = get_session_user(token) if token else None

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
        )

    return user


def require_roles(*allowed_roles: str):

    def check_role(user: dict = Depends(get_current_user)):

        if user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="Insufficient permissions",
            )

        return user

    return check_role
