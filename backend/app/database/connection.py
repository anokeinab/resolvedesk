"""Manage SQLite connections and initialize the ticket, user and session tables without replacing existing records."""

from contextlib import contextmanager
import sqlite3
from backend.app.core import config
from backend.app.database.migrations import migrate_ticket_ownership
from backend.app.database.sla import init_sla


@contextmanager
def db():
    """Yield a row-aware SQLite connection, commit or roll back the transaction, and close it on exit."""
    conn = sqlite3.connect(config.DB)
    # Named columns simplify conversion of rows to dictionaries.
    conn.row_factory = sqlite3.Row
    # SQLite requires foreign-key enforcement to be enabled per connection.
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        # The connection context commits on success and rolls back on error.
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    """Create missing tables and indexes without dropping existing data."""
    with db() as conn:
        # Serialize schema changes and make initialization atomic, including DDL.
        conn.execute("BEGIN IMMEDIATE")

        # Create the base ticket schema; retain legacy display names for compatibility.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                requester TEXT NOT NULL,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Open',
                assignee TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # Case-insensitive unique identities and a restricted set of roles.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'employee'
                    CHECK (role IN (
                        'admin',
                        'technician',
                        'employee'
                    )),
                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Store token digests and link sessions to users; deleting a user cascades.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # Index user IDs for session lookup and foreign-key maintenance.
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_sessions_user_id
            ON sessions(user_id)
        """)

        # Add ownership relationships only after the referenced users table exists.
        migrate_ticket_ownership(conn)

        # Persist login throttles so restarting the server cannot reset counters.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS login_attempts (
                bucket TEXT PRIMARY KEY,
                attempts INTEGER NOT NULL CHECK (attempts > 0),
                expires_at INTEGER NOT NULL
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_login_attempts_expiry
            ON login_attempts(expires_at)
        """)

        # Public messages preserve verified authors and ticket relationships.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ticket_comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE RESTRICT,
                author_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
                author_name TEXT NOT NULL,
                author_role TEXT NOT NULL CHECK (author_role IN ('admin', 'technician', 'employee')),
                body TEXT NOT NULL CHECK (length(trim(body)) BETWEEN 1 AND 3000),
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_ticket_comments_ticket_id
            ON ticket_comments(ticket_id, id)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_ticket_comments_author_id
            ON ticket_comments(author_id)
        """)

        # Private notes use separate storage, never queried by public conversations.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ticket_internal_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE RESTRICT,
                author_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
                author_name TEXT NOT NULL,
                author_role TEXT NOT NULL CHECK (author_role IN ('admin', 'technician')),
                body TEXT NOT NULL CHECK (length(trim(body)) BETWEEN 1 AND 3000),
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_ticket_internal_notes_ticket_id
            ON ticket_internal_notes(ticket_id, id)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_ticket_internal_notes_author_id
            ON ticket_internal_notes(author_id)
        """)

        # Store system-generated ticket events separately from public and private messages.
        # Existing tickets are preserved; history starts when the feature is installed.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ticket_activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE RESTRICT,
                actor_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
                actor_name TEXT NOT NULL,
                actor_role TEXT NOT NULL CHECK (actor_role IN ('admin', 'technician', 'employee')),
                event_type TEXT NOT NULL CHECK (event_type IN (
                    'created', 'status_changed', 'priority_changed', 'category_changed',
                    'assignee_changed', 'requester_changed'
                )),
                old_value TEXT,
                new_value TEXT,
                old_user_id INTEGER,
                new_user_id INTEGER,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_ticket_activity_ticket_id
            ON ticket_activity(ticket_id, id)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_ticket_activity_actor_id
            ON ticket_activity(actor_id)
        """)

        # Application-wide security history is independent of ticket activity.
        # IDs are historical snapshots; keep them even if an account is later removed.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS security_audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL CHECK (event_type IN (
                    'login_succeeded', 'login_failed', 'login_throttled',
                    'logout', 'session_rotated', 'sessions_revoked',
                    'user_created', 'user_updated', 'role_changed',
                    'account_deactivated', 'account_reactivated',
                    'access_denied', 'csrf_rejected'
                )),
                outcome TEXT NOT NULL CHECK (outcome IN ('success', 'denied')),
                actor_id INTEGER,
                actor_role TEXT CHECK (actor_role IN ('admin', 'technician', 'employee')),
                target_user_id INTEGER,
                source_ip TEXT,
                method TEXT NOT NULL,
                route TEXT NOT NULL,
                status_code INTEGER NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_security_audit_event_id
            ON security_audit_logs(event_type, id DESC)
        """)

        # Add SLA tables and idempotent defaults without backdating old tickets.
        init_sla(conn)
