"""Exercise SLA rules with isolated real accounts and a deterministic UTC clock."""

from datetime import datetime, timedelta, timezone
import sqlite3

import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.database.connection import db, init_db
from backend.app.services import ticket_service, comment_service, sla_tracking
from test_ticket_permissions import workspace, create, patch


POLICIES = '/api/sla/policies'
LIST = '/api/sla/tickets'


@pytest.fixture
def clock(monkeypatch):
    """Advance server-side timestamps without sleeping or changing session expiry."""
    start = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    current = [start]

    def stamp():
        return current[0].isoformat(timespec='seconds')

    def advance(minutes=0, seconds=0):
        current[0] += timedelta(minutes=minutes, seconds=seconds)
        return stamp()

    for service in (ticket_service, comment_service, sla_tracking):
        monkeypatch.setattr(service, 'now', stamp)
    return advance


def url(ticket):
    return f"/api/tickets/{ticket['id']}/sla"


def get(client, ticket):
    response = client.get(url(ticket))
    assert response.status_code == 200, response.text
    return response.json()


def reply(client, ticket):
    return client.post(f"/api/tickets/{ticket['id']}/comments", json={'body': 'Support reply'})


def set_policy(client, priority='High', **targets):
    return client.put(f'{POLICIES}/{priority}', json=targets)


def test_default_policies_and_access(workspace):
    """Only administrators can read or change policies; startup provides four defaults."""
    c, u = workspace
    policies = c['admin'].get(POLICIES)
    assert policies.status_code == 200
    assert [(p['priority'], p['response_minutes'], p['resolution_minutes'])
            for p in policies.json()] == [
        ('Urgent', 15, 240), ('High', 60, 480), ('Medium', 240, 1440), ('Low', 480, 4320)
    ]
    for role in ('employee1', 'tech1'):
        assert c[role].get(POLICIES).status_code == 403
        assert set_policy(c[role], response_minutes=30, resolution_minutes=60).status_code == 403
    with TestClient(app, headers={'Origin': 'http://127.0.0.1:8002'}) as anon:
        assert anon.get(POLICIES).status_code == 401
        assert anon.get(LIST).status_code == 401


def test_policy_validation(workspace):
    """Reject invalid units, extra fields, impossible targets and unclassified policies."""
    c, _ = workspace
    for payload in (
        {'response_minutes': 0, 'resolution_minutes': 10},
        {'response_minutes': 10, 'resolution_minutes': 9},
        {'response_minutes': True, 'resolution_minutes': 20},
        {'response_minutes': '10', 'resolution_minutes': 20},
        {'response_minutes': 1, 'resolution_minutes': 525601},
        {'response_minutes': 10},
        {'response_minutes': 10, 'resolution_minutes': 20, 'updated_by': 99},
    ):
        assert set_policy(c['admin'], **payload).status_code == 422
    assert set_policy(c['admin'], 'Pending triage', response_minutes=10, resolution_minutes=20).status_code == 422


def test_pending_triage_starts_at_classification(workspace, clock):
    """An employee's unclassified request has no deadline until admin triage."""
    c, _ = workspace
    ticket = create(c['employee1'])
    pending = get(c['employee1'], ticket)
    assert pending['tracking_status'] == 'pending_triage'
    assert pending['started_at'] is None and pending['response_status'] == 'not_started'
    now = clock(minutes=90)
    assert patch(c['admin'], ticket, category='Network', priority='High').status_code == 200
    row = get(c['employee1'], ticket)
    assert row['started_at'] == now
    assert row['response_due_at'] == '2026-12-20T14:30:00+00:00'
    assert row['resolution_due_at'] == '2026-12-20T21:30:00+00:00'
    assert row['response_status'] == row['resolution_status'] == 'pending'


def test_classified_creation_exact_deadlines(workspace, clock):
    """A classified request starts immediately; ticket creation is not a public reply."""
    c, u = workspace
    ticket = create(c['admin'], priority='Urgent', requester_id=u['employee1']['id'])
    row = get(c['admin'], ticket)
    assert row['started_at'] == ticket['created_at']
    assert row['response_due_at'] == '2026-12-20T12:15:00+00:00'
    assert row['resolution_due_at'] == '2026-12-20T16:00:00+00:00'
    assert row['first_response_at'] is None


def test_policy_edits_and_priority_changes_preserve_commitments(workspace, clock):
    """Existing deadlines are immutable; future SLA assignments use the new settings."""
    c, u = workspace
    ticket = create(c['admin'], priority='High')
    original = get(c['admin'], ticket)
    stamp = clock(minutes=5)
    result = set_policy(c['admin'], response_minutes=20, resolution_minutes=90)
    assert result.status_code == 200
    assert result.json()['updated_by'] == u['admin']['id']
    assert result.json()['updated_at'] == stamp
    assert patch(c['admin'], ticket, priority='Urgent').status_code == 200
    assert patch(c['admin'], ticket, priority='Pending triage').status_code == 200
    current = get(c['admin'], ticket)
    for key in ('started_at', 'response_due_at', 'resolution_due_at', 'policy_priority'):
        assert current[key] == original[key]
    assert current['ticket_priority'] == 'Pending triage'
    assert current['tracking_status'] == 'tracked'
    init_db()
    newer = get(c['admin'], create(c['admin'], priority='High'))
    assert newer['response_minutes'] == 20 and newer['resolution_minutes'] == 90
    assert newer['response_due_at'] == '2026-12-20T12:25:00+00:00'


def test_only_first_public_support_reply_counts(workspace, clock):
    """Requester messages, private notes, assignments and unauthorized replies are excluded."""
    c, u = workspace
    ticket = create(c['employee1'])
    assert patch(c['admin'], ticket, priority='Urgent', assignee_id=u['tech1']['id']).status_code == 200
    clock(minutes=5)
    assert reply(c['employee1'], ticket).status_code == 201
    assert reply(c['tech2'], ticket).status_code == 404
    assert c['tech1'].post(f"/api/tickets/{ticket['id']}/notes", json={'body': 'Internal finding'}).status_code == 201
    assert get(c['admin'], ticket)['first_response_at'] is None
    stamp = clock(minutes=10)
    result = reply(c['tech1'], ticket)
    assert result.status_code == 201
    assert get(c['employee1'], ticket)['first_response_at'] == result.json()['created_at'] == stamp
    assert get(c['admin'], ticket)['response_status'] == 'met'
    clock(minutes=1)
    assert reply(c['admin'], ticket).status_code == 201
    assert get(c['admin'], ticket)['first_response_at'] == stamp


def test_pretriage_reply_is_retained(workspace, clock):
    """Early support still counts even if the administrator has not classified the request."""
    c, _ = workspace
    ticket = create(c['employee1'])
    stamp = clock(minutes=5)
    assert reply(c['admin'], ticket).status_code == 201
    assert get(c['admin'], ticket)['first_response_at'] == stamp
    triage = clock(minutes=10)
    assert patch(c['admin'], ticket, priority='High').status_code == 200
    row = get(c['admin'], ticket)
    assert row['first_response_at'] == stamp and row['started_at'] == triage
    assert row['response_status'] == 'met'


def test_requester_staff_role_is_not_support_reply(workspace, clock):
    """Staff members opening a personal ticket cannot meet their own response commitment."""
    c, u = workspace
    ticket = create(c['tech1'])
    assert patch(c['admin'], ticket, priority='Urgent', assignee_id=u['tech1']['id']).status_code == 200
    assert reply(c['tech1'], ticket).status_code == 201
    assert get(c['admin'], ticket)['first_response_at'] is None
    assert reply(c['admin'], ticket).status_code == 201
    assert get(c['admin'], ticket)['response_status'] == 'met'


def test_overdue_and_late_completion(workspace, clock):
    """Evaluate deadlines on reads and freeze the result when the milestone is completed."""
    c, u = workspace
    ticket = create(c['admin'], priority='Urgent', requester_id=u['employee1']['id'])
    clock(minutes=15)
    assert get(c['admin'], ticket)['response_status'] == 'pending'
    clock(seconds=1)
    assert get(c['admin'], ticket)['response_status'] == 'overdue'
    assert reply(c['admin'], ticket).status_code == 201
    assert get(c['admin'], ticket)['response_status'] == 'breached'
    clock(minutes=225)
    assert get(c['admin'], ticket)['resolution_status'] == 'overdue'
    stamp = clock(seconds=1)
    assert patch(c['admin'], ticket, status='Resolved').status_code == 200
    assert get(c['admin'], ticket)['resolved_at'] == stamp
    assert get(c['admin'], ticket)['resolution_status'] == 'breached'
    clock(minutes=60)
    assert patch(c['admin'], ticket, status='Resolved').status_code == 200
    assert get(c['admin'], ticket)['resolved_at'] == stamp


def test_resolution_and_reopen(workspace, clock):
    """Closure without a public reply is missed; reopening retains original due dates."""
    c, u = workspace
    ticket = create(c['admin'], priority='Urgent', requester_id=u['employee1']['id'])
    original = get(c['admin'], ticket)
    clock(minutes=10)
    assert patch(c['admin'], ticket, status='Resolved').status_code == 200
    row = get(c['admin'], ticket)
    assert row['response_status'] == 'missed' and row['resolution_status'] == 'met'
    assert reply(c['admin'], ticket).status_code == 201
    assert get(c['admin'], ticket)['first_response_at'] is None
    clock(minutes=240)
    assert patch(c['admin'], ticket, status='Open').status_code == 200
    row = get(c['admin'], ticket)
    assert row['resolved_at'] is None and row['resolution_status'] == 'overdue'
    assert row['response_status'] == 'overdue'
    assert row['resolution_due_at'] == original['resolution_due_at']
    assert row['started_at'] == original['started_at']


def test_sla_visibility_and_pagination(workspace):
    """List and detail endpoints follow ticket RBAC, with consistent missing-resource errors."""
    c, u = workspace
    first = create(c['employee1'])
    second = create(c['employee2'])
    assert patch(c['admin'], first, priority='High', assignee_id=u['tech1']['id']).status_code == 200
    for role in ('employee1', 'tech1'):
        assert get(c[role], first)['ticket_id'] == first['id']
        assert c[role].get(url(second)).status_code == 404
        assert [r['ticket_id'] for r in c[role].get(LIST).json()] == [first['id']]
    assert c['tech2'].get(url(first)).status_code == 404
    assert c['tech2'].get(LIST).json() == []
    assert c['admin'].get(LIST, params={'limit': 1}).json()[0]['ticket_id'] == second['id']
    assert c['admin'].get(LIST, params={'before_id': second['id']}).json()[0]['ticket_id'] == first['id']
    assert c['admin'].get(LIST, params={'limit': 101}).status_code == 422
    assert c['admin'].get('/api/tickets/999999/sla').status_code == 404
    assert patch(c['admin'], first, assignee_id=u['tech2']['id']).status_code == 200
    assert c['tech1'].get(url(first)).status_code == 404
    assert get(c['tech2'], first)['ticket_id'] == first['id']


def test_legacy_ticket_is_not_backdated(workspace, clock):
    """Initialization is additive and old deadlines start only on explicit priority review."""
    c, _ = workspace
    with db() as conn:
        cur = conn.execute("""INSERT INTO tickets
            (title, requester, category, priority, description, created_at, updated_at)
            VALUES ('Legacy', 'Legacy owner', 'Network', 'High', 'Legacy description',
            '2026-01-01', '2026-01-01')""")
        ticket = {'id': cur.lastrowid}
    init_db()
    assert get(c['admin'], ticket)['tracking_status'] == 'not_tracked'
    assert patch(c['admin'], ticket, category='Access').status_code == 200
    assert get(c['admin'], ticket)['started_at'] is None
    stamp = clock(minutes=30)
    assert patch(c['admin'], ticket, priority='High').status_code == 200
    assert get(c['admin'], ticket)['started_at'] == stamp


def test_failed_milestone_rolls_back_comment(workspace, monkeypatch):
    """A public reply must not commit independently of a failed SLA milestone."""
    c, u = workspace
    ticket = create(c['admin'], priority='High', requester_id=u['employee1']['id'])

    def fail(*args):
        raise sqlite3.OperationalError('test-only injected failure')

    monkeypatch.setattr(sla_tracking, 'on_public_reply', fail)
    with pytest.raises(sqlite3.OperationalError):
        reply(c['admin'], ticket)
    assert c['admin'].get(f"/api/tickets/{ticket['id']}/comments").json() == []
    assert get(c['admin'], ticket)['first_response_at'] is None
