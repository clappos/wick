"""Persistent, explicitly modelled running-energy estimator.

The app does NOT read CUC smart-meter data. 'On' states are entered manually.
Each timer interval is settled before a device's state, assumptions, or price changes.
"""
from __future__ import annotations
from datetime import datetime, timezone


def utc_now():
    return datetime.now(timezone.utc)


def parse_utc(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def current_watts(devices):
    return sum(float(d['watts']) * float(d['quantity']) * float(d['duty_factor'])
               for d in devices if d['is_on'])


def _energy(watts, elapsed_seconds):
    return max(0., elapsed_seconds) * watts / 3_600_000.


def snapshot(building, devices, *, now=None):
    """Obtain a consistent read, including uncommitted running energy since last update."""
    now = now or utc_now()
    power = current_watts(devices)
    running = bool(building['meter_running'])
    last = parse_utc(building['meter_updated_at'])
    elapsed = max(0., (now - last).total_seconds()) if running and last else 0.
    delta_kwh = _energy(power, elapsed)
    active_seconds = float(building['meter_active_seconds']) + elapsed
    kwh = float(building['meter_kwh']) + delta_kwh
    cost = float(building['meter_cost']) + delta_kwh * float(building['device_rate'])
    started = parse_utc(building['meter_started_at'])
    return dict(running=running, watts=round(power, 3), kw=round(power / 1000, 3),
                rate=float(building['device_rate']), kwh=round(kwh, 8),
                cost=round(cost, 8), hourly_cost=round(power / 1000 * float(building['device_rate']), 8),
                active_seconds=round(active_seconds, 2),
                started_at=started.isoformat() if started else None,
                snapshot_at=now.isoformat(), on_count=sum(bool(d['is_on']) for d in devices),
                device_count=len(devices), is_estimate=True)


def settle(con, building_id, *, now=None):
    """Materialize accrued estimates BEFORE changing device power or the electricity rate."""
    now = now or utc_now()
    b = con.execute('SELECT * FROM buildings WHERE id=?', (building_id,)).fetchone()
    if not b:
        raise ValueError('Unknown building')
    devs = con.execute('SELECT * FROM devices WHERE building_id=?', (building_id,)).fetchall()
    snap = snapshot(b, devs, now=now)
    con.execute('''UPDATE buildings SET meter_kwh=?,meter_cost=?,meter_active_seconds=?,meter_updated_at=? WHERE id=?''',
                (snap['kwh'], snap['cost'], snap['active_seconds'], now.isoformat(), building_id))
    return snap


def action(con, building_id, command, *, now=None):
    """Start, pause, or reset. Reset halts and clears the timer."""
    now = now or utc_now()
    snap = settle(con, building_id, now=now)
    if command == 'start':
        con.execute('''UPDATE buildings SET meter_running=1,
                       meter_started_at=COALESCE(meter_started_at,?),meter_updated_at=? WHERE id=?''',
                    (now.isoformat(), now.isoformat(), building_id))
    elif command == 'pause':
        con.execute('UPDATE buildings SET meter_running=0 WHERE id=?', (building_id,))
    elif command == 'reset':
        con.execute('''UPDATE buildings SET meter_running=0,meter_started_at=NULL,
                       meter_updated_at=NULL,meter_kwh=0,meter_cost=0,meter_active_seconds=0 WHERE id=?''', (building_id,))
    else:
        raise ValueError('Invalid meter action')
    return snap
