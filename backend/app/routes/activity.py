"""Expose system-generated ticket history as a read-only authenticated API."""

from fastapi import APIRouter, Depends, Query
from backend.app.core.dependencies import get_current_user
from backend.app.schemas.activity import ActivityResponse
from backend.app.services import ticket_service

router = APIRouter(prefix='/api/tickets', tags=['Ticket activity'])


@router.get('/{ticket_id}/activity', response_model=list[ActivityResponse])
def list_activity(ticket_id: int, after_id: int = Query(0, ge=0),
                  limit: int = Query(100, ge=1, le=100),
                  user: dict = Depends(get_current_user)):
    """Return chronological history; pass the last ID to request another page."""
    return ticket_service.list_activity(ticket_id, user, after_id, limit)
