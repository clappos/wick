"""Illustrative appliance presets and deterministic electricity cost calculations.

Presets are NOT manufacturer specifications or measurements. The site explicitly
requires users to replace example W/operating hours with actual nameplate/meter data.
"""
from __future__ import annotations
from collections import defaultdict
from math import isfinite

# segment, group, name, voltage (nominal), active watts, hours/day, days/month,
# active-load factor (0..1), indicative watt range, note
_RAW = [
 ('Home','Cooling','Split-unit air conditioner',240,1400,10,30,.55,'700–2,500 W','Electrical input, not cooling capacity. Duty varies with climate and setpoint.'),
 ('Home','Cooling','Window air conditioner',120,950,9,30,.60,'500–1,500 W','Cycles on/off; adjust duty for actual usage.'),
 ('Home','Cooling','Ceiling fan',120,60,10,30,1,'20–90 W','Speed setting changes consumption.'),
 ('Home','Cooling','Standing fan',120,45,8,30,1,'30–75 W','Typical example, not a model rating.'),
 ('Home','Kitchen','Refrigerator',120,150,24,30,.33,'80–250 W','Compressor cycles. Best accuracy: EnergyGuide annual kWh or plug-meter reading.'),
 ('Home','Kitchen','Freezer',120,130,24,30,.35,'80–220 W','Compressor cycles; usage depends on size, temperature and condition.'),
 ('Home','Kitchen','Electric oven',240,3000,1,20,.60,'2,000–5,000 W','Thermostat cycles; electric ovens differ significantly.'),
 ('Home','Kitchen','Air fryer',120,1500,.5,20,.75,'1,200–1,800 W','Element may cycle to hold temperature.'),
 ('Home','Kitchen','Microwave',120,1200,.2,30,1,'900–1,600 W','Electrical input, not advertised microwave cooking output.'),
 ('Home','Kitchen','Electric kettle',120,1500,.2,30,1,'1,000–1,800 W','Total time actually heating water, not time plugged in.'),
 ('Home','Kitchen','Coffee maker',120,900,.3,30,.70,'600–1,400 W','Heating element and hot-plate operation vary.'),
 ('Home','Kitchen','Dishwasher',120,1200,1,15,.45,'700–1,800 W','Heating cycles; per-cycle kWh from product label is better.'),
 ('Home','Laundry','Washing machine',120,500,1,12,.60,'200–1,000 W','Hot water supplied separately is excluded.'),
 ('Home','Laundry','Electric clothes dryer',240,4000,1.2,12,.80,'2,500–5,500 W','Electric heater cycles; gas dryer uses much less electric power.'),
 ('Home','Laundry','Electric water heater',240,3500,2,30,1,'3,000–5,000 W','Hours refer to heating-element ON time, not total standby time.'),
 ('Home','Living & tech','LED television',120,100,4,30,1,'50–200 W','Brightness and screen size affect wattage.'),
 ('Home','Living & tech','Game console',120,180,2.5,25,1,'70–220 W','Gaming power; sleep-mode use is different.'),
 ('Home','Living & tech','Wi-Fi router',120,12,24,30,1,'6–20 W','Always on; small but steady load.'),
 ('Home','Living & tech','LED bulb',120,9,5,30,1,'5–15 W','Per bulb; change quantity for multiple lights.'),
 ('Workspace','Office equipment','Work laptop',120,55,8,22,.75,'25–100 W','Charger rating is a maximum, not constant draw.'),
 ('Workspace','Office equipment','Desktop computer',120,200,8,22,.70,'80–400 W','Active draw depends on workloads and hardware.'),
 ('Workspace','Office equipment','Computer monitor',120,30,8,22,1,'15–60 W','Display size/brightness affect draw.'),
 ('Workspace','Office equipment','Printer',120,350,.5,22,.30,'50–700 W','Brief printing peaks; idle electricity excluded unless included in hours.'),
 ('Workspace','Office equipment','Photocopier',120,550,1,22,.35,'150–1,000 W','Use power measurements for busy office equipment.'),
 ('Workspace','Office equipment','Point-of-sale terminal',120,30,12,30,1,'15–60 W','Many models are always on during trading.'),
 ('Workspace','Cooling & comfort','Office air conditioner',240,2000,10,22,.60,'900–4,000 W','Electrical power depends heavily on system sizing and conditions.'),
 ('Workspace','Cooling & comfort','Water cooler',120,100,24,30,.20,'70–200 W','Compressor/heating duty varies.'),
 ('Workspace','Lighting & network','Office LED light panel',120,36,10,22,1,'25–50 W','Per fitting, not per whole room.'),
 ('Workspace','Lighting & network','Network switch',120,35,24,30,1,'15–100 W','Higher with Power over Ethernet devices.'),
 ('Workspace','Lighting & network','Small server',120,300,24,30,.75,'120–700 W','Server can consume power continuously; measure for accuracy.'),
 ('Workspace','Lighting & network','Security camera',120,8,24,30,1,'4–15 W','Include any separate NVR/network equipment.'),
 ('Workspace','Industrial equipment','Industrial water pump',415,2200,6,26,.8,'750–7,500 W','Three-phase supply may apply. Motor electrical input and duty must be measured.'),
 ('Workspace','Industrial equipment','Air compressor',415,5500,4,26,.65,'2,000–15,000 W','Starts and cycling loads vary significantly; nameplate motor output is not electrical draw.'),
 ('Workspace','Industrial equipment','CNC milling machine',415,8000,5,22,.45,'3,000–25,000 W','Machine loads and idle consumption vary; measure input electricity.'),
 ('Workspace','Industrial equipment','Cold-room refrigeration',240,3500,24,30,.4,'1,000–10,000 W','Cooling system cycles. Defrost and fans may require separate accounting.'),
 ('Workspace','Industrial equipment','Warehouse ventilation fan',240,600,12,26,.8,'200–2,000 W','Multiple fans may operate at variable speeds.'),
 ('Workspace','Industrial equipment','Electric forklift charger',240,1800,5,22,.8,'1,000–5,000 W','Energy depends on charging efficiency and battery usage.'),
 ('Workspace','Commercial kitchen','Commercial dishwasher',240,3500,4,26,.6,'2,000–8,000 W','Heater cycling and hot-water supply vary.'),
 ('Workspace','Commercial kitchen','Commercial fridge',120,400,24,30,.45,'150–900 W','Compressor duty varies with door openings and room temperature.'),

]

CATALOG=[]
for i, (segment, group, name, voltage, watts, hours, days, duty, watt_range, note) in enumerate(_RAW, 1):
    CATALOG.append(dict(key=f'd{i:02d}',segment=segment,group=group,name=name,voltage=voltage,
                        watts=watts,hours_day=hours,days_month=days,duty_factor=duty,
                        watt_range=watt_range,note=note))
BY_KEY={x['key']:x for x in CATALOG}


def estimate_kwh(*, watts:float, hours_day:float, days_month:float, duty_factor:float, quantity:int=1)->float:
    """Energy estimate: W * hours/day * days/month * load factor * count / 1,000."""
    vals=(watts,hours_day,days_month,duty_factor,quantity)
    if any(not isfinite(float(v)) for v in vals) or watts<0 or hours_day<0 or hours_day>24 or days_month<0 or days_month>31 or not 0<=duty_factor<=1 or not 1<=quantity<=10000:
        raise ValueError('Invalid device usage assumptions')
    return watts*hours_day*days_month*duty_factor*quantity/1000


def estimate_device(device, rate:float)->dict:
    kwh=estimate_kwh(watts=device['watts'],hours_day=device['hours_day'],days_month=device['days_month'],duty_factor=device['duty_factor'],quantity=device['quantity'])
    return dict(device, monthly_kwh=kwh,monthly_kyd=kwh*rate)


def summarize_devices(devices,rate:float)->dict:
    result=[estimate_device(d,rate) for d in devices]
    by_group=defaultdict(list)
    for d in result:by_group[(d['segment'],d['group_name'])].append(d)
    return dict(items=result,by_group=dict(by_group),total_kwh=sum(x['monthly_kwh'] for x in result),
                total_cost=sum(x['monthly_kyd'] for x in result),
                home_cost=sum(x['monthly_kyd'] for x in result if x['segment']=='Home'),
                work_cost=sum(x['monthly_kyd'] for x in result if x['segment']=='Workspace'))
