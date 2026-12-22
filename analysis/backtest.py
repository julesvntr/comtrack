"""Backtest: do the Chokepoint Stress Index and the geopolitical risk premium anticipate oil prices?

Question. Two indicators of this repository are built to describe stress on seaborne oil supply:
the Chokepoint Stress Index (stress_index.py) and the Brent premium over a fundamentals fair value
(risk_premium.py). Describing is not forecasting. This script asks whether, with only the information
available at the time, either one helped anticipate (a) Brent returns, (b) the Brent-WTI spread,
(c) Brent realized volatility, over 1 to 4 weeks, better than naive benchmarks.

Timing (the part most backtests get wrong).
  - Decisions are taken at the Friday close, on daily EIA closes (prices_daily.csv), never on the
    EIA weekly prices, which are weekly averages and would leak part of the next week.
  - Stress index of the week Monday m to Sunday m+6: PortWatch publishes with a lag of a few days, so
    it is used at the close of Friday m+11 (PUB_LAG_DAYS, 5 days after the week ends).
  - Risk premium of the EIA week ending Friday f: EIA data come out on Wednesday f+5, so it is used
    at the close of Friday f+7.
  - The published premium is fitted once on the whole sample, which leaks the future. The backtest
    rebuilds a real-time premium: at each week the fair value regression is re-estimated on past
    weeks only (expanding window, at least MIN_TRAIN weeks). The published premium is kept as a
    labelled look-ahead comparison, to show how much the leak flatters it.
  - What cannot be undone: the stress index uses today's vintage of PortWatch and GDELT data
    (revisions are possible) and parameters chosen in 2026, with the history in view.

Tests.
  1. Predictive regressions y(t, t+h) = a + b x(t), h = 1, 2, 4 weeks, Newey-West errors (overlap).
  2. Out-of-sample forecasts, expanding window, only pairs whose outcome is known at the forecast
     date. Benchmarks: the prevailing historical mean (returns, spread changes) and, for volatility,
     the volatility of the past 4 weeks. Out-of-sample R2 against the benchmark and Clark-West test.
  3. Granger causality on weekly data, both directions, robust (HC) Wald tests.
  4. Long/flat Brent strategies with fixed rules (no parameter search), transaction costs, Sharpe,
     maximum drawdown, against buy-and-hold, 12-week momentum and shuffled-timing placebos.

Inputs: docs/data/prices_daily.csv, stress_index.json, eia.json, usd_broad.json.
Output: docs/data/backtest.json, read by docs/backtest.html.
"""
import csv
import json
import math
from bisect import bisect_right
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
from scipy import stats

import risk_premium as rp
from series import CRISIS_START as _CRISIS
from series import DATA, rnd, week_end

PUB_LAG_DAYS = 5          # PortWatch / GDELT: index of a week usable 5 days after the week ends
EIA_LAG_DAYS = 7          # EIA week ending Friday f: usable at the close of Friday f+7
MIN_TRAIN = 104           # weeks before the first real-time premium and the first OOS forecast
HORIZONS = (1, 2, 4)
COST_BP = 10              # per unit of position change (one way), in basis points
COST_BP_HIGH = 25
CRISIS_START = date.fromisoformat(_CRISIS)
N_PLACEBO = 2000
SEED = 7

PREDICTORS = [
    ("csi", "Stress index (level)"),
    ("dcsi4", "Stress index, 4-week change"),
    ("prem_rt", "Risk premium, real time (%)"),
    ("prem_pub", "Risk premium, published (look-ahead)"),
]
TARGETS = [
    ("ret", "Brent return (%)"),
    ("spread", "Brent-WTI spread change (USD)"),
    ("vol", "Brent realized volatility (% a year)"),
]


# ---------------------------------------------------------------- data

def load_prices(path=None):
    """{'brent': (sorted dates, values), 'wti': (...)} from the daily closes (empty cells skipped)."""
    out = {"brent": ([], []), "wti": ([], [])}
    with open(path or DATA / "prices_daily.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = date.fromisoformat(r["date"])
            for k in out:
                v = (r.get(k) or "").strip()
                if v:
                    out[k][0].append(d)
                    out[k][1].append(float(v))
    return out


def close_at(series, d):
    """Last close on or before day d (holidays roll back), None before the first observation."""
    days, vals = series
    i = bisect_right(days, d) - 1
    return vals[i] if i >= 0 else None


def daily_returns(series, a, b):
    """Daily log returns of closes in (a, b]."""
    days, vals = series
    i, j = bisect_right(days, a) - 1, bisect_right(days, b) - 1
    if i < 0:
        return []
    v = vals[i:j + 1]
    return [math.log(v[k + 1] / v[k]) for k in range(len(v) - 1) if v[k] > 0 and v[k + 1] > 0]


def load_csi(path=None):
    js = json.loads(Path(path or DATA / "stress_index.json").read_text(encoding="utf-8"))
    return {date.fromisoformat(r["w"]): r["csi"] for r in js["series"] if r.get("csi") is not None}


def realtime_premium(min_train=MIN_TRAIN):
    """Premium (%) of each EIA week from an expanding-window fair value fit, plus the published one.

    Returns ({friday: real-time premium}, {friday: published premium}). The real-time fit for week f
    uses weeks up to f only, and no hand-picked calm windows (those were chosen with hindsight).
    """
    eia, fed = rp.load_series("eia.json"), rp.load_series("usd_broad.json")
    brent = eia.get("brent", {})
    raw, names = {}, []
    for fid, src, sid, _ in rp.FUNDAMENTALS:
        s = (eia if src == "eia" else fed).get(sid, {})
        if len(s) > 100:
            raw[fid] = s
            names.append(fid)
    ws, X = rp.design([w for w in sorted(brent) if brent[w] > 0], raw, names)
    y = np.array([math.log(brent[w]) for w in ws])
    rt = {}
    for i in range(min_train, len(ws)):
        beta, _ = rp.ols(X[:i + 1], y[:i + 1])
        rt[ws[i]] = 100 * float(y[i] - X[i] @ beta)
    pub = {}
    p = DATA / "risk_premium.json"
    if p.exists():
        for r in json.loads(p.read_text(encoding="utf-8")).get("series", []):
            if r.get("prem_pct") is not None:
                pub[date.fromisoformat(r["w"])] = r["prem_pct"]
    return rt, pub


def build_panel(prices, csi, prem_rt, prem_pub, extra_lag_days=0):
    """One row per decision Friday: signals known at that close and outcomes over 1, 2, 4 weeks.

    extra_lag_days delays every signal further (timing robustness check)."""
    signals = {}
    for m, v in csi.items():  # week Monday m .. Sunday m+6, usable PUB_LAG_DAYS after
        d = week_end(m + timedelta(days=6 + PUB_LAG_DAYS + extra_lag_days))
        signals.setdefault(d, {})["csi"] = v
        prev = csi.get(m - timedelta(weeks=4))
        if prev is not None:
            signals[d]["dcsi4"] = v - prev
    for f, v in prem_rt.items():
        signals.setdefault(week_end(f + timedelta(days=EIA_LAG_DAYS + extra_lag_days)), {})["prem_rt"] = v
    for f, v in prem_pub.items():
        signals.setdefault(week_end(f + timedelta(days=EIA_LAG_DAYS + extra_lag_days)), {})["prem_pub"] = v

    b, w = prices["brent"], prices["wti"]
    last_day = b[0][-1]
    rows = []
    for d in sorted(signals):
        p0, w0 = close_at(b, d), close_at(w, d)
        if p0 is None or d > last_day:
            continue
        row = {"d": d, **signals[d]}
        past = daily_returns(b, d - timedelta(weeks=4), d)
        row["vol_past"] = 100 * math.sqrt(252) * float(np.std(past, ddof=1)) if len(past) > 5 else None
        p12 = close_at(b, d - timedelta(weeks=12))
        row["mom12"] = math.log(p0 / p12) if p12 else None
        for h in HORIZONS:
            e = d + timedelta(weeks=h)
            if e > last_day:
                continue
            p1, w1 = close_at(b, e), close_at(w, e)
            row[f"ret{h}"] = 100 * math.log(p1 / p0)
            if w0 is not None and w1 is not None:
                row[f"spread{h}"] = (p1 - w1) - (p0 - w0)
            r = daily_returns(b, d, e)
            if len(r) >= 4:
                row[f"vol{h}"] = 100 * math.sqrt(252) * float(np.std(r, ddof=1))
        rows.append(row)
    return rows


# ---------------------------------------------------------------- econometrics

def ols_nw(y, X, lags):
    beta, resid = rp.ols(X, y)
    se = rp.newey_west_se(X, resid, lags)
    tss = float(((y - y.mean()) ** 2).sum())
    r2 = 1 - float((resid ** 2).sum()) / tss if tss else float("nan")
    return beta, se, r2


def design_for(rows, x, target, h):
    """(dates, y, X) for a predictive regression; volatility models also carry the past volatility."""
    keys = [x, f"{target}{h}"] + (["vol_past"] if target == "vol" else [])
    sel = [r for r in rows if all(r.get(k) is not None for k in keys)]
    y = np.array([r[f"{target}{h}"] for r in sel])
    cols = [np.ones(len(sel))] + ([np.array([r["vol_past"] for r in sel])] if target == "vol" else [])
    X = np.column_stack(cols + [np.array([r[x] for r in sel])])
    return [r["d"] for r in sel], y, X


def predictive_regression(rows, x, target, h):
    ds, y, X = design_for(rows, x, target, h)
    if len(y) < 30:
        return None
    beta, se, r2 = ols_nw(y, X, lags=max(h, 4))
    t = beta[-1] / se[-1] if se[-1] > 0 else float("nan")
    return {"n": len(y), "beta": rnd(beta[-1], 4), "t": rnd(t, 2),
            "p": rnd(2 * stats.norm.sf(abs(t)), 3), "r2": rnd(r2, 3)}


def clark_west(y, f_bench, f_model, lags):
    """Clark-West (2007) adjusted MSPE test, model nests benchmark; one-sided p-value."""
    adj = (y - f_bench) ** 2 - ((y - f_model) ** 2 - (f_bench - f_model) ** 2)
    X = np.ones((len(adj), 1))
    beta, resid = rp.ols(X, adj)
    se = rp.newey_west_se(X, resid, lags)[0]
    t = beta[0] / se if se > 0 else float("nan")
    return t, stats.norm.sf(t)


def oos_forecasts(rows, x, target, h, min_train=MIN_TRAIN):
    """Expanding-window forecasts; at date d only pairs whose outcome date (d_i + h weeks) <= d."""
    ds, y, X = design_for(rows, x, target, h)
    out = []
    for i, d in enumerate(ds):
        train = [j for j in range(i) if ds[j] + timedelta(weeks=h) <= d]
        if len(train) < min_train:
            continue
        Xt, yt = X[train], y[train]
        b_model, _ = rp.ols(Xt, yt)
        Xb = Xt[:, :-1]                       # benchmark = same model without the signal
        b_bench, _ = rp.ols(Xb, yt)
        out.append((d, y[i], float(X[i, :-1] @ b_bench), float(X[i] @ b_model)))
    return out


def oos_stats(fc, h, start=None, end=None):
    sel = [r for r in fc if (start is None or r[0] >= start) and (end is None or r[0] < end)]
    if len(sel) < 20:
        return None
    y, fb, fm = (np.array([r[k] for r in sel]) for k in (1, 2, 3))
    sse_b, sse_m = float(((y - fb) ** 2).sum()), float(((y - fm) ** 2).sum())
    t, p = clark_west(y, fb, fm, lags=max(h, 4))
    return {"n": len(sel), "first": sel[0][0].isoformat(), "r2_oos": rnd(100 * (1 - sse_m / sse_b), 2),
            "cw_t": rnd(t, 2), "cw_p": rnd(p, 3)}


def granger(a, b, p):
    """Does b help predict a? a_t on its own p lags and p lags of b, HC1 Wald test on b's lags."""
    n = len(a)
    if n < 4 * p + 30:
        return None
    Y = a[p:]
    cols = [np.ones(n - p)] + [a[p - k:n - k] for k in range(1, p + 1)] + [b[p - k:n - k] for k in range(1, p + 1)]
    X = np.column_stack(cols)
    beta, resid = rp.ols(X, Y)
    k = X.shape[1]
    XtX_inv = np.linalg.pinv(X.T @ X)
    meat = (X * resid[:, None]).T @ (X * resid[:, None])
    V = XtX_inv @ meat @ XtX_inv * len(Y) / (len(Y) - k)
    idx = list(range(1 + p, 1 + 2 * p))
    Rb = beta[idx]
    W = float(Rb @ np.linalg.pinv(V[np.ix_(idx, idx)]) @ Rb)
    return {"lags": p, "n": int(len(Y)), "wald": rnd(W, 2), "p": rnd(stats.chi2.sf(W, p), 3)}


# ---------------------------------------------------------------- strategies

def strategy_returns(rows, rule, cost_bp=COST_BP):
    """Weekly long/flat Brent: position decided at Friday t close, held to Friday t+1."""
    out, prev = [], 0
    for r in rows:
        if r.get("ret1") is None:
            continue
        pos = rule(r)
        if pos is None:
            continue
        cost = cost_bp / 1e4 * abs(pos - prev) * 100  # in % like the returns
        out.append((r["d"], pos, pos * r["ret1"] - cost))
        prev = pos
    return out


def perf(series):
    """Annualised stats from weekly % log returns [(date, pos, ret)]."""
    if len(series) < 20:
        return None
    r = np.array([s[2] for s in series]) / 100
    pos = np.array([s[1] for s in series])
    mu, sd = 52 * r.mean(), math.sqrt(52) * r.std(ddof=1)
    eq = np.exp(np.cumsum(r))
    dd = float((eq / np.maximum.accumulate(np.concatenate([[1.0], eq]))[1:] - 1).min())
    return {"weeks": len(r), "ann_return_pct": rnd(100 * (math.exp(mu) - 1), 1), "ann_vol_pct": rnd(100 * sd, 1),
            "sharpe": rnd(mu / sd if sd > 0 else float("nan"), 2), "max_drawdown_pct": rnd(100 * dd, 1),
            "exposure_pct": rnd(100 * pos.mean(), 0), "trades": int(np.abs(np.diff(pos)).sum())}


def placebo_p(rows, rule, sharpe, n=N_PLACEBO, seed=SEED):
    """Share of circular shifts of the position series that do at least as well (keeps its persistence)."""
    base = strategy_returns(rows, rule)
    if len(base) < 52 or sharpe is None:
        return None
    pos = np.array([s[1] for s in base])
    ret = np.array([r["ret1"] for r in rows if r.get("ret1") is not None and rule(r) is not None])
    rng = np.random.default_rng(seed)
    hits = 0
    for _ in range(n):
        k = int(rng.integers(13, len(pos) - 13))
        p = np.roll(pos, k)
        net = p * ret - COST_BP / 1e2 * np.abs(np.diff(np.concatenate([[0], p])))
        s = net.mean() / net.std(ddof=1) * math.sqrt(52) if net.std() > 0 else 0
        hits += s >= sharpe
    return rnd(hits / n, 3)


def make_rules(rows):
    """Fixed rules written before looking at results; the 52-week median uses past values only."""
    hist = []
    med = {}
    for r in rows:
        if r.get("csi") is not None:
            med[r["d"]] = float(np.median(hist[-52:])) if len(hist) >= 26 else None
            hist.append(r["csi"])

    def need(*keys):
        return lambda r: all(r.get(k) is not None for k in keys)

    return [
        ("stress_rising", "Long when the stress index rose over 4 weeks", "signal",
         lambda r: (1 if r["dcsi4"] > 0 else 0) if need("dcsi4")(r) else None),
        ("stress_high", "Long when the stress index is above its past-year median", "signal",
         lambda r: (1 if r["csi"] > med[r["d"]] else 0) if r.get("csi") is not None and med.get(r["d"]) is not None else None),
        ("premium_cheap", "Long when the real-time premium is negative (Brent cheap)", "signal",
         lambda r: (1 if r["prem_rt"] < 0 else 0) if need("prem_rt")(r) else None),
        ("premium_pub", "Same rule on the published premium (look-ahead, for comparison only)", "lookahead",
         lambda r: (1 if r["prem_pub"] < 0 else 0) if need("prem_pub")(r) else None),
        ("buy_hold", "Buy and hold Brent", "benchmark", lambda r: 1),
        ("momentum", "Long when Brent rose over the past 12 weeks", "benchmark",
         lambda r: (1 if r["mom12"] > 0 else 0) if need("mom12")(r) else None),
    ]


# ---------------------------------------------------------------- build

SHORT_P = {"csi": "stress index level", "dcsi4": "4-week change of the stress index",
           "prem_rt": "real-time premium", "prem_pub": "published premium"}
SHORT_T = {"ret": "Brent returns", "spread": "the Brent-WTI spread", "vol": "Brent volatility"}


def _pass(s):
    return bool(s) and s["r2_oos"] > 0 and s["cw_p"] < 0.05


def verdict(oos, strategies, granger_rows, regressions=()):
    """Plain-language conclusions computed from the numbers, so they stay true after each update.

    The first line is the bottom line; the others give the evidence behind it."""
    real = [o for o in oos if o["predictor"] != "prem_pub" and o["all"]]
    wins = [o for o in real if _pass(o["all"])]
    robust = [o for o in wins if _pass(o.get("pre")) and _pass(o.get("one_week_later"))]
    crisis_only = [o for o in wins if not _pass(o.get("pre"))]
    fragile = [o for o in wins if not _pass(o.get("one_week_later"))]
    desc = lambda o: f"{SHORT_P[o['predictor']]} for {SHORT_T[o['target']]} at {o['h']} week(s), OOS R2 {o['all']['r2_oos']:+.1f} %"
    lines = []
    if not robust:
        lines.append("Bottom line: no signal clears the robustness bar (out of sample, before the 2026 crisis and "
                     "one week late). On this evidence neither indicator gives a usable forecast of Brent, the spread or "
                     "volatility: they describe supply stress, they do not anticipate prices.")
    else:
        lines.append("Bottom line: " + "; ".join(desc(o) for o in robust) + " clear(s) the robustness bar, "
                     "with small gains. Treat as a lead to monitor, not a trading rule.")
    lines.append(f"{len(wins)} of {len(real)} out-of-sample tests beat their naive benchmark at 5 %, "
                 f"where about {0.05 * len(real):.1f} would by chance alone"
                 + (": " + "; ".join(desc(o) for o in wins) + "." if wins else "."))
    prem_crisis = [o for o in crisis_only if o["predictor"] == "prem_rt"]
    if prem_crisis:
        lines.append(f"The premium's {len(prem_crisis)} hit(s) come from the 2026 crisis only (negative before it): after each "
                     "spike, a Brent price far above fair value tended to fall back. One episode of mean reversion, not a rule.")
    csi_frag = [o for o in fragile if o["predictor"] in ("csi", "dcsi4")]
    reg = {(r["predictor"], r["target"], r["h"]): r for r in regressions}
    for o in csi_frag:
        r = reg.get((o["predictor"], o["target"], o["h"]))
        sign = (" Its sign is negative: Brent tended to fall after stress rose, the opposite of the intuitive rule, "
                "consistent with an overreaction that retraces." if r and r["beta"] < 0 else "")
        lines.append(f"The {SHORT_P[o['predictor']]} hit ({SHORT_T[o['target']]}, {o['h']} weeks) disappears when the signal "
                     f"is used one week later.{sign}")
    bh = next((s for s in strategies if s["id"] == "buy_hold"), None)
    for s in strategies:
        if s["kind"] != "signal" or not s["all"] or not bh or not bh["all"]:
            continue
        better = s["all"]["sharpe"] > bh["all"]["sharpe"]
        luck = (s["placebo_p"] or 1) > 0.05
        lines.append(f"{s['label']}: Sharpe {s['all']['sharpe']:.2f} against {bh['all']['sharpe']:.2f} for buy-and-hold "
                     f"(placebo p {s['placebo_p']}): "
                     + ("better, but within what random timing produces." if better and luck
                        else "better than random timing." if better else "worse than buy-and-hold."))
    la = next((s for s in strategies if s["kind"] == "lookahead" and s["all"]), None)
    if la:
        lines.append(f"The same premium rule on the published, full-sample premium shows a Sharpe of {la['all']['sharpe']:.2f} "
                     f"(placebo p {la['placebo_p']}): the gap with the real-time version is the cost of look-ahead bias.")
    ib = [x for x in granger_rows if x["direction"] == "index_to_brent" and x["test"]]
    g = [x for x in ib if x["test"]["p"] < 0.05]
    lines.append(f"Granger: weekly changes in the stress index lead Brent returns in {len(g)} of {len(ib)} specifications at 5 %.")
    return lines


def build(prices=None, csi=None, prem=None):
    prices = prices or load_prices()
    csi = csi if csi is not None else load_csi()
    prem_rt, prem_pub = prem if prem is not None else realtime_premium()
    rows = build_panel(prices, csi, prem_rt, prem_pub)

    labels_p, labels_t = dict(PREDICTORS), dict(TARGETS)
    regressions, oos = [], []
    for x, _ in PREDICTORS:
        for t, _ in TARGETS:
            for h in HORIZONS:
                reg = predictive_regression(rows, x, t, h)
                if reg:
                    regressions.append({"predictor": x, "target": t, "h": h, **reg})
                fc = oos_forecasts(rows, x, t, h)
                oos.append({"predictor": x, "predictor_label": labels_p[x], "target": t,
                            "target_label": labels_t[t], "h": h,
                            "all": oos_stats(fc, h), "pre": oos_stats(fc, h, end=CRISIS_START),
                            "crisis": oos_stats(fc, h, start=CRISIS_START)})

    # Timing robustness: the tests that pass, redone with every signal one more week late
    late = build_panel(prices, csi, prem_rt, prem_pub, extra_lag_days=7)
    for o in oos:
        if o["predictor"] != "prem_pub" and o["all"] and o["all"]["r2_oos"] > 0 and o["all"]["cw_p"] < 0.05:
            o["one_week_later"] = oos_stats(oos_forecasts(late, o["predictor"], o["target"], o["h"]), o["h"])

    # Granger, weekly, on the stress index week grid (Brent return over the same Monday-Sunday week)
    gr = []
    weeks = sorted(csi)
    b = prices["brent"]
    pairs = []
    for m in weeks:
        p0, p1 = close_at(b, m - timedelta(days=3)), close_at(b, m + timedelta(days=4))
        prev = csi.get(m - timedelta(weeks=1))
        if p0 and p1 and prev is not None:
            pairs.append((m, 100 * math.log(p1 / p0), csi[m] - prev))
    for label, end in (("all", None), ("pre", CRISIS_START)):
        sel = [p for p in pairs if end is None or p[0] < end]
        ret, dc = np.array([p[1] for p in sel]), np.array([p[2] for p in sel])
        for p in (1, 2, 4):
            gr.append({"sample": label, "direction": "index_to_brent", "test": granger(ret, dc, p)})
            gr.append({"sample": label, "direction": "brent_to_index", "test": granger(dc, ret, p)})

    strategies, curves = [], {}
    rules = make_rules(rows)
    starts, ends = [], []
    for _, _, kind, rule in rules:
        if kind == "signal":
            s = strategy_returns(rows, rule)
            if s:
                starts.append(s[0][0])
                ends.append(s[-1][0])
    common = max(starts) if starts else None   # every signal strategy live: fair comparison
    sub = [r for r in rows if common and common <= r["d"] <= min(ends)]   # an index that stops ends it for all
    for sid, label, kind, rule in rules:
        s = strategy_returns(sub, rule)
        s_hi = strategy_returns(sub, rule, COST_BP_HIGH)
        st_all = perf(s)
        strategies.append({
            "id": sid, "label": label, "kind": kind,
            "all": st_all, "pre": perf([x for x in s if x[0] < CRISIS_START]),
            "crisis": perf([x for x in s if x[0] >= CRISIS_START]),
            "sharpe_high_cost": (perf(s_hi) or {}).get("sharpe"),
            "placebo_p": placebo_p(sub, rule, st_all["sharpe"]) if kind != "benchmark" and st_all else None})
        eq, acc = [], 0.0
        for d, _, r in s:
            acc += r / 100
            eq.append([d.isoformat(), rnd(100 * math.exp(acc), 2)])
        curves[sid] = eq

    n_tests = len([o for o in oos if o["predictor"] != "prem_pub"])
    return {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "question": "Do the Chokepoint Stress Index and the geopolitical risk premium anticipate Brent, "
                    "the Brent-WTI spread or Brent volatility, with only the information available at the time?",
        "timing": {
            "decision": "Friday close, daily EIA spot closes (RBRTE, RWTC)",
            "stress_index_lag_days": 6 + PUB_LAG_DAYS,
            "premium_lag_days": EIA_LAG_DAYS,
            "premium_realtime": f"expanding-window refit every week, first after {MIN_TRAIN} weeks, no hand-picked calm windows",
            "oos_min_train_weeks": MIN_TRAIN,
            "cost_bp": COST_BP, "cost_bp_high": COST_BP_HIGH,
            "crisis_start": CRISIS_START.isoformat(),
        },
        "coverage": {"first_decision": rows[0]["d"].isoformat() if rows else None,
                     "last_decision": rows[-1]["d"].isoformat() if rows else None,
                     "strategy_start": common.isoformat() if common else None,
                     "prices_last": prices["brent"][0][-1].isoformat()},
        "multiple_testing": {"oos_tests": n_tests, "expected_false_positives_5pct": rnd(0.05 * n_tests, 1)},
        "verdict": verdict(oos, strategies, gr, regressions),
        "regressions": regressions, "oos": oos, "granger": gr,
        "strategies": strategies, "curves": curves,
        "caveats": [
            f"Small sample: about 400 weeks of signals since 2019, {sum(1 for r in rows if common and common <= r["d"] <= min(ends) and r.get("ret1") is not None)} for the trading rules, and a handful of independent shocks (Abqaiq 2019, Covid 2020, "
            "Ukraine 2022, Red Sea 2023-24, June 2025, Hormuz 2026). One episode can make or break a result.",
            "Many tests: with this many combinations, a few 5 % 'hits' are expected by chance; look for results "
            "that survive out of sample and before the 2026 crisis.",
            "The stress index parameters (weights, thresholds) were set in 2026 with the whole history in view, "
            "and PortWatch and GDELT history may have been revised: its backtest is more favourable than real time. The real-time premium also uses EIA data as revised since.",
            "Low power: a small edge (an R2 of 1 %) would be missed more often than not with samples this short, so the "
            "result reads as no edge detected, not as proof that no link exists.",
            "Spot Brent is not directly tradable: a futures strategy would also earn or pay the roll yield, "
            "large in a backwardated crisis market.",
            "Weekly decisions at Friday closes; intraweek moves after a strait incident are not captured.",
        ],
    }


def main():
    out = build()
    (DATA / "backtest.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for line in out["verdict"]:
        print("[backtest]", line)


if __name__ == "__main__":
    main()
