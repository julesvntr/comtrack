"""Daily Brent and WTI spot closes, collected from the EIA history files, no API key.

The weekly EIA prices in eia.json are averages of the week's daily prices, which smooths returns and
creates artificial autocorrelation. The backtest (analysis/backtest.py) needs point-in-time closes,
so this collector keeps the daily series as they are: RBRTE (Brent, Europe) and RWTC (WTI, Cushing).
Holidays stay as empty cells.

Source: the EIA daily spot price files (U.S. government data, public domain), which makes the file
republishable in the open data catalogue. FRED republishes the same EIA series (DCOILBRENTEU,
DCOILWTICO) but its terms forbid redistributing FRED content, so it is only a fallback when EIA does
not answer, and a run that falls back says so in its log.

Writes docs/data/prices_daily.csv (date,brent,wti). If both sources fail, the previous file is kept.
"""
import csv
import sys

from common import DATA, http_get
from eia import KEEP_FROM, parse_xls
from fred import URL as FRED_URL
from fred import fetch, parse_csv

OUT = DATA / "prices_daily.csv"
EIA_XLS = "https://www.eia.gov/dnav/pet/hist_xls/{sid}d.xls"
SERIES = {"brent": ("RBRTE", "DCOILBRENTEU"), "wti": ("RWTC", "DCOILWTICO")}
MIN_POINTS = 500


def from_eia(sid):
    return parse_xls(http_get(EIA_XLS.format(sid=sid)))


def from_fred(sid):
    return parse_csv(fetch(FRED_URL.format(sid=sid, start=KEEP_FROM)))


def get(name, eia=from_eia, fred=from_fred):
    """One series from EIA, or from FRED if EIA fails. Returns (points, source)."""
    eia_sid, fred_sid = SERIES[name]
    try:
        points = eia(eia_sid)
        if len(points) >= MIN_POINTS:
            return points, "EIA"
        print(f"[prices] EIA {eia_sid}: only {len(points)} points")
    except Exception as e:  # network or format error
        print(f"[prices] EIA {eia_sid} failed: {e}")
    print(f"[prices] falling back to FRED {fred_sid} (not republishable)")
    return fred(fred_sid), "FRED"


def merge(series):
    """{name: [(ISO date, value)]} -> sorted rows [date, brent, wti] with '' where a value is missing."""
    by_day = {}
    for name, points in series.items():
        for d, v in points:
            by_day.setdefault(d, {})[name] = v
    rows = []
    for d in sorted(by_day):
        rows.append([d] + [f"{by_day[d][n]:g}" if n in by_day[d] else "" for n in SERIES])
    return rows


def write(rows, path=OUT):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["date"] + list(SERIES))
        w.writerows(rows)


def main():
    series, used = {}, {}
    for name in SERIES:
        try:
            series[name], used[name] = get(name)
        except Exception as e:  # both sources failed: keep the previous file
            print(f"[prices] {name} failed on EIA and FRED: {e}")
            sys.exit(1)
        if len(series[name]) < MIN_POINTS:
            print(f"[prices] {name}: only {len(series[name])} points, file kept")
            sys.exit(1)
    rows = [r for r in merge(series) if r[0] >= KEEP_FROM]
    write(rows)
    print(f"[prices] {len(rows)} days, last {rows[-1]}, sources {used}")


if __name__ == "__main__":
    main()
