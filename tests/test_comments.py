"""Test ticket conversations against real authenticated roles and temporary storage."""

from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.database.connection import db, init_db
from test_ticket_permissions import workspace, create, patch


def url(ticket):
    """Build the conversation URL for the ticket under test."""
    return f"/api/tickets/{ticket['id']}/comments"


def post(client, ticket, body='A test message', **fields):
    """Submit a message with the caller's independent session."""
    return client.post(url(ticket), json={'body': body, **fields})


def test_conversation_roundtrip(workspace):
    """Owner, assigned technician and admin can exchange ordered public replies."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert patch(c['admin'], ticket, assignee_id=u['tech1']['id']).status_code == 200
    for name in ('employee1', 'tech1', 'admin'):
        response = post(c[name], ticket, f'  Message from {name}  ')
        assert response.status_code == 201, response.text
        row = response.json()
        assert row['body'] == f'Message from {name}'
        assert row['author_id'] == u[name]['id']
        assert row['author_role'] == u[name]['role']
        assert row['ticket_id'] == ticket['id'] and row['created_at']
    for name in ('employee1', 'tech1', 'admin'):
        response = c[name].get(url(ticket))
        assert response.status_code == 200
        assert [r['body'] for r in response.json()] == [f'Message from {n}' for n in ('employee1', 'tech1', 'admin')]


def test_conversation_isolation(workspace):
    """Unrelated employees and technicians cannot read or write a conversation."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert post(c['employee1'], ticket).status_code == 201
    for name in ('employee2', 'tech1', 'tech2'):
        assert c[name].get(url(ticket)).status_code == 404
        assert post(c[name], ticket).status_code == 404
    assert c['admin'].get('/api/tickets/999999/comments').status_code == 404
    with TestClient(app, headers={'Origin': 'http://127.0.0.1:8002'}) as anon:
        assert anon.get(url(ticket)).status_code == 401
        assert post(anon, ticket).status_code == 401


def test_reassignment_and_revocation(workspace):
    """Access follows current assignment, and deactivated users lose access."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert patch(c['admin'], ticket, assignee_id=u['tech1']['id']).status_code == 200
    assert post(c['tech1'], ticket).status_code == 201
    assert patch(c['admin'], ticket, assignee_id=u['tech2']['id']).status_code == 200
    assert c['tech1'].get(url(ticket)).status_code == 404
    assert post(c['tech1'], ticket).status_code == 404
    assert len(c['tech2'].get(url(ticket)).json()) == 1
    assert c['admin'].patch(f"/api/users/{u['tech2']['id']}", json={'is_active': False}).status_code == 200
    assert c['tech2'].get(url(ticket)).status_code == 401


def test_comment_validation(workspace):
    """Reject forged author IDs, internal flags, empty messages and oversized bodies."""
    c, u = workspace
    ticket = create(c['employee1'])
    for body in ('', '   ', 'x' * 3001, 42, None):
        assert post(c['employee1'], ticket, body).status_code == 422
    for fields in ({'author_id': u['admin']['id']}, {'author_role': 'admin'}, {'internal': True}):
        assert post(c['employee1'], ticket, **fields).status_code == 422
    assert c['admin'].get(url(ticket)).json() == []


def test_persistence_pagination_and_immutability(workspace):
    """Messages survive repeated initialization and can be paged without edits."""
    c, u = workspace
    ticket = create(c['employee1'])
    first = post(c['employee1'], ticket, 'First').json()
    second = post(c['admin'], ticket, 'Second').json()
    init_db()
    assert c['admin'].get(url(ticket), params={'limit': 1}).json() == [first]
    assert c['admin'].get(url(ticket), params={'after_id': first['id']}).json() == [second]
    assert c['admin'].patch(f"{url(ticket)}/{first['id']}", json={'body': 'Edited'}).status_code in (404, 405)
    assert c['admin'].delete(f"{url(ticket)}/{first['id']}").status_code in (404, 405)
    with db() as conn:
        assert conn.execute('SELECT COUNT(*) FROM ticket_comments').fetchone()[0] == 2


def test_legacy_ticket_conversation(workspace):
    """Historical display names alone do not give access to ticket messages."""
    c, u = workspace
    with db() as conn:
        cur = conn.execute('''INSERT INTO tickets (title, requester, category, priority,
            description, assignee, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
            ('Legacy', u['employee1']['full_name'], 'Network', 'High', 'Old issue',
             u['tech1']['full_name'], '2026-01-01', '2026-01-01'))
        ticket = {'id': cur.lastrowid}
    assert post(c['admin'], ticket).status_code == 201
    assert c['employee1'].get(url(ticket)).status_code == 404
    assert c['tech1'].get(url(ticket)).status_code == 404
    assert patch(c['admin'], ticket, requester_id=u['employee1']['id']).status_code == 200
    assert len(c['employee1'].get(url(ticket)).json()) == 1
