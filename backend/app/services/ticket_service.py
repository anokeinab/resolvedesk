"""Implement ticket persistence and timestamp handling independently of HTTP routing."""

from datetime import datetime, timezone
from backend.app.database.connection import db
from backend.app.schemas.ticket import TicketCreate, TicketUpdate

def now():
    """Return a timezone-aware UTC timestamp at second precision."""
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def list_tickets():
    """Read all tickets, newest IDs first, as JSON-compatible dictionaries."""
    with db() as conn:
        return [dict(row) for row in conn.execute('SELECT * FROM tickets ORDER BY id DESC')]

def create_ticket(ticket: TicketCreate):
    """Insert a validated request and return the stored row with database defaults."""
    t = ticket.model_dump()
    # Both timestamps match at creation; status and assignee use database defaults.
    stamp = now()
    with db() as conn:
        cur = conn.execute(
            'INSERT INTO tickets (title,requester,category,priority,description,created_at,updated_at) VALUES (?,?,?,?,?,?,?)',
            (t['title'], t['requester'], t['category'], t['priority'], t['description'], stamp, stamp),
        )
        return dict(conn.execute('SELECT * FROM tickets WHERE id=?', (cur.lastrowid,)).fetchone())

def update_ticket(ticket_id: int, ticket: TicketUpdate):
    """Update a ticket and return its current row, or None when it does not exist."""
    with db() as conn:
        cur = conn.execute(
            'UPDATE tickets SET status=?,priority=?,assignee=?,updated_at=? WHERE id=?',
            (ticket.status, ticket.priority, ticket.assignee, now(), ticket_id),
        )
        # The route translates a missing record into an HTTP 404 response.
        if not cur.rowcount:
            return None
        return dict(conn.execute('SELECT * FROM tickets WHERE id=?', (ticket_id,)).fetchone())
