import json
from types import SimpleNamespace

import crude_flows as cf
from series import DATA, chokepoint_names

IDS = set(chokepoint_names())

# Toy geography: A exports from a Gulf terminal; B and C import; D and E are neighbours sharing one port.
GEO = {
    "countries": {
        "A": {"pt": [25, 50], "terminals": [{"name": "Gulf", "at": [26, 50]}]},
        "B": {"pt": [50, 5], "terminals": [{"name": "North", "at": [52, 4]}]},
        "C": {"pt": [30, 120], "terminals": [{"name": "East", "at": [30, 122]}]},
        "D": {"pt": [47, 19], "terminals": [{"name": "Port", "at": [45, 14]}]},
        "E": {"pt": [48, 17], "terminals": [{"name": "Port", "at": [45, 14]}]},
        "F": {"pt": [41, 64], "terminals": []},
    },
    "pipelines": [{"name": "Line", "from": "A", "to": "C", "share": 0.25, "pts": [[25, 50], [30, 120]]}],
    "pairs": {},
    "passage_shares": {"suez_through": 0.5, "panama": 0.1},
}


def fake_sea(o, d, units, append_orig_dest, return_passages, restrictions):
    """Gulf to North goes through Hormuz, Bab el-Mandeb and Suez, or around the Cape when the Red Sea is avoided."""
    if o == d:
        return SimpleNamespace(properties={"length": 0.0, "traversed_passages": []}, geometry={"coordinates": [o]})
    if d == [4, 52]:
        if "babalmandab" in restrictions:
            coords, via, nm = [o, [57, 26], [20, -35], d], ["ormuz"], 11000
        else:
            coords, via, nm = [o, [57, 26], [43, 12.6], [32.5, 30], d], ["ormuz", "babalmandab", "suez"], 6500
    else:
        coords, via, nm = [o, [57, 26], [103.9, 1.3], d], ["ormuz", "malacca"], 5800
    return SimpleNamespace(properties={"length": nm, "traversed_passages": via}, geometry={"coordinates": coords})


def test_red_sea_share_and_routing():
    router = cf.Router(sea=fake_sea)
    out = cf.build({2024: [("A", "B", 100.0, 1.0), ("A", "C", 200.0, 2.0), ("D", "E", 10.0, 0.1), ("A", "F", 5.0, 0.1)]},
                   GEO, router, red_sea={2024: 0.5})
    cps = out["chokepoints"][2024]
    # A>B: 0.5 (normal Red Sea use) x 0.5 (2024 Red Sea share) = 25 kb/d via Suez, the rest around the Cape
    assert cps["suez"] == 25 and cps["bab_el_mandeb"] == 25 and cps["cape_good_hope"] == 75
    # A>C: a quarter by pipeline, the rest through Hormuz and Malacca
    assert cps["malacca"] == 150 and cps["hormuz"] == 100 + 150
    t = out["totals"][2024]
    assert t["traded_kbd"] == 315 and t["drawn_kbd"] == 315
    assert t["pipeline_kbd"] == 50 + 10 + 5   # pipeline, shared port (overland) and landlocked partner
    kinds = {r["kind"] for r in out["routes"]}
    assert kinds == {"sea", "pipe", "land"}
    for r in out["routes"]:
        assert r["chains"] and all(0 <= c < len(out["chains"]) for c in r["chains"])


def test_build_chains_merges_shared_lanes():
    routes = {0: [[0, 0], [1, 0], [2, 0], [3, 0]], 1: [[0, 1], [1, 0], [2, 0], [3, 1]]}
    chains, members = cf.build_chains(routes)
    shared = [c for c in members[0] if c in members[1]]
    assert len(shared) == 1 and len(chains[shared[0]]) == 2   # the common segment (1,0)-(2,0) is one chain
    assert len(chains) == 5


def test_load_trade_fixes_unit_errors(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("year,exporter,importer,value_kusd,tonnes\n"
                 "2023,SAU,CHN,600000,1000000\n2023,ARE,CHN,600000,1000000\n2023,ARE,THA,600,10000000\n"
                 "2023,X490,SAU,600,\n2023,CHN,CHN,5,5\n")
    trade, imputed = cf.load_trade(p)
    flows = {(e, i): k for e, i, k, v in trade[2023]}
    assert ("CHN", "CHN") not in flows and ("TWN", "SAU") in flows
    assert abs(flows[("SAU", "CHN")] - 1_000_000 * 7.33 / 365 / 1000) < 1e-9
    assert abs(flows[("ARE", "THA")] - flows[("SAU", "CHN")] / 1000) < 1e-9   # 60 USD/t is a unit error
    assert imputed[2023] == 2


def test_load_trade_keeps_a_quantity_with_an_undervalued_price(tmp_path):
    # Malaysia to China is booked at about 0.4 of the median price: the value is off, not the quantity.
    p = tmp_path / "t.csv"
    p.write_text("year,exporter,importer,value_kusd,tonnes\n"
                 "2024,SAU,CHN,600000,1000000\n2024,ARE,CHN,600000,1000000\n2024,MYS,CHN,2340000,10000000\n")
    trade, imputed = cf.load_trade(p)
    flows = {(e, i): k for e, i, k, v in trade[2024]}
    assert abs(flows[("MYS", "CHN")] - 10_000_000 * 7.33 / 366 / 1000) < 1e-9
    assert not imputed.get(2024)


def test_red_sea_share_from_portwatch(tmp_path):
    p = tmp_path / "pw.csv"
    lines = ["date,chokepoint,n_tanker"] + [f"{y}-06-01,bab_el_mandeb,{n}" for y, n in ((2019, 20), (2022, 20), (2024, 8))]
    p.write_text("\n".join(lines) + "\n")
    assert cf.red_sea_share(p) == {2019: 1.0, 2022: 1.0, 2024: 0.4}


def test_committed_output_is_consistent():
    out = json.loads((DATA / "crude_flows.json").read_text(encoding="utf-8"))
    geo = json.loads((DATA / "crude_terminals.json").read_text(encoding="utf-8"))
    assert out["years"][0] == 2019
    for y in map(str, out["years"]):
        t = out["totals"][y]
        assert t["drawn_kbd"] >= 0.98 * t["traded_kbd"], y
        assert set(out["chokepoints"][y]) <= IDS
        for e, i, kbd, _musd, refs in out["flows"][y]:
            assert e in out["countries"] and i in out["countries"]
            assert abs(sum(v for _, v in refs) - kbd) < 0.05 * kbd + 0.1
    assert set(geo["benchmark"]["crude_mbd"]) <= IDS
    for r in out["check"]["rows"]:   # calibration year stays within 25 percent of EIA, Panama excepted (tiny)
        if r["eia_kbd"] >= 1000:
            assert abs(r["model_kbd"] / r["eia_kbd"] - 1) < 0.25, r


def test_monthly_layer_and_panel(tmp_path):
    p = tmp_path / "m.csv"
    p.write_text("period,importer,exporter,kg,value_usd\n"
                 + "".join(f"2025-0{m},B,A,{31_000_000_000},{18_600_000_000}\n" for m in (1, 2))
                 + "2025-01,C,A,1000000000,600000000\n"
                 + "".join(f"2025-0{m},X{k},A,1000,600\n" for m in (1, 2) for k in range(20)))
    monthly = cf.load_monthly(p)
    kbd = {(e, i): k for e, i, k, _ in monthly["2025-01"]}
    assert abs(kbd[("A", "B")] - 31_000_000 * 7.33 / 31 / 1000) < 1e-6
    trade = {2024: [("A", "B", 300.0, 0), ("A", "C", 200.0, 0)]}
    cov = cf.coverage(monthly, trade, 2024)
    assert cov["2025-01"]["share"] == 1.0 and cov["2025-02"]["share"] == 0.6 and cov["2025-02"]["missing"] == [["C", 200]]
    out = cf.build(trade, GEO, cf.Router(sea=fake_sea), {}, None, monthly, {"2025-01": 1.0, "2025-02": 1.0})
    panel = out["monthly"]["panel"]
    assert panel["reporters"][:1] == ["B"] and "C" not in panel["reporters"]   # C misses February
    assert panel["chokepoints"]["2025-01"]["hormuz"] == round(kbd[("A", "B")])


def test_apply_us_replaces_us_flows_with_eia():
    us = {f"2019-{m:02d}": {"CAN": 3800.0} for m in range(1, 13)}
    us["2025-01"] = {"CAN": 4000.0, "MEX": 400.0}
    trade = {2019: [("CAN", "USA", 2800.0, 50000.0), ("A", "B", 10.0, 1.0)], 2020: [("CAN", "USA", 3600.0, 1.0)]}
    monthly = {"2025-01": [("CAN", "USA", 3000.0, 4.0), ("A", "B", 1.0, 0.1)]}
    done = cf.apply_us(trade, monthly, us)
    assert done == ["2019", "2025-01"]
    assert ("A", "B", 10.0, 1.0) in trade[2019] and abs(dict(((e, i), k) for e, i, k, _ in trade[2019])[("CAN", "USA")] - 3800) < 1e-9
    assert trade[2020] == [("CAN", "USA", 3600.0, 1.0)]   # no EIA months for 2020 in this test: unchanged
    assert sorted(monthly["2025-01"]) == [("A", "B", 1.0, 0.1), ("CAN", "USA", 4000.0, 4.0), ("MEX", "USA", 400.0, 0.0)]


def test_sea_lanes_match_the_flow_map():
    out = json.loads((DATA / "crude_flows.json").read_text(encoding="utf-8"))
    doc = json.loads((DATA / "sea_lanes.json").read_text(encoding="utf-8"))
    assert doc == cf.sea_lanes(out)
    assert doc["year"] == max(int(y) for y in out["years"])
    assert all(0 <= h <= v and v >= doc["min_kbd"] and len(pts) > 1 for v, h, pts in doc["lanes"])
    # The widest stretch that crosses Hormuz carries at most what the model sends through the strait.
    assert max(h for _, h, _ in doc["lanes"]) <= out["chokepoints"][str(doc["year"])]["hormuz"] + 1
