"""Independent check on dark traffic: satellite radar vessel detections from Global Fishing Watch.

Global Fishing Watch detects vessels on Copernicus Sentinel-1 radar images (SAR, which sees ships whatever
their transponder does) and matches each detection to AIS tracks. A detection with no AIS match is a vessel
that was not broadcasting. Counting matched and unmatched detections per month over a chokepoint gives a
dark share that does not depend on any commercial tracker.

Access: GFW API v3, 4Wings report on dataset public-global-sar-presence. A free token for non-commercial
use is required (globalfishingwatch.org/our-apis/tokens), stored in the GitHub secret GFW_API_TOKEN.
Without it the collector exits quietly and the site keeps the previous file. Terms: GFW data are released
under CC BY-NC 4.0; credit "Global Fishing Watch". Only monthly totals per area are written, never a
detection position or a vessel identity.

Limits: detections cover all vessels large enough for Sentinel-1 (roughly 15 m and more), not only tankers;
counts depend on how many images were taken that month, so the dark share is the robust figure, not the
level; GFW publishes detections with a delay of a few days.

Writes docs/data/gfw_sar.json.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
URL = "https://gateway.api.globalfishingwatch.org/v3/4wings/report"
DATASET = "public-global-sar-presence:latest"
START = "2025-01-01"
AREAS = ("hormuz", "bab_el_mandeb")


def polygon(bbox):
    """chokepoints.json bbox [[lat0, lon0], [lat1, lon1]] -> GeoJSON polygon (lon, lat)."""
    (la0, lo0), (la1, lo1) = bbox
    return {"type": "Polygon", "coordinates": [[[lo0, la0], [lo1, la0], [lo1, la1], [lo0, la1], [lo0, la0]]]}


def fetch_report(token, geom, matched, start, end):
    params = {
        "spatial-resolution": "LOW", "temporal-resolution": "MONTHLY", "datasets[0]": DATASET,
        "date-range": f"{start},{end}", "format": "JSON", "filters[0]": f"matched='{str(matched).lower()}'",
    }
    req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(params), method="POST",
                                 data=json.dumps({"geojson": geom}).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                          "User-Agent": "comtrack-collector (github.com/julesvntr/comtrack)"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:  # surface the API's explanation in the Actions log
        raise RuntimeError(f"GFW API {e.code}: {e.read().decode(errors='replace')[:500]}") from None


def year_chunks(start, end):
    """Split [start, end) into ranges of at most one calendar year: the 4Wings report refuses longer ones."""
    out, a = [], date.fromisoformat(start)
    end = date.fromisoformat(end)
    while a < end:
        b = min(date(a.year + 1, 1, 1), end)
        out.append((a.isoformat(), b.isoformat()))
        a = b
    return out


def monthly_totals(report):
    """Sum detections per month over every cell of a 4Wings report."""
    out = defaultdict(float)
    for entry in report.get("entries", []):
        for rows in entry.values():
            for row in rows or []:
                if row.get("date"):
                    out[str(row["date"])[:7]] += float(row.get("detections") or 0)
    return dict(out)


def combine(matched, unmatched):
    months = sorted(set(matched) | set(unmatched))
    rows = []
    for m in months:
        a, b = matched.get(m, 0.0), unmatched.get(m, 0.0)
        rows.append({"month": m, "matched": int(a), "unmatched": int(b),
                     "dark_share": round(b / (a + b), 3) if a + b else None})
    return rows


def main(fetch=fetch_report):
    token = os.environ.get("GFW_API_TOKEN")
    if not token:
        print("[gfw_sar] no GFW_API_TOKEN: skipped, previous file kept")
        return
    cps = {c["id"]: c for c in json.loads((DATA / "chokepoints.json").read_text(encoding="utf-8"))["chokepoints"]}
    end = date.today().isoformat()
    out = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "dataset": DATASET,
           "source": "Global Fishing Watch (globalfishingwatch.org), Copernicus Sentinel-1, CC BY-NC 4.0",
           "areas": {}}
    for cp in AREAS:
        geom = polygon(cps[cp]["bbox"])
        totals = []
        for matched in (True, False):
            months = {}
            for a, b in year_chunks(START, end):
                months.update(monthly_totals(fetch(token, geom, matched, a, b)))
                time.sleep(2)  # one report at a time per token
            totals.append(months)
        out["areas"][cp] = {"name": cps[cp]["name"], "bbox": cps[cp]["bbox"], "months": combine(*totals)}
        print(f"[gfw_sar] {cp}: {len(out['areas'][cp]['months'])} months")
    if not any(a["months"] for a in out["areas"].values()):
        print("[gfw_sar] empty answer, previous file kept", file=sys.stderr)
        sys.exit(1)
    (DATA / "gfw_sar.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
