from datetime import UTC, datetime

import gdelt

CFG, CHOKES = gdelt.load_config()
PREP = gdelt.prepare(CFG, CHOKES)


def row(lat, lon, url, root="19", geo_type="4", place="Fujairah, United Arab Emirates", added="20261201101500", n_art="6"):
    """Events 2.0 line with 61 columns, only the columns that are read are filled."""
    f = [""] * 61
    f[gdelt.C_ROOT], f[gdelt.C_GOLDSTEIN], f[gdelt.C_NARTICLES] = root, "-10.0", n_art
    f[gdelt.C_GEO_TYPE], f[gdelt.C_GEO_NAME] = geo_type, place
    f[gdelt.C_LAT], f[gdelt.C_LON], f[gdelt.C_ADDED], f[gdelt.C_URL] = str(lat), str(lon), added, url
    return "\t".join(f) + "\n"


def test_config_matches_chokepoints():
    ids = {c["id"] for c in CHOKES}
    assert set(CFG["radius_km"]) <= ids
    assert set(CFG["incident_categories"]) <= set(CFG["severity"])
    assert set(CFG["cameo_categories"].values()) <= set(CFG["severity"])
    assert len(PREP["zones"]) == len(CFG["radius_km"])


def test_match_rows_filters_geo_and_maritime():
    lines = [
        row(25.12, 56.33, "https://news.example/world/tanker-attacked-off-fujairah-2026"),   # kept
        row(25.12, 56.33, "https://news.example/sport/football-results"),                     # not maritime
        row(25.12, 56.33, "https://news.example/tanker-seized", geo_type="1"),                # country centroid
        row(48.85, 2.35, "https://news.example/tanker-attacked-paris"),                       # outside radius
        row("x", 56.33, "https://news.example/tanker"),                                       # unreadable coordinate
        "ligne\tcourte\n",
    ]
    out = gdelt.match_rows(lines, PREP)
    assert len(out) == 1
    e = out[0]
    assert e["zone"] == "hormuz" and e["category"] == "attack" and e["date"] == "2026-12-01T10:15Z"
    assert e["articles"] == 6


def test_report_is_not_port():
    lines = [row(25.12, 56.33, "https://news.example/annual-report-on-football", root="04")]
    assert gdelt.match_rows(lines, PREP) == []


def test_categorize_takes_most_severe():
    cat, tags = gdelt.categorize("04", "/iran-seizes-tanker-in-gulf", PREP)
    assert cat == "seizure" and tags == ["seizure"]
    assert gdelt.categorize("19", "/navy-escort-for-ships", PREP)[0] == "attack"
    assert gdelt.categorize("04", "/us-sanctions-shadow-fleet-tankers", PREP)[0] == "sanctions"
    assert gdelt.categorize("04", "/port-reopens-after-holiday", PREP)[0] == "news"


def test_merge_one_entry_per_article():
    url = "https://news.example/houthi-statement-on-tanker-crew"
    ev = gdelt.match_rows([row(13.0, 43.2, url, root="04", added="20261202000000", n_art="2"),
                           row(13.1, 43.3, url, root="19", added="20261201000000", n_art="9")], PREP)
    merged = gdelt.merge(ev, PREP)
    assert len(merged) == 1
    m = merged[0]
    assert m["events"] == 2 and m["articles"] == 9 and m["category"] == "attack"
    assert m["date"] == "2026-12-01T00:00Z" and m["lat"] == 13.1


def test_headline_from_url():
    assert gdelt.headline("https://x.com/world/2026/12/01/houthi-missile-hits-tanker-red-sea.html") == "Houthi missile hits tanker red sea"
    assert gdelt.headline("https://x.com/article/123456") is None
    assert gdelt.headline("https://x.com/a/b/iran_seizes_oil_tanker-a1b2c3d4e5f6") == "Iran seizes oil tanker"


def test_week_bounds_and_slots():
    now = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)  # Sunday
    start, end = gdelt.week_bounds(now)
    assert start.isoformat()[:10] == "2026-11-30" and end.isoformat()[:10] == "2026-12-07"
    s = list(gdelt.slots(start, end))
    assert len(s) == 672 and s[0] == "20261130000000" and s[-1] == "20261206234500"


def test_alert_level():
    hist = [{"week": f"2026-10-{d:02d}", "chokepoint": "hormuz", "incidents": "2"} for d in (5, 12, 19, 26)]
    assert gdelt.alert_level(hist, "hormuz", "2026-11-02", 6) == ("high", 3.0)
    assert gdelt.alert_level(hist, "hormuz", "2026-11-02", 3) == ("rising", 1.5)
    assert gdelt.alert_level(hist, "hormuz", "2026-11-02", 2) == ("normal", 1.0)
    one = [dict(r, incidents="1") for r in hist]
    assert gdelt.alert_level(one, "hormuz", "2026-11-02", 2) == ("normal", 2.0)  # too few to conclude
    assert gdelt.alert_level(hist[:3], "hormuz", "2026-11-02", 9)[0] == "n/a"


def test_collect_and_build(tmp_path):
    start, end = gdelt.week_bounds(datetime(2026, 12, 13, tzinfo=UTC))

    def fetcher(ts, prep):
        if ts.endswith("0000"):  # one file per hour is "missing"
            return None
        if ts == "20261201101500":
            return gdelt.match_rows([row(25.12, 56.33, "https://n.example/tanker-attacked-off-fujairah"),
                                     row(9.1, -79.7, "https://n.example/panama-canal-drought-delays", root="04",
                                         place="Panama City, Panama")], prep)
        return []

    items, files, missing = gdelt.collect_week(start, end, PREP, fetcher=fetcher, workers=2)
    assert files == 672 and missing == 168 and len(items) == 2
    out = gdelt.build(items, start, end, files, missing, PREP, [])
    by = {c["id"]: c for c in out["chokepoints"]}
    assert out["period"] == {"start": "2026-11-30", "end": "2026-12-06"}
    assert by["hormuz"]["incidents"] == 1 and by["hormuz"]["items"][0]["title"] == "Tanker attacked off fujairah"
    assert by["panama"]["counts"] == {"disruption": 1} and by["suez"]["articles"] == 0

    path = tmp_path / "h.csv"
    rows = [gdelt.history_row("2026-11-30", z["id"], [i for i in items if i["zone"] == z["id"]], PREP)
            for z in PREP["zones"]]
    gdelt.write_history(path, rows)
    back = gdelt.read_history(path)
    assert len(back) == len(PREP["zones"]) and back[0].keys() == set(gdelt.HISTORY_COLS)


def test_exclusions_and_headline_dedup():
    lines = [row(-33.92, 18.42, "https://n.example/psl-fixture-changes-for-orlando-pirates", root="04", place="Cape Town"),
             row(1.47, 103.9, "https://n.example/palm-oil-price-heads-for-worst-drop", root="04", place="Johor"),
             row(25.12, 56.33, "https://a.example/news/tanker-hit-by-drone-near-hormuz"),
             row(25.12, 56.33, "https://b.example/world/2026/tanker-hit-by-drone-near-hormuz.html")]
    ev = gdelt.match_rows(lines, PREP)
    assert [e["zone"] for e in ev] == ["hormuz", "hormuz"]
    assert len(gdelt.merge(ev, PREP)) == 1


def test_cairo_and_sanaa_outside_zones():
    lines = [row(30.05, 31.25, "https://n.example/tanker-attack-in-red-sea", place="Cairo, Egypt"),
             row(15.35, 44.21, "https://n.example/red-sea-port-strike", place="Sanaa, Yemen")]
    assert gdelt.match_rows(lines, PREP) == []


def test_clean_url_drops_scraped_html_after_the_url():
    assert gdelt.clean_url("https://x.gr/a/1/the-100-bomb%20title=") == "https://x.gr/a/1/the-100-bomb"
    assert gdelt.clean_url("https://x.com/a%20b-c") == "https://x.com/a%20b-c"
