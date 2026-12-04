"""Execute original callback functions; no forecasting formula is implemented here."""
import json, importlib
from dash import Dash, ctx
from plotly.utils import PlotlyJSONEncoder
registry=Dash(); loaded=set()
GROUPS={
 'navigation':('shared.navigation','register_navigation_callbacks'),
 'population':('variables.population.callbacks','register_population_callbacks'),
 'gdp':('variables.gdp.callbacks','register_gdp_callbacks'),
 'personal_income':('variables.personal_income.callbacks','register_personal_income_callbacks'),
 'nonfarm_editor':('variables.nonfarm_employment.editor','register_editor_callbacks'),
 'nonfarm_forecast':('variables.nonfarm_employment.callbacks','register_forecast_callbacks'),
 'counties':('shared.county_callbacks','register_laus_callbacks'),
}
def ensure(group):
    if group not in loaded:
        module, fn=GROUPS[group]; getattr(importlib.import_module(module),fn)(registry); loaded.add(group)
def encode(obj): return json.dumps(obj,cls=PlotlyJSONEncoder, separators=(',',':'))
def invoke(group,key,args,trigger):
    ensure(group); cb=registry.callbacks[key]; ctx.triggered_id=trigger
    result=cb['fn'](*args)
    return encode([result] if len(cb['outputs'])==1 else result)
