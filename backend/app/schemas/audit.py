"""Safe administrator-facing representation of security audit records."""

from typing import Literal
from pydantic import BaseModel

AuditType = Literal[
    'login_succeeded', 'login_failed', 'login_throttled',
    'logout', 'session_rotated', 'sessions_revoked',
    'user_created', 'user_updated', 'role_changed',
    'account_deactivated', 'account_reactivated',
    'access_denied', 'csrf_rejected',
]


class AuditResponse(BaseModel):
    """Return structured security metadata; never return credentials or request bodies."""

    id: int
    event_type: AuditType
    outcome: Literal['success', 'denied']
    actor_id: int | None
    actor_role: Literal['admin', 'technician', 'employee'] | None
    target_user_id: int | None
    source_ip: str | None
    method: str
    route: str
    status_code: int
    detail: str
    created_at: str
