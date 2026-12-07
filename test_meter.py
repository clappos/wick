"""The running meter must never silently fabricate physical meter readings."""
from datetime import datetime, timedelta, timezone
from app import db, meter
from tests.conftest import register, add_building


def test_meter_running_energy_and_price_changes(client):
    register(client);token=add_building(client)
    client.post('/devices',data={'csrf':token,'building_id':1,'preset_key':'d18'})
    with db.connect() as con:
        con.execute('UPDATE devices SET watts=1000,duty_factor=1,quantity=1 WHERE building_id=1')
        con.execute('UPDATE buildings SET device_rate=.33 WHERE id=1')
    t=datetime(2026,12,1,12,tzinfo=timezone.utc)
    with db.connect() as con:
        meter.action(con,1,'start',now=t)
        # An 'off' device consumes zero modeled energy even while tracking.
        snap=meter.settle(con,1,now=t+timedelta(hours=1))
        assert snap['kwh']==0
        assert snap['active_seconds']==3600
        con.execute('UPDATE devices SET is_on=1 WHERE building_id=1')
        snap=meter.settle(con,1,now=t+timedelta(hours=2))
        assert snap['kwh']==1
        assert abs(snap['cost']-.33)<1e-8
        con.execute('UPDATE buildings SET device_rate=.5 WHERE id=1')
        snap=meter.settle(con,1,now=t+timedelta(hours=3))
        assert snap['kwh']==2
        assert abs(snap['cost']-.83)<1e-8
        meter.action(con,1,'pause',now=t+timedelta(hours=3))
        paused=meter.snapshot(con.execute('SELECT * FROM buildings WHERE id=1').fetchone(),
                              con.execute('SELECT * FROM devices WHERE building_id=1').fetchall(),
                              now=t+timedelta(hours=4))
        assert paused['kwh']==2 and abs(paused['cost']-.83)<1e-8
        assert paused['active_seconds']==10800
        meter.action(con,1,'reset',now=t+timedelta(hours=4))
        reset=meter.snapshot(con.execute('SELECT * FROM buildings WHERE id=1').fetchone(),[],now=t+timedelta(hours=5))
        assert reset['kwh']==0 and reset['cost']==0 and not reset['running']


def test_dashboard_profile_and_meter_endpoints(client):
    register(client,name='Alex Sample');token=add_building(client)
    homepage=client.get('/dashboard')
    assert 'Good' in homepage.text or 'Welcome back' in homepage.text
    assert 'Your running meter' in homepage.text
    assert 'SIMULATED' in homepage.text
    assert 'Manage devices' not in homepage.text # none added
    assert client.post('/profile',data={'csrf':token,'building_id':1,'nickname':'Lex',
                       'accent':'mint','monthly_budget':'350'}).status_code==200
    updated=client.get('/dashboard')
    assert 'Lex' in updated.text and 'data-accent="mint"' in updated.text
    assert 'CI$350.00' in updated.text
    assert client.post('/profile',data={'csrf':token,'building_id':99,'nickname':'bad',
                       'accent':'blue','monthly_budget':'100'}).status_code==404
    assert client.post('/profile',data={'csrf':token,'building_id':1,'nickname':'bad',
                       'accent':'ultraviolet','monthly_budget':'100'}).status_code==422
    client.post('/devices',data={'csrf':token,'building_id':1,'preset_key':'d18'})
    device=db.devices_for(1,1)[0]
    assert not device['is_on']
    assert client.post(f'/meter/device/{device["id"]}/toggle',data={'csrf':'invalid'}).status_code==403
    assert client.post(f'/meter/device/{device["id"]}/toggle',data={'csrf':token,'back':'dashboard'}).status_code==200
    assert db.get_device(1,device['id'])['is_on']==1
    assert client.post('/meter/start',data={'csrf':token,'building_id':1}).status_code==200
    met=client.get('/api/meter?building_id=1').json()
    assert met['running'] and met['watts']>0 and met['is_estimate']
    assert client.post('/meter/pause',data={'csrf':token,'building_id':1}).status_code==200
    assert not client.get('/api/meter?building_id=1').json()['running']
    assert client.post('/meter/reset',data={'csrf':token,'building_id':1}).status_code==200
    assert client.get('/api/meter?building_id=1').json()['kwh']==0
    assert client.get('/api/meter?building_id=123').status_code==404


def test_other_company_cannot_operate_meter_or_read_goal(client):
    register(client);token=add_building(client)
    client.post('/profile',data={'csrf':token,'building_id':1,'nickname':'Private',
                       'accent':'violet','monthly_budget':'400'})
    client.post('/devices',data={'csrf':token,'building_id':1,'preset_key':'d18'})
    old_id=db.devices_for(1,1)[0]['id']
    client.post('/logout',data={'csrf':token})
    register(client,email='second@example.com',name='Other Owner',company='Elsewhere')
    other_token=add_building(client,'Other Building')
    assert client.get('/api/meter?building_id=1').status_code==404
    assert client.post('/meter/start',data={'csrf':other_token,'building_id':1}).status_code==404
    assert client.post('/meter/device/'+str(old_id)+'/toggle',data={'csrf':other_token}).status_code==404
    assert 'Private' not in client.get('/dashboard').text
    assert 'CI$400.00' not in client.get('/dashboard').text
