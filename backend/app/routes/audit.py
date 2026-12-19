"""Administrator-only, read-only security audit endpoint."""

from fastapi import APIRouter, Depends, Query
from backend.app.core.dependencies import require_roles
from backend.app.schemas.audit import AuditResponse, AuditType
from backend.app.services import audit_service

router = APIRouter(prefix='/api/audit-logs', tags=['Security audit'])
admin_required = require_roles('admin')


@router.get('', response_model=list[AuditResponse])
def list_audit_logs(before_id: int | None = Query(None, gt=0),
                    limit: int = Query(100, ge=1, le=100),
                    event_type: AuditType | None = None,
                    user: dict = Depends(admin_required)):
    """Return a newest-first page; use its last ID as the next before_id."""
    return audit_service.list_events(user, before_id, limit, event_type)
