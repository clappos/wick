"""Transparent climate sensitivity and budget coaching for Wick.

All sample climate inputs, device sensitivities, and savings are editable modelling
assumptions. They are NOT current weather, appliance measurements, or CUC tariffs.
"""
from __future__ import annotations
from datetime import datetime

# Illustrative outdoor monthly temperature scenarios (°C), not official climate normals.
MONTH_TEMPS = (26, 26, 27, 28, 29, 30, 30, 30, 30, 29, 28, 27)
MONTH_NAMES = ('January','February','March','April','May','June','July','August','September','October','November','December')
REFERENCE_C = 27.0


def suggest_sensitivity(name, group=''):
    text=(name+' '+group).lower()
    if any(w in text for w in ('air conditioner','air conditioning',' a/c','aircon','cooling & comfort')):return .06
    if any(w in text for w in ('refrigerator','fridge','freezer','refrigeration','cold-room','water cooler')):return .03
    return 0.0


def is_essential(name,group=''):
    text=(name+' '+group).lower()
    return any(word in text for word in ('refrigerator','fridge','freezer','cold-room','server','security','medical','life support','network switch','wifi router','wi-fi router','water pump','fire pump','ventilation'))


def suitable_unplug(name,group=''):
    text=(name+' '+group).lower()
    if is_essential(name,group):return False
    return any(w in text for w in ('console','television','tv','monitor','printer','photocopier','desktop computer','coffee maker','microwave','charger','work laptop','computer'))


def outdoor_temp(space):
    month=int(space['weather_month'] or datetime.now().month)
    if not 1 <= month <= 12:month=datetime.now().month
    custom=space['weather_temp_c']
    return float(custom) if custom is not None else float(MONTH_TEMPS[month-1])


def heat_factor(device,space):
    # Avoid treating a fixed load (e.g. lamp) like a compressor.
    temp=outdoor_temp(space)
    sensitivity=float(device.get('heat_pct_per_c') or 0) if isinstance(device,dict) else float(device['heat_pct_per_c'])
    return max(.5,min(1.8,1 + sensitivity * (temp - REFERENCE_C)))


def device_monthly_kwh(device,space):
    return (float(device['watts']) * float(device['hours_day']) * float(device['days_month']) *
            float(device['duty_factor']) * int(device['quantity']) * heat_factor(device,space) / 1000)


def recommendations(devices,space):
    """Conservative greedy budget plan; never silently changes devices or schedules."""
    rate=float(space['device_rate'])
    cost=sum(device_monthly_kwh(d,space)*rate for d in devices)
    target=float(space['monthly_budget'])
    remaining=max(0,cost-target)
    rows=[]
    def score(d):
        return device_monthly_kwh(d,space)*rate
    for d in sorted(devices,key=score,reverse=True):
        name=d['name'];group=d['group_name'];hours=float(d['hours_day']);days=float(d['days_month'])
        if hours <= 0 or days <= 0 or remaining<=.001:continue
        if is_essential(name,group):continue
        monthly=score(d)
        # Limit reductions: cooling can't just be switched off; others to 50% generally.
        cooling=bool(suggest_sensitivity(name,group)>0)
        fraction=.2 if cooling else .5
        max_saving=monthly*fraction
        if max_saving<=0:continue
        wanted=min(remaining,max_saving)
        new_hours=max(0,hours*(1-wanted/monthly))
        saved=monthly*(hours-new_hours)/hours
        remaining=max(0,remaining-saved)
        if cooling:
            window='Only during unoccupied periods where safe; maintain adequate cooling.'
        else:
            start=9 if space.get('kind')=='industry' else 18
            end_minutes=(start*60+round(new_hours*60))%(24*60)
            window=f'Optional example window: {start:02d}:00–{end_minutes//60:02d}:{end_minutes%60:02d}, adjusted to your routine.'
        advice=(f'Limit to around {new_hours:.1f} h/day (currently {hours:g} h/day). ' +
                ('Keep safe cooling/ventilation as needed; consider adjusting the setpoint instead. ' if cooling
                 else 'Switch off when idle. ') + window)
        rows.append(dict(device=name,previous_hours=round(hours,2),suggested_hours=round(new_hours,2),
                         savings=round(saved,2),action=advice,may_unplug=suitable_unplug(name,group),
                         standby_note=('Unplug when appropriate to reduce standby use; standby savings are not included without measured standby watts.' if suitable_unplug(name,group) else '')))
    return dict(projected=round(cost,2),budget=target,over_budget=round(max(0,cost-target),2),
                possible_savings=round(sum(x['savings'] for x in rows),2),gap_after=round(remaining,2),
                actions=rows,can_meet_budget=(remaining<.01),
                note='Moving hours without reducing them does not lower energy cost at a flat per-kWh rate. Demand charges, weather uncertainty and fixed bill fees are excluded.')
