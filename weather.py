"""Opt-in coordinate weather lookups. Does not store precise coordinates.
For a commercial deployment use an appropriately licensed weather API plan.
"""
import json
import math
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ENDPOINT="https://api.open-meteo.com/v1/forecast"
GEOCODE="https://geocoding-api.open-meteo.com/v1/search"

def _json(url):
    req=Request(url,headers={"User-Agent":"Wick-prototype/0.7 (+weather feature)","Accept":"application/json"})
    with urlopen(req,timeout=7) as response:
        if response.status!=200:raise ValueError('Weather service unavailable')
        return json.loads(response.read(240000).decode('utf-8'))

def validate(lat,lon):
    try: lat=float(lat);lon=float(lon)
    except (ValueError,TypeError):raise ValueError('Invalid coordinates')
    if not math.isfinite(lat) or not math.isfinite(lon) or not -90<=lat<=90 or not -180<=lon<=180:
        raise ValueError('Coordinates out of range')
    return lat,lon

def current(lat,lon):
    lat,lon=validate(lat,lon)
    q=urlencode({'latitude':round(lat,4),'longitude':round(lon,4),
      'current':'temperature_2m,relative_humidity_2m,weather_code',
      'timezone':'auto','forecast_days':1})
    doc=_json(ENDPOINT+'?'+q)
    data=doc.get('current') or {}
    temp=data.get('temperature_2m');humidity=data.get('relative_humidity_2m')
    if not isinstance(temp,(int,float)) or not -65<=temp<=65:raise ValueError('Weather response missing temperature')
    return {'temperature_c':float(temp),'humidity_pct':humidity if isinstance(humidity,(int,float)) else None,
            'observed_at':data.get('time'), 'source':'Open-Meteo',
            'label':'Current outdoor weather (not monthly average)', 'is_live_weather':True}

def search(query):
    q=str(query).strip()
    if not 2<=len(q)<=75:raise ValueError('Enter a city of 2–75 characters')
    data=_json(GEOCODE+'?'+urlencode({'name':q,'count':8,'language':'en','format':'json'}))
    out=[]
    for row in data.get('results',[]):
        try:
            lat,lon=validate(row.get('latitude'),row.get('longitude'))
        except ValueError:continue
        out.append({'name':str(row.get('name',''))[:100], 'region':str(row.get('admin1',''))[:100],
           'country':str(row.get('country',''))[:100], 'lat':lat,'lon':lon})
    return out

ARCHIVE='https://archive-api.open-meteo.com/v1/archive'

def historic_daily(lat,lon,start,end):
    """Read modeled/reanalyzed past outdoor temperatures, returned by ISO day.

    Fetch is explicit and user-initiated; precise coordinates are not persisted.
    Commercial deployments require a weather-provider license.
    """
    from datetime import date
    lat,lon=validate(lat,lon)
    a=date.fromisoformat(str(start));z=date.fromisoformat(str(end))
    if a>z or (z-a).days>1150 or z>=date.today():
        raise ValueError('Historical weather needs past dates spanning at most 1151 days')
    url=ARCHIVE+'?'+urlencode({'latitude':round(lat,4),'longitude':round(lon,4),
        'start_date':a.isoformat(),'end_date':z.isoformat(),
        'daily':'temperature_2m_mean','timezone':'auto'})
    doc=_json(url)
    raw=doc.get('daily') or {}
    days=raw.get('time') or []; temps=raw.get('temperature_2m_mean') or []
    results={}
    for day,temp in zip(days,temps):
        if isinstance(temp,(int,float)) and math.isfinite(temp) and -80<=temp<=65:
            results[str(day)]=float(temp)
    return results

def bill_period_average(day_temps,start,end):
    """Mean of daily temperature data, only with >=90% of billing days covered."""
    from datetime import date,timedelta
    a=date.fromisoformat(str(start));z=date.fromisoformat(str(end))
    values=[];covered=0;n=(z-a).days+1
    for i in range(n):
        t=day_temps.get(str(a+timedelta(days=i)))
        if t is not None:
            covered+=1;values.append(t)
    return round(sum(values)/covered,2) if values and covered/max(n,1)>=.9 else None
