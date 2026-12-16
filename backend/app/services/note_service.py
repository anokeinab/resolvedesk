"""Persist private troubleshooting notes using an assignment-only policy."""

from fastapi import HTTPException
from backend.app.database.connection import db
from backend.app.services.ticket_service import _actor, now
from backend.app.schemas.note import NoteCreate


def _authorize(conn, ticket_id, user):
    """Check the current role and ticket relationship inside the same transaction."""
    actor = _actor(conn, user)
    # Ownership is not enough: employees never access private notes.
    if actor['role'] not in ('admin', 'technician'):
        raise HTTPException(403, 'Internal notes are restricted to support staff')
    ticket = conn.execute(
        'SELECT assignee_id FROM tickets WHERE id = ?', (ticket_id,)
    ).fetchone()
    # Use 404 for both missing and inaccessible tickets to avoid exposing IDs.
    if ticket is None or not (
        actor['role'] == 'admin'
        or (actor['role'] == 'technician' and ticket['assignee_id'] == actor['id'])
    ):
        raise HTTPException(404, 'Ticket not found')
    return actor


def list_notes(ticket_id, user, after_id=0, limit=100):
    """Return a bounded page in chronological ID order after checking visibility."""
    with db() as conn:
        conn.execute('BEGIN')
        _authorize(conn, ticket_id, user)
        return [dict(row) for row in conn.execute(
            '''SELECT * FROM ticket_internal_notes WHERE ticket_id = ? AND id > ?
               ORDER BY id ASC LIMIT ?''', (ticket_id, after_id, limit)
        )]


def create_note(ticket_id, data: NoteCreate, user):
    """Create an immutable private note with verified author identity and UTC time."""
    with db() as conn:
        # Serialize the permission check and insertion against ticket reassignment.
        conn.execute('BEGIN IMMEDIATE')
        actor = _authorize(conn, ticket_id, user)
        # Snapshot author name and role so later account edits preserve history.
        cur = conn.execute(
            '''INSERT INTO ticket_internal_notes
               (ticket_id, author_id, author_name, author_role, body, created_at)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (ticket_id, actor['id'], actor['full_name'], actor['role'], data.body, now())
        )
        return dict(conn.execute('SELECT * FROM ticket_internal_notes WHERE id = ?',
                                 (cur.lastrowid,)).fetchone())
