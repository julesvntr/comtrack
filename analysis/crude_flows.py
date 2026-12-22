"""Crude oil flow map: country-to-country trade routed over the sea lanes, year by year since 2019.

Inputs (docs/data): crude_trade.csv (CEPII BACI, HS 2709), crude_terminals.json (hand-curated
terminals, pipelines and passage shares), portwatch.csv (tanker transits, for the Red Sea share).
Outputs: crude_flows.json, read by docs/flows.html, and sea_lanes.json, the seaborne volume of the latest
year per stretch of sea lane, read by the home page.

Method
- United States: imports by origin from the EIA (us_crude_imports.csv) replace the customs flows
  into the United States wherever the EIA covers the period (whole years, and months).
- Volume: BACI tonnes converted at BBL_PER_TONNE barrels per tonne (Energy Institute average for
  crude), divided by the days of the year, in thousand barrels a day (kb/d). A flow with no quantity,
  or with a unit value more than four times off the year median, gets value / median USD per tonne.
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
from datetime import UTC, date, datetime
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
OUT_MONTHLY = DATA / "crude_flows_monthly.json"
OUT_LANES = DATA / "sea_lanes.json"
MIN_LANE_KBD = 60      # thinner stretches are left off the home page map


# ---------------------------------------------------------------- inputs

def days(year):
    return 366 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 365


ALIASES = {"X490": "TWN"}  # BACI "Other Asia, nes" is Taiwan in the UN Comtrade convention
# A declared quantity whose USD per tonne is outside this band of the year median is replaced. Unit errors are off by
# a factor of six or more; closer gaps come from the value (Malaysia to China is booked at 0.36 to 0.42 of the median
# while China declares even larger quantities), so the quantity is kept.
UNIT_VALUE_BAND = (0.25, 4.0)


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


def load_monthly(path=None):
    """crude_trade_monthly.csv (importer-reported) -> {YYYY-MM: [(exporter, importer, kb/d, value musd)]}.

    Same unit-value rule as the annual data, with the median USD per tonne of the month."""
    path = Path(path or DATA / "crude_trade_monthly.csv")
    if not path.exists():
        return {}
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    usd_t = defaultdict(list)
    for r in rows:
        if r["kg"] and float(r["kg"]) > 0 and float(r["value_usd"]) > 0:
            usd_t[r["period"]].append(float(r["value_usd"]) / (float(r["kg"]) / 1000))
    med = {p: statistics.median(v) for p, v in usd_t.items() if len(v) >= 20}
    lo, hi = UNIT_VALUE_BAND
    out = defaultdict(list)
    for r in rows:
        p, v = r["period"], float(r["value_usd"] or 0)
        t = float(r["kg"]) / 1000 if r["kg"] else None
        if p not in med:
            continue
        if v and (not t or not lo <= v / t / med[p] <= hi):
            t = v / med[p]
        if not t:
            continue
        out[p].append((r["exporter"], r["importer"], t * BBL_PER_TONNE / month_days(p) / 1000, v / 1e6))
    return dict(out)


MIN_COVERAGE = 0.5  # months whose reporters hold less of the reference year's imports are kept in the file but not shown


def panel(mon, route_info, trade, ref_year):
    """Like-for-like view: the importers that reported every month up to the last well-covered one.

    Coverage changes from month to month (China stops reporting monthly in 2025, Korea in 2026), so raw
    monthly totals mix real moves with missing reporters; the panel keeps one set of countries."""
    imp = defaultdict(float)
    for _e, i, kbd, _ in trade.get(ref_year, []):
        imp[i] += kbd
    world = sum(imp.values()) or 1
    reps = {p: {f[1] for f in fl} for p, fl in mon["flows"].items()}
    shown = [p for p in mon["periods"] if sum(imp[c] for c in reps[p]) / world >= MIN_COVERAGE]
    members = set.intersection(*(reps[p] for p in shown)) if shown else set()
    cps, traded = {}, {}
    for p in mon["periods"]:
        cp, tot = defaultdict(float), 0.0
        for _e, i, kbd, _m, refs in mon["flows"][p]:
            if i not in members:
                continue
            tot += kbd
            for rid, v in refs:
                for c in route_info[rid]["via"]:
                    cp[c] += v
        cps[p], traded[p] = {k: round(v) for k, v in cp.items()}, round(tot)
    return {"reporters": sorted(members), "share": round(sum(imp[c] for c in members) / world, 3),
            "shown_periods": shown, "chokepoints": cps, "traded_kbd": traded}


def load_us(path=None):
    """us_crude_imports.csv (EIA) -> {YYYY-MM: {exporter: kb/d}}."""
    path = Path(path or DATA / "us_crude_imports.csv")
    out = defaultdict(dict)
    if path.exists():
        for r in csv.DictReader(path.open(encoding="utf-8")):
            out[r["period"]][r["exporter"]] = float(r["kbd"])
    return dict(out)


def month_days(p):
    y, m = int(p[:4]), int(p[5:7])
    return (date(y + (m == 12), m % 12 + 1, 1) - date(y, m, 1)).days


def apply_us(trade, monthly, us):
    """Replace every flow into the United States with the EIA figures, where EIA covers the period.

    A year is replaced only when its twelve months are present. Values (USD) are kept from the
    replaced customs rows of the same pair, if any. Returns the periods replaced."""
    done = []
    for y in list(trade):
        months = [f"{y}-{m:02d}" for m in range(1, 13)]
        if not all(p in us for p in months):
            continue
        val = {e: musd for e, i, _, musd in trade[y] if i == "USA"}
        kbd = defaultdict(float)
        for p in months:
            for e, v in us[p].items():
                kbd[e] += v * month_days(p) / days(y)
        trade[y] = [r for r in trade[y] if r[1] != "USA"] + [(e, "USA", v, val.get(e, 0.0)) for e, v in kbd.items() if e != "USA"]
        done.append(str(y))
    for p in list(monthly):
        if p in us:
            val = {e: musd for e, i, _, musd in monthly[p] if i == "USA"}
            monthly[p] = [r for r in monthly[p] if r[1] != "USA"] + [(e, "USA", v, val.get(e, 0.0)) for e, v in us[p].items() if e != "USA"]
            done.append(p)
    return done


def coverage(monthly, trade, ref_year):
    """Share of the reference year's world imports (BACI) held by the countries that reported each month."""
    imp = defaultdict(float)
    for _e, i, kbd, _ in trade.get(ref_year, []):
        imp[i] += kbd
    world = sum(imp.values()) or 1
    out = {}
    for per, rows in sorted(monthly.items()):
        rep = {i for _, i, _, _ in rows}
        missing = sorted((c for c in imp if c not in rep), key=lambda c: -imp[c])[:6]
        out[per] = {"reporters": len(rep), "share": round(sum(imp[c] for c in rep) / world, 3),
                    "missing": [[c, round(imp[c])] for c in missing if imp[c] >= 100]}
    return out


def red_sea_share(path=None, monthly=False):
    """{year: share of the 2019-2022 Bab el-Mandeb tanker transits}, capped at 1."""
    path = Path(path or DATA / "portwatch.csv")
    acc = defaultdict(list)
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["chokepoint"] == "bab_el_mandeb" and r["n_tanker"]:
                    acc[r["date"][:7] if monthly else int(r["date"][:4])].append(float(r["n_tanker"]))
    base = [x for k, v in acc.items() if RED_SEA_BASE[0] <= int(str(k)[:4]) <= RED_SEA_BASE[1] for x in v]
    if not base:
        return {}
    b = sum(base) / len(base)
    if monthly:   # a month PortWatch barely covers says nothing about its average
        acc = {k: v for k, v in acc.items() if len(v) >= 15}
    return {k: 1.0 if int(str(k)[:4]) <= RED_SEA_BASE[1] else round(min(1.0, sum(v) / len(v) / b), 3) for k, v in sorted(acc.items())}


def share_at(shares, period):
    """Share of a period, or the latest one before it: transits that stop do not mean ships are back in the Red Sea."""
    known = [k for k in shares if k <= period]
    return shares[max(known)] if known else 1.0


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

def build(trade, geo, router, red_sea, meta=None, monthly=None, red_sea_m=None):
    """Annual flows (and optional monthly ones) -> the map file; monthly results go under "monthly"."""
    years = sorted(trade)
    base_shares = {k: v for k, v in geo.get("passage_shares", {}).items() if isinstance(v, (int, float))}
    through = base_shares.pop("suez_through", 1.0)
    route_ids, route_info = {}, []

    def run(year, rows, rs):
        shares = dict(base_shares, babalmandab=through * rs)
        out, cp, miss = [], defaultdict(float), defaultdict(float)
        t = {"traded_kbd": 0.0, "drawn_kbd": 0.0, "seaborne_kbd": 0.0, "pipeline_kbd": 0.0}  # pipeline = pipelines and overland links
        for e, i, kbd, musd in sorted(rows, key=lambda r: -r[2]):
            t["traded_kbd"] += kbd
            if kbd < MIN_KBD:
                continue
            legs = legs_for(e, i, kbd, year, geo, router, shares)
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
        return (out, {k: round(v) for k, v in sorted(cp.items(), key=lambda x: -x[1])}, {k: round(v) for k, v in t.items()},
                [[k, round(v, 1)] for k, v in sorted(miss.items(), key=lambda x: -x[1]) if v >= 1])

    flows, cps, totals, unmapped = {}, {}, {}, {}
    for y in years:
        flows[y], cps[y], totals[y], unmapped[y] = run(y, trade[y], share_at(red_sea, y))
    mon = None
    if monthly:
        mon = {"flows": {}, "chokepoints": {}, "totals": {}, "red_sea_share": {}}
        for per in sorted(monthly):
            rs = share_at(red_sea_m or {}, per)
            f, c, t, _ = run(int(per[:4]), monthly[per], rs)
            mon["flows"][per], mon["chokepoints"][per], mon["totals"][per], mon["red_sea_share"][per] = f, c, t, rs
        mon["periods"] = sorted(monthly)
        mon["panel"] = panel(mon, route_info, trade, years[-1])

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
    used = sorted({c for fl in [*flows.values(), *(mon["flows"].values() if mon else [])] for f in fl for c in f[:2]})
    names = (meta or {}).get("countries", {})
    return {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {"trade": "CEPII BACI (HS 2709, crude petroleum oils), Etalab Open Licence 2.0",
                   "version": (meta or {}).get("version"), "routes": "searoute (Eurostat MARNET network), Apache-2.0",
                   "red_sea": "IMF PortWatch tanker transits at Bab el-Mandeb"},
        "units": "thousand barrels per day (kb/d)",
        "bbl_per_tonne": BBL_PER_TONNE, "min_kbd": MIN_KBD,
        "years": years,
        "red_sea_share": {y: share_at(red_sea, y) for y in years},
        "panama_share": base_shares.get("panama", 1.0),
        "suez_through_share": through,
        "countries": {c: {"name": names.get(c) or {"TWN": "Taiwan"}.get(c, c), "pt": geo["countries"][c]["pt"]} for c in used},
        "chains": [[[round(lat, 2), round(lon, 2)] for lat, lon in ch] for ch in chains],
        "routes": routes,
        "flows": flows,
        "chokepoints": cps,
        "totals": totals,
        "unmapped": unmapped,
        "check": check(cps, geo.get("benchmark")),
        "monthly": mon,
    }


def check(cps, bench):
    """Model volumes against the EIA crude and condensate estimates for the benchmark year."""
    if not bench:
        return None
    y = bench["year"]
    rows = [{"id": cp, "eia_kbd": round(v * 1000), "model_kbd": cps.get(y, {}).get(cp)} for cp, v in bench["crude_mbd"].items()]
    return {"year": y, "source": bench["source"], "rows": rows}


def sea_lanes(out):
    """Latest year, per stretch of sea lane: [kb/d in total, kb/d that also crosses Hormuz, [[lat, lon]...]]."""
    year = max(out["flows"], key=int)
    total, hormuz = defaultdict(float), defaultdict(float)
    for *_, refs in out["flows"][year]:
        for rid, v in refs:
            r = out["routes"][rid]
            if r["kind"] != "sea":
                continue
            for c in r["chains"]:
                total[c] += v
                if "hormuz" in r["via"]:
                    hormuz[c] += v
    return {"year": int(year), "unit": out["units"], "min_kbd": MIN_LANE_KBD, "source": out["source"]["trade"],
            "lanes": [[round(total[c]), round(hormuz[c]), [[round(lat, 1), round(lon, 1)] for lat, lon in out["chains"][c]]]
                      for c in sorted(total) if total[c] >= MIN_LANE_KBD]}


def main():
    trade, imputed = load_trade()
    geo = json.loads((DATA / "crude_terminals.json").read_text(encoding="utf-8"))
    meta_path = DATA / "crude_trade_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    monthly = load_monthly()
    us_done = apply_us(trade, monthly, load_us())
    out = build(trade, geo, Router(), red_sea_share(), meta, monthly, red_sea_share(monthly=True))
    out["quantity_imputed"] = {y: imputed.get(y, 0) for y in out["years"]}
    out["source"]["us_imports"] = "U.S. EIA, crude oil imports by country of origin (replaces customs data for the United States)"
    out["us_eia_years"] = [p for p in us_done if len(p) == 4]
    mon = out.pop("monthly")
    if mon:
        mon["coverage"] = coverage(monthly, trade, max(trade))
        mon["coverage_ref_year"] = max(trade)
        mon["source"] = "UN Comtrade, monthly imports reported by the importing countries (Source: UN Comtrade)"
        OUT_MONTHLY.write_text(json.dumps(mon, separators=(",", ":")) + "\n", encoding="utf-8")
        out["monthly_periods"] = mon["periods"]
        print(f"[flows] monthly: {mon['periods'][0]} to {mon['periods'][-1]}, {OUT_MONTHLY.stat().st_size // 1024} KB")
    OUT.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
    OUT_LANES.write_text(json.dumps(sea_lanes(out), separators=(",", ":")) + "\n", encoding="utf-8")
    for y in out["years"]:
        t = out["totals"][y]
        print(f"[flows] {y}: traded {t['traded_kbd']} kb/d, drawn {t['drawn_kbd']}, chokepoints {out['chokepoints'][y]}")
    print(f"[flows] {len(out['routes'])} routes, {len(out['chains'])} chains, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
