"""Reusable FastAPI dependencies for session authentication and role-based authorization."""

from fastapi import Depends, HTTPException, Request

from backend.app.routes.auth import COOKIE_NAME
from backend.app.services.auth_service import get_session_user


def get_current_user(request: Request):
    """Resolve the active user from the session cookie or raise HTTP 401."""
    # Only the server validates the opaque cookie against the session store.
    token = request.cookies.get(COOKIE_NAME)

    user = get_session_user(token) if token else None

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
        )

    # Middleware may use only this verified identity when recording a denial.
    request.state.audit_actor = user
    return user


def require_roles(*allowed_roles: str):
    """Build a dependency that permits only the supplied roles."""

    def check_role(user: dict = Depends(get_current_user)):
        """Reject an authenticated user with an unauthorized role using HTTP 403."""

        # Deny by default when the role is not explicitly allowed.
        if user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="Insufficient permissions",
            )

        return user

    return check_role
