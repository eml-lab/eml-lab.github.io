"""Shared annual growth inputs and clipping notifications."""
from dash import html, dcc
import math


COUNTERFACTUAL_TEXT = 'What is a counterfactual? A counterfactual explores a hypothetical scenario: what would the forecast look like if certain economic conditions were different? Adjust the available inputs to compare the resulting forecast with the baseline forecast.'


def growth_controls(prefix, baseline, bounds, reject=False, explanation=None):
    if reject:
        bounds = dict(bounds, min=math.ceil(bounds["min"] * 10000) / 10000, max=math.floor(bounds["max"] * 10000) / 10000)
    return [
        *([html.P(explanation, className='subtle')] if explanation else []),
        html.P(COUNTERFACTUAL_TEXT, className='subtle'),
        html.P(f'Enter annual U.S. growth rates (%) for every forecast year. Historical bounds: {bounds["min"]:.4f}% to {bounds["max"]:.4f}% ({bounds["first_year"]}–{bounds["last_year"]}). {"Inputs outside these bounds are rejected; no counterfactual is generated." if reject else "Inputs outside these bounds are clipped."}', className='subtle'),
        html.Div([html.Div([html.Label(str(year), className='field-label'),
            dcc.Input(id={'type': prefix+'-us-input', 'year': int(year)}, type='text', value=f"{value:.4f}", style={'width':'100%'})], style={'flex':'1 1 130px'}) for year,value in baseline.items()], style={'display':'flex','flexWrap':'wrap','gap':'10px'}),
        html.Button(f'Generate {prefix} counterfactual', id=prefix+'-run', n_clicks=0, className='primary', style={'marginTop':'14px'}),
        html.Button('Reset counterfactual', id=prefix+'-reset-scenario', n_clicks=0, className='month-button', style={'marginTop':'14px','marginLeft':'8px','padding':'8px 12px'}),
        html.Div(id=prefix+'-scenario-message', role='status', className='message'),
    ]


def scenario_message(result):
    return 'Counterfactual generated.' + ''.join(f' {year}: requested {result["requested"].loc[year]:.4f}%, used {result["used"].loc[year]:.4f}% (historical {bound} bound).' for year,bound in result['clipped'].items())
