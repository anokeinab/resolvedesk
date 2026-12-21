"""Validate SLA policy settings and keep read-only milestone responses explicit."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

SLAPriority = Literal['Urgent', 'High', 'Medium', 'Low']
MilestoneStatus = Literal['not_started', 'pending', 'overdue', 'met', 'breached', 'missed']


class SLAPolicyUpdate(BaseModel):
    """Set both targets in minutes; require positive integers and sensible ordering."""

    model_config = ConfigDict(extra='forbid')
    response_minutes: int = Field(strict=True, ge=1, le=525600)
    resolution_minutes: int = Field(strict=True, ge=1, le=525600)

    @model_validator(mode='after')
    def validate_targets(self):
        """The resolution target cannot be shorter than the response target."""
        if self.resolution_minutes < self.response_minutes:
            raise ValueError('Resolution target must be at least the response target')
        return self


class SLAPolicyResponse(BaseModel):
    """An administrator-configured policy, including the most recent edit."""

    priority: SLAPriority
    response_minutes: int
    resolution_minutes: int
    updated_at: str | None
    updated_by: int | None


class TicketSLAResponse(BaseModel):
    """A ticket commitment and its milestones evaluated at the server's current time."""

    ticket_id: int
    ticket_priority: str
    ticket_status: str
    tracking_status: Literal['pending_triage', 'not_tracked', 'tracked']
    policy_priority: SLAPriority | None
    started_at: str | None
    response_minutes: int | None
    resolution_minutes: int | None
    response_due_at: str | None
    resolution_due_at: str | None
    first_response_at: str | None
    resolved_at: str | None
    response_status: MilestoneStatus
    resolution_status: MilestoneStatus
    as_of: str
