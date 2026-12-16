"""Exercise private notes with real authenticated roles and temporary storage."""

from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.database.connection import db, init_db
from test_ticket_permissions import workspace, create, patch


def url(ticket):
    """Build the internal note URL."""
    return f"/api/tickets/{ticket['id']}/notes"


def post(client, ticket, body='Private finding', **fields):
    """Append a note using the caller's independent session."""
    return client.post(url(ticket), json={'body': body, **fields})


def test_note_roundtrip(workspace):
    """Administrators and assigned technicians can exchange private notes."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert patch(c['admin'], ticket, assignee_id=u['tech1']['id']).status_code == 200
    for name in ('admin', 'tech1'):
        response = post(c[name], ticket, f'  Note by {name}  ')
        assert response.status_code == 201, response.text
        row = response.json()
        assert row['body'] == f'Note by {name}'
        assert row['author_id'] == u[name]['id']
        assert row['author_role'] == u[name]['role']
        assert row['ticket_id'] == ticket['id'] and row['created_at']
    for name in ('admin', 'tech1'):
        response = c[name].get(url(ticket))
        assert response.status_code == 200
        assert [n['body'] for n in response.json()] == ['Note by admin', 'Note by tech1']


def test_note_access_isolation(workspace):
    """Employees, anonymous callers and unrelated technicians are denied."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert post(c['admin'], ticket).status_code == 201
    for name, expected in [('employee1', 403), ('employee2', 403), ('tech1', 404), ('tech2', 404)]:
        assert c[name].get(url(ticket)).status_code == expected
        assert post(c[name], ticket).status_code == expected
    with TestClient(app, headers={'Origin': 'http://127.0.0.1:8002'}) as anon:
        assert anon.get(url(ticket)).status_code == 401
        assert post(anon, ticket).status_code == 401
    assert c['admin'].get('/api/tickets/999999/notes').status_code == 404


def test_notes_never_in_public_conversation(workspace):
    """Public comments and ticket listings never contain internal note bodies."""
    c, u = workspace
    ticket = create(c['employee1'])
    marker = 'INTERNAL_ONLY_TEST_MARKER'
    assert post(c['admin'], ticket, marker).status_code == 201
    public_url = f"/api/tickets/{ticket['id']}/comments"
    assert c['employee1'].post(public_url, json={'body': 'Public reply'}).status_code == 201
    for name in ('employee1', 'admin'):
        response = c[name].get(public_url)
        assert response.status_code == 200
        assert [r['body'] for r in response.json()] == ['Public reply']
        listing = c[name].get('/api/tickets')
        assert listing.status_code == 200 and marker not in listing.text
    assert c['admin'].get(url(ticket)).json()[0]['body'] == marker


def test_assignment_changes_and_deactivation(workspace):
    """Access follows current assignment and active account status."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert patch(c['admin'], ticket, assignee_id=u['tech1']['id']).status_code == 200
    assert post(c['tech1'], ticket).status_code == 201
    assert patch(c['admin'], ticket, assignee_id=u['tech2']['id']).status_code == 200
    assert c['tech1'].get(url(ticket)).status_code == 404
    assert post(c['tech1'], ticket).status_code == 404
    assert len(c['tech2'].get(url(ticket)).json()) == 1
    assert patch(c['admin'], ticket, assignee_id=None).status_code == 200
    assert c['tech2'].get(url(ticket)).status_code == 404
    assert patch(c['admin'], ticket, assignee_id=u['tech2']['id']).status_code == 200
    assert c['admin'].patch(f"/api/users/{u['tech2']['id']}", json={'is_active': False}).status_code == 200
    assert c['tech2'].get(url(ticket)).status_code == 401
    assert len(c['admin'].get(url(ticket)).json()) == 1


def test_technician_ownership_is_not_assignment(workspace):
    """Personal requests and legacy display names do not grant private access."""
    c, u = workspace
    own = create(c['tech1'])
    assert post(c['admin'], own).status_code == 201
    assert c['tech1'].get(url(own)).status_code == 404
    assert post(c['tech1'], own).status_code == 404
    assert patch(c['admin'], own, assignee=u['tech1']['full_name']).status_code == 200
    assert c['tech1'].get(url(own)).status_code == 404
    assert patch(c['admin'], own, assignee_id=u['tech1']['id']).status_code == 200
    assert len(c['tech1'].get(url(own)).json()) == 1


def test_note_validation(workspace):
    """Reject malformed bodies and forged server-controlled metadata."""
    c, u = workspace
    ticket = create(c['employee1'])
    for body in ('', '   ', 'x' * 3001, 42, None):
        assert post(c['admin'], ticket, body).status_code == 422
    for fields in ({'author_id': u['tech1']['id']}, {'author_role': 'employee'}, {'public': True}, {'created_at': 'fake'}):
        assert post(c['admin'], ticket, **fields).status_code == 422
    assert c['admin'].get(url(ticket)).json() == []


def test_note_persistence_and_pagination(workspace):
    """Initialization preserves both message types; notes are append-only via API."""
    c, u = workspace
    ticket = create(c['employee1'])
    public_url = f"/api/tickets/{ticket['id']}/comments"
    assert c['employee1'].post(public_url, json={'body': 'Public message'}).status_code == 201
    first = post(c['admin'], ticket, 'First').json()
    second = post(c['admin'], ticket, 'Second').json()
    init_db()
    assert c['admin'].get(url(ticket), params={'limit': 1}).json() == [first]
    assert c['admin'].get(url(ticket), params={'after_id': first['id']}).json() == [second]
    assert c['admin'].get(url(ticket), params={'limit': 101}).status_code == 422
    assert c['admin'].get(url(ticket), params={'after_id': -1}).status_code == 422
    assert c['admin'].get(public_url).json()[0]['body'] == 'Public message'
    assert c['admin'].patch(f"{url(ticket)}/{first['id']}", json={'body': 'Edited'}).status_code in (404, 405)
    assert c['admin'].delete(f"{url(ticket)}/{first['id']}").status_code in (404, 405)
    with db() as conn:
        assert conn.execute('SELECT COUNT(*) FROM ticket_internal_notes').fetchone()[0] == 2
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []


def test_note_csrf_protection(workspace):
    """Existing origin validation also protects internal note writes."""
    c, u = workspace
    ticket = create(c['employee1'])
    response = c['admin'].post(url(ticket), json={'body': 'Blocked'}, headers={'Origin': 'https://untrusted.example'})
    assert response.status_code == 403
    assert c['admin'].get(url(ticket)).json() == []
