import json
from datetime import date, timedelta

import stress_index as si

CFG = si.load_config()
W0 = date(2019, 1, 7)


def weeks(vals):
    return {W0 + timedelta(weeks=i): v for i, v in enumerate(vals)}


def test_config_weights_and_episodes():
    assert set(CFG["weights_mbd"]) == {"malacca", "hormuz", "bab_el_mandeb", "suez", "bosporus", "panama"}
    assert abs(CFG["flow_weight"] + CFG["incident_weight"] - 1) < 1e-3
    for e in CFG["episodes"]:
        assert e["start"] < e["end"] and set(e["chokepoints"]) <= set(CFG["weights_mbd"])


def test_flow_gap_baseline_freezes_during_disruption():
    vals = [100] * 30 + [10] * 60          # a closure that lasts more than a year
    g = si.flow_gaps(weeks(vals), CFG)
    last = g[max(g)]
    assert last[2] == 100                  # baseline still the pre-closure normal
    assert abs(last[0] - 0.9) < 1e-9       # still 90 % below normal


def test_flow_gap_adapts_to_gradual_change():
    vals = [100 + i for i in range(120)]   # slow growth stays within the calm band: baseline follows
    g = si.flow_gaps(weeks(vals), CFG)
    assert abs(g[max(g)][0]) < 0.3


def test_no_look_ahead():
    vals = [100] * 40 + [50] * 10
    full = si.flow_gaps(weeks(vals), CFG)
    cut = si.flow_gaps(weeks(vals[:45]), CFG)
    assert all(full[w] == cut[w] for w in cut)


def test_incident_pressure_scale():
    vals = [2] * 20 + [0, 30, 300]
    ip = si.incident_pressure(weeks(vals), CFG)
    ks = sorted(ip)
    assert ip[ks[-3]][0] == 0.0            # quiet week: no pressure
    assert 0.5 < ip[ks[-2]][0] <= 1.0      # 30 points against a floor of 3
    assert ip[ks[-1]][0] == 1.0            # capped


def test_aggregate_weighted_and_renormalised():
    w = W0
    scores = {cp: {w: {"S": 0.0}} for cp in CFG["weights_mbd"]}
    scores["hormuz"][w]["S"] = 100.0
    total = sum(CFG["weights_mbd"].values())
    assert abs(si.aggregate(scores, CFG)[w] - 100 * 21.8 / total) < 1e-9
    del scores["panama"]                   # missing small chokepoint: weights renormalised
    assert abs(si.aggregate(scores, CFG)[w] - 100 * 21.8 / (total - 2.2)) < 1e-9


def test_build_on_repository_data():
    out = si.build(si.load_transits(), si.load_incidents(CFG), si.load_brent(), CFG)
    assert out["series"] and out["latest"]["csi"] is not None
    assert 0 <= out["latest"]["csi"] <= 100
    hz = next(e for e in out["episodes"] if e["id"] == "hormuz2026")
    assert hz["chokepoints_detail"]["hormuz"]["peak_S"] > 50   # the closure must register


def test_weekly_history_matches_the_published_index():
    """The home page ledger and the stress index page show the same tankers and the same normals."""
    doc = json.loads((si.DATA / "transits_weekly.json").read_text(encoding="utf-8"))
    latest = json.loads((si.DATA / "stress_index.json").read_text(encoding="utf-8"))["latest"]
    assert doc == si.weekly_history(si.load_transits(), CFG)
    assert doc["weeks"][-1] == latest["week"]
    for c in latest["chokepoints"]:
        s = doc["chokepoints"][c["id"]]
        assert (s["transits"][-1], s["normal"][-1]) == (c["transits"], c["normal"]), c["id"]
    cape = doc["chokepoints"]["cape_good_hope"]
    assert abs(100 * (cape["transits"][-1] / cape["normal"][-1] - 1) - latest["cape_diversion_pct"]) < 0.1
    assert all(len(s[k]) == len(doc["weeks"]) for s in doc["chokepoints"].values() for k in ("transits", "normal"))


def test_episodes_name_the_weeks_without_incident_data():
    out = si.build(si.load_transits(), si.load_incidents(si.load_config()), si.load_brent(), si.load_config())
    blind = {e["id"]: e["weeks_without_incident_data"] for e in out["episodes"] if e["covered"]}
    assert blind["war12"] == ["2025-06-16", "2025-06-23"]     # GDELT has no daily file from 14 June to 1 July 2025
    assert blind["hormuz2026"] == []
