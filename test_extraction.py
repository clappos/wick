from app.extract import extract_values

def test_extracts_labeled_values():
    result=extract_values('''Billing period 01/10/2026 to 31/10/2026\nTotal consumption: 4,521 kWh\nAmount Due: CI$1,605.50\nPeak Demand: 19.5 kW''')
    assert result['usage_kwh']==4521
    assert result['total_kyd']==1605.50
    assert result['period_start']=='2026-10-01'
    assert result['period_end']=='2026-10-31'
    assert result['demand_kw']==19.5

def test_does_not_invent_missing_values():
    result=extract_values('Hello electricity customer')
    assert result['usage_kwh'] is None and result['total_kyd'] is None
