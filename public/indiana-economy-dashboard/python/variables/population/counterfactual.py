"""Indiana STATE population counterfactual, adapted from Pop_1105.ipynb / pop_counterfactual.py.

Model (same as the published forecast in Pop_IN_county_forecast.xlsx)
  y_t = ln(Indiana_t), x_t = ln(US_t), annual 1970-2025 (data/population/Pop.xlsx, Sheet1)
  Step 1  kernel TVC cointegrating regression y_t = alpha(t/n) + beta(t/n) x_t + u_t,
          Epanechnikov kernel, bandwidth by LMCV (leave-(2*tau+1)-out, tau = 8, trim 5%)
  Step 2  (3,3) ECM in log differences
          dy_t = c + gamma*u_{t-1} + sum_{i=1..3} phi_i dy_{t-i} + sum_{j=1..3} theta_j dx_{t-j} + e_t
  Origin-fixed: CR and ECM estimated once on 1970-2025 and held fixed; in forecast years
          u_t = y_t - alpha(2025) - beta(2025) x_t.

Counterfactual input: annual U.S. population growth (%) for each forecast year,
  US_t = US_2025 * prod_{s<=t} (1 + g_s/100). Each g_s is bounded to the historical range of
  annual U.S. growth in the data, [min, max] of 100*(US_t/US_{t-1} - 1) over 1971-2025;
  values outside are rejected. County forecasts are not recomputed.
"""
from functools import lru_cache
from pathlib import Path
import numpy as np
import pandas as pd
import statsmodels.api as sm

POP_FILE = Path(__file__).resolve().parents[2] / "data" / "population" / "Pop.xlsx"
EST_START, FC_END = 1970, 2029
TAU, TRIM, P = 8, 0.05, 3
Y, X = "ln_IN", "ln_US"


def epanechnikov(u):
    return np.where(np.abs(u) <= 1.0, 0.75 * (1.0 - u ** 2), 0.0)


def make_df(x_series, y_end, in_pop):
    yrs = range(EST_START, int(x_series.index.max()) + 1)
    d = pd.DataFrame({"Year": list(yrs)})
    d[Y] = np.log(in_pop.reindex(yrs).where(lambda s: s.index <= y_end)).values
    d[X] = np.log(x_series.reindex(yrs)).values
    return d


def _local_ls(W, Xm, y, cond_max=1e12):
    n, k = Xm.shape
    S = (W @ (Xm[:, :, None] * Xm[:, None, :]).reshape(n, k * k)).reshape(-1, k, k)
    b = W @ (Xm * y[:, None]); beta = np.full(b.shape, np.nan)
    ok = (W.sum(axis=1) > 0) & (np.linalg.cond(S) < cond_max)
    if ok.any(): beta[ok] = np.linalg.solve(S[ok], b[ok][..., None])[..., 0]
    return beta


def _design(df):
    y = df[Y].astype(float).values; x = df[X].astype(float).values
    return y, np.column_stack([np.ones(len(y)), x - x.mean()])


def select_bw(df, tau=TAU, trim=TRIM, n_grid=60):
    # LMCV: leave-(2 tau + 1)-out CV, trimmed; grid floor 3(tau+2)/n. Returns the bandwidth in years.
    y, Xm = _design(df); n = len(y); r = np.arange(1, n + 1) / n; idx = np.arange(n)
    w = (r >= trim) & (r <= 1 - trim); grid = np.geomspace(max(3.0 * (tau + 2) / n, 0.02), 1.0, n_grid)
    def cv(bw):
        W = epanechnikov((r[:, None] - r[None, :]) / bw); W[np.abs(idx[:, None] - idx[None, :]) <= tau] = 0.0
        e = y[w] - np.sum(_local_ls(W[w], Xm, y) * Xm[w], axis=1)
        return np.sum(e ** 2) / n if np.all(np.isfinite(e)) else np.inf
    return grid[np.argmin([cv(b) for b in grid])] * n


def fit_cr(df, bwy):
    # returns u_hat and the end-point CR coefficients (alpha on the original x scale, beta)
    y, Xm = _design(df); n = len(y); r = np.arange(1, n + 1) / n
    B = _local_ls(epanechnikov((r[:, None] - r[None, :]) / (bwy / n)), Xm, y)
    xbar = df[X].astype(float).mean()
    return pd.Series(y - np.sum(B * Xm, axis=1), index=df.index), B[-1, 0] - B[-1, 1] * xbar, B[-1, 1]


def fit_ecm(df, u_hat, p=P):
    dy, dx = df[Y].diff(), df[X].diff()
    e = pd.DataFrame({"dy": dy, "u_lag1": u_hat.shift(1)}, index=df.index)
    for i in range(1, p + 1): e[f"dy_lag{i}"] = dy.shift(i)
    for j in range(1, p + 1): e[f"dx_lag{j}"] = dx.shift(j)
    e = e.dropna()
    return sm.OLS(e["dy"], sm.add_constant(e.drop(columns="dy"), has_constant="add")).fit()


def forecast_ecm33(df, bwy, p=P):
    """Origin-fixed (3,3) ECM forecast for the rows after the known sample. Returns log Indiana (array)."""
    d = df.reset_index(drop=True).copy(); T0 = int(d[Y].notna().sum())
    known = d.iloc[:T0]
    u, a_end, b_end = fit_cr(known, bwy)
    b = fit_ecm(known, u, p).params
    dx = d[X].diff()
    for T in range(T0, len(d)):
        dy = d[Y].diff()
        u_last = d.loc[T - 1, Y] - a_end - b_end * d.loc[T - 1, X]
        d.loc[T, Y] = d.loc[T - 1, Y] + b["const"] + b["u_lag1"] * u_last \
            + sum(b[f"dy_lag{i}"] * dy.iloc[T - i] for i in range(1, p + 1)) \
            + sum(b[f"dx_lag{j}"] * dx.iloc[T - j] for j in range(1, p + 1))
    return d[Y].values[T0:]


@lru_cache(maxsize=1)
def _historical_inputs():
    pop = pd.read_excel(POP_FILE, sheet_name="Sheet1", index_col=0)
    us_act = pop["US_actual"].dropna()
    us_proj = pop["US_forecast"].dropna()
    in_pop = pop["Indiana"].dropna()
    last = int(us_act.index.max())
    # Shift the np2023 U.S. projection to the last actual level in logs (ratio), as in Pop_1105.
    shift = np.log(us_act.loc[last]) - np.log(us_proj.loc[last])
    us_path = pd.concat([us_act, np.exp(np.log(us_proj.loc[last + 1:FC_END]) + shift)])
    bandwidth = select_bw(make_df(us_act, last, in_pop).iloc[:last - EST_START + 1])
    return us_act, in_pop, us_path, last, float(bandwidth)


def forecast_years():
    _, _, _, last, _ = _historical_inputs()
    return list(range(last + 1, FC_END + 1))


@lru_cache(maxsize=1)
def growth_bounds():
    """Historical range of annual U.S. population growth (%), 100*(US_t/US_{t-1} - 1) over the actual data."""
    us_act = _historical_inputs()[0]
    g = 100 * us_act.pct_change().dropna()
    return {"min": float(g.min()), "max": float(g.max()),
            "min_year": int(g.idxmin()), "max_year": int(g.idxmax()),
            "first_year": int(g.index.min()), "last_year": int(g.index.max())}


def baseline_us_growth():
    """Annual U.S. growth (%) implied by the published (shifted np2023) path, by forecast year."""
    us_path = _historical_inputs()[2]
    return (100 * us_path.pct_change()).loc[forecast_years()].astype(float).to_dict()


def _forecast(us_series):
    us_act, in_pop, _, last, bandwidth = _historical_inputs()
    years = forecast_years()
    return pd.Series(np.exp(forecast_ecm33(make_df(us_series.loc[:FC_END], last, in_pop), bandwidth)), index=years)


def run_state_population_counterfactual_growth(growth_pct):
    """Indiana counterfactual from annual U.S. growth rates.

    growth_pct: mapping year -> U.S. growth (%) for every forecast year.
    Returns a dict with the Indiana forecast (persons), the U.S. level path (persons), the requested and
    used growth (%) and an empty clipping record for compatibility.
    """
    us_act, _, _, last, _ = _historical_inputs()
    years = forecast_years()
    if set(map(int, growth_pct)) != set(years):
        raise ValueError(f"Provide U.S. population growth (%) for all forecast years: {years}.")
    requested = pd.Series({int(k): float(v) for k, v in growth_pct.items()}).sort_index()
    if not np.isfinite(requested.to_numpy()).all():
        raise ValueError("All U.S. population growth rates must be finite numbers.")
    b = growth_bounds()
    bad = requested[(requested < b["min"]) | (requested > b["max"])]
    if not bad.empty:
        details = ", ".join(f"{y}: {v:.4f}%" for y, v in bad.items())
        raise ValueError(f"Growth outside historical bounds ({np.ceil(b['min']*10000)/10000:.4f}% to {np.floor(b['max']*10000)/10000:.4f}%): {details}. No counterfactual generated")
    used = requested.copy()
    us_future = pd.Series(us_act.loc[last] * np.cumprod(1 + used.to_numpy() / 100), index=years)
    indiana = _forecast(pd.concat([us_act, us_future]))
    clipped = {int(y): ("min" if requested[y] < b["min"] else "max")
               for y in years if requested[y] != used[y]}
    return {"indiana": indiana, "us": us_future, "requested": requested, "used": used, "clipped": clipped}


def run_state_population_counterfactual(alternative_us):
    """Indiana levels indexed by forecast year for a complete alternative U.S. level path (persons).

    Kept for compatibility; this entry point does not apply the growth bound.
    """
    us_act, _, _, _, _ = _historical_inputs()
    years = forecast_years()
    if set(map(int, alternative_us)) != set(years):
        raise ValueError(f"Provide U.S. population levels for all forecast years: {years}.")
    values = pd.Series({int(k): float(v) for k, v in alternative_us.items()}).sort_index()
    if not np.isfinite(values.to_numpy()).all() or (values <= 0).any():
        raise ValueError("All U.S. population levels must be finite and positive.")
    return _forecast(pd.concat([us_act, values]))
