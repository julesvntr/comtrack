"""Sea distances behind the chokepoint simulator's detours (offline tool, not in the weekly run).

For each chokepoint, a few representative tanker lanes are routed twice on the open MARNET
maritime network (Eurostat, via the `searoute` package, Apache-2.0): once by the usual way and
once with the chokepoint closed. The extra distance is written to the "lanes" block of
docs/data/simulator_config.json, which the simulator reads; the network itself is not needed at
run time. Re-run by hand after changing a lane:

    pip install searoute   # needs setuptools<70 to build on Python 3.13
    python analysis/simulator_routes.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "docs" / "data" / "simulator_config.json"

# Ports as [lon, lat], the order searoute expects.
PORTS = {
    "Ras Tanura": [50.16, 26.64],
    "Rotterdam": [4.0, 51.95],
    "Primorsk": [28.7, 60.35],
    "Sikka": [69.8, 22.43],
    "Ningbo": [122.0, 29.9],
    "Yokohama": [139.65, 35.45],
    "Houston": [-94.8, 29.3],
    "Bonny": [7.15, 4.4],
    "Santos": [-46.3, -24.0],
}

# Chokepoint id -> (passages closed in searoute, lanes as (origin, destination)).
# Sunda is closed with Malacca: its 20 m depth limits laden VLCCs, which use Lombok.
LANES = {
    "suez": (["suez"], [("Ras Tanura", "Rotterdam"), ("Primorsk", "Sikka")]),
    "bab_el_mandeb": (["babalmandab"], [("Ras Tanura", "Rotterdam"), ("Primorsk", "Sikka")]),
    "malacca": (["malacca", "sunda"], [("Ras Tanura", "Ningbo"), ("Ras Tanura", "Yokohama")]),
    "panama": (["panama"], [("Houston", "Yokohama")]),
    "cape_good_hope": (["south_africa"], [("Bonny", "Ningbo"), ("Santos", "Ningbo")]),
}


def route_nm(searoute, origin, destination, closed):
    r = searoute.searoute(PORTS[origin], PORTS[destination], units="naut", restrictions=["northwest", *closed])
    return round(r.properties["length"])


def main():
    import searoute  # optional dependency, only for this offline tool

    cfg = json.loads(CONFIG.read_text())
    lanes = {}
    for cp, (closed, pairs) in LANES.items():
        lanes[cp] = []
        for o, d in pairs:
            usual, detour = route_nm(searoute, o, d, []), route_nm(searoute, o, d, closed)
            lanes[cp].append({"from": o, "to": d, "usual_nm": usual, "detour_nm": detour, "extra_nm": detour - usual})
            print(f"{cp:15s} {o} -> {d}: {usual} nm, closed {detour} nm, +{detour - usual}")
    cfg["lanes"] = lanes
    CONFIG.write_text(json.dumps(cfg, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
