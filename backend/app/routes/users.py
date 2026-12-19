"""Administrator-only HTTP endpoints for managing ResolveDesk user accounts."""

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from backend.app.core.dependencies import require_roles
from backend.app.schemas.user import UserCreate, UserRead, UserUpdate
from backend.app.services import user_service


class AccountRoute(APIRoute):
    """Avoid reflecting submitted passwords or arbitrary input in validation errors."""

    def get_route_handler(self):
        """Wrap FastAPI validation with a minimal, non-secret error response."""
        handler = super().get_route_handler()

        async def safe_handler(request):
            try:
                return await handler(request)
            except RequestValidationError:
                return JSONResponse(
                    status_code=422,
                    content={"detail": "Invalid account data; check the required fields and allowed values"},
                    headers={"Cache-Control": "no-store"},
                )
        return safe_handler


admin_required = require_roles("admin")
router = APIRouter(prefix="/api/users", tags=["Users"], route_class=AccountRoute)


@router.get("", response_model=list[UserRead])
def list_users(response: Response, admin: dict = Depends(admin_required)):
    """List all accounts, including inactive accounts."""
    response.headers["Cache-Control"] = "no-store"
    return user_service.list_users()


# Register the literal route before the dynamic user-ID route.
@router.get("/technicians", response_model=list[UserRead])
def list_technicians(response: Response, admin: dict = Depends(admin_required)):
    """List active technician accounts for future assignment controls."""
    response.headers["Cache-Control"] = "no-store"
    return user_service.list_users(technicians_only=True)


@router.post("", response_model=UserRead, status_code=201)
def create_user(data: UserCreate, response: Response, request: Request, admin: dict = Depends(admin_required)):
    """Create a user with an Argon2id password hash."""
    response.headers["Cache-Control"] = "no-store"
    return user_service.create_user(data, admin["id"], request.client.host if request.client else None)


@router.get("/{user_id}", response_model=UserRead)
def get_user(user_id: int, response: Response, admin: dict = Depends(admin_required)):
    """Retrieve one account without exposing credentials."""
    response.headers["Cache-Control"] = "no-store"
    return user_service.get_user(user_id)


@router.patch("/{user_id}", response_model=UserRead)
def update_user(user_id: int, data: UserUpdate, response: Response, request: Request, admin: dict = Depends(admin_required)):
    """Update identity fields, role or activation status; retain historical tickets."""
    response.headers["Cache-Control"] = "no-store"
    return user_service.update_user(user_id, data, admin["id"], request.client.host if request.client else None)
