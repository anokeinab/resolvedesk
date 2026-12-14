"""Validate public ticket conversation messages and expose safe author metadata."""

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CommentCreate(BaseModel):
    """Accept message text only; author and timestamp are assigned by the server."""

    model_config = ConfigDict(extra='forbid')
    body: str = Field(min_length=1, max_length=3000, strict=True)

    @field_validator('body', mode='before')
    @classmethod
    def strip(cls, value):
        """Reject messages containing only whitespace after normalization."""
        return value.strip() if isinstance(value, str) else value


class CommentResponse(BaseModel):
    """Return a public message without account credentials or private metadata."""

    id: int
    ticket_id: int
    author_id: int
    author_name: str
    author_role: str
    body: str
    created_at: str
