from app.analytics import forecast,metrics,recommendations,days_in_bill

class Record(dict): pass

def record(i,kwh=5000,cost=1550):
    from datetime import date,timedelta
    y=2025+(i-1)//12;m=(i-1)%12+1
    nexty,nextm=(y+1,1) if m==12 else (y,m+1)
    return Record(id=i,period_start=date(y,m,1).isoformat(),period_end=(date(nexty,nextm,1)-timedelta(days=1)).isoformat(),usage_kwh=kwh,total_kyd=cost,demand_kw=0,demand_charge=0,other_charge=0,energy_charge=0,fuel_charge=0,is_demo=0)

def test_forecast_requires_three():
    assert forecast([]) is None
    assert forecast([record(1),record(2)]) is None

def test_forecast_uses_30_day_seasonal_normalization():
    r=[record(i,3000 + i*100) for i in range(1,7)]
    f=forecast(r)
    assert f['kwh']>0 and f['cost']>0
    assert f['low_kwh'] <= f['kwh'] <= f['high_kwh']
    assert f['method'].startswith('Weighted')

def test_advanced_forecast():
    r=[record(i,4000 + (i%3)*120) for i in range(1,15)]
    f=forecast(r)
    assert f['method'].startswith('Regularized')
    assert f['kwh']>0

def test_daily_rate_adjusts_for_month_length():
    r=[record(i,3000) for i in range(1,5)]
    assert days_in_bill(r[1])==28
    assert days_in_bill(r[2])==31
    m=metrics(r,{'alert_pct':5})
    assert m['count']==4
    assert m['unit_cost']==1550/3000


def test_savings_are_marked_illustrative():
    building={'alert_pct':20,'area_m2':800,'operating_hours':70,'name':'Hotel'}
    insights=recommendations([record(i) for i in range(1,6)],building)
    assert any('Illustrative' in x['tag'] for x in insights)
    assert any('not a verified saving' in x['detail'].lower() for x in insights)
