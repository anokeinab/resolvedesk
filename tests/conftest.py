import pytest

from backend.app.database.connection import db
from backend.app.core.security import hash_password


@pytest.fixture
def login_as_admin():

    def login(client):

        password = "ResolveDeskTestAdmin123!"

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
