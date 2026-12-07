"""SQLite schema and storage helpers. Company ID is enforced on all data queries."""
from __future__ import annotations
import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager

DB_PATH = Path(os.environ.get("ENERGY_DB_PATH", "data/energy.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'owner' CHECK(role IN ('owner','editor','viewer')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS buildings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    name TEXT NOT NULL,
    building_type TEXT NOT NULL DEFAULT 'Office',
    location TEXT NOT NULL DEFAULT 'Grand Cayman',
    area_m2 REAL NOT NULL DEFAULT 0 CHECK(area_m2 >= 0),
    operating_hours REAL NOT NULL DEFAULT 0 CHECK(operating_hours >= 0),
    energy_rate REAL NOT NULL DEFAULT 0 CHECK(energy_rate >= 0),
    fuel_rate REAL NOT NULL DEFAULT 0 CHECK(fuel_rate >= 0),
    fixed_fee REAL NOT NULL DEFAULT 0 CHECK(fixed_fee >= 0),
    demand_rate REAL NOT NULL DEFAULT 0 CHECK(demand_rate >= 0),
    alert_pct REAL NOT NULL DEFAULT 20 CHECK(alert_pct > 0),
    rate_note TEXT NOT NULL DEFAULT '',
    device_rate REAL NOT NULL DEFAULT 0.33,
    meter_running INTEGER NOT NULL DEFAULT 0,
    meter_started_at TEXT,
    meter_updated_at TEXT,
    meter_kwh REAL NOT NULL DEFAULT 0,
    meter_cost REAL NOT NULL DEFAULT 0,
    meter_active_seconds REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
    segment TEXT NOT NULL CHECK(segment IN ('Home','Workspace')),
    group_name TEXT NOT NULL,
    name TEXT NOT NULL,
    zone TEXT NOT NULL DEFAULT '',
    voltage REAL NOT NULL CHECK(voltage > 0),
    watts REAL NOT NULL CHECK(watts >= 0),
    hours_day REAL NOT NULL CHECK(hours_day BETWEEN 0 AND 24),
    days_month REAL NOT NULL CHECK(days_month BETWEEN 0 AND 31),
    duty_factor REAL NOT NULL CHECK(duty_factor BETWEEN 0 AND 1),
    quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity >= 1),
    preset_key TEXT NOT NULL DEFAULT '',
    is_on INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_devices_building ON devices(building_id);
CREATE TABLE IF NOT EXISTS user_preferences (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    nickname TEXT NOT NULL DEFAULT '',
    accent TEXT NOT NULL DEFAULT 'blue' CHECK(accent IN ('blue','mint','violet'))
);
CREATE TABLE IF NOT EXISTS user_building_goals (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
    monthly_budget REAL NOT NULL DEFAULT 0 CHECK(monthly_budget >= 0),
    PRIMARY KEY(user_id,building_id)
);
CREATE TABLE IF NOT EXISTS bills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    usage_kwh REAL NOT NULL CHECK(usage_kwh >= 0),
    total_kyd REAL NOT NULL CHECK(total_kyd >= 0),
    energy_charge REAL NOT NULL DEFAULT 0,
    fuel_charge REAL NOT NULL DEFAULT 0,
    other_charge REAL NOT NULL DEFAULT 0,
    demand_kw REAL NOT NULL DEFAULT 0,
    demand_charge REAL NOT NULL DEFAULT 0,
    source_filename TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL DEFAULT '',
    is_demo INTEGER NOT NULL DEFAULT 0,
    outdoor_temp_c REAL,
    weather_source TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK(period_end >= period_start)
);
CREATE INDEX IF NOT EXISTS idx_buildings_company ON buildings(company_id);
CREATE INDEX IF NOT EXISTS idx_bills_building_date ON bills(building_id,period_end);
CREATE TABLE IF NOT EXISTS invites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    email TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('editor','viewer')),
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    accepted_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        con.executescript(SCHEMA)
        # Existing installs created before the device library need this simple additive migration.
        cols={row['name'] for row in con.execute('PRAGMA table_info(buildings)')}
        if 'device_rate' not in cols:
            con.execute('ALTER TABLE buildings ADD COLUMN device_rate REAL NOT NULL DEFAULT 0.33')
        building_fields={
            'meter_running':'INTEGER NOT NULL DEFAULT 0',
            'meter_started_at':'TEXT',
            'meter_updated_at':'TEXT',
            'meter_kwh':'REAL NOT NULL DEFAULT 0',
            'meter_cost':'REAL NOT NULL DEFAULT 0',
            'meter_active_seconds':'REAL NOT NULL DEFAULT 0'
        }
        for field,kind in building_fields.items():
            if field not in cols:
                con.execute(f'ALTER TABLE buildings ADD COLUMN {field} {kind}')
        bc={row['name'] for row in con.execute('PRAGMA table_info(bills)')}
        if 'outdoor_temp_c' not in bc:
            con.execute('ALTER TABLE bills ADD COLUMN outdoor_temp_c REAL')
        if 'weather_source' not in bc:
            con.execute("ALTER TABLE bills ADD COLUMN weather_source TEXT NOT NULL DEFAULT ''")
        dc={row['name'] for row in con.execute('PRAGMA table_info(devices)')}
        if 'is_on' not in dc:
            con.execute('ALTER TABLE devices ADD COLUMN is_on INTEGER NOT NULL DEFAULT 0')

@contextmanager
def connect():
    con = sqlite3.connect(str(DB_PATH), timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=5000")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def one(sql: str, params=()):
    with connect() as db:
        return db.execute(sql, params).fetchone()

def all_rows(sql: str, params=()):
    with connect() as db:
        return db.execute(sql, params).fetchall()

def get_building(company_id: int, building_id: int):
    return one("SELECT * FROM buildings WHERE company_id=? AND id=?", (company_id,building_id))

def get_bill(company_id: int, bill_id: int):
    return one("""SELECT bills.* FROM bills INNER JOIN buildings
      ON bills.building_id=buildings.id WHERE buildings.company_id=? AND bills.id=?""",
      (company_id,bill_id))

def bills_for(company_id: int, building_id: int):
    return all_rows("""SELECT bills.* FROM bills INNER JOIN buildings
      ON bills.building_id=buildings.id WHERE buildings.company_id=? AND buildings.id=?
      ORDER BY bills.period_end ASC, bills.id ASC""", (company_id,building_id))


def devices_for(company_id:int,building_id:int):
    return all_rows("""SELECT devices.* FROM devices JOIN buildings ON devices.building_id=buildings.id
      WHERE buildings.company_id=? AND buildings.id=? ORDER BY devices.segment,devices.group_name,devices.name,devices.id""",(company_id,building_id))

def get_device(company_id:int,device_id:int):
    return one("""SELECT devices.* FROM devices JOIN buildings ON devices.building_id=buildings.id
      WHERE buildings.company_id=? AND devices.id=?""",(company_id,device_id))
