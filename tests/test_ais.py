import json, sys, tempfile
from pathlib import Path
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collectors"))
import ais

def pos(mmsi, lat, lon):
    return {"type": "event", "msg_type": "PositionReport", "mmsi": mmsi, "lat": lat, "lon": lon, "time": "t",
            "message": {"Sog": 10.0, "Cog": 90.0}}

def static(mmsi, typ):
    return {"type": "event", "msg_type": "ShipStaticData", "mmsi": mmsi,
            "message": {"Type": typ, "Name": "TANK", "ImoNumber": 123, "Destination": "SINGAPORE"}}

def test_flow():
    cps = ais.load_chokepoints()
    t = ais.Tracker(cps)
    for m in [pos(1, 26.4, 56.3), static(1, 84),      # tanker at Hormuz
              pos(2, 26.5, 56.4), static(2, 70),      # cargo ship at Hormuz
              pos(3, 26.6, 56.5),                      # unknown type at Hormuz
              pos(4, 0.0, 0.0), static(4, 80),         # tanker outside any zone
              pos(5, 41.1, 29.05), static(5, 81)]:     # tanker at the Bosporus
        t.handle(m)
    s = t.snapshot()
    assert s["hormuz"]["tankers"] == 1 and s["hormuz"]["other"] == 1 and s["hormuz"]["unknown"] == 1
    assert s["bosphore"]["tankers"] == 1
    assert sum(z["tankers"] for z in s.values()) == 2
    assert ais.is_tanker(80) and ais.is_tanker(89) and not ais.is_tanker(79) and not ais.is_tanker(90)

def test_class_b_static():
    t = ais.Tracker(ais.load_chokepoints())
    t.handle(pos(9, 26.4, 56.3))
    t.handle({"type": "event", "msg_type": "StaticDataReport", "mmsi": 9,
              "message": {"ReportA": {"Valid": False, "Name": ""}, "ReportB": {"Valid": True, "ShipType": 80}}})
    t.handle({"type": "welcome"})
    assert t.snapshot()["hormuz"]["tankers"] == 1

def test_output(tmp_path=None):
    cps = ais.load_chokepoints()
    t = ais.Tracker(cps)
    t.handle(pos(1, 26.4, 56.3)); t.handle(static(1, 84))
    d = Path(tempfile.mkdtemp())
    (d / "chokepoints.json").write_text("{}")
    ais.DATA = d
    ais.write_outputs(t.snapshot(), cps, 60, datetime.now(timezone.utc))
    out = json.loads((d / "ais_latest.json").read_text())
    assert out["chokepoints"][0]["id"] == "hormuz" and out["chokepoints"][0]["tanker_count"] == 1
    raw = (d / "ais_latest.json").read_text()
    assert "mmsi" not in raw and "lat\"" not in raw  # no individual data published
    rows = (d / "history.csv").read_text().splitlines()
    assert len(rows) == 1 + len(cps)

if __name__ == "__main__":
    test_flow(); test_class_b_static(); test_output(); print("OK")
