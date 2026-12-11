"""Single percentage-point shift inputs for statewide scenarios."""
import math
from shared.growth_scenario import COUNTERFACTUAL_TEXT
from dash import dcc, html, Input, Output, State, ctx, no_update


def shift_controls(prefix, bound, explanation, baseline=None):
    children = [html.P(explanation, className='subtle'),
                html.P(COUNTERFACTUAL_TEXT, className='subtle'),
                html.P('A shift of 0 %p gives the published forecast. Inputs outside the allowed range are rejected; no counterfactual is generated.', className='subtle'),
                html.Label(f'Shift (%p), allowed range: {-bound:g} to +{bound:g}', className='field-label'),
                dcc.Input(id=prefix+'-shift', type='text', value='0', style={'width':'100%'})]
    if baseline is not None:
        children.append(html.P('Baseline U.S. growth (%): ' + '; '.join(f'{period}: {float(value):.4f}%' for period,value in baseline.items()),
                               className='subtle', style={'fontSize':'12px','marginTop':'8px'}))
    return children + [html.Button({'population': 'Generate population counterfactual', 'gdp': 'Generate gdp counterfactual'}.get(prefix, 'Generate counterfactual'), id=prefix+'-run', n_clicks=0, className='primary', style={'marginTop':'14px'}),
                       html.Button('Reset counterfactual', id=prefix+'-reset-scenario', n_clicks=0, className='month-button', style={'marginTop':'14px','marginLeft':'8px','padding':'8px 12px'}),
                       html.Div(id=prefix+'-scenario-message', role='status', className='message')]


def validate_shift(value, bound):
    try: s=float(value)
    except (TypeError,ValueError): raise ValueError(f'Enter a number between {-bound:g} and +{bound:g} %p.') from None
    if not math.isfinite(s) or abs(s)>bound:
        raise ValueError(f'Allowed range: {-bound:g} to +{bound:g} %p.')
    return s


def register_shift(app, prefix, bound, generate):
    @app.callback(Output(prefix+'-scenario','data'), Output(prefix+'-scenario-message','children'), Output(prefix+'-shift','value'),
                  Input(prefix+'-run','n_clicks'), Input(prefix+'-reset-scenario','n_clicks'), State(prefix+'-shift','value'), prevent_initial_call=True)
    def update(run, reset, value):
        if ctx.triggered_id == prefix+'-reset-scenario': return None, '', '0'
        if ctx.triggered_id != prefix+'-run': return no_update, no_update, no_update
        try:
            s=validate_shift(value,bound)
            result=generate(s)
        except (ValueError,TypeError,ArithmeticError,KeyError) as exc:
            return None, html.Span(f'Unable to generate scenario: {exc}', style={'color':'#b91c1c'}), no_update
        return result, f'Counterfactual generated. Shift: {s:+g} %p.', no_update
