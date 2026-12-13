"""Weekly collector for the LNG side of the Hormuz story: Gulf loadings, European storage, gas prices.

Three free sources, each written to its own file so that one failing source never blocks the others
(a failed source keeps its previous file):

1. Gulf LNG export ports, IMF PortWatch (Daily_Ports_Data, public ArcGIS API, no key). Ras Laffan
   (Qatar, port1090) is the world's largest LNG export complex; Das Island (UAE, ADNOC LNG, port2237)
   is the only other LNG plant inside the Gulf. PortWatch does not split gas carriers from other
   tankers, so the series is tanker port calls and estimated tanker export tonnage. At Ras Laffan
   tankers are mostly LNG carriers, with some LPG, condensate and GTL. -> docs/data/lng_ports.csv
   Citation: "Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org)".

2. EU gas storage, GIE AGSI+ (agsi.gie.eu), EU aggregate, daily since 2019. The API answers without
   a key for now; if GIE starts requiring one, put a free key in the AGSI_API_KEY secret and it is
   sent as the x-key header. -> docs/data/eu_gas_storage.csv
   Citation: "Source: GIE AGSI+ (Gas Infrastructure Europe)".

3. Gas prices from FRED, no key. Monthly IMF benchmarks: PNGASEUUSDM (EU, Dutch TTF) and PNGASJPUSDM
   (Japan LNG import price, a contract price largely indexed to oil, not the JKM spot assessment,
   which is proprietary). Daily Henry Hub spot (DHHNGSP, EIA). -> docs/data/gas_prices_monthly.csv
   (month, ttf, japan_lng, henry_hub monthly average) and docs/data/henry_hub_daily.csv.
"""
import csv
import json
import os
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fred import URL as FRED_URL  # noqa: E402
from fred import fetch as fred_fetch
from fred import parse_csv

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
KEEP_FROM = "2019-01-01"
UA = {"User-Agent": "comtrack-collector (github.com/julesvntr/comtrack)"}

PORTS_URL = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/ArcGIS/rest/services/"
             "Daily_Ports_Data/FeatureServer/0/query")
PORTS = {"port1090": "ras_laffan", "port2237": "das_island"}
PORT_FIELDS = ["date", "portid", "portcalls_tanker", "export_tanker"]

AGSI_URL = "https://agsi.gie.eu/api"
AGSI_PAGE = 300

FRED_MONTHLY = {"ttf": "PNGASEUUSDM", "japan_lng": "PNGASJPUSDM"}
FRED_DAILY_HH = "DHHNGSP"


def get_json(url, headers=None, timeout=90):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


# ---------- 1. PortWatch ports ----------

def fetch_ports(fetch=get_json):
    where = "portid IN (" + ",".join("'" + p + "'" for p in PORTS) + ")"
    rows, offset = [], 0
    while True:
        params = {"where": where, "outFields": ",".join(PORT_FIELDS), "orderByFields": "date ASC,portid ASC",
                  "resultOffset": offset, "resultRecordCount": 2000, "returnGeometry": "false", "f": "json"}
        data = fetch(PORTS_URL + "?" + urllib.parse.urlencode(params))
        if "error" in data:
            raise RuntimeError(f"ArcGIS: {data['error']}")
        feats = data.get("features", [])
        rows.extend(f["attributes"] for f in feats)
        if not feats or not data.get("exceededTransferLimit"):
            return rows
        offset += len(feats)


def port_records(rows):
    """ArcGIS rows -> sorted, de-duplicated [date, port, tanker_calls, tanker_export_t]."""
    seen = {}
    for r in rows:
        port = PORTS.get(r.get("portid"))
        d = r.get("date")
        if port is None or d is None:
            continue
        if isinstance(d, (int, float)):
            d = datetime.fromtimestamp(d / 1000, tz=UTC).date().isoformat()
        d = str(d)[:10]
        if d < KEEP_FROM:
            continue
        exp = r.get("export_tanker")
        seen[(d, port)] = (int(r.get("portcalls_tanker") or 0), round(float(exp)) if exp is not None else "")
    return [[d, p, *v] for (d, p), v in sorted(seen.items())]


def collect_ports():
    recs = port_records(fetch_ports())
    if len(recs) < 1000:
        raise RuntimeError(f"only {len(recs)} port rows")
    write_csv(DATA / "lng_ports.csv", ["date", "port", "tanker_calls", "tanker_export_t"], recs)
    return f"{len(recs)} port-days, last {recs[-1][0]}"


# ---------- 2. AGSI+ EU storage ----------

def fetch_storage(fetch=get_json, key=None, today=None):
    today = today or datetime.now(UTC).date().isoformat()
    headers = {"x-key": key} if key else {}
    rows, page = [], 1
    while True:
        q = urllib.parse.urlencode({"type": "eu", "from": KEEP_FROM, "to": today, "size": AGSI_PAGE, "page": page})
        data = fetch(f"{AGSI_URL}?{q}", headers)
        rows.extend(data.get("data", []))
        if page >= int(data.get("last_page") or 1):
            return rows
        page += 1


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def storage_records(rows):
    """AGSI rows -> sorted [date, gas_twh, working_twh, full_pct]; rows without a level are skipped."""
    out = {}
    for r in rows:
        d, gas, full = r.get("gasDayStart"), _num(r.get("gasInStorage")), _num(r.get("full"))
        if not d or gas is None or full is None:
            continue
        wgv = _num(r.get("workingGasVolume"))
        out[d] = [d, round(gas, 2), round(wgv, 2) if wgv is not None else "", round(full, 2)]
    return [out[d] for d in sorted(out)]


def collect_storage():
    recs = storage_records(fetch_storage(key=os.environ.get("AGSI_API_KEY") or None))
    if len(recs) < 1000:
        raise RuntimeError(f"only {len(recs)} storage days")
    write_csv(DATA / "eu_gas_storage.csv", ["date", "gas_twh", "working_twh", "full_pct"], recs)
    return f"{len(recs)} days, last {recs[-1][0]} at {recs[-1][3]} % full"


# ---------- 3. FRED gas prices ----------

def monthly_mean(points):
    acc = defaultdict(list)
    for d, v in points:
        acc[d[:7]].append(v)
    return {m: round(sum(v) / len(v), 3) for m, v in acc.items()}


def price_rows(monthly, hh_daily):
    """{name: [(date, v)]} monthly IMF series + daily Henry Hub -> rows [month, ttf, japan_lng, henry_hub]."""
    series = {name: {d[:7]: v for d, v in pts} for name, pts in monthly.items()}
    series["henry_hub"] = monthly_mean(hh_daily)
    months = sorted(set().union(*[set(s) for s in series.values()]))
    cols = list(FRED_MONTHLY) + ["henry_hub"]
    return [[m] + [f"{series[c][m]:g}" if m in series[c] else "" for c in cols]
            for m in months if m >= KEEP_FROM[:7]]


def collect_prices(fetch=fred_fetch):
    monthly = {name: parse_csv(fetch(FRED_URL.format(sid=sid, start=KEEP_FROM)))
               for name, sid in FRED_MONTHLY.items()}
    hh = parse_csv(fetch(FRED_URL.format(sid=FRED_DAILY_HH, start=KEEP_FROM)))
    if min(len(v) for v in monthly.values()) < 50 or len(hh) < 1000:
        raise RuntimeError("FRED gas series too short")
    rows = price_rows(monthly, hh)
    write_csv(DATA / "gas_prices_monthly.csv", ["month"] + list(FRED_MONTHLY) + ["henry_hub"], rows)
    write_csv(DATA / "henry_hub_daily.csv", ["date", "henry_hub"], [[d, f"{v:g}"] for d, v in hh])
    return f"{len(rows)} months, Henry Hub daily to {hh[-1][0]}"


def main():
    ok = 0
    for name, job in (("ports", collect_ports), ("storage", collect_storage), ("prices", collect_prices)):
        try:
            print(f"[lng] {name}: {job()}")
            ok += 1
        except Exception as e:  # one failing source keeps its previous file
            print(f"[lng] {name} failed: {e}", file=sys.stderr)
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
