"""Weekly collector for macro series from FRED (Federal Reserve Bank of St. Louis), no API key.

Series are listed in SERIES below. Daily observations are averaged into weeks ending on Friday,
the EIA convention, so they line up with the oil prices and inventories in docs/data/eia.json.
Used by analysis/risk_premium.py as fundamental controls (the US dollar for now).

Writes docs/data/fred.json. A failing series keeps its previous points and is flagged.
"""
import csv
import io
import json
import sys
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"
KEEP_FROM = "2019-01-01"
UA = {"User-Agent": "comtrack-collector (github.com/julesvntr/comtrack)"}
SERIES = [
    {"id": "usd_broad", "sid": "DTWEXBGS", "label": "Nominal broad US dollar index",
     "unit": "index, Jan 2006 = 100"},
]


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def parse_csv(text):
    """fredgraph.csv -> sorted [(ISO date, value)]; missing values ('.' or empty) are skipped."""
    out = []
    rows = csv.reader(io.StringIO(text))
    next(rows, None)  # header: observation_date,<SID>
    for r in rows:
        if len(r) < 2:
            continue
        try:
            out.append((date.fromisoformat(r[0].strip()).isoformat(), float(r[1])))
        except ValueError:
            continue
    return sorted(out)


def week_end(day):
    """Friday closing the week of the given day (EIA convention)."""
    return day + timedelta(days=(4 - day.weekday()) % 7)


def weekly_mean(points):
    """Daily points -> [(Friday ISO date, mean of the week's observations)]."""
    acc = defaultdict(list)
    for d, v in points:
        acc[week_end(date.fromisoformat(d))].append(v)
    return [(w.isoformat(), round(sum(v) / len(v), 4)) for w, v in sorted(acc.items())]


def get_series(sid):
    return weekly_mean(parse_csv(fetch(URL.format(sid=sid, start=KEEP_FROM))))


def build(series, getter=get_series, previous=None):
    previous = previous or {}
    out = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "source": "Federal Reserve Bank of St. Louis, FRED (Board of Governors H.10 for the dollar index)",
           "series": []}
    for s in series:
        entry = dict(s)
        try:
            points = getter(s["sid"])
            if not points:
                raise ValueError("empty series")
            entry["points"] = [[d, v] for d, v in points if d >= KEEP_FROM]
        except Exception as e:  # one failing series does not block the others
            print(f"[fred] {s['sid']} failed: {e}", file=sys.stderr)
            old = previous.get(s["id"])
            if old and old.get("points"):
                entry["points"] = old["points"]
            entry["error"] = str(e)[:200]
        out["series"].append(entry)
    return out


def main():
    target = DATA / "fred.json"
    previous = {}
    if target.exists():
        previous = {s["id"]: s for s in json.loads(target.read_text(encoding="utf-8")).get("series", [])}
    out = build(SERIES, previous=previous)
    target.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    ok = sum(1 for s in out["series"] if "error" not in s)
    print(f"[fred] {ok}/{len(out['series'])} series up to date")
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
