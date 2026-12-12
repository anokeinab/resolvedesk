"""Expose authenticated ticket endpoints with ownership and role checks."""

from fastapi import APIRouter, Depends, Response
from backend.app.schemas.ticket import TicketCreate, TicketUpdate
from backend.app.services import ticket_service
from backend.app.core.dependencies import get_current_user, require_roles

router = APIRouter(prefix='/api/tickets', tags=['Tickets'])
can_update = require_roles('admin', 'technician')


@router.get('')
def list_tickets(response: Response, user: dict = Depends(get_current_user)):
    """List all, owned or assigned tickets according to the signed-in role."""
    response.headers['Cache-Control'] = 'no-store'
    return ticket_service.list_tickets(user)


@router.post('', status_code=201)
def create_ticket(ticket: TicketCreate, response: Response, user: dict = Depends(get_current_user)):
    """Create a support request using verified user identity."""
    response.headers['Cache-Control'] = 'no-store'
    return ticket_service.create_ticket(ticket, user)


@router.patch('/{ticket_id}')
def update_ticket(ticket_id: int, ticket: TicketUpdate, response: Response, user: dict = Depends(can_update)):
    """Apply an administrator update or an assigned technician's status update."""
    response.headers['Cache-Control'] = 'no-store'
    return ticket_service.update_ticket(ticket_id, ticket, user)
