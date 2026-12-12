"""Exercise ticket ownership and least-privilege policies with separate sessions."""

from contextlib import ExitStack
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.core import config
from backend.app.database.connection import db

PASSWORD = 'ResolveDeskDummyPassword123!'
PAYLOAD = {'title': 'Network down',
           'description': 'Unable to access office network.'}


@pytest.fixture
def workspace(tmp_path, monkeypatch, login_as_admin):
    """Create isolated accounts with independent cookie jars and a temporary database."""
    monkeypatch.setattr(config, 'DB', tmp_path / 'permissions.db')
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, headers={"Origin": "http://127.0.0.1:8002"}))
        login_as_admin(admin)
        clients = {'admin': admin}
        users = {'admin': admin.get('/api/auth/me').json()['user']}
        for name, role in [('employee1', 'employee'), ('employee2', 'employee'),
                           ('tech1', 'technician'), ('tech2', 'technician')]:
            response = admin.post('/api/users', json={
                'username': name, 'full_name': name.title(), 'email': name + '@example.com',
                'password': PASSWORD, 'role': role,
            })
            assert response.status_code == 201, response.text
            users[name] = response.json()
            client = stack.enter_context(TestClient(app, headers={"Origin": "http://127.0.0.1:8002"}))
            assert client.post('/api/auth/login', json={'username': name, 'password': PASSWORD}).status_code == 200
            clients[name] = client
        yield clients, users


def create(client, **fields):
    """Create a ticket through its public endpoint, returning the stored row."""
    response = client.post('/api/tickets', json={**PAYLOAD, **fields})
    assert response.status_code == 201, response.text
    return response.json()


def ids(client):
    """Read authorized ticket IDs, checking the status before decoding the response."""
    response = client.get('/api/tickets')
    assert response.status_code == 200
    return {row['id'] for row in response.json()}


def patch(client, ticket, **fields):
    """Update a specific ticket using the caller's own session."""
    return client.patch(f"/api/tickets/{ticket['id']}", json=fields)


def test_employee_ownership_and_isolation(workspace):
    """Ignore forged names and reject forged owner IDs; employees see only their records."""
    c, u = workspace
    first = create(c['employee1'], requester='Employee2')
    second = create(c['employee2'])
    assert first['requester_id'] == u['employee1']['id']
    assert first['requester'] == u['employee1']['full_name']
    assert first['assignee_id'] is None
    for forged in (u['employee2']['id'], None, u['employee1']['id']):
        assert c['employee1'].post('/api/tickets', json={**PAYLOAD, 'requester_id': forged}).status_code == 403
    assert ids(c['employee1']) == {first['id']}
    assert ids(c['employee2']) == {second['id']}
    assert ids(c['admin']) == {first['id'], second['id']}
    for target in (first, second):
        assert patch(c['employee1'], target, status='Resolved').status_code == 403


def test_admin_create_and_link_requester(workspace):
    """Allow administrators to create on behalf of an active user and explicitly transfer ownership."""
    c, u = workspace
    ticket = create(c['admin'], requester_id=u['employee1']['id'])
    assert ticket['requester'] == u['employee1']['full_name']
    assert ids(c['employee1']) == {ticket['id']}
    response = patch(c['admin'], ticket, requester_id=u['employee2']['id'])
    assert response.status_code == 200
    assert response.json()['requester'] == u['employee2']['full_name']
    assert ids(c['employee1']) == set()
    assert ids(c['employee2']) == {ticket['id']}
    assert c['admin'].post('/api/tickets', json={**PAYLOAD, 'requester_id': 999999}).status_code == 422
    assert patch(c['admin'], ticket, requester_id=None).status_code == 422


def test_technician_visibility(workspace):
    """Technicians see owned and assigned records, never unrelated tickets or name-only assignments."""
    c, u = workspace
    assigned = create(c['employee1'])
    unrelated = create(c['employee2'])
    own = create(c['tech1'])
    legacy_label = create(c['admin'])
    assert patch(c['admin'], assigned, assignee_id=u['tech1']['id']).status_code == 200
    assert patch(c['admin'], legacy_label, assignee=u['tech1']['full_name']).status_code == 200
    assert ids(c['tech1']) == {assigned['id'], own['id']}
    assert ids(c['tech2']) == set()
    for target in (unrelated, own, legacy_label):
        assert patch(c['tech1'], target, status='Resolved').status_code == 404
    assert patch(c['tech2'], assigned, status='Resolved').status_code == 404


def test_technician_status_only(workspace):
    """An assigned technician can change status, but cannot change priority or either user relationship."""
    c, u = workspace
    ticket = create(c['employee1'])
    response = patch(c['admin'], ticket, assignee_id=u['tech1']['id'], category='Network', priority='High')
    assert response.status_code == 200
    assert response.json()['assignee'] == u['tech1']['full_name']
    for forbidden in ({'category': 'Hardware'}, {'priority': 'Low'}, {'assignee': 'Someone Else'}, {'assignee_id': None},
                      {'assignee_id': u['tech2']['id']}, {'requester_id': u['tech1']['id']}):
        assert patch(c['tech1'], ticket, status='Resolved', **forbidden).status_code == 403
    response = patch(c['tech1'], ticket, status='In progress')
    assert response.status_code == 200
    # The old form may send unchanged display fields alongside the status.
    response = patch(c['tech1'], ticket, status='Resolved', priority='High', assignee=u['tech1']['full_name'])
    assert response.status_code == 200
    row = response.json()
    assert row['status'] == 'Resolved' and row['priority'] == 'High'
    assert row['requester_id'] == u['employee1']['id'] and row['assignee_id'] == u['tech1']['id']


def test_reassignment_and_unassignment(workspace):
    """Access follows the current technician ID; free text cannot overwrite a linked assignment."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert patch(c['admin'], ticket, assignee_id=u['tech1']['id']).status_code == 200
    assert patch(c['admin'], ticket, assignee='Someone Else').status_code == 422
    assert patch(c['admin'], ticket, assignee_id=u['tech2']['id']).status_code == 200
    assert ids(c['tech1']) == set() and ids(c['tech2']) == {ticket['id']}
    assert patch(c['tech1'], ticket, status='Resolved').status_code == 404
    response = patch(c['admin'], ticket, assignee_id=None)
    assert response.status_code == 200
    assert response.json()['assignee_id'] is None and response.json()['assignee'] == ''
    assert ids(c['tech2']) == set()


def test_legacy_tickets_require_explicit_linking(workspace):
    """Historical names do not grant access; administrators can link records without losing data."""
    c, u = workspace
    with db() as conn:
        cur = conn.execute('''INSERT INTO tickets
            (title, requester, category, priority, description, assignee, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
            ('Legacy ticket', u['employee1']['full_name'], 'Network', 'High', 'Old description',
             u['tech1']['full_name'], '2026-01-01', '2026-01-01'))
        ticket = {'id': cur.lastrowid}
    assert ids(c['admin']) == {ticket['id']}
    assert ids(c['employee1']) == set() and ids(c['tech1']) == set()
    response = patch(c['admin'], ticket, requester_id=u['employee1']['id'], assignee_id=u['tech1']['id'])
    assert response.status_code == 200 and response.json()['description'] == 'Old description'
    assert ids(c['employee1']) == {ticket['id']} and ids(c['tech1']) == {ticket['id']}


def test_assignment_validation_and_deactivation(workspace):
    """Reject missing, non-technician and inactive assignment targets; revoked sessions lose access."""
    c, u = workspace
    ticket = create(c['employee1'])
    for invalid in (999999, u['employee2']['id'], u['admin']['id'], True, '1'):
        assert patch(c['admin'], ticket, assignee_id=invalid).status_code == 422
    assert patch(c['admin'], ticket, assignee_id=u['tech1']['id']).status_code == 200
    assert c['admin'].patch(f"/api/users/{u['tech1']['id']}", json={'is_active': False}).status_code == 200
    assert c['tech1'].get('/api/tickets').status_code == 401
    assert patch(c['admin'], ticket, assignee_id=u['tech1']['id']).status_code == 422
    assert patch(c['admin'], ticket, requester_id=u['tech1']['id']).status_code == 422
    assert ids(c['admin']) == {ticket['id']}


def test_reject_unrecognized_fields(workspace):
    """Prevent mass assignment of fields outside the schema."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert c['employee1'].post('/api/tickets', json={**PAYLOAD, 'assignee_id': u['tech1']['id']}).status_code == 422
    assert patch(c['admin'], ticket, title='New title').status_code == 422
    assert patch(c['admin'], ticket, status=None).status_code == 422


@pytest.mark.parametrize('role', ['employee1', 'tech1'])
def test_requesters_cannot_classify_tickets(workspace, role):
    """Non-admin requests receive neutral defaults and cannot supply triage fields."""
    c, u = workspace
    ticket = create(c[role])
    assert ticket['category'] == 'Unclassified'
    assert ticket['priority'] == 'Pending triage'
    assert ticket['status'] == 'Open'
    for fields in ({'category': 'Network'}, {'priority': 'Urgent'},
                   {'category': 'Unclassified', 'priority': 'Pending triage'}):
        assert c[role].post('/api/tickets', json={**PAYLOAD, **fields}).status_code == 403
    assert ids(c[role]) == {ticket['id']}


def test_admin_triage(workspace):
    """Admin can classify new or existing requests and preserve the verified owner."""
    c, u = workspace
    ticket = create(c['employee1'])
    result = patch(c['admin'], ticket, category='Access', priority='High', assignee_id=u['tech1']['id'])
    assert result.status_code == 200
    row = result.json()
    assert row['category'] == 'Access' and row['priority'] == 'High'
    assert row['requester_id'] == u['employee1']['id']
    assert row['assignee_id'] == u['tech1']['id']
    assert c['employee1'].get('/api/tickets').json()[0]['priority'] == 'High'
    assert patch(c['admin'], ticket, category='Invalid').status_code == 422
    explicit = create(c['admin'], category='Hardware', priority='Urgent')
    assert explicit['category'] == 'Hardware' and explicit['priority'] == 'Urgent'
    assert patch(c['tech1'], ticket, status='Resolved', category='Network').status_code == 403
    assert patch(c['tech1'], ticket, status='Resolved').status_code == 200
