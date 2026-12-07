from fastapi import APIRouter, HTTPException, Depends

from backend.app.schemas.ticket import (
    TicketCreate,
    TicketUpdate,
)
from backend.app.services import ticket_service
from backend.app.core.dependencies import require_roles


router = APIRouter(
    prefix="/api/tickets",
    tags=["Tickets"],
    dependencies=[Depends(require_roles("admin"))],
)


@router.get("")
def list_tickets():
    return ticket_service.list_tickets()


@router.post("", status_code=201)
def create_ticket(ticket: TicketCreate):
    return ticket_service.create_ticket(ticket)


@router.patch("/{ticket_id}")
def update_ticket(ticket_id: int, ticket: TicketUpdate):

    result = ticket_service.update_ticket(
        ticket_id, ticket
    )

    if result is None:
        raise HTTPException(404, "Ticket not found")

    return result
