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
import re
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


def simplify(coords, step_deg=1.5):
    """[lon, lat] line -> [lat, lon] points about step_deg apart, longitudes unwrapped across 180."""
    out, last, shift = [], None, 0
    for i, (lon, lat) in enumerate(coords):
        if last is not None and abs(lon + shift - last[1]) > 180:
            shift += 360 if last[1] > lon + shift else -360
        pt = [round(lat, 2), round(lon + shift, 2)]
        if last is None or i == len(coords) - 1 or abs(pt[0] - last[0]) + abs(pt[1] - last[1]) >= step_deg:
            out.append(pt)
            last = pt
    return out


def route(searoute, origin, destination, closed):
    r = searoute.searoute(PORTS[origin], PORTS[destination], units="naut", restrictions=["northwest", *closed])
    return round(r.properties["length"]), simplify(r.geometry["coordinates"])


def main():
    import searoute  # optional dependency, only for this offline tool

    cfg = json.loads(CONFIG.read_text())
    lanes = {}
    for cp, (closed, pairs) in LANES.items():
        lanes[cp] = []
        for o, d in pairs:
            (usual, usual_path), (detour, detour_path) = route(searoute, o, d, []), route(searoute, o, d, closed)
            lanes[cp].append({"from": o, "to": d, "usual_nm": usual, "detour_nm": detour, "extra_nm": detour - usual,
                              "usual_path": usual_path, "detour_path": detour_path})
            print(f"{cp:15s} {o} -> {d}: {usual} nm, closed {detour} nm, +{detour - usual}")
    cfg["lanes"] = lanes
    text = json.dumps(cfg, indent=1, ensure_ascii=False)
    # Keep each path on one line so the config stays readable.
    text = re.sub(r"\[\s*(-?[\d.]+),\s*(-?[\d.]+)\s*\]", r"[\1, \2]", text)
    text = re.sub(r'("(?:usual|detour)_path": )\[\s*(.*?)\s*\](?=,?\s*\n\s*["}])', lambda m: m.group(1) + "[" + re.sub(r"\s*\n\s*", " ", m.group(2)) + "]", text, flags=re.S)
    CONFIG.write_text(text + "\n")


if __name__ == "__main__":
    main()
