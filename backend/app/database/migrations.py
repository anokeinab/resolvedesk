"""Apply additive SQLite schema migrations while preserving existing ticket records."""

import sqlite3


def migrate_ticket_ownership(conn: sqlite3.Connection) -> None:
    """Add nullable user relationships and indexes to the legacy tickets table.

    The caller must run this migration within a write transaction after creating
    the users and tickets tables. Repeated application startups are safe.
    """
    columns = {row[1] for row in conn.execute("PRAGMA table_info(tickets)")}

    # Old tickets contain display names, not verified user identities. Leave
    # their new IDs NULL instead of guessing ownership from those names.
    if "requester_id" not in columns:
        conn.execute("""
            ALTER TABLE tickets ADD COLUMN requester_id INTEGER
            REFERENCES users(id) ON DELETE RESTRICT
        """)

    if "assignee_id" not in columns:
        conn.execute("""
            ALTER TABLE tickets ADD COLUMN assignee_id INTEGER
            REFERENCES users(id) ON DELETE RESTRICT
        """)

    # These indexes support future ownership-scoped queries and FK checks.
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_tickets_requester_id
        ON tickets(requester_id)
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_tickets_assignee_id
        ON tickets(assignee_id)
    """)
