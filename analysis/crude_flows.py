"""Crude oil flow map: country-to-country trade routed over the sea lanes, year by year since 2019.

Inputs (docs/data): crude_trade.csv (CEPII BACI, HS 2709), crude_terminals.json (hand-curated
terminals, pipelines and passage shares), portwatch.csv (tanker transits, for the Red Sea share).
Output: crude_flows.json, read by docs/flows.html.

Method
- Volume: BACI tonnes converted at BBL_PER_TONNE barrels per tonne (Energy Institute average for
  crude), divided by the days of the year, in thousand barrels a day (kb/d). A flow with no quantity,
  or with a unit value outside half to twice the year median, gets value / median USD per tonne.
- Route: each flow leaves from a terminal of the exporter and arrives at a terminal of the importer.
  An exporter with terminal shares splits its flows; otherwise the terminal pair with the shortest
  sea route is used. Sea routes come from searoute (Eurostat MARNET network, Apache-2.0), which also
  names the passages crossed. Listed pipelines take their share of a pair before any sea leg.
- Red Sea: for routes through both Suez and Bab el-Mandeb, the share of flows that keep the Bab el-Mandeb route is the year's mean
  PortWatch tanker transits there over its 2019-2022 mean (capped at 1); the rest sails around the
  Cape. Panama: a fixed share (large tankers cannot transit), set in crude_terminals.json.
- Volume through a chokepoint = sum of the legs whose route crosses it. A model figure: it shows
  where the declared trade has to sail, not measured cargoes (ship-to-ship transfers, re-exports and
  under-declared trade are missed).

The browser rebuilds the line widths from the flows, so the file holds the route geometry once:
segments are merged into chains used by the same set of routes, and each route lists its chains.
"""
import csv
import json
import statistics
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from series import DATA

BBL_PER_TONNE = 7.33   # Energy Institute Statistical Review conversion factor, average crude
MIN_SEA_NM = 30        # shorter sea legs are drawn as overland links
MIN_KBD = 1.0          # flows below 1 kb/d are counted in the totals but not drawn
RED_SEA_BASE = (2019, 2022)
PASSAGES = {"ormuz": "hormuz", "babalmandab": "bab_el_mandeb", "suez": "suez", "malacca": "malacca",
            "bosporus": "bosporus", "panama": "panama"}
DEFAULT_RESTRICTIONS = ("northwest",)
OUT = DATA / "crude_flows.json"


# ---------------------------------------------------------------- inputs

def days(year):
    return 366 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 365


ALIASES = {"X490": "TWN"}  # BACI "Other Asia, nes" is Taiwan in the UN Comtrade convention
UNIT_VALUE_BAND = (0.5, 2.0)  # a declared quantity whose USD per tonne is outside this band of the year median is replaced


def load_trade(path=None):
    """crude_trade.csv -> ({year: [(exporter, importer, kb/d, value musd)]}, {year: flows imputed}).

    Self-trade is dropped. A quantity is replaced by value / median USD per tonne of the year when it
    is missing or when its unit value is implausible (unit errors in the declarations: in 2023 the
    UAE-Thailand flow is declared at 64 USD a tonne, which would make it 4 mb/d)."""
    rows = list(csv.DictReader(Path(path or DATA / "crude_trade.csv").open(encoding="utf-8")))
    usd_t = defaultdict(list)
    for r in rows:
        if r["tonnes"] and r["value_kusd"] and float(r["tonnes"]) > 0:
            usd_t[int(r["year"])].append(float(r["value_kusd"]) * 1000 / float(r["tonnes"]))
    med = {y: statistics.median(v) for y, v in usd_t.items()}
    out, imputed = defaultdict(list), defaultdict(int)
    lo, hi = UNIT_VALUE_BAND
    for r in rows:
        y = int(r["year"])
        e, i = ALIASES.get(r["exporter"], r["exporter"]), ALIASES.get(r["importer"], r["importer"])
        if e == i:
            continue
        v = float(r["value_kusd"]) if r["value_kusd"] else None
        t = float(r["tonnes"]) if r["tonnes"] else None
        if v and y in med and (not t or not lo <= v * 1000 / t / med[y] <= hi):
            t = v * 1000 / med[y]
            imputed[y] += 1
        if not t:
            continue
        out[y].append((e, i, t * BBL_PER_TONNE / days(y) / 1000, (v or 0) / 1000))
    return dict(out), dict(imputed)


def red_sea_share(path=None):
    """{year: share of the 2019-2022 Bab el-Mandeb tanker transits}, capped at 1."""
    path = Path(path or DATA / "portwatch.csv")
    acc = defaultdict(list)
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["chokepoint"] == "bab_el_mandeb" and r["n_tanker"]:
                    acc[int(r["date"][:4])].append(float(r["n_tanker"]))
    base = [x for y in range(RED_SEA_BASE[0], RED_SEA_BASE[1] + 1) for x in acc.get(y, [])]
    if not base:
        return {}
    b = sum(base) / len(base)
    return {y: 1.0 if y <= RED_SEA_BASE[1] else round(min(1.0, sum(v) / len(v) / b), 3) for y, v in sorted(acc.items())}


def active(term, year, role):
    yrs = term.get("years")
    if yrs and not (yrs[0] <= year <= yrs[1]):
        return False
    return term.get("role", role) == role


# ---------------------------------------------------------------- routing

class Router:
    """Sea routes between terminals, cached, with the chokepoints each one crosses."""

    def __init__(self, sea=None):
        if sea is None:
            import searoute
            sea = searoute.searoute
        self.sea = sea
        self.cache = {}

    def route(self, a, b, avoid=()):
        """a, b as [lat, lon] -> (length nm, [[lon, lat]...], [chokepoint ids]) or None if no route."""
        key = (tuple(a), tuple(b), tuple(sorted(avoid)))
        if key not in self.cache:
            try:
                f = self.sea([a[1], a[0]], [b[1], b[0]], units="naut", append_orig_dest=True,
                             return_passages=True, restrictions=list(DEFAULT_RESTRICTIONS) + list(avoid))
                length = f.properties["length"]
                coords = f.geometry["coordinates"]
                if not coords or length == float("inf"):
                    raise ValueError("no route")
                via = [PASSAGES[p] for p in f.properties.get("traversed_passages", []) if p in PASSAGES]
                if any(-38 < lat < -33.5 and 10 < ((lon + 180) % 360) - 180 < 35 for lon, lat in coords):
                    via.append("cape_good_hope")
                self.cache[key] = (length, coords, sorted(set(via)))
            except Exception:
                self.cache[key] = None
        return self.cache[key]

    def variants(self, a, b, shares):
        """Split one terminal pair over its route variants -> [(weight, avoid tuple)]."""
        base = self.route(a, b)
        if base is None:
            return []
        out = [(1.0, ())]
        # Red Sea first: a cargo diverted away from it may then reach Panama, which has its own share.
        for passage, keep in sorted(shares.items(), key=lambda kv: kv[0] != "babalmandab"):
            cp = PASSAGES.get(passage)
            if keep >= 1 or cp is None:
                continue
            nxt = []
            for w, avoid in out:
                r = self.route(a, b, avoid)
                # Red Sea avoidance concerns through-transits (Suez and Bab el-Mandeb): a cargo loaded
                # at a Red Sea terminal such as Yanbu still sails out through one end.
                through = passage != "babalmandab" or (r and "suez" in r[2])
                if r and cp in r[2] and through and self.route(a, b, avoid + (passage,)):
                    nxt += [(w * keep, avoid), (w * (1 - keep), avoid + (passage,))]
                else:
                    nxt.append((w, avoid))
            out = nxt
        return [(w, avoid) for w, avoid in out if w > 0]


def legs_for(e, i, kbd, year, geo, router, shares):
    """One bilateral flow -> [(kind, key, kb/d)]: kind 'pipe' (pipeline index) or 'sea' ((a, b, avoid))."""
    countries = geo["countries"]
    if e not in countries or i not in countries:
        return None
    legs, rest = [], kbd
    for k, p in enumerate(geo["pipelines"]):
        if p["from"] == e and p["to"] == i and p["share"] > 0:
            legs.append(("pipe", k, kbd * p["share"]))
            rest -= kbd * p["share"]
    if rest <= 1e-9:
        return legs
    exp_terms = [t for t in countries[e]["terminals"] if active(t, year, "exp")]
    imp_terms = [t for t in countries[i]["terminals"] if active(t, year, "imp")]
    if not exp_terms or not imp_terms:
        # Landlocked partner with no listed terminal (rail, truck or unlisted pipeline): straight line.
        return legs + [("land", (e, i), rest)]

    def best_imp(a):
        opts = [(router.route(a, t["at"]), t) for t in imp_terms]
        opts = [(r[0], t) for r, t in opts if r]
        return min(opts, key=lambda x: x[0])[1] if opts else None

    override = geo.get("pairs", {}).get(f"{e}>{i}")
    if override:
        named = {t["name"]: t for t in countries[e]["terminals"]}
        split = [(named[n], s) for n, s in override.items() if n in named and active(named[n], year, "exp")]
    elif any("share" in t for t in exp_terms):
        split = [(t, t.get("share", 0)) for t in exp_terms]
    else:
        pairs = [(router.route(t["at"], best_imp(t["at"])["at"]) if best_imp(t["at"]) else None, t) for t in exp_terms]
        pairs = [(r[0], t) for r, t in pairs if r]
        split = [(min(pairs, key=lambda x: x[0])[1] if pairs else exp_terms[0], 1.0)]
    total = sum(s for _, s in split)
    for t, s in split:
        if s <= 0:
            continue
        part = rest * s / total
        dest = best_imp(t["at"])
        base = router.route(t["at"], dest["at"]) if dest else None
        if base is None or base[0] < MIN_SEA_NM:
            # Same terminal on both sides (neighbours served by one port) or no sea link: overland.
            legs.append(("land", (e, i), part))
            continue
        for w, avoid in router.variants(t["at"], dest["at"], shares):
            legs.append(("sea", (tuple(t["at"]), tuple(dest["at"]), avoid), part * w))
    return legs


# ---------------------------------------------------------------- geometry

def wrap(lon):
    return ((lon + 180) % 360) - 180


def build_chains(routes_coords):
    """{route id: [[lon, lat]...]} -> (chains as [[lat, lon]...], {route id: [chain ids]}).

    Segments are keyed on wrapped, rounded coordinates so routes that share a lane share a segment;
    maximal paths whose interior nodes join exactly two segments used by the same routes become one chain."""
    node = lambda p: (round(wrap(p[0]), 2), round(p[1], 2))
    seg_routes = defaultdict(set)
    for rid, coords in routes_coords.items():
        pts = [node(p) for p in coords]
        for a, b in zip(pts, pts[1:]):
            if a != b:
                seg_routes[(a, b) if a <= b else (b, a)].add(rid)
    adj = defaultdict(list)
    for s in seg_routes:
        adj[s[0]].append(s)
        adj[s[1]].append(s)
    seen, chains, members = set(), [], defaultdict(list)
    for s in seg_routes:
        if s in seen:
            continue
        seen.add(s)
        sig = seg_routes[s]
        path = [s[0], s[1]]
        for forward in (True, False):
            while True:
                end = path[-1] if forward else path[0]
                nxt = [t for t in adj[end] if t not in seen and seg_routes[t] == sig]
                if len(adj[end]) != 2 or not nxt:
                    break
                t = nxt[0]
                seen.add(t)
                other = t[1] if t[0] == end else t[0]
                if forward:
                    path.append(other)
                else:
                    path.insert(0, other)
        cid = len(chains)
        chains.append([[lat, lon] for lon, lat in path])
        for rid in sig:
            members[rid].append(cid)
    return chains, dict(members)


# ---------------------------------------------------------------- model

def build(trade, geo, router, red_sea, meta=None):
    years = sorted(trade)
    base_shares = {k: v for k, v in geo.get("passage_shares", {}).items() if isinstance(v, (int, float))}
    route_ids, route_info, through = {}, [], 1.0
    flows, cps, totals, unmapped = {}, {}, {}, {}
    for y in years:
        through = base_shares.pop("suez_through", 1.0) if "suez_through" in base_shares else through
        shares = dict(base_shares, babalmandab=through * red_sea.get(y, 1.0))
        out, cp, miss = [], defaultdict(float), defaultdict(float)
        t = {"traded_kbd": 0.0, "drawn_kbd": 0.0, "seaborne_kbd": 0.0, "pipeline_kbd": 0.0}  # pipeline = pipelines and overland links
        for e, i, kbd, musd in sorted(trade[y], key=lambda r: -r[2]):
            t["traded_kbd"] += kbd
            if kbd < MIN_KBD:
                continue
            legs = legs_for(e, i, kbd, y, geo, router, shares)
            if not legs:
                miss[e if e not in geo["countries"] else i] += kbd
                continue
            t["drawn_kbd"] += kbd
            refs = []
            for kind, key, v in legs:
                if (kind, key) not in route_ids:
                    route_ids[(kind, key)] = len(route_info)
                    if kind == "pipe":
                        p = geo["pipelines"][key]
                        route_info.append({"kind": "pipe", "name": p["name"], "via": [], "pts": p["pts"]})
                    elif kind == "land":
                        pts = [geo["countries"][c]["pt"] for c in key]
                        route_info.append({"kind": "land", "name": "overland", "via": [], "pts": pts})
                    else:
                        length, coords, via = router.route(key[0], key[1], key[2])
                        route_info.append({"kind": "sea", "nm": round(length), "via": via, "coords": coords})
                rid = route_ids[(kind, key)]
                refs.append([rid, round(v, 2)])
                t["seaborne_kbd" if kind == "sea" else "pipeline_kbd"] += v
                for c in route_info[rid]["via"]:
                    cp[c] += v
            out.append([e, i, round(kbd, 2), round(musd, 1), refs])
        flows[y] = out
        cps[y] = {k: round(v) for k, v in sorted(cp.items(), key=lambda x: -x[1])}
        totals[y] = {k: round(v) for k, v in t.items()}
        unmapped[y] = [[k, round(v, 1)] for k, v in sorted(miss.items(), key=lambda x: -x[1]) if v >= 1]

    sea_coords = {rid: r["coords"] for rid, r in enumerate(route_info) if r["kind"] == "sea"}
    chains, members = build_chains(sea_coords)
    routes = []
    for rid, r in enumerate(route_info):
        if r["kind"] != "sea":
            members[rid] = [len(chains)]
            chains.append(r["pts"])
            routes.append({"kind": r["kind"], "name": r["name"], "chains": members[rid], "via": []})
        else:
            routes.append({"kind": "sea", "nm": r["nm"], "via": r["via"], "chains": sorted(members.get(rid, []))})
    used = sorted({c for fl in flows.values() for f in fl for c in f[:2]})
    names = (meta or {}).get("countries", {})
    return {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {"trade": "CEPII BACI (HS 2709, crude petroleum oils), Etalab Open Licence 2.0",
                   "version": (meta or {}).get("version"), "routes": "searoute (Eurostat MARNET network), Apache-2.0",
                   "red_sea": "IMF PortWatch tanker transits at Bab el-Mandeb"},
        "units": "thousand barrels per day (kb/d)",
        "bbl_per_tonne": BBL_PER_TONNE, "min_kbd": MIN_KBD,
        "years": years,
        "red_sea_share": {y: red_sea.get(y, 1.0) for y in years},
        "panama_share": base_shares.get("panama", 1.0),
        "suez_through_share": through,
        "countries": {c: {"name": names.get(c, c), "pt": geo["countries"][c]["pt"]} for c in used},
        "chains": [[[round(lat, 2), round(lon, 2)] for lat, lon in ch] for ch in chains],
        "routes": routes,
        "flows": flows,
        "chokepoints": cps,
        "totals": totals,
        "unmapped": unmapped,
        "check": check(cps, geo.get("benchmark")),
    }


def check(cps, bench):
    """Model volumes against the EIA crude and condensate estimates for the benchmark year."""
    if not bench:
        return None
    y = bench["year"]
    rows = [{"id": cp, "eia_kbd": round(v * 1000), "model_kbd": cps.get(y, {}).get(cp)} for cp, v in bench["crude_mbd"].items()]
    return {"year": y, "source": bench["source"], "rows": rows}


def main():
    trade, imputed = load_trade()
    geo = json.loads((DATA / "crude_terminals.json").read_text(encoding="utf-8"))
    meta_path = DATA / "crude_trade_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    out = build(trade, geo, Router(), red_sea_share(), meta)
    out["quantity_imputed"] = {y: imputed.get(y, 0) for y in out["years"]}
    OUT.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
    for y in out["years"]:
        t = out["totals"][y]
        print(f"[flows] {y}: traded {t['traded_kbd']} kb/d, drawn {t['drawn_kbd']}, chokepoints {out['chokepoints'][y]}")
    print(f"[flows] {len(out['routes'])} routes, {len(out['chains'])} chains, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
