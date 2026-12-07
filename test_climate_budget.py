"""Temperature-adjusted costs, safety exclusions, and isolated seasonal settings."""
from datetime import datetime,timezone,timedelta
import pytest
from app import climate, db, spaces
from tests.conftest import csrf,register


def test_temperature_affects_cooling_but_not_fixed_load():
    space={'weather_month':7,'weather_temp_c':None,'device_rate':.33,'monthly_budget':30}
    ac=dict(name='Split-unit air conditioner',group_name='Cooling',watts=1400,hours_day=8,
        days_month=30,duty_factor=.55,quantity=1,heat_pct_per_c=.06,is_on=1)
    lamp=dict(ac,name='LED bulb',group_name='Lighting',watts=9,heat_pct_per_c=0)
    assert climate.outdoor_temp(space)==30
    assert climate.heat_factor(ac,space)==pytest.approx(1.18)
    assert climate.device_monthly_kwh(ac,space)==pytest.approx(1400*8*30*.55*1.18/1000)
    assert climate.heat_factor(lamp,space)==1
    winter=dict(space,weather_month=1)
    assert climate.device_monthly_kwh(ac,winter)<climate.device_monthly_kwh(ac,space)
    assert climate.device_monthly_kwh(lamp,winter)==climate.device_monthly_kwh(lamp,space)


def test_budget_actions_keep_essential_equipment_on():
    space={'weather_month':7,'weather_temp_c':35,'device_rate':.33,'monthly_budget':1}
    ac=dict(name='Split-unit air conditioner',group_name='Cooling',watts=1400,hours_day=10,
        days_month=30,duty_factor=.55,quantity=1,heat_pct_per_c=.06,is_on=1)
    fridge=dict(ac,name='Refrigerator',group_name='Kitchen',heat_pct_per_c=.03)
    tv=dict(ac,name='LED television',group_name='Living & tech',watts=125,hours_day=5,heat_pct_per_c=0)
    plan=climate.recommendations([ac,fridge,tv],space)
    assert plan['over_budget']>0
    assert plan['possible_savings']>0
    assert all(x['device']!='Refrigerator' for x in plan['actions'])
    assert any(x['may_unplug'] for x in plan['actions'] if x['device']=='LED television')
    assert all(0<=x['suggested_hours']<=x['previous_hours'] for x in plan['actions'])
    assert plan['gap_after']>=0


def test_season_update_is_scoped_and_settles_previous_meter(client):
    spaces.init()
    register(client)
    token=csrf(client,'/spaces?scope=personal')
    assert client.post('/spaces/devices',data={'csrf':token,'scope':'personal','preset_key':'d01'}).status_code==200
    uid=db.one('SELECT id FROM users WHERE email=?',('first@example.com',))
    user=db.one('SELECT * FROM users WHERE id=?',(uid['id'],))
    p=spaces.get_space(user,'personal');w=spaces.get_space(user,'industry')
    d=spaces.list_devices(p['id'])[0]
    assert d['heat_pct_per_c']==pytest.approx(.06)
    assert spaces.get_space(user,'industry')['weather_temp_c'] is None
    token=csrf(client,'/spaces?scope=personal')
    assert client.post(f'/spaces/devices/{d["id"]}/toggle',data={'csrf':token,'scope':'personal'}).status_code==200
    assert client.post('/spaces/meter/start',data={'csrf':token,'scope':'personal'}).status_code==200
    now=datetime.now(timezone.utc)
    with db.connect() as con:
        con.execute('UPDATE energy_spaces SET meter_updated_at=? WHERE id=?',((now-timedelta(hours=1)).isoformat(),p['id']))
    prior=client.get('/api/spaces/meter?scope=personal').json()
    assert prior['kwh']>0
    assert client.post('/spaces/climate',data={'csrf':token,'scope':'personal','weather_month':'7','weather_temp_c':'36'}).status_code==200
    p2=spaces.get_space(user,'personal');w2=spaces.get_space(user,'industry')
    assert p2['weather_temp_c']==36
    assert w2['weather_temp_c'] is None
    after=client.get('/api/spaces/meter?scope=personal').json()
    assert after['kwh']>=prior['kwh']-0.01
    assert after['watts']>prior['watts']
    assert 'When it gets hotter' in client.get('/spaces?scope=personal').text
    assert 'Stay on budget' in client.get('/spaces?scope=personal').text
    assert client.post('/spaces/climate',data={'csrf':token,'scope':'personal','weather_month':'7','weather_temp_c':'100'}).status_code==422
    assert client.post('/spaces/climate',data={'csrf':token,'scope':'personal','weather_month':'7.5','weather_temp_c':'30'}).status_code==422
