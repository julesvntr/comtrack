"""Weekly collector for refined product prices and fundamentals published by the EIA.

Series are listed in docs/data/refined_series.json:
  - daily spot prices: Brent and WTI, gasoline, diesel (ULSD), heating oil, jet fuel and propane at
    the US trading hubs (New York Harbor, US Gulf Coast, Los Angeles, Mont Belvieu);
  - weekly US fundamentals: gasoline, distillate and jet stocks, product supplied (implied demand),
    distillate exports, refinery utilization and crude runs.

EIA no longer publishes free spot prices for Rotterdam or Singapore, and the European and Asian
benchmarks (ICE gasoil, Platts) are licensed, so the US hubs are the free, publishable proxy.

Same access modes as collectors/eia.py: EIA API v2 if EIA_API_KEY is set, public history files
otherwise. Writes docs/data/refined_daily.csv and docs/data/refined_weekly.csv (one column per
series id, empty cell where a value is missing). A failing series keeps its previous column.
"""
import csv
import json
import os
import sys

from common import DATA, http_get
from eia import parse_api, parse_xls

API_URL = "https://api.eia.gov/v2/seriesid/PET.{sid}.{freq}?api_key={key}"
XLS_URL = "https://www.eia.gov/dnav/pet/hist_xls/{sid}{freq_lower}.xls"
# Prices from 2015 give the margin models calm years before 2019; weekly stocks from 2010 give the
# 2015 weeks a full five-year seasonal range. The pages show 2019 onwards.
KEEP_FROM = {"daily": "2015-01-01", "weekly": "2010-01-01"}
FILES = {"daily": "refined_daily.csv", "weekly": "refined_weekly.csv"}
FREQ = {"daily": "D", "weekly": "W"}


def load_series():
    return json.loads((DATA / "refined_series.json").read_text(encoding="utf-8"))


def get_series(sid, freq, key):
    if key:
        return parse_api(http_get(API_URL.format(sid=sid, freq=freq, key=key)))
    return parse_xls(http_get(XLS_URL.format(sid=sid, freq_lower=freq.lower())))


def read_table(path):
    """CSV with a date column -> {id: {date: value}}."""
    if not path.exists():
        return {}
    out = {}
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for k, v in r.items():
                if k != "date" and v not in ("", None):
                    out.setdefault(k, {})[r["date"]] = float(v)
    return out


def write_table(path, ids, cols, keep_from="2015-01-01"):
    days = sorted({d for c in cols.values() for d in c if d >= keep_from})
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["date", *ids])
        for d in days:
            w.writerow([d] + [f"{cols[i][d]:g}" if d in cols.get(i, {}) else "" for i in ids])
    return len(days)


def collect(series, freq, key, previous, getter=get_series):
    """Fetch every series; a failure keeps the previous column. Returns (columns, failed ids)."""
    cols, failed = {}, []
    for s in series:
        try:
            pts = getter(s["sid"], freq, key)
            if len(pts) < 50:
                raise ValueError(f"only {len(pts)} points")
            cols[s["id"]] = dict(pts)
        except Exception as e:  # one failing series does not block the others
            print(f"[refined] {s['sid']} failed: {e}", file=sys.stderr)
            failed.append(s["id"])
            if s["id"] in previous:
                cols[s["id"]] = previous[s["id"]]
    return cols, failed


def main():
    key = os.environ.get("EIA_API_KEY") or None
    cfg = load_series()
    total, bad = 0, 0
    for kind, fname in FILES.items():
        path = DATA / fname
        series = cfg[kind]
        cols, failed = collect(series, FREQ[kind], key, read_table(path))
        total += len(series); bad += len(failed)
        if len(failed) == len(series):
            print(f"[refined] every {kind} series failed, {fname} kept")
            continue
        n = write_table(path, [s["id"] for s in series], cols, KEEP_FROM[kind])
        print(f"[refined] {fname}: {n} rows, {len(series) - len(failed)}/{len(series)} series up to date")
    if bad == total:
        sys.exit(1)


if __name__ == "__main__":
    main()
