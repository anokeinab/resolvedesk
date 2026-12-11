"""Integration test for the administrator ticket lifecycle, static assets and database persistence."""

from fastapi.testclient import TestClient
from backend.app import main
from backend.app.core import config


def test_ticket_lifecycle(tmp_path, monkeypatch, login_as_admin):
    """Exercise validation, creation, assignment, resolution and persistence with a fresh client."""
    # Isolate the test from the local database and administrator account.
    monkeypatch.setattr(config, "DB", tmp_path / "test.db")
    payload = {
        "title": "Wi-Fi unavailable",
        "requester": "Demo User",
        "category": "Network",
        "priority": "High",
        "description": "Cannot connect to the office wireless network.",
    }

    with TestClient(main.app, headers={"Origin": "http://127.0.0.1:8002"}) as client:
        # Verify the redirect itself rather than following it to the login page.
        response = client.get("/", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/login"
        login_as_admin(client)
        assert client.get("/", follow_redirects=False).status_code == 200

        # Confirm that each dashboard asset is actually served.
        for path in [
            "/static/js/app.js", "/static/js/api.js",
            "/static/js/utils.js", "/static/css/style.css",
        ]:
            assert client.get(path).status_code == 200

        assert client.get("/health").json() == {"status": "ok"}
        response = client.get("/api/tickets")
        assert response.status_code == 200
        assert response.json() == []

        # Invalid input must be rejected before a record is inserted.
        assert client.post("/api/tickets", json={**payload, "priority": "Invalid"}).status_code == 422
        assert client.post("/api/tickets", json={**payload, "title": "  "}).status_code == 422

        response = client.post("/api/tickets", json=payload)
        assert response.status_code == 201
        ticket = response.json()
        assert ticket["status"] == "Open"

        # Exercise the ticket workflow and verify the status returned by the API.
        for status in ["In progress", "Resolved"]:
            response = client.patch(
                f"/api/tickets/{ticket['id']}",
                json={"status": status, "priority": "High", "assignee": "Technician A"},
            )
            assert response.status_code == 200
            assert response.json()["status"] == status

        assert client.patch(
            "/api/tickets/999", json={"status": "Open", "priority": "Low"}
        ).status_code == 404

    # Close the first client before restarting the application with a fresh one.
    # A new client has its own cookies and must authenticate again.
    with TestClient(main.app, headers={"Origin": "http://127.0.0.1:8002"}) as client:
        login_as_admin(client)
        response = client.get("/api/tickets")
        assert response.status_code == 200
        saved = response.json()
        assert len(saved) == 1
        assert saved[0]["id"] == ticket["id"]
        assert saved[0]["status"] == "Resolved"
        assert saved[0]["assignee"] == "Technician A"
