import re
from app import db
from app.device_catalog import estimate_kwh, summarize_devices, BY_KEY
from tests.conftest import register, add_building


def test_cost_model_respects_watts_duty_quantity():
    # 150W refrigerator, 24 hours plugged in, runs 1/3 of time, 30 days.
    energy=estimate_kwh(watts=150,hours_day=24,days_month=30,duty_factor=1/3,quantity=1)
    assert abs(energy-36.0)<1e-9
    assert abs(energy*.33-11.88)<1e-9
    assert BY_KEY['d05']['name']=='Refrigerator'


def test_device_library_add_rate_edit_export_delete(client):
    register(client);token=add_building(client)
    initial=client.get('/devices')
    assert initial.status_code==200
    assert 'Device library' in initial.text and 'Split-unit air conditioner' in initial.text
    # Typical fridge preset: 150 W * 24 * 30 * 0.33 / 1000 = 35.64 kWh
    r=client.post('/devices',data={'csrf':token,'building_id':1,'preset_key':'d05'})
    assert r.status_code==200
    saved=client.get('/devices')
    assert 'Refrigerator' in saved.text
    assert 'CI$11.76' in saved.text  # 35.64 * 0.33 = 11.7612
    assert len(db.devices_for(1,1))==1
    r=client.post('/devices/rate',data={'csrf':token,'building_id':1,'device_rate':'.5'})
    assert r.status_code==200
    assert 'CI$17.82' in r.text
    device_id=db.devices_for(1,1)[0]['id']
    fields={'csrf':token,'name':'Main refrigerator','segment':'Home','group_name':'Kitchen','zone':'Back kitchen',
            'voltage':'120','watts':'100','hours_day':'24','days_month':'30','duty_pct':'50','quantity':'2'}
    r=client.post(f'/devices/{device_id}/edit',data=fields)
    assert r.status_code==200
    assert 'Main refrigerator' in r.text
    assert 'CI$36.00' in r.text # 100 W *24h *30d *.5 *2 /1000 *.5
    export=client.get('/devices/csv')
    assert export.status_code==200
    assert 'Main refrigerator' in export.text
    assert '36.0' in export.text
    r=client.post(f'/devices/{device_id}/delete',data={'csrf':token})
    assert r.status_code==200
    assert len(db.devices_for(1,1))==0


def test_devices_isolation_viewer_and_security(client):
    register(client);token=add_building(client)
    client.post('/devices',data={'csrf':token,'building_id':1,'preset_key':'d05'})
    device_id=db.devices_for(1,1)[0]['id']
    # Can't add a made-up catalog key; can't request impossible schedules.
    assert client.post('/devices',data={'csrf':token,'building_id':1,'preset_key':'bogus'}).status_code==422
    assert client.post('/devices',data={'csrf':token,'building_id':1,'name':'bad','segment':'Home','group_name':'Kitchen',
      'hours_day':'25','days_month':'30','watts':'500','voltage':'120','quantity':'1','duty_pct':'100'}).status_code==422
    assert client.post('/devices/rate',data={'building_id':1,'device_rate':'0.5'}).status_code==403
    client.post('/logout',data={'csrf':token})
    register(client,email='other@example.com',company='Another company',name='Other owner')
    assert db.get_device(2,device_id) is None
    assert client.get('/devices').status_code==200
    assert 'Refrigerator</h4>' not in client.get('/devices').text  # Catalog still visible
    assert client.post(f'/devices/{device_id}/delete',data={'csrf':token}).status_code==404
    assert client.post(f'/devices/{device_id}/edit',data={'csrf':token}).status_code==404


def test_viewer_cannot_change_device_inventory(client):
    register(client);token=add_building(client)
    client.post('/devices',data={'csrf':token,'building_id':1,'preset_key':'d05'})
    r=client.post('/team/invite',data={'csrf':token,'email':'viewdevice@example.com','role':'viewer'})
    match=re.search(r'value="([^"]+/join/[^"]+)"',r.text)
    assert match
    from urllib.parse import urlparse
    join=urlparse(match.group(1)).path
    client.get(join)
    assert client.post(join,data={'csrf':token,'name':'Viewer','password':'viewer-password-123'}).status_code==200
    assert client.get('/devices').status_code==200
    assert client.post('/devices',data={'csrf':token,'building_id':1,'preset_key':'d06'}).status_code==403
    assert client.post('/devices/rate',data={'csrf':token,'building_id':1,'device_rate':'.33'}).status_code==403
    assert client.post('/meter/start',data={'csrf':token,'building_id':1}).status_code==403
    assert client.post('/meter/device/1/toggle',data={'csrf':token}).status_code==403


def test_existing_building_schema_migration(tmp_path,monkeypatch):
    import sqlite3
    path=tmp_path/'old.db'
    with sqlite3.connect(path) as con:
        con.execute('CREATE TABLE buildings(id INTEGER PRIMARY KEY, company_id INTEGER NOT NULL, name TEXT)')
        con.execute("INSERT INTO buildings(id,company_id,name) VALUES(1,1,'Old property')")
    monkeypatch.setattr(db,'DB_PATH',path)
    db.init_db()
    with db.connect() as con:
        assert con.execute('SELECT device_rate FROM buildings WHERE id=1').fetchone()['device_rate']==.33
        assert con.execute('SELECT name FROM sqlite_master WHERE name="devices"').fetchone()
