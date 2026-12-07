from fastapi.testclient import TestClient
from backend.app import main
from backend.app.core import config

def test_ticket_lifecycle(tmp_path, monkeypatch, login_as_admin):
    monkeypatch.setattr(config,'DB',tmp_path/'test.db')
    payload={'title':'Wi-Fi unavailable','requester':'Demo User','category':'Network','priority':'High','description':'Cannot connect to the office wireless network.'}
    with TestClient(main.app) as client:
        assert client.get('/').status_code==200
        for path in ['/static/js/app.js','/static/js/api.js','/static/js/utils.js','/static/css/style.css']:
            response = client.get("/", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/login"
        login_as_admin(client)
        assert client.get('/health').json()=={'status':'ok'}
        assert client.get('/api/tickets').json()==[]
        assert client.post('/api/tickets',json={**payload,'priority':'Invalid'}).status_code==422
        assert client.post('/api/tickets',json={**payload,'title':'  '}).status_code==422
        r=client.post('/api/tickets',json=payload)
        assert r.status_code==201
        t=r.json(); assert t['status']=='Open'
        for status in ['In progress','Resolved']:
            r=client.patch(f"/api/tickets/{t['id']}",json={'status':status,'priority':'High','assignee':'Technician A'})
            assert r.status_code==200 and r.json()['status']==status
        assert client.patch('/api/tickets/999',json={'status':'Open','priority':'Low'}).status_code==404
        with TestClient(main.app) as client:

        # Authenticate the new client session.
            login_as_admin(client)

        # Retrieve existing tickets.
        response = client.get("/api/tickets")

        assert response.status_code == 200

        saved = response.json()

        assert len(saved) == 1
        assert saved[0]["status"] == "Resolved"
        assert saved[0]["assignee"] == "Technician A"
