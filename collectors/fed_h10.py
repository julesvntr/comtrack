"""Weekly collector for the broad US dollar index, from the Federal Reserve Board's H.10 release.

The nominal broad dollar index (series JRXWTFB_N.B) is a work of the Board of Governors of the
Federal Reserve System, in the public domain. It is read from the XML file of the H.10 release
page (FRB_h10_xml.zip, about 2 MB, SDMX 1.0, every H.10 series since 1971), which the Board keeps
after it retires the preformatted packages of its Data Download Program on 31 March 2027. Daily
values from January 2019 are averaged into weeks ending on Friday, the EIA convention, so they line
up with the oil prices in docs/data/eia.json. Used by analysis/risk_premium.py and
analysis/backtest.py as a fundamental control.

A failed download keeps the previous points, flags the series and fails the step, so the weekly
run turns red. Writes docs/data/usd_broad.json.
"""
import io
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

from common import DATA, http_get

ZIP_URL = "https://www.federalreserve.gov/releases/h10/data/FRB_h10_xml.zip"
DATA_FILE = "H10_data.xml"
KEEP_FROM = "2019-01-01"
SERIES = [
    {"id": "usd_broad", "code": "JRXWTFB_N.B", "label": "Nominal broad US dollar index",
     "unit": "index, Jan 2006 = 100"},
]
SOURCE = "Board of Governors of the Federal Reserve System, H.10 Foreign Exchange Rates (public domain)"


def read_zip(blob):
    """The data file of the release archive, as bytes."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return z.read(DATA_FILE)


def parse_xml(xml, code):
    """SDMX compact file -> sorted [(ISO date, value)] of one series; ND (no data) days skipped."""
    out, found = [], False
    for _, el in ET.iterparse(io.BytesIO(xml), events=("end",)):
        if el.tag.endswith("Series"):
            if el.get("SERIES_NAME") == code:
                found = True
                for o in el:
                    if o.tag.endswith("Obs") and o.get("OBS_STATUS") == "A":
                        try:
                            out.append((date.fromisoformat(o.get("TIME_PERIOD")).isoformat(), float(o.get("OBS_VALUE"))))
                        except (TypeError, ValueError):
                            continue
            el.clear()
    if not found:
        raise ValueError(f"series {code} not in the H.10 file")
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


def download():
    return read_zip(http_get(ZIP_URL, timeout=120))


def build(series, xml_getter=download, previous=None):
    previous = previous or {}
    out = {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "source": SOURCE,
           "source_url": ZIP_URL, "series": []}
    try:
        xml, err = xml_getter(), None
    except Exception as e:
        xml, err = None, e
    for s in series:
        entry = dict(s)
        try:
            if err:
                raise err
            points = weekly_mean(parse_xml(xml, s["code"]))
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
