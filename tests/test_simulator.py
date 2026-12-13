import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

import simulator as sim

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "docs" / "data" / "simulator_config.json").read_text())
JS = ROOT / "docs" / "assets" / "simulator-model.js"


def scenario(cp="hormuz", **kw):
    sc = sim.defaults(CFG, cp, "1H25", 80.0)
    sc.update(kw)
    return sc


def test_flows_add_up_for_every_chokepoint():
    for cp in CFG["chokepoints"]:
        for cut in (0.0, 0.3, 1.0):
            r = sim.simulate(scenario(cp, cut=cut, offsets_mbd=0.5))
            assert math.isclose(r["piped_mbd"] + r["rerouted_mbd"] + r["stranded_mbd"], r["affected_mbd"])
            assert math.isclose(r["net_loss_mbd"] + r["offset_mbd"], r["stranded_mbd"])
            assert min(r["piped_mbd"], r["rerouted_mbd"], r["stranded_mbd"], r["net_loss_mbd"]) >= 0


def test_hormuz_has_no_sea_route_so_only_pipelines_soften_a_closure():
    r = sim.simulate(scenario("hormuz"))
    assert r["rerouted_mbd"] == 0 and r["extra_days_round_trip"] == 0
    assert math.isclose(r["stranded_mbd"], 20.9 - 4.7)
    # Brent moves more in an inelastic market.
    b = r["brent_delta"]
    assert b["inelastic"] > b["central"] > b["elastic"] > 0


def test_red_sea_closure_is_rerouted_not_lost():
    r = sim.simulate(scenario("bab_el_mandeb", flow_mbd=9.3))
    assert r["net_loss_mbd"] == 0 and r["brent_delta"]["central"] == 0
    # About 15 extra days each way at 13 knots, as EIA states for the Cape route.
    assert 14 < r["extra_days_one_way"] < 16.5
    assert r["vlcc_equivalent"] > 50 and 0 < r["fleet_share"] < 0.1


def test_brent_formula_matches_the_elasticity_rule():
    sc = scenario("bosporus", eps={"x": 0.2}, brent0=100.0, world_mbd=100.0)
    r = sim.simulate(sc)
    # 3.7 mb/d of 100 lost, elasticity sum 0.2: +18.5 % on 100 USD.
    assert math.isclose(r["brent_delta"]["x"], 100 * 0.037 / 0.2)


def test_offsets_are_capped_by_the_stranded_flow_and_by_the_stock_pool():
    r = sim.simulate(scenario("bosporus", offsets_mbd=10))
    assert math.isclose(r["offset_mbd"], 3.7) and r["net_loss_mbd"] == 0
    long = sim.simulate(scenario("hormuz", offsets_mbd=10, weeks=52))
    assert math.isclose(long["offset_mbd"], 1.2e9 / (364 * 1e6))


def test_no_cut_means_no_effect():
    r = sim.simulate(scenario("malacca", cut=0))
    assert r["affected_mbd"] == 0 and r["freight_cost_usd"] == 0 and r["stock_cover_days"] is None


def test_config_is_complete_and_sourced():
    names = sim.chokepoint_names()
    assert set(CFG["chokepoints"]) == set(names)
    for cp, c in CFG["chokepoints"].items():
        assert set(c["flow_mbd"]) == set(CFG["baselines"]), cp
        assert 0 <= c["reroute_share"] <= 1 and c["bypass_mbd"] >= 0
        assert c["bypass_note"] and c["reroute_note"]
        # A chokepoint with a sea route needs lanes to measure the detour.
        assert (c["reroute_share"] > 0) == bool(CFG["lanes"].get(cp)), cp
    for p in CFG["elasticities"]["presets"]:
        assert p["supply"] > 0 > p["demand"] and p["source"]


def test_portwatch_baselines_and_episodes(tmp_path):
    pw = tmp_path / "pw.csv"
    pw.write_text("date,chokepoint,n_tanker,capacity_tanker,n_total\n"
                  "2023-03-01,hormuz,50,0,0\n2023-03-02,hormuz,60,0,0\n2025-02-01,hormuz,40,0,0\n2026-12-01,hormuz,1,0,0\n")
    b = sim.portwatch_baselines(CFG, pw)
    assert b["hormuz"]["2023"] == 55 and b["hormuz"]["1H25"] == 40 and b["hormuz"]["recent_to"] == "2026-12-01"
    closes = [("2026-01-15", 70.0), ("2026-05-15", 110.0), ("2023-10-15", 90.0), ("2024-02-01", 85.0)]
    eps = {e["id"]: e for e in sim.episodes(CFG, closes)}
    assert eps["hormuz"]["observed"]["brent_change"] == 40.0
    assert eps["hormuz"]["model"]["net_loss_mbd"] > 0 and eps["redsea"]["model"]["net_loss_mbd"] == 0


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_javascript_model_gives_the_same_numbers():
    cases = [scenario(cp, cut=cut, weeks=w, offsets_mbd=off)
             for cp in CFG["chokepoints"] for cut, w, off in ((1.0, 8, 0.0), (0.4, 3, 1.0), (0.75, 52, 2.5))]
    script = f"const m = require({json.dumps(str(JS))}); console.log(JSON.stringify({json.dumps(cases)}.map(m.simulate)));"
    js = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    for sc, out in zip(cases, js):
        py = sim.simulate(sc)
        assert set(py) == set(out)
        for k, v in py.items():
            if isinstance(v, dict):
                for kk in v:
                    assert math.isclose(v[kk], out[k][kk], rel_tol=1e-9, abs_tol=1e-9), (sc["chokepoint"], k, kk)
            elif v is None:
                assert out[k] is None
            else:
                assert math.isclose(v, out[k], rel_tol=1e-9, abs_tol=1e-9), (sc["chokepoint"], k)


def test_crude_exposure_sums_routed_flows_by_country():
    js = {"years": [2023, 2024], "source": {"trade": "BACI"}, "countries": {"SAU": {"name": "Saudi Arabia"}},
          "routes": [{"via": ["hormuz", "malacca"]}, {"via": ["hormuz"]}, {"via": []}],
          "flows": {"2024": [["SAU", "CHN", 300, 0, [[0, 200], [2, 100]]], ["IRQ", "IND", 100, 0, [[1, 100]]]]}}
    e = sim.exposure(js)
    h = e["by_chokepoint"]["hormuz"]
    assert e["year"] == 2024 and h["total_kbd"] == 300
    assert h["importers"][0] == {"iso": "CHN", "name": "CHN", "kbd": 200, "share": 0.667}
    assert h["exporters"][0]["name"] == "Saudi Arabia"
    assert e["by_chokepoint"]["malacca"]["total_kbd"] == 200
    assert sim.exposure(None) is None


def test_scenarios_and_lane_paths_are_consistent():
    for x in CFG["scenarios"]:
        assert x["chokepoint"] in CFG["chokepoints"] and x["baseline"] in CFG["baselines"], x["id"]
        assert 0 < x["cut"] <= 1 and 1 <= x["weeks"] <= 52 and x["note"]
    for cp, lanes in CFG["lanes"].items():
        for lane in lanes:
            for key in ("usual_path", "detour_path"):
                path = lane[key]
                assert len(path) >= 2, (cp, key)
                # Unwrapped longitudes: no jump across the map between consecutive points.
                assert all(abs(a[1] - b[1]) < 60 for a, b in zip(path, path[1:])), (cp, key)
