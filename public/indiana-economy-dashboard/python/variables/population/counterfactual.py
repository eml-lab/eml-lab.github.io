"""Indiana STATE population counterfactual, adapted from Pop_1105.ipynb / pop_counterfactual.py.

Model (same as the published forecast in Pop_IN_county_forecast.xlsx)
  y_t = ln(Indiana_t), x_t = ln(US_t), annual 1970-2025 (data/population/Pop.xlsx, Sheet1)
  Step 1  kernel TVC cointegrating regression y_t = alpha(t/n) + beta(t/n) x_t + u_t,
          Epanechnikov kernel, bandwidth by LMCV (leave-(2*tau+1)-out, tau = 8, trim 5%)
  Step 2  (3,3) ECM in log differences
          dy_t = c + gamma*u_{t-1} + sum_{i=1..3} phi_i dy_{t-i} + sum_{j=1..3} theta_j dx_{t-j} + e_t
  Origin-fixed: CR and ECM estimated once on 1970-2025 and held fixed; in forecast years
          u_t = y_t - alpha(2025) - beta(2025) x_t.

Counterfactual input: one number, shift (percentage points). "U.S. population grows shift %p per year faster (+)
  or slower (-) than the baseline (shifted np2023) path." The shift is added to every forecast year's baseline
  growth, g_t -> g_t + shift, i.e. US_t = US_{t-1} * (1 + (g_t + shift)/100), so the whole U.S. path (and the
  Indiana forecast) moves up or down; shift = 0 reproduces the published forecast. The shift must be within
  [-MAX_SHIFT, MAX_SHIFT] = [-1, 1]; values outside are rejected.
  County forecasts are not recomputed.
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
MAX_SHIFT = 0.5                     # allowed |shift| in %p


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
    from variables.population.data import load_population_forecasts
    published, _ = load_population_forecasts()
    us_path = pd.concat([us_act, published["US path"]])
    bandwidth = select_bw(make_df(us_act, last, in_pop).iloc[:last - EST_START + 1])
    return us_act, in_pop, us_path, last, float(bandwidth)


def forecast_years():
    _, _, _, last, _ = _historical_inputs()
    return list(range(last + 1, FC_END + 1))


def shift_bounds():
    """Allowed range of the shift (%p)."""
    return {"min": -MAX_SHIFT, "max": MAX_SHIFT}


def baseline_us_path():
    """Published (shifted np2023) U.S. path for the forecast years (persons)."""
    return _historical_inputs()[2].loc[forecast_years()].astype(float)


def baseline_us_growth():
    """Annual U.S. growth (%) implied by the published (shifted np2023) path, by forecast year."""
    us_path = _historical_inputs()[2]
    return (100 * us_path.pct_change()).loc[forecast_years()].astype(float).to_dict()


def us_path_from_shift(shift_pp):
    """U.S. levels: every forecast year's baseline growth + shift_pp (no bound applied here)."""
    us_act, _, _, last, _ = _historical_inputs()
    years = forecast_years()
    g = np.array([baseline_us_growth()[y] for y in years])
    return pd.Series(float(us_act.loc[last]) * np.cumprod(1 + (g + float(shift_pp)) / 100), index=years)


def _forecast(us_series):
    us_act, in_pop, _, last, bandwidth = _historical_inputs()
    years = forecast_years()
    return pd.Series(np.exp(forecast_ecm33(make_df(us_series.loc[:FC_END], last, in_pop), bandwidth)), index=years)


@lru_cache(maxsize=1)
def baseline_indiana():
    """Published Indiana forecast (shift = 0)."""
    us_act = _historical_inputs()[0]
    return _forecast(pd.concat([us_act, baseline_us_path()]))


def run_state_population_counterfactual_shift(shift_pp):
    """Indiana population counterfactual from a single shift (%p) of U.S. population growth relative to the baseline.

    shift_pp: added to every forecast year's baseline U.S. growth; bounded to [-MAX_SHIFT, MAX_SHIFT]
    (values outside are rejected in "clipped").
    Returns a dict with the scenario and baseline levels (persons) for Indiana and the U.S., annual growth (%)
    by forecast year, the requested and used shift, and "clipped" (None, "min" or "max").
    """
    try:
        requested = float(shift_pp)
    except (TypeError, ValueError):
        raise ValueError("The U.S. population growth shift must be a number (percentage points).")
    if not np.isfinite(requested):
        raise ValueError("The U.S. population growth shift must be a finite number.")
    if abs(requested) > MAX_SHIFT:
        raise ValueError(f"Shift must be between {-MAX_SHIFT:g} and {MAX_SHIFT:g} %p.")
    used = requested
    clipped = None
    us_act, in_pop, _, last, _ = _historical_inputs()
    us_future = us_path_from_shift(used)
    indiana = _forecast(pd.concat([us_act, us_future]))
    gr = lambda f, hist: (100 * pd.concat([hist.loc[[last]], f]).pct_change()).iloc[1:]
    return {"indiana": indiana, "us": us_future,
            "baseline_indiana": baseline_indiana(), "baseline_us": baseline_us_path(),
            "requested": requested, "used": used, "clipped": clipped,
            "indiana_growth": gr(indiana, in_pop), "us_growth": gr(us_future, us_act),
            "baseline_indiana_growth": gr(baseline_indiana(), in_pop), "baseline_us_growth": gr(baseline_us_path(), us_act)}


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
