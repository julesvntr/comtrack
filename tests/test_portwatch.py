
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
    monkeypatch.setattr(portwatch, "fetch_all", lambda ids: one)
    with pytest.raises(SystemExit):
        portwatch.main()
    assert len((tmp_path / "portwatch.csv").read_text().splitlines()) == 101


def test_arcgis_query_waits_out_the_quota():
    answers = ['{"error": {"code": 429, "message": "Too many requests."}}', '{"features": []}']
    urls, waits = [], []

    def get(url):
        urls.append(url)
        return answers[len(urls) - 1]
    assert arcgis_query("https://x/query", {"f": "json"}, get=get, sleep=waits.append) == {"features": []}
    assert urls == ["https://x/query?f=json"] * 2 and waits == [65]


def test_arcgis_query_raises_other_errors_at_once():
    with pytest.raises(RuntimeError, match="400"):
        arcgis_query("https://x/query", {}, get=lambda u: '{"error": {"code": 400}}', sleep=lambda s: None)
