import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collectors"))
import lng  # noqa: E402


def test_port_records_maps_ids_epoch_and_dedup():
    rows = [
        {"date": 1735689600000, "portid": "port1090", "portcalls_tanker": 4, "export_tanker": 150000.4},
        {"date": "2025-01-01", "portid": "port1090", "portcalls_tanker": 5, "export_tanker": None},
        {"date": "2025-01-01", "portid": "port2237", "portcalls_tanker": 0, "export_tanker": 0},
        {"date": "2025-01-01", "portid": "port9999", "portcalls_tanker": 9, "export_tanker": 1},
        {"date": "2018-12-31", "portid": "port1090", "portcalls_tanker": 1, "export_tanker": 1},
    ]
    assert lng.port_records(rows) == [["2025-01-01", "das_island", 0, 0], ["2025-01-01", "ras_laffan", 5, ""]]


def test_fetch_ports_paginates():
    pages = [{"features": [{"attributes": {"a": 1}}], "exceededTransferLimit": True},
             {"features": [{"attributes": {"a": 2}}]}]
    calls = []

    def fake(url):
        calls.append(url)
        return pages[len(calls) - 1]
    assert lng.fetch_ports(fake) == [{"a": 1}, {"a": 2}]
    assert "resultOffset=1" in calls[1]


def test_fetch_storage_pages_and_key_header():
    seen = []

    def fake(url, headers):
        seen.append(headers)
        page = int(url.split("page=")[1])
        return {"last_page": 2, "data": [{"gasDayStart": f"2026-12-0{page}"}]}
    rows = lng.fetch_storage(fake, key="abc", today="2026-12-13")
    assert [r["gasDayStart"] for r in rows] == ["2026-12-01", "2026-12-02"]
    assert seen[0] == {"x-key": "abc"}


def test_storage_records_sorted_and_skips_gaps():
    rows = [{"gasDayStart": "2026-12-12", "gasInStorage": "653.26", "workingGasVolume": "1132.36", "full": "57.69"},
            {"gasDayStart": "2026-12-11", "gasInStorage": "657.24", "workingGasVolume": "1132.36", "full": "58.04"},
            {"gasDayStart": "2026-12-10", "gasInStorage": "-", "full": "58"}]
    assert lng.storage_records(rows) == [["2026-12-11", 657.24, 1132.36, 58.04], ["2026-12-12", 653.26, 1132.36, 57.69]]


def test_price_rows_monthly_average_of_henry_hub():
    monthly = {"ttf": [("2026-10-01", 28.626)], "japan_lng": [("2026-10-01", 28.98), ("2026-11-01", 30.0)]}
    hh = [("2026-10-01", 3.0), ("2026-10-02", 2.0), ("2026-11-03", 3.03)]
    assert lng.price_rows(monthly, hh) == [["2026-10", "28.626", "28.98", "2.5"], ["2026-11", "", "30", "3.03"]]
