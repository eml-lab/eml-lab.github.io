from pathlib import Path
from functools import lru_cache
import numpy as np
import pandas as pd
import statsmodels.api as sm
from sklearn.linear_model import LassoLarsIC
from sklearn.preprocessing import StandardScaler

PI_FILE    = Path(__file__).resolve().parents[2] / "data/personal_income/personal_income.xlsx"   # BEA SQINC personal income (thousands of current $, SAAR)
ST_SHEET   = "statewide"              # rows "1958:Q1", columns US, Indiana
USF_SHEET  = "US Forecast"            # US personal income forecast (billions of $, SAAR), rows "2023Q1"
USF_UNIT   = 1e6                      # billions -> thousands
US_ID, IN_ID = "US", "Indiana"
EST_START  = "1980-01-01"
FC_END     = "2029-10-01"             # last forecast quarter (2029Q4)
Y_IN, X_IN = "ln_IN", "ln_US"

TRIM       = 0.05                                    # LMCV trimming for h_pre
PRE_END, POST_START = pd.Timestamp("2020-01-01"), pd.Timestamp("2020-04-01")   # split: 2020Q1 | 2020Q2
D_DATES    = [pd.Timestamp(t) for t in ("2020-04-01", "2020-07-01", "2021-01-01", "2021-04-01")]   # ECM impulse dummies (stimulus quarters)
D_COLS     = [f"D{t:%y}Q{(t.month - 1) // 3 + 1}" for t in D_DATES]
DMODES     = {"dum": D_COLS, "nodum": []}            # ECM with / without the COVID dummies
MAXLAG, CRIT = 4, "bic"                              # LASSO candidate lags (dy, dx each 1..MAXLAG)
SPECS      = ["lasso", 1, 2, 4]                      # "lasso" or fixed P = Q
SPEC_LAB   = lambda s: f"LASSO {CRIT.upper()} (<={MAXLAG})" if s == "lasso" else f"P=Q={s}"
TAU_SET    = [2, 4, 6, 8, 10]                        # LMCV leave-out tau values compared in Table 1
METHODS    = ["recursive", "fixed"]                  # recursive: CR + ECM re-estimated each step | fixed: estimated once at the origin
FINAL_KEY  = (10, 1, "fixed", "nodum")                 # final model (tau, spec, method, dummy mode)
KEY_LAB    = lambda k: f"τ={k[0]}, {SPEC_LAB(k[1])}, {k[2]}, {k[3]}"
ann        = lambda s: ((s / s.shift(1)) ** 4 - 1) * 100   # annualized growth (%): ((Y_t/Y_{t-1})^4 - 1) x 100

ql = lambda t: f"{t.year}Q{(t.month - 1) // 3 + 1}"
L  = np.log

to_q = lambda idx: pd.PeriodIndex(pd.Index(idx).astype(str).str.replace(":", ""), freq="Q").to_timestamp()
g = pd.read_excel(PI_FILE, sheet_name=ST_SHEET, index_col=0)
g.index = to_q(g.index)
g = g[[US_ID, IN_ID]].astype(float).sort_index().asfreq("QS")
assert g.notna().all().all(), "statewide sheet has missing quarters"
us, in_pi = g[US_ID], g[IN_ID]

uf = pd.read_excel(PI_FILE, sheet_name=USF_SHEET, index_col=0).iloc[:, 0].dropna()
uf.index = to_q(uf.index)
uf = uf.astype(float).sort_index() * USF_UNIT
t_last = us.index[-1]
assert t_last in uf.index, f"US Forecast has no {ql(t_last)}"
c_now = float(L(us[t_last]) - L(uf[t_last]))                       # log shift: ln(actual) - ln(forecast) at t_last
path_now = (uf[(uf.index > t_last) & (uf.index <= FC_END)] * np.exp(c_now)).rename("US path")

def epanechnikov(u):
    return np.where(np.abs(u) <= 1.0, 0.75 * (1.0 - u ** 2), 0.0)

def _local_ls(W, X, y, cond_max=1e12):
    """Row-wise weighted LS: W (m, n), X (n, k), y (n,) -> beta (m, k); NaN if singular."""
    n, k = X.shape
    S = (W @ (X[:, :, None] * X[:, None, :]).reshape(n, k * k)).reshape(-1, k, k)
    b = W @ (X * y[:, None])
    beta = np.full(b.shape, np.nan)
    ok = (W.sum(axis=1) > 0) & (np.linalg.cond(S) < cond_max)
    if ok.any():
        beta[ok] = np.linalg.solve(S[ok], b[ok][..., None])[..., 0]
    return beta

def lmcv_score(y, X, bw, tau, trim):
    """CV(h) = (1/n) sum_t (y_t - beta_t' x_t)^2 w(t/n), beta_t estimated without t-tau..t+tau."""
    n = len(y); r = np.arange(1, n + 1) / n; idx = np.arange(n)
    W = epanechnikov((r[:, None] - r[None, :]) / bw)
    W[np.abs(idx[:, None] - idx[None, :]) <= tau] = 0.0
    w = (r >= trim) & (r <= 1 - trim)
    e = y[w] - np.sum(_local_ls(W[w], X, y) * X[w], axis=1)
    return np.sum(e ** 2) / n if np.all(np.isfinite(e)) else np.inf

def fit_kernel_cr(df, bw=None, tau=2, trim=TRIM, n_grid=60):
    """Kernel TVC-CR y = alpha(t/n) + beta(t/n) x; bw=None -> LMCV over a log grid up to 1."""
    y = df[Y_IN].astype(float).values; xr = df[X_IN].astype(float).values; xbar = xr.mean()
    X = np.column_stack([np.ones(len(y)), xr - xbar]); n = len(y)
    if bw is None:
        grid = np.geomspace(max(3.0 * (tau + 2) / n, 0.02), 1.0, n_grid)
        bw = grid[np.argmin([lmcv_score(y, X, b, tau, trim) for b in grid])]
    r = np.arange(1, n + 1) / n
    B = _local_ls(epanechnikov((r[:, None] - r[None, :]) / bw), X, y)
    return {"bw": bw, "alpha": pd.Series(B[:, 0] - B[:, 1] * xbar, index=df.index), "beta": pd.Series(B[:, 1], index=df.index)}

def make_frame(us_path, in_cut, end):
    """Indiana actual through in_cut, US = us_path; logs, EST_START ~ end."""
    q = pd.date_range(EST_START, end, freq="QS")
    d = pd.DataFrame({"Quarter": q, Y_IN: L(in_pi.reindex(q).where(q <= in_cut)).values, X_IN: L(us_path.reindex(q)).values})
    return d.loc[d[[Y_IN, X_IN]].dropna().index[0]:].reset_index(drop=True)

def fit_cr_split(d, h_pre):
    """Pre sample with h_pre, post sample with the same window in quarters; concatenated. No post rows -> single CR."""
    ip, io = np.where(d.Quarter <= PRE_END)[0], np.where(d.Quarter >= POST_START)[0]
    if len(io) == 0:
        a = fit_kernel_cr(d, bw=h_pre)
        return {"alpha": a["alpha"], "beta": a["beta"], "u_hat": d[Y_IN] - a["alpha"] - a["beta"] * d[X_IN]}
    a = fit_kernel_cr(d.iloc[ip], bw=h_pre)
    b = fit_kernel_cr(d.iloc[io], bw=h_pre * len(ip) / len(io))
    alpha = pd.concat([a["alpha"], b["alpha"]]).reindex(d.index)
    beta  = pd.concat([a["beta"], b["beta"]]).reindex(d.index)
    return {"alpha": alpha, "beta": beta, "u_hat": d[Y_IN] - alpha - beta * d[X_IN]}

def h_pre_of(tau, in_cut):
    """h_pre by LMCV on the pre sample observed at the origin (Indiana through min(in_cut, PRE_END))."""
    d = make_frame(us, in_cut, in_cut)
    return fit_kernel_cr(d[d.Quarter <= PRE_END], bw=None, tau=tau)["bw"]

def ecm_frame(d, u_hat, lmax, dcols):
    dy, dx = d[Y_IN].diff(), d[X_IN].diff()
    e = pd.DataFrame({"dy": dy, "u_lag1": u_hat.shift(1)})
    for c, t in zip(D_COLS, D_DATES):
        if c in dcols:
            e[c] = (d.Quarter == t).astype(float)
    for i in range(1, lmax + 1):
        e[f"dy_lag{i}"], e[f"dx_lag{i}"] = dy.shift(i), dx.shift(i)
    e = e.dropna()
    return e.drop(columns=[c for c in dcols if c in e and e[c].sum() == 0])   # dummies outside the sample are dropped

def select_lags(e, lmax):
    """LassoLarsIC on standardized lags after partialling out constant, u_lag1 and the dummies."""
    cand = [f"dy_lag{i}" for i in range(1, lmax + 1)] + [f"dx_lag{i}" for i in range(1, lmax + 1)]
    F = sm.add_constant(e[["u_lag1"] + [c for c in D_COLS if c in e]], has_constant="add").values
    res = lambda a: a - F @ np.linalg.lstsq(F, a, rcond=None)[0]
    Zr = np.apply_along_axis(res, 0, StandardScaler().fit_transform(e[cand]))
    coef = LassoLarsIC(criterion=CRIT, fit_intercept=False).fit(Zr, res(e["dy"].values)).coef_
    return [c for c, b in zip(cand, coef) if abs(b) > 1e-6]

def forecast_in(d, H, spec, h_pre, method="recursive", dmode="dum"):
    """Lags chosen once on the T0 sample (LASSO) or fixed P = Q.
    recursive: each step re-estimates split CR + ECM, then appends y_{T+1}.
    fixed: split CR (end-point alpha, beta) and ECM estimated once on the T0 sample; u_t = y_t - alpha_end - beta_end x_t.
    Dummies are 0 over the forecast horizon."""
    d = d.reset_index(drop=True).copy()
    T0, dx = int(d[Y_IN].notna().sum()), d[X_IN].diff()
    dcols = DMODES[dmode]
    lmax = MAXLAG if spec == "lasso" else spec
    sel = (select_lags(ecm_frame(d.iloc[:T0], fit_cr_split(d.iloc[:T0], h_pre)["u_hat"], lmax, dcols), lmax) if spec == "lasso"
           else [f"dy_lag{i}" for i in range(1, spec + 1)] + [f"dx_lag{i}" for i in range(1, spec + 1)])
    fit = lambda e: sm.OLS(e["dy"], sm.add_constant(e[["u_lag1"] + [c for c in dcols if c in e] + sel], has_constant="add")).fit()
    zeros = {c: 0.0 for c in D_COLS}
    mods = []
    if method == "fixed":
        k = d.iloc[:T0]; cr = fit_cr_split(k, h_pre)
        a_end, b_end = cr["alpha"].iloc[-1], cr["beta"].iloc[-1]
        mod = fit(ecm_frame(k, cr["u_hat"], lmax, dcols))
        for T in range(T0, T0 + H):
            dy = d[Y_IN].diff()
            row = {"const": 1.0, "u_lag1": d.loc[T - 1, Y_IN] - a_end - b_end * d.loc[T - 1, X_IN], **zeros,
                   **{f"dy_lag{i}": dy.iloc[T - i] for i in range(1, lmax + 1)}, **{f"dx_lag{i}": dx.iloc[T - i] for i in range(1, lmax + 1)}}
            d.loc[T, Y_IN] = d.loc[T - 1, Y_IN] + float(mod.predict(pd.DataFrame([row])[mod.params.index]).iloc[0])
        return d, sel, [mod]
    for T in range(T0, T0 + H):
        k = d.iloc[:T]
        u = fit_cr_split(k, h_pre)["u_hat"]
        mod = fit(ecm_frame(k, u, lmax, dcols))
        dy = k[Y_IN].diff()
        row = {"const": 1.0, "u_lag1": u.iloc[-1], **zeros,
               **{f"dy_lag{i}": dy.iloc[-i] for i in range(1, lmax + 1)}, **{f"dx_lag{i}": dx.iloc[T - i] for i in range(1, lmax + 1)}}
        d.loc[T, Y_IN] = k[Y_IN].iloc[-1] + float(mod.predict(pd.DataFrame([row])[mod.params.index]).iloc[0])
        mods.append(mod)
    return d, sel, mods

pk = lambda sel, pre: sorted(int(c.split("_lag")[1]) for c in sel if c.startswith(pre))

_act = make_frame(us, t_last, t_last)
_pre = _act[_act.Quarter <= PRE_END]

CF_YEARS = sorted({t.year for t in path_now.index})
_u = us.loc[EST_START:]; _n = _u.groupby(_u.index.year).size()
us_ann = (_u.groupby(_u.index.year).mean()[_n == 4].pct_change() * 100).dropna()
G_MIN, G_MAX = us_ann.min(), us_ann.max()

def cf_us_path(growth):
    miss = [y for y in CF_YEARS if y not in growth]
    bad = {y: v for y, v in growth.items() if not G_MIN <= v <= G_MAX}
    if miss or bad:
        raise ValueError(f"missing years {miss} / out of bounds {bad} (allowed {G_MIN:.2f} ~ {G_MAX:.2f})")
    lv, out = float(us.iloc[-1]), {}
    for t in path_now.index:
        lv *= (1 + growth[t.year] / 100) ** 0.25
        out[t] = lv
    return pd.Series(out)

@lru_cache(maxsize=1)
def final_bandwidth():
    return h_pre_of(FINAL_KEY[0], t_last)

def cf_forecast(us_future):
    d = make_frame(us.combine_first(us_future).sort_index(), t_last, us_future.index[-1])
    dfw, _, _ = forecast_in(d, len(us_future), FINAL_KEY[1], final_bandwidth(), FINAL_KEY[2], FINAL_KEY[3])
    return np.exp(dfw.set_index("Quarter")[Y_IN]).loc[us_future.index]


def growth_bounds():
    return dict(min=float(G_MIN), max=float(G_MAX), first_year=int(us_ann.index[0]), last_year=int(us_ann.index[-1]))

def baseline_us_growth():
    rates = ann(pd.concat([us.iloc[-1:], path_now]))
    return {int(y): float(((path_now[path_now.index.year == y].iloc[-1] / (us.iloc[-1] if y == CF_YEARS[0] else path_now[path_now.index.year == y-1].iloc[-1])) ** (4 / sum(path_now.index.year == y)) - 1) * 100) for y in CF_YEARS}

def run_state_personal_income_counterfactual_growth(growth):
    if set(growth) != set(CF_YEARS) or not all(np.isfinite(v) for v in growth.values()):
        raise ValueError('Enter finite growth rates for every forecast year')
    future = cf_us_path(growth)
    return {'us': future / 1000, 'indiana': cf_forecast(future) / 1000}
