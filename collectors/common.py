"""Helpers shared by the collectors: paths, HTTP and the chokepoint list."""
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
UA = {"User-Agent": "comtrack-collector (github.com/julesvntr/comtrack)"}


WAITS = (20, 60)  # seconds before the second and the third try
_silent = set()  # hosts that did not answer after every try: the next series does not wait for them again


def retrying(call, url, waits=WAITS, sleep=time.sleep):
    """Run call, again after a pause when the site is slow or down (timeout, lost connection, 5xx).

    Any other answer is final: 401, 403, 404 and 429 are raised at once."""
    host = urllib.parse.urlsplit(url).hostname
    if host in _silent:
        raise ConnectionError(f"{host} did not answer earlier in this run")
    for pause in (*waits, None):
        try:
            return call()
        except (OSError, http.client.HTTPException) as e:  # URLError and TimeoutError are OSErrors
            answered = isinstance(e, urllib.error.HTTPError)
            if answered and e.code < 500:
                raise
            if pause is None:
                if not answered:
                    _silent.add(host)
                raise
            print(f"[http] {host}: {e}, retrying in {pause} s", flush=True)
            sleep(pause)


def http_get(url, timeout=60, headers=None, waits=WAITS, sleep=time.sleep):
    """GET url with the collector's User-Agent and return the body as bytes. waits=None: a single try."""
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})

    def read():
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    return read() if waits is None else retrying(read, url, waits, sleep)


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
