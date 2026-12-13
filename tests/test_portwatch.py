import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collectors"))
import portwatch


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
