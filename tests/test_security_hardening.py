"""Exercise the security middleware and persisted login throttles with isolated databases."""

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.core import config
from backend.app.core.security import hash_password
from backend.app.database.connection import db
from backend.app.services import login_throttle

PASSWORD = "ResolveDeskTestPassword123!"
ORIGIN = "http://127.0.0.1:8002"
HEADER = {"X-ResolveDesk-Request": "1"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Use an isolated database and deterministic local origin configuration."""
    monkeypatch.setattr(config, "DB", tmp_path / "hardening.db")
    monkeypatch.setenv("RESOLVEDESK_TRUSTED_ORIGINS", ORIGIN)
    with TestClient(app) as c:
        with db() as conn:
            conn.execute("""INSERT INTO users (username, full_name, email, password_hash, role)
                VALUES (?, ?, ?, ?, ?)""", ("admin", "Test Admin", "admin@example.com", hash_password(PASSWORD), "admin"))
        yield c


def login(client, password=PASSWORD, username="admin", headers=HEADER):
    """Submit credentials via the same public endpoint as the frontend."""
    return client.post("/api/auth/login", json={"username": username, "password": password}, headers=headers)


def test_account_ip_throttle_and_expiry(client, monkeypatch):
    """Block repeated login attempts before hashing; allow retry after the window."""
    monkeypatch.setattr(login_throttle, "ACCOUNT_IP_LIMIT", 3)
    for username in ("admin", "ADMIN", " admin "):
        assert login(client, "wrong", username).status_code == 401
    blocked = login(client)
    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["Retry-After"]) <= login_throttle.WINDOW_SECONDS
    with db() as conn:
        conn.execute("UPDATE login_attempts SET expires_at = 0")
    assert login(client).status_code == 200


def test_ip_throttle_across_accounts(client, monkeypatch):
    """Different usernames do not bypass the aggregate IP budget."""
    monkeypatch.setattr(login_throttle, "IP_LIMIT", 3)
    for username in ("one", "two", "three"):
        assert login(client, "wrong", username).status_code == 401
    assert login(client).status_code == 429


def test_throttle_persists_after_startup(client, monkeypatch):
    """Reinitializing the application must not erase the existing counters."""
    monkeypatch.setattr(login_throttle, "ACCOUNT_IP_LIMIT", 1)
    assert login(client, "wrong").status_code == 401
    with TestClient(app) as second:
        assert login(second).status_code == 429


@pytest.mark.parametrize("headers", [
    {}, {"Origin": "https://evil.example"}, {"Origin": "null"},
    {"Origin": ORIGIN + ".evil.example", **HEADER},
    {"Sec-Fetch-Site": "cross-site", **HEADER},
    {"Referer": "https://evil.example/path", **HEADER},
])
def test_reject_untrusted_login(client, headers):
    """Reject missing or hostile provenance even if credentials are correct."""
    assert login(client, headers=headers).status_code == 403
    assert client.get("/api/auth/me").status_code == 401


def test_same_origin_browser_and_api_client(client):
    """Allow same-origin browser requests and explicit non-browser API callers."""
    assert login(client, headers={"Origin": ORIGIN, "Sec-Fetch-Site": "same-origin"}).status_code == 200
    assert client.post("/api/auth/logout", headers={"Referer": ORIGIN + "/"}).status_code == 200
    assert login(client).status_code == 200


def test_cross_origin_mutations(client):
    """Protect ticket and user changes and logout even with a valid session."""
    assert login(client).status_code == 200
    foreign = {"Origin": "https://evil.example", **HEADER}
    for method, path in [("POST", "/api/tickets"), ("PATCH", "/api/tickets/1"), ("POST", "/api/users"), ("PATCH", "/api/users/1"), ("POST", "/api/auth/logout")]:
        assert client.request(method, path, json={}, headers=foreign).status_code == 403
    assert client.get("/api/auth/me").status_code == 200


def test_login_validation_redacts_secret(client):
    """Malformed login fields must not be reflected in the validation response."""
    secret = "SensitiveDummyPassword" * 10
    response = login(client, secret)
    assert response.status_code == 422
    assert secret not in response.text
    assert response.headers["Cache-Control"] == "no-store"


def test_security_headers(client):
    """Verify browser defenses on public pages and API error responses."""
    for response in (client.get("/login"), client.get("/api/auth/me"), client.post("/api/auth/logout")):
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Referrer-Policy"] == "same-origin"
    assert client.get("/api/auth/me").headers["Cache-Control"] == "no-store"
