from datetime import datetime, timezone
from backend.app.database.connection import db
from backend.app.schemas.ticket import TicketCreate, TicketUpdate

def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def list_tickets():
    with db() as conn:
        return [dict(row) for row in conn.execute('SELECT * FROM tickets ORDER BY id DESC')]

def create_ticket(ticket: TicketCreate):
    t = ticket.model_dump()
    stamp = now()
    with db() as conn:
        cur = conn.execute(
            'INSERT INTO tickets (title,requester,category,priority,description,created_at,updated_at) VALUES (?,?,?,?,?,?,?)',
            (t['title'], t['requester'], t['category'], t['priority'], t['description'], stamp, stamp),
        )
        return dict(conn.execute('SELECT * FROM tickets WHERE id=?', (cur.lastrowid,)).fetchone())

def update_ticket(ticket_id: int, ticket: TicketUpdate):
    with db() as conn:
        cur = conn.execute(
            'UPDATE tickets SET status=?,priority=?,assignee=?,updated_at=? WHERE id=?',
            (ticket.status, ticket.priority, ticket.assignee, now(), ticket_id),
        )
        if not cur.rowcount:
            return None
        return dict(conn.execute('SELECT * FROM tickets WHERE id=?', (ticket_id,)).fetchone())
