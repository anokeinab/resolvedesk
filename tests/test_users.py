"""Integration tests for administrator account management in temporary SQLite databases."""

import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.core import config
from backend.app.core.security import verify_password
from backend.app.database.connection import db

PASSWORD = "ResolveDeskDummyPassword123!"


@pytest.fixture
def client(tmp_path, monkeypatch, login_as_admin):
    """Use the existing administrator fixture, never the real database."""
    monkeypatch.setattr(config, "DB", tmp_path / "users.db")
    with TestClient(app, headers={"Origin": "http://127.0.0.1:8002"}) as c:
        login_as_admin(c)
        yield c


def payload(username="tech1", role="technician"):
    """Build dummy account data with unique identities for each test."""
    return dict(username=username, full_name="Test User", email=f"{username}@example.com", password=PASSWORD, role=role)


def create(client, username="tech1", role="technician"):
    """Create an account and return its safe representation."""
    response = client.post("/api/users", json=payload(username, role))
    assert response.status_code == 201, response.text
    return response.json()


def test_create_list_and_get(client):
    """Verify account creation, password hashing and response field allowlisting."""
    user = create(client)
    assert user["role"] == "technician" and user["is_active"] is True
    assert "password" not in user and "password_hash" not in user
    assert client.get(f"/api/users/{user['id']}").json() == user
    assert user in client.get("/api/users").json()
    with db() as conn:
        digest = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()[0]
    assert digest.startswith("$argon2id$") and verify_password(PASSWORD, digest)


def test_duplicate_accounts(client):
    """Reject case-insensitive duplicate usernames and emails."""
    create(client)
    assert client.post("/api/users", json=payload("TECH1")).status_code == 409
    data = payload("other")
    data["email"] = "TECH1@example.com"
    assert client.post("/api/users", json=data).status_code == 409


def test_validation(client):
    """Reject unsafe or invalid input without reflecting submitted passwords."""
    secret = "short-secret"
    response = client.post("/api/users", json={**payload(), "password": secret})
    assert response.status_code == 422 and secret not in response.text
    assert client.post("/api/users", json={**payload(), "role": "owner"}).status_code == 422
    assert client.post("/api/users", json={**payload(), "password_hash": "fake"}).status_code == 422
    user = create(client)
    path = f"/api/users/{user['id']}"
    for invalid in ({}, {"role": None}, {"is_active": "false"}, {"password": PASSWORD}):
        assert client.patch(path, json=invalid).status_code == 422


def test_update_and_technicians(client):
    """Filter inactive users and retain the stable ID on updates."""
    tech = create(client)
    create(client, "employee1", "employee")
    assert client.get("/api/users/technicians").json() == [tech]
    updated = client.patch(f"/api/users/{tech['id']}", json={"full_name": "Updated Name", "is_active": False})
    assert updated.status_code == 200 and updated.json()["id"] == tech["id"]
    assert updated.json()["full_name"] == "Updated Name"
    assert client.get("/api/users/technicians").json() == []
    assert client.get("/api/users/999999").status_code == 404
    assert client.patch("/api/users/999999", json={"full_name": "Missing"}).status_code == 404


def test_prevent_admin_lockout(client):
    """An administrator cannot demote or deactivate their own account."""
    admin = client.get("/api/auth/me").json()["user"]
    for change in ({"role": "employee"}, {"is_active": False}):
        assert client.patch(f"/api/users/{admin['id']}", json=change).status_code == 409
    assert client.get("/api/users").status_code == 200


def test_session_revocation(client):
    """Role changes and deactivation revoke tokens; reactivation does not restore them."""
    tech = create(client)
    path = f"/api/users/{tech['id']}"
    with TestClient(app, headers={"Origin": "http://127.0.0.1:8002"}) as other:
        def login():
            return other.post("/api/auth/login", json={"username": "tech1", "password": PASSWORD})
        assert login().status_code == 200
        assert client.patch(path, json={"role": "employee"}).status_code == 200
        assert other.get("/api/auth/me").status_code == 401
        assert login().status_code == 200
        assert client.patch(path, json={"is_active": False}).status_code == 200
        assert other.get("/api/auth/me").status_code == 401
        assert login().status_code == 401
        assert client.patch(path, json={"is_active": True}).status_code == 200
        assert other.get("/api/auth/me").status_code == 401
        assert login().status_code == 200


@pytest.mark.parametrize("role, expected", [(None, 401), ("employee", 403), ("technician", 403)])
def test_user_api_requires_admin(client, role, expected):
    """Reject every user endpoint for anonymous and non-admin requests."""
    if role:
        create(client, "restricted", role)
    with TestClient(app, headers={"Origin": "http://127.0.0.1:8002"}) as other:
        if role:
            assert other.post("/api/auth/login", json={"username": "restricted", "password": PASSWORD}).status_code == 200
        for path in ("/api/users", "/api/users/technicians", "/api/users/1"):
            assert other.get(path).status_code == expected
        assert other.post("/api/users", json=payload("blocked")).status_code == expected
        assert other.patch("/api/users/1", json={"full_name": "Blocked"}).status_code == expected
