"""Update SLA milestones inside the ticket/comment transaction.

Commitments snapshot the first classified priority and configured targets.
Subsequent priority/policy changes and reopens must never reset that clock.
"""

from datetime import datetime, timedelta, timezone


def now():
    """Return server UTC, in the same format as ticket and comment timestamps."""
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _deadline(stamp, minutes):
    """Calculate an elapsed-time deadline, independent of local daylight saving."""
    return (datetime.fromisoformat(stamp) + timedelta(minutes=minutes)).isoformat(timespec='seconds')


def _ensure_record(conn, ticket_id):
    """Register a ticket once without replacing any existing milestone."""
    conn.execute('INSERT OR IGNORE INTO ticket_sla (ticket_id) VALUES (?)', (ticket_id,))


def _start(conn, ticket, stamp):
    """Snapshot the configured targets for a classified, unresolved ticket once."""
    if ticket['status'] == 'Resolved':
        return
    policy = conn.execute(
        'SELECT * FROM sla_policies WHERE priority = ?', (ticket['priority'],)
    ).fetchone()
    if policy is None:
        return
    _ensure_record(conn, ticket['id'])
    conn.execute(
        """UPDATE ticket_sla SET policy_priority = ?, started_at = ?,
           response_minutes = ?, resolution_minutes = ?, response_due_at = ?,
           resolution_due_at = ? WHERE ticket_id = ? AND started_at IS NULL""",
        (policy['priority'], stamp, policy['response_minutes'], policy['resolution_minutes'],
         _deadline(stamp, policy['response_minutes']),
         _deadline(stamp, policy['resolution_minutes']), ticket['id']),
    )


def on_creation(conn, ticket):
    """Register new requests and start the clock immediately if already classified."""
    _ensure_record(conn, ticket['id'])
    _start(conn, ticket, ticket['created_at'])


def on_update(conn, before, after, changes):
    """Start on triage/reopen; preserve original deadlines and the first reply."""
    stamp = after['updated_at']
    row = conn.execute(
        'SELECT started_at FROM ticket_sla WHERE ticket_id = ?', (after['id'],)
    ).fetchone()
    # New pending requests have a record. A legacy ticket starts only when
    # explicitly reviewed (priority supplied) or reopened, never on an unrelated edit.
    reopened = before['status'] == 'Resolved' and after['status'] != 'Resolved'
    if reopened and row is not None:
        conn.execute('UPDATE ticket_sla SET resolved_at = NULL WHERE ticket_id = ?', (after['id'],))
    if (row is not None and before['priority'] != after['priority']) or 'priority' in changes or reopened:
        _start(conn, after, stamp)
    if before['status'] != 'Resolved' and after['status'] == 'Resolved':
        # A pre-triage resolution is recorded only for new/monitored tickets,
        # not for historical records lacking any trustworthy SLA start.
        conn.execute('UPDATE ticket_sla SET resolved_at = ? WHERE ticket_id = ?', (stamp, after['id']))


def on_public_reply(conn, ticket_id, actor, stamp):
    """Count only the first public support reply by admin or assigned technician.

    The requester's own messages and replies after closure cannot meet the target.
    No caller may supply or edit milestone timestamps through the API.
    """
    ticket = conn.execute(
        'SELECT requester_id, assignee_id, status FROM tickets WHERE id = ?', (ticket_id,)
    ).fetchone()
    if ticket['status'] == 'Resolved' or actor['id'] == ticket['requester_id']:
        return
    if not (actor['role'] == 'admin' or
            (actor['role'] == 'technician' and actor['id'] == ticket['assignee_id'])):
        return
    # No historical comments are inferred; a qualifying new reply is retained
    # even if the ticket has not yet been explicitly triaged.
    _ensure_record(conn, ticket_id)
    conn.execute(
        'UPDATE ticket_sla SET first_response_at = ? WHERE ticket_id = ? AND first_response_at IS NULL',
        (stamp, ticket_id),
    )


def _milestone(due, completed, as_of, closed_without_reply=False):
    """Differentiate a live overdue target from a completed late or missing target."""
    if due is None:
        return 'not_started'
    if completed is not None:
        return 'met' if datetime.fromisoformat(completed) <= datetime.fromisoformat(due) else 'breached'
    if closed_without_reply:
        return 'missed'
    return 'overdue' if datetime.fromisoformat(as_of) > datetime.fromisoformat(due) else 'pending'


def summarize(row, as_of):
    """Return a uniform read model, even for a ticket predating this feature."""
    result = dict(row)
    result['tracking_status'] = (
        'tracked' if result['started_at'] else
        ('pending_triage' if result['ticket_priority'] == 'Pending triage' else 'not_tracked')
    )
    result['response_status'] = _milestone(
        result['response_due_at'], result['first_response_at'], as_of,
        closed_without_reply=result['ticket_status'] == 'Resolved',
    )
    result['resolution_status'] = _milestone(
        result['resolution_due_at'], result['resolved_at'], as_of,
    )
    result['as_of'] = as_of
    return result
