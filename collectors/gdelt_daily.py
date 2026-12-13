"""Weekly incident history at the chokepoints since 2019, from GDELT 1.0 daily event files.

The weekly collector (gdelt.py) reads the 15-minute GDELT 2.0 files: 672 files a week, fine for the
map but far too many to rebuild seven years. GDELT also publishes one file per day
(data.gdeltproject.org/events/YYYYMMDD.export.CSV.zip, same CAMEO coding and geolocation, three
columns fewer). This script runs the exact filters and categories of gdelt.py on those daily files
and keeps one row per week (Monday) and chokepoint in docs/data/gdelt_daily_history.csv, the
incident input of the Chokepoint Stress Index. One source from 2019 to today, so weeks are comparable.

Usage:
  python collectors/gdelt_daily.py                 # refreshes the last GDELT_DAILY_WEEKS weeks (default 3)
  GDELT_DAILY_FROM=2019-01-07 python collectors/gdelt_daily.py   # full rebuild from that Monday
"""
import csv
import io
import os
import sys
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gdelt  # noqa: E402  (same filters, categories and dedup as the map)

DATA = gdelt.DATA
OUT = DATA / "gdelt_daily_history.csv"
DAY_URL = "http://data.gdeltproject.org/events/{d}.export.CSV.zip"
COLS = ["week", "chokepoint", "days", "articles", "incidents", "attaque", "saisie", "coercition",
        "perturbation", "militaire", "contestation", "sanctions"]
CATS = COLS[5:]
WORKERS = int(os.environ.get("GDELT_DAILY_WORKERS", "4"))

_PREP = None


def to_v2(fields):
    """GDELT 1.0 row (58 columns) -> 2.0 layout (61): v2 adds an ADM2 code to each of the 3 geo blocks."""
    if len(fields) < 58:
        return None
    f = list(fields[:58])
    for i in (39, 47, 55):  # after Actor1Geo_ADM1, Actor2Geo_ADM1, ActionGeo_ADM1 (positions once shifted)
        f.insert(i, "")
    return f


def match_v1(lines, prep):
    rows = []
    for line in lines:
        f = to_v2(line.rstrip("\r\n").split("\t"))
        if f is not None:
            rows.append("\t".join(f))
    return gdelt.match_rows(rows, prep)


def _init():
    global _PREP
    cfg, chokes = gdelt.load_config()
    _PREP = gdelt.prepare(cfg, chokes)


def fetch_day(day, retries=3):
    """One day -> (iso day, matched events) ; events is None when the file is missing or unreadable."""
    url = DAY_URL.format(d=day.strftime("%Y%m%d"))
    err = None
    for _ in range(retries):
        try:
            req = urllib.request.Request(url, headers=gdelt.UA)
            with urllib.request.urlopen(req, timeout=120) as r:
                payload = r.read()
            with zipfile.ZipFile(io.BytesIO(payload)) as z, z.open(z.namelist()[0]) as fh:
                lines = io.TextIOWrapper(fh, encoding="utf-8", errors="replace")
                return day.isoformat(), match_v1(lines, _PREP)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return day.isoformat(), None
            err = e
        except Exception as e:  # noqa: BLE001  network hiccups, truncated zips
            err = e
    print(f"[gdelt_daily] {day} unreadable: {err}", file=sys.stderr)
    return day.isoformat(), None


def week_rows(monday, days_found, events, prep):
    items = gdelt.merge(events, prep)
    out = []
    for z in prep["zones"]:
        zi = [i for i in items if i["zone"] == z["id"]]
        n, inc, counts = gdelt.summarize_zone(zi, prep)
        row = {"week": monday, "chokepoint": z["id"], "days": days_found, "articles": n, "incidents": inc}
        row.update({c: counts.get(c, 0) for c in CATS})
        out.append(row)
    return out


def read_rows():
    if not OUT.exists():
        return []
    with OUT.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(rows):
    rows = sorted(rows, key=lambda r: (r["week"], r["chokepoint"]))
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)


def complete_weeks(start, today):
    """Mondays from start up to the last fully elapsed week (GDELT files appear the next morning)."""
    last = today - timedelta(days=today.weekday() + 7)
    m = start - timedelta(days=start.weekday())
    while m <= last:
        yield m
        m += timedelta(weeks=1)


def main():
    _init()
    prep = _PREP
    today = datetime.now(timezone.utc).date()
    if os.environ.get("GDELT_DAILY_FROM"):
        start = date.fromisoformat(os.environ["GDELT_DAILY_FROM"])
    else:
        start = today - timedelta(weeks=int(os.environ.get("GDELT_DAILY_WEEKS", "3")))
    mondays = list(complete_weeks(start, today))
    days = [m + timedelta(days=i) for m in mondays for i in range(7)]
    print(f"[gdelt_daily] {len(mondays)} weeks, {len(days)} daily files, {WORKERS} workers")
    by_day = {}
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init) as pool:
        for k, (d, ev) in enumerate(pool.map(fetch_day, days, chunksize=4), 1):
            by_day[d] = ev
            if k % 100 == 0:
                print(f"[gdelt_daily] {k}/{len(days)} files")
    rows = {(r["week"], r["chokepoint"]): r for r in read_rows()}
    kept = skipped = 0
    for m in mondays:
        evs = [by_day[(m + timedelta(days=i)).isoformat()] for i in range(7)]
        found = sum(e is not None for e in evs)
        if found < 5:  # a week with fewer than 5 daily files is not comparable: keep what we had
            skipped += 1
            continue
        for r in week_rows(m.isoformat(), found, [x for e in evs if e for x in e], prep):
            rows[(r["week"], r["chokepoint"])] = r
        kept += 1
    write_rows(list(rows.values()))
    print(f"[gdelt_daily] {kept} weeks written, {skipped} skipped (fewer than 5 daily files)")
    if kept == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
