import math
from datetime import date, timedelta

import numpy as np

import backtest as bt
import prices_daily as pdl

D0 = date(2019, 1, 1)


def synthetic_prices(n_days=1600, seed=0, drift=0.0):
    rng = np.random.default_rng(seed)
    days, b, w = [], [], []
    p, q, d = 60.0, 55.0, D0
    while len(days) < n_days:
        if d.weekday() < 5:
            p *= math.exp(drift + 0.02 * rng.standard_normal())
            q = p - 5 + rng.standard_normal()
            days.append(d); b.append(p); w.append(q)
        d += timedelta(days=1)
    return {"brent": (days, b), "wti": (list(days), w)}


def mondays(n, start=date(2019, 1, 7)):
    return [start + timedelta(weeks=i) for i in range(n)]


def test_close_at_rolls_back_over_holidays():
    s = ([date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6)], [1.0, 2.0, 3.0])
    assert bt.close_at(s, date(2020, 1, 5)) == 2.0      # Sunday -> Friday close
    assert bt.close_at(s, date(2020, 1, 1)) is None     # before the first observation
    assert bt.close_at(s, date(2020, 2, 1)) == 3.0


def test_signal_timing_has_no_look_ahead():
    prices = synthetic_prices()
    m = date(2020, 6, 1)                                # week Monday 1 June .. Sunday 7 June
    rows = bt.build_panel(prices, {m: 50.0}, {date(2020, 6, 5): 3.0}, {})
    by_d = {r["d"]: r for r in rows}
    d_csi = date(2020, 6, 12)                           # used at the following Friday close
    assert by_d[d_csi]["csi"] == 50.0
    assert d_csi > m + timedelta(days=6)                # strictly after the week ended
    assert by_d[date(2020, 6, 12)]["prem_rt"] == 3.0    # EIA week ending 5 June, used 12 June
    r = by_d[d_csi]                                     # outcome starts at the decision close
    p0, p1 = bt.close_at(prices["brent"], d_csi), bt.close_at(prices["brent"], d_csi + timedelta(weeks=1))
    assert abs(r["ret1"] - 100 * math.log(p1 / p0)) < 1e-9


def test_extra_lag_delays_signals_by_a_week():
    prices = synthetic_prices()
    m = date(2020, 6, 1)
    late = bt.build_panel(prices, {m: 50.0}, {}, {}, extra_lag_days=7)
    assert [r["d"] for r in late if r.get("csi") is not None] == [date(2020, 6, 19)]


def test_noise_signal_does_not_beat_benchmark_out_of_sample():
    prices = synthetic_prices(seed=1)
    rng = np.random.default_rng(2)
    csi = {m: float(rng.uniform(0, 50)) for m in mondays(300)}
    rows = bt.build_panel(prices, csi, {}, {})
    st = bt.oos_stats(bt.oos_forecasts(rows, "csi", "ret", 1), 1)
    assert st["n"] > 100
    assert st["r2_oos"] < 2                             # pure noise: no material gain


def test_informative_signal_is_detected():
    """A signal equal to next week's return (leaked) must be found: the machinery has power."""
    prices = synthetic_prices(seed=3)
    rows = bt.build_panel(prices, {m: 0.0 for m in mondays(300)}, {}, {})
    for r in rows:
        if r.get("ret1") is not None:
            r["csi"] = r["ret1"] + 0.5 * np.random.default_rng(int(r["d"].toordinal())).standard_normal()
    st = bt.oos_stats(bt.oos_forecasts(rows, "csi", "ret", 1), 1)
    assert st["r2_oos"] > 50 and st["cw_p"] < 0.01


def test_oos_training_only_uses_known_outcomes():
    prices = synthetic_prices(seed=4)
    rows = bt.build_panel(prices, {m: float(i % 7) for i, m in enumerate(mondays(300))}, {}, {})
    fc4 = bt.oos_forecasts(rows, "csi", "ret", 4, min_train=50)
    fc1 = bt.oos_forecasts(rows, "csi", "ret", 1, min_train=50)
    assert fc4[0][0] > fc1[0][0]                        # longer horizon -> later first forecast


def test_strategy_costs_and_perf():
    rows = [{"d": D0 + timedelta(weeks=i), "ret1": 1.0, "x": i % 2} for i in range(60)]
    s = bt.strategy_returns(rows, lambda r: r["x"], cost_bp=10)
    assert s[1][2] == 1.0 - 0.1                         # switching in costs 10 bp
    assert s[2][2] == -0.1                              # switching out: no return, cost paid
    p = bt.perf(bt.strategy_returns(rows, lambda r: 1, cost_bp=10))
    assert p["trades"] == 0 and p["exposure_pct"] == 100 and p["max_drawdown_pct"] == 0


def test_granger_finds_a_planted_lead():
    rng = np.random.default_rng(5)
    x = rng.standard_normal(400)
    y = np.concatenate([[0], 0.8 * x[:-1]]) + 0.3 * rng.standard_normal(400)
    assert bt.granger(y, x, 2)["p"] < 0.001
    assert bt.granger(x, y, 2)["p"] > 0.01


def test_build_end_to_end_on_synthetic_data():
    prices = synthetic_prices(seed=6)
    rng = np.random.default_rng(7)
    csi = {m: float(rng.uniform(0, 40)) for m in mondays(300)}
    fridays = [date(2019, 1, 4) + timedelta(weeks=i) for i in range(300)]
    prem = ({f: float(rng.normal()) for f in fridays[104:]}, {f: float(rng.normal()) for f in fridays})
    out = bt.build(prices, csi, prem)
    assert out["verdict"][0].startswith("Bottom line")
    assert {s["id"] for s in out["strategies"]} >= {"buy_hold", "stress_rising", "premium_cheap"}
    assert out["coverage"]["strategy_start"] is not None
    assert len(out["oos"]) == len(bt.PREDICTORS) * len(bt.TARGETS) * len(bt.HORIZONS)


def test_prices_merge_keeps_missing_cells_empty():
    rows = pdl.merge({"brent": [("2020-01-02", 66.25), ("2020-01-03", 68.6)], "wti": [("2020-01-02", 61.17)]})
    assert rows == [["2020-01-02", "66.25", "61.17"], ["2020-01-03", "68.6", ""]]


def test_prices_prefer_eia_and_fall_back_to_fred():
    good = [(f"2020-01-{i:02d}", 60.0) for i in range(1, 32)] * 20
    pts, src = pdl.get("brent", eia=lambda sid: good, fred=lambda sid: [])
    assert src == "EIA" and pts == good

    def down(sid):
        raise OSError("timeout")

    pts, src = pdl.get("wti", eia=down, fred=lambda sid: [("2020-01-02", 61.17)])
    assert src == "FRED" and pts == [("2020-01-02", 61.17)]
