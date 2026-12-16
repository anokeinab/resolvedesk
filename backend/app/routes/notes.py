"""Expose private notes to administrators and assigned technicians only."""

from fastapi import APIRouter, Depends, Query
from backend.app.core.dependencies import require_roles
from backend.app.schemas.note import NoteCreate, NoteResponse
from backend.app.services import note_service

router = APIRouter(prefix='/api/tickets', tags=['Internal notes'])


@router.get('/{ticket_id}/notes', response_model=list[NoteResponse])
def list_notes(ticket_id: int, after_id: int = Query(0, ge=0),
                  limit: int = Query(100, ge=1, le=100),
                  user: dict = Depends(require_roles("admin", "technician"))):
    """Read a page of private notes, using the last ID as the next page cursor."""
    return note_service.list_notes(ticket_id, user, after_id, limit)


@router.post('/{ticket_id}/notes', status_code=201, response_model=NoteResponse)
def create_note(ticket_id: int, data: NoteCreate,
                   user: dict = Depends(require_roles("admin", "technician"))):
    """Append a private note after verifying assignment."""
    return note_service.create_note(ticket_id, data, user)
