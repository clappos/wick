import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app import db
import app.main as main

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'pilot.db')
    monkeypatch.setattr(main,'UPLOAD_DIR',tmp_path/'uploads')
    main.UPLOAD_DIR.mkdir(exist_ok=True)
    db.init_db()
    with TestClient(main.app) as client:yield client

def csrf(client,path='/login'):
    import re,html
    r=client.get(path)
    found=re.search(r'name="csrf"\s+value="([^"]+)"',r.text)
    assert r.status_code==200,(r.status_code,r.text[:300])
    assert found
    return html.unescape(found.group(1))

def register(client,email='first@example.com',company='Island Group',name='First Owner'):
    token=csrf(client,'/register')
    r=client.post('/register',data={'csrf':token,'name':name,'company':company,'email':email,'password':'strong-password-123'})
    assert r.status_code==200,(r.status_code,r.text[:300]); assert 'Your buildings' in r.text
    return token

def add_building(client,name='Sample Property'):
    token=csrf(client,'/buildings')
    r=client.post('/buildings',data={'csrf':token,'name':name,'building_type':'Hotel','location':'West Bay','area_m2':'800','operating_hours':'100'})
    assert r.status_code==200,(r.status_code,r.text[:300]);assert name in r.text
    return token
