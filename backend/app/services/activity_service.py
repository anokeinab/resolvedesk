"""Record ticket activity using the caller's existing SQLite transaction."""


def _insert_event(conn, ticket_id, actor, stamp, event_type, old_value=None,
                  new_value=None, old_user_id=None, new_user_id=None):
    """Append one event with server-verified actor metadata and a UTC timestamp.

    Never open or commit a separate transaction: if this insert fails, the
    associated ticket creation or update must roll back with it.
    """
    conn.execute(
        """INSERT INTO ticket_activity
           (ticket_id, actor_id, actor_name, actor_role, event_type,
            old_value, new_value, old_user_id, new_user_id, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (ticket_id, actor['id'], actor['full_name'], actor['role'], event_type,
         old_value, new_value, old_user_id, new_user_id, stamp),
    )


def record_creation(conn, ticket, actor):
    """Record the actual creator, including an administrator acting for a requester."""
    _insert_event(conn, ticket['id'], actor, ticket['created_at'], 'created')


def record_changes(conn, before, after, actor):
    """Append one event per actual changed field, not per API request.

    Compare the stored rows rather than client input. Compare IDs as well as
    display names so reassignment between users with equal names is recorded.
    """
    ticket_id = after['id']
    stamp = after['updated_at']

    for field in ('status', 'category', 'priority'):
        if before[field] != after[field]:
            _insert_event(conn, ticket_id, actor, stamp, f'{field}_changed',
                          before[field], after[field])

    # Pair relationship IDs with their saved labels for meaningful history.
    for field in ('assignee', 'requester'):
        id_field = f'{field}_id'
        if (before[field], before[id_field]) != (after[field], after[id_field]):
            _insert_event(conn, ticket_id, actor, stamp, f'{field}_changed',
                          before[field] or None, after[field] or None,
                          before[id_field], after[id_field])


def list_events(conn, ticket_id, after_id, limit, include_requester_details):
    """Read a bounded chronological page after the caller checks ticket access."""
    events = [dict(row) for row in conn.execute(
        """SELECT id, ticket_id, actor_id, actor_name, actor_role, event_type,
                  old_value, new_value, old_user_id, new_user_id, created_at
           FROM ticket_activity WHERE ticket_id = ? AND id > ?
           ORDER BY id ASC LIMIT ?""",
        (ticket_id, after_id, limit),
    )]

    # Ownership transfer is visible to authorized readers, but other requester
    # account details are restricted to administrators.
    if not include_requester_details:
        for event in events:
            if event['event_type'] == 'requester_changed':
                for field in ('old_value', 'new_value', 'old_user_id', 'new_user_id'):
                    event[field] = None
    return events
