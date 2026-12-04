from dash import Input, Output, State, ALL, ctx, no_update
from variables.gdp.counterfactual import baseline_us_growth, run_state_gdp_counterfactual_growth
from variables.gdp.layout import gdp_figure, gdp_table
from shared.growth_scenario import scenario_message


def register_gdp_callbacks(app):
    @app.callback(Output('gdp-scenario','data'), Output('gdp-scenario-message','children'), Output({'type':'gdp-us-input','year':ALL},'value'), Input('gdp-run','n_clicks'), Input('gdp-reset-scenario','n_clicks'), State({'type':'gdp-us-input','year':ALL},'value'), State({'type':'gdp-us-input','year':ALL},'id'), prevent_initial_call=True)
    def update(run, reset, values, ids):
        if ctx.triggered_id == 'gdp-reset-scenario':
            return None, '', [format(baseline_us_growth()[int(item['year'])], '.4f') for item in ids]
        try:
            result = run_state_gdp_counterfactual_growth({int(item['year']):float(value) for item,value in zip(ids,values)})
        except (ValueError, TypeError, ArithmeticError, KeyError) as exc:
            return no_update, f'Unable to generate scenario: {exc}. Enter growth rates for every year.', [no_update]*len(ids)
        return {'quarters':[str(t.to_period('Q')) for t in result['indiana'].index], 'indiana':result['indiana'].tolist(), 'us':result['us'].tolist()}, scenario_message(result), [no_update]*len(ids)

    @app.callback(Output('gdp-chart','figure'), Output('gdp-table','children'), Input('gdp-scenario','data'))
    def display(scenario):
        return gdp_figure(scenario), gdp_table(scenario)
