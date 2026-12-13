"""End-to-end check: every analysis rebuilds from the data committed in docs/data, offline.

Guards against a renamed key or column in one script breaking the next one in the weekly run.
"""
import json

import backtest
import dark_traffic
import hormuz_brent
import risk_premium
import stress_index
from series import DATA, chokepoint_names

IDS = set(chokepoint_names())


def test_hormuz_brent_builds():
    out = hormuz_brent.build()
    assert set(out["regimes"]) == {"before", "crisis"}
    assert set(out["cross_corr_others"]) == IDS
    assert out["regimes"]["before"]["hormuz_mean"] > out["regimes"]["crisis"]["hormuz_mean"]


def test_stress_index_builds():
    cfg = stress_index.load_config()
    assert set(cfg["weights_mbd"]) | {cfg["diversion_route"]} <= IDS
    out = stress_index.build(stress_index.load_transits(), stress_index.load_incidents(cfg), stress_index.load_brent(), cfg)
    assert 0 <= out["latest"]["csi"] <= 100
    assert {c["id"] for c in out["latest"]["chokepoints"]} <= IDS
    assert out["coverage"]["incidents_first_week"] is not None


def test_risk_premium_builds():
    out = risk_premium.build()
    assert out["model"]["n_calib"] > 100
    assert out["gdelt"]["n"] > 100  # incident history since 2019
    assert out["summary"]["fair"] > 0


def test_dark_traffic_builds():
    out = dark_traffic.build(dark_traffic.load_portwatch(), dark_traffic.load_estimates())
    assert set(out["chokepoints"]) <= IDS
    assert out["chokepoints"]["hormuz"]["estimates"]


def test_backtest_inputs_load():
    prices = backtest.load_prices()
    assert len(prices["brent"][0]) > 1000
    assert backtest.load_csi()


def test_data_files_use_known_chokepoint_ids():
    for name in ("ais_latest.json", "gdelt.json"):
        js = json.loads((DATA / name).read_text(encoding="utf-8"))
        assert {c["id"] for c in js["chokepoints"]} <= IDS, name
    cfg = json.loads((DATA / "gdelt_config.json").read_text(encoding="utf-8"))
    assert set(cfg["radius_km"]) <= IDS
    assert set(cfg["url_tags"]) | set(cfg["cameo_categories"].values()) <= set(cfg["severity"]) | {"news"}


def test_csv_files_use_known_chokepoint_ids():
    import csv
    for name in ("portwatch.csv", "history.csv", "gdelt_history.csv", "gdelt_daily_history.csv", "sar_history.csv"):
        with (DATA / name).open(newline="", encoding="utf-8") as f:
            assert {r["chokepoint"] for r in csv.DictReader(f)} <= IDS, name


def test_refined_margins_builds():
    import refined_margins
    out = refined_margins.build()
    assert out["snapshot"]["diesel_nyh"]["last"] is not None
    assert out["model"] and out["model"]["n_calib"] > 60
    assert {"distillate", "gasoline", "jet"} <= set(out["stocks"])
