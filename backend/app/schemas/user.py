"""Validate administrator-managed accounts and expose only non-secret user fields."""

from typing import Literal
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Role = Literal["admin", "technician", "employee"]


class UserFields(BaseModel):
    """Shared identity fields; reject unexpected fields such as password_hash."""

    model_config = ConfigDict(extra="forbid")

    @field_validator("username", "full_name", "email", mode="before", check_fields=False)
    @classmethod
    def normalize_text(cls, value):
        """Strip identity fields, but never change a password."""
        return value.strip() if isinstance(value, str) else value

    @field_validator("username", check_fields=False)
    @classmethod
    def validate_username(cls, value):
        """Limit usernames to predictable ASCII login identifiers."""
        if value is not None and not re.fullmatch(r"[A-Za-z0-9_.-]+", value):
            raise ValueError("Username may contain letters, digits, dots, underscores and hyphens")
        return value

    @field_validator("email", check_fields=False)
    @classmethod
    def validate_email(cls, value):
        """Check basic email shape without introducing a new dependency."""
        if value is None:
            return value
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Invalid email address")
        return value.lower()


class UserCreate(UserFields):
    """New accounts default to the least privileged role."""

    username: str = Field(min_length=1, max_length=128)
    full_name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=15, max_length=128, repr=False)
    role: Role = "employee"


class UserUpdate(UserFields):
    """Allow partial identity, role and activation updates, but no password changes."""

    username: str | None = Field(default=None, min_length=1, max_length=128)
    full_name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    role: Role | None = None
    is_active: bool | None = Field(default=None, strict=True)

    @model_validator(mode="after")
    def validate_patch(self):
        """Distinguish omitted fields from null values, which the database cannot accept."""
        if not self.model_fields_set or any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("Provide at least one non-null field")
        return self


class UserRead(BaseModel):
    """Public account representation; never include passwords or session tokens."""

    id: int
    username: str
    full_name: str
    email: str
    role: Role
    is_active: bool
    created_at: str
