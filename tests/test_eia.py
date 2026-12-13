import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collectors"))
import eia


def test_parse_rows_skips_headers():
    rows = [["Back to Contents", "Data 1: Europe Brent Spot Price FOB"],
            ["Sourcekey", "RBRTE"],
            ["Date", "Europe Brent Spot Price FOB (Dollars per Barrel)"],
            [46000.0, 70.5], [46007.0, 71.25], [46014.0, ""]]
    pts = eia.parse_rows(rows)
    assert pts == [("2025-12-09", 70.5), ("2025-12-16", 71.25)]


def test_parse_api():
    payload = json.dumps({"response": {"data": [
        {"period": "2026-12-04", "value": 72.1}, {"period": "2026-11-27", "value": "71.0"},
        {"period": "2026-11-20", "value": None}]}})
    assert eia.parse_api(payload) == [("2026-11-27", 71.0), ("2026-12-04", 72.1)]


def test_summarize():
    pts = [(f"w{i:03d}", float(i)) for i in range(60)]
    s = eia.summarize(pts)
    assert s["last"] == 59.0 and s["chg_1w"] == 1.0 and s["chg_52w"] == 52.0
    assert eia.summarize([]) == {}


def test_build_isolates_failures():
    series = eia.load_series()
    def getter(sid, key):
        if sid == "RWTC":
            raise RuntimeError("HTTP 500")
        return [("2026-12-04", 1.0), ("2026-12-11", 2.0)], "xls"
    prev = {"wti": {"mode": "xls", "summary": {"last": 9.0}, "points": [["2026-12-04", 9.0]]}}
    out = eia.build(series, None, getter=getter, previous=prev)
    by = {s["id"]: s for s in out["series"]}
    assert by["brent"]["summary"]["last"] == 2.0 and "error" not in by["brent"]
    assert by["wti"]["error"] and by["wti"]["points"] == [["2026-12-04", 9.0]]
    assert len(out["series"]) == len(series)


if __name__ == "__main__":
    test_parse_rows_skips_headers(); test_parse_api(); test_summarize(); test_build_isolates_failures(); print("OK")
