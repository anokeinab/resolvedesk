"""Verify additive ticket ownership migration and referential integrity."""

import sqlite3

import pytest

from backend.app.core import config
from backend.app.database.connection import db, init_db


@pytest.fixture
def legacy_database(tmp_path, monkeypatch):
    """Build an isolated pre-ownership database with an existing ticket."""
    path = tmp_path / "legacy.db"
    monkeypatch.setattr(config, "DB", path)
    with sqlite3.connect(path) as conn:
        conn.execute("""CREATE TABLE tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL, requester TEXT NOT NULL,
            category TEXT NOT NULL, priority TEXT NOT NULL,
            description TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Open',
            assignee TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        conn.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?)", (
            3, "Printer offline", "Legacy requester", "Hardware", "Low",
            "Printer not responding", "Resolved", "Technician 2",
            "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00",
        ))
        original = conn.execute("SELECT * FROM tickets").fetchone()
    return original


def test_ownership_migration_preserves_legacy_data(legacy_database):
    """Keep all original fields and leave unverified ownership unassigned."""
    init_db()
    with db() as conn:
        row = conn.execute("SELECT * FROM tickets WHERE id = 3").fetchone()
        assert tuple(row) == (*legacy_database, None, None)
        references = {(r[3], r[2], r[4], r[6]) for r in
                      conn.execute("PRAGMA foreign_key_list(tickets)")}
        assert ("requester_id", "users", "id", "RESTRICT") in references
        assert ("assignee_id", "users", "id", "RESTRICT") in references
        indexes = {r[1] for r in conn.execute("PRAGMA index_list(tickets)")}
        assert {"idx_tickets_requester_id", "idx_tickets_assignee_id"} <= indexes
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()


def test_ownership_migration_is_idempotent(tmp_path, monkeypatch):
    """A new database and repeated startups must have the same ownership schema."""
    monkeypatch.setattr(config, "DB", tmp_path / "fresh.db")
    init_db()
    init_db()
    with db() as conn:
        columns = [r[1] for r in conn.execute("PRAGMA table_info(tickets)")]
        assert columns.count("requester_id") == 1
        assert columns.count("assignee_id") == 1
        assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0


def test_ownership_foreign_keys(legacy_database):
    """Accept valid user IDs, reject missing IDs and retain existing links."""
    init_db()
    with db() as conn:
        # Dummy hashes are sufficient here; no authentication is exercised.
        for username, role in [("requester", "employee"), ("tech", "technician")]:
            conn.execute("""INSERT INTO users
                (username, full_name, email, password_hash, role)
                VALUES (?, ?, ?, ?, ?)""",
                (username, username, username + "@example.com", "unused-test-hash", role))
        conn.execute("UPDATE tickets SET requester_id = 1, assignee_id = 2 WHERE id = 3")
        conn.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)", ("test-token-hash", 1, 1, 9999999999))

    init_db()
    with db() as conn:
        assert tuple(conn.execute("SELECT requester_id, assignee_id FROM tickets WHERE id = 3").fetchone()) == (1, 2)
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        for column in ("requester_id", "assignee_id"):
            # Column names are fixed test constants, never request input.
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(f"UPDATE tickets SET {column} = ? WHERE id = 3", (999,))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM users WHERE id = 1")
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
