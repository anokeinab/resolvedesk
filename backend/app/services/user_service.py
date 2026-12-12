"""Implement account administration while preserving ticket and session relationships."""

import sqlite3
from fastapi import HTTPException
from backend.app.core.security import hash_password
from backend.app.database.connection import db
from backend.app.schemas.user import UserCreate, UserUpdate

# Explicit selection prevents accidentally returning password hashes.
PUBLIC_COLUMNS = "id, username, full_name, email, role, is_active, created_at"


def _require_active_admin(conn, actor_id: int):
    """Recheck the administrator inside the write transaction."""
    actor = conn.execute("SELECT role, is_active FROM users WHERE id = ?", (actor_id,)).fetchone()
    if actor is None or actor["role"] != "admin" or not actor["is_active"]:
        raise HTTPException(403, "Insufficient permissions")


def _find_user(conn, user_id: int):
    """Return safe account fields or raise a not-found response."""
    row = conn.execute(f"SELECT {PUBLIC_COLUMNS} FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "User not found")
    return dict(row)


def list_users(technicians_only: bool = False):
    """List all accounts, or only active technicians for future ticket assignment."""
    query = f"SELECT {PUBLIC_COLUMNS} FROM users"
    if technicians_only:
        query += " WHERE role = 'technician' AND is_active = 1"
    with db() as conn:
        return [dict(row) for row in conn.execute(query + " ORDER BY username, id")]


def get_user(user_id: int):
    """Retrieve one account by its stable database ID."""
    with db() as conn:
        return _find_user(conn, user_id)


def create_user(data: UserCreate, actor_id: int):
    """Hash the password and create an active account using parameterized SQL."""
    # Perform expensive password hashing before acquiring the SQLite write lock.
    password_hash = hash_password(data.password)
    try:
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            _require_active_admin(conn, actor_id)
            cursor = conn.execute(
                """INSERT INTO users (username, full_name, email, password_hash, role)
                   VALUES (?, ?, ?, ?, ?)""",
                (data.username, data.full_name, data.email, password_hash, data.role),
            )
            return _find_user(conn, cursor.lastrowid)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Username or email already exists") from None


def update_user(user_id: int, data: UserUpdate, actor_id: int):
    """Apply a validated partial update, guarding administrator access and revoking sessions."""
    changes = data.model_dump(exclude_unset=True)
    # Only fields from the validated schema may become SQL identifiers.
    allowed = {"username", "full_name", "email", "role", "is_active"}
    if not changes or not changes.keys() <= allowed:
        raise HTTPException(422, "Invalid account update")
    try:
        with db() as conn:
            # Serialize changes so another administrator cannot race this update.
            conn.execute("BEGIN IMMEDIATE")
            _require_active_admin(conn, actor_id)
            current = _find_user(conn, user_id)
            role = changes.get("role", current["role"])
            active = changes.get("is_active", current["is_active"])
            if user_id == actor_id and (role != "admin" or not active):
                raise HTTPException(409, "Cannot demote or deactivate your own administrator account")
            # Keep at least one active administrator even as account policy evolves.
            if current["role"] == "admin" and current["is_active"] and (role != "admin" or not active):
                remaining = conn.execute(
                    "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1 AND id != ?",
                    (user_id,),
                ).fetchone()[0]
                if remaining == 0:
                    raise HTTPException(409, "At least one active administrator is required")
            assignments = ", ".join(f"{field} = ?" for field in changes)
            conn.execute(f"UPDATE users SET {assignments} WHERE id = ?", (*changes.values(), user_id))
            # Revocation also prevents an old session from reviving after reactivation.
            if role != current["role"] or active != current["is_active"]:
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            return _find_user(conn, user_id)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Username or email already exists") from None
