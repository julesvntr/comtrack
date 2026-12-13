"""Checks on the methodology registers: docs/data/sources.json and docs/data/metrics.json."""
import json

from series import DATA

REDISTRIBUTION = {"open", "attribution", "non_commercial", "link_only"}
SOURCE_FIELDS = {"name", "publisher", "url", "licence", "licence_url", "attribution", "redistribution", "terms_note", "collectors"}


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def test_sources_are_complete():
    sources = load("sources.json")["sources"]
    assert sources
    for sid, s in sources.items():
        assert SOURCE_FIELDS <= set(s), f"{sid}: missing {SOURCE_FIELDS - set(s)}"
        assert s["redistribution"] in REDISTRIBUTION, sid
        assert s["url"].startswith("https://") and s["licence_url"].startswith("https://"), sid
        for path in s["collectors"]:
            assert (DATA.parents[1] / path).is_file(), f"{sid}: {path} not found"
