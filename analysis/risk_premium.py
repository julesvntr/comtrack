"""A simple geopolitical risk premium for Brent: fundamentals fair value, residual, link to chokepoints.

Step 1, fair value. Weekly log Brent is regressed on fundamentals that a desk would check first:
US commercial crude stocks, the Strategic Petroleum Reserve, US crude production (all EIA) and the
broad US dollar (Federal Reserve Board, H.10), in logs. The model is calibrated on "calm" weeks only: before the Hormuz
closure, without the 2020 demand collapse and without windows around known geopolitical shocks.
Calibrating on calm weeks keeps those shocks out of the coefficients.

Step 2, premium. Premium = actual Brent minus fair value, in USD and in percent (log points).
A band of +/-1.96 calibration residual standard deviations shows what normal noise looks like.

Step 3, link with chokepoints. The premium is regressed on the year-on-year change in tanker
transits at Hormuz and Bab el-Mandeb (IMF PortWatch), with Newey-West standard errors, Covid
weeks left out. This is an
association, not a causal estimate: the same war drives both transits and prices.

Inputs: docs/data/eia.json, docs/data/usd_broad.json (optional, the model runs without the dollar),
docs/data/portwatch.csv, docs/data/gdelt_daily_history.csv (optional).
Output: docs/data/risk_premium.json, read by docs/premium.html.
"""
import csv
import json
import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import numpy as np

from series import CRISIS_START, DATA, d, rnd, week_end, weekly_transits

HAC_LAGS = 8                 # Newey-West lags (weeks); residuals are very persistent
ADF_LAGS = 4
OOS_SPLIT = "2024-01-01"     # out-of-sample check: calibrate before, test after

# Weeks left out of the calibration: the 2020 demand collapse and windows around known
# geopolitical shocks (a few weeks before, the period the market priced them after).
EXCLUDED = [
    {"id": "abqaiq", "label": "Abqaiq attack", "date": "2019-09-14", "from": "2019-09-06", "to": "2019-11-01"},
    {"id": "covid", "label": "Covid demand collapse", "date": "2020-03-09", "from": "2020-03-01", "to": "2020-12-31"},
    {"id": "ukraine", "label": "Russian invasion of Ukraine", "date": "2022-02-24", "from": "2022-01-14", "to": "2022-07-29"},
    {"id": "redsea", "label": "Red Sea: Houthi attacks", "date": "2023-12-15", "from": "2023-10-06", "to": "2024-02-23"},
    {"id": "war12", "label": "12-day Israel-Iran war", "date": "2025-06-13", "from": "2025-06-06", "to": "2025-07-25"},
    {"id": "hormuz", "label": "Hormuz closure", "date": CRISIS_START, "from": "2026-02-20", "to": "2099-12-31"},
]
EVENTS = [e for e in EXCLUDED if e["id"] != "covid"]

FUNDAMENTALS = [
    # id, source, series id, label
    ("stocks", "eia", "us_crude_stocks", "US commercial crude stocks"),
    ("spr", "eia", "us_spr", "US Strategic Petroleum Reserve"),
    ("production", "eia", "us_production", "US crude production"),
    ("usd", "fed", "usd_broad", "Broad US dollar index"),
]

# Asymptotic Engle-Granger critical values (5 % and 10 %), constant, by number of variables in
# the cointegrating regression, dependent included (MacKinnon 2010, table 2).
EG_CRIT_5 = {2: -3.34, 3: -3.74, 4: -4.10, 5: -4.42, 6: -4.71}
EG_CRIT_10 = {2: -3.04, 3: -3.45, 4: -3.81, 5: -4.13, 6: -4.43}


# ---------------------------------------------------------------- data

def load_series(name):
    p = DATA / name
    if not p.exists():
        return {}
    js = json.loads(p.read_text(encoding="utf-8"))
    return {s["id"]: {d(pt[0]): pt[1] for pt in s.get("points", [])} for s in js.get("series", [])}


def load_gdelt():
    """Weekly incidents per chokepoint since 2019 (GDELT daily files), keyed by the week's Friday."""
    p = DATA / "gdelt_daily_history.csv"
    out = defaultdict(dict)
    if not p.exists():
        return out
    with open(p, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["chokepoint"]][week_end(d(r["week"]))] = int(r["incidents"])
    return out


def excluded(w, windows=EXCLUDED):
    return any(d(e["from"]) <= w <= d(e["to"]) for e in windows)


# ---------------------------------------------------------------- econometrics

def ols(X, y):
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    return beta, resid


def newey_west_se(X, resid, lags):
    """HAC (Bartlett kernel) standard errors for OLS coefficients."""
    n, k = X.shape
    xu = X * resid[:, None]
    S = xu.T @ xu
    for lag in range(1, min(lags, n - 1) + 1):
        w = 1 - lag / (lags + 1)
        G = xu[lag:].T @ xu[:-lag]
        S += w * (G + G.T)
    XtX_inv = np.linalg.pinv(X.T @ X)
    V = XtX_inv @ S @ XtX_inv
    return np.sqrt(np.clip(np.diag(V), 0, None))


def r2(y, resid):
    tss = float(((y - y.mean()) ** 2).sum())
    return 1 - float((resid ** 2).sum()) / tss if tss else None


def adf_t(e, lags=ADF_LAGS):
    """ADF t-statistic (no constant: residuals of a regression with constant) on series e."""
    e = np.asarray(e, dtype=float)
    de = np.diff(e)
    n = len(de)
    if n <= lags + 10:
        return None
    rows, y = [], []
    for t in range(lags, n):
        rows.append([e[t]] + [de[t - j] for j in range(1, lags + 1)])
        y.append(de[t])
    X, y = np.array(rows), np.array(y)
    beta, resid = ols(X, y)
    s2 = float(resid @ resid) / (len(y) - X.shape[1])
    se = math.sqrt(s2 * np.linalg.pinv(X.T @ X)[0, 0])
    return float(beta[0] / se) if se else None


def adf_t_consecutive(weeks, e, lags=ADF_LAGS):
    """The same ADF regression on runs of consecutive weeks only: no difference is taken across a gap in the sample."""
    at = dict(zip(weeks, np.asarray(e, dtype=float)))
    rows, y = [], []
    for w in weeks:
        run = [at.get(w - timedelta(weeks=k)) for k in range(lags + 2)]
        if None in run:
            continue
        de = [run[k] - run[k + 1] for k in range(lags + 1)]
        rows.append([run[1]] + de[1:])
        y.append(de[0])
    if len(y) <= lags + 10:
        return None
    X, y = np.array(rows), np.array(y)
    beta, resid = ols(X, y)
    se = math.sqrt(float(resid @ resid) / (len(y) - X.shape[1]) * np.linalg.pinv(X.T @ X)[0, 0])
    return float(beta[0] / se) if se else None


def half_life(e):
    """Half-life (weeks) of an AR(1) fitted to e, a readable measure of persistence."""
    e = np.asarray(e, dtype=float)
    if len(e) < 10:
        return None
    rho = float(np.dot(e[1:], e[:-1]) / np.dot(e[:-1], e[:-1]))
    return math.log(0.5) / math.log(rho) if 0 < rho < 1 else None


# ---------------------------------------------------------------- model

def design(weeks, raw, names):
    """Matrix [1, log x1, ...] for the weeks where every fundamental is available."""
    keep, rows = [], []
    for w in weeks:
        vals = [raw[n].get(w) for n in names]
        if all(v is not None and v > 0 for v in vals):
            keep.append(w)
            rows.append([1.0] + [math.log(v) for v in vals])
    return keep, np.array(rows)


def fit_fair_value(weeks, brent, raw, names, calib_filter):
    """Calibrate log Brent on fundamentals over calib weeks; return fit and fair value for all weeks."""
    ws, X = design([w for w in weeks if w in brent], raw, names)
    y = np.array([math.log(brent[w]) for w in ws])
    mask = np.array([calib_filter(w) for w in ws])
    if mask.sum() < len(names) + 20:
        raise ValueError("calibration sample too small")
    beta, resid_c = ols(X[mask], y[mask])
    se = newey_west_se(X[mask], resid_c, HAC_LAGS)
    fit = X @ beta
    return {"weeks": ws, "y": y, "fit": fit, "mask": mask, "beta": beta, "se": se,
            "resid_calib": resid_c, "sd": float(np.std(resid_c, ddof=X.shape[1])),
            "r2": r2(y[mask], resid_c), "names": names}


def spr_held(m, raw, w, cs):
    """Fair value of week w with the SPR kept at its last level before the closure.

    The reserve was drawn because of the closure: its fall lifts the fair value and hides part of the premium."""
    if "spr" not in m["names"] or w not in m["weeks"]:
        return None
    before = max(x for x in m["weeks"] if x < cs)
    k = 1 + m["names"].index("spr")
    fit = m["fit"][m["weeks"].index(w)] + m["beta"][k] * math.log(raw["spr"][before] / raw["spr"][w])
    return {"week": before.isoformat(), "spr_mb": rnd(raw["spr"][before] / 1000, 1), "fair": rnd(math.exp(fit), 2)}


def last_close():
    """Latest daily Brent close (prices_daily.csv), or None."""
    p = DATA / "prices_daily.csv"
    if not p.exists():
        return None
    with open(p, newline="", encoding="utf-8") as f:
        rows = [(r["date"], float(r["brent"])) for r in csv.DictReader(f) if r["brent"]]
    return max(rows) if rows else None


def premium_at(m, w):
    if w not in m["weeks"]:
        return None
    i = m["weeks"].index(w)
    return 100 * (m["y"][i] - m["fit"][i])


def yoy_gap(series, w, window=4):
    """% change of the 4-week average of transits against the same weeks a year earlier."""
    cur = [series.get(w - timedelta(weeks=k)) for k in range(window)]
    old = [series.get(w - timedelta(weeks=52 + k)) for k in range(window)]
    if any(v is None for v in cur + old):
        return None
    a, b = sum(old) / window, sum(cur) / window
    return 100 * (b / a - 1) if a > 0 else None


def link_regression(rows, regressors):
    """Premium (% points) on chokepoint transit gaps, HAC standard errors."""
    sample = [r for r in rows if r["prem_pct"] is not None and all(r[k] is not None for k in regressors)]
    if len(sample) < 30:
        return None
    X = np.array([[1.0] + [r[k] for k in regressors] for r in sample])
    y = np.array([r["prem_pct"] for r in sample])
    beta, resid = ols(X, y)
    se = newey_west_se(X, resid, HAC_LAGS)
    return {"n": len(sample), "from": sample[0]["w"], "to": sample[-1]["w"], "r2": rnd(r2(y, resid)),
            "coefs": [{"name": n, "coef": rnd(b, 4), "se": rnd(s, 4), "t": rnd(b / s if s else None, 2)}
                      for n, b, s in zip(["const"] + regressors, beta, se)]}


def event_study(rows, events):
    """Mean premium the 4 weeks before each shock, peak and mean over 8 weeks from the shock week on."""
    by_w = {d(r["w"]): r for r in rows}
    out = []
    for ev in events:
        c = week_end(d(ev["date"]))
        before = [by_w[w]["prem_usd"] for w in by_w if c - timedelta(weeks=4) <= w < c and by_w[w]["prem_usd"] is not None]
        after = [by_w[w]["prem_usd"] for w in by_w if c <= w < c + timedelta(weeks=8) and by_w[w]["prem_usd"] is not None]
        out.append({"id": ev["id"], "label": ev["label"], "date": ev["date"],
                    "before_usd": rnd(sum(before) / len(before), 1) if before else None,
                    "after_usd": rnd(sum(after) / len(after), 1) if after else None,
                    "peak_usd": rnd(max(after), 1) if after else None,
                    "weeks_after": len(after)})
    return out


def gdelt_link(rows, gdelt):
    """Correlation between weekly Hormuz + Bab el-Mandeb incidents and the weekly premium change."""
    by_w = {d(r["w"]): r for r in rows}
    pairs = []
    for w in sorted(set(gdelt.get("hormuz", {})) | set(gdelt.get("bab_el_mandeb", {}))):
        prev = w - timedelta(weeks=1)
        if w in by_w and prev in by_w and by_w[w]["prem_pct"] is not None and by_w[prev]["prem_pct"] is not None:
            inc = gdelt.get("hormuz", {}).get(w, 0) + gdelt.get("bab_el_mandeb", {}).get(w, 0)
            pairs.append((inc, by_w[w]["prem_pct"] - by_w[prev]["prem_pct"]))
    n = len(pairs)
    if n < 4:
        return {"n": n, "corr": None}
    x, y = np.array(pairs).T
    c = float(np.corrcoef(x, y)[0, 1]) if x.std() and y.std() else None
    return {"n": n, "corr": rnd(c), "band95": rnd(1.96 / math.sqrt(n))}


def build():
    eia, fed = load_series("eia.json"), load_series("usd_broad.json")
    brent = eia.get("brent", {})
    raw, names, labels = {}, [], {}
    for fid, src, sid, label in FUNDAMENTALS:
        s = (eia if src == "eia" else fed).get(sid, {})
        if len(s) > 100:
            raw[fid], labels[fid] = s, label
            names.append(fid)
    weeks = sorted(brent)
    cs = d(CRISIS_START)

    def calm(w):
        return w < cs and not excluded(w)

    base = fit_fair_value(weeks, brent, raw, names, calm)

    # robustness: other calibration samples and specifications, premium on the latest week
    latest = base["weeks"][-1]
    covid = [e for e in EXCLUDED if e["id"] in ("covid", "hormuz")]
    specs = [("Baseline: calm weeks, all fundamentals", base)]
    try:
        specs.append(("All pre-crisis weeks (only Covid excluded)",
                      fit_fair_value(weeks, brent, raw, names, lambda w: w < cs and not excluded(w, covid))))
    except ValueError:
        pass
    for drop in names:
        sub = [n for n in names if n != drop]
        try:
            specs.append((f"Without {labels[drop]}", fit_fair_value(weeks, brent, raw, sub, calm)))
        except ValueError:
            pass
    split = d(OOS_SPLIT)
    oos = fit_fair_value(weeks, brent, raw, names, lambda w: calm(w) and w < split)
    test = [i for i, w in enumerate(oos["weeks"]) if calm(w) and w >= split]
    resid_test = oos["y"][test] - oos["fit"][test]
    robustness = [{"spec": name, "r2": rnd(m["r2"]), "n_calib": int(m["mask"].sum()),
                   "premium_latest_pct": rnd(premium_at(m, latest), 1),
                   "premium_peak_pct": rnd(max(premium_at(m, w) or -1e9 for w in m["weeks"] if w >= cs), 1)}
                  for name, m in specs]

    pw = weekly_transits()
    hz, bm = pw.get("hormuz", {}), pw.get("bab_el_mandeb", {})
    rows = []
    for i, w in enumerate(base["weeks"]):
        fair = math.exp(base["fit"][i])
        p = brent[w]
        rows.append({"w": w.isoformat(), "brent": rnd(p, 2), "fair": rnd(fair, 2),
                     "lo": rnd(math.exp(base["fit"][i] - 1.96 * base["sd"]), 2),
                     "hi": rnd(math.exp(base["fit"][i] + 1.96 * base["sd"]), 2),
                     "prem_usd": rnd(p - fair, 2), "prem_pct": rnd(100 * (base["y"][i] - base["fit"][i]), 2),
                     "calib": bool(base["mask"][i]),
                     "hormuz": rnd(hz.get(w), 1), "hormuz_gap": rnd(yoy_gap(hz, w), 1),
                     "redsea_gap": rnd(yoy_gap(bm, w), 1)})

    k = len(names) + 1
    adf = adf_t(base["resid_calib"])
    last = rows[-1]
    pre = [r for r in rows if d(r["w"]) < cs and r["prem_usd"] is not None]
    crisis = [r for r in rows if d(r["w"]) >= week_end(cs) + timedelta(weeks=1)]
    model = {
        "dependent": "log Brent spot (EIA weekly)",
        "regressors": [{"id": n, "label": labels[n]} for n in names],
        "coefs": [{"name": n, "label": labels.get(n, "Constant"), "elasticity": rnd(b, 3), "se": rnd(s, 3),
                   "t": rnd(b / s if s else None, 2)}
                  for n, b, s in zip(["const"] + names, base["beta"], base["se"])],
        "n_calib": int(base["mask"].sum()), "n_total": len(rows),
        "r2_calib": rnd(base["r2"]), "resid_sd_pct": rnd(100 * base["sd"], 1),
        "adf_t": rnd(adf, 2),
        "adf_t_consecutive": rnd(adf_t_consecutive([w for w, c in zip(base["weeks"], base["mask"]) if c], base["resid_calib"]), 2),
        "adf_crit5": EG_CRIT_5.get(k), "adf_crit10": EG_CRIT_10.get(k),
        "cointegrated_5pct": (adf is not None and EG_CRIT_5.get(k) is not None and adf < EG_CRIT_5[k]),
        "half_life_weeks": rnd(half_life(base["resid_calib"]), 1),
        "oos": {"calib_to": OOS_SPLIT, "n_test": len(test),
                "rmse_test_pct": rnd(100 * float(np.sqrt(np.mean(resid_test ** 2))) if len(test) else None, 1),
                "bias_test_pct": rnd(100 * float(np.mean(resid_test)) if len(test) else None, 1),
                "rmse_calib_pct": rnd(100 * float(np.sqrt(np.mean(oos["resid_calib"] ** 2))), 1)},
        "hac_lags": HAC_LAGS,
    }
    summary = {
        "latest_week": last["w"], "brent": last["brent"], "fair": last["fair"],
        "premium_usd": last["prem_usd"], "premium_pct": last["prem_pct"],
        "band_usd": [last["lo"], last["hi"]],
        "crisis_peak_usd": rnd(max((r["prem_usd"] for r in crisis), default=None), 1),
        "crisis_peak_week": max(crisis, key=lambda r: r["prem_usd"])["w"] if crisis else None,
        "crisis_mean_usd": rnd(sum(r["prem_usd"] for r in crisis) / len(crisis), 1) if crisis else None,
        "pre_crisis_mean_abs_usd": rnd(sum(abs(r["prem_usd"]) for r in pre) / len(pre), 1) if pre else None,
        "share_outside_band_crisis": rnd(sum(1 for r in crisis if r["brent"] > r["hi"]) / len(crisis), 2) if crisis else None,
    }
    held = spr_held(base, raw, base["weeks"][-1], cs)
    if held:
        summary["spr_held"] = {**held, "premium_usd": rnd(last["brent"] - held["fair"], 1)}
    close = last_close()
    if close and close[0] >= last["w"]:
        summary["latest_close"] = {"date": close[0], "brent": close[1], "premium_usd": rnd(close[1] - last["fair"], 1)}
    if len(test) and crisis:
        wide = 1.96 * float(np.sqrt(np.mean(resid_test ** 2)))
        summary["oos_band_pct"] = rnd(100 * wide, 0)
        summary["share_outside_oos_band_crisis"] = rnd(sum(1 for r in crisis if r["prem_pct"] > 100 * wide) / len(crisis), 2)
    # the 2020 demand collapse is not a chokepoint story: left out of the link regressions
    covid_only = [e for e in EXCLUDED if e["id"] == "covid"]
    for r in rows:
        r["covid"] = excluded(d(r["w"]), covid_only)
    lrows = [r for r in rows if not r["covid"]]
    link = {
        "hormuz_only": link_regression(lrows, ["hormuz_gap"]),
        "hormuz_redsea": link_regression(lrows, ["hormuz_gap", "redsea_gap"]),
        "pre_crisis": link_regression([r for r in lrows if d(r["w"]) < cs], ["hormuz_gap", "redsea_gap"]),
        "crisis_only": link_regression([r for r in rows if d(r["w"]) >= week_end(cs) + timedelta(weeks=1)],
                                       ["hormuz_gap"]),
    }
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "crisis_start": CRISIS_START,
        "excluded": EXCLUDED,
        "model": model,
        "summary": summary,
        "robustness": robustness,
        "link": link,
        "events": event_study(rows, EVENTS),
        "gdelt": gdelt_link(rows, load_gdelt()),
        "series": rows,
        "sources": "U.S. Energy Information Administration (prices, inventories, production); "
                   "Board of Governors of the Federal Reserve System, H.10 (broad dollar index); IMF PortWatch (transits); "
                   "GDELT Project (incidents)",
    }


def main():
    out = build()
    (DATA / "risk_premium.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")),
                                            encoding="utf-8")
    s, m = out["summary"], out["model"]
    print(f"[premium] {m['n_calib']} calm weeks, R2 {m['r2_calib']}; {s['latest_week']}: Brent {s['brent']} "
          f"vs fair value {s['fair']} -> premium {s['premium_usd']} USD ({s['premium_pct']} %)")


if __name__ == "__main__":
    main()
