"""Personal/industry isolation, device CRUD, and metering tests for Wattsd Up."""
from datetime import datetime,timedelta,timezone
from app import db,spaces
from tests.conftest import csrf, register


def login(client,email,password='strong-password-123'):
    t=csrf(client,'/login')
    assert client.post('/login',data={'csrf':t,'email':email,'password':password}).status_code==200


def assert_page(client,url,text):
    r=client.get(url)
    assert r.status_code==200,(r.status_code,r.text[:300])
    assert text in r.text
    return r


def post(client,url,scope='personal',**kwargs):
    token=csrf(client,'/spaces?scope='+scope)
    return client.post(url,data={'csrf':token,'scope':scope,**kwargs})


def test_independent_spaces_crud_meter_and_privacy(client):
    spaces.init()
    register(client)
    assert_page(client,'/spaces?scope=personal','My home')
    assert_page(client,'/spaces?scope=industry','My workplace')
    p=post(client,'/spaces/devices',preset_key='d01')
    assert p.status_code==200
    assert_page(client,'/spaces?scope=personal','Split-unit air conditioner')
    assert 'Split-unit air conditioner' not in client.get('/spaces?scope=industry').text
    personal=client.get('/api/spaces/meter?scope=personal').json()
    assert personal['device_count']==1
    assert client.get('/api/spaces/meter?scope=industry').json()['device_count']==0
    assert post(client,'/spaces/devices',scope='industry',preset_key='d20').status_code==200
    assert_page(client,'/spaces?scope=industry','Work laptop')
    assert 'Work laptop' not in client.get('/spaces?scope=personal').text
    # Cannot insert an industry preset into a personal space.
    assert post(client,'/spaces/devices',preset_key='d20',scope='personal').status_code==422
    user=db.one('SELECT * FROM users WHERE email=?',('first@example.com',))
    p_space=spaces.get_space(user,'personal')
    i_space=spaces.get_space(user,'industry')
    p_id=db.one('SELECT id FROM space_devices WHERE space_id=?',(p_space['id'],))['id']
    i_id=db.one('SELECT id FROM space_devices WHERE space_id=?',(i_space['id'],))['id']
    # Never operate on another space's device by guessing its ID.
    assert post(client,f'/spaces/devices/{i_id}/delete',scope='personal').status_code==404
    assert post(client,f'/spaces/devices/{p_id}/toggle').status_code==200
    assert post(client,'/spaces/meter/start').status_code==200
    assert client.get('/api/spaces/meter?scope=personal').json()['watts']>0
    assert client.get('/api/spaces/meter?scope=industry').json()['watts']==0
    assert post(client,f'/spaces/devices/{p_id}/delete').status_code==200
    assert spaces.list_devices(p_space['id'])==[]
    assert len(spaces.list_devices(i_space['id']))==1
    # Cross-company data isolation.
    t=csrf(client,'/spaces')
    assert client.post('/logout',data={'csrf':t}).status_code==200
    register(client,email='other@example.com',company='Other Company')
    assert client.get('/api/spaces/meter?scope=industry').json()['device_count']==0


def test_settlement_preserves_historic_rates_and_toggles(client):
    spaces.init()
    register(client)
    post(client,'/spaces/devices',preset_key='d03')
    user=db.one('SELECT * FROM users WHERE email=?',('first@example.com',))
    space=spaces.get_space(user,'personal')
    device=spaces.list_devices(space['id'])[0]
    post(client,f'/spaces/devices/{device["id"]}/toggle')
    post(client,'/spaces/meter/start')
    # Set a known elapsed time without sleeping.
    past=datetime.now(timezone.utc)-timedelta(hours=1)
    with db.connect() as con:
        con.execute('UPDATE energy_spaces SET meter_updated_at=? WHERE id=?',(past.isoformat(),space['id']))
    before=client.get('/api/spaces/meter?scope=personal').json()
    assert .04<before['kwh']<.07 # 60 W fan * one hour
    assert post(client,'/spaces/preferences',space_name='Private apartment',monthly_budget='700',device_rate='0.40').status_code==200
    after=client.get('/api/spaces/meter?scope=personal').json()
    assert after['kwh']>=before['kwh']-.0002
    assert after['cost']>=before['cost']-.0002
    assert after['rate']==.4
    assert spaces.get_space(user,'industry')['device_rate']==.33
    assert_page(client,'/spaces?scope=personal','Private apartment')


def test_viewer_can_use_private_space_but_cannot_edit_company_space(client):
    spaces.init()
    register(client)
    user=db.one('SELECT * FROM users WHERE email=?',('first@example.com',))
    with db.connect() as con:
        con.execute("UPDATE users SET role='viewer' WHERE id=?",(user['id'],))
    assert post(client,'/spaces/devices',scope='personal',preset_key='d03').status_code==200
    assert post(client,'/spaces/devices',scope='industry',preset_key='d22').status_code==403


def test_savings_lab_and_scoped_csv_export(client):
    spaces.init()
    register(client)
    post(client,'/spaces/devices',scope='personal',preset_key='d03')
    post(client,'/spaces/devices',scope='industry',preset_key='d20')
    page=client.get('/spaces?scope=personal')
    assert page.status_code==200
    assert 'SAVINGS LAB' in page.text and 'ENERGY BREAKDOWN' in page.text
    assert 'Ceiling fan' in page.text
    personal=client.get('/spaces/export?scope=personal')
    assert personal.status_code==200 and 'text/csv' in personal.headers['content-type']
    assert 'Ceiling fan' in personal.text and 'Work laptop' not in personal.text
    industry=client.get('/spaces/export?scope=industry')
    assert 'Work laptop' in industry.text and 'Ceiling fan' not in industry.text
    assert client.get('/spaces/export?scope=unknown').status_code==404

def test_personal_csv_not_shared_with_company_member(client):
    spaces.init()
    register(client)
    post(client,'/spaces/devices',scope='personal',preset_key='d03')
    token=csrf(client,'/spaces')
    client.post('/logout',data={'csrf':token})
    register(client,email='different@example.com',company='Different Inc')
    assert 'Ceiling fan' not in client.get('/spaces/export?scope=personal').text
