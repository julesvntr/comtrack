"""Daily Brent and WTI spot closes from FRED (EIA data republished by the St. Louis Fed), no API key.

The weekly EIA prices in eia.json are averages of the week's daily prices, which smooths returns and
creates artificial autocorrelation. The backtest (analysis/backtest.py) needs point-in-time closes,
so this collector keeps the daily series as they are: DCOILBRENTEU (Brent, Europe) and DCOILWTICO
(WTI, Cushing). Holidays stay as empty cells.

Writes docs/data/prices_daily.csv (date,brent,wti). If FRED fails, the previous file is kept.
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fred import KEEP_FROM, URL, fetch, parse_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data" / "prices_daily.csv"
SERIES = {"brent": "DCOILBRENTEU", "wti": "DCOILWTICO"}


def merge(series):
    """{name: [(ISO date, value)]} -> sorted rows [date, brent, wti] with '' where a value is missing."""
    by_day = {}
    for name, points in series.items():
        for d, v in points:
            by_day.setdefault(d, {})[name] = v
    rows = []
    for d in sorted(by_day):
        rows.append([d] + [("%g" % by_day[d][n]) if n in by_day[d] else "" for n in SERIES])
    return rows


def write(rows, path=OUT):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["date"] + list(SERIES))
        w.writerows(rows)


def main():
    series = {}
    for name, sid in SERIES.items():
        try:
            series[name] = parse_csv(fetch(URL.format(sid=sid, start=KEEP_FROM)))
        except Exception as e:  # network or format error: keep the previous file
            print(f"[prices] {sid} failed: {e}")
            sys.exit(1)
        if len(series[name]) < 500:
            print(f"[prices] {sid}: only {len(series[name])} points, file kept")
            sys.exit(1)
    rows = [r for r in merge(series) if r[0] >= KEEP_FROM]
    write(rows)
    print(f"[prices] {len(rows)} days, last {rows[-1]}")


if __name__ == "__main__":
    main()
