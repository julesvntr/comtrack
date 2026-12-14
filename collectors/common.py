"""Helpers shared by the collectors: paths, HTTP and the chokepoint list."""
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
UA = {"User-Agent": "comtrack-collector (github.com/julesvntr/comtrack)"}


def http_get(url, timeout=60, headers=None):
    """GET url with the collector's User-Agent and return the body as bytes."""
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def arcgis_query(url, params, tries=6, wait=60, get=http_get, sleep=time.sleep):
    """Query an ArcGIS FeatureServer layer and return the JSON answer.

    ArcGIS Online reports errors in a 200 response. Code 429 means the per-minute quota of the
    hosting organisation is spent (shared by every caller of the IMF PortWatch layers, so it can
    happen on our first request): wait, longer each time (60, 90, 120 s...), and try again. cacheHint
    lets ArcGIS answer from its cache when another caller asked the same query.
    """
    query = urllib.parse.urlencode({**params, "cacheHint": "true"})
    for attempt in range(tries):
        data = json.loads(get(url + "?" + query))
        err = data.get("error")
        if not err:
            return data
        if err.get("code") != 429 or attempt == tries - 1:
            raise RuntimeError(f"ArcGIS: {err}")
        pause = wait + 30 * attempt
        print(f"[arcgis] quota exceeded, retrying in {pause} s")
        sleep(pause)


def load_chokepoints():
    return json.loads((DATA / "chokepoints.json").read_text(encoding="utf-8"))["chokepoints"]
