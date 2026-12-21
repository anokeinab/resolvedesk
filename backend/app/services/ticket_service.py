"""Enforce ownership-based ticket access and persist updates in SQLite."""

from datetime import datetime, timezone
from fastapi import HTTPException
from backend.app.database.connection import db
from backend.app.schemas.ticket import TicketCreate, TicketUpdate
from backend.app.services import activity_service, sla_tracking


def now():
    """Return a timezone-aware UTC timestamp at second precision."""
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _actor(conn, user):
    """Recheck the session user's active status and role inside the transaction."""
    row = conn.execute(
        'SELECT id, full_name, role, is_active FROM users WHERE id = ?', (user['id'],)
    ).fetchone()
    if not row or not row['is_active'] or row['role'] != user['role']:
        raise HTTPException(403, 'Account permissions changed; sign in again')
    if row['role'] not in ('admin', 'technician', 'employee'):
        raise HTTPException(403, 'Insufficient permissions')
    return row


def _active_user(conn, user_id, technician_only=False):
    """Resolve a verified target ID; never grant access based on a display name."""
    row = conn.execute(
        'SELECT id, full_name, role, is_active FROM users WHERE id = ?', (user_id,)
    ).fetchone()
    if not row or not row['is_active'] or (technician_only and row['role'] != 'technician'):
        raise HTTPException(422, 'Select an active technician' if technician_only else 'Select an active user')
    return row


def list_tickets(user):
    """Return only records that the current account is authorized to see."""
    with db() as conn:
        # Use a single read snapshot for the role check and scoped query.
        conn.execute('BEGIN')
        actor = _actor(conn, user)
        query = 'SELECT * FROM tickets'
        params = ()
        if actor['role'] == 'employee':
            query += ' WHERE requester_id = ?'
            params = (actor['id'],)
        elif actor['role'] == 'technician':
            query += ' WHERE requester_id = ? OR assignee_id = ?'
            params = (actor['id'], actor['id'])
        # Unlinked historical tickets remain administrator-only.
        return [dict(row) for row in conn.execute(query + ' ORDER BY id DESC', params)]


def create_ticket(ticket: TicketCreate, user):
    """Create a ticket owned by the session user, or an admin-selected active user."""
    stamp = now()
    with db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        actor = _actor(conn, user)
        if 'requester_id' in ticket.model_fields_set and actor['role'] != 'admin':
            raise HTTPException(403, 'Only administrators may select a requester')
        # Reject explicit classification from non-admin clients, including forged API requests.
        if actor['role'] != 'admin' and ticket.model_fields_set & {'category', 'priority'}:
            raise HTTPException(403, 'Only administrators may select category or priority')
        owner = actor if ticket.requester_id is None else _active_user(conn, ticket.requester_id)
        # Ignore arbitrary client-supplied display names; use the verified account.
        cur = conn.execute(
            '''INSERT INTO tickets (title, requester, category, priority, description,
                   created_at, updated_at, requester_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
            (ticket.title, owner['full_name'], ticket.category, ticket.priority,
             ticket.description, stamp, stamp, owner['id']),
        )
        created = conn.execute('SELECT * FROM tickets WHERE id = ?', (cur.lastrowid,)).fetchone()
        # Creation and its activity event must succeed or fail together.
        activity_service.record_creation(conn, created, actor)
        sla_tracking.on_creation(conn, created)
        return dict(created)


def update_ticket(ticket_id: int, ticket: TicketUpdate, user):
    """Allow administrators to manage tickets and assigned technicians to change status only."""
    changes = ticket.model_dump(exclude_unset=True)
    with db() as conn:
        # Serialize authorization, assignment checks and writes against account changes.
        conn.execute('BEGIN IMMEDIATE')
        actor = _actor(conn, user)
        if actor['role'] not in ('admin', 'technician'):
            raise HTTPException(403, 'Insufficient permissions')
        current = conn.execute('SELECT * FROM tickets WHERE id = ?', (ticket_id,)).fetchone()
        if current is None or (actor['role'] == 'technician' and current['assignee_id'] != actor['id']):
            # Do not reveal whether an inaccessible ticket exists.
            raise HTTPException(404, 'Ticket not found')

        if actor['role'] == 'technician':
            # The older UI echoes priority and assignee. Accept unchanged values only.
            for key, value in changes.items():
                if key == 'status':
                    continue
                if key not in ('priority', 'assignee') or value != current[key]:
                    raise HTTPException(403, 'Technicians may only change assigned ticket status')
            if 'status' not in changes:
                raise HTTPException(403, 'Technicians may only change assigned ticket status')
            changes = {'status': changes['status']}
        else:
            # Administrators can link a historical ticket to a verified requester.
            if 'requester_id' in changes:
                owner = _active_user(conn, changes['requester_id'])
                changes['requester'] = owner['full_name']
            if 'assignee_id' in changes:
                target = changes['assignee_id']
                changes['assignee'] = '' if target is None else _active_user(conn, target, True)['full_name']
            elif 'assignee' in changes and current['assignee_id'] is not None:
                # Do not silently overwrite a linked assignment using a free-text label.
                if changes['assignee'] != current['assignee']:
                    raise HTTPException(422, 'Use assignee_id to change or clear a linked assignment')
                changes.pop('assignee')
            # Unlinked legacy text remains display-only; it never grants technician access.

        # All identifiers come from validated schema fields or fixed server-side keys.
        changes['updated_at'] = now()
        assignments = ', '.join(f'{key} = ?' for key in changes)
        conn.execute(f'UPDATE tickets SET {assignments} WHERE id = ?', (*changes.values(), ticket_id))
        updated = conn.execute('SELECT * FROM tickets WHERE id = ?', (ticket_id,)).fetchone()
        # Record only actual changes, after validation, within the same transaction.
        activity_service.record_changes(conn, current, updated, actor)
        sla_tracking.on_update(conn, current, updated, changes)
        return dict(updated)


def list_activity(ticket_id, user, after_id=0, limit=100):
    """Allow administrators, current requesters and assigned technicians to read history."""
    with db() as conn:
        # Use a single snapshot for identity, ticket authorization and event retrieval.
        conn.execute('BEGIN')
        actor = _actor(conn, user)
        ticket = conn.execute(
            'SELECT requester_id, assignee_id FROM tickets WHERE id = ?', (ticket_id,)
        ).fetchone()
        if ticket is None or not (
            actor['role'] == 'admin'
            or ticket['requester_id'] == actor['id']
            or (actor['role'] == 'technician' and ticket['assignee_id'] == actor['id'])
        ):
            # Missing and unauthorized tickets receive the same response.
            raise HTTPException(404, 'Ticket not found')
        return activity_service.list_events(
            conn, ticket_id, after_id, limit, actor['role'] == 'admin'
        )
