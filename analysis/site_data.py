"""Light copies of large data files for the site pages.

docs/data/portwatch.csv holds every chokepoint day since 2019 (~0.7 MB). The map and radar
pages only need the last year (7-day averages, a year-on-year comparison, recent passes),
so they read docs/data/portwatch_recent.csv: the last RECENT_DAYS days of the same rows.
The full file stays the source for the models and for anyone downloading the data.
"""
import csv
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs" / "data" / "portwatch.csv"
OUT = ROOT / "docs" / "data" / "portwatch_recent.csv"
RECENT_DAYS = 400  # the map compares the last 7 days with the same 7 days 52 weeks earlier


def recent_rows(rows, days=RECENT_DAYS):
    dates = [r["date"] for r in rows if r.get("date")]
    if not dates:
        return []
    cutoff = (date.fromisoformat(max(dates)) - timedelta(days=days)).isoformat()
    return [r for r in rows if r.get("date", "") > cutoff]


def main():
    with open(SRC, newline="") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    keep = recent_rows(rows)
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(keep)
    print(f"wrote {OUT.relative_to(ROOT)}: {len(keep)} of {len(rows)} rows, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
