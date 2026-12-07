"""Define allowed ticket categories, priorities and statuses and validate ticket API input."""

from typing import Literal
from pydantic import BaseModel, Field, field_validator

# Literal types constrain API values to the same choices offered in the UI.
Category = Literal['Hardware','Software','Network','Access','Cloud','Other']
Priority = Literal['Low','Medium','High','Urgent']
Status = Literal['Open','In progress','Resolved']

class TicketCreate(BaseModel):
    """Required fields for a new support request, with a default medium priority."""
    title: str = Field(min_length=3, max_length=120)
    requester: str = Field(min_length=2, max_length=100)
    category: Category
    priority: Priority = 'Medium'
    description: str = Field(min_length=5, max_length=3000)
    # Normalize before length validation so whitespace-only titles are rejected.
    @field_validator('title','requester','description',mode='before')
    @classmethod
    def strip(cls, value):
        """Trim surrounding whitespace before Pydantic validates the field."""
        return value.strip() if isinstance(value,str) else value

class TicketUpdate(BaseModel):
    """Mutable ticket fields accepted by the update endpoint."""
    status: Status
    priority: Priority
    assignee: str = Field(default='', max_length=100)
    @field_validator('assignee',mode='before')
    @classmethod
    def strip(cls, value):
        """Trim surrounding whitespace before Pydantic validates the field."""
        return value.strip() if isinstance(value,str) else value
