import csv
import math
from datetime import date, timedelta

import refined_margins as rm


def test_crack_formulas():
    p = {"brent": 80.0, "wti": 75.0, "gasoline_usgc": 2.0, "ulsd_usgc": 2.5, "gasoline_nyh": 2.1,
         "ulsd_nyh": 2.6, "jet_usgc": 2.55}
    c = rm.daily_cracks({"2026-01-02": p})["2026-01-02"]
    assert math.isclose(c["c321_usgc"], (2 * 2.0 + 2.5) * 42 / 3 - 75)
    assert math.isclose(c["diesel_nyh"], 2.6 * 42 - 80)
    assert math.isclose(c["jet_usgc"], 2.55 * 42 - 80)
    assert math.isclose(c["regrade_usgc"], 0.05 * 42)


def test_crack_needs_every_leg():
    c = rm.daily_cracks({"2026-01-02": {"brent": 80.0, "ulsd_nyh": 2.6}})["2026-01-02"]
    assert set(c) == {"diesel_nyh"}


def test_weekly_means_use_friday_weeks():
    daily = {"2026-12-07": {"a": 1.0}, "2026-12-11": {"a": 3.0}, "2026-12-14": {"a": 10.0}}
    wk = rm.weekly_means(daily, ["a"])
    assert wk == {date(2026, 12, 11): {"a": 2.0}, date(2026, 12, 18): {"a": 10.0}}


def test_seasonal_range_matches_nearby_weeks():
    first = date(2018, 1, 5)  # a Friday
    weekly = {first + timedelta(weeks=i): {"s": float((first + timedelta(weeks=i)).year)} for i in range(52 * 6)}
    w23 = date(2023, 6, 2)
    assert w23 in weekly
    assert rm.seasonal_range(weekly, "s", w23) == (2018.0, 2020.0, 2022.0)
    assert rm.seasonal_range(weekly, "s", date(2019, 6, 7)) is None  # not five years of history


def write(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def test_build_on_synthetic_history(tmp_path):
    # Distillate stocks swing seasonally; the diesel crack moves against the stock gap, plus a jump after the closure.
    start = date(2010, 1, 1)
    weekly, daily = [], []
    for i in range(52 * 17):
        w = start + timedelta(weeks=i)
        if w > date(2026, 12, 11):
            break
        base = 130000 + 15000 * math.sin(2 * math.pi * w.timetuple().tm_yday / 365)
        shock = 1 + 0.08 * math.sin(i / 9)  # departures from the seasonal norm
        stocks = base * shock
        weekly.append([w.isoformat(), 230000, f"{stocks:.0f}", 40000, 9000, 3900, 1700, 1200, 92, 16000])
        if w >= date(2015, 1, 1):
            crack = 30 - 150 * (shock - 1) + (25 if w.isoformat() >= rm.CRISIS_START else 0)
            for k in range(5):
                day = w - timedelta(days=4 - k)
                brent = 70.0
                daily.append([day.isoformat(), brent, 66, 2.1, 2.0, 2.4, 2.3, (brent + crack) / 42, 2.4, 2.5, 0.8])
    dp, wp = tmp_path / "d.csv", tmp_path / "w.csv"
    write(dp, ["date", "brent", "wti", "gasoline_nyh", "gasoline_usgc", "rbob_la", "heating_oil_nyh", "ulsd_nyh",
               "ulsd_usgc", "jet_usgc", "propane_mb"], daily)
    write(wp, ["date", "gasoline_stocks", "distillate_stocks", "jet_stocks", "gasoline_demand", "distillate_demand",
               "jet_demand", "distillate_exports", "refinery_utilization", "crude_runs"], weekly)
    out = rm.build(dp, wp)
    m = out["model"]
    assert m["slope"] < 0 and m["r2"] > 0.4               # crack falls when stocks sit above normal
    assert 20 < m["crisis_mean_resid"] < 30                 # the closure jump is left in the residual
    assert out["weekly"][0]["w"] >= rm.SHOW_FROM
    assert out["snapshot"]["diesel_nyh"]["crisis_mean"] > out["snapshot"]["diesel_nyh"]["avg_2019_2025"]
    d_stocks = out["stocks"]["distillate"]
    assert d_stocks["latest"]["lo"] <= d_stocks["latest"]["avg"] <= d_stocks["latest"]["hi"]
    assert d_stocks["latest"]["cover_days"] == round(d_stocks["latest"]["v"] * 1000 / 3900, 1)
    assert {e["id"] for e in out["events"]} == {"ukraine", "redsea", "hormuz"}


def test_propane_ratio_and_chokepoint_link():
    c = rm.daily_cracks({"2026-01-02": {"wti": 70.0, "propane_mb": 0.8}})["2026-01-02"]
    assert math.isclose(c["propane_wti"], 100 * 0.8 * 42 / 70)
    # Residual rises by 0.5 USD for each point of transit drop at Hormuz, whatever happens at Bab el-Mandeb.
    start = date(2019, 1, 4)
    hz, rs, rows = {}, {}, []
    for i in range(52 * 8):
        w = start + timedelta(weeks=i)
        hz[w] = 30.0 if w < date(2026, 3, 6) else 3.0
        rs[w] = 20.0 + (i % 7)
        rows.append({"w": w.isoformat()})
    model = {"rows": rows}
    for r in rows:
        w = date.fromisoformat(r["w"])
        g = rm.yoy_gap(hz, w)
        r["resid"] = 5 - 0.5 * g if g is not None else 5.0
    out = rm.chokepoint_link(model, {"hormuz": hz, "bab_el_mandeb": rs})
    assert math.isclose(out["hormuz"]["coefs"][1]["coef"], -0.5, abs_tol=1e-3)
    assert out["points"] and all("2020-03-01" > p["w"] or p["w"] > "2020-12-31" for p in out["points"])


def test_propane_ratio_is_undefined_when_wti_is_negative():
    assert "propane_wti" not in rm.daily_cracks({"2020-04-20": {"wti": -36.98, "propane_mb": 0.365, "brent": 17.36, "ulsd_nyh": 0.9}})["2020-04-20"]


def test_events_cover_eight_weeks_from_the_shock_week():
    friday = date(2022, 2, 25)
    wk = {friday + timedelta(weeks=i): {"diesel_nyh": float(i)} for i in range(-6, 12)}
    e = rm.event_study(wk, [{"id": "x", "label": "x", "date": "2022-02-24"}])[0]["cracks"]["diesel_nyh"]
    assert e == {"before": -2.5, "after": 3.5, "peak": 7.0}
