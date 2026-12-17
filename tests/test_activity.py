"""Verify ticket history, visibility, atomic writes and migration safety."""

import sqlite3
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from backend.app.database.connection import db, init_db
from backend.app.main import app
from test_ticket_permissions import workspace, create, patch, PAYLOAD


def url(ticket):
    """Build the ticket's read-only activity endpoint."""
    return f"/api/tickets/{ticket['id']}/activity"


def history(client, ticket, **params):
    """Retrieve history with an independent authenticated test client."""
    response = client.get(url(ticket), params=params)
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    return response.json()


def test_creation_uses_verified_actor(workspace):
    """Capture the session actor, not a supplied requester label or target owner."""
    c, u = workspace
    own = create(c['employee1'], requester='Forged Name')
    other = create(c['admin'], requester_id=u['employee2']['id'])
    for ticket, actor in ((own, u['employee1']), (other, u['admin'])):
        events = history(c['admin'], ticket)
        assert len(events) == 1
        event = events[0]
        assert event['event_type'] == 'created' and event['ticket_id'] == ticket['id']
        assert event['actor_id'] == actor['id']
        assert event['actor_name'] == actor['full_name']
        assert event['actor_role'] == actor['role']
        assert event['created_at'] == ticket['created_at']
        assert datetime.fromisoformat(event['created_at']).utcoffset() == timezone.utc.utcoffset(None)
        assert event['old_value'] is event['new_value'] is None


def test_triage_records_only_real_changes(workspace):
    """A multi-field PATCH records each changed field once; no-op PATCH records none."""
    c, u = workspace
    ticket = create(c['employee1'])
    fields = dict(category='Network', priority='High', status='In progress',
                  assignee_id=u['tech1']['id'])
    response = patch(c['admin'], ticket, **fields)
    assert response.status_code == 200
    events = history(c['admin'], ticket)
    assert [e['event_type'] for e in events] == [
        'created', 'status_changed', 'category_changed', 'priority_changed', 'assignee_changed'
    ]
    changes = {e['event_type']: e for e in events[1:]}
    expected = {
        'status_changed': ('Open', 'In progress'),
        'category_changed': ('Unclassified', 'Network'),
        'priority_changed': ('Pending triage', 'High'),
        'assignee_changed': (None, u['tech1']['full_name']),
    }
    for kind, values in expected.items():
        e = changes[kind]
        assert (e['old_value'], e['new_value']) == values
        assert e['actor_id'] == u['admin']['id']
        assert e['created_at'] == response.json()['updated_at']
    assert changes['assignee_changed']['old_user_id'] is None
    assert changes['assignee_changed']['new_user_id'] == u['tech1']['id']
    assert patch(c['admin'], ticket, **fields).status_code == 200
    assert history(c['admin'], ticket) == events


def test_technician_resolves_and_reopens(workspace):
    """Status transitions identify the assigned technician including reopening."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert patch(c['admin'], ticket, assignee_id=u['tech1']['id']).status_code == 200
    for status in ('In progress', 'Resolved', 'Open', 'Open'):
        assert patch(c['tech1'], ticket, status=status).status_code == 200
    changes = [e for e in history(c['employee1'], ticket) if e['event_type'] == 'status_changed']
    assert [(e['old_value'], e['new_value']) for e in changes] == [
        ('Open', 'In progress'), ('In progress', 'Resolved'), ('Resolved', 'Open')
    ]
    assert all(e['actor_id'] == u['tech1']['id'] and e['actor_role'] == 'technician'
               for e in changes)


def test_assignment_tracks_ids_even_with_matching_names(workspace):
    """Identical display names do not hide a change of technician identity."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert c['admin'].patch(f"/api/users/{u['tech2']['id']}",
                            json={'full_name': u['tech1']['full_name']}).status_code == 200
    for target in (u['tech1']['id'], u['tech2']['id'], None):
        assert patch(c['admin'], ticket, assignee_id=target).status_code == 200
    events = [e for e in history(c['admin'], ticket) if e['event_type'] == 'assignee_changed']
    assert [(e['old_user_id'], e['new_user_id']) for e in events] == [
        (None, u['tech1']['id']), (u['tech1']['id'], u['tech2']['id']), (u['tech2']['id'], None)
    ]
    assert events[1]['old_value'] == events[1]['new_value'] == u['tech1']['full_name']
    assert events[-1]['new_value'] is None


def test_activity_access_follows_current_ticket_relationship(workspace):
    """Read access follows ownership, assignment and live account permissions."""
    c, u = workspace
    ticket = create(c['employee1'])
    own = create(c['tech1'])
    assert len(history(c['admin'], ticket)) == 1
    assert len(history(c['employee1'], ticket)) == 1
    assert len(history(c['tech1'], own)) == 1
    for name in ('employee2', 'tech1', 'tech2'):
        assert c[name].get(url(ticket)).status_code == 404
    assert patch(c['admin'], ticket, assignee_id=u['tech1']['id']).status_code == 200
    assert len(history(c['tech1'], ticket)) == 2
    assert patch(c['admin'], ticket, assignee_id=u['tech2']['id']).status_code == 200
    assert c['tech1'].get(url(ticket)).status_code == 404
    assert len(history(c['tech2'], ticket)) == 3
    assert c['admin'].patch(f"/api/users/{u['tech2']['id']}",
                            json={'is_active': False}).status_code == 200
    assert c['tech2'].get(url(ticket)).status_code == 401
    with TestClient(app) as anon:
        assert anon.get(url(ticket)).status_code == 401
    assert c['admin'].get('/api/tickets/999999/activity').status_code == 404


def test_requester_transfer_details_admin_only(workspace):
    """A transfer changes visibility immediately and hides historical requester IDs and labels."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert patch(c['admin'], ticket, requester_id=u['employee2']['id']).status_code == 200
    assert c['employee1'].get(url(ticket)).status_code == 404
    admin = history(c['admin'], ticket)[-1]
    employee = history(c['employee2'], ticket)[-1]
    assert admin['event_type'] == employee['event_type'] == 'requester_changed'
    assert admin['old_user_id'] == u['employee1']['id']
    assert admin['new_user_id'] == u['employee2']['id']
    assert admin['old_value'] == u['employee1']['full_name']
    assert admin['new_value'] == u['employee2']['full_name']
    for key in ('old_user_id', 'new_user_id', 'old_value', 'new_value'):
        assert employee[key] is None
    assert employee['actor_id'] == u['admin']['id']


def test_failed_or_forged_actions_never_record_events(workspace):
    """Failed validation, CSRF or authorization cannot generate false history."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert patch(c['employee1'], ticket, status='Resolved').status_code == 403
    assert patch(c['admin'], ticket, assignee_id=999999, status='Resolved').status_code == 422
    assert patch(c['admin'], ticket, actor_id=u['tech1']['id']).status_code == 422
    assert c['admin'].patch(f"/api/tickets/{ticket['id']}", json={'status': 'Resolved'},
                            headers={'Origin': 'https://untrusted.example'}).status_code == 403
    assert c['employee1'].post('/api/tickets', json={**PAYLOAD, 'priority': 'Urgent'}).status_code == 403
    assert len(history(c['admin'], ticket)) == 1
    assert c['admin'].get('/api/tickets').json()[0]['status'] == 'Open'


def test_history_does_not_include_messages_and_is_read_only(workspace):
    """Public comments and private note bodies are excluded; event writes are not exposed."""
    c, _ = workspace
    ticket = create(c['employee1'])
    base = f"/api/tickets/{ticket['id']}"
    assert c['employee1'].post(base + '/comments', json={'body': 'PUBLIC_MARKER'}).status_code == 201
    assert c['admin'].post(base + '/notes', json={'body': 'PRIVATE_MARKER'}).status_code == 201
    response = c['employee1'].get(url(ticket))
    assert response.status_code == 200 and len(response.json()) == 1
    assert 'PUBLIC_MARKER' not in response.text and 'PRIVATE_MARKER' not in response.text
    event_id = response.json()[0]['id']
    assert c['admin'].post(url(ticket), json={'event_type': 'created'}).status_code == 405
    for method in ('patch', 'delete'):
        result = getattr(c['admin'], method)(f"{url(ticket)}/{event_id}")
        assert result.status_code in (404, 405)
    assert len(history(c['admin'], ticket)) == 1


def test_additive_migration_and_pagination(workspace):
    """Old tickets survive initialization without fabricated pre-feature events."""
    c, _ = workspace
    # Simulate a pre-feature database with its original ticket records.
    with db() as conn:
        conn.execute('DROP TABLE ticket_activity')
        cursor = conn.execute("""INSERT INTO tickets
            (title, requester, category, priority, description, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ('Existing request', 'Legacy owner', 'Network', 'High', 'Preserve this',
             '2026-01-01', '2026-01-01'))
        ticket = {'id': cursor.lastrowid}
    init_db()
    assert history(c['admin'], ticket) == []
    assert c['admin'].get('/api/tickets').json()[0]['description'] == 'Preserve this'
    assert patch(c['admin'], ticket, status='In progress', category='Access').status_code == 200
    full = history(c['admin'], ticket)
    assert len(full) == 2 and full[0]['id'] < full[1]['id']
    init_db()
    first = history(c['admin'], ticket, limit=1)
    assert first == full[:1]
    assert history(c['admin'], ticket, after_id=first[0]['id']) == full[1:]
    for params in ({'limit': 101}, {'limit': 0}, {'after_id': -1}):
        assert c['admin'].get(url(ticket), params=params).status_code == 422
    with db() as conn:
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []


def test_activity_failure_rolls_back_ticket_mutations(workspace):
    """A database failure during history insertion cannot leave an unlogged ticket."""
    c, _ = workspace
    ticket = create(c['employee1'])
    original = history(c['admin'], ticket)
    # Force a write failure at the event insert instead of mocking the service.
    with db() as conn:
        conn.execute("""CREATE TRIGGER test_reject_activity BEFORE INSERT ON ticket_activity
            BEGIN SELECT RAISE(ABORT, 'simulated history failure'); END""")
    with TestClient(app, raise_server_exceptions=False,
                    headers={'Origin': 'http://127.0.0.1:8002'},
                    cookies=c['admin'].cookies) as client:
        assert patch(client, ticket, status='Resolved').status_code == 500
        assert client.post('/api/tickets', json=PAYLOAD).status_code == 500
    assert history(c['admin'], ticket) == original
    rows = c['admin'].get('/api/tickets').json()
    assert len(rows) == 1 and rows[0]['id'] == ticket['id'] and rows[0]['status'] == 'Open'
