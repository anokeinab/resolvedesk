"""Define the read-only representation of automatic ticket activity."""

from typing import Literal
from pydantic import BaseModel

ActivityType = Literal[
    'created', 'status_changed', 'priority_changed', 'category_changed',
    'assignee_changed', 'requester_changed'
]


class ActivityResponse(BaseModel):
    """Expose event snapshots, never private note text, credentials or emails."""

    id: int
    ticket_id: int
    actor_id: int
    actor_name: str
    actor_role: Literal['admin', 'technician', 'employee']
    event_type: ActivityType
    old_value: str | None
    new_value: str | None
    # Account IDs distinguish assignments to different users with identical names.
    old_user_id: int | None
    new_user_id: int | None
    created_at: str
