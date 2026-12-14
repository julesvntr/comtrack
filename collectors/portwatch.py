"""Collector for the daily chokepoint transit counts published by IMF PortWatch.

PortWatch (IMF, built on satellite and terrestrial AIS data from the UN Global Platform) publishes,
for 28 chokepoints since 2019, the number of ships by type and their estimated capacity. Tankers and
the total are kept for the chokepoints defined in docs/data/chokepoints.json (portwatch_id field).
This is the main source for counts: it covers Hormuz, Bab el-Mandeb and Suez, where free terrestrial
AIS sees almost nothing.

Access: public ArcGIS API, no key. Licence: reuse and redistribution allowed with attribution (IMF
terms). Citation: "Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org)".

Writes docs/data/portwatch.csv: date, chokepoint, n_tanker, capacity_tanker, n_total.
Each run re-reads the last REFRESH_DAYS before the latest stored date, which picks up PortWatch
revisions, and keeps the older rows: one request instead of a dozen against an ArcGIS quota that the
PortWatch organisation shares with every other user. Without a stored file, the full history is read.
"""
import csv
import sys
from datetime import UTC, date, datetime, timedelta

from common import DATA, arcgis_query, load_chokepoints

URL = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/ArcGIS/rest/services/"
       "Daily_Chokepoints_Data/FeatureServer/0/query")
FIELDS = ["date", "portid", "n_tanker", "capacity_tanker", "n_total"]
PAGE = 2000
REFRESH_DAYS = 90


def fetch_json(params):
    return arcgis_query(URL, params)


def fetch_all(portids, since=None, fetch=fetch_json):
    """All rows for the requested chokepoints (from date since, if given), paginating with resultOffset."""
    where = "portid IN (" + ",".join("'" + p + "'" for p in portids) + ")"
    if since:
        where += f" AND date >= DATE '{since}'"
    rows, offset = [], 0
    while True:
        data = fetch({"where": where, "outFields": ",".join(FIELDS), "orderByFields": "date ASC,portid ASC",
                      "resultOffset": offset, "resultRecordCount": PAGE, "returnGeometry": "false", "f": "json"})
        feats = data.get("features", [])
        rows.extend(f["attributes"] for f in feats)
        if not feats or not data.get("exceededTransferLimit"):
            return rows
        offset += len(feats)


def to_records(rows, id_map):
    """ArcGIS rows -> sorted, de-duplicated [(date, chokepoint, n_tanker, capacity_tanker, n_total)]."""
    seen = {}
    for r in rows:
        cp = id_map.get(r.get("portid"))
        d = r.get("date")
        if cp is None or not d:
            continue
        if isinstance(d, (int, float)):  # some layers return epoch milliseconds
            d = datetime.fromtimestamp(d / 1000, tz=UTC).date().isoformat()
        seen[(str(d)[:10], cp)] = (r.get("n_tanker"), r.get("capacity_tanker"), r.get("n_total"))
    return [(d, cp, *v) for (d, cp), v in sorted(seen.items())]


def read_stored(target):
    if not target.exists():
        return []
    with target.open(encoding="utf-8") as f:
        return [tuple(r) for r in list(csv.reader(f))[1:]]


def main():
    cps = [c for c in load_chokepoints() if c.get("portwatch_id")]
    id_map = {c["portwatch_id"]: c["id"] for c in cps}
    target = DATA / "portwatch.csv"
    stored = read_stored(target)
    since = None
    if stored:
        since = (date.fromisoformat(max(r[0] for r in stored)) - timedelta(days=REFRESH_DAYS)).isoformat()
    fresh = to_records(fetch_all(list(id_map), since), id_map)
    records = [r for r in stored if r[0] < since] + fresh if since else fresh
    if len(records) < 0.95 * len(stored) or not fresh:  # partial answer: never shrink the history
        print(f"[portwatch] {len(records)} rows against {len(stored)} stored, file kept", file=sys.stderr)
        sys.exit(1)
    with target.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "chokepoint", *FIELDS[2:]])
        w.writerows(records)
    print(f"[portwatch] {len(records)} rows ({len(fresh)} read since {since or 'the start'}), "
          f"latest date {records[-1][0]}")


if __name__ == "__main__":
    main()
