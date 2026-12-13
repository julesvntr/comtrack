import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analysis"))
import hormuz_brent as hb  # noqa: E402


def test_week_end_vendredi():
    assert hb.week_end(date(2026, 3, 1)) == date(2026, 3, 6)   # dimanche -> vendredi suivant
    assert hb.week_end(date(2026, 3, 6)) == date(2026, 3, 6)   # vendredi -> lui-même


def test_pearson():
    assert abs(hb.pearson([1, 2, 3, 4], [2, 4, 6, 8]) - 1) < 1e-12
    assert abs(hb.pearson([1, 2, 3, 4], [8, 6, 4, 2]) + 1) < 1e-12
    assert hb.pearson([1, 1, 1], [1, 2, 3]) is None


def test_cross_corr_retrouve_le_decalage():
    # le prix réagit deux semaines après les passages : pic de corrélation au décalage +2
    weeks = [date(2020, 1, 3) + timedelta(weeks=i) for i in range(80)]
    shocks = [((i * 7919) % 13) - 6 for i in range(80)]
    flows = {w: 50 + s for w, s in zip(weeks, shocks)}
    price, level = {}, 70.0
    for i, w in enumerate(weeks):
        if i >= 2:
            level *= 1 - 0.01 * (shocks[i - 2] - shocks[i - 3] if i >= 3 else 0)
        price[w] = level
    res, band = hb.cross_corr(weeks, flows, price, 4)
    best = max(res, key=lambda r: abs(r["r"] or 0))
    assert best["lag"] == 2 and best["r"] < -0.9 and band > 0


def test_pct_et_window():
    s = {date(2026, 1, 2) + timedelta(weeks=i): float(i) for i in range(10)}
    c = date(2026, 1, 2) + timedelta(weeks=5)
    assert hb.window_mean(s, c, True, 2) == 3.5
    assert hb.window_mean(s, c, False, 2) == 6.5
    assert hb.pct(50, 75) == 50
