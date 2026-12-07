import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.core import config
from backend.app.core.security import hash_password
from backend.app.database.connection import db, init_db


TEST_PASSWORD = "ResolveDeskTest123!"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        config, "DB", tmp_path / "test_auth.db"
    )

    init_db()

    with db() as conn:
        conn.execute(
            """
            INSERT INTO users (
                username, full_name, email,
                password_hash, role
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "testadmin",
                "Test Administrator",
                "admin@example.com",
                hash_password(TEST_PASSWORD),
                "admin",
            ),
        )

    with TestClient(app) as test_client:
        yield test_client


def test_login_logout(client):
    assert client.get("/api/auth/me").status_code == 401

    response = client.post(
        "/api/auth/login",
        json={
            "username": "testadmin",
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 200
    assert response.json()["user"]["role"] == "admin"
    assert "password_hash" not in response.json()["user"]
    assert "HttpOnly" in response.headers["set-cookie"]

    token = client.cookies.get("resolvedesk_session")

    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # Confirm that a revoked token cannot be reused.
    client.cookies.set("resolvedesk_session", token)
    assert client.get("/api/auth/me").status_code == 401


def test_invalid_credentials(client):
    response = client.post(
        "/api/auth/login",
        json={
            "username": "testadmin",
            "password": "WrongPassword",
        },
    )

    assert response.status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_expired_session(client):
    response = client.post(
        "/api/auth/login",
        json={
            "username": "testadmin",
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 200

    with db() as conn:
        conn.execute("UPDATE sessions SET expires_at = 0")

    assert client.get("/api/auth/me").status_code == 401

def test_dashboard_access(client):
    response = client.get("/", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    assert client.get("/login").status_code == 200

    response = client.post(
        "/api/auth/login",
        json={
            "username": "testadmin",
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 200
    assert client.get("/", follow_redirects=False).status_code == 200

    client.post("/api/auth/logout")

    assert client.get("/", follow_redirects=False).status_code == 303

def test_unauthenticated_ticket_access(client):

    assert client.get("/api/tickets").status_code == 401

    assert client.post(
        "/api/tickets", json={}
    ).status_code == 401

    assert client.patch(
        "/api/tickets/1", json={}
    ).status_code == 401


@pytest.mark.parametrize(
    "role", ["employee", "technician"]
)
def test_non_admin_ticket_access(client, role):

    with db() as conn:
        conn.execute(
            "UPDATE users SET role = ? WHERE username = ?",
            (role, "testadmin"),
        )

    response = client.post(
        "/api/auth/login",
        json={
            "username": "testadmin",
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 200

    assert client.get("/api/tickets").status_code == 403

    assert client.post(
        "/api/tickets", json={}
    ).status_code == 403

    assert client.patch(
        "/api/tickets/1", json={}
    ).status_code == 403
