"""Chokepoint closure simulator: an order-of-magnitude model, not a forecast.

A chokepoint closes for some weeks, or its traffic falls by some share. The model follows the
barrels that stop crossing:

    affected   = baseline flow (EIA) x cut
    piped      = min(affected, spare pipeline capacity around the chokepoint)
    rerouted   = (affected - piped) x share that has another sea route
    stranded   = what is left: barrels that cannot reach the market
    net loss   = stranded - offsets (emergency stocks, spare capacity outside the area)

Rerouted barrels sail further: extra sea days come from the representative lanes in
simulator_config.json (MARNET network distances), and tie up tankers (barrels on water, VLCC
equivalents, share of the world oil tanker fleet) at a cost per barrel. The net loss moves Brent
through short-run supply and demand elasticities from the literature:

    delta Brent / Brent = (net loss / world supply) / (supply elasticity - demand elasticity)

The page docs/simulator.html runs the same formulas in docs/assets/simulator-model.js (a test
checks that both give the same numbers). This script writes docs/data/simulator.json: the config,
the PortWatch tanker counts that go with each baseline, the latest Brent close, and the model run
on two observed episodes (Red Sea 2024, Hormuz 2026) as a check.
"""
import csv
import json
from datetime import UTC, datetime
from statistics import mean

from series import DATA, chokepoint_names

CONFIG = DATA / "simulator_config.json"
OUT = DATA / "simulator.json"


def eps_sums(cfg):
    """{preset id: supply elasticity + |demand elasticity|}."""
    return {p["id"]: round(p["supply"] - p["demand"], 4) for p in cfg["elasticities"]["presets"]}


def extra_nm(cfg, cp):
    lanes = cfg.get("lanes", {}).get(cp, [])
    return round(mean(lane["extra_nm"] for lane in lanes)) if lanes else 0


def defaults(cfg, cp, baseline="1H25", brent0=80.0):
    """Default scenario for a chokepoint: full closure for 8 weeks, sourced parameters."""
    c, s = cfg["chokepoints"][cp], cfg["shipping"]
    return {
        "chokepoint": cp,
        "flow_mbd": c["flow_mbd"][baseline],
        "world_mbd": cfg["world"]["supply_mbd"][baseline],
        "cut": 1.0,
        "weeks": 8,
        "bypass_mbd": c["bypass_mbd"],
        "reroute_share": c["reroute_share"],
        "extra_nm": extra_nm(cfg, cp),
        "speed_kn": s["speed_kn"]["value"],
        "day_cost_usd": s["day_cost_usd"]["value"],
        "cargo_bbl": s["cargo_bbl"]["value"],
        "bbl_per_tonne": s["bbl_per_tonne"]["value"],
        "fleet_dwt": s["tanker_fleet_dwt"]["value"],
        "stocks_bbl": cfg["stocks"]["iea_public_bbl"]["value"],
        "offsets_mbd": 0.0,
        "brent0": brent0,
        "eps": eps_sums(cfg),
    }


def simulate(sc):
    """Run one scenario (a dict shaped like defaults()); returns flows, shipping, stocks and Brent."""
    days = 7 * sc["weeks"]
    affected = sc["flow_mbd"] * sc["cut"]
    piped = min(affected, max(sc["bypass_mbd"], 0))
    seaborne = affected - piped
    rerouted = seaborne * sc["reroute_share"]
    stranded = seaborne - rerouted
    # Offsets cannot exceed the stranded flow, nor empty the public emergency stocks before the end.
    stock_cap = sc["stocks_bbl"] / (days * 1e6) if days else 0
    offset = min(max(sc["offsets_mbd"], 0), stranded, stock_cap)
    net_loss = stranded - offset

    extra_days_rt = 2 * sc["extra_nm"] / (sc["speed_kn"] * 24) if sc["speed_kn"] else 0
    on_water_bbl = rerouted * 1e6 * extra_days_rt
    freight_usd_bbl = extra_days_rt * sc["day_cost_usd"] / sc["cargo_bbl"]

    share = net_loss / sc["world_mbd"]
    brent = {k: sc["brent0"] * share / e for k, e in sc["eps"].items()}
    return {
        "affected_mbd": affected,
        "piped_mbd": piped,
        "rerouted_mbd": rerouted,
        "stranded_mbd": stranded,
        "offset_mbd": offset,
        "net_loss_mbd": net_loss,
        "net_loss_share": share,
        "lost_bbl": net_loss * 1e6 * days,
        "extra_days_one_way": extra_days_rt / 2,
        "extra_days_round_trip": extra_days_rt,
        "on_water_bbl": on_water_bbl,
        "vlcc_equivalent": on_water_bbl / sc["cargo_bbl"],
        "fleet_share": on_water_bbl / sc["bbl_per_tonne"] / sc["fleet_dwt"],
        "freight_usd_bbl": freight_usd_bbl,
        "freight_cost_usd": rerouted * 1e6 * days * freight_usd_bbl,
        "stock_cover_days": sc["stocks_bbl"] / (stranded * 1e6) if stranded > 0 else None,
        "brent_delta": brent,
    }


def portwatch_baselines(cfg, path=None):
    """Mean visible tanker transits per day for each baseline window and the last 28 days."""
    path = path or DATA / "portwatch.csv"
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("n_tanker"):
                rows.append((r["date"], r["chokepoint"], float(r["n_tanker"])))
    if not rows:
        return {}
    last = max(d for d, _, _ in rows)
    windows = {k: tuple(b["portwatch"]) for k, b in cfg["baselines"].items()}
    out = {}
    for cp in cfg["chokepoints"]:
        vals = {k: [v for d, c, v in rows if c == cp and a <= d <= b] for k, (a, b) in windows.items()}
        recent = sorted((d, v) for d, c, v in rows if c == cp)[-28:]
        out[cp] = {k: round(mean(v), 1) if v else None for k, v in vals.items()}
        out[cp]["recent"] = round(mean(v for _, v in recent), 1) if recent else None
        out[cp]["recent_to"] = last
    return out


def brent_closes(path=None):
    path = path or DATA / "prices_daily.csv"
    with open(path, newline="", encoding="utf-8") as f:
        return [(r["date"], float(r["brent"])) for r in csv.DictReader(f) if r.get("brent")]


def window_mean(closes, a, b):
    v = [p for d, p in closes if a <= d <= b]
    return round(mean(v), 2) if v else None


def episodes(cfg, closes, premium=None):
    """Run the model on the observed episodes and set it beside what happened."""
    events = {e["id"]: e for e in (premium or {}).get("events", [])}
    out = []
    for ep in cfg["episodes"]:
        cp, base = ep["chokepoint"], ep["baseline"]
        p0, p1 = window_mean(closes, *ep["p0_window"]), window_mean(closes, *ep["after_window"])
        sc = defaults(cfg, cp, base, p0 or 80.0)
        sc["cut"] = round(1 - ep["flow_after_mbd"] / sc["flow_mbd"], 4)
        r = simulate(sc)
        ev = events.get(ep.get("premium_event"), {})
        out.append({
            "id": ep["id"], "label": ep["label"], "chokepoint": cp, "baseline": base,
            "flow_before_mbd": sc["flow_mbd"], "flow_after_mbd": ep["flow_after_mbd"], "cut": sc["cut"],
            "flow_after_source": ep["flow_after_source"],
            "model": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items() if k != "brent_delta"}
            | {"brent_delta": {k: round(v, 1) for k, v in r["brent_delta"].items()}},
            "observed": {
                "brent_before": p0, "brent_after": p1,
                "brent_change": round(p1 - p0, 2) if p0 and p1 else None,
                "windows": [ep["p0_window"], ep["after_window"]],
                "shut_in_mbd": ep.get("observed_shut_in_mbd"),
                "shut_in_source": ep.get("observed_shut_in_source"),
                "premium_peak_usd": ev.get("peak_usd"),
                "note": ep.get("observed_note"),
            },
        })
    return out


def fair_value(premium):
    """Default starting price: the fundamentals fair value of the risk premium model, i.e. Brent
    without the geopolitical premium. Starting from the market price would count the Hormuz
    closure twice while it is under way."""
    summary = (premium or {}).get("summary") or {}
    if summary.get("fair") is None:
        return None
    held = summary.get("spr_held") or {}
    # The SPR was drawn because of the closure: with the reserve held at its earlier level the price contains neither
    # the crisis premium nor the effect of that draw.
    return {"usd": held.get("fair", summary["fair"]), "week": summary.get("latest_week"), "spr_held": bool(held),
            "source": "comtrack risk premium model (premium.html)"}


def exposure(flows_js, top=6):
    """Crude through each chokepoint by importer and by exporter, latest year of crude_flows.json."""
    if not flows_js or not flows_js.get("years"):
        return None
    year = str(max(flows_js["years"]))
    routes, names = flows_js["routes"], {**flows_js.get("countries", {}), "TWN": {"name": "Taiwan"}}
    acc = {}
    for exp, imp, _kbd, _value, split in flows_js["flows"].get(year, []):
        for idx, kbd in split:
            for cp in routes[idx].get("via", []):
                a = acc.setdefault(cp, {"importers": {}, "exporters": {}})
                a["importers"][imp] = a["importers"].get(imp, 0) + kbd
                a["exporters"][exp] = a["exporters"].get(exp, 0) + kbd
    out = {"year": int(year), "source": flows_js.get("source", {}).get("trade"), "by_chokepoint": {}}
    for cp, a in acc.items():
        total = sum(a["importers"].values())
        rank = lambda d, total=total: [{"iso": k, "name": (names.get(k) or {}).get("name") or k, "kbd": round(v), "share": round(v / total, 3)}
                          for k, v in sorted(d.items(), key=lambda kv: -kv[1])[:top]]
        out["by_chokepoint"][cp] = {"total_kbd": round(total), "importers": rank(a["importers"]), "exporters": rank(a["exporters"])}
    return out


def build(cfg, closes, baselines, premium=None, flows_js=None):
    names = chokepoint_names()
    last_date, last_close = closes[-1] if closes else (None, None)
    return {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "brent_latest": {"date": last_date, "usd": last_close, "source": "EIA, Europe Brent spot price FOB (RBRTE, daily)"},
        "brent_fair": fair_value(premium),
        "names": {cp: names.get(cp, cp) for cp in cfg["chokepoints"]},
        "extra_nm": {cp: extra_nm(cfg, cp) for cp in cfg["chokepoints"]},
        "portwatch_tankers_per_day": baselines,
        "episodes": episodes(cfg, closes, premium),
        "crude_exposure": exposure(flows_js),
        "config": cfg,
    }


def main():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    premium_path = DATA / "risk_premium.json"
    premium = json.loads(premium_path.read_text(encoding="utf-8")) if premium_path.exists() else None
    flows_path = DATA / "crude_flows.json"
    flows_js = json.loads(flows_path.read_text(encoding="utf-8")) if flows_path.exists() else None
    out = build(cfg, brent_closes(), portwatch_baselines(cfg), premium, flows_js)
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for ep in out["episodes"]:
        m, o = ep["model"], ep["observed"]
        print(f"{ep['label']}: net loss {m['net_loss_mbd']:.1f} mb/d, Brent model {m['brent_delta']}, observed {o['brent_change']}")
    print(f"wrote {OUT.relative_to(DATA.parent.parent)}")


if __name__ == "__main__":
    main()
