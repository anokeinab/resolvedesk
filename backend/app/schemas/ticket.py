"""Validate ticket data; user IDs are optional inputs for administrators only."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Category = Literal['Unclassified', 'Hardware', 'Software', 'Network', 'Access', 'Cloud', 'Other']
Priority = Literal['Pending triage', 'Low', 'Medium', 'High', 'Urgent']
Status = Literal['Open', 'In progress', 'Resolved']


class TicketCreate(BaseModel):
    """Create a ticket; the service derives its owner from the signed-in account."""

    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=3, max_length=120)
    # Retained for compatibility with the old form, not used as proof of identity.
    requester: str | None = Field(default=None, max_length=100)
    requester_id: int | None = Field(default=None, gt=0, strict=True)
    # Unreviewed requests carry neutral values until an administrator triages them.
    category: Category = 'Unclassified'
    priority: Priority = 'Pending triage'
    description: str = Field(min_length=5, max_length=3000)

    @field_validator('title', 'requester', 'description', mode='before')
    @classmethod
    def strip(cls, value):
        """Trim text before applying field length limits."""
        return value.strip() if isinstance(value, str) else value


class TicketUpdate(BaseModel):
    """Accept partial updates; the service enforces role-specific field permissions."""

    model_config = ConfigDict(extra='forbid')
    status: Status | None = None
    category: Category | None = None
    priority: Priority | None = None
    assignee: str | None = Field(default=None, max_length=100)
    assignee_id: int | None = Field(default=None, gt=0, strict=True)
    requester_id: int | None = Field(default=None, gt=0, strict=True)

    @field_validator('assignee', mode='before')
    @classmethod
    def strip(cls, value):
        """Normalize the legacy display-only assignee field."""
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode='after')
    def validate_patch(self):
        """Reject empty updates; only assignee_id may explicitly be cleared."""
        if not self.model_fields_set:
            raise ValueError('Provide at least one field')
        if any(getattr(self, key) is None for key in self.model_fields_set - {'assignee_id'}):
            raise ValueError('Only assignee_id may be null')
        return self
