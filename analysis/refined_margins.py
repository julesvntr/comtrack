"""Refining margins: product cracks, US product stocks and what the chokepoints do to them.

Reads docs/data/refined_daily.csv and refined_weekly.csv (collectors/refined.py) and writes
docs/data/refined.json for docs/refined.html.

1. Cracks, in USD per barrel (product prices are quoted per gallon: x 42):
   - 3-2-1 crack, US Gulf Coast against WTI: (2 gasoline + 1 ULSD) / 3 - WTI, the textbook margin of
     a US refinery; New York Harbor against Brent, the Atlantic Basin version;
   - diesel (ULSD) crack, New York Harbor against Brent, the transatlantic diesel price;
   - jet crack, US Gulf Coast against Brent; gasoline crack, New York Harbor against Brent;
   - jet minus diesel (US Gulf Coast), the "regrade", which tells which middle distillate is short.
   Daily values, averaged into weeks ending Friday (EIA convention).
2. US stocks of gasoline, distillate and jet against their five-year range for the same week of the
   year (the five previous calendar years, the EIA convention), and days of cover (stocks over the
   4-week average of product supplied).
3. Inventory model of the diesel crack: weekly diesel crack on the distillate stock gap to its
   five-year average, calibrated on calm weeks only (shocks, hurricanes and Covid out, the same
   windows as the crude risk premium). The residual in the crisis weeks is the part of the diesel
   margin that US inventories do not explain: the chokepoints, Russian and Chinese export curbs, and
   the scramble for Atlantic Basin barrels.
4. Event study: mean cracks over the 4 weeks before each shock and over 8 weeks from the shock week on.
"""
import csv
import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import numpy as np

from risk_premium import EXCLUDED, newey_west_se, ols, yoy_gap
from series import CRISIS_START, DATA, d, rnd, week_end, weekly_transits

GAL = 42                     # gallons per barrel
SHOW_FROM = "2019-01-01"     # the page starts here, like every other chart on the site
HAC_LAGS = 8
EXCLUDED_CALIB = EXCLUDED + [
    {"id": "harvey", "label": "Hurricane Harvey (US Gulf Coast refineries shut)", "date": "2017-08-25",
     "from": "2017-08-18", "to": "2017-10-13"},
    {"id": "uri", "label": "Winter Storm Uri (Texas refineries shut)", "date": "2021-02-15",
     "from": "2021-02-05", "to": "2021-03-26"},
]
EVENTS = [e for e in EXCLUDED if e["id"] in ("ukraine", "redsea", "hormuz")]

CRACKS = [
    # id, label, short label, formula on a day's prices (USD/gal for products, USD/bbl for crude)
    ("c321_usgc", "3-2-1 crack, US Gulf Coast vs WTI", "3-2-1 USGC",
     lambda p: (2 * p["gasoline_usgc"] + p["ulsd_usgc"]) * GAL / 3 - p["wti"]),
    ("c321_nyh", "3-2-1 crack, New York Harbor vs Brent", "3-2-1 NYH",
     lambda p: (2 * p["gasoline_nyh"] + p["ulsd_nyh"]) * GAL / 3 - p["brent"]),
    ("diesel_nyh", "Diesel (ULSD) crack, New York Harbor vs Brent", "Diesel",
     lambda p: p["ulsd_nyh"] * GAL - p["brent"]),
    ("jet_usgc", "Jet fuel crack, US Gulf Coast vs Brent", "Jet",
     lambda p: p["jet_usgc"] * GAL - p["brent"]),
    ("gasoline_nyh", "Gasoline crack, New York Harbor vs Brent", "Gasoline",
     lambda p: p["gasoline_nyh"] * GAL - p["brent"]),
    ("regrade_usgc", "Jet minus diesel, US Gulf Coast", "Jet - diesel",
     lambda p: (p["jet_usgc"] - p["ulsd_usgc"]) * GAL),
    # Not a crack: propane priced as a share of crude, the usual way to read LPG. The Gulf shipped about
    # 1.5 mb/d of LPG through Hormuz in 2025, mostly to Asia; the US is the swing exporter.
    ("propane_wti", "Propane, Mont Belvieu, as % of WTI", "Propane / WTI",
     # WTI settled below zero on 20 April 2020: a ratio to it has no meaning that day.
     lambda p: 100 * p["propane_mb"] * GAL / p["wti"] if p["wti"] > 0 else None),
]
UNITS = {"propane_wti": "%"}
STOCKS = [
    # id, stocks column, demand column, label
    ("distillate", "distillate_stocks", "distillate_demand", "Distillate (diesel and heating oil)"),
    ("gasoline", "gasoline_stocks", "gasoline_demand", "Motor gasoline"),
    ("jet", "jet_stocks", "jet_demand", "Kerosene-type jet fuel"),
]


def read_csv(path):
    """CSV with a date column -> {date: {column: float}}, empty cells left out."""
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["date"]] = {k: float(v) for k, v in r.items() if k != "date" and v not in ("", None)}
    return out


def daily_cracks(prices):
    """{date: prices} -> {date: {crack id: value}}, a crack only where all its legs trade that day."""
    out = {}
    for day, p in prices.items():
        row = {}
        for cid, _, _, f in CRACKS:
            try:
                v = f(p)
            except KeyError:
                continue
            if v is not None:
                row[cid] = v
        if row:
            out[day] = row
    return out


def weekly_means(daily, keys):
    """{date: {key: v}} -> {Friday: {key: mean of the week's values}}."""
    acc = defaultdict(lambda: defaultdict(list))
    for day, row in daily.items():
        w = week_end(d(day))
        for k in keys:
            if k in row:
                acc[w][k].append(row[k])
    return {w: {k: sum(v) / len(v) for k, v in ks.items()} for w, ks in sorted(acc.items())}


def excluded(w, windows=EXCLUDED_CALIB):
    s = w.isoformat()
    return any(e["from"] <= s <= e["to"] for e in windows)


def seasonal_range(weekly, col, w, years=5):
    """Min, mean and max of col for the same week of the year over the `years` previous years.

    The same week means the report dated within 3 days of this week's date shifted by k years,
    which handles 53-week years without a week-number convention.
    """
    vals = []
    for k in range(1, years + 1):
        try:
            target = w.replace(year=w.year - k)
        except ValueError:  # 29 February
            target = w.replace(year=w.year - k, day=28)
        best = None
        for off in range(-3, 4):
            v = weekly.get(target + timedelta(days=off), {}).get(col)
            if v is not None and (best is None or abs(off) < best[0]):
                best = (abs(off), v)
        if best:
            vals.append(best[1])
    if len(vals) < years:
        return None
    return min(vals), sum(vals) / len(vals), max(vals)


def stock_view(weekly):
    """Per product: weekly stocks, five-year band, gap to the five-year mean and days of cover."""
    weeks = sorted(weekly)
    out = {}
    for pid, scol, dcol, label in STOCKS:
        rows = []
        for i, w in enumerate(weeks):
            v = weekly[w].get(scol)
            if v is None:
                continue
            rng = seasonal_range(weekly, scol, w)
            dem = [weekly[x][dcol] for x in weeks[max(0, i - 3):i + 1] if dcol in weekly[x]]
            cover = v / (sum(dem) / len(dem)) if len(dem) == 4 and sum(dem) else None
            rows.append({"w": w.isoformat(), "v": rnd(v / 1000, 2),
                         "lo": rnd(rng[0] / 1000, 2) if rng else None,
                         "avg": rnd(rng[1] / 1000, 2) if rng else None,
                         "hi": rnd(rng[2] / 1000, 2) if rng else None,
                         "gap_pct": rnd(100 * (v / rng[1] - 1), 2) if rng else None,
                         "cover_days": rnd(cover, 1)})
        last = rows[-1] if rows else {}
        year_ago = next((r for r in reversed(rows) if r["w"] <= (d(last["w"]) - timedelta(days=361)).isoformat()), None) if rows else None
        out[pid] = {"label": label, "unit": "million barrels",
                    "latest": last, "year_ago": year_ago,
                    "rows": [r for r in rows if r["w"] >= SHOW_FROM]}
    return out


FUNDAMENTALS = [
    ("refinery_utilization", "US refinery utilization", "percent"),
    ("crude_runs", "US refiner net input of crude", "thousand barrels/day"),
    ("distillate_exports", "US distillate exports", "thousand barrels/day"),
]


def fundamentals(weekly):
    """Latest week, 4-week average and five-year same-week average of refinery runs and exports."""
    weeks = sorted(weekly)
    out = {}
    for col, label, unit in FUNDAMENTALS:
        have = [w for w in weeks if col in weekly[w]]
        if len(have) < 4:
            continue
        w = have[-1]
        rng = seasonal_range(weekly, col, w)
        out[col] = {"label": label, "unit": unit, "w": w.isoformat(), "last": rnd(weekly[w][col], 1),
                    "avg4": rnd(sum(weekly[x][col] for x in have[-4:]) / 4, 1),
                    "avg5y": rnd(rng[1], 1) if rng else None,
                    "max_since_2015": rnd(max(weekly[x][col] for x in have if x.isoformat() >= "2015-01-01"), 1)}
    return out


def inventory_model(wk_cracks, gap, crack="diesel_nyh", product="distillate"):
    """OLS of the weekly crack on the stock gap to the five-year mean (%), calm weeks only."""
    weeks = [w for w in sorted(wk_cracks) if crack in wk_cracks[w] and w in gap]
    calib = [w for w in weeks if not excluded(w)]
    if len(calib) < 60:
        return None
    X = np.column_stack([np.ones(len(calib)), [gap[w] for w in calib]])
    y = np.array([wk_cracks[w][crack] for w in calib])
    beta, resid = ols(X, y)
    se = newey_west_se(X, resid, HAC_LAGS)
    tss = float(((y - y.mean()) ** 2).sum())
    sd = float(resid.std(ddof=2))
    rows = []
    for w in weeks:
        fit = float(beta[0] + beta[1] * gap[w])
        rows.append({"w": w.isoformat(), "crack": rnd(wk_cracks[w][crack], 2), "gap_pct": rnd(gap[w], 2),
                     "fit": rnd(fit, 2), "resid": rnd(wk_cracks[w][crack] - fit, 2), "calib": w in set(calib)})
    crisis = [r for r in rows if r["w"] >= CRISIS_START]
    return {"crack": crack, "product": product, "n_calib": len(calib),
            "calib_from": calib[0].isoformat(), "calib_to": calib[-1].isoformat(),
            "const": rnd(beta[0], 3), "slope": rnd(beta[1], 3), "slope_se": rnd(se[1], 3),
            "slope_t": rnd(beta[1] / se[1], 2) if se[1] else None,
            "r2": rnd(1 - float((resid ** 2).sum()) / tss, 3) if tss else None, "resid_sd": rnd(sd, 2),
            "latest": rows[-1] if rows else None,
            "crisis_mean_resid": rnd(np.mean([r["resid"] for r in crisis]), 2) if crisis else None,
            "crisis_peak_resid": rnd(max(r["resid"] for r in crisis), 2) if crisis else None,
            "crisis_peak_week": max(crisis, key=lambda r: r["resid"])["w"] if crisis else None,
            "rows": [r for r in rows if r["w"] >= SHOW_FROM]}


def chokepoint_link(model, transits):
    """Unexplained diesel crack (USD) on the year-on-year gap of visible tanker transits (%), HAC errors.

    Same design as the crude premium page: 4-week average of PortWatch transits against the same weeks
    a year earlier, at Hormuz alone, then with Bab el-Mandeb; Covid weeks (March to December 2020) out.
    """
    if not model or not transits:
        return None
    hz, rs = transits.get("hormuz", {}), transits.get("bab_el_mandeb", {})
    rows = []
    for r in model["rows"]:
        w = d(r["w"])
        if "2020-03-01" <= r["w"] <= "2020-12-31" or r["resid"] is None:
            continue
        g1, g2 = yoy_gap(hz, w), yoy_gap(rs, w)
        if g1 is not None and g2 is not None:
            rows.append({"w": r["w"], "resid": r["resid"], "hormuz_gap": g1, "redsea_gap": g2})

    def fit(sample, names):
        if len(sample) < 30:
            return None
        X = np.array([[1.0] + [s[n] for n in names] for s in sample])
        y = np.array([s["resid"] for s in sample])
        beta, resid = ols(X, y)
        se = newey_west_se(X, resid, HAC_LAGS)
        tss = float(((y - y.mean()) ** 2).sum())
        return {"n": len(sample), "from": sample[0]["w"], "to": sample[-1]["w"],
                "r2": rnd(1 - float((resid ** 2).sum()) / tss, 3) if tss else None,
                "coefs": [{"name": n, "coef": rnd(b, 4), "t": rnd(b / s, 2) if s else None}
                          for n, b, s in zip(["const", *names], beta, se)]}

    pre = [r for r in rows if r["w"] < CRISIS_START]
    return {"hormuz": fit(rows, ["hormuz_gap"]), "hormuz_redsea": fit(rows, ["hormuz_gap", "redsea_gap"]),
            "pre_crisis_redsea": fit(pre, ["redsea_gap"]), "pre_crisis_hormuz_redsea": fit(pre, ["hormuz_gap", "redsea_gap"]),
            "points": [{k: (rnd(v, 1) if k != "w" else v) for k, v in r.items()} for r in rows]}


def event_study(wk_cracks, events=EVENTS):
    out = []
    for ev in events:
        c = week_end(d(ev["date"]))
        entry = {"id": ev["id"], "label": ev["label"], "date": ev["date"], "cracks": {}}
        for cid, *_ in CRACKS:
            before = [wk_cracks[w][cid] for w in wk_cracks if c - timedelta(weeks=4) <= w < c and cid in wk_cracks[w]]
            after = [wk_cracks[w][cid] for w in wk_cracks if c <= w < c + timedelta(weeks=8) and cid in wk_cracks[w]]
            entry["cracks"][cid] = {"before": rnd(np.mean(before), 1) if before else None,
                                    "after": rnd(np.mean(after), 1) if after else None,
                                    "peak": rnd(max(after), 1) if after else None}
        out.append(entry)
    return out


def value_before(pts, day):
    """Last value of [(ISO date, v)] dated on or before day."""
    return next((v for x, v in reversed(pts) if d(x) <= day), None)


def stock_gaps(weekly):
    """{product: {Friday: gap to the five-year mean, %}} on the full history (the model needs pre-2019 weeks)."""
    out = {}
    for pid, scol, _, _ in STOCKS:
        out[pid] = {}
        for w in sorted(weekly):
            rng = seasonal_range(weekly, scol, w) if scol in weekly[w] else None
            if rng:
                out[pid][w] = 100 * (weekly[w][scol] / rng[1] - 1)
    return out


def snapshot(daily_c):
    """Latest daily crack, change on a week and a year, percentile since 2019, 2019-2025 average."""
    days = sorted(daily_c)
    out = {}
    for cid, label, short, _ in CRACKS:
        pts = [(x, daily_c[x][cid]) for x in days if cid in daily_c[x]]
        if not pts:
            continue
        last_d, last_v = pts[-1]
        w1, y1 = value_before(pts, d(last_d) - timedelta(days=7)), value_before(pts, d(last_d) - timedelta(days=365))
        hist = [v for x, v in pts if x >= SHOW_FROM]
        base = [v for x, v in pts if SHOW_FROM <= x < "2026-01-01"]
        crisis = [(x, v) for x, v in pts if x >= CRISIS_START]
        out[cid] = {"label": label, "short": short, "unit": UNITS.get(cid, "USD/bbl"), "date": last_d, "last": rnd(last_v, 2),
                    "chg_1w": rnd(last_v - w1, 2) if w1 is not None else None,
                    "chg_1y": rnd(last_v - y1, 2) if y1 is not None else None,
                    "pctile": rnd(100 * sum(v <= last_v for v in hist) / len(hist), 0),
                    "avg_2019_2025": rnd(np.mean(base), 2) if base else None,
                    "crisis_mean": rnd(np.mean([v for _, v in crisis]), 2) if crisis else None,
                    "crisis_peak": rnd(max(v for _, v in crisis), 2) if crisis else None,
                    "crisis_peak_date": max(crisis, key=lambda t: t[1])[0] if crisis else None}
    return out


def build(daily_path=None, weekly_path=None, transits_path=None):
    prices = read_csv(daily_path or DATA / "refined_daily.csv")
    weekly_raw = read_csv(weekly_path or DATA / "refined_weekly.csv")
    weekly = {d(k): v for k, v in weekly_raw.items()}
    daily_c = daily_cracks(prices)
    ids = [c[0] for c in CRACKS]
    wk_cracks = weekly_means(daily_c, ids)
    wk_prices = weekly_means(prices, ["brent", "wti"])

    stocks = stock_view(weekly)
    model = inventory_model(wk_cracks, stock_gaps(weekly)["distillate"])

    n_days = defaultdict(int)
    for day in daily_c:
        n_days[week_end(d(day))] += 1
    rows = []
    for w, cr in wk_cracks.items():
        if w.isoformat() < SHOW_FROM:
            continue
        r = {"w": w.isoformat(), "days": n_days[w], **{k: rnd(v, 2) for k, v in cr.items()}}
        for k in ("brent", "wti"):
            r[k] = rnd(wk_prices.get(w, {}).get(k), 2)
        rows.append(r)
    last_day = max(daily_c) if daily_c else None
    latest_prices = {}
    for k, v in (prices.get(last_day) or {}).items():
        latest_prices[k] = rnd(v if k in ("brent", "wti") else v * GAL, 2)
    return {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "source": "U.S. Energy Information Administration (EIA): spot prices and Weekly Petroleum Status Report",
            "latest_day": last_day, "crisis_start": CRISIS_START,
            "cracks_meta": [{"id": c[0], "label": c[1], "short": c[2], "unit": UNITS.get(c[0], "USD/bbl")} for c in CRACKS],
            "latest_prices_usd_bbl": latest_prices,
            "snapshot": snapshot(daily_c),
            "weekly": rows,
            "stocks": stocks,
            "fundamentals": fundamentals(weekly),
            "model": model,
            "chokepoints": chokepoint_link(model, weekly_transits(transits_path)),
            "events": event_study(wk_cracks),
            "excluded": [{k: e[k] for k in ("id", "label", "from", "to")} for e in EXCLUDED_CALIB]}


def main():
    out = build()
    (DATA / "refined.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    s = out["snapshot"].get("diesel_nyh", {})
    print(f"[refined] {len(out['weekly'])} weeks, latest day {out['latest_day']}, diesel crack {s.get('last')} USD/bbl")


if __name__ == "__main__":
    main()
