from functools import lru_cache
from pathlib import Path
import pandas as pd
@lru_cache(maxsize=1)
def load_personal_income_forecasts():
    f = pd.read_csv(Path(__file__).resolve().parents[2] / 'data/personal_income/PI_IN_forecast.csv')
    f = f.loc[f['type'].eq('forecast'), ['Quarter','Indiana','US path']].copy()
    f[['Indiana','US path']] /= 1000
    return f
