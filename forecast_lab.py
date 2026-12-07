"""Transparent billing-history forecasts with walk-forward evaluation.

Monthly bills support total-building projections, *not* attribution to specific appliances.
Temperatures here mean actual averages over billing periods, not today's weather.
"""
from __future__ import annotations
from datetime import date, timedelta
from statistics import median
import math
import numpy as np


def _bill_days(b):
    return max(1,(date.fromisoformat(b['period_end'])-date.fromisoformat(b['period_start'])).days+1)


def _rows(bills):
    rows=sorted([dict(r) for r in bills],key=lambda r:(r['period_end'],r.get('id',0)))
    # Do not train on overlapping/duplicate periods: these would count the same usage twice.
    clean=[]; last_end=None; excluded=0
    for r in rows:
        start=date.fromisoformat(r['period_start']); end=date.fromisoformat(r['period_end'])
        if last_end is not None and start<=last_end:
            excluded+=1; continue
        if _bill_days(r)>94 or float(r['usage_kwh'])<0:
            excluded+=1;continue
        clean.append(r);last_end=end
    return clean,excluded


def _midpoint(b):
    start=date.fromisoformat(b['period_start'])
    return start+timedelta(days=(_bill_days(b)-1)//2)


def _features(rows, target_mid, *, temperatures=False, target_temp=None):
    first=_midpoint(rows[0]); ms=[]
    for r in rows:
        d=_midpoint(r)
        t=(d.year-first.year)*12+(d.month-first.month)
        ms.append([1.0,t/12.0,math.sin(2*math.pi*d.month/12),math.cos(2*math.pi*d.month/12)] +
                  ([max(0.,float(r['outdoor_temp_c'])-24)] if temperatures else []))
    d=target_mid
    x_t=[1.0,((d.year-first.year)*12+(d.month-first.month))/12,
         math.sin(2*math.pi*d.month/12),math.cos(2*math.pi*d.month/12)]
    if temperatures:x_t.append(max(0.,float(target_temp)-24))
    return np.array(ms),np.array(x_t)


def _estimate(rows, target_mid, target_temp=None, allow_weather=True):
    daily=np.asarray([float(r['usage_kwh'])/_bill_days(r) for r in rows])
    if len(rows)<8:
        latest=daily[-3:]
        return max(0.,float(latest[-1]*.5+latest[-2]*.3+latest[-3]*.2)), 'Weighted recent-use forecast (limited history)',False
    eligible=(allow_weather and target_temp is not None and len(rows)>=12 and
              all(r.get('outdoor_temp_c') is not None for r in rows) and
              np.ptp([max(0.,float(r['outdoor_temp_c'])-24) for r in rows])>=2)
    x,xt=_features(rows,target_mid,temperatures=eligible,target_temp=target_temp)
    # Ridge reduces overfitting to a single hot month or sudden load change.
    regularization=np.diag([0.0,1.5,4.0,4.0]+([8.0] if eligible else []))
    w=np.linalg.solve(x.T@x+regularization,x.T@daily)
    if eligible and w[-1]<0: # Do not claim cooling demand falls as heat rises without supporting measurements.
        eligible=False;x,xt=_features(rows,target_mid)
        regularization=np.diag([0.0,1.5,4.0,4.0])
        w=np.linalg.solve(x.T@x+regularization,x.T@daily)
    predicted=max(0.,float(xt@w))
    method='Regularized trend and seasonality model'+(' + observed temperature response' if eligible else '')
    return predicted,method,bool(eligible)


def _next_period(rows):
    last_end=date.fromisoformat(rows[-1]['period_end'])
    lengths=[_bill_days(r) for r in rows[-6:]]
    # Real bills may contain odd 60- or 90-day periods; avoid projecting those as a month.
    days=max(28,min(33,round(median(lengths))))
    start=last_end+timedelta(days=1)
    end=start+timedelta(days=days-1)
    mid=start+timedelta(days=days//2)
    return start,end,mid,days


def _backtest(rows):
    # Expanding-window *one bill ahead* evaluation. Never train on the bill being predicted.
    if len(rows)<6:return []
    out=[]
    for cutoff in range(max(3,len(rows)-10),len(rows)):
        train=rows[:cutoff];hold=rows[cutoff]
        prev_end=date.fromisoformat(train[-1]['period_end'])
        start=date.fromisoformat(hold['period_start'])
        if (start-prev_end).days>70:continue # No claim of one-period-ahead error after long gaps.
        # Use bill-only predictors for fair forward validation; future average weather
        # is unknown at prediction time and must not leak from the holdout bill.
        pred,method,weather=_estimate(train,_midpoint(hold),None)
        actual=float(hold['usage_kwh'])/_bill_days(hold)
        naive=np.mean([float(r['usage_kwh'])/_bill_days(r) for r in train[-3:]])
        out.append({'period':hold['period_end'],'actual_kwh':round(actual*_bill_days(hold),1),
                    'predicted_kwh':round(pred*_bill_days(hold),1),
                    'naive_kwh':round(naive*_bill_days(hold),1),
                    'daily_actual':actual,'daily_pred':pred,'daily_naive':naive,
                    'uses_weather':weather})
    return out


def make_forecast(bills, building=None, *, expected_temp=None):
    rows,excluded=_rows(bills)
    if len(rows)<3:return None
    if expected_temp is not None:
        if not math.isfinite(float(expected_temp)) or not -20<=float(expected_temp)<=55:
            raise ValueError('Expected average outdoor temperature must be between -20°C and 55°C.')
    start,end,mid,days=_next_period(rows)
    bt=_backtest(rows)
    model_wape=naive_wape=None
    if len(bt)>=3:
        denom=sum(x['daily_actual'] for x in bt)
        if denom>0:
            model_wape=100*sum(abs(x['daily_pred']-x['daily_actual']) for x in bt)/denom
            naive_wape=100*sum(abs(x['daily_naive']-x['daily_actual']) for x in bt)/denom
    pred_daily,method,weather=_estimate(rows,mid,expected_temp)
    fallback=False
    chosen_wape=model_wape
    if model_wape is not None and naive_wape is not None and model_wape>naive_wape*1.10 and len(rows)>=8:
        daily=[float(r['usage_kwh'])/_bill_days(r) for r in rows]
        pred_daily=float(np.mean(daily[-3:]));fallback=True
        method='Regularized model checked against history; recent-use baseline selected'
        weather=False
        chosen_wape=naive_wape
    kwh=round(pred_daily*days,1)
    if building and float(building['energy_rate'])+float(building['fuel_rate'])>0:
        unit=float(building['energy_rate'])+float(building['fuel_rate'])
        fixed=float(building['fixed_fee'])
        demand=float(building['demand_rate'])*float(rows[-1]['demand_kw']) if rows[-1]['demand_kw'] else 0.
        rate_source='Configured energy and fuel rates, plus fixed and applicable latest demand charges'
    else:
        recent=rows[-6:];usage=sum(float(r['usage_kwh']) for r in recent)
        unit=sum(float(r['total_kyd']) for r in recent)/usage if usage else 0.
        fixed=demand=0.
        rate_source='Recent bills’ blended effective cost/kWh (not an official tariff calculation)'
    spread=0.20
    if model_wape is not None:
        ratios=[abs((r['daily_naive'] if fallback else r['daily_pred'])-r['daily_actual'])/max(r['daily_actual'],1e-9) for r in bt if r['daily_actual']>0]
        if ratios:spread=min(.70,max(.10,float(np.quantile(ratios,.8))*1.25))
    else:
        rates=[float(r['usage_kwh'])/_bill_days(r) for r in rows[-6:]]
        spread=min(.60,max(.15,float(np.std(rates))/max(np.mean(rates),1e-6)*1.5))
    temp_samples=sum(r.get('outdoor_temp_c') is not None for r in rows)
    warnings=[]
    if excluded:warnings.append(f'{excluded} overlapping or invalid bill(s) were omitted from training.')
    if len(rows)<8:warnings.append('Limited history: trend and seasonal patterns cannot yet be validated.')
    if len(bt)<3:warnings.append('At least six non-overlapping bills are needed to display historical backtest error.')
    if (date.today()-date.fromisoformat(rows[-1]['period_end'])).days>75:
        warnings.append('Your latest bill is older than 75 days: this forecasts the period immediately after that bill, not necessarily the current month.')
    if expected_temp is not None and not weather:
        warnings.append('Weather adjustment was not used: provide at least 12 bills with measured period-average temperatures showing sufficient variation.')
    if fallback:warnings.append('Historical backtesting favored the simpler recent-use model; it was used for the estimate.')
    if not rows[-1].get('is_demo') and any(r.get('is_demo') for r in rows):
        warnings.append('Historical series includes synthetic demo bills. Accuracy scores are not real-world validation.')
    return {'month':mid.strftime('%B %Y'), 'period_start':str(start),'period_end':str(end),
            'days':days,'kwh':kwh,'low_kwh':round(max(0,kwh*(1-spread)),1),
            'high_kwh':round(kwh*(1+spread),1),'cost':round(kwh*unit+fixed+demand,2),
            'low_cost':round(max(0,kwh*(1-spread))*unit+fixed+demand,2),
            'high_cost':round(kwh*(1+spread)*unit+fixed+demand,2),
            'method':method,'source':rate_source,'spread_pct':round(spread*100),
            'trained_count':len(rows),'excluded_count':excluded,'weather_count':temp_samples,
            'weather_used':weather,'expected_temp_c':expected_temp,
            'model_wape_pct':round(chosen_wape,1) if chosen_wape is not None else None,
            'baseline_wape_pct':round(naive_wape,1) if naive_wape is not None else None,
            'backtest_count':len(bt),'backtests':bt,'used_baseline':fallback,'warnings':warnings,
            'demo_data':any(r.get('is_demo') for r in rows)}
