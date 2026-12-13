"""Weekly collector for the broad US dollar index, from the Federal Reserve Board's H.10 release.

The nominal broad dollar index (series JRXWTFB_N.B) is a work of the Board of Governors of the
Federal Reserve System, in the public domain. It is read from the Board's Data Download Program
(no key): the id of the "H.10 Daily Indexes" package is looked up on the release's package page,
then the package is downloaded as CSV from January 2019. Daily values are averaged into weeks
ending on Friday, the EIA convention, so they line up with the oil prices in docs/data/eia.json.
Used by analysis/risk_premium.py and analysis/backtest.py as a fundamental control.

The Board has announced that the preformatted packages of the Data Download Program will be
retired on 31 March 2027. Until a replacement is wired in, a failed download keeps the previous
points, flags the series and fails the step, so the weekly run turns red.

Writes docs/data/usd_broad.json.
"""
import csv
import io
import json
import re
import sys
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

from common import DATA, http_get

BASE = "https://www.federalreserve.gov/datadownload/"
CHOOSE = BASE + "Choose.aspx?rel=H10"
OUTPUT = (BASE + "Output.aspx?rel=H10&series={pkg}&from={start}&to={end}"
          "&filetype=csv&label=include&layout=seriescolumn&type=package")
PACKAGE_LABEL = "H.10 Statistical Release - Daily Indexes"
KEEP_FROM = "2019-01-01"
SERIES = [
    {"id": "usd_broad", "code": "JRXWTFB_N.B", "label": "Nominal broad US dollar index",
     "unit": "index, Jan 2006 = 100"},
]
SOURCE = "Board of Governors of the Federal Reserve System, H.10 Foreign Exchange Rates (public domain)"


def package_id(html):
    """Id of the daily indexes package: the last 32-hex token before its label on the page."""
    i = html.find(PACKAGE_LABEL)
    ids = re.findall(r"\b[0-9a-f]{32}\b", html[:i]) if i >= 0 else []
    if not ids:
        raise ValueError("H.10 daily indexes package not found on the package page")
    return ids[-1]


def parse_csv(text, code):
    """Data Download Program CSV (six header rows, then date and one column per series)."""
    rows = list(csv.reader(io.StringIO(text)))
    head = next((r for r in rows if r and r[0] == "Time Period"), None)
    if not head or code not in head:
        raise ValueError(f"column {code} not in the H.10 file")
    col, out = head.index(code), []
    for r in rows[rows.index(head) + 1:]:
        if len(r) <= col:
            continue
        try:
            out.append((date.fromisoformat(r[0].strip()).isoformat(), float(r[col])))
        except ValueError:  # "ND": no data (holidays)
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


def download(today=None):
    today = today or date.today()
    pkg = package_id(http_get(CHOOSE).decode("utf-8", "replace"))
    start = date.fromisoformat(KEEP_FROM).strftime("%m/%d/%Y")
    return http_get(OUTPUT.format(pkg=pkg, start=start, end=today.strftime("%m/%d/%Y"))).decode("utf-8-sig")


def build(series, text_getter=download, previous=None):
    previous = previous or {}
    out = {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "source": SOURCE,
           "source_url": "https://www.federalreserve.gov/releases/h10/", "series": []}
    try:
        text, err = text_getter(), None
    except Exception as e:
        text, err = None, e
    for s in series:
        entry = dict(s)
        try:
            if err:
                raise err
            points = weekly_mean(parse_csv(text, s["code"]))
            if len(points) < 100:
                raise ValueError(f"only {len(points)} weeks")
            entry["points"] = [[d, v] for d, v in points if d >= KEEP_FROM]
        except Exception as e:  # keep last week's points rather than empty the file
            print(f"[fed_h10] {s['code']} failed: {e}", file=sys.stderr)
            old = previous.get(s["id"])
            if old and old.get("points"):
                entry["points"] = old["points"]
            entry["error"] = str(e)[:200]
        out["series"].append(entry)
    return out


def main():
    target = DATA / "usd_broad.json"
    previous = {}
    if target.exists():
        previous = {s["id"]: s for s in json.loads(target.read_text(encoding="utf-8")).get("series", [])}
    out = build(SERIES, previous=previous)
    target.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    ok = sum(1 for s in out["series"] if "error" not in s)
    print(f"[fed_h10] {ok}/{len(out['series'])} series up to date")
    if ok < len(out["series"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
