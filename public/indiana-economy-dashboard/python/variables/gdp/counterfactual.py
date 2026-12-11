"""Indiana STATE real GDP counterfactual, adapted from LTHF_GDP_final.ipynb (same structure as pop_counterfactual.py).

Model (same as the published forecast in GDP_IN_forecast.xlsx)
  y_t = ln(Indiana_t), x_t = ln(US_t), quarterly real GDP 2005Q1-2026Q2 (GDP.xlsx: columns US, Indiana)
  Step 1  split kernel TVC cointegrating regression y_t = alpha(t/n) + beta(t/n) x_t + u_t,
          pre 2005Q1-2020Q1 and post 2020Q2- estimated separately (h_post = h_pre * n_pre / n_post),
          Epanechnikov kernel, h_pre by LMCV on the pre sample (leave-(2*tau+1)-out, tau = 3, trim 5%)
  Step 2  ECM in log differences with lags P = Q = 1 and dummy D20Q3
          dy_t = c + gamma*u_{t-1} + delta*D20Q3_t + phi_1 dy_{t-1} + theta_1 dx_{t-1} + e_t
  Origin-fixed: CR and ECM estimated once on 2005Q1-2026Q2 and held fixed; in forecast quarters
          u_t = y_t - alpha(end) - beta(end) x_t, with the post-sample end point.

Baseline U.S. path: SPF median levels (latest survey) anchored to the last actual quarter in logs, implied
  missing quarter from the annual average, and LTHF for the remaining annual averages (notebook Section 2).

Counterfactual input: one number, shift (percentage points). "U.S. real GDP grows shift %p per year faster (+)
  or slower (-) than the baseline SPF/LTHF path." The shift is added to the annualized growth of every forecast
  quarter of the baseline path, g_t -> g_t + shift, i.e. US_t = US_{t-1} * (1 + (g_t + shift)/100)^(1/4), so the
  whole U.S. path (and the Indiana forecast) moves up or down; shift = 0 reproduces the published forecast.
  The shift must be within [-MAX_SHIFT, MAX_SHIFT] = [-1, 1]; values outside are rejected.
"""
from functools import lru_cache
from pathlib import Path
import numpy as np
import pandas as pd
import statsmodels.api as sm

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "gdp"
GDP_FILE, SPF_FILE, SPF_SHEET = DATA_DIR / "GDP.xlsx", DATA_DIR / "SPF_median.xlsx", "RGDP"
US_ID, IN_ID = "US", "Indiana"
EST_START = "2005-01-01"
TAU, TRIM, P = 3, 0.05, 1
PRE_END, POST_START = pd.Timestamp("2020-01-01"), pd.Timestamp("2020-04-01")
D_COL, D_DATE = "D20Q3", pd.Timestamp("2020-07-01")
LTHF_DROP = [2020]
MAX_SHIFT = 1.0                     # allowed |shift| in %p
Y, X = "ln_IN", "ln_US"
L = np.log
QS = lambda yy: [pd.Timestamp(int(yy), m, 1) for m in (1, 4, 7, 10)]


# ── data ────────────────────────────────────────────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def _data():
    g = pd.read_excel(GDP_FILE, index_col=0)
    g.index = pd.PeriodIndex(g.index.astype(str).str.replace(":", ""), freq="Q").to_timestamp()
    g = g[[US_ID, IN_ID]].astype(float).sort_index().asfreq("QS")
    if g.isna().any().any():
        raise ValueError("GDP.xlsx has missing quarters")
    return g[US_ID], g[IN_ID]


# ── LTHF and the SPF baseline path (notebook Section 2) ───────────────────────────────────────────────────
def _year_wide(m):
    d = m.to_frame("y"); d["yr"] = d.index.year; d["j"] = (d.index.month - 1) // 3 + 1
    return d.pivot(index="yr", columns="j", values="y").reindex(columns=range(1, 5))


def _fit_lthf(us):
    full = _year_wide(us).dropna()
    rows = [[*full.loc[i].values, full.loc[i].sum(), *full.loc[i - 1].values]
            for i in full.index if i - 1 in full.index and i not in LTHF_DROP]
    A = np.array(rows); Xm = A[:, 4:]
    c = np.array([np.linalg.lstsq(Xm, A[:, j], rcond=None)[0] for j in range(4)])
    return dict(alpha=c[:, 0], B=c[:, 1:])


def _lthf_forecast(model, q_obs, targets):
    W, out = _year_wide(q_obs), []
    for yy, avg in targets.sort_index().items():
        tot = 4 * avg
        obs = W.loc[yy] if yy in W.index else pd.Series(np.nan, index=range(1, 5))
        if obs.notna().all():
            continue
        yhat = model["alpha"] * tot + model["B"] @ W.loc[yy - 1].values
        rem = obs.isna().values
        yhat_rem = yhat[rem] + (tot - obs[~rem].sum() - yhat[rem].sum()) / rem.sum()
        r_ = obs.values.copy(); r_[rem] = yhat_rem; W.loc[yy] = r_
        out.append(pd.Series(yhat_rem, index=[pd.Timestamp(int(yy), 3 * int(j) - 2, 1) for j in np.arange(1, 5)[rem]]))
    return pd.concat(out).sort_index() if out else pd.Series(dtype=float)


@lru_cache(maxsize=1)
def _spf_path():
    """US path after the last actual quarter: SPF quarters + implied quarter + LTHF (latest SPF survey)."""
    us, _ = _data()
    spf = pd.read_excel(SPF_FILE, sheet_name=SPF_SHEET).dropna(subset=["RGDP2"]).reset_index(drop=True)
    spf["survey"] = [pd.Period(f"{int(y)}Q{int(q)}", freq="Q") for y, q in zip(spf.YEAR, spf.QUARTER)]
    sq = spf.survey.iloc[-1]; row = spf[spf.survey == sq].iloc[0]
    f = float(us.loc[(sq - 1).start_time]) / float(row.RGDP1)
    tq = pd.Series({(sq + (k - 2)).start_time: float(row[f"RGDP{k}"]) * f for k in range(1, 7)})
    ty = pd.Series({sq.year + i: float(row[f"RGDP{c}"]) * f for i, c in enumerate("ABCD") if pd.notna(row.get(f"RGDP{c}"))})
    t_ov = max(t for t in tq.index if t in us.index)
    c = float(L(us[t_ov]) - L(tq[t_ov])); tq, ty = tq * np.exp(c), ty * np.exp(c)
    path = tq[tq.index > us.index[-1]].copy()
    known = pd.concat([us, path])
    for yy, avg in ty.sort_index().items():
        have = [t for t in QS(yy) if t in known.index]
        if len(have) == 3:
            miss = next(t for t in QS(yy) if t not in known.index)
            known[miss] = path[miss] = 4 * avg - known[have].sum()
    known = known.sort_index()
    rest = ty[[yy for yy in ty.index if sum(t in known.index for t in QS(yy)) < 4]]
    p_l = _lthf_forecast(_fit_lthf(us), known, rest) if len(rest) else pd.Series(dtype=float)
    return pd.concat([path, p_l]).sort_index()


# ── Indiana model (notebook Section 1) ───────────────────────────────────────────────────────────────────
def epanechnikov(u):
    return np.where(np.abs(u) <= 1.0, 0.75 * (1.0 - u ** 2), 0.0)


def _local_ls(W, Xm, y, cond_max=1e12):
    n, k = Xm.shape
    S = (W @ (Xm[:, :, None] * Xm[:, None, :]).reshape(n, k * k)).reshape(-1, k, k)
    b = W @ (Xm * y[:, None]); beta = np.full(b.shape, np.nan)
    ok = (W.sum(axis=1) > 0) & (np.linalg.cond(S) < cond_max)
    if ok.any(): beta[ok] = np.linalg.solve(S[ok], b[ok][..., None])[..., 0]
    return beta


def _lmcv(y, Xm, bw, tau, trim):
    n = len(y); r = np.arange(1, n + 1) / n; idx = np.arange(n)
    W = epanechnikov((r[:, None] - r[None, :]) / bw); W[np.abs(idx[:, None] - idx[None, :]) <= tau] = 0.0
    w = (r >= trim) & (r <= 1 - trim)
    e = y[w] - np.sum(_local_ls(W[w], Xm, y) * Xm[w], axis=1)
    return np.sum(e ** 2) / n if np.all(np.isfinite(e)) else np.inf


def _fit_kernel_cr(df, bw=None, tau=TAU, trim=TRIM, n_grid=60):
    y = df[Y].astype(float).values; xr = df[X].astype(float).values; xbar = xr.mean()
    Xm = np.column_stack([np.ones(len(y)), xr - xbar]); n = len(y)
    if bw is None:
        grid = np.geomspace(max(3.0 * (tau + 2) / n, 0.02), 1.0, n_grid)
        bw = grid[np.argmin([_lmcv(y, Xm, b, tau, trim) for b in grid])]
    r = np.arange(1, n + 1) / n
    B = _local_ls(epanechnikov((r[:, None] - r[None, :]) / bw), Xm, y)
    return {"bw": bw, "alpha": pd.Series(B[:, 0] - B[:, 1] * xbar, index=df.index), "beta": pd.Series(B[:, 1], index=df.index)}


def _make_frame(us_path, in_cut, end):
    _, in_gdp = _data()
    q = pd.date_range(EST_START, end, freq="QS")
    d = pd.DataFrame({"Quarter": q, Y: L(in_gdp.reindex(q).where(q <= in_cut)).values, X: L(us_path.reindex(q)).values})
    return d.loc[d[[Y, X]].dropna().index[0]:].reset_index(drop=True)


def _fit_cr_split(d, h_pre):  # kept for reference; forecasts use _fit_cr_split_coef
    ip, io = np.where(d.Quarter <= PRE_END)[0], np.where(d.Quarter >= POST_START)[0]
    a = _fit_kernel_cr(d.iloc[ip], bw=h_pre)
    b = _fit_kernel_cr(d.iloc[io], bw=h_pre * len(ip) / len(io))
    alpha = pd.concat([a["alpha"], b["alpha"]]).reindex(d.index)
    beta = pd.concat([a["beta"], b["beta"]]).reindex(d.index)
    return d[Y] - alpha - beta * d[X]


def _ecm_frame(d, u_hat, p=P):
    dy, dx = d[Y].diff(), d[X].diff()
    e = pd.DataFrame({"dy": dy, "u_lag1": u_hat.shift(1), D_COL: (d.Quarter == D_DATE).astype(float)})
    for i in range(1, p + 1):
        e[f"dy_lag{i}"], e[f"dx_lag{i}"] = dy.shift(i), dx.shift(i)
    return e.dropna()


def _fit_cr_split_coef(d, h_pre):
    """u_hat plus the end-point CR coefficients (alpha, beta) of the post sample."""
    ip, io = np.where(d.Quarter <= PRE_END)[0], np.where(d.Quarter >= POST_START)[0]
    a = _fit_kernel_cr(d.iloc[ip], bw=h_pre)
    b = _fit_kernel_cr(d.iloc[io], bw=h_pre * len(ip) / len(io))
    alpha = pd.concat([a["alpha"], b["alpha"]]).reindex(d.index)
    beta = pd.concat([a["beta"], b["beta"]]).reindex(d.index)
    return d[Y] - alpha - beta * d[X], float(alpha.iloc[-1]), float(beta.iloc[-1])


def forecast_ecm(df, h_pre, p=P):
    """Origin-fixed split TVC-CR + ECM(P=Q=p) forecast for the rows after the known sample. Returns log Indiana."""
    d = df.reset_index(drop=True).copy()
    T0, dx = int(d[Y].notna().sum()), d[X].diff()
    known = d.iloc[:T0]
    u, a_end, b_end = _fit_cr_split_coef(known, h_pre)
    sel = [f"dy_lag{i}" for i in range(1, p + 1)] + [f"dx_lag{i}" for i in range(1, p + 1)]
    e = _ecm_frame(known, u, p)
    b = sm.OLS(e["dy"], sm.add_constant(e[["u_lag1", D_COL] + sel], has_constant="add")).fit().params
    for T in range(T0, len(d)):
        dy = d[Y].diff()
        u_last = d.loc[T - 1, Y] - a_end - b_end * d.loc[T - 1, X]
        d.loc[T, Y] = d.loc[T - 1, Y] + b["const"] + b["u_lag1"] * u_last \
            + sum(b[f"dy_lag{i}"] * dy.iloc[T - i] for i in range(1, p + 1)) \
            + sum(b[f"dx_lag{j}"] * dx.iloc[T - j] for j in range(1, p + 1))
    return d[Y].values[T0:]


@lru_cache(maxsize=1)
def _historical_inputs():
    us, in_gdp = _data()
    t_last = in_gdp.index[-1]
    act = _make_frame(us, t_last, t_last)
    h_pre = float(_fit_kernel_cr(act[act.Quarter <= PRE_END], bw=None, tau=TAU, trim=TRIM)["bw"])
    from variables.gdp.data import load_gdp_forecasts
    published = load_gdp_forecasts()
    future = pd.Series(published["US path"].to_numpy(dtype=float), index=pd.PeriodIndex(published["Quarter"], freq="Q").to_timestamp())
    us_path = pd.concat([us, future]).sort_index()
    return us, in_gdp, us_path, t_last, h_pre


# ── public API ─────────────────────────────────────────────────────────────────────────────────────────
def forecast_quarters():
    us, _, us_path, t_last, _ = _historical_inputs()
    return list(us_path.index[us_path.index > t_last])


def forecast_years():
    return sorted({t.year for t in forecast_quarters()})


def shift_bounds():
    """Allowed range of the shift (%p)."""
    return {"min": -MAX_SHIFT, "max": MAX_SHIFT}


def _growth_by_year(path, start_level):
    """Annual rate (%) of a quarterly path by year: ((last level / level before the year's first quarter)^(4/m) - 1)."""
    out, prev = {}, start_level
    for yy in sorted({t.year for t in path.index}):
        seg = path[path.index.year == yy]
        out[yy] = 100 * ((seg.iloc[-1] / prev) ** (4 / len(seg)) - 1); prev = seg.iloc[-1]
    return out


def baseline_us_path():
    """Published SPF/LTHF U.S. path for the forecast quarters (levels)."""
    _, _, us_path, t_last, _ = _historical_inputs()
    return us_path.loc[us_path.index > t_last]


def baseline_us_growth():
    """Annual U.S. growth (%) implied by the published SPF/LTHF path, by forecast year (Q4 over Q4; 2026: Q2-Q4 annualized)."""
    us, _, _, t_last, _ = _historical_inputs()
    return {int(k): float(v) for k, v in _growth_by_year(baseline_us_path(), float(us[t_last])).items()}


def baseline_us_quarterly_growth():
    """Annualized q/q growth (%) of the baseline U.S. path, by forecast quarter."""
    us, _, _, t_last, _ = _historical_inputs()
    s = pd.concat([us.loc[[t_last]], baseline_us_path()])
    return (((s / s.shift(1)) ** 4 - 1) * 100).iloc[1:]


def us_path_from_shift(shift_pp):
    """U.S. quarterly levels: baseline annualized q/q growth of every forecast quarter + shift_pp (no bound applied here)."""
    us, _, _, t_last, _ = _historical_inputs()
    g = baseline_us_quarterly_growth()
    return pd.Series(float(us[t_last]) * np.cumprod((1 + (g.to_numpy() + float(shift_pp)) / 100) ** 0.25), index=g.index)


def _forecast(us_series):
    _, _, _, t_last, h_pre = _historical_inputs()
    qs = forecast_quarters()
    return pd.Series(np.exp(forecast_ecm(_make_frame(us_series, t_last, qs[-1]), h_pre)), index=qs)


@lru_cache(maxsize=1)
def baseline_indiana():
    """Published Indiana forecast (shift = 0)."""
    us, _, _, _, _ = _historical_inputs()
    return _forecast(pd.concat([us, baseline_us_path()]))


def run_state_gdp_counterfactual_shift(shift_pp):
    """Indiana real GDP counterfactual from a single shift (%p) of U.S. real GDP growth relative to the baseline.

    shift_pp: added to the annualized growth of every forecast quarter of the baseline U.S. path; bounded to
    [-MAX_SHIFT, MAX_SHIFT] (values outside are rejected in "clipped").
    Returns a dict with quarterly levels (millions of chained 2017 $) for the scenario and the baseline, U.S. and
    Indiana, the requested and used shift, annual growth by forecast year on the baseline_us_growth basis
    (Q4 over Q4; 2026: annualized over the forecast quarters), and "clipped" (None, "min" or "max").
    """
    try:
        requested = float(shift_pp)
    except (TypeError, ValueError):
        raise ValueError("The U.S. growth shift must be a number (percentage points).")
    if not np.isfinite(requested):
        raise ValueError("The U.S. growth shift must be a finite number.")
    if abs(requested) > MAX_SHIFT:
        raise ValueError(f"Shift must be between {-MAX_SHIFT:g} and {MAX_SHIFT:g} %p.")
    used = requested
    clipped = None
    us, in_gdp, _, t_last, _ = _historical_inputs()
    us_future = us_path_from_shift(used)
    indiana = _forecast(pd.concat([us, us_future]))
    gy = lambda path, lv: pd.Series(_growth_by_year(path, float(lv[t_last])))
    return {"indiana": indiana, "us": us_future,
            "baseline_indiana": baseline_indiana(), "baseline_us": baseline_us_path(),
            "requested": requested, "used": used, "clipped": clipped,
            "indiana_growth": gy(indiana, in_gdp), "us_growth": gy(us_future, us),
            "baseline_indiana_growth": gy(baseline_indiana(), in_gdp), "baseline_us_growth": gy(baseline_us_path(), us)}


def run_state_gdp_counterfactual(alternative_us):
    """Indiana levels indexed by forecast quarter for a complete alternative U.S. quarterly level path.

    Kept for compatibility; this entry point does not apply the growth bound.
    """
    us, _, _, _, _ = _historical_inputs()
    qs = forecast_quarters()
    values = pd.Series({pd.Timestamp(k): float(v) for k, v in alternative_us.items()}).sort_index()
    if list(values.index) != qs:
        raise ValueError(f"Provide U.S. real GDP levels for all forecast quarters: {qs[0]:%Y-%m}..{qs[-1]:%Y-%m}.")
    if not np.isfinite(values.to_numpy()).all() or (values <= 0).any():
        raise ValueError("All U.S. real GDP levels must be finite and positive.")
    return _forecast(pd.concat([us, values]))
