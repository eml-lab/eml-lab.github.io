"""State-level quarterly GDP comparison and growth counterfactuals."""
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc
from shared.growth_scenario import growth_controls
from variables.gdp.counterfactual import baseline_us_growth, growth_bounds
from plotly.subplots import make_subplots
from config import CHART_HEIGHT
from variables.gdp.data import load_gdp_forecasts


def gdp_layout():
    return html.Div(className='population-page', children=[
        html.Header(className='header', style={'gridColumn': '1 / -1'}, children=[
            html.Div('GDP FORECASTING', className='eyebrow'),
            html.H1('Indiana GDP Forecasts'),
            html.P('Compare quarterly Indiana GDP forecasts with the corresponding U.S. GDP path.'),
        ]),
        html.Section(className='panel', children=[
            html.H2('GDP forecasts'),
            html.P('Quarterly statewide forecasts for Indiana and the United States, measured in millions of dollars.',
                   className='subtle'),
            html.H3('Alternative U.S. real GDP growth'),
            html.P('The baseline Indiana GDP forecast is based on U.S. real GDP projections from the Survey of Professional Forecasters (SPF). Annualized growth is applied uniformly across forecast quarters; 2026 applies to Q3–Q4 only. The published baseline retains its original quarterly growth pattern, so even the default annual rates can produce a different quarterly scenario.', className='subtle'),
            *growth_controls('gdp', baseline_us_growth(), growth_bounds()),
            dcc.Store(id='gdp-scenario'),
        ]),
        html.Section(className='panel', children=[
            html.H2('Quarterly GDP forecast'),
            dcc.Graph(id='gdp-chart', figure=gdp_figure(), config={'displaylogo': False}),
            html.Div(id='gdp-table', className='implied', children=gdp_table()),
        ]),
    ])


def gdp_figure(scenario=None):
    """Separate Indiana and U.S. panels; retain the original U.S. GDP path."""
    data = load_gdp_forecasts()
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                        vertical_spacing=0.16,
                        subplot_titles=("Indiana GDP forecast", "U.S. GDP path"))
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
    fig.update_yaxes(title_text='Indiana GDP (million $)', tickformat=',.0f', row=1, col=1)
    fig.update_yaxes(title_text='U.S. GDP (million $)', tickformat=',.0f', row=2, col=1)
    fig.update_xaxes(type='category')
    fig.update_xaxes(title_text='Forecast quarter', row=2, col=1)
    return fig


def gdp_table(scenario=None):
    data = load_gdp_forecasts()
    def fmt(value):
        return 'N/A' if pd.isna(value) else f'{float(value):,.2f}'
    return html.Div(className='population-table-scroll', children=[
        html.Table([
            html.Thead(html.Tr([
                html.Th('Quarter'), html.Th('Indiana GDP (million $)'),
                html.Th('U.S. GDP (million $)'),
                *([html.Th('Indiana counterfactual (million $)'), html.Th('Alternative U.S. path (million $)')] if scenario else []),
            ])),
            html.Tbody([
                html.Tr([html.Td(row['Quarter']), html.Td(fmt(row['Indiana'])),
                         html.Td(fmt(row['US path'])), *([html.Td(fmt(scenario['indiana'][scenario['quarters'].index(row['Quarter'])])), html.Td(fmt(scenario['us'][scenario['quarters'].index(row['Quarter'])]))] if scenario else [])])
                for _, row in data.iterrows()
            ]),
        ])
    ])
