"""Expose ticket listing, creation and updates; currently all ticket routes require the administrator role."""

from fastapi import APIRouter, HTTPException, Depends

from backend.app.schemas.ticket import (
    TicketCreate,
    TicketUpdate,
)
from backend.app.services import ticket_service
from backend.app.core.dependencies import require_roles


# The router-level dependency protects all three endpoints; other roles are pending.
router = APIRouter(
    prefix="/api/tickets",
    tags=["Tickets"],
    dependencies=[Depends(require_roles("admin"))],
)


@router.get("")
def list_tickets():
    """Return all support tickets in descending ID order."""
    return ticket_service.list_tickets()


@router.post("", status_code=201)
def create_ticket(ticket: TicketCreate):
    """Validate and create a new support ticket with HTTP 201."""
    return ticket_service.create_ticket(ticket)


@router.patch("/{ticket_id}")
def update_ticket(ticket_id: int, ticket: TicketUpdate):
    """Update ticket details or return HTTP 404 if the ID does not exist."""

    result = ticket_service.update_ticket(
        ticket_id, ticket
    )

    if result is None:
        raise HTTPException(404, "Ticket not found")

    return result
