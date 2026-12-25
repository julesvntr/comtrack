"""Checks on the methodology registers: docs/data/sources.json and docs/data/metrics.json."""
import csv
import json
import re
from datetime import date

from series import DATA

REDISTRIBUTION = {"open", "attribution", "non_commercial", "link_only"}
SOURCE_FIELDS = {"short", "name", "publisher", "url", "licence", "licence_url", "attribution", "redistribution", "terms_note", "collectors"}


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


METRIC_FIELDS = {"id", "group", "name", "unit", "pages", "definition", "sources", "source_detail", "frequency", "as_of",
                 "method", "uncertainty", "limitations", "code", "data"}
TEMPLATE = re.compile(r"\{\{([^}|:]+):([^}|]+)(?:\|([^}]+))?\}\}")
SITE = DATA.parent


def resolve(doc, path):
    """Follow a dotted path (keys or list indexes) as docs/assets/site.js does."""
    for key in path.split("."):
        doc = doc[int(key)] if isinstance(doc, list) else doc[key]
    return doc


def last_value(csv_name, column):
    rows = list(csv.DictReader((DATA / csv_name).open(encoding="utf-8")))
    return max(r[column] for r in rows if r[column])


def test_metrics_are_complete_and_resolve():
    reg = load("metrics.json")
    sources = load("sources.json")["sources"]
    ids = [m["id"] for m in reg["metrics"]]
    assert len(ids) == len(set(ids))
    for m in reg["metrics"]:
        assert METRIC_FIELDS <= set(m), f"{m['id']}: missing {METRIC_FIELDS - set(m)}"
        assert m["group"] in reg["groups"], m["id"]
        assert set(m["sources"]) <= set(sources), f"{m['id']}: unknown source"
        for page in m["pages"]:
            assert (SITE / page).is_file(), f"{m['id']}: {page} not found"
        for path in m["code"] + m["data"]:
            assert (SITE.parent / path).is_file(), f"{m['id']}: {path} not found"
        a = m["as_of"]
        if "path" in a:
            when = resolve(load(a["file"]), a["path"])
        elif "column" in a:
            when = last_value(a["file"], a["column"])
        else:
            when = a["value"]
        # site.js shows a year as it is and reads anything else as a date: "202601" printed "Invalid Date"
        if not re.fullmatch(r"(19|20)\d\d", str(when)):
            date.fromisoformat(str(when)[:10])
            assert str(when)[4] == "-", f"{m['id']}: {when} is not a date"
        for field in ("method", "uncertainty", *m["limitations"]):
            text = m[field] if field in m else field
            for name, path, fmt in TEMPLATE.findall(text):
                assert isinstance(resolve(load(name), path), int | float), f"{m['id']}: {{{{{name}:{path}}}}}"
                assert fmt in ("", "pct") or fmt.isdigit(), m["id"]
            assert "{{" not in TEMPLATE.sub("", text), f"{m['id']}: malformed template"


def used_ids(text, ids):
    """Metric ids a page shows: literal data-metric attributes, or ids quoted in the script that builds them."""
    found = set(re.findall(r"data-metric=\\?[\"']([a-z0-9_]+)", text))
    if "data-metric" in text:
        found |= {i for i in ids if f"'{i}'" in text}
    return found


def test_info_buttons_match_the_register():
    """Every info button points to an entry, and each entry lists exactly the pages that show it."""
    metrics = load("metrics.json")["metrics"]
    ids = {m["id"] for m in metrics}
    shown = {}
    for page in [*SITE.glob("*.html"), *SITE.glob("research/*.html")]:
        rel = page.relative_to(SITE).as_posix()
        for i in used_ids(page.read_text(encoding="utf-8"), ids | {"unknown_metric_id"}):
            shown.setdefault(i, set()).add(rel)
    assert set(shown) <= ids, f"unknown ids in pages: {set(shown) - ids}"
    for m in metrics:
        assert set(m["pages"]) == shown.get(m["id"], set()), f"{m['id']}: register says {m['pages']}, pages show {sorted(shown.get(m['id'], []))}"


def test_source_columns_match_the_registers():
    """The source and method column of a page (site.js) names entries that exist."""
    sources, ids = load("sources.json")["sources"], {m["id"] for m in load("metrics.json")["metrics"]}
    found = 0
    for page in SITE.glob("*.html"):
        for src, method in re.findall(r'class="side" data-sources="([^"]+)" data-method="([^"]+)"', page.read_text(encoding="utf-8")):
            found += 1
            assert set(src.split(",")) <= set(sources), page.name
            assert method in ids, page.name
    assert found >= 8
