"""Persist security events with a narrow, structured, non-secret data contract."""

from datetime import datetime, timezone
from ipaddress import ip_address
import logging
import sqlite3

from fastapi import HTTPException
from backend.app.database.connection import db

logger = logging.getLogger(__name__)

# Never persist arbitrary paths, query strings or request headers. Use registered
# route templates only, with a generic fallback for requests blocked pre-routing.
AUDIT_ROUTES = {
    '/api/auth/login', '/api/auth/logout', '/api/auth/me',
    '/api/users', '/api/users/technicians', '/api/users/{user_id}',
    '/api/tickets', '/api/tickets/{ticket_id}', '/api/tickets/{ticket_id}/comments',
    '/api/tickets/{ticket_id}/notes', '/api/tickets/{ticket_id}/activity',
    '/api/audit-logs', '/api/sla/policies', '/api/sla/policies/{priority}',
    '/api/sla/tickets', '/api/tickets/{ticket_id}/sla',
}
AUDIT_METHODS = {'GET', 'HEAD', 'POST', 'PATCH', 'PUT', 'DELETE', 'OPTIONS'}


def normalize_ip(value):
    """Accept only a normalized IP address from the server's client scope."""
    try:
        return str(ip_address(value)) if value and '%' not in value else None
    except ValueError:
        return None


def record_event(conn, event_type, *, actor=None, target_user_id=None,
                 source_ip=None, method, route, status_code, detail):
    """Append in the caller's transaction, so successful changes and logs are atomic.

    Callers supply only fixed messages or bounded server-derived metadata.
    Never pass request bodies, exception text, raw usernames or session tokens.
    """
    conn.execute(
        """INSERT INTO security_audit_logs
           (event_type, outcome, actor_id, actor_role, target_user_id, source_ip,
            method, route, status_code, detail, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (event_type, 'denied' if status_code >= 400 else 'success',
         actor['id'] if actor is not None else None,
         actor['role'] if actor is not None else None,
         target_user_id, normalize_ip(source_ip),
         method if method in AUDIT_METHODS else 'OTHER',
         route if route in AUDIT_ROUTES else '/api/*',
         status_code, detail, datetime.now(timezone.utc).isoformat(timespec='seconds')),
    )


def record_rejection(event_type, *, actor=None, attempted_username=None, **metadata):
    """Commit rejected events independently, without changing the denial response.

    A failed login has no verified actor. Its attempted username is used only
    to look up an existing account ID, and is never stored as text.
    """
    try:
        with db() as conn:
            conn.execute('BEGIN IMMEDIATE')
            target_id = None
            if attempted_username is not None:
                row = conn.execute('SELECT id FROM users WHERE username = ?',
                                   (attempted_username.strip(),)).fetchone()
                target_id = row['id'] if row else None
            record_event(conn, event_type, actor=actor, target_user_id=target_id, **metadata)
    except sqlite3.Error:
        # Deny access even if auditing fails. Emit a fixed operational warning
        # without logging the SQL exception or submitted credentials.
        logger.error('Security audit write failed for rejected request')


def list_events(user, before_id=None, limit=100, event_type=None):
    """Return the newest events first, rechecking admin access in a read snapshot."""
    with db() as conn:
        conn.execute('BEGIN')
        actor = conn.execute('SELECT role, is_active FROM users WHERE id = ?',
                             (user['id'],)).fetchone()
        if not actor or not actor['is_active'] or actor['role'] != 'admin':
            raise HTTPException(403, 'Insufficient permissions')
        clauses, params = [], []
        if before_id is not None:
            clauses.append('id < ?')
            params.append(before_id)
        if event_type is not None:
            clauses.append('event_type = ?')
            params.append(event_type)
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        params.append(limit)
        return [dict(row) for row in conn.execute(
            'SELECT id, event_type, outcome, actor_id, actor_role, target_user_id, '
            'source_ip, method, route, status_code, detail, created_at '
            'FROM security_audit_logs' + where + ' ORDER BY id DESC LIMIT ?', params)]
