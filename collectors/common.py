"""Helpers shared by the collectors: paths, HTTP and the chokepoint list."""
import json
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
UA = {"User-Agent": "comtrack-collector (github.com/julesvntr/comtrack)"}


def http_get(url, timeout=60, headers=None):
    """GET url with the collector's User-Agent and return the body as bytes."""
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def load_chokepoints():
    return json.loads((DATA / "chokepoints.json").read_text(encoding="utf-8"))["chokepoints"]
