"""Exercise security audit events, permissions, privacy and transaction durability."""

from datetime import datetime, timezone
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.database.connection import db, init_db
from backend.app.services.auth_service import hash_token
from backend.app.services import login_throttle
from test_ticket_permissions import workspace, create, patch, PASSWORD

URL = '/api/audit-logs'
ORIGIN = {'Origin': 'http://127.0.0.1:8002'}


def logs(client, **params):
    """Read administrator-only audit events with cache protection."""
    response = client.get(URL, params=params)
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    return response.json()


def test_verified_login_records_and_utc_time(workspace):
    """Every fixture login identifies the verified actor and has a UTC timestamp."""
    c, u = workspace
    events = logs(c['admin'], event_type='login_succeeded')
    assert len(events) == len(u)
    assert {e['actor_id'] for e in events} == {v['id'] for v in u.values()}
    for event in events:
        assert event['actor_id'] == event['target_user_id']
        assert event['outcome'] == 'success' and event['status_code'] == 200
        assert datetime.fromisoformat(event['created_at']).utcoffset() == timezone.utc.utcoffset(None)


def test_failed_login_throttle_and_invalid_payload(workspace, monkeypatch):
    """Distinguish wrong credentials, malformed data, and rate-limit rejection."""
    c, u = workspace
    monkeypatch.setattr(login_throttle, 'ACCOUNT_IP_LIMIT', 2)
    with TestClient(app, headers=ORIGIN) as anon:
        assert anon.post('/api/auth/login', json={'username':'employee1','password':'wrong'}).status_code == 401
        assert anon.post('/api/auth/login', json={'username':'employee1','password':PASSWORD}).status_code == 429
        assert anon.post('/api/auth/login', json={'username':'not-a-known-account','password':'wrong'}).status_code == 401
        assert anon.post('/api/auth/login', json={'username':'employee1','password':'x'*129}).status_code == 422
    failures = logs(c['admin'], event_type='login_failed')
    assert [e['status_code'] for e in failures] == [422,401,401]
    assert all(e['actor_id'] is None and e['outcome']=='denied' for e in failures)
    assert failures[-1]['target_user_id'] == u['employee1']['id']
    assert failures[1]['target_user_id'] is None
    throttled = logs(c['admin'], event_type='login_throttled')
    assert len(throttled)==1 and throttled[0]['target_user_id']==u['employee1']['id']


def test_rotation_and_logout(workspace):
    """Record actual session removals, not duplicate logout requests."""
    c, u = workspace
    person = c['employee1']
    old = person.cookies.get('resolvedesk_session')
    assert person.post('/api/auth/login', json={'username':'employee1','password':PASSWORD}).status_code == 200
    assert old != person.cookies.get('resolvedesk_session')
    with db() as conn:
        assert conn.execute('SELECT 1 FROM sessions WHERE token_hash=?',(hash_token(old),)).fetchone() is None
    assert person.post('/api/auth/logout').status_code==200
    assert person.post('/api/auth/logout').status_code==200
    for kind in ('session_rotated','logout'):
        events=logs(c['admin'],event_type=kind)
        assert len(events)==1 and events[0]['actor_id']==u['employee1']['id']


def test_account_events_and_revocation(workspace):
    """Track account creation, identity, role and activation; no-op updates add nothing."""
    c,u=workspace
    admin=c['admin']; target=u['tech1']['id']; path=f'/api/users/{target}'
    created=logs(admin,event_type='user_created')
    assert len(created)==4 and all(e['actor_id']==u['admin']['id'] for e in created)
    assert admin.patch(path,json={'full_name':'New display name','email':'changed@example.test',
                                 'role':'employee','is_active':False}).status_code == 200
    assert c['tech1'].get('/api/auth/me').status_code==401
    assert admin.patch(path,json={'is_active':True}).status_code==200
    before=logs(admin)
    assert admin.patch(path,json={'is_active':True,'role':'employee','full_name':'New display name'}).status_code==200
    assert logs(admin)==before
    relevant={e['event_type']:e for e in before if e['target_user_id']==target}
    for kind in ('user_created','user_updated','role_changed','account_deactivated','account_reactivated','sessions_revoked'):
        assert relevant[kind]['actor_id']==u['admin']['id']
    assert relevant['role_changed']['detail']=='Role changed: technician -> employee'
    assert relevant['user_updated']['detail']=='Updated fields: email, full_name'
    assert '1 session(s)' in relevant['sessions_revoked']['detail']


def test_logs_admin_only(workspace):
    """Technicians, employees and anonymous callers must not read security logs."""
    c,u=workspace
    for name in ('employee1','employee2','tech1','tech2'):
        response=c[name].get(URL)
        assert response.status_code==403
        assert 'login_succeeded' not in response.text
    with TestClient(app, headers=ORIGIN) as anon:
        assert anon.get(URL).status_code==401
    denied=logs(c['admin'],event_type='access_denied')
    assert {e['actor_id'] for e in denied}=={None,*[u[n]['id'] for n in ('employee1','employee2','tech1','tech2')]}
    assert all(e['route']==URL for e in denied)


def test_denied_ticket_and_csrf_events(workspace):
    """Capture denied operations and hidden/missing resources without raw request data."""
    c,u=workspace
    ticket=create(c['employee1'])
    assert patch(c['employee1'],ticket,status='Resolved').status_code==403
    assert c['tech2'].get(f"/api/tickets/{ticket['id']}/notes").status_code==404
    assert c['admin'].patch(f"/api/tickets/{ticket['id']}",json={'status':'Resolved'},
                            headers={'Origin':'https://untrusted.example/secret'}).status_code==403
    denied=logs(c['admin'],event_type='access_denied')
    assert [(e['status_code'],e['actor_id'],e['route']) for e in denied]==[
        (404,u['tech2']['id'],'/api/tickets/{ticket_id}/notes'),
        (403,u['employee1']['id'],'/api/tickets/{ticket_id}')]
    csrf=logs(c['admin'],event_type='csrf_rejected')
    assert len(csrf)==1 and csrf[0]['actor_id'] is None and csrf[0]['route']=='/api/*'
    assert 'untrusted.example' not in str(csrf)


def test_never_persist_credentials_or_untrusted_values(workspace):
    """Secrets are excluded from every audit column, including failed usernames and URL queries."""
    c,u=workspace
    secret='DO_NOT_RECORD_SECRET_123!'
    cookie=c['admin'].cookies.get('resolvedesk_session')
    with TestClient(app,headers=ORIGIN) as anon:
        assert anon.post('/api/auth/login',json={'username':secret,'password':secret},
                         headers={'X-Forwarded-For':'203.0.113.7'}).status_code==401
        assert anon.get('/api/users',params={'secret':secret}).status_code==401
    assert c['admin'].patch(f"/api/users/{u['employee1']['id']}",
                            json={'full_name':secret}).status_code==200
    response=c['admin'].get(URL)
    assert response.status_code==200
    with db() as conn:
        rows=[dict(r) for r in conn.execute('SELECT * FROM security_audit_logs')]
        hashes=[r[0] for r in conn.execute('SELECT password_hash FROM users')]
    combined=str(rows)+response.text
    for marker in (secret,cookie,hash_token(cookie),PASSWORD,'203.0.113.7',*hashes):
        assert marker not in combined


def test_server_client_ip_and_no_forged_header(workspace):
    """Use only a server-provided client address, not a supplied forwarded header."""
    c,u=workspace
    with TestClient(app,headers=ORIGIN,client=('192.0.2.15',12345)) as anon:
        assert anon.post('/api/auth/login',json={'username':'employee1','password':'wrong'},
                         headers={'X-Forwarded-For':'198.51.100.20'}).status_code==401
    event=logs(c['admin'],event_type='login_failed')[0]
    assert event['source_ip']=='192.0.2.15'


def test_pagination_filter_and_read_only(workspace):
    """Newest-first cursor pages are stable; no API writes or fabricated events."""
    c,u=workspace; admin=c['admin']
    original=logs(admin)
    assert len(original)>2
    first=logs(admin,limit=2)
    assert first==original[:2]
    assert logs(admin,before_id=first[-1]['id'])==original[2:]
    assert all(e['event_type']=='user_created' for e in logs(admin,event_type='user_created'))
    for params in ({'limit':0},{'limit':101},{'before_id':0},{'event_type':'forged'}):
        assert admin.get(URL,params=params).status_code==422
    for method in ('POST','PATCH','DELETE'):
        assert admin.request(method,URL,json={'event_type':'forged'}).status_code==405
    assert logs(admin)==original


def test_additive_migration_preserves_tickets_and_logs(workspace):
    """Restart safely with pre-existing ticket activity and audit records."""
    c,u=workspace
    ticket=create(c['employee1'])
    # Simulate a pre-sprint database. No existing historical events are fabricated.
    with db() as conn:
        conn.execute('DROP TABLE security_audit_logs')
    init_db()
    assert logs(c['admin'])==[]
    assert c['admin'].get(f"/api/tickets/{ticket['id']}/activity").json()[0]['event_type']=='created'
    assert c['employee1'].post('/api/auth/logout').status_code==200
    existing=logs(c['admin'])
    init_db()
    assert logs(c['admin'])==existing
    assert c['admin'].get('/api/tickets').json()[0]['id']==ticket['id']


def test_successful_mutations_roll_back_if_audit_fails(workspace):
    """An audit insert failure cannot leave an unlogged account or new session."""
    c,u=workspace
    with db() as conn:
        conn.execute("""CREATE TRIGGER reject_audit BEFORE INSERT ON security_audit_logs
            BEGIN SELECT RAISE(ABORT,'simulated audit failure'); END""")
        count=conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        sessions=conn.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]
    with TestClient(app,headers=ORIGIN,cookies=c['admin'].cookies,raise_server_exceptions=False) as client:
        assert client.post('/api/users',json={'username':'new_account','full_name':'New Account',
                            'email':'new@example.test','password':PASSWORD,'role':'employee'}).status_code==500
        assert client.patch(f"/api/users/{u['tech1']['id']}",json={'role':'employee'}).status_code==500
        assert client.post('/api/auth/login',json={'username':'employee1','password':PASSWORD}).status_code==500
    with db() as conn:
        assert conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]==count
        assert conn.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]==sessions
        assert conn.execute('SELECT role FROM users WHERE id=?',(u['tech1']['id'],)).fetchone()[0]=='technician'
    assert c['admin'].get('/api/auth/me').status_code==200
    assert c['tech1'].get('/api/auth/me').status_code==200


def test_rejection_remains_denied_if_audit_storage_fails(workspace, caplog):
    """If the log cannot be stored, preserve denial and emit a sanitized operational error."""
    c,u=workspace
    with db() as conn:
        conn.execute("""CREATE TRIGGER reject_audit BEFORE INSERT ON security_audit_logs
            BEGIN SELECT RAISE(ABORT,'simulated audit failure'); END""")
    assert c['employee1'].get(URL).status_code==403
    assert 'Security audit write failed for rejected request' in caplog.text
    assert 'simulated audit failure' not in caplog.text

def test_logout_revokes_even_if_audit_storage_fails(workspace, caplog):
    """Logout must not leave an active credential just because audit insertion failed."""
    c,u=workspace
    with db() as conn:
        conn.execute("""CREATE TRIGGER reject_audit BEFORE INSERT ON security_audit_logs
            BEGIN SELECT RAISE(ABORT,'simulated audit failure'); END""")
    token=c['employee2'].cookies.get('resolvedesk_session')
    assert c['employee2'].post('/api/auth/logout').status_code==200
    with db() as conn:
        assert conn.execute('SELECT 1 FROM sessions WHERE token_hash=?',
                            (hash_token(token),)).fetchone() is None
    assert c['employee2'].get('/api/auth/me').status_code==401
    assert 'retrying revocation' in caplog.text
