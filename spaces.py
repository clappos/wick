"""Separate private personal energy from company-shared workplace/industry energy.

All calculations are labelled estimates. Space access is scoped to the logged-in
user for personal data and to company membership for industry data.
"""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
from . import db, climate

SPACE_SCHEMA = """
CREATE TABLE IF NOT EXISTS energy_spaces (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    owner_user_id INTEGER REFERENCES users(id),
    kind TEXT NOT NULL CHECK(kind IN ('personal','industry')),
    name TEXT NOT NULL,
    monthly_budget REAL NOT NULL DEFAULT 350 CHECK(monthly_budget >= 0),
    device_rate REAL NOT NULL DEFAULT 0.33 CHECK(device_rate > 0),
    meter_running INTEGER NOT NULL DEFAULT 0,
    meter_updated_at TEXT,
    meter_kwh REAL NOT NULL DEFAULT 0,
    meter_cost REAL NOT NULL DEFAULT 0,
    meter_active_seconds REAL NOT NULL DEFAULT 0,
    weather_month INTEGER NOT NULL DEFAULT 0,
    weather_temp_c REAL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS unique_personal_space ON energy_spaces(owner_user_id) WHERE kind='personal';
CREATE UNIQUE INDEX IF NOT EXISTS unique_industry_space ON energy_spaces(company_id) WHERE kind='industry';
CREATE TABLE IF NOT EXISTS space_devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    space_id INTEGER NOT NULL REFERENCES energy_spaces(id) ON DELETE CASCADE,
    preset_key TEXT NOT NULL DEFAULT '',
    group_name TEXT NOT NULL DEFAULT 'Other',
    name TEXT NOT NULL,
    zone TEXT NOT NULL DEFAULT '',
    voltage REAL NOT NULL CHECK(voltage > 0),
    watts REAL NOT NULL CHECK(watts >= 0),
    hours_day REAL NOT NULL CHECK(hours_day BETWEEN 0 AND 24),
    days_month REAL NOT NULL CHECK(days_month BETWEEN 0 AND 31),
    duty_factor REAL NOT NULL CHECK(duty_factor BETWEEN 0 AND 1),
    quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity BETWEEN 1 AND 10000),
    is_on INTEGER NOT NULL DEFAULT 0,
    heat_pct_per_c REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_space_devices_space ON space_devices(space_id);
"""


def init():
    with db.connect() as con:
        con.executescript(SPACE_SCHEMA)
        for table,fields in {
            'energy_spaces':{'weather_month':'INTEGER NOT NULL DEFAULT 0','weather_temp_c':'REAL'},
            'space_devices':{'heat_pct_per_c':'REAL NOT NULL DEFAULT 0'}
        }.items():
            existing={row['name'] for row in con.execute(f'PRAGMA table_info({table})')}
            for name,definition in fields.items():
                if name not in existing:
                    con.execute(f'ALTER TABLE {table} ADD COLUMN {name} {definition}')
                    # Preserve old customer devices and apply example defaults on first upgrade only.
                    if table=='space_devices' and name=='heat_pct_per_c':
                        for row in con.execute('SELECT id,name,group_name FROM space_devices').fetchall():
                            sensitivity=climate.suggest_sensitivity(row['name'],row['group_name'])
                            if sensitivity:
                                con.execute('UPDATE space_devices SET heat_pct_per_c=? WHERE id=?',
                                            (sensitivity,row['id']))


def ensure_spaces(user):
    """Create the private personal space and company industry space lazily."""
    with db.connect() as con:
        con.execute("""INSERT OR IGNORE INTO energy_spaces(company_id,owner_user_id,kind,name,monthly_budget)
                       VALUES(?,?,'personal','My home',350)""",(user['company_id'],user['id']))
        con.execute("""INSERT OR IGNORE INTO energy_spaces(company_id,owner_user_id,kind,name,monthly_budget)
                       VALUES(?,NULL,'industry','My workplace',1500)""",(user['company_id'],))
    return True


def get_space(user,kind):
    if kind not in ('personal','industry'):
        return None
    if kind=='personal':
        return db.one("SELECT * FROM energy_spaces WHERE kind='personal' AND owner_user_id=? AND company_id=?",(user['id'],user['company_id']))
    return db.one("SELECT * FROM energy_spaces WHERE kind='industry' AND company_id=?",(user['company_id'],))


def get_device(space_id,device_id):
    return db.one('SELECT * FROM space_devices WHERE space_id=? AND id=?',(space_id,device_id))


def list_devices(space_id):
    return db.all_rows('SELECT * FROM space_devices WHERE space_id=? ORDER BY group_name,name,id',(space_id,))


def current_watts(devices,space):
    return sum(float(d['watts'])*int(d['quantity'])*float(d['duty_factor'])*climate.heat_factor(d,space)
               for d in devices if d['is_on'])


def snapshot(space,devices,now=None):
    now=now or datetime.now(timezone.utc)
    updated=space['meter_updated_at']
    if updated:
        try: last=datetime.fromisoformat(updated)
        except ValueError: last=now
        if last.tzinfo is None:last=last.replace(tzinfo=timezone.utc)
    else: last=now
    duration=max(0,(now-last).total_seconds()) if space['meter_running'] else 0
    power=current_watts(devices,space)
    extra=power*duration/3600000
    rate=float(space['device_rate'])
    return dict(running=bool(space['meter_running']), watts=round(power,5),kw=round(power/1000,5),
                kwh=round(float(space['meter_kwh'])+extra,8),
                cost=round(float(space['meter_cost'])+extra*rate,8),
                rate=rate,hourly_cost=round(power/1000*rate,7),
                active_seconds=round(float(space['meter_active_seconds'])+duration,2),
                on_count=sum(bool(d['is_on']) for d in devices), device_count=len(devices),
                snapshot_at=now.isoformat(),is_estimate=True)


def settle(con,space_id,now=None):
    now=now or datetime.now(timezone.utc)
    space=con.execute('SELECT * FROM energy_spaces WHERE id=?',(space_id,)).fetchone()
    if not space:raise ValueError('Unknown energy space')
    devices=con.execute('SELECT * FROM space_devices WHERE space_id=?',(space_id,)).fetchall()
    snap=snapshot(space,devices,now)
    con.execute('''UPDATE energy_spaces SET meter_kwh=?,meter_cost=?,meter_active_seconds=?,meter_updated_at=?
        WHERE id=?''',(snap['kwh'],snap['cost'],snap['active_seconds'],now.isoformat(),space_id))
    return snap


def command(con,space_id,cmd):
    settle(con,space_id)
    if cmd=='start':con.execute('UPDATE energy_spaces SET meter_running=1 WHERE id=?',(space_id,))
    elif cmd=='pause':con.execute('UPDATE energy_spaces SET meter_running=0 WHERE id=?',(space_id,))
    elif cmd=='reset':con.execute('''UPDATE energy_spaces SET meter_running=0,meter_updated_at=NULL,
                      meter_kwh=0,meter_cost=0,meter_active_seconds=0 WHERE id=?''',(space_id,))
    else:raise ValueError('Invalid meter command')


def monthly_kwh(d,space=None):
    if space is not None:
        return climate.device_monthly_kwh(d,space)
    return (float(d['watts'])*float(d['hours_day'])*float(d['days_month'])*float(d['duty_factor'])*int(d['quantity']))/1000
