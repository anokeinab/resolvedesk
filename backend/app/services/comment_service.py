"""Persist public ticket messages using the existing ticket visibility rules."""

from fastapi import HTTPException
from backend.app.database.connection import db
from backend.app.services.ticket_service import _actor, now
from backend.app.schemas.comment import CommentCreate
from backend.app.services import sla_tracking


def _authorize(conn, ticket_id, user):
    """Check the current role and ticket relationship inside the same transaction."""
    actor = _actor(conn, user)
    ticket = conn.execute(
        'SELECT requester_id, assignee_id FROM tickets WHERE id = ?', (ticket_id,)
    ).fetchone()
    # Use 404 for both missing and inaccessible tickets to avoid exposing IDs.
    if ticket is None or not (
        actor['role'] == 'admin'
        or ticket['requester_id'] == actor['id']
        or (actor['role'] == 'technician' and ticket['assignee_id'] == actor['id'])
    ):
        raise HTTPException(404, 'Ticket not found')
    return actor


def list_comments(ticket_id, user, after_id=0, limit=100):
    """Return a bounded page in chronological ID order after checking visibility."""
    with db() as conn:
        conn.execute('BEGIN')
        _authorize(conn, ticket_id, user)
        return [dict(row) for row in conn.execute(
            '''SELECT * FROM ticket_comments WHERE ticket_id = ? AND id > ?
               ORDER BY id ASC LIMIT ?''', (ticket_id, after_id, limit)
        )]


def create_comment(ticket_id, data: CommentCreate, user):
    """Create an immutable message with verified author identity and UTC time."""
    with db() as conn:
        # Serialize the permission check and insertion against ticket reassignment.
        conn.execute('BEGIN IMMEDIATE')
        actor = _authorize(conn, ticket_id, user)
        # Snapshot author name and role so later account edits preserve history.
        stamp = now()
        cur = conn.execute(
            '''INSERT INTO ticket_comments
               (ticket_id, author_id, author_name, author_role, body, created_at)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (ticket_id, actor['id'], actor['full_name'], actor['role'], data.body, stamp)
        )
        # Public staff replies and milestone updates commit together.
        sla_tracking.on_public_reply(conn, ticket_id, actor, stamp)
        return dict(conn.execute('SELECT * FROM ticket_comments WHERE id = ?',
                                 (cur.lastrowid,)).fetchone())
