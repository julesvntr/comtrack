import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "analysis"))
sys.path.insert(0, str(ROOT / "collectors"))
import dark_traffic as dt  # noqa: E402
import gfw_sar  # noqa: E402


def row(**kw):
    base = {"chokepoint": "hormuz", "period_start": "2026-11-09", "period_end": "2026-11-15", "source": "Kpler",
            "metric": "oil_mbd", "value": "8.5", "prewar_value": "17", "prewar_basis": "", "scope": "",
            "reported_via": "", "note": ""}
    base.update(kw)
    return base


def series(start, days, value):
    s = date.fromisoformat(start)
    return {s + timedelta(days=i): value for i in range(days)}


def test_estimated_share():
    assert dt.estimated_share(row()) == (0.5, False)
    assert dt.estimated_share(row(metric="transit_share", value="0.16", prewar_value="1")) == (0.16, False)
    share, common = dt.estimated_share(row(prewar_value="", value="10.45"))
    assert common and abs(share - 0.5) < 1e-9


def test_assess_converts_to_portwatch_units():
    s = series("2026-11-01", 30, 1.0)          # 1 visible tanker a day
    e = dt.assess(row(), s, 40.0)               # pre-war baseline 40 a day, estimate = 50% of pre-war
    assert e["implied_per_day"] == 20.0
    assert e["visible_per_day"] == 1.0
    assert e["dark_per_day"] == 19.0
    assert e["dark_share"] == 0.95


def test_assess_without_portwatch_days():
    e = dt.assess(row(period_start="2026-12-20", period_end="2026-12-26"), series("2026-11-01", 30, 1.0), 40.0)
    assert e["visible_per_day"] is None and e["dark_share"] is None and e["implied_per_day"] == 20.0


def test_other_ais_count_is_never_called_dark():
    e = dt.assess(row(metric="ais_tanker_transits_per_day", value="6", prewar_value="48"),
                  series("2026-11-01", 30, 1.0), 40.0)
    assert e["kind"] == "other AIS count" and e["implied_per_day"] == 5.0 and e["dark_share"] is None


def test_build_and_summary():
    pw = {"hormuz": {**series("2025-03-01", 364, 40.0), **series("2026-03-01", 300, 1.0)}}
    out = dt.build(pw, [row(), row(metric="tanker_transits_per_day", value="9", prewar_value="50")])
    h = out["chokepoints"]["hormuz"]
    assert h["baseline_per_day"] == 40.0
    s = h["summary"]
    assert s["implied_min"] == 7.2 and s["implied_max"] == 20.0
    assert s["latest"]["transit estimate"]["value"] == 9
    assert out["chokepoints"]["bab_el_mandeb"]["summary"] is None


def test_gfw_polygon_and_totals():
    g = gfw_sar.polygon([[25.6, 55.6], [27.0, 57.2]])
    assert g["coordinates"][0][0] == [55.6, 25.6] and g["coordinates"][0][2] == [57.2, 27.0]
    report = {"entries": [{"public-global-sar-presence:v3.0": [
        {"date": "2026-10", "detections": 3, "lat": 26, "lon": 56},
        {"date": "2026-10", "detections": 2, "lat": 26.5, "lon": 56.5},
        {"date": "2026-11", "detections": 1, "lat": 26, "lon": 56}]}]}
    assert gfw_sar.monthly_totals(report) == {"2026-10": 5.0, "2026-11": 1.0}
    rows = gfw_sar.combine({"2026-10": 5.0}, {"2026-10": 15.0, "2026-11": 4.0})
    assert rows[0] == {"month": "2026-10", "matched": 5, "unmatched": 15, "dark_share": 0.75}
    assert rows[1]["dark_share"] == 1.0


def test_gfw_skips_without_token(monkeypatch):
    monkeypatch.delenv("GFW_API_TOKEN", raising=False)
    called = []
    gfw_sar.main(fetch=lambda *a: called.append(a))
    assert not called


def test_gfw_year_chunks():
    assert gfw_sar.year_chunks("2025-01-01", "2026-12-13") == [("2025-01-01", "2026-01-01"), ("2026-01-01", "2026-12-13")]
    assert gfw_sar.year_chunks("2026-03-01", "2026-03-01") == []


def test_sar_summary():
    from datetime import datetime, timezone
    months = [{"month": f"2025-{m:02d}", "matched": 50, "unmatched": 50} for m in range(3, 13)]
    months += [{"month": "2026-01", "matched": 50, "unmatched": 50}, {"month": "2026-02", "matched": 50, "unmatched": 50}]
    months += [{"month": f"2026-{m:02d}", "matched": 25, "unmatched": 75} for m in range(9, 13)]
    sar = {"areas": {"hormuz": {"months": months}}}
    s = dt.sar_summary(sar, datetime(2026, 12, 13, tzinfo=timezone.utc))["hormuz"]
    assert s["baseline_dark_share"] == 0.5 and s["baseline_months"] == 12
    assert s["recent_months"] == ["2026-09", "2026-10", "2026-11"]   # December is incomplete
    assert s["recent_dark_share"] == 0.75 and s["recent_unmatched_per_month"] == 75
