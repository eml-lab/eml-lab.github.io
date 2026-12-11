from dash import Input, Output
from variables.gdp.counterfactual import run_state_gdp_counterfactual_shift
from variables.gdp.data import load_gdp_forecasts
from variables.gdp.layout import gdp_figure, gdp_table
from shared.shift_controls import register_shift


def register_gdp_callbacks(app):
    def generate(shift):
        state=load_gdp_forecasts()
        if shift==0:
            return {'quarters':state['Quarter'].tolist(),'indiana':state['Indiana'].tolist(),'us':state['US path'].tolist()}
        result=run_state_gdp_counterfactual_shift(shift)
        qs=[str(t.to_period('Q')) for t in result['indiana'].index]
        if qs!=state['Quarter'].tolist(): raise ValueError('Counterfactual and published forecast dates differ.')
        return {'quarters':qs,'indiana':result['indiana'].tolist(),'us':result['us'].tolist()}
    register_shift(app,'gdp',1.0,generate)

    @app.callback(Output('gdp-chart','figure'), Output('gdp-table','children'), Input('gdp-scenario','data'))
    def display(scenario):
        return gdp_figure(scenario),gdp_table(scenario)
