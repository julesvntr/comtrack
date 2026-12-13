import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analysis"))
import weekly_brief as wb

W = date(2026, 11, 30)


def test_week_prices_uses_last_common_close():
    prices = [(date(2026, 11, 27), 99.91, 83.44), (date(2026, 12, 3), 99.52, 84.71),
              (date(2026, 12, 4), 96.89, 85.15), (date(2026, 12, 5), 97.0, None)]
    px = wb.week_prices(prices, W)
    assert px["date"] == "2026-12-04" and px["brent"] == 96.89
    assert px["brent_chg"] == -3.02 and px["spread"] == 11.74 and px["spread_prev"] == 16.47
    assert wb.week_prices(prices, W + timedelta(weeks=1)) is None    # no close in that week


def test_week_eia_changes_in_million_barrels():
    fri = W + timedelta(days=4)
    eia = {"us_crude_stocks": {fri: 424555.0, fri - timedelta(weeks=1): 422194.0, fri - timedelta(weeks=52): 425691.0},
           "us_spr": {fri: 267072.0, fri - timedelta(weeks=1): 270458.0}}
    e = wb.week_eia(eia, W)
    assert e["stocks"] == {"level_mb": 424.6, "chg_mb": 2.4, "yoy_mb": -1.1}
    assert e["spr"]["chg_mb"] == -3.4 and e["spr"]["yoy_mb"] is None
    assert "built 2.4 mb" in wb.stocks_bullet(e) and "released 3.4 mb" in wb.stocks_bullet(e)


def test_csi_bullet_wording():
    c = {"value": 41.0, "chg_1w": -4.1, "regime": "severe", "percentile": 96, "top": ["hormuz"], "top_share": 76}
    t = wb.csi_bullet(c)
    assert t.startswith("The Chokepoint Stress Index fell 4.1 points to 41.0 (severe)")
    assert "Hormuz accounts for 76%" in t
    c.update(chg_1w=0.2, percentile=20)
    assert "held at 41.0" in wb.csi_bullet(c) and "pre-2024 calm" in wb.csi_bullet(c)


def test_flow_bullet_rules():
    row = {"id": "hormuz", "transits": 3, "normal": 381, "vs_normal_pct": -99, "prev_vs_normal_pct": -99, "per_day": 0.4}
    assert "still shut" in wb.flow_bullet(row)
    row.update(vs_normal_pct=-60, prev_vs_normal_pct=-90, transits=150, per_day=21.4)
    assert "recovering" in wb.flow_bullet(row)


def test_radar_compares_same_track_with_prewar():
    radar = {"hormuz": [{"date": date(2026, 1, 10), "track": 57, "vessels": 100, "large": 40},
                        {"date": date(2026, 2, 10), "track": 57, "vessels": 120, "large": 40},
                        {"date": date(2026, 12, 2), "track": 57, "vessels": 77, "large": 30},
                        {"date": date(2026, 12, 3), "track": 9, "vessels": 50, "large": 30}]}
    r = wb.week_radar(radar, W)["hormuz"]
    assert r["passes"] == 2 and r["vs_prewar_pct"] == -30     # track 9 has no reference


def test_dark_new_only_the_week_the_month_completes():
    gfw = {"areas": {"hormuz": {"months": [{"month": "2026-09", "dark_share": 0.6, "unmatched": 1},
                                           {"month": "2026-10", "dark_share": 0.65, "unmatched": 1},
                                           {"month": "2026-11", "dark_share": 0.73, "unmatched": 2}]}}}
    assert wb.week_dark(gfw, W)["new"] is True and wb.week_dark(gfw, W)["month"] == "2026-11"
    assert wb.week_dark(gfw, W + timedelta(weeks=1))["new"] is False
    assert wb.week_dark(gfw, W - timedelta(weeks=1))["month"] == "2026-10"


def test_brief_on_repository_data_is_complete_and_deterministic():
    inp = wb.load_inputs()
    w = max(inp["csi"])
    a, b = wb.build_brief(inp, w), wb.build_brief(inp, w)
    a.pop("generated_at"), b.pop("generated_at")
    assert a == b
    assert 3 <= len(a["bullets"]) <= 5
    assert a["bullets"][0]["kind"] == "csi"
    assert all(x["text"].endswith(".") for x in a["bullets"])
    assert "—" not in " ".join(x["text"] for x in a["bullets"])


def test_rss_is_valid_xml(tmp_path):
    import xml.dom.minidom
    brief = {"week": "2026-11-30", "week_end": "2026-12-06", "published": "2026-12-07", "title": "A & B",
             "bullets": [{"kind": "csi", "text": "x < y."}]}
    doc = xml.dom.minidom.parseString(wb.rss([brief]))
    assert doc.getElementsByTagName("guid")[0].firstChild.data.endswith("/brief/2026-11-30.html")
