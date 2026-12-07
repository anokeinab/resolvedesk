"""Define validated login input and public authentication responses."""

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """Credentials accepted by the login endpoint; lengths are bounded."""
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    """Public account fields; intentionally excludes password_hash."""
    id: int
    username: str
    full_name: str
    email: str
    role: str


class AuthResponse(BaseModel):
    """Envelope returned by successful login and current-user requests."""
    user: UserResponse
