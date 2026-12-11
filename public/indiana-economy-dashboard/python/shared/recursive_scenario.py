"""Statewide recursive shifts relative to the published 2026 forecasts.

Employment and wages: coefficients recovered exactly from the published AR
recursions, checked against the README and actuals. Unemployment: use the
README's lags 1 and 12, refit from LAUS through 2026-09; the published path
actually uses lags 1,3,5,12. A fixed baseline correction anchors the forecast
while the README AR coefficients govern the scenario response. No scenario
changes these coefficients or the published baseline.
"""
from functools import lru_cache
from pathlib import Path
import math
import pandas as pd
import numpy as np
from dash import html
from shared.shift_controls import validate_shift

DATA=Path(__file__).resolve().parents[1]/'data'
SPECS={
 'total_employment': ('LAUS_E_IN_county_forecast.xlsx','IN_OOS_2023-10_2026-09','IN_forecast_2026-10_2029-09','Month','Indiana actual','Indiana',12,.3,{1:.8261968074538366,12:-.12163196769289908}),
 'unemployment_rate': ('LAUS_UR_IN_county_forecast.xlsx','IN_UR_OOS_2023-10_2026-09','IN_UR_forecast_2026-10_2029-09','Month','Indiana UR actual','Indiana UR',12,.1,{1:.8052872570349606,12:-.13489559232452583}),
 'wages_salaries': ('QCEW_W_IN_county_forecast.xlsx','IN_OOS_2023Q2_2026Q1','IN_forecast_2026Q2_2029Q1','Quarter','Indiana actual','Indiana',4,.3,{1:.460394656796028}),
}
EXPLANATIONS={
 'total_employment':'Add the same percentage-point shift to predicted year-over-year employment growth each month. The adjusted level is fed back into the next prediction. County forecasts are unchanged.',
 'unemployment_rate':'Add the same percentage-point shift to the predicted unemployment rate each month, then feed the adjusted rate back into subsequent predictions. The scenario uses the README’s lag-1 and lag-12 response around the published baseline. County forecasts are unchanged.',
 'wages_salaries':'Add the same percentage-point shift to predicted year-over-year wages and salaries growth each quarter. The adjusted level is fed back into the next prediction. County forecasts are unchanged.',
}

@lru_cache(maxsize=3)
def paths(variable):
    fn, hist_sheet, fc_sheet, date, actual, level, lag, bound, phi = SPECS[variable]
    workbook=DATA/variable/fn
    history=pd.read_excel(workbook,sheet_name=hist_sheet)
    forecast=pd.read_excel(workbook,sheet_name=fc_sheet)
    forecast=forecast.loc[forecast['type'].astype(str).str.lower().eq('forecast')]
    freq='Q' if lag==4 else 'M'
    hi=pd.PeriodIndex(history[date].astype(str),freq=freq); fi=pd.PeriodIndex(forecast[date].astype(str),freq=freq)
    a=pd.Series(pd.to_numeric(history[actual],errors='raise').to_numpy(dtype=float),index=hi).sort_index()
    b=pd.Series(pd.to_numeric(forecast[level],errors='raise').to_numpy(dtype=float),index=fi).sort_index()
    if len(a)<lag+max(phi) or a.index[-1]+1!=b.index[0] or not a.index.equals(pd.period_range(a.index[0],a.index[-1],freq=freq)) or not b.index.equals(pd.period_range(b.index[0],b.index[-1],freq=freq)):
        raise ValueError('Unexpected historical or forecast dates in the published workbook.')
    if not np.isfinite(a).all() or not np.isfinite(b).all() or (a<=0).any() or (b<=0).any():
        raise ValueError('Invalid published historical or forecast values.')
    return a,b


def recursive_path(history, baseline, lag, phi, shift, rate=False):
    """Predict from the fixed AR and recursively shift arithmetic YoY growth.

    Base model prediction in transformed growth is anchored at the published
    baseline; lagged deviations are exactly the AR response to adjusted history.
    For employment/wages, the level from predicted log growth is converted to
    arithmetic growth BEFORE applying the shift (README steps 1–4).
    """
    actual=np.asarray(history,dtype=float); base=np.asarray(baseline,dtype=float)
    full=np.r_[actual,base]; transform=(lambda x:x) if rate else np.log
    transformed=transform(full)
    bg=transformed[lag:]-transformed[:-lag]
    dev=[0.0]*len(actual); adjusted=list(actual); growth=[]; base_growth=[]
    for i,value in enumerate(base):
        t=len(actual)+i
        predicted=bg[t-lag]+sum(coef*dev[t-k] for k,coef in phi.items())
        prior=adjusted[t-lag]
        if rate:
            level=prior+predicted+shift
            actual_g=level-prior
            b_g=value-full[t-lag]
            display_g=actual_g
        else:
            arithmetic=math.expm1(predicted)+shift/100
            if arithmetic<=-1: raise ValueError('Shift produces a nonpositive level.')
            level=prior*(1+arithmetic)
            actual_g=math.log1p(arithmetic)
            b_g=100*(value/full[t-lag]-1)
            display_g=100*arithmetic
        adjusted.append(float(value) if shift==0 else level)
        dev.append(0.0 if shift==0 else actual_g-bg[t-lag])
        growth.append(float(b_g) if shift==0 else display_g); base_growth.append(float(b_g))
    scenario=np.array(adjusted[len(actual):])
    difference=scenario-base if rate else 100*(scenario/base-1)
    return scenario.tolist(), growth, base_growth, difference.tolist()


def generate(variable, value):
    *_,lag,bound,phi=SPECS[variable]
    s=validate_shift(value,bound); a,b=paths(variable)
    rate=variable=='unemployment_rate'
    levels,g,bg,diff=recursive_path(a,b,lag,phi,s,rate)
    return {'periods':list(map(str,b.index)),'indiana':levels,'yoy':g,'baseline_yoy':bg,'diff':diff}


def scenario_table(periods, series, variable, scenario):
    rate=variable=='unemployment_rate'; wages=variable=='wages_salaries'
    headers=['Quarter' if wages else 'Month','Indiana forecast','Indiana counterfactual',
             'Level difference (%p)' if rate else 'Level difference (%)',
             'Baseline YoY change (%p)' if rate else 'Baseline YoY growth (%)',
             'Counterfactual YoY change (%p)' if rate else 'Counterfactual YoY growth (%)',
             'YoY difference (%p)']
    def fmt(x): return f'{x:.3f}%' if rate else f'{x:,.2f}' if wages else f'{x:,.0f}'
    rows=[]
    for i,p in enumerate(periods):
        vals=[str(p) if wages else pd.Timestamp(p).strftime('%b %Y'),fmt(series['Indiana forecast'][i]),fmt(series['Indiana counterfactual'][i]),
              f"{scenario['diff'][i]:+.4f}",f"{scenario['baseline_yoy'][i]:.4f}",f"{scenario['yoy'][i]:.4f}",f"{scenario['yoy'][i]-scenario['baseline_yoy'][i]:+.4f}"]
        rows.append(html.Tr([html.Td(v) for v in vals]))
    return html.Div(className='population-table-scroll',children=[html.Table([html.Thead(html.Tr([html.Th(h) for h in headers])),html.Tbody(rows)])])
