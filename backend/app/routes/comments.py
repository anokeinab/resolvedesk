"""Expose public ticket conversations to authorized participants only."""

from fastapi import APIRouter, Depends, Query
from backend.app.core.dependencies import get_current_user
from backend.app.schemas.comment import CommentCreate, CommentResponse
from backend.app.services import comment_service

router = APIRouter(prefix='/api/tickets', tags=['Ticket conversations'])


@router.get('/{ticket_id}/comments', response_model=list[CommentResponse])
def list_comments(ticket_id: int, after_id: int = Query(0, ge=0),
                  limit: int = Query(100, ge=1, le=100),
                  user: dict = Depends(get_current_user)):
    """Read a page of messages, using the last ID as the next page cursor."""
    return comment_service.list_comments(ticket_id, user, after_id, limit)


@router.post('/{ticket_id}/comments', status_code=201, response_model=CommentResponse)
def create_comment(ticket_id: int, data: CommentCreate,
                   user: dict = Depends(get_current_user)):
    """Append a message to a ticket the authenticated account can access."""
    return comment_service.create_comment(ticket_id, data, user)
