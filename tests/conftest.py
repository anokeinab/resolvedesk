"""Shared pytest fixtures for authenticating against isolated test databases."""

import pytest

from backend.app.database.connection import db
from backend.app.core.security import hash_password


@pytest.fixture
def login_as_admin():
    """Return a helper that seeds a dummy administrator and logs in a test client."""

    def login(client):
        """Create the test account if absent and authenticate this client using its own cookie jar."""

        # Dummy test credentials only; callers must configure a temporary database.
        password = "ResolveDeskTestAdmin123!"

        # Reuse the account if a fresh client logs in against the same test database.
        with db() as conn:
            conn.execute(
                """
                INSERT INTO users (
                    username,
                    full_name,
                    email,
                    password_hash,
                    role
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(username) DO NOTHING
                """,
                (
                    "rbac_test_admin",
                    "Test Administrator",
                    "rbac@example.com",
                    hash_password(password),
                    "admin",
                ),
            )

        response = client.post(
            "/api/auth/login",
            json={
                "username": "rbac_test_admin",
                "password": password,
            },
        )

        assert response.status_code == 200

    return login
