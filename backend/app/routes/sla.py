"""SLA API: authorized ticket milestones and administrator-managed policies."""

from fastapi import APIRouter, Depends, Query
from backend.app.core.dependencies import get_current_user, require_roles
from backend.app.schemas.sla import SLAPolicyResponse, SLAPolicyUpdate, SLAPriority, TicketSLAResponse
from backend.app.services import sla_service

router = APIRouter(prefix='/api', tags=['Service level agreements'])
admin_required = require_roles('admin')


@router.get('/sla/policies', response_model=list[SLAPolicyResponse])
def list_policies(user: dict = Depends(admin_required)):
    """Read configured response and resolution targets (in minutes)."""
    return sla_service.list_policies(user)


@router.put('/sla/policies/{priority}', response_model=SLAPolicyResponse)
def update_policy(priority: SLAPriority, data: SLAPolicyUpdate, user: dict = Depends(admin_required)):
    """Replace the two future targets for one priority."""
    return sla_service.update_policy(priority, data, user)


@router.get('/sla/tickets', response_model=list[TicketSLAResponse])
def list_ticket_slas(before_id: int | None = Query(None, gt=0),
                     limit: int = Query(100, ge=1, le=100),
                     user: dict = Depends(get_current_user)):
    """List SLA summaries; use the last ticket ID as before_id for the next page."""
    return sla_service.list_ticket_slas(user, before_id, limit)


@router.get('/tickets/{ticket_id}/sla', response_model=TicketSLAResponse)
def get_ticket_sla(ticket_id: int, user: dict = Depends(get_current_user)):
    """Read SLA status for an accessible ticket without changing its state."""
    return sla_service.get_ticket_sla(ticket_id, user)
