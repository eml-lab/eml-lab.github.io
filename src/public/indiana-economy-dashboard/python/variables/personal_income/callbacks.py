from dash import html, Input, Output, State, ALL, ctx, no_update
from variables.personal_income.counterfactual import baseline_us_growth, run_state_personal_income_counterfactual_growth
from variables.personal_income.layout import personal_income_figure, personal_income_table
from shared.growth_scenario import scenario_message


def register_personal_income_callbacks(app):
    @app.callback(Output('personal-income-scenario','data'), Output('personal-income-scenario-message','children'), Output({'type':'personal-income-us-input','year':ALL},'value'), Input('personal-income-run','n_clicks'), Input('personal-income-reset-scenario','n_clicks'), State({'type':'personal-income-us-input','year':ALL},'value'), State({'type':'personal-income-us-input','year':ALL},'id'), prevent_initial_call=True)
    def update(run, reset, values, ids):
        if ctx.triggered_id == 'personal-income-reset-scenario':
            return None, '', [format(baseline_us_growth()[int(item['year'])], '.4f') for item in ids]
        try:
            result = run_state_personal_income_counterfactual_growth({int(item['year']):float(value) for item,value in zip(ids,values)})
        except (ValueError, TypeError, ArithmeticError, KeyError) as exc:
            return None, html.Span(f'Unable to generate scenario: {exc}.', style={'color':'#b91c1c'}), [no_update]*len(ids)
        return {'quarters':[str(t.to_period('Q')) for t in result['indiana'].index], 'indiana':result['indiana'].tolist(), 'us':result['us'].tolist()}, 'Counterfactual generated.', [no_update]*len(ids)

    @app.callback(Output('personal-income-chart','figure'), Output('personal-income-table','children'), Input('personal-income-scenario','data'))
    def display(scenario):
        return personal_income_figure(scenario), personal_income_table(scenario)
