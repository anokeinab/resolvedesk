"""Regression test for compatibility with the original ticket-only SQLite schema."""

import sqlite3
from fastapi.testclient import TestClient
from backend.app.core import config
from backend.app.main import app


def test_legacy_database_preserved(tmp_path, monkeypatch, login_as_admin):
    """Start with a legacy record, initialize new tables and verify existing and new tickets."""
    # Original v1.0 schema and existing record; no migration needed.
    old_db = tmp_path / "resolvedesk.db"
    with sqlite3.connect(old_db) as conn:
        conn.execute("""CREATE TABLE tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            requester TEXT NOT NULL, category TEXT NOT NULL, priority TEXT NOT NULL,
            description TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Open',
            assignee TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        conn.execute(
            "INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                3,
                "Printer offline",
                "Demo User",
                "Hardware",
                "Low",
                "Printer not responding",
                "Resolved",
                "Technician 2",
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
            ),
        )
    # Startup must add users/sessions without destroying legacy tickets.
    monkeypatch.setattr(config, "DB", old_db)
    with TestClient(app, headers={"Origin": "http://127.0.0.1:8002"}) as client:
        login_as_admin(client)
        records = client.get("/api/tickets").json()
        assert len(records) == 1
        assert records[0]["id"] == 3
        assert records[0]["status"] == "Resolved"
        assert records[0]["assignee"] == "Technician 2"
        new = client.post(
            "/api/tickets",
            json={
                "title": "Network down",
                "requester": "Demo User",
                "category": "Network",
                "priority": "High",
                "description": "Network is not responding",
            },
        )
        assert new.status_code == 201
        assert new.json()["id"] == 4
