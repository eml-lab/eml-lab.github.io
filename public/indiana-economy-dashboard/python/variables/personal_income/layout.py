"""State-level quarterly Personal Income comparison and growth counterfactuals."""
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc
from shared.growth_scenario import growth_controls
from variables.personal_income.counterfactual import baseline_us_growth, growth_bounds
from plotly.subplots import make_subplots
from config import CHART_HEIGHT
from variables.personal_income.data import load_personal_income_forecasts


def personal_income_layout():
    return html.Div(className='population-page', children=[
        html.Header(className='header', style={'gridColumn': '1 / -1'}, children=[
            html.Div('Personal Income FORECASTING', className='eyebrow'),
            html.H1('Indiana Personal Income Forecasts'),
            html.P('Compare quarterly Indiana Personal Income forecasts with the corresponding U.S. Personal Income path.'),
        ]),
        html.Section(className='panel', children=[
            html.H2('Personal Income forecasts'),
            html.P('Quarterly statewide forecasts for Indiana and the United States, measured in millions of current dollars (seasonally adjusted annual rates).',
                   className='subtle'),
            html.H3('Alternative U.S. personal income growth'),
            html.P('The baseline Indiana personal income forecast is based on U.S. personal income projections from the Congressional Budget Office (CBO). Annualized U.S. personal income growth is applied uniformly across forecast quarters; 2026 applies to Q3–Q4 only. The published baseline retains its original quarterly growth pattern, so even the default annual rates can produce a different quarterly scenario.', className='subtle'),
            *growth_controls('personal-income', baseline_us_growth(), growth_bounds(), reject=True),
            dcc.Store(id='personal-income-scenario'),
        ]),
        html.Section(className='panel', children=[
            html.H2('Quarterly Personal Income forecast'),
            dcc.Graph(id='personal-income-chart', figure=personal_income_figure(), config={'displaylogo': False}),
            html.Div(id='personal-income-table', className='implied', children=personal_income_table()),
        ]),
    ])


def personal_income_figure(scenario=None):
    """Separate Indiana and U.S. panels; retain the original U.S. Personal Income path."""
    data = load_personal_income_forecasts()
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                        vertical_spacing=0.16,
                        subplot_titles=("Indiana Personal Income forecast", "U.S. Personal Income path"))
    fig.add_trace(go.Scatter(x=data['Quarter'], y=data['Indiana'], mode='lines+markers',
                             name='Indiana forecast', line={'color': '#2563eb', 'width': 2.5},
                             connectgaps=False), row=1, col=1)
    fig.add_trace(go.Scatter(x=data['Quarter'], y=data['US path'], mode='lines+markers',
                             name='U.S. path', line={'color': '#ea580c', 'width': 2.5},
                             connectgaps=False), row=2, col=1)
    if scenario:
        for row, key, name, color in [(1, 'indiana', 'Indiana counterfactual', '#16a34a'), (2, 'us', 'Alternative U.S. path', '#9333ea')]:
            fig.add_trace(go.Scatter(x=scenario['quarters'], y=scenario[key], mode='lines+markers', name=name, line={'color':color,'width':2.5}), row=row, col=1)
    fig.update_layout(template='plotly_white', height=700,
                      margin={'l': 85, 'r': 30, 't': 65, 'b': 55},
                      legend={'orientation': 'h', 'y': 1.13, 'x': 0}, hovermode='x unified')
    fig.update_traces(hovertemplate='%{y:,.4f}<extra>%{fullData.name}</extra>')
    fig.update_yaxes(title_text='Indiana Personal Income (million $)', tickformat=',.0f', row=1, col=1)
    fig.update_yaxes(title_text='U.S. Personal Income (million $)', tickformat=',.0f', row=2, col=1)
    fig.update_xaxes(type='category')
    fig.update_xaxes(title_text='Forecast quarter', row=2, col=1)
    return fig


def personal_income_table(scenario=None):
    data = load_personal_income_forecasts()
    def fmt(value):
        return 'N/A' if pd.isna(value) else f'{float(value):,.2f}'
    return html.Div(className='population-table-scroll', children=[
        html.Table([
            html.Thead(html.Tr([
                html.Th('Quarter'), html.Th('Indiana Personal Income (million $)'),
                html.Th('U.S. Personal Income (million $)'),
                *([html.Th('Indiana counterfactual (million $)'), html.Th('Alternative U.S. path (million $)')] if scenario else []),
            ])),
            html.Tbody([
                html.Tr([html.Td(row['Quarter']), html.Td(fmt(row['Indiana'])),
                         html.Td(fmt(row['US path'])), *([html.Td(fmt(scenario['indiana'][scenario['quarters'].index(row['Quarter'])])), html.Td(fmt(scenario['us'][scenario['quarters'].index(row['Quarter'])]))] if scenario else [])])
                for _, row in data.iterrows()
            ]),
        ])
    ])
