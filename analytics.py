"""Deterministic energy calculations and transparent time-series forecasting."""
from __future__ import annotations
from datetime import date, timedelta
from statistics import mean, pstdev
import math
import numpy as np


def money(value: float | None):
    return f"CI${(value or 0):,.2f}"

def number(value: float | None):
    return f"{(value or 0):,.0f}"

def days_in_bill(bill) -> int:
    """Inclusive billing dates; avoid zero-day divisions."""
    return max(1, (date.fromisoformat(bill['period_end']) - date.fromisoformat(bill['period_start'])).days + 1)

def metrics(bills, building=None):
    rows = sorted([dict(b) for b in bills], key=lambda r: (r['period_end'],r['id']))
    total_kwh = sum(b['usage_kwh'] for b in rows)
    total_cost = sum(b['total_kyd'] for b in rows)
    last = rows[-1] if rows else None
    previous = rows[-2] if len(rows) >= 2 else None
    delta_kwh = ((last['usage_kwh'] / previous['usage_kwh'] -1)*100) if last and previous and previous['usage_kwh'] else None
    delta_cost = ((last['total_kyd'] / previous['total_kyd'] -1)*100) if last and previous and previous['total_kyd'] else None
    threshold = float(building['alert_pct']) if building else 20
    alerts = []
    if len(rows) >= 4:
        baseline = mean(b['usage_kwh'] / days_in_bill(b) for b in rows[-4:-1])
        recent_rate = last['usage_kwh'] / days_in_bill(last)
        if baseline > 0 and recent_rate > baseline * (1 + threshold / 100):
            alerts.append({'level':'warning','title':'Unusual energy consumption',
             'detail':f"Latest daily usage is {(recent_rate/baseline-1)*100:.1f}% above the preceding three-bill average. Check operating schedules and equipment."})
        prev_unit = [b['total_kyd']/b['usage_kwh'] for b in rows[-4:-1] if b['usage_kwh'] > 0]
        if prev_unit and last['usage_kwh'] > 0:
            latest_unit = last['total_kyd']/last['usage_kwh']
            if latest_unit > mean(prev_unit)*1.20:
                alerts.append({'level':'warning','title':'Higher effective cost per kWh',
                 'detail':'The latest bill has an effective unit cost more than 20% above the previous three-bill average. Review the bill breakdown and tariffs.'})
    return dict(rows=rows,total_kwh=total_kwh,total_cost=total_cost,count=len(rows),last=last,
        delta_kwh=delta_kwh,delta_cost=delta_cost,unit_cost=(total_cost/total_kwh if total_kwh else None),alerts=alerts)

def _next_month(year:int, month:int):
    return (year+1,1) if month==12 else (year,month+1)

def forecast(bills, building=None, *, expected_temp=None):
    """Validated one-bill-ahead forecast; see forecast_lab for method and limitations."""
    from .forecast_lab import make_forecast
    return make_forecast(bills, building, expected_temp=expected_temp)

def recommendations(bills, building):
    data = metrics(bills,building)
    if not data['rows']:
        return [{'title':'Add your first electricity bill','detail':'Enter at least three monthly bills to unlock forecasts and trend-based findings.','tag':'Start here'}]
    r = data['rows']
    monthly = mean(b['usage_kwh'] for b in r[-min(len(r),6):])
    unit = data['unit_cost'] or 0
    suggestions=[]
    if len(r)>=4:
        base = mean(b['usage_kwh']/days_in_bill(b) for b in r[-4:-1]); latest = r[-1]['usage_kwh']/days_in_bill(r[-1])
        if base and latest>base*1.15:
            suggestions.append({'title':'Investigate recent usage growth','tag':'Priority',
              'detail':f'The latest bill uses {(latest/base-1)*100:.0f}% more electricity per day than the prior three-bill average. Check HVAC schedules, overnight loads and changes in operating hours.'})
    if building['operating_hours'] and building['operating_hours'] < 168:
        suggestions.append({'title':'Review energy use outside business hours','tag':'Operations',
          'detail':f"This building is listed as operating {building['operating_hours']:g} hours per week. Review AC setpoints, lights and equipment outside these hours; interval-meter data is needed to estimate overnight waste."})
    if any(b['demand_charge']>0 or b['demand_kw']>0 for b in r):
        suggestions.append({'title':'Manage maximum electricity demand','tag':'Demand',
          'detail':'Your bills indicate demand-related charges or readings. Review simultaneous equipment start-up; peak load data is necessary to quantify opportunities.'})
    if building['area_m2']:
        intensity = (monthly / building['area_m2'])
        suggestions.append({'title':'Measure energy intensity','tag':'Benchmark',
          'detail':f'Your recent average is {intensity:.1f} kWh/m² per billing cycle. Compare it with your own baseline or suitable like-for-like buildings; this is not a performance rating.'})
    suggestions.append({'title':'Test an HVAC efficiency improvement','tag':'Efficiency',
        'detail':'Inspect filter condition, thermostat schedules and maintenance records. Actual savings depend on site conditions and should be verified against meter data.'})
    suggested_cost = monthly*unit
    for pct in (5,10):
        suggestions.append({'title':f'{pct}% reduction scenario','tag':'Illustrative savings',
          'detail':f'If consumption falls by {pct}% with the same effective unit cost, the modeled reduction is about {money(suggested_cost*pct/100)} per billing cycle. Not a verified saving or a prediction.'})
    return suggestions

def bars_svg(rows, field='usage_kwh',width=880,height=240):
    if not rows: return '<div class="empty-chart">Upload bills to see your consumption chart.</div>'
    values=[max(0,float(r[field])) for r in rows[-12:]]
    labels=[date.fromisoformat(r['period_end']).strftime('%b %y') for r in rows[-12:]]
    w,h=width,height; max_val=max(values)*1.15 or 1; plot_h=h-64; n=len(values)
    step=(w-36)/n; bw=min(50,step*.55)
    s=[f'<svg class="energy-chart" viewBox="0 0 {w} {h}" role="img" aria-label="Last {n} billing periods">']
    for t in range(5):
        y=12+plot_h*t/4; v=max_val*(1-t/4)
        s.append(f'<line x1="22" x2="{w-12}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e6ebf3" stroke-dasharray="4 5"/>')
        s.append(f'<text x="22" y="{max(9,y-5):.1f}" fill="#98a4b7" font-size="10">{v:,.0f}</text>')
    from html import escape
    for i,(value,label) in enumerate(zip(values,labels)):
        x=22+step*i+(step-bw)/2; bh=value/max_val*plot_h; y=12+plot_h-bh
        s.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="5" fill="#4f75eb"><title>{escape(label)}: {value:,.1f}</title></rect>')
        s.append(f'<text x="{x+bw/2:.1f}" y="{h-16}" text-anchor="middle" font-size="11" fill="#6a7891">{escape(label)}</text>')
    return ''.join(s)+'</svg>'
