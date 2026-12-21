"""Read SLA commitments under ticket RBAC and manage administrator-only policies."""

from fastapi import HTTPException
from backend.app.database.connection import db
from backend.app.services.ticket_service import _actor
from backend.app.services import sla_tracking

# Keep existing ticket responses unchanged; SLA data has its own read model.
SLA_SELECT = """SELECT t.id AS ticket_id, t.priority AS ticket_priority,
    t.status AS ticket_status, s.policy_priority, s.started_at, s.response_minutes,
    s.resolution_minutes, s.response_due_at, s.resolution_due_at, s.first_response_at,
    s.resolved_at FROM tickets t LEFT JOIN ticket_sla s ON s.ticket_id = t.id"""


def _scope(actor):
    """Use verified account IDs, not names; match existing ticket visibility."""
    if actor['role'] == 'admin':
        return '1 = 1', ()
    if actor['role'] == 'technician':
        return '(t.requester_id = ? OR t.assignee_id = ?)', (actor['id'], actor['id'])
    return 't.requester_id = ?', (actor['id'],)


def get_ticket_sla(ticket_id, user):
    """Read one commitment in the same snapshot as its authorization check."""
    with db() as conn:
        conn.execute('BEGIN')
        scope, params = _scope(_actor(conn, user))
        row = conn.execute(
            SLA_SELECT + ' WHERE t.id = ? AND ' + scope, (ticket_id, *params)
        ).fetchone()
        if row is None:
            raise HTTPException(404, 'Ticket not found')
        return sla_tracking.summarize(row, sla_tracking.now())


def list_ticket_slas(user, before_id=None, limit=100):
    """Return a bounded page of authorized ticket SLA summaries, newest first."""
    with db() as conn:
        conn.execute('BEGIN')
        scope, params = _scope(_actor(conn, user))
        if before_id is not None:
            scope += ' AND t.id < ?'
            params += (before_id,)
        stamp = sla_tracking.now()
        return [sla_tracking.summarize(row, stamp) for row in conn.execute(
            SLA_SELECT + ' WHERE ' + scope + ' ORDER BY t.id DESC LIMIT ?', (*params, limit)
        )]


def _admin(conn, user):
    """Recheck that the current account remains an active administrator."""
    actor = _actor(conn, user)
    if actor['role'] != 'admin':
        raise HTTPException(403, 'Insufficient permissions')
    return actor


def list_policies(user):
    """Return the current four policies in priority order."""
    with db() as conn:
        conn.execute('BEGIN')
        _admin(conn, user)
        return [dict(row) for row in conn.execute(
            """SELECT * FROM sla_policies ORDER BY CASE priority
               WHEN 'Urgent' THEN 1 WHEN 'High' THEN 2 WHEN 'Medium' THEN 3 ELSE 4 END"""
        )]


def update_policy(priority, data, user):
    """Set future targets atomically without touching existing ticket commitments."""
    with db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        actor = _admin(conn, user)
        conn.execute(
            """UPDATE sla_policies SET response_minutes = ?, resolution_minutes = ?,
               updated_at = ?, updated_by = ? WHERE priority = ?""",
            (data.response_minutes, data.resolution_minutes, sla_tracking.now(), actor['id'], priority),
        )
        return dict(conn.execute('SELECT * FROM sla_policies WHERE priority = ?', (priority,)).fetchone())
