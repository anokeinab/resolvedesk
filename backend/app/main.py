"""Compose the FastAPI application, initialize storage on startup, and serve the login page and authenticated workspace."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from backend.app.core.config import FRONTEND_DIR
from backend.app.core.request_security import security_middleware
from backend.app.database.connection import init_db
from backend.app.routes import health, tickets, users, comments, notes, activity, audit, sla
from backend.app.routes.auth import router as auth_router
from fastapi import Request
from fastapi.responses import RedirectResponse
from backend.app.routes.auth import COOKIE_NAME
from backend.app.services.auth_service import get_session_user

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize the database before accepting requests; no shutdown action is required."""
    init_db()
    yield

# Register HTTP endpoints before mounting the shared frontend assets.
app = FastAPI(title='ResolveDesk', version='1.1.0', lifespan=lifespan)
app.middleware("http")(security_middleware)
app.include_router(health.router)
app.include_router(tickets.router)
app.include_router(comments.router)
app.include_router(notes.router)
app.include_router(activity.router)
app.include_router(audit.router)
app.include_router(sla.router)
app.include_router(auth_router)
app.include_router(users.router)
app.mount('/static', StaticFiles(directory=FRONTEND_DIR / 'assets'), name='static')

@app.get("/login", include_in_schema=False)
def login_page():
    """Serve the public sign-in page without allowing browser caching."""
    return FileResponse(
        FRONTEND_DIR / "login.html",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/", include_in_schema=False)
def home(request: Request):
    """Serve the workspace only when the session belongs to an active user."""
    token = request.cookies.get(COOKIE_NAME)

    user = get_session_user(token) if token else None

    # The HTML redirect is for navigation; ticket routes enforce their own RBAC.
    if user is None:
        return RedirectResponse(
            url="/login",
            status_code=303,
            headers={"Cache-Control": "no-store"},
        )

    return FileResponse(
        FRONTEND_DIR / "index.html",
        headers={"Cache-Control": "no-store"},
    )
