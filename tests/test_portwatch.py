
import pytest

import portwatch
from common import arcgis_query


def test_every_chokepoint_mapped():
    cps = portwatch.load_chokepoints()
    ids = [c.get("portwatch_id") for c in cps]
    assert all(ids) and len(set(ids)) == len(ids)


def test_pagination_and_records():
    pages = [
        {"exceededTransferLimit": True, "features": [
            {"attributes": {"date": "2026-12-05", "portid": "chokepoint6", "n_tanker": 2, "capacity_tanker": 100, "n_total": 5}},
            {"attributes": {"date": "2026-12-05", "portid": "chokepoint99", "n_tanker": 9, "capacity_tanker": 1, "n_total": 9}}]},
        {"features": [
            {"attributes": {"date": 1765065600000, "portid": "chokepoint6", "n_tanker": 1, "capacity_tanker": 50, "n_total": 3}}]},
    ]
    calls = []
    def fake(params):
        calls.append(params["resultOffset"])
        return pages[len(calls) - 1]
    rows = portwatch.fetch_all(["chokepoint6"], fetch=fake)
    assert calls == [0, 2] and len(rows) == 3
    recs = portwatch.to_records(rows, {"chokepoint6": "hormuz"})
    assert recs == [("2025-12-07", "hormuz", 1, 50, 3), ("2026-12-05", "hormuz", 2, 100, 5)]


def test_partial_answer_keeps_the_history(tmp_path, monkeypatch):
    import shutil

    shutil.copy(portwatch.DATA / "chokepoints.json", tmp_path / "chokepoints.json")
    (tmp_path / "portwatch.csv").write_text("date,chokepoint,n_tanker,capacity_tanker,n_total\n" + "2026-01-01,hormuz,1,1,1\n" * 100)
    monkeypatch.setattr(portwatch, "DATA", tmp_path)
    one = [{"date": "2026-12-05", "portid": "chokepoint6", "n_tanker": 2, "capacity_tanker": 1, "n_total": 3}]
    monkeypatch.setattr(portwatch, "fetch_all", lambda ids, since=None: one)
    with pytest.raises(SystemExit):
        portwatch.main()
    assert len((tmp_path / "portwatch.csv").read_text().splitlines()) == 101


def test_refresh_keeps_older_rows(tmp_path, monkeypatch):
    import shutil

    shutil.copy(portwatch.DATA / "chokepoints.json", tmp_path / "chokepoints.json")
    header = "date,chokepoint,n_tanker,capacity_tanker,n_total\n"
    (tmp_path / "portwatch.csv").write_text(header + "2019-01-01,hormuz,30,9,60\n2026-12-01,hormuz,1,1,1\n")
    monkeypatch.setattr(portwatch, "DATA", tmp_path)
    asked = []

    def fake(ids, since=None):
        asked.append(since)
        return [{"date": "2026-12-01", "portid": "chokepoint6", "n_tanker": 2, "capacity_tanker": 5, "n_total": 4},
                {"date": "2026-12-02", "portid": "chokepoint6", "n_tanker": 3, "capacity_tanker": 6, "n_total": 5}]
    monkeypatch.setattr(portwatch, "fetch_all", fake)
    portwatch.main()
    assert asked == ["2026-09-02"]
    assert (tmp_path / "portwatch.csv").read_text().splitlines()[1:] == [
        "2019-01-01,hormuz,30,9,60", "2026-12-01,hormuz,2,5,4", "2026-12-02,hormuz,3,6,5"]


def test_since_filters_on_the_date_field():
    seen = []
    portwatch.fetch_all(["chokepoint6"], "2026-09-02", fetch=lambda p: seen.append(p["where"]) or {"features": []})
    assert seen == ["portid IN ('chokepoint6') AND date >= DATE '2026-09-02'"]


def test_iso_date_formats():
    assert portwatch.iso_date("2026-12-05") == portwatch.iso_date("2026/12/05") == "2026-12-05"
    assert portwatch.iso_date("12/5/2026 12:00:00 AM") == portwatch.iso_date("2026-12-05T00:00:00Z") == "2026-12-05"


def test_export_fallback_filters_chokepoints_and_dates():
    body = (b"ObjectId,date,year,portid,portname,n_tanker,capacity_tanker,n_total\n"
            b"1,2026/08/01,2026,chokepoint6,Strait of Hormuz,9,90,20\n"
            b"2,2026/12/01,2026,chokepoint6,Strait of Hormuz,1,10.0,4\n"
            b"3,2026/12/01,2026,chokepoint99,Elsewhere,5,5,5\n")
    rows = portwatch.fetch_export(["chokepoint6"], "2026-09-02", get=lambda url, timeout: body)
    assert rows == [{"date": "2026-12-01", "portid": "chokepoint6", "n_tanker": 1, "capacity_tanker": 10, "n_total": 4}]


def test_quota_error_switches_to_the_export(tmp_path, monkeypatch):
    import shutil

    shutil.copy(portwatch.DATA / "chokepoints.json", tmp_path / "chokepoints.json")
    monkeypatch.setattr(portwatch, "DATA", tmp_path)

    def spent(ids, since=None):
        raise RuntimeError("ArcGIS: {'code': 429}")
    monkeypatch.setattr(portwatch, "fetch_all", spent)
    monkeypatch.setattr(portwatch, "fetch_export", lambda ids, since=None: [
        {"date": "2026-12-01", "portid": "chokepoint6", "n_tanker": 1, "capacity_tanker": 10, "n_total": 4}])
    portwatch.main()
    assert (tmp_path / "portwatch.csv").read_text().splitlines()[1] == "2026-12-01,hormuz,1,10,4"


def test_arcgis_query_waits_out_the_quota():
    answers = ['{"error": {"code": 429, "message": "Too many requests."}}', '{"features": []}']
    urls, waits = [], []

    def get(url):
        urls.append(url)
        return answers[len(urls) - 1]
    assert arcgis_query("https://x/query", {"f": "json"}, get=get, sleep=waits.append) == {"features": []}
    assert urls == ["https://x/query?f=json&cacheHint=true"] * 2 and waits == [60]


def test_arcgis_query_raises_other_errors_at_once():
    with pytest.raises(RuntimeError, match="400"):
        arcgis_query("https://x/query", {}, get=lambda u: '{"error": {"code": 400}}', sleep=lambda s: None)
