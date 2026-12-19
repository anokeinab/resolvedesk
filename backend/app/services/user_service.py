"""Implement account administration while preserving ticket and session relationships."""

import sqlite3
from fastapi import HTTPException
from backend.app.core.security import hash_password
from backend.app.database.connection import db
from backend.app.schemas.user import UserCreate, UserUpdate
from backend.app.services import audit_service

# Explicit selection prevents accidentally returning password hashes.
PUBLIC_COLUMNS = "id, username, full_name, email, role, is_active, created_at"


def _require_active_admin(conn, actor_id: int):
    """Recheck the administrator inside the write transaction."""
    actor = conn.execute("SELECT id, role, is_active FROM users WHERE id = ?", (actor_id,)).fetchone()
    if actor is None or actor["role"] != "admin" or not actor["is_active"]:
        raise HTTPException(403, "Insufficient permissions")
    return actor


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


def create_user(data: UserCreate, actor_id: int, source_ip=None):
    """Hash the password and create an active account using parameterized SQL."""
    # Perform expensive password hashing before acquiring the SQLite write lock.
    password_hash = hash_password(data.password)
    try:
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            actor = _require_active_admin(conn, actor_id)
            cursor = conn.execute(
                """INSERT INTO users (username, full_name, email, password_hash, role)
                   VALUES (?, ?, ?, ?, ?)""",
                (data.username, data.full_name, data.email, password_hash, data.role),
            )
            # Account creation and its audit record are one atomic mutation.
            audit_service.record_event(
                conn, 'user_created', actor=actor, target_user_id=cursor.lastrowid,
                source_ip=source_ip, method='POST', route='/api/users',
                status_code=201, detail=f'Account created with role {data.role}',
            )
            return _find_user(conn, cursor.lastrowid)
    except sqlite3.IntegrityError as error:
        # Only username/email uniqueness conflicts are client errors. Other
        # integrity failures (including audit storage) must roll back and fail.
        if getattr(error, 'sqlite_errorname', '') == 'SQLITE_CONSTRAINT_UNIQUE':
            raise HTTPException(409, "Username or email already exists") from None
        raise


def update_user(user_id: int, data: UserUpdate, actor_id: int, source_ip=None):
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
            actor = _require_active_admin(conn, actor_id)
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
            # Record only actual changes; never persist old/new identity values.
            updated = _find_user(conn, user_id)
            metadata = dict(actor=actor, target_user_id=user_id, source_ip=source_ip,
                            method='PATCH', route='/api/users/{user_id}', status_code=200)
            identity_changes = sorted(field for field in ('username', 'full_name', 'email')
                                      if current[field] != updated[field])
            if identity_changes:
                audit_service.record_event(conn, 'user_updated',
                    detail='Updated fields: ' + ', '.join(identity_changes), **metadata)
            role_changed = current['role'] != updated['role']
            active_changed = bool(current['is_active']) != bool(updated['is_active'])
            if role_changed:
                audit_service.record_event(conn, 'role_changed',
                    detail=f"Role changed: {current['role']} -> {updated['role']}", **metadata)
            if active_changed:
                audit_service.record_event(conn,
                    'account_reactivated' if updated['is_active'] else 'account_deactivated',
                    detail='Account reactivated' if updated['is_active'] else 'Account deactivated',
                    **metadata)
            # Revoke sessions on security-sensitive account changes, atomically.
            if role_changed or active_changed:
                removed = conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,)).rowcount
                if removed:
                    audit_service.record_event(conn, 'sessions_revoked',
                        detail=f'{removed} session(s) revoked after account policy change', **metadata)
            return updated
    except sqlite3.IntegrityError as error:
        # Only username/email uniqueness conflicts are client errors. Other
        # integrity failures (including audit storage) must roll back and fail.
        if getattr(error, 'sqlite_errorname', '') == 'SQLITE_CONSTRAINT_UNIQUE':
            raise HTTPException(409, "Username or email already exists") from None
        raise
