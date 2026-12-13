import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collectors"))
import gdelt
import gdelt_daily

PREP = gdelt.prepare(*gdelt.load_config())


def v1_row(lat, lon, url, root="19", geo_type="4"):
    """GDELT 1.0 row (58 columns): ActionGeo_Type 49, FullName 50, Lat 53, Long 54, DATEADDED 56, SOURCEURL 57."""
    f = [""] * 58
    f[28], f[30], f[33] = root, "-10.0", "3"
    f[49], f[50], f[53], f[54], f[56], f[57] = geo_type, "Fujairah", str(lat), str(lon), "20190613", url
    return "\t".join(f) + "\n"


def test_v1_columns_land_on_v2_positions():
    f = gdelt_daily.to_v2(v1_row(25.1, 56.3, "https://x.example/tanker").rstrip("\n").split("\t"))
    assert len(f) == 61
    assert f[gdelt.C_GEO_TYPE] == "4" and f[gdelt.C_LAT] == "25.1" and f[gdelt.C_LON] == "56.3"
    assert f[gdelt.C_URL] == "https://x.example/tanker" and f[gdelt.C_ROOT] == "19"
    assert gdelt_daily.to_v2(["short"]) is None


def test_match_v1_reuses_map_filters():
    lines = [v1_row(25.12, 56.33, "https://news.example/tankers-attacked-in-gulf-of-oman"),
             v1_row(25.12, 56.33, "https://news.example/football-results"),
             v1_row(48.85, 2.35, "https://news.example/tanker-attacked")]
    out = gdelt_daily.match_v1(lines, PREP)
    assert [(e["zone"], e["category"]) for e in out] == [("hormuz", "attaque")]


def test_week_rows_one_row_per_chokepoint():
    ev = gdelt_daily.match_v1([v1_row(25.12, 56.33, "https://news.example/iran-seizes-tanker-in-strait", root="04")], PREP)
    rows = gdelt_daily.week_rows("2019-07-15", 7, ev, PREP)
    assert len(rows) == len(PREP["zones"])
    h = next(r for r in rows if r["chokepoint"] == "hormuz")
    assert h["incidents"] == 1 and h["saisie"] == 1 and h["days"] == 7


def test_complete_weeks_stops_before_current_week():
    from datetime import date
    weeks = list(gdelt_daily.complete_weeks(date(2026, 11, 25), date(2026, 12, 13)))  # Sunday 13/12
    assert weeks[0] == date(2026, 11, 23) and weeks[-1] == date(2026, 11, 30)
