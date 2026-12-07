"""Wick: a runnable, local-first energy analytics MVP.

Start with: uvicorn app.main:app --reload
This is pilot software, not a production deployment template.
"""
from __future__ import annotations
import hashlib
import csv
import io
import math
import os
import secrets
import sqlite3
import uuid
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI,HTTPException,Request
from starlette.datastructures import UploadFile
from fastapi.responses import HTMLResponse,RedirectResponse,JSONResponse,Response,FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from . import db
from .security import hash_password,check_password,csrf_token,csrf_is_valid
from .analytics import metrics,forecast,recommendations,bars_svg,money,number
from .extract import extract_file,ALLOWED,MAX_BYTES
from .reports import report_pdf,bills_csv
from .device_catalog import CATALOG,BY_KEY,summarize_devices
from . import meter
from . import spaces,climate,weather

ROOT=Path(__file__).resolve().parent
UPLOAD_DIR=Path(os.environ.get('ENERGY_UPLOAD_DIR','data/uploads'))
UPLOAD_DIR.mkdir(parents=True,exist_ok=True)
db.init_db()
spaces.init()
app=FastAPI(title='Wick',docs_url=None,redoc_url=None)
secret=os.environ.get('SESSION_SECRET') or secrets.token_urlsafe(48)
app.add_middleware(SessionMiddleware,secret_key=secret,session_cookie='cayman_energy_session',same_site='lax',https_only=os.environ.get('COOKIE_SECURE','0')=='1',max_age=60*60*12)
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
templates=Jinja2Templates(directory=ROOT/'templates')
templates.env.filters['money']=money
templates.env.filters['number']=number


def current_user(req):
    uid=req.session.get('uid')
    if not isinstance(uid,int): return None
    return db.one('''SELECT users.*, companies.name AS company_name FROM users JOIN companies ON
                     users.company_id=companies.id WHERE users.id=?''',(uid,))

def require(req):
    user=current_user(req)
    if not user: raise HTTPException(401,'Login required')
    return user

def can_edit(user): return user['role'] in ('owner','editor')

def require_editor(user):
    if not can_edit(user): raise HTTPException(403,'Your account has read-only access')

def validate_csrf(req, form):
    if not csrf_is_valid(req.session,form.get('csrf')):
        raise HTTPException(403,'Invalid or expired form token. Refresh the page and try again.')

def render(req, template, *, status_code=200, **kwargs):
    user=current_user(req)
    blds=db.all_rows('SELECT * FROM buildings WHERE company_id=? ORDER BY name',(user['company_id'],)) if user else []
    selected_id=req.query_params.get('building_id') or (req.session.get('building_id') if user else None)
    selected=next((b for b in blds if str(b['id'])==str(selected_id)),None)
    if not selected and blds: selected=blds[0]
    preference=db.one('SELECT * FROM user_preferences WHERE user_id=?',(user['id'],)) if user else None
    context=dict(request=req,user=user,preference=preference,buildings=blds,selected=selected,
                 csrf=csrf_token(req.session),notice=req.query_params.get('notice'),
                 money=money,number=number,can_edit=can_edit(user) if user else False,
                 current_path=req.url.path,company=user['company_name'] if user else None)
    context.update(kwargs)
    return templates.TemplateResponse(req,template,context,status_code=status_code)

def redirect(path): return RedirectResponse(path,status_code=303)

def require_selected(req,user):
    bid=req.query_params.get('building_id') or req.session.get('building_id')
    blds=db.all_rows('SELECT * FROM buildings WHERE company_id=? ORDER BY id',(user['company_id'],))
    if not blds: return None
    building=next((b for b in blds if str(b['id'])==str(bid)),None) or blds[0]
    req.session['building_id']=building['id']
    return building

def _form_float(form,name,default=0,lower=0,upper=1e12):
    value=form.get(name,'')
    try:
        v=float(value) if str(value).strip() else float(default)
        if not math.isfinite(v) or v<lower or v>upper: raise ValueError
        return v
    except (ValueError,TypeError): raise HTTPException(422,f'Invalid value for {name}.')

def _form_str(form,name,maxlen=150,required=True):
    raw=str(form.get(name,'')).strip()
    if (required and not raw) or len(raw)>maxlen: raise HTTPException(422,f'Invalid {name}.')
    return raw

def _bill_fields(form):
    try:
        a=date.fromisoformat(str(form.get('period_start','')))
        z=date.fromisoformat(str(form.get('period_end','')))
    except ValueError: raise HTTPException(422,'Enter valid billing start and end dates.')
    if a>z or (z-a).days>93: raise HTTPException(422,'Billing dates must be in order and within 94 days.')
    raw_temp=str(form.get('outdoor_temp_c','')).strip()
    temp=_form_float(form,'outdoor_temp_c',0,-20,55) if raw_temp else None
    return dict(outdoor_temp_c=temp,weather_source='Manual' if temp is not None else '',
        period_start=a.isoformat(),period_end=z.isoformat(),
        usage_kwh=_form_float(form,'usage_kwh'),total_kyd=_form_float(form,'total_kyd'),
        energy_charge=_form_float(form,'energy_charge'),fuel_charge=_form_float(form,'fuel_charge'),
        other_charge=_form_float(form,'other_charge'),demand_kw=_form_float(form,'demand_kw'),
        demand_charge=_form_float(form,'demand_charge'))

async def _uploaded_file(form):
    f=form.get('bill_file')
    if not isinstance(f,UploadFile) or not f.filename: return '',''
    filename=Path(f.filename).name[:150]
    ext=Path(filename).suffix.lower()
    if ext not in ALLOWED: raise HTTPException(422,'Upload a PDF, PNG, JPG, JPEG or WEBP.')
    data=await f.read(MAX_BYTES+1)
    if not data or len(data)>MAX_BYTES: raise HTTPException(422,'File must be between 1 byte and 6 MB.')
    target=UPLOAD_DIR/(uuid.uuid4().hex+ext)
    target.write_bytes(data)
    return filename,str(target)

@app.get('/healthz')
def health():return {'status':'ok'}

@app.get('/')
def index(req:Request):
    return redirect('/dashboard' if current_user(req) else '/login')

@app.get('/register',response_class=HTMLResponse)
def register_get(req:Request):
    if current_user(req): return redirect('/dashboard')
    return render(req,'auth.html',mode='register')

@app.post('/register')
async def register_post(req:Request):
    form=await req.form(); validate_csrf(req,form)
    name=_form_str(form,'name',100); company=_form_str(form,'company',150)
    email=_form_str(form,'email',254).lower()
    if '@' not in email or '.' not in email.split('@')[-1]:return render(req,'auth.html',mode='register',error='Enter a valid email address.',status_code=422)
    password=str(form.get('password',''))
    try: pwd=hash_password(password)
    except ValueError as exc:return render(req,'auth.html',mode='register',error=str(exc),status_code=422)
    try:
        with db.connect() as con:
            cid=con.execute('INSERT INTO companies(name) VALUES(?)',(company,)).lastrowid
            uid=con.execute("INSERT INTO users(company_id,email,name,password_hash,role) VALUES(?,?,?,?,?)",(cid,email,name,pwd,'owner')).lastrowid
    except sqlite3.IntegrityError:
        return render(req,'auth.html',mode='register',error='This email is already registered.',status_code=409)
    req.session.clear();req.session['uid']=uid;csrf_token(req.session)
    return redirect('/buildings?notice='+quote('Account created. Add your first building to begin.'))

@app.get('/login',response_class=HTMLResponse)
def login_get(req:Request):
    if current_user(req):return redirect('/dashboard')
    return render(req,'auth.html',mode='login')

@app.post('/login')
async def login_post(req:Request):
    form=await req.form();validate_csrf(req,form)
    email=str(form.get('email','')).strip().lower()
    user=db.one('SELECT * FROM users WHERE email=?',(email,))
    if not user or not check_password(str(form.get('password','')),user['password_hash']):
        return render(req,'auth.html',mode='login',error='Incorrect email or password.',status_code=401)
    req.session.clear();req.session['uid']=user['id'];csrf_token(req.session)
    return redirect('/dashboard')

@app.post('/logout')
async def logout(req:Request):
    form=await req.form();validate_csrf(req,form)
    req.session.clear()
    return redirect('/login')

@app.get('/dashboard',response_class=HTMLResponse)
def dashboard(req:Request):
    user=require(req);building=require_selected(req,user)
    if not building:
        return render(req,'dashboard.html',building=None,stats=None,projection=None,alerts=[],chart='',
                      devices=[],meter=None,monthly_budget=0)
    bs=db.bills_for(user['company_id'],building['id'])
    stats=metrics(bs,building);projection=forecast(bs,building)
    devices=[dict(d) for d in db.devices_for(user['company_id'],building['id'])]
    goal=db.one('SELECT monthly_budget FROM user_building_goals WHERE user_id=? AND building_id=?',
                (user['id'],building['id']))
    return render(req,'dashboard.html',building=building,stats=stats,projection=projection,
                  alerts=stats['alerts'],chart=bars_svg(stats['rows']),devices=devices,
                  meter=meter.snapshot(building,devices),max_meter_watts=sum(d['watts']*d['quantity']*d['duty_factor'] for d in devices),meter_back='dashboard',monthly_budget=float(goal['monthly_budget']) if goal else 0)

@app.post('/profile')
async def profile_save(req:Request):
    user=require(req)
    form=await req.form();validate_csrf(req,form)
    nickname=_form_str(form,'nickname',30,required=False)
    accent=str(form.get('accent','blue'))
    if accent not in ('blue','mint','violet'):
        raise HTTPException(422,'Invalid appearance preference')
    budget=_form_float(form,'monthly_budget',0,0,1e9)
    bid_raw=str(form.get('building_id','')).strip()
    building=None
    if bid_raw:
        try:bid=int(bid_raw)
        except ValueError:raise HTTPException(422,'Invalid building')
        building=db.get_building(user['company_id'],bid)
        if not building:raise HTTPException(404,'Building not found')
    with db.connect() as con:
        con.execute('''INSERT INTO user_preferences(user_id,nickname,accent) VALUES(?,?,?)
                     ON CONFLICT(user_id) DO UPDATE SET nickname=excluded.nickname,accent=excluded.accent''',
                    (user['id'],nickname,accent))
        if building:
            con.execute('''INSERT INTO user_building_goals(user_id,building_id,monthly_budget) VALUES(?,?,?)
                         ON CONFLICT(user_id,building_id) DO UPDATE SET monthly_budget=excluded.monthly_budget''',
                        (user['id'],building['id'],budget))
    return redirect('/dashboard'+('?building_id='+str(building['id']) if building else '')+
                    '&notice='+quote('Your personal dashboard was updated.') if building else
                    '/dashboard?notice='+quote('Your personal dashboard was updated.'))

@app.get('/api/meter')
def meter_api(req:Request,building_id:int):
    user=require(req)
    b=db.get_building(user['company_id'],building_id)
    if not b:raise HTTPException(404,'Building not found')
    devices=db.devices_for(user['company_id'],building_id)
    return JSONResponse(meter.snapshot(b,devices),headers={'Cache-Control':'no-store'})

@app.post('/meter/{command}')
async def meter_command(req:Request,command:str):
    user=require(req);require_editor(user)
    if command not in ('start','pause','reset'):raise HTTPException(404,'Unknown meter action')
    form=await req.form();validate_csrf(req,form)
    try:bid=int(form.get('building_id','0'))
    except ValueError:raise HTTPException(422,'Invalid building')
    if not db.get_building(user['company_id'],bid):raise HTTPException(404,'Building not found')
    with db.connect() as con:meter.action(con,bid,command)
    path='/devices' if form.get('back')=='devices' else '/dashboard'
    msg={'start':'Running estimate started. Switch devices on to track estimated usage.',
         'pause':'Running estimate paused.', 'reset':'Estimated running usage cleared.'}[command]
    return redirect(path+'?building_id='+str(bid)+'&notice='+quote(msg))

@app.post('/meter/device/{device_id}/toggle')
async def meter_toggle(req:Request,device_id:int):
    user=require(req);require_editor(user)
    device=db.get_device(user['company_id'],device_id)
    if not device:raise HTTPException(404,'Device not found')
    form=await req.form();validate_csrf(req,form)
    with db.connect() as con:
        meter.settle(con,device['building_id'])
        con.execute('UPDATE devices SET is_on=? WHERE id=?',(int(not device['is_on']),device_id))
    path='/devices' if form.get('back')=='devices' else '/dashboard'
    return redirect(path+'?building_id='+str(device['building_id']))

@app.get('/buildings',response_class=HTMLResponse)
def buildings_get(req:Request):
    user=require(req)
    return render(req,'buildings.html')

@app.post('/buildings')
async def buildings_post(req:Request):
    user=require(req);require_editor(user)
    form=await req.form();validate_csrf(req,form)
    name=_form_str(form,'name')
    building_type=_form_str(form,'building_type',50)
    location=_form_str(form,'location',150)
    area=_form_float(form,'area_m2',upper=1e8)
    hours=_form_float(form,'operating_hours',upper=168)
    with db.connect() as con:
        bid=con.execute('INSERT INTO buildings(company_id,name,building_type,location,area_m2,operating_hours) VALUES(?,?,?,?,?,?)',
         (user['company_id'],name,building_type,location,area,hours)).lastrowid
    req.session['building_id']=bid
    return redirect('/dashboard?building_id='+str(bid)+'&notice='+quote('Building created. Add electricity bills next.'))

@app.get('/bills',response_class=HTMLResponse)
def bills_get(req:Request):
    user=require(req);b=require_selected(req,user)
    bs=db.bills_for(user['company_id'],b['id']) if b else []
    today=date.today()
    return render(req,'bills.html',building=b,bills=list(reversed(bs)),today=today.isoformat(),
                  start=(today-timedelta(days=30)).isoformat())

@app.post('/api/extract')
async def extraction_api(req:Request):
    user=require(req);require_editor(user)
    if not csrf_is_valid(req.session,req.headers.get('x-csrf-token')):raise HTTPException(403,'Invalid form token')
    form=await req.form()
    f=form.get('file')
    if not isinstance(f,UploadFile) or not f.filename:raise HTTPException(422,'Choose a bill to analyze.')
    data=await f.read(MAX_BYTES+1)
    try: result=extract_file(data,f.filename)
    except ValueError as exc:raise HTTPException(422,str(exc))
    return JSONResponse(result)

@app.post('/bills')
async def bill_post(req:Request):
    user=require(req);require_editor(user)
    form=await req.form();validate_csrf(req,form)
    try: bid=int(form.get('building_id','0'))
    except ValueError:raise HTTPException(422,'Invalid building')
    b=db.get_building(user['company_id'],bid)
    if not b:raise HTTPException(404,'Building not found')
    fields=_bill_fields(form)
    filename,path=await _uploaded_file(form)
    with db.connect() as con:
        con.execute('''INSERT INTO bills(building_id,period_start,period_end,usage_kwh,total_kyd,energy_charge,fuel_charge,other_charge,demand_kw,demand_charge,source_filename,file_path,outdoor_temp_c,weather_source)
                 VALUES(:building_id,:period_start,:period_end,:usage_kwh,:total_kyd,:energy_charge,:fuel_charge,:other_charge,:demand_kw,:demand_charge,:source_filename,:file_path,:outdoor_temp_c,:weather_source)''',
                 dict(fields,building_id=bid,source_filename=filename,file_path=path))
    req.session['building_id']=bid
    return redirect('/bills?building_id='+str(bid)+'&notice='+quote('Bill saved. Your dashboard has been updated.'))

@app.get('/forecast-lab',response_class=HTMLResponse)
def forecast_lab_page(req:Request):
    user=require(req);b=require_selected(req,user)
    if not b:return redirect('/buildings')
    bills=db.bills_for(user['company_id'],b['id'])
    raw=req.query_params.get('expected_temp','').strip()
    expected=None
    if raw:
        try:
            expected=float(raw)
            if not math.isfinite(expected) or not -20<=expected<=55:raise ValueError
        except ValueError:raise HTTPException(422,'Enter an expected billing-period average temperature between -20 and 55°C')
    f=forecast(bills,b,expected_temp=expected)
    return render(req,'forecast_lab.html',building=b,bills=bills,projection=f,
                  expected_temp=raw,history=metrics(bills,b))

@app.post('/bills/import-csv')
async def bills_import_csv(req:Request):
    user=require(req);require_editor(user)
    form=await req.form();validate_csrf(req,form)
    try: bid=int(form.get('building_id',0))
    except (ValueError,TypeError):raise HTTPException(422,'Invalid building')
    if not db.get_building(user['company_id'],bid):raise HTTPException(404,'Building not found')
    file=form.get('csv_file')
    if not isinstance(file,UploadFile) or not file.filename.lower().endswith('.csv'):
        raise HTTPException(422,'Choose a CSV file')
    content=await file.read(300001)
    if len(content)>300000:raise HTTPException(422,'CSV must be under 300 KB')
    try: decoded=content.decode('utf-8-sig')
    except UnicodeDecodeError:raise HTTPException(422,'CSV must use UTF-8 text')
    rows=list(csv.DictReader(io.StringIO(decoded)))
    if not 1<=len(rows)<=60:raise HTTPException(422,'CSV must contain 1–60 billing rows')
    required={'period_start','period_end','usage_kwh','total_kyd'}
    if not required.issubset(set(rows[0])):raise HTTPException(422,'Required columns: period_start, period_end, usage_kwh, total_kyd')
    prepared=[];seen=set()
    for i,row in enumerate(rows,1):
        try: fields=_bill_fields(row)
        except HTTPException:raise HTTPException(422,f'Invalid billing data on CSV row {i}')
        key=(fields['period_start'],fields['period_end'])
        if key in seen:raise HTTPException(422,f'Duplicate period in CSV row {i}')
        seen.add(key);prepared.append(fields)
    with db.connect() as con:
        existing={(r['period_start'],r['period_end']) for r in con.execute('SELECT period_start,period_end FROM bills WHERE building_id=?',(bid,))}
        inserted=0
        for r in prepared:
            if (r['period_start'],r['period_end']) in existing:continue
            con.execute('''INSERT INTO bills(building_id,period_start,period_end,usage_kwh,total_kyd,
                energy_charge,fuel_charge,other_charge,demand_kw,demand_charge,outdoor_temp_c,weather_source)
                VALUES(:building_id,:period_start,:period_end,:usage_kwh,:total_kyd,:energy_charge,
                :fuel_charge,:other_charge,:demand_kw,:demand_charge,:outdoor_temp_c,:weather_source)''',
                dict(r,building_id=bid))
            inserted+=1
    return redirect('/forecast-lab?building_id='+str(bid)+'&notice='+quote(f'Imported {inserted} new bills; skipped {len(prepared)-inserted} matching date ranges.'))

@app.post('/forecast/weather-sync')
async def forecast_weather_sync(req:Request):
    user=require(req);require_editor(user)
    form=await req.form();validate_csrf(req,form)
    try: bid=int(form.get('building_id',0))
    except (ValueError,TypeError):raise HTTPException(422,'Invalid building')
    b=db.get_building(user['company_id'],bid)
    if not b:raise HTTPException(404,'Building not found')
    try: lat,lon=weather.validate(form.get('lat'),form.get('lon'))
    except ValueError as exc:raise HTTPException(422,str(exc))
    bills=db.bills_for(user['company_id'],bid)
    eligible=[r for r in bills if date.fromisoformat(r['period_end'])<date.today()-timedelta(days=7)]
    if not eligible:raise HTTPException(422,'Add fully completed historical bills to match against weather')
    eligible=eligible[-36:]
    start=min(r['period_start'] for r in eligible)
    end=max(r['period_end'] for r in eligible)
    if (date.fromisoformat(end)-date.fromisoformat(start)).days>1150:
        raise HTTPException(422,'Weather synchronization supports up to about 3 years at a time')
    try: historical=weather.historic_daily(lat,lon,start,end)
    except (ValueError,TimeoutError,OSError) as exc:
        raise HTTPException(502,'Historical weather provider unavailable. Please try again or enter temperatures manually.') from exc
    updated=0
    with db.connect() as con:
        for bill in eligible:
            avg=weather.bill_period_average(historical,bill['period_start'],bill['period_end'])
            if avg is None:continue
            con.execute('UPDATE bills SET outdoor_temp_c=?,weather_source=? WHERE id=? AND building_id=?',
                        (avg,'Open-Meteo historical reanalysis',bill['id'],bid))
            updated+=1
    return redirect('/forecast-lab?building_id='+str(bid)+'&notice='+quote(f'Matched period-average weather to {updated} bills. Forecasts recalculated.'))

@app.get('/bills/{bill_id}/edit',response_class=HTMLResponse)
def bill_edit_get(req:Request,bill_id:int):
    user=require(req);require_editor(user)
    bill=db.get_bill(user['company_id'],bill_id)
    if not bill:raise HTTPException(404,'Bill not found')
    building=db.get_building(user['company_id'],bill['building_id'])
    return render(req,'edit_bill.html',bill=bill,building=building)

@app.post('/bills/{bill_id}/edit')
async def bill_edit_post(req:Request,bill_id:int):
    user=require(req);require_editor(user)
    bill=db.get_bill(user['company_id'],bill_id)
    if not bill:raise HTTPException(404,'Bill not found')
    form=await req.form();validate_csrf(req,form)
    fields=_bill_fields(form)
    with db.connect() as con:
        con.execute('''UPDATE bills SET period_start=:period_start,period_end=:period_end,usage_kwh=:usage_kwh,
             total_kyd=:total_kyd,energy_charge=:energy_charge,fuel_charge=:fuel_charge,
             other_charge=:other_charge,demand_kw=:demand_kw,demand_charge=:demand_charge,
             outdoor_temp_c=:outdoor_temp_c,weather_source=:weather_source
             WHERE id=:bill_id''',dict(fields,bill_id=bill_id))
    return redirect('/bills?building_id='+str(bill['building_id'])+'&notice='+quote('Bill corrected successfully.'))

@app.post('/bills/{bill_id}/delete')
async def bill_delete(req:Request,bill_id:int):
    user=require(req);require_editor(user)
    bill=db.get_bill(user['company_id'],bill_id)
    if not bill:raise HTTPException(404,'Bill not found')
    form=await req.form();validate_csrf(req,form)
    with db.connect() as con:con.execute('DELETE FROM bills WHERE id=?',(bill_id,))
    if bill['file_path']:
        try:Path(bill['file_path']).unlink(missing_ok=True)
        except OSError:pass
    return redirect('/bills?building_id='+str(bill['building_id'])+'&notice='+quote('Bill deleted.'))

@app.get('/bills/{bill_id}/file')
def bill_download(req:Request,bill_id:int):
    user=require(req)
    bill=db.get_bill(user['company_id'],bill_id)
    if not bill or not bill['file_path']:raise HTTPException(404,'Document not found')
    p=Path(bill['file_path'])
    if not p.is_file() or not p.resolve().is_relative_to(UPLOAD_DIR.resolve()):raise HTTPException(404,'Document not found')
    return FileResponse(p,filename=bill['source_filename'],media_type='application/octet-stream')

@app.get('/insights',response_class=HTMLResponse)
def insights_get(req:Request):
    user=require(req);b=require_selected(req,user)
    bills=db.bills_for(user['company_id'],b['id']) if b else []
    return render(req,'insights.html',building=b,stats=metrics(bills,b) if b else None,
                  projection=forecast(bills,b) if b else None,
                  suggestions=recommendations(bills,b) if b else [],
                  ai_enabled=bool(os.environ.get('OPENAI_API_KEY')))

@app.post('/api/ai-summary')
async def ai_summary(req:Request):
    user=require(req)
    if not csrf_is_valid(req.session,req.headers.get('x-csrf-token')):raise HTTPException(403,'Invalid form token')
    if not os.environ.get('OPENAI_API_KEY'):raise HTTPException(503,'Optional AI service not configured.')
    data=await req.json()
    try: bid=int(data.get('building_id',0))
    except (TypeError,ValueError):raise HTTPException(422,'Invalid building')
    b=db.get_building(user['company_id'],bid)
    if not b:raise HTTPException(404,'Building not found')
    bills=db.bills_for(user['company_id'],bid)
    if len(bills)<3:raise HTTPException(422,'At least 3 bills required')
    m=metrics(bills,b);f=forecast(bills,b)
    try:
        from openai import OpenAI
    except ImportError: raise HTTPException(503,'Install optional dependency: pip install openai')
    # Only aggregates are shared; raw bills, addresses, filenames and personal data remain local.
    payload={'building_type':b['building_type'],'bill_count':m['count'],
      'recent_monthly_kwh':[round(x['usage_kwh']) for x in m['rows'][-8:]],
      'recent_monthly_kyd':[round(x['total_kyd']) for x in m['rows'][-8:]],
      'forecast_kwh':f['kwh'],'forecast_cost_kyd':f['cost']}
    try:
        client=OpenAI(timeout=15.0,max_retries=0)
        answer=client.responses.create(model=os.environ.get('OPENAI_MODEL','gpt-4.1-mini'),
          instructions='You are an energy analyst. Provide 3 concise, cautious, actionable insights grounded ONLY in supplied aggregate values. Distinguish observed trends from possible causes and estimates; never invent appliance-level measurements, utility tariff values or guaranteed savings. Never request personal data.',
          input=str(payload),max_output_tokens=350)
        text=answer.output_text.strip()
        if not text:raise ValueError('No text returned')
        return {'summary':text[:2500]}
    except Exception:
        raise HTTPException(503,'AI service was unavailable. All local analytics still work.')

@app.get('/reports',response_class=HTMLResponse)
def reports_get(req:Request):
    user=require(req);b=require_selected(req,user)
    bs=db.bills_for(user['company_id'],b['id']) if b else []
    return render(req,'reports.html',building=b,stats=metrics(bs,b) if b else None)

@app.get('/reports/pdf')
def reports_pdf(req:Request):
    user=require(req);b=require_selected(req,user)
    if not b:raise HTTPException(404,'Create a building first')
    content=report_pdf(b,user['company_name'],db.bills_for(user['company_id'],b['id']))
    return Response(content,media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename="energy_report_{b["id"]}.pdf"'})

@app.get('/reports/csv')
def reports_csv(req:Request):
    user=require(req);b=require_selected(req,user)
    if not b:raise HTTPException(404,'Create a building first')
    content=bills_csv(db.bills_for(user['company_id'],b['id']))
    return Response(content,media_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="energy_bills_{b["id"]}.csv"'})

def _device_values(form, *, preset=None):
    """Validate user-adjustable assumptions, never infer measured appliance loads."""
    try:
        qty=int(str(form.get('quantity',1)))
    except (ValueError,TypeError):
        raise HTTPException(422,'Quantity must be a whole number.')
    if qty<1 or qty>10000:raise HTTPException(422,'Quantity must be 1 to 10,000.')
    def val(field,default,low,high):return _form_float(form,field,default=default,lower=low,upper=high)
    name=_form_str(form,'name',100) if 'name' in form else preset['name'] if preset else ''
    if not name:raise HTTPException(422,'Device name required.')
    segment=str(form.get('segment',preset['segment'] if preset else 'Home'))
    if segment not in ('Home','Workspace'):raise HTTPException(422,'Invalid device type.')
    return dict(name=name,segment=segment,
        group_name=_form_str(form,'group_name',60) if 'group_name' in form else (preset['group'] if preset else 'Other'),
        zone=_form_str(form,'zone',80,required=False),
        voltage=val('voltage',preset['voltage'] if preset else 120,1,600),
        watts=val('watts',preset['watts'] if preset else 100,0,100000),
        hours_day=val('hours_day',preset['hours_day'] if preset else 1,0,24),
        days_month=val('days_month',preset['days_month'] if preset else 30,0,31),
        duty_factor=val('duty_pct',100*(preset['duty_factor'] if preset else 1),0,100)/100,
        quantity=qty)

@app.get('/devices',response_class=HTMLResponse)
def devices_get(req:Request):
    user=require(req);building=require_selected(req,user)
    if not building:
        return render(req,'devices.html',building=None,catalog=CATALOG,device_data=None,rate=.33,meter=None)
    rate=float(building['device_rate'])
    rows=[dict(r) for r in db.devices_for(user['company_id'],building['id'])]
    calculated=summarize_devices(rows,rate)
    return render(req,'devices.html',building=building,catalog=CATALOG,device_data=calculated,rate=rate,
                  meter=meter.snapshot(building,rows),devices=rows,
                  max_meter_watts=sum(d['watts']*d['quantity']*d['duty_factor'] for d in rows),meter_back='devices')

@app.post('/devices/rate')
async def devices_rate(req:Request):
    user=require(req);require_editor(user)
    form=await req.form();validate_csrf(req,form)
    try:bid=int(form.get('building_id','0'))
    except ValueError:raise HTTPException(422,'Invalid building')
    if not db.get_building(user['company_id'],bid):raise HTTPException(404,'Building not found')
    rate=_form_float(form,'device_rate',lower=.00001,upper=100)
    with db.connect() as con:
        meter.settle(con,bid)
        con.execute('UPDATE buildings SET device_rate=? WHERE id=?',(rate,bid))
    return redirect('/devices?building_id='+str(bid)+'&notice='+quote('Device electricity rate saved. All estimates recalculated.'))

@app.post('/devices')
async def devices_add(req:Request):
    user=require(req);require_editor(user)
    form=await req.form();validate_csrf(req,form)
    try:bid=int(form.get('building_id','0'))
    except ValueError:raise HTTPException(422,'Invalid building')
    if not db.get_building(user['company_id'],bid):raise HTTPException(404,'Building not found')
    key=str(form.get('preset_key','')).strip()
    if key and key not in BY_KEY:raise HTTPException(422,'Unknown device preset')
    preset=BY_KEY.get(key)
    vals=_device_values(form,preset=preset)
    with db.connect() as con:
        meter.settle(con,bid)
        con.execute('''INSERT INTO devices(building_id,preset_key,name,segment,group_name,zone,voltage,watts,hours_day,days_month,duty_factor,quantity)
            VALUES(:bid,:preset,:name,:segment,:group_name,:zone,:voltage,:watts,:hours_day,:days_month,:duty_factor,:quantity)''',dict(vals,bid=bid,preset=key))
    return redirect('/devices?building_id='+str(bid)+'&notice='+quote('Device added. Adjust its settings to match your actual equipment.'))

@app.post('/devices/{device_id}/edit')
async def devices_edit(req:Request,device_id:int):
    user=require(req);require_editor(user)
    device=db.get_device(user['company_id'],device_id)
    if not device:raise HTTPException(404,'Device not found')
    form=await req.form();validate_csrf(req,form)
    vals=_device_values(form)
    with db.connect() as con:
        meter.settle(con,device['building_id'])
        con.execute('''UPDATE devices SET name=:name,segment=:segment,group_name=:group_name,zone=:zone,voltage=:voltage,
           watts=:watts,hours_day=:hours_day,days_month=:days_month,duty_factor=:duty_factor,quantity=:quantity
           WHERE id=:id''',dict(vals,id=device_id))
    return redirect('/devices?building_id='+str(device['building_id'])+'&notice='+quote('Device assumptions updated.'))

@app.post('/devices/{device_id}/delete')
async def devices_delete(req:Request,device_id:int):
    user=require(req);require_editor(user)
    device=db.get_device(user['company_id'],device_id)
    if not device:raise HTTPException(404,'Device not found')
    form=await req.form();validate_csrf(req,form)
    with db.connect() as con:
        meter.settle(con,device['building_id'])
        con.execute('DELETE FROM devices WHERE id=?',(device_id,))
    return redirect('/devices?building_id='+str(device['building_id'])+'&notice='+quote('Device removed.'))

@app.get('/devices/csv')
def devices_csv(req:Request):
    user=require(req);b=require_selected(req,user)
    if not b:raise HTTPException(404,'Create a building first')
    import csv,io
    result=summarize_devices([dict(x) for x in db.devices_for(user['company_id'],b['id'])],float(b['device_rate']))
    out=io.StringIO();writer=csv.writer(out)
    writer.writerow(['segment','group','zone','device','quantity','voltage_v','watts_active','hours_per_day','days_per_month','load_factor','monthly_kwh','monthly_cost_CI','rate_CI_per_kwh'])
    for x in result['items']:
        writer.writerow([x['segment'],x['group_name'],x['zone'],x['name'],x['quantity'],x['voltage'],x['watts'],x['hours_day'],x['days_month'],x['duty_factor'],round(x['monthly_kwh'],3),round(x['monthly_kyd'],2),b['device_rate']])
    return Response(out.getvalue(),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename="device_cost_estimates.csv"'})

@app.get('/settings',response_class=HTMLResponse)
def settings_get(req:Request):
    user=require(req);b=require_selected(req,user)
    members=db.all_rows('SELECT id,name,email,role FROM users WHERE company_id=? ORDER BY id',(user['company_id'],))
    return render(req,'settings.html',building=b,members=members)

@app.post('/settings')
async def settings_post(req:Request):
    user=require(req);require_editor(user)
    form=await req.form();validate_csrf(req,form)
    try: bid=int(form.get('building_id','0'))
    except ValueError:raise HTTPException(422,'Invalid building')
    b=db.get_building(user['company_id'],bid)
    if not b:raise HTTPException(404,'Building not found')
    values=dict(name=_form_str(form,'name'),building_type=_form_str(form,'building_type',50),
       location=_form_str(form,'location'),area_m2=_form_float(form,'area_m2',upper=1e8),
       operating_hours=_form_float(form,'operating_hours',upper=168),
       energy_rate=_form_float(form,'energy_rate',upper=1000),fuel_rate=_form_float(form,'fuel_rate',upper=1000),
       fixed_fee=_form_float(form,'fixed_fee'),demand_rate=_form_float(form,'demand_rate',upper=1000),
       alert_pct=_form_float(form,'alert_pct',default=20,lower=.1,upper=1000),
       rate_note=_form_str(form,'rate_note',maxlen=200,required=False),bid=bid)
    with db.connect() as con:
        con.execute('''UPDATE buildings SET name=:name,building_type=:building_type,location=:location,
          area_m2=:area_m2,operating_hours=:operating_hours,energy_rate=:energy_rate,fuel_rate=:fuel_rate,
          fixed_fee=:fixed_fee,demand_rate=:demand_rate,alert_pct=:alert_pct,rate_note=:rate_note WHERE id=:bid''',values)
    return redirect('/settings?building_id='+str(bid)+'&notice='+quote('Settings saved. Forecasts reflect the updated rates.'))

@app.post('/team/invite')
async def team_invite(req:Request):
    user=require(req)
    if user['role']!='owner':raise HTTPException(403,'Only the owner can invite users.')
    form=await req.form();validate_csrf(req,form)
    email=_form_str(form,'email',254).lower()
    role=_form_str(form,'role',15)
    if role not in ('editor','viewer') or '@' not in email:raise HTTPException(422,'Invalid invitation')
    if db.one('SELECT id FROM users WHERE email=?',(email,)):
        return redirect('/settings?notice='+quote('That email already has an account.'))
    token=secrets.token_urlsafe(32);digest=hashlib.sha256(token.encode()).hexdigest()
    expiry=(datetime.now(timezone.utc)+timedelta(days=7)).isoformat()
    with db.connect() as con:
        con.execute('INSERT INTO invites(company_id,email,role,token_hash,expires_at) VALUES(?,?,?,?,?)',
                    (user['company_id'],email,role,digest,expiry))
    # One-time join link shown to owner; invitations are not emailed automatically.
    req.session['invitation_link']=str(req.base_url).rstrip('/')+'/join/'+token
    return redirect('/settings?notice='+quote('Invitation created. Copy the one-time link below.'))

@app.get('/join/{token}',response_class=HTMLResponse)
def join_get(req:Request,token:str):
    digest=hashlib.sha256(token.encode()).hexdigest()
    invite=db.one('''SELECT * FROM invites WHERE token_hash=? AND accepted_at IS NULL AND expires_at>?''',
                  (digest,datetime.now(timezone.utc).isoformat()))
    if not invite:raise HTTPException(404,'This invitation has expired or was used.')
    return render(req,'join.html',invite=invite,token=token)

@app.post('/join/{token}')
async def join_post(req:Request,token:str):
    form=await req.form();validate_csrf(req,form)
    digest=hashlib.sha256(token.encode()).hexdigest()
    invite=db.one('SELECT * FROM invites WHERE token_hash=? AND accepted_at IS NULL AND expires_at>?',
                  (digest,datetime.now(timezone.utc).isoformat()))
    if not invite:raise HTTPException(404,'Invitation expired or used')
    name=_form_str(form,'name',100)
    password=str(form.get('password',''))
    try: pwd=hash_password(password)
    except ValueError as exc: return render(req,'join.html',invite=invite,token=token,error=str(exc),status_code=422)
    try:
        with db.connect() as con:
            uid=con.execute('INSERT INTO users(company_id,email,name,password_hash,role) VALUES(?,?,?,?,?)',
              (invite['company_id'],invite['email'],name,pwd,invite['role'])).lastrowid
            con.execute('UPDATE invites SET accepted_at=? WHERE id=? AND accepted_at IS NULL',
                        (datetime.now(timezone.utc).isoformat(),invite['id']))
    except sqlite3.IntegrityError: raise HTTPException(409,'This email is already registered')
    req.session.clear();req.session['uid']=uid;csrf_token(req.session)
    return redirect('/dashboard')

@app.post('/demo/load')
async def load_demo(req:Request):
    user=require(req);require_editor(user)
    form=await req.form();validate_csrf(req,form)
    try:bid=int(form.get('building_id','0'))
    except ValueError:raise HTTPException(422,'Invalid building')
    b=db.get_building(user['company_id'],bid)
    if not b:raise HTTPException(404,'Building not found')
    if db.bills_for(user['company_id'],bid):return redirect('/dashboard?notice='+quote('Demo data can only be added to an empty building.'))
    # Entirely synthetic illustration, not copied CUC data.
    today=date.today(); month=date(today.year,today.month,1)
    with db.connect() as con:
        for i in range(12,0,-1):
            year=month.year; m=month.month-i
            while m<=0:m+=12;year-=1
            start=date(year,m,1)
            ey,em=(year+1,1) if m==12 else (year,m+1)
            end=date(ey,em,1)-timedelta(days=1)
            seasonal=1+.13*math.cos(2*math.pi*(m-8)/12)
            usage=round((4800+110*(12-i)+120*math.sin(i*3.1))*seasonal,1)
            fuel=round(usage*.18,2);energy=round(usage*.16,2)
            total=round(fuel+energy+35,2)
            con.execute('''INSERT INTO bills(building_id,period_start,period_end,usage_kwh,total_kyd,energy_charge,fuel_charge,other_charge,is_demo)
             VALUES(?,?,?,?,?,?,?,?,1)''',(bid,start.isoformat(),end.isoformat(),usage,total,energy,fuel,35))
    return redirect('/dashboard?building_id='+str(bid)+'&notice='+quote('12 synthetic demo bills loaded. Replace these with your own real data before using reports.'))

# --- Wick: private personal / company-shared industry energy studio ---

def _scope_context(req):
    user=require(req)
    spaces.ensure_spaces(user)
    kind=str(req.query_params.get('scope','personal'))
    space=spaces.get_space(user,kind)
    if not space:raise HTTPException(404,'Unknown space')
    return user,kind,space


def _scope_edit(user,kind):
    # A viewer can edit only THEIR personal devices, never the shared company area.
    if kind=='industry':require_editor(user)


def _scope_post(req,form):
    user=require(req)
    validate_csrf(req,form)
    kind=str(form.get('scope','personal'))
    spaces.ensure_spaces(user)
    space=spaces.get_space(user,kind)
    if not space:raise HTTPException(404,'Energy space not found')
    _scope_edit(user,kind)
    return user,kind,space


def _scope_url(kind,notice=''):
    return '/spaces?scope='+quote(kind)+(('&notice='+quote(notice)) if notice else '')


@app.get('/spaces',response_class=HTMLResponse)
def spaces_get(req:Request):
    user,kind,space=_scope_context(req)
    devices=[dict(d) for d in spaces.list_devices(space['id'])]
    for d in devices:
        d['monthly_kwh']=spaces.monthly_kwh(d,space)
        d['heat_factor']=climate.heat_factor(d,space)
        d['monthly_cost']=d['monthly_kwh']*float(space['device_rate'])
    projected=sum(d['monthly_cost'] for d in devices)
    groups={}
    for d in devices:
        groups.setdefault(d['group_name'],[]).append(d)
    # Deterministic what-if data. Not AI-inferred appliance use.
    cost_leaders=sorted((d for d in devices if d['monthly_cost']>0), key=lambda d: d['monthly_cost'],reverse=True)
    library=[d for d in CATALOG if d['segment']==('Home' if kind=='personal' else 'Workspace')]
    # 12-month illustrative comparison, using one consistent appliance schedule and price.
    seasonal=[]
    for month in range(1,13):
        season_space=dict(space)
        season_space['weather_month']=month
        season_space['weather_temp_c']=None
        seasonal.append(dict(name=climate.MONTH_NAMES[month-1][:3],temp=climate.MONTH_TEMPS[month-1],
                             cost=sum(climate.device_monthly_kwh(d,season_space)*float(space['device_rate']) for d in devices)))
    seasonal_max=max((x['cost'] for x in seasonal),default=1) or 1
    for item in seasonal:
        item['height']=round(item['cost']/seasonal_max*100,2)
    return render(req,'spaces.html',space=space,scope=kind,devices=devices,device_groups=groups,
                  projected=projected,projected_kwh=sum(d['monthly_kwh'] for d in devices),cost_leaders=cost_leaders,
                  scoped_meter=spaces.snapshot(space,devices),scoped_can_edit=(kind=='personal' or can_edit(user)),
                  library=library, heat_temp=climate.outdoor_temp(space),
                  climate_month_names=climate.MONTH_NAMES, example_months=climate.MONTH_TEMPS,
                  budget_plan=climate.recommendations(devices,space),
                  baseline_cost=sum(spaces.monthly_kwh(d)*float(space['device_rate']) for d in devices),
                  seasonal_months=seasonal)


@app.get('/spaces/export')
def spaces_export(req:Request):
    """Download just the selected private or company-shared scope as CSV."""
    _,kind,space=_scope_context(req)
    out=io.StringIO()
    writer=csv.writer(out)
    writer.writerow(['space','group','zone','device','quantity','voltage_V','watts_W','hours_per_day','days_per_month','load_factor','energy_kWh_month','estimated_CI_month','rate_CI_per_kWh'])
    def csv_safe(value):
        # Prevent spreadsheet formula execution when users open exported text cells.
        value=str(value)
        return "'"+value if value.lstrip().startswith(('=','+','-','@')) else value
    for row in spaces.list_devices(space['id']):
        d=dict(row)
        kwh=spaces.monthly_kwh(d,space)
        writer.writerow([kind,csv_safe(d['group_name']),csv_safe(d['zone']),csv_safe(d['name']),d['quantity'],d['voltage'],d['watts'],d['hours_day'],d['days_month'],d['duty_factor'],round(kwh,4),round(kwh*space['device_rate'],4),space['device_rate']])
    return Response(out.getvalue(),media_type='text/csv; charset=utf-8',headers={
        'Content-Disposition':f'attachment; filename="wattsd_up_{kind}_devices.csv"',
        'Cache-Control':'no-store',
        'X-Content-Type-Options':'nosniff'})


@app.get('/api/spaces/meter')
def space_meter_api(req:Request):
    user,kind,space=_scope_context(req)
    return JSONResponse(spaces.snapshot(space,spaces.list_devices(space['id'])),headers={'Cache-Control':'no-store'})


@app.post('/spaces/preferences')
async def space_preferences(req:Request):
    form=await req.form()
    _,kind,space=_scope_post(req,form)
    name=_form_str(form,'space_name',70)
    budget=_form_float(form,'monthly_budget',0,0,1e9)
    rate=_form_float(form,'device_rate',.33,.0001,100)
    with db.connect() as con:
        spaces.settle(con,space['id'])
        con.execute('UPDATE energy_spaces SET name=?,monthly_budget=?,device_rate=? WHERE id=?',
                    (name,budget,rate,space['id']))
    return redirect(_scope_url(kind,'Space settings saved.'))




# Weather requests are opt-in. Coordinates are passed only to the weather provider,
# never saved as a user's permanent address.
@app.get('/api/weather/current')
def weather_current(req:Request,lat:str='',lon:str=''):
    require(req)
    try: result=weather.current(lat,lon)
    except ValueError as exc: raise HTTPException(422,str(exc))
    except Exception: raise HTTPException(503,'Weather service temporarily unavailable')
    return JSONResponse(result,headers={'Cache-Control':'no-store'})

@app.get('/api/weather/search')
def weather_search(req:Request,q:str=''):
    require(req)
    try: result=weather.search(q)
    except ValueError as exc: raise HTTPException(422,str(exc))
    except Exception: raise HTTPException(503,'City search temporarily unavailable')
    return JSONResponse({'locations':result},headers={'Cache-Control':'no-store'})

@app.post('/spaces/climate')
async def space_climate(req:Request):
    form=await req.form()
    _,kind,space=_scope_post(req,form)
    month=int(_form_float(form,'weather_month',0,0,12))
    if str(form.get('weather_month','')).strip()!=str(month):
        raise HTTPException(422,'Month must be a whole number from 0 to 12')
    raw=str(form.get('weather_temp_c','')).strip()
    temp=None if not raw else _form_float(form,'weather_temp_c',27,15,42)
    with db.connect() as con:
        spaces.settle(con,space['id'])
        con.execute('UPDATE energy_spaces SET weather_month=?,weather_temp_c=? WHERE id=?',
                    (month,temp,space['id']))
    return redirect(_scope_url(kind,'Climate scenario updated. Estimates recalculated.'))

@app.post('/spaces/devices')
async def space_device_add(req:Request):
    form=await req.form()
    _,kind,space=_scope_post(req,form)
    key=str(form.get('preset_key','')).strip()
    if key and key not in BY_KEY:raise HTTPException(422,'Unknown device preset')
    preset=BY_KEY.get(key)
    if preset and preset['segment']!=('Home' if kind=='personal' else 'Workspace'):
        raise HTTPException(422,'This preset belongs in the other energy space')
    vals=_device_values(form,preset=preset)
    heat=climate.suggest_sensitivity(vals['name'],vals['group_name']) if preset else _form_float(form,'heat_pct',0,0,20)/100
    if vals['segment']!=('Home' if kind=='personal' else 'Workspace'):
        raise HTTPException(422,'Invalid energy space for device')
    with db.connect() as con:
        spaces.settle(con,space['id'])
        con.execute('''INSERT INTO space_devices(space_id,preset_key,group_name,name,zone,voltage,watts,
                       hours_day,days_month,duty_factor,quantity,heat_pct_per_c)
                       VALUES(:space_id,:preset_key,:group_name,:name,:zone,:voltage,:watts,
                       :hours_day,:days_month,:duty_factor,:quantity,:heat_pct_per_c)''',
                    dict(vals,space_id=space['id'],preset_key=key,heat_pct_per_c=heat))
    return redirect(_scope_url(kind,'Device added. Edit its wattage and usage to match your equipment.'))


@app.post('/spaces/devices/{device_id}/edit')
async def space_device_edit(req:Request,device_id:int):
    form=await req.form()
    _,kind,space=_scope_post(req,form)
    d=spaces.get_device(space['id'],device_id)
    if not d:raise HTTPException(404,'Device not found in this space')
    vals=_device_values(form)
    heat=_form_float(form,'heat_pct',100*float(d['heat_pct_per_c']),0,20)/100
    if vals['segment']!=('Home' if kind=='personal' else 'Workspace'):
        raise HTTPException(422,'Invalid device scope')
    with db.connect() as con:
        spaces.settle(con,space['id'])
        con.execute('''UPDATE space_devices SET group_name=:group_name,name=:name,zone=:zone,
                        voltage=:voltage,watts=:watts,hours_day=:hours_day,days_month=:days_month,
                        duty_factor=:duty_factor,quantity=:quantity,heat_pct_per_c=:heat_pct_per_c WHERE id=:id AND space_id=:space_id''',
                    dict(vals,id=device_id,space_id=space['id'],heat_pct_per_c=heat))
    return redirect(_scope_url(kind,'Device updated.'))


@app.post('/spaces/devices/{device_id}/delete')
async def space_device_delete(req:Request,device_id:int):
    form=await req.form()
    _,kind,space=_scope_post(req,form)
    if not spaces.get_device(space['id'],device_id):raise HTTPException(404,'Device not found in this space')
    with db.connect() as con:
        spaces.settle(con,space['id'])
        con.execute('DELETE FROM space_devices WHERE id=? AND space_id=?',(device_id,space['id']))
    return redirect(_scope_url(kind,'Device removed.'))


@app.post('/spaces/devices/{device_id}/toggle')
async def space_device_toggle(req:Request,device_id:int):
    form=await req.form()
    _,kind,space=_scope_post(req,form)
    d=spaces.get_device(space['id'],device_id)
    if not d:raise HTTPException(404,'Device not found in this space')
    with db.connect() as con:
        spaces.settle(con,space['id'])
        con.execute('UPDATE space_devices SET is_on=? WHERE id=? AND space_id=?',
                    (int(not d['is_on']),device_id,space['id']))
    return redirect(_scope_url(kind))


@app.post('/spaces/meter/{command}')
async def space_meter_command(req:Request,command:str):
    if command not in ('start','pause','reset'):raise HTTPException(404,'Unknown meter command')
    form=await req.form()
    _,kind,space=_scope_post(req,form)
    with db.connect() as con:spaces.command(con,space['id'],command)
    return redirect(_scope_url(kind,{'start':'Estimated meter started.','pause':'Meter paused.',
                                     'reset':'Estimated meter cleared.'}[command]))
