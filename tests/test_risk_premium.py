import math
from datetime import date, timedelta

import numpy as np

import risk_premium as rp

WEEKS = [date(2019, 1, 4) + timedelta(weeks=i) for i in range(300)]


def synthetic(shock_from=250, shock=0.3):
    """Brent built from known elasticities plus noise, with a premium added from week shock_from."""
    rng = np.random.default_rng(0)
    stocks = {w: 400000 * math.exp(0.1 * math.sin(i / 9)) for i, w in enumerate(WEEKS)}
    prod = {w: 12000 * math.exp(0.002 * i) for i, w in enumerate(WEEKS)}
    brent = {}
    for i, w in enumerate(WEEKS):
        lp = 10 - 0.8 * math.log(stocks[w]) - 0.5 * math.log(prod[w]) + rng.normal(0, 0.01)
        brent[w] = math.exp(lp + (shock if i >= shock_from else 0))
    return brent, {"stocks": stocks, "production": prod}


def test_fair_value_recovers_elasticities_and_premium():
    brent, raw = synthetic()
    m = rp.fit_fair_value(WEEKS, brent, raw, ["stocks", "production"], lambda w: w < WEEKS[250])
    assert abs(m["beta"][1] + 0.8) < 0.05 and abs(m["beta"][2] + 0.5) < 0.1
    # the premium added after week 250 comes out as the residual, the calm weeks average zero
    assert abs(rp.premium_at(m, WEEKS[280]) - 30) < 4
    assert abs(rp.premium_at(m, WEEKS[100])) < 4
    assert m["r2"] > 0.9


def test_newey_west_matches_ols_without_lags():
    rng = np.random.default_rng(1)
    X = np.column_stack([np.ones(200), rng.normal(size=200)])
    y = X @ np.array([1.0, 2.0]) + rng.normal(size=200)
    beta, resid = rp.ols(X, y)
    se0 = rp.newey_west_se(X, resid, 0)
    # with 0 lags HAC is White's estimator, close to the classical one under homoskedasticity
    classic = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * resid.var())
    assert np.allclose(se0, classic, rtol=0.2)
    assert abs(beta[1] - 2) < 0.2


def test_adf_separates_stationary_and_random_walk():
    rng = np.random.default_rng(2)
    eps = rng.normal(size=400)
    ar = np.zeros(400)
    for t in range(1, 400):
        ar[t] = 0.5 * ar[t - 1] + eps[t]
    rw = np.cumsum(eps)
    assert rp.adf_t(ar) < -5
    assert rp.adf_t(rw) > -2.5
    assert 0.8 < rp.half_life(ar) < 1.2


def test_yoy_gap_and_exclusion_windows():
    s = {w: 30.0 for w in WEEKS[:60]}
    for w in WEEKS[56:60]:
        s[w] = 15.0
    assert rp.yoy_gap(s, WEEKS[59]) == -50
    assert rp.yoy_gap(s, WEEKS[10]) is None
    assert rp.excluded(date(2022, 3, 4)) and rp.excluded(date(2026, 5, 1))
    assert not rp.excluded(date(2021, 6, 4))


def test_event_study_and_link_regression():
    rows = []
    for i, w in enumerate(WEEKS):
        gap = -90.0 if i >= 250 else 0.0 + (i % 7) - 3
        rows.append({"w": w.isoformat(), "prem_usd": 2 * (-gap) / 10, "prem_pct": -0.3 * gap, "hormuz_gap": gap})
    link = rp.link_regression(rows, ["hormuz_gap"])
    assert abs(link["coefs"][1]["coef"] + 0.3) < 1e-6 and link["n"] == 300
    ev = rp.event_study(rows, [{"id": "x", "label": "x", "date": WEEKS[250].isoformat()}])[0]
    assert ev["after_usd"] == 18.0 and ev["before_usd"] < 1


def test_event_study_covers_eight_weeks_after_the_shock():
    rows = [{"w": w.isoformat(), "prem_usd": float(i)} for i, w in enumerate(WEEKS)]
    ev = rp.event_study(rows, [{"id": "x", "label": "x", "date": WEEKS[100].isoformat()}])[0]
    assert ev["weeks_after"] == 8 and ev["after_usd"] == 103.5 and ev["peak_usd"] == 107.0


def test_adf_on_consecutive_weeks_ignores_gaps():
    e = np.random.default_rng(3).normal(size=len(WEEKS))
    assert abs(rp.adf_t_consecutive(WEEKS, e) - rp.adf_t(e)) < 1e-9
    gapped = [w for i, w in enumerate(WEEKS) if not 100 <= i < 130]
    assert rp.adf_t_consecutive(gapped, np.r_[e[:100], e[130:]]) < -5


def test_spr_held_removes_the_effect_of_the_draw():
    raw = {"spr": {w: 400_000.0 if w < WEEKS[200] else 260_000.0 for w in WEEKS}}
    brent = {w: math.exp(10 - 0.5 * math.log(raw["spr"][w])) for w in WEEKS}
    m = {"weeks": WEEKS, "names": ["spr"], "beta": np.array([10.0, -0.5]), "fit": np.array([math.log(brent[w]) for w in WEEKS])}
    held = rp.spr_held(m, raw, WEEKS[-1], WEEKS[200])
    assert held["spr_mb"] == 400.0 and held["fair"] == round(brent[WEEKS[0]], 2) and held["week"] == WEEKS[199].isoformat()
