from datetime import date,timedelta
import io
import pytest
from app import db
from app.analytics import forecast
from app.weather import bill_period_average
from .conftest import csrf, register, add_building


def make_bill(i,usage=1000,temp=None,period=None):
    m=(i-1)%12+1;y=2025+(i-1)//12
    nxt=date(y+1,1,1) if m==12 else date(y,m+1,1)
    start=date(y,m,1)
    return {'id':i,'period_start':str(start),'period_end':str(nxt-timedelta(days=1)),
            'usage_kwh':usage,'total_kyd':usage*.34,'demand_kw':0,
            'outdoor_temp_c':temp,'is_demo':0}


def test_backtest_and_next_bill_range():
    rows=[make_bill(i,usage=850+i*20+((i%4)*40)) for i in range(1,15)]
    f=forecast(rows)
    assert f['backtest_count']>=3
    assert f['model_wape_pct'] is not None
    assert f['low_kwh']<=f['kwh']<=f['high_kwh']
    assert f['period_start']=='2026-03-01'
    assert f['trained_count']==14
    assert all('actual_kwh' in x for x in f['backtests'])
    assert f['weather_used'] is False


def test_temperature_needs_a_complete_valid_history():
    temps=[25,25,27,29,30,31,32,31,30,29,27,25]*2
    rows=[make_bill(i,usage=700+max(0,temps[i-1]-24)*100,temp=temps[i-1]) for i in range(1,25)]
    f=forecast(rows,expected_temp=34)
    assert f['weather_count']==24
    assert f['expected_temp_c']==34
    assert f['weather_used'] is True
    with pytest.raises(ValueError): forecast(rows,expected_temp=float('nan'))
    rows[2]['outdoor_temp_c']=None
    f2=forecast(rows,expected_temp=34)
    assert f2['weather_used'] is False
    assert any('Weather adjustment was not used' in x for x in f2['warnings'])


def test_overlaps_removed_and_does_not_leak_into_training():
    rows=[make_bill(i) for i in range(1,9)]
    duplicate=dict(rows[2],id=123,usage_kwh=50000)
    f=forecast(rows+[duplicate]);assert f['trained_count']==8
    assert f['excluded_count']==1


def test_weather_average_requires_90_pct_coverage():
    days={str(date(2025,1,1)+timedelta(days=i)):28.0 for i in range(31)}
    assert bill_period_average(days,'2025-01-01','2025-01-31')==28
    for i in range(5):days.pop(str(date(2025,1,1)+timedelta(days=i)))
    assert bill_period_average(days,'2025-01-01','2025-01-31') is None


def test_csv_import_and_tenant_isolation(client):
    register(client)
    add_building(client)
    bid=db.one('SELECT id FROM buildings')['id']
    token=csrf(client,'/bills')
    csv_data='period_start,period_end,usage_kwh,total_kyd,outdoor_temp_c\n2025-01-01,2025-01-31,1000,330,27.4\n2025-02-01,2025-02-28,1050,350,28.1\n'
    res=client.post('/bills/import-csv',data={'csrf':token,'building_id':bid},files={'csv_file':('history.csv',csv_data,'text/csv')})
    assert res.status_code==200 and 'Forecast Lab' in res.text
    rows=db.bills_for(1,bid);assert len(rows)==2 and rows[0]['outdoor_temp_c']==27.4
    res=client.post('/bills/import-csv',data={'csrf':token,'building_id':bid},files={'csv_file':('history.csv',csv_data,'text/csv')})
    assert res.status_code==200 and len(db.bills_for(1,bid))==2
    assert client.get('/forecast-lab').status_code==200
    client.post('/logout',data={'csrf':token})
    register(client,'second@example.com','Other company')
    res=client.post('/bills/import-csv',data={'csrf':csrf(client,'/buildings'),'building_id':bid},files={'csv_file':('h.csv',csv_data,'text/csv')})
    assert res.status_code==404


def test_weather_enrichment_uses_selected_building_and_does_not_store_coordinates(client,monkeypatch):
    register(client);add_building(client)
    bid=db.one('SELECT id FROM buildings')['id']
    bill=make_bill(1)
    with db.connect() as con:
        con.execute('INSERT INTO bills(building_id,period_start,period_end,usage_kwh,total_kyd) VALUES(?,?,?,?,?)',
                    (bid,bill['period_start'],bill['period_end'],1000,300))
    def fake(lat,lon,start,end):
        assert (lat,lon)==(19.3,-81.4)
        return {str(date(2025,1,1)+timedelta(days=i)):28.0 for i in range(31)}
    monkeypatch.setattr('app.main.weather.historic_daily',fake)
    res=client.post('/forecast/weather-sync',data={'csrf':csrf(client,'/bills'),'building_id':bid,'lat':'19.3','lon':'-81.4'})
    assert res.status_code==200
    assert db.bills_for(1,bid)[0]['outdoor_temp_c']==28.0
    assert db.bills_for(1,bid)[0]['weather_source']=='Open-Meteo historical reanalysis'
    assert '19.3' not in str(dict(db.bills_for(1,bid)[0]))
